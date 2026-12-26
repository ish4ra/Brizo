import ast
import collections
import math
import os
import re
import struct
import sys
import tempfile
import unittest
import unittest.mock
import zlib

import mock_firefox as mock
import generate_icons as icons


def decode_png(data):
    """Width, height and RGBA rows. Checks the structure and every checksum on the way."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    at, chunks = 8, []
    while at < len(data):
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        assert struct.unpack(">I", data[at + 8 + length:at + 12 + length])[0] == zlib.crc32(kind + body)
        chunks.append((kind, body))
        at += 12 + length
    assert [kind for kind, _ in chunks] == [b"IHDR", b"IDAT", b"IEND"] and at == len(data)
    width, height, depth, colour, *rest = struct.unpack(">IIBBBBB", chunks[0][1])
    assert (depth, colour, rest) == (8, 6, [0, 0, 0])
    raw, stride = zlib.decompress(chunks[1][1]), 4 * width + 1
    assert len(raw) == stride * height
    rows = [raw[i * stride + 1:(i + 1) * stride] for i in range(height)]
    assert all(raw[i * stride] == 0 for i in range(height))
    return width, height, rows


def decode_icon(data, size):
    """RGBA rows of one picture in an .ico file: a PNG file, or a BMP from the bottom to the top."""
    if data[:4] == b"\x89PNG":
        return decode_png(data)[2]
    rows = []
    for y in reversed(range(size)):
        line = bytearray(data[40 + 4 * size * y:40 + 4 * size * (y + 1)])
        line[0::4], line[2::4] = line[2::4], line[0::4]
        rows.append(bytes(line))
    return rows


def contrast(a, b):
    """The contrast of two colours after WCAG 2."""
    def light(colour):
        parts = [c / 255 / 12.92 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in colour]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2] + 0.05
    return max(light(a), light(b)) / min(light(a), light(b))


def pixels(rows):
    return [tuple(row[i:i + 4]) for row in rows for i in range(0, len(row), 4)]


def unpack_channel(data, at, size):
    """Decoder for Apple's run-length encoding, written from the format description."""
    out = bytearray()
    while len(out) < size:
        control = data[at]
        if control < 128:
            out += data[at + 1:at + 2 + control]
            at += 2 + control
        else:
            out += data[at + 1:at + 2] * (control - 125)
            at += 2
    assert len(out) == size
    return bytes(out), at


class Icons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = icons.build()

    def test_every_png(self):
        for name, (_, width, height) in icons.PNG_FILES.items():
            self.assertEqual(decode_png(self.files[name])[:2], (width, height), name)

    def test_every_ico(self):
        for name, (_, sizes, _) in icons.ICO_FILES.items():
            data = self.files[name]
            self.assertEqual(struct.unpack("<HHH", data[:6]), (0, 1, len(sizes)), name)
            end = 6 + 16 * len(sizes)
            for i, size in enumerate(sizes):
                width, height, _, _, planes, bits, length, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
                self.assertEqual((width or 256, height or 256, planes, bits, offset), (size, size, 1, 32, end), name)
                image = data[offset:offset + length]
                if size == 256:
                    self.assertEqual(decode_png(image)[:2], (256, 256))
                else:
                    header = struct.unpack("<IiiHHI", image[:20])
                    self.assertEqual(header, (40, size, 2 * size, 1, 32, 0), name)
                    self.assertEqual(length, 40 + 4 * size * size + (size + 31) // 32 * 4 * size, name)
                end += length
            self.assertEqual(len(data), end, name)

    def test_every_icns(self):
        for name in icons.ICNS_FILES:
            data = self.files[name]
            self.assertEqual(struct.unpack(">4sI", data[:8]), (b"icns", len(data)), name)
            at, found = 8, {}
            while at < len(data):
                code, length = struct.unpack(">4sI", data[at:at + 8])
                found[code.decode()] = data[at + 8:at + length]
                at += length
            self.assertEqual(at, len(data))
            self.assertEqual(set(found), {"s8mk", "is32", "l8mk", "il32", *(c for c, _ in icons.ICNS_PNG)})
            for code, size in icons.ICNS_PNG:
                self.assertEqual(decode_png(found[code])[:2], (size, size), code)
            for mask, colour, size in icons.ICNS_RAW:
                self.assertEqual(len(found[mask]), size * size)
                expected = b"".join(icons.SQUARE[icons.ICNS_FILES[name]](size).rows)
                at = 0
                for channel in range(3):
                    plane, at = unpack_channel(found[colour], at, size * size)
                    self.assertEqual(plane, expected[channel::4], (name, colour, channel))
                self.assertEqual(at, len(found[colour]))

    def test_every_bmp(self):
        for name, (width, height) in icons.BMP_FILES.items():
            data = self.files[name]
            self.assertEqual(struct.unpack("<2sI4xI", data[:14]), (b"BM", len(data), 54), name)
            self.assertEqual(struct.unpack("<IiiHHI", data[14:34]), (40, width, height, 1, 24, 0), name)
            self.assertEqual(len(data), 54 + (3 * width + 3) // 4 * 4 * height, name)

    def test_the_boat_is_the_approved_one(self):
        with open(os.path.join(mock.REPO, "scripts", "brand", "validate.mjs"), encoding="utf-8") as f:
            self.assertIn(f"'{icons.BOAT_SHA256}'", f.read())
        shapes = icons.boat_paths()
        self.assertEqual([colour.lower() for colour, _ in shapes], [icons._hex(c) for c in (icons.LIGHT, icons.PRIMARY, icons.DEEP)])
        for size in (400, 24):  # also the small version only moves the hull
            drawing = icons.svg_boat(0, 0, size, small=size == 24)
            self.assertEqual(re.findall(r'<path fill="(#\w+)" d="([^"]+)"', drawing), [(c.lower(), d) for c, d in shapes])
            self.assertNotRegex(drawing, r"rotate|skew|matrix|scale\([^)]*[ ,]")

    def test_another_boat_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            changed = os.path.join(folder, "hero.svg")
            with open(icons.HERO, encoding="utf-8") as f, open(changed, "w", encoding="utf-8") as out:
                out.write(f.read().replace("#1684D1", "#1684D2"))
            icons.boat_paths.cache_clear()
            self.addCleanup(icons.boat_paths.cache_clear)
            with unittest.mock.patch.object(icons, "HERO", changed), self.assertRaisesRegex(SystemExit, "approved sailboat"):
                icons.boat_paths()

    def test_only_brizo_colours(self):
        with open(os.path.join(mock.REPO, "docs", "BRAND_GUIDELINES.md"), encoding="utf-8") as f:
            guidelines = f.read().lower()
        palette = {icons.LIGHT, icons.PRIMARY, icons.DEEP}
        self.assertEqual({icons._hex(c) for c in palette}, {"#6fbceb", "#1684d1", "#174ea4"})
        for colour in palette | {icons.DARK}:
            self.assertIn(icons._hex(colour), guidelines)
        _, _, rows = decode_png(self.files["default256.png"])
        solid = [p[:3] for p in pixels(rows) if p[3] == 255]
        self.assertEqual({c for c, n in collections.Counter(solid).items() if n > 60}, palette)
        self.assertGreater(sum(c in palette for c in solid) / len(solid), 0.97)  # the rest is anti-aliasing
        self.assertEqual(rows[0][3], 0, "the corner must be transparent")

    def test_the_boat_stays_clear_when_it_is_small(self):
        for size, least in ((16, 8), (20, 12), (24, 18), (32, 30)):
            found = pixels(icons.app(size).rows)
            for colour in (icons.LIGHT, icons.PRIMARY, icons.DEEP):
                pure = sum(p[3] > 250 and max(abs(a - b) for a, b in zip(p, colour)) < 12 for p in found)
                self.assertGreaterEqual(pure, least, (size, colour))

    def boats(self):
        """(name, drawing, rows) for every picture that shows the boat as an icon, read from the finished files."""
        for name, (kind, _, _) in icons.PNG_FILES.items():
            if kind in ("app", "private", "tile", "private_tile"):
                yield name, kind, decode_png(self.files[name])[2]
        for name, (kind, sizes, _) in icons.ICO_FILES.items():
            for i, size in enumerate(sizes if kind in ("app", "private") else ()):
                length, offset = struct.unpack("<II", self.files[name][14 + 16 * i:22 + 16 * i])
                yield f"{name} {size}", kind, decode_icon(self.files[name][offset:offset + length], size)
        for name, kind in icons.ICNS_FILES.items():
            for code, size in icons.ICNS_PNG if kind == "app" else ():
                at = self.files[name].index(code.encode()) + 8
                length = struct.unpack(">I", self.files[name][at - 4:at])[0] - 8
                yield f"{name} {size}", kind, decode_png(self.files[name][at:at + length])[2]

    def test_only_the_boat_and_nothing_behind_it(self):
        """No plate, no box, no shadow (D-028): around the boat every pixel is fully transparent."""
        def measure(rows):
            alpha = [row[3::4] for row in rows]
            lines = [y for y, row in enumerate(alpha) if max(row)]
            columns = [x for x, column in enumerate(zip(*alpha)) if max(column)]
            box = columns[0], lines[0], columns[-1] + 1, lines[-1] + 1
            return box, sum(map(sum, alpha)) / 255 / ((box[2] - box[0]) * (box[3] - box[1]))
        _, share = measure(icons.app(512).rows)
        self.assertLess(share, 0.55, "a boat covers about half of the box around it")
        seen = set()
        for name, kind, rows in self.boats():
            seen.add(name.split(" ")[0])
            width, height = len(rows[0]) // 4, len(rows)
            (left, top, right, bottom), found = measure(rows)
            self.assertAlmostEqual(found, share, delta=0.12, msg=name)
            self.assertAlmostEqual(left, width - right, delta=1, msg=name)
            self.assertAlmostEqual(top, height - bottom, delta=1, msg=name)
            self.assertAlmostEqual(bottom - top, (0.5 if "tile" in kind else 7 / 8) * min(width, height), delta=2, msg=name)
        self.assertLessEqual({"firefox.icns", "disk.icns", "firefox.ico", "firefox64.ico", "pbmode.ico", "default256.png",
                              "content/about-logo.png", "content/about-logo-private.png", "VisualElements_150.png"}, seen)

    def test_every_pixel_outside_the_boat_is_fully_transparent(self):
        """The dark box of 0.1.0-beta.1 must not come back. Alpha has to be exactly 0 in the corners, along the edges,
        and everywhere that the outlines of the three shapes don't touch. This works out for itself which pixels
        they can touch, and does not ask the code that draws."""
        def touched(width, height, tall):
            """{row: columns that a shape may touch}, with half a pixel to spare on every side."""
            shapes, _ = icons.placed_boat(width / 2, height / 2, tall, max(width, height) <= icons.SMALL)
            rows = {}
            for _, points in shapes:
                for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
                    for y in range(math.floor(min(ay, by) - 0.5), math.floor(max(ay, by) + 0.5) + 1):
                        # The part of the line that is in this row or less than half a pixel away from it.
                        ends = [ax, bx] if ay == by else [
                            ax + (bx - ax) * min(1, max(0, (edge - ay) / (by - ay))) for edge in (y - 0.5, y + 1.5)]
                        low, high = rows.setdefault((id(points), y), (width, 0))
                        rows[id(points), y] = min(low, *ends), max(high, *ends)
            found = {}
            for (_, y), (low, high) in rows.items():  # each shape is convex enough to have no gap in a row
                found.setdefault(y, set()).update(range(math.floor(low - 0.5), math.ceil(high + 0.5)))
            return found
        checked, seen = 0, set()
        for name, kind, rows in self.boats():
            width, height = len(rows[0]) // 4, len(rows)
            boat = touched(width, height, (0.5 if "tile" in kind else 7 / 8) * min(width, height))
            for x, y in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
                self.assertEqual(rows[y][4 * x + 3], 0, f"{name}: corner {x}, {y}")
            for y, row in enumerate(rows):
                here = boat.get(y, ())
                wrong = [x for x, alpha in enumerate(row[3::4]) if alpha and x not in here]
                self.assertEqual(wrong, [], f"{name}: something behind the boat in row {y}")
                checked += width - sum(0 <= x < width for x in here)
            seen.add(name.split(" ")[0])
        self.assertLessEqual({"firefox.icns", "firefox.ico", "default256.png"}, seen)
        self.assertGreater(checked, 1_000_000)
        # The two smallest pictures of an .icns keep their alpha in a part of their own.
        data = self.files["firefox.icns"]
        for code, _, size in icons.ICNS_RAW:
            at = data.index(code.encode()) + 8
            mask, boat = data[at:at + size * size], touched(size, size, size * 7 / 8)
            self.assertEqual([(x, y) for y in range(size) for x in range(size) if mask[y * size + x] and x not in boat.get(y, ())], [])

    def test_the_pixel_test_would_notice_a_box(self):
        """The same test on a faint plate, one step away from invisible."""
        plate = icons.Picture(64, 64)
        plate.fill(icons.rectangle(4, 4, 60, 60, 12), icons.DARK, 1 / 255)
        icons.boat(plate, 56)
        self.boats = lambda: [("plate", "app", plate.rows)]
        with self.assertRaisesRegex(AssertionError, "something behind the boat"):
            self.test_every_pixel_outside_the_boat_is_fully_transparent()

    def test_every_system_has_the_same_icon(self):
        self.assertEqual({icons.ICNS_FILES["firefox.icns"], icons.ICO_FILES["firefox.ico"][0], icons.PNG_FILES["default256.png"][0]}, {"app"})

    def test_windows_puts_no_colour_behind_the_boat(self):
        for name in ("firefox", "private_browsing"):
            with open(os.path.join(mock.GECKO, "branding", "brizo", name + ".VisualElementsManifest.xml"), encoding="utf-8") as f:
                self.assertIn("BackgroundColor='transparent'", f.read())

    def test_private_windows_have_the_boat_in_one_colour(self):
        rows = decode_png(self.files["content/about-logo-private@2x.png"])[2]
        self.assertEqual({p[:3] for p in pixels(rows) if p[3] == 255}, {icons.PRIMARY})
        light, dark = (contrast(icons.PRIMARY, behind) for behind in ((0xF3, 0xF3, 0xF3), (0x1C, 0x1C, 0x1C)))
        self.assertGreater(min(light, dark), 3, "it has to show on a light and on a dark task bar")

    def test_signs_of_the_task_bar_menu(self):
        for draw in (icons.plus, icons.window):
            for size in (16, 32):
                rows = draw(size).rows
                self.assertEqual({p[:3] for p in pixels(rows) if p[3] == 255}, {icons.PRIMARY})
                self.assertEqual([rows[y][4 * x + 3] for y in (0, -1) for x in (0, size - 1)], [0] * 4)
        self.assertEqual(icons.window(32).rows[17][4 * 16 + 3], 0, "the inside of the window is empty")

    def test_curves_look_round(self):
        """The lines that stand for a curve stay within 1/20 pixel of it, also in the largest icon."""
        scale = 1024 / icons.boat_shapes()[1][3]
        for _, path in icons.boat_paths():
            coarse = icons.outline(path)
            with unittest.mock.patch.object(icons, "STEPS", 4 * icons.STEPS):
                fine = icons.outline(path)
            lines = list(zip(coarse, coarse[1:]))
            for px, py in fine[::3]:
                def distance(line):
                    (ax, ay), (bx, by) = line
                    dx, dy = bx - ax, by - ay
                    t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1)))
                    return math.hypot(ax + t * dx - px, ay + t * dy - py)
                self.assertLess(min(map(distance, lines)) * scale, 0.05)
        self.assertAlmostEqual(sum(sum(row[3::4]) for row in icons.app(64).rows) / 255 / 64 ** 2,
                               sum(sum(row[3::4]) for row in icons.app(512).rows) / 255 / 512 ** 2, delta=0.002)

    def test_same_bytes_every_time(self):
        icons.build.cache_clear()
        self.assertEqual(icons.build(), self.files)

    def test_written_files(self):
        with tempfile.TemporaryDirectory() as folder:
            names = icons.generate(folder)
            self.assertEqual(names, icons.output_names())
            self.assertEqual(mock.contents(folder), self.files)


class NoDependencies(unittest.TestCase):
    def test_build_scripts_use_the_standard_library_only(self):
        own = {"brand", "brizo_pictures", "brizo_theme", "generate_icons", "mar", "own_files", "updates"}
        # prove_update also uses smoke_test, whose two packages are only imported by functions that it does not call.
        for name in (*sorted(own), "apply-branding", "prove_update"):
            with open(os.path.join(mock.GECKO, name + ".py"), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            used = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
            used |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
            self.assertLessEqual(used - own - ({"smoke_test"} if name == "prove_update" else set()), sys.stdlib_module_names, name)


if __name__ == "__main__":
    unittest.main()
