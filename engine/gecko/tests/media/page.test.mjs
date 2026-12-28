/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// How the Media Grabber turns what a page has loaded into a short list for people (additions/media). The addresses,
// titles and sizes are like those of real websites. The names of the videos are changed.
import assert from "node:assert/strict";
import { test } from "node:test";
import { sample } from "./helpers.mjs";

const MEDIA = "../../additions/media";
const { readFileInfo } = await import(`${MEDIA}/FileInfo.sys.mjs`);
const { divide, isCounted, itemsOf, qualityOf } = await import(`${MEDIA}/Items.sys.mjs`);
const { findManifests } = await import(`${MEDIA}/PageData.sys.mjs`);
const { PageStreams } = await import(`${MEDIA}/Streams.sys.mjs`);
const { titleFrom, titleOfPage } = await import(`${MEDIA}/Titles.sys.mjs`);

// --- Titles ----------------------------------------------------------------------------------------------------

test("titles from the names of files", () => {
  const names = {
    "My_holiday_2024.mp4": "My holiday 2024",
    "Harbour_at_night_4K.webm.1080p.vp9.webm": "Harbour at night 4K",
    "Content/harbour_at_night_720p_surround.mp4": "harbour at night 720p surround",
    "Dr. Seagull trailer.mp4": "Dr. Seagull trailer",
    "show_episode_1_720p_x264.mp4": "show episode 1",
    "The tide is high.mp4": "The tide is high",
    "Interview Part 2.mp3": "Interview Part 2",
    // Only machines understand these.
    "AQMk3Jx8hY_2fLQ9.mp4": "", "10000000_123456789012345_n.mp4": "", "2f4a9b21-77aa-4a90-b1b2-9f2f1f2aa0f1.mp4": "",
    "c51aa9.mp4": "", "muted_mp4_big_size_1567763337_muted_big.mp4": "", "index.m3u8": "", "720p.mp4": "", "video1.mp4": "", "sound.mp3": "", "a.mp4": "", "": "",
  };
  for (const [name, title] of Object.entries(names)) {
    assert.equal(titleFrom(name), title, name);
  }
});

const LONG = "When you try to help your friend with the sails and the #STORM begins. Let the “Great Wobble” commence!! 🌊👋";
const REEL = {
  address: "https://www.facebook.com/some.sailor/videos/when-you-try-to-help/1195289147628387/",
  title: `9.9K views · 339 reactions | ${LONG} | Some Sailor`,
  text: LONG,
};
const PAGES = [
  // [address, title, headings, what the page tells other websites, the title for people]
  ["https://www.youtube.com/watch?v=jNQXAC9IVRw", "(3) A day at the harbour - YouTube", ["", "A day at the harbour"], { address: "https://www.youtube.com/undefined" }, "A day at the harbour"],
  ["https://www.youtube.com/shorts/BGQWPY4IigY", "THE LARGEST WAVE *caught on camera* - YouTube", ["", "Waves (feat. Some Band)"], null, "THE LARGEST WAVE *caught on camera*"],
  ["https://www.facebook.com/reel/1195289147628387", "Facebook", [], REEL, LONG],
  ["https://www.facebook.com/reel/99", "Facebook", [], REEL, ""], // The next one: the page still describes the first.
  ["https://www.facebook.com/plugins/video.php?href=x", "Facebook", [], { address: "" }, ""],
  ["https://www.instagram.com/p/aye83DjauH/", "Instagram", [], { address: "https://www.instagram.com/some.sailor/reel/aye83DjauH/", title: 'Some Sailor on Instagram: "A calm day"', text: "12K likes" }, 'Some Sailor on Instagram: "A calm day"'],
  ["https://www.tiktok.com/@some.sailor/video/6742501081818877190", "TikTok - Make Your Day", [], null, ""],
  ["https://www.tiktok.com/@some.sailor/video/6742501081818877190", "Sailor TikTok: Watch this knot 😱 | TikTok", [], null, "Sailor TikTok: Watch this knot 😱"],
  ["https://player.vimeo.com/video/22439234", "The Harbour on Vimeo", [], null, "The Harbour"],
  ["https://www.dailymotion.com/video/x5kesuj", "Review – Boats, Knots, etc. - video Dailymotion", ["Review – Boats, Knots, etc."], null, "Review – Boats, Knots, etc."],
  ["https://geo.dailymotion.com/player/x.html?video=x5kesuj", "Dailymotion Video Player", [], null, ""],
  ["https://soundcloud.com/some-band/the-tide", "Stream The Tide by Some Band | Listen online for free on SoundCloud", ["The Tide"], null, "The Tide"],
  ["https://soundcloud.com/some-band/the-tide", "Another Song by Some Band", ["The Tide"], { address: "https://soundcloud.com/some-band/the-tide", title: "The Tide" }, "Another Song by Some Band"],
  ["https://www.cnn.com/a-story", "CNN - The title of a longer story", [], null, "The title of a longer story"],
  ["https://example.com/v", "Video", ["Video"], null, ""],
  ["https://example.com/watch?v=2", "Example", [], { address: "https://example.com/watch", title: "The first video" }, ""],
  ["https://example.com/watch?v=2", "Example", [], { address: "https://example.com/watch?v=2", title: "The second video" }, "The second video"],
  ["file:///home/me/clip.html", "Holiday", [], null, "Holiday"],
];

test("titles of pages", () => {
  for (const [address, title, headings, about, wanted] of PAGES) {
    const page = { address, host: new URL(address).host, title, headings, about: about && { title: "", text: "", ...about } };
    assert.equal(titleOfPage(page), wanted, address);
  }
});

test("a long title ends with a whole word", () => {
  const title = "word ".repeat(60).trim();
  const short = titleOfPage({ address: "https://example.com/", host: "example.com", title });
  assert.ok(short.length <= 120 && short.endsWith("word"), short);
  const name = `The creators talk about it ${"again and ".repeat(8)}again.`;
  const cut = titleOfPage({ address: "https://example.com/", host: "example.com", title: `${name} – @the_name_of_somebody on Example` });
  assert.equal(cut, name);
});

// --- Files -----------------------------------------------------------------------------------------------------

test("what the beginning of a file says", () => {
  assert.deepEqual(readFileInfo(sample("film.mp4").subarray(0, 4000)), { kinds: ["video", "audio"], width: 96, height: 64, duration: 3.065 });
  assert.deepEqual(readFileInfo(sample("fragments.mp4")).kinds, ["video", "audio"]);
  const webm = readFileInfo(sample("film.webm"));
  assert.deepEqual([webm.kinds, webm.width, webm.height], [["video", "audio"], 96, 64]);
  assert.equal(readFileInfo(sample("film.mp4").subarray(0, 300)), null); // cut off too early
  assert.equal(readFileInfo(sample("sound.aac")), null);
});

test("the qualities that people know", () => {
  const sizes = { "1920x1080": 1080, "1080x1920": 1080, "1920x800": 1080, "854x480": 480, "576x1024": 576, "720x720": 720, "1280x718": 720, "0x0": null };
  for (const [size, quality] of Object.entries(sizes)) {
    const [width, height] = size.split("x").map(Number);
    assert.equal(qualityOf({ width, height }), quality, size);
  }
});

test("manifests in the data of a page", () => {
  const manifest = '<?xml version="1.0"?>\n<MPD type="static"><Period id="0"/></MPD>';
  const inJson = JSON.stringify({ video: { dash_manifest: manifest, title: 'A "quote"' } });
  assert.deepEqual(findManifests(inJson), [manifest]);
  assert.deepEqual(findManifests(inJson.replaceAll("<", "\\u003C")), [manifest]);
  assert.deepEqual(findManifests('{"text": "about <MPD in general"}'), []);
});

// --- The list --------------------------------------------------------------------------------------------------

/** Enough XML for the manifests here. The browser has a real parser. */
class Element {
  children = [];
  constructor(localName, attributes, textContent) {
    Object.assign(this, { localName, attributes, textContent });
  }
  getAttribute(wanted) {
    return this.attributes.find(({ name }) => name == wanted)?.value ?? null;
  }
}
function parseXML(text) {
  const root = new Element("");
  const open = [root];
  for (const [, end, name, attributes, isEmpty, content] of text.matchAll(/<(\/?)([\w:]+)((?:\s+[\w:]+="[^"]*")*)\s*(\/?)>([^<]*)/g)) {
    if (end) {
      open.pop();
      continue;
    }
    const list = Array.from(attributes.matchAll(/([\w:]+)="([^"]*)"/g), ([, key, value]) => ({ name: key, value }));
    const element = new Element(name, list, content.replaceAll("&amp;", "&"));
    open.at(-1).children.push(element);
    if (!isEmpty) {
      open.push(element);
    }
  }
  return root.children[0];
}

const info = (kinds, duration, width = null, height = null) => ({ kinds, duration, width, height });

class Page extends PageStreams {
  constructor() {
    super(parseXML);
  }
  file(url, about, size, more) {
    return this.add({ url, contentType: "video/mp4", status: 200, size, info: about, ...more });
  }
  /** The beginning of a file, as players load it: the address says which bytes. */
  piece(url, about, size) {
    return this.file(`${url}&bytestart=0&byteend=999`, about, 1000, { status: 206, contentRange: `bytes 0-999/${size}` });
  }
  playlist(url, text, more) {
    return this.add({ url, contentType: "application/vnd.apple.mpegurl", status: 200, size: 0, text: `#EXTM3U\n${text}\n#EXT-X-ENDLIST`, ...more });
  }
  items(...elements) {
    const usual = { isInPieces: true, isVideo: true, hasSound: true, isPlaying: false, area: 100, heights: [], src: "blob:x" };
    return itemsOf({ streams: this.streams, elements: elements.map((element, i) => ({ ...usual, key: `1-${i}`, ...element })) });
  }
}

/** "720 480 sound": what can be saved. */
const choicesOf = ({ choices }) => choices.map(({ isSound, height }) => (isSound ? "sound" : (height ?? "video"))).join(" ");

/** What Facebook and Instagram write into the addresses of their files. Complete files only have the second number. */
const efg = (video, asset) =>
  `efg=${encodeURIComponent(btoa(JSON.stringify({ vencode_tag: "x", ...(video && { video_id: video, client_name: "unknown" }), xpv_asset_id: asset })))}`;

test("pictures and sound in separate files", () => {
  const page = new Page();
  page.piece("https://a.example/v.mp4?x=1", info(["video"], 30, 1280, 720), 4e6);
  page.piece("https://b.example/s.mp4?x=1", info(["audio"], 30.02), 5e5);
  const [item, ...others] = page.items({ duration: 30.02, width: 1280, height: 720 });
  assert.equal(others.length, 0);
  assert.equal(choicesOf(item), "720 sound");
  assert.equal(item.choices[0].size, 4.5e6);
  assert.deepEqual(item.choices[0].sources.map(({ kinds }) => kinds), [["video"], ["audio"]]);
  assert.ok(item.element);
});

test("Facebook: a complete file, and the same video in separate files", () => {
  const page = new Page();
  page.file(`https://a.fbcdn.net/1.mp4?${efg(0, 1058356515425744)}`, info(["video", "audio"], 44.478, 400, 400), 1826654);
  page.piece(`https://b.fbcdn.net/2.mp4?${efg(10155529876156509, 1058356515425744)}`, info(["video"], 44.144, 720, 720), 4465475);
  page.piece(`https://c.fbcdn.net/3.mp4?${efg(10155529876156509, 1058356515425744)}`, info(["audio"], 44.478), 273747);
  const items = page.items({ src: page.streams[0].url, isInPieces: false, isPlaying: true, duration: 44.478, width: 400, height: 400 });
  assert.deepEqual(items.map(choicesOf), ["720 400 sound"]);
});

const representation = (url, width, height, bandwidth) =>
  `<Representation id="${height}" codecs="avc1.640028" width="${width}" height="${height}" bandwidth="${bandwidth}">` +
  `<BaseURL>${url.replaceAll("&", "&amp;")}</BaseURL><SegmentBase indexRange="800-900"><Initialization range="0-799"/></SegmentBase></Representation>`;
const mpd = (duration, ...representations) =>
  `<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT${duration}S"><Period><AdaptationSet mimeType="video/mp4">` +
  `${representations.join("")}</AdaptationSet></Period></MPD>`;

test("Facebook: a reel, and the next ones of the list", () => {
  const page = new Page();
  const own = efg(1195289147628387, 628889482018756);
  const large = `https://a.fbcdn.net/480.mp4?oh=1&${own}`;
  page.addEmbedded(mpd(9.566667, representation(large, 480, 848, 5e5), representation(`https://a.fbcdn.net/360.mp4?oh=1&${own}`, 360, 636, 83213)),
    "https://www.facebook.com/reel/1195289147628387");
  page.piece(large, undefined, 598940);
  page.piece(`https://b.fbcdn.net/360.mp4?oh=2&${own}`, info(["video"], 9.567, 360, 636), 99509);
  for (let i = 1; i <= 6; i++) {
    page.piece(`https://a.fbcdn.net/v${i}.mp4?${efg(777000 + i, 888000 + i)}`, info(["video"], 9.4 + i / 10, 360, 640), 1e6 + i);
    page.piece(`https://a.fbcdn.net/s${i}.mp4?${efg(777000 + i, 888000 + i)}`, info(["audio"], 9.4 + i / 10), 1e5 + i);
  }
  const items = page.items({ isPlaying: true, hasSound: false, duration: 9.566667, width: 480, height: 848 });
  const { main, more } = divide(items);
  assert.deepEqual(main.map(choicesOf), ["480 360"]);
  assert.equal(more.length, 6);
  assert.ok(more.every(({ isAside }) => isAside));
});

test("a video that people hear is not saved without its sound", () => {
  const page = new Page();
  const own = efg(777001, 888001);
  const url = `https://a.fbcdn.net/720.mp4?${own}`;
  page.addEmbedded(mpd(15, representation(url, 720, 1280, 8e5)), "https://www.instagram.com/reel/abc/");
  page.piece(url, undefined, 15e5);
  const element = { isPlaying: true, duration: 15, width: 720, height: 1280 };
  assert.deepEqual(page.items({ ...element, hasSound: false }).map(choicesOf), ["720"]);
  // The page plays more than its manifest says. Then only its player has everything.
  const [player] = page.items(element).filter(item => item.element);
  assert.equal(choicesOf(player), "video sound");
  assert.deepEqual(player.choices.map(({ sources }) => sources), [[], []]);
  // A complete file of the same video has the sound as well.
  page.file(`https://b.fbcdn.net/480.mp4?${efg(0, 888001)}`, info(["video", "audio"], 15, 480, 854), 9e5);
  const [item] = page.items(element);
  assert.equal(choicesOf(item), "720 480 sound");
  const [best, complete] = item.choices;
  assert.deepEqual(best.sources.map(({ stream, kinds }) => [stream.kind, ...kinds]), [["dash", "video"], ["video", "audio"]]);
  assert.deepEqual(complete.sources.map(({ kinds }) => kinds), [["video", "audio"]]);
});

test("a few videos more stay on the first page of the list", () => {
  const page = new Page();
  for (const name of ["one", "two", "three"]) {
    page.file(`https://a.example/${name}.mp4`, info(["video", "audio"], 60, 1280, 720), 1e7 + name.length);
  }
  const element = { isInPieces: false, src: "https://a.example/one.mp4", duration: 60, width: 1280, height: 720 };
  assert.equal(divide(page.items(element)).main.length, 3);
  page.file("https://a.example/four.mp4", info(["video", "audio"], 60, 1280, 720), 2e7);
  assert.equal(divide(page.items(element)).main.length, 1);
  assert.equal(divide(page.items()).main.length, 4); // Nobody knows what the page shows.
  // Something else is playing, and nobody knows what it is: perhaps one of these.
  const { main } = divide(page.items(element, { duration: 200, width: 640, height: 360 }));
  assert.equal(main.length, 5);
});

test("several videos of the same duration", () => {
  const page = new Page();
  for (let i = 1; i <= 4; i++) {
    page.piece(`https://a.fbcdn.net/v${i}.mp4?${efg(777000 + i, 888000 + i)}`, info(["video"], 15, 360, 600 + i * 10), 1e6 + i);
    page.piece(`https://a.fbcdn.net/s${i}.mp4?${efg(777000 + i, 888000 + i)}`, info(["audio"], 15.05), 1e5 + i);
  }
  const items = page.items({ key: "1-1", duration: 15.05, width: 360, height: 620 }, { key: "1-2", duration: 15.05, width: 360, height: 610 });
  const seen = items.filter(({ element }) => element).map(({ element, streams }) => [element.key, streams[0].info.height]);
  assert.deepEqual(seen.sort(), [["1-1", 620], ["1-2", 610]]);
});

test("the first piece of the playing video doesn't say how long it is", () => {
  const page = new Page();
  page.piece(`https://a.fbcdn.net/v1.mp4?${efg(777001, 888001)}`, info(["video"], 24, 640, 360), 1e6);
  page.piece(`https://a.fbcdn.net/s1.mp4?${efg(777001, 888001)}`, info(["audio"], 24), 1e5);
  page.piece(`https://a.fbcdn.net/v2.mp4?${efg(777002, 888002)}`, info(["video"], null, 1280, 720), 2e6);
  page.piece(`https://a.fbcdn.net/s2.mp4?${efg(777002, 888002)}`, info(["audio"], null), 1e5);
  const playing = page.items({ isPlaying: true, duration: 24, width: 1280, height: 720 }).filter(({ element }) => element);
  assert.deepEqual(playing.map(choicesOf), ["720 sound"]);
  assert.equal(playing[0].duration, 24);
  // Later, the browser has asked for more of the file.
  const stream = page.piece(`https://a.fbcdn.net/v2.mp4?${efg(777002, 888002)}`, info(["video"], 24, 1280, 720), 2e6);
  assert.equal(stream.info.duration, 24);
});

test("TikTok: the player cuts a complete file into pieces", () => {
  const page = new Page();
  page.file("https://v16-webapp-prime.us.tiktok.com/video/tos/abc/?a=1", info(["video", "audio"], 27.467, 540, 960), 2748647);
  page.file("https://lf16.tiktokcdn-us.com/playback1.mp4", info(["video"], 2.067, 720, 816), 197971);
  const items = page.items({ isPlaying: true, duration: 27.4673, width: 540, height: 960 });
  assert.deepEqual(items.map(choicesOf), ["540 sound"]);
  // The player goes by the sound, which ends a little later than the pictures.
  const other = new Page();
  other.file("https://v16-webapp-prime.us.tiktok.com/video/tos/def/?a=1", info(["audio", "video"], 101.17, 720, 1280), 6094174);
  assert.deepEqual(other.items({ isPlaying: true, duration: 101.284, width: 720, height: 1280 }).map(choicesOf), ["720 sound"]);
});

test("the same file on two servers", () => {
  const page = new Page();
  for (const host of ["dn801201.us", "dn710604.ca"]) {
    page.file(`https://${host}.archive.org/2/items/x/Content%2Fharbour_at_night_720p.mp4`, undefined, 61878609);
  }
  const items = page.items();
  assert.deepEqual(items.map(({ title }) => title), ["harbour at night"]);
});

test("a file in several qualities, and two episodes", () => {
  const page = new Page();
  for (const [name, width, height] of [["480p.vp9", 854, 480], ["1080p.vp9", 1920, 1080]]) {
    page.file(`https://upload.example/x/Harbour_at_night.webm.${name}.webm`, info(["video", "audio"], 634.571, width, height), height * 1e5);
  }
  for (const number of [1, 2]) {
    page.file(`https://upload.example/show_episode_${number}_720p.mp4`, info(["video", "audio"], 1500, 1280, 720), 1e7 + number);
  }
  assert.deepEqual(page.items().map(item => `${item.title}: ${choicesOf(item)}`).sort(),
    ["Harbour at night: 1080 480 sound", "show episode 1: 720 sound", "show episode 2: 720 sound"]);
});

test("a playlist without qualities", () => {
  const list = "#EXTINF:10,\n1.ts\n#EXTINF:5,\n2.ts";
  const page = new Page();
  page.playlist("https://a.example/a/list.m3u8", list);
  assert.deepEqual(page.items().map(item => `${item.kind}: ${choicesOf(item)}`), ["video: video sound"]);
  // What plays it knows more.
  assert.equal(choicesOf(page.items({ duration: 15, width: 1280, height: 720 })[0]), "720 sound");
  assert.equal(page.items({ isVideo: false, duration: 15, width: 0, height: 0 })[0].kind, "audio");
  // SoundCloud: the header of the pieces says that there are no pictures.
  const sound = new Page();
  sound.playlist("https://a.example/b/list.m3u8", `#EXT-X-MAP:URI="init.mp4"\n${list}`);
  sound.file("https://a.example/b/init.mp4", info(["audio"], null), 600, { contentType: "audio/mp4" });
  assert.deepEqual(sound.items().map(item => `${item.kind}: ${choicesOf(item)}`), ["audio: sound"]);
});

test("servers that send the page to another address", () => {
  const page = new Page();
  page.playlist("https://a.example/film/master.m3u8", "#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1280x720\n720.m3u8");
  // The playlist comes from another server. The files in it are there as well, and one of them comes from a third server.
  const askedFor = "https://a.example/film/720.m3u8";
  page.playlist("https://b.example/7/720.m3u8?key=1", '#EXT-X-MAP:URI="start.mp4"\n#EXTINF:15,\n1.mp4', { askedFor });
  page.file("https://c.example/x", info(["video", "audio"], null, 1280, 720), 2e5, { askedFor: "https://b.example/7/start.mp4" });
  const [film, ...others] = page.items({ duration: 15, width: 1280, height: 720 });
  assert.equal(others.length, 0);
  assert.equal(choicesOf(film), "720 sound");
  assert.equal(film.streams[0].contents.get(askedFor).url, "https://b.example/7/720.m3u8?key=1");
  // The page knows a file only by the address that it asked for.
  const file = new Page();
  file.file("https://b.example/1.mp4?key=1", info(["video", "audio"], 60, 640, 360), 5e6, { askedFor: "https://a.example/play/1" });
  file.file("https://b.example/2.mp4?key=2", info(["video", "audio"], 60, 640, 360), 6e6, { askedFor: "https://a.example/play/2" });
  const items = file.items({ src: "https://a.example/play/2", isInPieces: false, isPlaying: true, duration: 60, width: 640, height: 360 });
  assert.deepEqual(items.map(({ element, streams }) => [!!element, streams[0].url]),
    [[true, "https://b.example/2.mp4?key=2"], [false, "https://b.example/1.mp4?key=1"]]);
});

test("a player that nobody can look into", () => {
  const page = new Page();
  const [item] = page.items({ duration: 200, width: 1920, height: 1080, heights: [2160, 1080, 720], isPlaying: true });
  assert.equal(choicesOf(item), "1080 720 sound"); // More than 1080p would not play everywhere.
  assert.ok(item.choices.every(({ sources }) => !sources.length));
  assert.deepEqual(page.items({ duration: 0.4 }), []); // too short for a video
});

test("the same film in several places of a page", () => {
  const page = new Page();
  for (let i = 0; i < 6; i++) {
    page.piece(`https://a.example/${i}/v8.mp4?x`, i == 3 ? undefined : info(["video"], 29.8, 768, 432), 2633472);
    page.piece(`https://a.example/${i}/a0.mp4?x`, i == 4 ? undefined : info(["audio"], 29.82), 239587);
  }
  const items = page.items({ isPlaying: true, duration: 29.82, width: 768, height: 432 });
  assert.deepEqual(items.map(choicesOf), ["432 sound"]);
  assert.match(items[0].streams[0].url, /example\/5\/v8/);
});

test("tiny files that only look like videos", () => {
  const page = new Page();
  page.file("https://a.example/a/?id=1", null, 1372);
  page.file("https://a.example/b/?id=2", null, 72490);
  assert.deepEqual(page.items().map(({ streams }) => streams[0].size), [72490]);
});

test("an address that asks for a part of a file", () => {
  const page = new Page();
  for (const range of ["0-1813", "1814-70000", "70001-500000"]) {
    page.file(`https://a.example/?id=7&bytes=${range}`, range[0] == "0" ? info(["video"], 60, 1280, 720) : undefined, 1814);
  }
  const [item, ...others] = page.items();
  assert.equal(others.length, 0);
  assert.deepEqual([item.streams[0].url, item.streams[0].size], ["https://a.example/?id=7", null]);
});

test("only the header of a video", () => {
  const page = new Page();
  page.file("https://a.example/header.mp4", info(["video"], null, 1280, 720), 1814);
  assert.equal(page.items().length, 0);
});

test("clicks and beeps", () => {
  const page = new Page();
  page.file("https://a.example/open.mp3", info(["audio"], 0.4), 6000, { contentType: "audio/mpeg" });
  page.file("https://a.example/ping.mp3", undefined, 3000, { contentType: "audio/mpeg" });
  const items = page.items();
  assert.equal(items.length, 1);
  assert.equal(isCounted(items[0]), false);
});

test("protected pages show one line and nothing to save", () => {
  const page = new Page();
  page.playlist("https://a.example/a/list.m3u8", "#EXTINF:10,\n1.ts");
  page.playlist("https://a.example/b/list.m3u8", "#EXTINF:12,\n1.ts");
  page.protect("com.widevine.alpha");
  const items = page.items();
  assert.deepEqual(items.map(({ protectedBy }) => protectedBy), ["Widevine"]);
  assert.equal(items.filter(isCounted).length, 0);
});

// --- Websites that go on without a new page --------------------------------------------------------------------

const track = (page, name, seconds) => page.playlist(`https://a.example/${name}/list.m3u8`, `#EXTINF:${seconds},\n1.ts`);

test("the title stays with the video that was shown", () => {
  const page = new Page();
  page.notePage("https://a.example/1", "The first");
  const first = track(page, "1", 10);
  const next = track(page, "2", 20); // loaded in advance
  first.isShown = true;
  page.notePage("https://a.example/2", "The second");
  assert.deepEqual([first.pageTitle, next.pageTitle], ["The first", ""]);
});

test("a player that only changes the title", () => {
  const page = new Page();
  page.notePage("https://a.example/", "A playlist");
  const first = track(page, "1", 10);
  page.notePage("https://a.example/", "The first song");
  const second = track(page, "2", 20);
  page.notePage("https://a.example/", "(1) The second song");
  assert.deepEqual([first.pageTitle, second.pageTitle], ["The first song", ""]);
  page.notePage("https://a.example/", "The first song"); // only the number of messages is new
  assert.equal(second.pageTitle, "");
});
