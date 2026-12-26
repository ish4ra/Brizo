# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Which of Chrome's extension permissions and APIs work in Gecko.

Two sources: gecko_api.json has every name that Gecko knows, taken from Firefox's own schemas.
rules.json adds what a list of names can't tell: what the user loses, and whether Brizo could
fill the gap later. A name in neither of them is reported as unsupported.

The browser has this logic a second time, in JavaScript, and reads the same two files.
"""
import dataclasses
import enum
import json
import pathlib


def _load(name):
    return json.loads(pathlib.Path(__file__).with_name(name).read_text(encoding="utf-8"))


GECKO, RULES = _load("gecko_api.json"), _load("rules.json")


class Support(enum.Enum):
    """From best to worst."""
    NATIVE = "native"
    CAVEAT = "works differently"
    SHIMMABLE = "needs a shim"
    UNSUPPORTED = "not supported"

    def __lt__(self, other):
        order = list(Support)
        return order.index(self) < order.index(other)


@dataclasses.dataclass(frozen=True)
class Assessment:
    support: Support
    effect: str = ""  # what the user notices
    plan: str = ""  # how a shim could work; no shim exists yet


KNOWN = {name: Assessment(Support[rule["support"].upper()], rule["effect"], rule.get("plan", ""))
         for rule in RULES["apis"] for name in rule["names"]}

# "identity.email" is a part of the API "identity", but "devtools.recorder" is an API of its own.
NAMESPACES = {*GECKO["apis"], *(name for name in KNOWN if name.split(".")[0] not in GECKO["apis"])}


def namespace_of(name):
    """Split "devtools.panels.create" into ("devtools.panels", "create")."""
    parts = name.split(".")
    for size in range(min(len(parts), 2), 0, -1):
        namespace = ".".join(parts[:size])
        if namespace in NAMESPACES:
            return namespace, ".".join(parts[size:])
    return None, name


def exists_in_gecko(name, manifest_version):
    """Whether Gecko has this function, event or value. Only its first level is checked: "storage.local", not
    "storage.local.get"."""
    namespace, member = namespace_of(name)
    api = GECKO["apis"].get(namespace)
    if api is None or not api["manifest"][0] <= manifest_version <= api["manifest"][1]:
        return False
    member = member.split(".")[0]
    return not member or member in api["members"] or member in api[f"mv{manifest_version}_only"]


def is_there(name, manifest_version):
    """The same for everything that contains an API as well: "privacy" for "privacy.services"."""
    member = namespace_of(name)[1]
    if name in KNOWN and "." in member:
        return False  # rules.json goes deeper than Firefox's list only to name what is missing.
    return exists_in_gecko(name, manifest_version) or any(api.startswith(f"{name}.") for api in GECKO["apis"])


def finds_out(check, manifest_version):
    """Whether a script that looks for this function finds out that Gecko doesn't have it. Without the object around it,
    the look itself fails."""
    parent = check.rpartition(".")[0]
    return not is_there(check, manifest_version) and (not parent or is_there(parent, manifest_version))


def assess(name, manifest_version=3):
    """Assess a permission or an API: "tabs", "sidePanel", "identity.getAuthToken", "enterprise.deviceAttributes"."""
    if name in KNOWN:
        return KNOWN[name]
    if name in GECKO["permissions"] or name in GECKO["optional_permissions"] or exists_in_gecko(name, manifest_version):
        return Assessment(Support.NATIVE)
    parts = name.split(".")
    for size in range(len(parts) - 1, 0, -1):
        parent = ".".join(parts[:size])
        if parent in KNOWN:
            return KNOWN[parent]
    return Assessment(Support.UNSUPPORTED, f"This browser has no {name}. The parts of the extension that need it fail.")
