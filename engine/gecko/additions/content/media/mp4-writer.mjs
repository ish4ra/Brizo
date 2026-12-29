/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Writes an ordinary MP4 file: the content first, and one table for everything
 * at the end. Every player and every program for videos can read such files.
 * Pictures and sounds are copied as they are, so nothing loses quality.
 */

import { arrange, lengthOf, restOf, timeOf } from "./arrange.mjs";
import {
  ascii,
  assert,
  concat,
  isEqual,
  letters,
  sizeOf,
  u16,
  u32,
  u64,
  u8,
  viewOf,
  zeros,
} from "./bytes.mjs";
import { boxes } from "./mp4.mjs";

const MOVIE_SCALE = 1000; // units per second
const FLUSH_AT = 8 * 1024 ** 2; // bytes of content that are written together
const MAX_CHUNK = 1024 ** 2; // bytes that a player has to load at once
const MAX_REORDERED = 64; // pictures that can be shown before an earlier one
const MAX_LEAD = 0.5; // seconds of sound before the first picture
// Tiny differences come from clocks that count in different units.
const TOLERANCE = 0.0005; // seconds

export const box = (type, ...contents) =>
  concat([u32(8 + sizeOf(contents)), ascii(type), ...contents]);

const fullBox = (type, version, flags, ...contents) =>
  box(type, u8(version), u32(flags).subarray(1), ...contents);

/** Rows with `width` numbers of four bytes, after their count. */
function table(rows, width = 1) {
  const data = new Uint8Array(4 + rows.length * 4);
  const view = viewOf(data);
  view.setUint32(0, rows.length / width);
  for (let i = 0; i < rows.length; i++) {
    view.setInt32(4 + i * 4, rows[i]);
  }
  return data;
}

/** A number of eight bytes, for a table with numbers of four bytes */
const halves = value => [Math.floor(value / 2 ** 32), value % 2 ** 32];

/** [count, value, count, value, ...] */
function countEqual(values) {
  const rows = [];
  for (const value of values) {
    if (rows.length && rows.at(-1) == value) {
      rows[rows.length - 2]++;
    } else {
      rows.push(1, value);
    }
  }
  return rows;
}

const languageBits = code =>
  [...(/^[a-z]{3}$/.test(code) ? code : "und")].reduce(
    (bits, letter) => bits * 32 + letter.charCodeAt(0) - 0x60,
    0
  );

/**
 * Apple's players only know 'hvc1' and 'avc1'. The other two names say that the
 * description of the pictures may also be among them. If it is in the entry as
 * well, both names are right.
 */
function cleanEntry(entry) {
  const [name, description, countAt] =
    { hev1: ["hvc1", "hvcC", 22], avc3: ["avc1", "avcC", 5] }[
      letters(entry, 4)
    ] ?? [];
  const found =
    name && boxes(entry, 86).find(({ type }) => type == description);
  if (found && entry[found.content + countAt] & 31) {
    entry = entry.slice();
    entry.set(ascii(name), 4);
  }
  return entry;
}

/** The number that people know for a quality, as in Items.sys.mjs */
const qualityOf = ({ width, height }) =>
  Math.max(Math.min(width, height), Math.max(width, height) * (9 / 16));

class TrackWriter {
  runs = [];
  entries = []; // {entry, track, length}: a run has the number of one of them

  /** `track` is the first one. Its clock counts for all of them. */
  constructor(track, height) {
    this.track = track;
    this.height = height;
  }

  add(run, track, entry) {
    run.entry = this.entries.findIndex(known => isEqual(known.entry, entry));
    if (run.entry < 0) {
      run.entry = this.entries.push({ entry, track, length: 0 }) - 1;
    }
    this.entries[run.entry].length += lengthOf(run);
    this.runs.push(run);
  }

  /** The entry with the quality nearest to the wanted one, or the usual one. */
  get #best() {
    const distanceOf = ({ track }) =>
      this.height && track.height
        ? Math.abs(qualityOf(track) - this.height)
        : 0;
    const [best] = this.entries.toSorted(
      (a, b) => distanceOf(a) - distanceOf(b) || b.length - a.length
    );
    return this.entries.indexOf(best);
  }

  #arrange() {
    return arrange(this.runs, this.#best, this.track.timescale);
  }

  /** See restOf() in arrange.mjs. Here, the times are in seconds. */
  rest(duration) {
    const { timescale } = this.track;
    const parts = this.#arrange();
    return restOf(parts, this.#best, timescale, duration * timescale).map(
      ({ from, to, why }) => ({
        from: from / timescale,
        to: to / timescale,
        why,
      })
    );
  }

  /** The tables of the track, after everything has been written. */
  finish() {
    const { timescale } = this.track;
    const parts = this.#arrange();
    // Some players only know the first entry, so there are no others in vain.
    this.used = [...new Set(parts.map(({ run }) => run.entry))];
    const sizes = [];
    const keys = [];
    const times = [];
    const offsets = [];
    const chunks = []; // {offset, count, entry}
    let last = 0;
    for (const { run, from, to } of parts) {
      const entry = this.used.indexOf(run.entry);
      let position = run.position;
      let chunk = null;
      for (let i = 0; i < to; i++) {
        const size = run.sizes[i];
        if (i >= from) {
          if (!chunk || (chunk.size && chunk.size + size > MAX_CHUNK)) {
            chunk = { offset: position, size: 0, count: 0, entry };
            chunks.push(chunk);
          }
          chunk.size += size;
          chunk.count++;
          sizes.push(size);
          keys.push(run.keys[i]);
          times.push(Math.round(timeOf(run, i)));
          offsets.push(run.offsets[i]);
        }
        position += size;
      }
      last = run.last;
    }
    const count = times.length;
    assert(count, "has a track without content");
    // When the first picture is shown can differ from when it is decoded.
    let shown = Infinity;
    for (let i = 0; i < Math.min(count, MAX_REORDERED); i++) {
      shown = Math.min(shown, times[i] + offsets[i]);
    }
    const lead = Math.max(0, times[0] - shown);
    const durations = new Array(count);
    let end = 0;
    for (let i = 0; i < count; i++) {
      // Time never goes back, not even in a damaged stream.
      if (i + 1 < count && times[i + 1] <= times[i]) {
        offsets[i + 1] += times[i + 1] - times[i] - 1;
        times[i + 1] = times[i] + 1;
      }
      durations[i] =
        i + 1 < count ? times[i + 1] - times[i] : Math.max(1, Math.round(last));
      offsets[i] += lead;
      end = Math.max(end, times[i] + offsets[i] + durations[i]);
    }
    this.start = shown / timescale; // seconds
    // In units of the track, counted from its first sample
    this.duration = times.at(-1) + durations.at(-1) - times[0];
    this.mediaStart = shown - times[0] + lead;
    this.mediaEnd = end - times[0];
    return this.#tables({ sizes, keys, offsets, durations, chunks });
  }

  #tables({ sizes, keys, offsets, durations, chunks }) {
    const { kind } = this.track;
    const places = chunks.map(({ offset }) => offset);
    const groups = []; // [first chunk, samples in each chunk, entry]
    chunks.forEach(({ count, entry }, i) => {
      if (groups.at(-2) != count || groups.at(-1) != entry + 1) {
        groups.push(i + 1, count, entry + 1);
      }
    });
    const entries = this.used.map(number => this.entries[number].entry);
    const parts = [
      fullBox("stsd", 0, 0, u32(entries.length), ...entries),
      fullBox("stts", 0, 0, table(countEqual(durations), 2)),
    ];
    if (offsets.some(offset => offset)) {
      const version = offsets.some(offset => offset < 0) ? 1 : 0;
      parts.push(fullBox("ctts", version, 0, table(countEqual(offsets), 2)));
    }
    if (kind == "video" && !keys.every(key => key)) {
      const positions = keys.flatMap((key, i) => (key ? [i + 1] : []));
      parts.push(fullBox("stss", 0, 0, table(positions)));
    }
    parts.push(
      fullBox("stsc", 0, 0, table(groups, 3)),
      fullBox("stsz", 0, 0, u32(0), table(sizes)),
      places.some(place => place > 0xffffffff)
        ? fullBox("co64", 0, 0, table(places.flatMap(halves), 2))
        : fullBox("stco", 0, 0, table(places))
    );
    return box("stbl", ...parts);
  }

  /** The box 'trak'. `begin`: where the whole file begins, in seconds. */
  toBox(id, stbl, begin) {
    const { kind, timescale, language } = this.track;
    // Pictures of several qualities are shown as large as the best of them.
    const [{ display, width, height }] = this.used
      .map(number => this.entries[number].track)
      .sort((a, b) => b.width * b.height - a.width * a.height);
    const isVideo = kind == "video";
    const pause = this.start - begin;
    let mediaStart = this.mediaStart;
    const edits = [];
    if (pause > TOLERANCE) {
      edits.push(Math.round(pause * MOVIE_SCALE), -1, 0x10000);
    } else if (pause < -TOLERANCE) {
      mediaStart += Math.round(-pause * timescale);
    }
    const length = Math.max(0, this.mediaEnd - mediaStart) / timescale;
    this.seconds = length + Math.max(0, pause);
    if (edits.length || mediaStart) {
      edits.push(Math.round(length * MOVIE_SCALE), mediaStart, 0x10000);
    }
    const identity = [0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000];
    const shape = display ?? [
      ...identity.map(u32),
      u32((width ?? 0) * 0x10000),
      u32((height ?? 0) * 0x10000),
    ];
    return box(
      "trak",
      fullBox(
        "tkhd",
        0,
        3, // switched on, and part of the film
        zeros(8),
        u32(id),
        zeros(4),
        u32(Math.round(this.seconds * MOVIE_SCALE)),
        zeros(8),
        u16(0),
        u16(isVideo ? 0 : 1), // tracks to choose from
        u16(isVideo ? 0 : 0x100), // volume
        u16(0),
        ...(display ? [shape] : shape)
      ),
      ...(edits.length
        ? [box("edts", fullBox("elst", 0, 0, table(edits, 3)))]
        : []),
      box(
        "mdia",
        fullBox(
          "mdhd",
          this.duration > 0xffffffff ? 1 : 0,
          0,
          ...(this.duration > 0xffffffff
            ? [zeros(16), u32(timescale), u64(this.duration)]
            : [zeros(8), u32(timescale), u32(this.duration)]),
          u16(languageBits(language)),
          u16(0)
        ),
        fullBox(
          "hdlr",
          0,
          0,
          u32(0),
          ascii(isVideo ? "vide" : "soun"),
          zeros(12),
          ascii(isVideo ? "Video\0" : "Sound\0")
        ),
        box(
          "minf",
          isVideo
            ? fullBox("vmhd", 0, 1, zeros(8))
            : fullBox("smhd", 0, 0, zeros(4)),
          box("dinf", fullBox("dref", 0, 0, u32(1), fullBox("url ", 0, 1))),
          stbl
        )
      )
    );
  }
}

/** The title, in the form that Apple has invented and all programs read. */
function titleBox(title) {
  const text = new TextEncoder().encode(title);
  return box(
    "udta",
    fullBox(
      "meta",
      0,
      0,
      fullBox("hdlr", 0, 0, u32(0), ascii("mdirappl"), zeros(9)),
      box("ilst", box("\xa9nam", box("data", u32(1), u32(0), text)))
    )
  );
}

export class Mp4Writer {
  #write;
  #tracks = new Map(); // kind -> TrackWriter
  #pending = []; // parts of the content that are not written yet
  #pendingRuns = [];
  #size = 0; // of the pending parts
  #position = 0; // in the file
  #height;

  /**
   * `write(parts)` puts bytes at the end of the file. `height` is the wanted
   * quality, if the pictures can come in several ones.
   */
  constructor(write, height = null) {
    this.#write = write;
    this.#height = height;
  }

  /** `isSound`: there will be no pictures. */
  async open({ isSound }) {
    const brand = isSound ? "M4A " : "isom";
    const kinds = [
      "isom",
      "iso2",
      "mp41",
      ...(isSound ? ["mp42", "M4A "] : []),
    ];
    const start = box("ftyp", ascii(brand), u32(512), ascii(kinds.join("")));
    this.#position = start.length;
    await this.#write([start]);
  }

  has = kind => this.#tracks.has(kind);

  /**
   * Add a run to the track of its kind. `start` is when its first sample is
   * decoded, in seconds. Runs can come in any order.
   */
  async add(run, start) {
    const { track } = run;
    let writer = this.#tracks.get(track.kind);
    if (!writer) {
      writer = new TrackWriter(track, this.#height);
      this.#tracks.set(track.kind, writer);
    }
    // All runs of a track count with the clock of its first run.
    const factor = writer.track.timescale / track.timescale;
    const scale = values =>
      factor == 1 ? values : values.map(value => Math.round(value * factor));
    const own = {
      start: start * writer.track.timescale,
      times: scale(run.times),
      offsets: scale(run.offsets),
      sizes: run.sizes,
      keys: run.keys,
      last: run.last * factor,
      position: this.#size, // for now, among the pending parts
    };
    writer.add(own, track, cleanEntry(run.entry));
    this.#pendingRuns.push(own);
    for (const part of run.data) {
      this.#pending.push(part);
    }
    this.#size += sizeOf(run.data);
    if (this.#size >= FLUSH_AT) {
      await this.#flush();
    }
  }

  async #flush() {
    if (!this.#size) {
      return;
    }
    const header = box("mdat");
    const isLong = this.#size + header.length > 0xffffffff;
    assert(!isLong, "has a sample that is too large");
    header.set(u32(this.#size + header.length));
    for (const run of this.#pendingRuns) {
      run.position += this.#position + header.length;
    }
    const parts = [header, ...this.#pending];
    this.#position += header.length + this.#size;
    this.#pending = [];
    this.#pendingRuns = [];
    this.#size = 0;
    await this.#write(parts);
  }

  /** What the tracks still need: [{from, to, why}]. See arrange.mjs. */
  rest = duration =>
    [...this.#tracks.values()].flatMap(track => track.rest(duration));

  /** Write the tables. Returns {duration}. */
  async finish({ title = "" } = {}) {
    await this.#flush();
    assert(this.#tracks.size, "has no pictures and no sound");
    // Pictures first, as most programs do it
    const tracks = [...this.#tracks.values()].sort(
      (a, b) => (b.track.kind == "video") - (a.track.kind == "video")
    );
    const tables = tracks.map(track => track.finish());
    // The film begins with its first picture. A little sound before it is only
    // there for the decoder. Much more than that belongs to the film.
    const begin = Math.max(
      0,
      tracks.reduce(
        (first, { start }) => (start < first - MAX_LEAD ? start : first),
        tracks[0].start
      )
    );
    const boxes = tracks.map((track, i) =>
      track.toBox(i + 1, tables[i], begin)
    );
    const duration = Math.max(...tracks.map(({ seconds }) => seconds));
    const mvhd = fullBox(
      "mvhd",
      0,
      0,
      zeros(8),
      u32(MOVIE_SCALE),
      u32(Math.round(duration * MOVIE_SCALE)),
      u32(0x10000), // speed
      u16(0x100), // volume
      zeros(10),
      ...[0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000].map(u32),
      zeros(24),
      u32(tracks.length + 1)
    );
    await this.#write([
      box("moov", mvhd, ...boxes, ...(title ? [titleBox(title)] : [])),
    ]);
    return { duration };
  }
}
