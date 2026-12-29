"""The parts of the Media Grabber that need no browser: the engine that puts videos together, and the rules for the
list in its panel (tests/media/*.test.mjs)."""
import unittest

from node_tests import NodeTests


class MediaEngine(NodeTests):
    def test_putting_videos_together(self):
        self.run_file("media", "engine.test.mjs", at_least=20)

    def test_parts_that_come_more_than_once(self):
        self.run_file("media", "arrange.test.mjs", at_least=21)

    def test_the_list_of_a_page(self):
        self.run_file("media", "page.test.mjs", at_least=20)


if __name__ == "__main__":
    unittest.main()
