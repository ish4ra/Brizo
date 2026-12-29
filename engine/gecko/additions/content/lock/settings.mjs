/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** Settings, "Privacy and security": the PIN lock of this profile. */

import { Preferences } from "chrome://global/content/preferences/Preferences.mjs";
import { SettingGroupManager } from "chrome://browser/content/preferences/config/SettingGroupManager.mjs";
import { HELP } from "chrome://browser/content/additions/lock/common.mjs";

const { CHANGED, ProfileLock } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/ProfileLock.sys.mjs"
);
const { IDLE_MINUTES } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/IdleLock.sys.mjs"
);

const { ShortcutUtils } = ChromeUtils.importESModule(
  "resource://gre/modules/ShortcutUtils.sys.mjs"
);

const DIALOG = "chrome://browser/content/additions/lock/pin.xhtml";
const ICON = "chrome://browser/content/additions/icons/lock.svg";
const MINUTES = [5, 15, 30];

/** `task` is "set", "change" or "remove". */
const openDialog = task =>
  window.gSubDialog.open(DIALOG, { features: "resizable=no" }, task);

/** The keys that lock the profile, as the menus show them. */
function getKeys() {
  const { document } = window.browsingContext.topChromeWindow;
  const key = document.getElementById("key_lockProfile");
  return key ? ShortcutUtils.prettifyShortcut(key) : "";
}

/** For the buttons inside of a box. The box itself does nothing. */
const onButton = action => event => {
  if (event.target.localName == "moz-button") {
    action();
  }
};

/** Adds a setting that is only there with a PIN, or only without one. */
function addSetting(id, isForSet, more = {}) {
  Preferences.addSetting({
    id,
    setup(emitChange) {
      Services.obs.addObserver(emitChange, CHANGED);
      return () => Services.obs.removeObserver(emitChange, CHANGED);
    },
    visible: () => ProfileLock.isSet == isForSet,
    ...more,
  });
}

Preferences.addAll([{ id: IDLE_MINUTES, type: "int" }]);
addSetting("pinLockOff", false);
addSetting("pinLockNone", false, {
  onUserClick: onButton(() => openDialog("set")),
});
addSetting("pinLockOn", true);
addSetting("pinLockState", true, {
  onUserClick: onButton(() => ProfileLock.lock()),
  getControlConfig: config => ({ ...config, l10nArgs: { keys: getKeys() } }),
});
addSetting("pinLockChange", true, { onUserClick: () => openDialog("change") });
addSetting("pinLockRemove", true, { onUserClick: () => openDialog("remove") });
addSetting("pinLockIdle", true, {
  pref: IDLE_MINUTES,
  get: value => String(value ?? 0),
  set: value => Number(value),
});
Preferences.addSetting({ id: "pinLockForgot" });

const makeBox = (id, l10nId, buttonId, attributes) => ({
  id,
  l10nId,
  control: "moz-box-item",
  controlAttrs: { iconsrc: ICON },
  options: [
    {
      control: "moz-button",
      l10nId: buttonId,
      slot: "actions",
      controlAttrs: attributes,
    },
  ],
});

SettingGroupManager.registerGroups({
  pinLock: {
    l10nId: "pin-lock-group",
    headingLevel: 2,
    items: [
      {
        id: "pinLockOff",
        control: "moz-box-group",
        items: [
          makeBox("pinLockNone", "pin-lock-none", "pin-lock-set", {
            type: "primary",
          }),
        ],
      },
      {
        id: "pinLockOn",
        control: "moz-box-group",
        items: [
          makeBox("pinLockState", "pin-lock-on", "pin-lock-now"),
          {
            id: "pinLockChange",
            control: "moz-box-button",
            l10nId: "pin-lock-change",
          },
          {
            id: "pinLockRemove",
            control: "moz-box-button",
            l10nId: "pin-lock-remove",
          },
        ],
      },
      {
        id: "pinLockIdle",
        control: "moz-select",
        l10nId: "pin-lock-idle",
        options: [
          { value: "0", l10nId: "pin-lock-idle-never" },
          ...MINUTES.map(minutes => ({
            value: String(minutes),
            l10nId: "pin-lock-idle-minutes",
            l10nArgs: { minutes },
          })),
        ],
      },
      {
        id: "pinLockForgot",
        control: "moz-box-link",
        l10nId: "pin-lock-forgot",
        controlAttrs: { href: HELP },
      },
    ],
  },
});
