# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Loads the package for the tests, and builds the manifests and media files they need."""
import pathlib
import runpy

runpy.run_path(str(pathlib.Path(__file__).parents[1] / "__main__.py"))

from media_grabber.stream_classifier import Response  # noqa: E402

SITE = "https://media.example/film/"
WIDEVINE = "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"


# --- HLS -----------------------------------------------------------------------------------------

def hls(*lines, live=False):
    return "\n".join(("#EXTM3U", "#EXT-X-TARGETDURATION:4", *lines, *(() if live else ("#EXT-X-ENDLIST",))))


PIECES = ("#EXTINF:4,", "1.ts", "#EXTINF:3.5,", "2.ts")
MASTER = hls('#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Deutsch",LANGUAGE="de",URI="de.m3u8"',
             '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="English",LANGUAGE="en",DEFAULT=YES,URI="en.m3u8"',
             '#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="s",NAME="English",URI="subtitles.m3u8"',
             '#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360,CODECS="avc1.42c01e,mp4a.40.2",AUDIO="a"', "360.m3u8",
             '#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2",AUDIO="a"', "1080.m3u8")


# --- DASH ----------------------------------------------------------------------------------------

def dash(period, attributes='mediaPresentationDuration="PT8S"'):
    return ('<?xml version="1.0"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" xmlns:cenc="urn:mpeg:cenc:2013" '
            f'xmlns:mspr="urn:microsoft:playready" {attributes}><Period>{period}</Period></MPD>')


def adaptation_set(kind, extra="", codec="mp4", language="en", qualities=((1080, 5_000_000), (360, 900_000))):
    """Pieces of four seconds, named after the quality."""
    entries = "".join(f'<Representation id="{kind[0]}{height}" bandwidth="{bandwidth}"'
                      + (f' height="{height}"' if kind == "video" else "") + "/>" for height, bandwidth in qualities)
    return (f'<AdaptationSet mimeType="{kind}/{codec}" lang="{language}">{extra}<SegmentTemplate timescale="1000" duration="4000" '
            f'initialization="$RepresentationID$-init.m4s" media="$RepresentationID$-$Number%03d$.m4s"/>{entries}</AdaptationSet>')


SOUND = adaptation_set("audio", qualities=((1, 64_000), (2, 128_000)))
DASH = dash(adaptation_set("video") + SOUND)


# --- Media files ---------------------------------------------------------------------------------

def box(kind, *contents):
    data = b"".join(contents)
    return (8 + len(data)).to_bytes(4) + kind + data


def mp4(*extra, codec=b"avc1"):
    """An MP4 file with a single track and no pictures."""
    descriptions = box(b"stsd", bytes(4), (1).to_bytes(4), box(codec, bytes(78)))
    track = box(b"trak", box(b"mdia", box(b"minf", box(b"stbl", descriptions))))
    return box(b"ftyp", b"isom", bytes(4)) + box(b"moov", track, *extra) + box(b"mdat", b"picture")


def pssh(system):
    return box(b"pssh", bytes(4), bytes.fromhex(system.replace("-", "")), bytes(4))


def element(identifier, *contents):
    data = b"".join(contents)
    return bytes.fromhex(identifier) + (len(data) | 1 << 28).to_bytes(4) + data


def webm(*encodings):
    """A WebM file with a single track. `encodings` describe how its pictures are packed."""
    track = element("AE", element("D7", b"\x01"), element("6D80", element("6240", *encodings)))
    return element("1A45DFA3", element("4282", b"webm")) + element("18538067", element("1654AE6B", track), element("1F43B675", b"picture"))


def response(name, text=None, content_type="", **others):
    return Response(SITE + name, content_type, text=text, **others)
