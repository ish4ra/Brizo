/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Decide what the network responses of a page are, and keep a list of what the
 * page offers: videos, sounds, HLS and DASH streams, images and archives. The
 * many requests of one stream become one entry. Everything with DRM is marked
 * as protected, and the mark can't be removed.
 *
 * The same rules as in the program that saves streams (media-grabber/
 * stream_classifier.py), and a test compares both.
 */

import { Protected, checkMedia, nameOfSystem } from "./Drm.sys.mjs";
import {
  MAX_ADDRESS,
  MAX_PARTS,
  MAX_SIZE,
  PIECE_EXTENSIONS,
  UnreadableManifest,
  readDash,
  readHls,
} from "./Manifests.sys.mjs";
import { withoutCount } from "./Titles.sys.mjs";

// Limits for one page
export const MAX_STREAMS = 500; // of one kind
export const MAX_CONTENTS = 64 * 1024 ** 2; // characters in all manifests
const MAX_EMBEDDED = 100; // manifests that nobody has used yet

// The most interesting kinds come first.
export const KINDS = ["hls", "dash", "video", "audio", "archive", "image"];

const HLS_TYPES = [
  "application/vnd.apple.mpegurl",
  "application/x-mpegurl",
  "application/mpegurl",
  "audio/mpegurl",
  "audio/x-mpegurl",
];
const DASH_TYPES = ["application/dash+xml", "video/vnd.mpeg.dash.mpd"];
const ARCHIVE_TYPES = [
  "application/zip",
  "application/x-zip-compressed",
  "application/x-7z-compressed",
  "application/vnd.rar",
  "application/x-rar-compressed",
  "application/gzip",
  "application/x-gzip",
  "application/x-tar",
  "application/x-bzip2",
  "application/x-xz",
  "application/zstd",
];
const PIECE_TYPES = ["video/mp2t", "video/iso.segment", "audio/iso.segment"];
// These say nothing about the content, so the file name has to.
export const VAGUE_TYPES = [
  "",
  "application/octet-stream",
  "binary/octet-stream",
  "application/download",
  "application/force-download",
  "application/x-download",
  "application/mp4",
  "application/ogg",
  "text/plain",
];

const EXTENSIONS = new Map(
  Object.entries({
    video: "mp4 m4v webm mkv mov avi flv wmv mpg mpeg ogv 3gp",
    audio: "mp3 m4a aac ogg oga opus flac wav wma weba mka",
    hls: "m3u8",
    dash: "mpd",
    image: "jpg jpeg png gif webp avif svg bmp tif tiff jxl ico",
    archive: "zip 7z rar tar gz tgz bz2 tbz2 xz txz zst",
  }).flatMap(([kind, extensions]) =>
    extensions.split(" ").map(extension => [extension, kind])
  )
);

export const isManifest = kind => kind == "hls" || kind == "dash";

export const mimeTypeOf = response =>
  (response.contentType ?? "").split(";")[0].trim().toLowerCase();

/** The name that the server gives the file, or the last part of its address. */
export function fileName({ fileName: given, url }) {
  if (given) {
    return given;
  }
  const last = URL.parse(url)?.pathname.split("/").at(-1) ?? "";
  return last.replace(/(?:%[0-9a-f]{2})+/gi, escaped =>
    new TextDecoder().decode(
      Uint8Array.from(escaped.slice(1).split("%"), byte => parseInt(byte, 16))
    )
  );
}

export const extensionOf = name =>
  name.match(/\.([A-Za-z0-9]{1,5})$/)?.[1].toLowerCase() ?? "";

export const kindOfExtension = extension => EXTENSIONS.get(extension) ?? null;

/** The kind of a manifest from its content, or null. */
export function kindOfText(text) {
  const start = text.slice(0, 2000).trimStart();
  if (start.startsWith("#EXTM3U")) {
    return "hls";
  }
  return start.startsWith("<") && /<(?:\w+:)?MPD[\s>]/.test(start)
    ? "dash"
    : null;
}

/** The kind of a response, or null if there is nothing to save. */
export function classify(response) {
  const { url, method = "GET", status = 200, text = null } = response;
  const { protocol, pathname } = URL.parse(url) ?? {};
  if (
    url.length > MAX_ADDRESS ||
    method != "GET" ||
    ![200, 203, 206, 304].includes(status) ||
    !["http:", "https:"].includes(protocol)
  ) {
    return null;
  }
  // The content counts more than its label. Many servers send manifests as
  // text.
  const kind = text === null ? null : kindOfText(text);
  if (kind) {
    return kind;
  }
  const mimeType = mimeTypeOf(response);
  const extension = extensionOf(fileName(response)) || extensionOf(pathname);
  if (HLS_TYPES.includes(mimeType)) {
    return "hls";
  }
  if (DASH_TYPES.includes(mimeType)) {
    return "dash";
  }
  if (PIECE_TYPES.includes(mimeType) || PIECE_EXTENSIONS.includes(extension)) {
    return null;
  }
  if (ARCHIVE_TYPES.includes(mimeType)) {
    return "archive";
  }
  if (
    VAGUE_TYPES.includes(mimeType) ||
    (["m3u8", "mpd"].includes(extension) && /^(video|audio)\//.test(mimeType))
  ) {
    return kindOfExtension(extension);
  }
  return mimeType.match(/^(video|audio|image)\//)?.[1] ?? null;
}

// Players add these to ask for a piece of the same file.
const PIECE_PARAMETER =
  /^(?:(?:range|bytestart|byteend|rn|rbuf)(?:=|$)|bytes=\d{1,15}-\d{0,15}$)/i;

const parametersOf = url =>
  (url.split("?").slice(1).join("?") || "").split("&");

/** What all requests for the same file have in common: its whole address. */
export function address(url) {
  const { origin, pathname, search } = new URL(url);
  let query = search.slice(1);
  if (!/\.(m3u8|mpd)$/i.test(pathname)) {
    // There, a range is a part of the programme.
    query = query
      .split("&")
      .filter(item => !PIECE_PARAMETER.test(item))
      .join("&");
  }
  return `${origin}${pathname}${query && "?"}${query}`;
}

/** The size of the whole file, or null if only the size of a piece is known. */
export function totalSize({ url, status, size, contentRange }) {
  const range = contentRange?.match(/^\s*bytes\s+\d+-\d+\/(\d{1,15})\s*$/);
  if (range) {
    return Number(range[1]);
  }
  const isPiece =
    status == 206 ||
    parametersOf(url.split("#")[0]).some(item => PIECE_PARAMETER.test(item));
  return (!isPiece && size) || null;
}

/**
 * The numbers that Facebook and Instagram give a video. They are in the
 * addresses of its files. The files with only the pictures or the sound have
 * two of them, and the complete ones have the second one.
 */
function assetsOf(url) {
  const encoded =
    /[?&]efg=/.test(url) && URL.parse(url)?.searchParams.get("efg");
  if (!encoded) {
    return [];
  }
  try {
    const text = atob(encoded.replace(/-/g, "+").replace(/_/g, "/"));
    const numbers = text.matchAll(/"(video_id|xpv_asset_id)": *"?(\d{5,20})/g);
    return Array.from(numbers, ([, name, number]) => `${name} ${number}`);
  } catch {
    return [];
  }
}

/** A short name for a text. */
function hash(text) {
  let value = 5381;
  for (let i = 0; i < text.length; i++) {
    value = (value * 33 + text.charCodeAt(i)) % 2 ** 45;
  }
  return value.toString(36);
}

let lastOrder = 0;

/** One thing that a page offers. */
export class Stream {
  order = ++lastOrder;
  id = `stream-${this.order}`;
  kind;
  url;
  askedFor = ""; // its address before a server has sent the page to another one
  name = "";
  mimeType = "";
  size = null;
  source = null; // what the browser needs to load the file again
  info; // what is in the file, or null if its beginning doesn't say it
  isPending = false; // Its beginning is about to arrive.
  wasRead = false; // The browser has asked for its beginning.
  isEmbedded = false; // The manifest was a part of the data of the page.
  isUsed = false; // The page has loaded a part of it.
  isShown = false; // Something on the page has played it.
  firstTitle = ""; // of the page, when it loaded the stream
  pageTitle = ""; // of the page, if that shows something else by now
  seen = 0; // grows with every response, so the latest stream has the highest
  protectedBy = null; // the name of the DRM system
  contents = new Map(); // address -> the manifests that were checked
  assets; // the numbers of the video, if its files have them

  constructor(kind, url) {
    this.kind = kind;
    this.url = url;
    this.assets = new Set(assetsOf(url));
  }

  get #content() {
    return this.contents.get(address(this.url));
  }

  get manifest() {
    return this.#content?.manifest ?? null;
  }

  /** The name of a text for the user, if the manifest can't be read. */
  get problem() {
    return this.#content?.problem ?? "";
  }

  get isLive() {
    return [...this.contents.values()].some(({ manifest }) => manifest?.isLive);
  }

  get duration() {
    return (
      Math.max(
        0,
        ...Array.from(
          this.contents.values(),
          ({ manifest }) => manifest?.duration ?? 0
        )
      ) || null
    );
  }

  get tracks() {
    return this.protectedBy ? [] : (this.manifest?.tracks ?? []);
  }

  /** The manifests whose content is missing: its own, and `playlists`. */
  unchecked(...playlists) {
    return isManifest(this.kind)
      ? [this.url, ...playlists].filter(url => !this.contents.has(address(url)))
      : [];
  }
}

/** What one page offers. */
export class PageStreams {
  #streams = new Map(); // address -> Stream
  #owners = new Map(); // address of a playlist -> address of its stream
  #parts = new Map(); // the same for other files
  #moved = new Map(); // address that was asked for -> address of the stream
  #responses = 0;
  #page = null; // {address, title}
  #parseXML;
  protectedBy = null;

  /** `parseXML(text)` gives the root element of a document, or null. */
  constructor(parseXML) {
    this.#parseXML = parseXML;
  }

  get streams() {
    return [...this.#streams.values()];
  }

  find(id) {
    return this.streams.find(stream => stream.id == id) ?? null;
  }

  /**
   * The page plays something with DRM (Encrypted Media Extensions). Trust none
   * of its streams. Many players only ask what the browser supports: that
   * alone is no reason.
   */
  protect(keySystem) {
    this.protectedBy ??= nameOfSystem(keySystem);
    for (const stream of this.#streams.values()) {
      this.#applyPageProtection(stream);
    }
  }

  #applyPageProtection(stream) {
    if (!["image", "archive"].includes(stream.kind)) {
      stream.protectedBy ??= this.protectedBy;
    }
  }

  /**
   * Many websites go on to the next video without a new page. What they showed
   * before that keeps the title that the page had at the time.
   */
  notePage(address, title) {
    if (this.#page && this.#page.address != address) {
      const shown = this.streams.filter(({ isShown }) => isShown);
      for (const stream of shown.length ? shown : this.streams) {
        stream.pageTitle ||= this.#page.title;
      }
    }
    this.#page = { address, title };
  }

  /**
   * Others only change the title. If that has happened when the page loads
   * something new, the title belongs to what was there before.
   */
  #noteTitle() {
    const title = this.#page?.title;
    if (title && !this.streams.some(({ isShown }) => isShown)) {
      for (const stream of this.#streams.values()) {
        if (withoutCount(stream.firstTitle) != withoutCount(title)) {
          stream.pageTitle ||= title;
        }
      }
    }
  }

  /**
   * Take note of a response. Returns the stream it belongs to, or null. If a
   * server has sent the page to another address, `askedFor` is the first one:
   * the one that manifests have.
   */
  add(response) {
    const kind = classify(response);
    const { url } = response;
    const askedFor = response.askedFor || url;
    if (!URL.canParse(url) || !URL.canParse(askedFor)) {
      return null;
    }
    const first = address(askedFor);
    // Live streams ask for their manifest again and again, and a server can
    // send them to another address each time.
    const isManifestAt = at => isManifest(this.#streams.get(at)?.kind);
    const isPart = this.#owners.has(first) || this.#parts.has(first);
    const at = this.#moved.get(first);
    const key =
      isPart || isManifestAt(first)
        ? first
        : isManifestAt(at)
          ? at
          : address(url);
    const owner = this.#owners.get(key) ?? this.#parts.get(key) ?? key;
    let stream = this.#streams.get(owner) ?? null;
    if (!stream || (isManifest(kind) && !isManifest(stream.kind))) {
      if (
        !kind ||
        this.streams.filter(other => other.kind == kind).length >= MAX_STREAMS
      ) {
        return null;
      }
      const old = stream;
      if (kind != "image") {
        this.#noteTitle();
      }
      stream = new Stream(kind, isManifest(kind) ? url : key);
      if (first != key) {
        stream.askedFor = first;
        this.#moved.set(first, key);
      }
      stream.firstTitle = this.#page?.title ?? "";
      stream.protectedBy = old?.protectedBy ?? null;
      this.#streams.set(key, stream);
      this.#applyPageProtection(stream);
    }
    stream.seen = ++this.#responses;
    if (key == address(stream.url)) {
      stream.name = fileName(response) || stream.name;
      stream.mimeType = mimeTypeOf(response) || stream.mimeType;
      stream.size = totalSize(response) ?? stream.size;
      stream.source = response.source ?? stream.source;
      if (response.info?.duration && !stream.info?.duration) {
        stream.info = response.info; // A longer beginning can say more.
      }
      stream.info ??= response.info;
      stream.isPending = !!response.isPending && stream.info === undefined;
    } else {
      stream.source ??= response.source ?? null;
      stream.isUsed = true;
      if (!stream.tracks.length) {
        stream.info ??= response.info; // The playlist doesn't say it.
      }
    }
    try {
      if (response.start) {
        checkMedia(response.start);
      }
      if (
        typeof response.text == "string" &&
        isManifest(kind) &&
        isManifest(stream.kind)
      ) {
        this.#read(stream, key, response);
      }
    } catch (error) {
      if (!(error instanceof Protected)) {
        throw error;
      }
      stream.protectedBy ??= error.system;
    }
    return stream;
  }

  /**
   * A DASH manifest that the page at this address had in its own data. It
   * counts as soon as the page loads one of its files. Pages with endless lists
   * have hundreds of them.
   */
  addEmbedded(text, pageAddress) {
    const url = new URL("?", pageAddress);
    url.search = `manifest=${hash(text)}`;
    if (this.#streams.has(url.href)) {
      return;
    }
    const [oldest, ...others] = this.streams.filter(
      ({ isEmbedded, isUsed }) => isEmbedded && !isUsed
    );
    if (others.length >= MAX_EMBEDDED) {
      this.#forget(address(oldest.url));
    }
    const contentType = DASH_TYPES[0];
    const stream = this.add({ url: url.href, text, contentType });
    if (stream) {
      stream.isEmbedded = true;
    }
  }

  #forget(key) {
    this.#streams.delete(key);
    for (const [part, owner] of this.#parts) {
      if (owner == key) {
        this.#parts.delete(part);
      }
    }
  }

  /** Check the content of a manifest, and assign its files to the stream. */
  #read(stream, key, { url, text }) {
    let kept = 0;
    for (const { contents } of this.#streams.values()) {
      for (const [name, { size }] of contents) {
        kept += name == key ? 0 : size;
      }
    }
    let content;
    try {
      if (text.length > MAX_SIZE) {
        throw new UnreadableManifest("too-large");
      }
      const { manifest, parts } =
        stream.kind == "hls"
          ? readHls(text, url)
          : readDash(text, url, this.#parseXML);
      const size = manifest.tracks.reduce(
        (sum, { playlist }) => sum + playlist.length,
        text.length
      );
      if (kept + size > MAX_CONTENTS) {
        throw new UnreadableManifest("too-many");
      }
      for (const playlist of manifest.playlists) {
        this.#adopt(stream, playlist, this.#owners);
      }
      for (const part of parts) {
        this.#adopt(stream, part, this.#parts);
        assetsOf(part).forEach(asset => stream.assets.add(asset));
      }
      content = { url, text, manifest, problem: "", size };
    } catch (error) {
      if (!(error instanceof UnreadableManifest)) {
        throw error;
      }
      content = { url, text: "", manifest: null, problem: error.problem };
      content.size = 0;
    }
    stream.contents.set(key, content);
  }

  /**
   * Assign a file to a stream. If the page has it on its list already, it moves
   * there with all that is known about it.
   */
  #adopt(stream, url, owners) {
    const key = address(url);
    const own = address(stream.url);
    if (key == own) {
      return;
    }
    owners.set(key, own);
    if (owners == this.#parts && owners.size > MAX_PARTS) {
      owners.delete(owners.keys().next().value);
    }
    const at = this.#streams.has(key) ? key : this.#moved.get(key);
    const part = this.#streams.get(at);
    if (!part || part == stream) {
      return;
    }
    this.#streams.delete(at);
    stream.protectedBy ??= part.protectedBy;
    stream.source ??= part.source;
    stream.isUsed = true;
    if (isManifest(part.kind)) {
      const contents = Array.from(part.contents, ([name, content]) => [
        name == at ? key : name,
        content,
      ]);
      stream.contents = new Map([...contents, ...stream.contents]);
      for (const group of [this.#owners, this.#parts]) {
        for (const [other, owner] of group) {
          if (owner == at) {
            group.set(other, own);
          }
        }
      }
    }
  }
}
