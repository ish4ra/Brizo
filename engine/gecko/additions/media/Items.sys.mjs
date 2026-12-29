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
 *   isAside      The page has loaded it, but it shows something else.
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
import { coreOf, isUsualName, titleFrom } from "./Titles.sys.mjs";

const BOTH = ["video", "audio"];
const HEIGHTS = [144, 240, 360, 480, 540, 720, 1080, 1440, 2160, 4320];
const GOOD_SOUND = 360; // the height of a video whose sound is good enough
const ROUNDING = 0.03; // between the height of a video and the usual one
const SAME_DURATION = 1.5; // seconds between the pictures and sound of a video
const EXACT = 0.15; // seconds: sound can be so much longer than its pictures
const MIN_DURATION = 1; // seconds
const MIN_SILENT = 3; // seconds, for a file without sound that nothing plays
const SMALL_SOUND = 64 * 1024; // bytes: pages have little sounds for messages
const SMALL_FILE = 100 * 1024;
const TINY_FILE = 10 * 1024;
const SMALL_IMAGE = 4 * 1024;
const MAX_PLAYED = 1080; // the best height of films for every player
const MIN_MORE = 3; // items: it isn't worth it to put away less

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

const SOUND_CODEC = /mp4a|opus|vorbis|ac-?[34]|flac|mp3/i;

const hasOnly = ({ info }, kind) =>
  info?.kinds.length == 1 && info.kinds[0] == kind;

const isClose = (a, b, seconds) =>
  !!a && !!b && Math.abs(a - b) <= Math.max(seconds, a / 200);

const newItem = values => ({
  title: "",
  duration: null,
  isLive: false,
  protectedBy: null,
  problem: "",
  element: null,
  isAside: false,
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
  const { tracks, duration, kind, info } = stream;
  const videos = tracks.filter(track => track.kind == "video");
  const sounds = tracks.filter(track => track.kind == "audio");
  // An HLS playlist without qualities doesn't say what is in it either.
  const isPlain = !tracks.length && !stream.problem;
  const kinds = isPlain ? (info?.kinds ?? BOTH) : tracks.map(own => own.kind);
  const isSound = kinds.length > 0 && !kinds.includes("video");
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
  if (isPlain && !isSound) {
    choices.push({
      id: "all",
      height: info ? qualityOf(info) : null,
      size: null,
      sources: [{ stream, track: null, kinds: BOTH }],
    });
  }
  // In DASH, the formats of a picture without sound are complete.
  const isSilent = isPlain
    ? !kinds.includes("audio")
    : kind == "dash" &&
      videos.length &&
      videos.every(({ codecs }) => codecs && !SOUND_CODEC.test(codecs));
  if (sounds.length || ((isSound || choices.length) && !isSilent)) {
    const track = best(sounds) ?? soundOf(videos) ?? null;
    choices.push({
      id: isSound ? "all" : "sound",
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
    kind: isSound ? "audio" : "video",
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

/**
 * Pages with many players load the same pictures and the same sound again and
 * again, each time from another address. Only the latest copy is of use.
 */
function withoutCopies(files) {
  const groups = Map.groupBy(files, ({ assets, name, size, id }) =>
    size >= SMALL_FILE && name && !assets.size ? `${size} ${name}` : id
  );
  return [...groups.values()].flatMap(copies => {
    const known = copies.filter(({ info }) => info?.kinds.length == 1);
    return known.length
      ? known.reduce((a, b) => (b.seen > a.seen ? b : a))
      : copies;
  });
}

/** Files with the same pictures in several qualities. */
function groupPictures(files) {
  const groups = [];
  for (const stream of files) {
    const { assets, info, url } = stream;
    const host = URL.parse(url)?.host;
    let group = groups.find(other =>
      assets.size || other.assets.size
        ? !assets.isDisjointFrom(other.assets)
        : host == other.host && isClose(info.duration, other.duration, 0.1)
    );
    if (!group) {
      group = { assets, host, duration: info.duration, streams: [] };
      groups.push(group);
    }
    group.assets = group.assets.union(assets);
    group.streams.push(stream);
  }
  return groups;
}

/** The sound that belongs to a group of pictures, or null. */
function findSound({ assets, duration, streams }, sounds, isOnlyGroup) {
  const distance = ({ seen }) =>
    Math.min(...streams.map(stream => Math.abs(stream.seen - seen)));
  return (
    sounds
      .filter(sound =>
        assets.size && sound.assets.size
          ? !assets.isDisjointFrom(sound.assets)
          : isClose(duration, sound.info.duration, SAME_DURATION) ||
            (isOnlyGroup && sounds.length == 1)
      )
      .sort((a, b) => distance(a) - distance(b))[0] ?? null
  );
}

function itemOfPair({ duration, streams }, sound) {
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
    id: `pair-${streams[0].id}`,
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

const assetsOf = ({ streams }) =>
  new Set(streams.flatMap(({ assets }) => [...assets]));

/** The same file can be on several servers. */
const filesOf = ({ streams }) =>
  new Set(
    streams
      .filter(({ kind, size }) => size >= SMALL_FILE && !isManifest(kind))
      .map(({ name, size, url }) => `${size} ${name || fileName({ url })}`)
  );

/** Some websites offer a video as a stream and as files, side by side. */
function hasSameName(a, b) {
  const [first, second] = [a, b].map(({ streams: [{ url }] }) => ({
    host: URL.parse(url)?.host,
    core: coreOf(fileName({ url })),
  }));
  return (
    first.host == second.host &&
    first.core == second.core &&
    !isUsualName(first.core) &&
    isClose(a.duration, b.duration, MIN_DURATION)
  );
}

function isSame(a, b) {
  const [first, second] = [a, b].map(assetsOf);
  return first.size && second.size
    ? !first.isDisjointFrom(second)
    : !filesOf(a).isDisjointFrom(filesOf(b)) || hasSameName(a, b);
}

const canBeMerged = ({ kind, isLive, problem, protectedBy }) =>
  kind == "video" && !isLive && !problem && !protectedBy;

const offersSound = ({ choices }) => choices.some(({ isSound }) => isSound);

/** Pictures alone, together with the sound of the same video from elsewhere. */
const addSound = (choice, sound) => ({
  ...choice,
  size: choice.size && sound.size && choice.size + sound.size,
  isEstimate: choice.isEstimate || sound.isEstimate,
  sources: [
    ...choice.sources.map(source => ({ ...source, kinds: ["video"] })),
    ...sound.sources,
  ],
});

function merge(items) {
  const choices = items.flatMap(item =>
    item.choices.map(choice => ({
      ...choice,
      id: `${item.id}-${choice.id}`,
      isSilent: !offersSound(item),
    }))
  );
  const isExact = ({ size, isEstimate }) => !!size && !isEstimate;
  // A file that has only the sound is the best one to load.
  const sound =
    choices.find(choice => choice.isSound && isExact(choice)) ??
    choices.find(({ isSound }) => isSound);
  const videos = choices
    .filter(({ isSound }) => !isSound)
    .map(choice =>
      choice.isSilent && sound ? addSound(choice, sound) : choice
    );
  const known = videos.filter(({ height }) => height);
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

/** Whether two pictures have the same size. One of them can be turned. */
function isSameSize(a, b) {
  const isNear = (x, y) => Math.abs(x - y) <= 2;
  return (
    (isNear(a.width, b.width) && isNear(a.height, b.height)) ||
    (isNear(a.width, b.height) && isNear(a.height, b.width))
  );
}

/**
 * How well an item fits what an element plays: from 0, not at all, to 5. Pages
 * with short videos often have several of the same duration, and the first
 * piece of a video doesn't always say how long it is.
 */
function compare({ duration, streams }, element) {
  let points = 1; // for what nobody knows
  if (duration && element.duration) {
    if (!isClose(duration, element.duration, SAME_DURATION)) {
      return 0;
    }
    points = Math.abs(duration - element.duration) <= EXACT ? 3 : 2;
  }
  const sizes = streams
    .flatMap(({ tracks, info }) => [...tracks, info])
    .filter(own => own?.width && own.height);
  if (!sizes.length) {
    return points + 1;
  }
  if (sizes.some(size => isSameSize(size, element))) {
    return points + 2;
  }
  // The file that is playing must be here. A manifest can be wrong.
  return streams.some(({ kind }) => isManifest(kind)) ? points : 0;
}

/** Whether it can be saved, but without the sound that people hear. */
const lacksSound = (item, element) =>
  element.hasSound && !item.problem && !item.protectedBy && !offersSound(item);

/** The item that a player gives to the browser in pieces, or undefined. */
function findPieces(items, element) {
  const all = items
    .filter(item => !lacksSound(item, element))
    .map(item => ({
      item,
      points: compare(item, element),
      // From a stream, or from separate files
      isInPieces:
        item.streams.some(({ kind }) => isManifest(kind)) ||
        item.choices.some(({ sources }) => sources.length > 1),
    }));
  const [first] = all
    .filter(({ points, isInPieces }) => isInPieces && points > 2)
    .sort((a, b) => b.points - a.points || !!a.item.element - !!b.item.element);
  // Some players cut an ordinary file into pieces, like TikTok's.
  const files = all.filter(({ points }) => points == 5);
  const possible = all.filter(
    ({ item, points, isInPieces }) => isInPieces && points == 2 && !item.element
  );
  return (
    first ??
    (files.length == 1 ? files[0] : undefined) ??
    (possible.length == 1 ? possible[0] : undefined)
  )?.item;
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

/** The same for a stream whose manifest doesn't say what is in it. */
function completeStream(item, { isVideo, width, height }) {
  const videos = item.choices.filter(({ isSound }) => !isSound);
  const isUnknown = item.streams.every(
    ({ tracks, info }) => !tracks.length && !info
  );
  if (!isVideo && isUnknown && videos.length < item.choices.length) {
    item.kind = "audio";
    item.choices = item.choices
      .filter(({ isSound }) => isSound)
      .map(choice => ({ ...choice, id: "all" }));
  } else if (isVideo && videos.length == 1) {
    videos[0].height ??= qualityOf({ width, height });
  }
}

/** Returns whether everything that people see or hear is one of the items. */
function addElements(items, elements, protectedBy) {
  const rest = [];
  for (const element of elements) {
    const { src, isInPieces, duration, area } = element;
    const own = /^https?:/.test(src) && address(src);
    const fileOf = ({ streams }) =>
      streams.find(
        ({ url, askedFor }) => address(url) == own || askedFor == own
      );
    const item = isInPieces ? findPieces(items, element) : items.find(fileOf);
    if (!item) {
      rest.push(element);
      continue;
    }
    if (isInPieces) {
      completeStream(item, element);
    } else {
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
  return !rest.some(({ area, isPlaying }) => area || isPlaying);
}

// ----------------------------------------------------------------------------

/** Clicks and beeps of a page, and tiny files that its player tries out. */
function isNoise({ kind, duration, element, streams }) {
  if (kind == "audio") {
    return duration > 0 && duration < MIN_DURATION;
  }
  const isShort = duration > 0 && duration < MIN_SILENT;
  return (
    !element &&
    streams.every(
      stream =>
        (isShort && hasOnly(stream, "video")) ||
        (stream.kind == "video" &&
          !stream.info?.duration &&
          stream.size < TINY_FILE)
    )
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
  const files = withoutCopies(media.filter(({ kind }) => !isManifest(kind)));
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
  const isComplete = addElements(items, elements, protectedBy);
  items = items.filter(item => !isNoise(item));
  // One line is enough to say that the page is protected.
  const isProtected = item => !!item.protectedBy;
  const shown =
    items.find(item => isProtected(item) && item.element) ??
    items.find(isProtected);
  items = items.filter(item => !isProtected(item) || item == shown);
  // Many websites load the next videos long before somebody gets to them.
  if (isComplete && items.some(({ element }) => element)) {
    for (const item of items) {
      item.isAside = !item.element && !isProtected(item);
    }
  }
  const others = streams.filter(
    ({ kind, size }) =>
      kind == "archive" || (kind == "image" && !(size < SMALL_IMAGE && size))
  );
  return [...items, ...others.map(itemOfFile)];
}

/** The items that people look for, and all the others: {main, more}. */
export function divide(items) {
  const more = items.filter(({ isAside }) => isAside);
  return more.length < MIN_MORE
    ? { main: items, more: [] }
    : { main: items.filter(({ isAside }) => !isAside), more };
}

/** What the badge counts. Pages are full of images and little sounds. */
export const isCounted = ({ kind, protectedBy, choices }) =>
  !protectedBy &&
  kind != "image" &&
  !(kind == "audio" && choices[0]?.size && choices[0].size < SMALL_SOUND);
