#!/usr/bin/env python3
"""Turn an unpacked Firefox source tree into the source tree of Brizo.

    apply-branding.py <source-dir> [<platform> [<channel>]]

Everything that Brizo changes without a patch happens here:
  1. a branding folder, copied from Firefox's own "unofficial" branding, with Brizo's texts from
     branding/brizo/ and the icons that generate_icons.py draws from the sailboat;
  2. small, exact text replacements in Firefox's build files (edits() below);
  3. Brizo's pictures in place of Firefox's logo and mascot (brizo_pictures.py) and Brizo's colours
     (brizo_theme.py);
  4. Brizo's own parts of the browser (additions/), default preferences and distribution.ini;
  5. <source-dir>/mozconfig, if a platform is given (mozconfig.common + mozconfig.<platform>);
  6. with a channel (beta or stable), the updater: Firefox's own, with Brizo's keys, channel and
     address (updates.py). Without a channel the result is a test build that has no updater.

All names come from brand.json. The result is the same for every run, and running it again on the
same tree is safe. If Firefox changes a text that Brizo replaces, or drops a preference that Brizo
relies on, this script stops instead of building something half Brizo, half Firefox.
Python standard library only.
"""
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402
import brizo_pictures  # noqa: E402
import brizo_theme  # noqa: E402
import generate_icons as icons  # noqa: E402
import mar  # noqa: E402
import own_files  # noqa: E402
import updates  # noqa: E402

UPSTREAM_BRANDING = "browser/branding/unofficial"
# Brizo's own code becomes a component of the browser, next to Firefox's. The name says what it is
# and not whose it is, so that it can stay if the browser is ever renamed.
ADDITIONS = "browser/components/additions/"
TEXTS = "browser/locales/en-US/browser/"
# Firefox 161 has no brand.dtd any more. The template is only used if upstream still has the file.
ONLY_IF_UPSTREAM_HAS_IT = {"locales/en-US/brand.dtd"}
PLATFORMS = ("linux-x64", "macos-arm64", "windows-x64")
UPDATE_FOLDER = "-1de4eec8-1241-4177-a864-e594e8d1fb38"
UPDATER = "toolkit/mozapps/update/updater/"
# The updater is a program of its own, with a small window. It gets the icons of the app.
UPDATER_ICONS = {"updater.ico": "firefox.ico", "updater.png": "default48.png",
                 "macbuild/Contents/Resources/updater.icns": "firefox.icns"}

STAR = "chrome://global/skin/icons/highlights.svg"
CHAT = "chrome://browser/content/firefoxview/view-chats.svg"  # a speech bubble
# Brizo's own pages in Settings: id, sign, groups, and the entry of the list that it comes after. The
# file additions/content/<id>.mjs describes the page, and its texts are pane-<id>-title and <id>-header.
CONTENT = "chrome://browser/content/additions/"
MODULES = "moz-src:///browser/components/additions/"
BRIDGE = f'const {{ ChromeExtensions }} = ChromeUtils.importESModule(\n  "{MODULES}ChromeExtensions.sys.mjs"\n);\n'
PAGES = (("grabber", "media", ("grabberMain", "grabberFacts", "grabberExtra"), "downloads"),
         ("support", "heart", ("supportIntro", "supportFunds"), "about-firefox"))


class OverlayError(Exception):
    pass


def edits(v):
    """Exact replacements in Firefox's own files: {path: [(old, new), ...]}."""
    tile = '            "{}.VisualElementsManifest.xml",\n'
    return {
        # The vendor name decides where profiles are stored. The user agent keeps saying Firefox,
        # so that websites work and Brizo users do not stand out.
        "browser/moz.configure": [
            ('imply_option("MOZ_APP_VENDOR", "Mozilla")\n',
             f'imply_option("MOZ_APP_VENDOR", "{v["VENDOR"]}")\n'
             f'imply_option("MOZ_APP_UA_NAME", "{v["USER_AGENT_NAME"]}")\n')],
        # Assets.car is a compiled macOS icon catalogue with Mozilla's artwork. Without it and
        # without CFBundleIconName, macOS uses firefox.icns, which generate_icons.py draws.
        "browser/app/moz.build": [
            ('        (f"{branding}/Assets.car", "Resources/Assets.car"),\n', "")],
        "browser/app/macbuild/Contents/Info.plist.in": [
            ("\t<key>CFBundleIconName</key>\n\t<string>AppIcon</string>\n", "")],
        "browser/installer/package-manifest.in": [
            ("@RESPATH@/Assets.car\n", ""),
            # Windows looks for <program name>.VisualElementsManifest.xml.
            ("@BINPATH@/firefox.VisualElementsManifest.xml\n",
             "@BINPATH@/@MOZ_APP_NAME@.VisualElementsManifest.xml\n"),
            # A small program that downloads and installs Mozilla Firefox.
            ("#if defined(DESKTOP_LAUNCHER_ENABLED)\n"
             "@BINPATH@/desktop-launcher/desktop-launcher@BIN_SUFFIX@\n#endif\n", ""),
            ("#if defined(BUILT_BY_MOZILLA)\n@RESPATH@/distribution/*\n#endif\n",
             "@RESPATH@/distribution/*\n@RESPATH@/media-grabber/*\n"),
            # Mozilla's installer lets Windows start this program once a day. It reports to Mozilla
            # and asks for the place as default browser. The browser itself doesn't need it.
            ("#if defined(XP_WIN) && defined(MOZ_DEFAULT_BROWSER_AGENT)\n"
             "@BINPATH@/default-browser-agent@BIN_SUFFIX@\n#endif\n", ""),
            # Firefox's mascot, for Windows only: a page that asks for the place as PDF reader (see
            # ShellService.sys.mjs below), and a moving picture that Firefox itself has switched off.
            ("@RESPATH@/browser/confused_fox.pdf\n", ""),
            ("@RESPATH@/browser/components/shell/assets/kit.gif\n", "")],
        # Windows asks "Which app should open this file?" with an example. Another PDF reader would show it.
        "browser/components/shell/ShellService.sys.mjs": [
            ('const openWithArg = this.getBundledPdfFile("confused_fox.pdf").path;\n',
             'const openWithArg = this.getBundledPdfFile("blank.pdf").path;\n')],
        "browser/branding/branding-common.mozbuild": [
            (tile.format("firefox") + tile.format("private_browsing"),
             # The build system insists on sorted lists.
             "".join(tile.format(name) for name in sorted((v["BINARY_NAME"], "private_browsing"))))],
        # Package distribution.ini, and never a policies.json next to it: Firefox takes that file for
        # the rules of an administrator, and tells every user that "your organization" manages the
        # browser. Brizo's rules are default preferences, patches and the additions.
        "browser/app/distribution/moz.build": [
            ('if CONFIG["BUILT_BY_MOZILLA"]:\n    FINAL_TARGET_FILES.distribution += [\n'
             '        "distribution.ini",\n    ]\n',
             'FINAL_TARGET_FILES.distribution += [\n    "distribution.ini",\n]\n')],
        "browser/components/moz.build": [
            ('    "aboutwelcome",\n', '    "aboutwelcome",\n    "additions",\n')],
        # File properties of the Windows program.
        "browser/app/module.ver": [
            ("WIN32_MODULE_COMPANYNAME=Mozilla Corporation\n",
             f"WIN32_MODULE_COMPANYNAME={v['VENDOR']}\n"),
            ("Firefox and Mozilla Developers; available under the MPL 2 license.\n",
             f"Firefox and Mozilla Developers, and the {v['APP_NAME']} project; "
             "available under the MPL 2 license.\n")],
        # Names in the Windows registry. AppName has to match application.ini, and AppRegName has
        # to match APP_REG_NAME_BASE.
        "browser/installer/windows/nsis/defines.nsi.in": [
            ('!define AppName               "Firefox"\n',
             f'!define AppName               "{v["PROFILE_NAME"]}"\n'),
            ('!define DDEApplication        "Firefox"\n',
             f'!define DDEApplication        "{v["PROFILE_NAME"]}"\n'),
            ('!define AppRegName            "Firefox"\n',
             f'!define AppRegName            "{v["PROFILE_NAME"]}"\n'),
            ('!define BrandProductName      "Firefox"\n',
             f'!define BrandProductName      "{v["SHORT_NAME"]}"\n')],
        "browser/components/shell/WindowsDefaultBrowser.cpp": [
            ('#define APP_REG_NAME_BASE L"Firefox-"\n',
             f'#define APP_REG_NAME_BASE L"{v["PROFILE_NAME"]}-"\n')],
        # Folder for downloaded updates and lock files, below C:\ProgramData. Not Firefox's.
        "toolkit/mozapps/update/common/commonupdatedir.cpp": [
            (f'#  define ROOT_UPDATE_DIR_NAME "Mozilla{UPDATE_FOLDER}"\n',
             f'#  define ROOT_UPDATE_DIR_NAME "{v["VENDOR"]}{UPDATE_FOLDER}"\n')],
        "toolkit/mozapps/installer/windows/nsis/common.nsh": [
            (f'StrCpy $0 "$0\\Mozilla{UPDATE_FOLDER}"\n', f'StrCpy $0 "$0\\{v["VENDOR"]}{UPDATE_FOLDER}"\n')],
        # The About window and Settings show Brizo's version once, not again as "brizo - 0.1.0" below
        # it. "Share ideas and feedback" leads to Brizo, not to Mozilla's forum.
        "browser/base/content/aboutDialog.js": [
            ('    let distroIdField = document.getElementById("distributionId");\n'
             '    distroIdField.value = distroId;\n    distroIdField.style.display = "block";\n', "")],
        # Mozilla's words about itself are hidden there (aboutDialog.css). Screen readers read them all the same.
        "browser/base/content/aboutDialog.xhtml": [
            (' distributionId communityDesc contributeDesc trademark"\n', ' distributionId trademark"\n')],
        "browser/components/preferences/config/about-firefox.mjs": [
            ("      distributionId = distroString;\n", ""),
            ('              href: "https://connect.mozilla.org/",\n', f'              href: "{v["SUPPORT_URL"]}",\n')],
        # Features that are part of the browser. Names of Mozilla's own services stay.
        "toolkit/locales/en-US/toolkit/branding/brandings.ftl": [
            (f"\n-{term}-brand-name = Firefox {feature}\n", f"\n-{term}-brand-name = {v['SHORT_NAME']} {feature}\n")
            for term, feature in (("firefox-home", "Home"), ("firefoxview", "View"), ("firefox-suggest", "Suggest"),
                                  ("firefoxlabs", "Labs"), ("screenshots", "Screenshots"),
                                  ("translations", "Translations"))],
        # The star that Firefox puts on everything about AI. brizo_pictures.py replaces the drawings;
        # sliders fit most of these places. The others get a sign for what they really are.
        "browser/components/firefoxview/firefoxview.html": [
            (f'        iconSrc="{STAR}"\n', '        iconSrc="chrome://browser/skin/window-firefox.svg"\n')],
        "browser/components/sidebar/browser-sidebar.js": [
            (f'        iconUrl: "{STAR}",\n', f'        iconUrl: "{CHAT}",\n')],
        "browser/components/genai/GenAI.sys.mjs": [
            (f'      iconUrl: "{STAR}",\n', f'      iconUrl: "{CHAT}",\n'),
            (f'    iconSrc = "{STAR}"\n', f'    iconSrc = "{CHAT}"\n'),
            (f'    aiToggle.iconSrc = "{STAR}";\n', f'    aiToggle.iconSrc = "{CHAT}";\n')],
        "browser/locales/en-US/browser/genai.ftl": [
            ("Right-click the sparkles button in the sidebar", "Right-click the AI chatbot button in the sidebar")],
        "browser/locales/en-US/browser/profiles.ftl": [
            ("    .alt = Sparkle\n", "    .alt = Sailboat\n"),
            ("sparkle-single-avatar = Sparkle\n", "sparkle-single-avatar = Sailboat\n"),
            ("    .tooltiptext = Apply sparkle avatar\n", "    .tooltiptext = Apply sailboat avatar\n")],
        # Small stars that fly up when the New Tab page counts many blocked trackers. Now they are bubbles.
        "browser/extensions/newtab/content-src/components/Widgets/WidgetCelebration.jsx": [
            ('            <path d="M7 0h2v5.2h5.2v1.6H9v5.2H7v-5.2H1.8V5.2H7V0z" />\n',
             '            <circle cx="8" cy="6" r="4" />\n')],
        # The same page shows a falling star for a round number of blocked trackers.
        "browser/extensions/newtab/content-src/components/Widgets/Privacy/Privacy.jsx": [
            ('  star: "widget-privacy-star.svg",\n', '  star: "widget-privacy-shield-check.svg",\n')],
        # The button of the Media Grabber belongs to the toolbar, also after "Restore Defaults".
        "browser/components/customizableui/CustomizableUI.sys.mjs": [
            ('      "downloads-button",\n      AppConstants.MOZ_DEV_EDITION',
             '      "media-grabber-button",\n      "downloads-button",\n      AppConstants.MOZ_DEV_EDITION')],
        # Brizo's own pages in Settings.
        "browser/components/preferences/preferences.js": [
            ("});\n\nvar gLastCategory = ", "".join(
                f'  {name}: {{\n    l10nId: "{name}-header",\n    iconSrc: "{CONTENT}icons/{sign}.svg",\n'
                f'    groupIds: {json.dumps(groups)},\n    module: "{CONTENT}{name}.mjs",\n  }},\n'
                for name, sign, groups, _ in PAGES) + "});\n\nvar gLastCategory = "),
            ('      "securityPrivacyWarnings",\n', '      "securityPrivacyWarnings",\n      "pinLock",\n')],
        # Copies of a profile keep its PIN: after "Refresh", in a backup, and in a second profile.
        "browser/components/migration/FirefoxProfileMigrator.sys.mjs": [
            ("      telemetry,\n      favicons,\n    ].filter(r => r);",
             "      telemetry,\n      favicons,\n    ]\n      .filter(r => r)\n      .map(r =>\n"
             f'        ChromeUtils.importESModule("{MODULES}lock/LockFile.sys.mjs").LockFile.keep(\n'
             "          r,\n          sourceProfileDir,\n          currentProfileDir\n        )\n      );")],
        "browser/components/backup/resources/PreferencesBackupResource.sys.mjs": [
            ('      "chrome",\n      // Every saved wallpaper',
             '      "pin-lock.json",\n      "chrome",\n      // Every saved wallpaper'),
            ('      "chrome",\n      CUSTOM_WALLPAPER_FOLDER,\n    ];',
             '      "pin-lock.json",\n      "chrome",\n      CUSTOM_WALLPAPER_FOLDER,\n    ];')],
        "browser/components/preferences/config/privacy.mjs": [
            ('import { SettingGroupManager } from ', f'import "{CONTENT}lock/settings.mjs";\nimport {{ SettingGroupManager }} from ')],
        "browser/components/preferences/preferences.xhtml": [
            ('  <link rel="localization" href="browser/aiFeatures.ftl"/>\n',
             '  <link rel="localization" href="browser/aiFeatures.ftl"/>\n  <link rel="localization" href="browser/additions.ftl"/>\n'),
            ('  <link rel="stylesheet" href="chrome://browser/content/ipprotection/vpn-site-rules-list.css" />\n',
             '  <link rel="stylesheet" href="chrome://browser/content/ipprotection/vpn-site-rules-list.css" />\n'
             f'  <link rel="stylesheet" href="{CONTENT}settings.css" />\n'),
            *((f'        data-l10n-id="pane-{after}-title{"2" if after == "downloads" else ""}">\n      </html:moz-page-nav-button>\n',
               f'        data-l10n-id="pane-{after}-title{"2" if after == "downloads" else ""}">\n      </html:moz-page-nav-button>\n'
               f'      <html:moz-page-nav-button id="category-{name}"\n        view="pane{name[0].upper()}{name[1:]}"\n'
               f'        iconsrc="{CONTENT}icons/{sign}.svg"\n        data-l10n-id="pane-{name}-title">\n'
               '      </html:moz-page-nav-button>\n') for name, sign, _, after in PAGES)],
        # The add-ons manager leads to about:chrome-extensions, and hands it every package for Chrome.
        "toolkit/mozapps/extensions/content/aboutaddons.html": [
            ('    <link rel="localization" href="toolkit/about/aboutAddons.ftl" />\n',
             '    <link rel="localization" href="toolkit/about/aboutAddons.ftl" />\n'
             '    <link rel="localization" href="browser/additions.ftl" />\n')],
        "toolkit/mozapps/extensions/content/components/categories-box.mjs": [
            ('        <moz-page-nav-button\n          slot="secondary-nav"\n          id="preferencesButton"\n',
             '        <moz-page-nav-button\n          slot="secondary-nav"\n          id="chromeExtensionsButton"\n'
             '          href="about:chrome-extensions"\n          iconsrc="chrome://browser/skin/import.svg"\n'
             '          data-l10n-id="bridge-menu"\n        >\n          <span data-l10n-id="bridge-title"></span>\n'
             '        </moz-page-nav-button>\n'
             '        <moz-page-nav-button\n          slot="secondary-nav"\n          id="preferencesButton"\n')],
        "toolkit/mozapps/extensions/content/aboutaddons-utils.mjs": [
            ("const { AddonSettings } = ", BRIDGE + "const { AddonSettings } = "),
            ('    fp.appendFilter(filterName.value, "*.xpi;*.jar;*.zip");\n',
             '    fp.appendFilter(filterName.value, "*.xpi;*.jar;*.zip;*.crx");\n'),
            ("      for (let file of fp.files) {\n",
             "      for (let file of fp.files) {\n"
             "        if (ChromeExtensions.take(window, Services.io.newFileURI(file).spec)) {\n          continue;\n        }\n")],
        "toolkit/mozapps/extensions/content/components/drag-drop-addon-installer.mjs": [
            ("const { XPCOMUtils } = ", BRIDGE + "const { XPCOMUtils } = "),
            ("    for (let url of urls) {\n",
             "    for (let url of urls) {\n      if (ChromeExtensions.take(window, url)) {\n        continue;\n      }\n")],
    }


def channel_edits(channel):
    """More replacements, for a build that updates itself. `channel` is updates.settings()."""
    about = "\n{}-about =\n    .label = About {{ -brand-shorter-name }}\n    .accesskey = A\n"
    item = utf8("{}-check-for-updates =\n    .label = Check for Updates…\n    .accesskey = C\n")
    return {
        # The only address that the updater asks. Firefox's own is a server of Mozilla, and tells it
        # the version, the system and its abilities. This one is the same for everybody.
        "build/application.ini.in": [
            ("URL=https://@MOZ_APPUPDATE_HOST@/update/6/%PRODUCT%/%VERSION%/%BUILD_ID%/%BUILD_TARGET%/%LOCALE%/"
             "%CHANNEL%/%OS_VERSION%/%SYSTEM_CAPABILITIES%/%DISTRIBUTION%/%DISTRIBUTION_VERSION%/update.xml\n",
             f"URL={channel['UPDATE_URL']}\n")],
        # The updater refuses signed files that are older than itself. It has to know Brizo's version
        # for that, because two versions of Brizo can have the same version of Firefox inside.
        "toolkit/mozapps/update/updater/updater-common.build": [
            ("    DEFINES[var] = '\"%s\"' % CONFIG[var]\n",
             "    DEFINES[var] = '\"%s\"' % {\"MOZ_APP_VERSION\": \"" + channel["UPDATE_VERSION"] + "\"}.get(var, CONFIG[var])\n")],
        # Firefox takes any other build of the same version for an update, even an older one.
        "toolkit/mozapps/update/UpdateService.sys.mjs": [
            ("    (versionComparison == 0 && update.buildID == buildID)\n",
             "    (versionComparison == 0 && update.buildID <= buildID)\n")],
        # The About window names the channel. For the rest of the browser this is a Firefox Release.
        "browser/base/content/aboutDialog.js": [
            ("    let channel = UpdateUtils.UpdateChannel;\n", f"    let channel = \"{channel['CHANNEL']}\";\n")],
        # Help > Check for Updates. The About window looks for an update as soon as it opens.
        "browser/base/content/browser-menubar.inc.xhtml": [
            ('      <menuitem id="aboutName"\n',
             '      <menuitem id="menu_checkForUpdates"\n                data-l10n-id="menu-check-for-updates"\n'
             '                appmenu-data-l10n-id="appmenu-check-for-updates"/>\n      <menuitem id="aboutName"\n')],
        "browser/base/content/browser-menubar.js": [
            ('        case "aboutName":\n', '        case "menu_checkForUpdates":\n        case "aboutName":\n')],
        "browser/components/customizableui/content/panelUI.js": [
            ('  ["aboutName", "menu_referralsPage"],\n', '  ["menu_checkForUpdates", "aboutName", "menu_referralsPage"],\n'),
            ('      case "appMenu_aboutName":\n', '      case "appMenu_menu_checkForUpdates":\n      case "appMenu_aboutName":\n')],
        "browser/locales/en-US/browser/menubar.ftl": [
            (about.format("menu"), about.format("menu") + item.format("menu"))],
        "browser/locales/en-US/browser/appmenu.ftl": [
            (about.format("appmenu"), about.format("appmenu") + item.format("appmenu"))],
    }


def branding_edits(v):
    """Exact replacements inside the copied branding folder."""
    return {
        "branding.nsi": [
            ('!define BrandFullNameInternal "Mozilla Developer Preview"\n',
             f'!define BrandFullNameInternal "{v["APP_NAME"]}"\n'),
            ('!define BrandFullName         "Mozilla Developer Preview"\n',
             f'!define BrandFullName         "{v["APP_NAME"]}"\n'),
            ('!define CompanyName           "mozilla.org"\n',
             f'!define CompanyName           "{v["VENDOR"]}"\n'),
            ('!define URLInfoAbout          "https://www.mozilla.org"\n',
             f'!define URLInfoAbout          "{v["HOMEPAGE_URL"]}"\n'),
            ('!define HelpLink              "https://support.mozilla.org"\n',
             f'!define HelpLink              "{v["SUPPORT_URL"]}"\n')],
    }


# --------------------------------------------------------------- small tools

def read(path):
    # Latin-1 maps every byte to one character and back. module.ver is not UTF-8.
    with open(path, encoding="latin-1", newline="") as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="latin-1", newline="") as f:
        f.write(text)


def utf8(text):
    """Text of ours that is not ASCII, in the form that read() and write() use."""
    return text.encode().decode("latin-1")


def replace_once(text, old, new, name):
    if text.count(old) != 1:
        first = old.strip().splitlines()[0].strip()
        raise OverlayError(f"{name}: expected this text exactly once, found it {text.count(old)} "
                           f"times: {first!r}. Firefox changed this file; review the edit.")
    return text.replace(old, new)


def render(text, values, name):
    """Fill in @KEY@. @TOPSRCDIR@ belongs to Firefox's build system and stays."""
    def value(match):
        key = match.group(1)
        if key == "TOPSRCDIR":
            return match.group(0)
        if key not in values:
            raise OverlayError(f"{name}: unknown placeholder @{key}@")
        return values[key]
    return re.sub(r"@([A-Z][A-Z_]+)@", value, text)


def template(path, values):
    return render(read(path), values, os.path.relpath(path, HERE))


def files_below(folder):
    for base, folders, names in os.walk(folder):
        folders.sort()
        for name in sorted(names):
            yield os.path.relpath(os.path.join(base, name), folder).replace(os.sep, "/")


class Tree:
    """The Firefox source. Files that Brizo edits are first copied to .brizo/, so that a second
    run starts from Firefox's version again and gives the same result."""

    def __init__(self, root, values):
        self.root, self.values = os.path.abspath(root), values

    def path(self, name):
        return os.path.join(self.root, *name.split("/"))

    def upstream(self, name):
        kept = self.path(".brizo/upstream/" + name)
        if not os.path.exists(kept):
            if not os.path.isfile(self.path(name)):
                raise OverlayError(f"{name}: not in this Firefox source tree")
            os.makedirs(os.path.dirname(kept), exist_ok=True)
            shutil.copyfile(self.path(name), kept)
        return read(kept)

    def restore(self):
        """Undo an earlier run. It may have been for another channel, which edits other files."""
        kept = self.path(".brizo/upstream")
        for name in files_below(kept):
            shutil.copyfile(os.path.join(kept, *name.split("/")), self.path(name))

    def edit(self, name, replacements):
        text = self.upstream(name)
        for old, new in replacements:
            text = replace_once(text, old, new, name)
        write(self.path(name), text)

    def write(self, name, text):
        write(self.path(name), text)

    def append(self, name, text):
        write(self.path(name), read(self.path(name)) + text)


# --------------------------------------------------------------------- steps

def check_version(tree):
    found = read(tree.path("browser/config/version.txt")).strip()
    if found != tree.values["FIREFOX_VERSION"]:
        raise OverlayError(f"this is Firefox {found}, but VERSION asks for "
                           f"{tree.values['FIREFOX_VERSION']}")


def make_branding(tree):
    v = tree.values
    source, target = tree.path(UPSTREAM_BRANDING), tree.path(v["BRANDING_DIR"])
    if not os.path.isdir(source):
        raise OverlayError(f"{UPSTREAM_BRANDING}: not in this Firefox source tree")
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target)
    before = {name: read(os.path.join(target, name)) for name in files_below(target)}

    templates = os.path.join(HERE, "branding", "brizo")
    for name in files_below(templates):
        if name not in before:
            if name in ONLY_IF_UPSTREAM_HAS_IT:
                continue
            raise OverlayError(f"{UPSTREAM_BRANDING}/{name}: gone from Firefox; "
                               "check whether Brizo still needs its version")
        write(os.path.join(target, name), template(os.path.join(templates, name), v))
    for name, replacements in branding_edits(v).items():
        text = read(os.path.join(target, name))
        for old, new in replacements:
            text = replace_once(text, old, new, name)
        write(os.path.join(target, name), text)

    written = icons.generate(target)
    prefs = os.path.join(target, "pref", "firefox-branding.js")
    write(prefs, read(prefs) + "\n" + read(os.path.join(HERE, "prefs", "brizo-defaults.js")))
    os.rename(os.path.join(target, "firefox.VisualElementsManifest.xml"),
              os.path.join(target, v["BINARY_NAME"] + ".VisualElementsManifest.xml"))
    check_branding(target, before)
    return len(written)


# Files of the copied branding folder that keep Mozilla's version, with the reason.
UNCHANGED = {
    "moz.build", "content/moz.build", "content/jar.mn", "locales/moz.build", "locales/jar.mn",  # build rules
    "stubinstaller/installing_page.css", "stubinstaller/profile_cleanup_page.css",  # not shipped
    "dsstore",  # icon positions in Mozilla's DMG window; Brizo makes its own DMG
} | icons.NOT_SHIPPED
MOZILLA_NAME = re.compile(r"Nightly|Mozilla Developer Preview|Mozilla Corporation|(?<!@)mozilla\.org|"
                          r"firefox\.com", re.I)  # "@mozilla.org" ends the id of a built-in add-on
# Lines that may name Mozilla: licence headers, and settings of the stub installer (not built).
MAY_NAME_MOZILLA = re.compile(r"mozilla\.org/MPL/2\.0|^!define (URLStub|URLManual|URLSystem|Cert)|^#", re.I)


def check_branding(target, before):
    """Nothing of Mozilla's artwork or product names may be left in the branding folder."""
    problems = []
    for name, old in before.items():
        path = os.path.join(target, name)
        if name in UNCHANGED or not os.path.exists(path):
            continue
        text = read(path)
        if text == old:
            problems.append(f"{name}: still Mozilla's version")
        if not name.endswith(icons.IMAGE_TYPES):
            problems += [f"{name}: {line.strip()}" for line in text.splitlines()
                         if MOZILLA_NAME.search(line) and not MAY_NAME_MOZILLA.search(line)]
    if problems:
        raise OverlayError("Mozilla branding left over:\n  " + "\n  ".join(problems))


def wordmark(values):
    """The name as an outline in Inter SemiBold: (width, SVG shape). If brand.json has another name
    than the outline, it is plain text until `npm run build:wordmark` in scripts/brand was run."""
    with open(os.path.join(HERE, "branding", "wordmark.json"), encoding="utf-8") as f:
        drawn = json.load(f)
    if drawn["text"] == values["APP_NAME"]:
        return f"{drawn['width']:g}", f'<path transform="translate(0 {drawn["baseline"]:g})" d="{drawn["path"]}"/>'
    return "372", ('<text y="86" font-family="system-ui, sans-serif" font-size="100" font-weight="600">'
                   f"{values['APP_NAME']}</text>")


def add_windows_manifest(tree):
    """config/create_rc.py embeds <program>.manifest only if it exists, and says nothing if not.
    Without it Windows would treat the browser as an old program (no modern controls, wrong
    Windows version), so it has to exist under Brizo's program name."""
    app = tree.values["APP_NAME"]
    text = read(tree.path("browser/app/firefox.exe.manifest"))
    text = replace_once(text, 'name="Firefox"\n', f'name="{app}"\n', "firefox.exe.manifest")
    text = replace_once(text, "<description>Firefox</description>\n",
                        f"<description>{app}</description>\n", "firefox.exe.manifest")
    write(tree.path(f"browser/app/{tree.values['WINDOWS_EXE']}.manifest"), text)


def add_distribution(tree):
    name = "browser/app/distribution/distribution.ini"
    tree.upstream(name)
    tree.write(name, template(os.path.join(HERE, "branding", "distribution.ini"), tree.values))


def add_additions(tree):
    """Brizo's own parts of the browser: the files in additions/ and their texts."""
    source = os.path.join(HERE, "additions")
    if os.path.exists(tree.path(ADDITIONS)):
        if not os.path.exists(tree.path(ADDITIONS + "additions.manifest")):
            raise OverlayError(f"{ADDITIONS}: Firefox now has a component with this name")
        shutil.rmtree(tree.path(ADDITIONS))
    names = list(files_below(source))
    for name in names:
        target = TEXTS + name.removeprefix("locales/") if name.startswith("locales/") else ADDITIONS + name
        tree.write(target, template(os.path.join(source, *name.split("/")), tree.values))
    others = {name: origin for name, origin in own_files.FILES.items() if name.startswith("media-grabber/")}
    # What the bridge knows about both browsers' functions
    others |= {f"content/crx/{name}": f"../../features/crx-bridge/{name}" for name in ("gecko_api.json", "rules.json")}
    for name, origin in others.items():
        tree.write(ADDITIONS + name, read(os.path.join(HERE, *origin.split("/"))))
    return len(names) + len(others)


PREF_FOLDERS = ("browser/app/profile", "browser/base/content", "browser/components", "browser/modules",
                "modules/libpref/init", "toolkit/components", "toolkit/mozapps/extensions")
PREF_SOURCES = (".js", ".mjs", ".yaml", ".cpp", ".h", ".rs")


def pref_names():
    text = read(os.path.join(HERE, "prefs", "brizo-defaults.js"))
    return re.findall(r'^pref\("([^"]+)"', text, re.M)


def check_prefs(tree):
    """Every default that Brizo sets must still mean something to this Firefox version. A renamed
    preference would otherwise switch a privacy default off without anyone noticing."""
    missing = {name: re.compile(rf'"{re.escape(name)}"|^- name: {re.escape(name)}$', re.M)
               for name in pref_names()}
    for folder in PREF_FOLDERS:
        for base, folders, names in os.walk(tree.path(folder)):
            folders[:] = [f for f in folders if f not in ("test", "tests", "docs")]
            for name in names:
                if name.endswith(PREF_SOURCES) and missing:
                    text = read(os.path.join(base, name))
                    for pref in [p for p, used in missing.items() if p in text and used.search(text)]:
                        del missing[pref]
    if missing:
        raise OverlayError("prefs/brizo-defaults.js: Firefox no longer knows " + ", ".join(sorted(missing)))


def write_mozconfig(tree, platform, channel):
    names = ("common", platform, "updates" if channel else "no-updates")
    number = os.environ.get("MOZ_BUILD_DATE") or time.strftime("%Y%m%d%H%M%S", time.gmtime())
    if not re.fullmatch(r"20\d{12}", number):
        raise OverlayError(f"MOZ_BUILD_DATE is {number!r}, not a time like 20261226075707")
    values = {**tree.values, "BUILD_DATE": number}
    write(tree.path("mozconfig"),
          "\n".join(template(os.path.join(HERE, "mozconfig." + name), values) for name in names))


def add_updater(tree, channel):
    """The updater trusts two keys. Firefox takes them from these two files (see its moz.build)."""
    for name, certificate in zip(("release_primary.der", "release_secondary.der"), updates.certificates(channel)):
        tree.upstream(UPDATER + name)
        tree.write(UPDATER + name, read(certificate))


def apply(source, platform=None, channel=None, values=None):
    values = values or brand.load()
    width, shape = wordmark(values)
    if platform is not None and platform not in PLATFORMS:
        raise OverlayError(f"unknown platform {platform!r}; use one of {', '.join(PLATFORMS)}")
    own = updates.settings(values, channel, platform) if channel else {}
    tree = Tree(source, {**values, "WORDMARK_WIDTH": width, "WORDMARK": shape,
                         "MAR_CHANNEL_ID": own.get("MAR_CHANNEL_ID", ""), "KIND": "" if channel else " (test build)"})
    tree.restore()
    check_version(tree)
    check_prefs(tree)
    count = make_branding(tree)
    changes = edits(tree.values)
    for name, more in (channel_edits(own) if channel else {}).items():
        changes[name] = changes.get(name, []) + more
    for name, replacements in changes.items():
        tree.edit(name, replacements)
    for name, icon in UPDATER_ICONS.items():
        tree.upstream(UPDATER + name)
        tree.write(UPDATER + name, read(tree.path(f"{tree.values['BRANDING_DIR']}/{icon}")))
    if channel:
        add_updater(tree, channel)
    pictures = brizo_pictures.apply(tree)
    colours, themed = brizo_theme.apply(tree)
    add_windows_manifest(tree)
    add_distribution(tree)
    added = add_additions(tree)
    if platform:
        write_mozconfig(tree, platform, channel)
    kind = f"updates from the channel {channel}" if channel else "a test build without updates"
    return (f"{tree.values['APP_NAME']} {tree.values['BRAND_VERSION']}, {kind}, on Firefox "
            f"{tree.values['FIREFOX_VERSION']}: {count} icon files, {pictures} pictures, "
            f"{len(changes)} edited files, {colours} colours in {themed} files, {len(pref_names())} default preferences, "
            f"{added} files of Brizo's own")


def main(argv):
    if len(argv) not in (1, 2, 3):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        print(apply(argv[0], *(value or None for value in argv[1:])))
    except (OverlayError, brizo_pictures.PictureError, brizo_theme.ThemeError, brand.BrandError, updates.UpdateError,
            mar.MarError, OSError, ValueError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
