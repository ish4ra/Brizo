/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Puts the pieces of a stream, or separate files with pictures and sound,
 * together into one MP4 file. Nothing is encoded again.
 */

import { Missing, Unsupported } from "./bytes.mjs";
import { Mp4Reader } from "./mp4.mjs";
import { Mp4Writer } from "./mp4-writer.mjs";
import { SoundReader } from "./sound.mjs";
import { TsReader } from "./ts.mjs";
import { WebmReader } from "./webm.mjs";

const READERS = [Mp4Reader, WebmReader, TsReader, SoundReader];
const WRAP = 2 ** 33 / 90000; // seconds until an MPEG clock starts again

/** Pieces that follow each other: a playlist, or a file. */
class Source {
  reader = null;
  clock = null; // the name of the clock that its times come from
  tracks = new Map(); // kind -> number of the track that is used

  constructor(kinds) {
    this.kinds = kinds;
  }

  /** Whether other bytes than before arrive: those of another format. */
  needsOther(data) {
    const Reader = READERS.find(({ fits }) => fits(data));
    return !!Reader && !(this.reader instanceof Reader);
  }

  open(data, check) {
    const Reader = READERS.find(({ fits }) => fits(data));
    if (!Reader) {
      throw new Unsupported("has an unknown format");
    }
    this.reader = new Reader(this.kinds, check);
    this.tracks.clear();
  }

  /** Only the first track of each kind, as players do it. */
  wants({ kind, id }) {
    if (!this.kinds.includes(kind)) {
      return false;
    }
    if (!this.tracks.has(kind)) {
      const first = [...this.reader.tracks.values()].find(
        track => track.kind == kind
      );
      this.tracks.set(kind, first?.id ?? id);
    }
    return this.tracks.get(kind) == id;
  }
}

export class Remuxer {
  #writer;
  #sources; // number -> Source
  #check;
  #offsets = new Map(); // clock -> seconds until it begins

  /**
   * `write(parts)` puts bytes at the end of the file. `sources` has the kinds
   * of tracks that are wanted from each source, like [["video"], ["audio"]]. If
   * more sources appear, the first one stands for them. `check(data)` throws if
   * the beginning of a file, or a box, is protected. `height` is the quality of
   * the pictures that is wanted, if a source can change it.
   */
  constructor(write, sources, check, height = null) {
    this.#writer = new Mp4Writer(write, height);
    this.#sources = new Map(sources.map((kinds, i) => [i, new Source(kinds)]));
    this.#check = check;
  }

  async open() {
    const kinds = [...this.#sources.values()].flatMap(source => source.kinds);
    await this.#writer.open({ isSound: !kinds.includes("video") });
  }

  /**
   * Add the next bytes of a source.
   *   isHeader  They describe the pieces that come after them.
   *   isPiece   They are a complete piece of a stream, not a part of a file.
   *   clock     Pieces with the same clock belong together, in all sources.
   *   start     When the piece begins, in seconds. The first piece of a clock
   *             sets it.
   *   offset    Or how many seconds have to be added to the times in it.
   *   isRestart The last bytes were incomplete, and stay so.
   */
  async add(index, data, options) {
    const {
      isHeader,
      isPiece,
      isRestart,
      clock = "",
      start,
      offset = 0,
    } = options;
    if (!this.#sources.has(index)) {
      this.#sources.set(index, new Source(this.#sources.get(0).kinds));
    }
    const source = this.#sources.get(index);
    if (isRestart) {
      source.reader?.restart();
      if (source.needsOther(data)) {
        await this.#finishSource(source);
      }
    }
    if (source.clock !== clock) {
      await this.#finishSource(source);
      source.clock = clock;
    }
    if (isHeader) {
      await this.#finishSource(source);
    }
    if (!source.reader || isPiece) {
      this.#check(data);
    }
    if (!source.reader) {
      source.open(data, this.#check);
    }
    source.last = { start, offset };
    if (isHeader && source.reader.open) {
      source.reader.open(data);
    } else {
      await this.#write(source, source.reader.read(data, isPiece));
    }
  }

  async #finishSource(source) {
    if (source.reader) {
      await this.#write(source, source.reader.flush());
      source.reader = null;
    }
  }

  async #write(source, runs) {
    runs = runs.filter(({ track }) => source.wants(track));
    if (!runs.length) {
      return;
    }
    const { clock } = source;
    const { start, offset } = source.last;
    const timeOf = ({ times, track: { timescale, shift } }) =>
      times[0] / timescale + shift;
    let shift = offset;
    if (start !== undefined) {
      const first = Math.min(...runs.map(timeOf));
      if (!this.#offsets.has(clock)) {
        this.#offsets.set(clock, start - first);
      }
      shift = this.#offsets.get(clock);
      if (source.reader instanceof TsReader) {
        shift += Math.round((start - first - shift) / WRAP) * WRAP;
      }
    }
    for (const run of runs) {
      await this.#writer.add(run, timeOf(run) + shift);
    }
  }

  /**
   * What the file still needs if it lasts so many seconds: [{from, to, why}].
   * See restOf() in arrange.mjs.
   */
  rest = duration => this.#writer.rest(duration);

  /**
   * Write the rest. `needs` is a kind of track that must be there, or null.
   * Returns {duration}.
   */
  async finish({ title, needs = null } = {}) {
    for (const source of this.#sources.values()) {
      await this.#finishSource(source);
    }
    if (needs && !this.#writer.has(needs)) {
      throw new Missing(needs);
    }
    return this.#writer.finish({ title });
  }
}
