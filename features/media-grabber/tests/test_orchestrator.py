# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from samples import DASH, MASTER, PIECES, SITE, SOUND, WIDEVINE, adaptation_set, dash, hls, mp4, pssh, response
from media_grabber import orchestrator
from media_grabber.drm import Protected
from media_grabber.orchestrator import (Aria2Reader, BadRequest, Downloader, DownloadFailed, FilesJob, NotSupported, PageJob, Program,
                                        ProgramMissing, check_header, check_url, describe_video, find_programs, place, plan, read_ytdlp,
                                        safe_name)
from media_grabber.queue import Control, Progress
from media_grabber.stream_classifier import NotChecked, TabStreams

PROGRAMS = {"aria2c": "/tools/aria2c", "ffmpeg": "/tools/ffmpeg", "yt-dlp": "/tools/yt-dlp"}
PAGE = "https://page.example/watch?v=1"


class StandIns:
    """Take the place of the programs: note every start, and leave the files that the programs would leave."""

    def __init__(self):
        self.starts = []  # (name of the program, its arguments, the text for its input)
        self.output = {}  # name of the program -> its lines
        self.codes = {}  # name of the program -> exit code
        self.content = {}  # address -> what the server sends
        self.pages = {"media.mp4": mp4()}  # what yt-dlp leaves

    def __call__(self, command, folder, text=""):
        name, arguments, lines = pathlib.Path(command[0]).name, command[1:], []
        self.starts.append((name, arguments, text))
        files = {}
        if name == "aria2c":
            files = {file: self.content.get(url, b"data") for url, file in re.findall(r"^(\S+)\n  out=(\S+)$", text, re.M)}
            files = {file: data for file, data in files.items() if data is not None}
            lines = [f"12/22 14:57:48 [NOTICE] Download complete: ./{file}" for file in files]
        elif name == "ffmpeg":
            files = {arguments[-1]: b"merged"}
        elif not self.codes.get(name) and "--dump-single-json" not in arguments:
            files = self.pages
        for file, data in files.items():
            pathlib.Path(folder, file).write_bytes(data)
        return StandIn([*self.output.get(name, ()), *lines], self.codes.get(name, 0))

    def names(self):
        return [name for name, _, _ in self.starts]


class StandIn:
    def __init__(self, lines, code):
        self._lines, self._code, self.stopped = lines, code, False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()

    def lines(self, limit=0):
        yield from self._lines

    def wait(self):
        return self._code

    def stop(self):
        self.stopped = True


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.programs = StandIns()
        self.downloader = Downloader(PROGRAMS, self.folder, self.programs)
        self.tabs = TabStreams()

    def stream(self, name="master.m3u8", text=MASTER, **others):
        """The stream that a tab has loaded, with the content of all its playlists."""
        stream = self.tabs.add(1, response(name, text, **others))
        for url in stream.manifest.playlists if stream.manifest else ():
            self.tabs.add(1, response(url.removeprefix(SITE), hls(*(line.replace(".ts", f"-{url[-8:-5]}.ts") for line in PIECES))))
        return stream

    def run_job(self, job, control=None):
        """Run a job as the queue does. Returns the names of the finished files."""
        self.reports = []
        self.downloader.run("1", job, control or Control(self.reports.append))
        return self.downloader.save("1", job)


class Input(unittest.TestCase):
    def test_only_web_addresses(self):
        for url in ("https://a.example", "http://a.example:8080/x?y=%20#z", "https://[::1]/x", "https://a.example/$(reboot);`x`|&"):
            self.assertEqual(url, check_url(url))
        for url in ("", "x", "/etc/passwd", "file:///etc/passwd", "ftp://a.example/x", "data:,x", "javascript:x", "https:", "https:///x",
                    "https://user:password@a.example/", "https://user@a.example/", "https://a.example:99999/", "https://a.example:0/",
                    "https://[::1/", "https://a.example/\n--exec=x", "https://a.example/a b", "https://a.example/\t", "https://ä.example/",
                    " https://a.example/", "-o/etc/passwd", "--exec=x", "https://a.example/" + "a" * 8000,
                    "https://a.example/#__youtubedl_smuggle=%7B%7D"):
            with self.subTest(url), self.assertRaises(BadRequest):
                check_url(url)

    def test_headers_have_one_line(self):
        self.assertEqual("Mozilla/5.0 (X11)", check_header("Mozilla/5.0 (X11)"))
        for value in ("a\nb", "a\r\n  out=/etc/passwd", "a\0", "ä", "a" * 9000):
            with self.subTest(value[:20]), self.assertRaises(BadRequest):
                check_header(value)

    def test_long_headers_for_many_files(self):
        files = {str(number): SITE for number in range(20_000)}
        FilesJob("x", "ts", files, "https://page.example/", "Browser")
        with self.assertRaisesRegex(BadRequest, "too long"):
            FilesJob("x", "ts", files, "https://page.example/" + "x" * 4000)

    def test_names_of_files(self):
        for text, name in (
                ("Film", "Film"), ("Café – 1/2: ä?", "Café – 1_2_ ä_"), ("../../etc/passwd", "_.._etc_passwd"), ("..", "download"), ("", "download"),
                ("/", "_"), ("C:\\Windows\\x", "C__Windows_x"), (".bashrc", "bashrc"), ("-rf", "rf"), ("a\0b\x07\nc\td", "ab c d"),
                ("film.", "film"), ("film ", "film"), ("CON", "_CON"), ("nul.txt", "_nul.txt"), ("COM1", "_COM1"), ("Console", "Console"),
                ("a\u202egpj.exe", "agpj.exe"), ("\ud800x", "x"), ("cafe\u0301", "café"), ("a" * 5000, "a" * 120), ("ab. " * 40, "ab. " * 29 + "ab")):
            with self.subTest(text[:30]):
                self.assertEqual(name, safe_name(text))

    def test_long_names_fit_everywhere(self):
        for character in "aé語😀":
            name = safe_name(character * 300)
            self.assertLessEqual(len(f"{name} (9999).zh-Hant.srt".encode()), 255)
            self.assertGreaterEqual(len(name), 40)

    def test_existing_files_are_never_replaced(self):
        with tempfile.TemporaryDirectory() as name:
            folder = pathlib.Path(name)
            (folder / "film.mp4").write_text("old")
            (folder / "film (1).srt").write_text("old")
            (folder / "film (2).mp4").symlink_to(folder / "elsewhere")
            (folder / "new").write_text("new")
            (folder / "text").write_text("text")
            self.assertEqual(["film (3).mp4", "film (3).srt"], place([(folder / "new", ".mp4"), (folder / "text", ".srt")], folder, "film"))
            self.assertEqual({"film.mp4": "old", "film (1).srt": "old", "film (3).mp4": "new", "film (3).srt": "text"},
                             {path.name: path.read_text() for path in folder.iterdir() if path.exists()})
            self.assertFalse((folder / "elsewhere").exists())


class Plan(Case):
    def test_the_best_quality_with_its_sound(self):
        job = plan(self.stream(referer="https://page.example/", user_agent="Browser"), "Film")
        self.assertEqual({"v00000.ts": SITE + "1-080.ts", "v00001.ts": SITE + "2-080.ts", "a00000.ts": SITE + "1-/en.ts",
                          "a00001.ts": SITE + "2-/en.ts"}, job.files)
        self.assertEqual(("Film", "mp4", ("v.m3u8", "a.m3u8"), "https://page.example/", "Browser"),
                         (job.name, job.extension, job.sources, job.referer, job.user_agent))

    def test_a_chosen_quality_and_language(self):
        job = plan(self.stream(), video="video-2", audio="audio-1")
        self.assertEqual([SITE + name for name in ("1-360.ts", "2-360.ts", "1-/de.ts", "2-/de.ts")], list(job.files.values()))
        self.assertEqual("video from media.example", job.name)
        for others in ({"video": "video-9"}, {"video": "audio-0"}, {"audio": "video-2"}):
            with self.assertRaises(BadRequest):
                plan(self.stream(), **others)

    def test_only_the_sound(self):
        job = plan(self.stream(), audio_only=True)
        self.assertEqual((("a.m3u8",), "m4a", True), (tuple(name.replace("v.", "a.") for name in job.sources), job.extension, job.audio_only))
        self.assertEqual({SITE + "1-/en.ts", SITE + "2-/en.ts"}, set(job.files.values()))
        self.assertEqual("sound from media.example", job.name)

    def test_a_playlist_without_a_choice(self):
        job = plan(self.stream("x.m3u8", hls(*PIECES)))
        self.assertEqual((("v.m3u8",), "mp4", False), (job.sources, job.extension, job.audio_only))

    def test_dash_and_its_containers(self):
        video, webm = adaptation_set("video"), adaptation_set("video", codec="webm")
        opus = adaptation_set("audio", codec="webm")
        for content, extension, output, sound_extension in (
                (video + SOUND, "mp4", "mp4", "m4a"), (webm + opus, "webm", "webm", "ogg"), (video + opus, "mkv", "matroska", "ogg"),
                (webm + SOUND, "mkv", "matroska", "m4a"), (video, "mp4", "mp4", "m4a")):
            stream = self.tabs.add(2, response("x.mpd", dash(content)))
            job = plan(stream)
            self.assertEqual((extension, output), (job.extension, job.format))
            self.assertEqual(sound_extension, plan(stream, audio_only=True).extension)
        self.assertEqual({"v.txt": "v00000\nv00001\nv00002\n"}, job.texts)
        self.assertEqual("ogg", plan(self.tabs.add(3, response("y.mpd", dash(opus)))).extension, "there is only sound")

    def test_direct_files_never_become_programs(self):
        for name, content_type, expected in (
                ("film.mp4", "video/mp4", "film.mp4"), ("film.MKV", "video/x-matroska", "film.MKV.mkv"), ("film", "video/webm", "film.webm"),
                ("film.exe", "video/mp4", "film.exe.mp4"), ("film.mp4.lnk", "video/mp4", "film.mp4.lnk.mp4"), ("film.php", "video/x-new", "film.php.bin"),
                ("a.svg", "image/svg+xml", "a.svg"), ("a.html", "image/png", "a.html.png"), ("a.tar.gz", "application/gzip", "a.tar.gz")):
            with self.subTest(name):
                job = plan(self.tabs.add(4, response(name, content_type=content_type)))
                self.assertEqual((expected, ()), (f"{job.name}.{job.extension}", job.sources))

    def test_the_sound_of_a_direct_video(self):
        for name, extension in (("a.mp4", "m4a"), ("a.webm", "ogg"), ("a.avi", "mka")):
            job = plan(self.tabs.add(5, response(name)), audio_only=True)
            self.assertEqual((extension, ("a.txt",), {"a.txt": "media\n"}, True), (job.extension, job.sources, job.texts, job.audio_only))
        self.assertEqual("mp3", plan(self.tabs.add(5, response("a.mp3")), audio_only=True).extension, "it is sound already")

    def test_what_is_refused(self):
        master = self.tabs.add(6, response("master.m3u8", MASTER))
        with self.assertRaises(NotChecked):
            plan(master)
        with self.assertRaises(NotChecked):
            plan(self.tabs.add(6, response("y.m3u8")))
        with self.assertRaisesRegex(NotSupported, "live"):
            plan(self.stream("live.m3u8", hls(*PIECES, live=True)))
        protected = self.tabs.add(6, response("p.m3u8", hls('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://x"', *PIECES)))
        with self.assertRaises(Protected):
            plan(protected)
        self.tabs.add(6, response("1080.m3u8", hls('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://x"', *PIECES)))
        with self.assertRaises(Protected):
            plan(master, video="video-2")
        with self.assertRaises(BadRequest):
            plan(self.stream("f.m3u8", hls("#EXTINF:4,", "ftp://a.example/1.ts")))


class Arguments(Case):
    def every_command(self):
        """The commands of all kinds of downloads."""
        for number, job in enumerate((
                plan(self.stream(name="EVIL.m3u8", referer="https://EVIL.example/", user_agent="EVIL"), "EVIL"),
                plan(self.stream(name="EVIL.m3u8"), audio_only=True), plan(self.tabs.add(2, response("EVIL.mpd", DASH)), "EVIL"),
                plan(self.tabs.add(2, response("EVIL.mp4", referer="https://EVIL.example/")), "EVIL", audio_only=True),
                PageJob("EVIL", PAGE), PageJob("x", PAGE, "137", False, ("en", "de")), PageJob("x", PAGE, "", True))):
            self.run_job(job)
        self.downloader.probe(PAGE)
        return self.programs.starts

    def test_no_protection_is_switched_off(self):
        self.programs.output["yt-dlp"] = ['{"formats": [{"format_id": "1", "ext": "mp4"}]}']
        commands = self.every_command()
        self.assertEqual({"aria2c", "ffmpeg", "yt-dlp"}, {name for name, _, _ in commands})
        for name, arguments, _ in commands:
            words = {part for argument in arguments for part in argument.split("=")[:1]}
            self.assertFalse(words & {
                "--allow-unplayable-formats", "-decryption_key", "-decryption_keys", "--no-check-certificates", "--no-check-certificate",
                "--exec", "--exec-before-download", "--enable-file-urls", "--cookies", "--cookies-from-browser", "--netrc", "--netrc-cmd",
                "--downloader", "--external-downloader", "--use-postprocessor", "--plugin-dirs", "--remote-components", "--config-locations",
                "--load-cookies", "--enable-rpc", "--on-download-complete", "--conf-path", "--no-conf-path"}, name)
            self.assertTrue(all(isinstance(argument, str) for argument in arguments))
            if name == "aria2c":
                self.assertLessEqual({"--check-certificate=true", "--no-conf=true", "--no-netrc=true", "--follow-torrent=false",
                                      "--follow-metalink=false"}, set(arguments))
                self.assertIn("--http-accept-gzip=true", arguments, "or packed files stay packed")
            elif name == "yt-dlp":
                self.assertEqual(("--ignore-config", "--no-plugin-dirs", "--no-remote-components"), tuple(arguments[:3]))

    def test_text_from_websites_stays_out_of_the_arguments(self):
        self.programs.output["yt-dlp"] = ['{"formats": [{"format_id": "1", "ext": "mp4"}]}']
        for name, arguments, text in self.every_command():
            self.assertNotIn("EVIL", " ".join(arguments))
            if name != "yt-dlp":
                self.assertNotIn("example", " ".join(arguments))
        self.assertIn("EVIL", self.programs.starts[0][2])

    def test_aria2c_gets_the_addresses_through_its_input(self):
        self.run_job(plan(self.tabs.add(1, response("a.mp4", referer="https://page.example/", user_agent="Browser 1")), "Film"))
        (name, arguments, text), = self.programs.starts
        self.assertEqual(f"{SITE}a.mp4\n  out=media\n  referer=https://page.example/\n  user-agent=Browser 1\n", text)
        self.assertIn("--input-file=-", arguments)
        self.assertLessEqual({"--split=4", "--max-connection-per-server=4"}, set(arguments), "several connections for a large file")
        self.run_job(plan(self.stream()))
        self.assertLessEqual({"--split=1", "--max-concurrent-downloads=6"}, set(self.programs.starts[1][1]), "several small files at once")

    def test_ffmpeg_only_reads_local_files(self):
        self.run_job(plan(self.stream()))
        self.run_job(plan(self.tabs.add(2, response("x.mpd", DASH))))
        self.run_job(plan(self.stream(), audio_only=True))
        hls_command, dash_command, sound = [arguments for name, arguments, _ in self.programs.starts if name == "ffmpeg"]
        self.assertEqual(
            "-hide_banner -nostdin -loglevel error -y "
            "-protocol_whitelist file,crypto -format_whitelist hls,mpegts,mov,aac,mp3,ac3,eac3 -f hls -i v.m3u8 "
            "-protocol_whitelist file,crypto -format_whitelist hls,mpegts,mov,aac,mp3,ac3,eac3 -f hls -i a.m3u8 "
            "-map 0:v:0 -map 1:a:0 -c copy -f mp4 result", " ".join(hls_command))
        self.assertEqual(
            "-hide_banner -nostdin -loglevel error -y "
            "-protocol_whitelist file,concatf -format_whitelist mov,matroska,mpegts,mpeg,avi,flv,ogg,asf,mp3,aac,flac,wav -i concatf:v.txt "
            "-protocol_whitelist file,concatf -format_whitelist mov,matroska,mpegts,mpeg,avi,flv,ogg,asf,mp3,aac,flac,wav -i concatf:a.txt "
            "-map 0:v:0 -map 1:a:0 -c copy -f mp4 result", " ".join(dash_command))
        self.assertEqual("-map 0:a:0 -c copy -f mp4 result", " ".join(sound[-7:]))

    def test_yt_dlp(self):
        def arguments(*job):
            return " ".join(orchestrator.ytdlp_arguments(PageJob("x", PAGE, *job), "/tools/ffmpeg"))

        self.assertTrue(arguments().endswith(f"--format bestvideo*+bestaudio/best -- {PAGE}"))
        self.assertIn("--ffmpeg-location /tools/ffmpeg --downloader-args ffmpeg_i:-protocol_whitelist file ", arguments())
        self.assertIn('--format best*[format_id="137"]+bestaudio/best*[format_id="137"] ', arguments("137"))
        self.assertIn("--extract-audio --format bestaudio/best ", arguments("", True))
        self.assertIn('--extract-audio --format best*[format_id="hls 1"] '.replace(" 1", "-1"), arguments("hls-1", True))
        self.assertIn("--sub-langs en,pt-BR ", arguments("", False, ("en", "pt-BR")))
        self.assertNotIn("sub-langs", arguments())

    def test_values_that_would_mean_something_else_to_yt_dlp(self):
        for values in ({"url": "--exec=x"}, {"url": "ytsearch:x"}, {"url": "file:///x"}, {"format": '1"]/best[x="'}, {"format": "a b"},
                       {"format": "a\\"}, {"subtitles": ("all",)}, {"subtitles": ("en,de",)}, {"subtitles": ("-live_chat",)}, {"subtitles": (".*",)},
                       {"subtitles": ("en\n",)}):
            with self.subTest(values), self.assertRaises(BadRequest):
                PageJob(**{"name": "x", "url": PAGE, **values})


class Downloads(Case):
    def test_pieces_are_loaded_checked_and_put_together(self):
        self.assertEqual(["Film.mp4"], self.run_job(plan(self.stream(), "Film")))
        self.assertEqual(["aria2c", "ffmpeg"], self.programs.names())
        self.assertEqual({"Film.mp4": b"merged"}, {path.name: path.read_bytes() for path in self.folder.iterdir()})
        self.assertEqual([0.25, 0.5, 0.75, 1], [report.fraction for report in self.reports[:4]])
        self.assertTrue(self.reports[4].merging)

    def test_half_characters_do_no_harm(self):
        self.assertEqual(["a.mp4"], self.run_job(plan(self.stream("\ud800.m3u8", hls("#EXTINF:4,\ud800", "\ud800.ts")), "\ud800a")))

    def test_a_direct_file_needs_no_ffmpeg(self):
        self.assertEqual(["a.mp4"], self.run_job(plan(self.tabs.add(1, response("a.mp4")))))
        self.assertEqual(["a (1).mp4"], self.run_job(plan(self.tabs.add(1, response("a.mp4")))))
        self.assertEqual(["aria2c", "aria2c"], self.programs.names())

    def test_the_browser_can_choose_another_folder(self):
        with tempfile.TemporaryDirectory() as other:
            for job in (plan(self.stream(), "Film", folder=pathlib.Path(other)),
                        plan(self.tabs.add(1, response("a.mp4")), folder=pathlib.Path(other))):
                self.run_job(job)
            self.assertEqual(["Film.mp4", "a.mp4"], sorted(os.listdir(other)))
        self.assertEqual([], list(self.folder.iterdir()))

    def test_the_work_folder_is_private(self):
        job = plan(self.stream())
        self.downloader.run("7", job, Control(lambda progress: None))
        work = self.folder / ".media-grabber-7"
        self.assertEqual(0o700, work.stat().st_mode & 0o777)
        self.assertNotIn("example", (work / "v.m3u8").read_text())
        self.downloader.discard("7")
        self.assertEqual([], list(self.folder.iterdir()))
        self.downloader.discard("7")

    def test_a_second_try_only_loads_what_is_missing(self):
        job = plan(self.stream())
        self.programs.content[SITE + "2-080.ts"] = None
        self.programs.codes["aria2c"] = 3
        with self.assertRaisesRegex(DownloadFailed, "isn't on the server any more"):
            self.run_job(job)
        self.programs.content.clear()
        self.programs.codes.clear()
        self.run_job(job)
        self.assertEqual(["aria2c", "aria2c", "ffmpeg"], self.programs.names())
        self.assertEqual(f"{SITE}2-080.ts\n  out=v00001.ts\n", self.programs.starts[1][2])
        self.assertEqual(16, self.reports[0].done, "the pieces that were there count as well")

    def test_drm_in_a_file_ends_the_download(self):
        self.programs.content[SITE + "2-/en.ts"] = mp4(pssh(WIDEVINE))
        with self.assertRaises(Protected):
            self.run_job(plan(self.stream()))
        self.assertEqual(["aria2c"], self.programs.names(), "FFmpeg never gets to see it")
        self.assertEqual([], list(self.folder.iterdir()), "nothing of it stays")
        self.programs.content[SITE + "a.mp4"] = mp4(codec=b"encv")
        with self.assertRaises(Protected):
            self.run_job(plan(self.tabs.add(1, response("a.mp4"))))
        self.programs.pages = {"media.mp4": mp4(codec=b"encv")}
        with self.assertRaises(Protected):
            self.run_job(PageJob("x", PAGE))
        self.assertEqual([], list(self.folder.iterdir()))

    def test_every_file_has_to_be_checked(self):
        with mock.patch.object(Aria2Reader, "__call__", return_value=None), self.assertRaisesRegex(DownloadFailed, "Not all files"):
            self.run_job(plan(self.stream()))
        self.assertEqual(["aria2c"], self.programs.names())

    def test_a_web_page_instead_of_the_file(self):
        for page in (b"<!DOCTYPE html><p>Sign in", b"\xef\xbb\xbf\r\n <HTML>"):
            self.programs.content[SITE + "a.mp4"] = page
            with self.assertRaisesRegex(DownloadFailed, "web page"):
                self.run_job(plan(self.tabs.add(1, response("a.mp4"))))
        self.programs.content[SITE + "a.mp4"] = b""
        self.run_job(plan(self.tabs.add(1, response("a.mp4"))))
        self.assertEqual(["aria2c"] * 3, self.programs.names(), "the next try loads the file again")

    def test_errors_in_words(self):
        for program, code, line, message in (
                ("aria2c", 6, "", "connection failed"), ("aria2c", 9, "", "enough space"), ("aria2c", 22, "", "refused"), ("aria2c", 77, "", "code 77"),
                ("aria2c", 1, "[ERROR] errorCode=1 SSL/TLS handshake failure: unable to get local issuer certificate", "certificate"),
                ("ffmpeg", 1, "Error opening output files: Invalid argument", "ffmpeg.*Invalid argument"), ("ffmpeg", 1, "", "code 1")):
            with self.subTest(program=program, code=code):
                self.programs.codes, self.programs.output = {program: code}, {program: ["", line, ""]}
                with self.assertRaisesRegex(DownloadFailed, message):
                    self.run_job(plan(self.stream()))
                self.downloader.discard("1")

    def test_errors_of_yt_dlp(self):
        for line, kind, message in (
                ("ERROR: [x] 1: This video is DRM protected", Protected, "DRM"),
                ("ERROR: This format is DRM protected; Try selecting another format", Protected, "DRM"),
                ("ERROR: [x] How DRM works: HTTP Error 404: Not Found (caused by <HTTPError 404>)", DownloadFailed, "How DRM works: HTTP Error 404: Not Found$"),
                ("ERROR: Unsupported URL: https://page.example/", DownloadFailed, "no video on this page.*a newer yt-dlp"),
                ("ERROR: ffmpeg exited with code 8", NotSupported, "certificates"),
                ("ERROR: x; please report this issue on  https://github.com/", DownloadFailed, r"\(yt-dlp\): x\. A newer yt-dlp may help\.$"),
                ("ERROR: Unable to download webpage: [SSL: CERTIFICATE_VERIFY_FAILED]", DownloadFailed, "certificate can't be trusted")):
            with self.subTest(line):
                self.programs.codes, self.programs.output = {"yt-dlp": 1}, {"yt-dlp": ["something", line]}
                for action in (lambda: self.run_job(PageJob("x", PAGE)), lambda: self.downloader.probe(PAGE)):
                    with self.assertRaisesRegex(kind, message):
                        action()

    def test_redirects_to_unsafe_addresses(self):
        for start, target, allowed in (("https", "https://b.example/", True), ("https", "http://b.example/", False), ("http", "http://b.example/", True),
                                       ("http", "HTTPS://b.example/", True), ("http", "ftp://b.example/", False), ("https", "ftp://b.example/", False)):
            with self.subTest(start=start, target=target):
                reader = Aria2Reader(self.folder, {"media": f"{start}://a.example/"})
                line = f"12/22 14:57:48 [NOTICE] CUID#7 - Redirecting to {target}"
                if allowed:
                    reader(line)
                else:
                    with self.assertRaisesRegex(DownloadFailed, "isn't secure"):
                        reader(line)

    def test_a_stopped_download_starts_nothing_more(self):
        control = Control(lambda progress: progress.fraction == 1 and control.stop())
        self.downloader.run("1", plan(self.stream()), control)
        self.assertEqual(["aria2c"], self.programs.names())

    def test_missing_programs(self):
        self.downloader.programs = {"aria2c": "/tools/aria2c"}
        self.run_job(plan(self.tabs.add(1, response("a.mp4"))))
        for job in (plan(self.stream()), PageJob("x", PAGE)):
            with self.assertRaisesRegex(ProgramMissing, "ffmpeg|yt-dlp"):
                self.downloader.check(job)
        with self.assertRaises(ProgramMissing):
            self.downloader.probe(PAGE)

    def test_what_yt_dlp_leaves(self):
        self.programs.pages = {"media.webm": b"\x1a\x45\xdf\xa3", "media.en.srt": b"", "media.pt-BR.vtt": b"", "media.f1.part": b"", "media.json": b"", "x.exe": b""}
        self.assertEqual(["Film.webm", "Film.en.srt", "Film.pt-BR.vtt"], self.run_job(PageJob("Film", PAGE)))
        for files in ({}, {"media.exe": b""}, {"media.mp4": b"", "media.webm": b""}):
            self.programs.pages = files
            with self.assertRaisesRegex(DownloadFailed, "No file arrived"):
                self.run_job(PageJob("Film", PAGE))
            self.downloader.discard("1")

    def test_the_qualities_of_a_page(self):
        video = {"title": "Film", "duration": 60, "formats": [
            {"format_id": "sb0", "ext": "mhtml"}, {"format_id": "drm", "ext": "mp4", "has_drm": True},
            {"format_id": "137", "ext": "mp4", "height": 1080, "vcodec": "avc1", "acodec": "none", "filesize_approx": 5}],
            "subtitles": {"en": [], "live_chat": []}, "automatic_captions": {"de": []}}
        self.programs.output["yt-dlp"] = ["WARNING: something", json.dumps({"entries": [video]})]
        result = self.downloader.probe(PAGE)
        self.assertEqual(("Film", 60, False, ["en"], ["de"]), tuple(result[key] for key in (
            "title", "duration", "is_live", "subtitles", "automatic_subtitles")))
        entry, = result["formats"]
        self.assertEqual(("137", 1080, 5), (entry["id"], entry["height"], entry["size"]))
        self.assertEqual(["--dump-single-json", "--", PAGE], self.programs.starts[0][1][-3:])
        for data in ({}, {"entries": []}, {"entries": None}, {"entries": [None]}, {"formats": []}):
            with self.assertRaisesRegex(DownloadFailed, "no video"):
                describe_video(data)


class Output(Case):
    def test_progress_of_a_large_file(self):
        reader = Aria2Reader(self.folder, {"media": SITE})
        self.assertIsNone(reader("[#0f65cf 5000000B/20000000B(25%) CN:4 DL:600000B ETA:4s]"))
        self.assertEqual(Progress(5_000_000, 20_000_000, 600_000, 0.25), reader("FILE: ./media"))
        self.assertIsNone(reader("[#0f65cf 0B/0B CN:1 DL:0B]"))
        self.assertEqual(Progress(0, None, 0), reader("FILE: ./media"), "the server doesn't say how large it is")
        for line in ("", "*** Download Progress Summary as of Tue Dec 22 14:57:48 2026 *** ", "FILE: ./other", "FILE: ./media"):
            self.assertIn(reader(line), (None, Progress(0, None, 0)))

    def test_progress_of_picture_and_sound(self):
        reader = Aria2Reader(self.folder, {"v": SITE, "a": SITE})
        reader("[#1 50B/300B(16%) CN:1 DL:10B ETA:1s]")
        self.assertEqual(Progress(50, None, 10), reader("FILE: ./v"), "the size of the sound isn't known yet")
        reader("[#2 50B/100B(50%) CN:1 DL:5B ETA:1s]")
        self.assertEqual(Progress(100, 400, 15, 0.25), reader("FILE: ./a"))
        (self.folder / "a").write_bytes(bytes(100))
        self.assertEqual(Progress(150, 400, 10, 0.375), reader("12/22 14:57:48 [NOTICE] Download complete: ./a"))
        self.assertEqual({"a"}, Aria2Reader(self.folder, {"v": SITE, "a": SITE}).complete)

    def test_progress_of_yt_dlp(self):
        self.assertEqual(Progress(25, 100, 10, 0.25), read_ytdlp("grabber-load 25 100 NA 10.5"))
        self.assertEqual(Progress(25, 200, None, 0.125), read_ytdlp("grabber-load 25 NA 200.7 NA"))
        self.assertEqual(Progress(25), read_ytdlp("grabber-load 25 NA NA NA"))
        self.assertEqual(1, read_ytdlp("grabber-load 25 NA 20 NA").fraction)
        self.assertTrue(read_ytdlp("grabber-step Merger").merging)
        self.assertIsNone(read_ytdlp("grabber-step MoveFiles"))
        self.assertIsNone(read_ytdlp("ERROR: x"))


@unittest.skipIf(os.name == "nt", "uses signals and scripts of Unix")
class Processes(unittest.TestCase):
    """With real processes. Python plays the part of the program."""

    def start(self, code, text=""):
        return Program([sys.executable, "-c", code], "/", text)

    def test_input_output_and_exit_code(self):
        code = "import os, sys; print(sys.stdin.read().upper(), flush=True); print(os.getcwd(), os.environ['LC_ALL'], file=sys.stderr); sys.exit(7)"
        with self.start(code, "a\nb") as program:
            self.assertEqual((["A", "B", "/ C"], 7), (list(program.lines()), program.wait()))

    def test_there_is_never_a_shell(self):
        with mock.patch.object(subprocess, "Popen") as popen:
            Program(["/tools/x", "$(reboot)"], "/")
        self.assertEqual((["/tools/x", "$(reboot)"],), popen.call_args.args)
        self.assertNotIn("shell", popen.call_args.kwargs)
        self.assertEqual(subprocess.DEVNULL, popen.call_args.kwargs["stdin"])

    def test_a_program_that_ends_without_reading_its_input(self):
        with self.start("import sys; sys.exit(3)", "x" * 1_000_000) as program:
            self.assertEqual(([], 3), (list(program.lines()), program.wait()))

    def test_stop_also_ends_what_the_program_has_started(self):
        with self.start("import subprocess, sys; print('ready', flush=True); subprocess.run([sys.executable, '-c', 'import time; time.sleep(60)'])") as program:
            lines, start = program.lines(), time.monotonic()
            self.assertEqual("ready", next(lines))
            program.stop()
            self.assertEqual([], list(lines), "ends only when the last process has closed its output")
            self.assertLess(time.monotonic() - start, 10)
            self.assertNotEqual(0, program.wait())

    def test_a_program_that_does_not_want_to_end(self):
        with mock.patch.object(orchestrator, "STOP_SECONDS", 0.1):
            with self.start("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(60)") as program:
                self.assertEqual("ready", next(program.lines()))
            self.assertEqual(-9, program.wait())

    def test_stop_after_the_end_does_nothing(self):
        with self.start("") as program:
            program.wait()
            with mock.patch.object(os, "killpg") as kill:
                program.stop()
            kill.assert_not_called()

    def test_a_question_that_takes_too_long(self):
        with tempfile.TemporaryDirectory() as folder:
            program = pathlib.Path(folder, "yt-dlp")
            program.write_text("#!/bin/sh\nexec sleep 60\n")
            program.chmod(0o700)
            downloader = Downloader({"yt-dlp": str(program), "ffmpeg": "x"}, folder)
            with mock.patch.object(orchestrator, "PROBE_SECONDS", 0.1), self.assertRaisesRegex(DownloadFailed, "didn't answer in time"):
                downloader.probe(PAGE)
            closing = threading.Timer(0.1, downloader.close)
            closing.start()
            with self.assertRaises(DownloadFailed):
                downloader.probe(PAGE)
            closing.join()

    def test_programs_are_only_searched_in_complete_folders(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for folder, name, mode in ((first, "ffmpeg", 0o600), (second, "ffmpeg", 0o700), (first, "aria2c", 0o700), (second, "aria2c", 0o700)):
                path = pathlib.Path(folder, name)
                path.touch()
                path.chmod(mode)
            self.assertEqual({"aria2c": f"{first}/aria2c", "ffmpeg": f"{second}/ffmpeg"}, find_programs([".", "", first, second]))
            self.assertEqual({}, find_programs([os.path.relpath(first)]))


if __name__ == "__main__":
    unittest.main()
