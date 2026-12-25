import os
import struct
import subprocess
import tempfile
import unittest
import unittest.mock

import mock_firefox as mock
import mar

CHANNEL = "brizo-beta"


def example(**changes):
    values = {"channel": CHANNEL, "version": "161.0.1.0.1.0.1",
              "entries": [("updatev3.manifest", 0o644, b"packed text"), ("app/program", 0o755, b"\x00\xff" * 700)]}
    return mar.Mar(**{**values, **changes})


class Format(unittest.TestCase):
    def test_bytes_as_mozilla_writes_them(self):
        """Field by field, as modules/libmar/src/mar_create.c in Firefox does it."""
        data = example(entries=[("a/b", 0o755, b"xyz")]).to_bytes()
        self.assertEqual(data[:4], b"MAR1")
        index, size, signatures = struct.unpack(">IQI", data[4:20])
        self.assertEqual((size, signatures), (len(data), 0))
        blocks, length, kind = struct.unpack(">III", data[20:32])
        text = b"brizo-beta\x00161.0.1.0.1.0.1\x00".ljust(63 + 31 + 2, b"\x00")  # always the longest possible size
        self.assertEqual((blocks, length, kind), (1, 8 + len(text), 1))
        self.assertEqual(data[32:32 + len(text)], text)
        self.assertEqual(data[32 + len(text):index], b"xyz")
        self.assertEqual(data[index:], struct.pack(">IIII", 16, 32 + len(text), 3, 0o755) + b"a/b\x00")

    def test_reading_gives_the_same_file(self):
        file = example()
        again = mar.parse(file.to_bytes())
        self.assertEqual((again.channel, again.version, again.entries, again.signature),
                         (file.channel, file.version, file.entries, None))
        self.assertEqual(again.to_bytes(), file.to_bytes())
        self.assertEqual(again.content("app/program"), b"\x00\xff" * 700)

    def test_damaged_files_are_refused(self):
        good = example(signature=b"s" * 512).to_bytes()
        self.assertEqual(mar.parse(good).to_bytes(), good)
        for damaged in (b"", b"MAR1", b"PK\x03\x04" + good[4:], good[:-1], good + b"x", good[:len(good) // 2],
                        good.replace(b"brizo-beta\x00", b"brizo-beta\x01")):
            with self.assertRaises(mar.MarError):
                mar.parse(damaged)
        for position in range(4, 28):  # every length and every counter in front of the signature
            for bit in (0x01, 0x80):
                changed = bytearray(good)
                changed[position] ^= bit
                with self.assertRaises(mar.MarError):
                    mar.parse(bytes(changed))

    def test_limits_of_the_updater(self):
        for wrong in ({"channel": "c" * 64}, {"channel": ""}, {"version": "1" * 32}, {"version": ""}):
            with self.assertRaises(mar.MarError):
                example(**wrong).to_bytes()


class Signatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key, folder = mock.throwaway()
        cls.certificate = os.path.join(folder, "beta.der")
        cls.other_key, folder = mock.throwaway("stable")
        cls.other = os.path.join(folder, "stable.der")
        cls.signed = mar.sign(example(), cls.key, cls.certificate)

    def test_openssl_agrees_with_the_layout(self):
        """The signature covers every byte except itself. Checked here without mar.verify."""
        data = self.signed.to_bytes()
        count, algorithm, length = struct.unpack(">III", data[16:28])
        self.assertEqual((count, algorithm, length), (1, 2, 512))
        with tempfile.TemporaryDirectory() as folder:
            files = {"signed": data[:28] + data[28 + 512:], "signature": data[28:28 + 512], "key": mar.public_key(self.certificate)}
            for name, content in files.items():
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(content)
            subprocess.run(["openssl", "dgst", "-sha384", "-verify", "key", "-signature", "signature", "signed"],
                           cwd=folder, check=True, capture_output=True)

    def test_only_the_right_key_and_the_untouched_file(self):
        mar.verify(mar.parse(self.signed.to_bytes()), self.certificate)
        with self.assertRaisesRegex(mar.MarError, "does not belong to stable.der"):
            mar.verify(self.signed, self.other)
        with self.assertRaisesRegex(mar.MarError, "not signed"):
            mar.verify(example(), self.certificate)
        good = self.signed
        for changes in ({"channel": "brizo-stable"}, {"version": "999.0"}, {"entries": good.entries[:1]},
                        {"entries": [good.entries[0], ("app/program", 0o755, b"\x01" + good.entries[1][2][1:])]},
                        {"entries": [good.entries[0], ("app/program", 0o644, good.entries[1][2])]}):
            with self.assertRaisesRegex(mar.MarError, "does not belong"):
                mar.verify(example(**changes, signature=good.signature), self.certificate)

    def test_a_wrong_pair_never_signs(self):
        with self.assertRaisesRegex(mar.MarError, "does not belong"):
            mar.sign(example(), self.other_key, self.certificate)
        with self.assertRaisesRegex(mar.MarError, "already signed"):
            mar.sign(self.signed, self.key, self.certificate)
        mar.check_key(self.key, self.certificate)
        with self.assertRaisesRegex(mar.MarError, "private key and stable.der do not belong together"):
            mar.check_key(self.key, self.other)

    def test_certificates_that_the_updater_could_not_use(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "beta.der")
            small = os.path.join(folder, "small.der")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=x", "-keyout",
                            os.path.join(folder, "small.pem"), "-outform", "DER", "-out", small], check=True, capture_output=True)
            with open(small, "rb") as f, open(self.certificate, "rb") as g:
                short, good = f.read(), g.read()
            pem = subprocess.run(["openssl", "x509", "-inform", "DER"], input=good, check=True, capture_output=True).stdout
            for content, problem in ((self.key, "PRIVATE key"), (pem, "not a certificate in DER"), (b"", "not a certificate in DER"),
                                     (good[:-10], "openssl x509 failed"), (short, "RSA key with 4096 bits")):
                with open(path, "wb") as f:
                    f.write(content)
                with self.assertRaisesRegex(mar.MarError, problem):
                    mar.public_key(path)

    def test_the_format_of_a_certificate(self):
        """Made in two ways. It depends on the openssl which way gives format 1, and which format 3."""
        with tempfile.TemporaryDirectory() as folder:
            key, request, second = (os.path.join(folder, name) for name in ("key.pem", "request.pem", "second.der"))
            with open(key, "wb") as f:
                f.write(self.key)
            for command in (["req", "-new", "-key", key, "-subj", "/CN=x", "-out", request],
                            ["x509", "-req", "-in", request, "-signkey", key, "-outform", "DER", "-out", second]):
                subprocess.run(["openssl", *command], check=True, capture_output=True)
            self.assertEqual(mar.certificate_format(self.certificate), 1, "a Mac makes format 1")
            for path in (self.certificate, second):
                text = mar.openssl("x509", "-inform", "DER", "-noout", "-text", "-in", path).decode()
                self.assertIn(f"Version: {mar.certificate_format(path)} (", text)

    def test_the_key_stays_out_of_sight(self):
        """Not in the arguments, not in the environment, not on the disk, not in an error message."""
        seen, real = [], subprocess.run

        def watch(command, **options):
            seen.append((command, options))
            return real(command, **options)
        secret = self.key.decode().splitlines()[5]
        with unittest.mock.patch.object(mar.subprocess, "run", watch), \
                unittest.mock.patch.object(mar.tempfile, "TemporaryDirectory", side_effect=AssertionError("a file")):
            mar.openssl("dgst", "-sha384", "-sign", "KEY", data=b"x", key=self.key)
            broken = self.key[:self.key.index(secret.encode()) + 30] + self.key[-60:]
            with self.assertRaises(mar.MarError) as caught:
                mar.openssl("dgst", "-sha384", "-sign", "KEY", data=b"x", key=broken)
        self.assertEqual(str(caught.exception), "openssl dgst failed")
        self.assertEqual(len(seen), 2)
        self.assertNotIn(secret, repr(seen))
        self.assertIn("/dev/fd/", repr(seen[0][0]))

    def test_every_throwaway_key_is_a_new_one(self):
        self.assertNotEqual(self.key, self.other_key)
        self.assertIn(b"PRIVATE KEY", self.key.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
