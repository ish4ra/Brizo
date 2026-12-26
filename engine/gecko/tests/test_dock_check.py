"""The judgement of dock_check.py about pictures of the Dock, and what patch 0009 has to do. Offline."""
import os
import re
import struct
import unittest

import mock_firefox as mock
import dock_check

WIDTH, HEIGHT = 600, 480  # the check looks at the lowest sixth: 80 lines
DOCK, WINDOW = (77, 77, 77), (11, 17, 31)
DARK, LIGHT = (21, 43, 78), (216, 217, 217)  # the box of 0.1.0-beta.1, and the plate of macOS 26


def screen(plate=None, boat=True, bits=32, upside_down=False):
    """A picture of the screen as the bytes of a .bmp file."""
    rows = [[WINDOW] * WIDTH for _ in range(HEIGHT)]

    def fill(left, top, right, bottom, colour):
        for y in range(HEIGHT - 80 + top, HEIGHT - 80 + bottom):
            rows[y][left:right] = [colour] * (right - left)
    fill(100, 10, 500, 80, DOCK)
    fill(120, 20, 170, 70, (26, 123, 254))  # Finder, blue as well
    if plate:
        fill(190, 20, 240, 70, plate)
    if boat:
        for step in range(30):
            fill(213 - step // 2, 26 + step, 215 + step // 2, 27 + step, dock_check.SAIL)
        fill(198, 58, 232, 64, dock_check.HULL)
    step = bits // 8
    lines = [b"".join(bytes((b, g, r)) + b"\xff" * (step - 3) for r, g, b in row) for row in rows]
    lines = [line + bytes(-len(line) % 4) for line in lines]
    head = b"BM" + struct.pack("<IIIIiiHH", 0, 0, 54, 40, WIDTH, -HEIGHT if upside_down else HEIGHT, 1, bits)
    return head.ljust(54, b"\0") + b"".join(lines if upside_down else lines[::-1])


class Judgement(unittest.TestCase):
    def test_only_the_boat(self):
        for bits, upside_down in ((24, False), (32, False), (32, True)):
            picture = dock_check.Picture(screen(bits=bits, upside_down=upside_down))
            self.assertEqual(dock_check.boat(picture)[::2], (198, 232))
            self.assertEqual(dock_check.behind(picture), (DOCK, DOCK))
            self.assertIsNone(dock_check.box(picture))

    def test_a_box_or_a_plate(self):
        for plate in (DARK, LIGHT):
            self.assertIn("something behind the boat", dock_check.box(dock_check.Picture(screen(plate))))

    def test_no_boat_is_not_a_success(self):
        self.assertEqual(dock_check.box(dock_check.Picture(screen(boat=False))), "the boat is not in the Dock")

    def test_an_old_picture_is_different(self):
        old, new = (dock_check.Picture(screen(plate)) for plate in (DARK, LIGHT))
        self.assertGreater(dock_check.different(old, new), 1000)
        self.assertEqual(dock_check.different(new, dock_check.Picture(screen(LIGHT))), 0)

    def test_other_files(self):
        for data in (b"\x89PNG".ljust(60, b"\0"), screen()[:28] + b"\x08\0" + screen()[30:]):
            with self.assertRaises(ValueError):
                dock_check.Picture(data)


class FakeDock:
    """Instead of a Mac: what the Dock shows after each step."""
    def __init__(self, running, closed, fresh):
        self.shown = {"1-older-running": DARK, "2-newer-running": running, "3-newer-closed": closed, "4-newer-in-a-fresh-tile": fresh}
        self.steps = []

    def picture(self, name):
        return dock_check.Picture(screen(self.shown[name]))

    def __getattr__(self, name):
        return lambda *args: self.steps.append((name, *args))


class Look(unittest.TestCase):
    def test_what_the_betas_would_get(self):
        for shown, problems in (((None, LIGHT, LIGHT), 0), ((None, None, None), 0),  # macOS 26, and older ones
                                ((DARK, DARK, LIGHT), 2),  # 0.1.0-beta.2
                                ((LIGHT, LIGHT, LIGHT), 1), ((None, DARK, LIGHT), 1)):
            dock = FakeDock(*shown)
            self.assertEqual(len(dock_check.look(dock, "old", "new")), problems, shown)
            self.assertEqual([args[0] for name, *args in dock.steps if name == "put"], ["old", "new"])

    def test_it_never_runs_on_somebodys_computer(self):
        on_github = os.environ.pop("GITHUB_ACTIONS", None)
        try:
            with self.assertRaisesRegex(SystemExit, "only runs on GitHub's Macs"):
                dock_check.main(["old", "new", "out"])
        finally:
            if on_github is not None:
                os.environ["GITHUB_ACTIONS"] = on_github


class Patch(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(mock.GECKO, "patches", "0009-show-only-the-boat-in-the-dock.patch"), encoding="utf-8") as f:
            text = f.read()
        self.added = "\n".join(line[1:] for line in text.splitlines() if line.startswith("+") and not line.startswith("+++"))

    def test_firefox_removes_only_its_own_view(self):
        self.assertRegex(self.added, r"NSApp\.dockTile\.contentView == mDockTileWrapperView\) \{[^}]*BrizoShowIcon\(\);")

    def test_on_every_macos(self):
        self.assertNotIn("@available", self.added)

    def test_the_dock_starts_again_only_once_for_an_icon(self):
        code = self.added[self.added.index("void BrizoRefreshDockTile() {"):]
        order = [code.index(part) for part in ("isEqual:[settings objectForKey:key]", "[settings setObject:current forKey:key]",
                                              "[settings synchronize]", "if (changed)", "RefreshDock(dock)")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(len(re.findall(r"RefreshDock\(", self.added)), 1)


if __name__ == "__main__":
    unittest.main()
