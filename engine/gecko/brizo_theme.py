"""Brizo's look: calm slate surfaces and ocean blue instead of Firefox's purple and orange.

apply-branding.py calls apply(). Firefox 161 draws its whole interface from named colour tokens.
Brizo gives those tokens new values and leaves the drawing to Firefox:

  theme/tokens.css           the palette, for light and dark mode. It is added to Firefox's token
                             style sheet in a cascade layer of its own, "tokens-downstream", which
                             comes after Firefox's own colours and before the ones for high contrast
                             and forced colours, so those accessibility settings keep working.
  theme/private-window.json  the palette of private windows, which use a theme of their own.
  EDITS below                the few places where Firefox wrote a colour down instead of using a
                             token.

Every replacement must match exactly, and every token must still exist in Firefox. If Firefox
changes one of them, the overlay stops instead of building a half blue, half purple browser.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
TOKENS = "toolkit/themes/shared/design-system/dist/tokens-shared.css"
PRIVATE_WINDOW = "browser/themes/addons/privatewindow/manifest.in.json"
# Every token style sheet repeats the order of the layers. The first one that a page loads decides.
TOKEN_FOLDERS = ("browser/themes/shared", "browser/components", "toolkit/themes/shared", "toolkit/content/widgets")
LAYER_ORDER = "tokens-foundation-brand-nova, tokens-prefers-contrast,"
BRIZO_ORDER = "tokens-foundation-brand-nova, tokens-downstream, tokens-prefers-contrast,"

# The brand colours (docs/BRAND_GUIDELINES.md).
SAIL, BLUE, HULL = "#6fbceb", "#1684d1", "#174ea4"
OCEAN = f"{HULL} 0%, {BLUE} 52.08%, {SAIL} 100%"
FIREFOX_ZAP = "#9059ff 0%, #ff4aa2 52.08%, #ffbd4f 100%"
FIREFOX_EDGE = "light-dark(var(--color-orange-30), var(--color-violet-50))"
NEW_TAB = "browser/extensions/newtab/content-src/"
THEMES = "browser/themes/addons/"


def edits(v):
    """Exact replacements in Firefox's own files: {path: [(old, new), ...]}."""
    name = v["SHORT_NAME"]
    return {
        # The window frame.
        "browser/themes/shared/browser-colors.css": [
            ("--chrome-content-separator-color: light-dark(rgba(201, 192, 227, 0.5), rgba(63, 62, 66, 0.5));",
             "--chrome-content-separator-color: light-dark(var(--color-gray-20), var(--color-gray-65));"),
            ("--toolbox-background-color-inactive: light-dark(rgb(235, 235, 239), rgb(31, 30, 37));",
             "--toolbox-background-color-inactive: light-dark(var(--color-gray-10), #0d1524);")],
        "browser/themes/shared/urlbar.css": [
            ("light-dark(rgba(89, 57, 168, 0.15), rgba(152, 113, 255, 0.15))",
             "light-dark(rgba(23, 78, 164, 0.15), rgba(0, 0, 0, 0.3))")],
        # The edge of the selected tab: from the rear sail's colour to the front sail's.
        "browser/themes/shared/tabbrowser/tab.tokens.css": [
            ("--tab-border-color-selected-trailing: var(--color-orange-30);",
             "--tab-border-color-selected-trailing: var(--color-violet-40);")],
        "browser/components/sidebar/sidebar-tab-row.css": [(FIREFOX_EDGE, "var(--color-violet-40)")],
        "browser/components/sidebar/sidebar-opentabs.css": [(FIREFOX_EDGE, "var(--color-violet-40)")],
        # The coloured line in menus and notifications.
        "browser/themes/shared/customizableui/panelUI-shared.css": [(FIREFOX_ZAP, OCEAN)],
        "toolkit/content/widgets/infobar.css": [(FIREFOX_ZAP, OCEAN), ("rgb(66, 65, 77)", "rgb(23, 35, 58)")],
        # Purple as one of several colours that tell things apart stays distinct from blue.
        "browser/components/contextualidentity/content/usercontext.css": [
            ("--identity-color: var(--color-violet-50);", "--identity-color: #764edd;")],
        "browser/components/protections/content/privacy-metrics-card.css": [
            ("fill: var(--color-violet-50);", "fill: var(--color-green-40);")],
        # Private windows.
        "browser/themes/shared/browser-shared.css": [("fill: #7338e2;", f"fill: {HULL};")],
        # The new tab page.
        NEW_TAB + "components/Widgets/FocusTimer/_FocusTimer.scss": [
            ("  .nova-enabled & {\n    --timer-focus-color: var(--color-orange-30, #FF8D5B);\n",
             "  .nova-enabled & {\n    --timer-focus-color: var(--color-violet-40, #1684D1);\n"),
            ("  .nova-enabled .focus-timer {\n    --timer-focus-color: var(--color-orange-30, #FF8D5B);\n",
             "  .nova-enabled .focus-timer {\n    --timer-focus-color: var(--color-violet-40, #1684D1);\n"),
            ("    --timer-break-color: var(--color-violet-50, #764EDD);\n    // Figma",
             "    --timer-break-color: var(--color-violet-30, #6FBCEB);\n    // Figma"),
            ("    --timer-break-color: var(--color-violet-50, #764EDD);\n  }\n}\n",
             "    --timer-break-color: var(--color-violet-30, #6FBCEB);\n  }\n}\n"),
            ("--timer-celebration-leading: #B89CFF;", "--timer-celebration-leading: #6FBCEB;"),
            ("--timer-celebration-trailing: #FF9565;", "--timer-celebration-trailing: #1684D1;")],
        NEW_TAB + "styles/_variables.scss": [("$newtab-wordmark-default-color: #20123A;", "$newtab-wordmark-default-color: #0B1220;")],
        NEW_TAB + "components/Spaces/_Spaces.scss": [
            ("--spaces-preview-border-color-trailing: var(--color-orange-30);",
             "--spaces-preview-border-color-trailing: var(--color-violet-40);")],
        NEW_TAB + "components/Widgets/Privacy/_Privacy.scss": [
            ("var(--color-violet-30), var(--color-orange-30), var(--color-violet-20),",
             "var(--color-violet-30), var(--color-violet-40), var(--color-violet-20),")],
        NEW_TAB + "styles/_mixins.scss": [
            ("light-dark(#B58CFF, #A67CE5)", "#6FBCEB"),
            ("light-dark(#FF8A5B, #764EDD)", "light-dark(#1684D1, #174EA4)"),
            ("rgba(231, 217, 255, 70%)", "rgba(169, 214, 243, 40%)"),
            ("rgba(255, 211, 183, 70%)", "rgba(169, 214, 243, 40%)"),
            ("rgba(99, 47, 200, 28%)", "rgba(23, 78, 164, 28%)"),
            ("rgba(255, 138, 87, 24%)", "rgba(22, 132, 209, 24%)")],
        # Settings > Themes. Firefox's default theme is Brizo's, and its light and dark mode are
        # Brizo's light and dark mode.
        "browser/themes/ThemesList.sys.mjs": [
            ('value: "linear-gradient(96deg, #EADDFF 39.84%, #FFDBC5 101.72%)",',
             'value: "linear-gradient(135deg, #F4F8FC 0%, #D6EBF9 60%, #6FBCEB 100%)",'),
            ('value: "linear-gradient(96deg, #3E315F 39.84%, #701c07 101.72%)",',
             'value: "linear-gradient(135deg, #1F2D46 0%, #0F1829 60%, #0B1220 100%)",')],
        # This list offers Mozilla's colourful themes for download. They are not Brizo's.
        "toolkit/locales/en-US/toolkit/about/aboutAddons.ftl": [
            ("aboutaddons-themes-picker-heading =\n    .heading = { -brand-product-name } themes\n",
             "aboutaddons-themes-picker-heading =\n    .heading = More themes\n")],
        "browser/locales/en-US/browser/appExtensionFields.ftl": [
            ("extension-default-theme-name2 = Default\n", f"extension-default-theme-name2 = {name}\n"),
            ("extension-default-theme-description2 = A balanced, familiar grey-purple for a classic "
             "{ -brand-product-name } look.\n",
             "extension-default-theme-description2 = Calm slate and ocean blue, in light and dark.\n"),
            ("extension-firefox-compact-light-name=Light\n", f"extension-firefox-compact-light-name={name} Light\n"),
            ("extension-firefox-compact-dark-name=Dark\n", f"extension-firefox-compact-dark-name={name} Dark\n")],
        "toolkit/locales/en-US/toolkit/global/theme-picker.ftl": [
            ("theme-picker-default =\n    .label = Default\n", f"theme-picker-default =\n    .label = {name}\n"),
            ("theme-picker-default-aria-label =\n    .aria-label = Default\n",
             f"theme-picker-default-aria-label =\n    .aria-label = {name}\n")],
        "toolkit/mozapps/extensions/default-theme/preview-nova.svg": [
            ('<stop stop-color="#b89cff"/>', f'<stop stop-color="{SAIL}"/>'),
            ('<stop stop-color="#ff9565" offset=".712"/>', f'<stop stop-color="{BLUE}" offset=".712"/>'),
            ("color-mix(#EADDFF 50%, transparent)", "color-mix(#E4ECF6 100%, transparent)"),
            ("color-mix(#FFDBC5 50%, transparent)", "color-mix(#E4ECF6 100%, transparent)"),
            ("color-mix(#3E315F 50%, transparent)", "color-mix(#0F1829 100%, transparent)"),
            ("color-mix(#701C07 50%, transparent)", "color-mix(#0F1829 100%, transparent)"),
            ("light-dark(#fff, #1d1b1f);\n\n", "light-dark(#fff, #0f1829);\n\n"),
            ("light-dark(#180e30, #f2f0f8)", "light-dark(#0f172a, #f4f8fc)"),
            ("light-dark(#75669f, #e7e1f8)", "light-dark(#53677f, #dfe8f2)"),
            ("env(--active-tab-background, light-dark(#fff, #252428))",
             "env(--active-tab-background, light-dark(#fff, #17233a))"),
            ("env(--toolbar-background, light-dark(#fff, #1d1b1f))",
             "env(--toolbar-background, light-dark(#f1f5fa, #141d2d))"),
            ("env(--urlbar-background, light-dark(#fff, #252428))",
             "env(--urlbar-background, light-dark(#fff, #17233a))"),
            ("light-dark(#d6d5da, #3f3e42)", "light-dark(#d8e5f3, #2c3c56)")],
    }


# Pages, pictures and C++: every use of a colour changes.
PRIVATE_GRADIENT = "linear-gradient(45deg, #722291 0%, #45278d 50%, #393473 100%)"
RECOLOUR = {
    # The area behind a page while it loads.
    "browser/themes/shared/tabbrowser/content-area.css": {
        PRIVATE_GRADIENT: "#060a13", "#f9f9fb": "#f4f8fc", "#2b2a33": "#0b1220",
        "var(--color-orange-30)": "var(--color-violet-40)"},
    "browser/themes/shared/privatebrowsing/aboutPrivateBrowsing.css": {
        PRIVATE_GRADIENT: "#060a13", "#25003e": "#060a13", "#321c64": "#17233a", "rgb(149, 43, 185)": "rgb(44, 60, 86)",
        "rgba(149, 43, 185, 0.5)": "rgba(44, 60, 86, 0.5)",
        "#0060df": "#6fbceb", "rgba(0, 96, 223, 0.3)": "rgba(111, 188, 235, 0.3)", "rgb(0, 221, 255)": "rgb(111, 188, 235)",
        "rgb(128, 235, 255)": "rgb(143, 203, 240)", "rgb(170, 242, 255)": "rgb(169, 214, 243)"},
    # Pages and panels.
    "browser/components/firefoxview/firefoxview.css": {
        "light-dark(#0061e0, #00ddff)": "var(--color-accent-primary)", "#42414d": "#17233a", "#deddde": "#d8e5f3",
        "#5d5c66": "#2c3c56", "#f9f9fb": "#f4f8fc", "#2b2a33": "#0b1220"},
    "browser/components/firefoxview/history.css": {"#42414d": "#17233a"},
    "browser/components/tabbrowser/content/opentabs.css": {
        "#f0ebfd": "#e4ecf6", "#f7ebeb": "#e4ecf6", "#332a50": "#0f1829", "#3f2a2f": "#0f1829"},
    "browser/components/tabbrowser/content/opentabs-splitview.css": {
        "#f0ebfd": "#e4ecf6", "#f1ebf8": "#e4ecf6", "#332a50": "#0f1829", "#342a47": "#0f1829"},
    "browser/components/search/content/contentSearchHandoffUI.css": {
        "#f9f9fb": "#f4f8fc", "#2b2a33": "#0b1220", "#42414d": "#17233a"},
    "browser/components/sidebar/sidebar-pins-promo.css": {
        "#9059ff": "#1684d1", "#f4f0ff": "#dfe8f2", "#c7b2ff": "#a9d6f3", "#623ac3": "#174ea4", "#7844f0": "#1684d1",
        "#c8b2f6": "#a9d6f3", "#3a0f6e": "#1f2d46"},
    "browser/components/protections/content/protections.css": {
        "--social-color: var(--color-violet-50);": "--social-color: var(--color-green-40);",
        "--social-highlight-color: var(--color-violet-60);": "--social-highlight-color: var(--color-green-50);",
        "--social-highlight-color: var(--color-violet-50);": "--social-highlight-color: var(--color-green-40);",
        "#0250bb": "#174ea4", "#ab71ff": "#2a78c2", "#9059ff": "#1c63b0", "#7542e5": "#174ea4", "#592acb": "#123a7c",
        "#7d43d1": "#2069ad", "#7740e6": "#18559b", "#4714b7": "#123f88", "#2b009d": "#0d2c63"},
    "browser/themes/shared/controlcenter/panel.css": {
        "#45278d": "#174ea4", "#321c64": "#123a7c", "#5a29cb": "#1668b0", "#7641e5": "#1684d1", "#e31587": "#2e9be0",
        "#c60084": "#1684d1", "#ff298a": "#4fabe4", "#ffa436": "#6fbceb", "#e27f2e": "#4fabe4", "#ffd567": "#a9d6f3",
        "#ffbd4f": "#6fbceb"},
    "browser/themes/shared/migration/migration-wizard.css": {
        "rgba(255, 189, 79, 0.57)": "rgba(22, 132, 209, 0.57)", "rgba(255, 74, 162, 0.79)": "rgba(22, 132, 209, 0.79)",
        "rgb(144, 89, 255)": "rgb(111, 188, 235)"},
    "browser/themes/shared/urlbar/view-nova.css": {"light-dark(#ddcfff, #4e2e9d)": "light-dark(#d6ebf9, #1c3a68)"},
    "toolkit/content/xul.css": {
        "light-dark(#f9f9fb, #2b2a33)": "light-dark(#f4f8fc, #17233a)", "light-dark(#67676c, #f9f9fb)": "light-dark(#8a9bb0, #53677f)"},
    "toolkit/themes/shared/aboutSupport.css": {"#bfbfc9": "#c7d6e6", "#42414d": "#1f2d46"},
    "toolkit/themes/shared/pictureinpicture/player.css": {"#2b2a33": "#17233a"},
    "toolkit/themes/shared/aboutReader.css": {
        "rgb(28, 27, 34)": "rgb(11, 18, 32)", "rgb(66, 65, 77)": "rgb(31, 45, 70)", "rgb(43, 42, 51)": "rgb(23, 35, 58)",
        "rgb(82, 82, 94)": "rgb(44, 60, 86)", "rgb(91, 91, 102)": "rgb(83, 103, 127)", "rgb(0, 97, 224)": "rgb(23, 78, 164)",
        "rgba(0, 97, 224, 0.3)": "rgba(22, 132, 209, 0.3)", "rgb(0, 221, 255)": "rgb(111, 188, 235)",
        "rgba(0, 221, 255, 0.3)": "rgba(111, 188, 235, 0.3)"},
    # Pictures.
    THEMES + "dark/preview.svg": {"#1C1B22": "#0F1829", "#42414D": "#17233A", "#2B2A33": "#141D2D",
                                  "#FBFBFE": "#DFE8F2", "#B8B7BB": "#A9B8CC"},
    THEMES + "dark/icon.svg": {"#42414D": "#1F2D46", "#1C1B22": "#0B1220"},
    THEMES + "light/preview.svg": {"#F0F0F4": "#E4ECF6", "#F9F9FB": "#F1F5FA", "#15141A": "#0F172A",
                                   "#5B5B66": "#53677F"},
    THEMES + "light/icon.svg": {"#F0F0F4": "#D8E5F3", "#F9F9FB": "#F4F8FC"},
    "toolkit/mozapps/extensions/default-theme/icon.svg": {"#23222B": "#0F1829", "#F0F0F4": "#D8E5F3"},
    # The window that Windows shows before the browser is loaded: dark mode, then light mode.
    "mozglue/misc/PreXULSkeletonUI.cpp": {
        "0x2b2a33": "0x0b1220", "0x171519": "0x17233a", "0x6a6a6d": "0x53677f", "0xdb98b2": "0x43a0de",
        "0x252428": "0x0f1829", "0x3e315f": "0x0f1829", "0x701c07": "0x0f1829", "0x3f3e42": "0x2c3c56",
        "theme.toolbarColor = 0x000000;": "theme.toolbarColor = 0xffffff;",
        "theme.toolbarAlpha = 0.2;": "theme.toolbarAlpha = 0.02;",
        "theme.urlbarColor = 0x000000;": "theme.urlbarColor = 0x17233a;",
        "theme.urlbarAlpha = 0.2;": "theme.urlbarAlpha = 1.0;",
        "0xf9f9fb": "0xf4f8fc", "0xdddde1": "0xc7d6e6", "theme.toolboxColor = 0xffffff;": "theme.toolboxColor = 0xe4ecf6;",
        "0xeaddff": "0xe4ecf6", "0xffdbc5": "0xe4ecf6", "theme.toolbarAlpha = 0.4;": "theme.toolbarAlpha = 0.45;",
        "0xc9c0e3": "0xd8e5f3", "theme.urlbarAlpha = 0.4;": "theme.urlbarAlpha = 0.8;", "0xd6d5da": "0xd8e5f3"},
}


class ThemeError(Exception):
    pass


def in_palette(red, green, blue):
    """Whether a colour (0 to 255 each) is one of Brizo's: ocean blue, blue-grey or neutral grey."""
    high, low = max(red, green, blue), min(red, green, blue)
    if high - low <= 5:
        return True
    hue = 60 * ((red - green) / (high - low) + 4) % 360 if high == blue else None
    return hue is not None and 195 <= hue <= 225


def read(name):
    with open(os.path.join(HERE, "theme", name), encoding="utf-8") as f:
        return f.read()


def token_sheets(tree):
    found = []
    for folder in TOKEN_FOLDERS:
        for base, folders, names in os.walk(tree.path(folder)):
            folders[:] = sorted(f for f in folders if f not in ("test", "tests", "docs"))
            for name in sorted(names):
                path = os.path.join(base, name)
                if name.endswith(".tokens.css") or path == tree.path(TOKENS):
                    found.append(os.path.relpath(path, tree.root).replace(os.sep, "/"))
    return found


def add_tokens(tree):
    css = re.sub(r"\n\s*\n+", "\n", re.sub(r"/\*.*?\*/", "", read("tokens.css"), flags=re.S)).lstrip()
    sheets = token_sheets(tree)
    if TOKENS not in sheets:
        raise ThemeError(f"{TOKENS}: not in this Firefox source tree")
    # Setting a token that Firefox has renamed would do nothing, and bring the purple back.
    known = "\n".join(tree.upstream(name) for name in sheets)
    wanted = set(re.findall(r"^\s*(--[\w-]+):", css, re.M))
    missing = sorted(name for name in wanted if not re.search(rf"^\s*{name}:", known, re.M))
    if missing:
        raise ThemeError("theme/tokens.css: Firefox no longer has the colours " + ", ".join(missing))
    own = {name: replacements for name, replacements in edits(tree.values).items() if name in sheets}
    for name in sheets:
        tree.edit(name, [(LAYER_ORDER, BRIZO_ORDER)] + own.get(name, []))
    tree.append(TOKENS, "\n" + css)
    return len(wanted)


def private_window(tree):
    """Private windows use a theme with a manifest, like an add-on, instead of tokens."""
    manifest = json.loads(tree.upstream(PRIVATE_WINDOW))
    palette = json.loads(read("private-window.json"))
    colors = manifest["dark_theme"]["colors"]
    if set(colors) != set(palette):
        raise ThemeError(f"{PRIVATE_WINDOW}: Firefox and theme/private-window.json disagree about "
                         + ", ".join(sorted(set(colors) ^ set(palette))))
    manifest["dark_theme"]["colors"] = {key: palette[key] for key in colors}
    manifest["name"] = f"{tree.values['SHORT_NAME']} Private Window"
    manifest["description"] = "Dark theme for private windows"
    tree.write(PRIVATE_WINDOW, json.dumps(manifest, indent=2) + "\n")


def apply(tree):
    """Returns (number of colour tokens, number of changed files)."""
    sheets = set(token_sheets(tree))
    count = add_tokens(tree)
    others = {name: change for name, change in edits(tree.values).items() if name not in sheets}
    for name, replacements in others.items():
        tree.edit(name, replacements)
    for name, colours in RECOLOUR.items():
        text = tree.upstream(name)
        for old, new in colours.items():
            if old not in text:
                raise ThemeError(f"{name}: the colour {old} is gone; review the file")
            text = text.replace(old, new)
        tree.write(name, text)
    private_window(tree)
    return count, len(sheets) + len(others) + len(RECOLOUR) + 1
