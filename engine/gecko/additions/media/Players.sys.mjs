/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * YouTube's player can be asked for its qualities, and told which one to load.
 * Other players decide by the size of the window.
 */

const YOUTUBE = /(?:^|\.)youtube(?:-nocookie)?\.com$/;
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
const FIND = `document.getElementById("movie_player") ||
  document.getElementById("shorts-player")`;

/** Run a script with the rights of the page, and get its answer: a text. */
function ask(window, script) {
  try {
    const sandbox = Cu.Sandbox(window, {
      sandboxPrototype: window,
      wantXrays: false,
    });
    const answer = Cu.evalInSandbox(script, sandbox);
    Cu.nukeSandbox(sandbox);
    return String(answer);
  } catch {
    return ""; // The player has changed, or isn't there yet.
  }
}

/** The heights that the player of a page offers, the best first, or []. */
export function heightsOf(window) {
  if (!YOUTUBE.test(window.location.hostname)) {
    return [];
  }
  const names = ask(
    window,
    `String((${FIND})?.getAvailableQualityLevels?.() ?? "")`
  );
  return names
    .split(",")
    .map(name => HEIGHTS[name])
    .filter(Boolean);
}

/** Tell the player of a page which height to load, if that is possible. */
export function chooseHeight(window, height) {
  const heights = heightsOf(window);
  const best = heights.find(offered => offered <= height) ?? heights.at(-1);
  const name = Object.keys(HEIGHTS).find(key => HEIGHTS[key] == best);
  if (name) {
    ask(window, `(${FIND}).setPlaybackQualityRange("${name}", "${name}")`);
  }
}
