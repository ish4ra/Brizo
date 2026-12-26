/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** Settings: the pane of the Media Grabber, with the programs that it can use. */

import { Preferences } from "chrome://global/content/preferences/Preferences.mjs";
import { SettingGroupManager } from "chrome://browser/content/preferences/config/SettingGroupManager.mjs";

const { AppConstants } = ChromeUtils.importESModule(
  "resource://gre/modules/AppConstants.sys.mjs"
);
const { MediaHost } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/media/MediaHost.sys.mjs"
);

const PROGRAMS = ["yt-dlp", "ffmpeg", "aria2c", "python"];
/**
 * What installs all four with the usual package manager of the system. On
 * Windows, yt-dlp brings FFmpeg with it.
 */
const INSTALL = {
  macosx: "brew install yt-dlp ffmpeg aria2 python",
  win: "winget install yt-dlp.yt-dlp aria2.aria2 Python.Python.3.14",
  linux: "sudo apt install yt-dlp ffmpeg aria2 python3",
};
/** yt-dlp has to follow the websites. On Linux, packages follow the system. */
const UPDATE = {
  macosx: "brew upgrade yt-dlp",
  win: "winget upgrade yt-dlp.yt-dlp",
};

let state = null; // what MediaHost.check() has found
let emitChange = () => {};

async function check(options) {
  state = null;
  emitChange();
  state = await MediaHost.check(options);
  emitChange();
}

const isInstalled = name =>
  !!(name == "python" ? state.python : state.tools[name]);

/** The command that is useful now: {text, command}, or null. */
function getCommand() {
  const { platform } = AppConstants;
  if (!state) {
    return null;
  }
  if (!PROGRAMS.every(isInstalled)) {
    return { text: `grabber-install-${platform}`, command: INSTALL[platform] };
  }
  return platform in UPDATE
    ? { text: `grabber-update-${platform}`, command: UPDATE[platform] }
    : null;
}

Preferences.addAll([{ id: "browser.mediagrabber.enabled", type: "bool" }]);
Preferences.addSetting({
  id: "grabberEnabled",
  pref: "browser.mediagrabber.enabled",
});
Preferences.addSetting({
  id: "grabberPrograms",
  setup(emit) {
    emitChange = emit;
    check({ again: true });
    return () => {
      emitChange = () => {};
    };
  },
  getControlConfig: config => ({
    ...config,
    options: PROGRAMS.map(name => ({
      key: name,
      control: "moz-box-item",
      l10nId: `grabber-program-${name}`,
      options: [
        {
          control: "span",
          l10nId: !state
            ? "grabber-checking"
            : isInstalled(name)
              ? "grabber-installed"
              : "grabber-missing",
          controlAttrs: {
            slot: "actions",
            class:
              state && isInstalled(name) ? "grabber-state ok" : "grabber-state",
          },
        },
      ],
    })),
  }),
});
Preferences.addSetting({
  id: "grabberCommand",
  deps: ["grabberPrograms"],
  visible: () => !!getCommand(),
  getControlConfig(config) {
    const { text, command } = getCommand() ?? {};
    return {
      ...config,
      options: command && [
        { control: "p", l10nId: text },
        {
          control: "div",
          controlAttrs: { class: "grabber-command" },
          options: [
            { control: "code", controlAttrs: { ".textContent": command } },
            { control: "moz-button", l10nId: "grabber-copy" },
          ],
        },
      ],
    };
  },
  onUserClick() {
    Cc["@mozilla.org/widget/clipboardhelper;1"]
      .getService(Ci.nsIClipboardHelper)
      .copyString(getCommand().command);
  },
});
Preferences.addSetting({
  id: "grabberCheck",
  onUserClick: () => check({ again: true }),
});

SettingGroupManager.registerGroups({
  grabberMain: {
    l10nId: "grabber-main",
    headingLevel: 2,
    items: [{ id: "grabberEnabled", l10nId: "grabber-enabled" }],
  },
  grabberHelpers: {
    l10nId: "grabber-helpers",
    headingLevel: 2,
    items: [
      { id: "grabberPrograms", control: "moz-box-group" },
      { id: "grabberCommand", control: "div" },
      { id: "grabberCheck", l10nId: "grabber-check", control: "moz-button" },
    ],
  },
});
