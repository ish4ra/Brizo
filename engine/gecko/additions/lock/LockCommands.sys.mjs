/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The command that locks the profile: in the File menu, in the application menu
 * and on the keyboard. It is only there while the profile has a PIN.
 */

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  EveryWindow: "resource:///modules/EveryWindow.sys.mjs",
  PanelMultiView:
    "moz-src:///browser/components/customizableui/PanelMultiView.sys.mjs",
});

const ID = "profile-lock";
const KEY = "key_lockProfile";

/** Adds the command to a window, and returns what it has added. */
function addTo({ document }, lock) {
  const make = (name, attributes = {}) => {
    const element = document.createXULElement(name);
    for (const [key, value] of Object.entries(attributes)) {
      element.setAttribute(key, value);
    }
    return element;
  };
  const makeCommand = (name, attributes) => {
    const element = make(name, attributes);
    element.addEventListener("command", lock);
    return element;
  };

  const keys = make("keyset", { id: "profile-lock-keyset" });
  keys.append(
    makeCommand("key", { id: KEY, key: "L", modifiers: "accel,shift" })
  );
  document.documentElement.append(keys);

  const menuItem = makeCommand("menuitem", {
    id: "menu_lockProfile",
    key: KEY,
    "data-l10n-id": "lock-menu-item",
  });
  document.getElementById("menu_FileQuitItem").before(menuItem);

  const button = makeCommand("toolbarbutton", {
    id: "appMenu-lock-button",
    class: "subviewbutton",
    key: KEY,
    "data-l10n-id": "lock-app-menu-item",
  });
  const quit = lazy.PanelMultiView.getViewNode(
    document,
    "appMenu-quit-button2"
  );
  if (quit) {
    quit.before(button);
    return [keys, menuItem, button];
  }
  // macOS has "Quit" in another menu.
  const separator = make("toolbarseparator");
  lazy.PanelMultiView.getViewNode(document, "appMenu-mainView")
    .querySelector(".panel-subview-body")
    .append(separator, button);
  return [keys, menuItem, separator, button];
}

export const LockCommands = {
  _added: new Map(), // window -> elements

  add(lock) {
    lazy.EveryWindow.registerCallback(
      ID,
      win => this._added.set(win, addTo(win, lock)),
      win => {
        this._added.get(win)?.forEach(element => element.remove());
        this._added.delete(win);
      }
    );
  },

  remove() {
    lazy.EveryWindow.unregisterCallback(ID);
  },
};
