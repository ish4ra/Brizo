#!/usr/bin/env python3
"""Look at the Dock of a Mac: does it show only the boat, also after an update?

    dock_check.py <older app> <newer app> <out folder>

Every value inside Brizo 0.1.0-beta.2 was right, and the Dock showed a dark box all the same (D-033). Only the
screen tells the truth here. So this puts the older app into the Dock and starts it, replaces it with the newer
one like the updater does, and takes pictures:
  * While the newer app runs, there must be nothing behind the boat.
  * After it was closed, the Dock must show what it shows for a tile that it has never seen before. From macOS 26
    on that is the boat on a light plate of the system (D-028). An old picture would look different.

It changes the settings of the Dock and puts an app into /Applications, so it only runs on GitHub's Macs.
Python standard library only. Exit status 1 if the Dock shows something else.
"""
import os
import plistlib
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402

HULL, SAIL = (0x17, 0x4E, 0xA4), (0x6F, 0xBC, 0xEB)  # docs/BRAND_GUIDELINES.md
DOCK = "com.apple.dock"


class Picture:
    """The lower part of the screen, from an uncompressed .bmp file with 24 or 32 bits."""

    def __init__(self, data):
        number = lambda at, size, signed=False: int.from_bytes(data[at:at + size], "little", signed=signed)  # noqa: E731
        start, self.width, height, bits = number(10, 4), number(18, 4), number(22, 4, True), number(28, 2)
        if data[:2] != b"BM" or bits not in (24, 32):
            raise ValueError(f"not a picture that this check can read ({bits} bits)")
        self.height, step = abs(height) // 6, bits // 8
        line = (self.width * step + 3) // 4 * 4
        self.rows = []
        for y in range(abs(height) - self.height, abs(height)):
            at = start + line * (abs(height) - 1 - y if height > 0 else y)
            row = data[at:at + self.width * step]
            self.rows.append(list(zip(row[2::step], row[1::step], row[0::step])))


def near(a, b, distance=16):
    return all(abs(x - y) <= distance for x, y in zip(a, b))


def boat(picture):
    """(left, top, right, bottom) of the boat, or None. The hull is the widest line of its colour."""
    best = (0, 0, 0)
    for y, row in enumerate(picture.rows):
        run = 0
        for x, colour in enumerate(row + [None]):
            if colour and near(colour, HULL):
                run += 1
            else:
                best, run = max(best, (run, x - run, y)), 0
    length, left, line = best
    if length < 10:
        return None
    right = left + length
    # The light sail stands above the hull, and nothing else near it has this colour.
    sail = [y for y in range(max(0, line - 3 * length), line) if any(near(c, SAIL) for c in picture.rows[y][left:right])]
    return (left, sail[0], right, line) if sail else None


def behind(picture):
    """(colour beside the top of the sail, colour of the Dock next to the icon), or None without a boat."""
    found = boat(picture)
    if not found:
        return None
    left, top, right, bottom = found
    size, y = right - left, top + (bottom - top) // 4
    # The Dock is wide, and most of it is empty at this height: its colour is the most frequent one around the boat,
    # further away than any plate reaches.
    around = [c for x in range(max(0, left - 3 * size), min(picture.width, right + 4 * size))
              if not left - size // 2 <= x <= right + size // 2 for c in [picture.rows[y][x]]]
    return picture.rows[y][left + size // 10], max(set(around), key=around.count)


def box(picture):
    """What is wrong with the picture of a running app, or None."""
    colours = behind(picture)
    if not colours:
        return "the boat is not in the Dock"
    return None if near(*colours, 12) else "there is something behind the boat: colour {}, and the Dock has {}".format(*colours)


def different(a, b):
    """How many points of two pictures are clearly different."""
    return sum(not near(x, y, 24) for one, two in zip(a.rows, b.rows) for x, y in zip(one, two))


# ------------------------------------------------------------------------------------------- on the Mac

def run(*command, check=True):
    return subprocess.run(command, check=check, capture_output=True, text=True).stdout


class Dock:
    def __init__(self, out):
        names = brand.load()
        self.app, self.binary, self.out = "/Applications/" + names["MACOS_APP"], names["BINARY_NAME"], out
        for key, kind, value in (("show-recents", "-bool", "false"), ("autohide", "-bool", "false"), ("tilesize", "-int", "100")):
            run("defaults", "write", DOCK, key, kind, value)
        run("defaults", "write", DOCK, "persistent-others", "-array")

    def restart(self):
        run("killall", "Dock")
        time.sleep(6)

    def fresh_tile(self):
        tile = {"tile-data": {"file-data": {"_CFURLString": self.app, "_CFURLStringType": 0}}}
        text = plistlib.dumps(tile).decode()
        run("defaults", "write", DOCK, "persistent-apps", "-array")
        self.restart()
        run("defaults", "write", DOCK, "persistent-apps", "-array", text[text.index("<dict>"):text.rindex("</plist>")])
        self.restart()

    def put(self, app):
        """Swap the installed app for another one, like the updater."""
        run("ditto", app, self.app + ".new")
        if os.path.exists(self.app):
            os.rename(self.app, self.app + ".old")
        os.rename(self.app + ".new", self.app)
        shutil.rmtree(self.app + ".old", ignore_errors=True)

    def start(self):
        run("open", self.app)
        time.sleep(15)  # long enough for Brizo to care for its tile, and for a new Dock
        if not run("pgrep", "-x", self.binary, check=False):
            raise RuntimeError("the app does not run")

    def end(self):
        run("pkill", "-x", self.binary, check=False)
        time.sleep(4)

    def picture(self, name):
        file = os.path.join(self.out, name)
        run("screencapture", "-x", file + ".png")
        run("sips", "-s", "format", "bmp", file + ".png", "--out", file + ".bmp")
        with open(file + ".bmp", "rb") as f:
            data = f.read()
        os.remove(file + ".bmp")
        return Picture(data)


def look(dock, older, newer):
    dock.put(older)
    dock.fresh_tile()
    dock.start()
    dock.picture("1-older-running")
    dock.end()
    dock.put(newer)
    dock.start()
    running = dock.picture("2-newer-running")
    dock.end()
    closed = dock.picture("3-newer-closed")
    dock.fresh_tile()
    fresh = dock.picture("4-newer-in-a-fresh-tile")
    print("behind the boat, and the Dock's own colour:", behind(running))
    points = different(closed, fresh)
    print("points that differ between the closed app and a fresh tile:", points)
    return [f"while Brizo runs, {problem}" for problem in [box(running)] if problem] + (
        ["after the update, the closed app has an old picture in the Dock"] if points > 100 else [])


def main(args):
    if len(args) != 3:
        sys.exit(__doc__.strip().splitlines()[2].strip())
    if sys.platform != "darwin" or not os.environ.get("GITHUB_ACTIONS"):
        sys.exit("this changes the Dock and /Applications, so it only runs on GitHub's Macs")
    older, newer, out = args
    os.makedirs(out, exist_ok=True)
    problems = look(Dock(out), older, newer)
    for problem in problems:
        print(f"::error::{problem}. The pictures are in {out}")
    if problems:
        sys.exit(1)
    print("The Dock shows only the boat while Brizo runs, and no old picture afterwards.")


if __name__ == "__main__":
    main(sys.argv[1:])
