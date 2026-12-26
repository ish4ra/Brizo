# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Convert a Chrome extension for Gecko, and say honestly what won't work.

`convert()` rewrites the manifest (V2 or V3) and reports every difference it finds. `write_xpi()`
packs the result. The XPI is not signed. Brizo keeps Firefox's signature checks on, so it refuses to
install it (see README.md).

Gecko refuses a whole extension for some small mistakes, for example a shortcut that it doesn't
allow. The rules here come from Firefox's own manifest checks.
"""
import dataclasses
import json
import math
import os
import posixpath
import re
import urllib.parse
import zipfile

import code_scan
from compatibility import GECKO, KNOWN, RULES, Assessment, Support, assess, exists_in_gecko, finds_out
from crx3 import CrxError

CAVEAT, SHIM, NONE = Support.CAVEAT, Support.SHIMMABLE, Support.UNSUPPORTED

# Files that the bridge adds. Chrome doesn't allow extensions to use names that start with "_".
BRIDGE_FOLDER = "_crx_bridge"


class ManifestError(CrxError):
    """The package isn't an extension that can be converted."""


class FirefoxEditionExists(Exception):
    """addons.mozilla.org has a real Firefox edition, which is always the better choice."""

    def __init__(self, addon_id):
        super().__init__(f"This extension has a Firefox edition on addons.mozilla.org: {addon_id}")
        self.addon_id = addon_id


@dataclasses.dataclass
class Finding:
    """Something that Gecko lacks or does differently."""
    name: str  # an API or permission ("sidePanel"), or a manifest key ("commands")
    support: Support
    effect: str
    plan: str = ""
    files: list = dataclasses.field(default_factory=list)
    is_checked: bool = False  # The extension looks for it itself, so the rest of it should still work.

    @property
    def factor(self):
        return {CAVEAT: 0.95, SHIM: 0.7, NONE: 0.7 if self.is_checked else 0.5}[self.support]


@dataclasses.dataclass
class Conversion:
    extension_id: str
    addon_id: str
    name: str
    manifest: dict
    findings: list
    native: list  # the permissions and APIs that it uses and that Gecko has, without those that have a finding
    added_files: dict
    firefox_edition: str | None  # an ID that the developer uses for Firefox

    @property
    def score(self):
        """0 to 100. Every affected topic counts once, with its worst finding."""
        worst = {}
        for finding in self.findings:
            topic = finding.name.split(".")[0]
            worst[topic] = min(worst.get(topic, 1), finding.factor)
        return int(100 * math.prod(worst.values()) + 0.5)

    @property
    def verdict(self):
        if all(finding.support is CAVEAT for finding in self.findings):
            return "will probably work"
        return "will only work in part" if self.score >= 30 else "will probably not work"


def gecko_id(extension_id):
    """The add-on ID of a converted extension.

    It depends on nothing but Chrome's ID, so an update replaces the version before it and keeps its data.
    An ID that the package itself claims for Firefox is never used: it could be another add-on's.
    """
    return f"{extension_id}@crx-bridge"


def parse_manifest(data):
    """Read manifest.json. Like Chrome, allow comments."""
    def refuse(name):
        raise ValueError(f"{name} is not JSON.")
    try:
        text = re.sub(r'("[^"\\]*(?:\\.[^"\\]*)*")|//[^\n]*|/\*.*?\*/', lambda match: match.group(1) or "",
                      data.decode("utf-8-sig"), flags=re.S)
        manifest = json.loads(text, strict=False, parse_constant=refuse)
    except (ValueError, RecursionError) as error:
        raise ManifestError("The extension's manifest.json can't be read.") from error
    if not isinstance(manifest, dict):
        raise ManifestError("The extension's manifest.json can't be read.")
    return manifest


def convert_package(package, amo=None):
    """Convert a package from crx3.load(). `amo`: see amo_lookup.py; it is asked first."""
    edition = amo.firefox_edition(package.extension_id) if amo else None
    if edition:
        raise FirefoxEditionExists(edition)
    if "manifest.json" not in package.archive:
        raise ManifestError("The package contains no manifest.json.")
    return convert(parse_manifest(package.archive["manifest.json"]), package.extension_id, package.archive)


def convert(manifest, extension_id, files):
    """Convert a manifest. `files` holds the extension's files (name -> content), to look for API calls."""
    if manifest.get("manifest_version") not in (2, 3):
        raise ManifestError("Only extensions with manifest version 2 or 3 can be converted.")
    for key, kind in (("app", "a Chrome App"), ("theme", "a theme"), ("export", "a shared module")):
        if key in manifest:
            raise ManifestError(f"This package is {kind}, not an extension.")
    if not all(isinstance(manifest.get(key), str) and manifest[key] for key in ("name", "version")):
        raise ManifestError("The extension's manifest.json has no name or no version.")
    return _Converter(manifest, extension_id, files).run()


# --- Manifest ----------------------------------------------------------------------------------

# Taken over as they are.
SAME = set(RULES["manifest"]["same"])

# Nothing is lost without these. The keys that only Gecko knows had no effect in Chrome either.
MEANINGLESS = {*RULES["manifest"]["meaningless"], *GECKO["manifest_keys"]}

LOST = {name: KNOWN[rule["like"]] if "like" in rule else Assessment(Support[rule["support"].upper()], rule["effect"])
        for rule in RULES["manifest"]["lost"] for name in rule["names"]}

PATTERN = re.compile(r"(\*|https?|wss?|ftp)://(\*|(?:\*\.)?[^*/:\[\]]+|\[[0-9A-Fa-f:.]+\])(:(?:\*|[0-9]+))?(/.*)")
SHORTCUT = re.compile(r"Media(NextTrack|PlayPause|PrevTrack|Stop)|"
                      r"((?:Alt|Command|Ctrl|MacCtrl|Shift)\s*\+\s*){0,2}(F[1-9]|F1[0-2]|[A-Z0-9]|Comma|Period|Home|End|"
                      r"PageUp|PageDown|Space|Insert|Delete|Up|Down|Left|Right)")


def convert_pattern(pattern):
    """A match pattern in Gecko's form, or None if Gecko has nothing like it.

    Gecko knows no ports: a pattern with one would be accepted but never match anything.
    """
    if pattern == "<all_urls>" or pattern.startswith("file:///"):
        return pattern
    match = PATTERN.fullmatch(pattern)
    return f"{match[1]}://{match[2]}{match[4]}" if match else None


def is_pattern(permission):
    return "://" in permission or permission == "<all_urls>"


def is_valid_shortcut(shortcut):
    """The rules of ShortcutUtils.validate() for manifests."""
    shortcut = shortcut.strip()
    if not SHORTCUT.fullmatch(shortcut):
        return False
    *modifiers, key = [part.strip() for part in shortcut.split("+")]
    is_function_key = re.fullmatch(r"F\d+|Media\w+", key)
    same = {"Command": "Ctrl"}  # Gecko treats these two as one
    if len({same.get(modifier, modifier) for modifier in modifiers}) < len(modifiers):
        return False
    return bool(is_function_key) or modifiers not in ([], ["Shift"])


class _Converter:
    def __init__(self, manifest, extension_id, files):
        self.manifest = manifest
        self.version = int(manifest["manifest_version"])
        self.extension_id = extension_id
        self.files = files
        self.findings = {}
        self.native = set()
        self.checks = set()  # missing functions that the extension looks for itself
        self.added_files = {}
        self.lost_patterns = []
        self.wider_patterns = []
        self.had_worker = False

    def run(self):
        result = {}
        for key, value in self.manifest.items():
            oldest, newest = GECKO["manifest_keys"].get(key, (2, 3))
            if not oldest <= self.version <= newest:
                continue  # "action" in version 2, for example. Chrome ignores it as well.
            handler = getattr(self, f"convert_{key}", None)
            if handler:
                value = handler(value)
                if value:
                    result[key] = value
            elif key in SAME:
                result[key] = value
            elif key not in MEANINGLESS:
                self.judge(key, LOST.get(key) or Assessment(CAVEAT, f'The browser ignores the setting "{key}".'))
        self.scan_code()
        result.update(self.permissions())
        result.update(self.sidebar(result))
        result["browser_specific_settings"] = {"gecko": {"id": gecko_id(self.extension_id)}}
        self.report_patterns()
        self.check_plain_http(result)
        findings = sorted(self.findings.values(), key=lambda finding: finding.support, reverse=True)
        native = sorted(self.native - {finding.name.split(".")[0] for finding in findings})
        return Conversion(self.extension_id, gecko_id(self.extension_id), self.localize(self.manifest["name"]), result,
                          findings, native, self.added_files, self.declared_firefox_id())

    # Helpers

    def find(self, name, support, effect, plan="", file=None, is_checked=False):
        finding = self.findings.setdefault((name.split(".")[0], effect), Finding(name, support, effect, plan, [], is_checked))
        if file and file not in finding.files:
            finding.files.append(file)

    def judge(self, name, assessment, file=None, is_checked=False):
        """Write down what is known about a permission or an API."""
        if assessment.support is Support.NATIVE:
            self.native.add(name.split(".")[0])
        else:
            self.find(name, assessment.support, assessment.effect, assessment.plan, file, is_checked)

    def judge_use(self, name, file=None):
        """The same for something that the extension uses. Many extensions look whether the browser has it, so only a part
        is missing, and the rest should still work."""
        entry, assessment, parts = entry_name(name), assess(name, self.version), name.split(".")
        is_checked = (assessment.support in (SHIM, NONE)
                      and any(".".join(parts[:end]) in self.checks for end in range(1, len(parts) + 1)))
        if is_checked and entry in KNOWN:
            assessment = Assessment(CAVEAT if assessment.support is SHIM else NONE,
                                    f"{assessment.effect} The extension checks for this itself, so the rest should still work.")
        elif is_checked:
            assessment = Assessment(CAVEAT, f"This browser has no {name}, but the extension checks that itself.")
        self.judge(entry, assessment, file, is_checked)

    def expect(self, value, kind, key):
        if not isinstance(value, kind):
            raise ManifestError(f'The setting "{key}" in the extension\'s manifest.json has the wrong form.')
        return value

    def strings(self, value, key):
        return [text for text in self.expect(value, list, key) if isinstance(text, str)]

    def known(self, value, key, kind=None):
        """An object without the entries that Gecko doesn't know."""
        allowed = GECKO["manifest_objects"][kind or key]
        return {name: entry for name, entry in self.expect(value, dict, key).items() if name in allowed}

    def patterns(self, values, key, excluded=False):
        result = []
        for pattern in self.strings(values, key):
            converted = convert_pattern(pattern)
            if converted is None:
                # Nothing is lost if a page can't be reached that was excluded anyway.
                if not excluded:
                    self.lost_patterns.append(pattern)
                continue
            if converted != pattern:
                self.wider_patterns.append(pattern)
            if converted not in result:
                result.append(converted)
        return result

    def text(self, file):
        return self.files[file].decode("utf-8", "replace") if file in self.files else ""

    def localize(self, text):
        """Replace "__MSG_name__" with that entry of the default language."""
        try:
            messages = parse_manifest(self.files[f"_locales/{self.manifest.get('default_locale')}/messages.json"])
        except (ManifestError, KeyError):
            return text
        messages = {name.lower(): entry["message"] for name, entry in messages.items()
                    if isinstance(entry, dict) and isinstance(entry.get("message"), str)}
        return re.sub(r"__MSG_([A-Za-z0-9_@]+?)__", lambda match: messages.get(match[1].lower(), match[0]), text)

    def declared_firefox_id(self):
        for key in ("browser_specific_settings", "applications"):
            settings = self.manifest.get(key)
            gecko = settings.get("gecko") if isinstance(settings, dict) else None
            if isinstance(gecko, dict) and isinstance(gecko.get("id"), str):
                return gecko["id"]
        return None

    # Manifest keys. Each method returns the new value; an empty one removes the key.

    def convert_background(self, value):
        background = self.known(value, "background")
        worker = background.pop("service_worker", None)
        background.pop("preferred_environment", None)
        if worker and not background.get("scripts") and not background.get("page"):
            worker = posixpath.normpath(self.expect(worker, str, "background").lstrip("/"))
            # Modules load other files with "import", which works in pages as well.
            is_module = background.get("type") == "module"
            background["scripts"] = [worker] if is_module else self.scripts_of_worker(worker)
            self.find("background", CAVEAT, "The extension's background runs as a page instead of a service worker.")
            self.had_worker = True
        return background

    def convert_content_scripts(self, value):
        scripts = []
        for entry in self.expect(value, list, "content_scripts"):
            script = self.known(entry, "content_scripts")
            script["matches"] = self.patterns(script.get("matches", []), "content_scripts")
            # Gecko refuses an empty list.
            excluded = self.patterns(script.pop("exclude_matches", []), "content_scripts", excluded=True)
            if excluded:
                script["exclude_matches"] = excluded
            if script["matches"]:
                scripts.append(script)
        return scripts

    def convert_web_accessible_resources(self, value):
        if self.version == 2:
            return self.strings(value, "web_accessible_resources")
        result = []
        for entry in self.expect(value, list, "web_accessible_resources"):
            entry = self.expect(entry, dict, "web_accessible_resources")
            resources = {"resources": self.strings(entry.get("resources", []), "web_accessible_resources")}
            matches = self.patterns(entry.get("matches", []), "web_accessible_resources")
            ids = [name if name == "*" else gecko_id(name) for name in self.strings(
                entry.get("extension_ids", []), "web_accessible_resources") if re.fullmatch(r"\*|[a-p]{32}", name)]
            if matches:
                resources["matches"] = matches
            if ids:
                resources["extension_ids"] = ids
            # Gecko refuses the whole extension if both are missing.
            if matches or ids:
                result.append(resources)
        return result

    def convert_action(self, value):
        return self.button(value, "action")

    def convert_browser_action(self, value):
        return self.button(value, "browser_action", "action")

    def convert_page_action(self, value):
        return self.button(value, "page_action")

    def button(self, value, key, kind=None):
        button = self.known(value, key, kind)
        if "default_icon" in button:
            button["default_icon"] = self.icon(button["default_icon"])
        # An empty button is still a button.
        return {name: entry for name, entry in button.items() if entry} or {"default_title": self.manifest.get("name")}

    def convert_icons(self, value):
        return self.icon(value)

    def icon(self, value):
        if isinstance(value, dict):
            return {size: path for size, path in value.items()
                    if re.fullmatch(r"[1-9][0-9]*", size) and isinstance(path, str) and path.strip()}
        return value if isinstance(value, str) else None

    def convert_options_ui(self, value):
        options = self.known(value, "options_ui")
        options.pop("chrome_style", None)
        return options if "page" in options else None

    def convert_commands(self, value):
        commands = {}
        for name, entry in self.expect(value, dict, "commands").items():
            entry = self.expect(entry, dict, "commands")
            command = {"description": entry["description"]} if isinstance(entry.get("description"), str) else {}
            keys = entry.get("suggested_key", {})
            keys = {"default": keys} if isinstance(keys, str) else self.expect(keys, dict, "commands")
            valid = {system: keys[system] for system in ("default", "mac", "linux", "windows")
                     if isinstance(keys.get(system), str) and is_valid_shortcut(keys[system])}
            if valid:
                command["suggested_key"] = valid
            if len(valid) < len(set(keys) & {"default", "mac", "linux", "windows"}):
                self.find("commands", CAVEAT, "The browser doesn't allow some of its keyboard shortcuts. You can "
                                              "choose others in the add-ons manager.")
            if entry.get("global"):
                self.find("commands", CAVEAT, "Its keyboard shortcuts only work while the browser is the active window.")
            commands[name] = command
        return commands

    def convert_sandbox(self, value):
        return self.known(value, "sandbox")

    def convert_content_security_policy(self, value):
        if self.version == 2:
            return self.expect(value, str, "content_security_policy")
        policies = self.expect(value, dict, "content_security_policy")
        return {name: policies[name] for name in ("extension_pages", "sandbox") if isinstance(policies.get(name), str)}

    def convert_declarative_net_request(self, value):
        rules = self.known(value, "declarative_net_request")
        return rules if rules.get("rule_resources") else None

    def convert_chrome_url_overrides(self, value):
        if set(self.expect(value, dict, "chrome_url_overrides")) - {"newtab"}:
            self.find("chrome_url_overrides", NONE, "The extension can't replace the bookmarks or history page.")
        return self.known(value, "chrome_url_overrides")

    def convert_chrome_settings_overrides(self, value):
        if "startup_pages" in self.expect(value, dict, "chrome_settings_overrides"):
            self.find("chrome_settings_overrides", CAVEAT, "The extension can't choose the pages that open at start.")
        overrides = self.known(value, "chrome_settings_overrides")
        provider = self.known(overrides.pop("search_provider", {}), "search_provider")

        def is_allowed(key):
            url = self.localize(str(provider.get(key, "")))
            return bool(re.match(r"https://|http://(localhost|127\.0\.0\.1|\[::1\])[:/]", url))
        if provider.get("name") and is_allowed("search_url"):
            if not is_allowed("suggest_url"):
                provider.pop("suggest_url", None)
            # Gecko only takes the icon from the package. Chrome loads it from the web.
            if "://" in self.localize(str(provider.get("favicon_url", ""))):
                del provider["favicon_url"]
            overrides["search_provider"] = provider
        elif provider:
            self.find("chrome_settings_overrides", NONE, "The extension's search engine can't be added. The browser "
                                                         "only accepts engines with a name and an https address.")
        return overrides

    def convert_incognito(self, value):
        if value != "split":
            return value
        self.find("incognito", CAVEAT, "The extension doesn't run in private windows.")
        return "not_allowed"

    def convert_externally_connectable(self, value):
        value = self.expect(value, dict, "externally_connectable")
        if value.get("matches"):
            self.find("externally_connectable", NONE, "Websites can't talk to the extension directly.")
        elif value.get("ids") != ["*"]:
            self.find("externally_connectable", CAVEAT, "Every other installed add-on may send messages to the "
                                                        "extension. In Chrome it accepts them only from some.")

    def convert_oauth2(self, value):
        self.judge("identity", KNOWN["identity"])

    def convert_author(self, value):
        return value if isinstance(value, str) else None

    def convert_side_panel(self, value):
        """See sidebar()."""

    def sidebar(self, converted):
        """Gecko opens the same page in its sidebar."""
        panel = self.manifest.get("side_panel")
        path = panel.get("default_path") if isinstance(panel, dict) else None
        if not isinstance(path, str) or not path:
            return {}
        sidebar = {"default_panel": path, "default_title": self.manifest.get("name"), "open_at_install": False}
        if converted.get("icons"):
            sidebar["default_icon"] = converted["icons"]
        return {"sidebar_action": sidebar}

    # Permissions

    def convert_permissions(self, value):
        """See permissions(), which handles all four keys together."""

    convert_optional_permissions = convert_host_permissions = convert_optional_host_permissions = convert_permissions

    def permissions(self):
        result = {"permissions": [], "optional_permissions": []}
        for name in self.strings(self.manifest.get("permissions", []), "permissions"):
            if is_pattern(name):
                # In version 3, Chrome ignores addresses in this list.
                if self.version == 2:
                    result["permissions"] += self.patterns([name], "permissions")
                continue
            if name in GECKO["permissions"]:
                result["permissions"].append(name)
            elif name in GECKO["optional_only_permissions"] and self.version == 3:
                result["optional_permissions"].append(name)
                self.find(name, CAVEAT, "User scripts only run after you allow them on the extension's page in the "
                                        "add-ons manager.")
                continue
            self.assess_permission(name)
        for name in self.strings(self.manifest.get("optional_permissions", []), "optional_permissions"):
            if is_pattern(name):
                if self.version == 2:
                    result["optional_permissions"] += self.patterns([name], "optional_permissions")
                continue
            if name in GECKO["optional_permissions"]:
                result["optional_permissions"].append(name)
            elif name in GECKO["permissions_without_prompt"]:
                # Gecko can't grant it later, and wouldn't ask the user about it either.
                result["permissions"].append(name)
                self.find("permissions", CAVEAT, "The extension may fail when it asks for a permission that the "
                                                 "browser already gave it at installation.")
            elif name in GECKO["permissions"]:
                self.find(name, NONE, "The browser can't give the extension this permission later. The parts that need "
                                      "it fail.")
            self.assess_permission(name)
        if self.version == 3:
            for key in ("host_permissions", "optional_host_permissions"):
                result[key] = self.patterns(self.manifest.get(key, []), key)
        return {key: list(dict.fromkeys(names)) for key, names in result.items() if names}

    def assess_permission(self, name):
        # If the code shows which part of an API it needs, that part has been judged already.
        is_judged = any(found.name.split(".")[0] == name for found in self.findings.values())
        if name == "identity" and is_judged:
            return
        if name == "sidePanel" and not is_judged and self.sidebar({}):
            self.find(name, CAVEAT, "The extension's side panel opens as a sidebar.")
            return
        if entry_name(name) in KNOWN or assess(name, self.version).support is Support.NATIVE:
            self.judge_use(name)
        else:
            # Chrome ignores misspelled and outdated permissions. If it's a real one, the code shows its use.
            self.find("permissions", CAVEAT, f'The browser ignores the permission "{name}".')

    def report_patterns(self):
        if self.lost_patterns:
            self.find("host_permissions", CAVEAT, "The browser doesn't know these addresses, so the extension can't "
                                                  f"work there: {', '.join(dict.fromkeys(self.lost_patterns))}")
        if self.wider_patterns:
            self.find("ports", CAVEAT, "The browser can't limit access to one port. The extension may use every port "
                                       f"at these addresses: {', '.join(dict.fromkeys(self.wider_patterns))}")

    def check_plain_http(self, converted):
        policy = converted.get("content_security_policy")
        if self.version == 3 and not (policy and policy.get("extension_pages")):
            hosts = [pattern for pattern in converted.get("host_permissions", [])
                     if re.match(r"(http|ws)://(?!localhost/|127\.|\[::1\])", pattern)]
            if hosts:
                self.find("http", CAVEAT, "The browser loads http:// addresses as https:// for this extension. It can't "
                                          f"reach devices without https: {', '.join(hosts)}")

    # Scripts

    def scan_code(self):
        used = []
        for file in self.files:
            if not file.lower().endswith((".js", ".mjs")):
                continue
            text = self.text(file)
            names, checks = code_scan.scan(text)
            used += [(name, file) for name in names]
            self.checks.update(check for check in checks if finds_out(check, self.version))
            # EXTRA_HEADERS is how an extension asks whether the browser knows this option.
            if re.search(r"""["']extraHeaders["']""", text) and "webRequest" in text and "EXTRA_HEADERS" not in text:
                self.find("webRequest.extraHeaders", SHIM, "Changes to network headers may fail, because the browser "
                                                           "refuses an option that only Chrome knows.",
                          'leave out "extraHeaders" in webRequest listeners', file)
            if "chrome-extension://" in text:
                self.find("chrome-extension", CAVEAT, "The extension contains addresses of its own files that are only "
                                                      "valid in Chrome.", file=file)
            if self.had_worker and code_scan.WORKER_EVENTS.search(text):
                self.find("background", CAVEAT, "Code that Chrome runs when it installs or starts the extension's "
                                                "service worker doesn't run.", file=file)
            if self.had_worker and code_scan.WORKER_FUNCTIONS.search(text):
                self.find("background", SHIM, "Some functions that only service workers have are missing in the "
                                              "extension's background.",
                          "clients.matchAll() -> runtime.getContexts(); clients.openWindow() -> tabs.create(); "
                          "registration.showNotification() -> notifications.create()", file)
        for name, file in used:
            # What exists only for the other manifest version is missing in Chrome, too.
            if exists_in_gecko(name, self.version) or not exists_in_gecko(name, 5 - self.version):
                self.judge_use(name, file)

    def scripts_of_worker(self, worker):
        """The scripts of a page that does the work of a service worker, in the right order.

        Pages have no importScripts(). The files that the worker loads with it are put in front of it
        instead, and a small script supplies an importScripts() that accepts what is already loaded.
        """
        scripts, visited, open_files = [], {worker}, [(worker, self.imports(worker, worker))]
        while open_files:
            file, imports = open_files[-1]
            target = next(imports, None)
            if target is None:
                scripts.append(file)  # Everything that it loads is in front of it.
                open_files.pop()
            elif target not in visited:
                visited.add(target)
                open_files.append((target, self.imports(target, worker)))
        if len(scripts) == 1:
            return scripts
        self.find("importScripts", CAVEAT, "The scripts that the extension's background loads run before it instead of "
                                           "in between.", file=worker)
        shim = f"{BRIDGE_FOLDER}/import-scripts.js"
        self.added_files[shim] = IMPORT_SCRIPTS_SHIM.format(
            worker=json.dumps("/" + worker), files=json.dumps(["/" + file for file in scripts[:-1]])).encode()
        return [shim, *scripts]

    def imports(self, file, worker):
        """The files that `file` loads with importScripts()."""
        for name in code_scan.imported_names(self.text(file)):
            # Names are relative to the worker, not to the file that contains the call.
            url = urllib.parse.urlsplit(urllib.parse.urljoin(f"https://crx/{urllib.parse.quote(worker)}", name or ""))
            target = urllib.parse.unquote(url.path).lstrip("/")
            if name and url.netloc == "crx" and target in self.files:
                yield target
            else:
                self.find("importScripts", NONE, "The extension's background loads more scripts while it runs, which "
                                                 "fails.", file=file)


IMPORT_SCRIPTS_SHIM = """\
// Added by the CRX bridge. The extension's service worker runs as a page here, and pages have no
// importScripts(). These files are already loaded, before the worker itself.
{{
  const loaded = new Set({files});
  globalThis.importScripts = (...names) => {{
    for (const name of names) {{
      const {{pathname}} = new URL(name, location.origin + {worker});
      if (!loaded.has(decodeURIComponent(pathname))) {{
        throw new Error(`importScripts: ${{name}} was not known when this extension was converted`);
      }}
    }}
  }};
}}
"""


def entry_name(name):
    """The name under which a permission or API is reported: "debugger.attach" and "debugger.detach" are one."""
    parts = name.split(".")
    for size in range(len(parts), 0, -1):
        parent = ".".join(parts[:size])
        if parent in KNOWN:
            return parent
    return name


# --- Package -----------------------------------------------------------------------------------


def write_xpi(archive, conversion, path):
    """Pack the converted extension. The same input gives the same file. An existing file isn't replaced."""
    added = {"manifest.json": json.dumps(conversion.manifest, indent=2).encode(), **conversion.added_files}
    # _metadata is Chrome's own list of file hashes. META-INF would hold a Firefox signature, which
    # can't be valid for a converted extension.
    skipped = re.compile(rf"(?ai)(_metadata|META-INF|{BRIDGE_FOLDER})/|manifest\.json$")
    try:
        file = open(path, "xb")
    except FileExistsError:
        raise CrxError(f"{path} exists already.") from None
    try:
        with file, zipfile.ZipFile(file, "w") as xpi:
            for name in [*added, *sorted(name for name in archive if not skipped.match(name))]:
                entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 3
                entry.external_attr = 0o644 << 16
                with xpi.open(entry, "w") as target:
                    if name in added:
                        target.write(added[name])
                    else:
                        archive.copy(name, target)
    except BaseException:
        os.unlink(path)  # Don't leave half a file behind.
        raise
