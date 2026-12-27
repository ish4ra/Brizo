/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Puts the pieces of a stream, or separate files with pictures and sound,
 * together into one MP4 file. Nothing is encoded again.
 */

import { Unsupported } from "./bytes.mjs";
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
  #sources;
  #check;
  #offsets = new Map(); // clock -> seconds until it begins

  /**
   * `write(parts)` puts bytes at the end of the file. `sources` has the kinds of
   * tracks that are wanted from each source, like [["video"], ["audio"]].
   * `check(data)` throws if the beginning of a file, or a box, is protected.
   */
  constructor(write, sources, check) {
    this.#writer = new Mp4Writer(write);
    this.#sources = sources.map(kinds => new Source(kinds));
    this.#check = check;
  }

  async open() {
    const isSound = this.#sources.every(({ kinds }) => !kinds.includes("video"));
    await this.#writer.open({ isSound });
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
    const { isHeader, isPiece, isRestart, clock = "", start, offset = 0 } = options;
    const source = this.#sources[index];
    if (isRestart) {
      source.reader?.restart();
      if (source.needsOther(data)) {
        await this.#finishSource(source, index);
      }
    }
    if (source.clock !== clock) {
      await this.#finishSource(source, index);
      source.clock = clock;
    }
    if (isHeader) {
      await this.#finishSource(source, index);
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
      await this.#write(source, index, source.reader.read(data, isPiece));
    }
  }

  async #finishSource(source, index) {
    if (source.reader) {
      await this.#write(source, index, source.reader.flush());
      source.reader = null;
    }
  }

  async #write(source, index, runs) {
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
      const key = `${index}-${run.track.kind}`;
      await this.#writer.add(key, run, timeOf(run) + shift);
    }
  }

  /** Write the rest. Returns {duration}. */
  async finish(options) {
    for (const [index, source] of this.#sources.entries()) {
      await this.#finishSource(source, index);
    }
    return this.#writer.finish(options);
  }
}
