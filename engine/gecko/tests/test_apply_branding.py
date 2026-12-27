import calendar
import json
import os
import plistlib
import re
import shutil
import tempfile
import time
import unittest
import unittest.mock
import xml.etree.ElementTree as ET

import mock_firefox as mock
import brand
import own_files

ab = mock.load_script("apply-branding")
NAMES = brand.load()
VERSION, BRIZO = NAMES["FIREFOX_VERSION"], NAMES["BRAND_VERSION"]
UNOFFICIAL = "browser/branding/unofficial/"
UPDATER = "toolkit/mozapps/update/updater/"


class Overlay(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.tree = mock.create(os.path.join(self.root, "firefox"), ab)

    def text(self, name):
        with open(os.path.join(self.tree, *name.split("/")), encoding="latin-1", newline="") as f:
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
        self.assertIn(f"\nabout=Brizo {BRIZO} (test build)\n",
                      self.text("browser/app/distribution/distribution.ini"))

    def test_firefox_build_files(self):
        ab.apply(self.tree)
        self.assertIn('imply_option("MOZ_APP_VENDOR", "Brizo")\nimply_option("MOZ_APP_UA_NAME", "Firefox")\n',
                      self.text("browser/moz.configure"))
        self.assertIn("{ec8030f7-c20a-464f-9b0e-13a3a9e97384}", self.text("browser/moz.configure"))
        manifest = self.text("browser/installer/package-manifest.in")
        self.assertNotIn("Assets.car", manifest)
        self.assertNotIn("desktop-launcher", manifest)
        self.assertNotIn("default-browser-agent", manifest)
        self.assertNotRegex(manifest, "fox|kit")  # the mascot
        self.assertIn('getBundledPdfFile("blank.pdf")', self.text("browser/components/shell/ShellService.sys.mjs"))
        self.assertIn("\n@RESPATH@/browser/blank.pdf\n", manifest)
        self.assertNotIn("#", manifest)
        self.assertIn("\n@RESPATH@/distribution/*\n", manifest)
        self.assertIn("\n@BINPATH@/@MOZ_APP_NAME@.VisualElementsManifest.xml\n", manifest)
        self.assertNotIn("CFBundleIconName", self.text("browser/app/macbuild/Contents/Info.plist.in"))
        self.assertEqual(self.text("browser/app/distribution/moz.build"),
                         'DIST_SUBDIR = ""\n\nFINAL_TARGET_FILES.distribution += [\n    "distribution.ini",\n]\n')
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

    def test_no_star_stands_for_ai(self):
        """Firefox's sign for AI is a four-pointed star. test_pictures.py looks at the drawings (D-028)."""
        ab.apply(self.tree)
        for name, count in (("browser/components/sidebar/browser-sidebar.js", 1), ("browser/components/genai/GenAI.sys.mjs", 3)):
            text = self.text(name)
            self.assertNotIn("highlights.svg", text)
            self.assertEqual(text.count("chrome://browser/content/firefoxview/view-chats.svg"), count)
        self.assertIn('iconSrc="chrome://browser/skin/window-firefox.svg"', self.text("browser/components/firefoxview/firefoxview.html"))
        self.assertIn("Right-click the AI chatbot button in the sidebar", self.text("browser/locales/en-US/browser/genai.ftl"))
        texts = self.text("browser/locales/en-US/browser/profiles.ftl")
        self.assertEqual(re.findall(r"= (.*[Ss]parkle.*)", texts), [])
        self.assertEqual(texts.lower().count("sailboat"), 3)
        flying = self.text("browser/extensions/newtab/content-src/components/Widgets/WidgetCelebration.jsx")
        self.assertIn("<circle ", flying)
        self.assertNotIn("<path ", flying)
        self.assertNotIn("privacy-star", self.text("browser/extensions/newtab/content-src/components/Widgets/Privacy/Privacy.jsx"))

    def test_windows_program_manifest(self):
        ab.apply(self.tree)
        manifest = self.text("browser/app/brizo.exe.manifest")
        self.assertIn('name="Brizo"', manifest)
        self.assertIn("{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}", manifest)
        self.assertTrue(os.path.exists(os.path.join(self.tree, "browser/branding/brizo/brizo.VisualElementsManifest.xml")))

    def test_no_rules_of_an_administrator(self):
        """With a policies.json, Settings says: Your browser is being managed by your organization."""
        ab.apply(self.tree)
        self.assertEqual([name for name in mock.contents(self.tree) if "policies.json" in name], [])
        self.assertNotIn("policies", self.text("browser/app/distribution/moz.build"))

    def test_own_parts_of_the_browser(self):
        ab.apply(self.tree)
        self.assertIn('    "aboutwelcome",\n    "additions",\n', self.text("browser/components/moz.build"))
        files = {name: data.decode("latin-1") for name, data in mock.contents(self.tree).items() if name.startswith(ab.ADDITIONS)}
        self.assertIn('"uBlock0@raymondhill.net"', files[ab.ADDITIONS + "DefaultExtensions.sys.mjs"])
        rules = files[ab.ADDITIONS + "moz.build"]
        manifest = files[ab.ADDITIONS + "additions.manifest"]
        # Whatever the component has is packaged, and whatever starts with the browser exists.
        self.assertIn("content/browser/additions/  (content/**)\n", files[ab.ADDITIONS + "jar.mn"])
        for name in files:
            if name.endswith((".mjs", ".manifest")) and not name.startswith(ab.ADDITIONS + "content/"):
                self.assertIn(f'"{name.removeprefix(ab.ADDITIONS)}"', rules, name)
        for address in re.findall(r"moz-src:///(\S+)", manifest):
            self.assertIn(address, files)
        for lines in re.findall(r"\+= \[\n(.*?)\]", rules, re.S):  # Firefox's build system refuses unsorted lists
            self.assertEqual(lines.splitlines(), sorted(lines.splitlines(), key=str.lower))
        for name, text in files.items():
            self.assertIn("Mozilla Public", text, name) if name.endswith((".mjs", ".build")) else None

    def test_own_pages_in_settings(self):
        ab.apply(self.tree)
        panes, page = self.text("browser/components/preferences/preferences.js"), self.text("browser/components/preferences/preferences.xhtml")
        for name, sign, groups, after in ab.PAGES:
            entry = re.search(rf"  {name}: {{\n(.*?)\n  }},\n", panes, re.S).group(1)
            self.assertIn(f'module: "chrome://browser/content/additions/{name}.mjs"', entry)
            module = self.text(f"browser/components/additions/content/{name}.mjs")
            for group in groups:
                self.assertRegex(module, rf"\n  {group}: {{\n")
            self.assertTrue(os.path.exists(os.path.join(self.tree, f"browser/components/additions/content/icons/{sign}.svg")))
            self.assertRegex(page, rf'pane-{after}-title2?">\n      </html:moz-page-nav-button>\n      <html:moz-page-nav-button id="category-{name}"')
        self.assertIn('href="browser/additions.ftl"', page)
        support = self.text("browser/components/additions/content/support.mjs")
        self.assertEqual(re.findall(r'href: "(.*?)"', support), [
            "https://github.com/ish4ra/Brizo", "https://github.com/sponsors/ish4ra", "https://www.patreon.com/c/ish4ra", "https://ko-fi.com/ish4ra"])
        for sign in re.findall(r'icon: "(.*?)"', support):
            icon = self.text(f"browser/components/additions/content/icons/{sign}.svg")
            self.assertIn('viewBox="0 0 24 24"', icon)  # drawn for the size that the page shows

    def test_pin_lock(self):
        ab.apply(self.tree)
        self.assertIn('      "securityPrivacyWarnings",\n      "pinLock",\n      "etpStatus",\n',
                      self.text("browser/components/preferences/preferences.js"))
        self.assertTrue(self.text("browser/components/preferences/config/privacy.mjs").startswith(
            'import "chrome://browser/content/additions/lock/settings.mjs";\nimport { SettingGroupManager } from '))
        self.assertIn("\n  pinLock: {\n", self.text(ab.ADDITIONS + "content/lock/settings.mjs"))
        self.assertIn("additions/lock/ProfileLock.sys.mjs ProfileLock.init\n", self.text(ab.ADDITIONS + "additions.manifest"))
        # A copy of a profile that opens without the PIN would be a way around the lock.
        name = re.search(r'NAME = "(.*?)"', self.text(ab.ADDITIONS + "lock/LockFile.sys.mjs")).group(1)
        backup = self.text("browser/components/backup/resources/PreferencesBackupResource.sys.mjs")
        lists = re.findall(r"simpleCopyFiles = \[(.*?)\]", backup, re.S)
        self.assertEqual([f'"{name}"' in files for files in lists], [True, True])  # when it is made and when it comes back
        self.assertIn("LockFile.keep(\n", self.text("browser/components/migration/FirefoxProfileMigrator.sys.mjs"))

    def test_chrome_extensions(self):
        ab.apply(self.tree)
        for name in ("gecko_api.json", "rules.json"):  # the same knowledge as in the command line tool
            with open(os.path.join(mock.GECKO, "..", "..", "features", "crx-bridge", name), encoding="latin-1") as f:
                self.assertEqual(self.text(f"{ab.ADDITIONS}content/crx/{name}"), f.read())
        manager = "toolkit/mozapps/extensions/content/"
        self.assertIn('href="browser/additions.ftl"', self.text(manager + "aboutaddons.html"))
        self.assertRegex(self.text(manager + "components/categories-box.mjs"),
                         r'(?s)href="about:chrome-extensions".*data-l10n-id="bridge-title".*id="preferencesButton"')
        # A package for Chrome goes to the page. Everything else is installed as before, with every check of Firefox.
        for name, install in (("aboutaddons-utils.mjs", "getInstallForFile(file)"),
                              ("components/drag-drop-addon-installer.mjs", "getInstallForURL(url)")):
            text = self.text(manager + name)
            self.assertIn("ChromeExtensions } = ChromeUtils.importESModule(", text)
            self.assertRegex(text, r"if \(ChromeExtensions\.take\(window, [^{}]*\)\) \{\n +continue;\n +\}\n"
                                   r" +let install = await AddonManager\." + re.escape(install))
        self.assertIn('"*.xpi;*.jar;*.zip;*.crx"', self.text(manager + "aboutaddons-utils.mjs"))

    def test_no_way_around_the_signatures_of_addons(self):
        """The page converts extensions, but only Mozilla's signature makes them installable (D-030)."""
        folder = os.path.join(mock.GECKO, "additions")
        for name in ab.files_below(folder):
            if name.endswith((".mjs", ".html", ".manifest")):
                with open(os.path.join(folder, *name.split("/")), encoding="utf-8") as f:
                    self.assertNotRegex(f.read(), r"installTemporaryAddon|signatures\.required|REQUIRE_SIGNING|installBuiltinAddon", name)

    def test_every_address_of_the_additions_exists(self):
        ab.apply(self.tree)
        files = mock.contents(self.tree)
        code = "".join(data.decode("latin-1") for name, data in files.items() if name.endswith((".mjs", ".html", ".manifest", ".js", ".xhtml")))
        addresses = set(re.findall(r"chrome://browser/content/additions/([\w./-]*\.\w+)", code))
        self.assertIn("crx/worker.mjs", addresses)
        for address in addresses:
            self.assertIn(f"{ab.ADDITIONS}content/{address}", files)
        for address in re.findall(rf"moz-src:///({ab.ADDITIONS}[\w./-]*[\w-])\b", code):
            self.assertIn(address, files | {ab.ADDITIONS + "media": None})
        # The parts that run in the processes of the pages come in pairs.
        actors = re.findall(r"^  (\w+): \{", re.search(r"const ACTORS = \{\n(.*?)\n\};", code, re.S).group(1), re.M)
        self.assertEqual(actors, ["MediaKeys", "MediaPage", "MediaPlayback"])
        for actor in actors:
            for side in ("Child", "Parent"):
                self.assertIn(f"{ab.ADDITIONS}media/{actor}{side}.sys.mjs", files)

    def test_every_text_of_the_additions_exists_and_is_used(self):
        """A missing text leaves a button without a name, and nothing else would notice."""
        ab.apply(self.tree)
        folder, texts = os.path.join(mock.GECKO, "additions"), {".mjs": "", ".html": "", ".xhtml": "", ".css": "", ".ftl": ""}
        for name in ab.files_below(folder):
            kind = os.path.splitext(name)[1]
            if kind in texts:
                with open(os.path.join(folder, *name.split("/")), encoding="utf-8") as f:
                    texts[kind] += f.read()
        code = texts[".mjs"] + texts[".html"] + texts[".xhtml"] + self.text("toolkit/mozapps/extensions/content/components/categories-box.mjs")
        defined = re.findall(r"^([a-z][\w-]*) =", texts[".ftl"], re.M)
        self.assertEqual(len(defined), len(set(defined)))
        asked = {f"pane-{page[0]}-title" for page in ab.PAGES} | {f"{page[0]}-header" for page in ab.PAGES}
        asked |= set(re.findall(r"\{ ([a-z][\w-]*) \}", texts[".ftl"]))  # part of another text
        # Some names have a part that the code fills in.
        begins = "|".join({name.split("-")[0] for name in defined})
        kinds = re.findall(r"^  (\w+): ", re.search(r"const SIGNS = \{\n(.*?)\};", code, re.S).group(1), re.M)
        problems = set(re.findall(r'(?:UnreadableManifest\(|problem = )[^")]*"([\w-]+)"', code))
        verdicts = re.findall(r"(\w+):", re.search(r"const VERDICTS = \{(.*?)\};", code).group(1))
        parts = {"media-kind-": set(kinds) - {"image"}, "media-name-": kinds, "media-error-manifest-": problems,
                 "media-step-": ("queued", "merging"),
                 "bridge-verdict-": verdicts, "bridge-support-": ("unsupported", "shimmable", "caveat", "native")}
        self.assertEqual(set(re.findall(rf"`((?:{begins})-[\w-]*-)\$\{{", code)), set(parts))
        asked |= {begin + part for begin, values in parts.items() for part in values}
        # Every other name in quotes that begins like a text is one, unless a style sheet has it as a class or an id.
        quoted = set(re.findall(rf"""["'`]((?:{begins})-[\w-]+)["'`]""", code)) - {"media-grabber", "media-playback"}
        styled = set(re.findall(r"[.#]([\w-]+)", texts[".css"]))
        self.assertEqual(sorted((asked | quoted - styled) - set(defined)), [], "texts that do not exist")
        self.assertEqual(sorted(set(defined) - asked - quoted), [], "texts that nothing uses")

    def test_the_program_of_the_media_grabber(self):
        ab.apply(self.tree)
        folder = ab.ADDITIONS + "media-grabber/"
        rules = self.text(folder + "moz.build")
        with open(os.path.join(mock.GECKO, "..", "..", "features", "media-grabber", "native_host.py"), encoding="latin-1") as f:
            self.assertEqual(self.text(folder + "native_host.py"), f.read())
        for name in own_files.GRABBER:
            self.assertIn(folder + name, mock.contents(self.tree))
            self.assertIn(f'    "{name}",\n', rules)
        self.assertEqual(sorted(own_files.GRABBER), sorted(
            name for name in os.listdir(os.path.join(mock.GECKO, "..", "..", "features", "media-grabber")) if name.endswith(".py")))
        self.assertIn("\n@RESPATH@/media-grabber/*\n", self.text("browser/installer/package-manifest.in"))

    def test_files_of_an_earlier_version_do_not_stay(self):
        ab.apply(self.tree)
        mock.write(self.tree, ab.ADDITIONS + "Old.sys.mjs", "// of an earlier version of Brizo\n")
        ab.apply(self.tree)
        self.assertNotIn(ab.ADDITIONS + "Old.sys.mjs", mock.contents(self.tree))

    def test_stops_when_firefox_takes_the_name(self):
        mock.write(self.tree, ab.ADDITIONS + "moz.build", "# Mozilla's own\n")
        self.fails("Firefox now has a component with this name")

    def test_defaults_are_packaged(self):
        ab.apply(self.tree)
        prefs = self.text("browser/branding/brizo/pref/firefox-branding.js")
        self.assertIn('pref("browser.toolbars.bookmarks.visibility", "never");', prefs)
        self.assertIn('pref("app.update.url.manual", "https://github.com/ish4ra/Brizo/releases");', prefs)
        self.assertIn('pref("app.feedback.baseURL", "https://github.com/ish4ra/Brizo/issues");', prefs)

    @unittest.mock.patch.dict(os.environ, {"MOZ_BUILD_DATE": "20261226075707"})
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
               "homepage_url": "https://example.org/z", "support_url": "https://example.org/z/help",
               "repository_url": "https://github.com/example/zephyr"}
        with unittest.mock.patch.object(ab.updates, "CERTIFICATES", mock.throwaway()[1]):
            ab.apply(self.tree, "windows-x64", "beta", brand.derive(new, brand.load_upstream()))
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
            # One build number, written down before the build starts. Else a Mac build gets several.
            [number] = re.findall(r'^mk_add_options "export MOZ_BUILD_DATE=(\d{14})"$', text, re.M)
            self.assertLess(abs(time.time() - calendar.timegm(time.strptime(number, "%Y%m%d%H%M%S"))), 600)
            # It stands for Mozilla's own builds: telemetry upload, terms of use, start at login.
            self.assertNotIn("MOZILLA_OFFICIAL", text)
            self.assertIn("\nexport MOZ_APP_REMOTINGNAME=brizo\n", text)
            self.assertEqual(set(re.findall(r"@\w+@", text)), {"@TOPSRCDIR@"})
            # Nothing in a mozconfig may weaken the browser or use Mozilla's trademarks.
            for option in options:
                self.assertNotRegex(option, r"sandbox|unsigned|sideload|unverified|official-branding|signing|hardening")
        self.fails("unknown platform", platform="solaris")

    def test_a_given_build_number(self):
        with unittest.mock.patch.dict(os.environ, {"MOZ_BUILD_DATE": "20261226075707"}):
            ab.apply(self.tree, "macos-arm64")
            self.assertIn('\nmk_add_options "export MOZ_BUILD_DATE=20261226075707"\n', self.text("mozconfig"))
        for wrong in ("2026122607570", "20261226 75707", "20261226075707\n"):
            with unittest.mock.patch.dict(os.environ, {"MOZ_BUILD_DATE": wrong}):
                self.fails("not a time like", platform="macos-arm64")

    def test_a_test_build_has_no_updater(self):
        before = mock.contents(self.tree)
        ab.apply(self.tree, "macos-arm64")
        for name in ("build/application.ini.in", *(UPDATER + f"release_{which}.der" for which in ("primary", "secondary")),
                     "browser/base/content/browser-menubar.inc.xhtml", "browser/locales/en-US/browser/menubar.ftl"):
            self.assertEqual(self.text(name).encode("latin-1"), before[name], name)
        text = self.text("mozconfig")
        self.assertIn("\nac_add_options --disable-updater\n", text)
        self.assertNotIn("MAR_CHANNEL", text)

    def test_the_version_stands_there_once_and_feedback_goes_to_brizo(self):
        ab.apply(self.tree)
        self.assertEqual(self.text("browser/base/content/aboutDialog.js"),
                         '    distroField.style.display = "block";\n  }\n    let channel = UpdateUtils.UpdateChannel;\n')
        self.assertIn('="version distribution distributionId trademark"\n', self.text("browser/base/content/aboutDialog.xhtml"))
        settings = self.text("browser/components/preferences/config/about-firefox.mjs")
        self.assertIn("      distribution = distroAbout;\n", settings)
        self.assertNotIn("distributionId", settings)
        self.assertIn('href: "https://github.com/ish4ra/Brizo/issues",\n', settings)
        self.assertNotIn("mozilla.org", settings)

    @unittest.mock.patch.dict(os.environ, {"MOZ_BUILD_DATE": "20261226075707"})  # or a second could pass between two trees
    def test_a_browser_that_updates_itself(self):
        key, folder = mock.throwaway()
        with open(os.path.join(folder, "beta.der"), "rb") as f:
            certificate = f.read()
        with unittest.mock.patch.object(ab.updates, "CERTIFICATES", folder):
            for platform in ("macos-arm64", "windows-x64"):
                self.assertIn("updates from the channel beta", ab.apply(self.tree, platform, "beta"))
                text = self.text("mozconfig")
                self.assertNotIn("--disable-updater", text)
                self.assertNotIn("@MAR", text)
                self.assertIn("\nexport MAR_CHANNEL_ID=brizo-beta\nexport ACCEPTED_MAR_CHANNEL_IDS=brizo-beta\n", text)
                # For telemetry and features this stays a Firefox Release, on both channels.
                self.assertIn("\nac_add_options --enable-update-channel=release\n", text)
                self.assertIn("\nac_add_options --disable-update-agent\n", text)
                self.assertEqual(self.text("build/application.ini.in"), "#if MOZ_UPDATER\n[AppUpdate]\n"
                                 f"URL=https://github.com/ish4ra/Brizo/raw/updates/beta/{platform}.xml\n#endif\n")
        for which in ("primary", "secondary"):
            self.assertEqual(self.text(UPDATER + f"release_{which}.der").encode("latin-1"), certificate)
        # Firefox's build file is Python, so ask it which version it tells the updater.
        code = self.text(UPDATER + "updater-common.build")
        defines = {}
        exec(code, {"DEFINES": defines, "CONFIG": dict.fromkeys(("MAR_CHANNEL_ID", "MOZ_APP_VERSION", "ACCEPTED_MAR_CHANNEL_IDS"), "x")})
        self.assertEqual(defines, {"MAR_CHANNEL_ID": '"x"', "ACCEPTED_MAR_CHANNEL_IDS": '"x"',
                                   "MOZ_APP_VERSION": f'"{ab.updates.update_version(VERSION, BRIZO)}"'})
        self.assertIn("update.buildID <= buildID", self.text("toolkit/mozapps/update/UpdateService.sys.mjs"))
        self.assertEqual(self.text("browser/base/content/aboutDialog.js"),
                         '    distroField.style.display = "block";\n  }\n    let channel = "beta";\n')
        for name in ("menubar", "appmenu"):
            ftl = self.text(f"browser/locales/en-US/browser/{name}.ftl").encode("latin-1").decode()
            self.assertRegex(ftl, r"menu-about =\n.*\n.*\n(app)?menu-check-for-updates =\n    \.label = Check for Updates…\n")
        self.assertIn('<menuitem id="menu_checkForUpdates"', self.text("browser/base/content/browser-menubar.inc.xhtml"))
        self.assertIn('"menu_checkForUpdates", "aboutName"', self.text("browser/components/customizableui/content/panelUI.js"))
        self.assertIn(f"\nabout=Brizo {BRIZO}\n", self.text("browser/app/distribution/distribution.ini"))

        # The same tree again, this time for a test build: nothing of the updater may be left.
        ab.apply(self.tree, "macos-arm64")
        fresh = mock.create(os.path.join(self.root, "fresh"), ab)
        ab.apply(fresh, "macos-arm64")
        self.assertEqual(mock.contents(self.tree), mock.contents(fresh))

    def test_the_updater_looks_like_the_app_and_keeps_to_its_own_folder(self):
        ab.apply(self.tree)
        for name, icon in (("updater.ico", "firefox.ico"), ("updater.png", "default48.png"),
                           ("macbuild/Contents/Resources/updater.icns", "firefox.icns")):
            self.assertEqual(self.text(UPDATER + name), self.text("browser/branding/brizo/" + icon), name)
        folder = "Brizo-1de4eec8-1241-4177-a864-e594e8d1fb38"
        self.assertIn(f'#  define ROOT_UPDATE_DIR_NAME "{folder}"\n', self.text("toolkit/mozapps/update/common/commonupdatedir.cpp"))
        self.assertIn(f'StrCpy $0 "$0\\{folder}"\n', self.text("toolkit/mozapps/installer/windows/nsis/common.nsh"))

    def test_a_channel_needs_its_key_its_version_and_a_known_platform(self):
        with tempfile.TemporaryDirectory() as empty, unittest.mock.patch.object(ab.updates, "CERTIFICATES", empty):
            with self.assertRaisesRegex(ab.updates.UpdateError, r"beta\.der is missing.*README"):
                ab.apply(self.tree, "macos-arm64", "beta")
        for platform, channel, problem in (("macos-arm64", "stable", f"{BRIZO} does not belong to the channel stable"),
                                           ("macos-arm64", "nightly", "unknown channel"), ("linux-x64", "beta", "no updates for")):
            with self.assertRaisesRegex(ab.updates.UpdateError, problem):
                ab.apply(self.tree, platform, channel)
        self.assertFalse(os.path.exists(os.path.join(self.tree, "mozconfig")))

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
