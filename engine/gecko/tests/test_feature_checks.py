"""The decisions of feature_checks.py, and what it gives the browser to read. Here, the scripts are only checked
for mistakes in their grammar. They run in a real browser (smoke_test.py). The checks of the Media Grabber and of
the PIN lock have tests of their own."""
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

import mock_firefox as mock
import acceptance
import brand
import brizo_pictures
import feature_checks as features
import generate_icons
import lock_checks
import lock_screen_check
import media_checks
import smoke_test

NAMES = brand.load()
ICONS = generate_icons.build()
SIGN = "chrome://global/skin/icons/highlights.svg"
LINKS = [NAMES[key] for key in ("REPOSITORY_URL", "GITHUB_SPONSORS_URL", "PATREON_URL", "KOFI_URL")]
REFUSED = {"error": "ERROR_SIGNEDSTATE_REQUIRED", "isRefused": True, "isInstallable": False}
ELSEWHERE = {"media_grabber": media_checks, "media_protected": media_checks, "pin_lock": lock_checks}


def put(folder, name, data):
    mock.write(folder, name, data)
    return os.path.join(folder, name)


class Browser:
    """Stands in for Marionette. `answers` belong to the scripts, by their names in feature_checks.py."""

    def __init__(self, **answers):
        self.asked = []
        self.answers = {
            "READ_ICONS": {name: {"sha256": hashlib.sha256(ICONS[source]).hexdigest(), "edge": 0, "covered": 0.24}
                           for name, source in features.LOGOS.items()},
            "READ_AI_SIGN": {"signs": [SIGN, SIGN], "pictures": {SIGN: f'<svg><path d="{brizo_pictures.controls()}"/></svg>'}},
            "READ_SUPPORT": {"menu": ["Support Brizo"], "links": [{"href": link, "label": "A"} for link in LINKS], "others": []},
            "CHECK_PACKAGE": {"isTaken": True, "address": "about:chrome-extensions?file=1", "error": None, "name": "Test notes",
                              "verdict": {"type": "warning", "heading": "In part"}, "findings": ["chrome.sidePanel"]},
            "CONVERT_PACKAGE": REFUSED,
            "FIND_EDITION": {"id": features.UBLOCK[1], "name": "uBlock Origin", "error": False, "icon": True},
            "READ_ERRORS": [], **answers}
        self.manifest = {"browser_specific_settings": {"gecko": {"id": "a@b"}}}

    def allow(self, seconds):
        self.asked.append("allow")

    def cmd(self, name, params=None):
        self.asked.append(name)
        return {"value": ""}

    def chrome_js(self, script, args=()):
        if "toFileURI" in script:
            return "file:///" + args[0]
        if script == features.script("closeTabs();"):
            return None
        [name] = [name for name in self.answers if features.script(getattr(features, name)) == script]
        self.asked.append(name)
        answer = copy.deepcopy(self.answers[name])
        if isinstance(answer, Exception):
            raise answer
        if name == "CONVERT_PACKAGE":
            with open(args[1], "wb") as f:
                f.write(features.crx_builder.make_zip({"manifest.json": json.dumps(self.manifest)}))
        return answer


class Checks(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        drawing = unittest.mock.patch.object(generate_icons, "build", return_value=ICONS)  # once is enough
        drawing.start()
        self.addCleanup(drawing.stop)
        for size in features.LINUX_SIZES:
            mock.write(self.folder, f"browser/chrome/icons/default/default{size}.png", ICONS[f"default{size}.png"])

    def run_checks(self, browser=None, elsewhere=(), **answers):
        """`elsewhere`: {check of another module: what it returns or raises}"""
        report, elsewhere = smoke_test.Report(self.folder), dict(elsewhere)
        right, folders = ([], "right"), []

        @contextlib.contextmanager
        def unfinished(_m, folder):
            folders.append(folder)
            yield lambda: elsewhere.get("media_unfinished", right) if os.path.isdir(folder) else (["too late"], "")
        with contextlib.ExitStack() as patches, contextlib.redirect_stdout(io.StringIO()):
            for name, module in ELSEWHERE.items():
                patches.enter_context(unittest.mock.patch.object(module, name, side_effect=[elsewhere.get(name, right)]))
            patches.enter_context(unittest.mock.patch.object(media_checks, "unfinished", unfinished))
            with features.run(browser or Browser(**answers), os.path.join(self.folder, "brizo"), self.folder, NAMES, report):
                self.assertNotIn("media_unfinished", [result["check"] for result in report.results], "the browser has not ended yet")
        self.assertFalse(os.path.exists(folders[0]))
        return {result["check"]: result["status"] for result in report.results}, report.results

    def failed(self, **answers):
        return [name for name, status in self.run_checks(**answers)[0].items() if status == "fail"]

    def test_everything_passes(self):
        statuses, _ = self.run_checks()
        # smoke_test.py does pin_lock_start, because it starts the browser.
        self.assertEqual(statuses, dict.fromkeys({*features.CHECKS, "firefox_edition"} - {"pin_lock_start"}, "pass"))

    def test_the_gate_demands_every_check(self):
        self.assertEqual(features.CHECKS, acceptance.FEATURES)

    def test_a_check_that_breaks_has_failed_and_does_not_stop_the_others(self):
        self.assertEqual(self.failed(READ_SUPPORT=RuntimeError("no such page")), ["support_page"])
        statuses, _ = self.run_checks(elsewhere={"media_grabber": RuntimeError("x"), "pin_lock": (["it is open"], ""),
                                                 "media_unfinished": (["a file is left"], "")}, FIND_EDITION=RuntimeError("no network"))
        wrong = {name: status for name, status in statuses.items() if status != "pass"}
        self.assertEqual(wrong, {"media_grabber": "fail", "pin_lock": "fail", "media_unfinished": "fail", "firefox_edition": "not-verified"})
        self.assertEqual(len(statuses), len(features.CHECKS))

    def test_icon(self):
        good = Browser().answers["READ_ICONS"]
        for change in ({"sha256": "0" * 64}, {"edge": 255}, {"covered": 1.0}, {"covered": 0.0}):
            for name in ("icon128.png", "about-logo-private.png"):
                self.assertEqual(self.failed(READ_ICONS={**good, name: {**good[name], **change}}), ["app_icon"], (name, change))
        mock.write(self.folder, "browser/chrome/icons/default/default64.png", ICONS["default48.png"])
        self.assertEqual(self.failed(), ["app_icon"])

    def test_stars(self):
        for answer in ({"signs": [SIGN, ""], "pictures": {}}, {"signs": [SIGN, SIGN], "pictures": {SIGN: '<svg><path d="M1 2"/></svg>'}}):
            self.assertEqual(self.failed(READ_AI_SIGN=answer), ["no_ai_stars"])

    def test_support_page(self):
        good = Browser().answers["READ_SUPPORT"]
        for change in ({"links": good["links"][:2]}, {"links": good["links"][::-1]}, {"menu": []}, {"others": ["https://example.com/"]},
                       {"links": [*good["links"][:2], {"href": "https://github.com/sponsors/somebody", "label": ""}]}):
            self.assertEqual(self.failed(READ_SUPPORT={**good, **change}), ["support_page"], change)

    def test_chrome_extensions(self):
        good = Browser().answers["CHECK_PACKAGE"]
        for change in ({"isTaken": False}, {"address": "about:addons"}, {"error": "A signature of the package is invalid."},
                       {"name": None}, {"verdict": None}, {"findings": []}):
            self.assertEqual(self.failed(CHECK_PACKAGE={**good, **change}), ["chrome_extensions"], change)
        # This one would be a hole in Firefox's protection.
        for change in ({"isRefused": False, "error": "null"}, {"isInstallable": True}):
            self.assertEqual(self.failed(CONVERT_PACKAGE={**REFUSED, **change}), ["chrome_extensions"], change)
        browser = Browser()
        browser.manifest = {}
        self.assertEqual(self.run_checks(browser)[0]["chrome_extensions"], "fail")

    def test_own_code(self):
        self.assertEqual(self.failed(READ_ERRORS=["TypeError: x is undefined (MediaPanel.sys.mjs:12)"]), ["own_code"])

    def test_firefox_edition_never_fails(self):
        for answer in ({"id": None, "name": None, "error": True}, {"id": "other@example", "name": "Other", "error": False}):
            statuses, _ = self.run_checks(FIND_EDITION={**answer, "icon": False})
            self.assertEqual(statuses["firefox_edition"], "not-verified")
            self.assertNotIn("fail", statuses.values())
        statuses, _ = self.run_checks(FIND_EDITION={**Browser().answers["FIND_EDITION"], "icon": False})
        self.assertEqual(statuses["firefox_edition"], "pass")


class Scripts(unittest.TestCase):
    """The scripts of all checks in the running browser"""

    def each(self):
        for module in (features, media_checks, lock_checks, lock_screen_check):
            with open(module.__file__, encoding="utf-8") as f:
                text = f.read()
            names = [name for name in re.findall(r'^([A-Z_]+) = """$', text, re.M) if name != "TOOLS"]
            self.assertGreater(len(names), 2, module)
            for name in names:
                yield module, name, text

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_grammar(self):
        """A script that the browser can't read would turn a check that may be left open into "not-verified"."""
        code = "".join(f"async function {name}{i}() {{ {module.script(getattr(module, name))} }}\n"
                       for i, (module, name, _) in enumerate(self.each()))
        run = subprocess.run(["node", "--check", "-"], input=code, capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_every_script_is_used(self):
        for _, name, text in self.each():
            self.assertGreater(len(re.findall(rf"\b{name}\b", text)), 1, name)


class PackagedIcon(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)

    def test_macos(self):
        resources = os.path.join(self.folder, "Resources")
        check = lambda: features.packaged_icon("/x/Brizo.app/Contents/MacOS/brizo", resources, ICONS)  # noqa: E731
        mock.write(resources, "firefox.icns", ICONS["firefox.icns"])
        self.assertEqual(check(), [])
        mock.write(resources, "Assets.car", b"x")
        self.assertEqual(check(), ["there is an Assets.car"])
        mock.write(resources, "firefox.icns", ICONS["document.icns"])
        self.assertEqual(len(check()), 2)

    def test_windows(self):
        def program(*names):
            pictures = [picture for name in names for _, picture in features.ico_pictures(ICONS[name])]
            return put(self.folder, "Brizo.exe", b"MZ" + b"some code".join(pictures) + b"more code")
        check = lambda path: features.packaged_icon(path, self.folder, ICONS)  # noqa: E731
        self.assertEqual(check(program("firefox.ico", "pbmode.ico")), [])
        self.assertEqual(len(check(program("pbmode.ico"))), len(generate_icons.WINDOWS_SIZES))
        self.assertEqual(len(check(program("firefox.ico"))), len(generate_icons.WINDOWS_SIZES))

    def test_the_pictures_of_an_ico_file(self):
        pictures = features.ico_pictures(ICONS["firefox.ico"])
        self.assertEqual([size for size, _ in pictures], sorted(generate_icons.WINDOWS_SIZES, key=[s for s, _ in pictures].index))
        self.assertEqual(sum(len(picture) for _, picture in pictures) + 6 + 16 * len(pictures), len(ICONS["firefox.ico"]))


class Material(unittest.TestCase):
    def test_package(self):
        """The made-up package is a real one, after the tested rules of features/crx-bridge."""
        crx3 = features.crx_builder.crx3
        package = crx3.load(features.crx_builder.make_crx(features.EXTENSION))
        self.assertRegex(package.extension_id, "^[a-p]{32}$")


if __name__ == "__main__":
    unittest.main()
