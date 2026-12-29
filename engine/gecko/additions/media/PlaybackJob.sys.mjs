/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Makes a file from a video whose player loads it in its own way, like the one
 * of YouTube. A hidden browser opens the page once more, in the same session,
 * and the page plays its video there without sound. MediaPlaybackChild.sys.mjs
 * copies what the player gives to the browser. No protection is touched: if the
 * player asks for the keys of a DRM system, the job ends.
 */

import { Protected, nameOfSystem } from "./Drm.sys.mjs";
import { MediaFile } from "./MediaFile.sys.mjs";
import { MediaError } from "./MediaShared.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  clearTimeout: "resource://gre/modules/Timer.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const GROUP = "media-playback"; // of the actor. See MediaGrabber.sys.mjs.
const FRAME = "chrome://global/content/win.xhtml";
// How much of the end may be missing: some players promise more than they have.
const MAX_LOST_PART = 0.015; // of the video
const MAX_LOST = 5; // seconds, for long videos
const MIN_LOST = 0.5; // seconds, for short ones
const LAST_PICTURE = 0.05; // seconds
// How many milliseconds the job waits for the next piece
const MAX_START = 90_000; // Some players show ads before the first one.
const MAX_SILENCE = 30_000;
const NEAR_END = 2_000; // when almost everything is there
const MAX_SILENCE_AGAIN = 10_000; // when a part is loaded once more
const MAX_LAST_PIECE = 3_000; // for the one in which such a part ends
const MAX_SOURCES = 100; // of one page
// What a hidden page may not do. From dom/base/nsSandboxFlags.h
const FORBIDDEN =
  0x2 | // open windows
  0x40 | // catch the mouse
  0x800 | // show dialogs
  0x2000 | // turn the screen
  0x4000 | // use other screens
  0x10000; // download files

const running = new WeakMap(); // hidden browser -> its job

const secondsOf = parts =>
  parts.reduce((sum, { from, to }) => sum + to - from, 0);

/** A browser that nobody sees. Returns {browser, close}. */
async function openHiddenBrowser({ isPrivate, userContextId, width, height }) {
  const { CHROME_REMOTE_WINDOW, CHROME_FISSION_WINDOW, CHROME_PRIVATE_WINDOW } =
    Ci.nsIWebBrowserChrome;
  const windowless = Services.appShell.createWindowlessBrowser(
    true,
    CHROME_REMOTE_WINDOW |
      (Services.appinfo.fissionAutostart ? CHROME_FISSION_WINDOW : 0) |
      (isPrivate ? CHROME_PRIVATE_WINDOW : 0)
  );
  windowless.browsingContext.useGlobalHistory = false;
  const progress = windowless
    .QueryInterface(Ci.nsIInterfaceRequestor)
    .getInterface(Ci.nsIWebProgress);
  await new Promise(resolve => {
    const listener = {
      QueryInterface: ChromeUtils.generateQI([
        "nsIWebProgressListener",
        "nsISupportsWeakReference",
      ]),
      onStateChange(_progress, _request, flags) {
        if (flags & Ci.nsIWebProgressListener.STATE_STOP) {
          progress.removeProgressListener(listener);
          resolve();
        }
      },
    };
    progress.addProgressListener(
      listener,
      Ci.nsIWebProgress.NOTIFY_STATE_DOCUMENT
    );
    windowless.loadURI(Services.io.newURI(FRAME), {
      triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
    });
  });
  const { document } = windowless;
  const browser = document.createXULElement("browser");
  const attributes = {
    type: "content",
    remote: "true",
    maychangeremoteness: "true",
    nodefaultsrc: "true",
    disableglobalhistory: "true",
    messagemanagergroup: GROUP,
    ...(userContextId ? { usercontextid: userContextId } : {}),
  };
  for (const [name, value] of Object.entries(attributes)) {
    browser.setAttribute(name, value);
  }
  // Players choose the quality by the size of the window.
  browser.style.width = browser.style.minWidth = `${width}px`;
  browser.style.height = browser.style.minHeight = `${height}px`;
  document.documentElement.append(browser);
  const prepare = () => {
    browser.browsingContext.sandboxFlags |= FORBIDDEN;
    browser.browsingContext.isActive = true; // Some pages wait until then.
    browser.browsingContext.mediaController?.mute();
  };
  prepare();
  browser.addEventListener("DidChangeBrowserRemoteness", prepare);
  return { browser, close: () => windowless.close() };
}

export class PlaybackJob {
  #path;
  #page;
  #kinds;
  #title;
  #file = null;
  #loaded = 0; // bytes
  #reached = 0; // seconds, in the first turn
  #duration; // of the video that is wanted
  #length; // the same, as the hidden page says it
  #events = null; // {resolve, reject, onProgress} while it runs
  #turn = null; // what is loaded at the moment: see #load()
  #actor = null; // where the video plays
  #queue = Promise.resolve();
  #timer = null;

  /**
   * `page` is {url, principal, referrerInfo, isPrivate, userContextId}, and
   * `duration` helps to recognize the video on it. `kinds` are the tracks that
   * are wanted, and `height` is the quality.
   */
  constructor(path, { page, duration, height, kinds }, { title = "" } = {}) {
    this.#path = path;
    this.#page = page;
    this.#duration = duration;
    this.height = height;
    this.#kinds = kinds;
    this.#title = title;
  }

  /** The same as in StreamJob.sys.mjs. */
  async run(signal, onProgress) {
    if (!this.#file) {
      this.#file = new MediaFile();
      // Only the content itself says what is in a source: some players call
      // everything a video.
      await this.#file.open(this.#path, [this.#kinds], this.height);
    }
    this.#events = { onProgress };
    this.#actor = null;
    const fail = error => this.#events?.reject?.(error);
    const abort = () => fail(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    let hidden = null;
    try {
      const { isPrivate, userContextId, url, principal, referrerInfo } =
        this.#page;
      hidden = await openHiddenBrowser({
        isPrivate,
        userContextId,
        width: Math.round((this.height * 16) / 9),
        height: this.height,
      });
      signal.throwIfAborted();
      const { browser } = hidden;
      running.set(browser, this);
      browser.addEventListener("oop-browser-crashed", () =>
        fail(new MediaError("media-error-playback"))
      );
      const whole = this.#load({ number: 0, from: 0, to: Infinity });
      browser.loadURI(Services.io.newURI(url), {
        triggeringPrincipal: principal,
        referrerInfo,
      });
      await whole;
      await this.#loadRest(signal);
      const [needs] = this.#kinds;
      return await this.#file.finish({ title: this.#title, needs });
    } finally {
      signal.removeEventListener("abort", abort);
      lazy.clearTimeout(this.#timer);
      this.#events = null;
      hidden?.close();
    }
  }

  async close(isComplete = false) {
    this.#file?.close();
    this.#file = null;
    this.#loaded = this.#reached = 0;
    if (!isComplete) {
      await IOUtils.remove(this.#path, { ignoreAbsent: true });
    }
  }

  /**
   * Wait until the file has everything between `from` and `to`. The first turn
   * has the number 0 and goes through the whole video. `before` and `all` are
   * the seconds of the turns before this one, and of all. Returns whether the
   * player still does something.
   */
  #load({ number, from, to, before = 0, all = null }) {
    const { promise, resolve, reject } = Promise.withResolvers();
    Object.assign(this.#events, { resolve, reject });
    this.#turn = { number, from, to, before, all, isReached: false };
    this.#waitAgain();
    return promise;
  }

  /**
   * Players often begin with a low quality, and change it when they know the
   * connection. So what is there in another quality is loaded once more, and
   * also what has got lost on such an occasion.
   */
  async #loadRest(signal) {
    await this.#queue;
    const duration = this.#length;
    const parts = await this.#file.partsToLoad(duration);
    const all = duration + secondsOf(parts);
    let before = duration;
    for (const [i, { from, to }] of parts.entries()) {
      signal.throwIfAborted();
      const part = { number: i + 1, from, to };
      const loaded = this.#load({ ...part, before, all });
      try {
        this.#actor.sendAsyncMessage("MediaPlayback:Again", part);
      } catch {
        break; // The page has gone somewhere else.
      }
      if (!(await loaded)) {
        break;
      }
      before += to - from;
    }
    await this.#queue;
    const rest = await this.#file.rest(duration);
    const lost = secondsOf(rest.filter(({ why }) => why == "hole"));
    if (lost > this.#maxLost) {
      throw new MediaError("media-error-playback");
    }
  }

  /** A message from MediaPlaybackChild.sys.mjs. The page can't be trusted. */
  static receive(browser, name, data, actor) {
    const job = running.get(browser);
    return job?.#events ? job.#receive(name, data ?? {}, actor) : null;
  }

  #receive(name, data, actor) {
    switch (name) {
      case "Start": {
        const from = Math.max(0, this.#reached - 1);
        return { duration: this.#duration, height: this.height, from };
      }
      case "Piece":
        this.#add(data);
        break;
      case "Progress": {
        const duration = Number(data.duration);
        this.#actor = actor;
        this.#duration ||= duration;
        this.#length = duration;
        if (data.number === this.#turn.number) {
          this.#report(Math.min(Number(data.reached) || 0, duration));
        }
        break;
      }
      case "Protected":
        this.#events.reject(
          new Protected(nameOfSystem(String(data.keySystem)))
        );
    }
    return null;
  }

  #add({ index, offset, isRestart, data }) {
    const source = Number(index);
    if (!(source < MAX_SOURCES)) {
      return;
    }
    const options = { offset: Number(offset) || 0, isRestart: !!isRestart };
    this.#loaded += data.byteLength;
    this.#enqueue(() => this.#file.add(source, data, options));
    this.#enqueue(() => this.#check());
    this.#waitAgain();
  }

  #enqueue(action) {
    this.#queue = this.#queue.then(action);
    this.#queue.catch(error => this.#events?.reject(error));
  }

  get #maxLost() {
    const seconds = Math.min(this.#length * MAX_LOST_PART, MAX_LOST);
    return Math.max(seconds, MIN_LOST);
  }

  #report(reached) {
    const { number, from, to, before, all } = this.#turn;
    if (!number) {
      this.#reached = reached;
    }
    const seconds = before + Math.min(reached, to) - from;
    const part = seconds / (all ?? this.#length);
    this.#events.onProgress(this.#loaded, Math.round(this.#loaded / part));
    // The last piece of all can be very short.
    const end = this.#length - (number ? MIN_LOST : LAST_PICTURE);
    if (reached >= Math.min(to, end)) {
      this.#turn.isReached = true;
      this.#enqueue(() => this.#check());
    }
    this.#waitAgain();
  }

  /**
   * The player has everything of this turn. But the file only takes complete
   * pieces, and the last one may still be on its way.
   */
  async #check() {
    const turn = this.#turn;
    if (!this.#events || !turn.isReached) {
      return;
    }
    const rest = await this.#file.rest(this.#length);
    const isOpen = ({ from, to, why }) =>
      turn.number
        ? from < turn.to && to > turn.from
        : why == "edge" && to > this.#length - LAST_PICTURE;
    if (turn == this.#turn && !rest.some(isOpen)) {
      this.#events?.resolve(true);
    }
  }

  /** Players don't say when they are ready, and some of them wait for ever. */
  #waitAgain() {
    const turn = this.#turn;
    const { number, isReached, isLast } = turn;
    if (isLast) {
      return; // Without a limit, some players would go on to the end.
    }
    let [time, isFailure] = [MAX_SILENCE, true];
    if (!this.#actor) {
      time = MAX_START;
    } else if (number) {
      [time, isFailure] = [MAX_SILENCE_AGAIN, false];
      if (isReached) {
        time = MAX_LAST_PIECE;
        turn.isLast = true;
      }
    } else if (isReached || this.#length - this.#reached < this.#maxLost) {
      [time, isFailure] = [NEAR_END, false];
    }
    lazy.clearTimeout(this.#timer);
    this.#timer = lazy.setTimeout(
      () =>
        isFailure
          ? this.#events?.reject(new MediaError("media-error-playback"))
          : this.#events?.resolve(isReached),
      time
    );
  }
}
