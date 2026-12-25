#!/usr/bin/env python3
"""The files that Brizo adds to a package next to Firefox's own.

    own_files.py list              their names, one per line, below the folder with application.ini
    own_files.py copy <folder>     put them into a browser that was not built from Brizo's source
    own_files.py check <folder>    exit 1 if one is missing, or if a file is there that must not be

One list for everybody who needs it: apply-branding.py puts the files into the source, stand-in.sh into
Mozilla's Firefox, and mac_package.sh, win_package.py and smoke_test.py look for them in the result.
Python standard library only.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# The program that saves streams and the videos of pages (features/media-grabber/README.md)
GRABBER = ("__init__.py", "__main__.py", "drm.py", "manifests.py", "native_host.py", "orchestrator.py", "queue.py",
           "stream_classifier.py")
# {name in the package: where it comes from}
FILES = {"distribution/distribution.ini": "branding/distribution.ini",
         **{f"media-grabber/{name}": f"../../features/media-grabber/{name}" for name in GRABBER}}
# Firefox takes this file for the rules of an administrator, and then tells every user that "your
# organization" manages the browser.
UNWANTED = ("distribution/policies.json",)


def problems(names):
    """What is wrong with a package that has files with these names."""
    names = set(names)
    return [f"{name} is missing" for name in FILES if name not in names] + \
        [f"{name} must not be there" for name in UNWANTED if name in names]


def problems_in(folder):
    return problems(name for name in (*FILES, *UNWANTED) if os.path.isfile(os.path.join(folder, *name.split("/"))))


def copy(folder):
    for name, source in FILES.items():
        target = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(HERE, *source.split("/")), target)


def main(argv):
    if argv == ["list"]:
        print("\n".join(FILES))
    elif len(argv) == 2 and argv[0] == "copy":
        copy(argv[1])
    elif len(argv) == 2 and argv[0] == "check":
        found = problems_in(argv[1])
        for problem in found:
            print(f"::error::{problem}", file=sys.stderr)
        return 1 if found else 0
    else:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
