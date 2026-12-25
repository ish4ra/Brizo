#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check, convert or unpack a Chrome extension package (.crx) for Brizo.

Exit code: 0 done, 1 the package can't be used, 2 wrong arguments, 3 not converted because the
extension has a Firefox edition.
"""
import argparse
import dataclasses
import json
import pathlib
import sys
import urllib.request

import crx3
from amo_lookup import BrowserMappings, LookupFailed
from compatibility import GECKO, Support
from manifest_converter import FirefoxEditionExists, convert_package, write_xpi

HEADINGS = {
    Support.UNSUPPORTED: "Won't work",
    Support.SHIMMABLE: "Won't work yet (Brizo could add it)",
    Support.CAVEAT: "Works differently",
}


def download(url):
    with urllib.request.urlopen(url, timeout=30) as answer:
        return answer.read()


def as_json(conversion):
    return {
        "extension_id": conversion.extension_id,
        "addon_id": conversion.addon_id,
        "name": conversion.name,
        "version": conversion.manifest.get("version"),
        "manifest_version": conversion.manifest["manifest_version"],
        "firefox_edition": conversion.firefox_edition,
        "gecko": GECKO["firefox"],
        "score": conversion.score,
        "verdict": conversion.verdict,
        "findings": [{**dataclasses.asdict(finding), "support": finding.support.name.lower()}
                     for finding in conversion.findings],
        "native": conversion.native,
    }


def as_text(conversion):
    lines = [f"{conversion.name} {conversion.manifest.get('version')} ({conversion.extension_id})",
             f"This extension {conversion.verdict}. Compatibility: {conversion.score} of 100."]
    for support, heading in HEADINGS.items():
        findings = [finding for finding in conversion.findings if finding.support is support]
        if findings:
            lines += ["", f"{heading}:"]
        for finding in findings:
            lines.append(f"  - {finding.effect} [{finding.name}]")
    if conversion.native:
        lines += ["", f"Works as in Chrome: {', '.join(conversion.native)}"]
    lines += ["", f"This is an estimate from the extension's files, compared with Firefox {GECKO['firefox']}. "
                  "Nobody has tried the extension."]
    if conversion.firefox_edition:
        lines.append(f"Its developer also uses the Firefox ID {conversion.firefox_edition}. "
                     "Look for that edition on addons.mozilla.org first.")
    return "\n".join(lines)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="say how well an extension would work in Brizo")
    convert = commands.add_parser("convert", help="write a converted, unsigned .xpi")
    extract = commands.add_parser("extract", help="unpack the original files into a new folder")
    for command in (inspect, convert, extract):
        command.add_argument("crx", type=pathlib.Path)
    convert.add_argument("xpi", type=pathlib.Path)
    extract.add_argument("folder", type=pathlib.Path)
    for command in (inspect, convert):
        command.add_argument("--json", action="store_true", help="print the report as JSON")
        command.add_argument("--check-amo", action="store_true",
                             help="stop if addons.mozilla.org has a Firefox edition. Loads Mozilla's whole list, so "
                                  "Mozilla doesn't learn which extension it is about.")
    options = parser.parse_args(arguments)

    try:
        package = crx3.read(options.crx)
        if options.command == "extract":
            package.archive.extract(options.folder)
            print(f"{len(package.archive)} files of {package.extension_id} are in {options.folder}.")
            return 0
        conversion = convert_package(package, BrowserMappings(download) if options.check_amo else None)
        if options.command == "convert":
            write_xpi(package.archive, conversion, options.xpi)
    except FirefoxEditionExists as edition:
        print(edition)
        return 3
    except (crx3.CrxError, LookupFailed, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(json.dumps(as_json(conversion), indent=2) if options.json else as_text(conversion))
    if options.command == "convert" and not options.json:
        print(f"\nWritten to {options.xpi}. It isn't signed, so Brizo and Firefox refuse to install it.")
    if not options.check_amo:
        print("Not checked: whether addons.mozilla.org has a Firefox edition (--check-amo).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
