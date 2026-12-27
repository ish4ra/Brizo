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
// What the menus of macOS may still do
const QUIT = ["cmd_quitApplication", "menu_FileQuitItem"];
const MAX_CHANGE = 3000; // milliseconds until a window has moved
const LOOK_AGAIN = [300, 700, 1000, 1500]; // milliseconds between two looks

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
  event.preventDefault();
  event.stopImmediatePropagation();
}

/** The menus of the program and of its icon in the Dock. */
function ignoreMenu(event) {
  if (!QUIT.includes(event.target.id)) {
    ignore(event);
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

/** Waits for an event, at most for a moment. */
const heard = (win, type) =>
  Promise.race([
    new Promise(resolve => win.addEventListener(type, resolve, { once: true })),
    sleep(MAX_CHANGE),
  ]);

/** Whether macOS shows a window in full screen now, in a space of its own. */
const isFullScreenShown = ({ win }) => win.fullScreen && !win.isFullyOccluded;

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
    if (IS_MAC) {
      this.#lookAgain().catch(console.error);
    }
  }

  /** Because the Dock shows a picture of the page. */
  async #leaveDock() {
    const { win } = this;
    const isBack = heard(win, "sizemodechange");
    win.focus(); // restore() would also change the size of a large window.
    await isBack;
    if (win.windowState == win.STATE_MINIMIZED) {
      win.restore();
      await heard(win, "sizemodechange");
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
    // It would appear on the desktop that somebody looks at now.
    if (this.#desktop) {
      win.moveToWorkspace(this.#desktop);
    }
    setVisible(win, true);
    if (this.#desktop) {
      win.moveToWorkspace(this.#desktop);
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
      // Only macOS has it. It is never on the screen, but the menus use it.
      this.#menus = Services.appShell.hiddenDOMWindow.windowRoot;
      this.#menus.addEventListener("command", ignoreMenu, true);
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
    if (!IS_MAC || ![...this.#hidden.values()].some(isFullScreenShown)) {
      return;
    }
    const others = this.#order.filter(win => !win.fullScreen);
    const win =
      others.find(
        ({ windowState, STATE_MINIMIZED }) => windowState != STATE_MINIMIZED
      ) ?? others[0];
    if (win) {
      const isThere = heard(win, "occlusionstatechange");
      win.focus();
      await isThere;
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
    this.#menus?.removeEventListener("command", ignoreMenu, true);
    // What was in front comes last, so that it is in front again.
    const place = ({ win, wasMinimized }) => {
      const index = this.#order.indexOf(win);
      return index < 0 || wasMinimized ? Infinity : index;
    };
    const windows = [...this.#hidden.values()].filter(({ win }) => !win.closed);
    windows.sort((a, b) => place(b) - place(a) || 0);
    this.#hidden.clear();
    for (const window of windows) {
      try {
        window.show();
      } catch (e) {
        console.error("A window can't be shown again:", e);
      }
    }
    const front = windows.findLast(({ wasMinimized }) => !wasMinimized);
    front?.win.focus();
    return (front ?? windows.at(-1))?.win ?? null;
  }
}
