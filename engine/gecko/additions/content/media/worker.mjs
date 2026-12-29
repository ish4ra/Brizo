/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Makes one file from the pieces that StreamJob.sys.mjs loads. It works away
 * from the main thread, so that the browser stays quick meanwhile. Pieces with
 * DRM end the work: this is the only place that writes them.
 */

import { PromiseWorker } from "resource://gre/modules/workers/PromiseWorker.mjs";
import { checkMedia } from "moz-src:///browser/components/additions/media/Drm.sys.mjs";
import { partsToLoad } from "./arrange.mjs";
import { concat } from "./bytes.mjs";
import { Remuxer } from "./remuxer.mjs";

// Errors that StreamJob.sys.mjs can tell apart
const KNOWN = ["Damaged", "Missing", "Protected", "Unsupported"];

let remuxer = null;

/** HLS's own simple encryption. Its key is a file that everybody can load. */
async function decrypt(data, { key, iv }) {
  const secret = await crypto.subtle.importKey("raw", key, "AES-CBC", false, [
    "decrypt",
  ]);
  return crypto.subtle.decrypt({ name: "AES-CBC", iv }, secret, data);
}

const methods = {
  /** See remuxer.mjs. */
  async open(path, sources, height) {
    await IOUtils.write(path, new Uint8Array(0));
    remuxer = new Remuxer(
      parts => IOUtils.write(path, concat(parts), { mode: "append" }),
      sources,
      checkMedia,
      height
    );
    await remuxer.open();
  },

  /** `secret` is {key, iv}, or null. */
  async add(source, data, options, secret) {
    if (secret) {
      data = await decrypt(data, secret);
    }
    await remuxer.add(source, new Uint8Array(data), options);
  },

  rest: duration => remuxer.rest(duration),

  partsToLoad: duration => partsToLoad(remuxer.rest(duration), duration),

  finish: options => remuxer.finish(options),
};

const worker = new PromiseWorker.AbstractWorker();
worker.dispatch = async (method, args = []) => {
  try {
    return await methods[method](...args);
  } catch (error) {
    if (KNOWN.includes(error.name)) {
      const { name: exn, message, system } = error;
      error.toMsg = () => ({ exn, message, system });
    }
    throw error;
  }
};
worker.postMessage = (message, ...transfers) =>
  self.postMessage(message, ...transfers);
worker.close = () => self.close();
self.addEventListener("message", message => worker.handleMessage(message));
self.addEventListener("unhandledrejection", error => {
  throw error.reason;
});
