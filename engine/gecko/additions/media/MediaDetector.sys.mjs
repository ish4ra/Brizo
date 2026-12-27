/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Watches the network responses of all tabs, and keeps a list of the media that
 * each page offers. It only looks at what the pages load anyway, and nothing
 * leaves the computer. It sends no requests, with one exception: when somebody
 * opens the panel, it may ask the website for the beginning of a file that the
 * page has loaded, to find out its size and its quality. The lists live as long
 * as the pages, and only in the memory.
 */

import { readFileInfo } from "./FileInfo.sys.mjs";
import { itemsOf } from "./Items.sys.mjs";
import { loadData, loadText } from "./MediaLoader.sys.mjs";
import { attempt, copyStart, copyText } from "./MediaShared.sys.mjs";
import { findManifests } from "./PageData.sys.mjs";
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
// These websites send the manifests of their videos together with other data.
const DATA_SITES =
  /(?:^|\.)(?:facebook\.com|instagram\.com|messenger\.com|threads\.(?:com|net))$/;
const HEAD = [0, 64 * 1024 - 1]; // bytes that say what is in a file
const MAX_REQUESTS = 12; // of one kind, when the panel opens
const MAX_ELEMENTS = 50; // of one frame

const pages = new WeakMap(); // window of a page -> PageStreams
const files = new WeakMap(); // tab -> the media file that it was sent to
const elements = new WeakMap(); // window of a frame -> what it plays

function parseXML(text) {
  const { documentElement } = new DOMParser().parseFromSafeString(
    text,
    "application/xml"
  );
  return documentElement.localName == "parsererror" ? null : documentElement;
}

/**
 * What a script of the page has added to its request. Some servers want to see
 * it again. Cookies are not in here: the browser adds them by itself.
 */
function ownHeaders(channel) {
  const headers = [];
  channel.visitRequestHeaders({
    visitHeader(name, value) {
      if (/^(?:authorization|origin|x-.*)$/i.test(name)) {
        headers.push([name, value]);
      }
    },
  });
  return headers;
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
      isThirdParty: loadInfo.isInThirdPartyContext,
      origin: URI.prePath,
      headers: attempt(() => ownHeaders(channel), []),
    },
  };
}

/** Whether a response has the beginning of a file, and not only the middle. */
const isBeginning = ({ url, contentRange }) =>
  contentRange
    ? /^\s*bytes\s+0-/.test(contentRange)
    : !/[?&](?:bytestart|range)=(?!0(?:\D|$))/i.test(url);

/** The type of a file that a <video> plays, whatever the server calls it. */
function typeOf(start) {
  const sniffer = Cc["@mozilla.org/media/sniffer;1"].getService(
    Ci.nsIContentSniffer
  );
  return attempt(
    () => sniffer.getMIMETypeFromContent(null, start, start.length),
    ""
  ).replace("application/ogg", "audio/ogg");
}

const framesOf = tab =>
  (tab?.getAllBrowsingContextsInSubtree() ?? [])
    .map(({ currentWindowGlobal }) => currentWindowGlobal)
    .filter(Boolean);

const hostOf = ({ documentURI }) => attempt(() => documentURI.host, "");

/** The part of the Media Grabber that runs in a frame, or null. */
const actorOf = frame => attempt(() => frame.getActor("MediaPage"), null);

/** The list of a page. `window` is its WindowGlobalParent. */
function streamsOf(window) {
  let streams = pages.get(window);
  if (!streams) {
    streams = new PageStreams(parseXML);
    pages.set(window, streams);
  }
  notePage(window);
  return streams;
}

function notePage(window) {
  const { documentURI, documentTitle } = window;
  pages.get(window)?.notePage(documentURI?.spec, documentTitle);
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

  /** What the page in a tab has loaded: a PageStreams, or null for nothing. */
  get(tab) {
    const window = tab?.currentWindowGlobal;
    const file = files.get(tab);
    if (file && window?.documentURI?.specIgnoringRef == file.url) {
      streamsOf(window).add(file);
      files.delete(tab);
    }
    return pages.get(window) ?? null;
  },

  /** What people can save from the page in a tab. See Items.sys.mjs. */
  itemsOf(tab) {
    const { streams = [], protectedBy = null } = this.get(tab) ?? {};
    const playing = framesOf(tab).flatMap(frame => elements.get(frame) ?? []);
    return itemsOf({ streams, elements: playing, protectedBy });
  },

  /** The page in a tab has another address, or another title. */
  onPageChange(tab) {
    const window = tab?.currentWindowGlobal;
    if (window) {
      notePage(window);
    }
  },

  /** A frame of a page tells what it plays. See MediaPageChild.sys.mjs. */
  setElements(frame, list) {
    if (!Array.isArray(list) || !frame.isCurrentGlobal) {
      return;
    }
    const id = frame.browsingContext.id;
    elements.set(
      frame,
      list.slice(0, MAX_ELEMENTS).map(element => ({
        key: `${id}-${Number(element.key)}`,
        frame,
        src: String(element.src),
        isVideo: !!element.isVideo,
        hasSound: !!element.hasSound,
        isInPieces: !!element.isInPieces,
        isPlaying: !!element.isPlaying,
        duration: Number.isFinite(element.duration) ? element.duration : null,
        isLive: element.duration === Infinity,
        width: Number(element.width) || 0,
        height: Number(element.height) || 0,
        // The qualities that the player offers, if it can be asked
        heights: Array.from(element.heights ?? [], Number).filter(Boolean),
        area: Number(element.area) || 0,
      }))
    );
    const tab = frame.browsingContext.top;
    if (list.some(({ isProtected }) => isProtected)) {
      this.protect(tab, "");
    } else {
      this._onChange?.(tab);
    }
  },

  /** Somebody wants to see the list: find out what is still missing. */
  async lookCloser(tab) {
    const window = tab?.currentWindowGlobal;
    for (const frame of framesOf(tab)) {
      actorOf(frame)?.look();
    }
    const list = pages.get(window)?.streams ?? [];
    const latest = condition =>
      list
        .filter(stream => stream.source && condition(stream))
        .sort((a, b) => b.seen - a.seen)
        .slice(0, MAX_REQUESTS);
    const files = latest(
      ({ kind, info, size }) =>
        ["video", "audio"].includes(kind) && (info === undefined || !size)
    );
    const manifests = latest(stream => stream.unchecked().length);
    await Promise.all([
      ...files.map(stream => this._readHead(tab, window, stream)),
      ...manifests.map(stream => this._readManifest(tab, window, stream)),
      // Only websites that keep pictures and sound apart need more.
      list.some(({ info }) => info?.kinds.length == 1) &&
        this._readScripts(tab, window),
    ]);
  },

  async _readHead(tab, window, { url, source, mimeType }) {
    let start = new Uint8Array(0);
    let total = null;
    try {
      const answer = await loadData(url, source, { range: HEAD });
      start = new Uint8Array(answer.data);
      ({ total } = answer);
    } catch {
      // The server doesn't want that. The file can be saved all the same.
    }
    this._add(tab, window, {
      url,
      contentType: mimeType,
      size: total,
      start,
      info: readFileInfo(start),
    });
  },

  async _readManifest(tab, window, { url, source, mimeType }) {
    try {
      const text = await loadText(url, source);
      this._add(tab, window, { url, contentType: mimeType, text });
    } catch {
      // The download will say what is wrong.
    }
  },

  async _readScripts(tab, window) {
    for (const frame of framesOf(tab)) {
      const actor = DATA_SITES.test(hostOf(frame)) && actorOf(frame);
      const manifests = actor
        ? await actor.findManifests().catch(() => [])
        : [];
      this._addManifests(tab, window, manifests);
    }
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
    if (!window) {
      return;
    }
    const isMedia = ["video", "audio"].includes(kind);
    if ((isMedia || (!kind && type == TYPE_MEDIA)) && isBeginning(response)) {
      this._addWithStart(channel, tab, window, response);
    } else if (kind) {
      this._add(tab, window, response);
    }
    if (isManifest(kind) || isHidden) {
      copyText(channel, text => {
        if (kind || kindOfText(text)) {
          this._add(tab, window, { ...response, text });
        }
      });
    } else if (
      !kind &&
      SCRIPTED.includes(type) &&
      DATA_SITES.test(attempt(() => channel.URI.host, ""))
    ) {
      copyText(channel, text =>
        this._addManifests(tab, window, findManifests(text))
      );
    }
  },

  /** A file. Its first bytes say whether it has pictures, sound or both. */
  _addWithStart(channel, tab, window, response) {
    const isKnown = !!classify(response);
    if (isKnown) {
      this._add(tab, window, { ...response, isPending: true });
    }
    copyStart(channel, (start, isLast) => {
      const info = readFileInfo(start);
      if (info || isLast) {
        this._add(tab, window, {
          ...response,
          contentType: isKnown ? response.contentType : typeOf(start),
          start,
          info: start.length ? info : undefined,
        });
      }
      return !!info;
    });
  },

  /** Manifests that a page had in its own data. */
  _addManifests(tab, window, manifests) {
    const page = manifests.length && window.documentURI?.specIgnoringRef;
    if (page) {
      for (const text of manifests) {
        streamsOf(window).addEmbedded(text, page);
      }
      this._onChange?.(tab);
    }
  },

  _add(tab, window, response) {
    if (streamsOf(window).add(response)) {
      this._onChange?.(tab);
    }
  },
};
