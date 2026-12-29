"""A tiny stand-in for an unpacked Firefox source tree.

It holds the few lines of Firefox 161 that Brizo's scripts replace or look up, written out here
independently of the scripts, plus empty pictures with the right dimensions. It lets the tests run
in seconds without a 5 GB download. The real tree is checked by every build: apply-branding.py and
apply-patches.sh stop if a text has changed.
"""
import atexit
import functools
import importlib.util
import json
import os
import re
import shutil
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
GECKO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(GECKO))
sys.path.insert(0, GECKO)

import brand  # noqa: E402
import brizo_pictures  # noqa: E402
import brizo_theme  # noqa: E402
import generate_icons as icons  # noqa: E402
import mar  # noqa: E402


def load_script(name):
    """Import a script whose file name is not a Python identifier."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(GECKO, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MPL = ("# This Source Code Form is subject to the terms of the Mozilla Public\n"
       "# License, v. 2.0. If a copy of the MPL was not distributed with this\n"
       "# file, You can obtain one at http://mozilla.org/MPL/2.0/.\n")

FILES = {
    "browser/config/version.txt": brand.load_upstream()["FIREFOX_VERSION"] + "\n",
    "browser/moz.configure": (
        'imply_option("MOZ_PROFILE_MIGRATOR", True)\n\n\nimply_option("MOZ_APP_VENDOR", "Mozilla")\n'
        'imply_option("MOZ_APP_ID", "{ec8030f7-c20a-464f-9b0e-13a3a9e97384}")\n'),
    "browser/app/moz.build": (
        '    extra_files = [\n        (f"{branding}/document.icns", "Resources/document.icns"),\n'
        '        (f"{branding}/Assets.car", "Resources/Assets.car"),\n    ]\n'),
    "browser/app/macbuild/Contents/Info.plist.in": (
        "\t<key>CFBundleIconFile</key>\n\t<string>firefox.icns</string>\n"
        "\t<key>CFBundleIconName</key>\n\t<string>AppIcon</string>\n"
        "\t<key>CFBundleIdentifier</key>\n\t<string>@MOZ_MACBUNDLE_ID@</string>\n"),
    "browser/installer/package-manifest.in": (
        "@RESPATH@/document.icns\n@RESPATH@/Assets.car\n@BINPATH@/@MOZ_APP_NAME@.exe\n"
        "@BINPATH@/firefox.VisualElementsManifest.xml\n@BINPATH@/private_browsing.exe\n\n"
        "#if defined(DESKTOP_LAUNCHER_ENABLED)\n@BINPATH@/desktop-launcher/desktop-launcher@BIN_SUFFIX@\n"
        "#endif\n\n#if defined(XP_WIN) && defined(MOZ_DEFAULT_BROWSER_AGENT)\n@BINPATH@/default-browser-agent@BIN_SUFFIX@\n"
        "#endif\n\n#if defined(BUILT_BY_MOZILLA)\n@RESPATH@/distribution/*\n#endif\n"
        "@RESPATH@/browser/confused_fox.pdf\n@RESPATH@/browser/blank.pdf\n"
        "@RESPATH@/browser/components/shell/assets/kit.gif\n"),
    "browser/components/shell/ShellService.sys.mjs": (
        '      const openWithArg = this.getBundledPdfFile("confused_fox.pdf").path;\n'),
    "browser/components/moz.build": 'DIRS += [\n    "about",\n    "aboutwelcome",\n    "asrouter",\n]\n',
    "browser/branding/branding-common.mozbuild": (
        '        FINAL_TARGET_FILES[".."] += [\n            "firefox.VisualElementsManifest.xml",\n'
        '            "private_browsing.VisualElementsManifest.xml",\n        ]\n'),
    "browser/app/distribution/moz.build": (
        'DIST_SUBDIR = ""\n\nif CONFIG["BUILT_BY_MOZILLA"]:\n    FINAL_TARGET_FILES.distribution += [\n'
        '        "distribution.ini",\n    ]\n'),
    "browser/app/distribution/distribution.ini": (
        "[Global]\nid=mozilla-official\nversion=1.0\nabout=Mozilla Firefox Official Build"),
    "browser/app/module.ver": (
        "WIN32_MODULE_COMPANYNAME=Mozilla Corporation\nWIN32_MODULE_COPYRIGHT=\xa9Firefox and Mozilla "
        "Developers; available under the MPL 2 license.\nWIN32_MODULE_PRODUCTNAME=@MOZ_APP_DISPLAYNAME@\n"),
    "browser/app/firefox.exe.manifest": (
        '<assemblyIdentity\n        name="Firefox"\n        type="win32"\n/>\n'
        "<description>Firefox</description>\n"
        '<supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>\n'),
    "browser/installer/windows/nsis/defines.nsi.in": (
        '!define AppName               "Firefox"\n!define AppVersion            "@APP_VERSION@"\n'
        '!define DDEApplication        "Firefox"\n!define AppRegName            "Firefox"\n\n'
        '!define BrandProductName      "Firefox"\n'),
    "browser/components/shell/WindowsDefaultBrowser.cpp": (
        '#include <windows.h>\n\n#define APP_REG_NAME_BASE L"Firefox-"\n'),
    "toolkit/locales/en-US/toolkit/branding/brandings.ftl": (
        "-mozilla-vpn-brand-name = Mozilla VPN\n-screenshots-brand-name = Firefox Screenshots\n"
        "-translations-brand-name = Firefox Translations\n-relay-brand-name = Firefox Relay\n"
        "-firefox-suggest-brand-name = Firefox Suggest\n-firefox-home-brand-name = Firefox Home\n"
        "-firefoxview-brand-name = Firefox View\n-firefoxlabs-brand-name = Firefox Labs\n"),
    # The updater.
    "build/application.ini.in": (
        "#if MOZ_UPDATER\n[AppUpdate]\nURL=https://@MOZ_APPUPDATE_HOST@/update/6/%PRODUCT%/%VERSION%/%BUILD_ID%/%BUILD_TARGET%/"
        "%LOCALE%/%CHANNEL%/%OS_VERSION%/%SYSTEM_CAPABILITIES%/%DISTRIBUTION%/%DISTRIBUTION_VERSION%/update.xml\n#endif\n"),
    "toolkit/mozapps/update/common/commonupdatedir.cpp": (
        '#  define OLD_ROOT_UPDATE_DIR_NAME "Mozilla"\n'
        '#  define ROOT_UPDATE_DIR_NAME "Mozilla-1de4eec8-1241-4177-a864-e594e8d1fb38"\n'),
    "toolkit/mozapps/installer/windows/nsis/common.nsh": (
        '      StrCpy $0 "$0\\Mozilla-1de4eec8-1241-4177-a864-e594e8d1fb38"\n'
        " *       (Typically c:\\ProgramData\\Mozilla-1de4eec8-1241-4177-a864-e594e8d1fb38)\n"),
    "toolkit/mozapps/update/updater/updater-common.build": (
        "for var in (\n    \"MAR_CHANNEL_ID\",\n    \"MOZ_APP_VERSION\",\n    \"ACCEPTED_MAR_CHANNEL_IDS\",\n):\n"
        "    DEFINES[var] = '\"%s\"' % CONFIG[var]\n"),
    "toolkit/mozapps/update/UpdateService.sys.mjs": (
        "  return (\n    versionComparison < 0 ||\n    (versionComparison == 0 && update.buildID == buildID)\n  );\n"),
    "toolkit/mozapps/update/updater/release_primary.der": "Mozilla's first certificate",
    "toolkit/mozapps/update/updater/release_secondary.der": "Mozilla's second certificate",
    "toolkit/mozapps/update/updater/updater.ico": "two grey arrows",
    "toolkit/mozapps/update/updater/updater.png": "two grey arrows",
    "toolkit/mozapps/update/updater/macbuild/Contents/Resources/updater.icns": "two grey arrows",
    "browser/base/content/aboutDialog.js": (
        '    distroField.style.display = "block";\n    let distroIdField = document.getElementById("distributionId");\n'
        '    distroIdField.value = distroId;\n    distroIdField.style.display = "block";\n  }\n'
        "    let channel = UpdateUtils.UpdateChannel;\n"),
    "browser/base/content/aboutDialog.xhtml": (
        '        aria-describedby="version distribution distributionId communityDesc contributeDesc trademark"\n'),
    "browser/components/preferences/config/about-firefox.mjs": (
        "      distributionId = distroString;\n      distribution = distroAbout;\n"
        '            controlAttrs: {\n              href: "https://connect.mozilla.org/",\n            },\n'),
    "browser/components/customizableui/CustomizableUI.sys.mjs": (
        '      "spring",\n      "downloads-button",\n      AppConstants.MOZ_DEV_EDITION ? "developer-button" : null,\n'),
    "browser/components/preferences/preferences.js": (
        'const CONFIG_PANES = Object.freeze({\n  containers: {\n    l10nId: "containers-section-header2",\n  },\n'
        '  privacy: {\n    groupIds: [\n      "securityPrivacyStatus",\n      "securityPrivacyWarnings",\n      "etpStatus",\n    ],\n  },\n'
        '});\n\nvar gLastCategory = { category: undefined, subcategory: undefined };\n'),
    "browser/components/preferences/config/privacy.mjs": (
        'import { SettingGroupManager } from "chrome://browser/content/preferences/config/SettingGroupManager.mjs";\n'),
    "browser/components/migration/FirefoxProfileMigrator.sys.mjs": (
        "    return [\n      places,\n      telemetry,\n      favicons,\n    ].filter(r => r);\n"),
    "browser/components/backup/resources/PreferencesBackupResource.sys.mjs": (
        '    const simpleCopyFiles = [\n      "user.js",\n      "chrome",\n      // Every saved wallpaper, not just the one on the page.\n'
        '      CUSTOM_WALLPAPER_FOLDER,\n    ];\n'
        '    const simpleCopyFiles = [\n      "user.js",\n      "chrome",\n      CUSTOM_WALLPAPER_FOLDER,\n    ];\n'),
    "browser/components/preferences/preferences.xhtml": (
        '  <link rel="stylesheet" href="chrome://browser/content/ipprotection/vpn-site-rules-list.css" />\n'
        '  <link rel="localization" href="browser/aiFeatures.ftl"/>\n' + "".join(
            f'      <html:moz-page-nav-button id="category-{name}"\n        data-l10n-id="pane-{name}-title{number}">\n'
            '      </html:moz-page-nav-button>\n' for name, number in (("downloads", "2"), ("about-firefox", "")))),
    "browser/base/content/browser-menubar.inc.xhtml": (
        '      <menuseparator id="aboutSeparator"/>\n      <menuitem id="aboutName"\n'
        '                data-l10n-id="menu-about"\n                appmenu-data-l10n-id="appmenu-about"/>\n'),
    "browser/base/content/browser-menubar.js": (
        '        case "aboutName":\n          openAboutDialog();\n          break;\n'),
    "browser/components/customizableui/content/panelUI.js": (
        '  ["feedbackPage", "helpSwitchDevice"],\n  ["aboutName", "menu_referralsPage"],\n];\n'
        '      case "appMenu_aboutName":\n        openAboutDialog();\n        break;\n'),
    "browser/locales/en-US/browser/menubar.ftl": (
        "menu-quit =\n    .label = Quit\n\nmenu-about =\n    .label = About { -brand-shorter-name }\n    .accesskey = A\n\n"),
    "browser/locales/en-US/browser/appmenu.ftl": (
        "appmenu-help-and-report-header =\n    .title = Help and Report\nappmenu-about =\n"
        "    .label = About { -brand-shorter-name }\n    .accesskey = A\n# The next entry\n"),
    # The add-ons manager
    "toolkit/mozapps/extensions/content/aboutaddons.html": (
        '    <link rel="localization" href="branding/brand.ftl" />\n'
        '    <link rel="localization" href="toolkit/about/aboutAddons.ftl" />\n'),
    "toolkit/mozapps/extensions/content/components/categories-box.mjs": (
        '        )}\n        <moz-page-nav-button\n          slot="secondary-nav"\n          id="preferencesButton"\n'
        '          href="about:preferences"\n        ></moz-page-nav-button>\n'),
    "toolkit/mozapps/extensions/content/aboutaddons-utils.mjs": (
        'const { AddonSettings } = ChromeUtils.importESModule(\n  "resource://gre/modules/addons/AddonSettings.sys.mjs"\n);\n'
        '    fp.appendFilter(filterName.value, "*.xpi;*.jar;*.zip");\n'
        "      for (let file of fp.files) {\n        let install = await AddonManager.getInstallForFile(file);\n      }\n"),
    "toolkit/mozapps/extensions/content/components/drag-drop-addon-installer.mjs": (
        'const { XPCOMUtils } = ChromeUtils.importESModule(\n  "resource://gre/modules/XPCOMUtils.sys.mjs"\n);\n'
        "    for (let url of urls) {\n      let install = await AddonManager.getInstallForURL(url);\n    }\n"),
    # Places with the star that stands for AI.
    "browser/components/firefoxview/firefoxview.html": (
        '      <moz-page-nav-button\n        view="recentbrowsing"\n'
        '        iconSrc="chrome://global/skin/icons/highlights.svg"\n      >\n'),
    "browser/components/sidebar/browser-sidebar.js": (
        '        name: "aichat",\n        iconUrl: "chrome://global/skin/icons/highlights.svg",\n'),
    "browser/components/genai/GenAI.sys.mjs": (
        '    return {\n      iconUrl: "chrome://global/skin/icons/highlights.svg",\n    };\n    panel,\n'
        '    iconSrc = "chrome://global/skin/icons/highlights.svg"\n  ) {\n'
        '    aiToggle.iconSrc = "chrome://global/skin/icons/highlights.svg";\n'),
    "browser/locales/en-US/browser/genai.ftl": (
        "genai-chatbot-summarize-sidebar-generic-subtitle = Right-click the sparkles button in the sidebar and choose it.\n"),
    "browser/locales/en-US/browser/profiles.ftl": (
        "sparkle-single-avatar-alt =\n    .alt = Sparkle\nstar-avatar-alt =\n    .alt = Star\nsparkle-single-avatar = Sparkle\n"
        "sparkle-single-avatar-tooltip =\n    .tooltiptext = Apply sparkle avatar\n"),
    "browser/extensions/newtab/content-src/components/Widgets/WidgetCelebration.jsx": (
        '          <svg viewBox="0 0 16 16">\n            <path d="M7 0h2v5.2h5.2v1.6H9v5.2H7v-5.2H1.8V5.2H7V0z" />\n          </svg>\n'),
    "browser/extensions/newtab/content-src/components/Widgets/Privacy/Privacy.jsx": (
        'const ICON_ASSETS = {\n  bolt: "widget-privacy-bolt.svg",\n  star: "widget-privacy-star.svg",\n};\n'),
}

BRANDING_TEXTS = {
    "moz.build": 'DIRS += ["content", "locales"]\n',
    "configure.sh": MPL + "\nMOZ_APP_DISPLAYNAME=Nightly\nMOZ_MACBUNDLE_ID=nightlyunofficial\n",
    "branding.nsi": (
        MPL + "\n# NSIS branding defines for unofficial builds.\n"
        '!define BrandFullNameInternal "Mozilla Developer Preview"\n'
        '!define BrandFullName         "Mozilla Developer Preview"\n'
        '!define CompanyName           "mozilla.org"\n'
        '!define URLInfoAbout          "https://www.mozilla.org"\n'
        '!define HelpLink              "https://support.mozilla.org"\n'
        '!define URLStubDownloadX86 "https://download.mozilla.org/?os=win&product=firefox-latest"\n'
        '!define CertNameDownload   "Mozilla Corporation"\n'),
    "content/moz.build": 'JAR_MANIFESTS += ["jar.mn"]\n',
    "content/jar.mn": "browser.jar:\n  content/branding/about.png\n",
    "content/aboutDialog.css": "#aboutDialogContainer { background-color: #130829; }\n",
    "content/about-wordmark.svg": '<svg xmlns="http://www.w3.org/2000/svg"><path d="m0 0"/></svg>\n',
    "content/firefox-wordmark.svg": '<svg xmlns="http://www.w3.org/2000/svg"><path d="m1 1"/></svg>\n',
    "locales/moz.build": 'JAR_MANIFESTS += ["jar.mn"]\n',
    "locales/jar.mn": "[localization] @AB_CD@.jar:\n",
    "locales/en-US/brand.ftl": MPL + "\n-brand-short-name = Nightly\n",
    "locales/en-US/brand.properties": MPL + "\nbrandShortName=Nightly\n",
    "pref/firefox-branding.js": 'pref("app.update.url.manual", "https://nightly.mozilla.org");\n',
    "firefox.VisualElementsManifest.xml": "<Application BackgroundColor='#14171a'/>\n",
    "private_browsing.VisualElementsManifest.xml": "<Application BackgroundColor='#14171b'/>\n",
    "stubinstaller/installing_page.css": "body {}\n",
    "stubinstaller/profile_cleanup_page.css": "body {}\n",
    "dsstore": "Nightly.app",
}


TOKEN_SHEETS = (brizo_theme.TOKENS, "browser/themes/shared/tabbrowser/tab.tokens.css",
                "toolkit/content/widgets/moz-box/moz-box.tokens.css")
LAYERS = ("@layer tokens-foundation, tokens-browser-theme, tokens-foundation-brand, tokens-foundation-nova, "
          "tokens-browser-theme-nova, tokens-foundation-brand-nova, tokens-prefers-contrast, "
          "tokens-prefers-contrast-nova, tokens-forced-colors, tokens-forced-colors-nova;\n")


def create_theme(root):
    """The places with colours. Like the preferences below, they come from Brizo's own lists: whether
    Firefox really has them is checked with the real source, by every build."""
    texts = {name: [old for old, _ in replacements] for name, replacements in brizo_theme.edits(brand.load()).items()}
    texts.update({name: list(colours) for name, colours in brizo_theme.RECOLOUR.items()})
    tokens = re.findall(r"^\s*(--[\w-]+):", brizo_theme.read("tokens.css"), re.M)
    texts[brizo_theme.TOKENS] = [f"    {name}: {'#764edd' if name == '--color-violet-50' else '#8f5fd9'};"
                                 for name in dict.fromkeys(tokens)]
    for name, lines in texts.items():
        write(root, name, "\n".join(lines) + "\n")
    for name in TOKEN_SHEETS:
        rest = "\n".join(texts.get(name, []))
        write(root, name, f"{LAYERS}\n:root {{\n  @layer tokens-foundation {{\n{rest}\n  }}\n}}\n")
    colours = {name: "#7b5ed7" for name in json.loads(brizo_theme.read("private-window.json"))}
    write(root, brizo_theme.PRIVATE_WINDOW, json.dumps({
        "name": "Firefox Nova Private Window", "description": "Nova theme for Private Window",
        "browser_specific_settings": {"gecko": {"id": "firefox-privatewindow@mozilla.org"}},
        "theme": {"colors": {}}, "dark_theme": {"colors": colours}}, indent=2))


def create_pictures(root):
    """Pictures with Firefox's logo or mascot. As with the colours, the names come from Brizo's list."""
    svg = '<svg xmlns="http://www.w3.org/2000/svg" %s><!-- Firefox mascot --><path fill="#ff7139" d="M1 1h9z"/></svg>\n'
    sizes = ('width="52" height="64"', 'width="300" height="200" viewBox="0 0 150 100"', 'viewBox="28 15 162 159"')
    for i, name in enumerate(brizo_pictures.BOAT + brizo_pictures.SCENE + brizo_pictures.EMPTY + tuple(brizo_pictures.SIGNS)):
        write(root, name, svg % sizes[i % 3])
    for name, (width, height) in brizo_pictures.SCENE_PNG.items():
        write(root, name, b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", width, height))
    for name in brizo_pictures.RECOLOURED:
        write(root, name, '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><path fill="#ff7139" d="M1 1h9z"/>'
                          '<path fill="#9059FF" d="M2 2h9z"/><path fill="#fff" d="M3 3h9z"/></svg>\n')
    write(root, brizo_pictures.MASK, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" width="20" height="20">\n'
          '  <circle fill="#8000D7" cx="10" cy="10" r="9.5"/>\n  <path fill="#FFFFFF" d="M1 1h18v9H1z"/>\n'
          '  <path fill="#8000D7" d="M4 4h3v3H4z"/>\n  <path fill="#8000D7" d="M12 4h3v3h-3z"/>\n</svg>\n')
    # Pictures with a star, which is a separate path where Brizo takes out only that.
    plain = '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d"%s><path d="M2 7l5-5 5 5-5 5z"/>%s</svg>\n'
    for i, name in enumerate((*brizo_pictures.CONTROLS, *brizo_pictures.NOTES)):
        write(root, name, plain % ((16, 16, ' viewBox="0 0 32 32"', "") if i % 2 else (20, 16, "", "")))
    for name in brizo_pictures.AVATARS:
        size = int(name.split("/")[-1].split("_")[0])
        write(root, name, plain % (size, size, f' viewBox="0 0 {size} {size}"', ""))
    for name, star in brizo_pictures.WITHOUT_STAR.items():
        write(root, name, plain % (16, 16, "", f'<path d="{star}l1 1z" /><path fill-rule="evenodd" d="M8 0h9z"/>'))
    for name, (star, square, _) in brizo_pictures.GRID.items():
        write(root, name, plain % (16, 16, "", f'<path fill-rule="evenodd" d="{square}h4z"/><path d="{star}l1 1z"/>'))
    for name, size in zip(brizo_pictures.MASKS, (48, 48, 16)):
        write(root, name, svg % f'width="{size}" height="{size}" viewBox="0 0 {size} {size}"')


def picture(name):
    """The first bytes of an image file, with Firefox's dimensions and nothing else."""
    if name in icons.PNG_FILES:
        _, width, height = icons.PNG_FILES[name]
        return b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", width, height)
    if name in icons.BMP_FILES:
        return b"BM" + bytes(16) + struct.pack("<ii", *icons.BMP_FILES[name])
    if name in icons.ICO_FILES:
        sizes = icons.ICO_FILES[name][2]
        return struct.pack("<HHH", 0, 1, len(sizes)) + b"".join(bytes([n % 256]) + bytes(15) for n in sizes)
    return b"upstream artwork"


def write(root, name, data):
    path = os.path.join(root, *name.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("latin-1"))


def create(root, apply_branding):
    for name, text in FILES.items():
        write(root, name, text)
    unofficial = "browser/branding/unofficial/"
    for name, text in BRANDING_TEXTS.items():
        write(root, unofficial + name, text)
    for name in icons.output_names() + sorted(icons.NOT_SHIPPED):
        write(root, unofficial + name, picture(name))

    create_theme(root)
    create_pictures(root)
    # Which preferences exist in Firefox was checked against the real source.
    prefs = "".join(f'pref("{name}", true);\n' for name in apply_branding.pref_names())
    write(root, "browser/app/profile/firefox.js", prefs)
    return root


@functools.lru_cache(maxsize=None)
def throwaway(name="beta"):
    """A signing key that exists only while the tests run: (key, folder with <name>.der)."""
    folder = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, folder)
    return mar.throwaway_key(os.path.join(folder, name + ".der")), folder


def contents(root):
    """{relative path: bytes} of a folder, without the bookkeeping in .brizo/."""
    found = {}
    for base, folders, names in os.walk(root):
        folders[:] = [f for f in folders if f != ".brizo"]
        for name in names:
            path = os.path.join(base, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, root).replace(os.sep, "/")] = f.read()
    return found
