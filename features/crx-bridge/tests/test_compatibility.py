# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import unittest

import crx_builder  # noqa: F401  (makes the modules of the bridge available)
from compatibility import GECKO, KNOWN, RULES, Support, assess, exists_in_gecko, finds_out, namespace_of


class AssessmentTest(unittest.TestCase):
    def check(self, support, names):
        for name in names.split():
            with self.subTest(name):
                self.assertIs(support, assess(name).support)

    def test_native(self):
        self.check(Support.NATIVE, """
            activeTab alarms bookmarks clipboardWrite contextMenus cookies declarativeNetRequest downloads.open history idle
            nativeMessaging scripting storage tabs unlimitedStorage userScripts webNavigation webRequest webRequestBlocking
            action.setBadgeText devtools.panels.create runtime.getContexts scripting.executeScript storage.session
            tabGroups.update""")

    def test_works_differently(self):
        self.check(Support.CAVEAT, "background favicon downloads.ui identity.launchWebAuthFlow")

    def test_shimmable(self):
        self.check(Support.SHIMMABLE, """
            sidePanel sidePanel.setOptions declarativeContent declarativeContent.onPageChanged tts tts.speak proxy.settings
            storage.session.setAccessLevel notifications.update""")
        self.assertIn("sidebarAction.setPanel()", assess("sidePanel").plan)

    def test_unsupported(self):
        self.check(Support.UNSUPPORTED, """
            identity identity.getAuthToken identity.email debugger debugger.attach offscreen offscreen.createDocument gcm
            gcm.register enterprise.deviceAttributes enterprise.platformKeys.getToken tabCapture desktopCapture pageCapture
            contentSettings system.cpu processes printing bluetooth somethingNew somethingNew.call runtime.restart""")

    def test_manifest_versions(self):
        self.assertIs(Support.NATIVE, assess("tabs.executeScript", 2).support)
        self.assertIs(Support.UNSUPPORTED, assess("tabs.executeScript", 3).support)
        self.assertIs(Support.UNSUPPORTED, assess("action.setTitle", 2).support)
        self.assertTrue(exists_in_gecko("storage.local.get", 3))
        self.assertFalse(exists_in_gecko("nothing.at.all", 3))

    def test_whether_a_script_finds_out_that_something_is_missing(self):
        for name in ("offscreen", "sidePanel", "gcm", "devtools.recorder", "downloads.onDeterminingFilename", "identity.getAuthToken",
                     "privacy.services.alternateErrorPagesEnabled", "storage.session.setAccessLevel", "somethingNew"):
            with self.subTest(name):
                self.assertTrue(finds_out(name, 3))
        for name in ("tabs", "tabs.query", "storage.session", "devtools", "privacy", "privacy.services",  # Gecko has these
                     "offscreen.createDocument", "a.b.c",  # An error, because Gecko has not even the object around it
                     "proxy", "proxy.settings"):  # Gecko has it, but not Chrome's
            with self.subTest(name):
                self.assertFalse(finds_out(name, 3))
        self.assertTrue(finds_out("tabs.executeScript", 3))
        self.assertFalse(finds_out("tabs.executeScript", 2))

    def test_names_are_split_at_the_api(self):
        self.assertEqual(("devtools.panels", "create"), namespace_of("devtools.panels.create"))
        self.assertEqual(("devtools.recorder", "x"), namespace_of("devtools.recorder.x"))
        self.assertEqual(("tabs", "query"), namespace_of("tabs.query"))
        self.assertEqual(("identity", "launchWebAuthFlow"), namespace_of("identity.launchWebAuthFlow"))
        self.assertEqual((None, "google.com"), namespace_of("google.com"))

    def test_order(self):
        self.assertEqual(sorted(Support), list(Support))
        self.assertIs(Support.UNSUPPORTED, max(Support))


class TableTest(unittest.TestCase):
    """The table written by hand must fit the data from Firefox."""

    def test_every_entry_says_what_the_user_notices(self):
        for name, entry in KNOWN.items():
            with self.subTest(name):
                self.assertRegex(entry.effect, r"\A[A-Z].*\.\Z")
                self.assertEqual(entry.support is Support.SHIMMABLE, bool(entry.plan), "a plan belongs to shims only")

    def test_nothing_that_gecko_has_is_called_missing(self):
        existing = {name for name in KNOWN if exists_in_gecko(name, 3) or name in GECKO["permissions"]}
        # These exist, but differ from Chrome's.
        self.assertEqual({"identity", "identity.launchWebAuthFlow", "identity.getRedirectURL", "proxy", "proxy.settings",
                          "storage.session.setAccessLevel"}, existing)

    def test_every_name_has_one_rule(self):
        """rules.json is read by two programs, so nothing in it may depend on how they read it."""
        names = [name for entry in RULES["apis"] for name in entry["names"]]
        self.assertEqual(sorted(set(names)), sorted(names))
        manifest = RULES["manifest"]
        keys = manifest["same"] + manifest["meaningless"] + [name for entry in manifest["lost"] for name in entry["names"]]
        self.assertEqual(sorted(set(keys)), sorted(keys))
        for entry in manifest["lost"]:
            with self.subTest(entry["names"]):
                if "like" in entry:
                    self.assertEqual({"names", "like"}, set(entry))
                    self.assertIn(entry["like"], KNOWN)
                else:
                    self.assertEqual({"names", "support", "effect"}, set(entry))
                    self.assertIn(entry["support"], ("caveat", "unsupported"))
                    self.assertRegex(entry["effect"], r"\A[A-Z].*\.\Z")


if __name__ == "__main__":
    unittest.main()
