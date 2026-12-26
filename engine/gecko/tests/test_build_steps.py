"""The shell scripts between the compile and the finished package, with stand-ins for the tools
that exist only on a Mac or only on the network. TEST_BASH selects another bash (macOS has 3.2)."""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest

import mock_firefox as mock
import brand
import own_files

NAMES = brand.load()
BASH = os.environ.get("TEST_BASH", "bash")
VERSION = NAMES["FIREFOX_VERSION"]

# "MACHO" marks a program or library; a line "plain" in it means "signed without the hardened runtime".
TOOLS = {
    "ditto": 'while [ $# -gt 2 ]; do shift; done\nmkdir -p "$(dirname "$2")"\n'
             'if [ -d "$1" ]; then mkdir -p "$2"; cp -R "$1/." "$2"; else cp "$1" "$2"; fi',
    "lipo": 'echo "${ARCHS:-arm64}"',
    "xattr": 'echo "$ATTACHED"',
    "file": 'for last; do :; done\nif head -c 5 "$last" | grep -q MACHO; then echo "Mach-O 64-bit executable arm64"; else echo "ASCII text"; fi',
    "codesign": 'for last; do :; done\ncase "$*" in\n'
                '  *--verify*) [ -f "$last/Contents/_CodeSignature/CodeResources" ] && [ -z "$ATTACHED" ] ;;\n'
                '  *--entitlements*) echo "<plist>${ENTITLEMENTS:-}</plist>" ;;\n'
                '  *) if grep -q plain "$last" 2>/dev/null; then flags=adhoc; else flags=adhoc,runtime; fi\n'
                '     echo "CodeDirectory v=20500 flags=0x10002($flags)" >&2 ;;\nesac',
    "spctl": 'echo "${GATEKEEPER:-rejected: no usable signature}" >&2; exit 3',
    "plutil": 'echo "$*" >> "$TOOL_LOG"',
    "shasum": 'shift 2\nsha256sum "$@"',
    # A "disk image" is a file with the name of a folder.
    "hdiutil": 'verb="$1"; for last; do :; done\n'
               'while [ $# -gt 0 ]; do case "$1" in -ov | -srcfolder) from="$2" ;; -o | -mountpoint) to="$2" ;; esac; shift; done\ncase "$verb" in\n'
               '  create) echo create >> "$TOOL_LOG"; [ "$(grep -c create "$TOOL_LOG")" -gt "${BUSY:-0}" ] || { echo "Resource busy"; exit 1; }\n'
               '    copy="$(mktemp -d)"; cp -R "${from%/*}/image/." "$copy"; echo "$copy" > "$last" ;;\n'
               '  convert) cp "$from" "$to" ;;\n'
               '  verify) [ -d "$(cat "$last")" ] ;;\n'
               '  attach) cp -R "$(cat "$last")/." "$to" ;;\n'
               '  detach) rm -rf "$last" ;;\n  *) exit 9 ;;\nesac',
    "7z": 'case "$1" in\n'
          '  x) for a; do case "$a" in -o*) to="${a#-o}" ;; esac; done; mkdir -p "$to"; tar -xf "$6" -C "$to" ;;\n'
          '  a) tar -cf "$5" "$6" ;;\nesac',
    "curl": 'while [ $# -gt 1 ]; do [ "$1" = -o ] && out="$2"; shift; done\necho "$1" >> "$TOOL_LOG"\ncp "$SERVER/$(basename "$1")" "$out"',
    "gpg": 'case "$*" in *--verify*) grep -q good "$3" ;; esac',
}
# What `mach macos-sign` does: seal every file below Resources.
MACH = '''#!/bin/sh
echo "$*" >> "$TOOL_LOG"
for last; do :; done
[ -z "$SIGNING_FAILS" ] || { echo "signing went wrong"; exit 1; }
mkdir -p "$last/Contents/_CodeSignature"
(cd "$last/Contents" && find Resources -type f | grep -v "${UNSEALED:-nothing}" | sed 's|.*|<key>&</key>|') > "$last/Contents/_CodeSignature/CodeResources"
'''


class Steps(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        for name, script in TOOLS.items():
            self.program("bin/" + name, "#!/bin/sh\n" + script + "\n")

    def program(self, name, text):
        mock.write(self.root, name, text)
        os.chmod(self.path(name), 0o755)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def read(self, *parts):
        with open(self.path(*parts), encoding="utf-8") as f:
            return f.read()

    def run_script(self, name, *args, **env):
        env = {**os.environ, "PATH": self.path("bin") + os.pathsep + os.environ["PATH"], "TOOL_LOG": self.path("log"),
               "GITHUB_OUTPUT": self.path("output"), "TMPDIR": self.root, **env}
        result = subprocess.run([BASH, os.path.join(mock.GECKO, name), *args], capture_output=True, text=True, env=env, timeout=60)
        return result.returncode, result.stdout + result.stderr


class MacPackage(Steps):
    def setUp(self):
        super().setUp()
        self.program("source/mach", MACH)
        app = "dist/brizo/Brizo.app/Contents/"
        self.program(app + "MacOS/brizo", "MACHO program")
        mock.write(self.root, app + "MacOS/XUL", "MACHO library")
        mock.write(self.root, app + "Resources/omni.ja", "text")
        for name in own_files.FILES:
            mock.write(self.root, app + "Resources/" + name, "x")

    def build(self, **env):
        return self.run_script("mac_package.sh", "build", self.path("source"), self.path("dist"), self.path("out"), self.path("metrics"), **env)

    def extract(self, **env):
        image = self.path("out", NAMES["ARTIFACT_NAME"] + "-macos-arm64.dmg")
        return self.run_script("mac_package.sh", "extract", image, self.path("app"), self.path("metrics"), **env)

    def test_build_then_extract(self):
        code, text = self.build()
        self.assertEqual(code, 0, text)
        image = f"brizo-{NAMES['BRAND_VERSION']}-gecko{VERSION}-macos-arm64.dmg"
        self.assertEqual(self.read("output"), f"pkg={self.path('out', image)}\n")
        with open(self.path("out", image), "rb") as f:
            self.assertEqual(self.read("out", "SHA256SUMS.txt").split(), [hashlib.sha256(f.read()).hexdigest(), image])
        self.assertRegex(self.read("log"), r"^--no-interactive macos-sign --verbose --channel release --app-path .*/Brizo\.app\ncreate\n$")
        self.assertFalse(os.path.exists(self.path("dist/brizo/Brizo.app/Contents/_CodeSignature")), "the build's own copy stays as it is")
        self.assertIn("2 programs and libraries", text)
        code, text = self.extract()
        self.assertEqual(code, 0, text)
        self.assertEqual(own_files.problems_in(self.path("app/Brizo.app/Contents/Resources")), [])
        self.assertIn("rejected", self.read("metrics", "gatekeeper-assessment.txt"))

    def refused(self, message, step=None, **env):
        code, text = (step or self.build)(**env)
        self.assertNotEqual(code, 0, text)
        self.assertIn(message, text)

    def test_problems_stop_the_build(self):
        for message, env in {"signing failed": {"SIGNING_FAILS": "1"},
                             "does not cover distribution/distribution.ini": {"UNSEALED": "distribution.ini"},
                             "signed with debugging rights": {"ENTITLEMENTS": "<key>com.apple.security.get-task-allow</key>"},
                             "not an Apple Silicon program": {"ARCHS": "x86_64"}}.items():
            with self.subTest(message):
                self.refused(message, **env)
        self.assertFalse(os.path.exists(self.path("out", "SHA256SUMS.txt")))

    def test_the_disk_image_gets_several_tries(self):
        code, text = self.build(BUSY="4", RETRY_SECONDS="0")
        self.assertEqual((code, self.read("log").count("create")), (0, 5), text)
        os.remove(self.path("log"))
        self.refused("the disk image could not be made", BUSY="5", RETRY_SECONDS="0")
        self.assertEqual(self.read("log").count("create"), 5)

    def test_the_image_of_an_older_version(self):
        """0.1.0-beta.1 had an administrator's policies.json, and no Media Grabber. The release takes it apart
        to update it, and must not expect today's files in it."""
        self.assertEqual(self.build()[0], 0)
        resources = "Brizo.app/Contents/Resources/"
        [image] = [name for name in os.listdir(self.path("out")) if name.endswith(".dmg")]
        content = self.read("out", image).strip()  # a "disk image" here is the name of a folder
        shutil.rmtree(os.path.join(content, resources, "media-grabber"))
        mock.write(content, resources + "distribution/policies.json", "{}")
        self.refused("media-grabber/__init__.py is missing", self.extract)
        shutil.rmtree(self.path("app"))
        os.rename(self.path("out", image), self.path("out", "brizo-0.0.1-gecko1.0-macos-arm64.dmg"))
        code, text = self.run_script("mac_package.sh", "extract", self.path("out", "brizo-0.0.1-gecko1.0-macos-arm64.dmg"),
                                     self.path("app"), self.path("metrics"))
        self.assertEqual(code, 0, text)
        self.assertTrue(os.path.isfile(self.path("app", resources, "distribution/policies.json")))

    def test_the_reason_for_a_refused_signature_is_in_the_log(self):
        self.assertEqual(self.build()[0], 0)
        self.refused("pingsender: com.apple.FinderInfo", self.extract, ATTACHED="pingsender: com.apple.FinderInfo")

    def test_every_library_needs_the_hardened_runtime(self):
        mock.write(self.root, "dist/brizo/Brizo.app/Contents/MacOS/libnss3.dylib", "MACHO plain")
        self.refused("Contents/MacOS/libnss3.dylib is signed without the hardened runtime")

    def test_missing_files_stop_the_build(self):
        resources = "dist/brizo/Brizo.app/Contents/Resources/"
        os.remove(self.path(resources + "distribution/distribution.ini"))
        self.refused("distribution/distribution.ini is missing")
        mock.write(self.root, resources + "distribution/distribution.ini", "x")
        mock.write(self.root, resources + "distribution/policies.json", "{}")
        self.refused("distribution/policies.json must not be there")
        shutil.rmtree(self.path("dist/brizo"))
        self.refused("mach package did not leave an app")

    def test_the_old_gatekeeper_message_is_an_error(self):
        self.assertEqual(self.build()[0], 0)
        self.refused("still sees a broken bundle", self.extract,
                     GATEKEEPER="code has no resources but signature indicates they must be present")

    def test_usage(self):
        code, text = self.run_script("mac_package.sh", "build")
        self.assertEqual(code, 2)
        self.assertIn("mac_package.sh extract <disk-image>", text)


class StandIn(Steps):
    """The rehearsal: Mozilla's Firefox in the place of the finished Brizo, with Brizo's own updater."""

    def setUp(self):
        super().setUp()
        for name, text in {"build/application.ini": "Name=Brizo\nBuildID=20261226081554\n", "dist/bin/updater.exe": "Brizo's", "dist/bin/update-settings.ini": "brizo-beta",
                           "dist/bin/updater.app/Contents/MacOS/org.mozilla.updater": "MACHO, Brizo's"}.items():
            mock.write(self.root, name, text)

    def test_macos(self):
        updater = "MacOS/updater.app/Contents/"
        for name, text in {"MacOS/firefox": "MACHO", "Info.plist": "x", "CodeResources": "ticket", "embedded.provisionprofile": "x",
                           "_CodeSignature/CodeResources": "x", updater + "MacOS/org.mozilla.updater": "MACHO, Mozilla's",
                           updater + "only-in-mozillas": "x", "Resources/application.ini": "Name=Firefox\nBuildID=20261130185826\n"}.items():
            mock.write(self.root, "image/Firefox.app/Contents/" + name, text)
        mock.write(self.root, "official/firefox.dmg", self.path("image"))
        code, text = self.run_script("stand-in.sh", "macos-arm64", self.path("official"), self.path("dist"), self.path("package.log"))
        self.assertEqual(code, 0, text)
        app = self.path("dist/brizo/Brizo.app/Contents")
        self.assertEqual(sorted(os.listdir(app)), ["Info.plist", "MacOS", "Resources", "_CodeSignature"])
        self.assertEqual(sorted(os.listdir(os.path.join(app, "MacOS"))), ["brizo", "updater.app"])
        self.assertEqual(self.read(app, "MacOS/updater.app/Contents/MacOS/org.mozilla.updater"), "MACHO, Brizo's")
        self.assertFalse(os.path.exists(os.path.join(app, updater + "only-in-mozillas")))
        # The programs are Mozilla's, and a browser knows only the number in its programs.
        self.assertEqual(self.read(app, "Resources/application.ini"), "Name=Brizo\nBuildID=20261130185826\n")
        self.assertEqual(own_files.problems_in(os.path.join(app, "Resources")), [])
        self.assertIn("-replace CFBundleIdentifier -string io.github.ish4ra.brizo", self.read("log"))

    def test_windows(self):
        for name in ("firefox.exe", "updater.exe", "update-settings.ini"):
            mock.write(self.root, "setup/core/" + name, "Mozilla's")
        mock.write(self.root, "setup/core/application.ini", "Name=Firefox\r\nBuildID=20261130185826\r\n")
        os.makedirs(self.path("official"))
        subprocess.run(["tar", "-cf", self.path("official/firefox-setup.exe"), "-C", self.path("setup"), "."], check=True)
        code, text = self.run_script("stand-in.sh", "windows-x64", self.path("official"), self.path("dist"), self.path("package.log"))
        self.assertEqual(code, 0, text)
        self.assertEqual(sorted(os.listdir(self.path("dist/brizo"))),
                         ["application.ini", "brizo.exe", "distribution", "media-grabber", "update-settings.ini", "updater.exe"])
        self.assertEqual([self.read("dist/brizo", name) for name in ("application.ini", "update-settings.ini", "updater.exe")],
                         ["Name=Brizo\nBuildID=20261130185826\n", "brizo-beta", "Brizo's"])
        self.assertEqual(own_files.problems_in(self.path("dist/brizo")), [])
        self.assertTrue(os.path.isfile(self.path("dist", NAMES["MACH_PACKAGE_WINDOWS"])))
        self.assertIn(f"Created package: {self.path('dist')}/{NAMES['MACH_PACKAGE_WINDOWS']}", self.read("package.log"))

    def test_not_for_linux(self):
        self.assertEqual(self.run_script("stand-in.sh", "linux-x64", "a", self.path("b"), "c")[0], 2)


class Compose(Steps):
    """A browser for tests: Brizo's interface, packaged by Firefox's own tools around Mozilla's programs."""

    # What Firefox's build system does. The list of its packager knows Brizo's files, but not libmozwayland.so.
    MACH = f"""#!/bin/sh
shift
echo "mach $*: $(cat "$MOZCONFIG" | tr "\\n" " ") packages=$MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE" >> "$TOOL_LOG"
[ "$*" != "$FAILS" ] || {{ echo "the reason"; exit 1; }}
cd ../obj
mkdir -p dist/bin/browser
case "$*" in
  *pre-export) [ "$SYSTEM" != macos-arm64 ] || {{ mkdir -p dist/bin/ChannelPrefs.framework
    ln -s "$PWD/../source/Info.plist" dist/bin/ChannelPrefs.framework/Info.plist; }} ;;
  build) echo pages > dist/bin/omni.ja
    [ "$SYSTEM" != macos-arm64 ] || [ -f dist/bin/brizo ] || {{ echo "no program for the app"; exit 1; }} ;;
  *stage-package)
    to=dist/brizo; resources=dist/brizo; program=brizo
    case "$SYSTEM" in
      macos-arm64) to=dist/brizo/Brizo.app/Contents/MacOS; resources=dist/brizo/Brizo.app/Contents/Resources ;;
      windows-x64) program=brizo.exe ;;
    esac
    mkdir -p "$to" "$resources/browser"
    cp dist/bin/$program "$to/"
    if [ "$SYSTEM" = macos-arm64 ]; then mkdir -p "$to/plugin-container.app"; echo "Brizo's" > "$to/plugin-container.app/x"; fi
    cp -R dist/bin/omni.ja dist/bin/gmp-clearkey dist/bin/dependentlibs.list "$resources/"
    if [ "$SYSTEM" = linux-x64 ]; then cp dist/bin/libxul.so dist/bin/brizo-bin "$to/"; fi
    echo Name=Brizo > "$resources/application.ini"
    python3 -B "{mock.GECKO}/own_files.py" copy "$resources"
    rm -f "$resources/${{FORGOTTEN:-nothing}}" ;;
esac
"""

    def setUp(self):
        super().setUp()
        mock.write(self.root, "source/mozconfig", "mk_add_options MOZ_OBJDIR=@TOPSRCDIR@/../obj\nac_add_options --with-ccache=sccache\n"
                   "ac_add_options --enable-bootstrap\nac_add_options --with-macos-sdk=/sdk\nac_add_options --disable-debug-symbols\n"
                   "ac_add_options --with-app-name=brizo\n")
        self.program("source/mach", self.MACH)
        os.makedirs(self.path("obj"))
        for name in ("libxul.so", "libmozwayland.so", "libxul.so.sig", "dependentlibs.list", "gfxtest", "pingsender", "gmp-clearkey/x"):
            mock.write(self.root, "official/" + name, "Mozilla's " + name)
        self.program("official/firefox", "#!/bin/sh\n")
        self.program("official/firefox-bin", '#!/bin/sh\necho "$XUL_APP_FILE" "$@"\n')

    def compose(self, system="linux-x64", **env):
        return self.run_script("compose.sh", system, self.path("source"), self.path("official"), self.path("out"), SYSTEM=system, **env)

    def test_a_browser_that_says_its_own_name(self):
        code, text = self.compose()
        self.assertEqual(code, 0, text)
        self.assertIn("for tests only", text)
        log = self.read("log")
        self.assertEqual(log.count("--disable-compile-environment"), 4)  # in every step
        self.assertEqual(log.count("packages=none\n"), 4)
        self.assertIn("--with-app-name=brizo", log)
        for option in ("ccache", "--enable-bootstrap", "--with-macos-sdk", "debug-symbols"):
            self.assertNotIn(option, log)
        app = self.path("out/brizo")
        self.assertEqual(self.read(app, "libmozwayland.so"), "Mozilla's libmozwayland.so")
        self.assertEqual(self.read(app, "browser/application.ini"), "Name=Brizo\n")
        started = subprocess.run([os.path.join(app, "brizo"), "--headless", "two words"], capture_output=True, text=True, timeout=20)
        self.assertEqual(started.stdout, f"{os.path.realpath(app)}/browser/application.ini --headless two words\n")

    def test_macos(self):
        for name, text in {"MacOS/firefox": "MACHO", "MacOS/XUL": "MACHO", "Frameworks/ChannelPrefs.framework/ChannelPrefs": "MACHO",
                           "Frameworks/ChannelPrefs.framework/Info.plist": "Mozilla's",
                           "MacOS/plugin-container.app/x": "Mozilla's", "MacOS/plugin-container.app/Contents/MacOS/plugin-container": "MACHO",
                           "Library/LaunchServices/org.mozilla.updater": "MACHO", "Resources/dependentlibs.list": "XUL",
                           "Resources/gmp-clearkey/x": "x", "Resources/omni.ja": "Mozilla's pages"}.items():
            mock.write(self.root, "image/Firefox.app/Contents/" + name, text)
        mock.write(self.root, "official/firefox.dmg", self.path("image"))
        mock.write(self.root, "source/Info.plist", "Firefox's source")
        code, text = self.compose("macos-arm64")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.read("source/Info.plist"), "Firefox's source")  # nothing was written through the link
        self.assertEqual(self.read("obj/dist/bin/ChannelPrefs.framework/ChannelPrefs"), "MACHO")
        app = self.path("out/brizo/Brizo.app/Contents")
        self.assertIn(f"{app}/MacOS/brizo: Brizo", text)
        self.assertEqual(self.read(app, "MacOS/brizo"), "MACHO")
        self.assertEqual(self.read(app, "Resources/omni.ja"), "pages\n")
        self.assertEqual(self.read(app, "Resources/browser/application.ini"), "Name=Brizo\n")
        self.assertEqual(self.read(app, "MacOS/plugin-container.app/x"), "Mozilla's")
        self.assertLessEqual({"XUL", "ChannelPrefs.framework", "plugin-container", "org.mozilla.updater", "gmp-clearkey"},
                             set(os.listdir(self.path("obj/dist/bin"))))
        self.assertEqual(sorted(os.listdir(self.path("out"))), ["brizo", "compose.log"])

    def test_windows(self):
        for name in ("firefox.exe", "xul.dll", "dependentlibs.list", "gmp-clearkey/x", "installation_dir_layout/x", "omni.ja"):
            mock.write(self.root, "setup/core/" + name, "Mozilla's")
        subprocess.run(["tar", "-cf", self.path("official/firefox-setup.exe"), "-C", self.path("setup"), "."], check=True)
        code, text = self.compose("windows-x64")
        self.assertEqual(code, 0, text)
        self.assertIn(f"{self.path('out/brizo')}/brizo.exe: Brizo", text)
        self.assertEqual(re.findall(r"--\w+-bootstrap\S*", self.read("log")), ["--enable-bootstrap=mozmake"] * 4)
        self.assertEqual(self.read("log").count("packages=\n"), 4)  # Firefox needs one to fetch its make
        self.assertEqual(self.read("out/brizo/omni.ja"), "pages\n")
        self.assertEqual(self.read("out/brizo/browser/application.ini"), "Name=Brizo\n")
        self.assertEqual(sorted(os.listdir(self.path("out"))), ["brizo", "compose.log"])

    def test_problems(self):
        for step in ("configure", "build pre-export", "build", "build -C browser/installer stage-package"):
            code, text = self.compose(FAILS=step)
            self.assertEqual(code, 1, step)
            self.assertIn("the reason\n::error::failed: ./mach --no-interactive " + step, text)
            shutil.rmtree(self.path("out"))
        code, text = self.compose(FORGOTTEN="distribution/distribution.ini")
        self.assertNotEqual(code, 0)
        self.assertIn("distribution/distribution.ini is missing", text)
        code, text = self.compose()
        self.assertEqual((code, "already exists" in text), (1, True))
        code, text = self.run_script("compose.sh")
        self.assertEqual((code, "<source-dir> <official-dir> <out-dir>" in text), (2, True))


class BuildUpdater(Steps):
    """Only the updater is compiled, with what it needs. `mach` only writes down what it was asked for."""

    UPDATER = "toolkit/mozapps/update/updater"

    def asked(self, system, **env):
        self.program("bin/uname", f"#!/bin/sh\necho {system}\n")
        self.program("source/mach", '#!/bin/sh\necho "$MOZCONFIG $*" >> "$TOOL_LOG"\n[ "$*" != "$FAILS" ]\n')
        mock.write(self.root, "log", "")
        code, text = self.run_script("build-updater.sh", self.path("source"), **env)
        self.assertEqual(code != 0, "FAILS" in env, text)
        start = self.path("source/mozconfig") + " --no-interactive build "
        return [line.replace(start, "") for line in self.read("log").splitlines()]

    def test_it_asks_for_nothing_else(self):
        self.assertEqual(self.asked("MINGW64_NT-10.0"), ["pre-export export", f"-C . {self.UPDATER}/target", f"-C {self.UPDATER} libs"])

    def test_on_a_mac_the_small_app_gets_its_texts_before_it_is_put_together(self):
        self.assertEqual(self.asked("Darwin"), ["pre-export export", f"-C . {self.UPDATER}/target",
                                                f"-C . {self.UPDATER}/InfoPlist.strings", f"-C {self.UPDATER} libs"])

    def test_it_stops_at_the_first_problem(self):
        self.assertEqual(self.asked("Darwin", FAILS="--no-interactive build pre-export export"), ["pre-export export"])


class OfficialFirefox(Steps):
    """fetch-official-binary.sh with pretended downloads."""
    FILES = {"macos-arm64": ("mac/en-US/Firefox {}.dmg", "firefox.dmg"),
             "windows-x64": ("win64/en-US/Firefox Setup {}.exe", "firefox-setup.exe")}

    def fetch(self, platform, data=b"browser", signature="good", signed=None):
        listed, saved = self.FILES[platform]
        listed = listed.format(VERSION)
        mock.write(self.root, "server/KEY", "key")
        mock.write(self.root, "server/SHA256SUMS.asc", signature)
        mock.write(self.root, "server/SHA256SUMS", f"{'0' * 64}  {listed}.asc\n{signed or hashlib.sha256(b'browser').hexdigest()}  {listed}\n")
        mock.write(self.root, "server/" + os.path.basename(listed).replace(" ", "%20"), data)
        dest = tempfile.mkdtemp(dir=self.root)
        code, text = self.run_script("fetch-official-binary.sh", VERSION, dest, platform, SERVER=self.path("server"))
        return code, text, os.path.isfile(os.path.join(dest, saved))

    def test_download(self):
        for platform in self.FILES:
            self.assertEqual(self.fetch(platform)[::2], (0, True), platform)
        for url in self.read("log").splitlines():
            self.assertTrue(url.startswith(f"https://archive.mozilla.org/pub/firefox/releases/{VERSION}/"), url)

    def test_changed_or_unsigned_files_are_refused(self):
        for bad in ({"data": b"other"}, {"signature": "forged"}, {"signed": "1" * 64}):
            code, text, saved = self.fetch("macos-arm64", **bad)
            self.assertNotEqual(code, 0, text)
            self.assertFalse(saved)


class Budget(Steps):
    def test_the_command_decides_the_exit_code(self):
        start = time.time()
        self.assertEqual(self.run_script("budget.sh", "20", "sh", "-c", "echo hello; exit 7"), (7, "hello\n"))
        self.assertEqual(self.run_script("budget.sh", "20", "true")[0], 0)
        self.assertLess(time.time() - start, 10, "the timer has to end together with the command")

    def test_the_whole_process_tree_is_stopped(self):
        beat = 'trap "{}" TERM; while :; do date >> "{}"; sleep 0.1; done &\n'
        tree = beat.format("exit", self.path("obedient")) + beat.format("", self.path("stubborn")) + "wait"
        start = time.time()
        code, text = self.run_script("budget.sh", "1", BASH, "-c", tree, BUDGET_GRACE="1")
        self.assertEqual(code, 124, text)
        self.assertLess(time.time() - start, 10)
        time.sleep(0.3)
        sizes = [os.path.getsize(self.path(n)) for n in ("obedient", "stubborn")]
        time.sleep(0.5)
        self.assertEqual([os.path.getsize(self.path(n)) for n in ("obedient", "stubborn")], sizes, "something is still running")

    def test_state_for_the_next_stage(self):
        csv = self.path("timings.csv")
        for command, state in ((["true"], "done"), (["sh", "-c", "exit 124"], "continue"), (["false"], "failed")):
            self.run_script("step.sh", csv, "compile", *command)
            self.run_script("step.sh", csv, "smoke_test", "false")
            self.assertEqual(self.run_script("compile-state.sh", csv), (0, f"state={state}\n"))
        self.assertEqual(self.run_script("compile-state.sh", self.path("nothing.csv")), (0, "state=failed\n"))


if __name__ == "__main__":
    unittest.main()
