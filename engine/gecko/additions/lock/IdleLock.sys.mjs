/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Locks the profile when nobody has used the computer for some minutes. While a
 * video plays, somebody is watching. The time in which the computer sleeps
 * counts as well.
 */

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  clearInterval: "resource://gre/modules/Timer.sys.mjs",
  setInterval: "resource://gre/modules/Timer.sys.mjs",
});

export const IDLE_MINUTES = "browser.profileLock.idleMinutes"; // 0: never
const SLEEP = "sleep_notification";
const WAKE = "wake_notification";
const LOOK_EVERY = 15 * 1000; // milliseconds, while a video plays

const idleService = () =>
  Cc["@mozilla.org/widget/useridleservice;1"].getService(Ci.nsIUserIdleService);

const isVideoPlaying = () =>
  Cc["@mozilla.org/power/powermanagerservice;1"]
    .getService(Ci.nsIPowerManagerService)
    .getWakeLockState("video-playing") == "locked-foreground";

export class IdleLock {
  #lock;
  #seconds = 0;
  #timer = null;
  #lastVideo = 0;
  #sleepsSince = 0;

  constructor(lock) {
    this.#lock = lock;
    Services.prefs.addObserver(IDLE_MINUTES, this);
    Services.obs.addObserver(this, SLEEP);
    Services.obs.addObserver(this, WAKE);
    this.#start();
  }

  stop() {
    Services.prefs.removeObserver(IDLE_MINUTES, this);
    Services.obs.removeObserver(this, SLEEP);
    Services.obs.removeObserver(this, WAKE);
    this.#end();
  }

  #start() {
    this.#seconds = 60 * Services.prefs.getIntPref(IDLE_MINUTES, 0);
    if (this.#seconds > 0) {
      idleService().addIdleObserver(this, this.#seconds);
    }
  }

  #end() {
    if (this.#seconds > 0) {
      idleService().removeIdleObserver(this, this.#seconds);
    }
    this.#seconds = 0;
    this.#stopWaiting();
  }

  #stopWaiting() {
    lazy.clearInterval(this.#timer);
    this.#timer = null;
  }

  observe(_subject, topic) {
    switch (topic) {
      case "idle":
        this.#lastVideo = 0;
        this.#look();
        break;
      case "active":
        this.#stopWaiting();
        break;
      case SLEEP:
        this.#sleepsSince = Date.now();
        break;
      case WAKE:
        if (
          this.#seconds > 0 &&
          this.#sleepsSince &&
          Date.now() - this.#sleepsSince >= this.#seconds * 1000
        ) {
          this.#lock();
        }
        this.#sleepsSince = 0;
        break;
      default: // the preference
        this.#end();
        this.#start();
    }
  }

  /** Nobody uses the computer. Does somebody watch a video? */
  #look() {
    if (isVideoPlaying()) {
      this.#lastVideo = ChromeUtils.now();
    } else if (
      !this.#lastVideo ||
      ChromeUtils.now() - this.#lastVideo >= this.#seconds * 1000
    ) {
      this.#stopWaiting();
      this.#lock();
      return;
    }
    this.#timer ??= lazy.setInterval(() => this.#look(), LOOK_EVERY);
  }
}
