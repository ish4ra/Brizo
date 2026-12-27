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
      Damaged: ({ message }) => toProblem("media-error-damaged", message),
      Unsupported: ({ message }) =>
        toProblem("media-error-unsupported", message),
    });
  }

  /** `sources`: the kinds of tracks wanted from each source. See remuxer.mjs. */
  open(path, sources) {
    return this.#worker.post("open", [path, sources]);
  }

  /**
   * Add bytes of a source: an ArrayBuffer, which moves to the worker. `secret` is
   * {key, iv} if they are encrypted with AES-128, or null.
   */
  add(source, data, options, secret = null) {
    const args = [source, data, options, secret];
    return this.#worker.post("add", args, null, [data]);
  }

  finish(options) {
    return this.#worker.post("finish", [options]);
  }

  close() {
    this.#worker.terminate();
  }
}
