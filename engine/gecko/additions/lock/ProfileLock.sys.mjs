/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The PIN lock of a profile. It is off until somebody sets a PIN in the
 * settings. While the profile is locked, only the lock window can be seen.
 * Tabs, downloads and music go on behind it, but nobody can reach them.
 *
 * At the start of the browser, no window opens and no session comes back before
 * the PIN was right. PinCode.sys.mjs says what is stored.
 */

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  BrowserWindowTracker: "resource:///modules/BrowserWindowTracker.sys.mjs",
  CommandLines:
    "moz-src:///browser/components/additions/lock/CommandLines.sys.mjs",
  CustomizableUI:
    "moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs",
  HiddenWindows:
    "moz-src:///browser/components/additions/lock/HiddenWindows.sys.mjs",
  IdleLock: "moz-src:///browser/components/additions/lock/IdleLock.sys.mjs",
  LockCommands:
    "moz-src:///browser/components/additions/lock/LockCommands.sys.mjs",
  LockFile: "moz-src:///browser/components/additions/lock/LockFile.sys.mjs",
  PinGuard: "moz-src:///browser/components/additions/lock/PinGuard.sys.mjs",
  SelectableProfileService:
    "resource:///modules/profiles/SelectableProfileService.sys.mjs",
  SessionStartup:
    "moz-src:///browser/components/sessionstore/SessionStartup.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
  webrtcUI: "resource:///modules/webrtcUI.sys.mjs",
});

export const CHANGED = "profile-lock-changed"; // a notification

const READY = "browser-delayed-startup-finished";
const LOCK_WINDOW = "chrome://browser/content/additions/lock/lock.xhtml";
const BROWSER_WINDOW = "chrome://browser/content/browser.xhtml";
const PROFILES = "about:profilemanager";
const PLACE = ["screenX", "screenY", "width", "height", "sizemode"];
const FEATURES = "chrome,dialog=no,titlebar,close,minimizable,resizable";
// With these, a window or a list of websites would be there before the PIN.
const BLANK_WINDOW = "browser.startup.blankWindow";
const FREQUENT_SITES = "browser.taskbar.lists.frequent.enabled";
// Nobody can see a question about open tabs while the profile is locked.
const QUESTIONS = "browser.warnOnQuit";
const MAX_PAINTING = 1000; // milliseconds
const MAX_OPENING = 15000;

/** The first of two: something happens, or time is up. */
const orTimeout = (promise, milliseconds) =>
  Promise.race([
    promise,
    new Promise(resolve => lazy.setTimeout(resolve, milliseconds)),
  ]);

const heard = (target, type) =>
  new Promise(resolve =>
    target.addEventListener(type, resolve, { once: true })
  );

/** Only until the browser ends, so that a value of the user stays. */
const setDefault = (name, value) =>
  Services.prefs.getDefaultBranch("").setBoolPref(name, value);

const countWindows = () => [...Services.ww.getWindowEnumerator()].length;

/** Without a screen, nobody can enter a PIN. */
const isHeadless = () =>
  Cc["@mozilla.org/gfx/info;1"].getService(Ci.nsIGfxInfo).isHeadless;

/** Notifications show what somebody writes to the owner of the profile. */
function setNotifications(areAllowed) {
  try {
    const service = Cc["@mozilla.org/alerts-service;1"]
      .getService(Ci.nsIAlertsService)
      .QueryInterface(Ci.nsIAlertsDoNotDisturb);
    service.suppressForScreenSharing =
      !areAllowed ||
      // This one belongs to somebody who shares the screen.
      (service.suppressForScreenSharing &&
        !!lazy.webrtcUI.getActiveStreams(false, false, true, true).length);
  } catch {
    // This system has no such switch.
  }
}

class ProfileLockService {
  #guard;
  #idle = null;
  #isLocked = false;
  #isStart = false; // The browser has not shown a window yet.
  #isOpening = false;
  #window = null; // the lock window
  #selector = null; // the window with all profiles
  #windows = null;
  #lines = null;
  #place = null;

  /** Before the first window opens, and before the browser gets its tasks. */
  init() {
    this.#guard = new lazy.PinGuard({
      text: lazy.LockFile.read(),
      save: record => lazy.LockFile.write(record),
      now: () => ChromeUtils.now(),
    });
    if (this.isSet) {
      this.#isStart = true;
      // Only a window knows all the buttons of the toolbars. If the browser
      // saved them before, most of them would be gone at the next start.
      lazy.CustomizableUI.beginBatchUpdate();
      // An empty window, if the browser didn't know yet that it is locked
      Services.wm.getMostRecentWindow("navigator:blank")?.close();
      this.#onSet();
      this.lock();
    }
  }

  get isSet() {
    return this.#guard.isSet;
  }

  get isLocked() {
    return this.#isLocked;
  }

  /** The file can't be read, so no PIN opens the profile. */
  get isDamaged() {
    return this.#guard.isDamaged;
  }

  get secondsLeft() {
    return this.#guard.secondsLeft;
  }

  get triesLeft() {
    return this.#guard.triesLeft;
  }

  /** Where the lock window appears: in the place of the browser window. */
  get place() {
    return this.#place;
  }

  /** What people call this profile, or "" if nobody gave it a name. */
  async getName() {
    const service = lazy.SelectableProfileService;
    try {
      await service.init();
      if (service.currentProfile) {
        return service.currentProfile.name;
      }
    } catch (e) {
      console.error(e);
    }
    const name = Cc["@mozilla.org/toolkit/profile-service;1"].getService(
      Ci.nsIToolkitProfileService
    ).currentProfile?.name;
    return !name || /^default(-|$)/.test(name) ? "" : name;
  }

  async set(pin) {
    await this.#guard.set(pin);
    this.#onSet();
    this.#notify();
  }

  /** Returns false if the current PIN is wrong. */
  change(pin, newPin) {
    return this.#guard.change(pin, newPin);
  }

  /** Returns false if the current PIN is wrong. */
  async remove(pin) {
    if (!(await this.#guard.remove(pin))) {
      return false;
    }
    this.#onSet(false);
    this.#notify();
    return true;
  }

  #onSet(isSet = true) {
    setDefault(FREQUENT_SITES, !isSet);
    if (isSet) {
      Services.prefs.setBoolPref(BLANK_WINDOW, false);
      this.#idle ??= new lazy.IdleLock(() => this.lock());
      lazy.LockCommands.add(() => this.lock());
      lazy.HiddenWindows.watch();
    } else {
      Services.prefs.clearUserPref(BLANK_WINDOW);
      this.#idle?.stop();
      this.#idle = null;
      lazy.LockCommands.remove();
      lazy.HiddenWindows.unwatch();
    }
  }

  #notify() {
    Services.obs.notifyObservers(null, CHANGED);
  }

  /** Locks at once. Returns when nothing of the browser can be seen. */
  async lock() {
    if (!this.isSet || this.#isLocked) {
      return;
    }
    this.#isLocked = true;
    this.#place = this.#findPlace();
    this.#windows = new lazy.HiddenWindows({
      isAllowed: win =>
        this.#isOpening || win == this.#window || win == this.#selector,
      onOpen: () => !this.#isStart && this.#showWindow(),
    });
    this.#lines = new lazy.CommandLines(line => this.#onLine(line));
    setNotifications(false);
    setDefault(QUESTIONS, false);
    Services.obs.addObserver(this, "quit-application-granted");
    this.#notify();
    // At the start, the window comes with the first command line.
    const windows = this.#windows;
    if (windows.count && !this.#isStart) {
      await windows.goToDesktop();
      await this.#showWindow();
      await windows.hide();
    }
  }

  /** The place of the browser window, or the one that it is going to get. */
  #findPlace() {
    const win = lazy.BrowserWindowTracker.getTopWindow({
      allowFromInactiveWorkspace: true,
    });
    const valueOf = name =>
      win
        ? win.document.documentElement.getAttribute(name)
        : Services.xulStore.getValue(BROWSER_WINDOW, "main-window", name);
    const attributes = new Map(PLACE.map(name => [name, valueOf(name)]));
    if (attributes.get("sizemode") == "fullscreen") {
      attributes.set("sizemode", "maximized"); // with a button to close it
    }
    return { attributes, point: win && [win.screenX, win.screenY] };
  }

  /** Opens the lock window, or brings it to the front. */
  async #showWindow() {
    if (!this.#isLocked) {
      return;
    }
    if (this.#window && !this.#window.closed) {
      this.#window.focus();
      return;
    }
    this.#isOpening = true;
    try {
      this.#window = Services.ww.openWindow(
        null,
        LOCK_WINDOW,
        "_blank",
        FEATURES,
        null
      );
    } finally {
      this.#isOpening = false;
    }
    await orTimeout(heard(this.#window, "MozAfterPaint"), MAX_PAINTING);
  }

  #onLine(line) {
    if (this.#isStart && isHeadless()) {
      dump("This profile has a PIN. Without a window, it stays locked.\n");
      Services.startup.quit(Ci.nsIAppStartup.eForceQuit, 1);
      return;
    }
    const isSilent =
      line.state == Ci.nsICommandLine.STATE_INITIAL_LAUNCH &&
      Services.startup.wasSilentlyStarted;
    if (!isSilent) {
      this.#showWindow();
    }
  }

  /** Whether this was the PIN. If it was, the browser comes back. */
  async unlock(pin) {
    if (!(await this.#guard.check(pin))) {
      return false;
    }
    if (this.#isLocked) {
      const lockWindow = this.#window;
      const wasStart = this.#isStart;
      this.#open()
        .catch(console.error)
        .finally(() => {
          lockWindow?.close();
          if (wasStart) {
            lazy.CustomizableUI.endBatchUpdate();
          }
        });
    }
    return true;
  }

  /** Returns when the browser window is there. */
  async #open() {
    this.#window = null;
    this.#isLocked = false;
    this.#isStart = false;
    Services.obs.removeObserver(this, "quit-application-granted");
    setNotifications(true);
    setDefault(QUESTIONS, true);
    this.#selector?.close();
    this.#selector = null;

    const [windows, lines] = [this.#windows, this.#lines];
    this.#windows = this.#lines = null;
    const isBack = !!windows.show();
    const { promise, resolve } = Promise.withResolvers();
    Services.obs.addObserver(resolve, READY);
    const count = countWindows();
    lines.release();
    this.#notify();
    if (!isBack) {
      if (countWindows() == count) {
        lazy.BrowserWindowTracker.openWindow();
      }
      await orTimeout(promise, MAX_OPENING);
    }
    Services.obs.removeObserver(resolve, READY);
  }

  /** Whoever closes the lock window ends the browser. */
  quit() {
    const cancelQuit = Cc["@mozilla.org/supports-PRBool;1"].createInstance(
      Ci.nsISupportsPRBool
    );
    Services.obs.notifyObservers(cancelQuit, "quit-application-requested");
    if (!cancelQuit.data) {
      Services.startup.quit(Ci.nsIAppStartup.eAttemptQuit);
    }
  }

  observe() {
    // The browser ends before it has brought the last session back. That is no
    // crash, unless the session before this one had ended with a crash.
    if (this.#isStart && !lazy.SessionStartup.previousSessionCrashed) {
      Services.obs.notifyObservers(
        null,
        "sessionstore-final-state-write-complete"
      );
    }
  }

  /** The window with all profiles, for people who have several. */
  showProfiles() {
    if (!this.#selector || this.#selector.closed) {
      this.#isOpening = true;
      try {
        this.#selector = Services.ww.openWindow(
          null,
          PROFILES,
          PROFILES,
          "chrome,resizable,toolbar,centerscreen",
          null
        );
      } finally {
        this.#isOpening = false;
      }
    }
    this.#selector.focus();
  }
}

export const ProfileLock = new ProfileLockService();
