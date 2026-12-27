/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Turns what a page has loaded into what people see on it. Many websites have
 * the qualities of a video, its pictures and its sound in different files. Here
 * they become one item with a choice of qualities.
 *
 * An item:
 *   id           stays the same as long as the page offers it
 *   kind         "video", "audio", "archive" or "image"
 *   title        for people, or "" if only the page has one
 *   duration, isLive, protectedBy, problem
 *   element      what plays it on the page, or null: see MediaPageChild.sys.mjs
 *   choices      what can be saved, the best first. Each of them has:
 *     id, height, size (in bytes, or null), isEstimate
 *     isSound    without the pictures
 *     sources    [{stream, kinds, track}]: one, or one for the pictures and one
 *                for the sound. None of them if the browser has to watch how
 *                the page plays it.
 *   languages    of the sound, if there are several: [{id, language, name}]
 */

import { isBetter } from "./Manifests.sys.mjs";
import { address, extensionOf, fileName, isManifest } from "./Streams.sys.mjs";

const BOTH = ["video", "audio"];
const HEIGHTS = [144, 240, 360, 480, 540, 720, 1080, 1440, 2160, 4320];
const GOOD_SOUND = 360; // the height of a video whose sound is good enough
const ROUNDING = 0.03; // between the height of a video and the usual one
const SAME_DURATION = 1.5; // seconds between the pictures and sound of a video
const EXACT = 0.1; // seconds between two files that were made from one video
const MIN_DURATION = 1; // seconds
const MIN_SILENT = 3; // seconds, for a file without sound that nothing plays
const SMALL_SOUND = 64 * 1024; // bytes: pages have little sounds for messages
const SMALL_FILE = 100 * 1024;
const SMALL_IMAGE = 4 * 1024;
const MAX_TITLE = 120;
const MAX_PLAYED = 1080; // the best height of films for every player

/** The number that people know for a quality, whatever its shape is. */
export function qualityOf({ width, height }) {
  if (!height || !width) {
    return height || null;
  }
  // A film for the cinema has less height than others of its quality.
  const short = Math.min(width, height);
  const value = Math.max(short, Math.round(Math.max(width, height) * (9 / 16)));
  const isSquare = Math.max(width, height) < short * 1.4;
  const best = isSquare ? short : value;
  return (
    HEIGHTS.find(usual => Math.abs(usual - best) <= usual * ROUNDING) ?? best
  );
}

/** The number that Facebook and Instagram give a video, from its address. */
export function assetOf(url) {
  const encoded = URL.parse(url)?.searchParams.get("efg");
  try {
    const text = atob((encoded ?? "").replace(/-/g, "+").replace(/_/g, "/"));
    return text.match(/"(?:xpv_asset_id|video_id)":\s*"?(\d{5,20})/)?.[1] ?? "";
  } catch {
    return "";
  }
}

const USUAL_NAME =
  /^(?:(?:audio|clip|default|dash|download|file|film|hls|index|init|main|manifest|master|media|movie|mp4|output|play|player|playlist|reels?|sound|source|story|stream|track|video)|\d+[kp]|[\W\d_])*$/i;
const SOUND_CODEC = /mp4a|opus|vorbis|ac-?[34]|flac|mp3/i;
const CODE = /^(?:\d{6,}|(?=\S*\d)(?=\S*[a-z])\S{8,}|\S{25,})$/i;

const FORMAT =
  /^(?:\d{3,4}p\d*|\d+x\d+p?|\d+(?:fps|k|kbps)|av1|avc\d?|dash|fhd|fmp4|h26[45]|hd|hevc|high|hls|hq|index|low|lq|m3u8|m4v|manifest|master|medium|mobile|mov|mp4|mpd|ogv|playlist|sd|uhd|vp\d+|webm)$/i;

/** What the names of the same video have in common, whatever the quality is. */
const coreOf = name =>
  name
    .split(/[\s._-]+/)
    .filter(word => word && !FORMAT.test(word))
    .join(" ")
    .toLowerCase();

/** A title from the name of a file, or "" if only machines understand it. */
export function titleFrom(name) {
  const parts = name.replace(/^.*[\\/]/, "").split(".");
  if (/^[a-z0-9]{1,5}$/i.test(parts.at(-1))) {
    parts.pop();
  }
  while (FORMAT.test(parts.at(-1))) {
    parts.pop();
  }
  const text = parts
    .join(".")
    .replace(/[_+\s]+/g, " ")
    .trim();
  const words = text.split(/[ .-]+/);
  const codes = words.filter(word => CODE.test(word)).length;
  return text.length < 3 || USUAL_NAME.test(text) || codes * 3 > words.length
    ? ""
    : text.slice(0, MAX_TITLE);
}

const lettersOf = text => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/** The title of a page, without a number of messages and the website's name. */
export function cleanTitle(title, host) {
  const text = title.replace(/^\s*\(\d+\+?\)\s*/, "").trim();
  const names = host.split(".").map(lettersOf);
  const isSite = part =>
    [...names, names.slice(-2).join("")].includes(lettersOf(part));
  const parts = text.split(/(\s+[-\u2013\u2014|\u00b7\u2022/:]\s+)/);
  if (parts.length > 2 && isSite(parts.at(-1))) {
    parts.splice(-2);
  }
  const rest = parts.join("").trim();
  return isSite(rest) ? "" : rest.slice(0, MAX_TITLE);
}

const hasOnly = ({ info }, kind) =>
  info?.kinds.length == 1 && info.kinds[0] == kind;

const isClose = (a, b, seconds) =>
  !!a && !!b && Math.abs(a - b) <= Math.max(seconds, a / 200);

/** Nobody has seen the content of the manifest, but it can be loaded. */
const isUnknown = ({ manifest, problem }) => !manifest && !problem;

const newItem = values => ({
  title: "",
  duration: null,
  isLive: false,
  protectedBy: null,
  problem: "",
  element: null,
  streams: [],
  choices: [],
  languages: [],
  ...values,
});

/** One choice for every quality, the best first. */
function bestOfEach(choices, isBetterThan) {
  const winners = new Map();
  for (const choice of choices) {
    const winner = winners.get(choice.height);
    if (!winner || isBetterThan(choice, winner)) {
      winners.set(choice.height, choice);
    }
  }
  return [...winners.values()].sort((a, b) => b.height - a.height);
}

const best = tracks =>
  tracks.reduce((a, b) => (isBetter(b, a) ? b : a), tracks[0]);

// --- Streams ----------------------------------------------------------------

/** The smallest quality whose sound is good, if only that is wanted. */
function soundOf(videos) {
  const sorted = videos.toSorted(
    (a, b) => a.height - b.height || a.bandwidth - b.bandwidth
  );
  return sorted.find(({ height }) => height >= GOOD_SOUND) ?? sorted.at(-1);
}

function itemOfStream(stream) {
  const { tracks, duration, kind } = stream;
  const videos = tracks.filter(track => track.kind == "video");
  const sounds = tracks.filter(track => track.kind == "audio");
  const sizeOf = (...wanted) => {
    const rate = wanted.reduce((sum, { bandwidth }) => sum + bandwidth, 0);
    return rate && duration ? Math.round((rate * duration) / 8) : null;
  };
  const toChoice = track => {
    const sound = sounds.find(({ id }) => id == track.sound);
    return {
      id: track.id,
      height: qualityOf(track),
      // In HLS, the number for the pictures has the sound in it already.
      size: sizeOf(track, ...(sound && kind == "dash" ? [sound] : [])),
      isEstimate: true,
      track,
      sources: sound
        ? [
            { stream, track, kinds: ["video"] },
            { stream, track: sound, kinds: ["audio"] },
          ]
        : [{ stream, track, kinds: BOTH }],
    };
  };
  const known = videos.filter(({ height }) => height);
  const choices = known.length
    ? bestOfEach(known.map(toChoice), (a, b) => isBetter(a.track, b.track))
    : videos.slice(0, 1).map(() => toChoice(best(videos)));
  if (!tracks.length && (stream.manifest || isUnknown(stream))) {
    choices.push({
      id: "all",
      height: null,
      size: null,
      sources: [{ stream, track: null, kinds: BOTH }],
    });
  }
  // In DASH, the formats of a picture without sound are complete.
  const isSilent =
    kind == "dash" &&
    videos.length &&
    videos.every(({ codecs }) => codecs && !SOUND_CODEC.test(codecs));
  if (sounds.length || (choices.length && !isSilent)) {
    const track = best(sounds) ?? soundOf(videos) ?? null;
    choices.push({
      id: "sound",
      isSound: true,
      height: null,
      size: sounds.length ? sizeOf(track) : null,
      isEstimate: true,
      sources: [{ stream, track, kinds: ["audio"] }],
    });
  }
  const languages = new Map();
  for (const sound of sounds) {
    const key = sound.language || sound.name;
    if (key && !languages.has(key)) {
      languages.set(key, sound);
    }
  }
  return newItem({
    id: stream.id,
    kind: tracks.length && !videos.length ? "audio" : "video",
    duration: stream.isLive ? null : duration,
    isLive: stream.isLive,
    protectedBy: stream.protectedBy,
    problem: stream.problem,
    streams: [stream],
    choices,
    languages: languages.size > 1 ? [...languages.values()] : [],
  });
}

// --- Files ------------------------------------------------------------------

/** Files with the same pictures in several qualities. */
function groupPictures(files) {
  const groups = [];
  for (const stream of files) {
    const { url, info } = stream;
    const asset = assetOf(url);
    const host = URL.parse(url)?.host;
    let group = groups.find(other =>
      asset || other.asset
        ? asset == other.asset
        : host == other.host && isClose(info.duration, other.duration, 0.1)
    );
    if (!group) {
      group = { asset, host, duration: info.duration, streams: [] };
      groups.push(group);
    }
    group.streams.push(stream);
  }
  return groups;
}

/** The sound that belongs to a group of pictures, or null. */
function findSound({ asset, duration, streams }, sounds, isOnlyGroup) {
  const distance = ({ seen }) =>
    Math.min(...streams.map(stream => Math.abs(stream.seen - seen)));
  return (
    sounds
      .filter(({ url, info }) => {
        const other = assetOf(url);
        return asset && other
          ? asset == other
          : isClose(duration, info.duration, SAME_DURATION) ||
              (isOnlyGroup && sounds.length == 1);
      })
      .sort((a, b) => distance(a) - distance(b))[0] ?? null
  );
}

function itemOfPair({ asset, duration, streams }, sound) {
  const toSource = (stream, kind) => ({ stream, track: null, kinds: [kind] });
  const all = [...streams, sound];
  const choices = bestOfEach(
    streams.map(stream => ({
      id: stream.id,
      height: qualityOf(stream.info),
      size: stream.size && sound.size && stream.size + sound.size,
      sources: [toSource(stream, "video"), toSource(sound, "audio")],
    })),
    (a, b) => a.size > b.size
  );
  return newItem({
    id: `pair-${asset || streams[0].id}`,
    kind: "video",
    duration: duration ?? sound.info.duration,
    protectedBy: all.find(({ protectedBy }) => protectedBy)?.protectedBy,
    streams: all,
    choices: [
      ...choices,
      {
        id: "sound",
        isSound: true,
        height: null,
        size: sound.size,
        sources: [toSource(sound, "audio")],
      },
    ],
  });
}

function itemOfFile(stream) {
  const { id, info, mimeType, name, protectedBy, size, url } = stream;
  const isSound = stream.kind == "audio" || hasOnly(stream, "audio");
  const choices = [];
  // Pictures or sound alone, as players load them, need a clean file.
  const kinds =
    stream.kind == "video" && info?.kinds.length == 1 ? info.kinds : BOTH;
  choices.push({
    id: "file",
    isSound,
    height: isSound || !info ? null : qualityOf(info),
    size,
    sources: [{ stream, track: null, kinds }],
  });
  const canBeRead =
    info || /mp4|webm|quicktime/.test(mimeType) || extensionOf(name) == "mp4";
  if (stream.kind == "video" && kinds == BOTH && canBeRead) {
    choices.push({
      id: "sound",
      isSound: true,
      height: null,
      size: null,
      sources: [{ stream, track: null, kinds: ["audio"] }],
    });
  }
  return newItem({
    id,
    kind: isSound ? "audio" : stream.kind,
    title: titleFrom(name || fileName({ url })),
    ending: extensionOf(name),
    duration: info?.duration ?? null,
    protectedBy,
    streams: [stream],
    choices,
  });
}

// --- The same video, several times -------------------------------------------

/** Names that only the files of one video have. */
function namesOf({ streams }) {
  const names = new Set();
  for (const stream of streams) {
    const { url, size } = stream;
    const name = stream.name || fileName({ url });
    const asset = assetOf(url);
    if (asset) {
      names.add(`asset ${asset}`);
    }
    if (size >= SMALL_FILE && !isManifest(stream.kind)) {
      names.add(`file ${size} ${name}`); // on several servers
    }
  }
  return names;
}

/** Some websites offer a video as a stream and as files, side by side. */
function hasSameName(a, b) {
  const [first, second] = [a, b].map(({ streams: [{ url }] }) => ({
    host: URL.parse(url)?.host,
    core: coreOf(fileName({ url })),
  }));
  return (
    first.host == second.host &&
    first.core == second.core &&
    !USUAL_NAME.test(first.core) &&
    isClose(a.duration, b.duration, MIN_DURATION)
  );
}

const isSame = (a, b) =>
  !namesOf(a).isDisjointFrom(namesOf(b)) || hasSameName(a, b);

const canBeMerged = ({ kind, isLive, problem, protectedBy }) =>
  kind == "video" && !isLive && !problem && !protectedBy;

function merge(items) {
  const choices = items.flatMap(({ id, choices: own }) =>
    own.map(choice => ({ ...choice, id: `${id}-${choice.id}` }))
  );
  const isExact = ({ size, isEstimate }) => !!size && !isEstimate;
  const videos = choices.filter(({ isSound }) => !isSound);
  const known = videos.filter(({ height }) => height);
  // A file that has only the sound is the best one to load.
  const sound =
    choices.find(choice => choice.isSound && isExact(choice)) ??
    choices.find(({ isSound }) => isSound);
  const firstOf = name => items.find(item => item[name])?.[name];
  const orderOf = ({ streams }) =>
    Math.min(...streams.map(({ order }) => order));
  return newItem({
    id: items.toSorted((a, b) => orderOf(a) - orderOf(b))[0].id,
    kind: "video",
    title: firstOf("title") ?? "",
    ending: items[0].ending,
    duration: firstOf("duration") ?? null,
    streams: items.flatMap(({ streams }) => streams),
    choices: [
      ...(known.length
        ? bestOfEach(known, (a, b) => isExact(a) && !isExact(b))
        : videos.slice(0, 1)),
      ...(sound ? [{ ...sound, id: "sound" }] : []),
    ],
    languages: items.find(({ languages }) => languages.length)?.languages ?? [],
  });
}

function mergeSame(items) {
  const groups = [];
  for (const item of items) {
    const group =
      canBeMerged(item) &&
      groups.find(([first]) => canBeMerged(first) && isSame(first, item));
    if (group) {
      group.push(item);
    } else {
      groups.push([item]);
    }
  }
  return groups.map(group => (group.length > 1 ? merge(group) : group[0]));
}

// --- What the page plays ----------------------------------------------------

/** Nobody has seen files for it, but the browser can watch how it plays. */
function itemOfElement(element, protectedBy) {
  const { key, isVideo, hasSound, duration, isLive, heights } = element;
  const choices = heights
    .filter(height => height <= MAX_PLAYED)
    .map(height => ({ id: `best-${height}`, height }));
  if (isVideo && !choices.length) {
    choices.push({ id: "best" });
  }
  if (hasSound || !isVideo) {
    choices.push({ id: "sound", isSound: true });
  }
  return newItem({
    id: `element-${key}`,
    kind: isVideo ? "video" : "audio",
    duration,
    isLive,
    protectedBy,
    element,
    choices: choices.map(choice => ({
      height: null,
      size: null,
      sources: [],
      ...choice,
    })),
  });
}

/** The item that a player gives to the browser in pieces, or undefined. */
function findPieces(items, { duration, width, height }) {
  // From a stream, or from separate files
  const inPieces = items.filter(
    ({ streams, choices }) =>
      streams.some(({ kind }) => isManifest(kind)) ||
      choices.some(({ sources }) => sources.length > 1)
  );
  const open = inPieces.filter(item => !item.duration && !item.element);
  // Some players cut an ordinary file into pieces, like TikTok's.
  const files = items.filter(({ streams: [{ info }], ...item }) => {
    const isExact = Math.abs(item.duration - duration) <= EXACT;
    return isExact && info?.width == width && info.height == height;
  });
  return (
    inPieces.find(item => isClose(item.duration, duration, SAME_DURATION)) ??
    (open.length == 1 ? open[0] : undefined) ??
    (files.length == 1 ? files[0] : undefined)
  );
}

/** What plays a file knows more about it than the first bytes of the file. */
function completeFile(item, { url }, { width, height, hasSound }) {
  const isOwn = ({ sources: [{ stream }] }) => stream.url == url;
  for (const choice of item.choices) {
    if (!choice.isSound && isOwn(choice)) {
      choice.height ??= qualityOf({ width, height });
    }
  }
  if (!hasSound) {
    item.choices = item.choices.filter(
      choice => !choice.isSound || !isOwn(choice)
    );
  }
}

function addElements(items, elements, protectedBy) {
  const rest = [];
  for (const element of elements) {
    const { src, isInPieces, duration, area } = element;
    const own = /^https?:/.test(src) && address(src);
    const fileOf = ({ streams }) =>
      streams.find(({ url }) => address(url) == own);
    const item = isInPieces ? findPieces(items, element) : items.find(fileOf);
    if (!item) {
      rest.push(element);
      continue;
    }
    if (!isInPieces) {
      completeFile(item, fileOf(item), element);
    }
    if (!item.element || area > item.element.area) {
      item.element = element;
      item.duration ??= duration;
    }
  }
  // Pages play little films everywhere. Only the largest one is worth it.
  const [largest] = rest
    .filter(({ isInPieces }) => isInPieces)
    .filter(({ duration, isLive }) => duration >= MIN_DURATION || isLive)
    .sort((a, b) => b.area - a.area);
  if (largest) {
    items.push(itemOfElement(largest, protectedBy));
  }
}

// ----------------------------------------------------------------------------

/** Clicks and beeps of a page, and tiny files that its player tries out. */
function isNoise({ kind, duration, element, streams }) {
  if (kind == "audio") {
    return duration > 0 && duration < MIN_DURATION;
  }
  return (
    !element &&
    duration > 0 &&
    duration < MIN_SILENT &&
    streams.every(stream => hasOnly(stream, "video"))
  );
}

/**
 * What a page offers, the latest first. `elements` are what it plays: see
 * MediaDetector.sys.mjs.
 */
export function itemsOf({ streams, elements = [], protectedBy = null }) {
  const media = streams.filter(
    ({ kind, isPending, isEmbedded, isUsed }) =>
      !["image", "archive"].includes(kind) &&
      !isPending &&
      (!isEmbedded || isUsed)
  );
  let items = media
    .filter(({ kind }) => isManifest(kind))
    .map(stream => itemOfStream(stream));
  const files = media.filter(({ kind }) => !isManifest(kind));
  const groups = groupPictures(files.filter(file => hasOnly(file, "video")));
  const sounds = files.filter(file => hasOnly(file, "audio"));
  const paired = new Set();
  for (const group of groups) {
    const sound = findSound(group, sounds, groups.length == 1);
    if (sound) {
      const item = itemOfPair(group, sound);
      items.push(item);
      item.streams.forEach(stream => paired.add(stream));
    }
  }
  items.push(...files.filter(file => !paired.has(file)).map(itemOfFile));
  const lastSeen = item => Math.max(...item.streams.map(({ seen }) => seen));
  items.sort((a, b) => lastSeen(b) - lastSeen(a));
  items = mergeSame(items);
  addElements(items, elements, protectedBy);
  items = items.filter(item => !isNoise(item));
  // One line is enough to say that the page is protected.
  const isProtected = item => !!item.protectedBy;
  const shown =
    items.find(item => isProtected(item) && item.element) ??
    items.find(isProtected);
  items = items.filter(item => !isProtected(item) || item == shown);
  const others = streams.filter(
    ({ kind, size }) =>
      kind == "archive" || (kind == "image" && !(size < SMALL_IMAGE && size))
  );
  return [...items, ...others.map(itemOfFile)];
}

/** What the badge counts. Pages are full of images and little sounds. */
export const isCounted = ({ kind, protectedBy, choices }) =>
  !protectedBy &&
  kind != "image" &&
  !(kind == "audio" && choices[0]?.size && choices[0].size < SMALL_SOUND);
