"""The decisions of smoke_test.py, without a browser."""
import contextlib
import io
import json
import os
import plistlib
import shutil
import struct
import tempfile
import unittest
import unittest.mock
import zipfile

import mock_firefox as mock
import brand
import smoke_test as smoke
import updates

NAMES = brand.load()
BRIZO, FIREFOX = smoke.expected_identity(NAMES, False), smoke.expected_identity(NAMES, True)


def mock_all(**replacements):
    return unittest.mock.patch.multiple(smoke, **replacements)


def says(name, vendor):
    return {"name": name, "vendor": vendor, "short_name": name, "full_name": name,
            "about_title": f"About {name}", "window_title": name}


class Identity(unittest.TestCase):
    def test_brand(self):
        good = says("Brizo", "Brizo")
        self.assertEqual(smoke.check_brand(good, BRIZO), [])
        for key, value in {"name": "Firefox", "vendor": "Mozilla", "short_name": "Nightly", "full_name": "Mozilla Firefox",
                           "about_title": "About Nightly", "window_title": "Brizo — Mozilla Firefox"}.items():
            self.assertTrue(smoke.check_brand({**good, key: value}, BRIZO), key)
        self.assertTrue(smoke.check_brand({**good, "about_title": None}, BRIZO))
        self.assertTrue(smoke.check_brand(says("Firefox", "Mozilla"), BRIZO), "Firefox must not pass as Brizo")

    def test_the_stand_in_has_to_be_firefox(self):
        self.assertEqual(smoke.check_brand(says("Firefox", "Mozilla"), FIREFOX), [])
        self.assertTrue(smoke.check_brand(says("Brizo", "Brizo"), FIREFOX))

    def test_user_agent(self):
        good = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:200.0) Gecko/20100101 Firefox/200.0"
        names = {**NAMES, "FIREFOX_VERSION": "200.0.1"}  # the user agent only has the main version
        self.assertEqual(smoke.check_user_agent(good, names), [])
        for bad in (good + " Brizo/0.1", good.replace("Firefox/", "Brizo/"), good.replace("Firefox/200.0", "Firefox/199.0")):
            self.assertTrue(smoke.check_user_agent(bad, names), bad)

    def test_release_build(self):
        good = {"update_channel": "release", "developer_menu": False}
        self.assertEqual(smoke.check_release_build(good), [])
        for change in ({"update_channel": "default"}, {"update_channel": "nightly"}, {"developer_menu": True}):
            self.assertEqual(len(smoke.check_release_build({**good, **change})), 1, change)

    def test_profile_folders(self):
        root, foreign = smoke.profile_roots(NAMES, "macos", "/Users/x", {})
        self.assertEqual(root, "/Users/x/Library/Application Support/Brizo")
        self.assertEqual(foreign, ["/Users/x/Library/Application Support/Firefox"])
        root, foreign = smoke.profile_roots(NAMES, "linux", "/home/x", {})
        self.assertEqual(root, "/home/x/.config/brizo/brizo")
        self.assertIn("/home/x/.mozilla/firefox", foreign)
        env = {"APPDATA": os.path.join("C:", "Roaming"), "LOCALAPPDATA": os.path.join("C:", "Local")}
        root, foreign = smoke.profile_roots(NAMES, "windows", "", env)
        self.assertEqual(root, os.path.join("C:", "Roaming", "Brizo", "Brizo"))
        self.assertEqual(foreign, [os.path.join("C:", "Roaming", "Mozilla", "Firefox")])
        self.assertEqual(smoke.cache_root(root, "windows", "", env), os.path.join("C:", "Local", "Brizo", "Brizo"))
        self.assertEqual(smoke.cache_root("/Users/x/Library/Application Support/Brizo", "macos", "/Users/x", {}),
                         "/Users/x/Library/Caches/Brizo")


class Settings(unittest.TestCase):
    def test_no_word_about_an_organization(self):
        good = {"status": 0, "notice": False}
        self.assertEqual(smoke.check_not_managed(good), [])
        for change, problem in (({"status": 1}, "status 1"), ({"status": 2}, "status 2"),
                                ({"notice": True}, "an organization manages the browser"),
                                ({"notice": None}, "no longer has the notice")):
            problems = smoke.check_not_managed({**good, **change})
            self.assertEqual(len(problems), 1, change)
            self.assertIn(problem, problems[0])

    def test_updates_of_a_test_build(self):
        good = {"built_in": False, "allowed": True, "address": None}
        self.assertEqual(smoke.check_updates(good, False, None), [])
        self.assertEqual(len(smoke.check_updates(good, True, None)), 1)
        self.assertEqual(len(smoke.check_updates({**good, "built_in": True}, False, None)), 1)

    def test_updates_of_a_channel_build(self):
        address = updates.settings(NAMES, "beta", "macos-arm64")["UPDATE_URL"]
        good = {"built_in": True, "allowed": True, "address": address}
        self.assertEqual(smoke.check_updates(good, True, address), [])
        self.assertEqual(smoke.check_updates(good, False, address), ["there is no updater"])
        for change in ({"built_in": False}, {"allowed": False}, {"address": None},
                       {"address": "https://aus5.mozilla.org/update/6/Firefox/update.xml"},
                       {"address": address.replace("/beta/", "/stable/")}, {"address": address + "?force=1"}):
            self.assertEqual(len(smoke.check_updates({**good, **change}, True, address)), 1, change)

    def test_default_settings(self):
        wanted = smoke.brizo_defaults()
        self.assertGreater(len(wanted), 60)
        gpc, upload = "privacy.globalprivacycontrol.enabled", "datareporting.healthreport.uploadEnabled"
        self.assertEqual((wanted[gpc], wanted[upload]), ([True, False], [False, True]))  # value, locked
        good = (dict(wanted), wanted, "strict", [smoke.THEME])
        self.assertEqual(smoke.check_settings(*good), [])
        for i, bad in ((0, {**wanted, gpc: [False, False]}), (0, {}), (0, {**wanted, gpc: [1, False]}), (0, {**wanted, gpc: [None, False]}),
                       (0, {**wanted, upload: [False, False]}), (0, {**wanted, upload: [True, True]}),
                       (2, "standard"), (2, None), (3, []), (3, ["firefox-compact-dark@mozilla.org"])):
            values = list(good)
            values[i] = bad
            self.assertTrue(smoke.check_settings(*values), bad)
        # Firefox itself locks one of them (toolkit.telemetry.enabled). That is no problem.
        self.assertEqual(smoke.check_settings({**wanted, gpc: [True, True]}, *good[1:]), [])

    def test_look(self):
        good = {"mode": 1, "dark": True, "frame": {"colour": [15, 24, 41, 255], "image": "none"},
                "colours": {name: [111, 188, 235, 255] for name in smoke.LOOK}, "bookmarks_toolbar_hidden": True}
        self.assertEqual(smoke.check_look(good), [])
        see_through = {**good["colours"], smoke.LOOK[0]: [0, 0, 0, 0]}
        self.assertEqual(smoke.check_look({**good, "colours": see_through}), [])
        for change in ({"mode": None}, {"mode": 0}, {"dark": False}, {"bookmarks_toolbar_hidden": False},
                       {"colours": {}},
                       # Firefox's lavender focus ring, and the orange edge of its selected tab.
                       {"colours": {**good["colours"], "--focus-outline-color": [181, 146, 255, 255]}},
                       {"colours": {**good["colours"], "--tab-border-color-selected-trailing": [255, 149, 101, 255]}},
                       # The frame of the first test build: purple to brown, and see-through.
                       {"frame": {"colour": [15, 24, 41, 255], "image": "linear-gradient(96deg, #3e315f, #701c07)"}},
                       {"frame": {"colour": [15, 24, 41, 128], "image": "none"}},
                       {"frame": {"colour": [228, 236, 246, 255], "image": "none"}}):
            self.assertTrue(smoke.check_look({**good, **change}), change)

    def test_ublock_origin(self):
        self.assertEqual(smoke.check_ublock(None)[0], "not-verified")
        good = {"version": "1.68.0", "active": True, "signedState": 2}
        self.assertEqual(smoke.check_ublock(good)[0], "pass")
        for change in ({"signedState": 0}, {"signedState": -1}, {"active": False}):
            self.assertEqual(smoke.check_ublock({**good, **change})[0], "fail")


def version_block(**strings):
    """The way Windows stores version strings: length, value length, type, key, filler, value."""
    data = b"\x10junk"
    for key, value in strings.items():
        name = (key + "\0").encode("utf-16-le")
        name += b"\0" * (-(6 + len(name)) % 4)
        text = (value + "\0").encode("utf-16-le")
        data += struct.pack("<HHH", 6 + len(name) + len(text), len(value) + 1, 1) + name + text + b"\0" * (-len(text) % 4)
    return data


class BuildNumber(unittest.TestCase):
    """What the running browser says, against its files. The numbers are those of 0.1.0-beta.2 for the Mac."""

    def test_one_number_everywhere(self):
        with tempfile.TemporaryDirectory() as root:
            program = os.path.join(root, "brizo")
            for app, platform, running, composed, count in (
                    ("20261226075707", "20261226075707", "20261226075707", False, 0),
                    ("20261226081554", "20261226075624", "20261226075707", False, 2),
                    ("20261226075707", "20261226075624", "20261226075707", False, 1),
                    ("20261226075707", "20261130185826", "20261226075707", True, 0),
                    ("20261226081554", "20261130185826", "20261226075707", True, 1)):
                mock.write(root, "application.ini", f"[App]\nBuildID={app}\n")
                mock.write(root, "platform.ini", f"[Build]\nBuildID={platform}\n")
                self.assertEqual(len(smoke.check_build(running, program, composed)), count, (app, platform, running))
            os.remove(os.path.join(root, "application.ini"))
            self.assertEqual(len(smoke.check_build("20261226075707", program, True)), 1)


class PackageFiles(unittest.TestCase):
    INI = f"[App]\nVendor=Brizo\nName=Brizo\nRemotingName=brizo\nVersion={NAMES['FIREFOX_VERSION']}\n"

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def test_windows(self):
        program = os.path.join(self.root, "brizo", "brizo.exe")
        mock.write(self.root, "brizo/application.ini", self.INI)
        good = {"CompanyName": "Brizo", "FileDescription": "Brizo", "ProductName": "Brizo"}
        mock.write(self.root, "brizo/brizo.exe", version_block(**good))
        problems, seen = smoke.package_identity(program, NAMES)
        self.assertEqual(problems, [])
        self.assertEqual(seen["CompanyName"], "Brizo")
        mock.write(self.root, "brizo/brizo.exe", version_block(**{**good, "CompanyName": "Mozilla Corporation"}))
        self.assertEqual(smoke.package_identity(program, NAMES)[0], ["CompanyName is 'Mozilla Corporation', not 'Brizo'"])
        mock.write(self.root, "brizo/brizo.exe", b"MZ")
        self.assertEqual(len(smoke.package_identity(program, NAMES)[0]), 3)
        self.assertEqual(smoke.package_identity(program, NAMES, composed=True)[0], [], "this program is Mozilla's")

    def test_macos(self):
        plist = {"CFBundleName": "Brizo", "CFBundleExecutable": "brizo", "CFBundleIdentifier": "io.github.ish4ra.brizo"}
        program = os.path.join(self.root, "Brizo.app/Contents/MacOS/brizo")
        mock.write(self.root, "Brizo.app/Contents/MacOS/brizo", b"x")
        mock.write(self.root, "Brizo.app/Contents/Resources/application.ini", self.INI)
        mock.write(self.root, "Brizo.app/Contents/Info.plist", plistlib.dumps(plist))
        self.assertEqual(smoke.package_identity(program, NAMES)[0], [])
        mock.write(self.root, "Brizo.app/Contents/Info.plist", plistlib.dumps({**plist, "CFBundleIdentifier": "org.mozilla.firefox"}))
        self.assertIn("org.mozilla.firefox", smoke.package_identity(program, NAMES)[0][0])

    def test_names_in_application_ini(self):
        program = os.path.join(self.root, "app", "brizo")
        mock.write(self.root, "app/brizo", b"x")
        for key, value in {"Vendor": "Mozilla", "Name": "Firefox", "RemotingName": "firefox", "Version": "160.0"}.items():
            text = "".join(f"{key}={value}\n" if line.startswith(key + "=") else line + "\n" for line in self.INI.splitlines())
            mock.write(self.root, "app/application.ini", text)
            self.assertEqual(len(smoke.package_identity(program, NAMES)[0]), 1, key)

    def test_is_there_an_updater(self):
        for program, updater in (("app/brizo.exe", "app/updater.exe"), ("app/brizo", "app/updater"),
                                 ("Brizo.app/Contents/MacOS/brizo", "Brizo.app/Contents/MacOS/updater.app/Contents/Info.plist")):
            mock.write(self.root, program, b"x")
            path = os.path.join(self.root, *program.split("/"))
            self.assertFalse(smoke.has_updater(path), program)
            mock.write(self.root, updater, b"x")
            self.assertTrue(smoke.has_updater(path), program)
            shutil.rmtree(os.path.join(self.root, program.split("/")[0]))

    def test_built_in_pages(self):
        with zipfile.ZipFile(os.path.join(self.root, "omni.ja"), "w") as z:
            z.writestr("chrome/browser/content/browser/preferences/preferences.xhtml", "x")
        self.assertEqual(len(smoke.omni_entries(os.path.join(self.root, "brizo"))), 1)


class Profiles(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def test_a_changed_firefox_profile_is_noticed(self):
        folder = os.path.join(self.root, "Firefox")
        self.assertIsNone(smoke.snapshot(folder))
        mock.write(folder, "Profiles/a/prefs.js", "one")
        before = smoke.snapshot(folder)
        self.assertEqual(smoke.snapshot(folder), before)
        mock.write(folder, "Profiles/a/prefs.js", "other")
        self.assertNotEqual(smoke.snapshot(folder), before)

    def test_used_profiles(self):
        self.assertEqual(smoke.used_profiles(self.root), [])
        mock.write(self.root, "Profiles/a.default/times.json", "{}")  # created, but never used
        mock.write(self.root, "Profiles/b.default-release/extensions.json", "{}")
        self.assertEqual([os.path.basename(p) for p in smoke.used_profiles(self.root)], ["b.default-release"])

    def test_installed_addon(self):
        self.assertIsNone(smoke.installed_addon(self.root, smoke.UBLOCK))
        mock.write(self.root, "extensions.json", '{"addons": [')  # being written
        self.assertIsNone(smoke.installed_addon(self.root, smoke.UBLOCK))
        mock.write(self.root, "extensions.json", json.dumps({"addons": [{"id": "x"}, {"id": smoke.UBLOCK, "active": True}]}))
        self.assertIs(smoke.installed_addon(self.root, smoke.UBLOCK)["active"], True)


class ProfileFolder(unittest.TestCase):
    """The whole test, with a browser that is only played. Like the real one it creates the folder for
    profiles whenever it starts, even if it was told to use a profile somewhere else."""

    def run_test(self, system, stand_in=False, touch=None):
        home, out = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        self.addCleanup(shutil.rmtree, out)
        env = {"HOME": home, "USERPROFILE": home, "APPDATA": os.path.join(home, "Roaming"),
               "LOCALAPPDATA": os.path.join(home, "Local")}
        self.root, foreign = smoke.profile_roots(NAMES, system, home, env)
        self.foreign = foreign[-1]
        if stand_in:
            self.root, self.foreign = self.foreign, self.root
        mock.write(self.foreign, "profiles.ini", "in use")
        if touch:
            mock.write(getattr(self, touch), "profiles.ini", "in use")

        def automated_session(program, report):
            mock.write(self.root, "Crash Reports/events/x", "")
            if touch == "foreign":
                mock.write(self.foreign, "profiles.ini", "changed")
            return True

        def first_start(program, root, env, report, stand_in):
            mock.write(root, "Profiles/a.default-release/extensions.json", "{}")
            return os.path.join(root, "Profiles", "a.default-release")

        def second_start(program, args, profile, env, report, checks):
            self.assertEqual(checks is None, stand_in, "Mozilla's Firefox does not have Brizo's features")
            return {"profile": profile, "profile_root": self.root}

        with mock_all(SYSTEM=system, automated_session=automated_session, first_start=first_start,
                      second_start=second_start, package_checks=lambda *_: None), \
                unittest.mock.patch.object(smoke.lock_checks, "locked_start", return_value=([], "right")) as locked_start, \
                unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
            smoke.main([*(["--stand-in"] if stand_in else []), os.path.join(home, "app", "brizo"), out])
        self.assertEqual(locked_start.call_count, 0 if stand_in else 1, "Mozilla's Firefox has no PIN lock")
        results = smoke.read_json(os.path.join(out, "smoke.json"))
        return next(result["status"] for result in results if result["check"] == "profile_location")

    def test_a_folder_that_the_test_itself_created_counts_as_new(self):
        for system in ("windows", "macos"):
            for stand_in in (False, True):
                with self.subTest(system=system, stand_in=stand_in):
                    self.assertEqual(self.run_test(system, stand_in), "pass")
                    self.assertFalse(os.path.exists(self.root), "the test has to clean up")
                    self.assertTrue(os.path.exists(self.foreign))

    def test_a_folder_that_somebody_uses_is_left_alone(self):
        self.assertEqual(self.run_test("windows", touch="root"), "not-verified")
        self.assertTrue(os.path.exists(os.path.join(self.root, "profiles.ini")))

    def test_a_change_to_firefox_in_the_first_session_is_noticed(self):
        self.assertEqual(self.run_test("macos", touch="foreign"), "fail")


if __name__ == "__main__":
    unittest.main()
