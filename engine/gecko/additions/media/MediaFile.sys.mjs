/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * A file with a video or a sound that is made from many parts. A worker puts
 * them together, so that the browser stays quick meanwhile. No other program is
 * needed. See content/media/worker.mjs.
 */

import { Protected } from "./Drm.sys.mjs";
import { MediaError } from "./MediaShared.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  BasePromiseWorker: "resource://gre/modules/PromiseWorker.sys.mjs",
});

const WORKER = "chrome://browser/content/additions/media/worker.mjs";

function toProblem(id, message) {
  console.error(`Media Grabber: ${message}`);
  return new MediaError(id);
}

export class MediaFile {
  #worker = new lazy.BasePromiseWorker(WORKER, { type: "module" });

  constructor() {
    Object.assign(this.#worker.ExceptionHandlers, {
      Protected: ({ system }) => new Protected(system ?? "encryption"),
      Missing: ({ message: kind }) =>
        new MediaError(
          kind == "audio" ? "media-error-no-audio" : "media-error-no-video"
        ),
      Damaged: ({ message }) => toProblem("media-error-damaged", message),
      Unsupported: ({ message }) =>
        toProblem("media-error-unsupported", message),
    });
  }

  /**
   * `sources` has the kinds of tracks that are wanted from each source, and
   * `height` is the wanted quality, if a source can change it.
   */
  open(path, sources, height = null) {
    return this.#worker.post("open", [path, sources, height]);
  }

  /**
   * Add bytes of a source: an ArrayBuffer, which moves to the worker. `secret`
   * is {key, iv} if they are encrypted with AES-128, or null.
   */
  add(source, data, options, secret = null) {
    const args = [source, data, options, secret];
    return this.#worker.post("add", args, null, [data]);
  }

  /**
   * What the file still needs if it lasts so many seconds: [{from, to, why}].
   * See restOf() in content/media/arrange.mjs.
   */
  rest(duration) {
    return this.#worker.post("rest", [duration]);
  }

  /** What should be loaded once more: [{from, to}] in seconds */
  partsToLoad(duration) {
    return this.#worker.post("partsToLoad", [duration]);
  }

  /** `needs` is a kind of track that must be there, or null. */
  finish({ title, needs }) {
    return this.#worker.post("finish", [{ title, needs }]);
  }

  close() {
    this.#worker.terminate();
  }
}
