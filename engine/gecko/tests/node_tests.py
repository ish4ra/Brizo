"""Runs tests that are written in JavaScript. Several parts of Brizo need no browser, so Node can try them."""
import os
import re
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


@unittest.skipUnless(shutil.which("node"), "needs Node")
class NodeTests(unittest.TestCase):
    def run_file(self, *path, at_least=10):
        done = subprocess.run(["node", "--test", "--test-reporter=tap", os.path.join(HERE, *path)], capture_output=True, text=True,
                              encoding="utf-8", timeout=300)
        self.assertEqual(done.returncode, 0, "\n" + done.stdout[-8000:] + done.stderr[-2000:])
        passed, failed = (int(re.search(rf"^# {word} (\d+)$", done.stdout, re.M)[1]) for word in ("pass", "fail"))
        self.assertGreaterEqual(passed, at_least, "Node has not found the tests")
        self.assertEqual(failed, 0)
