#!/usr/bin/env python3
"""Draw Brizo's neutral placeholder app icons. Python standard library only.

    generate_placeholder_icons.py <branding-dir>

Builds need icons before the provenance of the sailboat mark is settled
(docs/BRAND_PROVENANCE.md), so they carry a plain geometric placeholder instead: three nested
diamonds on a dark rounded square. It is not a logo, and it is not derived from the sailboat.

The three palette colours and the dark surface colour come from docs/BRAND_GUIDELINES.md; no
other colour is used. Every size is drawn from the same formulas (signed distances with
anti-aliasing), so two runs give identical bytes. Nothing here is committed: the files are
written into the unpacked Firefox source at build time.

If a file already exists in <branding-dir> (Firefox's own artwork), its dimensions must match
the tables below. A picture that the tables do not know is an error, so that upstream artwork
can never slip into a Brizo build after a Firefox update.
"""
import functools
import math
import os
import struct
import sys
import zlib
from array import array

LIGHT = (0x6F, 0xBC, 0xEB)
PRIMARY = (0x16, 0x84, 0xD1)
DEEP = (0x17, 0x4E, 0xA4)
DARK = (0x0B, 0x12, 0x20)

# ------------------------------------------------------------------- shapes
# A shape is a function (x, y) -> signed distance, on a canvas that runs from -1 to 1. All shapes
# are convex and mirror-symmetric in both axes. The renderer relies on that.


def box(half_w, half_h, radius):
    def distance(x, y):
        dx, dy = abs(x) - half_w + radius, abs(y) - half_h + radius
        return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - radius
    return distance


def diamond(half_side, radius):
    square, turn = box(half_side, half_side, radius), math.sqrt(0.5)
    return lambda x, y: square((x + y) * turn, (x - y) * turn)


def everything(_x, _y):
    return -10.0


def nested_diamonds(size, scale=1.0):
    """The placeholder symbol: ring, ring, solid. Below 28 px the dark gaps would only blur."""
    s = scale
    if size * scale < 28:
        return [(DEEP, diamond(0.52 * s, 0.08 * s)), (PRIMARY, diamond(0.35 * s, 0.05 * s)),
                (LIGHT, diamond(0.18 * s, 0.02 * s))]
    return [(DEEP, diamond(0.50 * s, 0.08 * s)), (DARK, diamond(0.375 * s, 0.05 * s)),
            (PRIMARY, diamond(0.325 * s, 0.045 * s)), (DARK, diamond(0.205 * s, 0.03 * s)),
            (LIGHT, diamond(0.155 * s, 0.025 * s))]


def hollow_diamonds(size, scale=1.0):
    """Variant for private windows: outlines only."""
    s, thin = scale, 0.055 if size * scale >= 28 else 0.09
    return [(LIGHT, diamond(0.50 * s, 0.08 * s)), (DARK, diamond((0.50 - thin) * s, 0.05 * s)),
            (PRIMARY, diamond(0.26 * s, 0.04 * s)), (DARK, diamond((0.26 - thin) * s, 0.02 * s))]


def app(size, margin=0.0):
    edge = 1.0 - margin
    return [(DARK, box(edge, edge, 0.44 * edge))] + nested_diamonds(size, edge)


def private(size):
    return [(DARK, box(1.0, 1.0, 0.44))] + hollow_diamonds(size)


def document(size):
    return [(PRIMARY, box(0.74, 0.96, 0.12)), (DARK, box(0.67, 0.89, 0.07))] + nested_diamonds(size, 0.82)


def plus(_size):
    return [(DARK, box(1.0, 1.0, 0.44)), (LIGHT, box(0.55, 0.125, 0.05)), (LIGHT, box(0.125, 0.55, 0.05))]


def window(_size):
    return [(DARK, box(1.0, 1.0, 0.44)), (LIGHT, box(0.625, 0.5, 0.1)), (DARK, box(0.5, 0.375, 0.04))]


def solid(symbol, scale):
    """The symbol on an opaque dark square, to be pasted into a larger dark picture."""
    return lambda size: [(DARK, everything)] + symbol(size, scale)


# ----------------------------------------------------------------- renderer

def render(size, layers):
    """Draw layers on a size x size canvas. Returns rows of RGBA bytes."""
    half, scale = (size + 1) // 2, size / 2
    top = []
    for j in range(half):
        y = (2 * j + 1) / size - 1
        row = bytearray(4 * half)
        for (r, g, b), distance in layers:
            def coverage(i):
                return 0.5 - distance((2 * i + 1) / size - 1, y) * scale
            # Coverage only grows towards the centre line, so both limits can be searched for.
            start = _first(half, lambda i: coverage(i) > 0)
            full = _first(half, lambda i: coverage(i) >= 1)
            for i in range(start, full):
                a, p = coverage(i), 4 * i
                under = row[p + 3] / 255 * (1 - a)
                total = a + under
                for k, colour in enumerate((r, g, b)):
                    row[p + k] = round((colour * a + row[p + k] * under) / total)
                row[p + 3] = round(255 * total)
            row[4 * full:] = bytes((r, g, b, 255)) * (half - full)
        left = array("I", bytes(row))
        top.append((left + left[:size // 2][::-1]).tobytes())
    return top + top[:size // 2][::-1]


def _first(n, test):
    low, high = 0, n
    while low < high:
        middle = (low + high) // 2
        if test(middle):
            high = middle
        else:
            low = middle + 1
    return low


def paste_centred(width, height, tile):
    """A dark picture with an opaque tile (rows from render) in its centre."""
    size = len(tile)
    left, above = (width - size) // 2, (height - size) // 2
    dark = bytes((*DARK, 255))
    plain = dark * width
    rows = [plain] * above
    rows += [dark * left + row + dark * (width - size - left) for row in tile]
    return rows + [plain] * (height - size - above)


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


def _hex(rgb):
    return "#%02x%02x%02x" % rgb


SVG_HEAD = ('<!-- This Source Code Form is subject to the terms of the Mozilla Public\n'
            '   - License, v. 2.0. If a copy of the MPL was not distributed with this\n'
            '   - file, You can obtain one at http://mozilla.org/MPL/2.0/. -->\n')


def _svg_diamond(rgb, half_side, radius):
    h, r = 256 * half_side, 256 * radius
    return (f'<rect x="{256 - h:g}" y="{256 - h:g}" width="{2 * h:g}" height="{2 * h:g}" rx="{r:g}" '
            f'fill="{_hex(rgb)}" transform="rotate(45 256 256)"/>')


def svg(frame, scale=1.0, width=512, height=512):
    parts = ((DEEP, 0.50, 0.08), (DARK, 0.375, 0.05), (PRIMARY, 0.325, 0.045), (DARK, 0.205, 0.03),
             (LIGHT, 0.155, 0.025))
    shapes = [frame] * bool(frame) + [_svg_diamond(rgb, h * scale, r * scale) for rgb, h, r in parts]
    return (SVG_HEAD + f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 512 512">\n  '
            + "\n  ".join(shapes) + "\n</svg>\n").encode()


def glyph(width, height, shape):
    """One-colour drawing. The page that shows it chooses the colour."""
    return (SVG_HEAD + f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" fill="context-fill" fill-opacity="context-fill-opacity">{shape}</svg>\n').encode()


# ------------------------------------------------------------- output tables
MAC_MARGIN = 100 / 512  # Apple's icon grid: an 824 px shape on a 1024 px canvas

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
ICO_FILES = {
    "firefox.ico": ("app", (16, 32, 48, 256)),
    "firefox64.ico": ("app", (16, 32, 48, 64)),
    "document.ico": ("document", (16, 32, 48, 256)),
    "document_pdf.ico": ("document", (256,)),
    "newtab.ico": ("plus", (16, 32)),
    "newwindow.ico": ("window", (16, 32)),
    "pbmode.ico": ("private", (16, 32, 48, 256)),
}
ICNS_FILES = {"firefox.icns": "mac_app", "document.icns": "document", "disk.icns": "mac_app"}
BMP_FILES = {"wizHeader.bmp": (150, 57), "wizHeaderRTL.bmp": (150, 57), "wizWatermark.bmp": (164, 314)}
SVG_FILES = {
    "content/about-logo.svg": svg(f'<rect width="512" height="512" rx="112.64" fill="{_hex(DARK)}"/>'),
    "content/document_pdf.svg": svg(
        f'<rect x="66.56" y="10.24" width="378.88" height="491.52" rx="30.72" fill="{_hex(PRIMARY)}"/>'
        f'<rect x="84.48" y="28.16" width="343.04" height="455.68" rx="17.92" fill="{_hex(DARK)}"/>', 0.82),
}
# Firefox's logo and mascot in the browser's own pages, outside the branding folder. The mascot is
# still in some less common places, such as the profile and import panels.
INTERFACE_FILES = {
    # "About Brizo" and other entries in Settings.
    "browser/themes/shared/sidebar/firefox.svg": glyph(
        16, 16, '<path fill-rule="evenodd" d="M8 .8 15.2 8 8 15.2.8 8zM8 3 3 8l5 5 5-5zm0 2.4L10.6 8 8 10.6 5.4 8z"/>'),
    # "Brizo Home" in Settings.
    "browser/themes/shared/icons/window-firefox.svg": glyph(
        16, 14, '<path fill-rule="evenodd" d="M2 0h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V2a2 2 0 0 1 2-2z'
                'm-.7 4v8c0 .4.3.7.7.7h12c.4 0 .7-.3.7-.7V4zM8 5.4l3 3-3 3-3-3z"/>'),
    # Background of the private browsing page, now empty.
    "browser/themes/shared/privatebrowsing/fox-tail.svg": glyph(16, 16, ""),
    # Firefox's fox in Settings and on message pages.
    **{f"toolkit/themes/shared/illustrations/kit-{name}.svg":
       svg("", 0.8, width, height)
       for name, width, height in (("concerned", 50, 40), ("happy", 50, 40), ("confetti", 80, 60),
                                   ("holding-lock", 80, 100), ("in-circle", 120, 120), ("sympathetic", 250, 250))},
}
SQUARE = {
    "app": app,
    "mac_app": lambda size: app(size, MAC_MARGIN),
    "private": private,
    "document": document,
    "plus": plus,
    "window": window,
}


def output_names():
    return sorted([*PNG_FILES, *ICO_FILES, *ICNS_FILES, *BMP_FILES, *SVG_FILES])


@functools.lru_cache(maxsize=1)
def build():
    """Draw everything once. Returns {relative path: file contents}."""
    drawn = {}

    def draw(kind, size):
        if (kind, size) not in drawn:
            drawn[kind, size] = render(size, SQUARE[kind](size))
        return drawn[kind, size]

    def picture(kind, width, height):
        if kind in SQUARE:
            return draw(kind, width)
        if kind == "plain":
            return paste_centred(width, height, [])
        symbol = hollow_diamonds if kind == "private_tile" else nested_diamonds
        size = min(width, height)
        return paste_centred(width, height, render(size, solid(symbol, 0.8)(size)))

    files = {}
    for name, (kind, width, height) in PNG_FILES.items():
        files[name] = png(picture(kind, width, height))
    for name, (kind, sizes) in ICO_FILES.items():
        files[name] = ico([draw(kind, size) for size in sizes])
    for name, kind in ICNS_FILES.items():
        files[name] = icns(functools.partial(draw, kind))
    for name, (width, height) in BMP_FILES.items():
        files[name] = bmp24(picture("tile", width, height))
    return {**files, **SVG_FILES}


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
                expected = sorted(ICO_FILES[name][1])
            if expected is not None:
                with open(path, "rb") as f:
                    found = dimensions(name, f.read())
                if found != expected:
                    problems.append(f"{name}: upstream has {found}, the generator makes {expected}")
    if problems:
        raise SystemExit("::error::Firefox's branding files changed:\n  " + "\n  ".join(sorted(problems)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
    for written in generate(sys.argv[1]):
        print(written)
