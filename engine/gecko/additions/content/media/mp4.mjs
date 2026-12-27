/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Reads the pictures and sounds of MP4 files: files with one table for
 * everything, and files in fragments, as players load them piece by piece.
 *
 * All readers here give back runs. A run has samples of one track that follow
 * each other. A sample is one picture, or a very short piece of sound.
 *   track    what is known about the track
 *   entry    how it was encoded: its entry in the table 'stsd'
 *   times    when each sample is decoded, in units of track.timescale
 *   offsets  how much later it is shown, in the same units
 *   sizes    in bytes
 *   keys     1 for a sample that needs no other one, 0 for the rest
 *   last     how long the last sample lasts
 *   data     the content of all samples, in one or more parts
 */

import {
  MAX_WAITING,
  assert,
  concat,
  letters,
  number,
  viewOf,
} from "./bytes.mjs";

const KINDS = { vide: "video", soun: "audio" };
const NOT_KEY = 0x10000; // in the flags of a sample
const MAX_SAMPLES = 5_000_000; // in all tables: a whole day of pictures
const MAX_CHUNK = 4 * 1024 ** 2; // bytes that are read together

/** The boxes between two positions: {type, start, content, end}. */
export function* boxes(data, start = 0, end = data.length) {
  while (end - start >= 8) {
    let size = number(data, start, 4);
    let header = 8;
    if (size == 1 && end - start >= 16) {
      size = number(data, start + 8, 8);
      header = 16;
    }
    size ||= end - start;
    assert(size >= header && start + size <= end, "has a box that is cut off");
    yield {
      type: letters(data, start + 4),
      start,
      content: start + header,
      end: start + size,
    };
    start += size;
  }
}

/** The first box at the end of a path like "mdia", "minf". */
function find(data, box, ...path) {
  for (const type of path) {
    box = boxes(data, box.content, box.end).find(child => child.type == type);
    if (!box) {
      return null;
    }
  }
  return box;
}

function need(data, box, ...path) {
  const found = find(data, box, ...path);
  assert(found, `has no ${path.at(-1)}`);
  return found;
}

/** Three letters in 15 bits, or "" for an unknown language. */
function readLanguage(value) {
  const code = [10, 5, 0]
    .map(shift => String.fromCharCode(((value >> shift) & 31) + 0x60))
    .join("");
  return /^[a-z]{3}$/.test(code) && code != "und" ? code : "";
}

/** How much later than its samples say a track begins, in seconds. */
function readShift(data, trak, movieScale, timescale) {
  const elst = find(data, trak, "edts", "elst");
  if (!elst) {
    return 0;
  }
  const view = viewOf(data);
  const isLong = data[elst.content] == 1;
  let position = elst.content + 8;
  let pause = 0;
  for (let left = number(data, elst.content + 4, 4); left > 0; left--) {
    if (position + (isLong ? 20 : 12) > elst.end) {
      break;
    }
    const length = number(data, position, isLong ? 8 : 4);
    const start = isLong
      ? Number(view.getBigInt64(position + 8))
      : view.getInt32(position + 4);
    if (start >= 0) {
      return pause / movieScale - start / timescale;
    }
    pause += length;
    position += isLong ? 20 : 12;
  }
  return 0;
}

function readTrack(data, trak, movieScale) {
  const kind =
    KINDS[letters(data, need(data, trak, "mdia", "hdlr").content + 8)];
  if (!kind) {
    return null;
  }
  const tkhd = need(data, trak, "tkhd");
  const mdhd = need(data, trak, "mdia", "mdhd").content;
  const isLong = data[mdhd] == 1;
  const timescale = number(data, mdhd + (isLong ? 20 : 12), 4);
  assert(timescale, "has a track without a clock");
  const stbl = need(data, trak, "mdia", "minf", "stbl");
  const stsd = need(data, stbl, "stsd");
  const entries = Array.from(
    boxes(data, stsd.content + 8, stsd.end),
    ({ start, end }) => data.slice(start, end)
  );
  assert(entries.length, "has a track without a description");
  const isVideo = kind == "video" && entries[0].length >= 36;
  return {
    id: number(data, tkhd.content + (data[tkhd.content] == 1 ? 20 : 12), 4),
    kind,
    timescale,
    entries,
    // How it is turned (9 numbers), and its size on the screen
    display: data.slice(tkhd.end - 44, tkhd.end),
    width: isVideo ? number(entries[0], 32, 2) : null,
    height: isVideo ? number(entries[0], 34, 2) : null,
    language: readLanguage(number(data, mdhd + (isLong ? 32 : 20), 2)),
    shift: readShift(data, trak, movieScale, timescale),
    duration: number(data, mdhd + (isLong ? 24 : 16), isLong ? 8 : 4),
    stbl,
  };
}

/** What the box 'moov' says: {tracks, fragments, duration}. */
export function readHeader(data) {
  const moov = need(data, { content: 0, end: data.length }, "moov");
  const mvhd = need(data, moov, "mvhd").content;
  const isLong = data[mvhd] == 1;
  const movieScale = number(data, mvhd + (isLong ? 20 : 12), 4) || 1;
  const tracks = new Map();
  const defaults = new Map();
  let fragments = false;
  let duration = number(data, mvhd + (isLong ? 24 : 16), isLong ? 8 : 4);
  for (const box of boxes(data, moov.content, moov.end)) {
    if (box.type == "trak") {
      const track = readTrack(data, box, movieScale);
      if (track) {
        tracks.set(track.id, track);
      }
    } else if (box.type == "mvex") {
      fragments = true;
      for (const { type, content } of boxes(data, box.content, box.end)) {
        if (type == "trex") {
          const [id, description, length, size, flags] = [4, 8, 12, 16, 20].map(
            position => number(data, content + position, 4)
          );
          defaults.set(id, { description, duration: length, size, flags });
        } else if (type == "mehd") {
          const length = data[content] == 1 ? 8 : 4;
          duration ||= number(data, content + 4, length);
        }
      }
    }
  }
  for (const track of tracks.values()) {
    track.defaults = defaults.get(track.id) ?? {
      description: 1,
      duration: 0,
      size: 0,
      flags: 0,
    };
  }
  return { tracks, fragments, duration: duration / movieScale };
}

// --- One table for the whole file --------------------------------------------

/** Fill an array from a table of [count, value] pairs. */
function spread(data, box, target, readValue) {
  let filled = 0;
  const entries = number(data, box.content + 4, 4);
  assert(
    box.content + 8 + entries * 8 <= box.end,
    "has a table that is cut off"
  );
  for (let i = 0; i < entries && filled < target.length; i++) {
    const position = box.content + 8 + i * 8;
    const count = Math.min(number(data, position, 4), target.length - filled);
    const value = readValue(position + 4);
    target.fill(value, filled, filled + count);
    filled += count;
  }
  return filled;
}

const countSamples = (data, { stbl }) =>
  number(data, need(data, stbl, "stsz").content + 8, 4);

/** All samples of a track, and the chunks of the file that they are in. */
function readTable(data, track) {
  const view = viewOf(data);
  const { stbl } = track;
  const stsz = need(data, stbl, "stsz").content;
  const constant = number(data, stsz + 4, 4);
  const count = countSamples(data, track);
  assert(constant || stsz + 12 + count * 4 <= data.length, "is cut off");
  const sizes = new Uint32Array(count);
  const keys = new Uint8Array(count);
  const offsets = new Int32Array(count);
  const durations = new Uint32Array(count);
  const times = new Float64Array(count);
  for (let i = 0; i < count; i++) {
    sizes[i] = constant || view.getUint32(stsz + 12 + i * 4);
  }
  spread(data, need(data, stbl, "stts"), durations, position =>
    view.getUint32(position)
  );
  for (let i = 1; i < count; i++) {
    times[i] = times[i - 1] + durations[i - 1];
  }
  const ctts = find(data, stbl, "ctts");
  if (ctts) {
    // Version 0 should have no negative numbers, but some programs write them.
    spread(data, ctts, offsets, position => view.getInt32(position));
  }
  const stss = find(data, stbl, "stss");
  if (stss) {
    const start = stss.content + 8;
    const rest = Math.floor((stss.end - start) / 4);
    const length = Math.min(number(data, start - 4, 4), rest);
    for (let i = 0; i < length; i++) {
      keys[view.getUint32(start + i * 4) - 1] = 1;
    }
  } else {
    keys.fill(1);
  }
  const table = { track, times, offsets, sizes, keys, durations };

  const stco = find(data, stbl, "stco") ?? need(data, stbl, "co64");
  const width = stco.type == "co64" ? 8 : 4;
  const chunkCount = number(data, stco.content + 4, 4);
  const stsc = need(data, stbl, "stsc");
  const rules = number(data, stsc.content + 4, 4);
  assert(
    stco.content + 8 + chunkCount * width <= stco.end &&
      stsc.content + 8 + rules * 12 <= stsc.end,
    "has a table that is cut off"
  );
  const chunks = [];
  let first = 0; // sample
  let rule = 0;
  for (let chunk = 1; chunk <= chunkCount && first < count; chunk++) {
    while (
      rule + 1 < rules &&
      number(data, stsc.content + 8 + (rule + 1) * 12, 4) <= chunk
    ) {
      rule++;
    }
    const position = stsc.content + 8 + rule * 12;
    const entry = track.entries[number(data, position + 8, 4) - 1];
    const last = Math.min(first + number(data, position + 4, 4), count);
    let offset = number(data, stco.content + 8 + (chunk - 1) * width, width);
    // Some programs put a whole film into one chunk.
    while (first < last) {
      let end = first;
      let size = 0;
      while (end < last && size < MAX_CHUNK) {
        size += sizes[end++];
      }
      assert(size <= MAX_WAITING, "has a sample that is too large");
      chunks.push({ table, offset, size, first, end, entry });
      offset += size;
      first = end;
    }
  }
  return chunks;
}

/** One run from chunks of the same track that follow each other. */
function runOf(chunks, data) {
  const { track, times, offsets, sizes, keys, durations } = chunks[0].table;
  const { first, entry } = chunks[0];
  const { end } = chunks.at(-1);
  return {
    track,
    entry: entry ?? track.entries[0],
    times: times.slice(first, end),
    offsets: offsets.slice(first, end),
    sizes: sizes.slice(first, end),
    keys: keys.slice(first, end),
    last: durations[end - 1] ?? 0,
    data,
  };
}

// --- Fragments ---------------------------------------------------------------

/**
 * The runs of one fragment. `position` is where `data` begins in the file: old
 * programs count from there.
 */
function* readFragment(data, moof, tracks, position) {
  const view = viewOf(data);
  let previousEnd = moof.start;
  let total = 0; // samples
  for (const traf of boxes(data, moof.content, moof.end)) {
    if (traf.type != "traf") {
      continue;
    }
    const tfhd = need(data, traf, "tfhd").content;
    const flags = number(data, tfhd + 1, 3);
    const track = tracks.get(number(data, tfhd + 4, 4));
    if (!track) {
      continue; // subtitles, for example
    }
    let at = tfhd + 8;
    const optional = (flag, length, fallback) => {
      if (!(flags & flag)) {
        return fallback;
      }
      at += length;
      return number(data, at - length, length);
    };
    const { defaults } = track;
    const base = optional(0x01, 8, null);
    const description = optional(0x02, 4, defaults.description);
    const defaultDuration = optional(0x08, 4, defaults.duration);
    const defaultSize = optional(0x10, 4, defaults.size);
    const defaultFlags = optional(0x20, 4, defaults.flags);
    const start =
      base === null
        ? flags & 0x20000
          ? moof.start
          : previousEnd
        : base - position;

    const tfdt = find(data, traf, "tfdt")?.content;
    let time = tfdt
      ? number(data, tfdt + 4, data[tfdt] == 1 ? 8 : 4)
      : (track.next ?? 0);
    const times = [];
    const offsets = [];
    const sizes = [];
    const keys = [];
    const parts = [];
    let duration = 0;
    previousEnd = start;
    for (const trun of boxes(data, traf.content, traf.end)) {
      if (trun.type != "trun") {
        continue;
      }
      const has = number(data, trun.content + 1, 3);
      const count = number(data, trun.content + 4, 4);
      at = trun.content + 8;
      let from = previousEnd;
      if (has & 0x01) {
        from = start + view.getInt32(at);
        at += 4;
      }
      let firstFlags = defaultFlags;
      if (has & 0x04) {
        firstFlags = number(data, at, 4);
        at += 4;
      }
      const width = [0x100, 0x200, 0x400, 0x800].filter(f => has & f).length;
      total += count;
      assert(
        at + count * width * 4 <= trun.end && total <= data.length,
        "has a fragment that is cut off"
      );
      let size = 0;
      for (let i = 0; i < count; i++) {
        const next = (flag, fallback) => {
          if (!(has & flag)) {
            return fallback;
          }
          at += 4;
          return view.getUint32(at - 4);
        };
        duration = next(0x100, defaultDuration);
        const length = next(0x200, defaultSize);
        const own = next(0x400, i ? defaultFlags : firstFlags);
        // Version 0 should have no negative numbers, see above.
        offsets.push(next(0x800, 0) | 0);
        times.push(time);
        sizes.push(length);
        keys.push(own & NOT_KEY ? 0 : 1);
        time += duration;
        size += length;
      }
      assert(
        from >= 0 && from + size <= data.length,
        "has a fragment without its content"
      );
      parts.push(data.subarray(from, from + size));
      previousEnd = from + size;
    }
    track.next = time;
    if (times.length) {
      yield {
        track,
        entry: track.entries[description - 1] ?? track.entries[0],
        times: Float64Array.from(times),
        offsets: Int32Array.from(offsets),
        sizes: Uint32Array.from(sizes),
        keys: Uint8Array.from(keys),
        last: duration,
        data: parts,
      };
    }
  }
}

// -----------------------------------------------------------------------------

export class Mp4Reader {
  tracks = new Map();
  #kinds;
  #check;
  #rest = new Uint8Array(0);
  #position = 0; // of #rest in the file
  #chunks = null; // of a file with one table
  #next = 0; // the first of them that has not been read yet
  #ahead = 0; // bytes that nobody needs, before the next box

  static fits = data =>
    data.length >= 8 &&
    "ftyp styp moov moof sidx emsg free skip wide mdat prft pdin"
      .split(" ")
      .includes(letters(data, 4));

  /**
   * `kinds` are the kinds of tracks that are read from a file with a table.
   * `check(data)` throws if a box says that the content is protected.
   */
  constructor(kinds, check) {
    this.#kinds = kinds;
    this.#check = check;
  }

  /** Read the box 'moov', if it comes before its turn. */
  open(header) {
    this.#check(header);
    const { tracks, fragments } = readHeader(header);
    this.tracks = tracks;
    if (!fragments) {
      const wanted = [...tracks.values()].filter(({ kind }) =>
        this.#kinds.includes(kind)
      );
      const count = wanted.reduce(
        (sum, track) => sum + countSamples(header, track),
        0
      );
      assert(count <= MAX_SAMPLES, "has too many samples");
      const chunks = wanted.flatMap(track => readTable(header, track));
      // Some files with fragments don't say that they have them.
      if (chunks.length) {
        this.#chunks = chunks.sort((a, b) => a.offset - b.offset);
      }
    }
  }

  /**
   * Take the next bytes of the file, and return the runs that are complete.
   * `isPiece`: the data is a piece of a stream, and complete in itself.
   */
  read(data, isPiece = false) {
    if (isPiece) {
      this.#rest = new Uint8Array(0);
      this.#position = 0;
    } else if (this.#ahead) {
      data = this.#skipAhead(data);
    }
    this.#rest = this.#rest.length ? concat([this.#rest, data]) : data;
    const runs = [];
    if (!this.#chunks) {
      this.#skip(this.#readBoxes(this.#rest, runs, isPiece));
    }
    if (this.#chunks) {
      this.#skip(this.#readChunks(this.#rest, runs));
    }
    return runs;
  }

  #skip(length) {
    this.#rest = this.#rest.subarray(length);
    this.#position += length;
  }

  /** The bytes that belong to a box which nobody needs. */
  #skipAhead(data) {
    const length = Math.min(this.#ahead, data.length);
    this.#ahead -= length;
    this.#position += length;
    return data.subarray(length);
  }

  flush = () => [];

  /** Forget a box that is incomplete. */
  restart() {
    this.#rest = new Uint8Array(0);
    this.#ahead = 0;
  }

  #readChunks(data, runs) {
    const end = this.#position + data.length;
    const ready = new Map(); // table -> its chunks and their content
    for (; this.#next < this.#chunks.length; this.#next++) {
      const chunk = this.#chunks[this.#next];
      if (chunk.offset + chunk.size > end) {
        break;
      }
      const start = chunk.offset - this.#position;
      assert(start >= 0, "has chunks in a strange order");
      if (!ready.has(chunk.table)) {
        ready.set(chunk.table, { chunks: [], parts: [] });
      }
      const { chunks, parts } = ready.get(chunk.table);
      const isNext =
        !chunks.length ||
        (chunks.at(-1).end == chunk.first && chunks[0].entry == chunk.entry);
      if (!isNext) {
        runs.push(runOf(chunks.splice(0), parts.splice(0)));
      }
      chunks.push(chunk);
      parts.push(data.subarray(start, start + chunk.size));
    }
    for (const { chunks, parts } of ready.values()) {
      runs.push(runOf(chunks, parts));
    }
    const next = this.#chunks[this.#next]?.offset ?? end;
    return Math.max(0, Math.min(next, end) - this.#position);
  }

  #readBoxes(data, runs, isPiece) {
    let used = 0;
    let moof = null;
    while (data.length - used >= 8) {
      let size = number(data, used, 4);
      if (size == 1 && data.length - used >= 16) {
        size = number(data, used + 8, 8);
      }
      const type = letters(data, used + 4);
      size ||= isPiece ? data.length - used : Infinity;
      assert(size >= 8, "has a box without a size");
      if (used + size > data.length) {
        if (!isPiece) {
          if (!["moov", "moof"].includes(type) && !moof) {
            this.#ahead = used + size - data.length;
            return data.length;
          }
          assert(size <= MAX_WAITING, "has a part that is too large");
          break; // The rest comes later.
        }
        assert(type == "mdat" && moof, "is cut off");
        size = data.length - used;
      }
      if (type == "moov") {
        this.open(data.subarray(used, used + size));
        if (this.#chunks) {
          return used + size;
        }
      } else if (type == "moof" || type == "pssh") {
        this.#check(data.subarray(used, used + size));
        moof =
          type == "moof" ? boxes(data, used, used + size).next().value : moof;
      } else if (type == "mdat" && moof) {
        const end = data.subarray(0, used + size);
        runs.push(...readFragment(end, moof, this.tracks, this.#position));
        moof = null;
      }
      used += size;
    }
    // A fragment is read together with its content.
    return moof ? moof.start : used;
  }
}
