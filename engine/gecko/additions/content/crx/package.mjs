/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Reads Chrome extension packages (CRX3), checks them before anything uses
 * them, and writes add-on packages (XPI). The rules are those of
 * features/crx-bridge/crx3.py, where they are explained. A test compares both.
 */

export const MAX_PACKAGE_SIZE = 512 * 1024 ** 2;
export const MAX_UNPACKED_SIZE = 1024 ** 3;
export const MAX_READ_SIZE = 64 * 1024 ** 2; // one file that is searched as a whole
export const MAX_FILES = 50_000;

const STORED = 0;
const DEFLATED = 8;

/** This file can't be used. The text is written for the user. */
export class PackageError extends Error {}

const refuse = message => {
  throw new PackageError(message);
};

/** @see quoted() in crx3.py */
export const quoted = name =>
  JSON.stringify(name).replace(
    /[\x7f-\x9f]/g,
    letter => `\\u00${letter.charCodeAt().toString(16)}`
  );

function join(parts) {
  const size = parts.reduce((sum, part) => sum + part.length, 0);
  const result = new Uint8Array(size);
  let position = 0;
  for (const part of parts) {
    result.set(part, position);
    position += part.length;
  }
  return result;
}

const hex = data =>
  Array.from(data, byte => byte.toString(16).padStart(2, "0")).join("");

const sha256 = async data =>
  hex(new Uint8Array(await crypto.subtle.digest("SHA-256", data)));

const viewOf = data =>
  new DataView(data.buffer, data.byteOffset, data.byteLength);

/** Refuse a package that is too large to be opened. */
export function checkPackageSize(size) {
  if (size > MAX_PACKAGE_SIZE) {
    refuse(`The package is larger than ${MAX_PACKAGE_SIZE / 1024 ** 2} MiB.`);
  }
}

/** Check a package and open its archive. */
export async function openPackage(data) {
  checkPackageSize(data.length);
  const start = new TextDecoder("latin1").decode(data.subarray(0, 4));
  if (start != "Cr24") {
    refuse("This is not a Chrome extension package (.crx).");
  }
  if (data.length < 12) {
    refuse("The package is cut off.");
  }
  const version = viewOf(data).getUint32(4, true);
  if (version != 3) {
    refuse(
      `The package uses format version ${version}. Only version 3 is ` +
        "supported; Chrome stopped accepting version 2 in 2019."
    );
  }
  const headerSize = viewOf(data).getUint32(8, true);
  if (headerSize > data.length - 12) {
    refuse("The package is cut off.");
  }
  const archive = data.subarray(12 + headerSize);
  const { extensionId, signers } = await checkSignatures(
    data.subarray(12, 12 + headerSize),
    archive
  );
  return { extensionId, signers, archive: new Archive(archive) };
}

// Header and signatures

async function checkSignatures(header, archive) {
  const fields = [...protobufFields(header)];
  const signed = new Map(fields).get(10000n) ?? new Uint8Array();
  const id = new Map(protobufFields(signed)).get(1n) ?? new Uint8Array();
  if (id.length != 16) {
    refuse("The package doesn't say which extension it is.");
  }

  const size = new Uint8Array(4);
  viewOf(size).setUint32(0, signed.length, true);
  const prefix = new TextEncoder().encode("CRX3 SignedData\0");
  const content = join([prefix, size, signed, archive]);
  const digest = await sha256(content);
  const signers = [];
  for (const [number, value] of fields) {
    const isValid = { 2: rsaSignatureIsValid, 3: ecdsaSignatureIsValid }[
      number
    ];
    if (!isValid) {
      continue;
    }
    const proof = new Map(protobufFields(value));
    const key = proof.get(1n) ?? new Uint8Array();
    const signature = proof.get(2n) ?? new Uint8Array();
    if (!(await isValid(key, signature, { content, digest }))) {
      refuse(
        "A signature of the package is invalid. The file is damaged or was changed."
      );
    }
    signers.push(await sha256(key));
  }
  if (!signers.some(signer => signer.startsWith(hex(id)))) {
    refuse(
      "The package isn't signed with the key that its extension ID belongs to."
    );
  }
  // Chrome writes the 32 hexadecimal digits of an ID as the letters a to p.
  const extensionId = hex(id).replace(
    /./g,
    digit => "abcdefghijklmnop"[parseInt(digit, 16)]
  );
  return { extensionId, signers };
}

/** [number, value] of each length-delimited field. The header's fields all are. */
function* protobufFields(message) {
  let position = 0;
  const readNumber = () => {
    let value = 0n;
    for (let shift = 0n; shift < 70n; shift += 7n) {
      if (position >= message.length) {
        refuse("The package header is cut off.");
      }
      const byte = message[position++];
      value |= BigInt(byte & 0x7f) << shift;
      if (byte < 0x80) {
        return value;
      }
    }
    return refuse("The package header is damaged.");
  };

  while (position < message.length) {
    const tag = readNumber();
    const field = tag >> 3n;
    const type = Number(tag & 7n);
    if (!field || ![0, 1, 2, 5].includes(type)) {
      refuse("The package header is damaged.");
    }
    if (type == 0) {
      readNumber();
      continue;
    }
    const size = type == 2 ? readNumber() : { 1: 8n, 5: 4n }[type];
    if (size > message.length - position) {
      refuse("The package header is cut off.");
    }
    const value = message.subarray(position, position + Number(size));
    position += Number(size);
    if (type == 2) {
      yield [field, value];
    }
  }
}

/** Split the first element off DER data: [its content, the rest]. */
function der(data, tag) {
  let size = data[1] ?? 0;
  let start = 2;
  if (size >= 0x80) {
    start += size & 0x7f;
    size = data.subarray(2, start).reduce((sum, byte) => sum * 256 + byte, 0);
  }
  if (data[0] != tag || size > data.length - start) {
    refuse("A key or signature in the package is damaged.");
  }
  return [data.subarray(start, start + size), data.subarray(start + size)];
}

const RSA = "06092a864886f70d0101010500";
const ECDSA_P256 = "06072a8648ce3d020106082a8648ce3d030107";

/** The key inside an X.509 SubjectPublicKeyInfo block. */
function publicKey(key, algorithm) {
  const [content, rest] = der(key, 0x30);
  const [identifier, more] = der(content, 0x30);
  const [bits, end] = der(more, 0x03);
  if (
    rest.length ||
    end.length ||
    hex(identifier) != algorithm ||
    bits[0] !== 0
  ) {
    refuse("The package uses a kind of key that isn't allowed.");
  }
  return bits.subarray(1);
}

/** Two positive numbers, without the zeros in front. */
function twoNumbers(sequence) {
  const [content, rest] = der(sequence, 0x30);
  const [first, more] = der(content, 0x02);
  const [second, end] = der(more, 0x02);
  if (rest.length || end.length) {
    refuse("A key or signature in the package is damaged.");
  }
  return [first, second].map(number => {
    const start = number.findIndex(byte => byte);
    return number.subarray(start < 0 ? number.length : start);
  });
}

const toNumber = data => BigInt(`0x0${hex(data)}`);

// What a signature with SHA-256 contains in front of the digest (PKCS#1 v1.5)
const SHA256_INFO = "3031300d060960864801650304020105000420";

/**
 * This is only arithmetic with public numbers. The browser's own check refuses
 * keys with 1,024 bits, and many older extensions have such a key.
 */
function rsaSignatureIsValid(key, signature, { digest }) {
  const [modulus, exponent] = twoNumbers(publicKey(key, RSA));
  const bits = modulus.length * 8 - Math.clz32(modulus[0]) + 24;
  if (
    !(bits >= 1024 && bits <= 8192) ||
    exponent.length > 5 ||
    signature.length != modulus.length
  ) {
    return false;
  }
  const divisor = toNumber(modulus);
  let power = toNumber(exponent);
  let base = toNumber(signature);
  if (power < 3n || power >= 2n ** 33n || !(power & 1n) || base >= divisor) {
    return false;
  }
  let result = 1n;
  for (; power; power >>= 1n) {
    if (power & 1n) {
      result = (result * base) % divisor;
    }
    base = (base * base) % divisor;
  }
  const end = `00${SHA256_INFO}${digest}`;
  const padding = "ff".repeat(modulus.length - 2 - end.length / 2);
  return result == BigInt(`0x0001${padding}${end}`);
}

async function ecdsaSignatureIsValid(key, signature, { content }) {
  const point = publicKey(key, ECDSA_P256);
  const numbers = twoNumbers(signature);
  if (
    point.length != 65 ||
    point[0] != 4 ||
    numbers.some(({ length }) => !length || length > 32)
  ) {
    return false;
  }
  // WebCrypto wants both numbers with 32 bytes each.
  const pair = new Uint8Array(64);
  pair.set(numbers[0], 32 - numbers[0].length);
  pair.set(numbers[1], 64 - numbers[1].length);
  const algorithm = { name: "ECDSA", namedCurve: "P-256", hash: "SHA-256" };
  try {
    const imported = await crypto.subtle.importKey(
      "spki",
      key,
      algorithm,
      false,
      ["verify"]
    );
    return await crypto.subtle.verify(algorithm, imported, pair, content);
  } catch {
    return false; // The key is no point of the curve.
  }
}

// Archives

const WINDOWS_DEVICE = /^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)/i;

/**
 * Refuse a file name that could end up anywhere but inside the target folder.
 * The rules are those of all systems at once.
 */
export function checkName(name) {
  if (
    /[\\:\0-\x1f\x7f-\x9f]/.test(name) ||
    name
      .split("/")
      .some(part => !part || /[. ]$/.test(part) || WINDOWS_DEVICE.test(part))
  ) {
    refuse(
      `The package contains a file with a forbidden name: ${quoted(name)}`
    );
  }
}

/** Refuse too many files, or files that need too much space. */
export function checkSizes(sizes) {
  if (sizes.length > MAX_FILES) {
    refuse(`The package contains more than ${MAX_FILES} files.`);
  }
  if (sizes.reduce((sum, size) => sum + size, 0) > MAX_UNPACKED_SIZE) {
    refuse(
      `The package would unpack to more than ${MAX_UNPACKED_SIZE / 1024 ** 2} MiB.`
    );
  }
}

/** Refuse a file that is too large to be read as a whole. */
export function checkReadSize(name, size) {
  if (size > MAX_READ_SIZE) {
    refuse(`A file in the package is too large to be checked: ${quoted(name)}`);
  }
}

const CRC_TABLE = Uint32Array.from({ length: 256 }, (_, value) => {
  for (let bit = 0; bit < 8; bit++) {
    value = value & 1 ? (value >>> 1) ^ 0xedb88320 : value >>> 1;
  }
  return value;
});

function crc32(data) {
  let value = 0xffffffff;
  for (const byte of data) {
    value = (value >>> 8) ^ CRC_TABLE[(value ^ byte) & 0xff];
  }
  return ~value >>> 0;
}

/**
 * Send data through a CompressionStream or a DecompressionStream. More than
 * `limit` bytes are an error.
 */
async function transform(data, stream, limit = Infinity) {
  const reader = new Blob([data]).stream().pipeThrough(stream).getReader();
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) {
      return join(parts);
    }
    size += value.length;
    if (size > limit) {
      await reader.cancel();
      throw new Error("There is more data than announced.");
    }
    parts.push(value);
  }
}

/** The files of a ZIP archive. Folders aren't listed. */
export class Archive {
  #data;
  #entries = new Map();

  constructor(data) {
    if (data.length < 4 || viewOf(data).getUint32(0, true) != 0x04034b50) {
      refuse("The package contains no ZIP archive.");
    }
    this.#data = data;
    let entries;
    try {
      entries = [...this.#read()];
    } catch {
      refuse("The archive in the package is damaged.");
    }
    checkSizes(entries.map(({ size }) => size));
    const folders = new Set();
    for (const entry of entries) {
      const { name, flags, method, mode } = entry;
      checkName(name.replace(/\/$/, ""));
      for (let end = -1; (end = name.indexOf("/", end + 1)) >= 0;) {
        folders.add(name.slice(0, end));
      }
      if (name.endsWith("/")) {
        continue;
      }
      if (this.#entries.has(name)) {
        refuse(`The package contains two files with the name ${quoted(name)}.`);
      }
      if ((mode & 0xf000) == 0xa000) {
        refuse(
          `The package contains a link instead of a file: ${quoted(name)}`
        );
      }
      if (flags & 0x61 || ![STORED, DEFLATED].includes(method)) {
        refuse(
          "The package contains a file that is encrypted or packed in an " +
            `unusual way: ${quoted(name)}`
        );
      }
      this.#entries.set(name, entry);
    }
    for (const name of this.#entries.keys()) {
      if (folders.has(name)) {
        refuse(`The package uses ${quoted(name)} as a file and as a folder.`);
      }
    }
  }

  /** The table of contents. Every error in here means that it is damaged. */
  *#read() {
    const data = this.#data;
    const view = viewOf(data);
    const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
    // It is announced at the end of the file, in front of a comment.
    let end = data.length - 22;
    while (view.getUint32(end, true) != 0x06054b50) {
      if (--end < data.length - 22 - 0xffff) {
        throw new Error("There is no table of contents.");
      }
    }
    const size = view.getUint32(end + 12, true);
    const shift = end - size - view.getUint32(end + 16, true);
    let position = end - size;
    let count = 0;
    for (; position < end; count++) {
      if (view.getUint32(position, true) != 0x02014b50) {
        throw new Error("An entry is damaged.");
      }
      const nameEnd = position + 46 + view.getUint16(position + 28, true);
      const entry = {
        name: decoder.decode(data.subarray(position + 46, nameEnd)),
        flags: view.getUint16(position + 8, true),
        method: view.getUint16(position + 10, true),
        crc: view.getUint32(position + 16, true),
        packedSize: view.getUint32(position + 20, true),
        size: view.getUint32(position + 24, true),
        mode: view.getUint16(position + 40, true),
        start: view.getUint32(position + 42, true) + shift,
      };
      if ([entry.packedSize, entry.size].includes(0xffffffff)) {
        throw new Error("This form is only needed for huge files.");
      }
      yield entry;
      position =
        nameEnd +
        view.getUint16(position + 30, true) +
        view.getUint16(position + 32, true);
    }
    if (position != end || count != view.getUint16(end + 10, true)) {
      throw new Error("The table of contents has another size than announced.");
    }
  }

  names() {
    return this.#entries.keys();
  }

  has(name) {
    return this.#entries.has(name);
  }

  /** A file as it is stored in the archive. */
  async pack(name) {
    const { start, method, crc, size, packedSize } = this.#entries.get(name);
    try {
      const view = viewOf(this.#data);
      const nameSize = view.getUint16(start + 26, true);
      const local = this.#data.subarray(start + 30, start + 30 + nameSize);
      const first = start + 30 + nameSize + view.getUint16(start + 28, true);
      const packed = this.#data.subarray(first, first + packedSize);
      if (
        view.getUint32(start, true) != 0x04034b50 ||
        new TextDecoder("utf-8", { ignoreBOM: true }).decode(local) != name ||
        packed.length != packedSize
      ) {
        throw new Error("The table of contents doesn't fit.");
      }
      return { method, crc, size, packed };
    } catch {
      return refuse(`A file in the package is damaged: ${quoted(name)}`);
    }
  }

  async read(name) {
    checkReadSize(name, this.#entries.get(name).size);
    const { method, crc, size, packed } = await this.pack(name);
    try {
      const content =
        method == STORED
          ? packed
          : await transform(
              packed,
              new DecompressionStream("deflate-raw"),
              size
            );
      if (content.length != size || crc32(content) != crc) {
        throw new Error("The content doesn't fit its checksum.");
      }
      return content;
    } catch {
      return refuse(`A file in the package is damaged: ${quoted(name)}`);
    }
  }
}

/** Pack a file for writeArchive(). */
export async function pack(content) {
  return {
    method: DEFLATED,
    crc: crc32(content),
    size: content.length,
    packed: await transform(content, new CompressionStream("deflate-raw")),
  };
}

/** Write a ZIP archive. `files`: [name, what pack() returns] of each file. */
export function writeArchive(files) {
  const encoder = new TextEncoder();
  const parts = [];
  const table = [];
  let position = 0;
  const add = (list, size, fill) => {
    const data = new Uint8Array(size);
    fill(viewOf(data));
    list.push(data);
  };
  for (const [name, { method, crc, size, packed }] of files) {
    const encoded = encoder.encode(name);
    const start = position;
    // What both descriptions of a file have in common. The names are UTF-8,
    // and the date is always the 1st of January 1980.
    const describe = (view, offset) => {
      view.setUint16(offset, 20, true);
      view.setUint16(offset + 2, 0x800, true);
      view.setUint16(offset + 4, method, true);
      view.setUint16(offset + 8, 0x21, true);
      view.setUint32(offset + 10, crc, true);
      view.setUint32(offset + 14, packed.length, true);
      view.setUint32(offset + 18, size, true);
      view.setUint16(offset + 22, encoded.length, true);
    };
    add(parts, 30, view => {
      view.setUint32(0, 0x04034b50, true);
      describe(view, 4);
    });
    parts.push(encoded, packed);
    position += 30 + encoded.length + packed.length;
    add(table, 46, view => {
      view.setUint32(0, 0x02014b50, true);
      view.setUint16(4, (3 << 8) | 20, true); // made on Unix
      describe(view, 6);
      view.setUint16(40, 0o644, true);
      view.setUint32(42, start, true);
    });
    table.push(encoded);
  }
  const tableSize = table.reduce((sum, part) => sum + part.length, 0);
  add(table, 22, view => {
    view.setUint32(0, 0x06054b50, true);
    view.setUint16(8, files.length, true);
    view.setUint16(10, files.length, true);
    view.setUint32(12, tableSize, true);
    view.setUint32(16, position, true);
  });
  return join([...parts, ...table]);
}
