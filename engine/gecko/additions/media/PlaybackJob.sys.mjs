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
const MAX_SILENCE = 30_000; // milliseconds without a new piece
const NEAR_END = 2_000; // the same, when almost everything is there
const LAST_PART = 0.985; // of the video
const LAST_SECONDS = 0.5;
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
  #reached = 0; // seconds
  #duration;
  #events = null; // {resolve, reject, onProgress} while it runs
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
      await this.#file.open(this.#path, [this.#kinds]);
    }
    const { promise, resolve, reject } = Promise.withResolvers();
    this.#events = { resolve, reject, onProgress };
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    this.#waitAgain();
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
        reject(new MediaError("media-error-playback"))
      );
      browser.loadURI(Services.io.newURI(url), {
        triggeringPrincipal: principal,
        referrerInfo,
      });
      await promise;
      await this.#queue;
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

  /** A message from MediaPlaybackChild.sys.mjs. The page can't be trusted. */
  static receive(browser, name, data) {
    const job = running.get(browser);
    return job?.#events ? job.#receive(name, data ?? {}) : null;
  }

  #receive(name, data) {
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
        this.#reached = Math.min(Number(data.reached) || 0, duration);
        this.#duration ||= duration;
        this.#report(duration);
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
    this.#queue = this.#queue.then(() => this.#file.add(source, data, options));
    this.#queue.catch(error => this.#events?.reject(error));
    this.#waitAgain();
  }

  #report(duration) {
    const part = this.#reached / duration;
    this.#events.onProgress(this.#loaded, Math.round(this.#loaded / part));
    if (this.#reached >= duration - LAST_SECONDS) {
      this.#events.resolve();
    }
    this.#waitAgain();
  }

  /** Players don't say when they are ready, and some of them wait for ever. */
  #waitAgain() {
    lazy.clearTimeout(this.#timer);
    const isNearEnd = this.#reached / this.#duration > LAST_PART;
    this.#timer = lazy.setTimeout(
      () =>
        isNearEnd
          ? this.#events?.resolve()
          : this.#events?.reject(new MediaError("media-error-playback")),
      isNearEnd ? NEAR_END : MAX_SILENCE
    );
  }
}
