#!/usr/bin/env python3
"""Select, verify, copy and extract the Windows browser package (Python stdlib only).

    win_package.py collect <dist-dir> <package-log> <firefox-version> <out-dir> <metrics-dir>
    win_package.py extract <package-zip> <dest-dir>

Why Python: Windows #1 picked the wrong zip with `ls dist/firefox-*.zip | head -1` (it took
firefox-<ver>.en-US.win64.xpt_artifacts.zip, 264,367 B), and Windows #3 stopped with
`unzip: command not found` (exit 127) because the windows-2025-vs2026 image 20261207.335.1
has no `unzip` in Git Bash. These steps now depend only on the `python` set up by
actions/setup-python, which every Windows run so far has used successfully.

collect: picks exactly firefox-<ver>.en-US.win64.zip, cross-checks mach's "Created package:"
line, requires > 20 MiB and firefox/firefox.exe inside, records every dist/*.zip, copies the
package to <out-dir>/brizo-gecko-experiment-<ver>-windows-x86_64.zip, writes SHA256SUMS.txt
and appends pkg=<path> to $GITHUB_OUTPUT (if set).
extract: unzips into <dest-dir> and requires firefox/firefox.exe to exist afterwards.
Exit status 1 with a GitHub ::error:: line on any failed check. Output is ASCII only.
"""
import hashlib
import os
import re
import shutil
import sys
import zipfile

MIN_BYTES = 20 * 2**20
EXE = "firefox/firefox.exe"


def fail(msg):
    print(f"::error::{msg}", flush=True)
    sys.exit(1)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect(dist, package_log, version, out, metrics):
    name = f"firefox-{version}.en-US.win64.zip"
    os.makedirs(out, exist_ok=True)
    os.makedirs(metrics, exist_ok=True)

    zips = sorted(n for n in os.listdir(dist) if n.lower().endswith(".zip")) if os.path.isdir(dist) else []
    lines = [f"{os.path.getsize(os.path.join(dist, n)):>12}  {n}" for n in zips]
    with open(os.path.join(metrics, "dist-zips.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("dist/*.zip:\n" + ("\n".join(lines) if lines else "  (none)"), flush=True)

    reported = None
    if os.path.exists(package_log):
        with open(package_log, encoding="utf-8", errors="replace") as f:
            found = re.findall(r"Created package: (\S+\.zip)", f.read())
        reported = found[-1] if found else None
    print(f"mach reported: {reported or '<none>'}")
    if reported and os.path.basename(reported.replace("\\", "/")) != name:
        fail(f"mach created '{os.path.basename(reported)}', expected '{name}'")

    pkg = os.path.join(dist, name)
    if not os.path.isfile(pkg):
        fail(f"browser package {pkg} not found")
    size = os.path.getsize(pkg)
    print(f"selected {name} ({size} bytes)")
    if size <= MIN_BYTES:
        fail(f"{name} is only {size} bytes (need > 20 MiB): not the browser package")
    try:
        with zipfile.ZipFile(pkg) as z:
            members = z.namelist()
    except zipfile.BadZipFile as e:
        fail(f"{name} is not a valid zip: {e}")
    with open(os.path.join(metrics, "package-listing.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(members) + "\n")
    if EXE not in members:
        fail(f"{EXE} is not inside {name}")

    final = f"brizo-gecko-experiment-{version}-windows-x86_64.zip"
    dest = os.path.join(out, final)
    shutil.copyfile(pkg, dest)
    digest = sha256(dest)
    if digest != sha256(pkg):
        fail("copy does not match the original package")
    with open(os.path.join(out, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{digest} *{final}\n")
    print(f"{digest} *{final}")
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"pkg={dest.replace(os.sep, '/')}\n")


def extract(pkg, dest):
    if not os.path.isfile(pkg):
        fail(f"package {pkg} not found")
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(pkg) as z:
        z.extractall(dest)  # zipfile drops absolute paths and ".." components
    exe = os.path.join(dest, *EXE.split("/"))
    if not os.path.isfile(exe):
        fail(f"{EXE} missing after extracting {pkg}")
    print(f"extracted {pkg} -> {dest}; {EXE} present ({os.path.getsize(exe)} bytes)")


if __name__ == "__main__":
    if len(sys.argv) == 7 and sys.argv[1] == "collect":
        collect(*sys.argv[2:])
    elif len(sys.argv) == 4 and sys.argv[1] == "extract":
        extract(*sys.argv[2:])
    else:
        print(__doc__.split("\n\n")[1])
        sys.exit(2)
