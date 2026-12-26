/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** What several parts of the Media Grabber need: errors, and texts from the web. */

import { MAX_SIZE } from "./Manifests.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  NetUtil: "resource://gre/modules/NetUtil.sys.mjs",
});

const BLOCK = 8192;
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
 * Calls back with the text of a response that a page gets, if it arrives
 * completely. The page notices nothing.
 */
export function copyText(channel, callback) {
  const storage = Cc["@mozilla.org/storagestream;1"].createInstance(
    Ci.nsIStorageStream
  );
  storage.init(BLOCK, MAX_SIZE + BLOCK, null);
  const sink = storage.getOutputStream(0);
  const tee = Cc["@mozilla.org/network/stream-listener-tee;1"].createInstance(
    Ci.nsIStreamListenerTee
  );
  const listener = channel
    .QueryInterface(Ci.nsITraceableChannel)
    .setNewListener(tee, /* aMustApplyContentConversion */ true);
  // The tee stops copying when the storage is full.
  tee.init(listener, sink, {
    onStartRequest() {},
    onStopRequest(_, status) {
      attempt(() => sink.close());
      if (Components.isSuccessCode(status) && storage.length) {
        const collector = new TextCollector(text => text && callback(text));
        unpack(storage, packingsOf(channel), collector);
      }
    },
  });
}

/** Load a text the way the page would. `source` is described in MediaDetector.sys.mjs. */
export async function loadText(url, source) {
  const channel = lazy.NetUtil.newChannel({
    uri: url,
    contentPolicyType: Ci.nsIContentPolicy.TYPE_SAVEAS_DOWNLOAD,
    loadingPrincipal: source.loadingPrincipal,
    triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
    securityFlags: Ci.nsILoadInfo.SEC_ALLOW_CROSS_ORIGIN_SEC_CONTEXT_IS_NULL,
  });
  if (!(channel instanceof Ci.nsIHttpChannel)) {
    throw new MediaError("media-error-load");
  }
  channel.QueryInterface(Ci.nsIPrivateBrowsingChannel);
  channel.setPrivate(source.isPrivate);
  channel.referrerInfo = source.referrerInfo;
  channel.loadInfo.cookieJarSettings = source.cookieJarSettings;
  channel.loadInfo.originAttributes = {
    ...channel.loadInfo.originAttributes,
    userContextId: source.userContextId,
  };
  const { promise, resolve, reject } = Promise.withResolvers();
  channel.asyncOpen(
    new TextCollector(text => {
      // Without an answer there is no status to ask for.
      const status = attempt(() => channel.responseStatus);
      if (text === null || !status) {
        reject(new MediaError("media-error-load"));
      } else if (channel.requestSucceeded) {
        resolve(text);
      } else {
        reject(new MediaError("media-error-refused", { status }));
      }
    })
  );
  return promise;
}
