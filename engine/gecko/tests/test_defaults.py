import json
import os
import re
import unittest

import mock_firefox as mock

# Settings that Brizo must never touch, whatever the reason (CLAUDE.md, section 2).
PROTECTED = re.compile(r"xpinstall\.|extensions\.(langpacks\.)?signatures|sandbox|fission|"
                       r"security\.|safebrowsing|dom\.ipc|site.?isolation|app\.update\.(disabledForTesting|url)|"
                       r"extensions\.blocklist|extensions\.webextensions\.(base-)?content-security-policy", re.I)


class Preferences(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(mock.GECKO, "prefs", "brizo-defaults.js"), encoding="utf-8") as f:
            self.lines = [line.rstrip("\n") for line in f]
        self.prefs = {}
        for line in self.lines:
            if line and not line.startswith("//"):
                match = re.fullmatch(r'pref\("([a-zA-Z0-9._-]+)", (true|false|\d+|"[^"\\]*")\);', line)
                self.assertTrue(match, f"not a plain default preference: {line}")
                self.assertNotIn(match.group(1), self.prefs, "set twice")
                self.prefs[match.group(1)] = json.loads(match.group(2))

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


class Policies(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(mock.GECKO, "policies", "policies.json"), encoding="utf-8") as f:
            self.document = json.load(f)
        self.policies = self.document["policies"]

    def test_policies_the_owner_asked_for(self):
        self.assertEqual(list(self.document), ["policies"])
        for name in ("DisableTelemetry", "DisableFirefoxStudies", "DisablePocket", "DisableAppUpdate"):
            self.assertIs(self.policies[name], True, name)
        home = self.policies["FirefoxHome"]
        for name in ("SponsoredTopSites", "SponsoredStories", "SponsoredPocket", "Stories", "Pocket"):
            self.assertIs(home[name], False, name)

    def test_ublock_origin_is_the_signed_official_package_and_stays_optional(self):
        self.assertEqual(self.policies["ExtensionSettings"], {"uBlock0@raymondhill.net": {
            "installation_mode": "normal_installed",
            "install_url": "https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi"}})

    def test_nothing_is_locked_or_weakened(self):
        text = json.dumps(self.policies)
        self.assertNotIn('"Locked": true', text)
        self.assertFalse(PROTECTED.search(text))
        for name in ("Preferences", "Certificates", "DisableSecurityBypass", "DisableSafeMode",
                     "EnableTrackingProtection", "SkipTermsOfUse", "SSLVersionMin", "DisabledCiphers"):
            self.assertNotIn(name, self.policies)


if __name__ == "__main__":
    unittest.main()
