/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Reads MPEG transport streams, the oldest format for the pieces of HLS. They
 * consist of small packets, and every packet belongs to one numbered stream.
 */

import {
  MAX_WAITING,
  Protected,
  Unsupported,
  assert,
  concat,
} from "./bytes.mjs";
import { PictureTrack } from "./pictures.mjs";
import { SoundTrack } from "./sound.mjs";

const PACKET = 188;
const SYNC = 0x47;
const CLOCK = 90000;
const WRAP = 2 ** 33; // The clock starts again after 26.5 hours.

const FORMATS = {
  0x03: "mp3",
  0x04: "mp3",
  0x0f: "aac",
  0x1b: "avc",
  0x24: "hevc",
  0x81: "ac3",
  0x87: "ac3",
};
// Descriptions of streams with a private type
const PRIVATE_FORMATS = { 0x6a: "ac3", 0x7a: "ac3" };
// The same formats, but encrypted
const PROTECTED = [0xc1, 0xc2, 0xcf, 0xdb];
// Pictures in formats that hardly any player knows in an MP4 file
const OTHER_PICTURES = [0x01, 0x02, 0x10, 0x33, 0x42, 0xd1, 0xea];

const isStart = (data, at) =>
  data[at] == SYNC && (at + PACKET >= data.length || data[at + PACKET] == SYNC);

export class TsReader {
  tracks = new Map();
  #streams = new Map(); // number -> {stream, parts}
  #tables = new Set(); // numbers of the packets with a list of streams
  #rest = new Uint8Array(0);
  #clock = null; // the last time that was read
  #kinds;

  /** `kinds` are the kinds of tracks that are wanted. */
  constructor(kinds) {
    this.#kinds = kinds;
  }

  static fits(data) {
    for (let at = 0; at < Math.min(PACKET, data.length); at++) {
      if (isStart(data, at) && isStart(data, at + PACKET)) {
        return true;
      }
    }
    return false;
  }

  /** ["video", "audio"], or null if the beginning of a piece doesn't say it. */
  static kindsOf(data) {
    const reader = new TsReader(["video", "audio"]);
    try {
      reader.read(data);
    } catch {
      return null; // It is protected, or in a format that nobody knows.
    }
    const streams = [...reader.#streams.values()];
    const kinds = streams.map(({ isPicture }) =>
      isPicture ? "video" : "audio"
    );
    return kinds.length ? [...new Set(kinds)] : null;
  }

  /** Pieces that follow each other are one stream: pictures can go across. */
  read(data) {
    data = this.#rest.length ? concat([this.#rest, data]) : data;
    let at = 0;
    while (at + PACKET <= data.length) {
      if (isStart(data, at)) {
        this.#readPacket(data.subarray(at, at + PACKET));
        at += PACKET;
      } else {
        at++;
      }
    }
    this.#rest = data.slice(at);
    return this.#take();
  }

  /** The last pictures and sounds, when nothing else comes. */
  flush() {
    this.#rest = new Uint8Array(0);
    for (const stream of this.#streams.values()) {
      this.#endPart(stream);
      stream.content.flush?.();
    }
    this.#clock = null;
    return this.#take();
  }

  #take() {
    const runs = [];
    for (const [number, { content }] of this.#streams) {
      const own = content.take();
      if (own.length) {
        this.tracks.set(number, own[0].track);
        runs.push(...own);
      }
    }
    return runs;
  }

  #readPacket(packet) {
    const isFirst = packet[1] & 0x40;
    const number = ((packet[1] & 0x1f) << 8) | packet[2];
    const hasContent = packet[3] & 0x10;
    const start = packet[3] & 0x20 ? 5 + packet[4] : 4;
    if (packet[1] & 0x80 || !hasContent || start >= PACKET) {
      return;
    }
    const stream = this.#streams.get(number);
    if (stream && packet[3] & 0xc0) {
      throw new Protected("has scrambled packets");
    }
    const content = packet.subarray(start);
    if (stream) {
      if (isFirst) {
        this.#endPart(stream);
        stream.parts = [];
        stream.size = 0;
      }
      stream.parts?.push(content);
      stream.size += content.length;
      assert(stream.size <= MAX_WAITING, "has a part that is too large");
    } else if (isFirst && number == 0) {
      this.#readPrograms(content.subarray(1 + content[0]));
    } else if (isFirst && this.#tables.has(number)) {
      this.#readStreams(content.subarray(1 + content[0]));
    }
  }

  #readPrograms(table) {
    const end = Math.min(
      3 + (((table[1] & 15) << 8) | table[2]) - 4,
      table.length
    );
    for (let at = 8; at + 4 <= end; at += 4) {
      const program = (table[at] << 8) | table[at + 1];
      if (program && !this.#tables.size) {
        this.#tables.add(((table[at + 2] & 0x1f) << 8) | table[at + 3]);
      }
    }
  }

  #readStreams(table) {
    if (table[0] != 2) {
      return;
    }
    const end = Math.min(
      3 + (((table[1] & 15) << 8) | table[2]) - 4,
      table.length
    );
    let at = 12 + (((table[10] & 15) << 8) | table[11]);
    const unknown = [];
    while (at + 5 <= end) {
      const type = table[at];
      const number = ((table[at + 1] & 0x1f) << 8) | table[at + 2];
      const next = at + 5 + (((table[at + 3] & 15) << 8) | table[at + 4]);
      if (PROTECTED.includes(type)) {
        throw new Protected("has encrypted streams");
      }
      let format = FORMATS[type];
      let language = "";
      for (
        let i = at + 5;
        i + 2 <= Math.min(next, end);
        i += 2 + table[i + 1]
      ) {
        if (type == 0x06) {
          format ??= PRIVATE_FORMATS[table[i]];
        }
        if (table[i] == 0x0a && table[i + 1] >= 3) {
          language = String.fromCharCode(...table.subarray(i + 2, i + 5));
        }
      }
      if (!format) {
        unknown.push(type);
      } else if (!this.#streams.has(number)) {
        const isPicture = format == "avc" || format == "hevc";
        const content = new (isPicture ? PictureTrack : SoundTrack)(
          format,
          number
        );
        if (/^[a-z]{3}$/.test(language) && language != "und") {
          content.track.language = language;
        }
        const stream = { content, isPicture, parts: null, size: 0 };
        this.#streams.set(number, stream);
      }
      at = next;
    }
    const isLost =
      this.#kinds.includes("video") &&
      ![...this.#streams.values()].some(({ isPicture }) => isPicture) &&
      unknown.some(type => OTHER_PICTURES.includes(type));
    if (isLost || (!this.#streams.size && unknown.length)) {
      throw new Unsupported(`has streams of type ${unknown.join(", ")}`);
    }
  }

  /**
   * A part ('PES') is usually one picture, or a few pieces of sound. It says
   * how long it is, but not always right, so that all its bytes count.
   */
  #endPart(stream) {
    const { parts, content, isPicture } = stream;
    stream.parts = null;
    if (!parts?.length) {
      return;
    }
    const data = concat(parts);
    if (data[0] || data[1] || data[2] != 1 || data.length < 9) {
      return;
    }
    if (data[6] & 0x30) {
      throw new Protected("has scrambled parts");
    }
    const body = data.subarray(9 + data[8]);
    const shown = data[7] & 0x80 ? this.#readTime(data, 9) : null;
    const decoded = (data[7] & 0xc0) == 0xc0 ? this.#readTime(data, 14) : shown;
    if (isPicture) {
      content.add(body, decoded, shown);
    } else {
      content.add(body, shown === null ? null : shown / CLOCK);
    }
  }

  #readTime(data, at) {
    let time =
      ((data[at] >> 1) & 7) * 2 ** 30 +
      ((data[at + 1] << 22) | ((data[at + 2] >> 1) << 15)) +
      ((data[at + 3] << 7) | (data[at + 4] >> 1));
    if (this.#clock !== null) {
      time += Math.round((this.#clock - time) / WRAP) * WRAP;
    }
    this.#clock = time;
    return time;
  }
}
