/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Watches the network responses of all tabs, and keeps a list of the media that
 * each page offers. It only looks at what the pages load anyway: it sends no
 * requests, and nothing leaves the computer. The lists live as long as the
 * pages, and only in the memory.
 */

import { attempt, copyText } from "./MediaShared.sys.mjs";
import {
  PageStreams,
  VAGUE_TYPES,
  classify,
  isManifest,
  kindOfText,
  mimeTypeOf,
} from "./Streams.sys.mjs";

const TOPICS = [
  "http-on-examine-response",
  "http-on-examine-cached-response",
  "http-on-examine-merged-response",
  "service-worker-synthesized-response",
];

const {
  TYPE_DOCUMENT,
  TYPE_FETCH,
  TYPE_IMAGE,
  TYPE_IMAGESET,
  TYPE_INTERNAL_IMAGE_FAVICON,
  TYPE_MEDIA,
  TYPE_OBJECT,
  TYPE_OTHER,
  TYPE_SUBDOCUMENT,
  TYPE_XMLHTTPREQUEST,
} = Ci.nsIContentPolicy;
const SCRIPTED = [TYPE_FETCH, TYPE_XMLHTTPREQUEST];
const INTERESTING = new Set([
  ...SCRIPTED,
  TYPE_DOCUMENT,
  TYPE_IMAGE,
  TYPE_IMAGESET,
  TYPE_MEDIA,
  TYPE_OBJECT,
  TYPE_OTHER,
  TYPE_SUBDOCUMENT,
]);
// Some players load manifests that the server calls something else.
const TEXT_TYPES = [...VAGUE_TYPES, "application/xml", "text/xml"];

const pages = new WeakMap(); // window of a page -> PageStreams
const files = new WeakMap(); // tab -> the media file that it was sent to

function parseXML(text) {
  const { documentElement } = new DOMParser().parseFromSafeString(
    text,
    "application/xml"
  );
  return documentElement.localName == "parsererror" ? null : documentElement;
}

/** What the rules in Streams.sys.mjs want to know about a response. */
function describe(channel) {
  const { loadInfo, URI } = channel;
  const header = name => attempt(() => channel.getResponseHeader(name), "");
  return {
    url: URI.specIgnoringRef,
    contentType: header("Content-Type"),
    status: channel.responseStatus,
    method: channel.requestMethod,
    size: attempt(() => channel.contentLength, 0),
    contentRange: header("Content-Range"),
    fileName: attempt(() => channel.contentDispositionFilename, ""),
    // What it takes to load the file again, the way the page did
    source: {
      isPrivate: loadInfo.originAttributes.privateBrowsingId > 0,
      userContextId: loadInfo.originAttributes.userContextId,
      referrerInfo: channel.referrerInfo,
      cookieJarSettings: loadInfo.cookieJarSettings,
      loadingPrincipal:
        loadInfo.loadingPrincipal ??
        Services.scriptSecurityManager.createContentPrincipal(
          URI,
          loadInfo.originAttributes
        ),
      userAgent: attempt(() => channel.getRequestHeader("User-Agent"), ""),
    },
  };
}

/** The list of a page. `window` is its WindowGlobalParent. */
function streamsOf(window) {
  let streams = pages.get(window);
  if (!streams) {
    streams = new PageStreams(parseXML);
    pages.set(window, streams);
  }
  return streams;
}

export const MediaDetector = {
  /** `onChange(tab)` gets the top browsing context of a tab. */
  start(onChange) {
    this.stop();
    this._onChange = onChange;
    for (const topic of TOPICS) {
      Services.obs.addObserver(this, topic);
    }
  },

  stop() {
    if (this._onChange) {
      this._onChange = null;
      for (const topic of TOPICS) {
        Services.obs.removeObserver(this, topic);
      }
    }
  },

  /** What the page in a tab offers: a PageStreams, or null for nothing. */
  get(tab) {
    const window = tab?.currentWindowGlobal;
    const file = files.get(tab);
    if (file && window?.documentURI?.specIgnoringRef == file.url) {
      streamsOf(window).add(file);
      files.delete(tab);
    }
    return pages.get(window) ?? null;
  },

  /** A page in this browsing context really uses DRM. */
  protect(context, keySystem) {
    const tab = context?.top;
    if (tab?.currentWindowGlobal) {
      streamsOf(tab.currentWindowGlobal).protect(keySystem);
      this._onChange?.(tab);
    }
  },

  observe(channel) {
    // Whatever goes wrong here may not disturb the page.
    try {
      this._examine(channel);
    } catch (error) {
      console.error(error);
    }
  },

  // Runs for every response of every page, so it has to end early.
  _examine(channel) {
    if (!(channel instanceof Ci.nsIHttpChannel)) {
      return;
    }
    const { loadInfo } = channel;
    const type = loadInfo.externalContentPolicyType;
    if (
      !INTERESTING.has(type) ||
      loadInfo.internalContentPolicyType == TYPE_INTERNAL_IMAGE_FAVICON
    ) {
      return;
    }
    const tab = (
      loadInfo.browsingContext ?? loadInfo.workerAssociatedBrowsingContext
    )?.top;
    if (!tab?.isContent) {
      return;
    }
    const response = describe(channel);
    const kind = classify(response);
    if (type == TYPE_DOCUMENT) {
      // The page that will show it doesn't exist yet: see get().
      kind ? files.set(tab, response) : files.delete(tab);
      return;
    }
    const isHidden =
      !kind &&
      SCRIPTED.includes(type) &&
      TEXT_TYPES.includes(mimeTypeOf(response));
    const window = tab.currentWindowGlobal;
    if (!window || !(kind || isHidden)) {
      return;
    }
    if (kind) {
      this._add(tab, window, response);
    }
    if (isManifest(kind) || isHidden) {
      copyText(channel, text => {
        if (kind || kindOfText(text)) {
          this._add(tab, window, { ...response, text });
        }
      });
    }
  },

  _add(tab, window, response) {
    if (streamsOf(window).add(response)) {
      this._onChange?.(tab);
    }
  },
};
