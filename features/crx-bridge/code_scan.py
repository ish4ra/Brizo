# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Find browser functions in an extension's scripts.

This is a text search, not an analysis of the program. It can't see names that are put together at
run time or calls through another name for `chrome`, and it doesn't know which code really runs.
"""
import re

from compatibility import GECKO, KNOWN, exists_in_gecko, namespace_of

# Every object has these.
COMMON = ("constructor", "hasOwnProperty", "isPrototypeOf", "propertyIsEnumerable", "toLocaleString", "toString", "valueOf")


def javascript(pattern, flags=0):
    r"""A regular expression with the meaning that it has in JavaScript. There, \s is another set of characters."""
    space = r"[\t-\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"
    return re.compile(pattern.replace(r"\s", space), re.A | flags)


COMMENT = javascript(r"\s*(?:(//)|/?\*)")


def in_comment(text, position):
    """Whether this place is in a comment that began with the line. `text` has to start with a line break."""
    _, line_start, line = text[max(0, position - 200):position].rpartition("\n")
    comment = line_start and COMMENT.match(line)
    return bool(comment) and (bool(comment[1]) or "*/" not in line)


# There is no white space after a dot: "It needs chrome.storage. The rest ..." is a sentence. "chrome.storage.${area}" has
# no name either.
SPACE = javascript(r"\s")
CHAIN = javascript(r"(?<![\w$-])(?:chrome|browser)((?:\s*\??\.(?!\$\{)[A-Za-z_$][\w$]*){1,4})(\s*(?:\?\.)?\()?")

# Functions that are known to be missing in Gecko are also found behind another name for `chrome`.
MISSING = javascript(r"\.(%s)\b" % "|".join(sorted(
    f"{re.escape(api)}\\s*\\??\\.{member}" for api, entry in GECKO["apis"].items() for member in entry["unsupported"])))

# "chrome.tabs.Tab" stands for a type, in a comment. "chrome.runtime.PlatformOs.MAC" is a value.
TYPE = javascript(r"[A-Z]\w*[a-z]\w*\Z")

# How scripts look for a function before they use it
TEST_AFTER = javascript(r"\s*(?:\)\s*)*(?:&&|\|\||\?(?!\.)|[!=]=)")
TEST_BEFORE = javascript(r"(?:!|\btypeof\s+|(?:&&|\|\||\b(?:if|Boolean)\s*\()\s*)[\w$.?]*\Z")
USE_AFTER = javascript(r"\s*(?:\?\.)?[(\[]|\s*\??\.")
TEST_IN = javascript(r"""["']([A-Za-z_$][\w$]*)["']\s+in\s+(?:[\w$]+\.)?(?:chrome|browser)\b((?:\s*\??\.[A-Za-z_$][\w$]*){0,3})""")
TEST_OWN = javascript(r"""\s*\(\s*["']([A-Za-z_$][\w$]*)["']""")


def tests(text, start, end, chain):
    """The names that a script looks for at this place, where it says `chain`."""
    for part in re.finditer(r"\?\.", chain):
        if part.start():
            yield chain[:part.start()]  # "chrome.offscreen?.createDocument()"
    if chain.endswith(".hasOwnProperty") and (own := TEST_OWN.match(text, end)):
        yield f"{chain.removesuffix('.hasOwnProperty')}.{own[1]}"
    elif (text.startswith("?.", end) or TEST_AFTER.match(text, end)
          or TEST_BEFORE.search(text[max(0, start - 40):start]) and not USE_AFTER.match(text, end)):
        yield chain


def scan(text):
    """The browser functions that a script mentions, and those that it looks for before it uses them. Both sorted:
    (["devtools.panels.create", "offscreen.createDocument"], ["offscreen"])."""
    text = "\n" + text
    names, checks = set(), set()
    for match in MISSING.finditer(text):
        if not in_comment(text, match.start()):
            chain = SPACE.sub("", match[1])
            names.add(chain.replace("?", ""))
            checks.update(tests(text, match.start(), match.end(1), chain))
    for match in TEST_IN.finditer(text):
        if not in_comment(text, match.start()):
            checks.add(f"{SPACE.sub('', match[2])}.{match[1]}")
    for match in CHAIN.finditer(text):
        if in_comment(text, match.start()):
            continue
        chain = SPACE.sub("", match[1])
        checks.update(tests(text, match.start(), match.end(1), chain))
        namespace, member = namespace_of(chain.replace("?", "")[1:])
        parts = member.split(".")
        name = f"{namespace}.{parts[0]}"
        # Other programs use the name "browser" for all kinds of things.
        is_chrome = match[0].startswith("chrome")
        if namespace is None:
            # "chrome.google.com" in an address isn't an API, but "chrome.brandNew.call()" is.
            if is_chrome and match[2] and len(parts) >= 2 and parts[1] not in COMMON:
                names.add(".".join(parts[:2]))
        elif f"{namespace}.{member}" in KNOWN:
            names.add(f"{namespace}.{member}")
        elif member and parts[0] not in COMMON and not (len(parts) == 1 and TYPE.match(member)):
            if is_chrome or namespace in KNOWN or exists_in_gecko(name, 2) or exists_in_gecko(name, 3):
                names.add(name)
    return sorted(names), sorted({check.replace("?", "").removeprefix(".") for check in checks})


IMPORT_SCRIPTS = javascript(r"\bimportScripts\s*\(")
ARGUMENT = javascript(r"""\s*(?:"([^"\\\n]*)"|'([^'\\\n]*)'|`([^`\\$]*)`)\s*(?:,|(?=\)))""")
END = javascript(r"\s*\)")


def imported_names(text):
    """The files in a script's importScripts() calls. None stands for files that are only known at run time."""
    text = "\n" + text
    for call in IMPORT_SCRIPTS.finditer(text):
        if in_comment(text, call.start()):
            continue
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
