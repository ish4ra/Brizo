import contextlib
import io
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock as patching

import mock_firefox as mock
import brand
import updates
import win_package

NAMES = brand.load()
ZIP = NAMES["MACH_PACKAGE_WINDOWS"]
EXE = b"MZ program" + win_package.SUPPORTED_OS + b"end"


class WindowsPackage(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.dist, self.out, self.metrics = (os.path.join(self.root, n) for n in ("dist", "out", "metrics"))
        self.log = os.path.join(self.root, "package.log")
        with open(os.path.join(mock.GECKO, "policies", "policies.json"), "rb") as f:
            self.files = {"brizo/brizo.exe": EXE, "brizo/xul.dll": b"library", "brizo/distribution/policies.json": f.read()}
        self.mach_says("D:\\a\\_temp\\src\\obj-brizo\\dist\\" + ZIP)
        self.output = os.path.join(self.root, "github-output")
        for change in (patching.patch.object(win_package, "MIN_BYTES", 100),
                       patching.patch.dict(os.environ, {"GITHUB_OUTPUT": self.output})):
            change.start()
            self.addCleanup(change.stop)

    def mach_says(self, path):
        mock.write(self.root, "package.log", f" 0:10 zipping\r\n 1:02.32 Created package: {path}\r\n" if path else "nothing")

    def pack(self, files, name=ZIP):
        os.makedirs(self.dist, exist_ok=True)
        with zipfile.ZipFile(os.path.join(self.dist, name), "w") as z:
            for member, data in files.items():
                z.writestr(member, data)

    def run_quietly(self, function, *args):
        with contextlib.redirect_stdout(io.StringIO()) as text:
            try:
                function(*args)
            except SystemExit as stop:
                return stop.code, text.getvalue()
        return 0, text.getvalue()

    def collect(self):
        return self.run_quietly(win_package.collect, self.dist, self.log, self.out, self.metrics)

    def refused(self, message):
        code, text = self.collect()
        self.assertEqual(code, 1, text)
        self.assertIn("::error::", text)
        self.assertIn(message, text)
        self.assertFalse(os.path.exists(self.output), "a refused package must not reach the next step")

    def test_collect_and_extract(self):
        self.pack(self.files)
        # Other zips that `mach package` leaves next to the real one.
        self.pack({"x": b"y"}, ZIP.replace(".zip", ".xpt_artifacts.zip"))
        code, text = self.collect()
        self.assertEqual(code, 0, text)
        final = NAMES["ARTIFACT_NAME"] + "-windows-x64.zip"
        self.assertEqual(final, f"brizo-0.1.0-beta.1-gecko{NAMES['FIREFOX_VERSION']}-windows-x64.zip")
        with open(self.output, encoding="utf-8") as f:
            package = f.read().strip().removeprefix("pkg=")
        self.assertEqual(os.path.basename(package), final)
        with open(os.path.join(self.out, "SHA256SUMS.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), f"{win_package.sha256(package)} *{final}\n")
        app = os.path.join(self.root, "app")
        code, text = self.run_quietly(win_package.extract, package, app)
        self.assertEqual(code, 0, text)
        self.assertTrue(os.path.isfile(os.path.join(app, "brizo", "brizo.exe")))

    def test_policies_may_have_windows_line_ends(self):
        policies = self.files["brizo/distribution/policies.json"].replace(b"\n", b"\r\n")
        self.pack({**self.files, "brizo/distribution/policies.json": policies})
        self.assertEqual(self.collect()[0], 0)

    def test_policies_depend_on_the_channel(self):
        self.pack({**self.files, "brizo/distribution/policies.json": updates.policies("beta").encode()})
        self.refused("policies.json differs")
        beta = (self.dist, self.log, self.out, self.metrics, "beta")
        self.assertEqual(self.run_quietly(win_package.collect, *beta)[0], 0)
        self.pack(self.files)
        self.assertEqual(self.run_quietly(win_package.collect, *beta)[0], 1)

    def test_wrong_contents(self):
        for message, change in {
            "brizo/brizo.exe is missing": {"brizo/brizo.exe": None},
            "no embedded Windows manifest": {"brizo/brizo.exe": b"MZ"},
            "still a firefox.exe": {"brizo/firefox.exe": b"MZ"},
            "outside the brizo folder: firefox/xul.dll": {"firefox/xul.dll": b"x"},
            "policies.json is missing": {"brizo/distribution/policies.json": None},
            "policies.json differs": {"brizo/distribution/policies.json": b'{"policies": {}}'},
        }.items():
            with self.subTest(message):
                self.pack({k: v for k, v in {**self.files, **change}.items() if v is not None})
                self.refused(message)

    def test_only_the_expected_file_is_taken(self):
        self.pack(self.files, "firefox-200.1.en-US.win64.zip")
        self.refused("not found")
        self.pack(self.files)
        self.mach_says("D:/obj/dist/firefox-200.1.en-US.win64.zip")
        self.refused("mach created 'firefox-200.1.en-US.win64.zip'")

    def test_damaged_or_tiny_files_are_refused(self):
        os.makedirs(self.dist)
        with open(os.path.join(self.dist, ZIP), "wb") as f:
            f.write(b"not a zip" * 100)
        self.refused("not a valid zip")
        with patching.patch.object(win_package, "MIN_BYTES", 20 * 2**20):
            self.refused("need > 20 MiB")

    def test_extract_needs_the_browser(self):
        self.pack({"brizo/xul.dll": b"x"})
        code, text = self.run_quietly(win_package.extract, os.path.join(self.dist, ZIP), os.path.join(self.root, "app"))
        self.assertEqual(code, 1)
        self.assertIn("brizo/brizo.exe missing", text)


if __name__ == "__main__":
    unittest.main()
