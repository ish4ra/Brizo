/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// What a saved film shows if parts of it have been loaded more than once: a player has changed its quality, or a download
// goes on after a pause. Here, a second has 10 units, and every picture is one unit long.

import assert from "node:assert/strict";
import test from "node:test";
import { arrange, partsToLoad, restOf } from "../../additions/content/media/arrange.mjs";

const SECOND = 10;
const [LOW, HIGH] = [0, 1]; // entries: the quality

/** Pictures from the time `start` on. Each letter is one: K needs no other one, and p needs the ones before it. */
const run = (start, pictures, entry = HIGH) => ({
  start,
  entry,
  last: 1,
  times: [...pictures].map((_, i) => i),
  keys: [...pictures].map(letter => (letter == "K" ? 1 : 0)),
});

/** [[number of the run, from, to]], with the numbers of the pictures in it */
const numbers = (runs, best = HIGH) => arrange(runs, best, SECOND).map(part => [runs.indexOf(part.run), part.from, part.to]);

/** [[from, to, why]] */
const rest = (runs, duration, best = HIGH) =>
  restOf(arrange(runs, best, SECOND), best, SECOND, duration).map(({ from, to, why }) => [from, to, why]);

/** Every time from 0 to the end has exactly one picture, and no picture comes without the ones that it needs. */
function checkWhole(runs, end) {
  const times = [];
  let before = null;
  for (const { run: one, from, to } of arrange(runs, HIGH, SECOND)) {
    const goesOn = before && before.entry == one.entry && Math.round(before.end) == one.start + from;
    assert.ok(one.keys[from] || goesOn, `the part at ${one.start + from} begins in the middle`);
    for (let i = from; i < to; i++) {
      times.push(Math.round(one.start + one.times[i]));
    }
    before = { entry: one.entry, end: one.start + to };
  }
  assert.deepEqual(times, Array.from({ length: end }, (_, i) => i));
}

test("parts in order stay as they are", () => {
  assert.deepEqual(numbers([run(0, "KppKpp"), run(6, "ppKppp"), run(12, "Kpp", LOW)]), [[0, 0, 6], [1, 0, 6], [2, 0, 3]]);
});

test("clocks that differ a little don't take a picture away", () => {
  assert.deepEqual(numbers([run(0, "KppKpp"), run(5.8, "KppKpp")]), [[0, 0, 6], [1, 0, 6]]);
  // The same, although other parts don't come in order
  assert.deepEqual(numbers([run(5.8, "KppKpp"), run(0, "KppKpp")]), [[1, 0, 6], [0, 0, 6]]);
});

test("a low quality in the beginning gives way to the wanted one", () => {
  // The pictures that need no other one stand at other places in each quality.
  const runs = [run(0, "KpppKpppKppp", LOW), run(0, "KppppKppppKppppKpppp")];
  assert.deepEqual(numbers(runs), [[1, 0, 20]]);
  assert.deepEqual(rest(runs, 20), []);
});

test("the quality rises in the middle, and nothing is missing", () => {
  const runs = [run(0, "KpppKpppKpppKppp", LOW), run(10, "KppppKpppp")];
  assert.deepEqual(numbers(runs), [[0, 0, 10], [1, 0, 10]]);
  checkWhole(runs, 20);
  assert.deepEqual(rest(runs, 20), [[0, 10, "quality"]]);
});

test("a part in the wanted quality breaks off, and the low one goes on", () => {
  const runs = [run(0, "KpppKpppKpppKpppKpppKppp", LOW), run(5, "KppppKpp")];
  assert.deepEqual(numbers(runs), [[0, 0, 5], [1, 0, 7], [0, 12, 24]]);
  checkWhole(runs, 24);
  assert.deepEqual(rest(runs, 24), [[0, 5, "quality"], [12, 24, "quality"]]);
});

test("a part in the wanted quality gives way where it would leave a hole", () => {
  // It ends at 11, and the next low picture that needs no other one comes at 14.
  const runs = [run(0, "KppppppKppppppKpppppp", LOW), run(4, "KppppKp")];
  assert.deepEqual(numbers(runs), [[0, 0, 4], [1, 0, 3], [0, 7, 21]]);
  checkWhole(runs, 21);
  assert.deepEqual(rest(runs, 21), [[0, 4, "quality"], [7, 21, "quality"]]);
});

test("before a long hole, the part that lasts longer counts", () => {
  const runs = [run(0, "KppKpp"), run(2, "KppppppppK"), run(4, "Kp"), run(40, "Kpp")];
  assert.deepEqual(numbers(runs), [[0, 0, 2], [1, 0, 10], [3, 0, 3]]);
  assert.deepEqual(rest(runs, 43), [[12, 40, "hole"]]);
});

test("a part that broke off is replaced by the whole one", () => {
  // A pause cuts the first one in the middle. Then the player begins again.
  const runs = [run(0, "KppppKpp"), run(5, "KppppKpppp")];
  assert.deepEqual(numbers(runs), [[0, 0, 5], [1, 0, 10]]);
  checkWhole(runs, 15);
  assert.deepEqual(rest(runs, 15), []);
});

test("the same part twice is shown once", () => {
  const runs = [run(0, "KppppKpppp"), run(0, "KppppKpppp"), run(10, "Kpppp")];
  checkWhole(runs, 15);
  assert.equal(numbers(runs).length, 2);
});

test("one picture too many at the end of a part costs only this picture", () => {
  // The same if the clocks differ a little
  for (const start of [5, 4.8, 5.2]) {
    const runs = [run(0, "KppppK"), run(start, "KppppKpppp")];
    assert.deepEqual(numbers(runs), [[0, 0, 5], [1, 0, 10]], `from ${start} on`);
  }
});

test("a group of pictures that comes in two parts stays together", () => {
  // The second part begins in the middle, so it is only worth something after the first one.
  const runs = [run(0, "KpppKppp", LOW), run(0, "Kpppp"), run(5, "pppppKpppp")];
  assert.deepEqual(numbers(runs), [[1, 0, 5], [2, 0, 10]]);
  checkWhole(runs, 15);
});

test("after a long hole, both qualities can begin at the same time", () => {
  const runs = [run(0, "KppppK"), run(40, "KppppKpppp", LOW), run(40, "KppppKpppp")];
  assert.deepEqual(numbers(runs), [[0, 0, 6], [2, 0, 10]]);
  assert.deepEqual(numbers([runs[0], runs[2], runs[1]]), [[0, 0, 6], [1, 0, 10]], "in the other order");
});

test("pictures whose beginning never came are left out", () => {
  const runs = [run(0, "KppppKpppp"), run(20, "pppKpppp"), run(5, "Kpppp")];
  assert.deepEqual(numbers(runs).at(-1), [1, 3, 8]);
  assert.deepEqual(rest(runs, 28), [[10, 23, "hole"]]);
  // Some streams have many parts for one group.
  const small = [run(0, "Kpp"), run(3, "ppp"), run(10, "ppp"), run(13, "ppp"), run(16, "Kpp"), run(0, "Kpp")];
  assert.deepEqual(rest(small, 19), [[6, 16, "hole"]]);
});

test("a stream that never says where a picture needs no other one", () => {
  const runs = [run(0, "pppppppppp"), run(5, "pppppppppp")];
  const shown = numbers(runs);
  assert.deepEqual([shown[0][1], shown.at(-1)], [0, [1, 0, 10]]);
});

test("sound: every piece stands alone, so none is lost", () => {
  const runs = [run(0, "KKKKKKKK"), run(5, "KKKKKKKK"), run(3, "KKKK")];
  checkWhole(runs, 13);
});

test("what a file still needs comes in the order of time", () => {
  const runs = [run(6, "KpppKpppp"), run(20, "Kpppp", LOW), run(25, "Kpppp")];
  assert.deepEqual(rest(runs, 40), [[0, 6, "edge"], [15, 20, "hole"], [20, 25, "quality"], [30, 40, "edge"]]);
  // Nobody notices two tenths of a second.
  assert.deepEqual(rest([run(2, "KpppKppp"), run(12, "Kpppp")], 19), []);
  assert.deepEqual(rest([run(3, "KpppKppp"), run(14, "Kpppp")], 22), [[0, 3, "edge"], [11, 14, "hole"], [19, 22, "edge"]]);
});

test("many short pieces in another quality are one part", () => {
  const pieces = Array.from({ length: 30 }, (_, i) => run(i, i % 5 ? "p" : "K", i < 20 ? LOW : HIGH));
  assert.deepEqual(rest(pieces, 30), [[0, 20, "quality"]]);
  // A single one is not worth it.
  assert.deepEqual(rest([run(0, "KpppK"), run(5, "K", LOW), run(6, "Kppp")], 10), []);
});

/** `parts` are [from, to, why]. */
const again = (duration, ...parts) =>
  partsToLoad(parts.map(([from, to, why]) => ({ from, to, why })), duration).map(({ from, to }) => [from, to]);

test("parts of both tracks that are close to each other are loaded in one go", () => {
  const [pictures, sound] = [[[0, 8, "quality"], [30, 31, "hole"]], [[7, 9, "quality"], [35, 36, "hole"], [58, 60, "edge"]]];
  assert.deepEqual(again(60, ...pictures, ...sound), [[0, 9], [30, 36], [58, 60]]);
  // Pictures and sound seldom begin and end together.
  assert.deepEqual(again(60, [0, 0.4, "edge"], [30, 30.4, "hole"], [59.6, 60, "edge"]), [[30, 30.4]]);
  assert.deepEqual(again(60), []);
});

test("a long part is not loaded twice only for its quality", () => {
  assert.deepEqual(again(600, [0, 100, "quality"]), [[0, 100]]);
  assert.deepEqual(again(600, [0, 200, "quality"], [300, 302, "hole"]), [[300, 302]]);
  assert.deepEqual(again(3600, [0, 300, "quality"]), [[0, 300]], "a tenth of a long film");
});

test("a player that loses something all the time isn't asked for ever", () => {
  assert.equal(again(1000, ...Array.from({ length: 20 }, (_, i) => [i * 40, i * 40 + 2, "hole"])).length, 5);
});

test("another quality than the wanted one counts as good if there is no other", () => {
  assert.deepEqual(rest([run(0, "KppppKpppp", LOW)], 10, LOW), []);
});

test("many parts don't take long", () => {
  const runs = [];
  for (let i = 0; i < 6000; i++) {
    runs.push(run(i * 5, "Kpppp", i % 3 ? HIGH : LOW), run(i * 5, "Kpppp"));
  }
  // Something that lasts very long, over many short pieces
  const long = { ...run(0, "K", LOW), last: 40_000 };
  const start = performance.now();
  checkWhole(runs, 30_000);
  assert.deepEqual(numbers([long, run(5, "K".repeat(40_000))]), [[0, 0, 1], [1, 0, 40_000]]);
  assert.ok(performance.now() - start < 5000, `${performance.now() - start} ms`);
});
