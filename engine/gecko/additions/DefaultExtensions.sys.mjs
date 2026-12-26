/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The extensions that a new profile starts with. Today that is uBlock Origin,
 * from Mozilla's add-on site and with Mozilla's signature: the same file that
 * everybody gets there.
 *
 * Each one is installed once per profile. From then on it belongs to the user,
 * who can switch it off or remove it, and it does not come back. This is not an
 * administrator's policy, so the browser does not say that it is managed.
 */

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  AddonManager: "resource://gre/modules/AddonManager.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const EXTENSIONS = {
  "uBlock0@raymondhill.net":
    "https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi",
};

// The ids that this profile got, or already had, separated by commas.
const DONE_PREF = "browser.defaultExtensions.installed";

// Without a connection, the next tries come after so many minutes. After the
// last one, the browser tries again when it starts the next time.
const RETRY_MINUTES = [1, 5, 15, 60];

export const DefaultExtensions = {
  /** Called when the first window is on the screen. */
  async init() {
    if (!Services.appinfo.inSafeMode) {
      await Promise.all(
        Object.entries(EXTENSIONS).map(([id, url]) => this.ensure(id, url))
      );
    }
  },

  get done() {
    return Services.prefs
      .getStringPref(DONE_PREF, "")
      .split(",")
      .filter(id => id);
  },

  async ensure(id, url, tries = 0) {
    if (this.done.includes(id)) {
      return;
    }
    try {
      // A profile from an earlier version, or one whose user was faster.
      if (!(await lazy.AddonManager.getAddonByID(id))) {
        // The administrator of an organization has the last word.
        if (!Services.policies.mayInstallAddon({ id, type: "extension" })) {
          return;
        }
        await this.install(id, url);
      }
    } catch (error) {
      if (tries < RETRY_MINUTES.length) {
        lazy.setTimeout(
          () => this.ensure(id, url, tries + 1),
          RETRY_MINUTES[tries] * 60 * 1000
        );
      }
      return;
    }
    Services.prefs.setStringPref(DONE_PREF, [...this.done, id].join(","));
  },

  /** Resolves when the extension runs, and rejects if it could not be installed. */
  async install(id, url) {
    const install = await lazy.AddonManager.getInstallForURL(url, {
      id,
      type: "extension",
      telemetryInfo: { source: "distribution" },
    });
    if (!install) {
      throw new Error("the add-on manager does not install anything");
    }
    install.addListener({
      // The add-on manager refuses files without a signature by itself. This
      // also holds if somebody has switched that off for their own experiments.
      onDownloadEnded({ addon }) {
        if (addon?.signedState !== lazy.AddonManager.SIGNEDSTATE_SIGNED) {
          install.cancel();
        }
      },
    });
    await install.install();
  },
};
