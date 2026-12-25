#!/usr/bin/env python3
"""Brizo's identity: reads brand.json and VERSION, and derives every other name from them.

    brand.py show          every value, as JSON
    brand.py get <KEY>     one value, for example: brand.py get WINDOWS_EXE
    brand.py env           KEY=value lines for $GITHUB_ENV, as BRIZO_<KEY> (FIREFOX_* stay as they are)

No other script or workflow may spell out the app, binary, bundle, profile or package name.
Python standard library only.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BRAND_FILE = os.path.join(HERE, "brand.json")
VERSION_FILE = os.path.join(HERE, "VERSION")

_NAME = r"[A-Za-z][A-Za-z0-9]*(?: [A-Za-z0-9]+)*"
_WORD = r"[A-Za-z][A-Za-z0-9]*"
_LOWER = r"[a-z][a-z0-9-]*"
_URL = r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~/-]*)?"
FIELDS = {
    "app_name": _NAME,
    "short_name": _NAME,
    "vendor": _WORD,
    "binary_name": _LOWER,
    "remoting_name": _LOWER,
    "profile_name": _WORD,
    "macos_bundle_id": r"[a-z0-9-]+(?:\.[a-z0-9-]+){2,}",
    # Sites and add-ons look for the "Firefox/<version>" token. Without it the user agent would
    # say "Brizo/<version>", which breaks sites and makes every Brizo user easy to single out.
    "user_agent_name": "Firefox",
    "branding_dir": r"browser/branding/[a-z0-9-]+",
    "version": r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?",
    "homepage_url": _URL,
    "support_url": _URL,
    # Where updates and releases are published. The address is built into every browser that updates
    # itself, so it has to keep working for as long as anybody uses such a browser.
    "repository_url": r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+",
    # Where people can support the project with money. Settings, README.md and .github/FUNDING.yml have
    # to agree with these three.
    "patreon_url": r"https://www\.patreon\.com/[A-Za-z0-9/_-]+",
    "kofi_url": r"https://ko-fi\.com/[A-Za-z0-9_-]+",
    "github_sponsors_url": r"https://github\.com/sponsors/[A-Za-z0-9-]+",
}
# Fields that decide what the app is called and where it stores data. Using one of Mozilla's
# names here would breach its trademarks, and could mix Brizo's data with Firefox's.
OWN_NAME_FIELDS = ("app_name", "short_name", "vendor", "binary_name", "remoting_name",
                   "profile_name", "macos_bundle_id", "branding_dir")
RESERVED = re.compile(r"mozilla|firefox|nightly|thunderbird|unofficial|official|aurora", re.I)
MAX_LENGTH = 30


class BrandError(Exception):
    pass


def load_brand(path=BRAND_FILE):
    with open(path, encoding="utf-8") as f:
        brand = json.load(f)
    if not isinstance(brand, dict):
        raise BrandError("brand.json must hold one JSON object")
    if missing := sorted(set(FIELDS) - set(brand)):
        raise BrandError(f"brand.json: missing {', '.join(missing)}")
    if unknown := sorted(set(brand) - set(FIELDS)):
        raise BrandError(f"brand.json: unknown field {', '.join(unknown)}")
    for key, pattern in FIELDS.items():
        value = brand[key]
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise BrandError(f"brand.json: {key} has an unusable value: {value!r}")
        if key in OWN_NAME_FIELDS:
            if RESERVED.search(value):
                raise BrandError(f"brand.json: {key} must not use a Mozilla name: {value!r}")
            if len(value.rsplit("/", 1)[-1]) > MAX_LENGTH:
                raise BrandError(f"brand.json: {key} is longer than {MAX_LENGTH} characters")
    return brand


def load_upstream(path=VERSION_FILE):
    values = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    version, digest = values.get("FIREFOX_VERSION", ""), values.get("FIREFOX_SOURCE_SHA256", "")
    if not re.fullmatch(r"\d+(?:\.\d+){1,3}", version):
        raise BrandError(f"VERSION: FIREFOX_VERSION is not a Firefox Release version: {version!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise BrandError("VERSION: FIREFOX_SOURCE_SHA256 must be 64 lower-case hex digits")
    return {"FIREFOX_VERSION": version, "FIREFOX_SOURCE_SHA256": digest}


def derive(brand, upstream):
    """Every name that the pipeline needs, from the two config files."""
    app, binary, fx = brand["app_name"], brand["binary_name"], upstream["FIREFOX_VERSION"]
    vendor, base = brand["vendor"], brand["profile_name"]
    distribution_id, bundle_leaf = brand["macos_bundle_id"].rsplit(".", 1)
    return {
        **upstream,
        "APP_NAME": app,
        "SHORT_NAME": brand["short_name"],
        "VENDOR": vendor,
        "BINARY_NAME": binary,
        "REMOTING_NAME": brand["remoting_name"],
        "PROFILE_NAME": base,
        "USER_AGENT_NAME": brand["user_agent_name"],
        "MACOS_BUNDLE_ID": brand["macos_bundle_id"],
        "DISTRIBUTION_ID": distribution_id,
        "MACOS_BUNDLE_LEAF": bundle_leaf,
        "BRANDING_DIR": brand["branding_dir"],
        "BRAND_VERSION": brand["version"],
        "HOMEPAGE_URL": brand["homepage_url"],
        "SUPPORT_URL": brand["support_url"],
        "REPOSITORY_URL": brand["repository_url"],
        "PATREON_URL": brand["patreon_url"],
        "KOFI_URL": brand["kofi_url"],
        "GITHUB_SPONSORS_URL": brand["github_sponsors_url"],
        "WINDOWS_EXE": f"{binary}.exe",
        "MACOS_APP": f"{app}.app",
        # Folder at the top of the Windows zip and the Linux tarball (MOZ_PKG_DIR upstream).
        "PACKAGE_DIR": binary,
        # What `mach package` writes to <objdir>/dist (toolkit/mozapps/installer/package-name.mk).
        "MACH_PACKAGE_WINDOWS": f"{binary}-{fx}.en-US.win64.zip",
        "MACH_PACKAGE_MACOS": f"{binary}-{fx}.en-US.mac.dmg",
        "MACH_PACKAGE_LINUX": f"{binary}-{fx}.en-US.linux-x86_64.tar.xz",
        # What Brizo's workflows publish, without the platform and the extension.
        "ARTIFACT_NAME": f"{binary}-{brand['version']}-gecko{fx}",
        # Where the running browser must keep its profiles (toolkit/xre/nsXREDirProvider.cpp).
        "PROFILE_ROOT_MACOS": f"Library/Application Support/{base}",
        "PROFILE_ROOT_WINDOWS": f"{vendor}\\{base}",
        "PROFILE_ROOT_LINUX": f"{vendor}/{base}".lower(),
    }


def load(brand_path=BRAND_FILE, version_path=VERSION_FILE):
    return derive(load_brand(brand_path), load_upstream(version_path))


def main(argv):
    try:
        values = load()
    except (BrandError, OSError, ValueError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    if argv == ["show"]:
        print(json.dumps(values, indent=2))
    elif argv == ["env"]:
        # LF only: Git Bash on Windows appends this to $GITHUB_ENV. The prefix keeps general names
        # like VENDOR away from Firefox's makefiles, which read the environment too.
        sys.stdout.reconfigure(newline="\n")
        for key, value in values.items():
            print(f"{key if key.startswith('FIREFOX_') else 'BRIZO_' + key}={value}")
    elif len(argv) == 2 and argv[0] == "get" and argv[1] in values:
        sys.stdout.reconfigure(newline="\n")
        print(values[argv[1]])
    else:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
