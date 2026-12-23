"""Brizo's pictures inside the browser, in place of Firefox's logo and mascot.

apply-branding.py calls apply(). The branding folder (generate_icons.py) covers the application
icons and the logo of the New Tab page. Firefox also has its logo and its fox in many other places:
empty lists, error pages, Settings, the add-ons manager, side panels. This happens to them:

  BOAT, SCENE, SIGNS   are drawn new: the sailboat, the sailboat on two waves, one-colour signs
  RECOLOURED           generic drawings, such as shields, keep their shape and get Brizo's blues
  MASKS                private windows get Firefox's older mask, the one without fox ears
  EMPTY                one decoration in the shape of a fox tail is left out

A new picture always keeps the size of the one it replaces, so no layout changes. If Firefox removes
or renames a file, apply() stops, because the new file would show the fox again. Pictures of
features that Brizo has switched off (welcome tour, promotions, AI window, accounts) are not listed.
"""
import colorsys
import functools
import re

import generate_icons as icons

TOOLKIT = "toolkit/themes/shared/"
SKIN = "browser/themes/shared/"
NEW_TAB = "browser/extensions/newtab/data/content/assets/"
DEVTOOLS = "devtools/client/themes/images/"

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
    "browser/components/profiles/content/assets/kit-profiles-dark.svg",
    "browser/components/profiles/content/assets/kit-profiles-light.svg",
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
                              ' fill="context-fill" fill-opacity="context-fill-opacity"'))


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
        tree.write(name, drawing(size, sign(kind, width, height), ' fill="context-fill" fill-opacity="context-fill-opacity"'))
    masks(tree)
    for name in EMPTY:
        tree.write(name, drawing(frame(name, tree.upstream(name))[0], ""))
    for name in RECOLOURED:
        text = tree.upstream(name)
        new = recolour(text)
        if new == text:
            raise PictureError(f"{name}: nothing to recolour; review the picture")
        tree.write(name, new)
    return len(BOAT + SCENE + MASKS + EMPTY + RECOLOURED) + len(SCENE_PNG) + len(SIGNS) + 1
