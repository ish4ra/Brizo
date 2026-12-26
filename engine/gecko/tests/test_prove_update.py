"""prove_update.py has to notice an updater that does something wrong. The updaters here are small
Python programs with the command line of Firefox's updater: a good one, and several bad ones."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
import unittest.mock
import urllib.request

import mock_firefox as mock
import brand
import mar
import prove_update
import updates

UPDATER = '''#!/usr/bin/env python3
import lzma, os, re, shutil, sys
sys.dont_write_bytecode = True
sys.path.insert(0, {gecko!r})
import mar
BAD = {bad!r}
_, _, patch, install, target, _, pid = sys.argv
own = os.path.join(install, "Contents", "Resources")
windows = not os.path.isdir(own)
if windows:
    own = install


def done(status):
    with open(os.path.join(patch, "update.status"), "w") as f:
        f.write(status + "\\n")
    with open(os.path.join(patch, "update.log"), "w") as f:
        f.write("this is the log of the updater\\n")
    sys.exit()


if pid == "0/replace":
    shutil.move(target, install + ".new")
    shutil.move(install, install + ".old")
    shutil.move(install + ".new", install)
    if windows:  # it cannot delete itself while it runs
        os.makedirs(os.path.join(install, "tobedeleted"), exist_ok=True)
        shutil.move(os.path.join(install + ".old", "updater.exe"), os.path.join(install, "tobedeleted", "rep1"))
        if BAD == "hides another file":
            shutil.move(os.path.join(install + ".old", "xul.dll"), os.path.join(install, "tobedeleted", "rep2"))
    shutil.rmtree(install + ".old")
    done("succeeded")
try:
    with open(os.path.join(patch, "update.mar"), "rb") as f:
        file = mar.parse(f.read())
    if BAD != "takes everything":
        mar.verify(file, {certificate!r})
except mar.MarError:
    if BAD == "changes files before it checks":
        with open(os.path.join(own, "platform.ini"), "a") as f:
            f.write("changed")
    done("failed: 19")
if file.channel != "brizo-beta" and BAD != "takes other channels":
    done("failed: 22")
if file.version == "0.0.1" and BAD != "takes older files":
    done("failed: 23")
if pid == "-1":
    shutil.copytree(install, target)
with open(os.path.join(own, "precomplete")) as f:
    for name in re.findall(r'^remove "(.+)"$', f.read(), re.M):
        if BAD != "leaves old files" and os.path.exists(os.path.join(target, name)):
            os.remove(os.path.join(target, name))
instructions = lzma.decompress(file.entries[0][2]).decode()
for name in re.findall(r'^rmrfdir "(.+)"$', instructions, re.M):
    if BAD != "lets old updaters pile up":
        shutil.rmtree(os.path.join(target, name), ignore_errors=True)
for name in re.findall(r'^remove "(.+)"$', instructions, re.M):
    if BAD != "ignores the list of removed files" and os.path.exists(os.path.join(target, name)):
        os.remove(os.path.join(target, name))
for name, mode, content in file.entries[1:]:
    path = os.path.join(target, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if BAD == "forgets a file" and name.endswith("dependentlibs.list"):
        continue
    if os.path.exists(path):
        os.remove(path)
    with open(path, "wb") as f:
        f.write(lzma.decompress(content))
    os.chmod(path, 0o644 if BAD == "loses the right to run" else mode)
with open(os.path.join(target, "update_telemetry.json"), "w") as f:
    f.write("only on this computer")
done("applied" if pid == "-1" else "succeeded")
'''
# Only the folder layouts of the two systems matter here; no program of theirs is needed.
MAC, WINDOWS = "macos-arm64", "windows-x64"
NAMES = brand.load()
BUILD, OLDER_BUILD = "20261226081554", "20261225142825"


def a_browser(program, texts, _work):
    """In the place of ask(), which starts the browser. Like the real one, it knows only the number in its program."""
    with open(program, "rb") as f:
        [build] = updates.build_numbers(f.read())
    offers = [updates.read_manifest(text)["buildID"] for text in texts]
    return [{"build": build, "read": [offer], "wants": offer if offer > build else None} for offer in offers]


@unittest.skipIf(os.name == "nt", "the stand-in updaters need a Unix shell line")
class Prove(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.key, self.trusted = mock.throwaway()
        self.trusted = os.path.join(self.trusted, "beta.der")
        self.signed = os.path.join(self.folder, "signed.mar")

    platform = MAC
    browser = staticmethod(a_browser)

    def app(self, name, bad=None, text="new", build=None):
        root, mac = os.path.join(self.folder, name), self.platform == MAC
        resources = "Contents/Resources/" if mac else ""
        files = {resources + "platform.ini": f"[Build]\n; {text}\n", resources + "dependentlibs.list": "xul\n",
                 resources + "precomplete": f'remove "{resources}platform.ini"\n',
                 "Contents/Info.plist" if mac else "xul.dll": text}
        for path, content in files.items():
            mock.write(root, path, content)
        mock.write(root, updates.INSIDE[self.platform]["program"].format(**NAMES),
                   b"program\0" + (build or (BUILD if text == "new" else OLDER_BUILD)).encode() + b"\0")
        program = updates.INSIDE[self.platform]["updater"]
        mock.write(root, program, UPDATER.format(gecko=mock.GECKO, certificate=self.trusted, bad=bad))
        os.chmod(os.path.join(root, *program.split("/")), 0o755)
        return root

    def sign(self, app, build=BUILD):
        file = updates.pack(app, "brizo-beta", "161.0.1.0.1.0.1")
        mar.write(self.signed, mar.sign(file, self.key, self.trusted))
        for name, wrong in updates.never_acceptable(file, self.key, self.trusted).items():
            mar.write(os.path.join(self.folder, f"must-be-refused-{name}.mar"), wrong)
        text = updates.manifest(mar.read(self.signed), 1, NAMES, updates.settings(NAMES, "beta", self.platform), build)
        mock.write(self.folder, self.platform + ".xml", text)

    def prove(self, *apps, options=()):
        out, err = io.StringIO(), io.StringIO()
        real = prove_update.subprocess.run

        def run(command, **options):
            """macOS checks the seal of the app at the end. Here only the call is recorded."""
            if command[0] != "codesign":
                return real(command, **options)
            self.checked.append(command[-1])
            return unittest.mock.Mock(returncode=self.seal, stderr="a sealed resource is missing or invalid")
        strange_key, folder = mock.throwaway("stable")

        def stranger(certificate):
            """One key for all tests, because making a new one takes a second."""
            shutil.copy(os.path.join(folder, "stable.der"), certificate)
            return strange_key
        self.checked = []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                unittest.mock.patch.object(prove_update.subprocess, "run", run), \
                unittest.mock.patch.object(prove_update.mar, "throwaway_key", stranger), \
                unittest.mock.patch.object(prove_update, "ask", self.browser):
            status = prove_update.main([*options, apps[0], self.signed, self.platform, *apps[1:]])
        return status, out.getvalue(), err.getvalue()

    seal = 0

    def test_a_good_updater(self):
        app = self.app("Brizo.app")
        self.sign(app)
        before = prove_update.tree(app)
        status, text, problem = self.prove(app)
        self.assertEqual((status, problem), (0, ""))
        self.assertEqual(text.count("refused, nothing changed"), 5)
        for part in ("without a signature (error 19)", "somebody else's signature (error 19)", "changed after signing (error 19)",
                     "another channel (error 22)", "older than the browser (error 23)", "accepted: the signed", "seal", "finds nothing newer"):
            self.assertIn(part, text)
        self.assertEqual(prove_update.tree(app), before)  # it works on copies
        self.assertEqual(len(self.checked), 1)
        self.assertNotEqual(self.checked[0], app)

    def test_every_kind_of_bad_updater_is_noticed(self):
        for bad, problem in (("takes everything", "without a signature|expected 'failed: 19'"),
                             ("takes other channels", "expected 'failed: 22'"),
                             ("takes older files", "expected 'failed: 23'"),
                             ("changes files before it checks", "still changed Contents/Resources/platform.ini"),
                             ("leaves old files", "different: Contents/Resources/old.txt"),
                             ("forgets a file", "different: Contents/Resources/dependentlibs.list"),
                             ("loses the right to run", "different: Contents/MacOS/updater.app")):
            app = self.app(bad + ".app", bad)
            self.sign(app)
            status, _, text = self.prove(app)
            self.assertEqual(status, 1, bad)
            self.assertRegex(text, problem)

    def test_windows_keeps_the_old_updater_and_nothing_else(self):
        self.platform = WINDOWS
        app = self.app("brizo")
        self.sign(app)
        status, text, problem = self.prove(app, self.app("older", text="old"))
        self.assertEqual((status, problem), (0, ""))
        self.assertEqual(text.count("refused, nothing changed"), 5)
        self.assertIn("accepted by the release that people have now", text)
        self.assertEqual(self.checked, [])  # there is no seal on Windows
        for bad, problem in (("hides another file", "different: tobedeleted/rep2"),
                             ("lets old updaters pile up", "different: tobedeleted/from-an-earlier-update")):
            app = self.app(bad, bad)
            self.sign(app)
            status, _, text = self.prove(app)
            self.assertEqual(status, 1, bad)
            self.assertIn(problem, text)

    def test_no_update_is_left_after_the_update(self):
        """0.1.0-beta.2 for the Mac: the manifest had the number of application.ini, and the programs an older one.
        Every start fetched the same version again."""
        for platform, name in ((MAC, "Brizo.app"), (WINDOWS, "brizo")):
            self.platform = platform
            app, older = self.app(name, build="20261226075707"), self.app("older/" + name, text="old")
            self.sign(app, build="20261226081554")
            status, text, problem = self.prove(app, older)
            self.assertEqual(status, 1)
            self.assertIn("accepted by the release that people have now", text)  # the updater itself did its work
            self.assertIn("the app takes its own version for a new one, and would fetch it after every start", problem)
            self.sign(app, build="20261226075707")
            status, text, problem = self.prove(app, older)
            self.assertEqual((status, problem), (0, ""))
            self.assertIn("the release that people have now wants this update", text)
            self.assertIn("finds nothing newer", text)

    def test_a_browser_that_would_never_update_again(self):
        def deaf(*args):
            return [{**answer, "wants": None} for answer in a_browser(*args)]

        def lost(*args):
            return [{**answer, "read": []} for answer in a_browser(*args)]

        def other(*args):
            return [{**answer, "build": BUILD[:-1] + "9"} for answer in a_browser(*args)]
        app = self.app("Brizo.app")
        self.sign(app)
        for browser, reason in ((deaf, "does not compare as updates.offered"), (lost, "but the browser says"),
                                (other, "but the browser says")):
            self.browser = browser
            status, _, problem = self.prove(app)
            self.assertEqual((status, reason in problem), (1, True), problem)

    def test_an_update_that_nobody_would_get(self):
        app, older = self.app("Brizo.app"), self.app("older.app", text="old", build="20270101000000")
        self.sign(app)
        status, _, problem = self.prove(app, older)
        self.assertEqual((status, "does not want this update" in problem), (1, True), problem)

    def test_the_web_server_gives_exactly_the_manifest(self):
        texts = ["<updates>one</updates>\n", "<updates>zwei \u00fc</updates>\n"]
        with prove_update.served(texts) as addresses:
            for text, address in zip(texts, addresses):
                self.assertTrue(address.startswith("http://127.0.0.1:"))
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(address, timeout=10) as answer:
                    self.assertEqual(answer.read().decode(), text)

    def test_the_question_uses_the_browsers_own_code(self):
        for part in ("checker.checkForUpdates(", "service.selectUpdate(answer.updates)", "Services.appinfo.appBuildID"):
            self.assertIn(part, prove_update.ASK)
        self.assertNotIn("downloadUpdate", prove_update.ASK)

    def test_a_broken_seal_is_noticed(self):
        self.seal = 1
        app = self.app("Brizo.app")
        self.sign(app)
        status, _, problem = self.prove(app)
        self.assertEqual((status, "seal of the app's signature is broken" in problem), (1, True))

    def test_the_release_that_people_have_now(self):
        app = self.app("Brizo.app")
        self.sign(app)
        status, text, problem = self.prove(app, self.app("older.app", text="old"))
        self.assertEqual((status, problem), (0, ""))
        self.assertIn("accepted by the release that people have now", text)
        self.assertEqual(len(self.checked), 2)
        for bad, reason in (("takes nothing", "did not prepare the update: 'failed: 19'"), ("leaves old files", "old.ini")):
            older = self.app(bad + ".app", bad, text="old")
            if bad == "takes nothing":  # an older app with another key: it could never update itself
                program = os.path.join(older, *updates.INSIDE[MAC]["updater"].split("/"))
                with open(program, encoding="utf-8") as f:
                    code = f.read()
                other = os.path.join(mock.throwaway("stable")[1], "stable.der")
                with open(program, "w", encoding="utf-8") as f:
                    f.write(code.replace(self.trusted, other))
            else:
                mock.write(older, "Contents/Resources/old.ini", "x")
                mock.write(older, "Contents/Resources/precomplete", 'remove "Contents/Resources/old.ini"\n')
            status, _, problem = self.prove(app, older)
            self.assertEqual((status, reason in problem), (1, True), problem)

    def test_a_file_that_the_old_version_does_not_list(self):
        """0.1.0-beta.1 has a policies.json, and Firefox leaves the folder distribution/ out of `precomplete`.
        If the file stayed, people would go on reading that an organization manages their browser."""
        for platform, resources in ((MAC, "Contents/Resources/"), (WINDOWS, "")):
            self.platform = platform
            name = "Brizo.app" if platform == MAC else "brizo"
            for bad, good in ((None, True), ("ignores the list of removed files", False)):
                app = self.app(f"{bad}/{name}", bad)
                older = self.app(f"{bad}-older/{name}", bad, text="old")
                mock.write(older, resources + "distribution/policies.json", "{}")
                self.sign(app)
                status, _, problem = self.prove(app, older)
                self.assertEqual((status, f"{resources}distribution/policies.json" in problem), (int(not good), not good), problem)

    def test_a_rehearsal_over_the_release_that_people_have_now(self):
        """The key of a rehearsal is new every time, so a published updater refuses its files."""
        for platform, resources in ((MAC, "Contents/Resources/"), (WINDOWS, "")):
            self.platform = platform
            name = "Brizo.app" if platform == MAC else "brizo"
            app, older = self.app(name), self.app("older/" + name, "takes nothing", text="old")
            program = updates.INSIDE[platform]["updater"]
            mock.write(older, program, "#!/bin/sh\necho 'failed: 19' > \"$2/update.status\"\n")
            os.chmod(os.path.join(older, *program.split("/")), 0o755)
            self.sign(app)
            before = prove_update.tree(older)
            self.assertEqual(self.prove(app, older)[0], 1)
            status, text, problem = self.prove(app, older, options=["--rehearsal"])
            self.assertEqual((status, problem), (0, ""))
            self.assertIn("accepted by the release that people have now, with the same result (with the updater of the new one", text)
            self.assertEqual(prove_update.tree(older), before)  # it works on a copy
            mock.write(older, resources + "distribution/left.txt", "x")
            status, _, problem = self.prove(app, older, options=["--rehearsal"])
            self.assertEqual((status, f"different: {resources}distribution/left.txt" in problem), (1, True), problem)

    def test_wrong_use(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(prove_update.main(["app"]), 2)
        self.assertIn("prove_update.py [--rehearsal] <app folder>", err.getvalue())


if __name__ == "__main__":
    unittest.main()
