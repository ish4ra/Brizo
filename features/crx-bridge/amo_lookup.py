# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Look on Mozilla's add-on site first: is there a real Firefox edition of a Chrome extension?

A Firefox edition is signed by Mozilla, gets updates and needs no conversion, so it always wins.
`convert_package(package, amo)` accepts every object with the method of `AmoLookup`.
"""
import json
import typing
import urllib.parse

MAPPINGS = "https://services.addons.mozilla.org/api/v5/addons/browser-mappings/?browser=chrome"


class LookupFailed(Exception):
    """The answer is unknown. That isn't the same as "there is no Firefox edition"."""


class AmoLookup(typing.Protocol):
    def firefox_edition(self, extension_id: str) -> str | None:
        """The add-on ID of the Firefox edition on addons.mozilla.org, or None if there is none.

        Raises LookupFailed if that can't be found out."""


class BrowserMappings:
    """Mozilla's own list of Chrome extensions and their Firefox editions.

    Firefox uses it to import extensions from Chrome. The list is always loaded as a whole, so
    Mozilla doesn't learn which extension somebody has.

    `fetch(url)` returns the bytes of an answer. The caller supplies it, because nothing but the
    command line (with --check-amo) uses the network.
    """

    def __init__(self, fetch, url=MAPPINGS):
        self._fetch = fetch
        self._url = url
        self._editions = None

    def firefox_edition(self, extension_id):
        if self._editions is None:
            self._editions = self._load()
        return self._editions.get(extension_id)

    def _load(self):
        editions, url, seen = {}, self._url, set()
        while url:
            if not isinstance(url, str) or url in seen or not url.startswith(urllib.parse.urljoin(self._url, "/")):
                raise LookupFailed(f"addons.mozilla.org sent an unexpected next page: {url}")
            seen.add(url)
            try:
                page = json.loads(self._fetch(url))
                editions.update((entry["extension_id"], entry["addon_guid"]) for entry in page["results"])
                url = page.get("next")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                raise LookupFailed("The list of Firefox editions could not be loaded.") from error
        return editions
