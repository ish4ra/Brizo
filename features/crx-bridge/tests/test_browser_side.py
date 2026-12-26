# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The browser has the whole bridge a second time, in JavaScript, because most computers have no Python. This test runs
the other tests once more, writes down every question that they ask, and compares the answers of both sides."""
import base64
import dataclasses
import importlib.util
import io
import json
import pathlib
import random
import shutil
import struct
import subprocess
import tempfile
import types
import unittest
import zipfile
from unittest import mock

from crx_builder import crx3, make_crx, make_zip
import code_scan
import compatibility
import manifest_converter

HERE = pathlib.Path(__file__).parent
LIMITS = {name: value for name, value in vars(crx3).items() if name.startswith("MAX_")}
CHECK_NAME, COPY = crx3.check_name, crx3.Archive.copy


def encode(data):
    return base64.b64encode(data.encode() if isinstance(data, str) else data).decode()


def answer(ask):
    try:
        return {"result": ask()}
    except crx3.CrxError as error:
        return {"error": str(error)}


def plain_package(package):
    return {"extension_id": package.extension_id, "signers": sorted(package.signers),
            "files": [[name, answer(lambda name=name: encode(package.archive[name]))] for name in package.archive]}


def plain_assessment(assessment):
    return {**dataclasses.asdict(assessment), "support": assessment.support.name.lower()}


def plain_conversion(conversion):
    return {"extension_id": conversion.extension_id, "addon_id": conversion.addon_id, "name": conversion.name,
            "version": conversion.manifest["version"], "manifest_version": conversion.manifest["manifest_version"],
            "firefox_edition": conversion.firefox_edition, "score": conversion.score, "verdict": conversion.verdict,
            "findings": [plain_assessment(finding) for finding in conversion.findings], "native": conversion.native,
            "manifest": conversion.manifest,
            "added_files": {name: content.decode() for name, content in conversion.added_files.items()}}


class Recorder:
    """Puts itself in front of the functions and writes down what goes in and what comes out."""

    def __init__(self):
        self.questions, self.answers = [], []

    def ask(self, name, values, function):
        if ({limit: getattr(crx3, limit) for limit in LIMITS} != LIMITS or crx3.check_name is not CHECK_NAME
                or crx3.Archive.copy is not COPY):
            return  # The test works with other limits or without a check at the moment.
        result = answer(function)  # This may ask other questions first.
        self.questions.append([name, values])
        self.answers.append(result)

    def function(self, name, original, to_plain=lambda value: value):
        def recorded(*values):
            self.ask(name, list(values), lambda: to_plain(original(*values)))
            return original(*values)
        return recorded

    def pattern(self, name, original):
        return types.SimpleNamespace(pattern=original.pattern, search=self.function(
            name, original.search, lambda match: match is not None))

    def load(self, data, required_signers=()):
        self.ask("open", [encode(data)], lambda: plain_package(LOAD(data)))
        return LOAD(data, required_signers)

    def parse_manifest(self, data):
        self.ask("parse_manifest", [encode(data)], lambda: PARSE_MANIFEST(data))
        return PARSE_MANIFEST(data)

    def convert(self, manifest, extension_id, files):
        def ask():
            return plain_conversion(CONVERT(json.loads(json.dumps(manifest)), extension_id, files))
        self.ask("convert", [json.loads(json.dumps(manifest)), extension_id, [[name, encode(files[name])] for name in files]], ask)
        return CONVERT(manifest, extension_id, files)


LOAD, CONVERT, PARSE_MANIFEST = crx3.load, manifest_converter.convert, manifest_converter.parse_manifest


def record():
    """Everything that the tests of the other modules ask."""
    recorder = Recorder()
    front = {
        "scan": recorder.function("scan", code_scan.scan),
        "imported_names": recorder.function("imported_names", code_scan.imported_names, list),
        "WORKER_EVENTS": recorder.pattern("worker_events", code_scan.WORKER_EVENTS),
        "WORKER_FUNCTIONS": recorder.pattern("worker_functions", code_scan.WORKER_FUNCTIONS),
        "namespace_of": recorder.function("namespace_of", compatibility.namespace_of, list),
        "exists_in_gecko": recorder.function("exists_in_gecko", compatibility.exists_in_gecko),
        "finds_out": recorder.function("finds_out", compatibility.finds_out),
        "convert": recorder.convert, "parse_manifest": recorder.parse_manifest}

    def assess(name, version=3):
        recorder.ask("assess", [name, version], lambda: plain_assessment(compatibility.assess(name, version)))
        return compatibility.assess(name, version)
    front["assess"] = assess

    suite, results = unittest.TestSuite(), unittest.TestResult()
    for name in ("test_crx3", "test_compatibility", "test_code_scan", "test_manifest_converter"):
        spec = importlib.util.spec_from_file_location(f"recorded_{name}", HERE / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        vars(module).update({key: value for key, value in front.items() if key in vars(module)})
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
    with mock.patch.object(crx3, "load", recorder.load), mock.patch.object(manifest_converter, "convert", recorder.convert), \
            mock.patch.object(manifest_converter, "parse_manifest", recorder.parse_manifest):
        suite.run(results)
    return recorder, results


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class BrowserSide(unittest.TestCase):
    maxDiff = 3000

    def answers(self, questions):
        """Ask the browser's side."""
        run = subprocess.run(["node", HERE / "browser_side.mjs"], capture_output=True, encoding="utf-8",
                             input=json.dumps(questions))
        self.assertEqual(run.returncode, 0, run.stderr[-3000:])
        answers = json.loads(run.stdout)
        self.assertEqual(len(answers), len(questions))
        return answers

    def compare(self, recorder):
        expected = json.loads(json.dumps(recorder.answers))
        for (name, values), wanted, found in zip(recorder.questions, expected, self.answers(recorder.questions)):
            with self.subTest(name=name, values=str(values)[:300]):
                self.assertEqual(wanted, found)

    def test_the_browser_gives_the_same_answers(self):
        recorder, results = record()
        self.assertTrue(results.wasSuccessful(), results.failures + results.errors)
        asked = {name for name, _ in recorder.questions}
        self.assertEqual({"open", "parse_manifest", "convert", "scan", "imported_names", "worker_events", "worker_functions",
                          "assess", "exists_in_gecko", "finds_out", "namespace_of"}, asked)
        self.assertGreater(len(recorder.questions), 1500)
        self.compare(recorder)

    def test_every_name_is_judged_alike(self):
        recorder = Recorder()
        names = {*compatibility.KNOWN, *compatibility.GECKO["permissions"], *compatibility.GECKO["optional_permissions"], *(
            f"{api}.{member}" for api, entry in compatibility.GECKO["apis"].items()
            for kind in ("members", "mv2_only", "mv3_only", "unsupported") for member in entry[kind])}
        self.assertGreater(len(names), 600)
        for name in sorted(names):
            for version in (2, 3):
                recorder.ask("assess", [name, version], lambda: plain_assessment(compatibility.assess(name, version)))
        self.compare(recorder)

    def test_limits(self):
        files, unpacked, read = (LIMITS[f"MAX_{name}"] for name in ("FILES", "UNPACKED_SIZE", "READ_SIZE"))
        limits, *answers = self.answers([
            ["limits", []], ["check_sizes", [files, 0]], ["check_sizes", [files + 1, 0]], ["check_sizes", [1, unpacked]],
            ["check_sizes", [2, unpacked // 2 + 1]], ["check_read_size", [read]], ["check_read_size", [read + 1]]])
        self.assertEqual({"result": LIMITS}, limits)
        self.assertEqual(["result", "error"] * 3, [next(iter(answer)) for answer in answers])

    def test_damaged_archives(self):
        """One side may refuse what the other one can still read. But they never read different names or contents.
        The signature is valid each time, so only the checks of the archive are left."""
        packages, source = [], random.Random(5)
        good = make_zip({"manifest.json": "{}", "a/b.js": "chrome.tabs.query()" * 9, "ä.txt": "x"})
        for _ in range(400):
            data = bytearray(good)
            for _ in range(source.randint(1, 3)):
                data[source.randrange(len(data))] = source.choice((0, 1, 0x2F, 0x7F, 0x80, 0xFF, source.randrange(256)))
            packages.append(make_crx({}, archive=bytes(data[:source.choice((None, None, None, -1, -30))])))
        both = same = 0
        for package, found in zip(packages, self.answers([["open", [encode(package)]] for package in packages])):
            wanted = answer(lambda: plain_package(LOAD(package)))
            if "error" in wanted or "error" in found:
                continue
            both += 1
            with self.subTest(package=encode(package)):
                self.assertEqual([name for name, _ in wanted["result"]["files"]], [name for name, _ in found["result"]["files"]])
                for (_, content), (_, other) in zip(wanted["result"]["files"], found["result"]["files"]):
                    if "error" not in content and "error" not in other:
                        same += 1
                        self.assertEqual(content, other)
        self.assertTrue(80 < both < 360 and same > 200, (both, same))

    def test_names_that_are_not_marked_as_utf_8(self):
        archive = make_zip({"ä.js": "x"})
        for offset in (6, archive.index(b"PK\1\2") + 8):
            self.assertEqual(8, archive[offset + 1] & 8)
            archive = archive[:offset + 1] + b"\0" + archive[offset + 2:]
        package = make_crx({}, archive=archive)
        self.assertEqual(["ä.js"], list(LOAD(package).archive))
        recorder = Recorder()
        recorder.ask("open", [encode(package)], lambda: plain_package(LOAD(package)))
        self.compare(recorder)

    def test_the_converted_package(self):
        files = {"manifest.json": {"manifest_version": 3, "name": "Tést", "version": "1", "background": {"service_worker": "ü/sw.js"}},
                 "ü/sw.js": "importScripts('z.js')", "ü/z.js": "z()", "img/a.png": b"\x89PNG" * 999, "empty": "",
                 "_metadata/verified_contents.json": "[]", "META-INF/mozilla.rsa": "not a signature", "META-INF/manifest.mf": ""}
        crx = make_crx(files)
        [found] = self.answers([["write_xpi", [encode(crx)]]])
        package = LOAD(crx)
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder, "a.xpi")
            manifest_converter.write_xpi(package.archive, manifest_converter.convert_package(package), path)
            with zipfile.ZipFile(path) as expected, zipfile.ZipFile(io.BytesIO(base64.b64decode(found["result"]))) as xpi:
                self.assertIsNone(xpi.testzip())
                self.assertEqual(expected.namelist(), xpi.namelist())
                self.assertEqual(json.loads(expected.read("manifest.json")), json.loads(xpi.read("manifest.json")))
                for name in expected.namelist()[1:]:
                    self.assertEqual(expected.read(name), xpi.read(name), name)
                for entry, wanted in zip(xpi.infolist(), expected.infolist()):
                    self.assertEqual((wanted.date_time, wanted.external_attr, wanted.create_system),
                                     (entry.date_time, entry.external_attr, entry.create_system))

    def test_an_archive_of_unpacked_files(self):
        files = {"manifest.json": b"{}", "deep/ä.js": b"a()" * 5000, "empty": b"", "noise": random.Random(1).randbytes(70_000)}
        [found] = self.answers([["write_archive", [[[name, encode(content)] for name, content in files.items()]]]])
        data = base64.b64decode(found["result"])
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(files, {name: archive.read(name) for name in archive.namelist()})
        self.assertLess(len(data), 72_000, "it is compressed")
        self.assertEqual(struct.pack("<I", 0x04034B50), data[:4])


if __name__ == "__main__":
    unittest.main()
