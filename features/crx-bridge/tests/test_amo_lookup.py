# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import json
import unittest

from crx_builder import crx3, make_crx
from amo_lookup import MAPPINGS, BrowserMappings, LookupFailed
from manifest_converter import FirefoxEditionExists, convert_package

SECOND = MAPPINGS + "&page=2"


def page(*entries, following=None):
    return json.dumps({"next": following, "results": [{"extension_id": a, "addon_guid": b} for a, b in entries]}).encode()


class MappingTest(unittest.TestCase):
    def lookup(self, pages):
        self.fetched = []

        def fetch(url):
            self.fetched.append(url)
            if isinstance(pages[url], Exception):
                raise pages[url]
            return pages[url]
        return BrowserMappings(fetch)

    def test_all_pages_are_read_once(self):
        amo = self.lookup({MAPPINGS: page(("a" * 32, "a@x"), following=SECOND), SECOND: page(("b" * 32, "{b}"))})
        self.assertEqual("a@x", amo.firefox_edition("a" * 32))
        self.assertEqual("{b}", amo.firefox_edition("b" * 32))
        self.assertIsNone(amo.firefox_edition("c" * 32))
        self.assertEqual([MAPPINGS, SECOND], self.fetched)

    def test_mozilla_does_not_learn_which_extension_it_is_about(self):
        amo = self.lookup({MAPPINGS: page()})
        amo.firefox_edition("a" * 32)
        self.assertFalse([url for url in self.fetched if "a" * 32 in url])

    def test_a_failure_is_not_taken_for_a_no(self):
        for name, pages in (
                ("no connection", {MAPPINGS: OSError("offline")}),
                ("no JSON", {MAPPINGS: b"<html>"}),
                ("other JSON", {MAPPINGS: b"[]"}),
                ("an entry without ID", {MAPPINGS: b'{"next": null, "results": [{}]}'}),
                ("the second page is missing", {MAPPINGS: page(following=SECOND), SECOND: OSError("offline")}),
                ("another server", {MAPPINGS: page(following="https://evil.example/")}),
                ("no encryption", {MAPPINGS: page(following=MAPPINGS.replace("https:", "http:"))}),
                ("no address", {MAPPINGS: page(following=["x"])}), ("a number", {MAPPINGS: page(following=7)}),
                ("a page that leads to itself", {MAPPINGS: page(following=MAPPINGS)})):
            with self.subTest(name):
                amo = self.lookup(pages)
                for _ in range(2):  # The second question must not get a different answer.
                    with self.assertRaises(LookupFailed):
                        amo.firefox_edition("a" * 32)


class HookTest(unittest.TestCase):
    """The converter asks first and accepts any object with this method."""

    def setUp(self):
        self.package = crx3.load(make_crx({"manifest.json": {"manifest_version": 3, "name": "Test", "version": "1"}}))
        self.asked = []

    def convert(self, answer):
        class Lookup:
            def firefox_edition(_, extension_id):
                self.asked.append(extension_id)
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return convert_package(self.package, Lookup())

    def test_a_firefox_edition_wins(self):
        with self.assertRaises(FirefoxEditionExists) as caught:
            self.convert("real@addon.example")
        self.assertEqual("real@addon.example", caught.exception.addon_id)
        self.assertEqual([self.package.extension_id], self.asked)

    def test_without_one_the_package_is_converted(self):
        self.assertEqual("Test", self.convert(None).name)
        self.assertEqual("Test", convert_package(self.package).name)

    def test_an_unknown_answer_stops_the_conversion(self):
        with self.assertRaises(LookupFailed):
            self.convert(LookupFailed("offline"))


if __name__ == "__main__":
    unittest.main()
