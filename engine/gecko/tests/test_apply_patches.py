import os
import re
import shutil
import subprocess
import tempfile
import unittest

import mock_firefox as mock

SCRIPT = os.path.join(mock.GECKO, "apply-patches.sh")
DUMMY = """Subject: test

--- not a diff line, only text ---

diff --git a/dir/a.txt b/dir/a.txt
--- a/dir/a.txt
+++ b/dir/a.txt
@@ -1,3 +1,3 @@
 one
-two
+TWO
 three
diff --git a/new.txt b/new.txt
new file mode 100644
--- /dev/null
+++ b/new.txt
@@ -0,0 +1 @@
+hello
"""


class ApplyPatches(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.src = os.path.join(self.root, "repo", "firefox-161.0")
        mock.write(self.src, "dir/a.txt", "one\ntwo\nthree\n")
        self.patches = os.path.join(self.root, "patches")
        self.series("")
        mock.write(self.patches, "0001-dummy.patch", DUMMY)

    def series(self, text):
        mock.write(self.patches, "series", text)

    def run_script(self, **env):
        return subprocess.run([os.environ.get("TEST_BASH", "bash"), SCRIPT, self.src, self.patches],
                              capture_output=True, text=True, env={**os.environ, **env})

    def content(self, name="dir/a.txt"):
        with open(os.path.join(self.src, name), encoding="utf-8", newline="") as f:
            return f.read()

    def test_empty_series_changes_nothing(self):
        for text in ("", "# only a comment\n\n", "\r\n# Windows line ends\r\n"):
            self.series(text)
            before = mock.contents(self.src)
            result = self.run_script()
            self.assertEqual((result.returncode, result.stdout), (0, "patches/series is empty: nothing to apply\n"))
            self.assertEqual(mock.contents(self.src), before)

    def test_applies_a_patch_once(self):
        self.series("# comment\n0001-dummy.patch")  # no line end at the end of the file
        first = self.run_script()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual((self.content(), self.content("new.txt")), ("one\nTWO\nthree\n", "hello\n"))
        second = self.run_script()
        self.assertEqual((second.returncode, second.stdout), (0, "patches are already applied\n"))
        self.assertEqual(self.content(), "one\nTWO\nthree\n")

    def test_a_patch_made_by_diff_works_as_well(self):
        mock.write(self.patches, "0001-dummy.patch", "\n".join(line for line in DUMMY.split("\n") if not line.startswith(("diff --git", "new file"))))
        self.series("0001-dummy.patch\n")
        result = self.run_script()
        self.assertEqual((result.returncode, result.stdout), (0, "applied 0001-dummy.patch (2 file(s))\n"), result.stderr)
        self.assertEqual((self.content(), self.content("new.txt")), ("one\nTWO\nthree\n", "hello\n"))

    def test_works_inside_another_git_repository(self):
        # Without a ceiling, `git apply` silently skips every file here and reports success.
        subprocess.run(["git", "init", "-q", os.path.join(self.root, "repo")], check=True)
        self.series("0001-dummy.patch\n")
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.content(), "one\nTWO\nthree\n")

    def test_line_ends_do_not_depend_on_the_git_settings(self):
        self.series("0001-dummy.patch\n")
        windows = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.autocrlf", "GIT_CONFIG_VALUE_0": "true"}
        self.assertEqual(self.run_script(**windows).returncode, 0)
        self.assertEqual((self.content(), self.content("new.txt")), ("one\nTWO\nthree\n", "hello\n"))

    def test_a_patch_that_does_not_fit_stops_the_build(self):
        mock.write(self.src, "dir/a.txt", "one\nchanged upstream\nthree\n")
        self.series("0001-dummy.patch\n")
        before = mock.contents(self.src)
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error::0001-dummy.patch does not apply", result.stdout)
        self.assertEqual(mock.contents(self.src), before, "a failed patch must not leave half of itself")

    def test_missing_or_empty_patch_file_stops_the_build(self):
        self.series("0002-missing.patch\n")
        self.assertNotEqual(self.run_script().returncode, 0)
        mock.write(self.patches, "0002-missing.patch", "no diff in here\n")
        self.assertNotEqual(self.run_script().returncode, 0)

    def test_other_patches_on_a_patched_tree_stop_the_build(self):
        self.series("0001-dummy.patch\n")
        self.assertEqual(self.run_script().returncode, 0)
        mock.write(self.patches, "0001-dummy.patch", DUMMY.replace("TWO", "2"))
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("unpack a fresh one", result.stdout)

    def test_missing_series_stops_the_build(self):
        os.unlink(os.path.join(self.patches, "series"))
        self.assertEqual(self.run_script().returncode, 1)


class BrizoPatches(unittest.TestCase):
    """Rules for the patches that are really applied to Firefox."""

    def setUp(self):
        self.folder = os.path.join(mock.GECKO, "patches")
        with open(os.path.join(self.folder, "series"), encoding="utf-8") as f:
            self.names = [line.strip() for line in f if line.strip() and not line.startswith("#")]

    def test_series_and_folder_agree(self):
        self.assertEqual(sorted(self.names), sorted(n for n in os.listdir(self.folder) if n.endswith(".patch")))

    def test_patches_are_explained_and_stay_away_from_security_code(self):
        for name in self.names:
            with open(os.path.join(self.folder, name), encoding="utf-8") as f:
                header, _, diff = f.read().partition("diff --git ")
            self.assertRegex(header, r"^Subject: .{10,}\n\n.{40,}", name)
            for part in re.split(r"^diff --git ", diff, flags=re.M):
                path = re.search(r"^\+\+\+ b/(.*)$", part, re.M).group(1)
                added = [line for line in part.splitlines() if re.match(r"\+(?!\+\+ )", line)]
                if path.startswith("security/mac/hardenedruntime/"):
                    self.assertEqual(added, [], f"{name} may only take rights away in {path}")
                else:
                    self.assertNotRegex(path, r"^security/|sandbox|/psm/|certverifier|AddonSettings|XPIInstall|fission", name)
                self.assertNotRegex("\n".join(added), r"signatures\.required|security\.|fission\.|safebrowsing", name)

    def test_macos_test_builds_are_signed_without_debugging_rights(self):
        with open(os.path.join(self.folder, "0003-macos-test-signing-without-debugging-rights.patch"), encoding="utf-8") as f:
            removed = re.findall(r"^-.*<key>(.*)</key>", f.read(), re.M)
        self.assertEqual(sorted(set(removed)), ["com.apple.security.cs.allow-dyld-environment-variables",
                                                "com.apple.security.get-task-allow"])


if __name__ == "__main__":
    unittest.main()
