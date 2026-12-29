# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import itertools
import unittest
from unittest import mock

from samples import DASH, MASTER, PIECES, SITE, WIDEVINE, adaptation_set, dash, hls, mp4, pssh, response
from media_grabber import stream_classifier
from media_grabber.drm import Protected
from media_grabber.manifests import UnreadableManifest
from media_grabber.stream_classifier import Kind, NotChecked, Response, TabStreams, address, classify, file_name, total_size

PLAYLIST = hls(*PIECES)
FAIRPLAY = hls('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://key"', *PIECES)


class Classify(unittest.TestCase):
    def test_kinds(self):
        for kind, name, content_type in (
                (Kind.VIDEO, "film.mp4", "video/mp4"), (Kind.VIDEO, "watch?v=1", "video/webm; codecs=vp9"),
                (Kind.VIDEO, "film.mkv", "application/octet-stream"), (Kind.VIDEO, "film.MP4?a=b.zip", ""),
                (Kind.AUDIO, "song.mp3", "audio/mpeg"), (Kind.AUDIO, "song.ogg", "application/ogg"),
                (Kind.HLS, "x.m3u8", "application/vnd.apple.mpegurl"), (Kind.HLS, "x", "Application/X-MpegURL; charset=utf-8"),
                (Kind.HLS, "x.m3u8", "text/plain"), (Kind.HLS, "x.m3u8", "video/mp4"), (Kind.HLS, "list", "audio/mpegurl"),
                (Kind.DASH, "x.mpd", "application/dash+xml"), (Kind.DASH, "x.mpd", ""),
                (Kind.IMAGE, "a.png", "image/png"), (Kind.IMAGE, "a", "image/webp"),
                (Kind.ARCHIVE, "a.zip", "application/zip"), (Kind.ARCHIVE, "a.tar.gz", "application/octet-stream"),
                (None, "page.html", "text/html"), (None, "film.mp4", "text/html"), (None, "code.js", "text/javascript"),
                (None, "setup.exe", "application/octet-stream"), (None, "notes.txt", "text/plain"), (None, "", ""),
                (None, "1.ts", "video/mp2t"), (None, "1.m4s", "video/mp4"), (None, "1.ts", "")):
            with self.subTest(name=name, content_type=content_type):
                self.assertIs(kind, classify(response(name, content_type=content_type)))

    def test_the_content_counts_more_than_the_label(self):
        self.assertIs(Kind.HLS, classify(response("x", "\ufeff\n#EXTM3U", "text/plain")))
        self.assertIs(Kind.HLS, classify(response("x.txt", PLAYLIST, "text/html")))
        self.assertIs(Kind.DASH, classify(response("x", DASH, "text/xml")))
        self.assertIs(Kind.DASH, classify(response("x", '<d:MPD xmlns:d="urn:mpeg:dash:schema:mpd:2011">', "text/xml")))
        self.assertIsNone(classify(response("x", "<html>MPD", "text/html")))

    def test_only_what_the_browser_really_loaded(self):
        film = {"content_type": "video/mp4"}
        for status in (200, 206, 304):
            self.assertIs(Kind.VIDEO, classify(response("a.mp4", status=status, **film)))
        for others in ({"status": 404}, {"status": 302}, {"status": 204}, {"method": "POST"}, {"method": "HEAD"}):
            self.assertIsNone(classify(response("a.mp4", **others, **film)), others)
        for url in ("blob:https://a.example/1", "data:video/mp4;base64,AAAA", "file:///a.mp4", "ftp://a.example/a.mp4", "a.mp4"):
            self.assertIsNone(classify(Response(url, "video/mp4")), url)

    def test_names(self):
        for name, disposition, expected in (
                ("a%20b.mp4?x=1#y", "", "a b.mp4"), ("folder/", "", ""), ("x", 'attachment; filename="film 1.mkv"', "film 1.mkv"),
                ("x", "attachment; filename*=UTF-8''caf%C3%A9.mp4", "café.mp4"), ("x.mp4", "inline", "x.mp4"),
                ("x.mp4", 'attachment; filename="a\r\nb"', "a  b"), ("x.mp4", "attachment; filename*=\xff''%", "%"),
                ("x.mp4", f'attachment; filename="{"a" * 2000}"', "x.mp4"), ("x.mp4", ";;;=\0", "x.mp4"), ("x.mp4", ";" * 300_000, "x.mp4")):
            with self.subTest(name=name, disposition=disposition[:40]):
                self.assertEqual(expected, file_name(response(name, disposition=disposition)))
        self.assertIs(Kind.VIDEO, classify(response("x", content_type="application/octet-stream", disposition="attachment; filename=a.mkv")))

    def test_sizes(self):
        self.assertEqual(500, total_size(response("a", size=500)))
        self.assertEqual(900, total_size(response("a", size=100, status=206, content_range="bytes 0-99/900")))
        self.assertIsNone(total_size(response("a", size=100, status=206)))
        self.assertIsNone(total_size(response("a", size=100, status=206, content_range="bytes 0-99/*")))
        self.assertIsNone(total_size(response("a?id=1&bytestart=0&byteend=99", size=100)))
        self.assertIsNone(total_size(response("a?id=1&bytes=0-1813", size=1814)))
        self.assertEqual(100, total_size(response("a?id=1&bytes=1814", size=100)), "a parameter with another meaning")

    def test_requests_for_pieces_of_a_file_belong_together(self):
        self.assertEqual("https://a.example/v?id=1", address("HTTPS://A.example/v?id=1&range=0-99&rn=1&rbuf=0#t=5"))
        self.assertEqual("https://a.example/v?id=1", address("https://a.example/v?id=1&bytes=1814-90000"))
        self.assertNotEqual(address(SITE + "v?id=1"), address(SITE + "v?id=2"))
        self.assertNotEqual(address(SITE + "x.m3u8?range=1"), address(SITE + "x.m3u8?range=2"), "two parts of a programme")


class Tabs(unittest.TestCase):
    def setUp(self):
        self.tabs = TabStreams()

    def add(self, *arguments, tab=1, **others):
        return self.tabs.add(tab, response(*arguments, **others))

    def urls(self, tab=1):
        return [stream.url.removeprefix(SITE) for stream in self.tabs.streams(tab)]

    def test_a_video_that_is_loaded_in_pieces_is_listed_once(self):
        for start in range(0, 900, 300):
            self.add(f"a.mp4?range={start}", content_type="video/mp4", status=206, content_range=f"bytes {start}-{start + 299}/900")
        stream, = self.tabs.streams(1)
        self.assertEqual((Kind.VIDEO, "a.mp4", 900), (stream.kind, stream.name, stream.size))
        self.assertEqual(SITE + "a.mp4", stream.url, "the download needs the whole file")
        self.assertIs(stream, self.tabs.find(stream.id))
        self.assertIsNone(self.tabs.find("0"))

    def test_the_files_of_a_stream_are_one_entry_in_any_order(self):
        parts = (("master.m3u8", MASTER), ("1080.m3u8", hls('#EXT-X-MAP:URI="start.mp4"', *PIECES, "#EXTINF:1,", "3.mp4")), ("en.m3u8", PLAYLIST),
                 ("start.mp4", None), ("3.mp4", None))
        for order in itertools.permutations(parts):
            self.tabs.forget(1)
            for name, text in order:
                self.add(name, text)
            self.assertEqual(["master.m3u8"], self.urls(), order)
            self.tabs.streams(1)[0].check(SITE + "1080.m3u8", SITE + "en.m3u8")

    def test_servers_that_send_the_page_to_other_addresses(self):
        """Manifests have the addresses that the page asked for. What is in a manifest builds on its last address."""
        parts = (("master.m3u8", MASTER, "master.m3u8"), ("cdn/1080.m3u8", hls('#EXT-X-MAP:URI="start.mp4"', *PIECES), "1080.m3u8"),
                 ("en.m3u8", PLAYLIST, ""), ("edge/7.mp4?signed=1", None, "cdn/start.mp4"))
        for order in itertools.permutations(parts):
            self.tabs.forget(1)
            for name, text, asked_for in order:
                self.add(name, text, asked_for=asked_for and SITE + asked_for)
            self.assertEqual(["master.m3u8"], self.urls(), order)
            stream, = self.tabs.streams(1)
            stream.check(SITE + "1080.m3u8", SITE + "en.m3u8")
            self.assertEqual(SITE + "cdn/1080.m3u8", stream.contents[SITE + "1080.m3u8"].url)
        # Every time, the manifest comes from another server. A file stays a file of its own.
        self.add("b.mpd", DASH, tab=2)
        self.add("other/b.mpd", DASH, asked_for=SITE + "b.mpd", tab=2)
        for number in range(3):
            stream = self.add(f"{number}/live.m3u8", hls(*PIECES, live=True), asked_for=SITE + "live.m3u8", tab=2)
        self.assertEqual({SITE + "0/live.m3u8": SITE + "2/live.m3u8"}, {key: content.url for key, content in stream.contents.items()})
        self.add("a.mp4", content_type="video/mp4", tab=2)
        self.add("other/a.mp4", content_type="video/mp4", asked_for=SITE + "a.mp4", tab=2)
        self.assertEqual(["b.mpd", "0/live.m3u8", "a.mp4", "other/a.mp4"], self.urls(2))
        self.assertIsNone(self.add("c.mp4", content_type="video/mp4", asked_for="https://[a.example/c.mp4", tab=2))
        self.assertIsNotNone(self.add("d.mp4", content_type="video/mp4", asked_for=SITE + "d" * 9000, tab=4))
        # A strange playlist that has itself as a quality
        self.add("new/self.m3u8", MASTER.replace("1080.m3u8", SITE + "self.m3u8"), asked_for=SITE + "self.m3u8", tab=3)
        self.assertEqual(["new/self.m3u8"], self.urls(3))

    def test_unusual_addresses_match_those_of_the_browser(self):
        self.add("master.m3u8", hls("#EXT-X-STREAM-INF:BANDWIDTH=1", "http://media.example:80/film//größe 1.m3u8"))
        self.add("a.m3u8", hls("#EXT-X-STREAM-INF:BANDWIDTH=1", "https://media.example:443/film/b/../größe 1.m3u8"))
        stream = self.add("gr%C3%B6%C3%9Fe%201.m3u8", PLAYLIST)
        self.assertEqual("a.m3u8", stream.name)
        stream.check(stream.manifest.tracks[0].playlist)
        self.assertEqual(["master.m3u8", "a.m3u8"], self.urls())

    def test_the_files_of_a_dash_stream_are_one_entry(self):
        self.add("v1080-init.m4s", content_type="video/mp4")
        self.add("x.mpd", DASH.replace(".m4s", ".mp4"))
        self.add("v1080-init.mp4", content_type="video/mp4")
        self.add("v1080-001.mp4", content_type="video/mp4")
        self.assertEqual(["x.mpd"], self.urls())
        self.assertEqual(8, self.tabs.streams(1)[0].duration)

    def test_different_streams_and_tabs_stay_apart(self):
        self.add("a.m3u8", PLAYLIST)
        self.add("b.m3u8", PLAYLIST)
        other = self.add("a.m3u8", PLAYLIST, tab=2)
        self.assertEqual((["a.m3u8", "b.m3u8"], ["a.m3u8"], []), (self.urls(1), self.urls(2), self.urls(3)))
        self.assertNotIn(other.id, [stream.id for stream in self.tabs.streams(1)])
        self.tabs.forget(1)
        self.assertEqual(([], ["a.m3u8"]), (self.urls(1), self.urls(2)))

    def test_a_stream_that_looked_like_a_video_first(self):
        self.add("play", content_type="video/mp4")
        self.assertIs(Kind.HLS, self.add("play", PLAYLIST, "video/mp4").kind)
        self.assertEqual(["play"], self.urls())

    def test_nothing_is_allowed_before_all_its_manifests_were_checked(self):
        stream = self.add("master.m3u8", content_type="application/x-mpegurl")
        with self.assertRaises(NotChecked) as caught:
            stream.check()
        self.assertEqual([SITE + "master.m3u8"], caught.exception.urls)
        self.add("master.m3u8", MASTER)
        stream.check()
        with self.assertRaises(NotChecked) as caught:
            stream.check(SITE + "1080.m3u8", SITE + "en.m3u8")
        self.assertEqual([SITE + "1080.m3u8", SITE + "en.m3u8"], caught.exception.urls)
        self.add("en.m3u8", PLAYLIST)
        self.add("1080.m3u8", "#EXTM3U\n#EXT-X-DEFINE:")
        with self.assertRaisesRegex(UnreadableManifest, "variables"):
            stream.check(SITE + "1080.m3u8", SITE + "en.m3u8")
        self.add("1080.m3u8", PLAYLIST)
        stream.check(SITE + "1080.m3u8", SITE + "en.m3u8")

    def test_live_streams_and_durations(self):
        stream = self.add("master.m3u8", MASTER)
        self.assertEqual((None, False), (stream.duration, stream.is_live))
        self.add("1080.m3u8", PLAYLIST)
        self.assertEqual((7.5, False), (stream.duration, stream.is_live))
        self.add("en.m3u8", hls(*PIECES, live=True))
        self.assertTrue(stream.is_live)

    def test_limits(self):
        with mock.patch.object(stream_classifier, "MAX_STREAMS", 3):
            for number in range(9):
                self.add(f"{number}.png", content_type="image/png")
            self.add("a.mp4", content_type="video/mp4")
        self.assertEqual(["0.png", "1.png", "2.png", "a.mp4"], self.urls(), "many images leave room for the video")
        for url in (SITE + "a" * 9000 + ".mp4", "https://[a.example/b.mp4"):
            self.assertIsNone(self.tabs.add(2, Response(url, "video/mp4")))
        with mock.patch.object(stream_classifier, "MAX_PARTS", 2):
            self.add("a.m3u8", hls(*itertools.chain(*(("#EXTINF:1,", f"{number}.mp4") for number in range(5)))), tab=3)
        self.assertEqual([None, self.tabs.streams(3)[0]], [self.add("9.ts", tab=3), self.add("4.mp4", tab=3)])
        with mock.patch.object(stream_classifier.manifests, "MAX_SIZE", 10):
            self.assertIn("too large", self.add("a.m3u8", PLAYLIST, tab=4).problem)
        with mock.patch.object(stream_classifier, "MAX_CONTENTS", 2 * len(PLAYLIST)):
            problems = [self.add(name, PLAYLIST, tab=5).problem for name in ("a.m3u8", "a.m3u8", "b.m3u8", "a.m3u8", "c.m3u8")]
        self.assertEqual(["", "", "", ""], problems[:4], "a live playlist that is loaded again replaces the old one")
        self.assertIn("too many large playlists", problems[4])


class Drm(Tabs):
    """Everything in Tabs, and what happens with DRM."""

    def refused(self, stream, system):
        with self.assertRaises(Protected) as caught:
            stream.check()
        self.assertEqual(system, caught.exception.system)

    def test_a_protected_manifest(self):
        self.refused(self.add("a.m3u8", FAIRPLAY), "FairPlay")
        widevine = adaptation_set("video", f'<ContentProtection schemeIdUri="urn:uuid:{WIDEVINE}"/>')
        self.refused(self.add("x.mpd", dash(widevine)), "Widevine")

    def test_one_protected_quality_protects_the_whole_stream(self):
        for order in itertools.permutations((("master.m3u8", MASTER), ("1080.m3u8", FAIRPLAY), ("360.m3u8", PLAYLIST))):
            self.tabs.forget(1)
            for name, text in order:
                self.add(name, text)
            stream, = self.tabs.streams(1)
            self.refused(stream, "FairPlay")
        self.add("master.m3u8", MASTER, tab=2)
        self.refused(self.add("elsewhere.m3u8", FAIRPLAY, asked_for=SITE + "1080.m3u8", tab=2), "FairPlay")
        self.assertEqual(["master.m3u8"], self.urls(2))

    def test_the_mark_cannot_be_removed(self):
        stream = self.add("a.m3u8", FAIRPLAY)
        self.add("a.m3u8", PLAYLIST)
        self.refused(stream, "FairPlay")
        self.assertIs(stream, self.tabs.streams(1)[0])
        self.add("play", content_type="video/mp4", start=mp4(pssh(WIDEVINE)))
        self.refused(self.add("play", PLAYLIST), "Widevine")

    def test_encrypted_media_files(self):
        self.refused(self.add("a.mp4", content_type="video/mp4", start=mp4(codec=b"encv")), "Common Encryption")
        self.add("x.mpd", DASH)
        self.refused(self.add("v1080-init.m4s", start=mp4(pssh(WIDEVINE))), "Widevine")
        self.assertEqual("Widevine", self.tabs.streams(1)[1].protected, "the whole stream")

    def test_a_page_with_drm(self):
        before = self.add("a.mp4", content_type="video/mp4")
        picture = self.add("a.png", content_type="image/png")
        self.tabs.protect(1, "com.widevine.alpha")
        self.refused(before, "Widevine")
        self.refused(self.add("later.m3u8", PLAYLIST), "Widevine")
        self.refused(self.add("later.mp3", content_type="audio/mpeg"), "Widevine")
        picture.check()
        self.add("a.mp4", content_type="video/mp4", tab=2).check()
        self.assertEqual(("Widevine", None), (self.tabs.protection(1), self.tabs.protection(2)))
        self.tabs.protect(3, "com.example.new")
        self.assertEqual("an unknown system", self.tabs.protection(3))


if __name__ == "__main__":
    unittest.main()
