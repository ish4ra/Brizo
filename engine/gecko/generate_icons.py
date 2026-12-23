#!/usr/bin/env python3
"""Draw all of Brizo's icons from the approved sailboat. Python standard library only.

    generate_icons.py <branding-dir>

The boat's three shapes are read from the published hero picture, so the repository keeps a single
copy of the mark (decisions D-015 and D-024). Its geometry and colours are never changed. This file
only decides what is around it:

  macOS             a dark ocean plate on Apple's icon grid, with Apple's soft shadow
  Windows, Linux    the bare boat, which stays clear at 16 pixels
  private windows   the one-colour boat (white) on the same plate
  documents         the boat on a sheet of paper

Curves become short lines, and every pixel gets the exact area that a shape covers, so edges are
smooth at any size. Two runs give identical bytes. Nothing here is committed: the files are written
into the unpacked Firefox source at build time.

If a file already exists in <branding-dir> (Firefox's own artwork), its dimensions must match the
tables below. A picture that the tables do not know is an error, so that upstream artwork can never
slip into a Brizo build after a Firefox update.
"""
import functools
import hashlib
import math
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
HERO = os.path.join(os.path.dirname(os.path.dirname(HERE)), "assets", "readme", "hero-light.svg")
# The same value as BOAT_SHA256 in scripts/brand/validate.mjs. tests/test_icons.py compares them.
BOAT_SHA256 = "61808979c115c8b7a3b907d57ec1fb6d62984d61cb03daccd0930d6821c18054"

LIGHT = (0x6F, 0xBC, 0xEB)
PRIMARY = (0x16, 0x84, 0xD1)
DEEP = (0x17, 0x4E, 0xA4)
DARK = (0x0B, 0x12, 0x20)
WHITE = (0xFF, 0xFF, 0xFF)
PAPER, PAPER_FOLD, PAPER_EDGE = (0xF4, 0xF8, 0xFC), (0xC7, 0xD6, 0xE6), (0x8A, 0x9B, 0xB0)
# The plate is lighter at the top and darkest behind the hull, the darkest shape of the boat.
PLATE_TOP, PLATE_BOTTOM = (0x1D, 0x3A, 0x66), (0x08, 0x11, 0x20)
SMALL = 32       # Up to this size the hull sits a little lower, or the gap above it would close
SMALL_DROP = 22  # (docs/BRAND_GUIDELINES.md, "Small-size mark"). In units of the boat's drawing.
MONO_GAP = 14    # The gap between the two sails in the one-colour boat.


# ------------------------------------------------------------------- shapes
# A shape is a list of points. A curve becomes so many lines that no eye can tell.
STEPS = 40


def outline(path):
    """The points of an SVG path that uses only M, L, C and Z."""
    points = []
    for command, numbers in re.findall(r"([MLCZ])([^MLCZ]*)", path):
        values = [float(n) for n in re.findall(r"-?[\d.]+", numbers)]
        pairs = list(zip(values[::2], values[1::2]))
        if command in "ML":
            points += pairs
        elif command == "C":
            for i in range(0, len(pairs), 3):
                (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points[-1], *pairs[i:i + 3]
                for step in range(1, STEPS + 1):
                    t = step / STEPS
                    a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
                    points.append((a * x0 + b * x1 + c * x2 + d * x3, a * y0 + b * y1 + c * y2 + d * y3))
    if re.sub(r"[MLCZ\d\s.,-]", "", path):
        raise SystemExit(f"::error::unsupported SVG path: {path}")
    return points


@functools.lru_cache(maxsize=1)
def boat_paths():
    """[(colour, path data)] for the rear sail, the front sail and the hull."""
    with open(HERO, encoding="utf-8") as f:
        drawing = re.search(r'<g class="rock"><g transform="[^"]+">(.*?)</g></g>', f.read(), re.S)
    shapes = re.findall(r'<path fill="(#[0-9A-F]{6})" d="([^"]+)"/>', drawing.group(1)) if drawing else []
    digest = hashlib.sha256("\n".join(f"{colour} {path}" for colour, path in shapes).encode()).hexdigest()
    if digest != BOAT_SHA256:
        raise SystemExit(f"::error::{HERO}: this is not the approved sailboat (D-015)")
    return shapes


@functools.lru_cache(maxsize=1)
def boat_shapes():
    """The outlines, and the box around all three: (x, y, width, height)."""
    shapes = [(tuple(bytes.fromhex(colour[1:])), outline(path)) for colour, path in boat_paths()]
    xs, ys = zip(*(point for _, points in shapes for point in points))
    return shapes, (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def placed_boat(centre_x, centre_y, height, small):
    """The three outlines, moved to their place in a picture. Returns also the scale."""
    shapes, (left, top, width, full) = boat_shapes()
    drop = SMALL_DROP if small else 0
    scale = height / (full + drop)
    dx, dy = centre_x - scale * (left + width / 2), centre_y - scale * (top + (full + drop) / 2)
    return [(colour, [(x * scale + dx, (y + (drop if i == 2 else 0)) * scale + dy) for x, y in points])
            for i, (colour, points) in enumerate(shapes)], scale


def grown(points, by):
    """A convex outline, larger by a distance on every side."""
    result, count = [], len(points)
    area = sum(points[i - 1][0] * points[i][1] - points[i][0] * points[i - 1][1] for i in range(count))
    side = math.copysign(by, area)
    for i in range(count):
        (x0, y0), (x1, y1) = points[i - 1], points[i]
        length = math.hypot(x1 - x0, y1 - y0)
        if length > 1e-9:
            nx, ny = (y1 - y0) / length * side, (x0 - x1) / length * side
            result += [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny)]
    return result


def squircle(x, y, size, radius):
    """Apple's rounded square: corners that start gently, instead of quarter circles."""
    a, b, c, d, e, f, g = (k * radius for k in (1.52866483, 1.08849296, 0.86840694, 0.63149379,
                                               0.07491139, 0.37282383, 0.16905956))
    corner = [(a, 0), (b, 0), (c, 0), (d, e), (f, g), (g, f), (e, d), (0, c), (0, b), (0, a)]
    path, s = "", size
    for turn, way in ((lambda u, v: (s - u, v), 1), (lambda u, v: (s - u, s - v), -1),
                      (lambda u, v: (u, s - v), 1), (lambda u, v: (u, v), -1)):
        points = [turn(u, v) for u, v in corner[::way]]
        text = [f"{px + x:.6f} {py + y:.6f}" for px, py in points]
        path += ("L" if path else "M") + text[0] + "C" + " ".join(text[1:])
    return outline(path + "Z")


def rectangle(x0, y0, x1, y1, radius=0.0):
    if not radius:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    k, r = 0.5522847, radius
    return outline(f"M{x0 + r} {y0}L{x1 - r} {y0}C{x1 - r + k * r} {y0} {x1} {y0 + r - k * r} {x1} {y0 + r}"
                   f"L{x1} {y1 - r}C{x1} {y1 - r + k * r} {x1 - r + k * r} {y1} {x1 - r} {y1}"
                   f"L{x0 + r} {y1}C{x0 + r - k * r} {y1} {x0} {y1 - r + k * r} {x0} {y1 - r}"
                   f"L{x0} {y0 + r}C{x0} {y0 + r - k * r} {x0 + r - k * r} {y0} {x0 + r} {y0}Z")


# ------------------------------------------------------------------ drawing

class Picture:
    """RGBA pixels, and shapes that are painted on them."""

    def __init__(self, width, height, colour=None):
        plain = bytes((*colour, 255)) if colour else bytes(4)
        self.width, self.height = width, height
        self.rows = [bytearray(plain * width) for _ in range(height)]

    def _coverage(self, points):
        """For each row, {column: change of the covered area}. A running sum over the columns
        gives the exact share of every pixel that the outline covers."""
        rows = [{} for _ in range(self.height)]
        ax, ay = points[-1]
        for bx, by in points:
            x0, y0, x1, y1, sign = (ax, ay, bx, by, 1.0) if ay < by else (bx, by, ax, ay, -1.0)
            ax, ay = bx, by
            if y1 <= 0 or y0 >= self.height or y0 == y1:
                continue
            slope = (x1 - x0) / (y1 - y0)
            for row in range(max(0, int(y0)), min(self.height, math.ceil(y1))):
                top, bottom = max(row, y0), min(row + 1, y1)
                share, change = (bottom - top) * sign, rows[row]
                left, right = x0 + (top - y0) * slope, x0 + (bottom - y0) * slope
                if left > right:
                    left, right = right, left
                first, last = math.floor(left), math.floor(right)
                if first == last or right == left:
                    inside = first + 1 - (left + right) / 2
                    change[first] = change.get(first, 0.0) + share * inside
                    change[first + 1] = change.get(first + 1, 0.0) + share * (1 - inside)
                    continue
                # The line crosses several columns. "before" is the area to the left of a column.
                per, before = share / (right - left), 0.0
                for column in range(first, last + 1):
                    low, high = max(column, left), min(column + 1, right)
                    here = per * (high - low) * (column + 1 - (low + high) / 2) \
                        + per * max(0.0, low - left)
                    change[column] = change.get(column, 0.0) + here - before
                    before = here
                change[last + 1] = change.get(last + 1, 0.0) + share - before
        return rows

    def _spans(self, points):
        """(row, first column, end column, covered share) for everything that is covered."""
        for y, change in enumerate(self._coverage(points)):
            total, columns = 0.0, sorted(change)
            for i, column in enumerate(columns):
                total += change[column]
                share = min(1.0, abs(total))
                if share > 1 / 1024:
                    end = columns[i + 1] if i + 1 < len(columns) else column + 1
                    if max(0, column) < min(self.width, end):
                        yield y, max(0, column), min(self.width, end), 1.0 if share > 1 - 1 / 1024 else share

    def fill(self, points, colour, opacity=1.0):
        """Paint an outline. The colour is (r, g, b), or a function that gives it for a row."""
        for y, start, end, share in self._spans(points):
            rgb = colour(y) if callable(colour) else colour
            row = self.rows[y]
            if share * opacity == 1.0:
                row[4 * start:4 * end] = bytes((*rgb, 255)) * (end - start)
            else:
                for x in range(start, end):
                    self.blend(row, x, rgb, share * opacity)

    @staticmethod
    def blend(row, x, rgb, share):
        p = 4 * x
        under = row[p + 3] / 255 * (1 - share)
        total = share + under
        if total > 0:
            for k in range(3):
                row[p + k] = round((rgb[k] * share + row[p + k] * under) / total)
            row[p + 3] = round(255 * total)

    def cut(self, points):
        """Make the inside of an outline see-through."""
        for y, start, end, share in self._spans(points):
            row = self.rows[y]
            for x in range(start, end):
                row[4 * x + 3] = round(row[4 * x + 3] * (1 - share))

    def shadow(self, x, y, size, radius, blur, strength):
        """A soft black shadow of a rounded square. It is the same on the left and on the right."""
        middle, half = x + size / 2, size / 2
        for j in range(self.height):
            dy = abs(j + 0.5 - y - half) - half + radius
            row = self.rows[j]
            for i in range(math.ceil(self.width / 2)):
                dx = abs(i + 0.5 - middle) - half + radius
                distance = math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - radius
                if distance < -3 * blur:
                    break  # the plate covers everything from here to the middle
                alpha = round(255 * strength / 2 * math.erfc(distance / (blur * math.sqrt(2))))
                if alpha:
                    row[4 * i + 3] = row[4 * (self.width - 1 - i) + 3] = alpha

    def put(self, other):
        """Lay another picture of the same size on top."""
        for row, above in zip(self.rows, other.rows):
            if any(above[3::4]):
                for x in range(self.width):
                    if above[4 * x + 3]:
                        self.blend(row, x, above[4 * x:4 * x + 3], above[4 * x + 3] / 255)


def boat(picture, height, centre=None, mono=None):
    """Paint the boat: in its own colours, or in one colour with a gap between the sails."""
    x, y = centre or (picture.width / 2, picture.height / 2)
    small = max(picture.width, picture.height) <= SMALL
    shapes, scale = placed_boat(x, y, height, small)
    if mono is None:
        for colour, points in shapes:
            picture.fill(points, colour)
        return
    layer = Picture(picture.width, picture.height)
    (_, rear), (_, front), (_, hull) = shapes
    layer.fill(rear, mono)
    layer.cut(grown(front, max(MONO_GAP * scale, 0.6)))
    layer.fill(front, mono)
    layer.fill(hull, mono)
    picture.put(layer)


def plate(picture, x, y, size, radius):
    """The dark ocean plate, with a thin light edge that fades towards the bottom."""
    def shade(row, white=0.0):
        t = min(1.0, max(0.0, (row + 0.5 - y) / size))
        return tuple(round((a + (b - a) * t) * (1 - white) + 255 * white) for a, b in zip(PLATE_TOP, PLATE_BOTTOM))

    edge = 4 / 824 * size
    picture.fill(squircle(x, y, size, radius), lambda row: shade(row, 0.05 + 0.12 * (1 - (row + 0.5 - y) / size)))
    picture.fill(squircle(x + edge, y + edge, size - 2 * edge, radius - edge), shade)


# Every drawing is a function: pixels -> Picture.

def app(size):
    """Windows, Linux and the browser's own pages: only the boat, with a margin of 1/16."""
    picture = Picture(size, size)
    boat(picture, size * 7 / 8)
    return picture


def mac_app(size, mono=None):
    """Apple's grid: a plate of 824 on a canvas of 1024, and a shadow 12 lower and 28 wide."""
    k, picture = size / 1024, Picture(size, size)
    picture.shadow(100 * k, 112 * k, 824 * k, 185.4 * k, 14 * k, 0.5)
    plate(picture, 100 * k, 100 * k, 824 * k, 185.4 * k)
    boat(picture, 824 * k * (0.72 if size <= SMALL else 0.62), mono=mono)
    return picture


def private(size):
    """The one-colour boat on a plate, for private windows."""
    picture, margin = Picture(size, size), size / 32
    plate(picture, margin, margin, size - 2 * margin, (size - 2 * margin) * 0.225)
    boat(picture, size * (0.7 if size <= SMALL else 0.6), mono=WHITE)
    return picture


def sheet(picture, x, y, width, height):
    """A sheet of paper with a folded corner."""
    fold, line = width * 0.28, max(1.0, width * 0.02)
    points = [(x, y), (x + width - fold, y), (x + width, y + fold), (x + width, y + height), (x, y + height)]
    picture.fill(points, PAPER_EDGE)
    picture.fill([(x + line, y + line), (x + width - fold - line * 0.41, y + line), (x + width - line, y + fold + line * 0.41),
                  (x + width - line, y + height - line), (x + line, y + height - line)], PAPER)
    picture.fill([(x + width - fold, y), (x + width, y + fold), (x + width - fold, y + fold)], PAPER_FOLD)


def document(size):
    picture = Picture(size, size)
    height = size * 15 / 16
    width = round(height * 0.77)
    x = (size - width) // 2
    sheet(picture, x, (size - height) / 2, width, height)
    boat(picture, height * 0.56, (x + width / 2, size * 0.55))
    return picture


def _glyph(size, light, dark=()):
    """A simple sign on a dark rounded square, for the entries of the Windows task bar menu."""
    picture = Picture(size, size)
    plate(picture, 0, 0, size, size * 0.22)
    for shapes, colour in ((light, LIGHT), (dark, DARK)):
        for x0, y0, x1, y1, radius in shapes:
            picture.fill(rectangle(x0 * size, y0 * size, x1 * size, y1 * size, radius * size), colour)
    return picture


def plus(size):
    return _glyph(size, [(0.22, 0.44, 0.78, 0.56, 0.05), (0.44, 0.22, 0.56, 0.78, 0.05)])


def window(size):
    return _glyph(size, [(0.19, 0.25, 0.81, 0.75, 0.06)], [(0.25, 0.38, 0.75, 0.69, 0.02)])


def tile(width, height, mono=None):
    """The boat on the plain dark colour that the Windows start menu shows around it."""
    picture = Picture(width, height, DARK)
    boat(picture, min(width, height) * 0.5, mono=mono)
    return picture


# ------------------------------------------------------------- file formats

def png(rows):
    width = len(rows[0]) // 4

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, len(rows), 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows), 9))
            + chunk(b"IEND", b""))


def _bgr(row, channels):
    out = bytearray(len(row) // 4 * channels)
    for k, source in enumerate((2, 1, 0, 3)[:channels]):
        out[k::channels] = row[source::4]
    return bytes(out)


def bmp24(rows):
    width, height = len(rows[0]) // 4, len(rows)
    pad = b"\0" * (-3 * width % 4)
    body = b"".join(_bgr(r, 3) + pad for r in reversed(rows))
    return (struct.pack("<2sIHHI", b"BM", 54 + len(body), 0, 0, 54)
            + struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def _icon_dib(rows):
    """32-bit BMP data as used inside .ico: doubled height, no file header, plus a 1-bit mask."""
    size = len(rows)
    pixels = b"".join(_bgr(r, 4) for r in reversed(rows))
    stride, mask = (size + 31) // 32 * 4, bytearray()
    for row in reversed(rows):
        bits = 0
        for i in range(size):
            bits = bits << 1 | (row[4 * i + 3] == 0)
        mask += (bits << (stride * 8 - size)).to_bytes(stride, "big")
    return (struct.pack("<IiiHHIIiiII", 40, size, 2 * size, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0)
            + pixels + bytes(mask))


def ico(images):
    """Windows icon. 256 px is stored as PNG and smaller sizes as BMP, like Firefox's own files."""
    entries, blobs, offset = b"", b"", 6 + 16 * len(images)
    for rows in images:
        size = len(rows)
        blob = png(rows) if size >= 256 else _icon_dib(rows)
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        blobs += blob
        offset += len(blob)
    return struct.pack("<HHH", 0, 1, len(images)) + entries + blobs


def _pack_channel(data):
    """Apple's run-length encoding for small icons: 0..127 = literal run, 128..255 = repeat."""
    out, literal, i = bytearray(), bytearray(), 0

    def flush():
        for start in range(0, len(literal), 128):
            part = literal[start:start + 128]
            out.append(len(part) - 1)
            out.extend(part)
        literal.clear()
    while i < len(data):
        run = 1
        while run < 130 and i + run < len(data) and data[i + run] == data[i]:
            run += 1
        if run >= 3:
            flush()
            out.extend((run + 125, data[i]))
        else:
            literal.extend(data[i:i + run])
        i += run
    flush()
    return bytes(out)


# Type codes of a macOS .icns: (code, pixels). ic11 to ic14 and ic10 are the Retina ("@2x") sizes.
ICNS_PNG = (("ic07", 128), ("ic08", 256), ("ic09", 512), ("ic10", 1024),
            ("ic11", 32), ("ic12", 64), ("ic13", 256), ("ic14", 512))
ICNS_RAW = (("s8mk", "is32", 16), ("l8mk", "il32", 32))


def icns(draw):
    """macOS icon. The sizes and encodings are those of the document.icns that Firefox ships."""
    chunks, encoded = [], {}
    for mask_code, colour_code, size in ICNS_RAW:
        pixels = b"".join(draw(size))
        chunks.append((mask_code, pixels[3::4]))
        chunks.append((colour_code, b"".join(_pack_channel(pixels[k::4]) for k in range(3))))
    for code, size in ICNS_PNG:
        if size not in encoded:
            encoded[size] = png(draw(size))
        chunks.append((code, encoded[size]))
    body = b"".join(code.encode() + struct.pack(">I", len(data) + 8) + data for code, data in chunks)
    return b"icns" + struct.pack(">I", len(body) + 8) + body


SVG_HEAD = ('<!-- This Source Code Form is subject to the terms of the Mozilla Public\n'
            '   - License, v. 2.0. If a copy of the MPL was not distributed with this\n'
            '   - file, You can obtain one at http://mozilla.org/MPL/2.0/. -->\n')


def _hex(rgb):
    return "#%02x%02x%02x" % rgb


def svg_boat(centre_x, centre_y, height, colour="own", small=False):
    """The boat as part of an SVG drawing: in its own colours, in one colour with a gap between the
    sails ("gap"), or as a plain silhouette for very small signs ("solid")."""
    _, (left, top, width, full) = boat_shapes()
    drop = SMALL_DROP if small else 0
    scale = height / (full + drop)
    move = f"translate({centre_x - scale * (left + width / 2):.4f} {centre_y - scale * (top + (full + drop) / 2):.4f}) scale({scale:.6f})"
    (rear, front, hull), down = boat_paths(), f' transform="translate(0 {drop})"' if drop else ""
    if colour != "gap":
        shapes = "".join("<path" + (f' fill="{own.lower()}"' if colour == "own" else "")
                         + f' d="{path}"{down if path == hull[1] else ""}/>' for own, path in (rear, front, hull))
        return f'<g transform="{move}">{shapes}</g>'
    gap = 2 * max(MONO_GAP, 0.6 / scale)
    return (f'<g transform="{move}"><mask id="gap" maskUnits="userSpaceOnUse" x="-50" y="-50" width="700" height="950">'
            f'<path fill="#fff" d="M-50-50h700v950h-700z"/><path d="{front[1]}" stroke="#000" stroke-width="{gap:.2f}" '
            f'stroke-linejoin="round"/></mask><path mask="url(#gap)" d="{rear[1]}"/><path d="{front[1]}"/>'
            f'<path d="{hull[1]}"{down}/></g>')


def svg(width, height, body, extra=""):
    return (SVG_HEAD + f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}"{extra}>{body}</svg>\n').encode()


# ------------------------------------------------------------- output tables

PNG_FILES = {
    **{f"default{n}.png": ("app", n, n) for n in (16, 22, 24, 32, 48, 64, 128, 256)},
    "VisualElements_70.png": ("tile", 142, 142),
    "VisualElements_150.png": ("tile", 300, 300),
    "PrivateBrowsing_70.png": ("private_tile", 142, 142),
    "PrivateBrowsing_150.png": ("private_tile", 300, 300),
    "background.png": ("plain", 1440, 880),
    "content/about.png": ("tile", 300, 236),
    "content/about-logo.png": ("app", 192, 192),
    "content/about-logo@2x.png": ("app", 384, 384),
    "content/about-logo-private.png": ("private", 192, 192),
    "content/about-logo-private@2x.png": ("private", 384, 384),
    "msix/Assets/Document44x44.png": ("document", 44, 44),
    "msix/Assets/LargeTile.scale-200.png": ("tile", 620, 620),
    "msix/Assets/MedTile.scale-200.png": ("tile", 300, 300),
    "msix/Assets/SmallTile.scale-200.png": ("tile", 142, 142),
    "msix/Assets/Square150x150Logo.scale-200.png": ("tile", 300, 300),
    "msix/Assets/Square44x44Logo.altform-lightunplated_targetsize-256.png": ("app", 256, 256),
    "msix/Assets/Square44x44Logo.altform-unplated_targetsize-256.png": ("app", 256, 256),
    "msix/Assets/Square44x44Logo.targetsize-256.png": ("app", 256, 256),
    "msix/Assets/Square44x44Logo.scale-200.png": ("app", 88, 88),
    "msix/Assets/StoreLogo.scale-200.png": ("app", 100, 100),
    "msix/Assets/Wide310x150Logo.scale-200.png": ("tile", 620, 300),
}
# The sizes that Windows asks for at display scales from 100 % to 300 %. Firefox's files have fewer.
WINDOWS_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 256)
ICO_FILES = {  # name: (drawing, sizes, sizes in Firefox's file)
    "firefox.ico": ("app", WINDOWS_SIZES, (16, 32, 48, 256)),
    "firefox64.ico": ("app", (16, 32, 48, 64), (16, 32, 48, 64)),
    "document.ico": ("document", WINDOWS_SIZES, (16, 32, 48, 256)),
    "document_pdf.ico": ("document", WINDOWS_SIZES, (256,)),
    "newtab.ico": ("plus", (16, 20, 24, 32), (16, 32)),
    "newwindow.ico": ("window", (16, 20, 24, 32), (16, 32)),
    "pbmode.ico": ("private", WINDOWS_SIZES, (16, 32, 48, 256)),
}
ICNS_FILES = {"firefox.icns": "mac_app", "document.icns": "document", "disk.icns": "mac_app"}
BMP_FILES = {"wizHeader.bmp": (150, 57), "wizHeaderRTL.bmp": (150, 57), "wizWatermark.bmp": (164, 314)}
SQUARE = {"app": app, "mac_app": mac_app, "private": private, "document": document, "plus": plus, "window": window}


def svg_files():
    paper = (f'<path fill="{_hex(PAPER_EDGE)}" d="M71 16h267l104 104v376H71z"/><path fill="{_hex(PAPER)}" d="M79 24h256l99 99v365H79z"/>'
             f'<path fill="{_hex(PAPER_FOLD)}" d="m338 16 104 104H338z"/>')
    return {"content/about-logo.svg": svg(512, 512, svg_boat(256, 256, 448)),
            "content/document_pdf.svg": svg(512, 512, paper + svg_boat(256.5, 282, 269))}


SVG_FILES = ("content/about-logo.svg", "content/document_pdf.svg")


def output_names():
    return sorted([*PNG_FILES, *ICO_FILES, *ICNS_FILES, *BMP_FILES, *SVG_FILES])


@functools.lru_cache(maxsize=1)
def build():
    """Draw everything once. Returns {relative path: file contents}."""
    drawn = {}

    def draw(kind, size):
        if (kind, size) not in drawn:
            drawn[kind, size] = SQUARE[kind](size).rows
        return drawn[kind, size]

    def picture(kind, width, height):
        if kind in SQUARE:
            return draw(kind, width)
        if kind == "plain":
            return Picture(width, height, DARK).rows
        return tile(width, height, WHITE if kind == "private_tile" else None).rows

    files = {}
    for name, (kind, width, height) in PNG_FILES.items():
        files[name] = png(picture(kind, width, height))
    for name, (kind, sizes, _) in ICO_FILES.items():
        files[name] = ico([draw(kind, size) for size in sizes])
    for name, kind in ICNS_FILES.items():
        files[name] = icns(functools.partial(draw, kind))
    for name, (width, height) in BMP_FILES.items():
        files[name] = bmp24(picture("tile", width, height))
    return {**files, **svg_files()}


def generate(branding_dir):
    """Write every icon. Returns the relative paths, sorted."""
    check_upstream(branding_dir)
    files = build()
    for name in sorted(files):
        path = os.path.join(branding_dir, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(files[name])
    return sorted(files)


# ------------------------------------------------ comparison with upstream
# Artwork that Brizo does not ship: Assets.car is a compiled macOS icon catalogue (dropped from the
# bundle by apply-branding.py), and bgstub.jpg belongs to the 32-bit stub installer.
NOT_SHIPPED = {"Assets.car", "stubinstaller/bgstub.jpg"}
IMAGE_TYPES = (".png", ".ico", ".icns", ".bmp", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".car", ".tiff")


def dimensions(name, data):
    """Sizes stored in an image file: (w, h) for PNG and BMP, a sorted list of widths for ICO."""
    if name.endswith(".png"):
        return struct.unpack(">II", data[16:24])
    if name.endswith(".bmp"):
        return struct.unpack("<ii", data[18:26])
    if name.endswith(".ico"):
        count = struct.unpack("<HHH", data[:6])[2]
        return sorted(data[6 + 16 * i] or 256 for i in range(count))
    return None


def check_upstream(branding_dir):
    known, problems = set(output_names()) | NOT_SHIPPED, []
    for folder, _, names in os.walk(branding_dir):
        for base in names:
            path = os.path.join(folder, base)
            name = os.path.relpath(path, branding_dir).replace(os.sep, "/")
            if not base.lower().endswith(IMAGE_TYPES):
                continue
            if name not in known:
                problems.append(f"{name}: upstream picture without a Brizo replacement")
                continue
            expected = None
            if name in PNG_FILES:
                expected = PNG_FILES[name][1:]
            elif name in BMP_FILES:
                expected = BMP_FILES[name]
            elif name in ICO_FILES:
                expected = sorted(ICO_FILES[name][2])
            if expected is not None:
                with open(path, "rb") as f:
                    found = dimensions(name, f.read())
                if found != expected:
                    problems.append(f"{name}: upstream has {found}, the generator expects {expected}")
    if problems:
        raise SystemExit("::error::Firefox's branding files changed:\n  " + "\n  ".join(sorted(problems)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
    for written in generate(sys.argv[1]):
        print(written)
