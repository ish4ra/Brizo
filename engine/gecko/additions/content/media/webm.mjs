/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Reads WebM files, whole or piece by piece. They consist of elements inside
 * of elements. VP9, AV1 and Opus can go into an MP4 file as they are.
 */

import {
  MAX_WAITING,
  Protected,
  Unsupported,
  assert,
  bytes,
  concat,
  number,
  u16,
  u32,
  u8,
  viewOf,
} from "./bytes.mjs";
import { box } from "./mp4-writer.mjs";
import { pictureEntry } from "./pictures.mjs";
import { soundEntry } from "./sound.mjs";

const EBML = 0x1a45dfa3;
const SEGMENT = 0x18538067;
const INFO = 0x1549a966;
const TRACKS = 0x1654ae6b;
const CLUSTER = 0x1f43b675;
const CLUSTER_TIME = 0xe7;
const SIMPLE_BLOCK = 0xa3;
const BLOCK_GROUP = 0xa0;
const BLOCK = 0xa1;
const REFERENCE = 0xfb;
const NEEDED = [INFO, TRACKS, CLUSTER_TIME, SIMPLE_BLOCK, BLOCK_GROUP];

const KINDS = { 1: "video", 2: "audio" };

/** A number whose first byte tells its length: {length, value, isUnknown}. */
function readLong(data, at, keepMark) {
  if (at >= data.length) {
    return null;
  }
  const length = Math.clz32(data[at]) - 23;
  assert(length <= 8, "has a number that is too long");
  if (at + length > data.length) {
    return null;
  }
  const digits = data.slice(at, at + length);
  digits[0] &= keepMark ? 0xff : 0xff >> length;
  const isUnknown =
    digits[0] == 0xff >> length && digits.subarray(1).every(b => b == 0xff);
  return { length, value: number(digits, 0, length), isUnknown };
}

/** The element at a position: {id, content, end}, or null if it is cut off. */
function elementAt(data, at) {
  const id = readLong(data, at, true);
  const size = id && readLong(data, at + id.length);
  if (!size) {
    return null;
  }
  const content = at + id.length + size.length;
  return {
    id: id.value,
    content,
    end: size.isUnknown ? Infinity : content + size.value,
  };
}

/** All elements of a complete one: id -> their contents. */
function childrenOf(data) {
  const children = new Map();
  for (let at = 0; at < data.length; ) {
    const element = elementAt(data, at);
    assert(
      element && element.end <= data.length,
      "has an element that is cut off"
    );
    if (!children.has(element.id)) {
      children.set(element.id, []);
    }
    children.get(element.id).push(data.subarray(element.content, element.end));
    at = element.end;
  }
  return {
    all: id => children.get(id) ?? [],
    data: id => children.get(id)?.[0] ?? null,
    integer(id, fallback = 0) {
      const own = this.data(id);
      return own ? number(own, 0, own.length) : fallback;
    },
    real(id, fallback = 0) {
      const own = this.data(id);
      return own?.length == 8
        ? viewOf(own).getFloat64(0)
        : own?.length == 4
          ? viewOf(own).getFloat32(0)
          : fallback;
    },
    text(id) {
      const own = this.data(id);
      return own ? String.fromCharCode(...own).replace(/\0+$/, "") : "";
    },
    child(id) {
      return childrenOf(this.data(id) ?? new Uint8Array(0));
    },
  };
}

// The level of VP9 is the first one that allows so many points.
const VP9_LEVELS = [
  [10, 36864],
  [11, 73728],
  [20, 122880],
  [21, 245760],
  [30, 552960],
  [31, 983040],
  [40, 2228224],
  [50, 8912896],
  [60, 35651584],
];

/** What VP9 only says at the start of its pictures. */
function describeVp9(frame, { width, height }) {
  const profile = ((frame[0] >> 5) & 1) | ((frame[0] >> 3) & 2);
  // Behind the profile, the type of the picture and three bytes: the depth,
  // the colours and the size
  const bits = number(frame, 0, Math.min(6, frame.length))
    .toString(2)
    .padStart(48, "0")
    .slice(profile == 3 ? 5 + 3 : 4 + 3 + 1);
  let at = 24;
  const depth = profile >= 2 ? (bits[at++] == "1" ? 12 : 10) : 8;
  const space = parseInt(bits.slice(at, at + 3), 2);
  const isFull = space != 7 && bits[at + 3] == "1";
  const [level] =
    VP9_LEVELS.find(([, points]) => width * height <= points) ??
    VP9_LEVELS.at(-1);
  // As numbers of the standard for colours: BT.601, BT.709, BT.2020
  const colours = { 1: 6, 2: 1, 5: 9 }[space] ?? 2;
  const matrix = { 1: 6, 2: 1, 5: 9 }[space] ?? 2;
  return u8(
    1,
    0,
    0,
    0,
    profile,
    level,
    (depth << 4) | (1 << 1) | isFull, // 1: colours at half of the points
    colours,
    colours == 9 ? 14 : colours,
    matrix,
    0,
    0
  );
}

/** The entry for 'stsd'. `frame` is the first picture or sound. */
function describe(
  { codec, setup, width, height, rate, channels, depth },
  frame
) {
  const size = { width, height };
  const sound = { channels, rate, depth };
  switch (codec) {
    case "V_VP9":
      return pictureEntry("vp09", size, box("vpcC", describeVp9(frame, size)));
    case "V_VP8":
      return pictureEntry(
        "vp08",
        size,
        box("vpcC", u8(1, 0, 0, 0, 0, 0, 0x82, 2, 2, 2, 0, 0))
      );
    case "V_AV1":
      assert(setup, "has no description of its pictures");
      return pictureEntry("av01", size, box("av1C", setup));
    case "A_OPUS": {
      assert(setup?.length >= 19, "has no description of its sound");
      const view = viewOf(setup);
      return soundEntry(
        "Opus",
        { ...sound, rate: 48000 },
        box(
          "dOps",
          u8(0, setup[9]),
          u16(view.getUint16(10, true)),
          u32(view.getUint32(12, true)),
          u16(view.getUint16(16, true)),
          setup.subarray(18)
        )
      );
    }
    case "A_FLAC":
      assert(setup?.length > 4, "has no description of its sound");
      return soundEntry(
        "fLaC",
        sound,
        box("dfLa", bytes(4, 0), setup.subarray(4))
      );
    default:
      throw new Unsupported(`has the format ${codec}`);
  }
}

function readTrack(data) {
  const element = childrenOf(data);
  const kind = KINDS[element.integer(0x83)];
  if (!kind) {
    return null;
  }
  for (const encoding of element.child(0x6d80).all(0x6240)) {
    if (childrenOf(encoding).integer(0x5033) == 1) {
      throw new Protected("has encrypted tracks");
    }
    throw new Unsupported("has compressed tracks");
  }
  const video = element.child(0xe0);
  const audio = element.child(0xe1);
  const width = video.integer(0xb0);
  const height = video.integer(0xba);
  const language = element.text(0x22b59c);
  const codec = element.text(0x86);
  const rate = Math.round(audio.real(0xb5, 8000));
  return {
    id: element.integer(0xd7),
    kind,
    timescale: kind == "video" ? 90000 : codec == "A_OPUS" ? 48000 : rate,
    codec,
    setup: element.data(0x63a2)?.slice() ?? null,
    width: width || null,
    height: height || null,
    channels: audio.integer(0x9f, 1),
    rate,
    language: /^[a-z]{3}$/.test(language) && language != "und" ? language : "",
    shift: -element.integer(0x56aa) / 1e9,
  };
}

export class WebmReader {
  tracks = new Map();
  #rest = new Uint8Array(0);
  #ahead = 0; // bytes that nobody needs, before the next element
  #unit = 0.001; // seconds
  #time = 0; // of the cluster
  #samples = new Map(); // track -> [{time, key, content}]

  static fits = data => data.length >= 4 && number(data, 0, 4) == EBML;

  read(data) {
    const skipped = Math.min(this.#ahead, data.length);
    this.#ahead -= skipped;
    data = data.subarray(skipped);
    data = this.#rest.length ? concat([this.#rest, data]) : data;
    let at = 0;
    while (at < data.length) {
      const element = elementAt(data, at);
      if (!element) {
        break;
      }
      if (element.id == SEGMENT || element.id == CLUSTER) {
        at = element.content; // Go inside.
        continue;
      }
      const { id, end } = element;
      assert(end < Infinity, "has an element without an end");
      if (end > data.length) {
        if (NEEDED.includes(id)) {
          assert(end - at <= MAX_WAITING, "has an element that is too large");
        } else {
          this.#ahead = end - data.length;
          at = data.length;
        }
        break;
      }
      this.#readElement(id, data.subarray(element.content, end));
      at = end;
    }
    this.#rest = data.slice(at);
    return this.#take();
  }

  flush = () => [];

  /** Forget an element that is incomplete. */
  restart() {
    this.#rest = new Uint8Array(0);
    this.#ahead = 0;
  }

  #readElement(id, data) {
    if (id == INFO) {
      this.#unit = childrenOf(data).integer(0x2ad7b1, 1_000_000) / 1e9;
    } else if (id == TRACKS) {
      this.tracks = new Map();
      for (const entry of childrenOf(data).all(0xae)) {
        const track = readTrack(entry);
        if (track) {
          this.tracks.set(track.id, track);
        }
      }
    } else if (id == CLUSTER_TIME) {
      this.#time = number(data, 0, data.length);
    } else if (id == SIMPLE_BLOCK) {
      this.#readBlock(data, null);
    } else if (id == BLOCK_GROUP) {
      const group = childrenOf(data);
      const block = group.data(BLOCK);
      if (block) {
        this.#readBlock(block, !group.data(REFERENCE));
      }
    }
  }

  #readBlock(data, key) {
    const { length, value } = readLong(data, 0) ?? {};
    const track = this.tracks.get(value);
    if (!track || data.length < length + 3) {
      return;
    }
    const flags = data[length + 2];
    if (flags & 0x06) {
      throw new Unsupported("has several pieces of sound in one block");
    }
    if (!this.#samples.has(track)) {
      this.#samples.set(track, []);
    }
    const time = this.#time + viewOf(data).getInt16(length);
    this.#samples.get(track).push({
      time: Math.round(time * this.#unit * track.timescale),
      key: key ?? !!(flags & 0x80),
      content: data.slice(length + 3),
    });
  }

  #take() {
    const runs = [];
    for (const [track, samples] of this.#samples) {
      const count = samples.length;
      const { length, [count - 1]: last, [count - 2]: other } = samples;
      if (other) {
        track.last = last.time - other.time;
      }
      track.entry ??= describe(track, samples[0].content);
      runs.push({
        track,
        entry: track.entry,
        times: Float64Array.from(samples, ({ time }) => time),
        offsets: new Int32Array(length),
        sizes: Uint32Array.from(samples, ({ content }) => content.length),
        keys: Uint8Array.from(samples, ({ key }) => key),
        last: track.last ?? 0,
        data: samples.map(({ content }) => content),
      });
    }
    this.#samples.clear();
    return runs;
  }
}
