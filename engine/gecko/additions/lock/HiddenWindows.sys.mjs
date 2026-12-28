/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Hides the windows of the browser while it is locked, and shows them again as
 * they were. Windows that open in the meantime are hidden as well.
 *
 * A hidden window isn't on the screen, in the taskbar or among the windows that
 * people switch between. In case a system brings one back all the same, nothing
 * can be seen in it, it takes no input, and it is hidden again.
 */

import { AppConstants } from "resource://gre/modules/AppConstants.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  BrowserWindowTracker: "resource:///modules/BrowserWindowTracker.sys.mjs",
  EveryWindow: "resource:///modules/EveryWindow.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const IS_MAC = AppConstants.platform == "macosx";
const IS_LINUX = AppConstants.platform == "linux";

const IGNORED_INPUT = [
  "auxclick",
  "beforeinput",
  "click",
  "command",
  "contextmenu",
  "dblclick",
  "dragover",
  "dragstart",
  "drop",
  "keydown",
  "keypress",
  "keyup",
  "mousedown",
  "mouseup",
  "popupshowing",
  "touchstart",
  "wheel",
];
// A system may have shown the window again when these arrive.
const SIGNS_OF_LIFE = IS_MAC
  ? ["occlusionstatechange"]
  : ["activate", "sizemodechange"];
const FIRST_EVENTS = ["DOMContentLoaded", "load"]; // of a new window
// Always allowed. In the menu of macOS, it can belong to any of the windows.
const QUIT = ["cmd_quitApplication", "menu_FileQuitItem"];
const ID = "profile-lock-windows";
const MAX_CHANGE = 3000; // milliseconds until a window has moved
const MAX_ANIMATION = 2000; // milliseconds until it has got or left full screen
const SLOW_ANIMATION = 5000; // the same on a very slow Mac
const LOOK_AGAIN = [300, 700, 1000, 1500]; // milliseconds between two looks

// On macOS: window -> when it began to get full screen, or to leave it
const changes = new WeakMap();
const noteChange = ({ currentTarget }) =>
  changes.set(currentTarget, ChromeUtils.now());
const sinceChange = win => ChromeUtils.now() - (changes.get(win) ?? -Infinity);

/** Null for windows that are only in memory. Extensions have such windows. */
function appWindowOf(win) {
  try {
    return win.docShell.treeOwner
      .QueryInterface(Ci.nsIInterfaceRequestor)
      .getInterface(Ci.nsIAppWindow);
  } catch {
    return null;
  }
}

const setVisible = (win, isVisible) => {
  appWindowOf(win).QueryInterface(Ci.nsIBaseWindow).visibility = isVisible;
};

/** Dialogs that the browser waits for. Without them, it would hang. */
const isModal = win =>
  !!(appWindowOf(win).chromeFlags & Ci.nsIWebBrowserChrome.CHROME_MODAL);

const isLoaded = ({ document }) =>
  document.readyState == "complete" && !document.isInitialDocument;

function ignore(event) {
  if (event.type != "command" || !QUIT.includes(event.target.id)) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}

function closePopups(win) {
  for (const popup of win.document.querySelectorAll("panel, menupopup")) {
    if (popup.state != "closed") {
      popup.hidePopup(true);
    }
  }
}

const sleep = milliseconds =>
  new Promise(resolve => lazy.setTimeout(resolve, milliseconds));

/** Waits for an event of a window, at most for a moment. */
const heard = (type, win, milliseconds = MAX_CHANGE) =>
  Promise.race([
    new Promise(resolve => win.addEventListener(type, resolve, { once: true })),
    sleep(milliseconds),
  ]);

const isOnSameScreen = (a, b) =>
  a.screen.left == b.screen.left && a.screen.top == b.screen.top;

/**
 * Makes macOS go from a window in full screen to one on a desktop. That one can
 * already be the active window, and out of sight all the same.
 */
function leave(shown, win) {
  shown.focus();
  win.focus();
}

/**
 * When a window in full screen appears, macOS goes to the space of that window.
 * Nothing changes this before it has arrived. If another window was in front
 * before, macOS has to go back.
 */
async function stayAt(front, others) {
  for (const [i, milliseconds] of LOOK_AGAIN.slice(1).entries()) {
    await sleep(milliseconds);
    if (front.closed) {
      return;
    }
    const active = Services.focus.activeWindow;
    const shown = others.find(
      win =>
        !win.closed &&
        win.fullScreen &&
        (win == active || (!win.isFullyOccluded && isOnSameScreen(win, front)))
    );
    if (shown && [shown, front].includes(active)) {
      leave(shown, front);
    } else if (shown || i) {
      return; // Somebody has gone on, or everything is right.
    }
  }
}

/** One window, and how it was before. */
class HiddenWindow {
  #onReturn;
  #focused = null;
  #place = null;
  #desktop;
  #isOver = false;
  #isHidden = false;

  constructor(win, onReturn) {
    this.win = win;
    this.wasMinimized = win.windowState == win.STATE_MINIMIZED;
    this.#desktop = win.getWorkspaceID();
    this.#onReturn = onReturn;
    if (IS_LINUX && isLoaded(win)) {
      this.#place = [win.screenX, win.screenY];
    }
    // Text that somebody types now must not reach a page.
    this.#focused = Services.focus.getFocusedElementForWindow(win, false, {});
    Services.focus.clearFocus(win);
    this.#cover();
    for (const type of IGNORED_INPUT) {
      win.addEventListener(type, ignore, true);
    }
    for (const type of SIGNS_OF_LIFE) {
      win.addEventListener(type, this, true);
    }
    for (const type of FIRST_EVENTS) {
      win.addEventListener(type, this, true);
    }
    closePopups(win);
    // The browser asks no questions about tabs when it ends while it is locked.
    win.skipNextCanClose = true;
  }

  #cover() {
    const { style } = this.win.document.documentElement;
    style.setProperty("opacity", "0", "important");
  }

  /** Takes the window from the screen. */
  async hide() {
    const { win } = this;
    if (IS_MAC && win.windowState == win.STATE_MINIMIZED) {
      await this.#leaveDock();
    }
    if (IS_LINUX && win.document.fullscreenElement) {
      // The window would stay in full screen after the video on its page.
      const isBack = win.document.exitFullscreen();
      await Promise.race([isBack.catch(console.error), sleep(MAX_CHANGE)]);
    }
    this.takeAway();
    if (sinceChange(win) < SLOW_ANIMATION) {
      this.#lookAgain().catch(console.error);
    }
  }

  /** Because the Dock shows a picture of the page. */
  async #leaveDock() {
    const { win } = this;
    const isBack = heard("sizemodechange", win);
    win.focus(); // restore() would also change the size of a large window.
    await isBack;
    if (win.windowState == win.STATE_MINIMIZED) {
      win.restore();
      await heard("sizemodechange", win);
    }
    await sleep(LOOK_AGAIN[0]); // until it has really arrived
  }

  takeAway() {
    const { win } = this;
    if (this.#isOver || win.closed) {
      return;
    }
    if (IS_MAC && this.#isHidden && !win.isFullyOccluded) {
      // A window that was changing to full screen or back comes to the screen
      // all the same. But macOS believes that it is hidden, and does nothing.
      setVisible(win, true);
    }
    this.#isHidden = true;
    setVisible(win, false);
  }

  /**
   * Not for every window: macOS never says that one on another desktop is out
   * of sight, and takeAway() would bring people to that desktop.
   */
  async #lookAgain() {
    for (const milliseconds of LOOK_AGAIN) {
      await sleep(milliseconds);
      if (!this.win.closed && !this.win.isFullyOccluded) {
        this.takeAway();
      }
    }
  }

  handleEvent({ type, target }) {
    const { win } = this;
    if (FIRST_EVENTS.includes(type)) {
      if (target != win.document) {
        return;
      }
      this.#cover();
      setVisible(win, false);
      return;
    }
    if (IS_MAC && (!this.#isHidden || win.isFullyOccluded)) {
      return;
    }
    this.takeAway();
    this.#onReturn();
  }

  /** Brings the window back. */
  show() {
    const { win } = this;
    this.#isOver = true;
    for (const type of IGNORED_INPUT) {
      win.removeEventListener(type, ignore, true);
    }
    for (const type of [...SIGNS_OF_LIFE, ...FIRST_EVENTS]) {
      win.removeEventListener(type, this, true);
    }
    win.skipNextCanClose = false;
    win.document.documentElement.style.removeProperty("opacity");
    if (this.#place && win.windowState == win.STATE_NORMAL) {
      // On Linux, a window gets a new place when it appears, unless it asks for
      // one. A move that changes nothing doesn't count.
      const [x, y] = this.#place;
      win.moveTo(x + 1, y);
      win.moveTo(x, y);
    }
    // It would appear on the desktop that somebody looks at now. Only macOS
    // knows itself where a window in full screen belongs.
    const desktop = IS_MAC && win.fullScreen ? "" : this.#desktop;
    if (desktop) {
      win.moveToWorkspace(desktop);
    }
    setVisible(win, true);
    if (desktop) {
      win.moveToWorkspace(desktop);
    }
    if (this.#focused?.isConnected) {
      Services.focus.setFocus(this.#focused, Services.focus.FLAG_NOSCROLL);
    }
    if (this.wasMinimized && win.windowState != win.STATE_MINIMIZED) {
      win.minimize();
    }
  }
}

export class HiddenWindows {
  #hidden = new Map(); // window -> HiddenWindow
  #order = []; // the browser windows, the front one first
  #isAllowed;
  #onOpen;
  #menus = null;

  /**
   * From now on, know when windows get full screen or leave it. For macOS, this
   * is a long animation, and whatever the lock did meanwhile would go wrong.
   */
  static watch() {
    if (IS_MAC) {
      lazy.EveryWindow.registerCallback(
        ID,
        win => win.addEventListener("fullscreen", noteChange),
        win => win.removeEventListener("fullscreen", noteChange)
      );
    }
  }

  static unwatch() {
    if (IS_MAC) {
      lazy.EveryWindow.unregisterCallback(ID);
    }
  }

  /**
   * @param {object} options
   * @param {Function} options.isAllowed
   *   Whether a window belongs to the lock.
   * @param {Function} options.onOpen
   *   Called when a window has opened or come back that nobody may see.
   */
  constructor({ isAllowed, onOpen }) {
    this.#isAllowed = isAllowed;
    this.#onOpen = onOpen;
    this.#order = [...lazy.BrowserWindowTracker.orderedWindows];
    Services.ww.registerNotification(this);
    for (const win of Services.wm.getEnumerator(null)) {
      this.#add(win);
    }
    if (Services.appShell.hasHiddenWindow) {
      // Only macOS has it. It is never on the screen, but the menus of the
      // program and of its icon in the Dock use it.
      this.#menus = Services.appShell.hiddenDOMWindow.windowRoot;
      this.#menus.addEventListener("command", ignore, true);
    }
  }

  get count() {
    return this.#hidden.size;
  }

  #add(win) {
    if (!this.#isAllowed(win) && !this.#hidden.has(win)) {
      this.#hidden.set(win, new HiddenWindow(win, this.#onOpen));
    }
  }

  /**
   * What appears while macOS shows a window in full screen gets full screen as
   * well. So if there is a window on a desktop, macOS has to go there before
   * the lock window opens, and all the others appear again.
   */
  async goToDesktop() {
    if (!IS_MAC) {
      return;
    }
    const windows = Array.from(this.#hidden.values(), ({ win }) => win);
    const rest = MAX_ANIMATION - Math.min(...windows.map(sinceChange));
    if (rest > 0) {
      await sleep(rest);
    }
    const shown = windows.find(win => win.fullScreen && !win.isFullyOccluded);
    // Another screen has its own desktops, and can show one all the time.
    const others = this.#order.filter(
      win =>
        shown &&
        !win.fullScreen &&
        (win.isFullyOccluded || isOnSameScreen(win, shown))
    );
    const win =
      others.find(
        ({ windowState, STATE_MINIMIZED }) => windowState != STATE_MINIMIZED
      ) ?? others[0];
    if (win) {
      // The lock window would still open in the old space before that is gone.
      const isGone = heard("occlusionstatechange", shown, MAX_ANIMATION);
      leave(shown, win);
      await isGone;
    }
  }

  /** Takes all windows from the screen. Until then, they are only empty. */
  async hide() {
    await Promise.all(Array.from(this.#hidden.values(), win => win.hide()));
  }

  observe(win, topic) {
    if (topic == "domwindowclosed") {
      this.#hidden.delete(win);
    } else if (appWindowOf(win) && !this.#isAllowed(win) && !isModal(win)) {
      this.#add(win);
      setVisible(win, false);
      this.#onOpen();
    }
  }

  /** Shows all windows again. Returns the front one, or null. */
  show() {
    Services.ww.unregisterNotification(this);
    this.#menus?.removeEventListener("command", ignore, true);
    // What was in front comes last, so that it is in front again.
    const place = ({ win, wasMinimized }) => {
      const index = this.#order.indexOf(win);
      return index < 0 || wasMinimized ? Infinity : index;
    };
    const windows = [...this.#hidden.values()].filter(({ win }) => !win.closed);
    windows.sort((a, b) => place(b) - place(a) || 0);
    const front = windows.findLast(({ wasMinimized }) => !wasMinimized)?.win;
    const last = front ?? windows.at(-1)?.win ?? null;
    if (IS_MAC) {
      // The others need a desktop. See goToDesktop().
      windows.sort((a, b) => a.win.fullScreen - b.win.fullScreen);
    }
    this.#hidden.clear();
    for (const window of windows) {
      try {
        window.show();
      } catch (e) {
        console.error("A window can't be shown again:", e);
      }
    }
    front?.focus();
    if (IS_MAC && front) {
      const others = windows.map(({ win }) => win).filter(win => win != front);
      stayAt(front, others).catch(console.error);
    }
    return last;
  }
}
