/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/. */

// Asks the browser's own modules (engine/gecko/additions/media) the questions of test_browser_side.py, which
// arrive as JSON on the standard input. The answers go to the standard output.
import * as drm from "../../../engine/gecko/additions/media/Drm.sys.mjs";
import * as manifests from "../../../engine/gecko/additions/media/Manifests.sys.mjs";
import * as streams from "../../../engine/gecko/additions/media/Streams.sys.mjs";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const { questions, documents } = JSON.parse(Buffer.concat(chunks));

// Node has no XML parser, so Python sends the elements of all manifests.
class Element {
  constructor([localName, attributes, textContent, children]) {
    Object.assign(this, { localName, textContent });
    this.attributes = Object.entries(attributes).map(([name, value]) => ({ name, value }));
    this.children = children.map(child => new Element(child));
  }
  getAttribute(wanted) {
    return this.attributes.find(({ name }) => name == wanted)?.value ?? null;
  }
}
const parseXML = text => (documents[text] ? new Element(documents[text]) : null);

const toResponse = ({ start, ...values }) => ({ ...values, start: start ? Buffer.from(start, "base64") : null });

const describe = stream => ({
  kind: stream.kind, url: stream.url, name: stream.name, mime_type: stream.mimeType, size: stream.size, duration: stream.duration,
  is_live: stream.isLive, protected: stream.protectedBy, problem: !!stream.problem,
  unchecked: stream.unchecked(...stream.tracks.map(track => track.playlist).filter(url => url)),
  tracks: stream.tracks.map(({ mimeType, ...track }) => ({ ...track, mime_type: mimeType })),
});

const readable = ({ manifest, parts }) => {
  const list = [];
  for (const part of parts) {
    if (list.length >= 3000) break;
    list.push(part);
  }
  const { tracks, playlists, duration, isLive } = manifest;
  return { tracks: tracks.map(({ mimeType, ...track }) => ({ ...track, mime_type: mimeType })), playlists, duration, is_live: isLive, parts: list };
};

const ANSWERS = {
  name_of_system: (...values) => drm.nameOfSystem(...values),
  check_hls_key: (attributes, url) => drm.checkHlsKey(attributes, url) ?? null,
  check_media: data => drm.checkMedia(Buffer.from(data, "base64")) ?? null,
  // The same for a file on the disk, of which only parts are loaded
  check_file: async data => {
    const file = Buffer.from(data, "base64");
    return (await drm.checkFile(async (offset, length) => file.subarray(offset, offset + length), file.length)) ?? null;
  },
  read_hls: (text, url) => readable(manifests.readHls(text, url)),
  read_dash: (text, url) => readable(manifests.readDash(text, url, parseXML)),
  classify: response => streams.classify(toResponse(response)),
  file_name: response => streams.fileName(response),
  total_size: response => streams.totalSize(response),
  address: url => streams.address(url),
  limits: () => {
    const { MAX_SIZE, MAX_PARTS, MAX_ADDRESS } = manifests;
    const { MAX_STREAMS, MAX_CONTENTS } = streams;
    const page = new streams.PageStreams(parseXML);
    for (let number = 0; number < MAX_STREAMS + 9; number++) page.add({ url: `https://a.example/${number}.png` });
    page.add({ url: "https://a.example/a.mp4" });
    const { problem } = page.add({ url: "https://a.example/a.m3u8", text: `#EXTM3U\n${"#".repeat(MAX_SIZE)}` });
    return { MAX_SIZE, MAX_PARTS, MAX_ADDRESS, MAX_STREAMS, MAX_CONTENTS, streams: page.streams.length, problem };
  },
  // What a tab offers after each of these steps
  tab: steps => {
    let page = new streams.PageStreams(parseXML);
    return steps.map(([step, value]) => {
      if (step == "forget") page = new streams.PageStreams(parseXML);
      if (step == "protect") page.protect(value);
      if (step == "add") page.add(toResponse(value));
      return { protected: page.protectedBy, streams: page.streams.map(describe) };
    });
  },
};

const answers = [];
for (const [name, values] of questions) {
  try {
    answers.push({ result: await ANSWERS[name](...values) });
  } catch (error) {
    if (!["Protected", "UnreadableManifest"].includes(error.name)) throw error;
    answers.push({ error: error.name, system: error.system ?? null });
  }
}
process.stdout.write(JSON.stringify(answers));
