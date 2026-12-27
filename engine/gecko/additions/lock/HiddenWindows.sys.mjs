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

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  AppConstants: "resource://gre/modules/AppConstants.sys.mjs",
  BrowserWindowTracker: "resource:///modules/BrowserWindowTracker.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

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
const SIGNS_OF_LIFE = ["activate", "sizemodechange"];
const FIRST_EVENTS = ["DOMContentLoaded", "load"]; // of a new window
const MAX_CHANGE = 3000; // milliseconds that leaving the full screen may take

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

function closePopups(win) {
  for (const popup of win.document.querySelectorAll("panel, menupopup")) {
    if (popup.state != "closed") {
      popup.hidePopup(true);
    }
  }
}

/** Waits until a window has another size, at most for a moment. */
function changed(win) {
  return new Promise(resolve => {
    win.addEventListener("sizemodechange", resolve, { once: true });
    lazy.setTimeout(resolve, MAX_CHANGE);
  });
}

/** One window, and how it was before. */
class HiddenWindow {
  wasFullScreen = false;
  wasMinimized = false;
  #onReturn;
  #focused = null;
  #place = null;
  #isOver = false;

  constructor(win, onReturn) {
    this.win = win;
    this.#onReturn = onReturn;
    if (lazy.AppConstants.platform == "linux" && isLoaded(win)) {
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
    this.wasMinimized = win.windowState == win.STATE_MINIMIZED;
    if (lazy.AppConstants.platform == "macosx") {
      // These have a place of their own that stays when the window is hidden:
      // a space, and a picture of the content in the Dock.
      if (win.fullScreen) {
        this.wasFullScreen = !win.document.fullscreenElement;
        const isOver = changed(win);
        win.fullScreen = false;
        await isOver;
      } else if (this.wasMinimized) {
        const isOver = changed(win);
        win.restore();
        await isOver;
      }
    }
    if (!this.#isOver && !win.closed) {
      setVisible(win, false);
    }
  }

  handleEvent({ type, target }) {
    const { win } = this;
    if (FIRST_EVENTS.includes(type)) {
      if (target != win.document) {
        return;
      }
      this.#cover();
    }
    setVisible(win, false);
    if (SIGNS_OF_LIFE.includes(type)) {
      this.#onReturn();
    }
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
    setVisible(win, true);
    if (this.#focused?.isConnected) {
      Services.focus.setFocus(this.#focused, Services.focus.FLAG_NOSCROLL);
    }
  }

  /** Minimizes it again, or brings it to full screen, and waits for that. */
  async changeBack() {
    const { win } = this;
    if (this.wasFullScreen) {
      const isOver = changed(win);
      win.fullScreen = true;
      await isOver;
    } else if (this.wasMinimized && win.windowState != win.STATE_MINIMIZED) {
      win.minimize();
    }
  }
}

export class HiddenWindows {
  #hidden = new Map(); // window -> HiddenWindow
  #order = []; // the browser windows, the front one first
  #isAllowed;
  #onOpen;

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
  }

  get count() {
    return this.#hidden.size;
  }

  #add(win) {
    if (!this.#isAllowed(win) && !this.#hidden.has(win)) {
      this.#hidden.set(win, new HiddenWindow(win, this.#onOpen));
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
    // What was in front comes last, so that it is in front again.
    const place = win => {
      const index = this.#order.indexOf(win);
      return index < 0 ? Infinity : index;
    };
    const windows = [...this.#hidden.values()].filter(({ win }) => !win.closed);
    windows.sort((a, b) => place(b.win) - place(a.win) || 0);
    this.#hidden.clear();
    for (const window of windows) {
      try {
        window.show();
      } catch (e) {
        console.error("A window can't be shown again:", e);
      }
    }
    const front = windows.findLast(({ wasMinimized }) => !wasMinimized);
    this.#changeBack(windows, front).catch(console.error);
    return (front ?? windows.at(-1))?.win ?? null;
  }

  /**
   * Only after all windows are there: what appears while macOS shows a window
   * in full screen becomes full screen as well.
   */
  async #changeBack(windows, front) {
    const changes = windows.map(window => window.changeBack());
    front?.win.focus();
    await Promise.all(changes);
    if (windows.some(window => window.wasFullScreen && window != front)) {
      front?.win.focus(); // macOS goes to a window that becomes full screen.
    }
  }
}
