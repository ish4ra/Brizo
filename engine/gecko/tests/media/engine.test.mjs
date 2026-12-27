/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// The engine that puts videos together (additions/content/media). Every picture and every piece of sound in the
// new file is compared with the original one, byte by byte.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  Missing, Protected, TsReader, Unsupported, inPieces, nameOf, onlyPictures, packTs, picturesOf, readMp4, remux, sample, soundsOf,
  unitsInMp4,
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

test("WebM with VP9 and Opus", async () => {
  for (const size of [500, 1e6]) {
    const tracks = await remux(BOTH, inPieces(sample("film.webm"), size).map(data => [0, data]));
    const [video, audio] = ["video", "audio"].map(kind => tracks.find(track => track.kind == kind));
    assert.deepEqual([video.format, video.frames.length], ["vp09", 20]);
    assert.equal(audio.format, "Opus");
    assert.ok(audio.frames.length >= 100, `${audio.frames.length} pieces of sound`);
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
