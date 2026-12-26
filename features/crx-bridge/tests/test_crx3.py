# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import base64
import hashlib
import io
import os
import pathlib
import stat
import struct
import tempfile
import unittest
import zipfile
from unittest import mock

from crx_builder import (EcdsaKey, RsaKey, crx3, der, der_number, developer_key, make_crx, make_zip, other_key,
                         protobuf, store_key)

FILES = {"manifest.json": {"manifest_version": 3, "name": "Test", "version": "1"}, "js/a.js": "a()"}

# Packed by Chrome for Testing 159 (--pack-extension), not by crx_builder.py.
PACKED_BY_CHROMIUM = base64.b64decode("""
Q3IyNAMAAABFAgAAEqwECqYCMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA21Qnm9xQ+U/4TwsfoiGe7epGG1KsSzmV
euxdEXTZJayNlQg62d2i248gXwuWf93IaphPQQO8kW+W/ihgnBXaSmfxU06k/Qlxh6jWId9Ex9mr12onbuH4ValZAz7dUAgoesiZ
eefs6pybYrkGfwQXQxw+Kwg+jmJ6608jpTVLFn9bnsWjKnN4fcgmznBxwFOzG4aW/sLz67EuCH68AcbMmZCO/WUqoOcloVM3Mefc
2k993Sih9kGIS+HNsGt+FwZg6mCaH5yMjGtKeZQT/b0XePKj6+VyBMx9ng9meEZlApxec2kRUrvG1JEVqsXKs178vezyR+X9e8oo
M4hNx7lCPQIDAQABEoACjkm2JGeTWpcL/ZpZKSY9ZObmGxmhqrd3H69X3Yrwsx89WRawgoBRmgYEHKDvXxYktDVrkpuo/dXoz7pP
jFlmu3NXU5t4s669aCMc1P2reUvS+dalI8VUVpd4QsW6ViTVyK/Dg+K5Hb405OG/qFAFz3A/HvnTEhPGJngmoSXirSzWzU8bW9sQ
y52d+M0DsiKA35wjuT3eJ3+u7YQYh67tDJC0QacvLcyYK/oXyAW2Pqy4iFekhqkTa9Xzd6ka37r0uAMGFX3AGczB9xPmckJxp0rD
ecwMwXMflzjaDf8l3YykooCAtaMgtDXRvh7fyVo/tcxZbNkRGnRCCzWZ7lu0ooLxBBIKEMQlNfy9GfGSaF8YfPA/2mJQSwMELQAA
CAgAaXGWXV9NKA40AAAAMgAAAAUAFABzdy5qcwEAEAAAAAAAAAAAAAAAAAAAAAAAS84oys9N1SsqzSvJzE3Vy8/zzCsuSczJSU3R
S0xJ8cksLknNSy3S0NBUsLVTqK7VtOYCAFBLAwQtAAAICABpcZZdrzdkA14AAABqAAAADQAUAG1hbmlmZXN0Lmpzb24BABAAAAAA
AAAAAAAAAAAAAAAAAD3KTQqAIBAG0KvEtxYp2rntAt0g1KYyUWGmHyK8e7ve+r1INoeF5JguYgklw/QK2SaCwWh9pLlxTzNsXFI4
ExT+h063UHDWx5XLmWeYF0J8BU/TXTgSw0BuvQtq/QBQSwECAAAUAAAICABpcZZdX00oDjQAAAAyAAAABQAAAAAAAAABAAAAAAAA
AAAAc3cuanNQSwECAAAUAAAICABpcZZdrzdkA14AAABqAAAADQAAAAAAAAABAAAAAABrAAAAbWFuaWZlc3QuanNvblBLBQYAAAAA
AgACAG4AAAAIAQAAAAA=
""")


class PackageTest(unittest.TestCase):
    def test_a_signed_package_is_opened(self):
        package = crx3.load(make_crx(FILES))
        self.assertEqual({"manifest.json", "js/a.js"}, set(package.archive))
        self.assertEqual(b"a()", package.archive["js/a.js"])
        self.assertEqual({hashlib.sha256(developer_key().public).hexdigest()}, package.signers)
        self.assertRegex(package.extension_id, r"\A[a-p]{32}\Z")

    def test_a_package_made_by_chromium_is_opened(self):
        package = crx3.load(PACKED_BY_CHROMIUM)
        self.assertEqual("mecfdfpmlnbjpbjcgifpbihmpadpnkgc", package.extension_id)
        self.assertEqual({"manifest.json", "sw.js"}, set(package.archive))
        self.assertIn(b"Packed by Chromium", package.archive["manifest.json"])

    def test_files_that_are_no_crx3_packages(self):
        good = make_crx(FILES)
        for name, data, message in (
                ("empty", b"", "not a Chrome extension"),
                ("a ZIP file", make_zip({"a": "b"}), "not a Chrome extension"),
                ("nothing but the magic number", b"Cr24", "cut off"),
                ("version 2", b"Cr24" + struct.pack("<II", 2, 0) + good[12:], "version 2"),
                ("a header longer than the file", b"Cr24" + struct.pack("<II", 3, 2 ** 32 - 1) + good[12:], "cut off"),
                ("no archive", make_crx({}, archive=b""), "no ZIP archive"),
                ("a text instead of an archive", make_crx({}, archive=b"hello"), "no ZIP archive"),
                ("half an archive", make_crx({}, archive=make_zip({"a": "b"})[:20]), "damaged")):
            with self.subTest(name), self.assertRaisesRegex(crx3.CrxError, message):
                crx3.load(data)

    def test_every_shortened_file_is_refused(self):
        good = make_crx(FILES)
        for size in range(0, len(good), 7):
            with self.subTest(size), self.assertRaises(crx3.CrxError):
                crx3.load(good[:size])

    def test_a_damaged_header_is_refused(self):
        for name, header in (("a number without an end", b"\xff" * 12), ("field 0", b"\x02\x00"),
                             ("a group", b"\x13"), ("a value longer than the header", b"\x12\x7f")):
            with self.subTest(name), self.assertRaisesRegex(crx3.CrxError, "header"):
                crx3.load(make_crx(FILES, extra_header=header))

    def test_unknown_header_fields_are_skipped(self):
        others = b"\x28\x96\x01" + b"\x31" + bytes(8) + b"\x3d" + bytes(4) + protobuf(4, b"verified contents")
        self.assertEqual(2, len(crx3.load(make_crx(FILES, extra_header=others)).archive))

    def test_a_file_that_is_too_large_is_not_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder, "a.crx")
            path.write_bytes(make_crx(FILES))
            self.assertEqual(2, len(crx3.read(path).archive))
            with mock.patch.object(crx3, "MAX_PACKAGE_SIZE", 100), self.assertRaisesRegex(crx3.CrxError, "larger"):
                crx3.read(path)


class SignatureTest(unittest.TestCase):
    def test_both_kinds_of_signatures_are_checked(self):
        package = crx3.load(make_crx(FILES, signers=[developer_key(), other_key(), store_key()]))
        self.assertEqual(3, len(package.signers))
        self.assertEqual(crx3.load(make_crx(FILES)).extension_id, package.extension_id)

    def test_a_store_can_be_required(self):
        store = hashlib.sha256(store_key().public).hexdigest()
        crx3.load(make_crx(FILES, signers=[developer_key(), store_key()]), required_signers=[store])
        with self.assertRaisesRegex(crx3.SignatureError, "store"):
            crx3.load(make_crx(FILES), required_signers=[store])

    def test_every_changed_byte_of_the_content_is_noticed(self):
        good = make_crx({"a": "b"})
        start = 12 + struct.unpack("<I", good[8:12])[0]
        for position in range(start, len(good)):
            data = bytearray(good)
            data[position] ^= 1
            with self.subTest(position), self.assertRaises(crx3.SignatureError):
                crx3.load(bytes(data))

    def test_one_wrong_signature_is_enough_to_refuse(self):
        class Forged(EcdsaKey):
            def sign(self, digest):
                return super().sign(hashlib.sha256(b"something else").digest())
        for signers in ([developer_key(), Forged("x")], [Forged("x")]):
            with self.assertRaisesRegex(crx3.SignatureError, "invalid"):
                crx3.load(make_crx(FILES, signers=signers))

    def test_the_id_of_another_extension_cannot_be_borrowed(self):
        victim = hashlib.sha256(other_key().public).digest()[:16]
        with self.assertRaisesRegex(crx3.SignatureError, "isn't signed with the key"):
            crx3.load(make_crx(FILES, signers=[developer_key()], crx_id=victim))

    def test_a_package_without_signature_or_id_is_refused(self):
        with self.assertRaises(crx3.SignatureError):
            crx3.load(make_crx(FILES, signers=[]))
        for crx_id in (b"", b"short", bytes(17)):
            with self.subTest(crx_id), self.assertRaisesRegex(crx3.SignatureError, "which extension"):
                crx3.load(make_crx(FILES, crx_id=crx_id))

    def test_short_rsa_keys_are_refused(self):
        with self.assertRaisesRegex(crx3.SignatureError, "invalid"):
            crx3.load(make_crx(FILES, signers=[RsaKey("short", bits=768)]))

    def test_keys_of_another_kind_are_refused(self):
        class Disguised(RsaKey):
            field = 3
        with self.assertRaisesRegex(crx3.SignatureError, "kind of key"):
            crx3.load(make_crx(FILES, signers=[Disguised("developer")]))

    def test_an_rsa_signature_with_loose_padding_is_refused(self):
        """Forgeries for small exponents hide in blocks that are only checked in part."""
        class Loose(RsaKey):
            def sign(self, digest):
                size = (self.modulus.bit_length() + 7) // 8
                start = b"\0\1" + b"\xff" * 8 + b"\0" + crx3.SHA256_INFO + digest
                block = start + b"\xff" * (size - len(start))
                return pow(int.from_bytes(block, "big"), self.secret, self.modulus).to_bytes(size, "big")
        with self.assertRaisesRegex(crx3.SignatureError, "invalid"):
            crx3.load(make_crx(FILES, signers=[Loose("developer")]))

    def test_ecdsa_with_the_published_example(self):
        """RFC 6979, A.2.5: P-256, SHA-256, message "sample"."""
        point = (0x60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6,
                 0x7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299)
        r = 0xEFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716
        s = 0xF7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8
        key, digest = EcdsaKey.wrap(point), hashlib.sha256(b"sample").digest()

        def check(r, s, key=key, digest=digest):
            return crx3._ecdsa_signature_is_valid(key, der(0x30, der_number(r) + der_number(s)), digest)
        self.assertTrue(check(r, s))
        self.assertFalse(check(r, s, digest=hashlib.sha256(b"test").digest()))
        self.assertFalse(check(r, s + 1))
        self.assertFalse(check(0, s))
        self.assertFalse(check(r, 0))
        self.assertFalse(check(r + crx3.N, s))
        self.assertFalse(check(r, s, key=EcdsaKey.wrap((point[0], point[1] ^ 1))), "a point that isn't on the curve")


class ArchiveTest(unittest.TestCase):
    def assert_refused(self, entries, error=crx3.UnsafeArchiveError):
        with self.assertRaises(error):
            crx3.load(make_crx(entries))

    def test_names_that_lead_out_of_the_folder_are_refused(self):
        for name in ("../evil.js", "a/../../evil.js", "a/..", "..", ".", "./a.js", "/etc/passwd", "//server/share",
                     "a//b", "C:/evil.js", "C:evil.js", "..\\evil.js", "a\\..\\..\\evil.js", "\\\\server\\share",
                     ".. /evil.js", "... /x", "a./b", "a /b", "file ", "file.js:stream", "con", "aux.js", "a/NUL.txt",
                     "com1", "a\nb", "a\x7fb", "a\x85b", "../folder/"):
            with self.subTest(name):
                self.assert_refused([("manifest.json", "{}"), (zipfile.ZipInfo(name), "x")])

    def test_ordinary_names_are_accepted(self):
        names = ["_locales/pt_BR/messages.json", "a b.js", "console.js", "auxiliary/nul-check.js", "ünï/日本.js",
                 ".hidden/file", "a..b.js", "x/y/z"]
        archive = crx3.load(make_crx([(name, name) for name in names])).archive
        self.assertEqual(names, list(archive))

    def test_names_are_always_utf_8(self):
        """Chrome reads them like that, whatever the archive says about them."""
        archive = bytearray(make_zip({"ä.js": "x"}))
        for offset in (6, archive.index(b"PK\1\2") + 8):
            self.assertEqual(8, archive[offset + 1] & 8, "marked as UTF-8")
            archive[offset + 1] &= ~8
        package = crx3.load(make_crx({}, archive=bytes(archive)))
        self.assertEqual({"ä.js": b"x"}, dict(package.archive))
        self.assert_refused_archive(bytes(archive).replace("ä".encode(), b"\xe4\xe4"), crx3.CrxError)

    def test_names_in_messages_cannot_pretend_to_be_text(self):
        self.assertEqual('"a b.js"', crx3.quoted("a b.js"))
        self.assertEqual(r'"ä\"\\\n\u0007\u007f\u0085"', crx3.quoted('ä"\\\n\a\x7f\x85'))

    def test_a_zero_byte_cannot_hide_the_real_name(self):
        """Python cuts such a name off, so "ok.js" + zero byte + "/../../evil" would look harmless."""
        archive = make_zip({"ok.jsZ/../../evil": "x"}).replace(b"ok.jsZ", b"ok.js\0")
        self.assert_refused_archive(archive)

    def assert_refused_archive(self, archive, error=crx3.UnsafeArchiveError):
        with self.assertRaises(error):
            crx3.load(make_crx({}, archive=archive))

    def test_links_are_refused(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.assert_refused([(link, "/etc/passwd")])

    def test_ambiguous_archives_are_refused(self):
        with self.assertWarns(UserWarning):
            twice = make_zip([("a.js", "1"), ("a.js", "2")])
        self.assert_refused_archive(twice)
        self.assert_refused([("a", "file"), ("a/b", "file in a folder of the same name")])

    def test_archives_that_would_fill_the_disk_are_refused(self):
        crx = make_crx({"zeros": bytes(10 ** 6)})
        self.assertLess(len(crx), 10 ** 4)
        with mock.patch.object(crx3, "MAX_UNPACKED_SIZE", 10 ** 6 - 1), self.assertRaises(crx3.UnsafeArchiveError):
            crx3.load(crx)
        with mock.patch.object(crx3, "MAX_FILES", 1), self.assertRaises(crx3.UnsafeArchiveError):
            crx3.load(make_crx({"a": "", "b": ""}))

    def test_a_huge_file_is_not_loaded_into_memory(self):
        archive = crx3.load(make_crx({"big.js": bytes(1000), "a.js": "x"})).archive
        with mock.patch.object(crx3, "MAX_READ_SIZE", 999):
            self.assertEqual(b"x", archive["a.js"])
            with self.assertRaisesRegex(crx3.CrxError, 'too large to be checked: "big.js"'):
                archive["big.js"]
            archive.copy("big.js", target := io.BytesIO())
        self.assertEqual(1000, len(target.getvalue()), "but it still gets into the converted package")

    def test_encrypted_and_unusual_entries_are_refused(self):
        archive = bytearray(make_zip({"a": "b"}))
        for offset in (6, archive.index(b"PK\1\2") + 8):
            archive[offset] |= 1
        self.assert_refused_archive(bytes(archive), crx3.CrxError)
        entry = zipfile.ZipInfo("a")
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as target:
            target.writestr(entry, "b", compress_type=zipfile.ZIP_LZMA)
        self.assert_refused_archive(packed.getvalue(), crx3.CrxError)

    def test_a_damaged_file_is_reported(self):
        archive = make_zip({"a": "hello world, hello world"})
        contents = archive.index(b"PK\1\2")
        # The checksum, the size, the name in front of the file itself, and its position
        for position, value in ((contents + 16, None), (contents + 24, 1), (30, 0xE4), (contents + 45, 0xFF)):
            with self.subTest(position):
                broken = bytearray(archive)
                broken[position] = broken[position] ^ 1 if value is None else value
                package = crx3.load(make_crx({}, archive=bytes(broken)))
                with self.assertRaisesRegex(crx3.CrxError, 'damaged: "a"'):
                    package.archive["a"]

    def test_extracting(self):
        package = crx3.load(make_crx({"a.js": "1", "deep/er/b.js": "2", "empty/": ""}))
        with tempfile.TemporaryDirectory() as folder:
            target = pathlib.Path(folder, "new", "folder")
            package.archive.extract(target)
            found = {str(path.relative_to(target).as_posix()): path.read_text() for path in target.rglob("*")
                     if path.is_file()}
            self.assertEqual({"a.js": "1", "deep/er/b.js": "2"}, found)
            with self.assertRaisesRegex(crx3.CrxError, "not empty"):
                package.archive.extract(target)

    def test_extracting_has_a_second_barrier(self):
        """Even if the check of the names had a gap, nothing is written outside the folder."""
        with mock.patch.object(crx3, "check_name"):
            package = crx3.load(make_crx([("../evil.js", "x")]))
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(crx3.UnsafeArchiveError):
                package.archive.extract(pathlib.Path(folder, "target"))
            self.assertEqual(["target"], os.listdir(folder))


if __name__ == "__main__":
    unittest.main()
