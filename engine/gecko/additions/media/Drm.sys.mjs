/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Recognise DRM. What this module calls protected is never downloaded.
 *
 * The rules are those of the program that saves streams (media-grabber/drm.py),
 * and a test compares both. Encryption is judged by what is allowed, not by
 * what is forbidden: an unknown kind counts as DRM.
 */

const MAX_BOXES = 200_000;
const MAX_BOX = 64 * 1024 ** 2; // bytes of a box that are looked at

export class Protected extends Error {
  constructor(system) {
    super(`This is protected with DRM (${system}).`);
    this.name = "Protected";
    this.system = system;
  }
}

const SYSTEMS = {
  "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed": "Widevine",
  "9a04f079-9840-4286-ab92-e65be0885f95": "PlayReady",
  "94ce86fb-07ff-4f43-adb8-93d2fa968ca2": "FairPlay",
  "1077efec-c0b2-4d02-ace3-3c1e52e2fb4b": "Clear Key",
  "e2719d58-a985-b3c9-781a-b030af78d30e": "Clear Key",
  "f239e769-efa3-4850-9c16-a903c6932efb": "Adobe Primetime",
  "com.widevine": "Widevine",
  "com.microsoft.playready": "PlayReady",
  "com.apple.fps": "FairPlay",
  "com.apple.streamingkeydelivery": "FairPlay",
  "skd:": "FairPlay",
  "org.w3.clearkey": "Clear Key",
  mp4protection: "Common Encryption",
};

/** The name of a DRM system from its key system, UUID or key format. */
export function nameOfSystem(text, unknown = "an unknown system") {
  text = text.toLowerCase();
  const marker = Object.keys(SYSTEMS).find(known => text.includes(known));
  return marker ? SYSTEMS[marker] : unknown;
}

/**
 * Throws Protected unless a key of an HLS playlist belongs to HLS's own simple
 * encryption: AES-128 with a key that anybody can load from the web. Every HLS
 * player reads such streams without a DRM system.
 */
export function checkHlsKey(attributes, url) {
  const method = attributes.METHOD ?? "";
  if (method == "NONE") {
    return;
  }
  const format = attributes.KEYFORMAT ?? "identity";
  const key = URL.parse(attributes.URI ?? "missing:", url);
  if (
    method != "AES-128" ||
    format.toLowerCase() != "identity" ||
    !["http:", "https:"].includes(key?.protocol)
  ) {
    throw new Protected(
      nameOfSystem(
        `${format} ${key?.href ?? attributes.URI}`,
        `HLS encryption ${method || "without a method"}`
      )
    );
  }
}

/** Throws Protected if anything in a DASH manifest speaks of encryption. */
export function checkDash(root) {
  const names = [];
  const look = element => {
    if (element.localName == "ContentProtection") {
      names.push(nameOfSystem(element.getAttribute("schemeIdUri") ?? ""));
    } else if (
      ["pssh", "pro"].includes(element.localName) ||
      Array.from(element.attributes).some(({ name }) =>
        name.endsWith("default_KID")
      )
    ) {
      names.push("Common Encryption");
    }
    for (const child of element.children) {
      look(child);
    }
  };
  look(root);
  if (names.length) {
    // "Common Encryption" is only the format. Another entry usually names the
    // system.
    throw new Protected(
      names.find(name => name != "Common Encryption") ?? names[0]
    );
  }
}

const MP4_STARTS = "ftyp styp moov moof sidx emsg free wide mdat".split(" ");
const MP4_CONTAINERS = "moov trak mdia minf stbl moof traf".split(" ");
const MP4_SIGNS = {
  encv: "Common Encryption",
  enca: "Common Encryption",
  encs: "Common Encryption",
  enct: "Common Encryption",
  senc: "Common Encryption",
  drmi: "FairPlay",
  drms: "FairPlay",
};

const number = (data, start, length) =>
  data
    .subarray(start, start + length)
    .reduce((value, byte) => value * 256 + byte, 0);

const letters = (data, start) =>
  String.fromCharCode(...data.subarray(start, start + 4));

/** [type, size, start of the content] of the box at `start`. */
function boxAt(data, start, end) {
  let size = number(data, start, 4);
  let header = 8;
  if (size == 1) {
    size = number(data, start + 8, 8);
    header = 16;
  }
  return [letters(data, start + 4), size || end - start, header];
}

/** [type, start of the content] of the boxes that say something about it. */
function* mp4Boxes(data, start, end, depth = 0) {
  while (end - start >= 8) {
    const [kind, size, header] = boxAt(data, start, end);
    if (size < header) {
      return;
    }
    const content = start + header;
    const boxEnd = Math.min(start + size, end);
    yield [kind, content];
    if (MP4_CONTAINERS.includes(kind) && depth < 8) {
      yield* mp4Boxes(data, content, boxEnd, depth + 1);
    } else if (kind == "stsd") {
      // The descriptions of the tracks, after a count
      yield* mp4Boxes(data, content + 8, boxEnd, 8);
    }
    start += size;
  }
}

function checkMp4(data) {
  let found = null;
  let count = 0;
  for (const [kind, content] of mp4Boxes(data, 0, data.length)) {
    if (kind == "pssh") {
      const id = Array.from(data.subarray(content + 4, content + 20), byte =>
        byte.toString(16).padStart(2, "0")
      ).join("");
      throw new Protected(
        nameOfSystem(
          id.replace(/^(.{8})(.{4})(.{4})(.{4})/, "$1-$2-$3-$4-"),
          "Common Encryption"
        )
      );
    }
    found ??= MP4_SIGNS[kind];
    if (++count >= MAX_BOXES) {
      break;
    }
  }
  if (found) {
    throw new Protected(found);
  }
}

// Segment, Tracks, TrackEntry, ContentEncodings and ContentEncoding of WebM and
// Matroska
const WEBM_CONTAINERS = [0x18538067, 0x1654ae6b, 0xae, 0x6d80, 0x6240];
const WEBM_ENCRYPTION = 0x5035;
const WEBM_CLUSTER = 0x1f43b675;

/** The IDs of a WebM file's elements up to the first pictures or sounds. */
function* webmElements(data, start, end, depth = 0) {
  while (start < end && data[start]) {
    let length = Math.clz32(data[start]) - 23;
    const identifier = number(data, start, length);
    start += length;
    if (identifier == WEBM_CLUSTER || start >= end || !data[start]) {
      return;
    }
    length = Math.clz32(data[start]) - 23;
    const bytes = data.slice(start, start + length);
    bytes[0] &= 0xff >> length; // without the mark of the length
    const size = number(bytes, 0, length);
    const unknown =
      bytes[0] == 0xff >> length && bytes.subarray(1).every(b => b == 0xff);
    start += length;
    yield identifier;
    if (WEBM_CONTAINERS.includes(identifier) && depth < 8) {
      const inner = unknown ? end : Math.min(start + size, end);
      yield* webmElements(data, start, inner, depth + 1);
    }
    if (unknown) {
      return;
    }
    start += size;
  }
}

const isMp4 = data => MP4_STARTS.includes(letters(data, 4));

/** Throws Protected if a media file is encrypted. `data` can be its beginning. */
export function checkMedia(data) {
  if (isMp4(data)) {
    checkMp4(data);
  } else if (number(data, 0, 4) == 0x1a45dfa3) {
    let count = 0;
    for (const identifier of webmElements(data, 0, data.length)) {
      if (identifier == WEBM_ENCRYPTION) {
        throw new Protected("WebM encryption");
      }
      if (++count >= MAX_BOXES) {
        break;
      }
    }
  }
}

/**
 * Throws Protected if a whole media file is encrypted. `read(offset, length)`
 * resolves with a part of the file, so that its pictures and sounds don't have
 * to be loaded.
 */
export async function checkFile(read, size) {
  const beginning = await read(0, 1024 ** 2);
  checkMedia(beginning);
  if (!isMp4(beginning) || size <= beginning.length) {
    return;
  }
  let position = 0;
  let count = 0;
  while (size - position >= 8 && ++count < MAX_BOXES) {
    const inside = position + 16 <= beginning.length;
    const header = inside
      ? beginning.subarray(position, position + 16)
      : await read(position, 16);
    const [kind, boxSize, headerSize] = boxAt(header, 0, size - position);
    if (boxSize < headerSize) {
      return;
    }
    if (kind == "pssh" || MP4_CONTAINERS.includes(kind)) {
      checkMp4(await read(position, Math.min(boxSize, MAX_BOX)));
    }
    position += boxSize;
  }
}
