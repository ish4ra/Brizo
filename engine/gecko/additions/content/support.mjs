/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Settings: the pane with the ways to support the project. The browser never
 * asks for money by itself, so this pane is the only place that mentions it.
 */

import { Preferences } from "chrome://global/content/preferences/Preferences.mjs";
import { SettingGroupManager } from "chrome://browser/content/preferences/config/SettingGroupManager.mjs";

const LINKS = [
  {
    l10nId: "donate-patreon",
    icon: "chrome://browser/skin/calendar-24.svg",
    href: "@PATREON_URL@",
  },
  {
    l10nId: "donate-kofi",
    icon: "chrome://browser/content/additions/icons/cup.svg",
    href: "@KOFI_URL@",
  },
  {
    l10nId: "donate-github",
    icon: "chrome://browser/content/additions/icons/heart.svg",
    href: "@GITHUB_SPONSORS_URL@",
  },
];

Preferences.addSetting({ id: "donateIntro" });
Preferences.addSetting({ id: "donateLinks" });

SettingGroupManager.registerGroups({
  donateIntro: {
    card: "never",
    items: [
      {
        id: "donateIntro",
        control: "moz-card",
        controlAttrs: { class: "donate-intro" },
        options: [
          {
            control: "div",
            options: [
              {
                control: "img",
                controlAttrs: {
                  src: "chrome://branding/content/about-logo.svg",
                  alt: "",
                },
              },
              {
                control: "div",
                options: [
                  { control: "p", l10nId: "donate-intro" },
                  { control: "p", l10nId: "donate-voluntary" },
                ],
              },
            ],
          },
        ],
      },
    ],
  },
  donateLinks: {
    l10nId: "donate-links",
    headingLevel: 2,
    items: [
      {
        id: "donateLinks",
        control: "moz-box-group",
        controlAttrs: { class: "donate-links" },
        options: LINKS.map(({ l10nId, icon, href }) => ({
          control: "moz-box-link",
          l10nId,
          controlAttrs: { iconsrc: icon, layout: "large-icon", href },
        })),
      },
    ],
  },
});
