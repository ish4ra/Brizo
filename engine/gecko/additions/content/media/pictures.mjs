/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Reads H.264 and H.265 pictures from a stream without a table. They are a
 * list of units, each behind the bytes 0, 0, 1. Some of the units describe
 * the pictures: the parameter sets.
 */

import {
  BitReader,
  MAX_WAITING,
  assert,
  concat,
  isEqual,
  u16,
  u32,
  u8,
  zeros,
} from "./bytes.mjs";
import { box } from "./mp4-writer.mjs";

/** The entry of a video track for 'stsd'. */
export const pictureEntry = (type, { width, height }, ...boxes) =>
  box(
    type,
    zeros(6),
    u16(1), // the data is in the same file
    zeros(16),
    u16(width),
    u16(height),
    u32(0x480000), // 72 dpi
    u32(0x480000),
    zeros(4),
    u16(1), // picture in each sample
    zeros(32), // name of the program
    u16(24), // colours
    u16(0xffff),
    ...boxes
  );

/** Pictures can have points that are not square. */
const shapeBoxes = ([across, down]) =>
  across == down ? [] : [box("pasp", u32(across), u32(down))];

/** Where the first unit begins, or the length if none begins. */
function findUnit(data) {
  for (let i = 0; i + 2 < data.length; i++) {
    if (data[i + 2] > 1) {
      i += 2;
    } else if (data[i] == 0 && data[i + 1] == 0 && data[i + 2] == 1) {
      return i;
    }
  }
  return data.length;
}

/** The units of a picture, without the bytes between them. */
export function splitUnits(data) {
  const units = [];
  let start = -1;
  for (let i = 0; i + 2 < data.length; i++) {
    if (data[i + 2] > 1) {
      i += 2;
    } else if (data[i] == 0 && data[i + 1] == 0 && data[i + 2] == 1) {
      if (start >= 0) {
        units.push(data.subarray(start, i));
      }
      start = i + 3;
      i += 2;
    }
  }
  if (start >= 0) {
    units.push(data.subarray(start));
  }
  // Zeros at the end belong to the space between the units.
  return units
    .map(unit => {
      let end = unit.length;
      while (end && !unit[end - 1]) {
        end--;
      }
      return unit.subarray(0, end);
    })
    .filter(({ length }) => length);
}

/** Inside a unit, 0, 0, 3 stands for 0, 0. */
function unescape(unit) {
  const data = [];
  let zeroBytes = 0;
  for (const byte of unit) {
    if (zeroBytes >= 2 && byte == 3) {
      zeroBytes = 0;
      continue;
    }
    zeroBytes = byte ? 0 : zeroBytes + 1;
    data.push(byte);
  }
  return Uint8Array.from(data);
}

const ASPECTS = [
  [1, 1],
  [1, 1],
  [12, 11],
  [10, 11],
  [16, 11],
  [40, 33],
  [24, 11],
  [20, 11],
  [32, 11],
  [80, 33],
  [18, 11],
  [15, 11],
  [64, 33],
  [160, 99],
  [4, 3],
  [3, 2],
  [2, 1],
];

function readAspect(bits) {
  if (!bits.read(1) || !bits.read(1)) {
    return ASPECTS[0];
  }
  const index = bits.read(8);
  const aspect = index == 255 ? [bits.read(16), bits.read(16)] : ASPECTS[index];
  return aspect?.every(value => value) ? aspect : ASPECTS[0];
}

// --- H.264 -------------------------------------------------------------------

const DETAILED = [100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134];

function readAvcSize(unit) {
  const data = unescape(unit);
  const bits = new BitReader(data.subarray(4));
  bits.readUnsigned(); // its number
  let chroma = 1;
  let depths = [0, 0];
  if (DETAILED.includes(data[1])) {
    chroma = bits.readUnsigned();
    bits.skip(chroma == 3 ? 1 : 0);
    depths = [bits.readUnsigned(), bits.readUnsigned()];
    bits.skip(1);
    if (bits.read(1)) {
      for (let i = 0; i < (chroma == 3 ? 12 : 8); i++) {
        if (bits.read(1)) {
          let last = 8;
          let next = 8;
          for (let j = 0; j < (i < 6 ? 16 : 64); j++) {
            next = next && (last + bits.readSigned() + 256) % 256;
            last = next || last;
          }
        }
      }
    }
  }
  bits.readUnsigned();
  const order = bits.readUnsigned();
  if (order == 0) {
    bits.readUnsigned();
  } else if (order == 1) {
    bits.skip(1);
    bits.readSigned();
    bits.readSigned();
    for (let left = bits.readUnsigned(); left > 0; left--) {
      bits.readSigned();
    }
  }
  bits.readUnsigned();
  bits.skip(1);
  const columns = bits.readUnsigned() + 1;
  const rows = bits.readUnsigned() + 1;
  const fields = bits.read(1) ? 1 : 2; // 2: a picture in two halves
  bits.skip(fields == 2 ? 1 : 0);
  bits.skip(1);
  const [left, right, top, bottom] = bits.read(1)
    ? [0, 0, 0, 0].map(() => bits.readUnsigned())
    : [0, 0, 0, 0];
  const across = chroma == 1 || chroma == 2 ? 2 : 1;
  const down = (chroma == 1 ? 2 : 1) * fields;
  return {
    width: columns * 16 - (left + right) * across,
    height: rows * 16 * fields - (top + bottom) * down,
    aspect: readAspect(bits),
    chroma,
    depths,
  };
}

function avcEntry([sps, pps]) {
  const size = readAvcSize(sps[0]);
  const list = units => units.flatMap(unit => [u16(unit.length), unit]);
  return {
    ...size,
    entry: pictureEntry(
      "avc1",
      size,
      box(
        "avcC",
        u8(1),
        sps[0].subarray(1, 4),
        u8(0xff, 0xe0 | sps.length),
        ...list(sps),
        u8(pps.length),
        ...list(pps),
        ...(DETAILED.includes(sps[0][1])
          ? [
              u8(
                0xfc | size.chroma,
                0xf8 | size.depths[0],
                0xf8 | size.depths[1],
                0
              ),
            ]
          : [])
      ),
      ...shapeBoxes(size.aspect)
    ),
  };
}

/** Whether a picture was made without others: slices of type I. */
function isAloneAvc(unit) {
  const bits = new BitReader(unescape(unit.subarray(1, 12)));
  bits.readUnsigned();
  return [2, 4, 7, 9].includes(bits.readUnsigned());
}

const AVC = {
  typeOf: unit => unit[0] & 31,
  sets: [7, 8],
  separator: 9,
  filler: 12,
  isPicture: type => type >= 1 && type <= 5,
  isKey: (type, unit, hasSets) =>
    type == 5 || (type == 1 && hasSets && isAloneAvc(unit)),
  describe: avcEntry,
};

// --- H.265 -------------------------------------------------------------------

function readHevcSize(unit) {
  const data = unescape(unit);
  const bits = new BitReader(data.subarray(2));
  bits.skip(4);
  const layers = bits.read(3);
  const nesting = bits.read(1);
  const profile = data.subarray(3, 15); // the 12 bytes that hvcC needs as well
  bits.skip(96);
  const has = Array.from({ length: layers }, () => [
    bits.read(1),
    bits.read(1),
  ]);
  bits.skip(layers ? (8 - layers) * 2 : 0);
  for (const [hasProfile, hasLevel] of has) {
    bits.skip((hasProfile ? 88 : 0) + (hasLevel ? 8 : 0));
  }
  bits.readUnsigned(); // its number
  const chroma = bits.readUnsigned();
  bits.skip(chroma == 3 ? 1 : 0);
  const width = bits.readUnsigned();
  const height = bits.readUnsigned();
  const [left, right, top, bottom] = bits.read(1)
    ? [0, 0, 0, 0].map(() => bits.readUnsigned())
    : [0, 0, 0, 0];
  return {
    width: width - (left + right) * (chroma == 1 || chroma == 2 ? 2 : 1),
    height: height - (top + bottom) * (chroma == 1 ? 2 : 1),
    aspect: ASPECTS[0],
    chroma,
    depths: [bits.readUnsigned(), bits.readUnsigned()],
    layers: layers + 1,
    nesting,
    profile,
  };
}

function hevcEntry(sets) {
  const size = readHevcSize(sets[1][0]);
  return {
    ...size,
    entry: pictureEntry(
      "hvc1",
      size,
      box(
        "hvcC",
        u8(1),
        size.profile,
        u8(
          0xf0,
          0,
          0xfc,
          0xfc | size.chroma,
          0xf8 | size.depths[0],
          0xf8 | size.depths[1],
          0,
          0,
          (size.layers << 3) | (size.nesting << 2) | 3,
          sets.length
        ),
        ...sets.flatMap((units, i) => [
          u8(0x80 | HEVC.sets[i]),
          u16(units.length),
          ...units.flatMap(unit => [u16(unit.length), unit]),
        ])
      )
    ),
  };
}

const HEVC = {
  typeOf: unit => (unit[0] >> 1) & 63,
  sets: [32, 33, 34],
  separator: 35,
  filler: 38,
  isPicture: type => type < 32,
  isKey: type => type >= 16 && type <= 21,
  describe: hevcEntry,
};

// -----------------------------------------------------------------------------

export const PICTURES = { avc: AVC, hevc: HEVC };

/** Collects the pictures of one track, and gives them back as runs. */
export class PictureTrack {
  #rules;
  #sets; // for each kind of parameter set, the units that are in use
  #open = null; // the last part: {bytes, size, decoded, shown}
  #samples = [];
  #runs = [];
  #last = 0;

  constructor(format, id) {
    this.#rules = PICTURES[format];
    this.#sets = this.#rules.sets.map(() => []);
    this.track = {
      id,
      kind: "video",
      timescale: 90000,
      language: "",
      shift: 0,
    };
  }

  /**
   * Add the next part of the stream. The times count in 1/90000 seconds and
   * belong to the first picture that begins in it. The bytes before that, and
   * a part without times, are the end of the picture before.
   */
  add(data, decoded, shown) {
    const start = shown === null ? data.length : findUnit(data);
    if (this.#open) {
      this.#open.bytes.push(data.subarray(0, start));
      this.#open.size += start;
      assert(this.#open.size <= MAX_WAITING, "has a picture that is too large");
    }
    if (start < data.length) {
      this.#endPart(decoded);
      const size = data.length - start;
      this.#open = { bytes: [data.subarray(start)], size, decoded, shown };
    }
  }

  /** Nearly every part has one picture. Separators stand between several. */
  #endPart(next = null) {
    if (!this.#open) {
      return;
    }
    const { typeOf, separator, isPicture } = this.#rules;
    const { bytes, decoded, shown } = this.#open;
    this.#open = null;
    const pictures = [[]];
    let isDone = false;
    for (const unit of splitUnits(concat(bytes))) {
      const type = typeOf(unit);
      if (type == separator && isDone) {
        pictures.push([]);
        isDone = false;
      }
      isDone ||= isPicture(type);
      pictures.at(-1).push(unit);
    }
    const length =
      next === null ? this.#last : (next - decoded) / pictures.length;
    pictures.forEach((units, i) => {
      const later = i ? Math.round(i * length) : 0;
      this.#addPicture(units, decoded + later, shown + later);
    });
  }

  #addPicture(units, decoded, shown) {
    const { typeOf, sets, separator, filler, isPicture, isKey } = this.#rules;
    const kept = [];
    const found = sets.map(() => []);
    let hasPicture = false;
    let key = false;
    for (const unit of units) {
      const type = typeOf(unit);
      if (type == separator || type == filler) {
        continue;
      }
      const kind = sets.indexOf(type);
      if (kind >= 0) {
        found[kind].push(unit);
      } else if (isPicture(type)) {
        key ||= isKey(type, unit, !!found[1].length);
        hasPicture = true;
      }
      kept.push(u32(unit.length), unit);
    }
    this.#update(found);
    if (!hasPicture || !this.entry) {
      return; // Nothing can be shown before the first description.
    }
    const content = concat(kept);
    const previous = this.#samples.at(-1);
    if (previous) {
      this.#last = decoded - previous.decoded;
    }
    this.#samples.push({ content, decoded, shown, key });
  }

  /** A new description begins a new run. */
  #update(found) {
    let changed = false;
    found.forEach((units, kind) => {
      const isNew = unit => !this.#sets[kind].some(own => isEqual(own, unit));
      if (units.length && units.some(isNew)) {
        this.#sets[kind] = units.filter(
          (unit, i) => units.findIndex(other => isEqual(other, unit)) == i
        );
        changed = true;
      }
    });
    if (!changed || !this.#sets.every(({ length }) => length)) {
      return;
    }
    this.#end();
    const { entry, width, height, aspect } = this.#rules.describe(this.#sets);
    this.entry = entry;
    this.track = {
      ...this.track,
      width: Math.round((width * aspect[0]) / aspect[1]),
      height,
    };
  }

  #end() {
    const samples = this.#samples;
    if (!samples.length) {
      return;
    }
    this.#samples = [];
    this.#runs.push({
      track: this.track,
      entry: this.entry,
      times: Float64Array.from(samples, ({ decoded }) => decoded),
      offsets: Int32Array.from(samples, s => s.shown - s.decoded),
      sizes: Uint32Array.from(samples, ({ content }) => content.length),
      keys: Uint8Array.from(samples, ({ key }) => key),
      last: this.#last > 0 ? this.#last : 3000,
      data: samples.map(({ content }) => content),
    });
  }

  /** The runs so far. */
  take() {
    this.#end();
    return this.#runs.splice(0);
  }

  /** Nothing comes after the last part. */
  flush() {
    this.#endPart();
  }
}
