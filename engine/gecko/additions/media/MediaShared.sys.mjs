/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** For several parts of the Media Grabber: errors, and copies of responses. */

import { MAX_SIZE } from "./Manifests.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  NetUtil: "resource://gre/modules/NetUtil.sys.mjs",
  clearInterval: "resource://gre/modules/Timer.sys.mjs",
  setInterval: "resource://gre/modules/Timer.sys.mjs",
});

const BLOCK = 8192;
const MAX_START = 256 * 1024; // bytes that say what is in a file
const LOOK_EVERY = 250; // milliseconds
const MAX_LOOKS = 8;
// What Firefox can unpack: the names in the header Content-Encoding
const PACKINGS = ["gzip", "x-gzip", "deflate", "br", "zstd"];

/** `id` and `args` belong to a text in additions.ftl. */
export class MediaError extends Error {
  constructor(id, args) {
    super(id);
    this.name = "MediaError";
    this.id = id;
    this.args = args;
  }
}

/**
 * For what goes wrong on websites and is no news to anybody. Mistakes in this
 * code still go to the console, where people and tests can find them.
 */
export function ignore(error) {
  if (error instanceof ReferenceError || error instanceof TypeError) {
    console.error(error);
  }
}

export const attempt = (read, fallback) => {
  try {
    return read();
  } catch {
    return fallback;
  }
};

/**
 * Collects a text that arrives in parts, and calls back with it, or with null
 * if it didn't arrive completely. A text that is too long ends early. It is
 * still a little longer than allowed then, so that its reader notices.
 */
class TextCollector {
  #callback;
  #decoder = new TextDecoder();
  #text = "";

  constructor(callback) {
    this.#callback = callback;
  }

  onStartRequest() {}

  onDataAvailable(_request, stream, _offset, count) {
    const data = lazy.NetUtil.readInputStream(stream, count);
    this.#text += this.#decoder.decode(data, { stream: true });
    if (this.#text.length > MAX_SIZE) {
      throw Components.Exception(
        "The text is too long",
        Cr.NS_ERROR_FILE_TOO_BIG
      );
    }
  }

  onStopRequest(_request, status) {
    const isUsable =
      Components.isSuccessCode(status) || this.#text.length > MAX_SIZE;
    this.#callback(isUsable ? this.#text : null);
  }
}

/**
 * How a response was packed for the way. A page unpacks it in its own process,
 * so everybody who listens before that has to do the same.
 */
function packingsOf(channel) {
  const { applyConversion, hasContentDecompressed } = channel.QueryInterface(
    Ci.nsIEncodedChannel
  );
  if (
    applyConversion ||
    hasContentDecompressed ||
    // A service worker of the page has made this response, or unpacked it.
    channel instanceof Ci.nsIInterceptedChannel
  ) {
    return [];
  }
  return attempt(() => channel.getResponseHeader("Content-Encoding"), "")
    .toLowerCase()
    .split(/[\s,]+/)
    .filter(packing => PACKINGS.includes(packing));
}

/** Unpack the content of a storage stream, and give it to a listener. */
function unpack(storage, packings, listener) {
  const converters = Cc["@mozilla.org/streamConverters;1"].getService(
    Ci.nsIStreamConverterService
  );
  // The server's last step is the first one here.
  for (const packing of packings) {
    listener = converters.asyncConvertData(
      packing,
      "uncompressed",
      listener,
      null
    );
  }
  let status = Cr.NS_OK;
  listener.onStartRequest(null);
  try {
    const { length } = storage;
    listener.onDataAvailable(null, storage.newInputStream(0), 0, length);
  } catch (error) {
    status = error.result || Cr.NS_ERROR_FAILURE;
  }
  listener.onStopRequest(null, status);
}

/**
 * Copies up to `limit` bytes of a response that a page gets. The page notices
 * nothing. `onStop(isComplete)` is called at the end. Returns the storage
 * stream that they go to, or null if it is too late to look at this response.
 */
function copy(channel, limit, onStop) {
  const storage = Cc["@mozilla.org/storagestream;1"].createInstance(
    Ci.nsIStorageStream
  );
  storage.init(BLOCK, limit, null);
  const sink = storage.getOutputStream(0);
  const tee = Cc["@mozilla.org/network/stream-listener-tee;1"].createInstance(
    Ci.nsIStreamListenerTee
  );
  let listener;
  try {
    listener = channel
      .QueryInterface(Ci.nsITraceableChannel)
      .setNewListener(tee, /* aMustApplyContentConversion */ true);
  } catch {
    return null;
  }
  // The tee stops copying when the storage is full.
  tee.init(listener, sink, {
    onStartRequest() {},
    onStopRequest(_, status) {
      attempt(() => sink.close());
      onStop(Components.isSuccessCode(status));
    },
  });
  return storage;
}

/** Calls back with the text of a response, if it arrives completely. */
export function copyText(channel, callback) {
  const storage = copy(channel, MAX_SIZE + BLOCK, isComplete => {
    if (isComplete && storage.length) {
      const collector = new TextCollector(text => text && callback(text));
      unpack(storage, packingsOf(channel), collector);
    }
  });
}

/**
 * Calls back with the first bytes of a file while the rest of it still arrives,
 * and again with more of them until `callback(bytes, isLast)` returns true.
 */
export function copyStart(channel, callback) {
  let looks = 0;
  const look = isLast => {
    isLast ||= ++looks >= MAX_LOOKS || storage.length >= MAX_START;
    const { length } = storage;
    const bytes = length
      ? lazy.NetUtil.readInputStream(storage.newInputStream(0), length)
      : new ArrayBuffer(0);
    if (callback(new Uint8Array(bytes), isLast) || isLast) {
      lazy.clearInterval(timer);
      timer = null;
    }
  };
  let timer = null;
  const storage =
    !packingsOf(channel).length &&
    copy(channel, MAX_START, () => timer && look(true));
  if (!storage) {
    callback(new Uint8Array(0), true);
    return;
  }
  timer = lazy.setInterval(() => look(false), LOOK_EVERY);
}
