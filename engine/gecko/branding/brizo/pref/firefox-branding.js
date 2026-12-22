/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Branding preferences. apply-branding.py appends engine/gecko/prefs/brizo-defaults.js here,
// because Gecko loads this file after firefox.js, so its values win.

pref("startup.homepage_override_url", "");
pref("startup.homepage_welcome_url", "");
pref("startup.homepage_welcome_url.additional", "");

// Mozilla's updater is not built into @APP_NAME@ (see policies/policies.json). These values only
// make sure that nothing in the interface points to a Mozilla download page.
pref("app.update.interval", 86400);
pref("app.update.promptWaitTime", 86400);
pref("app.update.url.manual", "@HOMEPAGE_URL@");
pref("app.update.url.details", "@HOMEPAGE_URL@");
pref("app.update.checkInstallTime.days", 63);
pref("app.update.badgeWaitTime", 0);
pref("app.releaseNotesURL.aboutDialog", "@HOMEPAGE_URL@/blob/main/CHANGELOG.md");

// "Submit Feedback" in the About window. Problems with @APP_NAME@ are not Mozilla's to solve.
pref("app.feedback.baseURL", "@SUPPORT_URL@");

// Keep the warning that protects people from pasting scam code into the web console.
pref("devtools.selfxss.count", 0);
