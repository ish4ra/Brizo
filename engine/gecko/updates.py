#!/usr/bin/env python3
"""Brizo's own updates: pack an app into an update file, sign it, and describe it for the browser.

    updates.py ready <channel>                                      may this commit become a release?
    updates.py key <channel>                                        does the signing key fit?
    updates.py pack <app folder> <platform> <channel> <new.mar>     not signed yet
    updates.py sign <platform> <channel> <file.mar> <signed.mar>
    updates.py manifest <platform> <channel> <signed.mar> <new.xml>
    updates.py newer <channel> <new.xml> <published.xml>            is the new one really newer?
    updates.py throwaway <channel> <new key file>                   only for a rehearsal on GitHub

How an update reaches an installed browser:
  1. It reads one small file, <repository>/raw/updates/<channel>/<platform>.xml. The address is the
     same for everybody and says nothing about the user or the computer.
  2. That file names the newest version and its update file (MAR, see mar.py) on the release page.
  3. The updater program inside the browser applies the update file only if it is signed with the
     key of its own channel, made for its own channel, and not older than itself.

The two channels never mix: `beta` and `stable` each have their own key, their own channel name
inside the signed file, and their own address. All other builds are test builds without an updater.

`sign` and `key` read the private key from $BRIZO_MAR_SIGNING_KEY. `sign` also writes the files
must-be-refused-*.mar next to the signed one, for prove_update.py. `throwaway` makes a key that is
gone after the rehearsal, and puts its certificate in the place of the channel's real one.
Python standard library only.
"""
import concurrent.futures
import json
import lzma
import os
import re
import sys
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402
import mar  # noqa: E402

# Which versions belong to a channel. No version fits both.
CHANNELS = {"beta": r"\d+\.\d+\.\d+-beta\.\d+", "stable": r"\d+\.\d+\.\d+"}
PLATFORMS = ("macos-arm64", "windows-x64")
BRANCH = "updates"      # holds nothing but the manifests, so publishing one never touches the code
CERTIFICATES = os.path.join(HERE, "update")
KEY_VARIABLE = "BRIZO_MAR_SIGNING_KEY"
INSTRUCTIONS = "updatev3.manifest"
# Windows cannot delete a program while it runs. So the old updater is still there after an update: it moves
# itself into this folder (toolkit/mozapps/update/common/updatedefines.h).
LEFTOVERS = "tobedeleted/"
# The updater removes what the installed version lists in its file `precomplete`. Firefox leaves everything in
# distribution/ out of that list (config/createprecomplete.py), so files that Brizo no longer has there need a
# line of their own. If they stayed, the result would not be the new version: 0.1.0-beta.1 had the file below,
# and with it Settings says that an organization manages the browser.
GONE = ("distribution/policies.json",)
# Where a browser keeps the files that decide about its updates.
_MAC_UPDATER = "Contents/MacOS/updater.app/Contents/"
INSIDE = {
    "macos-arm64": {"application": "Contents/Resources/application.ini",
                    "updater": _MAC_UPDATER + "MacOS/org.mozilla.updater",
                    "channels": _MAC_UPDATER + "Frameworks/UpdateSettings.framework/UpdateSettings",
                    "program": "Contents/MacOS/{BINARY_NAME}", "library": "Contents/MacOS/XUL"},
    "windows-x64": {"application": "application.ini", "updater": "updater.exe",
                    "channels": "update-settings.ini",
                    "program": "{WINDOWS_EXE}", "library": "xul.dll"},
}


class UpdateError(Exception):
    pass


# ------------------------------------------------------------------------- channels

def update_version(firefox, version):
    """One number that only ever grows: Firefox's version in three parts, then Brizo's. The updater
    refuses a file with a smaller number than its own, however well it is signed."""
    parts = firefox.split(".")
    if len(parts) > 3:
        raise UpdateError(f"Firefox version {firefox} has more than three parts")
    own = re.fullmatch(r"(\d+\.\d+\.\d+)(?:-beta\.(\d+))?", version)
    if not own:
        raise UpdateError(f"version {version} is not made for a channel")
    return ".".join([*parts, *["0"] * (3 - len(parts)), own.group(1), own.group(2) or "0"])


def settings(values, channel, platform=None):
    """Everything that belongs to one channel. All names come from brand.json."""
    if channel not in CHANNELS:
        raise UpdateError(f"unknown channel {channel!r}; there are only {' and '.join(CHANNELS)}")
    if platform is not None and platform not in PLATFORMS:
        raise UpdateError(f"no updates for {platform!r}; only for {' and '.join(PLATFORMS)}")
    version = values["BRAND_VERSION"]
    if not re.fullmatch(CHANNELS[channel], version):
        raise UpdateError(f"brand.json: version {version} does not belong to the channel {channel}")
    repository, tag = values["REPOSITORY_URL"], "v" + version
    name = values["BINARY_NAME"]
    found = {
        "CHANNEL": channel,
        "MAR_CHANNEL_ID": f"{name}-{channel}",
        "OTHER_CHANNEL_IDS": [f"{name}-{other}" for other in CHANNELS if other != channel],
        "UPDATE_VERSION": update_version(values["FIREFOX_VERSION"], version),
        "PROGRAM": values["PROFILE_NAME"],
        "RELEASE_TAG": tag,
        "RELEASE_URL": f"{repository}/releases/tag/{tag}",
    }
    if platform:
        file = f"{values['ARTIFACT_NAME']}-{platform}.mar"
        found |= {
            "UPDATE_URL": f"{repository}/raw/{BRANCH}/{channel}/{platform}.xml",
            "UPDATE_FILE": file,
            "UPDATE_FILE_URL": f"{repository}/releases/download/{tag}/{file}",
        }
    return found


def certificates(channel, folder=None):
    """The two certificates that the updater of this channel accepts. There are two places so that
    a key can be replaced: publish an update that also knows the next key, then change over."""
    folder = folder or CERTIFICATES
    first = os.path.join(folder, f"{channel}.der")
    if not os.path.isfile(first):
        raise UpdateError(f"the channel {channel} has no key yet: engine/gecko/update/{channel}.der is missing. "
                          "engine/gecko/update/README.md says how the project owner makes it")
    following = os.path.join(folder, f"{channel}-next.der")
    pair = (first, following if os.path.isfile(following) else first)
    own = {mar.public_key(path) for path in pair}
    for other in CHANNELS:
        for name in (f"{other}.der", f"{other}-next.der"):
            path = os.path.join(folder, name)
            if other != channel and os.path.isfile(path) and mar.public_key(path) in own:
                raise UpdateError(f"{channel} and {other} must not share a key")
    return pair


# ----------------------------------------------------------------------------- pack

def pack_bytes(content, x86):
    # The same settings as Mozilla's packaging scripts. The updater unpacks nothing else.
    filters = [{"id": lzma.FILTER_X86}] if x86 else []
    filters.append({"id": lzma.FILTER_LZMA2, "preset": 7 | lzma.PRESET_EXTREME})
    return lzma.compress(content, lzma.FORMAT_XZ, lzma.CHECK_CRC64, filters=filters)


def files_of(folder):
    """{name: Unix mode} of every file. An update file cannot hold links, so a link is an error."""
    found = {}
    for base, folders, names in os.walk(folder):
        for name in folders + names:
            path = os.path.join(base, name)
            relative = os.path.relpath(path, folder).replace(os.sep, "/")
            if os.path.islink(path):
                raise UpdateError(f"{relative} is a link; an update file cannot hold links")
            if name in names:
                if not re.fullmatch(r"[\x20-\x7e]+", relative) or '"' in relative:
                    raise UpdateError(f"unusable file name in the app: {relative!r}")
                found[relative] = 0o755 if os.stat(path).st_mode & 0o111 else 0o644
    return found


def instructions(names, removed, program):
    """What the updater does, in the order that is safest if the computer stops in the middle: the
    order of Mozilla's packaging script. Every file is replaced, also the few that Mozilla leaves
    alone, because on macOS an old one would break the seal of the app's signature."""
    adds = sorted(names, reverse=True)
    late = ["xul.dll", "browser/omni.ja", "omni.ja", "mozglue.dll", program]
    first = [name for name in adds if name == "dependentlibs.list"]
    middle = [name for name in adds if name not in ("dependentlibs.list", *late)]
    lines = ['type "complete"', *(f'add "{name}"' for name in first + middle)]
    for line in sorted(removed, reverse=True):
        if line and not line.startswith("#"):
            word, name = (("rmrfdir", line[:-1]) if line.endswith("/*") else
                          ("rmdir", line) if line.endswith("/") else ("remove", line))
            lines.append(f'{word} "{name}"')
    lines += [f'add "{name}"' for name in late if name in names]
    return "\n".join(lines) + "\n"


def pack(folder, channel_id, version, program="", x86=True):
    """The whole app as an update file. The updater removes the old version's files by itself: the
    installed version lists them in its file `precomplete`. GONE has the few that it doesn't list."""
    found = files_of(folder)
    resources = "Contents/Resources/" if "Contents/Info.plist" in found else ""
    if resources + "precomplete" not in found:
        raise UpdateError(f"{folder} is not a packaged browser: it has no {resources}precomplete")

    def path(name):
        return os.path.join(folder, *name.split("/"))

    def content(name):
        with open(path(name), "rb") as f:
            return f.read()
    removed = [resources + name for name in GONE if resources + name not in found]
    if resources + "removed-files" in found:
        removed += [line.strip() for line in content(resources + "removed-files").decode().splitlines()]
    if not resources:  # Windows would empty it at a restart, but only for administrators
        removed.append(LEFTOVERS + "*")
    biggest_first = sorted(found, key=lambda name: os.path.getsize(path(name)), reverse=True)
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        packed = dict(zip(biggest_first, pool.map(lambda name: pack_bytes(content(name), x86), biggest_first)))
    text = instructions(found, removed, program).encode()
    entries = [(INSTRUCTIONS, 0o644, pack_bytes(text, x86))]
    entries += [(name, found[name], packed[name]) for name in sorted(found)]
    return mar.Mar(channel_id, version, entries)


def never_acceptable(file, key, certificate):
    """Two tiny files that carry the right signature and must still be refused by every browser of
    this channel: one made for another channel, one older than any browser. prove_update.py shows
    the real updater both. They contain nothing, and nothing would accept them."""
    nothing = [(INSTRUCTIONS, 0o644, pack_bytes(b'type "complete"\n', x86=False))]
    return {"wrong-channel": mar.sign(mar.Mar(file.channel + "-other", file.version, nothing), key, certificate),
            "older": mar.sign(mar.Mar(file.channel, "0.0.1", nothing), key, certificate)}


# -------------------------------------------------------------------------- inspect

def ini(text):
    found, section = {}, ""
    for line in text.splitlines():
        if match := re.fullmatch(r"\[(.+)\]", line.strip()):
            section = match.group(1)
        elif "=" in line and not line.startswith(";"):
            key, value = line.split("=", 1)
            found[f"{section}.{key.strip()}"] = value.strip()
    return found


def build_numbers(program):
    """The build numbers that are compiled into a program. A running browser knows no other: it never reads
    application.ini, whose content became a part of the program when that was compiled."""
    return sorted({number.decode() for number in re.findall(rb"(?<!\d)(20\d{12})\0", program)})


def offered(text, firefox, build):
    """Would a browser with this version of Firefox and this build number take what the manifest describes?
    The same rule as updateIsAtLeastAsOldAs in Firefox's UpdateService.sys.mjs, with Brizo's change to it."""
    def number(version):
        return [int(part) for part in version.split(".")] + [0] * (3 - version.count("."))
    update = read_manifest(text)
    return (number(update["appVersion"]), update["buildID"]) > (number(firefox), build)


def inspect(file, values, wanted, platform, trusted=()):
    """Refuse an update file that belongs to something else, or that would strand its users: the
    browser inside must itself be able to take the next update of the same channel, and must know that
    it is this version. Returns the build number, which comes from the browser inside and from nowhere else."""
    problems = []

    def expect(what, found, right):
        if found != right:
            problems.append(f"{what} is {found!r}, not {right!r}")
    application, updater, channels = (lzma.decompress(file.content(INSIDE[platform][name]))
                                      for name in ("application", "updater", "channels"))
    app = ini(application.decode())
    expect("the channel", file.channel, wanted["MAR_CHANNEL_ID"])
    expect("the version", file.version, wanted["UPDATE_VERSION"])
    expect("the program", app.get("App.Name"), wanted["PROGRAM"])
    expect("the Firefox version", app.get("App.Version"), values["FIREFOX_VERSION"])
    expect("the update address", app.get("AppUpdate.URL"), wanted["UPDATE_URL"])
    build = app.get("App.BuildID", "")
    if not re.fullmatch(r"\d{14}", build):
        problems.append(f"{build!r} is not a build number")
    for name in ("program", "library"):
        name = INSIDE[platform][name].format(**values)
        if build not in (numbers := build_numbers(lzma.decompress(file.content(name)))):
            problems.append(f"{name} is build {' or '.join(numbers) or 'unknown'}, but application.ini says {build}: "
                            "after the update, the browser would find the same update again and again")
    for path in dict.fromkeys(trusted):
        with open(path, "rb") as f:
            if f.read() not in updater:
                problems.append(f"its updater does not know the key {os.path.basename(path)}")
    if wanted["UPDATE_VERSION"].encode() + b"\0" not in updater:
        problems.append("its updater does not know its own version, so it would accept older updates")
    if wanted["MAR_CHANNEL_ID"].encode() not in channels:
        problems.append(f"its updater does not accept {wanted['MAR_CHANNEL_ID']}")
    problems += [f"its updater accepts {name}" for name in wanted["OTHER_CHANNEL_IDS"] if name.encode() in channels]
    if problems:
        raise UpdateError("this update file must not be published:\n  " + "\n  ".join(problems))
    return build


# ------------------------------------------------------------------------- manifest

def manifest(file, size, values, wanted, build):
    """The small file that installed browsers read. It is not signed and does not have to be: it can
    only point to an update file, and the updater accepts nothing without the right signature."""
    update = {
        "type": "minor", "displayVersion": values["BRAND_VERSION"], "appVersion": values["FIREFOX_VERSION"],
        "platformVersion": values["FIREFOX_VERSION"], "buildID": build, "detailsURL": wanted["RELEASE_URL"],
    }
    patch = {"type": "complete", "URL": wanted["UPDATE_FILE_URL"], "size": str(size)}

    def attributes(items):
        return " ".join(f"{key}={quoteattr(value)}" for key, value in items.items())
    if not file.signature:
        raise UpdateError("the update file is not signed")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<updates>\n'
            f"  <update {attributes(update)}>\n    <patch {attributes(patch)}/>\n  </update>\n</updates>\n")


def read_manifest(text):
    updates = ElementTree.fromstring(text)
    if updates.tag != "updates" or len(updates) != 1 or len(updates[0]) != 1:
        raise UpdateError("this is not one of our manifests")
    return {**updates[0].attrib, "size": updates[0][0].get("size"), "URL": updates[0][0].get("URL")}


def check_newer_version(firefox, version, published):
    """The question that can be answered before there is a build. `published` is read_manifest()."""
    def number(*versions):
        return [int(part) for part in update_version(*versions).split(".")]
    if number(firefox, version) <= number(published["appVersion"], published["displayVersion"]):
        raise UpdateError(f"{version} with Firefox {firefox} is not newer than the published "
                          f"{published['displayVersion']} with Firefox {published['appVersion']}")


def check_newer(channel, new, published):
    """Installed browsers skip a manifest that is not newer, so publishing one would be a mistake."""
    new, published = read_manifest(new), read_manifest(published)
    for entry in (new, published):
        if not re.fullmatch(CHANNELS[channel], entry["displayVersion"]):
            raise UpdateError(f"version {entry['displayVersion']} does not belong to the channel {channel}")
    check_newer_version(new["appVersion"], new["displayVersion"], published)
    if int(new["buildID"]) <= int(published["buildID"]):
        raise UpdateError(f"build {new['buildID']} is not newer than the published build {published['buildID']}")


# ----------------------------------------------------------------------------- main

def signing_key():
    """The private key from the environment. Taken out of it at once, so that no program that this
    script starts finds it there."""
    key = os.environ.pop(KEY_VARIABLE, "").strip()
    if not re.fullmatch(r"-----BEGIN (RSA )?PRIVATE KEY-----\s.+\s-----END (RSA )?PRIVATE KEY-----", key, re.S):
        raise UpdateError(f"{KEY_VARIABLE} is empty or not a PEM key. It must hold the whole key file, from the "
                          "line BEGIN PRIVATE KEY to the line END PRIVATE KEY")
    return (key + "\n").encode()


def command(argv):
    values = brand.load()
    word, args = argv[0] if argv else "", argv[1:]
    if (word, len(args)) == ("ready", 1):
        found = settings(values, args[0])
        certificates(args[0])
        print(json.dumps(found, indent=2))
    elif (word, len(args)) == ("key", 1):
        mar.check_key(signing_key(), certificates(args[0])[0])
        print(f"the signing key and update/{args[0]}.der belong together")
    elif (word, len(args)) == ("pack", 4):
        folder, platform, channel, out = args
        wanted = settings(values, channel, platform)
        file = pack(folder, wanted["MAR_CHANNEL_ID"], wanted["UPDATE_VERSION"], values["WINDOWS_EXE"],
                    x86=platform.endswith("-x64"))
        inspect(file, values, wanted, platform, certificates(channel))
        mar.write(out, file)
        print(f"{out}: {len(file.entries) - 1} files, {os.path.getsize(out)} bytes, not signed yet")
    elif (word, len(args)) == ("sign", 4):
        platform, channel, source, out = args
        file, key, trusted = mar.read(source), signing_key(), certificates(channel)
        inspect(file, values, settings(values, channel, platform), platform, trusted)
        signed = mar.sign(file, key, trusted[0])
        mar.write(out, signed)
        for name, wrong in never_acceptable(file, key, trusted[0]).items():
            mar.write(os.path.join(os.path.dirname(os.path.abspath(out)), f"must-be-refused-{name}.mar"), wrong)
        print(f"{out}: signed for {signed.channel}, version {signed.version}")
    elif (word, len(args)) == ("manifest", 4):
        platform, channel, source, out = args
        file, wanted, trusted = mar.read(source), settings(values, channel, platform), certificates(channel)
        mar.verify(file, trusted[0])
        build = inspect(file, values, wanted, platform, trusted)
        text = manifest(file, os.path.getsize(source), values, wanted, build)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(text, end="")
    elif (word, len(args)) == ("newer", 3):
        with open(args[1], encoding="utf-8") as new, open(args[2], encoding="utf-8") as published:
            check_newer(args[0], new.read(), published.read())
        print("newer than the published update")
    elif (word, len(args)) == ("throwaway", 2):
        settings(values, args[0])
        if os.environ.get("GITHUB_ACTIONS") != "true":
            raise UpdateError("this replaces the certificate of a channel. It is for a rehearsal on GitHub only")
        path = os.path.join(CERTIFICATES, f"{args[0]}.der")
        with open(args[1], "xb") as f:
            f.write(mar.throwaway_key(path))
        print(f"{path} now belongs to a throwaway key. Certificate format {mar.certificate_format(path)}")
    else:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    return 0


def main(argv):
    try:
        return command(argv)
    except (UpdateError, mar.MarError, brand.BrandError, lzma.LZMAError, OSError, ValueError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
