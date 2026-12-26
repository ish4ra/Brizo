"""Brizo's colours: ocean blue and slate only, readable, and really used by the browser."""
import json
import os
import re
import shutil
import tempfile
import unittest

import mock_firefox as mock
import brizo_theme as theme

ab = mock.load_script("apply-branding")


def rgb(text):
    """(red, green, blue, alpha) of #rgb, #rrggbb or rgba(r, g, b, a)."""
    text = text.strip()
    if text.startswith("#"):
        digits = text[1:] if len(text) == 7 else "".join(c * 2 for c in text[1:])
        return (*(int(digits[i:i + 2], 16) for i in (0, 2, 4)), 1.0)
    red, green, blue, alpha = re.fullmatch(r"rgba\(([\d.]+), ([\d.]+), ([\d.]+), ([\d.]+)\)", text).groups()
    return int(red), int(green), int(blue), float(alpha)


def over(top, bottom):
    return (*(top[i] * top[3] + bottom[i] * (1 - top[3]) for i in range(3)), 1.0)


def contrast(a, b):
    """The contrast ratio of WCAG 2, from 1 to 21."""
    def light(colour):
        parts = [c / 255 / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in colour[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class Palette:
    """The tokens of tokens.css with their final values for one mode."""
    # Roles of Firefox 161 (tokens-shared.css, layer tokens-foundation-nova) that use the steps.
    ROLES = {
        "--color-white": "#ffffff",
        "--text-color": "light-dark(var(--color-violet-desaturated-90), var(--color-violet-desaturated-0))",
        "--color-accent-primary": "light-dark(var(--color-violet-50), var(--color-violet-30))",
        "--color-accent-primary-hover": "light-dark(var(--color-violet-60), var(--color-violet-20))",
        "--color-accent-primary-active": "light-dark(var(--color-violet-70), var(--color-violet-10))",
        "--button-text-color-primary": "light-dark(var(--color-white), var(--color-gray-70))",
        "--button-text-color": "light-dark(var(--color-violet-90), var(--color-gray-0))",
        "--border-color-interactive": "light-dark(var(--color-gray-45), var(--color-gray-40))",
    }

    def __init__(self, dark):
        css = re.sub(r"/\*.*?\*/", "", theme.read("tokens.css"), flags=re.S)
        self.dark = dark
        self.own = dict(re.findall(r"^\s*(--[\w-]+): (.*?);", css, re.M))
        self.all = {**self.ROLES, **self.own}

    def value(self, text):
        text = text.strip()
        if text in ("transparent", "image(transparent)"):
            return 0, 0, 0, 0.0
        if text.startswith("light-dark("):
            light, dark = re.fullmatch(r"light-dark\((.+?), ((?:var|rgba)\(.+?\)|#\w+)\)", text).groups()
            return self.value(dark if self.dark else light)
        if text.startswith("var("):
            return self[text[4:-1]]
        return rgb(text)

    def __getitem__(self, name):
        return self.value(self.all[name])

    def on(self, *layers):
        """The visible colour of see-through layers on a solid one: on("--solid", "--tint", …)."""
        colour = self[layers[0]]
        for name in layers[1:]:
            colour = over(self[name], colour)
        return colour


class Colours(unittest.TestCase):
    def setUp(self):
        self.modes = {"light": Palette(False), "dark": Palette(True)}

    def test_only_ocean_blue_and_slate(self):
        for mode, palette in self.modes.items():
            for name in palette.own:
                red, green, blue, alpha = palette[name]
                self.assertTrue(alpha == 0 or theme.in_palette(red, green, blue), f"{mode} {name}")
        for name, colour in json.loads(theme.read("private-window.json")).items():
            if colour != "transparent":
                self.assertTrue(theme.in_palette(*rgb(colour)[:3]) or name.endswith("_error"), name)

    def test_what_counts_as_a_brizo_colour(self):
        for good in ("#6fbceb", "#1684d1", "#174ea4", "#0b1220", "#ffffff", "#000000", "#808080"):
            self.assertTrue(theme.in_palette(*rgb(good)[:3]), good)
        # Firefox's lavender, violet and orange, and the brown and purple of the first test build.
        for bad in ("#b592ff", "#764edd", "#7338e2", "#ff9565", "#ffbd4f", "#3e315f", "#701c07", "#2b2a33", "#ff4aa2"):
            self.assertFalse(theme.in_palette(*rgb(bad)[:3]), bad)

    def test_the_brand_colours_are_the_accents(self):
        for step, colour in ((30, "#6fbceb"), (40, "#1684d1"), (50, "#174ea4")):
            self.assertEqual(self.modes["dark"].own[f"--color-violet-{step}"], colour)
        self.assertEqual(self.modes["dark"]["--color-accent-primary"], rgb("#6fbceb"))
        self.assertEqual(self.modes["light"]["--color-accent-primary"], rgb("#174ea4"))

    def test_steps_go_from_light_to_dark(self):
        own = self.modes["dark"].own
        for family in ("violet", "violet-desaturated", "gray"):
            steps = sorted((int(m.group(1)), name) for name in own if (m := re.fullmatch(rf"--color-{family}-(\d+)", name)))
            lightness = [contrast(rgb(own[name]), rgb("#000000")) for step, name in steps if step < 100]
            self.assertEqual(lightness, sorted(lightness, reverse=True), family)
            self.assertGreater(len(steps), 9)

    def test_text_is_readable(self):
        for mode, p in self.modes.items():
            box, frame = p["--background-color-box"], p["--toolbox-background-color"]
            field = p.on("--toolbox-background-color", "--toolbar-field-background-color")
            for name, front, back, least in (
                    ("text in a panel", p["--text-color"], box, 12),
                    ("text on the window frame", p["--text-color"], frame, 12),
                    ("text on the frame of a window in the background", p["--text-color"],
                     p["--toolbox-background-color-inactive"], 12),
                    ("text in the address bar", p["--text-color"], field, 12),
                    ("text in the sidebar", p["--sidebar-text-color"], p["--sidebar-background-color"], 12),
                    ("secondary text of a suggestion", p["--urlbarview-text-color-secondary"], box, 4.5),
                    ("secondary text of the selected suggestion", p["--urlbarview-text-color-secondary"],
                     p.on("--background-color-box", "--urlbarview-background-color-selected"), 4.5),
                    ("text of a pressed button", p["--button-text-color"],
                     p.on("--background-color-box", "--button-background-color-active"), 7),
                    ("link", p["--color-accent-primary"], box, 4.5),
                    ("link on the window frame", p["--color-accent-primary"], frame, 4.5),
                    *((f"main button{state}", p["--button-text-color-primary"], p["--color-accent-primary" + state], 4.5)
                      for state in ("", "-hover", "-active"))):
                with self.subTest(mode=mode, pair=name):
                    self.assertGreaterEqual(round(contrast(front, back), 2), least)

    def test_controls_can_be_told_apart(self):
        """WCAG asks for 3:1 for focus rings, the edges of input fields, and icons."""
        for mode, p in self.modes.items():
            for back in ("--background-color-box", "--toolbox-background-color"):
                for front in ("--color-accent-primary", "--border-color-interactive"):
                    with self.subTest(mode=mode, front=front, back=back):
                        self.assertGreaterEqual(round(contrast(p[front], p[back]), 2), 3)

    def test_the_selected_tab_stands_out(self):
        for mode, p in self.modes.items():
            self.assertGreater(contrast(p["--background-color-box"], p["--toolbox-background-color"]), 1.1, mode)
            self.assertGreaterEqual(contrast(p["--color-violet-40"], p["--toolbox-background-color"]), 3, mode)

    def test_private_windows_are_readable_too(self):
        colours = {name: rgb(c) for name, c in json.loads(theme.read("private-window.json")).items() if c != "transparent"}
        for front, back in (("tab_text", "tab_selected"), ("tab_background_text", "frame"), ("toolbar_field_text", "toolbar_field"),
                            ("popup_text", "popup"), ("popup_highlight_text", "popup_highlight"),
                            ("sidebar_text", "sidebar"), ("sidebar_highlight_text", "sidebar_highlight")):
            with self.subTest(front=front, back=back):
                self.assertGreaterEqual(contrast(colours[front], over(colours[back], colours["frame"])), 7)


class InTheTree(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.tree = mock.create(os.path.join(self.root, "firefox"), ab)

    def text(self, name):
        with open(os.path.join(self.tree, *name.split("/")), encoding="latin-1") as f:
            return f.read()

    def change(self, name, old, new):
        text = self.text(name)
        self.assertIn(old, text)
        mock.write(self.tree, name, text.replace(old, new))

    def fails(self, *expected):
        with self.assertRaises((theme.ThemeError, ab.OverlayError)) as caught:
            ab.apply(self.tree)
        for part in expected:
            self.assertIn(part, str(caught.exception))

    def test_high_contrast_wins_over_the_palette(self):
        ab.apply(self.tree)
        for name in mock.TOKEN_SHEETS:
            layers = re.search(r"^@layer (.*);", self.text(name), re.M).group(1).split(", ")
            place = layers.index("tokens-downstream")
            for layer in layers:
                before = "prefers-contrast" not in layer and "forced-colors" not in layer
                self.assertEqual(layers.index(layer) <= place, before, f"{name}: {layer}")

    def test_the_palette_is_part_of_the_style_sheet(self):
        ab.apply(self.tree)
        css = self.text(theme.TOKENS)
        self.assertEqual(css.count("@layer tokens-downstream {"), 2)
        self.assertGreater(css.index("--color-violet-50: #174ea4;"), css.index("--color-violet-50: #764edd;"))
        self.assertEqual(css.count("{"), css.count("}"))

    def test_none_of_the_old_colours_is_left(self):
        ab.apply(self.tree)
        for name in {**theme.edits(ab.brand.load()), **theme.RECOLOUR}:
            if name == "browser/components/contextualidentity/content/usercontext.css":
                continue  # purple stays one of the colours that tell containers apart
            for colour in re.findall(r"(?:#|\b0x)([0-9a-fA-F]{6})\b", self.text(name)):
                self.assertTrue(theme.in_palette(*rgb("#" + colour)[:3]), f"{name}: #{colour}")
            self.assertNotIn("orange", self.text(name), name)

    def test_a_replaced_colour_is_not_replaced_again(self):
        for name, colours in theme.RECOLOUR.items():
            olds = list(colours)
            for i, new in enumerate(colours.values()):
                self.assertFalse([old for old in olds[i + 1:] if old in new], name)

    def test_private_windows(self):
        ab.apply(self.tree)
        manifest = json.loads(self.text(theme.PRIVATE_WINDOW))
        self.assertEqual(manifest["dark_theme"]["colors"], json.loads(theme.read("private-window.json")))
        self.assertEqual(manifest["browser_specific_settings"], {"gecko": {"id": "firefox-privatewindow@mozilla.org"}})

    def test_themes_have_brizo_names(self):
        ab.apply(self.tree)
        names = self.text("browser/locales/en-US/browser/appExtensionFields.ftl")
        for line in ("extension-default-theme-name2 = Brizo\n", "extension-firefox-compact-light-name=Brizo Light\n",
                     "extension-firefox-compact-dark-name=Brizo Dark\n"):
            self.assertIn(line, names)

    def test_stops_when_firefox_renames_a_colour(self):
        self.change(theme.TOKENS, "--color-violet-50:", "--color-purple-50:")
        self.fails("--color-violet-50", "no longer has the colours")

    def test_stops_when_the_layers_change(self):
        self.change(mock.TOKEN_SHEETS[1], "tokens-prefers-contrast,", "tokens-contrast,")
        self.fails(mock.TOKEN_SHEETS[1])

    def test_stops_when_a_picture_changes(self):
        self.change("browser/themes/addons/dark/preview.svg", "#42414D", "#42414E")
        self.fails("browser/themes/addons/dark/preview.svg", "#42414D")

    def test_stops_when_private_windows_get_another_colour(self):
        self.change(theme.PRIVATE_WINDOW, '"frame"', '"window_frame"')
        self.fails("private-window.json", "window_frame")


class DarkFirst(unittest.TestCase):
    """New profiles start in dark mode, and the Light, Dark and Device buttons keep working."""

    def test_only_new_profiles_get_the_setting(self):
        with open(os.path.join(mock.GECKO, "patches", "0006-start-new-profiles-in-dark-mode.patch"), encoding="utf-8") as f:
            added = "".join(line[1:] for line in f if line.startswith("+") and not line.startswith("+++"))
        code = re.sub(r"\s+", " ", added)
        self.assertIn('!Services.prefs.prefHasUserValue("browser.migration.version")', code)
        self.assertIn('!Services.prefs.prefHasUserValue("ui.systemUsesDarkTheme")', code)
        self.assertIn('Services.prefs.setIntPref("ui.systemUsesDarkTheme", 1)', code)

    def test_the_default_value_stays_unset(self):
        """"Device" works by removing the user's value, so a default of 1 would switch it off."""
        with open(os.path.join(mock.GECKO, "prefs", "brizo-defaults.js"), encoding="utf-8") as f:
            self.assertNotIn('pref("ui.systemUsesDarkTheme"', f.read())


if __name__ == "__main__":
    unittest.main()
