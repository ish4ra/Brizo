/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * YouTube's player can be asked for its qualities, and told which one to load.
 * Other players decide by the size of the window.
 */

const PLAYER = "#movie_player, #shorts-player, .html5-video-player";
const MEMORY = "yt-player-quality"; // what it keeps for the next video
// YouTube's names for the heights of its videos
const HEIGHTS = {
  highres: 4320,
  hd2160: 2160,
  hd1440: 1440,
  hd1080: 1080,
  hd720: 720,
  large: 480,
  medium: 360,
  small: 240,
  tiny: 144,
};

/** Call a function of the player around a <video>. The answer is a text. */
function ask(video, name, ...args) {
  try {
    return String(Cu.waiveXrays(video.closest(PLAYER))[name](...args));
  } catch {
    return ""; // It is another player, or it isn't ready yet.
  }
}

/** What the page stores, or null if it may not do that. */
function storageOf(video) {
  try {
    return video.ownerDocument.defaultView.localStorage;
  } catch {
    return null;
  }
}

/** The heights that the player of a <video> offers, the best first, or []. */
export const heightsOf = video =>
  ask(video, "getAvailableQualityLevels")
    .split(",")
    .map(name => HEIGHTS[name])
    .filter(Number.isInteger);

/**
 * Tell the player which height to load. Returns false if there is nothing to
 * do: it loads this height already, or it can't be asked.
 */
export function chooseHeight(video, height) {
  const heights = heightsOf(video);
  const best = heights.find(offered => offered <= height) ?? heights.at(-1);
  const name = Object.keys(HEIGHTS).find(key => HEIGHTS[key] == best);
  if (!name || ask(video, "getPlaybackQuality") == name) {
    return false;
  }
  const storage = storageOf(video);
  const before = storage?.getItem(MEMORY) ?? null;
  ask(video, "setPlaybackQualityRange", name, name);
  // It counts for this file, and not for the next video that somebody watches.
  if (before !== null) {
    storage.setItem(MEMORY, before);
  } else {
    storage?.removeItem(MEMORY);
  }
  return true;
}
