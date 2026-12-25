# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import base64
import contextlib
import io
import json
import os
import pathlib
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from samples import DASH, MASTER, PIECES, SITE, WIDEVINE, hls, mp4, pssh
from media_grabber import native_host, orchestrator
from media_grabber.drm import Protected
from media_grabber.native_host import MAX_OUTGOING, Host, ProtocolError, encode_message, read_message
from media_grabber.orchestrator import DownloadFailed

PAGE = "https://page.example/watch"
SECONDS = 10


class Framing(unittest.TestCase):
    def test_messages_have_their_length_in_front(self):
        data = encode_message({"id": 1, "result": "é\ud800😀"})
        self.assertEqual(len(data) - 4, struct.unpack("=I", data[:4])[0])
        self.assertEqual({"id": 1, "result": "é\ud800😀"}, json.loads(data[4:]))
        self.assertTrue(data[4:].isascii())

    def test_messages_are_read_one_after_another(self):
        stream = io.BytesIO(encode_message({"id": 1}) + encode_message({"id": 2}) + struct.pack("=I", 0))
        self.assertEqual([b'{"id":1}', b'{"id":2}', b"", None], [read_message(stream) for _ in range(4)])

    def test_broken_connections(self):
        for data in (b"\1", b"\0\0\0", struct.pack("=I", 10) + b"{}", struct.pack("=I", native_host.MAX_INCOMING + 1) + b"{}", b"\xff" * 100):
            with self.subTest(data[:8]), self.assertRaises(ProtocolError):
                read_message(io.BytesIO(data))

    def test_firefox_would_refuse_a_longer_message(self):
        with self.assertRaisesRegex(Exception, "too long"):
            encode_message("a" * MAX_OUTGOING)
        self.assertEqual(MAX_OUTGOING + 4, len(encode_message("a" * (MAX_OUTGOING - 2))))

    def test_values_that_are_no_json(self):
        with self.assertRaises(ValueError):
            encode_message(float("nan"))


class FakeDownloader:
    """Takes note of the jobs. A download ends as soon as the test allows it."""

    def __init__(self):
        self.jobs, self.go, self.closed, self.probed = [], threading.Event(), False, []

    def check(self, job):
        pass

    def run(self, download_id, job, control):
        self.jobs.append(job)
        control.on_stop(self.go.set)
        self.go.wait(SECONDS)

    def save(self, download_id, job):
        return [f"{job.name}.mp4"]

    def discard(self, download_id):
        pass

    def probe(self, url):
        self.probed.append(url)
        if "drm" in url:
            raise Protected("found by yt-dlp")
        if "broken" in url:
            raise ZeroDivisionError
        return {"title": "Film", "formats": []}

    def close(self):
        self.closed = True


class Case(unittest.TestCase):
    def setUp(self):
        self.answers, self.arrived = [], threading.Condition()
        self.downloader = FakeDownloader()
        self.host = Host(self.downloader, self.receive)
        self.addCleanup(self.host.close)

    def receive(self, data):
        with self.arrived:
            self.answers.append(json.loads(data[4:]))
            self.arrived.notify_all()

    def send(self, data):
        """Send bytes and return the answer."""
        count = len(self.answers)
        self.host.handle(data)
        with self.arrived:
            self.assertTrue(self.arrived.wait_for(lambda: len(self.answers) > count, SECONDS))
            return self.answers[-1]

    def ask(self, method, **params):
        answer = self.send(json.dumps({"id": 7, "method": method, "params": params}).encode())
        self.assertEqual({"id", "result"}, set(answer), answer)
        return answer["result"]

    def refused(self, method, /, **params):
        """The error for a request that must fail."""
        answer = self.send(json.dumps({"id": 7, "method": method, "params": params}).encode())
        self.assertEqual({"id", "error"}, set(answer), answer)
        return answer["error"]

    def detect(self, name, text=None, tab=1, **others):
        return self.ask("detect_streams", tab=tab, responses=[{"url": SITE + name, "text": text, **others}])["streams"]


class Streams(Case):
    def test_from_a_page_to_a_finished_download(self):
        stream, = self.detect("master.m3u8", MASTER)
        self.assertEqual(("hls", "master.m3u8", None, []), (stream["kind"], stream["name"], stream["protected"], stream["unchecked"]))
        self.assertEqual([("audio-0", None, "en"), ("audio-1", None, "de"), ("video-2", 360, ""), ("video-3", 1080, "")],
                         [(track["id"], track["height"], track["language"]) for track in stream["tracks"]])
        error = self.refused("enqueue_download", stream=stream["id"])
        self.assertEqual(("content_needed", [SITE + "1080.m3u8", SITE + "en.m3u8"]), (error["code"], error["urls"]))
        for name in ("1080.m3u8", "en.m3u8"):
            self.assertEqual(1, len(self.detect(name, hls(*PIECES))))
        download = self.ask("enqueue_download", stream=stream["id"], name="Film")
        self.assertEqual(("Film", "downloading"), (download["name"], download["state"]))
        self.assertEqual("paused", self.ask("pause", download=download["id"])["state"])
        self.downloader.go.clear()
        self.ask("resume", download=download["id"])
        self.downloader.go.set()
        self.assertTrue(self.host._queue.wait(SECONDS))
        status, = self.ask("status", download=download["id"])["downloads"]
        self.assertEqual(("completed", ["Film.mp4"]), (status["state"], status["files"]))
        self.assertEqual("not_possible", self.refused("cancel", download=download["id"])["code"])
        self.assertEqual("Film", self.downloader.jobs[0].name)

    def test_drm_is_refused(self):
        protected = hls('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://x",KEYFORMAT="com.apple.streamingkeydelivery"', *PIECES)
        file = {"content_type": "video/mp4", "start": base64.b64encode(mp4(pssh(WIDEVINE))).decode()}
        for name, text, others, system in (("a.m3u8", protected, {}, "FairPlay"), ("a.mp4", None, file, "Widevine")):
            stream, = self.detect(name, text, tab=len(name) + len(system), **others)
            self.assertEqual((system, [], []), (stream["protected"], stream["tracks"], stream["unchecked"]))
            error = self.refused("enqueue_download", stream=stream["id"])
            self.assertEqual("protected", error["code"])
            self.assertIn(system, error["message"])
        self.assertEqual([], self.downloader.jobs)

    def test_a_page_that_uses_drm(self):
        stream, = self.detect("film.mp4", content_type="video/mp4")
        result = self.ask("detect_streams", tab=1, key_system="com.widevine.alpha")
        self.assertEqual(("Widevine", "Widevine"), (result["protected"], result["streams"][0]["protected"]))
        for refused in (self.refused("enqueue_download", stream=stream["id"]), self.refused("enqueue_download", url=PAGE, tab=1),
                        self.refused("probe_formats", url=PAGE, tab=1)):
            self.assertEqual("protected", refused["code"])
        self.assertEqual(([], []), (self.downloader.jobs, self.downloader.probed))
        self.assertEqual({"streams": [], "complete": True, "protected": None}, self.ask("detect_streams", tab=1, new_page=True))
        self.ask("probe_formats", url=PAGE, tab=1)

    def test_a_list_that_is_too_long_for_one_message(self):
        texts = [{"url": f"{SITE}{number}.m3u8", "text": MASTER.replace("English", "x" * 300_000)} for number in range(4)]
        films = [{"url": f"{SITE}{number}.mp4"} for number in range(3)]
        result = self.ask("detect_streams", tab=1, responses=films + texts)
        self.assertFalse(result["complete"])
        self.assertEqual(["hls", "hls", "hls", "video", "video", "video"], [stream["kind"] for stream in result["streams"]])

    def test_a_video_of_a_page(self):
        self.assertEqual("Film", self.ask("probe_formats", url=PAGE)["title"])
        self.ask("enqueue_download", url=PAGE, tab=5, format="137", subtitles=["en"], name="Film")
        self.ask("enqueue_download", url=PAGE, audio_only=True, folder=os.path.abspath(os.curdir))
        self.assertEqual(["sound from page.example", "Film"], [download["name"] for download in self.ask("status")["downloads"]])
        self.downloader.go.set()
        self.host._queue.wait(SECONDS)
        job = next(job for job in self.downloader.jobs if job.name == "Film")
        self.assertEqual((PAGE, "137", ("en",), False, None), (job.url, job.format, job.subtitles, job.audio_only, job.folder))
        self.assertEqual({None, pathlib.Path(os.path.abspath(os.curdir))}, {job.folder for job in self.downloader.jobs})
        self.assertEqual("protected", self.refused("probe_formats", url=PAGE + "?drm")["code"])

    def test_dash(self):
        stream, = self.detect("x.mpd", DASH)
        self.assertEqual(8, stream["duration"])
        self.assertEqual("downloading", self.ask("enqueue_download", stream=stream["id"], video="video-1", audio="audio-2")["state"])


class Requests(Case):
    def test_wrong_messages_get_an_answer(self):
        for data in (b"", b"x", b"{", b"\xff\xfe", b"[]", b"1", b"null", b"[" * 100_000, b'{"id": 1e999}', b'{"id": "1"}', b"{}",
                     b'{"id": ' + b"9" * 5000 + b"}", b'{"id": true}', json.dumps({"id": "x" * MAX_OUTGOING}).encode()):
            with self.subTest(data[:20]):
                answer = self.send(data)
                self.assertEqual((None, "bad_request"), (answer["id"], answer["error"]["code"]))

    def test_unknown_methods_and_parameters(self):
        for method in ("nothing", "", "close", "handle", "__init__", "_call", "METHODS", None, 5, ["status"]):
            self.assertEqual("bad_request", self.refused(method)["code"], method)
        self.assertEqual("bad_request", self.send(b'{"id": 1, "method": "status", "params": {"self": 1}}')["error"]["code"])
        for method, params in (("status", {"other": 1}), ("status", {"download": 1}), ("status", {"download": None}),
                               ("pause", {}), ("detect_streams", {}), ("detect_streams", {"tab": True}), ("detect_streams", {"tab": "1"}),
                               ("detect_streams", {"tab": 1.5}), ("detect_streams", {"tab": 1, "responses": {}}),
                               ("detect_streams", {"tab": 1, "new_page": 1}), ("probe_formats", {"url": 1})):
            with self.subTest(method=method, params=params):
                self.assertEqual("bad_request", self.refused(method, **params)["code"])
        answer = self.send(b'{"id": 1, "method": "status", "params": []}')
        self.assertEqual("bad_request", answer["error"]["code"])
        self.assertEqual("not_found", self.refused("pause", download="1")["code"])

    def test_a_very_long_wrong_name_does_not_end_the_program(self):
        self.assertIn("too long", self.refused("status", **{"x" * MAX_OUTGOING: 1})["message"])
        self.ask("status")

    def test_wrong_responses(self):
        for values in ("x", None, {}, {"url": 1}, {"url": SITE, "other": 1}, {"url": SITE, "status": "200"}, {"url": SITE, "size": True},
                       {"url": SITE, "text": ["x"]}, {"url": SITE, "start": "%%%"}, {"url": SITE, "start": "ä"}):
            with self.subTest(values):
                self.assertEqual("bad_request", self.refused("detect_streams", tab=1, responses=[{"url": SITE + "a.mp4"}, values])["code"])
        self.assertEqual([], self.ask("detect_streams", tab=1)["streams"], "a wrong list changes nothing")
        self.assertEqual([], self.detect("x", content_type="text/html", size=None))

    def test_wrong_downloads(self):
        stream, = self.detect("a.mp4")
        for params in ({}, {"stream": stream["id"], "url": PAGE}, {"stream": "unknown"}, {"url": "file:///etc/passwd"}, {"url": "https://[x"},
                       {"url": "x"}, {"url": PAGE, "subtitles": [1]}, {"url": PAGE, "subtitles": ["all"]}, {"url": PAGE, "format": 'a"b'},
                       {"url": PAGE, "folder": "Downloads"}, {"url": PAGE, "folder": os.path.abspath("nowhere")},
                       {"stream": stream["id"], "folder": os.path.abspath(__file__)}, {"url": PAGE, "folder": "/\0"}):
            with self.subTest(params):
                self.assertEqual("bad_request", self.refused("enqueue_download", **params)["code"])
        self.assertEqual([], self.ask("status")["downloads"])

    def test_an_error_nobody_expected(self):
        with contextlib.redirect_stderr(io.StringIO()) as log:
            self.assertEqual({"code": "internal", "message": "Something went wrong in the Media Grabber."},
                             self.refused("probe_formats", url=PAGE + "?broken"))
        self.assertIn("ZeroDivisionError", log.getvalue())
        with mock.patch.object(self.downloader, "check", side_effect=DownloadFailed("No.")):
            self.assertEqual({"code": "failed", "message": "No."}, self.refused("enqueue_download", url=PAGE))

    def test_a_browser_that_has_gone(self):
        host = Host(self.downloader, mock.Mock(side_effect=BrokenPipeError))
        host.handle(b'{"id": 1, "method": "status"}')
        host.close()
        self.assertTrue(self.downloader.closed)


@unittest.skipIf(os.name == "nt", "uses signals and scripts of Unix")
class WholeProgram(unittest.TestCase):
    """Starts the real program and talks to it as Firefox does. A script plays the part of aria2c."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = pathlib.Path(folder.name)
        self.downloads = self.home / "Downloads"
        program = self.home / "bin" / "aria2c"
        program.parent.mkdir()
        program.write_text(f"#!{sys.executable}\n" + """
import sys, time
address, name, *_ = sys.stdin.read().split()
print("noise that isn't meant for the browser", flush=True)
if "endless" in address:
    time.sleep(60)
open(name.removeprefix("out="), "w").write("data")
print("[NOTICE] Download complete: ./media")
""")
        program.chmod(0o700)
        self.process = subprocess.Popen([sys.executable, "-B", pathlib.Path(orchestrator.__file__).parent, "/x/host.json", "media-grabber@example"],
                                        env={**os.environ, "HOME": str(self.home), "PATH": str(program.parent)},
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.process.communicate)
        self.addCleanup(self.process.kill)

    def ask(self, method, **params):
        self.process.stdin.write(encode_message({"id": 1, "method": method, "params": params}))
        self.process.stdin.flush()
        return json.loads(read_message(self.process.stdout))["result"]

    def download(self, name):
        stream = self.ask("detect_streams", tab=1, responses=[{"url": SITE + name}])["streams"][0]
        return self.ask("enqueue_download", stream=stream["id"])

    def test_a_download(self):
        self.assertEqual({"downloads": [], "complete": True}, self.ask("status"))
        download = self.download("film.mp4")
        while (status := self.ask("status", download=download["id"])["downloads"][0])["state"] == "downloading":
            pass
        self.assertEqual(("completed", ["film.mp4"], ""), (status["state"], status["files"], status["error"]))
        self.assertEqual(["film.mp4"], os.listdir(self.downloads))
        self.assertEqual((b"", b""), self.process.communicate(timeout=SECONDS))
        self.assertEqual(0, self.process.returncode)

    def test_nothing_is_left_when_the_browser_closes(self):
        self.download("endless.mp4")
        while not (self.downloads.exists() and os.listdir(self.downloads)):
            pass
        self.process.communicate(timeout=SECONDS)
        self.assertEqual((0, []), (self.process.returncode, os.listdir(self.downloads)))

    def test_nothing_is_left_when_the_program_is_asked_to_end(self):
        self.download("endless.mp4")
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(1, self.process.wait(SECONDS))
        self.assertEqual([], os.listdir(self.downloads) if self.downloads.exists() else [])

    def test_a_broken_connection_ends_the_program(self):
        output, errors = self.process.communicate(b"\xff\xff\xff\xff", timeout=SECONDS)
        self.assertEqual((1, b""), (self.process.returncode, output))
        self.assertIn(b"The limit is", errors)


if __name__ == "__main__":
    unittest.main()
