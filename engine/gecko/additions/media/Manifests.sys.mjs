/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Read the manifests of streams, HLS playlists (.m3u8) and DASH manifests
 * (.mpd), to list their qualities and languages. DRM is refused.
 *
 * The same rules as in the program that saves streams (media-grabber/
 * manifests.py), and a test compares both. Any website can send any manifest:
 * a short one can stand for millions of long addresses. So they are made one
 * after another, and everything that is kept has a limit.
 */

import { Protected, checkDash, checkHlsKey } from "./Drm.sys.mjs";

export const MAX_SIZE = 8 * 1024 ** 2; // of a manifest
export const MAX_PARTS = 50_000; // files of a stream that are remembered
export const MAX_ADDRESS = 8000; // characters
const MAX_ELEMENTS = 200_000; // in a DASH manifest
const MAX_TRACKS = 500;

// Pieces of a stream that are useless alone.
export const PIECE_EXTENSIONS = ["ts", "m4s", "cmfv", "cmfa", "cmft"];

/** `problem` is the name of a text for the user. */
export class UnreadableManifest extends Error {
  constructor(problem = "damaged") {
    super(`This stream can't be read: ${problem}.`);
    this.name = "UnreadableManifest";
    this.problem = problem;
  }
}

export function join(base, address) {
  const url = URL.parse(address.trim(), base);
  if (!url) {
    throw new UnreadableManifest();
  }
  url.hash = "";
  return url.href;
}

function* chain(groups) {
  for (const group of groups) {
    yield* group;
  }
}

function* take(count, items) {
  for (const item of items) {
    yield item;
    if (--count <= 0) {
      return;
    }
  }
}

/** Without the pieces that nobody could take for a video of their own. */
function* unclear(names) {
  for (const name of names) {
    const extension = name.split("?")[0].split(".").at(-1).toLowerCase();
    if (!PIECE_EXTENSIONS.includes(extension)) {
      yield name;
    }
  }
}

const number = text => (/^\d{1,15}$/.test(text ?? "") ? Number(text) : null);

/** Whether every player can play it, because it contains only H.264 and AAC. */
const isPlain = ({ codecs }) =>
  codecs.split(",").every(codec => /^ *(?:avc|mp4a\.40)/.test(codec));

export function isBetter(track, other) {
  const difference =
    (track.height ?? 0) - (other.height ?? 0) ||
    isPlain(track) - isPlain(other) ||
    (track.bandwidth ?? 0) - (other.bandwidth ?? 0);
  return difference > 0;
}

function best(tracks) {
  return tracks.reduce(
    (winner, track) => (!winner || isBetter(track, winner) ? track : winner),
    null
  );
}

/**
 * One quality or language of a stream. `sound` belongs to a video: the id of
 * the track with its sound, or "" if the sound is in the same files.
 */
const track = values => ({
  id: "",
  kind: "",
  playlist: "",
  mimeType: "",
  codecs: "",
  width: null,
  height: null,
  bandwidth: null,
  language: "",
  name: "",
  sound: "",
  ...values,
});

// --- HLS -------------------------------------------------------------------

const VIDEO_CODEC = /avc|hvc|hev|dvh|dva|av01|vp0?[89]|mp4v/;

export function attributesOf(line) {
  const attributes = Object.create(null);
  const list = line.slice(line.indexOf(":") + 1);
  for (const [, name, value] of list.matchAll(
    /(?:^|,) *([A-Z0-9-]+)=("[^"]*"|[^",]*)/g
  )) {
    attributes[name] = value.replaceAll('"', "");
  }
  return attributes;
}

/** The lines of a playlist as [tag, line]. The tag of an address is "". */
export function* hlsLines(text) {
  if (!text.trimStart().startsWith("#EXTM3U")) {
    throw new UnreadableManifest();
  }
  for (const [part] of text.matchAll(/[^\r\n]+/g)) {
    const line = part.trim();
    if (line) {
      yield [line.startsWith("#") ? line.split(":", 1)[0] : "", line];
    }
  }
}

/**
 * Read an HLS playlist: either one with all qualities, or one with the pieces
 * of a single quality. `parts` are the addresses of other files that belong to
 * the stream.
 */
export function readHls(text, url) {
  const manifest = { tracks: [], playlists: [], duration: null, isLive: false };
  const variants = [];
  const sounds = [];
  const headers = [];
  const pieces = [];
  let seconds = 0;
  let variant = null;
  let ended = false;
  for (const [tag, line] of hlsLines(text)) {
    if (["#EXT-X-KEY", "#EXT-X-SESSION-KEY"].includes(tag)) {
      checkHlsKey(attributesOf(line), url);
    } else if (tag == "#EXT-X-FAXS-CM") {
      throw new Protected("Adobe Access");
    } else if (tag == "#EXT-X-DEFINE") {
      throw new UnreadableManifest("variables");
    } else if (tag == "#EXT-X-STREAM-INF") {
      variant = attributesOf(line);
    } else if (
      ["#EXT-X-MEDIA", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MAP"].includes(tag)
    ) {
      const values = attributesOf(line);
      if (values.TYPE == "AUDIO") {
        sounds.push(values);
      } else if (values.URI) {
        headers.push(values.URI);
      }
    } else if (tag == "#EXTINF") {
      const length = line.match(/^#EXTINF: *(\d{1,9}(?:\.\d{1,9})?)/);
      seconds += length ? Number(length[1]) : 0;
    } else if (tag == "#EXT-X-ENDLIST") {
      ended = true;
    } else if (!tag && variant) {
      variants.push([variant, join(url, line)]);
      variant = null;
    } else if (!tag && pieces.length < MAX_PARTS) {
      pieces.push(line);
    }
    if (variants.length + sounds.length > MAX_TRACKS) {
      throw new UnreadableManifest("too-large");
    }
  }
  if (variants.length) {
    addHlsTracks(manifest, variants, sounds, url);
  } else {
    manifest.duration = seconds || null;
    manifest.isLive = !ended;
  }
  const names = [...headers, ...unclear(pieces)].slice(0, MAX_PARTS);
  return { manifest, parts: names.map(name => join(url, name)) };
}

function addHlsTracks({ tracks, playlists }, variants, sounds, url) {
  // group -> the track with the sound that is played by default
  const groupSound = new Map();
  const isDefault = values => values.DEFAULT == "YES";
  for (const values of [
    ...sounds.filter(isDefault),
    ...sounds.filter(other => !isDefault(other)),
  ]) {
    let id = "";
    if (values.URI) {
      id = `audio-${tracks.length}`;
      const playlist = join(url, values.URI);
      playlists.push(playlist);
      tracks.push(
        track({
          id,
          kind: "audio",
          playlist,
          language: values.LANGUAGE ?? "",
          name: values.NAME ?? "",
        })
      );
    }
    if (!groupSound.has(values["GROUP-ID"])) {
      groupSound.set(values["GROUP-ID"], id);
    }
  }
  const seen = new Set();
  for (const [values, playlist] of variants) {
    playlists.push(playlist);
    const [width, height] = (values.RESOLUTION ?? "").toLowerCase().split("x");
    const codecs = values.CODECS ?? "";
    // The same quality a second time is a reserve on another server.
    const quality = JSON.stringify([
      width,
      height,
      codecs,
      values.BANDWIDTH,
      values.AUDIO,
    ]);
    if (seen.has(quality)) {
      continue;
    }
    seen.add(quality);
    const kind =
      height || !codecs || VIDEO_CODEC.test(codecs) ? "video" : "audio";
    tracks.push(
      track({
        id: `${kind}-${tracks.length}`,
        kind,
        playlist,
        codecs,
        width: number(width),
        height: number(height),
        bandwidth: number(values.BANDWIDTH),
        sound: (kind == "video" && groupSound.get(values.AUDIO)) || "",
      })
    );
  }
}

// --- DASH ------------------------------------------------------------------

function integer(text) {
  const value = number(text);
  if (value === null) {
    throw new UnreadableManifest();
  }
  return value;
}

/** Seconds of a duration like PT1H2M3.5S. */
function readDuration(text) {
  const [, days, hours, minutes, seconds] =
    (text ?? "").match(
      /^P(?:0+Y)?(?:0+M)?(?:(\d{1,9})D)?T?(?:(\d{1,9})H)?(?:(\d{1,9})M)?(?:(\d{1,9}(?:\.\d{1,9})?)S)?$/
    ) ?? [];
  const part = value => Number(value ?? 0);
  return (
    part(days) * 86400 +
      part(hours) * 3600 +
      part(minutes) * 60 +
      part(seconds) || null
  );
}

/** Fill in a template like "piece-$Number%05d$.m4s". */
function fill(template, values) {
  return template.replace(/\$(\w*)(?:%0(\d{1,2})d)?\$/g, (_, name, length) => {
    if (!name) {
      return "$";
    }
    if (!Object.hasOwn(values, name)) {
      throw new UnreadableManifest();
    }
    return String(values[name]).padStart(Number(length ?? 0), "0");
  });
}

/** What several elements say together. The last one counts. */
function attributesOfAll(elements) {
  const attributes = Object.create(null);
  for (const element of elements) {
    for (const { name, value } of element.attributes) {
      attributes[name] = value;
    }
  }
  return attributes;
}

class Dash {
  /** `root` is the parsed manifest. */
  constructor(root, url) {
    checkDash(root);
    const periods = this.children(root, "Period");
    if (periods.length != 1) {
      throw new UnreadableManifest(periods.length ? "parts" : undefined);
    }
    const [period] = periods;
    this.duration =
      readDuration(period.getAttribute("duration")) ??
      readDuration(root.getAttribute("mediaPresentationDuration"));
    this.isLive = root.getAttribute("type") == "dynamic";
    this.url = join(url, "");
    this.qualities = new Map(); // track -> its elements from the outside in
    for (const group of this.children(period, "AdaptationSet")) {
      for (const element of this.children(group, "Representation")) {
        this.add([root, period, group, element]);
      }
    }
  }

  /** The children with a name, whatever their namespace is. */
  children(element, name) {
    return Array.from(element.children).filter(
      child => child.localName == name
    );
  }

  add(levels) {
    const attribute = name =>
      levels
        .map(level => level.getAttribute(name))
        .filter(value => value)
        .at(-1) ?? "";
    const mimeType = attribute("mimeType");
    const kind = attribute("contentType") || mimeType.split("/")[0];
    if (!["video", "audio"].includes(kind)) {
      return;
    }
    if (this.qualities.size >= MAX_TRACKS) {
      throw new UnreadableManifest("too-large");
    }
    this.qualities.set(
      track({
        id: `${kind}-${this.qualities.size}`,
        kind,
        mimeType,
        codecs: attribute("codecs"),
        width: number(attribute("width")),
        height: number(attribute("height")),
        bandwidth: number(attribute("bandwidth")),
        language: attribute("lang"),
      }),
      levels
    );
  }

  /** The address that the names of a quality's files build on. */
  base(levels) {
    let base = this.url;
    for (const level of levels) {
      // Their addresses build on each other.
      const [address] = this.children(level, "BaseURL");
      base = join(base, address?.textContent ?? "");
    }
    return base;
  }

  address(base, name) {
    if (!name && (base == this.url || base.endsWith("/"))) {
      throw new UnreadableManifest();
    }
    const address = join(base, name);
    if (address.length > MAX_ADDRESS) {
      throw new UnreadableManifest();
    }
    return address;
  }

  /** The addresses of all files of one quality, one after another. */
  *files(levels) {
    const base = this.base(levels);
    for (const { name, range } of this.names(levels)) {
      if (name || !range) {
        yield this.address(base, name);
      }
    }
  }

  /**
   * The same files with what is needed to put them together, for Pieces.sys.mjs:
   * {header, pieces, offset}. `pieces` is null if the header is all there is.
   */
  pieces(levels) {
    const all = name => levels.flatMap(level => this.children(level, name));
    const settings = attributesOfAll(
      ["SegmentBase", "SegmentList", "SegmentTemplate"].flatMap(all)
    );
    const scale = number(settings.timescale) || 1;
    const origin = number(settings.presentationTimeOffset) ?? 0;
    const hasTimeline = all("SegmentTemplate").some(
      element => this.children(element, "SegmentTimeline").length
    );
    const base = this.base(levels);
    let header = null;
    let pieces = null;
    for (const { name, isHeader, range, time } of this.names(levels)) {
      const [, first, last] = range?.match(/^(\d{1,15})-(\d{1,15})$/) ?? [];
      const file = {
        url: this.address(base, name),
        range: last ? [Number(first), Number(last)] : null,
      };
      if (isHeader || time === undefined) {
        header = file;
        continue;
      }
      pieces ??= [];
      file.start = (time - (hasTimeline ? origin : 0)) / scale;
      if (pieces.length) {
        pieces.at(-1).duration = file.start - pieces.at(-1).start;
      }
      file.duration = Math.max(0, (this.duration ?? 0) - file.start);
      pieces.push(file);
    }
    return { header, pieces, offset: -origin / scale };
  }

  /**
   * The files of one quality as {name, isHeader, range, time}. `time` is when
   * the piece begins, as the manifest counts it. A single file has no time.
   */
  *names(levels) {
    const all = name => levels.flatMap(level => this.children(level, name));
    const templates = all("SegmentTemplate");
    const list = all("SegmentList").at(-1);
    if (templates.length) {
      yield* this.namesFromTemplate(templates, levels.at(-1));
    } else if (list) {
      for (const element of this.children(list, "Initialization")) {
        const name = element.getAttribute("sourceURL");
        const range = element.getAttribute("range");
        if (name || range) {
          yield { name: name ?? "", isHeader: true, range };
        }
      }
      const length = number(list.getAttribute("duration")) ?? 0;
      for (const [i, element] of this.children(list, "SegmentURL").entries()) {
        const name = element.getAttribute("media");
        const range = element.getAttribute("mediaRange");
        if (name || range) {
          yield { name: name ?? "", range, time: i * length };
        }
      }
    } else {
      yield { name: "" }; // the base address is a single file
    }
  }

  *namesFromTemplate(templates, representation) {
    const settings = attributesOfAll(templates);
    const known = {
      RepresentationID: representation.getAttribute("id") ?? "",
      Bandwidth: representation.getAttribute("bandwidth") ?? "",
    };
    const { initialization = "", media = "" } = settings;
    if (
      initialization.length + media.length > MAX_ADDRESS ||
      Object.values(known).some(value => value.length > 1000)
    ) {
      throw new UnreadableManifest();
    }
    if (initialization) {
      yield { name: fill(initialization, known), isHeader: true };
    }
    let position = integer(settings.startNumber ?? "1");
    for (const time of this.starts(templates, settings)) {
      const values = { ...known, Number: position++, Time: time };
      yield { name: fill(media, values), time };
    }
  }

  /** The start times of all pieces, as the manifest counts them. */
  *starts(templates, settings) {
    const scale = integer(settings.timescale ?? "1") || 1;
    const timeline = templates
      .flatMap(element => this.children(element, "SegmentTimeline"))
      .at(-1);
    if (!timeline) {
      const length = integer(settings.duration);
      if (!length || !this.duration) {
        throw new UnreadableManifest();
      }
      // A last piece of less than a tenth of a second often exists only on
      // paper.
      const count = Math.ceil(((this.duration - 0.1) * scale) / length);
      for (let i = 0; i < Math.max(count, 1); i++) {
        yield i * length;
      }
      return;
    }
    let time = 0;
    const entries = this.children(timeline, "S");
    for (const [position, entry] of entries.entries()) {
      time = integer(entry.getAttribute("t") ?? String(time));
      const length = integer(entry.getAttribute("d"));
      if (!length) {
        throw new UnreadableManifest();
      }
      const repeat = entry.getAttribute("r") ?? "0";
      let count;
      if (repeat.startsWith("-")) {
        // As often as it fits
        const next = entries[position + 1];
        const end = next
          ? integer(next.getAttribute("t"))
          : (this.duration ?? 0) * scale +
            (number(settings.presentationTimeOffset) ?? 0);
        count = Math.max(Math.ceil((end - time) / length), 1);
      } else {
        count = integer(repeat) + 1;
      }
      for (let i = 0; i < count; i++) {
        yield time + i * length;
      }
      time += length * count;
    }
  }

  /** The first file of every quality, and then the others. */
  *parts() {
    const qualities = [...this.qualities.values()].map(levels =>
      this.files(levels)
    );
    try {
      for (const files of qualities) {
        const { value, done } = files.next();
        if (!done) {
          yield value;
        }
      }
      yield* unclear(take(MAX_PARTS, chain(qualities)));
    } catch (error) {
      // The pieces of a live stream can't always be counted.
      if (!this.isLive || !(error instanceof UnreadableManifest)) {
        throw error;
      }
    }
  }
}

/** `parseXML(text)` gives the root element of a document, or null. */
function parseDash(text, url, parseXML) {
  if (/<!(DOCTYPE|ENTITY)/i.test(text)) {
    // No player needs definitions. They could be an attack.
    throw new UnreadableManifest();
  }
  if (text.split("<").length > MAX_ELEMENTS) {
    throw new UnreadableManifest("too-large");
  }
  const root = parseXML(text.trimStart());
  if (!root) {
    throw new UnreadableManifest();
  }
  return new Dash(root, url);
}

/** The files of the track with this id, with what Pieces.sys.mjs needs. */
export function readDashPieces(text, url, id, parseXML) {
  const content = parseDash(text, url, parseXML);
  const found = [...content.qualities].find(([track]) => track.id == id);
  if (!found) {
    throw new UnreadableManifest();
  }
  return content.pieces(found[1]);
}

/** Read a DASH manifest: {manifest, parts}, like readHls(). */
export function readDash(text, url, parseXML) {
  const content = parseDash(text, url, parseXML);
  const tracks = [...content.qualities.keys()];
  if (!tracks.length) {
    throw new UnreadableManifest();
  }
  // Without a choice, a video gets the best sound in the language that comes
  // first.
  const sounds = tracks.filter(({ kind }) => kind == "audio");
  const sound = best(
    sounds.filter(({ language }) => language == sounds[0].language)
  );
  for (const video of tracks.filter(({ kind }) => kind == "video")) {
    video.sound = sound?.id ?? "";
  }
  const { duration, isLive } = content;
  return {
    manifest: { tracks, playlists: [], duration, isLive },
    parts: content.parts(),
  };
}
