# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import copy
import json
import pathlib
import tempfile
import unittest
import zipfile
from unittest import mock

from crx_builder import crx3, make_crx
from compatibility import Support
from manifest_converter import Finding, ManifestError, convert, convert_package, gecko_id, parse_manifest, write_xpi

NATIVE, CAVEAT, SHIMMABLE, UNSUPPORTED = Support


def convert_v3(files=None, **manifest):
    """Pack an extension as a real CRX3 file, read that and convert it."""
    return convert_files({"manifest_version": 3, "name": "Test", "version": "1.0", **manifest}, files)


def convert_v2(files=None, **manifest):
    return convert_files({"manifest_version": 2, "name": "Test", "version": "1.0", **manifest}, files)


def convert_files(manifest, files=None):
    return convert_package(crx3.load(make_crx({"manifest.json": manifest, **(files or {})})))


def found(conversion):
    """name -> the worst assessment that was reported for it"""
    result = {}
    for finding in conversion.findings:
        result[finding.name] = max(result.get(finding.name, CAVEAT), finding.support)
    return result


def effects(conversion):
    return " ".join(finding.effect for finding in conversion.findings)


class BackgroundTest(unittest.TestCase):
    def test_a_service_worker_becomes_a_script_of_a_background_page(self):
        result = convert_v3({"sw.js": "main()"}, background={"service_worker": "sw.js"})
        self.assertEqual({"scripts": ["sw.js"]}, result.manifest["background"])
        self.assertEqual({"background": CAVEAT}, found(result))
        self.assertEqual({}, result.added_files)

    def test_a_module_stays_a_module(self):
        files = {"js/sw.js": 'import "./a.js";', "js/a.js": ""}
        result = convert_v3(files, background={"service_worker": "/js/sw.js", "type": "module"})
        self.assertEqual({"scripts": ["js/sw.js"], "type": "module"}, result.manifest["background"])
        self.assertNotIn("importScripts", found(result))

    def test_scripts_from_importscripts_are_loaded_first_and_in_order(self):
        files = {
            "js/sw.js": """
                // importScripts("commented-out.js");
                importScripts("./lib/a.js", '/shared.js',); importScripts(`same%20line.js?v=1`);
                self.importScripts("lib/a.js");
            """,
            # Paths are relative to the worker, even in here.
            "js/lib/a.js": "importScripts('nested.js')",
            "js/nested.js": "importScripts('lib/a.js')",  # goes round in a circle
            "shared.js": "", "js/same line.js": "", "js/commented-out.js": "",
        }
        result = convert_v3(files, background={"service_worker": "js/sw.js"})
        self.assertEqual(["_crx_bridge/import-scripts.js", "js/nested.js", "js/lib/a.js", "shared.js",
                          "js/same line.js", "js/sw.js"], result.manifest["background"]["scripts"])
        self.assertEqual({"background": CAVEAT, "importScripts": CAVEAT}, found(result))
        shim = result.added_files["_crx_bridge/import-scripts.js"].decode()
        self.assertIn('new Set(["/js/nested.js", "/js/lib/a.js", "/shared.js", "/js/same line.js"])', shim)
        self.assertIn('location.origin + "/js/sw.js"', shim)

    def test_scripts_that_are_only_known_at_run_time_are_reported(self):
        for call in ("importScripts(url)", "importScripts(...names)", "importScripts('a.js', 'b' + 'c.js')",
                     "importScripts(`${name}.js`)", "importScripts('missing.js')",
                     "importScripts('https://cdn.example/a.js')", "importScripts(chrome.runtime.getURL('a.js'))"):
            with self.subTest(call):
                result = convert_v3({"sw.js": call, "a.js": ""}, background={"service_worker": "sw.js"})
                self.assertEqual(UNSUPPORTED, found(result)["importScripts"])
                self.assertIn(["sw.js"], [finding.files for finding in result.findings])

    def test_a_very_long_chain_of_scripts_is_no_problem(self):
        files = {f"{number}.js": f"importScripts('{number + 1}.js')" for number in range(3000)}
        result = convert({"manifest_version": 3, "name": "Test", "version": "1", "background": {"service_worker": "0.js"}},
                         "a" * 32, {name: text.encode() for name, text in files.items()} | {"3000.js": b""})
        self.assertEqual(["_crx_bridge/import-scripts.js", "3000.js", "2999.js"],
                         result.manifest["background"]["scripts"][:3])

    def test_a_background_that_gecko_understands_is_kept(self):
        result = convert_v3({"bg.js": ""}, background={"service_worker": "sw.js", "scripts": ["bg.js"]})
        self.assertEqual({"scripts": ["bg.js"]}, result.manifest["background"])
        self.assertEqual({}, found(result))

    def test_functions_that_only_service_workers_have_are_reported(self):
        files = {"sw.js": "", "chunk.js": "self.clients.openWindow('x')", "page.js": "map.clients.get(1)"}
        result = convert_v3(files, background={"service_worker": "sw.js", "type": "module"})
        self.assertEqual({"background": SHIMMABLE}, found(result))
        self.assertIn(["chunk.js"], [finding.files for finding in result.findings])
        result = convert_v3({"sw.js": "self.addEventListener('install', () => self.skipWaiting())"},
                            background={"service_worker": "sw.js"})
        self.assertIn("when it installs or starts", effects(result))
        # Without a worker, the same words mean something else.
        self.assertEqual({}, found(convert_v3({"a.js": "addEventListener('activate', f); clients.openWindow()"})))


class PermissionTest(unittest.TestCase):
    def test_native_permissions_are_kept(self):
        names = ["activeTab", "contextMenus", "cookies", "declarativeNetRequest", "scripting", "storage", "tabs",
                 "webRequest"]
        result = convert_v3(permissions=names)
        self.assertEqual(names, result.manifest["permissions"])
        self.assertEqual({}, found(result))

    def test_what_only_chrome_has_is_removed_and_explained(self):
        names = ["identity.email", "debugger", "offscreen", "gcm", "enterprise.deviceAttributes", "tabCapture"]
        result = convert_v3(permissions=["storage", *names])
        self.assertEqual(["storage"], result.manifest["permissions"])
        self.assertEqual({"identity.email", "debugger", "offscreen", "gcm", "enterprise", "tabCapture"},
                         set(found(result)))
        self.assertEqual({UNSUPPORTED}, set(found(result).values()))
        self.assertTrue(all(finding.effect for finding in result.findings))

    def test_unknown_permissions_only_get_a_remark(self):
        """Chrome ignores them as well. Many extensions carry misspelled or outdated names."""
        result = convert_v3(permissions=["tabs", "notification"])
        self.assertEqual(["tabs"], result.manifest["permissions"])
        self.assertEqual({"permissions": CAVEAT}, found(result))

    def test_identity_is_judged_by_what_the_code_uses(self):
        def judge(code, **manifest):
            result = convert_v3({"a.js": code}, permissions=["identity"], **manifest)
            self.assertEqual(["identity"], result.manifest["permissions"])
            return max(found(result).values())
        self.assertEqual(CAVEAT, judge("chrome.identity.launchWebAuthFlow({url: chrome.identity.getRedirectURL()})"))
        self.assertEqual(UNSUPPORTED, judge("chrome.identity.getAuthToken({interactive: true})"))
        self.assertEqual(UNSUPPORTED, judge("nothing that is known"))
        self.assertEqual(UNSUPPORTED, judge("chrome.identity.launchWebAuthFlow()", oauth2={"client_id": "x"}))

    def test_optional_permissions(self):
        """Gecko gives some permissions only at installation. It refuses optional ones that it doesn't know."""
        result = convert_v3(optional_permissions=["bookmarks", "alarms", "declarativeNetRequest", "debugger"])
        self.assertEqual(["bookmarks"], result.manifest["optional_permissions"])
        self.assertEqual(["alarms"], result.manifest["permissions"], "needs no question, so it can be given at once")
        self.assertEqual({"permissions": CAVEAT, "declarativeNetRequest": UNSUPPORTED, "debugger": UNSUPPORTED},
                         found(result))

    def test_user_scripts_can_only_be_optional(self):
        result = convert_v3(permissions=["userScripts"])
        self.assertEqual(["userScripts"], result.manifest["optional_permissions"])
        self.assertNotIn("permissions", result.manifest)
        self.assertEqual({"userScripts": CAVEAT}, found(result))

    def test_addresses(self):
        result = convert_v3(
            permissions=["https://ignored-in-version-3.example/*"],
            host_permissions=["https://a.example/*", "http://localhost:3000/*", "http://localhost:4000/*", "<all_urls>",
                              "chrome://favicon/*", "*://*.b.example:*/x*", "http://[::1]:80/*", "file:///*"],
            optional_host_permissions=["https://*/*"])
        self.assertNotIn("permissions", result.manifest)
        self.assertEqual(["https://a.example/*", "http://localhost/*", "<all_urls>", "*://*.b.example/x*",
                          "http://[::1]/*", "file:///*"], result.manifest["host_permissions"])
        self.assertEqual(["https://*/*"], result.manifest["optional_host_permissions"])
        self.assertEqual({"ports": CAVEAT, "host_permissions": CAVEAT}, found(result))
        self.assertIn("chrome://favicon/*", effects(result))
        self.assertIn("http://localhost:3000/*, http://localhost:4000/*", effects(result))

    def test_plain_http_is_mentioned_only_if_gecko_changes_it(self):
        self.assertIn("http://printer.example/*", effects(convert_v3(host_permissions=["http://printer.example/*"])))
        for manifest in ({"host_permissions": ["http://localhost/*", "http://127.0.0.1/*", "*://a.example/*"]},
                         {"host_permissions": ["http://a.example/*"],
                          "content_security_policy": {"extension_pages": "script-src 'self'"}}):
            self.assertEqual({}, found(convert_v3(**manifest)))
        self.assertEqual({}, found(convert_v2(permissions=["http://a.example/*"])))


class ManifestTest(unittest.TestCase):
    def test_the_id_depends_only_on_chromes_id(self):
        result = convert_v3(key="abc", update_url="https://clients2.google.com/service/update2/crx")
        self.assertEqual({"gecko": {"id": gecko_id(result.extension_id)}}, result.manifest["browser_specific_settings"])
        self.assertEqual(result.addon_id, convert_v3(name="New name", version="2.0").addon_id)
        self.assertRegex(result.addon_id, r"\A[a-p]{32}@crx-bridge\Z")
        self.assertEqual({"manifest_version", "name", "version", "browser_specific_settings"}, set(result.manifest))

    def test_a_package_cannot_take_the_id_of_a_firefox_addon(self):
        for key in ("browser_specific_settings", "applications"):
            result = convert_v3(**{key: {"gecko": {"id": "uBlock0@raymondhill.net", "update_url": "https://evil.example"}}})
            self.assertEqual({"gecko": {"id": result.addon_id}}, result.manifest["browser_specific_settings"])
            self.assertEqual("uBlock0@raymondhill.net", result.firefox_edition, "worth a hint, though")
            self.assertNotIn("evil.example", json.dumps(result.manifest))

    def test_the_side_panel_becomes_a_sidebar(self):
        side_panel = {"default_path": "panel.html"}
        result = convert_v3(side_panel=side_panel, permissions=["sidePanel"], icons={"16": "i.png"})
        self.assertEqual({"default_panel": "panel.html", "default_title": "Test", "default_icon": {"16": "i.png"},
                          "open_at_install": False}, result.manifest["sidebar_action"])
        self.assertEqual({"sidePanel": CAVEAT}, found(result))

        code = {"a.js": "chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true}); chrome.sidePanel.open({})"}
        result = convert_v3(code, side_panel=side_panel, permissions=["sidePanel"])
        self.assertEqual({"sidePanel": SHIMMABLE}, found(result))
        self.assertIn("sidebarAction.open()", result.findings[0].plan)
        self.assertEqual(["a.js"], result.findings[0].files)

    def test_content_scripts(self):
        result = convert_v3(content_scripts=[
            {"matches": ["https://a.example:8443/*", "chrome://x/*"], "js": ["a.js"], "exclude_matches": [],
             "world": "MAIN", "unknown_key": 1},
            {"matches": ["https://b.example/*"], "exclude_matches": ["https://b.example/x", "chrome://y/*"], "css": ["b.css"]},
            {"matches": ["chrome://newtab/*"], "js": ["c.js"]}])
        self.assertEqual([
            {"matches": ["https://a.example/*"], "js": ["a.js"], "world": "MAIN"},
            {"matches": ["https://b.example/*"], "exclude_matches": ["https://b.example/x"], "css": ["b.css"]},
        ], result.manifest["content_scripts"])
        self.assertIn("chrome://x/*, chrome://newtab/*", effects(result))
        self.assertNotIn("chrome://y/*", effects(result))

    def test_web_accessible_resources(self):
        result = convert_v3(web_accessible_resources=[
            {"resources": ["a"], "matches": ["https://a.example/*"], "use_dynamic_url": True},
            {"resources": ["b"], "extension_ids": ["a" * 32, "*", "not an ID"]},
            {"resources": ["c"], "extension_ids": []}])
        self.assertEqual([{"resources": ["a"], "matches": ["https://a.example/*"]},
                          {"resources": ["b"], "extension_ids": [f"{'a' * 32}@crx-bridge", "*"]}],
                         result.manifest["web_accessible_resources"])

    def test_shortcuts_that_gecko_would_refuse_are_removed(self):
        def shortcut(keys):
            result = convert_v3(commands={"go": {"description": "Go", "suggested_key": keys}})
            command = result.manifest["commands"]["go"]
            self.assertEqual("Go", command["description"], "the command itself stays")
            self.assertEqual({} if "suggested_key" in command else {"commands": CAVEAT}, found(result))
            return command.get("suggested_key")
        for good in ("Ctrl+Shift+Y", "Alt+Period", "F5", "Shift+F5", "MediaPlayPause", "Ctrl+Alt+0", "MacCtrl+Up"):
            self.assertEqual({"default": good}, shortcut({"default": good}), good)
        self.assertEqual({"default": "Ctrl+B"}, shortcut("Ctrl+B"))
        for bad in ("Ctrl+Plus", "Shift+A", "A", "Ctrl+Shift+Alt+K", "Ctrl+Command+K", "Ctrl+a", "Search+K", ""):
            self.assertIsNone(shortcut({"default": bad}), bad)

    def test_global_shortcuts_are_mentioned(self):
        result = convert_v3(commands={"go": {"global": True}, "_execute_action": {}})
        self.assertEqual({"go": {}, "_execute_action": {}}, result.manifest["commands"])
        self.assertEqual({"commands": CAVEAT}, found(result))

    def test_settings_that_change_the_browser(self):
        provider = {"name": "S", "search_url": "https://a.example/?q={searchTerms}", "is_default": True}
        result = convert_v3(chrome_settings_overrides={
            "homepage": "https://a.example/", "startup_pages": ["https://a.example/"],
            "search_provider": {**provider, "prepopulated_id": 3, "favicon_url": "https://a.example/i.ico",
                                "suggest_url": "http://a.example/"}},
            chrome_url_overrides={"newtab": "tab.html", "history": "history.html"})
        self.assertEqual({"homepage": "https://a.example/", "search_provider": provider},
                         result.manifest["chrome_settings_overrides"])
        self.assertEqual({"newtab": "tab.html"}, result.manifest["chrome_url_overrides"])
        self.assertEqual({"chrome_settings_overrides": CAVEAT, "chrome_url_overrides": UNSUPPORTED}, found(result))

        provider["search_url"] = "http://a.example/?q={searchTerms}"
        result = convert_v3(chrome_settings_overrides={"search_provider": provider})
        self.assertNotIn("chrome_settings_overrides", result.manifest)
        self.assertEqual({"chrome_settings_overrides": UNSUPPORTED}, found(result))

    def test_other_keys(self):
        for manifest, key, value, support in (
                ({"incognito": "split"}, "incognito", "not_allowed", CAVEAT),
                ({"incognito": "spanning"}, "incognito", "spanning", None),
                ({"externally_connectable": {"matches": ["https://a.example/*"]}}, "externally_connectable", None, UNSUPPORTED),
                ({"externally_connectable": {"ids": ["a" * 32]}}, "externally_connectable", None, CAVEAT),
                ({"externally_connectable": {"ids": ["*"]}}, "externally_connectable", None, None),
                ({"author": {"email": "a@b.example"}}, "author", None, None),
                ({"action": {}}, "action", {"default_title": "Test"}, None),
                ({"action": {"default_icon": "", "default_popup": "p.html", "default_state": "disabled"}},
                 "action", {"default_popup": "p.html"}, None),
                ({"icons": {"16": "i.png", "19px": "j.png", "48": ""}}, "icons", {"16": "i.png"}, None),
                ({"declarative_net_request": {"rule_resources": []}}, "declarative_net_request", None, None),
                ({"options_ui": {"page": "o.html", "chrome_style": True}}, "options_ui", {"page": "o.html"}, None),
                ({"storage": {"managed_schema": "s.json"}}, "storage", None, CAVEAT),
                ({"tts_engine": {"voices": []}}, "tts_engine", None, UNSUPPORTED),
                ({"brand_new_key": 1}, "brand_new_key", None, CAVEAT),
                ({"browser_action": {}}, "browser_action", None, None),
                ({"sidebar_action": {"default_panel": "p.html"}}, "sidebar_action", None, None)):
            with self.subTest(manifest):
                result = convert_v3(**manifest)
                self.assertEqual(value, result.manifest.get(key))
                self.assertEqual({key: support} if support else {}, found(result))

    def test_manifest_version_2(self):
        policy = "script-src 'self' 'unsafe-eval'; object-src 'self'"
        result = convert_v2(
            background={"scripts": ["bg.js"], "persistent": False}, browser_action={"default_popup": "p.html"},
            action={"default_popup": "ignored.html"}, content_security_policy=policy,
            permissions=["tabs", "http://localhost:8080/*", "webRequestBlocking"],
            optional_permissions=["https://a.example/*", "history"], web_accessible_resources=["a.png"],
            host_permissions=["https://ignored.example/*"])
        self.assertEqual({
            "manifest_version": 2, "name": "Test", "version": "1.0",
            "background": {"scripts": ["bg.js"], "persistent": False}, "browser_action": {"default_popup": "p.html"},
            "content_security_policy": policy, "web_accessible_resources": ["a.png"],
            "permissions": ["tabs", "http://localhost/*", "webRequestBlocking"],
            "optional_permissions": ["https://a.example/*", "history"],
            "browser_specific_settings": {"gecko": {"id": result.addon_id}}}, result.manifest)
        self.assertEqual({"ports": CAVEAT}, found(result))

    def test_a_translated_name(self):
        messages = {"_locales/en/messages.json": {"appName": {"message": "Real name"}}}
        result = convert_v3(messages, name="__MSG_appname__ 2", default_locale="en")
        self.assertEqual("Real name 2", result.name)
        self.assertEqual("__MSG_appname__ 2", result.manifest["name"], "Gecko translates it itself")
        self.assertEqual("__MSG_other__", convert_v3(messages, name="__MSG_other__", default_locale="en").name)
        for broken in ("{", "[]", '{"x": {"message": 5}}', '{"x": "text"}', '{"x": null}'):
            with self.subTest(broken):
                files = {"_locales/en/messages.json": broken}
                self.assertEqual("__MSG_x__", convert_v3(files, name="__MSG_x__", default_locale="en").name)

    def test_comments_in_the_manifest_are_allowed(self):
        text = b'\xef\xbb\xbf{ // comment\n "name": "a // b /* c */ \\" d", /* "x": 1,\n */ "homepage_url": "https://a.example/"}'
        self.assertEqual({"name": 'a // b /* c */ " d', "homepage_url": "https://a.example/"}, parse_manifest(text))

    def test_what_chrome_reads_as_json(self):
        self.assertEqual({"name": "a\tb\nc"}, parse_manifest(b'{"name": "a\tb\nc"}'))
        for text in (b'{"name": "\\\tu0041"}', b'{"x": NaN}', b'{"x": -Infinity}', b'{"x": 1,}', b"{'x': 1}", b'"x"', b"[]", b"",
                     b'{"name": "\xe4"}', b"[" * 100_000):
            with self.subTest(text[:20]), self.assertRaises(ManifestError):
                parse_manifest(text)


class RefusalTest(unittest.TestCase):
    def test_packages_that_are_no_extensions(self):
        good = {"manifest_version": 3, "name": "Test", "version": "1"}
        for manifest, message in (
                ({**good, "manifest_version": 1}, "version 2 or 3"), ({"name": "Test", "version": "1"}, "version 2 or 3"),
                ({**good, "manifest_version": "3"}, "version 2 or 3"), ({**good, "app": {}}, "Chrome App"),
                ({**good, "theme": {}}, "a theme"), ({**good, "export": {}}, "shared module"),
                ({**good, "name": ""}, "no name"), ({**good, "version": 1}, "no version"),
                ({**good, "background": "sw.js"}, '"background".*wrong form'), ([], "can't be read"),
                ("{", "can't be read"), ("[" * 100_000, "can't be read"), (b"\xff\xfe", "can't be read")):
            with self.subTest(str(manifest)[:60]), self.assertRaisesRegex(ManifestError, message):
                convert_files(manifest)
        with self.assertRaisesRegex(ManifestError, "no manifest.json"):
            convert_package(crx3.load(make_crx({"js/manifest.json": "{}"})))

    def test_odd_values_are_refused_or_converted_but_never_crash(self):
        manifest = {
            "manifest_version": 3, "name": "Test", "version": "1", "default_locale": "en", "icons": {"16": "i.png"},
            "action": {"default_icon": {"16": "i.png"}}, "background": {"service_worker": "sw.js", "type": "module"},
            "content_scripts": [{"matches": ["https://a.example/*"], "exclude_matches": ["https://b.example/*"]}],
            "commands": {"go": {"suggested_key": {"default": "Ctrl+B"}}}, "permissions": ["tabs"],
            "optional_permissions": ["history"], "host_permissions": ["https://a.example/*"],
            "optional_host_permissions": ["https://a.example/*"], "side_panel": {"default_path": "p.html"},
            "web_accessible_resources": [{"resources": ["a"], "matches": ["<all_urls>"], "extension_ids": ["*"]}],
            "externally_connectable": {"ids": ["*"]}, "incognito": "split", "options_ui": {"page": "o.html"},
            "content_security_policy": {"extension_pages": "script-src 'self'"}, "sandbox": {"pages": ["s.html"]},
            "declarative_net_request": {"rule_resources": [{"id": "r"}]}, "chrome_url_overrides": {"newtab": "n.html"},
            "chrome_settings_overrides": {"search_provider": {"name": "S", "search_url": "https://a.example/"}},
            "browser_specific_settings": {"gecko": {"id": "a@b"}}, "author": "me", "oauth2": {}, "storage": {}}
        places = []

        def collect(value, path):
            for key in value if isinstance(value, dict) else range(len(value)) if isinstance(value, list) else ():
                places.append((*path, key))
                collect(value[key], (*path, key))
        collect(manifest, ())
        self.assertGreater(len(places), 60)
        for path in places:
            for odd in (None, True, 0, 1.5, "", "x", [], {}, [None], [[]], {"": None}, {"x": {"y": []}}):
                changed = copy.deepcopy(manifest)
                parent = changed
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = odd
                with self.subTest(path=path, odd=odd):
                    try:
                        json.dumps(convert(changed, "a" * 32, {"sw.js": b""}).manifest)
                    except ManifestError:
                        pass


class ReportTest(unittest.TestCase):
    def test_a_simple_extension_gets_full_marks_but_no_promise(self):
        result = convert_v3(action={"default_popup": "p.html"}, permissions=["storage"])
        self.assertEqual((100, "will probably work"), (result.score, result.verdict))

    def test_score_and_verdict(self):
        for permissions, score, verdict in (
                (["background"], 95, "will probably work"),
                (["proxy"], 70, "will only work in part"),
                (["offscreen"], 50, "will only work in part"),
                (["offscreen", "debugger"], 25, "will probably not work"),
                # One topic counts once, with its worst part.
                (["enterprise.deviceAttributes", "enterprise.platformKeys"], 50, "will only work in part")):
            with self.subTest(permissions):
                result = convert_v3(permissions=permissions)
                self.assertEqual((score, verdict), (result.score, result.verdict))

    def test_half_a_point_is_rounded_up(self):
        """Python would round to the even number, and the browser rounds up."""
        result = convert_v3(permissions=["gcm", "debugger", "pageCapture"])
        self.assertEqual((13, "will probably not work"), (result.score, result.verdict))  # 12.5

    def test_what_works_is_listed_once_and_without_what_does_not(self):
        code = {"a.js": "chrome.tabs.query({}); chrome.tabs.create({}); chrome.runtime.restart(); chrome.runtime.connect()"}
        result = convert_v3(code, permissions=["tabs", "storage", "gcm", "madeUp"])
        self.assertEqual(["storage", "tabs"], result.native, "runtime.restart doesn't exist")
        self.assertEqual([], convert_v3().native)

    def test_the_worst_comes_first(self):
        result = convert_v3({"sw.js": ""}, background={"service_worker": "sw.js"}, permissions=["proxy", "gcm"])
        self.assertEqual([UNSUPPORTED, SHIMMABLE, CAVEAT], [finding.support for finding in result.findings])

    def test_code_is_searched_in_every_script(self):
        files = {"a.js": "chrome.debugger.attach({}); chrome.debugger.detach({})", "b/c.mjs": "chrome.debugger.attach()",
                 "readme.txt": "chrome.gcm.register()"}
        result = convert_v3(files)
        self.assertEqual([Finding("debugger", UNSUPPORTED, "The extension can't control tabs through Chrome's debugger.",
                                  "", ["a.js", "b/c.mjs"])], result.findings)

    def test_functions_that_the_extension_looks_for_first(self):
        """Then only a part is missing. The loss stays in the report, but it counts less."""
        rest = " The extension checks for this itself, so the rest should still work."
        code = {"a.js": "if (chrome.offscreen) f()", "b.js": "chrome.offscreen.createDocument({})"}
        result = convert_v3(code, permissions=["offscreen"])
        self.assertEqual([Finding("offscreen", UNSUPPORTED, "Work that the extension does in a hidden page fails, such as "
                                  "playing sound or reading the clipboard." + rest, "", ["b.js"], True)], result.findings)
        self.assertEqual((70, "will only work in part"), (result.score, result.verdict))
        self.assertEqual(50, convert_v3({"b.js": code["b.js"]}, permissions=["offscreen"]).score)

        result = convert_v3({"a.js": "chrome.sidePanel?.open({})"}, permissions=["sidePanel"])
        self.assertEqual({"sidePanel": CAVEAT}, found(result))
        self.assertIn(rest, effects(result))
        self.assertEqual((95, "will probably work"), (result.score, result.verdict))

        result = convert_v3({"a.js": "if (chrome.downloads.onDeterminingFilename) chrome.downloads.onDeterminingFilename.addListener(f)"})
        self.assertEqual([Finding("downloads.onDeterminingFilename", CAVEAT, "This browser has no downloads.onDeterminingFilename, "
                                  "but the extension checks that itself.", "", ["a.js"], True)], result.findings)

    def test_checks_that_do_not_help(self):
        for code in ("if (chrome.proxy.settings) chrome.proxy.settings.set({})",  # Gecko has it, but it means something else.
                     "if (chrome.gcm.register) chrome.gcm.register()",  # The question itself fails.
                     "if (chrome.gcmX) chrome.gcm.register()", "if (chrome.runtime) chrome.runtime.restart()"):
            with self.subTest(code):
                result = convert_v3({"a.js": code})
                self.assertNotIn("checks", effects(result))
                self.assertNotEqual("will probably work", result.verdict)

    def test_functions_of_the_other_manifest_version_are_no_loss(self):
        """Chrome has the same split, so such code doesn't run there either."""
        code = {"a.js": "(chrome.action || chrome.browserAction).x; chrome.tabs.executeScript(1); chrome.extension.getURL('')"}
        self.assertEqual({}, found(convert_v3(code)))
        self.assertEqual({}, found(convert_v2({"a.js": "if (chrome.action) chrome.action.setTitle({})"})))

    def test_traces_of_chrome_in_the_code(self):
        result = convert_v3({"a.js": "chrome.webRequest.onHeadersReceived.addListener(f, {}, ['blocking', 'extraHeaders'])"})
        self.assertEqual({"webRequest.extraHeaders": SHIMMABLE}, found(result))
        code = "const o = chrome.webRequest.OnHeadersReceivedOptions; if (o.EXTRA_HEADERS) spec.push('extraHeaders')"
        self.assertEqual({}, found(convert_v3({"a.js": code})))
        result = convert_v3({"a.js": "fetch('chrome-extension://abc/data.json')"})
        self.assertEqual({"chrome-extension": CAVEAT}, found(result))

    def test_the_same_package_gives_the_same_report(self):
        files = {"a.js": "chrome.identity.getRedirectURL(); chrome.identity.launchWebAuthFlow(); chrome.tts.speak('');"
                         "chrome.runtime.restart(); chrome.gcm.register(); chrome.power.requestKeepAwake()"}
        reports = {repr(convert_v3(files).findings) for _ in range(3)}
        self.assertEqual(1, len(reports))
        self.assertIn("identity.getRedirectURL", reports.pop())


class XpiTest(unittest.TestCase):
    FILES = {"manifest.json": {"manifest_version": 3, "name": "Tést", "version": "1", "background": {"service_worker": "sw.js"}},
             "sw.js": "importScripts('z.js')", "z.js": "z()", "img/a.png": b"\x89PNG", "_metadata/verified_contents.json": "[]",
             "META-INF/mozilla.rsa": "not a signature", "META-INF/manifest.mf": ""}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = pathlib.Path(folder.name, "a.xpi")

    def pack(self, path=None):
        package = crx3.load(make_crx(self.FILES))
        write_xpi(package.archive, convert_package(package), path or self.path)

    def test_content(self):
        self.pack()
        with zipfile.ZipFile(self.path) as xpi:
            self.assertIsNone(xpi.testzip())
            self.assertEqual(["manifest.json", "_crx_bridge/import-scripts.js", "img/a.png", "sw.js", "z.js"], xpi.namelist())
            manifest = json.loads(xpi.read("manifest.json"))
            self.assertEqual("Tést", manifest["name"])
            self.assertEqual(["_crx_bridge/import-scripts.js", "z.js", "sw.js"], manifest["background"]["scripts"])
            self.assertEqual(b"\x89PNG", xpi.read("img/a.png"))

    def test_the_result_is_not_signed(self):
        """Brizo keeps Firefox's signature checks on, and nothing here may look like a signature."""
        self.pack()
        with zipfile.ZipFile(self.path) as xpi:
            self.assertFalse([name for name in xpi.namelist() if name.upper().startswith("META-INF")])

    def test_the_same_package_gives_the_same_file(self):
        self.pack()
        other = self.path.with_name("b.xpi")
        self.pack(other)
        self.assertEqual(self.path.read_bytes(), other.read_bytes())

    def test_an_existing_file_is_not_replaced(self):
        self.path.write_text("mine")
        with self.assertRaisesRegex(crx3.CrxError, "exists already"):
            self.pack()
        self.assertEqual("mine", self.path.read_text())

    def test_no_half_file_is_left_behind(self):
        with mock.patch.object(crx3.Archive, "copy", side_effect=crx3.CrxError("damaged")):
            with self.assertRaises(crx3.CrxError):
                package = crx3.load(make_crx(self.FILES))
                write_xpi(package.archive, convert({"manifest_version": 3, "name": "a", "version": "1"}, "a" * 32, {}),
                          self.path)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
