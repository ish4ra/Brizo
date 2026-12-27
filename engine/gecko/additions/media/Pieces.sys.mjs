/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * List the pieces of one quality of a stream, in the order in which they are
 * played. Manifests.sys.mjs has checked the manifest before: here, only
 * encryption is checked again.
 *
 * Every piece is {url, range, start, duration, header, key, clock}:
 *   range   [first byte, last byte], or null for the whole file
 *   start   when it begins, in seconds
 *   header  {url, range, key}: the file that describes it, or null
 *   key     {url, iv}: how it is encrypted (AES-128, for everybody), or null
 *   clock   the name of the clock that the times inside of it come from
 */

import { checkHlsKey } from "./Drm.sys.mjs";
import {
  MAX_PARTS,
  UnreadableManifest,
  attributesOf,
  hlsLines,
  join,
  readDashPieces,
} from "./Manifests.sys.mjs";

/** "1000@200" as [first byte, last byte]. `next` is where it starts if not said. */
function readRange(text, next) {
  const [, length, start = next] = text.match(/(\d{1,15})(?:@(\d{1,15}))?/) ?? [];
  if (!Number(length) || start === undefined) {
    throw new UnreadableManifest();
  }
  return [Number(start), Number(start) + Number(length) - 1];
}

/** 16 bytes from "0x…", or from the number of a piece. */
function readVector(text, sequence) {
  const digits = text?.match(/^0x([0-9a-f]{1,32})$/i)?.[1];
  if (text && !digits) {
    throw new UnreadableManifest();
  }
  const all = (digits ?? sequence.toString(16)).padStart(32, "0");
  return Uint8Array.from(all.match(/../g), byte => parseInt(byte, 16));
}

/**
 * The pieces of an HLS playlist: {pieces, isLive, target}. `target` is the
 * longest duration of a piece, in seconds.
 */
export function hlsPieces(text, url) {
  const pieces = [];
  let sequence = 0;
  let clock = 0;
  let start = 0;
  let target = 0;
  let isLive = true;
  let header = null;
  let key = null;
  let duration = 0;
  let range = "";
  let isMissing = false;
  const ends = new Map(); // address -> where its next range starts
  for (const [tag, line] of hlsLines(text)) {
    const value = line.slice(tag.length + 1).trim();
    if (tag == "#EXT-X-KEY") {
      const attributes = attributesOf(line);
      checkHlsKey(attributes, url);
      key =
        attributes.METHOD == "NONE"
          ? null
          : { url: join(url, attributes.URI), iv: attributes.IV };
    } else if (tag == "#EXT-X-MAP") {
      const { URI, BYTERANGE } = attributesOf(line);
      if (!URI) {
        throw new UnreadableManifest();
      }
      header = {
        url: join(url, URI),
        range: BYTERANGE ? readRange(BYTERANGE, 0) : null,
        key: key && { url: key.url, iv: readVector(key.iv, sequence) },
      };
    } else if (tag == "#EXT-X-MEDIA-SEQUENCE") {
      sequence = Number(value) || 0;
    } else if (tag == "#EXT-X-DISCONTINUITY-SEQUENCE") {
      clock = Number(value) || 0;
    } else if (tag == "#EXT-X-DISCONTINUITY") {
      clock++;
    } else if (tag == "#EXT-X-TARGETDURATION") {
      target = Number(value) || 0;
    } else if (tag == "#EXT-X-BYTERANGE") {
      range = value;
    } else if (tag == "#EXT-X-GAP") {
      isMissing = true;
    } else if (tag == "#EXTINF") {
      duration = parseFloat(value) || 0;
    } else if (tag == "#EXT-X-ENDLIST") {
      isLive = false;
    } else if (!tag) {
      const address = join(url, line);
      const bytes = range ? readRange(range, ends.get(address)) : null;
      if (bytes) {
        ends.set(address, bytes[1] + 1);
      }
      if (!isMissing) {
        pieces.push({
          url: address,
          range: bytes,
          start,
          duration,
          header,
          key: key && { url: key.url, iv: readVector(key.iv, sequence) },
          clock: `${clock}`,
          sequence,
        });
      }
      if (pieces.length > MAX_PARTS) {
        throw new UnreadableManifest("too-large");
      }
      start += duration;
      sequence++;
      duration = 0;
      range = "";
      isMissing = false;
    }
  }
  return { pieces, isLive, target };
}

/**
 * The pieces of a track in a DASH manifest: {pieces, offset}, or {file, offset}
 * if the track is a single file. `offset` are the seconds that have to be added
 * to the times in it.
 */
export function dashPieces(text, url, id, parseXML) {
  const { header, pieces, offset } = readDashPieces(text, url, id, parseXML);
  if (!pieces) {
    return { file: header.url, offset };
  }
  if (pieces.length > MAX_PARTS) {
    throw new UnreadableManifest("too-large");
  }
  return {
    offset,
    pieces: pieces.map(piece => ({ ...piece, header, key: null, clock: "" })),
  };
}
