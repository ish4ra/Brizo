# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import base64
import mmap
import tempfile
import time
import unittest
import xml.etree.ElementTree

from samples import SITE, WIDEVINE, adaptation_set, box, dash, element, hls, mp4, pssh, webm
from media_grabber import drm, manifests
from media_grabber.drm import Protected

PLAYREADY = "9a04f079-9840-4286-ab92-e65be0885f95"
FAIRPLAY = "94ce86fb-07ff-4f43-adb8-93d2fa968ca2"

# Made by FFmpeg with Common Encryption (-encryption_scheme cenc-aes-ctr), not by samples.py.
ENCRYPTED_BY_FFMPEG = base64.b64decode("""
AAAAHGZ0eXBpc29tAAACAGlzb21pc28ybXA0MQAAA6ltb292AAAAbG12aGQAAAAAAAAAAAAAAAAAAAPoAAAAKAABAAABAAAAAAAA
AAAAAAAAAQAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAAAC+HRy
YWsAAABcdGtoZAAAAAMAAAAAAAAAAAAAAAEAAAAAAAAAKAAAAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAEAAAAAAAAA
AAAAAAAAAEAAAAAAEAAAABAAAAAAACRlZHRzAAAAHGVsc3QAAAAAAAAAAQAAACgAAAAAAAEAAAAAAnBtZGlhAAAAIG1kaGQAAAAA
AAAAAAAAAAAAADIAAAACAFXEAAAAAAAtaGRscgAAAAAAAAAAdmlkZQAAAAAAAAAAAAAAAFZpZGVvSGFuZGxlcgAAAAIbbWluZgAA
ABR2bWhkAAAAAQAAAAAAAAAAAAAAJGRpbmYAAAAcZHJlZgAAAAAAAAABAAAADHVybCAAAAABAAAB23N0YmwAAAE6c3RzZAAAAAAA
AAABAAABKmVuY3YAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAEAAQAEgAAABIAAAAAAAAAAEKTGF2YyBtcGVnNAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAY//8AAABgZXNkcwAAAAADgICATwABAASAgIBBIBEAAAAAAw1AAAAOEAWAgIAvAAABsAEAAAG1iRMAAAEAAAAB
IADEjYgAzQCEAhRjAAABskxhdmM2MC4zMS4xMDIGgICAAQIAAAAQcGFzcAAAAAEAAAABAAAAUHNpbmYAAAAMZnJtYW1wNHYAAAAU
c2NobQAAAABjZW5jAAEAAAAAAChzY2hpAAAAIHRlbmMAAAAAAAABCAEjRWeJq83vASNFZ4mrze8AAAAUYnRydAAAAAAAAw1AAAAO
EAAAABhzdHRzAAAAAAAAAAEAAAABAAACAAAAABxzdHNjAAAAAAAAAAEAAAABAAAAAQAAAAEAAAAUc3RzegAAAAAAAAASAAAAAQAA
ABRzdGNvAAAAAAAAAAEAAAPVAAAAGHNlbmMAAAAAAAAAAQAAAAAAAAAAAAAAFHNhaW8AAAAAAAAAAQAAA1sAAAARc2FpegAAAAAI
AAAAAQAAAD11ZHRhAAAANW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAG1kaXJhcHBsAAAAAAAAAAAAAAAACGlsc3QAAAAIZnJlZQAA
ABptZGF0eavEcTh4qoTTiXhxcVvgSXQC
""")


class Case(unittest.TestCase):
    def refuses(self, system, function, *arguments):
        with self.assertRaises(Protected) as caught:
            function(*arguments)
        self.assertEqual(system, caught.exception.system)
        self.assertEqual("protected", caught.exception.code)


class HlsKeys(Case):
    def check(self, line):
        return manifests.read_hls(hls(line, "#EXTINF:4,", "1.ts"), SITE + "x.m3u8")[0]

    def test_drm_is_refused(self):
        for line, system in (
                ('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://key",KEYFORMAT="com.apple.streamingkeydelivery"', "FairPlay"),
                ('#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI="skd://key"', "FairPlay"),
                ('#EXT-X-KEY:METHOD=AES-128,URI="skd://key"', "FairPlay"),
                (f'#EXT-X-KEY:METHOD=SAMPLE-AES-CTR,URI="data:text/plain;base64,AAAA",KEYFORMAT="urn:uuid:{WIDEVINE}"', "Widevine"),
                (f'#EXT-X-KEY:METHOD=AES-128,URI="https://k.example/",KEYFORMAT="URN:UUID:{WIDEVINE.upper()}"', "Widevine"),
                ('#EXT-X-KEY:METHOD=SAMPLE-AES-CTR,URI="data:,x",KEYFORMAT="com.microsoft.playready"', "PlayReady"),
                ('#EXT-X-KEY:METHOD=AES-128,URI="https://k.example/",KEYFORMAT="com.example"', "HLS encryption AES-128"),
                ('#EXT-X-FAXS-CM:URI="drm"', "Adobe Access")):
            with self.subTest(line):
                self.refuses(system, self.check, line)

    def test_sample_aes_is_refused_even_with_a_key_from_the_web(self):
        for method in ("SAMPLE-AES", "SAMPLE-AES-CENC", "SAMPLE-AES-CTR"):
            self.refuses(f"HLS encryption {method}", self.check, f'#EXT-X-KEY:METHOD={method},URI="https://k.example/key"')

    def test_encryption_of_an_unknown_kind_is_refused(self):
        for line, name in (('#EXT-X-KEY:METHOD=AES-256,URI="key"', "AES-256"), ('#EXT-X-KEY:METHOD=aes-128,URI="key"', "aes-128"),
                           ("#EXT-X-KEY:METHOD=AES-128", "AES-128"), ('#EXT-X-KEY:METHOD=AES-128,URI="file:///key"', "AES-128"),
                           ('#EXT-X-KEY:METHOD=AES-128,URI="https://[key"', "AES-128"),
                           ('#EXT-X-KEY:URI="key"', "without a method"), ("#EXT-X-KEY:", "without a method"),
                           ("#EXT-X-KEY", "without a method")):
            with self.subTest(line):
                self.refuses(f"HLS encryption {name}", self.check, line)

    def test_the_second_key_counts_as_well(self):
        text = hls('#EXT-X-KEY:METHOD=AES-128,URI="key"', "#EXTINF:4,", "1.ts",
                   '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://key"', "#EXTINF:4,", "2.ts")
        self.refuses("FairPlay", manifests.read_hls, text, SITE)

    def test_simple_encryption_with_a_key_that_anybody_can_load_is_no_drm(self):
        for line in ("#EXT-X-KEY:METHOD=NONE", '#EXT-X-KEY:METHOD=AES-128,URI="key",IV=0x01',
                     '#EXT-X-KEY:METHOD=AES-128,URI="https://k.example/key",KEYFORMAT="identity",KEYFORMATVERSIONS="1"'):
            with self.subTest(line):
                self.assertEqual(4, self.check(line).duration)


class DashProtection(Case):
    def test_drm_is_refused_wherever_it_is_mentioned(self):
        general = '<ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011" value="cenc"/>'
        widevine = f'<ContentProtection schemeIdUri="urn:uuid:{WIDEVINE.upper()}"/>'
        for name, period, system in (
                ("Widevine", adaptation_set("video", widevine), "Widevine"),
                ("general entry first", adaptation_set("video", general + widevine), "Widevine"),
                ("general entry only", adaptation_set("video", general), "Common Encryption"),
                ("PlayReady", adaptation_set("video", f'<ContentProtection schemeIdUri="urn:uuid:{PLAYREADY}"/>'), "PlayReady"),
                ("Clear Key", adaptation_set("video", '<ContentProtection schemeIdUri="urn:uuid:e2719d58-a985-b3c9-781a-b030af78d30e"/>'),
                 "Clear Key"),
                ("unknown", adaptation_set("video", '<ContentProtection schemeIdUri="urn:uuid:0"/>'), "an unknown system"),
                ("nameless", adaptation_set("video", "<ContentProtection/>"), "an unknown system"),
                ("in the period", widevine + adaptation_set("video"), "Widevine"),
                ("only the sound", adaptation_set("video") + adaptation_set("audio", widevine), "Widevine"),
                ("other names", adaptation_set("video", '<ContentProtection xmlns="urn:other" schemeIdUri="x"/>'), "an unknown system"),
                ("only a key ID", adaptation_set("video", '<Role cenc:default_KID="0"/>'), "Common Encryption"),
                ("only a pssh", adaptation_set("video", "<cenc:pssh>AAAA</cenc:pssh>"), "Common Encryption"),
                ("only a PlayReady header", adaptation_set("video", "<mspr:pro>AAAA</mspr:pro>"), "Common Encryption")):
            with self.subTest(name):
                self.refuses(system, manifests.read_dash, dash(period), SITE)

    def test_a_comment_is_no_drm(self):
        drm.check_dash(xml.etree.ElementTree.fromstring(dash("<!-- ContentProtection -->" + adaptation_set("video"))))


class MediaFiles(Case):
    def test_encrypted_mp4_files_are_refused(self):
        for name, data, system in (
                ("made by FFmpeg", ENCRYPTED_BY_FFMPEG, "Common Encryption"),
                ("encrypted picture", mp4(codec=b"encv"), "Common Encryption"),
                ("encrypted sound", mp4(codec=b"enca"), "Common Encryption"),
                ("FairPlay in iTunes files", mp4(codec=b"drms"), "FairPlay"),
                ("Widevine", mp4(pssh(WIDEVINE)), "Widevine"),
                ("the system's name is better than the general one", mp4(pssh(PLAYREADY), codec=b"encv"), "PlayReady"),
                ("FairPlay", mp4(pssh(FAIRPLAY)), "FairPlay"),
                ("a piece of a stream", box(b"styp", b"msdh") + box(b"moof", box(b"traf", box(b"senc"))), "Common Encryption"),
                ("a piece that starts with its index", box(b"sidx") + box(b"moof", pssh(WIDEVINE)), "Widevine"),
                ("a long box in front", box(b"ftyp") + b"\0\0\0\1mdat" + (16).to_bytes(8) + box(b"moov", pssh(WIDEVINE)), "Widevine"),
                ("a box up to the end of the file", box(b"ftyp") + bytes(4) + b"moov" + pssh(WIDEVINE), "Widevine")):
            with self.subTest(name):
                self.refuses(system, drm.check_media, data)

    def test_encrypted_webm_files_are_refused(self):
        self.refuses("WebM encryption", drm.check_media, webm(element("5035")))

    def test_other_files_pass(self):
        for name, data in (("MP4", mp4()), ("WebM", webm()), ("compressed WebM", webm(element("5034"))), ("nothing", b""),
                           ("MPEG-TS", b"G" * 188), ("text", b"encv pssh senc"),
                           ("a picture that happens to contain a mark", mp4() + box(b"mdat", box(b"encv"), pssh(WIDEVINE)))):
            with self.subTest(name):
                drm.check_media(data)

    def test_a_file_can_be_checked_without_loading_it(self):
        with tempfile.TemporaryFile() as file:
            file.write(box(b"ftyp") + box(b"mdat", bytes(100_000)) + box(b"moov", pssh(WIDEVINE)))
            file.flush()
            with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
                self.refuses("Widevine", drm.check_media, data)

    def test_damaged_files_do_no_harm(self):
        start = time.monotonic()
        for data in (box(b"ftyp") + b"\0\0\0\7moov" * 1000, box(b"ftyp") + b"\xff\xff\xff\xffmoov", box(b"ftyp") + b"\0\0\0\1moov",
                     box(b"ftyp") + box(b"moov") * 300_000, box(b"ftyp")[:7], b"\x1a\x45\xdf\xa3", b"\x1a\x45\xdf\xa3" + bytes(1000),
                     b"\x1a\x45\xdf\xa3" + b"\x18\x53\x80\x67\xff" * 5000, webm()[:30], webm()[:-20]):
            drm.check_media(data)
        nested = b""
        for _ in range(5000):
            nested = box(b"moov", nested)
        drm.check_media(box(b"ftyp") + nested)
        self.assertLess(time.monotonic() - start, 5)


if __name__ == "__main__":
    unittest.main()
