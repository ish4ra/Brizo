import contextlib
import functools
import io
import json
import lzma
import os
import re
import shlex
import shutil
import tempfile
import unittest
import unittest.mock
from xml.etree import ElementTree

import mock_firefox as mock
import brand
import mar
import updates

NAMES = brand.load()
VERSION = NAMES["BRAND_VERSION"]
BUILD = "20261224101500"
ADDRESS = "https://github.com/ish4ra/Brizo"
MAC_UPDATER = "Contents/MacOS/updater.app/Contents/"
keys_for = functools.cache(mock.throwaway)  # making a key takes a second, so all tests share them


def quietly(*argv):
    """Run the command line: (exit status, output, error text)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = updates.main(list(argv))
    return status, out.getvalue(), err.getvalue()


def fake_app(root, platform, certificate, channel="beta", build=BUILD, compiled=None, **changes):
    """The few files of a packaged browser that matter for updates."""
    wanted = {**updates.settings(NAMES, channel, platform), **changes}
    mac = platform == "macos-arm64"
    place = "Contents/Resources/" if mac else ""
    program = b"\x00code\x00" + certificate + b"\x00" + wanted["UPDATE_VERSION"].encode() + b"\x00more code"
    accepted = wanted["MAR_CHANNEL_ID"]
    files = {
        place + "application.ini": f"[App]\nVendor=Brizo\nName={wanted['PROGRAM']}\nVersion={NAMES['FIREFOX_VERSION']}\n"
                                   f"BuildID={build}\n[AppUpdate]\nURL={wanted['UPDATE_URL']}\n",
        place + "platform.ini": "[Build]\n",
        place + "dependentlibs.list": "xul\n",
        place + "omni.ja": "everything",
        place + "browser/omni.ja": "browser",
        place + "precomplete": f'remove "{place}platform.ini"\n',
        place + "removed-files": "# old names\n" + place + "gone.dll\n" + place + "gone/\n" + place + "gone/*\n",
        place + "distribution/distribution.ini": "[Global]\n",
        updates.INSIDE[platform]["updater"]: program,
        updates.INSIDE[platform]["channels"]: f"\x00{accepted}\x00" if mac else f"[Settings]\nACCEPTED_MAR_CHANNEL_IDS={accepted}\n",
    }
    if mac:
        files |= {"Contents/Info.plist": "<plist/>"}
    else:
        files |= {"mozglue.dll": "library"}
    for name in ("program", "library"):
        # Like the real ones, the library also knows a number that has nothing to do with it.
        files[updates.INSIDE[platform][name].format(**NAMES)] = \
            f"{name}\x0020181001000000\x00{compiled or build}\x00more".encode()
    for name, content in files.items():
        mock.write(root, name, content)
        if name.startswith("Contents/MacOS/"):
            os.chmod(os.path.join(root, *name.split("/")), 0o755)
    return root


class WithKeys(unittest.TestCase):
    """Throwaway keys for both channels, in a folder that stands in for engine/gecko/update."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.keys, self.certificates = {}, {}
        os.mkdir(os.path.join(self.folder, "update"))
        for channel in updates.CHANNELS:
            self.keys[channel], source = keys_for(channel)
            shutil.copy(os.path.join(source, channel + ".der"), os.path.join(self.folder, "update"))
            with open(os.path.join(source, channel + ".der"), "rb") as f:
                self.certificates[channel] = f.read()
        patch = unittest.mock.patch.object(updates, "CERTIFICATES", os.path.join(self.folder, "update"))
        patch.start()
        self.addCleanup(patch.stop)

    def path(self, *parts):
        return os.path.join(self.folder, *parts)

    def app(self, platform="macos-arm64", name="app", **changes):
        return fake_app(self.path(name), platform, self.certificates["beta"], **changes)

    def run_with_key(self, *argv, key=None):
        with unittest.mock.patch.dict(os.environ, {updates.KEY_VARIABLE: (key or self.keys["beta"]).decode()}):
            result = quietly(*argv)
            if argv[0] in ("sign", "key"):  # no program that is started later can see it
                self.assertFalse(updates.KEY_VARIABLE in os.environ, "the key is still in the environment")
        return result


class Channels(WithKeys):
    def test_beta(self):
        found = updates.settings(NAMES, "beta", "windows-x64")
        self.assertEqual(found["MAR_CHANNEL_ID"], "brizo-beta")
        self.assertEqual(found["OTHER_CHANNEL_IDS"], ["brizo-stable"])
        self.assertEqual(found["RELEASE_TAG"], f"v{VERSION}")
        self.assertEqual(found["UPDATE_URL"], ADDRESS + "/raw/updates/beta/windows-x64.xml")
        self.assertEqual(found["UPDATE_FILE_URL"], f"{ADDRESS}/releases/download/v{VERSION}/{found['UPDATE_FILE']}")
        self.assertTrue(found["UPDATE_FILE"].endswith("-windows-x64.mar"))

    def test_nothing_is_the_same_in_both_channels(self):
        both = [updates.settings({**NAMES, "BRAND_VERSION": version}, channel, platform)
                for platform in updates.PLATFORMS for version, channel in (("1.2.3-beta.4", "beta"), ("1.2.3", "stable"))]
        for key in ("UPDATE_URL",):
            self.assertEqual(len({found[key] for found in both}), 4)
        for key in ("MAR_CHANNEL_ID", "RELEASE_TAG", "UPDATE_VERSION"):
            self.assertEqual(len({found[key] for found in both}), 2, key)

    def test_a_version_fits_one_channel_only(self):
        for version, channel in (("0.1.0-beta.1", "beta"), ("0.1.0", "stable")):
            for name in updates.CHANNELS:
                values = {**NAMES, "BRAND_VERSION": version}
                if name == channel:
                    updates.settings(values, name)
                else:
                    with self.assertRaisesRegex(updates.UpdateError, "does not belong to the channel"):
                        updates.settings(values, name)
        for version in ("0.1.0-alpha", "0.1.0-beta", "0.1.0-beta.1.2", "0.1", "0.1.0-beta.1\n"):
            for name in updates.CHANNELS:
                with self.assertRaises(updates.UpdateError):
                    updates.settings({**NAMES, "BRAND_VERSION": version}, name)

    def test_every_release_gets_a_bigger_number(self):
        order = [("161.0", "0.1.0-beta.1"), ("161.0", "0.1.0-beta.2"), ("161.0", "0.1.0-beta.10"), ("161.0", "0.2.0-beta.1"),
                 ("161.0.1", "0.2.0-beta.1"), ("161.0.1", "0.2.0-beta.2"), ("161.1", "0.2.0-beta.2"), ("162.0", "0.2.0-beta.3")]
        numbers = [[int(part) for part in updates.update_version(*pair).split(".")] for pair in order]
        self.assertEqual(numbers, sorted(numbers))
        self.assertEqual({len(number) for number in numbers}, {7})
        with self.assertRaises(updates.UpdateError):
            updates.update_version("161.0.1.2", "0.1.0-beta.1")

    def test_only_two_platforms_and_two_channels(self):
        for channel, platform in (("beta", "linux-x64"), ("nightly", "macos-arm64"), ("release", None), ("", None)):
            with self.assertRaises(updates.UpdateError):
                updates.settings(NAMES, channel, platform)

    def test_channels_never_share_a_key(self):
        updates.certificates("beta")
        shutil.copy(self.path("update", "beta.der"), self.path("update", "stable-next.der"))
        for channel in updates.CHANNELS:
            with self.assertRaisesRegex(updates.UpdateError, "must not share a key"):
                updates.certificates(channel)

    def test_a_second_key_for_the_changeover(self):
        first, second = updates.certificates("beta")
        self.assertEqual(first, second)
        os.rename(self.path("update", "stable.der"), self.path("update", "beta-next.der"))
        first, second = updates.certificates("beta")
        self.assertEqual([os.path.basename(path) for path in (first, second)], ["beta.der", "beta-next.der"])


class Packing(WithKeys):
    def test_the_whole_app_goes_in(self):
        for platform in updates.PLATFORMS:
            app = self.app(platform, platform)
            file = updates.pack(app, "brizo-beta", "1", "brizo.exe", x86=platform == "windows-x64")
            names = [name for name, _mode, _content in file.entries]
            self.assertEqual(names, [updates.INSTRUCTIONS, *sorted(updates.files_of(app))])
            for name, mode, content in file.entries[1:]:
                with open(os.path.join(app, *name.split("/")), "rb") as f:
                    self.assertEqual(lzma.decompress(content), f.read(), name)
                self.assertEqual(mode, 0o755 if name.startswith("Contents/MacOS/") else 0o644, name)

    def test_instructions(self):
        app = self.app("windows-x64")
        text = lzma.decompress(updates.pack(app, "brizo-beta", "1", "brizo.exe").content(updates.INSTRUCTIONS)).decode()
        lines = text.splitlines()
        self.assertEqual(lines[:2], ['type "complete"', 'add "dependentlibs.list"'])
        # The program itself comes last, so a half-finished update can never start.
        self.assertEqual(lines[-5:], [f'add "{name}"' for name in ("xul.dll", "browser/omni.ja", "omni.ja", "mozglue.dll", "brizo.exe")])
        # "tobedeleted" is where an earlier update left its updater, because Windows cannot delete a running program.
        self.assertEqual([line for line in lines if line.startswith("r")],
                         ['rmrfdir "tobedeleted/"', 'rmrfdir "gone/"', 'rmdir "gone/"', 'remove "gone.dll"',
                          'remove "distribution/policies.json"'])
        added = re.findall(r'^add "(.+)"$', text, re.M)
        self.assertEqual(sorted(added), sorted(updates.files_of(app)))  # every file, and no file twice
        mac = lzma.decompress(updates.pack(self.app("macos-arm64", "mac"), "brizo-beta", "1").content(updates.INSTRUCTIONS))
        self.assertNotIn(b"tobedeleted", mac)
        self.assertIn(b'\nremove "Contents/Resources/distribution/policies.json"\n', mac)

    def test_a_file_that_is_back_is_not_removed(self):
        app = self.app("windows-x64")
        mock.write(app, updates.GONE[0], "{}")
        text = lzma.decompress(updates.pack(app, "brizo-beta", "1", "brizo.exe").content(updates.INSTRUCTIONS)).decode()
        self.assertNotIn(f'remove "{updates.GONE[0]}"', text)
        self.assertIn(f'add "{updates.GONE[0]}"', text)

    def test_unusable_folders(self):
        with self.assertRaisesRegex(updates.UpdateError, "not a packaged browser"):
            updates.pack(self.path("update"), "brizo-beta", "1")
        app = self.app()
        os.symlink("XUL", os.path.join(app, "Contents", "MacOS", "link"))
        with self.assertRaisesRegex(updates.UpdateError, "is a link"):
            updates.pack(app, "brizo-beta", "1")
        os.unlink(os.path.join(app, "Contents", "MacOS", "link"))
        mock.write(app, 'Contents/quote".txt', "x")
        with self.assertRaisesRegex(updates.UpdateError, "unusable file name"):
            updates.pack(app, "brizo-beta", "1")


class Inspecting(WithKeys):
    def refused(self, *problems, platform="macos-arm64", trusted=None, **changes):
        app = self.app(platform, "changed", **changes)
        wanted = updates.settings(NAMES, "beta", platform)
        file = updates.pack(app, wanted["MAR_CHANNEL_ID"], wanted["UPDATE_VERSION"])
        with self.assertRaises(updates.UpdateError) as caught:
            updates.inspect(file, NAMES, wanted, platform, trusted or updates.certificates("beta"))
        for problem in problems:
            self.assertIn(problem, str(caught.exception))
        self.assertEqual(str(caught.exception).count("\n"), len(problems))

    def test_a_good_app(self):
        for platform in updates.PLATFORMS:
            wanted = updates.settings(NAMES, "beta", platform)
            file = updates.pack(self.app(platform, platform), wanted["MAR_CHANNEL_ID"], wanted["UPDATE_VERSION"])
            self.assertEqual(updates.inspect(file, NAMES, wanted, platform, updates.certificates("beta")), BUILD)

    def test_an_app_that_could_not_take_the_next_update(self):
        for platform in updates.PLATFORMS:
            self.refused("the update address is", platform=platform, UPDATE_URL="https://aus5.mozilla.org/update.xml")
            self.refused("does not know its own version", platform=platform, UPDATE_VERSION="161.0.1")
            self.refused("does not accept brizo-beta", platform=platform, MAR_CHANNEL_ID="firefox-mozilla-release")
            self.refused("does not accept brizo-beta", "accepts brizo-stable", platform=platform, MAR_CHANNEL_ID="brizo-stable")
            self.refused("accepts brizo-stable", platform=platform, MAR_CHANNEL_ID="brizo-beta,brizo-stable")
            self.refused("does not know the key stable.der", platform=platform, trusted=updates.certificates("stable"))
        self.refused("the program is 'Firefox'", PROGRAM="Firefox")
        self.refused("is not a build number", build="yesterday", compiled="yesterday",
                     *("is build 20181001000000, but application.ini says yesterday",) * 2)

    def test_an_app_that_would_take_itself_for_a_new_version(self):
        """The two numbers of 0.1.0-beta.2 for the Mac. It downloaded itself after every start."""
        real = {"build": "20261226081554", "compiled": "20261226075707"}
        for platform, program, library in (("macos-arm64", "Contents/MacOS/brizo", "Contents/MacOS/XUL"),
                                           ("windows-x64", "brizo.exe", "xul.dll")):
            self.refused(f"{program} is build 20181001000000 or 20261226075707, but application.ini says 20261226081554",
                         f"{library} is build", "the same update again and again", platform=platform, **real)

    def test_the_numbers_in_a_program(self):
        for content, numbers in ((b"a\x0020261226075707\x00b", ["20261226075707"]), (b"20261226075707", []),
                                 (b"120261226075707\x00", []), (b"2026122607570\x00", []), (b"", []),
                                 ("20261226075707\0".encode("utf-16-le"), []),
                                 (b"20261226081554\x0020261226075707\x0020261226081554\x00", ["20261226075707", "20261226081554"])):
            self.assertEqual(updates.build_numbers(content), numbers, content)

    def test_who_wants_an_update(self):
        text = ('<updates><update type="minor" appVersion="161.0.1" buildID="20261226081554" displayVersion="0.1.0-beta.2">'
                '<patch type="complete" URL="x" size="1"/></update></updates>')
        for firefox, build, wants in (("161.0.1", "20261226075707", True), ("161.0.1", "20261226081554", False),
                                      ("161.0.1", "20261226081555", False), ("161.0", "20270101000000", True),
                                      ("162.0", "20200101000000", False), ("161.0.2", "20200101000000", False)):
            self.assertEqual(updates.offered(text, firefox, build), wants, (firefox, build))


class CommandLine(WithKeys):
    """The way of a release: ready, key, pack, sign, manifest, newer."""

    def release(self, platform, build=BUILD):
        app = self.app(platform, platform + build, build=build)
        unsigned, signed, manifest = (self.path(f"{platform}-{build}.{end}") for end in ("unsigned", "mar", "xml"))
        for argv in (("pack", app, platform, "beta", unsigned), ("sign", platform, "beta", unsigned, signed),
                     ("manifest", platform, "beta", signed, manifest)):
            status, _, problem = self.run_with_key(*argv)
            self.assertEqual((status, problem), (0, ""), argv)
        return signed, manifest

    def test_from_the_app_to_the_manifest(self):
        for platform in updates.PLATFORMS:
            signed, manifest = self.release(platform)
            wanted = updates.settings(NAMES, "beta", platform)
            mar.verify(mar.read(signed), self.path("update", "beta.der"))
            with open(manifest, encoding="utf-8") as f:
                text = f.read()
            update, = ElementTree.fromstring(text)
            patch, = update
            self.assertEqual(update.attrib, {
                "type": "minor", "displayVersion": VERSION, "appVersion": NAMES["FIREFOX_VERSION"],
                "platformVersion": NAMES["FIREFOX_VERSION"], "buildID": BUILD, "detailsURL": wanted["RELEASE_URL"]})
            self.assertEqual(patch.attrib, {"type": "complete", "URL": wanted["UPDATE_FILE_URL"],
                                            "size": str(os.path.getsize(signed))})
            # Every address leads to the project, never to a server of Mozilla.
            self.assertEqual(set(re.findall(r"https?://[^/\"]+/[^/\"]+/[^/\"]+", text)), {ADDRESS})

    def test_two_files_that_every_browser_must_refuse(self):
        self.release("macos-arm64")
        beta = self.path("update", "beta.der")
        other, older = (mar.read(self.path(f"must-be-refused-{name}.mar")) for name in ("wrong-channel", "older"))
        for file in (other, older):
            mar.verify(file, beta)
            self.assertEqual([lzma.decompress(content) for _name, _mode, content in file.entries], [b'type "complete"\n'])
        self.assertEqual((other.channel, older.channel), ("brizo-beta-other", "brizo-beta"))
        self.assertEqual(older.version, "0.0.1")

    def test_ready_and_key(self):
        status, text, _ = quietly("ready", "beta")
        self.assertEqual((status, json.loads(text)["RELEASE_TAG"]), (0, f"v{VERSION}"))
        self.assertIn("does not belong to the channel stable", quietly("ready", "stable")[2])
        self.assertEqual(self.run_with_key("key", "beta")[0], 0)
        status, _, problem = self.run_with_key("key", "beta", key=self.keys["stable"])
        self.assertEqual((status, "the private key and beta.der do not belong together" in problem), (1, True))
        os.unlink(self.path("update", "beta.der"))
        status, _, problem = quietly("ready", "beta")
        self.assertEqual(status, 1)
        self.assertRegex(problem, r"beta\.der is missing.*README\.md")

    def test_a_missing_or_damaged_key(self):
        unsigned = self.path("file.mar")
        self.assertEqual(quietly("pack", self.app(), "macos-arm64", "beta", unsigned)[0], 0)
        good = self.keys["beta"]
        for key in (b" ", b"ssh-ed25519 AAAA", good[:400], good.replace(b"PRIVATE", b"PUBLIC"), good[:900] + good[1000:]):
            status, out, problem = self.run_with_key("sign", "macos-arm64", "beta", unsigned, self.path("signed.mar"), key=key)
            self.assertEqual((status, out), (1, ""))
            for line in good.decode().splitlines()[1:-1]:
                self.assertNotIn(line, problem)
        self.assertFalse(os.path.exists(self.path("signed.mar")))

    def test_the_key_of_the_other_channel_signs_nothing(self):
        unsigned = self.path("file.mar")
        quietly("pack", self.app(), "macos-arm64", "beta", unsigned)
        status, _, problem = self.run_with_key("sign", "macos-arm64", "beta", unsigned, self.path("signed.mar"), key=self.keys["stable"])
        self.assertEqual((status, "does not belong to beta.der" in problem), (1, True))
        self.assertFalse(os.path.exists(self.path("signed.mar")))

    def test_a_manifest_needs_our_signature(self):
        unsigned = self.path("file.mar")
        quietly("pack", self.app(), "macos-arm64", "beta", unsigned)
        status, _, problem = quietly("manifest", "macos-arm64", "beta", unsigned, self.path("out.xml"))
        self.assertEqual((status, "not signed" in problem), (1, True))
        # Files for the two platforms cannot be mixed up either.
        signed, _ = self.release("windows-x64")
        self.assertEqual(quietly("manifest", "macos-arm64", "beta", signed, self.path("out.xml"))[0], 1)
        self.assertFalse(os.path.exists(self.path("out.xml")))

    def test_only_newer_releases_are_published(self):
        _, first = self.release("macos-arm64")
        with open(first, encoding="utf-8") as f:
            text = f.read()

        def compare(new, published, channel="beta"):
            for name, content in (("new.xml", new), ("old.xml", published)):
                with open(self.path(name), "w", encoding="utf-8") as f:
                    f.write(content)
            return quietly("newer", channel, self.path("new.xml"), self.path("old.xml"))[0]
        second = text.replace(VERSION, "9.0.0-beta.2").replace(BUILD, "20261231000000")
        self.assertEqual(compare(second, text), 0)
        self.assertEqual(compare(text, second), 1)
        self.assertEqual(compare(text, text), 1)
        self.assertEqual(compare(text.replace(VERSION, "9.0.0-beta.2"), text), 1)  # the same build again
        self.assertEqual(compare(text.replace(BUILD, "20261231000000"), text), 1)         # the same version again
        self.assertEqual(compare(second, text, "stable"), 1)
        self.assertEqual(compare(second.replace("9.0.0-beta.2", "9.0.0"), text), 1)       # a stable version in beta
        self.assertEqual(compare("<updates/>", text), 1)

    def test_a_rehearsal_has_a_key_of_its_own(self):
        path, key = self.path("update", "beta.der"), self.path("key.pem")
        with unittest.mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}):
            self.assertEqual(quietly("throwaway", "beta", key)[0], 1, "it would replace the real certificate")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.certificates["beta"])
        with unittest.mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
            status, out, err = quietly("throwaway", "beta", key)
            self.assertEqual((status, err), (0, ""))
            self.assertNotIn("PRIVATE", out)
            self.assertEqual(quietly("throwaway", "beta", key)[0], 1, "it never overwrites a key")
            self.assertEqual(quietly("throwaway", "nightly", self.path("other.pem"))[0], 1)
        with open(key, "rb") as f:
            self.assertEqual(self.run_with_key("key", "beta", key=f.read())[0], 0)
        self.assertEqual(self.run_with_key("key", "beta")[0], 1, "the real key signs nothing for it")

    def test_wrong_use(self):
        for argv in ((), ("sign",), ("pack", "a"), ("unknown", "beta")):
            self.assertEqual(quietly(*argv)[0], 2)


class Repository(unittest.TestCase):
    def test_the_guide_makes_the_same_kind_of_key_as_the_tests(self):
        """What the owner is told to paste is what every rehearsal tries, also with the openssl of a Mac."""
        with open(os.path.join(mock.GECKO, "update", "README.md"), encoding="utf-8") as f:
            told, = re.findall(r"openssl (req .+?) && ls", f.read())
        told, used = shlex.split(told), {}
        for program in (b"LibreSSL 3.3.6", b"OpenSSL 3.0.13 30 Jan 2024", b"OpenSSL 3.2.0", b"OpenSSL 3.5.4", b"OpenSSL 4.0.0"):
            with unittest.mock.patch.object(mar, "openssl", return_value=program) as openssl:
                with self.assertRaises(FileNotFoundError):  # the key that openssl did not make
                    mar.throwaway_key("beta.der")
            used[program] = list(openssl.call_args.args)
        for words in (told, *used.values()):
            for option in ("-subj", "-keyout", *["-config"] * ("-config" in words)):  # the name and the places are free
                del words[words.index(option) + 1]
        # OpenSSL needs a few words more to make the certificate that a Mac makes.
        more = [[word for word in words if word not in told] for words in used.values()]
        self.assertEqual(more, [[], ["-config"], *[["-config", "-x509v1"]] * 3])
        for words in used.values():
            self.assertEqual([word for word in words if word in told], told)

    def test_no_private_key_and_no_other_file_among_the_certificates(self):
        folder = os.path.join(mock.GECKO, "update")
        for name in os.listdir(folder):
            self.assertRegex(name, r"^(README\.md|(beta|stable)(-next)?\.der)$")
            if name.endswith(".der"):
                mar.public_key(os.path.join(folder, name))


if __name__ == "__main__":
    unittest.main()
