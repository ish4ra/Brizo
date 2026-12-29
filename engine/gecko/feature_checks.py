"""Brizo's own features in the running browser.

smoke_test.py uses run() with an ordinary profile that has the default settings, and gets one result for
each of these checks:

  app_icon           The icon in the package and in the browser is the approved boat and nothing else: no
                     square or plate behind it, see-through up to the edge.
  no_ai_stars        "AI controls" in Settings and everything with the same sign has the neutral sliders.
  support_page       Settings has a page with exactly the four ways to support the project, the free one first.
  media_grabber      One click saves films from pages that work like the large websites: files that need the
                     session, pictures and sound in two files, HLS, DASH, encrypted pieces, and a player with a
                     protocol of its own. The new files play like the originals. See media_checks.py.
  media_protected    Media with DRM can't be saved, not even past the panel. See media_checks.py.
  chrome_extensions  A signed package for Chrome is checked and converted. The browser still refuses to
                     install the result, because it has no signature from Mozilla.
  pin_lock           A PIN is set, asked for, changed and removed. Behind the lock, nothing can be seen or used.
                     See lock_checks.py.
  pin_lock_start     A start with a PIN opens and loads nothing. smoke_test.py does this one with
                     lock_checks.py, because it needs starts of its own.
  own_code           Brizo's own code caused no error meanwhile.
  media_unfinished   The browser ends in the middle of two downloads and leaves nothing of them behind. This is
                     the last one. See media_checks.py.
  firefox_edition    The page finds the Firefox edition of a well-known extension for Chrome. It asks
                     addons.mozilla.org, so this one can be "not-verified", and never fails.

Everything else comes from this computer: small websites with made-up media, and a package that is signed
with a made-up key. Every result has the names and numbers that it is based on, and pictures are kept.
"""
import base64
import contextlib
import functools
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile

import brizo_pictures
import generate_icons
import lock_checks
import media_checks
from check_tools import script

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "..", "features", "crx-bridge", "tests"))
import crx_builder  # noqa: E402

CHECKS = ("app_icon", "no_ai_stars", "support_page", "media_grabber", "media_protected", "chrome_extensions",
          "pin_lock", "pin_lock_start", "own_code", "media_unfinished")
LINUX_SIZES = (16, 32, 48, 64, 128)
# {name in the browser: name in generate_icons.py}
LOGOS = {**{f"icon{size}.png": f"default{size}.png" for size in LINUX_SIZES},
         **{name: f"content/{name}" for name in ("about-logo.png", "about-logo@2x.png", "about-logo.svg",
                                                 "about-logo-private.png", "about-logo-private@2x.png")}}
UBLOCK = ("cjpalhdlnbpafiamejdnhcphjbkeiagm", "uBlock0@raymondhill.net")  # its names at Google and at Mozilla
SCRIPT_SECONDS = 120

READ_ICONS = """
  const [names] = arguments;
  const result = {};
  for (const name of names) {
    const address = `chrome://branding/content/${name}`;
    const data = await (await fetch(address)).arrayBuffer();
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
    const image = new Image();
    image.src = address;
    await image.decode();
    const {naturalWidth: width, naturalHeight: height} = image;
    const canvas = new OffscreenCanvas(width, height).getContext("2d", {willReadFrequently: true});
    canvas.drawImage(image, 0, 0);
    const pixels = canvas.getImageData(0, 0, width, height).data;
    let edge = 0, covered = 0;
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const alpha = pixels[4 * (y * width + x) + 3];
        covered += alpha / 255;
        if (!x || !y || x == width - 1 || y == height - 1) {
          edge = Math.max(edge, alpha);
        }
      }
    }
    result[name] = {sha256: digest.toHex(), edge, covered: covered / (width * height)};
  }
  return result;
"""

READ_SUPPORT = """
  openTab("about:preferences#support");
  const links = await until(() => {
    const found = shown(page(), "setting-group .support-card");
    const signs = found.flatMap(card => [...card.querySelectorAll("img")]);
    return found.length > 3 && signs.every(({naturalWidth}) => naturalWidth) &&
      found.every(card => words(card.querySelector(".support-name"))) && found;
  });
  const pane = page().getElementById("mainPrefPane");
  return {
    menu: shown(page(), "#category-support").map(words),
    links: (links || []).map(card => ({href: card.href, label: words(card.querySelector(".support-name"))})),
    others: shown(pane, "a[href]:not(.support-card)").map(({href}) => href),
  };
"""

READ_AI_SIGN = """
  openTab("about:preferences#ai");
  // The entry in the menu, and the heading of the page
  const places = ["#category-ai-features", "setting-pane[data-category=paneAi] moz-page-header"];
  const read = () => places.map(place => shown(page(), place)[0]?.iconSrc || "");
  await until(() => read().every(Boolean));
  const signs = read();
  const pictures = {};
  for (const address of new Set([...signs, "chrome://global/skin/icons/highlights.svg"].filter(Boolean))) {
    pictures[address] = await (await fetch(address)).text();
  }
  return {signs, pictures};
"""

CHECK_PACKAGE = """
  const [address] = arguments;
  const {ChromeExtensions} = load(`${OWN}ChromeExtensions.sys.mjs`);
  const isTaken = ChromeExtensions.take(window, address);
  const bridge = await until(() => page()?.querySelector("extension-bridge"));
  const report = await until(() => shown(bridge, ".report")[0]);
  const verdict = await until(() => shown(report, "moz-message-bar").find(({heading}) => heading));
  return {
    isTaken,
    address: gBrowser.selectedBrowser.currentURI.spec,
    error: bridge?.report?.error ?? null,
    name: report && words(report.querySelector("strong")),
    verdict: verdict && {type: verdict.type, heading: verdict.heading},
    findings: shown(report, ".findings code").map(words),
  };
"""

CONVERT_PACKAGE = """
  const [source, target] = arguments;
  const {BasePromiseWorker} = load("resource://gre/modules/PromiseWorker.sys.mjs");
  const {AddonManager} = load("resource://gre/modules/AddonManager.sys.mjs");
  const {FileUtils} = load("resource://gre/modules/FileUtils.sys.mjs");
  const worker = new BasePromiseWorker("chrome://browser/content/additions/crx/worker.mjs", {type: "module"});
  await worker.post("check", [source]);
  await worker.post("save", [target]);
  worker.terminate();
  const install = await AddonManager.getInstallForFile(new FileUtils.File(target));
  return {
    error: AddonManager.errorToString(install.error),
    isRefused: install.error == AddonManager.ERROR_SIGNEDSTATE_REQUIRED,
    isInstallable: install.state == AddonManager.STATE_DOWNLOADED,
  };
"""

FIND_EDITION = """
  const [chromeId] = arguments;
  openTab(`about:chrome-extensions?link=https://chromewebstore.google.com/detail/${chromeId}`);
  const edition = await until(() => {
    const {edition} = page()?.querySelector("extension-bridge") ?? {};
    return (edition === null || typeof edition == "object") && {found: edition};
  }, 40);
  const {id = null, name = null, error = !edition} = edition?.found ?? {};
  const icon = id && await until(() => page().querySelector(".edition img")?.naturalWidth, 15);
  return {id, name, error: !!error, icon: !!icon};
"""

READ_ERRORS = """
  const errors = Services.console.getMessageArray()
    .filter(message => message instanceof Ci.nsIScriptError && !(message.flags & Ci.nsIScriptError.warningFlag))
    .map(({errorMessage, sourceName, lineNumber}) => [errorMessage, sourceName, lineNumber]);
  // What modules report with console.error()
  const reports = Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents()
    .filter(({level}) => level == "error")
    .map(event => [event.arguments.map(String).join(" "), event.filename, event.lineNumber]);
  return [...errors, ...reports].filter(([, file]) => file.includes("/additions/"))
    .map(([text, file, line]) => `${text} (${file.split("/").at(-1)}:${line})`);
"""


EXTENSION = {
    "manifest.json": {"manifest_version": 3, "name": "Test notes", "version": "1.2", "permissions": ["storage", "sidePanel"],
                      "background": {"service_worker": "background.js"}, "action": {}},
    "background.js": "chrome.sidePanel.setOptions({enabled: true}); chrome.storage.local.get();",
}


# ----------------------------------------------------------------------------------------- the checks
# Each returns (problems, what it has seen).

def packaged_icon(program, resources, drawn):
    """Is the icon that the system shows the one from generate_icons.py, byte for byte?"""
    def read(*parts):
        with open(os.path.join(*parts), "rb") as f:
            return f.read()
    if program.lower().endswith(".exe"):
        # Windows keeps the pictures of an .ico file one by one, but unchanged, inside the program.
        content = read(program)
        return [f"the program does not have {name} in size {size}" for name in ("firefox.ico", "pbmode.ico")
                for size, picture in ico_pictures(drawn[name]) if picture not in content]
    if os.path.basename(resources) == "Resources":
        problems = [] if read(resources, "firefox.icns") == drawn["firefox.icns"] else ["firefox.icns is not the boat"]
        # macOS would prefer this file, and it would show Firefox's drawing.
        return problems + (["there is an Assets.car"] if os.path.exists(os.path.join(resources, "Assets.car")) else [])
    folder = os.path.join(resources, "browser", "chrome", "icons", "default")
    return [f"default{size}.png is not the boat" for size in LINUX_SIZES
            if read(folder, f"default{size}.png") != drawn[f"default{size}.png"]]


def ico_pictures(data):
    """[(size, picture)] of an .ico file."""
    pictures = []
    for at in range(6, 6 + 16 * int.from_bytes(data[4:6], "little"), 16):
        length, start = (int.from_bytes(data[at + i:at + i + 4], "little") for i in (8, 12))
        pictures.append((data[at] or 256, data[start:start + length]))
    return pictures


def app_icon(m, _shoot, program, resources, composed):
    drawn = generate_icons.build()
    is_foreign = composed and program.lower().endswith(".exe")  # Mozilla's program with Mozilla's icon
    problems = [] if is_foreign else packaged_icon(program, resources, drawn)
    icons = m.chrome_js(script(READ_ICONS), [list(LOGOS)])
    for name, icon in icons.items():
        if icon["sha256"] != hashlib.sha256(drawn[LOGOS[name]]).hexdigest():
            problems.append(f"{name} is not the approved boat")
        if icon["edge"]:
            problems.append(f"{name} is not see-through at its edge ({icon['edge']} of 255)")
        if not 0.2 < icon["covered"] < 0.6:  # a square or a plate would fill it
            problems.append(f"{name} is filled to {icon['covered']:.0%}")
    return problems, "the boat alone, see-through up to the edge; so much of the picture is filled: " + ", ".join(
        f"{name} {icon['covered']:.0%}" for name, icon in icons.items())


def no_ai_stars(m, shoot):
    found = m.chrome_js(script(READ_AI_SIGN))
    shoot("settings-ai-controls")
    problems = [] if all(found["signs"]) else [f"the menu and the page of AI controls have these signs: {found['signs']}"]
    problems += [f"{address} does not show the sliders" for address, picture in found["pictures"].items()
                 if brizo_pictures.controls() not in picture]
    return problems, f"AI controls has the sliders ({', '.join(found['pictures'])})"


def support_page(m, shoot, names):
    found = m.chrome_js(script(READ_SUPPORT))
    shoot("settings-support")
    # The free way comes first.
    wanted = [names[key] for key in ("REPOSITORY_URL", "GITHUB_SPONSORS_URL", "PATREON_URL", "KOFI_URL")]
    links = [link["href"] for link in found["links"]]
    problems = [] if links == wanted else [f"the links are {links}, not {wanted}"]
    if found["others"]:
        problems.append(f"the page has other links as well: {found['others']}")
    if found["menu"] != [f"Support {names['APP_NAME']}"]:
        problems.append(f"the menu says {found['menu']}")
    return problems, ", ".join(f"{link['label']}: {link['href']}" for link in found["links"])


def chrome_extensions(m, shoot, folder):
    source, target = os.path.join(folder, "Test notes.crx"), os.path.join(folder, "converted.xpi")
    with open(source, "wb") as f:
        f.write(crx_builder.make_crx(EXTENSION))
    # The browser makes the address, because it knows what paths look like on this system.
    address = m.chrome_js("return PathUtils.toFileURI(arguments[0]);", [source])
    found = m.chrome_js(script(CHECK_PACKAGE), [address])
    shoot("chrome-extensions")
    problems = []
    if not found["isTaken"] or found["address"].split("?")[0] != "about:chrome-extensions":
        problems.append(f"the package opened {found['address']}")
    if found["error"] or found["name"] != "Test notes" or not found["verdict"] or "sidePanel" not in str(found["findings"]):
        problems.append(f"the report is {found}")
    result = m.chrome_js(script(CONVERT_PACKAGE), [source, target])
    if not result["isRefused"] or result["isInstallable"]:
        problems.append(f"the browser did not refuse an add-on without a signature: {result['error']}")
    with zipfile.ZipFile(target) as package:
        manifest = json.loads(package.read("manifest.json"))
    if not manifest.get("browser_specific_settings", {}).get("gecko", {}).get("id"):
        problems.append("the converted package has no ID for Firefox")
    verdict = found["verdict"] or {}
    return problems, f"{found['name']}: {verdict.get('heading')}; converted; installing it: {result['error']}"


def own_code(m):
    errors = m.chrome_js(script(READ_ERRORS))
    return errors, "no error message from it"


def firefox_edition(m, shoot):
    """(status, detail). Mozilla decides what its list says, so a different answer is no fault of Brizo."""
    chrome, firefox = UBLOCK
    found = m.chrome_js(script(FIND_EDITION), [chrome])
    shoot("firefox-edition")
    if found["id"] == firefox:
        icon = "its icon is shown" if found["icon"] else "its icon did not arrive in time"
        return "pass", f"{chrome} is {found['name']} ({firefox}) for Firefox; {icon}"
    return "not-verified", "addons.mozilla.org gave no answer" if found["error"] else f"addons.mozilla.org says {found['id']}"


@contextlib.contextmanager
def run(m, program, resources, names, report, composed=False):
    """All checks. The browser has to end inside of `with`.
    `m`: a Marionette session in the chrome context. `resources`: the folder with application.ini."""
    m.allow(SCRIPT_SECONDS)

    def shoot(name):
        try:
            with open(os.path.join(report.out, f"{name}.png"), "wb") as f:
                f.write(base64.b64decode(m.cmd("WebDriver:TakeScreenshot", {"full": False})["value"]))
        except Exception as e:  # noqa: BLE001
            print(f"no picture of {name}: {e}")

    def attempt(name, check, or_else="fail"):
        try:
            check()
        except Exception as e:  # noqa: BLE001
            report.record(name, or_else, f"{type(e).__name__}: {e}")
        try:
            m.chrome_js(script("closeTabs();"))
        except Exception as e:  # noqa: BLE001
            print(f"after {name}: {e}")  # The next check says what is wrong.

    folder = tempfile.mkdtemp(prefix="brizo-features-")
    checks = {
        "app_icon": functools.partial(app_icon, program=program, resources=resources, composed=composed),
        "no_ai_stars": no_ai_stars,
        "support_page": functools.partial(support_page, names=names),
        "media_grabber": functools.partial(media_checks.media_grabber, folder=folder),
        "media_protected": functools.partial(media_checks.media_protected, folder=folder),
        "chrome_extensions": functools.partial(chrome_extensions, folder=folder),
    }
    try:
        for name, check in checks.items():
            attempt(name, lambda: report.judge(name, *check(m, shoot)))  # noqa: B023
        attempt("firefox_edition", lambda: report.record("firefox_edition", *firefox_edition(m, shoot)), "not-verified")
        # If the lock doesn't open again, nothing after it can work.
        attempt("pin_lock", lambda: report.judge("pin_lock", *lock_checks.pin_lock(m, shoot)))
        attempt("own_code", lambda: report.judge("own_code", *own_code(m)))
        with media_checks.unfinished(m, folder) as result:
            yield
        report.judge("media_unfinished", *result())
    finally:
        shutil.rmtree(folder, ignore_errors=True)
