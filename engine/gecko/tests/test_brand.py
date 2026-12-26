import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

import mock_firefox as mock
import brand


class BrandJson(unittest.TestCase):
    def setUp(self):
        self.good = brand.load_brand()

    def rejected(self, **changes):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({k: v for k, v in {**self.good, **changes}.items() if v is not None}, f)
        try:
            with self.assertRaises(brand.BrandError) as caught:
                brand.load_brand(f.name)
            return str(caught.exception)
        finally:
            os.unlink(f.name)

    def test_identity_approved_by_the_owner(self):
        for key, value in {"app_name": "Brizo", "short_name": "Brizo", "remoting_name": "brizo",
                           "profile_name": "Brizo", "vendor": "Brizo", "binary_name": "brizo",
                           "macos_bundle_id": "io.github.ish4ra.brizo"}.items():
            self.assertEqual(self.good[key], value)

    def test_mozilla_names_are_refused(self):
        for key, value in {"app_name": "Firefox", "short_name": "Nightly", "vendor": "Mozilla",
                           "binary_name": "firefox", "remoting_name": "firefox-default",
                           "profile_name": "Firefox", "macos_bundle_id": "org.mozilla.brizo",
                           "branding_dir": "browser/branding/unofficial"}.items():
            self.assertIn("Mozilla name", self.rejected(**{key: value}), key)

    def test_values_that_would_break_a_build_file_are_refused(self):
        for key, value in {"app_name": 'Bri"zo', "binary_name": "Brizo", "vendor": "Brizo\nX",
                           "macos_bundle_id": "brizo", "version": "alpha", "homepage_url": "http://a.b",
                           "branding_dir": "../x", "user_agent_name": "Brizo",
                           "profile_name": "../Firefox"}.items():
            self.assertIn(key, self.rejected(**{key: value}))

    def test_the_ways_to_support_the_project(self):
        """The owner's three addresses, and no other, in Settings (through brand.json), behind GitHub's
        Sponsor button and in the README."""
        wanted = ["https://www.patreon.com/c/ish4ra", "https://ko-fi.com/ish4ra", "https://github.com/sponsors/ish4ra"]
        self.assertEqual([self.good[key] for key in ("patreon_url", "kofi_url", "github_sponsors_url")], wanted)
        with open(os.path.join(mock.REPO, ".github", "FUNDING.yml"), encoding="utf-8") as f:
            lines = [line for line in f.read().splitlines() if line and not line.startswith("#")]
        # What GitHub opens for the names after these keys: github.com/sponsors/<name> and ko-fi.com/<name>.
        self.assertEqual(lines, ["github: ish4ra", "ko_fi: ish4ra", f'custom: ["{wanted[0]}"]'])
        with open(os.path.join(mock.REPO, "README.md"), encoding="utf-8") as f:
            section = f.read().split("\n## Support Brizo\n")[1].split("\n## ")[0]
        self.assertEqual(re.findall(r"\]\((https://(?!github\.com/ish4ra/)[^)]*)\)", section), wanted)
        for value in ("https://example.com/ish4ra", "http://ko-fi.com/ish4ra", 'https://ko-fi.com/a"b'):
            self.assertIn("kofi_url", self.rejected(kofi_url=value))

    def test_the_changelog_says_what_is_new(self):
        """The About window ("What's new") and the release page lead to it."""
        with open(os.path.join(mock.REPO, "CHANGELOG.md"), encoding="utf-8") as f:
            newest = re.findall(r"^## \[?(\d[^\] \n]*)", f.read(), re.M)[0]
        self.assertEqual(newest, self.good["version"], "describe the version of brand.json at the top of CHANGELOG.md")

    def test_missing_and_unknown_fields_are_refused(self):
        self.assertIn("vendor", self.rejected(vendor=None))
        self.assertIn("app_nme", self.rejected(app_nme="Brizo"))


class Version(unittest.TestCase):
    def test_version_and_verified_hash(self):
        # Every build compares the hash with Mozilla's signed list (fetch-source.sh). What nothing
        # else would notice is a step back to an older Firefox, with holes that are publicly known.
        pinned = brand.load_upstream()
        self.assertGreaterEqual([int(n) for n in pinned["FIREFOX_VERSION"].split(".")], [161, 0, 1])

    def test_bad_values_are_refused(self):
        for text in ("", "FIREFOX_VERSION=162.0\n", "FIREFOX_VERSION=162.0b1\nFIREFOX_SOURCE_SHA256=" + "a" * 64,
                     "FIREFOX_VERSION=162.0\nFIREFOX_SOURCE_SHA256=TODO\n"):
            with tempfile.NamedTemporaryFile("w", delete=False) as f:
                f.write(text)
            with self.assertRaises(brand.BrandError):
                brand.load_upstream(f.name)
            os.unlink(f.name)

    def test_nothing_else_repeats_them(self):
        digest, repeated = brand.load_upstream()["FIREFOX_SOURCE_SHA256"], []
        for folder in (os.path.join(mock.REPO, ".github", "workflows"), mock.GECKO):
            for name in os.listdir(folder):
                if name.endswith((".sh", ".py", ".yml")) or name.startswith("mozconfig"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        text = f.read()
                    if digest in text or re.search(r'FIREFOX_VERSION[:=] *"?\d', text):
                        repeated.append(name)
        self.assertEqual(repeated, [])


class DerivedNames(unittest.TestCase):
    def test_names(self):
        names = brand.derive(brand.load_brand(), {"FIREFOX_VERSION": "200.1", "FIREFOX_SOURCE_SHA256": "0" * 64})
        for key, value in {
                "WINDOWS_EXE": "brizo.exe", "MACOS_APP": "Brizo.app", "PACKAGE_DIR": "brizo",
                "MACH_PACKAGE_WINDOWS": "brizo-200.1.en-US.win64.zip",
                "MACH_PACKAGE_MACOS": "brizo-200.1.en-US.mac.dmg",
                "MACH_PACKAGE_LINUX": "brizo-200.1.en-US.linux-x86_64.tar.xz",
                "ARTIFACT_NAME": f"brizo-{brand.load_brand()['version']}-gecko200.1",
                "PROFILE_ROOT_MACOS": "Library/Application Support/Brizo",
                "PROFILE_ROOT_WINDOWS": "Brizo\\Brizo", "PROFILE_ROOT_LINUX": "brizo/brizo",
                "DISTRIBUTION_ID": "io.github.ish4ra", "MACOS_BUNDLE_LEAF": "brizo"}.items():
            self.assertEqual(names[key], value, key)
        self.assertEqual(f"{names['DISTRIBUTION_ID']}.{names['MACOS_BUNDLE_LEAF']}", names["MACOS_BUNDLE_ID"])

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", os.path.join(mock.GECKO, "brand.py"), *args],
                              capture_output=True, text=True)

    def test_command_line(self):
        self.assertEqual(self.run_cli("get", "WINDOWS_EXE").stdout, "brizo.exe\n")
        self.assertEqual(json.loads(self.run_cli("show").stdout), brand.load())
        lines = self.run_cli("env").stdout.splitlines()
        self.assertTrue(all(re.fullmatch(r"(BRIZO|FIREFOX)_[A-Z_0-9]+=[^\r]+", line) for line in lines))
        self.assertEqual({line.split("=", 1)[0].removeprefix("BRIZO_"): line.split("=", 1)[1] for line in lines}, brand.load())
        self.assertEqual(self.run_cli("get", "NOPE").returncode, 2)


if __name__ == "__main__":
    unittest.main()
