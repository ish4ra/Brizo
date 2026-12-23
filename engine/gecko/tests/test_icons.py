import ast
import os
import re
import struct
import sys
import tempfile
import unittest
import zlib

import mock_firefox as mock
import generate_placeholder_icons as icons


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
        for name, (_, sizes) in icons.ICO_FILES.items():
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
                expected = b"".join(icons.render(size, icons.SQUARE[icons.ICNS_FILES[name]](size)))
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

    def test_only_brizo_colours(self):
        with open(os.path.join(mock.REPO, "docs", "BRAND_GUIDELINES.md"), encoding="utf-8") as f:
            guidelines = f.read().lower()
        palette = {icons.LIGHT, icons.PRIMARY, icons.DEEP, icons.DARK}
        self.assertEqual({icons._hex(c) for c in palette}, {"#6fbceb", "#1684d1", "#174ea4", "#0b1220"})
        for colour in palette:
            self.assertIn(icons._hex(colour), guidelines)
        _, _, rows = decode_png(self.files["default256.png"])
        pixels = [tuple(row[i:i + 4]) for row in rows for i in range(0, len(row), 4)]
        opaque = {(*colour, 255) for colour in palette}
        solid = sum(p in opaque for p in pixels)
        self.assertGreater(solid / sum(p[3] == 255 for p in pixels), 0.97)  # the rest is anti-aliasing
        self.assertEqual({p[:3] for p in pixels if p in opaque}, palette)
        self.assertEqual(rows[0][3], 0, "the corner must be transparent")
        self.assertEqual(tuple(rows[128][512:516]), (*icons.LIGHT, 255))
        for name, data in icons.SVG_FILES.items():
            found = set(re.findall(rb"#[0-9a-f]{6}", data))
            self.assertLessEqual(found, {icons._hex(c).encode() for c in palette}, name)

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
        for name in ("brand", "apply-branding", "brizo_theme", "generate_placeholder_icons"):
            with open(os.path.join(mock.GECKO, name + ".py"), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            used = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
            used |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
            self.assertLessEqual(used - {"brand", "brizo_theme", "generate_placeholder_icons"}, sys.stdlib_module_names, name)


if __name__ == "__main__":
    unittest.main()
