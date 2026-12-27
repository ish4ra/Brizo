/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Some websites, such as Facebook and Instagram, have the manifests of their
 * videos in the page itself: as texts in JSON. With them, all qualities are
 * known, and which sound belongs to which pictures.
 */

const START = /(?:<|\\u003[cC])MPD[\s\\]/g;
const MAX_MANIFESTS = 100; // of one text
const MAX_LENGTH = 1024 ** 2; // characters of one manifest

/** Where the JSON string around a position begins and ends: [start, end]. */
function findString(text, position) {
  const isEscaped = at => {
    let count = 0;
    while (text[at - 1 - count] == "\\") {
      count++;
    }
    return count % 2 == 1;
  };
  let start = position;
  do {
    start = text.lastIndexOf('"', start - 1);
  } while (start > 0 && isEscaped(start));
  let end = position;
  do {
    end = text.indexOf('"', end + 1);
  } while (end > 0 && isEscaped(end));
  return start < 0 || end < 0 ? null : [start, end + 1];
}

/** All DASH manifests that are part of a text with JSON. */
export function findManifests(text) {
  const manifests = new Set();
  let end = 0;
  for (const { index } of text.matchAll(START)) {
    const place = index >= end && findString(text, index);
    if (!place || place[1] - place[0] > MAX_LENGTH) {
      continue;
    }
    [, end] = place;
    try {
      const manifest = JSON.parse(text.slice(...place));
      if (/^\s*<(?:\?xml|MPD)/.test(manifest)) {
        manifests.add(manifest);
      }
    } catch {
      // It only looked like one.
    }
    if (manifests.size >= MAX_MANIFESTS) {
      break;
    }
  }
  return [...manifests];
}
