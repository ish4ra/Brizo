# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import contextlib
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

from crx_builder import crx3, make_crx
import cli

FILES = {"manifest.json": {"manifest_version": 3, "name": "My extension", "version": "1.2",
                           "permissions": ["gcm", "proxy", "tabs"], "background": {"service_worker": "sw.js"}},
         "sw.js": "", "deep/a.js": "a()"}


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.crx = self.folder / "a.crx"
        self.crx.write_bytes(make_crx(FILES))

    def run_cli(self, *arguments):
        """(exit code, standard output, standard error)"""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main([str(argument) for argument in arguments])
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_inspect(self):
        code, out, err = self.run_cli("inspect", self.crx)
        self.assertEqual(0, code)
        for text in ("My extension 1.2", "will only work in part. Compatibility: 33 of 100", "Won't work:", "[gcm]",
                     "Won't work yet (Brizo could add it):", "[proxy]", "Works differently:", "[background]",
                     "Works as in Chrome: tabs", "Nobody has tried the extension."):
            self.assertIn(text, out)
        self.assertIn("Not checked", err)
        self.assertEqual([self.crx], list(self.folder.iterdir()), "nothing is written")

    def test_the_report_as_json(self):
        code, out, _ = self.run_cli("inspect", "--json", self.crx)
        report = json.loads(out)
        self.assertEqual((0, 33, "1.2", 3), (code, report["score"], report["version"], report["manifest_version"]))
        self.assertEqual(["unsupported", "shimmable", "caveat"], [finding["support"] for finding in report["findings"]])
        self.assertEqual(["tabs"], report["native"])
        self.assertTrue(report["addon_id"].endswith("@crx-bridge"))

    def test_convert(self):
        target = self.folder / "a.xpi"
        code, out, _ = self.run_cli("convert", self.crx, target)
        self.assertEqual(0, code)
        self.assertIn("It isn't signed, so Brizo and Firefox refuse to install it.", out)
        with zipfile.ZipFile(target) as xpi:
            self.assertEqual(["sw.js"], json.loads(xpi.read("manifest.json"))["background"]["scripts"])
        code, _, err = self.run_cli("convert", self.crx, target)
        self.assertEqual(1, code)
        self.assertIn("exists already", err)

    def test_extract(self):
        code, out, _ = self.run_cli("extract", self.crx, self.folder / "files")
        self.assertEqual(0, code)
        self.assertIn("3 files", out)
        self.assertEqual("a()", (self.folder / "files" / "deep" / "a.js").read_text())

    def test_problems_are_explained_without_a_traceback(self):
        damaged = self.folder / "damaged.crx"
        damaged.write_bytes(make_crx(FILES)[:-1])
        theme = self.folder / "theme.crx"
        theme.write_bytes(make_crx({"manifest.json": {"manifest_version": 3, "name": "a", "version": "1", "theme": {}}}))
        for path, message in ((damaged, "signature"), (theme, "theme"), (self.folder / "missing.crx", "missing.crx"),
                              (pathlib.Path(__file__), "not a Chrome extension")):
            code, out, err = self.run_cli("inspect", path)
            self.assertEqual((1, ""), (code, out))
            self.assertRegex(err, f"\\AError: .*{message}")
        self.assertEqual(2, self.run_cli("inspect")[0])

    def test_a_firefox_edition_wins(self):
        extension_id = crx3.read(self.crx).extension_id
        answer = json.dumps({"next": None, "results": [{"extension_id": extension_id, "addon_guid": "real@addon"}]})
        with mock.patch.object(cli, "download", return_value=answer):
            code, out, _ = self.run_cli("convert", "--check-amo", self.crx, self.folder / "a.xpi")
        self.assertEqual(3, code)
        self.assertIn("real@addon", out)
        self.assertFalse((self.folder / "a.xpi").exists())
        with mock.patch.object(cli, "download", side_effect=OSError("offline")):
            code, _, err = self.run_cli("inspect", "--check-amo", self.crx)
        self.assertEqual(1, code)
        self.assertIn("could not be loaded", err)

    def test_the_network_is_only_used_when_asked(self):
        with mock.patch.object(cli, "download", side_effect=AssertionError("network used")):
            self.assertEqual(0, self.run_cli("inspect", self.crx)[0])
            self.assertEqual(0, self.run_cli("convert", self.crx, self.folder / "a.xpi")[0])

    def test_it_runs_from_any_folder(self):
        result = subprocess.run([sys.executable, "-B", cli.__file__, "inspect", str(self.crx)], cwd=self.folder,
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("My extension", result.stdout)


if __name__ == "__main__":
    unittest.main()
