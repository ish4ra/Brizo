# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Which of Chrome's extension permissions and APIs work in Gecko.

Two sources: gecko_api.json has every name that Gecko knows, taken from Firefox's own schemas.
KNOWN below adds what a list of names can't tell: what the user loses, and whether Brizo could
fill the gap later. A name in neither of them is reported as unsupported.
"""
import dataclasses
import enum
import json
import pathlib

GECKO = json.loads(pathlib.Path(__file__).with_name("gecko_api.json").read_text(encoding="utf-8"))


class Support(enum.Enum):
    """From best to worst."""
    NATIVE = "native"
    CAVEAT = "works differently"
    SHIMMABLE = "needs a shim"
    UNSUPPORTED = "not supported"

    def __lt__(self, other):
        order = list(Support)
        return order.index(self) < order.index(other)


@dataclasses.dataclass(frozen=True)
class Assessment:
    support: Support
    effect: str = ""  # what the user notices
    plan: str = ""  # how a shim could work; no shim exists yet


CAVEAT, SHIM, NONE = Support.CAVEAT, Support.SHIMMABLE, Support.UNSUPPORTED
CHROMEOS = "It only exists on ChromeOS devices."
CHROME_APP = "It was made for Chrome Apps, which Chrome has given up as well."
COMPANY = "It only works on devices that a company manages with Chrome."

KNOWN = {name: Assessment(*value) for name, value in {
    # Another API of Gecko does the same job.
    "sidePanel": (SHIM, "The extension controls its side panel in a way that Brizo's sidebar doesn't understand yet.",
                  "setOptions({path}) -> sidebarAction.setPanel(); getOptions() -> sidebarAction.getPanel(); "
                  "open() -> sidebarAction.open(); close() -> sidebarAction.close(); "
                  "setPanelBehavior({openPanelOnActionClick}) -> action.onClicked with sidebarAction.toggle()"),
    "declarativeContent": (SHIM, "The toolbar button doesn't switch itself on and off from page to page.",
                           "check the rules in tabs.onUpdated and call action.enable() or action.disable()"),
    "tts": (SHIM, "Nothing is read aloud.", "speak(), stop() and getVoices() -> speechSynthesis of the web platform"),
    "dom": (SHIM, "Content inside some page components isn't found.",
            "openOrClosedShadowRoot(element) -> element.openOrClosedShadowRoot"),
    **{name: (SHIM, "The proxy isn't switched, because Gecko describes proxy settings differently.",
              "translate ProxyConfig (mode, rules, pacScript) to Gecko's proxyType, http, ssl, socks and "
              "autoConfigUrl; onProxyError -> onError") for name in ("proxy", "proxy.settings")},
    "notifications.update": (SHIM, "Notifications aren't updated.",
                             "notifications.create() with the same ID replaces a notification"),
    "notifications.getPermissionLevel": (SHIM, "A check for the notification permission fails.",
                                         'always answer "granted"'),
    "storage.session.setAccessLevel": (SHIM, "Scripts in web pages can't read the extension's session data.",
                                       "answer the content scripts through runtime.sendMessage()"),

    # Works, or fails without much harm.
    "background": (CAVEAT, "The extension stops when Brizo is closed. In Chrome it may keep running."),
    **{name: (CAVEAT, "The browser's own list of downloads stays visible.")
       for name in ("downloads.ui", "downloads.setShelfEnabled", "downloads.setUiOptions")},
    "favicon": (CAVEAT, "Website icons may be missing in the extension."),
    **{name: (CAVEAT, "Signing in may fail, because the sign-in service has to return to another address in Gecko.")
       for name in ("identity.launchWebAuthFlow", "identity.getRedirectURL")},

    # Tied to Google's services.
    "identity": (NONE, "Signing in with the Google account of the browser doesn't work."),
    "identity.email": (NONE, "The extension can't see the e-mail address of a Google account."),
    **{name: (NONE, "Messages that are sent through Google's servers don't arrive.") for name in ("gcm", "instanceID")},
    **{name: (NONE, "The Chrome Web Store can't be controlled.") for name in ("webstore", "webstorePrivate")},

    # Missing in Gecko.
    "debugger": (NONE, "The extension can't control tabs through Chrome's debugger."),
    "offscreen": (NONE, "Work that the extension does in a hidden page fails, such as playing sound or "
                        "reading the clipboard."),
    "tabCapture": (NONE, "Sound and video of a tab can't be recorded."),
    "desktopCapture": (NONE, "The screen can't be recorded."),
    "pageCapture": (NONE, "Pages can't be saved as MHTML files."),
    "contentSettings": (NONE, "Website settings such as cookies or JavaScript can't be changed."),
    "fontSettings": (NONE, "The browser's fonts can't be changed."),
    "readingList": (NONE, "The reading list can't be used."),
    "ttsEngine": (NONE, "The extension can't offer voices for reading aloud."),
    "power": (NONE, "The computer can't be kept awake."),
    "system": (NONE, "Information about the processor, memory, displays or disks is missing."),
    "processes": (NONE, "Information about the browser's processes is missing."),
    "printerProvider": (NONE, "The extension can't offer printers."),
    "webAuthenticationProxy": (NONE, "Security keys can't be used through a remote desktop."),
    "devtools.recorder": (NONE, "The extension can't extend Chrome's Recorder panel."),
    "devtools.performance": (NONE, "The extension can't extend Chrome's Performance panel."),
    "experimental": (NONE, "Chrome's experimental extension functions are missing."),

    "enterprise": (NONE, COMPANY),
    **{name: (NONE, CHROMEOS) for name in (
        "accessibilityFeatures", "audio", "certificateProvider", "documentScan", "fileBrowserHandler",
        "fileSystemProvider", "input", "login", "loginState", "networking", "platformKeys", "printing",
        "printingMetrics", "systemLog", "virtualKeyboard", "vpnProvider", "wallpaper")},
    **{name: (NONE, CHROME_APP) for name in (
        "app", "bluetooth", "bluetoothLowEnergy", "bluetoothSocket", "fileSystem", "hid", "mdns", "mediaGalleries",
        "serial", "socket", "sockets", "syncFileSystem", "usb")},
}.items()}


# "identity.email" is a part of the API "identity", but "devtools.recorder" is an API of its own.
NAMESPACES = {*GECKO["apis"], *(name for name in KNOWN if name.split(".")[0] not in GECKO["apis"])}


def namespace_of(name):
    """Split "devtools.panels.create" into ("devtools.panels", "create")."""
    parts = name.split(".")
    for size in range(min(len(parts), 2), 0, -1):
        namespace = ".".join(parts[:size])
        if namespace in NAMESPACES:
            return namespace, ".".join(parts[size:])
    return None, name


def exists_in_gecko(name, manifest_version):
    """Whether Gecko has this function, event or value. Only its first level is checked: "storage.local", not
    "storage.local.get"."""
    namespace, member = namespace_of(name)
    api = GECKO["apis"].get(namespace)
    if api is None or not api["manifest"][0] <= manifest_version <= api["manifest"][1]:
        return False
    member = member.split(".")[0]
    return not member or member in api["members"] or member in api[f"mv{manifest_version}_only"]


def assess(name, manifest_version=3):
    """Assess a permission or an API: "tabs", "sidePanel", "identity.getAuthToken", "enterprise.deviceAttributes"."""
    if name in KNOWN:
        return KNOWN[name]
    if name in GECKO["permissions"] or name in GECKO["optional_permissions"] or exists_in_gecko(name, manifest_version):
        return Assessment(Support.NATIVE)
    parts = name.split(".")
    for size in range(len(parts) - 1, 0, -1):
        parent = ".".join(parts[:size])
        if parent in KNOWN:
            return KNOWN[parent]
    return Assessment(NONE, f"Gecko has no {name}. The parts of the extension that need it fail.")
