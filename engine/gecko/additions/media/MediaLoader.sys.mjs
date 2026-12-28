/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Loads files from the web the way a page did: with its cookies, its referrer
 * and its container. The session never leaves the browser. A request can't do
 * more than the page itself could: the addresses come from the page, so it also
 * counts as the one who asks.
 *
 * `source` is what MediaDetector.sys.mjs remembers about a request of the page.
 */

import { MediaError, attempt } from "./MediaShared.sys.mjs";
import { MAX_SIZE } from "./Manifests.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  NetUtil: "resource://gre/modules/NetUtil.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const MAX_PIECE = 512 * 1024 ** 2; // bytes that are kept in the memory
const PAUSES = [500, 1000, 2000, 4000, 8000]; // milliseconds before a new try
// "Too slow", "too many requests" and problems of the server can pass.
const isPassing = status => [408, 425, 429].includes(status) || status >= 500;

/** The server says no. */
class Refused extends MediaError {
  constructor(status) {
    super("media-error-refused", { status });
    this.status = status;
  }
}

const sleep = (milliseconds, signal) =>
  new Promise((resolve, reject) => {
    lazy.setTimeout(resolve, milliseconds);
    signal?.addEventListener("abort", () => reject(signal.reason), {
      once: true,
    });
  });

/**
 * Send what a script of the page has added to its request. A secret, such as a
 * token, only goes to the server that has got it from the page.
 */
export function adjustChannel(channel, source) {
  // The player of the page may load the same file, and stop in the middle of it
  // for as long as nobody watches. Without this, the request would wait for it.
  channel.loadFlags |= Ci.nsICachingChannel.LOAD_BYPASS_LOCAL_CACHE_IF_BUSY;
  channel.loadInfo.isInThirdPartyContext = !!source.isThirdParty;
  const isSameServer = channel.URI.prePath == source.origin;
  for (const [name, value] of source.headers ?? []) {
    if (isSameServer || name.toLowerCase() == "origin") {
      channel.setRequestHeader(name, value, false);
    }
  }
}

function openChannel(url, source, range) {
  const channel = lazy.NetUtil.newChannel({
    uri: url,
    contentPolicyType: Ci.nsIContentPolicy.TYPE_SAVEAS_DOWNLOAD,
    loadingPrincipal: source.loadingPrincipal,
    triggeringPrincipal: source.loadingPrincipal,
    securityFlags: Ci.nsILoadInfo.SEC_ALLOW_CROSS_ORIGIN_SEC_CONTEXT_IS_NULL,
  });
  if (!(channel instanceof Ci.nsIHttpChannel)) {
    throw new MediaError("media-error-load");
  }
  channel.QueryInterface(Ci.nsIPrivateBrowsingChannel);
  channel.setPrivate(source.isPrivate);
  channel.referrerInfo = source.referrerInfo;
  const { loadInfo } = channel;
  loadInfo.cookieJarSettings = source.cookieJarSettings;
  loadInfo.originAttributes = {
    ...loadInfo.originAttributes,
    userContextId: source.userContextId,
  };
  // A film would push everything else out of the cache.
  channel.loadFlags |= Ci.nsIRequest.INHIBIT_CACHING;
  const prepare = target => {
    adjustChannel(target, source);
    if (range) {
      const [first, last] = range;
      target.setRequestHeader("Range", `bytes=${first}-${last ?? ""}`, false);
      target.setRequestHeader("Accept-Encoding", "identity", false);
    }
  };
  prepare(channel);
  channel.notificationCallbacks = {
    QueryInterface: ChromeUtils.generateQI([
      "nsIChannelEventSink",
      "nsIInterfaceRequestor",
    ]),
    getInterface: ChromeUtils.generateQI(["nsIChannelEventSink"]),
    // The server sends it to another address. That is a new request, and
    // Firefox doesn't give it what was added to this one.
    asyncOnChannelRedirect(_, target, _flags, callback) {
      prepare(target.QueryInterface(Ci.nsIHttpChannel));
      callback.onRedirectVerifyCallback(Cr.NS_OK);
    },
  };
  return channel;
}

/**
 * One request. `onStart(response)` gets {url, status, size, total}: the address
 * that has answered in the end, the bytes that will come, and those of the
 * whole file, or null. `onData(bytes)` can return a promise, and gets nothing
 * more until then.
 */
export async function request(url, source, options) {
  const { range, signal, onStart = () => {}, onData } = options;
  signal?.throwIfAborted();
  const { promise, resolve, reject } = Promise.withResolvers();
  let problem = null;
  const fail = (channel, error) => {
    problem ??= error;
    channel.cancel(Cr.NS_BINDING_ABORTED);
  };
  let current = openChannel(url, source, range);
  const abort = () => fail(current, signal.reason);
  signal?.addEventListener("abort", abort, { once: true });
  current.asyncOpen({
    onStartRequest(channel) {
      current = channel; // another one after a redirect
      const status = attempt(() => channel.responseStatus);
      if (!status) {
        return; // onStopRequest() gets the reason.
      }
      if (status < 200 || status > 299) {
        fail(channel, new Refused(status));
        return;
      }
      const header = attempt(() => channel.getResponseHeader("Content-Range"));
      const total = header?.match(/\/(\d{1,15})\s*$/)?.[1];
      const size = channel.contentLength;
      try {
        onStart({
          url: channel.URI.specIgnoringRef,
          status,
          size: size >= 0 ? size : null,
          total: total
            ? Number(total)
            : status == 200 && size > 0
              ? size
              : null,
        });
      } catch (error) {
        fail(channel, error);
      }
    },
    onDataAvailable(channel, stream, _offset, count) {
      const data = lazy.NetUtil.readInputStream(stream, count);
      let wait;
      try {
        wait = onData(data);
      } catch (error) {
        fail(channel, error);
      }
      if (wait) {
        channel.suspend();
        wait
          .catch(error => fail(channel, error))
          .finally(() => channel.resume());
      }
    },
    onStopRequest(_, status) {
      signal?.removeEventListener("abort", abort);
      if (problem) {
        reject(problem);
      } else if (!Components.isSuccessCode(status)) {
        reject(new MediaError("media-error-load"));
      } else {
        resolve();
      }
    },
  });
  return promise;
}

/** Try something again, unless it is hopeless. */
export async function retry(action, signal) {
  for (let i = 0; ; i++) {
    try {
      return await action();
    } catch (error) {
      const isHopeless =
        signal?.aborted ||
        i >= PAUSES.length ||
        !(error instanceof MediaError) ||
        (error instanceof Refused
          ? !isPassing(error.status)
          : error.id != "media-error-load");
      if (isHopeless) {
        throw error;
      }
      await sleep(PAUSES[i], signal);
    }
  }
}

/**
 * Load a file, or the bytes [first, last] of it: {data, total}. `data` is an
 * ArrayBuffer. `total` is the size of the whole file, or null.
 */
export function loadData(url, source, { range, signal, onProgress } = {}) {
  return retry(async () => {
    const parts = [];
    let response;
    let loaded = 0;
    try {
      await request(url, source, {
        range,
        signal,
        onStart(started) {
          response = started;
          if (range && response.status != 206) {
            throw new MediaError("media-error-ranges");
          }
        },
        onData(data) {
          parts.push(data);
          loaded += data.byteLength;
          onProgress?.(data.byteLength);
          if (loaded > MAX_PIECE) {
            throw new MediaError("media-error-failed");
          }
        },
      });
    } catch (error) {
      onProgress?.(-loaded);
      throw error;
    }
    const data = new Uint8Array(loaded);
    let position = 0;
    for (const part of parts) {
      data.set(new Uint8Array(part), position);
      position += part.byteLength;
    }
    return { data: data.buffer, total: response.total };
  }, signal);
}

/** Load a text, such as the manifest of a stream: {url, text}. */
export async function loadText(address, source, signal) {
  return retry(async () => {
    const decoder = new TextDecoder();
    let url = address;
    let text = "";
    await request(address, source, {
      signal,
      onStart(response) {
        ({ url } = response);
      },
      onData(data) {
        text += decoder.decode(data, { stream: true });
        if (text.length > MAX_SIZE) {
          throw new MediaError("media-error-manifest-too-large");
        }
      },
    });
    return { url, text };
  }, signal);
}
