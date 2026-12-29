# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The browser has the rules of drm.py, manifests.py and stream_classifier.py a second time, in JavaScript, because
most computers have no Python. This test runs the other tests of these modules once more, writes down every question
that they ask, and compares the answers of both sides."""
import base64
import dataclasses
import importlib.util
import itertools
import json
import pathlib
import re
import shutil
import subprocess
import types
import unittest
import xml.etree.ElementTree

import samples  # noqa: F401 - loads the package
from media_grabber import drm, manifests, stream_classifier

HERE = pathlib.Path(__file__).parent
MODULES = drm, manifests, stream_classifier
LIMITS = {(module, name): value for module in MODULES for name, value in vars(module).items() if name.startswith("MAX_")}


def plain_track(track):
    return dataclasses.asdict(track)


def plain_response(response):
    """A response as the browser's modules want it. There, Firefox itself reads the name out of `disposition`."""
    try:
        name = stream_classifier.file_name(response)
        name = "" if name == stream_classifier.file_name(dataclasses.replace(response, disposition="")) else name
    except ValueError:  # not a valid address
        name = ""
    return {"url": response.url, "askedFor": response.asked_for, "contentType": response.content_type, "status": response.status,
            "method": response.method,
            "size": response.size, "contentRange": response.content_range, "fileName": name,
            "text": response.text, "start": base64.b64encode(response.start).decode()}


def plain_stream(stream):
    tracks = [] if stream.protected or not stream.manifest else stream.manifest.tracks
    return {"kind": str(stream.kind), "url": stream.url, "name": stream.name, "mime_type": stream.mime_type, "size": stream.size,
            "duration": stream.duration, "is_live": stream.is_live, "protected": stream.protected, "problem": bool(stream.problem),
            "unchecked": stream.unchecked(*(track.playlist for track in tracks if track.playlist)),
            "tracks": [plain_track(track) for track in tracks]}


def plain_element(element):
    return [element.tag.rpartition("}")[2], {name.rpartition("}")[2]: value for name, value in element.attrib.items()},
            element.text or "", [plain_element(child) for child in element]]


def comparable(answer):
    """Only addresses with http and https are ever loaded. How the others are written does not matter."""
    if isinstance(answer, dict):
        return {name: comparable(value) for name, value in answer.items()}
    if isinstance(answer, list):
        return [comparable(value) for value in answer]
    if isinstance(answer, str) and (scheme := re.match(r"(?!https?:)[a-z][a-z0-9+.-]*:", answer)):
        return scheme[0]
    return answer


class Recorder:
    """Puts itself in front of the functions and writes down what goes in and what comes out."""

    def __init__(self):
        self.questions, self.answers, self.documents = [], [], {}

    def ask(self, name, values, function):
        if any(getattr(module, limit) != value for (module, limit), value in LIMITS.items()):
            return  # The test works with other limits at the moment.
        try:
            answer = {"result": function()}
        except drm.Protected as error:
            answer = {"error": "Protected", "system": error.system}
        except manifests.UnreadableManifest:
            answer = {"error": "UnreadableManifest", "system": None}
        self.questions.append([name, values])
        self.answers.append(answer)

    def note_document(self, text):
        try:
            self.documents[text.lstrip("\ufeff \t\r\n")] = plain_element(xml.etree.ElementTree.fromstring(text.lstrip("\ufeff \t\r\n")))
        except (xml.etree.ElementTree.ParseError, ValueError):
            pass  # The browser's own parser refuses it as well.

    def function(self, name, original, to_plain=lambda value: value):
        def recorded(*values):
            self.ask(name, [to_plain(value) for value in values], lambda: original(*values))
            return original(*values)
        return recorded

    def reader(self, name, original):
        def recorded(text, url):
            def read():
                manifest, parts = original(text, url)
                return {"tracks": [plain_track(track) for track in manifest.tracks], "playlists": manifest.playlists,
                        "duration": manifest.duration, "is_live": manifest.is_live, "parts": list(itertools.islice(parts, 3000))}
            if name == "read_dash":
                self.note_document(text)
            self.ask(name, [text, url], read)
            return original(text, url)
        return recorded

    def tabs(self):
        recorder, original = self, stream_classifier.TabStreams

        class Recorded(original):
            def __init__(self):
                super().__init__()
                self._steps = {}  # tab -> (steps, what the tab offers after each of them)

            def _after(self, tab, step, value):
                if tab not in self._steps:
                    self._steps[tab] = [], []
                    recorder.questions.append(["tab", [self._steps[tab][0]]])
                    recorder.answers.append({"result": self._steps[tab][1]})
                steps, answers = self._steps[tab]
                steps.append([step, value])
                answers.append({"protected": self.protection(tab), "streams": [plain_stream(stream) for stream in self.streams(tab)]})

            def add(self, tab, response):
                if response.text is not None and "<" in response.text:
                    recorder.note_document(response.text)
                stream = super().add(tab, response)
                self._after(tab, "add", plain_response(response))
                return stream

            def protect(self, tab, key_system):
                super().protect(tab, key_system)
                self._after(tab, "protect", key_system)

            def forget(self, tab):
                super().forget(tab)
                self._after(tab, "forget", None)
        return Recorded


def record():
    """Everything that the tests of the three modules ask."""
    recorder, encode = Recorder(), lambda data: base64.b64encode(data).decode()

    def put_in_front(functions):
        """The same functions, but the recorder stands in front of those that the browser has as well."""
        front = {name: recorder.reader(name, functions[name]) for name in ("read_hls", "read_dash") if name in functions}
        front |= {name: recorder.function(name, functions[name], to_plain) for name, to_plain in (
            ("name_of_system", str), ("check_hls_key", lambda value: value), ("check_media", encode), ("address", str),
            ("classify", plain_response), ("file_name", plain_response), ("total_size", plain_response)) if name in functions}
        return front | ({"TabStreams": recorder.tabs()} if "TabStreams" in functions else {})

    suite, results = unittest.TestSuite(), unittest.TestResult()
    for name in ("test_drm", "test_manifests", "test_stream_classifier"):
        spec = importlib.util.spec_from_file_location(f"recorded_{name}", HERE / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if name == "test_drm":  # It calls the functions through their modules.
            for part in (drm, manifests):
                setattr(module, part.__name__.rpartition(".")[2], types.SimpleNamespace(**vars(part) | put_in_front(vars(part))))
        else:
            vars(module).update(put_in_front(vars(module)))
        for case in unittest.defaultTestLoader.loadTestsFromModule(module):
            # The limits are smaller in that test. test_limits below looks at the real ones.
            suite.addTests(test for test in case if test.id().rpartition(".")[2] != "test_limits")
    suite.run(results)
    return recorder, results


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class BrowserSide(unittest.TestCase):
    maxDiff = 3000

    def compare(self, recorder):
        """Ask the browser's side the same questions."""
        run = subprocess.run(["node", HERE / "browser_side.mjs"], capture_output=True, encoding="utf-8",
                             input=json.dumps({"questions": recorder.questions, "documents": recorder.documents}))
        self.assertEqual(run.returncode, 0, run.stderr)
        answers = json.loads(run.stdout)
        self.assertEqual(len(answers), len(recorder.questions))
        for (name, values), expected, answer in zip(recorder.questions, json.loads(json.dumps(recorder.answers)), answers):
            with self.subTest(name=name, values=str(values)[:300]):
                self.assertEqual(comparable(expected), comparable(answer))

    def test_the_browser_gives_the_same_answers(self):
        recorder, results = record()
        self.assertTrue(results.wasSuccessful(), results.failures + results.errors)
        self.assertGreater(len(recorder.questions), 300)
        # A file on the disk has to give the same answer as the same bytes in the memory.
        for (name, values), answer in list(zip(recorder.questions, recorder.answers)):
            if name == "check_media":
                recorder.questions.append(["check_file", values])
                recorder.answers.append(answer)
        self.compare(recorder)

    def test_limits(self):
        recorder = Recorder()
        names = {name: getattr(module, name) for module, name in (
            (manifests, "MAX_SIZE"), (manifests, "MAX_PARTS"), (manifests, "MAX_ADDRESS"),
            (stream_classifier, "MAX_STREAMS"), (stream_classifier, "MAX_CONTENTS"))}
        # Images, one video that still finds room, and one playlist that is too large
        recorder.ask("limits", [], lambda: names | {"streams": stream_classifier.MAX_STREAMS + 2, "problem": "too-large"})
        self.compare(recorder)


if __name__ == "__main__":
    unittest.main()
