/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** Numbers and texts in media files. The first byte of a number counts most. */

/**
 * Most parts of a file have to be complete before they can be read. More than
 * this never waits in the memory, whatever a file says about its parts.
 */
export const MAX_WAITING = 512 * 1024 ** 2; // bytes

/** The file is broken, or cut off. */
export class Damaged extends Error {
  name = "Damaged";
}

/** The file is fine, but this program can't put it into another one. */
export class Unsupported extends Error {
  name = "Unsupported";
}

/** The content is encrypted. */
export class Protected extends Error {
  name = "Protected";
}

/** There are no pictures, or no sound. The message is the kind of the track. */
export class Missing extends Error {
  name = "Missing";
}

export function assert(condition, what) {
  if (!condition) {
    throw new Damaged(what);
  }
}

export const viewOf = ({ buffer, byteOffset, byteLength }) =>
  new DataView(buffer, byteOffset, byteLength);

export const sizeOf = parts =>
  parts.reduce((sum, { length }) => sum + length, 0);

export function concat(parts) {
  if (parts.length == 1) {
    return parts[0];
  }
  const all = new Uint8Array(sizeOf(parts));
  let position = 0;
  for (const part of parts) {
    all.set(part, position);
    position += part.length;
  }
  return all;
}

export const isEqual = (a, b) =>
  a === b || (a.length == b.length && a.every((byte, i) => byte == b[i]));

export const letters = (data, start, length = 4) =>
  String.fromCharCode(...data.subarray(start, start + length));

export const ascii = text =>
  Uint8Array.from(text, letter => letter.charCodeAt(0));

export function number(data, start, length) {
  assert(start + length <= data.length, "ends inside a number");
  let value = 0;
  for (let i = start; i < start + length; i++) {
    value = value * 256 + data[i];
  }
  return value;
}

/** A number as `length` bytes. */
export function bytes(length, value) {
  const data = new Uint8Array(length);
  for (let i = length - 1; i >= 0; i--) {
    data[i] = value % 256;
    value = Math.floor(value / 256);
  }
  return data;
}

export const u8 = (...values) => Uint8Array.from(values);
export const u16 = value => bytes(2, value);
export const u32 = value => bytes(4, value);
export const u64 = value => bytes(8, value);
export const zeros = length => new Uint8Array(length);

/** Reads single bits, and the numbers without a fixed length in H.264. */
export class BitReader {
  #data;
  #position = 0; // in bits

  constructor(data) {
    this.#data = data;
  }

  read(count) {
    let value = 0;
    for (; count > 0; count--) {
      const byte = this.#data[this.#position >> 3];
      assert(byte !== undefined, "ends inside its description");
      value = value * 2 + ((byte >> (7 - (this.#position & 7))) & 1);
      this.#position++;
    }
    return value;
  }

  skip(count) {
    this.#position += count;
  }

  /** Exp-Golomb code, unsigned */
  readUnsigned() {
    let zeroBits = 0;
    while (!this.read(1)) {
      assert(++zeroBits <= 32, "has a number that is too long");
    }
    return 2 ** zeroBits - 1 + this.read(zeroBits);
  }

  /** Exp-Golomb code, signed */
  readSigned() {
    const value = this.readUnsigned();
    return value % 2 ? (value + 1) / 2 : -value / 2;
  }
}
