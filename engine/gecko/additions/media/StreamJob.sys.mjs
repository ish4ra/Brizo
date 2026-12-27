/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Makes one file from a stream in pieces, or from separate files for pictures
 * and sound. It loads several pieces at a time, and a worker puts them together
 * in the right order. The browser does all of it: no other program is needed.
 */

import { Protected } from "./Drm.sys.mjs";
import { loadData, loadText, request, retry } from "./MediaLoader.sys.mjs";
import { MediaError } from "./MediaShared.sys.mjs";
import { dashPieces, hlsPieces } from "./Pieces.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  BasePromiseWorker: "resource://gre/modules/PromiseWorker.sys.mjs",
});

const WORKER = "chrome://browser/content/additions/media/worker.mjs";
const AT_ONCE = 6; // requests
const FIRST_PART = 1024 ** 2; // bytes of a file
const PART = 4 * 1024 ** 2;
const MAX_TABLE = 128 * 1024 ** 2;
const KEY_LENGTH = 16;

/** The header of the box at the beginning of `data`: {type, size}. */
function readBox(data) {
  const view = new DataView(data);
  const size = view.getUint32(0);
  return {
    type: String.fromCharCode(...new Uint8Array(data, 4, 4)),
    size: size == 1 ? Number(view.getBigUint64(8)) : size,
  };
}

const sameFile = (a, b) =>
  a?.url == b?.url && String(a?.range) == String(b?.range);

/**
 * A source of a job. `load(range, options)` gives a part of a file: from the
 * web, or from the disk if the server can only send all of it.
 */
class FileSource {
  constructor(url, source, copyPath) {
    this.url = url;
    this.source = source;
    this.copyPath = copyPath;
    this.isCopied = false;
  }

  async load([first, last], options) {
    if (this.isCopied) {
      const maxBytes = last - first + 1;
      const data = await IOUtils.read(this.copyPath, {
        offset: first,
        maxBytes,
      });
      return data.buffer;
    }
    const range = [first, last];
    return (await loadData(this.url, this.source, { ...options, range })).data;
  }

  /** The size of the file. Finds out how the server can send it. */
  async open(options) {
    try {
      const range = [0, FIRST_PART - 1];
      const answer = await loadData(this.url, this.source, {
        ...options,
        range,
      });
      if (answer.total) {
        return { size: answer.total, start: answer.data };
      }
    } catch (error) {
      if (error.id != "media-error-ranges") {
        throw error;
      }
    }
    await retry(async () => {
      await IOUtils.write(this.copyPath, new Uint8Array(0));
      await request(this.url, this.source, {
        signal: options.signal,
        onData: data =>
          IOUtils.write(this.copyPath, new Uint8Array(data), {
            mode: "append",
          }),
      });
    }, options.signal);
    this.isCopied = true;
    const { size } = await IOUtils.stat(this.copyPath);
    return { size, start: await this.load([0, FIRST_PART - 1], options) };
  }

  /**
   * MP4 files have a table that says where everything is. Returns [first byte,
   * last byte] if it comes after the content, so that it is needed first.
   */
  async findTable(size, start, options) {
    if (start.byteLength < 16 || readBox(start).type != "ftyp") {
      return null;
    }
    let position = 0;
    let isLate = false;
    while (position + 16 <= size) {
      const header =
        position + 16 <= start.byteLength
          ? start.slice(position, position + 16)
          : await this.load([position, position + 15], options);
      const { type, size: length } = readBox(header);
      if (type == "moov") {
        return isLate && length <= MAX_TABLE
          ? [position, position + length - 1]
          : null;
      }
      if (type == "moof" || length < 8) {
        return null;
      }
      isLate ||= type == "mdat";
      position += length;
    }
    return null;
  }
}

export class StreamJob {
  #path;
  #wanted;
  #title;
  #worker = null;
  #items = null;
  #position = 0; // of the next item for the worker
  #keys = new Map(); // address -> the key
  #totals = []; // for each source: {loaded, done, all, size}
  #running = 0; // bytes that have arrived for items that are not complete

  /**
   * `wanted` are the sources: {kinds, source, url, type}, where `type` is "hls",
   * "dash" (with `text` and `id`) or "file". `kinds` are the tracks to take from
   * it. `size` is how many bytes it will probably have, if somebody knows.
   */
  constructor(path, wanted, { title = "" } = {}) {
    this.#path = path;
    this.#wanted = wanted;
    this.#title = title;
  }

  get #paths() {
    return this.#wanted.map((_, i) => `${this.#path}.${i}`);
  }

  /**
   * Work until the file is complete, or until the signal says stop. After that,
   * another run() goes on where this one has ended.
   */
  async run(signal, onProgress) {
    const stop = new AbortController();
    const both = AbortSignal.any([signal, stop.signal]);
    const report = bytes => {
      this.#running += bytes;
      onProgress(...this.#progress());
    };
    try {
      if (!this.#items) {
        const items = await this.#plan({ signal: both });
        this.#startWorker();
        const kinds = this.#wanted.map(wanted => wanted.kinds);
        await this.#worker.post("open", [this.#path, kinds]);
        this.#items = items;
      }
      await this.#work(both, report);
      return await this.#worker.post("finish", [{ title: this.#title }]);
    } finally {
      stop.abort();
      this.#running = 0;
    }
  }

  /** Forget everything. The file stays only if it is complete. */
  async close(isComplete = false) {
    this.#worker?.terminate();
    this.#worker = null;
    this.#items = null;
    this.#position = 0;
    const paths = [...this.#paths, ...(isComplete ? [] : [this.#path])];
    for (const path of paths) {
      await IOUtils.remove(path, { ignoreAbsent: true });
    }
  }

  #startWorker() {
    this.#worker = new lazy.BasePromiseWorker(WORKER, { type: "module" });
    Object.assign(this.#worker.ExceptionHandlers, {
      Protected: ({ system }) => new Protected(system ?? "encryption"),
      Damaged: ({ message }) => this.#toProblem("damaged", message),
      Unsupported: ({ message }) => this.#toProblem("unsupported", message),
    });
  }

  #toProblem(id, message) {
    console.error(`Media Grabber: ${message}`);
    return new MediaError(`media-error-${id}`);
  }

  // --- What has to be loaded ---------------------------------------------------

  async #plan(options) {
    const lists = await Promise.all(
      this.#wanted.map(async (wanted, i) => {
        const list =
          wanted.type == "file"
            ? await this.#planFile(wanted, this.#paths[i], options)
            : await this.#planPieces(wanted, options);
        const all = list.reduce((sum, { weight }) => sum + weight, 0);
        this.#totals[i] = {
          loaded: 0,
          done: 0,
          all,
          size: wanted.type == "file" ? all : (wanted.size ?? null),
        };
        // When its turn comes, so that all sources advance together
        let before = 0;
        for (const item of list) {
          item.index = i;
          item.turn = before / (all || 1);
          before += item.weight;
        }
        return list;
      })
    );
    return lists.flat().sort((a, b) => a.turn - b.turn || a.index - b.index);
  }

  async #planPieces({ type, url, text, id, source }, { signal }) {
    text ??= await loadText(url, source, signal);
    const { pieces, file, offset, isLive } =
      type == "hls" ? hlsPieces(text, url) : dashPieces(text, url, id, parseXML);
    if (file) {
      const copyPath = this.#paths.at(-1);
      return this.#planFile({ url: file, source, offset }, copyPath, {
        signal,
      });
    }
    if (isLive) {
      throw new MediaError("media-error-live");
    }
    if (!pieces.length) {
      throw new MediaError("media-error-manifest-damaged");
    }
    const items = [];
    let last = null;
    for (const piece of pieces) {
      const { url: address, range, start, duration, header, key, clock } = piece;
      const times = type == "hls" ? { start } : { offset };
      if (header && (!sameFile(header, last?.header) || clock != last.clock)) {
        items.push({
          url: header.url,
          range: header.range,
          key: header.key,
          source,
          weight: 0,
          options: { clock, ...times, isHeader: true },
        });
      }
      items.push({
        url: address,
        range,
        key,
        source,
        weight: duration || 0.001,
        options: { clock, ...times, isPiece: true },
      });
      last = piece;
    }
    return items;
  }

  async #planFile({ url, source, offset = 0 }, copyPath, options) {
    const file = new FileSource(url, source, copyPath);
    const { size, start } = await file.open(options);
    const items = [];
    const table = await file.findTable(size, start, options);
    if (table) {
      items.push({ file, range: table, weight: 0, options: { offset, isHeader: true } });
    }
    for (let first = 0; first < size; ) {
      const length = first ? PART : start.byteLength;
      const last = Math.min(first + length, size) - 1;
      items.push({
        file,
        range: [first, last],
        weight: last - first + 1,
        options: { offset, isTable: !!table },
      });
      first = last + 1;
    }
    return items;
  }

  // --- Loading -----------------------------------------------------------------

  async #work(signal, report) {
    const loading = new Map(); // position -> promise
    while (this.#position < this.#items.length) {
      const end = Math.min(this.#position + AT_ONCE, this.#items.length);
      for (let i = this.#position; i < end; i++) {
        if (!loading.has(i)) {
          const promise = this.#load(this.#items[i], signal, report);
          promise.catch(() => {}); // Its turn comes later.
          loading.set(i, promise);
        }
      }
      const { data, secret } = await loading.get(this.#position);
      signal.throwIfAborted();
      loading.delete(this.#position);
      const { index, weight, options } = this.#items[this.#position];
      const { byteLength } = data;
      await this.#worker.post("add", [index, data, options, secret], null, [
        data,
      ]);
      this.#position++;
      const total = this.#totals[index];
      total.loaded += byteLength;
      total.done += weight;
      report(-byteLength);
    }
  }

  async #load({ url, range, key, source, file }, signal, report) {
    let loaded = 0;
    const onProgress = bytes => {
      loaded += bytes;
      report(bytes);
    };
    const options = { signal, onProgress };
    const [data, secret] = await Promise.all([
      file
        ? file.load(range, options)
        : loadData(url, source, { ...options, range }).then(got => got.data),
      key ? this.#loadKey(key, source, signal) : null,
    ]);
    // Some servers send everything, whatever the range was.
    report(data.byteLength - loaded);
    return { data, secret };
  }

  async #loadKey({ url, iv }, source, signal) {
    if (!this.#keys.has(url)) {
      const promise = loadData(url, source, { signal }).then(({ data }) => {
        if (data.byteLength != KEY_LENGTH) {
          throw new MediaError("media-error-damaged");
        }
        return data;
      });
      promise.catch(() => this.#keys.delete(url));
      this.#keys.set(url, promise);
    }
    return { key: await this.#keys.get(url), iv };
  }

  /** [bytes that have arrived, bytes that will arrive, or -1] */
  #progress() {
    let loaded = this.#running;
    let size = 0;
    for (const total of this.#totals) {
      loaded += total.loaded;
      if (total.all && total.done && total.size != total.all) {
        // Nobody knows the size of a stream in pieces, but it can be estimated.
        size += (total.loaded / total.done) * total.all;
      } else {
        size += total.size ?? NaN;
      }
    }
    return [loaded, size ? Math.max(loaded, Math.round(size)) : -1];
  }
}

function parseXML(text) {
  const { documentElement } = new DOMParser().parseFromSafeString(
    text,
    "application/xml"
  );
  return documentElement.localName == "parsererror" ? null : documentElement;
}
