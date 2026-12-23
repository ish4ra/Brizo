/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Branding preferences. apply-branding.py appends engine/gecko/prefs/brizo-defaults.js here,
// because Gecko loads this file after firefox.js, so its values win.

pref("startup.homepage_override_url", "");
pref("startup.homepage_welcome_url", "");
pref("startup.homepage_welcome_url.additional", "");

// A browser with an update channel looks for a new version twice a day (engine/gecko/updates.py).
// The badge on the menu button appears at once, a reminder to restart after a day. The addresses
// are for downloading by hand, so nothing in the interface points to a Mozilla download page.
pref("app.update.interval", 43200);
pref("app.update.promptWaitTime", 86400);
pref("app.update.url.manual", "@REPOSITORY_URL@/releases");
pref("app.update.url.details", "@REPOSITORY_URL@/releases");
pref("app.update.checkInstallTime.days", 63);
pref("app.update.badgeWaitTime", 0);
pref("app.releaseNotesURL.aboutDialog", "@HOMEPAGE_URL@/blob/main/CHANGELOG.md");

// "Submit Feedback" in the About window. Problems with @APP_NAME@ are not Mozilla's to solve.
pref("app.feedback.baseURL", "@SUPPORT_URL@");

// Keep the warning that protects people from pasting scam code into the web console.
pref("devtools.selfxss.count", 0);
