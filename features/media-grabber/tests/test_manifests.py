# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import itertools
import random
import unittest
from unittest import mock

from samples import DASH, MASTER, PIECES, SITE, SOUND, adaptation_set, dash, hls
from media_grabber import GrabberError, manifests
from media_grabber.manifests import UnreadableManifest, best, dash_files, hls_files, join


def read_hls(text, url):
    """The manifest, and the list of the stream's other files."""
    manifest, parts = manifests.read_hls(text, url)
    return manifest, list(parts)


def read_dash(text, url):
    manifest, parts = manifests.read_dash(text, url)
    return manifest, list(parts)


class Case(unittest.TestCase):
    def unreadable(self, message, function, *arguments):
        with self.assertRaisesRegex(UnreadableManifest, message):
            function(*arguments)


class Addresses(Case):
    def test_addresses_are_written_as_in_firefox(self):
        # The results come from Firefox 161.0: new URL(address, base).href
        base = "https://media.example/a//b/x.m3u8?k=1"
        for address, expected in (
                ("1.ts", "https://media.example/a//b/1.ts"), ("c//1.ts", "https://media.example/a//b/c//1.ts"),
                ("../1.ts", "https://media.example/a//1.ts"), ("../../../../../1.ts", "https://media.example/1.ts"),
                ("./c/%2E%2e/1.ts", "https://media.example/a//b/1.ts"), ("..", "https://media.example/a//"),
                ("/1.ts", "https://media.example/1.ts"), ("//CDN.example/1.ts", "https://cdn.example/1.ts"),
                ("https://cdn.example", "https://cdn.example/"), ("https://cdn.example/c/../1.ts", "https://cdn.example/1.ts"),
                ("http://10.0.0.1:80/live/1.ts", "http://10.0.0.1/live/1.ts"), ("https://cdn.example:443/1.ts", "https://cdn.example/1.ts"),
                ("http://cdn.example:443/1.ts", "http://cdn.example:443/1.ts"), ("http://cdn.example:8080/1.ts", "http://cdn.example:8080/1.ts"),
                ("my film 1.ts", "https://media.example/a//b/my%20film%201.ts"), ("größe.ts?ö", "https://media.example/a//b/gr%C3%B6%C3%9Fe.ts?%C3%B6"),
                ("a%20b%.ts", "https://media.example/a//b/a%20b%.ts"), ("c\\1.ts?d=\\", "https://media.example/a//b/c/1.ts?d=\\"),
                ("^{'}`|.ts?^{'}`|", "https://media.example/a//b/%5E%7B'%7D%60|.ts?^{%27}`|"),
                ("?q", "https://media.example/a//b/x.m3u8?q"), ("", base), ("#t=5", base), ("1.ts#?", "https://media.example/a//b/1.ts"),
                (" 1.ts?u=https://o.example/a//b?c ", "https://media.example/a//b/1.ts?u=https://o.example/a//b?c"),
                ("\0 1.ts\0", "https://media.example/a//b/1.ts"), ("https://[2001:db8::1]:81/1.ts", "https://[2001:db8::1]:81/1.ts")):
            with self.subTest(address):
                self.assertEqual(expected, join(base, address))
                self.assertEqual(expected, join(expected, ""), "a complete address stays as it is")

    def test_broken_addresses(self):
        for address in ("https://[x/", "//[", "//", "https:///1.ts", "//a b/1.ts", "//a.example:b/1.ts"):
            self.unreadable("isn't valid", join, SITE, address)
        self.assertEqual(SITE + "%3F.ts??", join(SITE, "\ud800.ts?\ud800"), "half a character")


class Hls(Case):
    def test_a_playlist_with_all_qualities(self):
        manifest, parts = read_hls(MASTER, SITE + "master.m3u8")
        self.assertEqual([("audio-0", "en", None), ("audio-1", "de", None), ("video-2", "", 360), ("video-3", "", 1080)],
                         [(track.id, track.language, track.height) for track in manifest.tracks])
        self.assertEqual({"audio-0"}, {track.sound for track in manifest.tracks if track.kind == "video"})
        self.assertEqual([SITE + name for name in ("en.m3u8", "de.m3u8", "360.m3u8", "1080.m3u8")], manifest.playlists)
        self.assertEqual([SITE + "subtitles.m3u8"], parts)
        self.assertEqual("video-3", best(track for track in manifest.tracks if track.kind == "video").id)
        self.assertFalse(manifest.is_live)

    def test_the_best_quality_is_one_that_every_player_can_play(self):
        """Apple's examples list every height with three kinds of sound, and some also as HEVC."""
        def choose(*qualities):
            return best(read_hls(hls(*(line for height, bandwidth, codecs in qualities for line in (
                f'#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION=640x{height},CODECS="{codecs}"', "a.m3u8"))), SITE)[0].tracks).id
        plain, dolby, hevc = "avc1.640028, mp4a.40.2", "avc1.640028,ac-3", "hvc1.1.6.L120.90,mp4a.40.2"
        self.assertEqual("video-2", choose((720, 7, dolby), (720, 9, hevc), (720, 5, plain), (720, 4, plain), (360, 9, plain)))
        self.assertEqual("video-1", choose((720, 5, plain), (1080, 5, hevc)), "the height counts more")
        self.assertEqual("video-1", choose((720, 5, dolby), (720, 6, hevc)), "otherwise the bandwidth decides")

    def test_a_quality_on_a_second_server_is_listed_once(self):
        quality = "#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=640x360"
        manifest, _ = read_hls(hls(quality, "a.m3u8", quality, "https://reserve.example/a.m3u8"), SITE)
        self.assertEqual([SITE + "a.m3u8"], [track.playlist for track in manifest.tracks])
        self.assertEqual([SITE + "a.m3u8", "https://reserve.example/a.m3u8"], manifest.playlists)

    def test_sound_only_and_sound_in_the_same_files(self):
        manifest, _ = read_hls(hls('#EXT-X-STREAM-INF:BANDWIDTH=1,CODECS="mp4a.40.2"', "a.m3u8",
                                   '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="x"',
                                   '#EXT-X-STREAM-INF:BANDWIDTH=2,CODECS="avc1.42c01e,mp4a.40.2",AUDIO="a"', "v.m3u8"), SITE)
        self.assertEqual([("audio", ""), ("video", "")], [(track.kind, track.sound) for track in manifest.tracks])

    def test_a_playlist_with_the_pieces(self):
        manifest, parts = read_hls(hls('#EXT-X-MAP:URI="start.ts"', *PIECES, "4.TS?a=b.mp4", "#EXTINF:1,", "3.mp4"), SITE + "x.m3u8")
        self.assertEqual((8.5, False, []), (manifest.duration, manifest.is_live, manifest.tracks))
        self.assertEqual([SITE + "start.ts", SITE + "3.mp4"], parts, "names like 1.ts need no entry")
        self.assertTrue(read_hls(hls(*PIECES, live=True), SITE)[0].is_live)

    def test_the_local_playlist_contains_no_address(self):
        files, playlist = hls_files(hls(
            "#EXT-X-VERSION:6", '#EXT-X-DATERANGE:ID="x",X-URL="https://ads.example/"', "# a comment",
            '#EXT-X-KEY:METHOD=AES-128,URI="/key?id=1",IV=0x01', '#EXT-X-MAP:URI="start.mp4",BYTERANGE="10@0"',
            "#EXTINF:4,Title", "../1.ts", "#EXT-X-DISCONTINUITY", "#EXTINF:4,", "//cdn.example/2.ts"), SITE + "x.m3u8", "v")
        self.assertEqual({"v00000.ts": "https://media.example/key?id=1", "v00001.ts": SITE + "start.mp4",
                          "v00002.ts": "https://media.example/1.ts", "v00003.ts": "https://cdn.example/2.ts"}, files)
        self.assertEqual(["#EXTM3U", "#EXT-X-TARGETDURATION:4", "#EXT-X-VERSION:6",
                          '#EXT-X-KEY:METHOD=AES-128,URI="v00000.ts",IV=0x01', '#EXT-X-MAP:URI="v00001.ts",BYTERANGE="10@0"',
                          "#EXTINF:4,Title", "v00002.ts", "#EXT-X-DISCONTINUITY", "#EXTINF:4,", "v00003.ts", "#EXT-X-ENDLIST"],
                         playlist.splitlines())

    def test_a_key_without_quotes_becomes_local_as_well(self):
        files, playlist = hls_files(hls("#EXT-X-KEY:METHOD=AES-128,URI=/etc/passwd,IV=0x01", *PIECES), SITE, "v")
        self.assertEqual("https://media.example/etc/passwd", files["v00000.ts"])
        self.assertIn('#EXT-X-KEY:METHOD=AES-128,URI="v00000.ts",IV=0x01\n', playlist)

    def test_pieces_inside_one_file_are_loaded_once(self):
        files, playlist = hls_files(hls("#EXTINF:4,", "#EXT-X-BYTERANGE:100@0", "all.ts", "#EXTINF:4,", "#EXT-X-BYTERANGE:100",
                                        "all.ts"), SITE, "a")
        self.assertEqual({"a00000.ts": SITE + "all.ts"}, files)
        self.assertEqual(2, playlist.count("\na00000.ts"))

    def test_sound_without_a_container_keeps_its_ending(self):
        """FFmpeg refuses it under another one since version 7.1.1."""
        files, _ = hls_files(hls("1.aac", "1.MP3?a=b.ts", "1.ac3", "1.ec3", "1.eac3", "1.mp4", "mp3", "1.ts?b=.mp3"), SITE, "a")
        self.assertEqual(["aac", "mp3", "ac3", "eac3", "eac3", "ts", "ts", "ts"], [name.partition(".")[2] for name in files])

    def test_playlists_that_cannot_be_read(self):
        self.unreadable("damaged", read_hls, "<html>", SITE)
        self.unreadable("damaged", read_hls, "", SITE)
        self.unreadable("variables", read_hls, hls('#EXT-X-DEFINE:NAME="a",VALUE="b"', *PIECES), SITE)
        self.unreadable("isn't valid", read_hls, hls("#EXTINF:4,", "https://[a.mp4"), SITE)
        self.unreadable("no pieces", hls_files, hls(), SITE, "v")
        with mock.patch.object(manifests, "MAX_FILES", 1):
            self.unreadable("too many pieces", hls_files, hls(*PIECES), SITE, "v")
        with mock.patch.object(manifests, "MAX_ADDRESSES", 40):
            self.unreadable("too many pieces", hls_files, hls(*PIECES), SITE, "v")
        with mock.patch.object(manifests, "MAX_TRACKS", 3):
            self.unreadable("more qualities", read_hls, MASTER, SITE)


class Dash(Case):
    def names(self, group, attributes='mediaPresentationDuration="PT8S"', track="video-0"):
        files, order = dash_files(dash(group, attributes), SITE + "x.mpd", track, "v")
        self.assertEqual(list(files), order.split())
        return [url.removeprefix(SITE) for url in files.values()]

    def one(self, content, **others):
        return self.names(f'<AdaptationSet mimeType="video/mp4"><Representation id="r" bandwidth="7">{content}</Representation>'
                          "</AdaptationSet>", **others)

    def test_qualities_and_languages(self):
        manifest, parts = read_dash(dash(adaptation_set("video") + SOUND + adaptation_set("text")
                                         + adaptation_set("audio", language="de", qualities=((3, 900_000),))), SITE + "x.mpd")
        self.assertEqual([("video-0", 1080, "en"), ("video-1", 360, "en"), ("audio-2", None, "en"), ("audio-3", None, "en"),
                          ("audio-4", None, "de")], [(track.id, track.height, track.language) for track in manifest.tracks])
        self.assertEqual({"audio-3"}, {track.sound for track in manifest.tracks if track.kind == "video"}, "best of the first language")
        self.assertEqual((8, False), (manifest.duration, manifest.is_live))
        self.assertEqual([SITE + f"{name}-init.m4s" for name in ("v1080", "v360", "a1", "a2", "a3")], parts)

    def test_the_sound_is_one_that_every_player_can_play(self):
        dolby = adaptation_set("audio", qualities=((5, 384_000),)).replace("lang=", 'codecs="ec-3" lang=')
        manifest, _ = read_dash(dash(adaptation_set("video") + dolby + SOUND.replace("lang=", 'codecs="mp4a.40.2" lang=')), SITE)
        self.assertEqual({"audio-4"}, {track.sound for track in manifest.tracks if track.kind == "video"})

    def test_the_files_of_one_quality(self):
        self.assertEqual(["v360-init.m4s", "v360-001.m4s", "v360-002.m4s"], self.names(adaptation_set("video"), track="video-1"))
        self.assertEqual(["a2-init.m4s", "a2-001.m4s", "a2-002.m4s"], self.names(adaptation_set("video") + SOUND, track="audio-3"))

    def test_numbered_pieces(self):
        template = '<SegmentTemplate media="$$$Bandwidth$-$Number$.mp4" duration="4" startNumber="5"/>'
        self.assertEqual(["$7-5.mp4", "$7-6.mp4"], self.one(template))
        self.assertEqual(["$7-5.mp4", "$7-6.mp4", "$7-7.mp4"], self.one(template, attributes='mediaPresentationDuration="PT8.2S"'))
        self.assertEqual(2, len(self.one(template, attributes='mediaPresentationDuration="PT8.05S"')), "a rest that exists only on paper")
        self.assertEqual(1, len(self.one(template, attributes='mediaPresentationDuration="PT0.01S"')))

    def test_pieces_with_a_timeline(self):
        for entries, times in (('<S t="0" d="4000" r="1"/>', [0, 4000]), ('<S d="3000"/><S d="5000"/>', [0, 3000]),
                               ('<S t="0" d="2000" r="-1"/>', [0, 2000, 4000, 6000]),
                               ('<S t="0" d="2000" r="-1"/><S t="5000" d="1000"/>', [0, 2000, 4000, 5000]),
                               ('<S t="100" d="4000"/><S t="6100" d="1900"/>', [100, 6100])):
            with self.subTest(entries):
                self.assertEqual([f"{time}.mp4" for time in times], self.one(
                    f'<SegmentTemplate media="$Time$.mp4" timescale="1000"><SegmentTimeline>{entries}</SegmentTimeline></SegmentTemplate>'))

    def test_listed_pieces_and_whole_files(self):
        self.assertEqual(["init.mp4", "1.mp4", "2.mp4"], self.one(
            '<SegmentList><Initialization sourceURL="init.mp4"/><SegmentURL media="1.mp4"/><SegmentURL media="2.mp4"/></SegmentList>'))
        self.assertEqual(["film.mp4"], self.one("<BaseURL> film.mp4 </BaseURL><SegmentBase indexRange='1-2'/>"))
        self.assertEqual(["https://cdn.example/a/film.mp4"], self.names(
            '<BaseURL>https://cdn.example/a/</BaseURL><AdaptationSet mimeType="video/mp4"><Representation id="r">'
            "<BaseURL>film.mp4</BaseURL></Representation></AdaptationSet>"))

    def test_settings_come_from_the_innermost_element(self):
        self.assertEqual(["r-1.mp4", "r-2.mp4"], self.names(
            '<SegmentTemplate media="outer-$Number$.mp4" duration="4"/><AdaptationSet mimeType="video/mp4">'
            '<SegmentTemplate media="$RepresentationID$-$Number$.mp4"/><Representation id="r"/></AdaptationSet>'))

    def test_live_streams(self):
        template = '<SegmentTemplate media="$Number$.m4s" duration="4"/>'
        for attributes in ('type="dynamic"', 'type="dynamic" mediaPresentationDuration="PT8S"'):
            manifest, _ = read_dash(dash(f'<AdaptationSet mimeType="video/mp4">{template}<Representation id="r"/></AdaptationSet>',
                                         attributes), SITE + "x.mpd")
            self.assertTrue(manifest.is_live)

    def test_durations(self):
        for text, seconds in (("PT1H2M3.5S", 3723.5), ("P1DT1S", 86401), ("P0Y0M0DT0H1M0S", 60), ("PT0S", None), ("", None),
                              (None, None), ("P1Y", None), ("8", None)):
            self.assertEqual(seconds, manifests.read_duration(text), text)

    def test_manifests_that_cannot_be_read(self):
        def read(text):
            return read_dash(text, SITE + "x.mpd")

        def single(content):
            return dash(f'<AdaptationSet mimeType="video/mp4"><Representation id="r">{content}</Representation></AdaptationSet>')

        self.unreadable("damaged", read, "<MPD>")
        self.unreadable("damaged", read, "<MPD/>")
        self.unreadable("neither pictures nor sound", read, dash(adaptation_set("text")))
        self.unreadable("several parts", read, DASH.replace("</Period>", "</Period><Period/>"))
        self.unreadable("attack", read, DASH.replace("<MPD", '<!DOCTYPE MPD [<!ENTITY a "aaaa">]><MPD', 1))
        self.unreadable("how many pieces", read, dash(adaptation_set("video"), ""))
        self.unreadable("where the media files are", read, single(""))
        self.unreadable("where the media files are", read, single("<BaseURL>folder/</BaseURL>"))
        self.unreadable("damaged", read, single('<SegmentTemplate media="$Other$.mp4" duration="4"/>'))
        self.unreadable("damaged", read, single('<SegmentTemplate media="$Number$.mp4" duration="x"/>'))
        for entry in ('d="0"', "", 'd="1" r="x"', 'd="1" r="-1"/><S d="1"'):
            self.unreadable("damaged", read, single(f'<SegmentTemplate media="$Time$"><SegmentTimeline><S {entry}/></SegmentTimeline>'
                                                    "</SegmentTemplate>"))
        self.unreadable("isn't valid", read, single(f"<BaseURL>https://a.example/{'a' * 9000}.mp4</BaseURL>"))
        self.unreadable("isn't valid", read, single("<BaseURL>https://[a.example/1.mp4</BaseURL>"))
        self.unreadable("no track", dash_files, DASH, SITE + "x.mpd", "video-9", "v")
        self.unreadable("where the media files are", dash_files, single("<SegmentList/>"), SITE + "x.mpd", "video-0", "v")
        with mock.patch.object(manifests, "MAX_TRACKS", 3):
            self.unreadable("more qualities", read, DASH)
        with mock.patch.object(manifests, "MAX_ELEMENTS", 3):
            self.unreadable("too large", read, DASH)


class Hostile(Case):
    @mock.patch.multiple(manifests, MAX_PARTS=1000, MAX_FILES=1000)
    def test_small_manifests_that_stand_for_millions_of_addresses(self):
        endless = '<SegmentTemplate media="$Time$.mp4"><SegmentTimeline><S d="1" r="999999999"/></SegmentTimeline></SegmentTemplate>'
        qualities = '<Representation id="r"/>' * 400
        text = dash(f'<BaseURL>{"a" * 7000}/</BaseURL><AdaptationSet mimeType="video/mp4">{endless}{qualities}</AdaptationSet>')
        self.assertEqual(1000 + 400, len(read_dash(text, SITE)[1]))
        self.unreadable("too many pieces", dash_files, text, SITE, "video-0", "v")
        self.assertEqual(1000, len(read_hls(hls(*itertools.repeat("a", 5000)), SITE + "x")[1]))
        self.unreadable("isn't valid", read_dash, dash(
            f'<AdaptationSet mimeType="video/mp4"><Representation id="{"i" * 900}"><SegmentTemplate duration="1" '
            f'media="{"$RepresentationID$" * 400}"/></Representation></AdaptationSet>'), SITE + "x.mpd")

    def test_damaged_manifests_only_cause_clear_errors(self):
        generator = random.Random(1)
        texts = [(MASTER, read_hls, hls_files), (DASH, read_dash, lambda *arguments: dash_files(*arguments[:2], "video-0", "v")),
                 (hls('#EXT-X-KEY:METHOD=AES-128,URI="key"', '#EXT-X-MAP:URI="start.mp4"', *PIECES), read_hls, hls_files)]
        read_well = 0
        for _ in range(1500):
            text, read, name_files = generator.choice(texts)
            for _ in range(generator.randint(1, 4)):
                start = generator.randrange(len(text))
                new = generator.choice(["", '"', "\n", "\0", "9" * 30, "https://[", "//", "$", text[start:start + 60] * 2])
                text = text[:start] + new + text[start + generator.randint(0, 30):]
            try:
                read(text, SITE + "x")
                name_files(text, SITE + "x", "v")
                read_well += 1
            except GrabberError:
                pass
        self.assertGreater(read_well, 100)


if __name__ == "__main__":
    unittest.main()
