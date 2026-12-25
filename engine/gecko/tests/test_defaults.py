import json
import os
import re
import unittest

import mock_firefox as mock

# Settings that Brizo must never touch, whatever the reason (CLAUDE.md, section 2).
PROTECTED = re.compile(r"xpinstall\.|extensions\.(langpacks\.)?signatures|sandbox|fission|"
                       r"security\.|safebrowsing|dom\.ipc|site.?isolation|app\.update\.(disabledForTesting|url)|"
                       r"extensions\.blocklist|extensions\.webextensions\.(base-)?content-security-policy", re.I)


class Defaults(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(mock.GECKO, "prefs", "brizo-defaults.js"), encoding="utf-8") as f:
            self.lines = [line.rstrip("\n") for line in f]
        self.prefs, self.locked = {}, set()
        for line in self.lines:
            if line and not line.startswith("//"):
                match = re.fullmatch(r'pref\("([a-zA-Z0-9._-]+)", (true|false|\d+|"[^"\\]*")(, locked)?\);', line)
                self.assertTrue(match, f"not a plain default preference: {line}")
                name, value, locked = match.groups()
                self.assertNotIn(name, self.prefs, "set twice")
                self.prefs[name] = json.loads(value)
                if locked:
                    self.locked.add(name)


class Preferences(Defaults):
    def test_values_the_owner_asked_for(self):
        for name, value in {
                "datareporting.healthreport.uploadEnabled": False, "toolkit.telemetry.enabled": False,
                "toolkit.telemetry.unified": False, "privacy.globalprivacycontrol.enabled": True,
                "browser.tabs.unloadOnLowMemory": True, "browser.aboutwelcome.enabled": False,
                "browser.toolbars.bookmarks.visibility": "never"}.items():
            self.assertEqual(self.prefs[name], value, name)

    def test_developer_settings_of_private_builds_are_off(self):
        for name in ("devtools.chrome.enabled", "devtools.debugger.remote-enabled", "devtools.console.stdout.chrome",
                     "browser.dom.window.dump.enabled"):
            self.assertIs(self.prefs[name], False, name)

    def test_a_real_firefox_keeps_the_note_of_its_uninstaller(self):
        self.assertIs(self.prefs["browser.disableResetPrompt"], True)

    def test_nothing_of_the_desktop_shows_through_the_window_frame(self):
        for name in ("widget.windows.mica", "browser.theme.native-theme",
                     "browser.theme.windows.accent-color-in-tabs.enabled"):
            self.assertIs(self.prefs[name], False, name)

    def test_websites_keep_their_own_light_or_dark_choice(self):
        self.assertFalse([name for name in self.prefs if "prefers-color-scheme" in name or "resistFingerprinting" in name])

    def test_mozillas_update_server_is_never_asked(self):
        """aus5.mozilla.org. The updates of the browser itself are in test_apply_branding.py."""
        self.assertIs(self.prefs["extensions.systemAddon.update.enabled"], False)
        self.assertEqual(self.prefs["media.gmp-manager.url"], "")
        self.assertNotIn("media.gmp-manager.allowLocalSources", self.prefs)  # Firefox's own list has to stay

    def test_security_settings_are_left_alone(self):
        self.assertEqual([name for name in self.prefs if PROTECTED.search(name)], [])

    def test_strict_tracking_protection_comes_from_the_patch(self):
        self.assertNotIn("browser.contentblocking.category", self.prefs)  # would have no effect
        with open(os.path.join(mock.GECKO, "patches", "0001-default-to-strict-tracking-protection.patch"), encoding="utf-8") as f:
            self.assertIn('+      Services.prefs.setStringPref(this.PREF_CB_CATEGORY, "strict");', f.read())


class WithoutPolicies(Defaults):
    """0.1.0-beta.1 had an administrator's policies.json, and so Firefox told every user that an organization
    manages the browser. Everything that the file did has to be somewhere else, and stay there."""

    def test_no_telemetry_and_no_studies(self):  # DisableTelemetry, DisableFirefoxStudies
        for name in ("datareporting.policy.dataSubmissionEnabled", "datareporting.healthreport.uploadEnabled",
                     "datareporting.usage.uploadEnabled", "toolkit.telemetry.archive.enabled", "app.normandy.enabled",
                     "app.shield.optoutstudies.enabled", "nimbus.rollouts.enabled", "extensions.systemAddon.update.enabled"):
            self.assertIs(self.prefs[name], False, name)
            self.assertIn(name, self.locked)

    def test_nothing_else_is_locked(self):
        """Everything else is the user's choice."""
        self.assertEqual({name for name in self.locked if not name.startswith(
            ("datareporting.", "toolkit.telemetry.", "app.normandy.", "app.shield.", "nimbus.", "extensions.systemAddon."))},
            {"browser.ipProtection.enabled"})  # Mozilla's own service, which needs Mozilla's account

    def test_no_sponsored_content(self):  # FirefoxHome, DisablePocket, FirefoxSuggest
        start = "browser.newtabpage.activity-stream."
        for name in (start + "showSponsored", start + "showSponsoredTopSites", start + "feeds.section.topstories",
                     start + "feeds.section.highlights", start + "showWeather", "browser.urlbar.quicksuggest.online.enabled",
                     "browser.topsites.contile.enabled"):
            self.assertIs(self.prefs[name], False, name)
        self.assertEqual(self.prefs[start + "default.sites"], "")

    def test_no_messages_of_mozilla(self):  # UserMessaging, OverrideFirstRunPage, OverridePostUpdatePage
        start = "browser.newtabpage.activity-stream.asrouter.providers."
        self.assertEqual({name.removeprefix(start): value for name, value in self.prefs.items() if name.startswith(start)},
                         dict.fromkeys(("cfr", "message-groups", "messaging-experiments", "onboarding"), "null"))
        for name in ("startup.homepage_welcome_url", "startup.homepage_override_url"):
            self.assertEqual(self.prefs[name], "", name)
        self.assertIs(self.prefs["browser.preferences.moreFromMozilla"], False)

    def test_features_that_nobody_gets(self):
        """Firefox asks isAllowed() for them. The name of a feature must be spelled as Firefox spells it."""
        with open(os.path.join(mock.GECKO, "patches", "0008-leave-out-features-without-a-policy.patch"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("+    return !LEFT_OUT.has(feature) && !(feature in DisallowedFeatures);\n", text)
        self.assertEqual(re.findall(r'^\+  "(\w+)",$', text, re.M),
                         ["FirefoxLabs", "defaultBookmarks", "feedbackCommands", "urlbarinterventions"])

    def test_suggestions_stay_off_in_every_country(self):
        with open(os.path.join(mock.GECKO, "patches", "0007-do-not-switch-on-firefox-suggest-by-country.patch"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('+  "suggest.quicksuggest.all": {},\n', text)
        self.assertEqual(text.count("-    defaultValues: {\n"), 2)

    def test_ublock_origin_is_the_signed_official_package_and_stays_optional(self):  # ExtensionSettings
        with open(os.path.join(mock.GECKO, "additions", "DefaultExtensions.sys.mjs"), encoding="utf-8") as f:
            code = f.read()
        self.assertEqual(re.findall(r'^  "(\S+@\S+)":\n    "(\S+)",$', code, re.M), [
            ("uBlock0@raymondhill.net", "https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi")])
        # Installed like any other add-on: with its signature, once, and not against an administrator's will.
        for part in ("getInstallForURL(", "!== lazy.AddonManager.SIGNEDSTATE_SIGNED", "mayInstallAddon({ id,", "this.done.includes(id)"):
            self.assertIn(part, code)
        self.assertFalse(PROTECTED.search(code))
        self.assertNotIn("installTemporaryAddon", code)


if __name__ == "__main__":
    unittest.main()
