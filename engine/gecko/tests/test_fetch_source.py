import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest

import mock_firefox as mock
import brand

# Stand-ins for curl and gpg: files come from a folder, and a signature is "good" or not.
CURL = '#!/bin/sh\nwhile [ $# -gt 1 ]; do [ "$1" = -o ] && out="$2"; shift; done\necho "$1" >> "$SERVER/requests"\ncp "$SERVER/$(basename "$1")" "$out"\n'
GPG = '#!/bin/sh\ncase "$*" in *--verify*) grep -q good "$3" ;; esac\n'


class FetchSource(unittest.TestCase):
    """fetch-source.sh with pretended downloads: no network, no real Firefox."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.server, self.dest = os.path.join(self.root, "server"), os.path.join(self.root, "src")
        self.gecko = os.path.join(self.root, "gecko")
        self.version = brand.load()["FIREFOX_VERSION"]
        self.tarball = f"firefox-{self.version}.source.tar.xz"
        mock.write(self.root, "content/browser/config/version.txt", self.version + "\n")
        os.makedirs(self.server)
        with tarfile.open(os.path.join(self.server, self.tarball), "w:xz") as tar:
            tar.add(os.path.join(self.root, "content"), arcname="firefox-" + self.version)
        with open(os.path.join(self.server, self.tarball), "rb") as f:
            self.sha = hashlib.sha256(f.read()).hexdigest()
        mock.write(self.server, "KEY", "key")
        self.sign(self.sha)
        for name in ("fetch-source.sh", "brand.py", "brand.json"):
            os.makedirs(self.gecko, exist_ok=True)
            shutil.copy(os.path.join(mock.GECKO, name), self.gecko)
        self.pin(self.sha)
        for name, script in (("curl", CURL), ("gpg", GPG)):
            mock.write(self.root, "bin/" + name, script)
            os.chmod(os.path.join(self.root, "bin", name), 0o755)

    def sign(self, sha, signature="good"):
        mock.write(self.server, "SHA256SUMS", f"{'0' * 64}  source/{self.tarball}.asc\n{sha}  source/{self.tarball}\n")
        mock.write(self.server, "SHA256SUMS.asc", signature)

    def pin(self, sha):
        mock.write(self.gecko, "VERSION", f"FIREFOX_VERSION={self.version}\nFIREFOX_SOURCE_SHA256={sha}\n")

    def fetch(self):
        env = {**os.environ, "PATH": os.path.join(self.root, "bin") + os.pathsep + os.environ["PATH"],
               "SERVER": self.server, "GITHUB_OUTPUT": os.path.join(self.root, "output")}
        return subprocess.run([os.environ.get("TEST_BASH", "bash"), os.path.join(self.gecko, "fetch-source.sh"), self.dest],
                              capture_output=True, text=True, env=env)

    def refused(self, message, tarball_requested):
        result = self.fetch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stdout + result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.dest, "firefox")), "must not be unpacked")
        with open(os.path.join(self.server, "requests"), encoding="utf-8") as f:
            self.assertEqual(self.tarball in f.read(), tarball_requested)

    def test_good_download(self):
        result = self.fetch()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with open(os.path.join(self.root, "output"), encoding="utf-8") as f:
            output = dict(line.strip().split("=", 1) for line in f)
        self.assertEqual(output["source_sha256"], self.sha)
        self.assertEqual(output["srcdir"], os.path.join(self.dest, "firefox"), "no version, or the compiler cache is useless after an update")
        self.assertTrue(os.path.isfile(os.path.join(output["srcdir"], "browser/config/version.txt")))
        with open(os.path.join(self.server, "requests"), encoding="utf-8") as f:
            for url in f:
                self.assertTrue(url.startswith("https://archive.mozilla.org/pub/firefox/releases/" + self.version + "/"))

    def test_bad_signature(self):
        self.sign(self.sha, signature="forged")
        self.refused("", tarball_requested=False)

    def test_mozilla_and_brizo_disagree(self):
        self.pin("1" * 64)
        self.refused("Mozilla's signed list says " + self.sha, tarball_requested=False)

    def test_changed_tarball(self):
        with open(os.path.join(self.server, self.tarball), "ab") as f:
            f.write(b"x")
        self.refused("SHA-256 mismatch", tarball_requested=True)

    def test_two_versions_never_end_up_in_one_folder(self):
        mock.write(self.dest, "firefox/old.txt", "from another version")
        result = self.fetch()
        self.assertEqual(result.returncode, 1)
        self.assertIn("exists already", result.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.server, "requests")), "nothing has to be downloaded for that")


if __name__ == "__main__":
    unittest.main()
