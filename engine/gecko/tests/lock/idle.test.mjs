/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// The lock after some minutes without use (additions/lock/IdleLock.sys.mjs)
import assert from "node:assert/strict";
import { beforeEach, mock, test } from "node:test";

const MINUTE = 60 * 1000;

/** The parts of the browser and of the system that the module asks. */
class Computer {
  minutes = 0;
  videoPlays = false;
  idle = null; // the observer of the idle service, and after how many seconds
  observers = new Map(); // topic -> observer
  onPref = null;
  locks = 0;

  addIdleObserver(observer, seconds) {
    assert.equal(this.idle, null);
    this.idle = { observer, seconds };
  }
  removeIdleObserver(observer, seconds) {
    assert.deepEqual(this.idle, { observer, seconds });
    this.idle = null;
  }
  getWakeLockState(topic) {
    assert.equal(topic, "video-playing");
    return this.videoPlays ? "locked-foreground" : "unlocked";
  }

  choose(minutes) {
    this.minutes = minutes;
    this.onPref?.observe(null, "nsPref:changed");
  }
  /** Nobody touches the computer for the chosen time. */
  becomeIdle() {
    mock.timers.tick(this.idle.seconds * 1000);
    this.idle.observer.observe(null, "idle");
  }
  use() {
    this.idle.observer.observe(null, "active");
  }
  sleep(minutes) {
    this.observers.get("sleep_notification").observe(null, "sleep_notification");
    mock.timers.setTime(Date.now() + minutes * MINUTE);
    this.observers.get("wake_notification").observe(null, "wake_notification");
  }
}

let computer;
const service = { getService: () => computer };
globalThis.Ci = {};
globalThis.Cc = {
  "@mozilla.org/widget/useridleservice;1": service,
  "@mozilla.org/power/powermanagerservice;1": service,
};
globalThis.ChromeUtils = {
  now: () => Date.now(),
  defineESModuleGetters: lazy =>
    Object.assign(lazy, {
      setInterval: (...args) => setInterval(...args),
      clearInterval: timer => clearInterval(timer),
    }),
};
globalThis.Services = {
  prefs: {
    getIntPref: () => computer.minutes,
    addObserver: (_name, observer) => (computer.onPref = observer),
    removeObserver: () => (computer.onPref = null),
  },
  obs: {
    addObserver: (observer, topic) => computer.observers.set(topic, observer),
    removeObserver: (_observer, topic) => computer.observers.delete(topic),
  },
};
const { IdleLock } = await import("../../additions/lock/IdleLock.sys.mjs");

let lock;
beforeEach(() => {
  mock.timers.reset();
  mock.timers.enable({ apis: ["setInterval", "Date"], now: 1e12 });
  computer = new Computer();
  lock = new IdleLock(() => computer.locks++);
});

test("never, until somebody chooses a time", () => {
  assert.equal(computer.idle, null);
  computer.sleep(600);
  assert.equal(computer.locks, 0);
});

test("after the chosen time without use", () => {
  computer.choose(5);
  assert.equal(computer.idle.seconds, 300);
  computer.becomeIdle();
  assert.equal(computer.locks, 1);
});

test("another choice counts at once", () => {
  computer.choose(5);
  computer.choose(30);
  assert.equal(computer.idle.seconds, 1800);
  computer.choose(0);
  assert.equal(computer.idle, null);
});

test("not while a video plays, but some time after it", () => {
  computer.choose(5);
  computer.videoPlays = true;
  computer.becomeIdle();
  mock.timers.tick(90 * MINUTE);
  assert.equal(computer.locks, 0);
  computer.videoPlays = false;
  mock.timers.tick(4 * MINUTE);
  assert.equal(computer.locks, 0);
  mock.timers.tick(1.5 * MINUTE);
  assert.equal(computer.locks, 1);
  mock.timers.tick(60 * MINUTE);
  assert.equal(computer.locks, 1, "Once is enough.");
});

test("not when somebody comes back after a video", () => {
  computer.choose(5);
  computer.videoPlays = true;
  computer.becomeIdle();
  computer.videoPlays = false;
  mock.timers.tick(2 * MINUTE);
  computer.use();
  mock.timers.tick(60 * MINUTE);
  assert.equal(computer.locks, 0);
});

test("the time in which the computer sleeps counts", () => {
  computer.choose(15);
  computer.sleep(10);
  assert.equal(computer.locks, 0);
  computer.sleep(15);
  assert.equal(computer.locks, 1);
});

test("nothing stays when the PIN is gone", () => {
  computer.choose(5);
  computer.videoPlays = true;
  computer.becomeIdle();
  lock.stop();
  assert.equal(computer.idle, null);
  assert.equal(computer.onPref, null);
  assert.equal(computer.observers.size, 0);
  computer.videoPlays = false;
  mock.timers.tick(60 * MINUTE);
  assert.equal(computer.locks, 0);
});
