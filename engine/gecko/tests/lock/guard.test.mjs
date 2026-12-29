/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Checking PINs, counting wrong ones, waiting (additions/lock/PinGuard.sys.mjs)
import assert from "node:assert/strict";
import { test } from "node:test";

const { PinGuard } = await import("../../additions/lock/PinGuard.sys.mjs");

/** A profile whose clock and file the test holds in its hands. */
class Profile {
  text = null;
  time = 5000;
  writes = [];
  start() {
    this.guard = new PinGuard({
      text: this.text,
      now: () => this.time,
      save: async record => {
        if (this.isFull) {
          throw new Error("The disk is full");
        }
        this.text = record && JSON.stringify(record);
        this.writes.push(record && record.failures);
      },
    });
    return this.guard;
  }
  get failures() {
    return JSON.parse(this.text).failures;
  }
  wait(seconds) {
    this.time += seconds * 1000;
  }
}

async function withPin(pin = "2739") {
  const profile = new Profile();
  await profile.start().set(pin);
  return profile;
}

test("no PIN until somebody sets one", async () => {
  const profile = new Profile();
  const guard = profile.start();
  assert.deepEqual([guard.isSet, guard.isDamaged, guard.secondsLeft], [false, false, 0]);
  assert.equal(await guard.check("0000"), false);
  await guard.set("2739");
  assert.equal(guard.isSet, true);
  assert.equal(profile.start().isSet, true); // and after the next start
});

test("only the right PIN opens", async () => {
  const { guard } = await withPin();
  assert.equal(await guard.check("2738"), false);
  assert.equal(await guard.check("2739"), true);
  assert.equal(guard.triesLeft, 5);
});

test("a second PIN can't be set over the first", async () => {
  const { guard } = await withPin();
  await assert.rejects(guard.set("5555"));
  assert.equal(await guard.check("2739"), true);
});

test("changing and removing need the current PIN", async () => {
  const profile = await withPin();
  const { guard } = profile;
  assert.equal(await guard.change("1111", "5824"), false);
  assert.equal(await guard.change("2739", "12"), false);
  assert.equal(await guard.remove("1111"), false);
  assert.equal(await guard.check("2739"), true);
  assert.equal(await guard.change("2739", "5824"), true);
  assert.equal(await guard.check("2739"), false);
  assert.equal(await guard.remove("5824"), true);
  assert.deepEqual([guard.isSet, profile.text], [false, null]);
});

test("the waits get longer, and the right PIN doesn't help during one", async () => {
  const profile = await withPin();
  const { guard } = profile;
  for (const left of [4, 3, 2, 1]) {
    await guard.check("0000");
    assert.deepEqual([guard.triesLeft, guard.secondsLeft], [left, 0]);
  }
  for (const seconds of [30, 60, 300, 900, 3600, 3600]) {
    assert.equal(await guard.check("0000"), false);
    assert.equal(guard.secondsLeft, seconds);
    profile.wait(seconds - 1);
    const { failures } = profile;
    assert.equal(await guard.check("2739"), false);
    assert.equal(profile.failures, failures); // Nobody has looked at that one.
    assert.equal(guard.secondsLeft, 1);
    profile.wait(1);
  }
  assert.equal(await guard.check("2739"), true);
  assert.deepEqual([guard.triesLeft, guard.secondsLeft, profile.failures], [5, 0, 0]);
});

test("the same count for unlocking, changing and removing", async () => {
  const { guard } = await withPin();
  await guard.check("0000");
  await guard.change("0001", "5824");
  await guard.remove("0002");
  await guard.check("0003");
  await guard.remove("0004");
  assert.equal(guard.secondsLeft, 30);
  assert.equal(await guard.change("2739", "5824"), false);
});

test("starting the browser again doesn't shorten a wait", async () => {
  const profile = await withPin();
  for (let i = 0; i < 6; i++) {
    profile.wait(100);
    await profile.guard.check("0000");
  }
  assert.equal(profile.guard.secondsLeft, 60);
  profile.wait(50);
  profile.time = 0; // The clock of the next process starts again.
  assert.equal(profile.start().secondsLeft, 60);
  assert.equal(await profile.guard.check("2739"), false);
  profile.wait(60);
  assert.equal(await profile.guard.check("2739"), true);
});

test("a try counts before anybody knows whether it was right", async () => {
  const profile = await withPin();
  await profile.guard.check("0000");
  profile.writes.length = 0;
  await profile.guard.check("2739");
  assert.deepEqual(profile.writes, [2, 0]);
});

test("many tries at once are looked at one after the other", async () => {
  const { guard } = await withPin();
  const tries = Array.from({ length: 12 }, (_, i) => guard.check(i == 11 ? "2739" : `${1000 + i}`));
  assert.deepEqual(await Promise.all(tries), Array(12).fill(false));
  assert.equal(guard.secondsLeft, 30);
});

test("what isn't a PIN doesn't count", async () => {
  const { guard } = await withPin();
  for (const text of ["", "12", "123456789", "abcd"]) {
    assert.equal(await guard.check(text), false);
  }
  assert.equal(guard.triesLeft, 5);
});

test("a full disk doesn't keep anybody out", async t => {
  t.mock.method(console, "error", () => {});
  const profile = await withPin();
  profile.isFull = true;
  assert.equal(await profile.guard.check("0000"), false);
  assert.equal(profile.guard.triesLeft, 4);
  assert.equal(await profile.guard.check("2739"), true);
  // But a new PIN that wasn't saved doesn't count.
  await assert.rejects(profile.guard.change("2739", "5824"));
  assert.equal(await profile.guard.check("2739"), true);
  await assert.rejects(profile.guard.remove("2739"));
  assert.equal(profile.guard.isSet, true);
});

test("a damaged file stays closed", async () => {
  const profile = await withPin();
  profile.text = profile.text.slice(0, 50);
  const guard = profile.start();
  assert.deepEqual([guard.isSet, guard.isDamaged], [true, true]);
  assert.equal(await guard.check("2739"), false);
  assert.equal(await guard.remove("2739"), false);
  await assert.rejects(guard.set("5824"));
});
