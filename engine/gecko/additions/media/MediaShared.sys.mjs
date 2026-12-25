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

/** A place in the memory for one text. It takes a little more than allowed, so that a text that is too long shows. */
class TextStorage {
  #storage = Cc["@mozilla.org/storagestream;1"].createInstance(
    Ci.nsIStorageStream
  );

  constructor() {
    this.#storage.init(BLOCK, MAX_SIZE + BLOCK, null);
    this.sink = this.#storage.getOutputStream(0);
  }

  read() {
    attempt(() => this.sink.close());
    if (!this.#storage.length) {
      return "";
    }
    const input = Cc["@mozilla.org/binaryinputstream;1"].createInstance(
      Ci.nsIBinaryInputStream
    );
    input.setInputStream(this.#storage.newInputStream(0));
    const data = new ArrayBuffer(this.#storage.length);
    input.readArrayBuffer(data.byteLength, data);
    return new TextDecoder().decode(data);
  }
}

/**
 * Calls back with the text of a response that a page gets, if it arrives
 * completely. The page notices nothing.
 */
export function copyText(channel, callback) {
  const storage = new TextStorage();
  const tee = Cc["@mozilla.org/network/stream-listener-tee;1"].createInstance(
    Ci.nsIStreamListenerTee
  );
  const listener = channel
    .QueryInterface(Ci.nsITraceableChannel)
    .setNewListener(tee, /* aMustApplyContentConversion */ true);
  // The tee stops copying when the storage is full.
  tee.init(listener, storage.sink, {
    onStartRequest() {},
    onStopRequest(_, status) {
      const text = Components.isSuccessCode(status) && storage.read();
      if (text) {
        callback(text);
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
  const decoder = new TextDecoder();
  let text = "";
  channel.asyncOpen({
    onStartRequest() {},
    onDataAvailable(_request, stream, _offset, count) {
      const data = lazy.NetUtil.readInputStream(stream, count);
      text += decoder.decode(data, { stream: true });
      if (text.length > MAX_SIZE) {
        resolve(text); // It is too long, which the reader notices.
        channel.cancel(Cr.NS_BINDING_ABORTED);
      }
    },
    onStopRequest(_request, status) {
      if (Components.isSuccessCode(status) && channel.requestSucceeded) {
        resolve(text);
      } else {
        reject(new MediaError("media-error-load"));
      }
    },
  });
  return promise;
}
