# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import unittest

import crx_builder  # noqa: F401  (makes the modules of the bridge available)
from code_scan import WORKER_EVENTS, WORKER_FUNCTIONS, api_calls, imported_names


class ApiCallTest(unittest.TestCase):
    def test_calls_that_are_found(self):
        for text, names in (
                ("chrome.tabs.query({}, f)", ["tabs.query"]),
                ("browser.tabs.query({})", ["tabs.query"]),
                ("window.chrome.storage.local.get('x')", ["storage.local"]),
                ("globalThis.chrome?.sidePanel?.open?.({})", ["sidePanel.open"]),
                ("chrome\n  .devtools\n  .panels\n  .create()", ["devtools.panels.create"]),
                ("chrome.storage.session.setAccessLevel({})", ["storage.session.setAccessLevel"]),
                ("chrome.identity.launchWebAuthFlow.bind(x)", ["identity.launchWebAuthFlow"]),
                ("chrome.system.cpu.getInfo()", ["system.cpu"]),
                ("chrome.runtime.onMessage.addListener(f)", ["runtime.onMessage"]),
                ("chrome.brandNew.call()", ["brandNew.call"]),
                ("const b = chrome; b.identity.getAuthToken()", ["identity.getAuthToken"]),
                ("chrome.\u00a0tabs\u2028.\ufeffquery()", ["tabs.query"]),  # White space in JavaScript, too
                ("chrome.täbs.query()", []),
                ("chrome.tabs.query(); chrome.gcm.register(); chrome.tabs.query()", ["gcm.register", "tabs.query"])):
            with self.subTest(text):
                self.assertEqual(names, api_calls(text))

    def test_words_that_only_look_like_calls(self):
        for text in ("open('https://chrome.google.com/webstore')", "if (window.chrome && chrome.tabs) f()", "notchrome.gcm.x()",
                     "google-chrome.gcm.x", "browser.name.toLowerCase()", "$chrome.gcm.x()", "'chrome'.length", "chrome.csi()"):
            with self.subTest(text):
                self.assertEqual([], api_calls(text))


class ImportScriptsTest(unittest.TestCase):
    def test_names(self):
        for text, names in (
                ("importScripts('a.js')", ["a.js"]),
                ('importScripts("a.js", `b.js`,\n  "c.js",\n)', ["a.js", "b.js", "c.js"]),
                ("importScripts ( 'a (1).js' ); importScripts('b.js')", ["a (1).js", "b.js"]),
                ("importScripts()", []),
                ("typeof importScripts === 'function'", []),
                ("// importScripts('a.js')\n/**\n * importScripts('b.js')\n */\nimportScripts('c.js')", ["c.js"]),
                ("x = 'http://a'; importScripts('a.js')", ["a.js"]),
                ("importScripts(url)", [None]),
                ("importScripts('a.js', url)", ["a.js", None]),
                ("importScripts('a' + '.js')", [None]),
                ("importScripts('a\\'b.js')", [None]),
                ("importScripts(`${x}.js`)", [None]),
                ("importScripts(", [None])):
            with self.subTest(text):
                self.assertEqual(names, list(imported_names(text)))


class WorkerTest(unittest.TestCase):
    def test_what_only_service_workers_have(self):
        for text in ('self.addEventListener("install", f)', "addEventListener ( 'fetch', f)", "self.onactivate = f",
                     "self.skipWaiting()", "e.waitUntil(clients.claim())"):
            self.assertRegex(text, WORKER_EVENTS)
        for text in ("button.addEventListener('activate', f)", "addEventListener('click', f)", "x.onfetch = 1", "my.skipWaiting()"):
            self.assertNotRegex(text, WORKER_EVENTS)
        for text in ("await clients.matchAll()", "self.clients . openWindow(u)", "self.registration.showNotification('x')"):
            self.assertRegex(text, WORKER_FUNCTIONS)
        for text in ("my.clients.matchAll()", "clients.get(1)", "registration.update()"):
            self.assertNotRegex(text, WORKER_FUNCTIONS)


class HostileTextTest(unittest.TestCase):
    def test_repetitions_do_not_take_forever(self):
        """The work must grow with the size of a script, not with its square."""
        for part in ("importScripts(", "importScripts('", "importScripts('a',", "chrome", "chrome ", "chrome.a", ". ", "chrome.a.",
                     "chrome\n\n", "addEventListener(", "self . ", "clients ", "'", "// importScripts("):
            text = part * (400_000 // len(part))
            with self.subTest(part):
                api_calls(text)
                list(imported_names(text))
                WORKER_EVENTS.search(text)
                WORKER_FUNCTIONS.search(text)


if __name__ == "__main__":
    unittest.main()
