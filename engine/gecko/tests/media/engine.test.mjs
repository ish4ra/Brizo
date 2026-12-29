/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// The engine that puts videos together (additions/content/media). Every picture and every piece of sound in the
// new file is compared with the original one, byte by byte.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  Damaged, Missing, Mp4Reader, Protected, TsReader, Unsupported, ascii, box, inPieces, nameOf, onlyPictures, packTs, picturesOf, readMp4,
  remux, sample, soundsOf, u32, unitsInMp4, zeros,
} from "./helpers.mjs";

const PICTURES = picturesOf(sample("pictures.h264"));
const SOUNDS = soundsOf(sample("sound.aac"));
const BOTH = [["video", "audio"]];
const piece = i => sample(`piece${i}.ts`);
const asPiece = (i, more) => ({ isPiece: true, clock: "0", start: i, ...more });

function checkPictures(tracks, wanted = PICTURES) {
  const { frames, format } = tracks.find(({ kind }) => kind == "video");
  assert.equal(format, "avc1");
  assert.deepEqual(frames.map(({ data }) => onlyPictures(unitsInMp4(data))), wanted.map(onlyPictures));
  const times = frames.map(({ time }) => time).sort((a, b) => a - b);
  times.forEach((time, i) => assert.ok(Math.abs(time - times[0] - i / 10) < 0.002, `picture ${i} is at ${time - times[0]} s`));
  assert.deepEqual(frames.flatMap(({ isKey }, i) => (isKey ? [i] : [])), wanted.flatMap((units, i) => (units.some(unit => (unit[0] & 31) == 5) ? [i] : [])));
  return times[0];
}

function checkSounds(tracks, wanted = SOUNDS) {
  const { frames, format } = tracks.find(({ kind }) => kind == "audio");
  assert.equal(format, "mp4a");
  assert.deepEqual(frames.map(({ data }) => nameOf(data)), wanted.map(nameOf));
  return frames[0].time;
}

test("the samples are what the tests expect", () => {
  assert.equal(PICTURES.length, 30);
  assert.equal(SOUNDS.length, 66);
  const tracks = readMp4(Buffer.from(sample("film.mp4")));
  checkPictures(tracks);
  checkSounds(tracks);
});

for (const [name, size] of [["film.mp4", 1000], ["film.mp4", 1e6], ["fragments.mp4", 777], ["fragments.mp4", 1e6]]) {
  test(`${name}, loaded in parts of ${size} bytes`, async () => {
    const tracks = await remux(BOTH, inPieces(sample(name), size).map(data => [0, data]));
    assert.equal(tracks.length, 2);
    checkPictures(tracks);
    checkSounds(tracks);
  });
}

test("only the sound of a film", async () => {
  const tracks = await remux([["audio"]], [[0, sample("film.mp4")]]);
  assert.deepEqual(tracks.map(({ kind }) => kind), ["audio"]);
  checkSounds(tracks);
});

test("pictures and sound from two files", async () => {
  const tracks = await remux([["video"], ["audio"]], [[0, sample("film.mp4")], [1, sample("film.mp4")]]);
  assert.equal(tracks.length, 2);
  const difference = checkPictures(tracks) - checkSounds(tracks);
  assert.ok(Math.abs(difference) < 0.1, `${difference} s between pictures and sound`);
});

test("HLS with a transport stream", async () => {
  const tracks = await remux(BOTH, [0, 1, 2].map(i => [0, piece(i), asPiece(i)]));
  checkPictures(tracks);
  checkSounds(tracks);
});

test("HLS with sound alone (AAC without a container)", async () => {
  checkSounds(await remux([["audio"]], [[0, sample("sound.aac"), asPiece(0)]]));
});

test("another clock after an advertisement", async () => {
  // The same three seconds again: "#EXT-X-DISCONTINUITY"
  const steps = [0, 1, 2, 3, 4, 5].map(i => [0, piece(i % 3), asPiece(i, { clock: `${Math.floor(i / 3)}` })]);
  const tracks = await remux(BOTH, steps);
  checkPictures(tracks, [...PICTURES, ...PICTURES]);
  // The sound is longer than the pictures, so where the second part begins, some of it has no place.
  const { frames } = tracks.find(({ kind }) => kind == "audio");
  assert.ok(frames.length > 2 * SOUNDS.length - 3 && frames.length <= 2 * SOUNDS.length, `${frames.length} pieces of sound`);
  const second = frames.findLastIndex(({ data }) => data.equals(SOUNDS[20]));
  assert.ok(Math.abs(frames[second].time - frames[20].time - 3) < 0.05, `${frames[second].time - frames[20].time} s later`);
});

// --- Players that change the quality -------------------------------------------------------------------------

const [LOW, HIGH] = ["web-low.mp4", "web-pictures.mp4"].map(name => Buffer.from(sample(name)));
const namesOf = ({ frames }) => frames.map(({ data }) => nameOf(data));
const HIGH_PICTURES = namesOf(readMp4(Buffer.from(sample("web.mp4"))).find(({ kind }) => kind == "video"));
const LOW_PICTURES = namesOf((await remux([["video"]], [[0, sample("web-low.mp4")]]))[0]);
/** Some pieces of a file with their header, as a player loads them. */
function piecesOf(data, from, to) {
  const starts = [];
  for (let at = data.indexOf("moof"); at >= 0; at = data.indexOf("moof", at + 4)) {
    starts.push(at - 4);
  }
  const header = data.subarray(0, data.indexOf("sidx") - 4);
  return new Uint8Array(Buffer.concat([header, data.subarray(starts[from], starts[to])]));
}
const again = { isRestart: true };

async function inQuality(height, steps) {
  let rest;
  const look = engine => (rest = engine.rest(4).map(({ from, to, why }) => [from, to, why]));
  const [track] = await remux([["video"]], steps, "video", { height, look });
  track.frames.forEach(({ time }, i) => assert.ok(Math.abs(time - i / 12) < 0.002, `picture ${i} is at ${time} s`));
  return { ...track, rest, pictures: namesOf(track) };
}

test("a player begins with a low quality, and loads everything again in the wanted one", async () => {
  assert.deepEqual([LOW_PICTURES.length, HIGH_PICTURES.length], [48, 48]);
  for (const [height, pictures, size] of [[180, HIGH_PICTURES, [320, 180]], [1080, HIGH_PICTURES, [320, 180]], [90, LOW_PICTURES, [160, 90]]]) {
    const film = await inQuality(height, [[0, piecesOf(LOW, 0)], [0, piecesOf(HIGH, 0), again]]);
    assert.deepEqual([film.size, film.entries, film.rest], [size, 1, []], `${height} points`);
    assert.deepEqual(film.pictures, pictures);
  }
});

test("a player changes to the wanted quality in the middle", async () => {
  // The low pieces last until 2.25 seconds, and the high ones begin at 2.
  const film = await inQuality(180, [[0, piecesOf(LOW, 0, 3)], [1, piecesOf(HIGH, 2)]]);
  assert.deepEqual(film.pictures, [...LOW_PICTURES.slice(0, 24), ...HIGH_PICTURES.slice(24)]);
  assert.deepEqual([film.size, film.entries, film.rest], [[320, 180], 2, [[0, 2, "quality"]]]);
  // It loads the beginning once more.
  const better = await inQuality(180, [[0, piecesOf(LOW, 0, 3)], [1, piecesOf(HIGH, 2)], [1, piecesOf(HIGH, 0, 2), again]]);
  assert.deepEqual([better.pictures, better.entries, better.rest], [HIGH_PICTURES, 1, []]);
});

test("the last piece has only arrived in part", async () => {
  const data = piecesOf(HIGH, 0);
  const film = await inQuality(180, [[0, data.slice(0, data.length - 3000)]]);
  assert.deepEqual([film.pictures, film.rest], [HIGH_PICTURES.slice(0, 36), [[3, 4, "edge"]]]);
  const whole = await inQuality(180, [[0, data.slice(0, data.length - 3000)], [0, piecesOf(HIGH, 3), again]]);
  assert.deepEqual([whole.pictures, whole.rest], [HIGH_PICTURES, []]);
});

async function checkWebm(data, size) {
  const tracks = await remux(BOTH, inPieces(data, size).map(piece => [0, piece]));
  const [video, audio] = ["video", "audio"].map(kind => tracks.find(track => track.kind == kind));
  assert.deepEqual([video.format, video.frames.length], ["vp09", 20]);
  assert.equal(audio.format, "Opus");
  assert.ok(audio.frames.length >= 100, `${audio.frames.length} pieces of sound`);
}

test("WebM with VP9 and Opus", async () => {
  for (const size of [500, 1e6]) {
    await checkWebm(sample("film.webm"), size);
  }
});

// --- Transport streams that don't keep to the usual form -------------------------------------------------------

const FILM = readMp4(Buffer.from(sample("film.mp4"))).find(({ kind }) => kind == "video").frames;
const START = Buffer.from([0, 0, 0, 1]);
const SEPARATOR = Buffer.from([9, 0xf0]); // stands in front of every picture
const bytesOf = units => Buffer.concat([SEPARATOR, ...units].flatMap(unit => [START, unit]));
/** One part for each picture, with the times that they have in the film. */
const parts = PICTURES.map((units, i) => ({ number: 256, data: bytesOf(units), shown: 10 + FILM[i].time, decoded: 9.7 + i / 10 }));

async function checkTs(list) {
  const tracks = await remux([["video"]], [[0, packTs(list), asPiece(0)]]);
  checkPictures(tracks);
}

test("a transport stream with a part for each picture", () => checkTs(parts));

test("the end of a picture is in the next part", async () => {
  // X does this. The next picture begins in the middle of the part.
  const cut = parts.map(({ data }) => (data.length > 90 ? data.length - 40 : data.length));
  await checkTs(parts.map((part, i) => ({
    ...part,
    data: Buffer.concat([i ? parts[i - 1].data.subarray(cut[i - 1]) : Buffer.alloc(0), part.data.subarray(0, i < parts.length - 1 ? cut[i] : undefined)]),
  })));
});

test("a picture goes on in parts without a time", () =>
  checkTs(parts.flatMap(({ data, ...times }) => [
    { ...times, data: data.subarray(0, 50) },
    { number: 256, data: data.subarray(50) },
  ].filter(part => part.data.length))));

test("parts that say a wrong length", () => checkTs(parts.map(part => ({ ...part, length: 60 }))));

test("a part with several pictures", async () => {
  // One picture after the other, without pictures between them that come later
  const order = PICTURES.map((_, i) => i).filter(i => FILM[i].isKey);
  const pictures = order.map(i => PICTURES[i]);
  const data = Buffer.concat(pictures.map(bytesOf));
  const twice = packTs([{ number: 256, data, shown: 10 }, { number: 256, data, shown: 10.3 }]);
  const tracks = await remux([["video"]], [[0, twice, asPiece(0)]]);
  checkPictures(tracks, [...pictures, ...pictures]);
});

test("what is in the first piece of a stream", () => {
  assert.deepEqual(TsReader.kindsOf(piece(0)), ["video", "audio"]);
  assert.deepEqual(TsReader.kindsOf(piece(0).subarray(0, 100)), null);
  assert.deepEqual(TsReader.kindsOf(sample("film.mp4")), null);
});

test("a clock that starts again after 26.5 hours", async () => {
  const wrap = 2 ** 33 / 90000;
  await checkTs(parts.map(({ shown, decoded, ...part }) => ({ ...part, shown: wrap - 11.5 + shown, decoded: wrap - 11.5 + decoded })));
});

// --- What can't be saved ---------------------------------------------------------------------------------------

const rename = (data, from, to) => {
  const text = Buffer.from(data).toString("latin1");
  assert.ok(text.includes(from));
  return new Uint8Array(Buffer.from(text.replaceAll(from, to), "latin1"));
};

test("protected pictures and sound", async () => {
  for (const name of ["film.mp4", "fragments.mp4"]) {
    for (const [from, to] of [["avc1", "encv"], ["mp4a", "enca"]]) {
      await assert.rejects(remux(BOTH, [[0, rename(sample(name), from, to)]]), error => error instanceof Protected || error.name == "Protected");
    }
  }
});

test("a protected transport stream", async () => {
  const data = piece(0);
  for (let at = 0; at < data.length; at += 188) {
    if ((((data[at + 1] & 31) << 8) | data[at + 2]) == 256) {
      data[at + 3] |= 0x80; // "scrambled with the even key"
    }
  }
  await assert.rejects(remux(BOTH, [[0, data, asPiece(0)]]), Protected);
});

test("a file that only has sound when somebody wants the video", async () => {
  await assert.rejects(remux([["video", "audio"]], [[0, sample("sound.aac")]], "video"), Missing);
});

test("something that isn't a video", async () => {
  await assert.rejects(remux(BOTH, [[0, Buffer.from("<!DOCTYPE html><title>Please sign in</title>")]]), Unsupported);
});

// --- Files that say something wrong about themselves -----------------------------------------------------------

const join = (...parts) => new Uint8Array(Buffer.concat(parts.map(part => Buffer.from(part))));

/** Other numbers in every box of a type. The first one is its version. */
function change(data, type, ...numbers) {
  const copy = Buffer.from(data);
  let at = -1;
  while ((at = copy.indexOf(type, at + 1)) >= 0) {
    numbers.forEach((number, i) => number !== null && copy.writeUInt32BE(number, at + 4 + i * 4));
  }
  return new Uint8Array(copy);
}

test("many pictures without any content", async () => {
  const film = sample("fragments.mp4");
  const header = film.subarray(0, Buffer.from(film).indexOf("moof") - 4);
  const track = box("traf", box("tfhd", u32(0x20010), u32(1), u32(0)), box("trun", u32(0), u32(4_000_000)));
  await assert.rejects(remux(BOTH, [[0, join(header, box("moof", box("mfhd", zeros(8)), track), box("mdat", zeros(100)))]]), Damaged);
  await assert.rejects(remux(BOTH, [[0, change(sample("film.mp4"), "stsz", 0, 1, 3_000_000)]]), /too many samples/);
});

test("a list that says it is much longer", async () => {
  const start = performance.now();
  checkPictures(await remux(BOTH, [[0, change(sample("film.mp4"), "stss", 0, 0xffffffff)]]));
  assert.ok(performance.now() - start < 2000, `it took ${performance.now() - start} ms`);
});

test("parts that would never fit into the memory", async () => {
  const film = sample("film.mp4");
  await assert.rejects(remux(BOTH, [[0, join(film.subarray(0, 32), u32(3e9), ascii("moov"), zeros(100))]]), Damaged);
  const webm = sample("film.webm");
  const end = Buffer.from(webm).indexOf(Buffer.from("1f43b675", "hex")); // where the pictures begin
  const size = number => [1, 0, 0, ...u32(number), 0]; // times 256
  const cut = (id, number) => join(webm, [id, ...size(number)], zeros(100));
  await assert.rejects(remux(BOTH, [[0, cut(0xa3, 4e6)]]), Damaged);
  // Nobody needs these two: empty space, and one that ends far behind the end of the file.
  await checkWebm(join(webm.subarray(0, end), [0xec, ...size(20)], zeros(20 * 256), webm.subarray(end)), 500);
  await checkWebm(cut(0xec, 4e6), 1e6);
});

test("a film in one chunk doesn't have to be there as a whole", () => {
  const [count, size] = [5, 3 * 1024 ** 2];
  const table = (type, ...numbers) => box(type, u32(0), ...numbers.map(u32));
  const stbl = box("stbl", box("stsd", u32(0), u32(1), box("avc1", zeros(78))), table("stts", 1, count, 1), table("stsz", size, count),
    table("stsc", 1, 1, count, 1), table("stco", 1, 0));
  const mdia = box("mdia", box("mdhd", zeros(12), u32(10), u32(count), zeros(4)), box("hdlr", zeros(8), ascii("vide"), zeros(12)),
    box("minf", stbl));
  const reader = new Mp4Reader(["video"], () => {});
  reader.open(box("moov", box("mvhd", zeros(12), u32(10), u32(count), zeros(80)), box("trak", box("tkhd", zeros(12), u32(1), zeros(68)), mdia)));
  const content = new Uint8Array(count * size).map((_, i) => Math.floor(i / size));
  const runs = inPieces(content, 1024 ** 2).map(piece => reader.read(piece));
  assert.ok(runs.findIndex(({ length }) => length) < 7, "the first picture comes long before the end");
  const all = runs.flat();
  assert.deepEqual(all.flatMap(({ times }) => [...times]), [0, 1, 2, 3, 4]);
  assert.equal(nameOf(join(...all.flatMap(({ data }) => data))), nameOf(content));
});
