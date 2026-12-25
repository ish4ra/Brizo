# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Find browser functions in an extension's scripts.

This is a text search, not an analysis of the program. It can't see names that are put together at
run time or calls through another name for `chrome`, and it doesn't know which code really runs.
"""
import re

from compatibility import GECKO, KNOWN, namespace_of


def javascript(pattern, flags=0):
    r"""A regular expression with the meaning that it has in JavaScript. There, \s is another set of characters."""
    space = r"[\t-\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"
    return re.compile(pattern.replace(r"\s", space), re.A | flags)


SPACE = javascript(r"\s")
CHAIN = javascript(r"(?<![\w$-])(?:chrome|browser)((?:\s*\??\.\s*[A-Za-z_$][\w$]*){1,4})(\s*(?:\?\.)?\()?")

# Functions that are known to be missing in Gecko are also found behind another name for `chrome`.
MISSING = javascript(r"\.\s*(%s)\b" % "|".join(sorted(
    f"{re.escape(api)}\\s*\\.\\s*{member}" for api, entry in GECKO["apis"].items() for member in entry["unsupported"])))


def api_calls(text):
    """The browser functions that a script mentions, sorted: ["devtools.panels.create", "tabs.query"]."""
    names = {SPACE.sub("", match[1]) for match in MISSING.finditer(text)}
    for match in CHAIN.finditer(text):
        chain = SPACE.sub("", match[1]).replace("?", "")[1:]
        namespace, member = namespace_of(chain)
        if namespace is None:
            # "chrome.google.com" in an address isn't an API, but "chrome.brandNew.call()" is. Other
            # programs use the name "browser" for all kinds of things.
            parts = chain.split(".")
            if match[0].startswith("chrome") and match[2] and len(parts) >= 2:
                names.add(".".join(parts[:2]))
        elif f"{namespace}.{member}" in KNOWN:
            names.add(f"{namespace}.{member}")
        elif member:
            names.add(f"{namespace}.{member.split('.')[0]}")
    return sorted(names)


IMPORT_SCRIPTS = javascript(r"\bimportScripts\s*\(")
ARGUMENT = javascript(r"""\s*(?:"([^"\\\n]*)"|'([^'\\\n]*)'|`([^`\\$]*)`)\s*(?:,|(?=\)))""")
END = javascript(r"\s*\)")
COMMENT = javascript(r"\s*(?://|\*)")


def imported_names(text):
    """The files in a script's importScripts() calls. None stands for files that are only known at run time."""
    text = "\n" + text
    for call in IMPORT_SCRIPTS.finditer(text):
        _, line_start, line = text[max(0, call.start() - 200):call.start()].rpartition("\n")
        if line_start and COMMENT.match(line):
            continue  # The line is a comment.
        position = call.end()
        while argument := ARGUMENT.match(text, position):
            yield argument[1] or argument[2] or argument[3] or ""
            position = argument.end()
        if not END.match(text, position):
            yield None


WORKER_EVENTS = javascript(r"""(?<![\w$.])(?:(?:self|globalThis)\s*\.\s*)?(?:
    addEventListener\s*\(\s*["'](?:install|activate|fetch|push|sync|notificationclick)["'] |
    on(?:install|activate|fetch|push)\s*= | skipWaiting\s*\( | clients\s*\.\s*claim\s*\()""", re.X)
WORKER_FUNCTIONS = javascript(r"""(?<![\w$.])(?:(?:self|globalThis)\s*\.\s*)?(?:
    clients\s*\.\s*(?:matchAll|openWindow) | registration\s*\.\s*(?:showNotification|pushManager))\b""", re.X)
