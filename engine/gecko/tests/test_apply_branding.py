import json
import os
import plistlib
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

import mock_firefox as mock
import brand

ab = mock.load_script("apply-branding")
VERSION = brand.load()["FIREFOX_VERSION"]
UNOFFICIAL = "browser/branding/unofficial/"


class Overlay(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.tree = mock.create(os.path.join(self.root, "firefox"), ab)

    def text(self, name):
        with open(os.path.join(self.tree, *name.split("/")), encoding="latin-1") as f:
            return f.read()

    def change(self, name, old, new):
        text = self.text(name)
        self.assertIn(old, text)
        mock.write(self.tree, name, text.replace(old, new))

    def fails(self, *expected, **kwargs):
        with self.assertRaises((ab.OverlayError, SystemExit)) as caught:
            ab.apply(self.tree, **kwargs)
        for part in expected:
            self.assertIn(part, str(caught.exception))

    def test_names_that_people_see(self):
        ab.apply(self.tree)
        self.assertIn('\nMOZ_APP_DISPLAYNAME="Brizo"\nMOZ_MACBUNDLE_ID=brizo\n',
                      self.text("browser/branding/brizo/configure.sh"))
        ftl = self.text("browser/branding/brizo/locales/en-US/brand.ftl")
        for term in ("shorter-name", "short-name", "shortcut-name", "full-name", "product-name"):
            self.assertIn(f"\n-brand-{term} = Brizo\n", ftl)
        self.assertIn("\n-vendor-short-name = Brizo\n", ftl)
        self.assertIn("not affiliated with or endorsed by Mozilla", ftl)
        properties = self.text("browser/branding/brizo/locales/en-US/brand.properties")
        for key in ("brandShorterName", "brandShortName", "brandFullName"):
            self.assertIn(f"\n{key}=Brizo\n", properties)
        with open(os.path.join(mock.GECKO, "branding", "wordmark.json"), encoding="utf-8") as f:
            drawn = json.load(f)
        self.assertEqual(drawn["text"], "Brizo")
        for name in ("about-wordmark.svg", "firefox-wordmark.svg"):
            svg = self.text("browser/branding/brizo/content/" + name)
            self.assertIn(f' d="{drawn["path"]}"', svg)
            self.assertNotIn("<text", svg)  # it must look the same on every computer
            self.assertEqual(ET.fromstring(svg).get("viewBox"), f"0 0 {drawn['width']:g} {drawn['height']}")
        features = self.text("toolkit/locales/en-US/toolkit/branding/brandings.ftl")
        for feature in ("Home", "View", "Suggest", "Labs", "Screenshots", "Translations"):
            self.assertIn(f" = Brizo {feature}\n", features)
        self.assertIn(" = Firefox Relay\n", features)  # Mozilla's own service keeps its name
        self.assertIn("\nabout=Brizo 0.1.0-alpha (test build)\n",
                      self.text("browser/app/distribution/distribution.ini"))

    def test_firefox_build_files(self):
        ab.apply(self.tree)
        self.assertIn('imply_option("MOZ_APP_VENDOR", "Brizo")\nimply_option("MOZ_APP_UA_NAME", "Firefox")\n',
                      self.text("browser/moz.configure"))
        self.assertIn("{ec8030f7-c20a-464f-9b0e-13a3a9e97384}", self.text("browser/moz.configure"))
        manifest = self.text("browser/installer/package-manifest.in")
        self.assertNotIn("Assets.car", manifest)
        self.assertNotIn("desktop-launcher", manifest)
        self.assertNotIn("#", manifest)
        self.assertIn("\n@RESPATH@/distribution/*\n", manifest)
        self.assertIn("\n@BINPATH@/@MOZ_APP_NAME@.VisualElementsManifest.xml\n", manifest)
        self.assertNotIn("CFBundleIconName", self.text("browser/app/macbuild/Contents/Info.plist.in"))
        self.assertEqual(self.text("browser/app/distribution/moz.build"),
                         'DIST_SUBDIR = ""\n\nFINAL_TARGET_FILES.distribution += [\n'
                         '    "distribution.ini",\n    "policies.json",\n]\n')
        ver = self.text("browser/app/module.ver")
        self.assertIn("WIN32_MODULE_COMPANYNAME=Brizo\n", ver)
        self.assertIn("=\xa9Firefox and Mozilla Developers, and the Brizo project; ", ver)
        nsis = self.text("browser/installer/windows/nsis/defines.nsi.in")
        self.assertNotIn('"Firefox"', nsis)
        # The Windows program and its helper must agree on this registry name.
        self.assertRegex(nsis, r'define AppRegName +"Brizo"')
        self.assertIn('APP_REG_NAME_BASE L"Brizo-"', self.text("browser/components/shell/WindowsDefaultBrowser.cpp"))

    def test_no_firefox_logo_in_the_browser_pages(self):
        ab.apply(self.tree)
        pictures = ab.brizo_pictures
        for name in (*pictures.BOAT, *pictures.SCENE, *pictures.SIGNS, *pictures.MASKS, *pictures.EMPTY):
            text = self.text(name)
            self.assertNotIn("Firefox", text, name)
            self.assertEqual(ET.fromstring(text).tag, "{http://www.w3.org/2000/svg}svg", name)

    def test_windows_program_manifest(self):
        ab.apply(self.tree)
        manifest = self.text("browser/app/brizo.exe.manifest")
        self.assertIn('name="Brizo"', manifest)
        self.assertIn("{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}", manifest)
        self.assertTrue(os.path.exists(os.path.join(self.tree, "browser/branding/brizo/brizo.VisualElementsManifest.xml")))

    def test_defaults_are_packaged(self):
        ab.apply(self.tree)
        with open(os.path.join(mock.GECKO, "policies", "policies.json"), encoding="utf-8") as f:
            self.assertEqual(self.text("browser/app/distribution/policies.json"), f.read())
        prefs = self.text("browser/branding/brizo/pref/firefox-branding.js")
        self.assertIn('pref("browser.toolbars.bookmarks.visibility", "never");', prefs)
        self.assertIn('pref("app.update.url.manual", "https://github.com/ish4ra/Brizo");', prefs)
        self.assertIn('pref("app.feedback.baseURL", "https://github.com/ish4ra/Brizo/issues");', prefs)

    def test_same_result_every_time(self):
        ab.apply(self.tree, "linux-x64")
        first = mock.contents(self.tree)
        ab.apply(self.tree, "linux-x64")
        self.assertEqual(first, mock.contents(self.tree))
        other = mock.create(os.path.join(self.root, "other"), ab)
        ab.apply(other, "linux-x64")
        self.assertEqual(first, mock.contents(other))

    def test_renaming_needs_only_brand_json(self):
        new = {**brand.load_brand(), "app_name": "Zephyr Browser", "short_name": "Zephyr", "vendor": "Zephyr",
               "binary_name": "zephyr", "remoting_name": "zephyr", "profile_name": "Zephyr",
               "macos_bundle_id": "org.example.zephyr", "branding_dir": "browser/branding/zephyr",
               "homepage_url": "https://example.org/z", "support_url": "https://example.org/z/help"}
        ab.apply(self.tree, "windows-x64", brand.derive(new, brand.load_upstream()))
        for name, data in mock.contents(self.tree).items():
            for line in data.decode("latin-1").splitlines():
                if not line.lstrip().startswith(("//", "#")):
                    self.assertNotIn("brizo", line.replace("obj-brizo", "").lower(), name)
        self.assertIn('MOZ_APP_DISPLAYNAME="Zephyr Browser"\n', self.text("browser/branding/zephyr/configure.sh"))
        for name in ("about-wordmark.svg", "firefox-wordmark.svg"):  # plain text until it is drawn again
            svg = ET.fromstring(self.text("browser/branding/zephyr/content/" + name))
            self.assertIn("Zephyr Browser", "".join(svg.itertext()))
        # Firefox's build system refuses unsorted lists.
        entries = re.findall(r'"(.*)\.VisualElementsManifest\.xml"', self.text("browser/branding/branding-common.mozbuild"))
        self.assertEqual(entries, ["private_browsing", "zephyr"])

    def test_mozconfig(self):
        for platform in ab.PLATFORMS:
            ab.apply(self.tree, platform)
            text = self.text("mozconfig")
            options = re.findall(r"^ac_add_options (\S+)", text, re.M)
            for option in ("--with-branding=browser/branding/brizo", "--with-app-name=brizo",
                           "--with-app-basename=Brizo", "--with-distribution-id=io.github.ish4ra",
                           "--disable-updater", "--disable-crashreporter", "--enable-application=browser",
                           "--enable-update-channel=release"):
                self.assertEqual(options.count(option), 1, option)
            # It stands for Mozilla's own builds: telemetry upload, terms of use, start at login.
            self.assertNotIn("MOZILLA_OFFICIAL", text)
            self.assertIn("\nexport MOZ_APP_REMOTINGNAME=brizo\n", text)
            self.assertEqual(set(re.findall(r"@\w+@", text)), {"@TOPSRCDIR@"})
            # Nothing in a mozconfig may weaken the browser or use Mozilla's trademarks.
            for option in options:
                self.assertNotRegex(option, r"sandbox|unsigned|sideload|unverified|official-branding|signing|hardening")
        self.fails("unknown platform", platform="solaris")

    def test_brand_dtd_only_where_firefox_has_one(self):
        ab.apply(self.tree)
        self.assertFalse(os.path.exists(os.path.join(self.tree, "browser/branding/brizo/locales/en-US/brand.dtd")))
        mock.write(self.tree, UNOFFICIAL + "locales/en-US/brand.dtd", '<!ENTITY brandShortName "Nightly">\n')
        ab.apply(self.tree)
        self.assertIn('<!ENTITY  brandShortName        "Brizo">', self.text("browser/branding/brizo/locales/en-US/brand.dtd"))

    def test_stops_when_firefox_changed(self):
        self.change("browser/moz.configure", '"Mozilla")', '"MoCo")')
        self.fails("browser/moz.configure", "Firefox changed this file")

    def test_stops_on_another_version(self):
        self.change("browser/config/version.txt", VERSION, "999.0")
        self.fails("Firefox 999.0", VERSION)

    def test_stops_when_a_preference_is_gone(self):
        self.change("browser/app/profile/firefox.js", '"browser.tabs.unloadOnLowMemory"', '"browser.tabs.other"')
        self.fails("browser.tabs.unloadOnLowMemory")

    def test_stops_when_a_policy_is_gone(self):
        self.change(ab.POLICY_SCHEMA, '"DisableTelemetry"', '"DisableOther"')
        self.fails("DisableTelemetry")

    def test_stops_when_part_of_a_policy_is_gone(self):
        self.change(ab.POLICY_SCHEMA, '"SponsoredTopSites"', '"Other"')
        self.fails("FirefoxHome", "SponsoredTopSites")

    def test_stops_on_new_or_resized_mozilla_artwork(self):
        mock.write(self.tree, UNOFFICIAL + "content/new-logo.png", mock.picture("default16.png"))
        self.fails("content/new-logo.png")
        os.unlink(os.path.join(self.tree, *(UNOFFICIAL + "content/new-logo.png").split("/")))
        mock.write(self.tree, UNOFFICIAL + "default48.png", mock.picture("default16.png"))
        self.fails("default48.png", "(16, 16)")

    def test_stops_on_leftover_mozilla_names(self):
        mock.write(self.tree, UNOFFICIAL + "content/extra.css", "/* Nightly */\n")
        self.fails("content/extra.css: still Mozilla's version", "content/extra.css: /* Nightly */")

    def test_info_plist_stays_valid(self):
        ab.apply(self.tree)
        body = self.text("browser/app/macbuild/Contents/Info.plist.in")
        plist = plistlib.loads(f'<plist version="1.0"><dict>{body}</dict></plist>'.encode())
        self.assertEqual(plist["CFBundleIconFile"], "firefox.icns")


if __name__ == "__main__":
    unittest.main()
