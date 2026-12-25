"""Brizo's pictures inside the browser, in place of Firefox's logo, mascot and AI stars.

apply-branding.py calls apply(). The branding folder (generate_icons.py) covers the application
icons and the logo of the New Tab page. Firefox also has its logo and its fox in many other places:
empty lists, error pages, Settings, the add-ons manager, side panels. This happens to them:

  BOAT, SCENE, SIGNS   are drawn new: the sailboat, the sailboat on two waves, one-colour signs
  RECOLOURED           generic drawings, such as shields, keep their shape and get Brizo's blues
  MASKS                private windows get Firefox's older mask, the one without fox ears
  EMPTY                one decoration in the shape of a fox tail is left out
  CONTROLS ... AVATARS the four-pointed star that Firefox puts on everything about AI is gone: sliders
                       instead, or the same picture without its star (D-028)

A new picture always keeps the size of the one it replaces, so no layout changes. If Firefox removes
or renames a file, apply() stops, because the new file would show the fox again. Pictures of
features that Brizo has switched off (welcome tour, promotions, AI window, accounts) are not listed,
except for those with a star. Two stars stay, because they are not Firefox's: the logo of Google Gemini.
"""
import colorsys
import functools
import os
import re

import generate_icons as icons

TOOLKIT = "toolkit/themes/shared/"
SKIN = "browser/themes/shared/"
NEW_TAB = "browser/extensions/newtab/data/content/assets/"
DEVTOOLS = "devtools/client/themes/images/"
AI_WINDOW = "browser/components/aiwindow/ui/assets/"
PROFILES = "browser/components/profiles/content/assets/"

# Small pictures, next to a text: only the boat.
BOAT = (
    *(TOOLKIT + f"illustrations/kit-{name}.svg" for name in ("concerned", "confetti", "happy", "holding-lock", "in-circle")),
    TOOLKIT + "extensions/line.svg",
    SKIN + "sidebar/foxy.svg", SKIN + "sidebar/kit-pinned-tabs-promo.svg", SKIN + "preferences/fox-ai.svg",
    SKIN + "privatebrowsing/kit-pbw.svg", "browser/base/content/kit-signed-out.svg",
    "browser/components/controlcenter/content/assets/fox-concern.svg",
    *(SKIN + f"identity-block/trustpanel-graphic-{name}.svg" for name in ("disabled", "enabled", "warning")),
    *(NEW_TAB + f"{name}.svg" for name in ("firefox", "kit-circle-animated", "kit-in-circle", "widget-privacy-kit")),
    *(DEVTOOLS + f"aboutdebugging-firefox-{name}.svg" for name in ("aurora", "beta", "nightly", "release")),
    DEVTOOLS + "fox-smiling.svg",
)
# Larger pictures, for an empty list or a page with a message: the boat on two waves.
SCENE = (
    TOOLKIT + "illustrations/kit-sympathetic.svg", TOOLKIT + "illustrations/no-connection.svg",
    TOOLKIT + "illustrations/security-error.svg", TOOLKIT + "extensions/kit-addons.svg", TOOLKIT + "extensions/kit-themes.svg",
    SKIN + "addons/extensions-panel-empty.svg", SKIN + "addons/extensions-panel-empty-onboarding.svg",
    *(SKIN + f"sidebar/{name}.svg" for name in ("kit-history-import", "kit-page-history", "kit-qr-tabs-devices-empty",
                                                "kit-tabs-devices", "kit-tabs-devices-error")),
    SKIN + "illustrations/tab-groups.svg",
    *(f"browser/components/firefoxview/content/{name}.svg" for name in ("history-empty", "synced-tabs-empty", "synced-tabs-error")),
    PROFILES + "kit-profiles-dark.svg", PROFILES + "kit-profiles-light.svg",
    "browser/components/aboutwelcome/assets/mr-kit-smart-window.svg",
    "toolkit/components/satchel/megalist/content/icons/cpm-fox-illustration.svg",
    *(NEW_TAB + f"{name}.svg" for name in ("firefox-mascot-prop-paintbucket-rgb", "firefox-motion-head-pop-up-no-bg",
                                           "highlights/firefox-mascot-prop-paintbucket-rgb", "kit-stocks-watchlist")),
)
SCENE_PNG = {SKIN + "customizableui/empty-overflow-panel.png": (218, 134),
             SKIN + "customizableui/empty-overflow-panel@2x.png": (436, 268)}
# One-colour signs. The page that shows them chooses the colour.
SIGNS = {
    DEVTOOLS + "aboutdebugging-firefox-logo.svg": "boat",
    SKIN + "sidebar/firefox.svg": "boat",
    SKIN + "icons/window-firefox.svg": "window",
    "browser/base/content/logos/share-firefox.svg": "share",
}
MASK = TOOLKIT + "icons/indicator-private-browsing.svg"
MASKS = (SKIN + "privatebrowsing/pbm-logo.svg", SKIN + "privatebrowsing/favicon.svg", SKIN + "icons/privateBrowsing.svg")
EMPTY = (SKIN + "privatebrowsing/fox-tail.svg",)
RECOLOURED = (
    *(f"browser/components/controlcenter/content/assets/breach-alert-shield-{name}.svg" for name in ("check", "cross", "warning")),
    TOOLKIT + "illustrations/shield-alert.svg", TOOLKIT + "illustrations/shield-check.svg",
    *(f"browser/base/content/logos/{name}.svg" for name in ("etp-mobile", "tracking-protection", "tracking-protection-dark-theme")),
    "browser/components/preferences/etp-advanced-banner.svg",
    *(SKIN + f"illustrations/{name}.svg" for name in ("market-opt-in", "yelpRealtime-opt-in")),
    *(NEW_TAB + f"widget-privacy-{name}.svg" for name in ("bolt", "planet", "shield", "shield-check", "star")),
)
# Three sliders. The first file is the sign of "AI controls" in Settings, and of much more.
CONTROLS = {
    TOOLKIT + "icons/highlights.svg": "text",
    SKIN + "icons/smart-window-mono-32.svg": "text",
    SKIN + "icons/smart-window-simplified.svg": "own",
    AI_WINDOW + "smart-page-16.svg": "text",
    AI_WINDOW + "smart-window.svg": "own",
}
# A speech bubble and a book with a star inside: the path of the star begins like this.
WITHOUT_STAR = {
    AI_WINDOW + "ask-icon.svg": "M7.865 5.162", "browser/components/firefoxview/content/view-chats.svg": "M7.865 5.162",
    AI_WINDOW + "memories-on.svg": "M6.865 4.661", AI_WINDOW + "memories-off.svg": "M6.865 4.661",
}
# Three squares and a star. The square on its left, moved to the right, takes its place.
GRID = {name: ("M11.184 9.307", "M4.125 8.75", 7.75) for name in (SKIN + "icons/grid-sparkle.svg", AI_WINDOW + "model-choice-0.svg")}
NOTES = {SKIN + "protections/new-feature.svg": "warning",
         "toolkit/components/pdfjs/content/web/images/altText_disclaimer.svg": "info"}
# A picture that people can choose for a profile.
AVATARS = tuple(PROFILES + f"{size}_sparkle-single.svg" for size in (16, 20, 48, 80))
STARS = (*CONTROLS, *WITHOUT_STAR, *GRID, *NOTES, *AVATARS)
IN_TEXT_COLOUR = ' fill="context-fill" fill-opacity="context-fill-opacity"'


class PictureError(Exception):
    pass


def ocean(colour):
    """Move a colour into Brizo's palette. Purple becomes ocean blue, orange and yellow become the
    light blue of the rear sail. Lightness stays, so shading keeps working. Greys stay grey."""
    red, green, blue = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hue, light, strength = colorsys.rgb_to_hls(red, green, blue)
    if max(red, green, blue) - min(red, green, blue) < 0.03 or 195 <= hue * 360 <= 225:
        return colour
    if 10 <= hue * 360 < 75:
        hue, light, strength = 203 / 360, 0.62 + 0.3 * light, 0.75
    else:
        hue, strength = 211 / 360, min(strength, 0.78)
    return "#%02x%02x%02x" % tuple(round(255 * c) for c in colorsys.hls_to_rgb(hue, light, strength))


def recolour(text):
    def full(match):
        digits = match.group(1)
        return ocean("#" + ("".join(c * 2 for c in digits) if len(digits) == 3 else digits))
    return re.sub(r"(?<!url\()(?<!href=\")#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b(?![\w-])", full, text)


def frame(name, text):
    """The size attributes of an SVG file, and its drawing area: (attributes, x, y, width, height)."""
    tag = re.search(r"<svg\b[^>]*>", text, re.S)
    found = dict(re.findall(r'\b(width|height|viewBox)="([^"]+)"', tag.group(0))) if tag else {}
    try:
        if "viewBox" in found:
            area = [float(n) for n in re.split(r"[\s,]+", found["viewBox"].strip())]
        else:
            area = [0, 0, float(found["width"].removesuffix("px")), float(found["height"].removesuffix("px"))]
            found["viewBox"] = "0 0 %g %g" % tuple(area[2:])
        x, y, width, height = area
    except (KeyError, ValueError):
        raise PictureError(f"{name}: no usable size in the SVG file") from None
    return " ".join(f'{key}="{found[key]}"' for key in ("width", "height", "viewBox") if key in found), x, y, width, height


def drawing(size, body, extra=""):
    return f'{icons.SVG_HEAD}<svg xmlns="http://www.w3.org/2000/svg" {size}{extra}>{body}</svg>\n'


def wave(x, y, width, rise, thick):
    """Three swells with pointed ends, as an SVG path."""
    n, t = width / 9, thick
    p = lambda i, dy: f"{x + i * n:.3f} {y + dy:.3f}"  # noqa: E731
    return (f"M{p(0, 0)}C{p(1, -rise)} {p(2, -rise)} {p(3, 0)}C{p(4, rise)} {p(5, rise)} {p(6, 0)}C{p(7, -rise)} {p(8, -rise)} {p(9, 0)}"
            f"C{p(8, t - rise)} {p(7, t - rise)} {p(6, t)}C{p(5, rise + t)} {p(4, rise + t)} {p(3, t)}C{p(2, t - rise)} {p(1, t - rise)} {p(0, 0)}Z")


def scene(width, height):
    """Where the parts of the scene are: the boat (x, y, height), and [(path, colour, opacity)]."""
    boat = min(0.7 * height, 0.68 * width)
    top, middle = (height - 1.19 * boat) / 2, width / 2
    return (middle, top + boat / 2, boat), [
        (wave(middle - 0.62 * boat, top + 1.055 * boat, 1.24 * boat, 0.05 * boat, 0.035 * boat), icons.LIGHT, 0.7),
        (wave(middle - 0.42 * boat, top + 1.15 * boat, 0.96 * boat, 0.045 * boat, 0.03 * boat), icons.PRIMARY, 0.6)]


def scene_svg(x, y, width, height):
    (bx, by, size), waves = scene(width, height)
    body = icons.svg_boat(bx, by, size) + "".join(
        f'<path fill="#{bytes(colour).hex()}" fill-opacity="{opacity}" d="{path}"/>' for path, colour, opacity in waves)
    return f'<g transform="translate({x:g} {y:g})">{body}</g>' if x or y else body


@functools.lru_cache(maxsize=4)
def scene_png(width, height):
    picture = icons.Picture(width, height)
    (x, y, size), waves = scene(width, height)
    icons.boat(picture, size, (x, y))
    for path, colour, opacity in waves:
        picture.fill(icons.outline(path), colour, opacity)
    return icons.png(picture.rows)


def sign(kind, width, height):
    """A drawing in the colour of the text around it."""
    if kind == "window":
        return ('<path fill-rule="evenodd" d="M2.5 1h11A2.5 2.5 0 0 1 16 3.5v7a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 0 10.5v-7'
                'A2.5 2.5 0 0 1 2.5 1zm0 1.5a1 1 0 0 0-1 1V4h13v-.5a1 1 0 0 0-1-1zm-1 3v5a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1v-5z"/>'
                + icons.svg_boat(8, 8.5, 5, "solid", small=True))
    if kind == "share":
        return (icons.svg_boat(6.2, 8, 13.5, "gap", small=True)
                + '<path d="M11.6 1.3c0-.5.6-.8 1-.4l2.8 2.8c.2.2.2.6 0 .8l-2.8 2.8c-.4.4-1 .1-1-.4z"/>')
    return icons.svg_boat(width / 2, height / 2, 0.92 * height, "gap", small=True)


def controls():
    """Three vertical sliders on a grid of 16, as one outline, so that see-through colours stay even."""
    path = ""
    for x, y in ((3, 10.25), (8, 5.25), (13, 9)):
        path += (f"M{x - .75} 1.75a.75.75 0 0 1 1.5 0V{y - 1.5}h-1.5zM{x - .75} {y + 1.5}h1.5V14.25a.75.75 0 0 1-1.5 0z"
                 f"M{x} {y - 2.25}a2.25 2.25 0 0 1 0 4.5a2.25 2.25 0 0 1 0-4.5zM{x} {y - .85}a.85.85 0 0 0 0 1.7a.85.85 0 0 0 0-1.7z")
    return path


def note(kind, width, height):
    """An "i" or a "!" in a circle."""
    x, y = width / 2, height / 2
    if kind == "warning":
        return (f'<circle cx="{x:g}" cy="{y:g}" r="{min(x, y):g}" fill="#{bytes(icons.PRIMARY).hex()}"/>'
                f'<path fill="#fff" d="M{x - 1:g} {y - 5:g}h2v6h-2zm0 8h2v2h-2z"/>')
    return (f'<path fill-rule="evenodd" d="M{x:g} {y - 7.5:g}a7.5 7.5 0 1 1 0 15 7.5 7.5 0 0 1 0-15zm0 1.5a6 6 0 1 0 0 12 6 6 0 0 0 0-12z'
            f'm-.75 1.75h1.5v1.5h-1.5zm0 3h1.5v5h-1.5z"/>')


def paths(name, text):
    """[(the whole tag, its outline)] for every path in an SVG file."""
    found = re.findall(r'(<path\b[^>]*?\bd="([^"]*)"[^>]*?/>)', text)
    if not found:
        raise PictureError(f"{name}: no shapes in the SVG file")
    return found


def one_path(name, text, start):
    found = [(tag, outline) for tag, outline in paths(name, text) if outline.startswith(start)]
    if len(found) != 1:
        raise PictureError(f"{name}: Firefox changed this picture")
    return found[0]


def stars(tree):
    """Take the four-pointed stars away."""
    for name, colour in CONTROLS.items():
        size, _, _, width, _ = frame(name, tree.upstream(name))
        fill = IN_TEXT_COLOUR if colour == "text" else f' fill="#{bytes(icons.PRIMARY).hex()}"'
        scale = f' transform="scale({width / 16:g})"' if width != 16 else ""
        tree.write(name, drawing(size, f'<path{scale} d="{controls()}"/>', fill))
    for name, start in WITHOUT_STAR.items():
        text = tree.upstream(name)
        tree.write(name, text.replace(one_path(name, text, start)[0], ""))
    for name, (start, square, right) in GRID.items():
        text = tree.upstream(name)
        shape = one_path(name, text, square)[0]
        tree.write(name, text.replace(one_path(name, text, start)[0], shape.replace("<path ", f'<path transform="translate({right:g})" ')))
    for name, kind in NOTES.items():
        size, _, _, width, height = frame(name, tree.upstream(name))
        tree.write(name, drawing(size, note(kind, width, height)))
    for name in AVATARS:
        size, _, _, width, _ = frame(name, tree.upstream(name))
        half = width / 2
        tree.write(name, drawing(size, f'<circle cx="{half:g}" cy="{half:g}" r="{half:g}" fill="context-fill"/><g fill="context-stroke">'
                                 + icons.svg_boat(half, half, 0.6 * width, "gap", small=width <= icons.SMALL) + "</g>"))
    for folder in (TOOLKIT, SKIN, "browser/components/", "toolkit/components/", NEW_TAB):
        for base, folders, names in os.walk(tree.path(folder)):
            folders[:] = [f for f in folders if f not in ("test", "tests", "docs")]
            for file in names:
                name = os.path.relpath(os.path.join(base, file), tree.path(".")).replace(os.sep, "/")
                if "sparkle" in file and file.endswith((".svg", ".png", ".webp", ".avif")) and name not in STARS:
                    raise PictureError(f"{name}: Firefox has a new picture with a star. Give it another one")


def masks(tree):
    """The mask and its two eyes come from the one private-window sign that has no ears."""
    text = tree.upstream(MASK)
    shapes = re.findall(r'<path fill="#(FFFFFF|8000D7)" d="([^"]+)"/>', text)
    if [colour for colour, _ in shapes] != ["FFFFFF", "8000D7", "8000D7"] or 'viewBox="0 0 20 20"' not in text:
        raise PictureError(f"{MASK}: Firefox changed this picture")
    hull = "#" + bytes(icons.DEEP).hex()
    tree.write(MASK, text.replace("#8000D7", hull))
    mask = " ".join(path for _, path in shapes)
    badge, favicon, sign_ = MASKS
    for name, edge in ((badge, '<circle cx="24" cy="24" r="22.5" fill="none" stroke="context-stroke transparent" stroke-width="3"/>'),
                       (favicon, "")):
        size, _, _, width, _ = frame(name, tree.upstream(name))
        fill = f"context-fill {hull}" if edge else hull
        tree.write(name, drawing(size, f'<g transform="scale({width / 48:g})"><circle cx="24" cy="24" r="24" fill="{fill}"/>'
                                       f'<path transform="scale(2.4)" fill="#fff" fill-rule="evenodd" d="{mask}"/>{edge}</g>'))
    size, _, _, width, _ = frame(sign_, tree.upstream(sign_))
    tree.write(sign_, drawing(size, f'<path transform="scale({width / 20:g})" fill-rule="evenodd" d="{mask}"/>',
                              IN_TEXT_COLOUR))


def apply(tree):
    """Returns the number of changed pictures."""
    for name in BOAT + SCENE:
        size, x, y, width, height = frame(name, tree.upstream(name))
        if name in SCENE:
            body = scene_svg(x, y, width, height)
        else:
            body = icons.svg_boat(x + width / 2, y + height / 2, min(0.92 * height, 1.2 * width), small=height <= icons.SMALL)
        tree.write(name, drawing(size, body))
    for name, (width, height) in SCENE_PNG.items():
        if icons.dimensions(name, tree.upstream(name).encode("latin-1")) != (width, height):
            raise PictureError(f"{name}: Firefox changed the size of this picture")
        tree.write(name, scene_png(width, height).decode("latin-1"))
    for name, kind in SIGNS.items():
        size, _, _, width, height = frame(name, tree.upstream(name))
        tree.write(name, drawing(size, sign(kind, width, height), IN_TEXT_COLOUR))
    masks(tree)
    stars(tree)
    for name in EMPTY:
        tree.write(name, drawing(frame(name, tree.upstream(name))[0], ""))
    for name in RECOLOURED:
        text = tree.upstream(name)
        new = recolour(text)
        if new == text:
            raise PictureError(f"{name}: nothing to recolour; review the picture")
        tree.write(name, new)
    return len(BOAT + SCENE + MASKS + EMPTY + RECOLOURED + STARS) + len(SCENE_PNG) + len(SIGNS) + 1
