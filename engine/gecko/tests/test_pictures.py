import colorsys
import os
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

import mock_firefox as mock
import brizo_pictures as pictures
import generate_icons as icons
from test_icons import decode_png, pixels

ab = mock.load_script("apply-branding")
SVG = "{http://www.w3.org/2000/svg}"


class Pictures(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        mock.create_pictures(self.root)
        self.before = mock.contents(self.root)
        self.count = pictures.apply(ab.Tree(self.root, {}))
        self.after = mock.contents(self.root)

    def test_every_picture_changes(self):
        self.assertEqual(self.count, len(self.before))
        self.assertEqual([name for name in self.before if self.before[name] == self.after[name]], [])

    def test_sizes_stay(self):
        def size(data):
            area = ET.fromstring(data)
            return [area.get(key) for key in ("width", "height")] + [area.get("viewBox") or f"0 0 {area.get('width')} {area.get('height')}"]
        for name in self.before:
            if name.endswith(".svg"):
                self.assertEqual(size(self.after[name]), size(self.before[name]), name)
        for name, expected in pictures.SCENE_PNG.items():
            self.assertEqual(decode_png(self.after[name])[:2], expected)

    def test_the_boat_is_not_redrawn(self):
        approved = [(colour.lower(), path) for colour, path in icons.boat_paths()]
        for name in pictures.BOAT + pictures.SCENE:
            found = [(p.get("fill"), p.get("d")) for p in ET.fromstring(self.after[name]).iter(SVG + "path")]
            self.assertEqual(found[:3], approved, name)
            self.assertEqual(len(found), 5 if name in pictures.SCENE else 3, name)
        for name in pictures.SIGNS:
            found = {p.get("d") for p in ET.fromstring(self.after[name]).iter(SVG + "path")}
            self.assertLessEqual({path for _, path in approved}, found, name)

    def test_nothing_is_cut_off(self):
        for width, height in ((220, 156), (65, 76), (1595, 887), (329, 162), (61, 103)):
            (x, y, size), waves = pictures.scene(width, height)
            wide = size * icons.boat_shapes()[1][2] / icons.boat_shapes()[1][3]
            self.assertGreaterEqual(min(x - wide / 2, y - size / 2, width - x - wide / 2), 0)
            for path, _, _ in waves:
                for px, py in icons.outline(path):
                    self.assertTrue(0 <= px <= width and 0 <= py <= height, (width, height, px, py))

    def test_recoloured_pictures_have_no_purple_or_orange(self):
        for name in pictures.RECOLOURED:
            for colour in re.findall(rb"#([0-9a-fA-F]{6})", self.after[name]):
                red, green, blue = bytes.fromhex(colour.decode())
                hue, _, _ = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)
                self.assertTrue(195 <= hue * 360 <= 225 or max(red, green, blue) - min(red, green, blue) < 8, (name, colour))
            self.assertIn(b"#fff", self.after[name])

    def test_colours_keep_their_lightness(self):
        self.assertEqual(pictures.ocean("#174ea4"), "#174ea4")  # already Brizo's
        self.assertEqual(pictures.ocean("#808080"), "#808080")
        dark, light = pictures.ocean("#4a1f8c"), pictures.ocean("#c9a7ff")
        self.assertLess(int(dark[1:3], 16), int(light[1:3], 16))
        self.assertEqual(pictures.recolour('<g fill="url(#abcdef)"/><use href="#fade99"/><path fill="#f00"/>'),
                         '<g fill="url(#abcdef)"/><use href="#fade99"/><path fill="%s"/>' % pictures.ocean("#ff0000"))

    def test_private_windows_have_a_mask_without_ears(self):
        mask = "M1 1h18v9H1z M4 4h3v3H4z M12 4h3v3h-3z"
        for name in pictures.MASKS:
            self.assertIn(f'd="{mask}"', self.after[name].decode(), name)
        self.assertNotIn(b"#8000D7", self.after[pictures.MASK])

    def test_no_stars_for_ai(self):
        for name in pictures.STARS:
            text = self.after[name].decode()
            self.assertNotIn("M2 7l5-5 5 5-5 5z" if name not in (*pictures.WITHOUT_STAR, *pictures.GRID) else "l1 1z", text, name)
        for name in pictures.CONTROLS:
            self.assertIn(f'd="{pictures.controls()}"', self.after[name].decode())
        for name in pictures.WITHOUT_STAR:  # the rest of the picture stays
            self.assertIn(b'<path fill-rule="evenodd" d="M8 0h9z"/>', self.after[name])
        for name, (_, square, right) in pictures.GRID.items():
            found = re.findall(f'<path (transform="translate\\({right}\\)" )?fill-rule="evenodd" d="{square}h4z"/>', self.after[name].decode())
            self.assertEqual([bool(moved) for moved in found], [False, True], name)
        boat = {path for _, path in icons.boat_paths()}
        for name in pictures.AVATARS:
            self.assertLessEqual(boat, {p.get("d") for p in ET.fromstring(self.after[name]).iter(SVG + "path")}, name)

    def test_the_sliders(self):
        """Three round knobs at different heights, whole, inside the grid of 16 and with room between them."""
        knobs = re.findall(r"M([\d.]+) ([\d.]+)a2\.25 2\.25 0 0 1 0 4\.5a", pictures.controls())
        middle = [(float(x), float(y) + 2.25) for x, y in knobs]
        self.assertEqual(len(middle), 3)
        self.assertEqual(len({y for _, y in middle}), 3)
        self.assertGreaterEqual(min(min(x, 16 - x) for x, _ in middle), 2.25)
        self.assertGreater(min(b[0] - a[0] for a, b in zip(middle, middle[1:])), 4.5)
        self.assertTrue(all(1.75 + 2.25 < y < 14.25 - 2.25 for _, y in middle))

    def test_stops_when_firefox_changed(self):
        def fails(name, data, reason):
            tree = os.path.join(self.root, "again")
            mock.create_pictures(tree)
            if data is None:
                os.unlink(os.path.join(tree, *name.split("/")))
            else:
                mock.write(tree, name, data)
            with self.assertRaisesRegex((pictures.PictureError, OSError, ab.OverlayError), reason):
                pictures.apply(ab.Tree(tree, {}))
            shutil.rmtree(tree)
        fails(pictures.BOAT[0], None, re.escape(pictures.BOAT[0].split("/")[-1]))
        fails(pictures.SCENE[0], "<svg/>", "no usable size")
        fails(pictures.MASK, "<svg/>", "changed this picture")
        fails(pictures.RECOLOURED[0], '<svg width="1" height="1"/>', "nothing to recolour")
        fails(next(iter(pictures.SCENE_PNG)), self.before[list(pictures.SCENE_PNG)[1]], "changed the size")
        fails(next(iter(pictures.WITHOUT_STAR)), '<svg width="1" height="1"><path d="M0 0z"/></svg>', "changed this picture")
        fails(next(iter(pictures.GRID)), '<svg width="1" height="1"/>', "no shapes")
        fails(pictures.SKIN + "icons/new-sparkles.svg", "<svg/>", "a new picture with a star")

    def test_raster_and_vector_pictures_show_the_same_boat(self):
        name, (width, height) = next(iter(pictures.SCENE_PNG.items()))
        colours = {p[:3] for p in pixels(decode_png(self.after[name])[2]) if p[3] == 255}
        self.assertLessEqual({icons.LIGHT, icons.PRIMARY, icons.DEEP}, colours)


if __name__ == "__main__":
    unittest.main()
