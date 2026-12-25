#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Write gecko_api.json: the extension APIs, permissions and manifest keys of one Firefox version.

    python3 update_gecko_api.py <firefox-source-dir>

The names come from the schemas that Firefox itself uses to build its extension APIs and to check
manifests. Run this again when Brizo moves to another Firefox version.
"""
import json
import pathlib
import re
import sys

SCHEMAS = ("toolkit/components/extensions/schemas", "browser/components/extensions/schemas")
OUTPUT = pathlib.Path(__file__).resolve().parent / "gecko_api.json"

# Permission groups of the schemas. Privileged ones are for Mozilla's own add-ons only.
INSTALL = ("Permission", "PermissionNoPrompt", "OptionalPermission", "OptionalPermissionNoPrompt")
NO_PROMPT = ("PermissionNoPrompt", "OptionalPermissionNoPrompt")
OPTIONAL = ("OptionalPermission", "OptionalPermissionNoPrompt", "OptionalOnlyPermission")

# Permissions and APIs that only Mozilla's own add-ons and tests can use. Gecko refuses every other
# extension that merely asks for "geckoProfiler".
MOZILLA_ONLY = {"geckoProfiler", "trialML", "test", "experiments"}

# Manifest objects whose own keys the converter checks.
NESTED = {"background": "background", "options_ui": "options_ui", "sidebar_action": "sidebar_action",
          "page_action": "page_action", "declarative_net_request": "declarative_net_request",
          "chrome_settings_overrides": "chrome_settings_overrides",
          "chrome_url_overrides": "chrome_url_overrides", "sandbox": "sandbox"}


def strip_comments(text):
    """Firefox's schema files are JSON with // and /* */ comments."""
    return re.sub(r'("(?:[^"\\]|\\.)*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)


def versions(schema):
    return [schema.get("min_manifest_version", 2), schema.get("max_manifest_version", 3)]


def enum_values(schema):
    values = [v if isinstance(v, str) else v["name"] for v in schema.get("enum", [])]
    for choice in schema.get("choices", []):
        values += enum_values(choice)
    return values


def object_keys(schema):
    """Supported keys of a manifest object. Alternatives ("choices") are joined."""
    keys = {name for name, value in schema.get("properties", {}).items()
            if not value.get("unsupported") and not value.get("deprecated")}
    for choice in schema.get("choices", []):
        keys |= object_keys(choice)
    return keys


def collect(schemas):
    apis, groups, types, keys = {}, {}, {}, {}
    for namespace in schemas:
        name = namespace["namespace"]
        if name == "manifest":
            for schema in namespace.get("types", []):
                if "$extend" in schema:
                    groups.setdefault(schema["$extend"], set()).update(enum_values(schema))
                    if schema["$extend"] == "WebExtensionManifest":
                        keys.update(schema.get("properties", {}))
                else:
                    types[schema["id"]] = schema
                    groups.setdefault(schema["id"], set()).update(enum_values(schema))
            continue
        api = apis.setdefault(name, {"manifest": versions(namespace), "import": namespace.get("$import"),
                                     "needs": set(namespace.get("permissions", [])),
                                     "members": {}, "unsupported": set()})
        members = namespace.get("functions", []) + namespace.get("events", [])
        members += [dict(value, name=key) for key, value in namespace.get("properties", {}).items()]
        members += [dict(value, name=value["id"]) for value in namespace.get("types", [])
                    if value.get("id") and enum_values(value)]
        for member in members:
            if member.get("unsupported"):
                api["unsupported"].add(member["name"])
            else:
                api["members"][member["name"]] = versions(member)
    keys.update(types["ManifestBase"]["properties"])
    keys.update(types["WebExtensionManifest"]["properties"])
    return apis, groups, types, keys


def describe(root):
    root = pathlib.Path(root)
    schemas = []
    for folder in SCHEMAS:
        for path in sorted((root / folder).glob("*.json")):
            schemas += json.loads(strip_comments(path.read_text(encoding="utf-8")))
    apis, groups, types, keys = collect(schemas)

    described = {}
    internal = groups["PermissionPrivileged"] | MOZILLA_ONLY
    for name, api in sorted(apis.items()):
        if name in internal or api["needs"] & internal:
            continue
        source = apis.get(api["import"], {"members": {}, "unsupported": set()})
        members = {**source["members"], **api["members"]}
        if not members and not api["unsupported"]:
            continue
        described[name] = {
            "manifest": api["manifest"],
            "members": sorted(m for m, v in members.items() if v == [2, 3]),
            "mv2_only": sorted(m for m, v in members.items() if v == [2, 2]),
            "mv3_only": sorted(m for m, v in members.items() if v == [3, 3]),
            "unsupported": sorted((api["unsupported"] | source["unsupported"]) - set(members)),
        }

    def permissions(names):
        return sorted(set().union(*(groups.get(name, set()) for name in names)) - MOZILLA_ONLY)

    nested = {name: sorted(object_keys(keys[key])) for name, key in NESTED.items()}
    nested["action"] = sorted(object_keys(types["ActionManifest"]))
    nested["content_scripts"] = sorted(object_keys(types["ContentScript"]))
    nested["search_provider"] = sorted(object_keys(
        keys["chrome_settings_overrides"]["properties"]["search_provider"]))
    return {
        "firefox": (root / "browser/config/version.txt").read_text().strip(),
        "apis": described,
        "permissions": permissions(INSTALL),
        "permissions_without_prompt": permissions(NO_PROMPT),
        "optional_permissions": permissions(OPTIONAL),
        "optional_only_permissions": permissions(["OptionalOnlyPermission"]),
        "manifest_keys": {name: versions(value) for name, value in sorted(keys.items())},
        "manifest_objects": dict(sorted(nested.items())),
    }


def main(arguments):
    if len(arguments) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    data = describe(arguments[0])
    text = json.dumps(data, indent=1, sort_keys=False)
    # One line per list keeps the file short and its differences readable.
    text = re.sub(r"\[\s+([^\[\]]*?)\s+\]", lambda m: "[" + re.sub(r"\s*\n\s*", " ", m.group(1)) + "]", text)
    OUTPUT.write_text(text + "\n", encoding="utf-8")
    print(f"{OUTPUT.name}: Firefox {data['firefox']}, {len(data['apis'])} APIs, "
          f"{len(data['permissions'])} permissions, {len(data['manifest_keys'])} manifest keys")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
