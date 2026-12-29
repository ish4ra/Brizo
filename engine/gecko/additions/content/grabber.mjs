/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** Settings: the pane of the Media Grabber. */

import { Preferences } from "chrome://global/content/preferences/Preferences.mjs";
import { SettingGroupManager } from "chrome://browser/content/preferences/config/SettingGroupManager.mjs";

const { MediaHost } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/media/MediaHost.sys.mjs"
);

const ICONS = "chrome://browser/content/additions/icons/";

let hasExtra = false; // yt-dlp, and the programs that it needs

Preferences.addAll([{ id: "browser.mediagrabber.enabled", type: "bool" }]);
Preferences.addSetting({
  id: "grabberEnabled",
  pref: "browser.mediagrabber.enabled",
});
Preferences.addSetting({ id: "grabberFacts" });
Preferences.addSetting({
  id: "grabberExtra",
  setup(emitChange) {
    // Only people who have it need to know. Nobody has to install it.
    MediaHost.check({ again: true }).then(({ savesPages }) => {
      hasExtra = savesPages;
      emitChange();
    }, console.error);
  },
  visible: () => hasExtra,
});

const makeRow = (l10nId, icon, options) => ({
  l10nId,
  control: "moz-box-item",
  controlAttrs: { iconsrc: `${ICONS}${icon}.svg`, layout: "medium-icon" },
  options,
});

SettingGroupManager.registerGroups({
  grabberMain: {
    l10nId: "grabber-main",
    headingLevel: 2,
    items: [{ id: "grabberEnabled", l10nId: "grabber-enabled" }],
  },
  grabberFacts: {
    l10nId: "grabber-facts",
    headingLevel: 2,
    items: [
      {
        id: "grabberFacts",
        control: "moz-box-group",
        controlAttrs: { class: "grabber-facts" },
        options: [
          makeRow("grabber-fact-session", "account"),
          makeRow("grabber-fact-lists", "computer"),
          makeRow("grabber-fact-drm", "lock"),
        ],
      },
    ],
  },
  grabberExtra: {
    l10nId: "grabber-extra",
    headingLevel: 2,
    items: [
      {
        id: "grabberExtra",
        control: "moz-box-group",
        controlAttrs: { class: "grabber-facts" },
        options: [
          makeRow("grabber-program-yt-dlp", "package", [
            {
              control: "span",
              l10nId: "grabber-installed",
              controlAttrs: { slot: "actions", class: "grabber-state" },
            },
          ]),
        ],
      },
    ],
  },
});
