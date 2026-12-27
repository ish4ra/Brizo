/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Find out from its beginning what is in a media file: pictures, sound or both.
 * Many websites keep pictures and sound in separate files. The beginning can
 * be cut off anywhere, so whatever is missing stays unknown.
 */

const KINDS = { vide: "video", soun: "audio" };
const CONTAINERS = ["moov", "trak", "mdia", "minf", "stbl", "mvex"];
const MAX_DEPTH = 6;

const viewOf = ({ buffer, byteOffset, byteLength }) =>
  new DataView(buffer, byteOffset, byteLength);

const letters = (data, start) =>
  String.fromCharCode(...data.subarray(start, start + 4));

const newInfo = () => ({
  kinds: [],
  width: null,
  height: null,
  duration: null,
});

/** A list with the times of all pieces of a file: its duration, in seconds. */
function readIndex(view, content, end) {
  const isLong = view.getUint8(content) == 1;
  const timescale = view.getUint32(content + 8);
  const start = content + (isLong ? 28 : 20) + 4;
  const count = view.getUint16(start - 2);
  let duration = 0;
  for (let i = 0; i < count && start + i * 12 + 8 <= end; i++) {
    duration += view.getUint32(start + i * 12 + 4);
  }
  // Some programs write a separate list for every single piece.
  return timescale && count > 1 ? duration / timescale : null;
}

function readMp4(data) {
  const view = viewOf(data);
  const info = newInfo();
  let isComplete = false;
  let timescale = 0;
  let track = {};
  const readers = {
    mvhd(content) {
      const isLong = data[content] == 1;
      timescale = view.getUint32(content + (isLong ? 20 : 12));
      const duration = isLong
        ? Number(view.getBigUint64(content + 24))
        : view.getUint32(content + 16);
      info.duration ||= duration / timescale || null;
    },
    mehd(content) {
      const duration =
        data[content] == 1
          ? Number(view.getBigUint64(content + 4))
          : view.getUint32(content + 4);
      info.duration ||= duration / timescale || null;
    },
    sidx(content, end) {
      info.duration ||= readIndex(view, content, end);
    },
    tkhd(content, end) {
      track = {
        width: Math.round(view.getUint32(end - 8) / 65536),
        height: Math.round(view.getUint32(end - 4) / 65536),
      };
    },
    hdlr(content) {
      const kind = KINDS[letters(data, content + 8)];
      if (kind && !info.kinds.includes(kind)) {
        info.kinds.push(kind);
        if (kind == "video") {
          info.width = track.width || null;
          info.height = track.height || null;
        }
      }
    },
  };
  const walk = (start, end, depth) => {
    while (end - start >= 8) {
      let size = view.getUint32(start);
      let header = 8;
      if (size == 1 && end - start >= 16) {
        size = Number(view.getBigUint64(start + 8));
        header = 16;
      }
      size ||= end - start;
      if (size < header) {
        return;
      }
      const type = letters(data, start + 4);
      const content = start + header;
      const boxEnd = Math.min(start + size, end);
      if (CONTAINERS.includes(type) && depth < MAX_DEPTH) {
        walk(content, boxEnd, depth + 1);
        isComplete ||= type == "moov" && start + size <= end;
      } else if (start + size <= end) {
        readers[type]?.(content, boxEnd);
      }
      start += size;
    }
  };
  try {
    walk(0, data.length, 0);
  } catch (error) {
    if (!(error instanceof RangeError)) {
      throw error; // Only the end of the data is no problem.
    }
  }
  // Another track could follow.
  return isComplete ? info : null;
}

// The elements of WebM that say something, and those that contain them
const SEGMENT = 0x18538067;
const INFO = 0x1549a966;
const TRACKS = 0x1654ae6b;
const ENTRY = 0xae;
const VIDEO = 0xe0;

function readWebm(data) {
  const view = viewOf(data);
  const info = newInfo();
  let isComplete = false;
  let scale = 1e6;
  let duration = 0;
  const integer = (start, end) =>
    data.subarray(start, end).reduce((sum, byte) => sum * 256 + byte, 0);
  const readers = {
    0x2ad7b1: (start, end) => (scale = integer(start, end)),
    0x4489: (start, end) =>
      (duration =
        end - start == 8 ? view.getFloat64(start) : view.getFloat32(start)),
    0x83(start, end) {
      const kind = { 1: "video", 2: "audio" }[integer(start, end)];
      if (kind && !info.kinds.includes(kind)) {
        info.kinds.push(kind);
      }
    },
    0xb0: (start, end) => (info.width ??= integer(start, end)),
    0xba: (start, end) => (info.height ??= integer(start, end)),
  };
  const walk = (start, end) => {
    while (start < end && data[start]) {
      let length = Math.clz32(data[start]) - 23;
      const id = integer(start, start + length);
      start += length;
      if (start >= end || !data[start]) {
        return;
      }
      // The first bit that is set marks the length of the size.
      length = Math.clz32(data[start]) - 23;
      const mask = 0xff >> length;
      const rest = integer(start + 1, start + length);
      const size = (data[start] & mask) * 256 ** (length - 1) + rest;
      const isUnknown = size >= mask * 256 ** (length - 1) && size > 1e6;
      start += length;
      const contentEnd = isUnknown ? end : start + size;
      if ([SEGMENT, INFO, TRACKS, ENTRY, VIDEO].includes(id)) {
        walk(start, Math.min(contentEnd, end));
        isComplete ||= id == TRACKS && contentEnd <= end;
      } else if (contentEnd <= end) {
        readers[id]?.(start, contentEnd);
      }
      start = contentEnd;
    }
  };
  walk(0, data.length);
  info.duration = (duration * scale) / 1e9 || null;
  return isComplete ? info : null;
}

/**
 * {kinds, width, height, duration} of the file that begins with `data`, or null
 * if its description of the tracks is missing or cut off.
 */
export function readFileInfo(data) {
  if (data.length < 12) {
    return null;
  }
  const isWebm = viewOf(data).getUint32(0) == 0x1a45dfa3;
  const isMp4 = /^(ftyp|styp|moov|sidx|free|skip)$/.test(letters(data, 4));
  const info = isWebm ? readWebm(data) : isMp4 ? readMp4(data) : null;
  return info?.kinds.length ? info : null;
}
