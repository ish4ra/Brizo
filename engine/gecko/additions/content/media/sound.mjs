/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Reads sound that comes without a table: AAC (ADTS), MP3 and Dolby Digital
 * (AC-3, E-AC-3). Every frame has a small header that describes it.
 */

import { BitReader, ascii, concat, u16, u32, u8, zeros } from "./bytes.mjs";
import { box } from "./mp4-writer.mjs";


/** The entry of a sound track for 'stsd'. */
export const soundEntry = (type, { channels, rate }, ...boxes) =>
  box(
    type,
    zeros(6),
    u16(1), // the data is in the same file
    zeros(8),
    u16(channels),
    u16(16),
    zeros(4),
    u32(rate < 0x10000 ? rate * 0x10000 : 0),
    ...boxes
  );

/** The box 'esds': `format` is 0x40 for AAC and 0x6b or 0x69 for MP3. */
function streamDescription(format, setup) {
  const part = (tag, ...contents) => {
    const data = concat(contents);
    return concat([u8(tag, data.length), data]);
  };
  return box(
    "esds",
    zeros(4),
    part(
      3,
      zeros(3),
      part(
        4,
        u8(format, 0x15),
        zeros(11), // size of the decoder's buffer, and bit rates: unknown
        ...(setup.length ? [part(5, setup)] : [])
      ),
      part(6, u8(2))
    )
  );
}

// --- AAC -----------------------------------------------------------------------

const AAC_RATES = [
  96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025,
  8000, 7350,
];

function readAac(data, at) {
  if (data.length - at < 7) {
    return null;
  }
  if (data[at] != 0xff || (data[at + 1] & 0xf6) != 0xf0) {
    return { length: 0 };
  }
  const header = data[at + 1] & 1 ? 7 : 9;
  const profile = data[at + 2] >> 6;
  const rateIndex = (data[at + 2] >> 2) & 15;
  const layout = ((data[at + 2] & 1) << 2) | (data[at + 3] >> 6);
  const length =
    ((data[at + 3] & 3) << 11) | (data[at + 4] << 3) | (data[at + 5] >> 5);
  const rate = AAC_RATES[rateIndex];
  if (!rate || length <= header) {
    return { length: 0 };
  }
  const channels = layout == 7 ? 8 : layout || 2;
  return {
    header,
    length,
    rate,
    samples: 1024,
    entry: () =>
      soundEntry(
        "mp4a",
        { channels, rate },
        streamDescription(
          0x40,
          u16(((profile + 1) << 11) | (rateIndex << 7) | (layout << 3))
        )
      ),
  };
}

// --- MP3 -----------------------------------------------------------------------

const MP3_RATES = [44100, 48000, 32000];
// In kbit/s, for version 1 and for the later ones, by layer
const MP3_BITS = [
  [
    [32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    [32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
  ],
  [
    [32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
    [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
    [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
  ],
];

function readMp3(data, at) {
  if (data.length - at < 4) {
    return null;
  }
  const version = (data[at + 1] >> 3) & 3; // 3: MPEG-1, 2: MPEG-2, 0: MPEG-2.5
  const layer = 4 - ((data[at + 1] >> 1) & 3);
  const bits = data[at + 2] >> 4;
  const rateIndex = (data[at + 2] >> 2) & 3;
  if (
    data[at] != 0xff ||
    (data[at + 1] & 0xe0) != 0xe0 ||
    version == 1 ||
    layer == 4 ||
    !bits ||
    bits == 15 ||
    rateIndex == 3
  ) {
    return { length: 0 };
  }
  const isFirst = version == 3;
  const rate = MP3_RATES[rateIndex] / [4, 0, 2, 1][version];
  const bitRate = MP3_BITS[isFirst ? 0 : 1][layer - 1][bits - 1] * 1000;
  const padding = (data[at + 2] >> 1) & 1;
  const samples = layer == 1 ? 384 : layer == 3 && !isFirst ? 576 : 1152;
  return {
    header: 0,
    length:
      layer == 1
        ? (Math.floor((12 * bitRate) / rate) + padding) * 4
        : Math.floor(((samples / 8) * bitRate) / rate) + padding,
    rate,
    samples,
    entry: () =>
      soundEntry(
        "mp4a",
        { channels: data[at + 3] >> 6 == 3 ? 1 : 2, rate },
        streamDescription(isFirst ? 0x6b : 0x69, zeros(0))
      ),
  };
}

// --- AC-3 and E-AC-3 -------------------------------------------------------------

const AC3_RATES = [48000, 44100, 32000];
const AC3_CHANNELS = [2, 1, 2, 3, 3, 4, 4, 5];
const AC3_BITS = [
  32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384, 448, 512,
  576, 640,
];

function readAc3(data, at) {
  if (data.length - at < 8) {
    return null;
  }
  if (data[at] != 0x0b || data[at + 1] != 0x77) {
    return { length: 0 };
  }
  const version = data[at + 5] >> 3;
  return (version > 10 ? readEnhancedAc3 : readPlainAc3)(
    data.subarray(at),
    version
  );
}

function readPlainAc3(data, version) {
  const rateCode = data[4] >> 6;
  const sizeCode = data[4] & 63;
  const bitRate = AC3_BITS[sizeCode >> 1];
  const rate = AC3_RATES[rateCode];
  if (!rate || !bitRate) {
    return { length: 0 };
  }
  // Words of two bytes in 1536 samples; 44.1 kHz needs a filler now and then.
  const words =
    rateCode == 1
      ? Math.floor((320 * bitRate) / 147) + (sizeCode & 1)
      : rateCode == 2
        ? bitRate * 3
        : bitRate * 2;
  const bits = new BitReader(data.subarray(5));
  bits.skip(5);
  const mode = bits.read(3);
  const layout = bits.read(3);
  bits.skip(layout & 1 && layout != 1 ? 2 : 0);
  bits.skip(layout & 4 ? 2 : 0);
  bits.skip(layout == 2 ? 2 : 0);
  const bass = bits.read(1);
  return {
    header: 0,
    length: words * 2,
    rate,
    samples: 1536,
    entry: () =>
      soundEntry(
        "ac-3",
        { channels: AC3_CHANNELS[layout] + bass, rate },
        box(
          "dac3",
          u8(
            (rateCode << 6) | (version << 1) | (mode >> 2),
            ((mode & 3) << 6) |
              (layout << 3) |
              (bass << 2) |
              (sizeCode >> 1 >> 3),
            ((sizeCode >> 1) & 7) << 5
          )
        )
      ),
  };
}

function readEnhancedAc3(data, version) {
  const type = data[2] >> 6;
  const length = ((((data[2] & 7) << 8) | data[3]) + 1) * 2;
  const rateCode = data[4] >> 6;
  const isSlow = rateCode == 3;
  const rate = isSlow
    ? AC3_RATES[(data[4] >> 4) & 3] / 2
    : AC3_RATES[rateCode];
  if (type == 3 || !rate) {
    return { length: 0 };
  }
  const blocks = isSlow ? 6 : [1, 2, 3, 6][(data[4] >> 4) & 3];
  const layout = (data[4] >> 1) & 7;
  const bass = data[4] & 1;
  const samples = blocks * 256;
  return {
    header: 0,
    length,
    rate,
    samples,
    // More channels for the frame before it
    isExtension: type == 1,
    entry: () =>
      soundEntry(
        "ec-3",
        { channels: AC3_CHANNELS[layout] + bass, rate },
        box(
          "dec3",
          u16(Math.min(8191, Math.round((length * 8 * rate) / samples / 1000)) << 3),
          u8(
            (rateCode << 6) | (version << 1),
            (layout << 1) | bass,
            0
          )
        )
      ),
  };
}

// ---------------------------------------------------------------------------------

export const SOUNDS = { aac: readAac, mp3: readMp3, ac3: readAc3 };

/** Collects the frames of one track, and gives them back as runs. */
export class SoundTrack {
  #read;
  #rest = new Uint8Array(0);
  #frames = [];
  #runs = [];
  #time = null; // of the next frame, in samples
  #start = 0;
  #samples = 0; // in each frame

  constructor(format, id) {
    this.#read = SOUNDS[format];
    this.track = { id, kind: "audio", timescale: 0, language: "", shift: 0 };
  }

  /** Add bytes. `seconds` is when the first frame in them begins, if known. */
  add(data, seconds = null) {
    const before = this.#rest.length;
    data = before ? concat([this.#rest, data]) : data;
    let at = 0;
    while (at < data.length) {
      const frame = this.#read(data, at);
      if (!frame) {
        break;
      }
      if (!frame.length) {
        at++; // Look for the next header.
        continue;
      }
      if (at + frame.length > data.length) {
        break;
      }
      if (seconds !== null && at >= before) {
        this.#setTime(seconds * frame.rate, frame);
        seconds = null;
      }
      this.#push(data.subarray(at + frame.header, at + frame.length), frame);
      at += frame.length;
    }
    this.#rest = data.slice(at);
  }

  /** Small differences come from rounding. A real gap begins a new run. */
  #setTime(time, { samples }) {
    if (this.#time === null || Math.abs(time - this.#time) > samples) {
      this.#end();
      this.#time = Math.round(time);
    }
  }

  #push(content, frame) {
    if (frame.isExtension && this.#frames.length) {
      this.#frames.push(concat([this.#frames.pop(), content]));
      return;
    }
    const { rate, samples } = frame;
    if (rate != this.track.timescale || !this.entry) {
      this.#end();
      if (this.track.timescale && this.#time !== null) {
        this.#time = Math.round((this.#time * rate) / this.track.timescale);
      }
      this.track = { ...this.track, timescale: rate };
      this.entry = frame.entry();
    }
    if (!this.#frames.length) {
      this.#time ??= 0;
      this.#start = this.#time;
      this.#samples = samples;
    }
    this.#frames.push(content);
    this.#time += samples;
  }

  #end() {
    const frames = this.#frames;
    if (!frames.length) {
      return;
    }
    const count = frames.length;
    this.#runs.push({
      track: this.track,
      entry: this.entry,
      times: Float64Array.from(
        { length: count },
        (_, i) => this.#start + i * this.#samples
      ),
      offsets: new Int32Array(count),
      sizes: Uint32Array.from(frames, ({ length }) => length),
      keys: new Uint8Array(count).fill(1),
      last: this.#samples,
      data: frames,
    });
    this.#frames = [];
  }

  /** The runs so far. */
  take() {
    this.#end();
    return this.#runs.splice(0);
  }

  /** Forget the beginning of a frame that never came to its end. */
  reset() {
    this.#rest = new Uint8Array(0);
  }
}

/**
 * The marks in front of a file with sound: ID3. HLS uses them to say when the
 * piece begins. Returns {length, seconds}.
 */
export function readMarks(data) {
  let length = 0;
  let seconds = null;
  while (
    data.length - length > 10 &&
    String.fromCharCode(...data.subarray(length, length + 3)) == "ID3"
  ) {
    const size = data
      .subarray(length + 6, length + 10)
      .reduce((sum, byte) => sum * 128 + (byte & 127), 0);
    const tag = data.subarray(length, length + 10 + size);
    const name = ascii("com.apple.streaming.transportStreamTimestamp\0");
    const at = tag.findIndex((_, i) =>
      name.every((byte, j) => tag[i + j] == byte)
    );
    if (at >= 0 && at + name.length + 8 <= tag.length) {
      const time = tag.subarray(at + name.length, at + name.length + 8);
      seconds =
        time.reduce((sum, byte) => sum * 256 + byte, 0) % 2 ** 33 / 90000;
    }
    length += 10 + size;
  }
  return { length, seconds };
}

/** Pieces of a stream, or a whole file, with nothing but sound in them. */
export class SoundReader {
  tracks = new Map();
  #sound = null;

  static formatOf(data) {
    const rest = data.subarray(readMarks(data).length);
    return (
      Object.keys(SOUNDS).find(format => {
        // Two frames in a row are no coincidence.
        const first = SOUNDS[format](rest, 0);
        return (
          first?.length &&
          (first.length >= rest.length ||
            SOUNDS[format](rest, first.length)?.length !== 0)
        );
      }) ?? null
    );
  }

  static fits = data => !!SoundReader.formatOf(data);

  read(data) {
    const { length, seconds } = readMarks(data);
    this.#sound ??= new SoundTrack(SoundReader.formatOf(data), 1);
    this.#sound.reset();
    this.#sound.add(data.subarray(length), seconds);
    const runs = this.#sound.take();
    if (runs.length) {
      this.tracks.set(1, runs[0].track);
    }
    return runs;
  }

  flush = () => [];
}
