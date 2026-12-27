"""The parts of the Media Grabber that need no browser: the engine that puts videos together, and the rules for the
list in its panel. They are written in JavaScript, so Node runs their tests (tests/media/*.test.mjs)."""
import os
import re
import shutil
import subprocess
import unittest

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media")


@unittest.skipUnless(shutil.which("node"), "needs Node")
class MediaEngine(unittest.TestCase):
    def run_file(self, name):
        done = subprocess.run(["node", "--test", "--test-reporter=tap", os.path.join(FOLDER, name)], capture_output=True, text=True,
                              encoding="utf-8", timeout=300)
        self.assertEqual(done.returncode, 0, "\n" + done.stdout[-8000:] + done.stderr[-2000:])
        passed, failed = (int(re.search(rf"^# {word} (\d+)$", done.stdout, re.M)[1]) for word in ("pass", "fail"))
        self.assertGreater(passed, 10, "Node has not found the tests")
        self.assertEqual(failed, 0)

    def test_putting_videos_together(self):
        self.run_file("engine.test.mjs")

    def test_the_list_of_a_page(self):
        self.run_file("page.test.mjs")


if __name__ == "__main__":
    unittest.main()
