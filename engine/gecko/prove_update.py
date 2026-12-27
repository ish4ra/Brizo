#!/usr/bin/env python3
"""Let the real updater of a packaged app judge update files, on the system the app is made for.

    prove_update.py [--rehearsal] <app folder> <signed.mar> <platform> [<older app folder>]

Starts the updater program the way the browser does (toolkit/xre/nsUpdateDriver.cpp), always on
copies of the app:
  * It must refuse, and change nothing: a file without a signature, with somebody else's signature,
    a file that was changed after signing, one for another channel, and an older one. The last two
    carry the right signature; `updates.py sign` put them next to the signed file.
  * It must apply the right file, in the two steps that the browser uses (prepare a new copy, then
    swap it with the old one). The result must be exactly the packaged app, down to the last byte.
    On macOS the seal of the app's signature must still be whole. On Windows, one more file is normal: the
    old updater itself, because Windows cannot delete a running program. The next update clears it.
  * If an older app is given (the release that people have now), its own updater must do the same.
  * After the update, there must be no update left. The updated app is started, and its own update service
    reads the very manifest that will be published: it must not want it. With 0.1.0-beta.2 it did, and
    fetched the same version after every start. So that this proves something, the same browser must want a
    manifest whose build is one second younger, and the older app must want the new one.
    The manifest is <platform>.xml next to the signed file. The browser gets it from this computer.

--rehearsal: the update file is signed with a key that was made for the test, which no published release
trusts. So the copy of the older app gets the updater of the new one. Everything else is the real thing:
the older app's files, its own list of them, and what the updater does with both.

Python standard library only. Exit status 1 if the updater did anything else than expected.
"""
import contextlib
import hashlib
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402
import mar  # noqa: E402
import smoke_test  # noqa: E402
import updates  # noqa: E402

# toolkit/mozapps/update/common/updatererrors.h
WRONG_SIGNATURE, WRONG_CHANNEL, OLDER = 19, 22, 23
# The updater notes here when it ran. The file stays on the computer.
LEFT_BY_THE_UPDATER = {"update_telemetry.json"}
ARGUMENTS_VERSION = "3"


class ProofError(Exception):
    pass


def tree(folder):
    """{name: (hash, executable)} of every file. Windows has no executable bit."""
    found = {}
    for name, mode in updates.files_of(folder).items():
        with open(os.path.join(folder, *name.split("/")), "rb") as f:
            found[name] = (hashlib.sha256(f.read()).hexdigest(), os.name != "nt" and mode == 0o755)
    return found


def differences(found, expected):
    names = sorted(name for name in set(found) | set(expected)
                   if found.get(name) != expected.get(name) and name not in LEFT_BY_THE_UPDATER)
    return ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")


def copy(source, target):
    if os.name == "nt":
        (shutil.copytree if os.path.isdir(source) else shutil.copy2)(source, target)
    else:
        subprocess.run(["cp", "-Rp", source, target], check=True)


class Updater:
    """One installed copy of the app, and the folder where the browser puts a downloaded update."""

    def __init__(self, app, work, platform):
        self.app = os.path.join(work, "installed", os.path.basename(app.rstrip("/\\")))
        self.patch = os.path.join(work, "updates", "0")
        self.name, self.windows = updates.INSIDE[platform]["updater"], platform.startswith("windows")
        self.program = os.path.join(self.app, *self.name.split("/"))
        # The browser prepares the new copy in the same places.
        self.staged = os.path.join(self.patch, "Updated.app") if platform.startswith("macos") else \
            os.path.join(self.app, "updated")
        os.makedirs(os.path.dirname(self.app))
        copy(app, self.app)
        os.makedirs(self.patch)

    def borrow(self, app):
        """Take the updater of another app: on a Mac a small app of its own, on Windows one program."""
        part = self.name.split("/Contents/")[0].split("/")
        mine = os.path.join(self.app, *part)
        if os.path.isdir(mine):
            shutil.rmtree(mine)
        else:
            os.remove(mine)
        copy(os.path.join(app, *part), mine)

    def run(self, apply_to, wait):
        environment = {key: value for key, value in os.environ.items() if key != updates.KEY_VARIABLE}
        subprocess.run([self.program, ARGUMENTS_VERSION, self.patch, self.app, apply_to, "first", wait],
                       env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900, check=False)
        with open(os.path.join(self.patch, "update.status"), encoding="ascii") as f:
            return f.read().strip()

    def log(self):
        path = os.path.join(self.patch, "update.log")
        if not os.path.exists(path):
            return "(no log)"
        with open(path, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-30:])

    def offer(self, content):
        for name, data in (("update.mar", content), ("update.status", b"pending\n")):
            with open(os.path.join(self.patch, name), "wb") as f:
                f.write(data)

    def refuse(self, content, code):
        """Offer a file that must be refused."""
        before = tree(self.app)
        self.offer(content)
        status = self.run(self.app, "0")
        if status != f"failed: {code}":
            raise ProofError(f"expected 'failed: {code}', but the updater says '{status}'\n{self.log()}")
        if changed := differences(tree(self.app), before):
            raise ProofError(f"the updater refused the file and still changed {changed}")

    def accept(self, content, expected):
        """Offer the right file, and do what the browser does with it."""
        running = tree(self.app)[self.name]
        self.offer(content)
        status = self.run(self.staged, "-1")
        if status != "applied":
            raise ProofError(f"the updater did not prepare the update: '{status}'\n{self.log()}")
        status = self.run(self.staged, "0/replace")
        if status != "succeeded":
            raise ProofError(f"the updater did not finish the update: '{status}'\n{self.log()}")
        found = tree(self.app)
        itself = [name for name in found if name.startswith(updates.LEFTOVERS) and found[name] == running]
        if self.windows and itself:
            del found[itself[0]]
        if wrong := differences(found, expected):
            raise ProofError(f"the updated app is not the packaged app; different: {wrong}")


# What "Check for Updates" does, with the browser's own code from the first to the last step. Only the
# address changes on the way, because the manifest is not published yet. Nothing is downloaded.
ASK = """
  const [here] = arguments;
  return (async () => {
    const checker = Cc["@mozilla.org/updates/update-checker;1"].getService(Ci.nsIUpdateChecker);
    const service = Cc["@mozilla.org/updates/update-service;1"].getService(Ci.nsIApplicationUpdateService);
    const usual = await checker.getUpdateURL(checker.FOREGROUND_CHECK);
    const observer = channel => {
      if (channel.QueryInterface(Ci.nsIHttpChannel).URI.spec == usual) {
        channel.redirectTo(Services.io.newURI(here));
      }
    };
    Services.obs.addObserver(observer, "http-on-modify-request");
    try {
      const answer = await checker.checkForUpdates(checker.FOREGROUND_CHECK).result;
      const update = answer.succeeded ? await service.selectUpdate(answer.updates) : null;
      return {build: Services.appinfo.appBuildID, read: answer.updates.map(one => one.buildID), wants: update?.buildID ?? null};
    } finally {
      Services.obs.removeObserver(observer, "http-on-modify-request");
    }
  })();"""


@contextlib.contextmanager
def served(texts):
    """A web server on this computer. Gives the addresses of the texts."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            content = texts[int(self.path[1:])].encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield [f"http://127.0.0.1:{server.server_port}/{i}" for i in range(len(texts))]
    finally:
        server.shutdown()
        server.server_close()


def ask(program, texts, work):
    """Start the browser, and let it say about each of the manifests whether it wants that update."""
    profile, port = tempfile.mkdtemp(dir=work), smoke_test.MARIONETTE_PORT
    with open(os.path.join(profile, "user.js"), "w", encoding="ascii") as f:
        # Automation normally switches updates off.
        f.write('user_pref("remote.prefs.recommended", false);\nuser_pref("app.update.auto", false);\n')
    if not smoke_test.wait_for(lambda: smoke_test.port_is_free(port), 60):
        raise ProofError(f"port {port} is in use")
    log = os.path.join(profile, "output.txt")
    browser = smoke_test.Browser(program, ["--no-remote", "--profile", profile, "--marionette", "about:blank"], log,
                                 smoke_test.automation_env(os.environ))
    try:
        if not smoke_test.wait_for(lambda: not smoke_test.port_is_free(port), 120, browser):
            raise ProofError("the updated browser does not start")
        session = smoke_test.Marionette(port)
        session.cmd("WebDriver:NewSession", {"capabilities": {}})
        session.cmd("Marionette:SetContext", {"value": "chrome"})
        session.allow(60)
        with served(texts) as addresses:
            answers = [session.chrome_js(ASK, [address]) for address in addresses]
        session.quit("eForceQuit")
        return answers
    except (RuntimeError, ConnectionError) as e:
        raise ProofError(f"the updated browser does not answer: {e}") from None
    finally:
        browser.stop(wait=30)


def younger(text):
    """The same manifest, with a build that is one second younger."""
    number = updates.read_manifest(text)["buildID"]
    return text.replace(f'buildID="{number}"', f'buildID="{int(number) + 1}"')


def wants(app, platform, text, work):
    """(does this app want the update, does it want a younger one?) Both answers come twice, from the program's
    file and from the running browser, and have to agree."""
    values = brand.load()
    program = os.path.join(app, *updates.INSIDE[platform]["program"].format(**values).split("/"))
    with open(program, "rb") as f:
        numbers = updates.build_numbers(f.read())
    if len(numbers) != 1:
        raise ProofError(f"{program} should know one build number, but has {numbers}")
    texts, results = (text, younger(text)), []
    for one, answer in zip(texts, ask(program, texts, work)):
        number = updates.read_manifest(one)["buildID"]
        if answer["build"] != numbers[0] or answer["read"] != [number]:
            raise ProofError(f"build {numbers[0]} was asked about build {number}, but the browser says {answer}")
        results.append(answer["wants"] == number)
        if results[-1] != updates.offered(one, values["FIREFOX_VERSION"], numbers[0]):
            raise ProofError(f"the browser does not compare as updates.offered() does: build {numbers[0]}, {answer}")
    return results


def nothing_left(what, app, platform, text, work):
    again, next_one = wants(app, platform, text, work)
    if again:
        raise ProofError(f"{what} takes its own version for a new one, and would fetch it after every start")
    if not next_one:
        raise ProofError(f"{what} does not want a younger version either, so it would never update again")


def make_old(app):
    """Turn a copy of the app into something that needs the update: one file changed, one missing,
    and one that the new version no longer has. On Windows also what an earlier update left."""
    resources = os.path.join(app, "Contents", "Resources") if os.path.isdir(os.path.join(app, "Contents")) else app
    prefix = "Contents/Resources/" if resources != app else ""
    with open(os.path.join(resources, "platform.ini"), "a", encoding="ascii") as f:
        f.write("; an old version\n")
    os.remove(os.path.join(resources, "dependentlibs.list"))
    with open(os.path.join(resources, "old.txt"), "w", encoding="ascii") as f:
        f.write("no longer needed\n")
    with open(os.path.join(resources, "precomplete"), "a", encoding="ascii", newline="\n") as f:
        f.write(f'remove "{prefix}old.txt"\n')
    if not prefix:
        os.mkdir(os.path.join(app, updates.LEFTOVERS))
        with open(os.path.join(app, updates.LEFTOVERS, "from-an-earlier-update"), "w", encoding="ascii") as f:
            f.write("an old updater\n")


def prove(app, signed, platform, older=None, rehearsal=False):
    app, folder = os.path.realpath(app), os.path.dirname(os.path.abspath(signed))
    with open(signed, "rb") as f:
        good = f.read()
    file, packaged = mar.parse(good), tree(app)
    middle = len(good) // 2
    with open(os.path.join(folder, platform + ".xml"), encoding="utf-8") as f:
        manifest = f.read()

    def signed_wrongly(name):
        with open(os.path.join(folder, f"must-be-refused-{name}.mar"), "rb") as f:
            return f.read()
    # Windows may still hold a file of a browser that has just ended.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=os.name == "nt") as work:
        work = os.path.realpath(work)
        stranger = os.path.join(work, "stranger.der")
        foreign = mar.sign(mar.Mar(file.channel, file.version, file.entries[:1]), mar.throwaway_key(stranger), stranger)
        bad = {
            "without a signature": (mar.Mar(file.channel, file.version, file.entries).to_bytes(), WRONG_SIGNATURE),
            "with somebody else's signature": (foreign.to_bytes(), WRONG_SIGNATURE),
            "changed after signing": (good[:middle] + bytes([good[middle] ^ 1]) + good[middle + 1:], WRONG_SIGNATURE),
            "for another channel": (signed_wrongly("wrong-channel"), WRONG_CHANNEL),
            "older than the browser": (signed_wrongly("older"), OLDER),
        }
        own = Updater(app, os.path.join(work, "own"), platform)
        for name, (content, code) in bad.items():
            own.refuse(content, code)
            print(f"refused, nothing changed: an update file {name} (error {code})", flush=True)
        make_old(own.app)
        own.accept(good, packaged)
        installed = [("the app", own)]
        print(f"accepted: the signed update file. The result is the packaged app, {len(packaged)} files", flush=True)
        if older:
            before = Updater(os.path.realpath(older), os.path.join(work, "older"), platform)
            if rehearsal:  # its manifest has the build number of Mozilla's Firefox, which is older than any Beta
                before.borrow(app)
            elif not wants(before.app, platform, manifest, work)[0]:
                raise ProofError("the release that people have now does not want this update")
            else:
                print("the release that people have now wants this update", flush=True)
            before.accept(good, packaged)
            installed.append(("the updated older app", before))
            print("accepted by the release that people have now, with the same result"
                  + (" (with the updater of the new one, because of the key)" if rehearsal else ""), flush=True)
        if platform.startswith("macos"):
            for what, copy in installed:
                check = subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", copy.app],
                                       capture_output=True, text=True, check=False)
                if check.returncode:
                    raise ProofError(f"{what}: the seal of the app's signature is broken:\n{check.stderr}")
            print("the seal of the app's signature is whole", flush=True)
        for what, copy in installed:
            nothing_left(what, copy.app, platform, manifest, work)
        print("after the update, the browser reads the update information and finds nothing newer", flush=True)


def main(argv):
    rehearsal = "--rehearsal" in argv[:1]
    argv = argv[rehearsal:]
    if len(argv) not in (3, 4):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        prove(*argv, rehearsal=rehearsal)
    except (ProofError, updates.UpdateError, mar.MarError, OSError, subprocess.SubprocessError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
