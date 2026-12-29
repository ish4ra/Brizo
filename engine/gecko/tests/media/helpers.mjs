/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// What the tests of the Media Grabber's engine need. The samples in this folder are three seconds of a moving
// test picture with a tone, made with FFmpeg:
//   ffmpeg -f lavfi -i testsrc2=size=96x64:rate=10:duration=3 -f lavfi -i sine=frequency=440:sample_rate=22050:duration=3
//     -c:v libx264 -preset slow -profile:v main -bf 2 -g 10 -keyint_min 10 -sc_threshold 0 -crf 34 -pix_fmt yuv420p
//     -bsf:v filter_units=remove_types=6 -c:a aac -b:a 16k -ac 1 -bitexact film.mkv
// All other files have the same pictures and sound (-c copy). pictures.h264 and sound.aac have them without
// anything around them, so that every single one can be compared. film.webm is VP9 with Opus.
//
// media_checks.py plays the new files in the browser, and some systems can't play H.264 there. web.mp4 has VP9
// and Opus. web-pictures.mp4 and web-sound.mp4 have the same in pieces, one of each kind per file:
//   ffmpeg -f lavfi -i testsrc2=size=320x180:rate=12:duration=4 -f lavfi -i sine=frequency=440:sample_rate=48000:duration=4
//     -c:v libvpx-vp9 -b:v 0 -crf 48 -deadline good -cpu-used 1 -g 12 -keyint_min 12 -pix_fmt yuv420p
//     -c:a libopus -b:a 24k -ac 1 -bitexact web.mkv
//   -c copy -movflags +faststart (web.mp4), +frag_keyframe+empty_moov+default_base_moof+dash+global_sidx (the pieces)
// web-low.mp4 has the same pictures in a low quality, and its pieces begin at other times: -vf scale=160:90 -g 9 -keyint_min 9
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

const ENGINE = "../../additions/content/media";
const { Remuxer } = await import(`${ENGINE}/remuxer.mjs`);
export const { Damaged, Missing, Protected, Unsupported, ascii, u32, zeros } = await import(`${ENGINE}/bytes.mjs`);
export const { Mp4Reader } = await import(`${ENGINE}/mp4.mjs`);
export const { box } = await import(`${ENGINE}/mp4-writer.mjs`);
export const { TsReader } = await import(`${ENGINE}/ts.mjs`);
const { checkMedia } = await import("../../additions/media/Drm.sys.mjs");

export const sample = name => new Uint8Array(readFileSync(new URL(name, import.meta.url)));

/** A short name for bytes, so that a message about a difference stays short. */
export const nameOf = data => `${data.length} bytes ${createHash("sha256").update(data).digest("hex").slice(0, 12)}`;

export const inPieces = (data, size) =>
  Array.from({ length: Math.ceil(data.length / size) }, (_, i) => data.slice(i * size, (i + 1) * size));

/**
 * Put something together. `steps` are [number of the source, bytes, options]. Returns what is in the new file. `look` gets
 * the engine before the file is complete, and `height` is the wanted quality.
 */
export async function remux(kinds, steps, needs, { height, look } = {}) {
  const parts = [];
  const remuxer = new Remuxer(async list => void parts.push(...list.map(part => part.slice())), kinds, checkMedia, height);
  await remuxer.open();
  for (const [source, data, options = {}] of steps) {
    await remuxer.add(source, data, options);
  }
  look?.(remuxer);
  await remuxer.finish({ title: "Test", needs });
  return readMp4(Buffer.concat(parts));
}

// --- The samples without anything around them ----------------------------------------------------------------

/** The units of H.264, which stand behind 0, 0, 1. */
export function unitsOf(data) {
  const text = Buffer.from(data).toString("latin1");
  return text.split(/\0\0\x01/).slice(1).map(unit => Buffer.from(unit.replace(/\0+$/, ""), "latin1"));
}

const isPicture = unit => [1, 5].includes(unit[0] & 31);

/** All pictures, each as the units that it consists of. */
export function picturesOf(data) {
  const pictures = [[]];
  for (const unit of unitsOf(data)) {
    if (pictures.at(-1).some(isPicture)) {
      pictures.push([]); // Every picture of the sample is one unit.
    }
    pictures.at(-1).push(unit);
  }
  return pictures;
}

/** The frames of AAC, without the header (ADTS) in front of each. */
export function soundsOf(data) {
  const frames = [];
  for (let at = 0; at < data.length;) {
    const length = ((data[at + 3] & 3) << 11) | (data[at + 4] << 3) | (data[at + 5] >> 5);
    frames.push(Buffer.from(data.subarray(at + 7, at + length)));
    at += length;
  }
  return frames;
}

// --- Reading the new file ------------------------------------------------------------------------------------

const PARENTS = ["moov", "trak", "mdia", "minf", "stbl", "edts"];

function boxesOf(data, start = 0, end = data.length, found = []) {
  while (start + 8 <= end) {
    let size = data.readUInt32BE(start);
    const type = data.toString("latin1", start + 4, start + 8);
    const header = size == 1 ? 16 : 8;
    size = size == 1 ? Number(data.readBigUInt64BE(start + 8)) : size;
    const box = { type, content: data.subarray(start + header, start + size), children: [] };
    found.push(box);
    if (PARENTS.includes(type)) {
      boxesOf(data, start + header, start + size, box.children);
    }
    start += size;
  }
  return found;
}

/** [{kind, format, frames: [{data, time, duration, isKey}]}]: times and durations in seconds, in the order of time. */
export function readMp4(data) {
  const find = (boxes, ...path) => {
    const box = boxes.find(({ type }) => type == path[0]);
    return path.length > 1 ? find(box?.children ?? [], ...path.slice(1)) : box?.content;
  };
  const moov = boxesOf(data).find(({ type }) => type == "moov");
  return moov.children.filter(({ type }) => type == "trak").map(({ children }) => {
    const table = (...path) => find(children, "mdia", "minf", "stbl", ...path);
    const rows = (content, width, start = 8) =>
      Array.from({ length: content?.readUInt32BE(start - 4) ?? 0 }, (_, i) =>
        Array.from({ length: width }, (_unused, j) => content.readInt32BE(start + (i * width + j) * 4)));
    const mdhd = find(children, "mdia", "mdhd");
    const timescale = mdhd.readUInt32BE(mdhd[0] == 1 ? 20 : 12);
    const spread = list => list.flatMap(([count, value]) => Array(count).fill(value));
    const sizes = rows(table("stsz"), 1, 12).flat();
    const durations = spread(rows(table("stts"), 2));
    const delays = spread(rows(table("ctts"), 2));
    const keys = table("stss") && rows(table("stss"), 1).flat();
    const long = table("co64");
    const chunks = long
      ? Array.from({ length: long.readUInt32BE(4) }, (_, i) => Number(long.readBigUInt64BE(8 + i * 8)))
      : rows(table("stco"), 1).flat();
    const groups = rows(table("stsc"), 3);
    const counts = chunks.map((_, i) => groups.findLast(([first]) => first <= i + 1)[1]);
    const edit = find(children, "edts", "elst");
    // Where the film begins: empty time in front of it, or a start inside of it
    const edits = edit ? Array.from({ length: edit.readUInt32BE(4) }, (_, i) =>
      edit[0] == 1 ? [Number(edit.readBigUInt64BE(8 + i * 20)), Number(edit.readBigInt64BE(16 + i * 20))]
        : [edit.readUInt32BE(8 + i * 12), edit.readInt32BE(12 + i * 12)]) : [];
    const mvhd = find(moov.children, "mvhd");
    const scale = mvhd.readUInt32BE(mvhd[0] == 1 ? 20 : 12);
    const empty = edits.filter(([, start]) => start < 0).reduce((sum, [length]) => sum + length / scale, 0);
    const inside = (edits.find(([, start]) => start >= 0)?.[1] ?? 0) / timescale;
    const frames = [];
    let time = 0;
    let number = 0;
    chunks.forEach((chunk, i) => {
      for (let left = counts[i]; left > 0; left--) {
        frames.push({
          data: data.subarray(chunk, chunk + sizes[number]),
          time: (time + (delays[number] ?? 0)) / timescale + empty - inside,
          duration: durations[number] / timescale,
          isKey: !keys || keys.includes(number + 1),
        });
        chunk += sizes[number];
        time += durations[number++];
      }
    });
    const kind = { vide: "video", soun: "audio" }[find(children, "mdia", "hdlr").toString("latin1", 8, 12)];
    const header = find(children, "tkhd");
    const size = [-8, -4].map(at => header.readUInt32BE(header.length + at) / 0x10000);
    const entries = table("stsd").readUInt32BE(4); // Some players only know the first one.
    return { kind, format: table("stsd").toString("latin1", 12, 16), frames, count: sizes.length, size, entries };
  });
}

/** In MP4, the length of a unit stands in front of it. */
export function unitsInMp4(frame) {
  const units = [];
  for (let at = 0; at < frame.length; at += 4 + frame.readUInt32BE(at)) {
    units.push(frame.subarray(at + 4, at + 4 + frame.readUInt32BE(at)));
  }
  return units;
}

export const onlyPictures = units => units.filter(isPicture).map(nameOf);

// --- Writing transport streams ---------------------------------------------------------------------------------

const PACKET = 188;

function timeStamp(mark, seconds) {
  const time = BigInt(Math.round(seconds * 90000)) % (1n << 33n);
  const bits = (from, count) => Number((time >> BigInt(from)) & ((1n << BigInt(count)) - 1n));
  return [(mark << 4) | (bits(30, 3) << 1) | 1, bits(22, 8), (bits(15, 7) << 1) | 1, bits(7, 8), (bits(0, 7) << 1) | 1];
}

/**
 * A transport stream with H.264 (stream 256) and AAC (257). Each part is {number, data, shown, decoded, length}:
 * the times are in seconds and can be missing, and `length` is what the part says about its own length.
 */
export function packTs(parts) {
  const packets = [];
  const counters = {};
  const put = (number, content) => {
    for (let at = 0, isFirst = true; isFirst || at < content.length; isFirst = false) {
      const space = PACKET - 4;
      const body = content.subarray(at, at + space);
      const fill = space - body.length; // An "adaptation field" fills the packet.
      counters[number] = ((counters[number] ?? -1) + 1) & 15;
      const field = fill ? [fill - 1, ...(fill > 1 ? [0, ...Array(fill - 2).fill(255)] : [])] : [];
      packets.push(Buffer.from([0x47, (isFirst ? 0x40 : 0) | (number >> 8), number & 255, (fill ? 0x30 : 0x10) | counters[number], ...field]), body);
      at += body.length;
    }
  };
  const section = (table, content) => Buffer.from([0, table, 0xb0, content.length + 9, 0, 1, 0xc1, 0, 0, ...content, 0, 0, 0, 0]);
  put(0, section(0, [0, 1, 0xf0, 0x00]));
  put(0x1000, section(2, [0xe1, 0x00, 0xf0, 0, 0x1b, 0xe1, 0x00, 0xf0, 0, 0x0f, 0xe1, 0x01, 0xf0, 0]));
  for (const { number, data, shown, decoded, length = 0 } of parts) {
    const times = shown === undefined ? [] : decoded === undefined ? timeStamp(2, shown) : [...timeStamp(3, shown), ...timeStamp(1, decoded)];
    const flags = shown === undefined ? 0 : decoded === undefined ? 0x80 : 0xc0;
    put(number, Buffer.concat([Buffer.from([0, 0, 1, number == 256 ? 0xe0 : 0xc0, length >> 8, length & 255, 0x80, flags, times.length, ...times]), data]));
  }
  return new Uint8Array(Buffer.concat(packets));
}
