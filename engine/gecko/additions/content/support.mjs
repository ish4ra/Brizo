/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Settings: the pane with the ways to support the project. The browser never
 * asks for money by itself, so this pane is the only place that mentions it.
 */

import { Preferences } from "chrome://global/content/preferences/Preferences.mjs";
import { SettingGroupManager } from "chrome://browser/content/preferences/config/SettingGroupManager.mjs";

const ICONS = "chrome://browser/content/additions/icons/";

const make = (control, className, options, others = {}) => ({
  control,
  controlAttrs: { class: className, ...others },
  options,
});

const makeText = (control, className, l10nId) => ({
  ...make(control, className),
  l10nId,
});

const makeImage = src => make("img", "", undefined, { src, alt: "" });

/** A card that opens a website in a new tab. */
const makeLink = ({ l10nId, details, action, icon, href }) =>
  make(
    "a",
    "support-card",
    [
      make("span", "support-sign", [makeImage(`${ICONS}${icon}.svg`)]),
      make("span", "support-text", [
        makeText("span", "support-name", l10nId),
        makeText("span", "support-details", details),
      ]),
      make("span", "support-action", [
        makeText("span", "", action),
        makeImage("chrome://global/skin/icons/open-in-new.svg"),
      ]),
    ],
    { href, target: "_blank" }
  );

for (const id of ["supportIntro", "supportStar", "supportFunds"]) {
  Preferences.addSetting({ id });
}

SettingGroupManager.registerGroups({
  supportIntro: {
    card: "never",
    items: [
      {
        id: "supportIntro",
        ...make("div", "support-intro", [
          makeImage("chrome://branding/content/about-logo.svg"),
          make("div", "support-text", [
            makeText("h2", "support-thanks", "support-thanks"),
            makeText("p", "support-details", "support-voluntary"),
          ]),
        ]),
      },
      {
        id: "supportStar",
        ...make("div", "support-star", [
          makeLink({
            l10nId: "support-github-star",
            details: "support-github-star-details",
            action: "support-open-github",
            icon: "star",
            href: "@REPOSITORY_URL@",
          }),
        ]),
      },
    ],
  },
  supportFunds: {
    l10nId: "support-funds",
    headingLevel: 2,
    card: "never",
    items: [
      {
        id: "supportFunds",
        ...make("div", "support-funds", [
          makeLink({
            l10nId: "support-github-sponsors",
            details: "support-github-sponsors-details",
            action: "support-open-sponsors",
            icon: "heart-24",
            href: "@GITHUB_SPONSORS_URL@",
          }),
          makeLink({
            l10nId: "support-patreon",
            details: "support-patreon-details",
            action: "support-open-patreon",
            icon: "calendar",
            href: "@PATREON_URL@",
          }),
          makeLink({
            l10nId: "support-kofi",
            details: "support-kofi-details",
            action: "support-open-kofi",
            icon: "cup",
            href: "@KOFI_URL@",
          }),
        ]),
      },
    ],
  },
});
