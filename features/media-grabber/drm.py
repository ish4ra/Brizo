# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Recognise DRM. What this module calls protected is never downloaded.

Encryption is judged by what is allowed, not by what is forbidden: an unknown kind counts as DRM.
"""
import itertools
import urllib.parse

from . import GrabberError

MAX_BOXES = 200_000


class Protected(GrabberError):
    code = "protected"

    def __init__(self, system):
        super().__init__(f"This is protected with DRM ({system}). It can't be saved.")
        self.system = system


SYSTEMS = {
    "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed": "Widevine",
    "9a04f079-9840-4286-ab92-e65be0885f95": "PlayReady",
    "94ce86fb-07ff-4f43-adb8-93d2fa968ca2": "FairPlay",
    "1077efec-c0b2-4d02-ace3-3c1e52e2fb4b": "Clear Key",
    "e2719d58-a985-b3c9-781a-b030af78d30e": "Clear Key",
    "f239e769-efa3-4850-9c16-a903c6932efb": "Adobe Primetime",
    "com.widevine": "Widevine",
    "com.microsoft.playready": "PlayReady",
    "com.apple.fps": "FairPlay",
    "com.apple.streamingkeydelivery": "FairPlay",
    "skd:": "FairPlay",
    "org.w3.clearkey": "Clear Key",
    "mp4protection": "Common Encryption",
}


def name_of_system(text, unknown="an unknown system"):
    """The name of a DRM system from its key system, UUID or key format."""
    text = text.lower()
    return next((name for marker, name in SYSTEMS.items() if marker in text), unknown)


def check_hls_key(attributes, url):
    """Raise Protected unless a key of an HLS playlist belongs to HLS's own simple encryption.

    AES-128 with a key that anybody can load from the web isn't DRM: every HLS player reads such
    streams without a DRM system. SAMPLE-AES is what FairPlay and the others build on.
    """
    method = attributes.get("METHOD", "")
    if method == "NONE":
        return
    key_format = attributes.get("KEYFORMAT", "identity")
    try:
        key_url = attributes.get("URI", "missing:")
        if key_url.startswith("//") and not urllib.parse.urlsplit(key_url).netloc:
            raise ValueError("no host")
        key_url = urllib.parse.urljoin(url, key_url)
        scheme = urllib.parse.urlsplit(key_url).scheme
    except ValueError:
        key_url = scheme = ""
    if method != "AES-128" or key_format.lower() != "identity" or scheme not in ("http", "https"):
        raise Protected(name_of_system(f"{key_format} {key_url}", f"HLS encryption {method or 'without a method'}"))


def check_dash(root):
    """Raise Protected if anything in a DASH manifest speaks of encryption, wherever it is."""
    names = []
    for element in root.iter():
        name = element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""
        if name == "ContentProtection":
            names.append(name_of_system(element.get("schemeIdUri", "")))
        elif name in ("pssh", "pro") or any(key.endswith("default_KID") for key in element.attrib):
            names.append("Common Encryption")
    if names:
        # "Common Encryption" is only the format. Another entry usually names the system.
        raise Protected(next((name for name in names if name != "Common Encryption"), names[0]))


# --- Media files -------------------------------------------------------------------------------

MP4_STARTS = (b"ftyp", b"styp", b"moov", b"moof", b"sidx", b"emsg", b"free", b"wide", b"mdat")
MP4_CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"moof", b"traf"}
MP4_SIGNS = {b"encv": "Common Encryption", b"enca": "Common Encryption", b"encs": "Common Encryption",
             b"enct": "Common Encryption", b"senc": "Common Encryption", b"drmi": "FairPlay", b"drms": "FairPlay"}


def mp4_boxes(data, start, end, depth=0):
    """The boxes of an MP4 file as (type, start of the content), without those that hold only media."""
    while end - start >= 8:
        size, kind, header = int.from_bytes(data[start:start + 4]), bytes(data[start + 4:start + 8]), 8
        if size == 1:
            size, header = int.from_bytes(data[start + 8:start + 16]), 16
        if size == 0:
            size = end - start
        if size < header:
            return
        content, box_end = start + header, min(start + size, end)
        yield kind, content
        if kind in MP4_CONTAINERS and depth < 8:
            yield from mp4_boxes(data, content, box_end, depth + 1)
        elif kind == b"stsd":  # the descriptions of the tracks, after a count
            yield from mp4_boxes(data, content + 8, box_end, 8)
        start += size


# Segment, Tracks, TrackEntry, ContentEncodings and ContentEncoding of WebM and Matroska
WEBM_CONTAINERS = {0x18538067, 0x1654AE6B, 0xAE, 0x6D80, 0x6240}
WEBM_ENCRYPTION, WEBM_CLUSTER = 0x5035, 0x1F43B675


def webm_elements(data, start, end, depth=0):
    """The IDs of a WebM file's elements up to the first pictures or sounds."""
    while start < end and data[start]:
        length = 9 - data[start].bit_length()
        identifier = int.from_bytes(data[start:start + length])
        start += length
        if identifier == WEBM_CLUSTER or start >= end or not data[start]:
            return
        length = 9 - data[start].bit_length()
        size = int.from_bytes(data[start:start + length]) & ((1 << 7 * length) - 1)
        unknown = size == (1 << 7 * length) - 1
        start += length
        yield identifier
        if identifier in WEBM_CONTAINERS and depth < 8:
            yield from webm_elements(data, start, end if unknown else min(start + size, end), depth + 1)
        if unknown:
            return
        start += size


def check_media(data):
    """Raise Protected if a media file is encrypted. `data` can be its beginning, or the whole file as a memory map."""
    if data[4:8] in MP4_STARTS:
        found = None
        for kind, content in itertools.islice(mp4_boxes(data, 0, len(data)), MAX_BOXES):
            if kind == b"pssh":
                uuid = bytes(data[content + 4:content + 20]).hex()
                uuid = "-".join((uuid[:8], uuid[8:12], uuid[12:16], uuid[16:20], uuid[20:]))
                raise Protected(name_of_system(uuid, "Common Encryption"))
            found = found or MP4_SIGNS.get(kind)
        if found:
            raise Protected(found)
    elif data[:4] == b"\x1a\x45\xdf\xa3":
        if WEBM_ENCRYPTION in itertools.islice(webm_elements(data, 0, len(data)), MAX_BOXES):
            raise Protected("WebM encryption")
