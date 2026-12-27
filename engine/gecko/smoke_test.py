#!/usr/bin/env python3
"""Smoke, security and identity test for a packaged Brizo build (v3).

    smoke_test.py [--stand-in | --composed] [--channel <name>] <path-to-browser-program> <out-dir>

Starts the packaged browser several times, always headless:

1. With an empty temporary profile and two of Firefox's own automation interfaces:
   * WebDriver BiDi (--remote-debugging-port): web-content checks (HTTPS, certificate rejection,
     tabs). BiDi refuses privileged about: pages by design.
   * Marionette (--marionette), Mozilla's automation protocol, in its privileged "chrome"
     context: runtime checks of about:preferences and about:addons, and Firefox's own sandbox
     report (Troubleshoot.snapshot().sandbox, the data shown in about:support).
2. The way a user starts it: no automation and no profile given. Shows where the browser keeps its
   profile, and whether uBlock Origin installs itself.
3. The same profile with a PIN, which nobody enters, and then without it, see lock_checks.py.
4. The same profile again, with Marionette: name, user agent, release channel, updates,
   default settings, no word about an organization that manages the browser, site isolation and
   add-on signature checks. Then Brizo's own features, see feature_checks.py.

Process-level evidence (Linux) is classified by Firefox process type; only web-content ("tab")
processes are held to the content-sandbox gate. The fork server and utility processes have
different sandbox policies and are reported, not counted.

--stand-in says that the program is Mozilla's own Firefox (a rehearsal, or a comparison). The same
checks then expect Mozilla's name, and Brizo's default settings are not checked.

--composed says that the program comes from compose.sh: Brizo's interface around Mozilla's compiled
programs. The name that websites see is compiled, so it is not checked.

--channel names the update channel (beta or stable) that the browser was built for. It must then
get its updates from Brizo's own address. Without it, the browser is a test build and must not have
an updater at all. That the updater itself works is shown by prove_update.py.

Statuses: pass | fail | not-verified | blocked-by-environment. Nothing is assumed; every result
carries its evidence. Exit 1 if any check failed. acceptance.py decides which checks must pass.
"""
import argparse
import base64
import configparser
import contextlib
import json
import os
import platform
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

import brand
import brizo_theme
import feature_checks
import lock_checks
import own_files
import updates

HERE = os.path.dirname(os.path.abspath(__file__))
BIDI_PORT, MARIONETTE_PORT = 9222, 2828
SYSTEM = {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux")
PLATFORM = {"macos": "macos-arm64", "windows": "windows-x64"}.get(SYSTEM)  # those that have updates
FOREIGN_NAME = re.compile(r"firefox|nightly|mozilla", re.I)
UBLOCK = "uBlock0@raymondhill.net"
THEME = "default-theme@mozilla.org"  # it carries Brizo's colours, see brizo_theme.py
# What gives the window its look. The smoke test reads the final values from the running browser.
LOOK = ("--toolbox-background-color", "--toolbox-background-color-inactive", "--toolbar-background-color",
        "--toolbar-field-background-color", "--toolbar-field-border-color-focus", "--tab-background-color-selected",
        "--tab-border-color-selected-leading", "--tab-border-color-selected-trailing", "--focus-outline-color",
        "--color-accent-primary", "--button-background-color-primary", "--link-color", "--toolbox-text-color",
        "--toolbarbutton-icon-fill", "--sidebar-background-color", "--chrome-content-separator-color")
SIGNED_BY_MOZILLA = 2           # AddonManager.SIGNEDSTATE_SIGNED
POLICIES_INACTIVE = 0           # nsIEnterprisePolicies.INACTIVE


class Report:
    def __init__(self, out):
        self.out, self.results = out, []

    def record(self, name, status, detail="", evidence=None):
        self.results.append({"check": name, "status": status, "detail": str(detail)[:600], "evidence": evidence})
        print(f"[{status.upper():22}] {name}: {str(detail)[:300]}", flush=True)

    def judge(self, name, problems, detail):
        """pass with the detail, or fail with the list of problems."""
        self.record(name, "fail" if problems else "pass", "; ".join(problems) or detail)

    def save(self, name, data):
        with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)


# ------------------------------------------------------------------ what Brizo has to look like

def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def brizo_defaults():
    """{name: [value, locked]} of Brizo's default settings."""
    with open(os.path.join(HERE, "prefs", "brizo-defaults.js"), encoding="utf-8") as f:
        return {name: [json.loads(value), bool(locked)] for name, value, locked in
                re.findall(r'^pref\("([^"]+)", (.+?)(, locked)?\);\s*$', f.read(), re.M)}


def expected_identity(names, stand_in):
    if stand_in:
        return {"name": "Firefox", "vendor": "Mozilla"}
    return {"name": names["APP_NAME"], "vendor": names["VENDOR"]}


def profile_roots(names, system, home, env):
    """(folder for Brizo's profiles, folders for Firefox's profiles) on this system."""
    if system == "macos":
        return os.path.join(home, names["PROFILE_ROOT_MACOS"]), \
            [os.path.join(home, "Library", "Application Support", "Firefox")]
    if system == "windows":
        return os.path.join(env["APPDATA"], *names["PROFILE_ROOT_WINDOWS"].split("\\")), \
            [os.path.join(env["APPDATA"], "Mozilla", "Firefox")]
    config = env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    return os.path.join(config, names["PROFILE_ROOT_LINUX"]), \
        [os.path.join(home, ".mozilla", "firefox"), os.path.join(config, "mozilla", "firefox")]


def cache_root(root, system, home, env):
    """Where the browser caches pages for the profiles below root (Linux: below our own HOME)."""
    if system == "macos":
        return os.path.join(home, "Library", "Caches", os.path.basename(root))
    if system == "windows":
        return os.path.join(env["LOCALAPPDATA"], os.path.relpath(root, env["APPDATA"]))
    return os.path.join(home, ".cache")


def check_brand(info, expected):
    """Problems with the names that the running browser uses for itself."""
    problems = [f"{key} is {info[key]!r}, not {expected[key]!r}" for key in ("name", "vendor") if info[key] != expected[key]]
    for key in ("short_name", "full_name", "about_title"):
        if expected["name"] not in (info[key] or ""):
            problems.append(f"{key} is {info[key]!r}")
    if not FOREIGN_NAME.search(expected["name"]):
        problems += [f"{key} says {info[key]!r}" for key in ("short_name", "full_name", "about_title", "window_title")
                     if FOREIGN_NAME.search(info[key] or "")]
    return problems


def check_user_agent(user_agent, names):
    """Websites have to see an ordinary Firefox."""
    problems = []
    if not re.search(rf" Gecko/\S+ Firefox/{re.escape(names['FIREFOX_VERSION'].split('.')[0])}\.0$", user_agent):
        problems.append(f"the user agent does not end with Firefox's version: {user_agent}")
    if names["APP_NAME"].lower() in user_agent.lower():
        problems.append(f"the user agent gives the name away: {user_agent}")
    return problems


def check_release_build(info):
    """A browser for users must not behave like the private build of a Firefox developer."""
    problems = [] if info["update_channel"] == "release" else [f"the update channel is {info['update_channel']!r}"]
    if info["developer_menu"]:
        problems.append("the File menu offers Restart (Developer)")
    return problems


def check_not_managed(info):
    """Firefox tells users that an organization manages the browser as soon as it finds the rules of an
    administrator. Brizo has none, so nobody may read that in a new profile."""
    problems = [] if info["status"] == POLICIES_INACTIVE else [f"the policy service reports status {info['status']}"]
    if info["notice"] is not False:
        problems.append("Settings says that an organization manages the browser" if info["notice"]
                        else "Settings no longer has the notice that this check looks for")
    return problems


def check_updates(info, program, address):
    """Problems with the updates. `program` says whether the package holds an updater, and `address`
    is where this channel has its updates; None for a test build, which must not have an updater."""
    if address is None:
        return ["a test build has an updater"] if info["built_in"] or program else []
    problems = [] if info["built_in"] and program else ["there is no updater"]
    if info["allowed"] is not True:
        problems.append("updates are switched off")
    if info["address"] != address:
        problems.append(f"the browser looks for updates at {info['address']!r}, not at {address!r}")
    return problems


def check_build(running, program, composed=False):
    """The number that the running browser has for itself, and the numbers in its files. The update information
    gets the one in application.ini. If the browser knew an older one, it would take its own version for a new
    one, and fetch it after every start."""
    ini = configparser.ConfigParser(interpolation=None)
    folder = resource_dir(program)
    ini.read([os.path.join(folder, name) for name in ("application.ini", "platform.ini")], encoding="utf-8")
    files = {"application.ini": ini.get("App", "BuildID", fallback=None)}
    if not composed:  # there, platform.ini belongs to Mozilla's programs
        files["platform.ini"] = ini.get("Build", "BuildID", fallback=None)
    return [f"the running browser is build {running}, but {name} says {number}"
            for name, number in files.items() if number != running]


def check_settings(actual, wanted, category, themes):
    """Problems with Brizo's default settings in a new profile."""
    problems = []
    for name, (value, locked) in wanted.items():
        found, fixed = actual.get(name) or (None, None)
        if found != value or isinstance(found, bool) != isinstance(value, bool):
            problems.append(f"{name} is {found!r}, not {value!r}")
        elif locked and not fixed:
            problems.append(f"{name} is not locked")
    if category != "strict":
        problems.append(f"tracking protection is {category!r}, not strict")
    if themes != [THEME]:
        problems.append(f"the active theme is {themes}")
    return problems


def check_look(look):
    """Problems with the look of a new profile's window: Brizo's dark blue, and nothing of Firefox's
    purple and orange, of the wallpaper or of an empty bookmarks toolbar."""
    problems = []
    if look["mode"] != 1 or not look["dark"]:
        problems.append(f"a new profile does not start in dark mode ({look['mode']!r}, dark: {look['dark']})")
    for name in LOOK:
        colour = look["colours"].get(name)
        if not colour:
            problems.append(f"{name} has no value")
        elif colour[3] and not brizo_theme.in_palette(*colour[:3]):
            problems.append(f"{name} is {colour}, which is not a Brizo colour")
    red, green, blue, alpha = look["frame"]["colour"]
    if alpha != 255 or max(red, green, blue) > 70:
        problems.append(f"the window frame is {look['frame']['colour']}: not solid, or not dark")
    if "gradient" in look["frame"]["image"] or "url" in look["frame"]["image"]:
        problems.append(f"the window frame has a background picture: {look['frame']['image']}")
    if not look["bookmarks_toolbar_hidden"]:
        problems.append("the bookmarks toolbar is visible")
    return problems


def check_ublock(addon):
    """(status, detail) for the entry in the profile's extensions.json, or None."""
    if addon is None:
        return "not-verified", "not installed within the time limit; it needs addons.mozilla.org"
    detail = f"version {addon.get('version')} active={addon.get('active')} signedState={addon.get('signedState')}"
    ok = addon.get("active") is True and addon.get("signedState") == SIGNED_BY_MOZILLA
    return ("pass" if ok else "fail"), detail


# --------------------------------------------------------------------------- files in the package

def resource_dir(program):
    """The folder with application.ini, omni.ja and distribution/."""
    folder = os.path.dirname(os.path.realpath(program))
    resources = os.path.join(os.path.dirname(folder), "Resources")
    return resources if os.path.basename(folder) == "MacOS" and os.path.isdir(resources) else folder


def version_strings(data):
    """Company, description and product name from the version information of a Windows program."""
    found = {}
    for key in ("CompanyName", "FileDescription", "ProductName"):
        marker = (key + "\0").encode("utf-16-le")
        start = data.find(marker)
        if start < 0:
            continue
        start += len(marker)
        while data[start:start + 2] == b"\0\0":  # filler up to the next multiple of four
            start += 2
        end = start
        while data[end:end + 2] not in (b"\0\0", b""):
            end += 2
        found[key] = data[start:end].decode("utf-16-le", "replace")
    return found


def package_identity(program, names, composed=False):
    """(problems, evidence) for the names in the packaged files. A composed browser has Mozilla's programs."""
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(os.path.join(resource_dir(program), "application.ini"), encoding="utf-8")
    seen = {f"application.ini {key}": ini.get("App", key, fallback=None)
            for key in ("Vendor", "Name", "RemotingName", "Version")}
    wanted = {"application.ini Vendor": names["VENDOR"], "application.ini Name": names["PROFILE_NAME"],
              "application.ini RemotingName": names["REMOTING_NAME"], "application.ini Version": names["FIREFOX_VERSION"]}
    folder = os.path.dirname(os.path.realpath(program))
    if os.path.basename(folder) == "MacOS":
        with open(os.path.join(os.path.dirname(folder), "Info.plist"), "rb") as f:
            plist = plistlib.load(f)
        for key, value in (("CFBundleName", names["APP_NAME"]), ("CFBundleExecutable", names["BINARY_NAME"]),
                           ("CFBundleIdentifier", names["MACOS_BUNDLE_ID"])):
            seen[f"Info.plist {key}"], wanted[f"Info.plist {key}"] = plist.get(key), value
    elif program.lower().endswith(".exe") and not composed:
        with open(program, "rb") as f:
            strings = version_strings(f.read())
        for key, value in (("ProductName", names["APP_NAME"]), ("FileDescription", names["APP_NAME"]),
                           ("CompanyName", names["VENDOR"])):
            seen[f"{key}"], wanted[f"{key}"] = strings.get(key), value
    return [f"{key} is {seen[key]!r}, not {value!r}" for key, value in wanted.items() if seen[key] != value], seen


def has_updater(program):
    """Is there an updater program in the package? On Linux it has no ending, on macOS an own app."""
    folder = os.path.dirname(os.path.realpath(program))
    return any(os.path.exists(os.path.join(folder, name)) for name in ("updater", "updater.exe", "updater.app"))


def omni_entries(program):
    """File names inside the browser's omni.ja archives."""
    names, base = set(), resource_dir(program)
    for rel in (["omni.ja"], ["browser", "omni.ja"]):
        omni = os.path.join(base, *rel)
        if os.path.exists(omni):
            try:
                with zipfile.ZipFile(omni) as z:
                    names.update(z.namelist())
            except zipfile.BadZipFile:
                # Mozilla's optimised omni.ja layout: entry names are still stored verbatim
                with open(omni, "rb") as f:
                    raw = f.read()
                names.update(n.decode() for n in (b"preferences/preferences.xhtml", b"aboutaddons.html") if n in raw)
    return names


# ----------------------------------------------------------------------- talking to the browser

class Bidi:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    def call(self, method, params=None, timeout=60):
        self.n += 1
        my_id = self.n
        self.ws.send(json.dumps({"id": my_id, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(self.ws.recv(timeout=timeout))
            if msg.get("id") == my_id:
                if msg.get("type") == "error":
                    raise RuntimeError(f"{msg.get('error')}: {msg.get('message')}")
                return msg["result"]
        raise TimeoutError(method)

    def eval(self, ctx, expr):
        r = self.call("script.evaluate", {"expression": expr, "target": {"context": ctx}, "awaitPromise": True})
        return r.get("result", {}).get("value")


class Marionette:
    """Minimal client for Mozilla's Marionette protocol (length-prefixed JSON)."""

    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=60)
        self.n = 0
        self._read()  # server hello

    def _read(self):
        head = b""
        while not head.endswith(b":"):
            c = self.s.recv(1)
            if not c:
                raise ConnectionError("marionette closed")
            head += c
        n = int(head[:-1])
        data = b""
        while len(data) < n:
            data += self.s.recv(n - len(data))
        return json.loads(data)

    def cmd(self, name, params=None):
        self.n += 1
        msg = json.dumps([0, self.n, name, params or {}]).encode()
        self.s.sendall(str(len(msg)).encode() + b":" + msg)
        while True:
            r = self._read()
            if isinstance(r, list) and r[0] == 1 and r[1] == self.n:
                if r[2]:
                    raise RuntimeError(r[2])
                return r[3]

    def chrome_js(self, script, args=()):
        return self.cmd("WebDriver:ExecuteScript", {"script": script, "args": list(args)}).get("value")

    def allow(self, seconds):
        """Let one script run for this long."""
        self.s.settimeout(seconds + 30)
        self.cmd("WebDriver:SetTimeouts", {"script": 1000 * seconds})

    def quit(self, how):
        try:
            self.cmd("Marionette:Quit", {"flags": [how]})
        except Exception:  # noqa: BLE001
            pass  # the connection may close before the answer arrives


class Browser:
    """One run of the browser. On Windows the program that is started here is Firefox's launcher;
    with --headless it stays until the browser itself has ended."""

    def __init__(self, program, args, log, env, headless=True):
        self.log = open(log, "w")
        self.process = subprocess.Popen([program, *(["--headless"] if headless else []), *args], stdout=self.log, stderr=subprocess.STDOUT,
                                        env=env, start_new_session=SYSTEM != "windows")
        self.pid = self.process.pid

    def ended(self):
        return self.process.poll() is not None

    def _signal(self, sig):
        if SYSTEM == "windows":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.pid)], capture_output=True, check=False)
            return
        try:
            os.killpg(self.pid, sig)
        except ProcessLookupError:
            pass

    def stop(self, wait=0):
        """Give the browser `wait` seconds to end by itself, then stop it with its child processes."""
        try:
            self.process.wait(wait)
        except subprocess.TimeoutExpired:
            self._signal(signal.SIGTERM)
            try:
                self.process.wait(20)
            except subprocess.TimeoutExpired:
                self._signal(getattr(signal, "SIGKILL", signal.SIGTERM))
                self.process.wait(20)
        self.log.close()


def wait_for(function, seconds, browser=None):
    """The first true value of function(), or None when the time is up or the browser has ended."""
    deadline = time.time() + seconds
    while True:
        over = time.time() > deadline or (browser is not None and browser.ended())
        if value := function():
            return value
        if over:
            return None
        time.sleep(1)


def port_is_free(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != 0


def automation_env(env):
    # MOZ_REMOTE_ALLOW_SYSTEM_ACCESS: Mozilla's documented opt-in that lets the automation session
    # use the privileged (chrome) context; test process only.
    return dict(env, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1")


# ------------------------------------------------------- 1. web content, sandbox, built-in pages

def linux_content_processes(parent_pid):
    procs = []
    parent_ns = os.readlink(f"/proc/{parent_pid}/ns/user")
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            # Children forked by Firefox's fork server rewrite argv as one
            # space-separated string, so tokenise on NUL *and* whitespace.
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().replace(b"\0", b" ").decode(errors="replace").split()
            if "-contentproc" not in argv:
                continue
            with open(f"/proc/{pid}/status") as f:
                seccomp = [line.split()[1] for line in f if line.startswith("Seccomp:")][0]
            ptype = "forkserver" if "-forkserver" in argv else argv[-1]
            procs.append({"pid": int(pid), "type": ptype, "seccomp_mode": seccomp, "cmdline_tail": " ".join(argv[-3:]),
                          "own_user_ns": os.readlink(f"/proc/{pid}/ns/user") != parent_ns})
        except (FileNotFoundError, ProcessLookupError, PermissionError, IndexError):
            continue
    return procs


def web_content_checks(b, report):
    def top_contexts():
        return b.call("browsingContext.getTree", {})["contexts"]

    ctx = top_contexts()[0]["context"]
    try:
        b.call("browsingContext.navigate", {"context": ctx, "url": "https://example.com/", "wait": "complete"})
        title, proto = b.eval(ctx, "document.title"), b.eval(ctx, "location.protocol")
        report.record("https_navigation", "pass" if proto == "https:" and "Example" in (title or "") else "fail",
                      f"title={title!r} protocol={proto}")
        shot = b.call("browsingContext.captureScreenshot", {"context": ctx})["data"]
        with open(os.path.join(report.out, "example-com.png"), "wb") as f:
            f.write(base64.b64decode(shot))
    except Exception as e:  # noqa: BLE001
        report.record("https_navigation", "fail", e)

    try:
        nav_err = None
        try:
            b.call("browsingContext.navigate", {"context": ctx, "url": "https://expired.badssl.com/", "wait": "complete"})
        except Exception as e:  # noqa: BLE001
            nav_err = e
        uri = b.eval(ctx, "document.documentURI") or ""
        report.record("certificate_validation", "pass" if uri.startswith("about:certerror") else "fail",
                      f"documentURI={uri[:90]!r} navigate_error={str(nav_err)[:140] if nav_err else None}")
    except Exception as e:  # noqa: BLE001
        report.record("certificate_validation", "not-verified", e)

    try:
        before = len(top_contexts())
        new = b.call("browsingContext.create", {"type": "tab"})["context"]
        b.call("browsingContext.navigate", {"context": new, "url": "https://www.mozilla.org/", "wait": "complete"})
        during = len(top_contexts())
        b.call("browsingContext.close", {"context": new})
        after = len(top_contexts())
        report.record("tabs_open_close", "pass" if during == before + 1 and after == before else "fail",
                      f"contexts before={before} during={during} after={after}")
    except Exception as e:  # noqa: BLE001
        report.record("tabs_open_close", "fail", e)

    # Keep a web-content process alive for the process-level evidence.
    try:
        b.call("browsingContext.navigate", {"context": ctx, "url": "https://example.com/", "wait": "complete"})
    except Exception:  # noqa: BLE001
        pass


def built_in_page_checks(m, report):
    for name, url, probe in [
        ("settings_page_runtime", "about:preferences", "!!d.getElementById('mainPrefPane')"),
        ("extension_manager_page_runtime", "about:addons", "!!d.querySelector('categories-box, #categories, addon-list, #main')"),
    ]:
        r = m.chrome_js(f"""
          return (async () => {{
            const tab = gBrowser.addTab("{url}", {{triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()}});
            gBrowser.selectedTab = tab;
            const br = tab.linkedBrowser;
            for (let i = 0; i < 150; i++) {{
              const d = br.contentDocument;
              if (d && d.readyState == "complete" && {probe}) {{
                const out = {{ok: true, uri: d.documentURI, title: d.title}};
                gBrowser.removeTab(tab);
                return out;
              }}
              await new Promise(r => setTimeout(r, 200));
            }}
            return {{ok: false, uri: br.currentURI.spec}};
          }})();""")
        report.record(name, "pass" if r and r.get("ok") else "fail", r)


def sandbox_checks(sandbox, procs, report):
    if sandbox:
        lvl, eff = sandbox.get("contentSandboxLevel"), sandbox.get("effectiveContentSandboxLevel")
        ok = isinstance(eff, int) and eff > 0 and eff == lvl
        report.record("content_sandbox_level", "pass" if ok else "fail", f"configured={lvl} effective={eff}")
    else:
        report.record("content_sandbox_level", "not-verified", "Firefox sandbox report unavailable")
    if SYSTEM != "linux":
        return
    tabs = [p for p in procs if p["type"] == "tab"]
    others = [p for p in procs if p["type"] != "tab"]
    if not tabs:
        report.record("linux_content_seccomp", "not-verified", f"no web-content processes found; other child processes: {others}")
        return
    bad = [p for p in tabs if p["seccomp_mode"] != "2"]
    report.record("linux_content_seccomp", "fail" if bad else "pass",
                  f"{len(tabs) - len(bad)}/{len(tabs)} web-content processes in seccomp filter mode; non-content children: "
                  + ", ".join(f"{p['type']}:seccomp={p['seccomp_mode']}" for p in others), evidence=procs)
    has_userns = bool(sandbox and sandbox.get("hasUserNamespaces"))
    isolated = [p for p in tabs if p["own_user_ns"]]
    if has_userns:
        report.record("linux_content_user_namespaces", "pass" if len(isolated) == len(tabs) else "fail",
                      f"{len(isolated)}/{len(tabs)} web-content processes in their own user namespace (Firefox reports hasUserNamespaces=true)")
    else:
        report.record("linux_content_user_namespaces", "blocked-by-environment",
                      f"Firefox reports hasUserNamespaces={sandbox.get('hasUserNamespaces') if sandbox else None}: "
                      "unprivileged user namespaces unavailable to this binary on this host "
                      "(see apparmor/sysctl evidence in the job log); namespace layer not active")


def automated_session(program, report):
    """Returns False if the browser did not start at all."""
    from websockets.sync.client import connect
    profile = tempfile.mkdtemp(prefix="brizo-smoke-")
    browser = Browser(program, ["--no-remote", "--profile", profile, "--marionette",
                                f"--remote-debugging-port={BIDI_PORT}", "about:blank"],
                      os.path.join(report.out, "browser-stderr.log"), automation_env(os.environ))

    def try_connect():
        try:
            return connect(f"ws://127.0.0.1:{BIDI_PORT}/session", open_timeout=2, max_size=64 * 2**20)
        except Exception:  # noqa: BLE001
            return None

    ws = wait_for(try_connect, 120, browser)
    if ws is None:
        why = f"the browser ended with code {browser.process.returncode}" if browser.ended() \
            else "BiDi endpoint did not come up within 120 s"
        report.record("launch", "fail", f"{why} (see browser-stderr.log)")
        browser.stop()
        return False

    b = Bidi(ws)
    try:
        caps = b.call("session.new", {"capabilities": {"alwaysMatch": {"acceptInsecureCerts": False}}})["capabilities"]
        report.record("launch", "pass", f"{caps.get('browserName')} {caps.get('browserVersion')} pid={browser.pid} arch={platform.machine()}")
    except Exception as e:  # noqa: BLE001
        report.record("launch", "fail", e)
    web_content_checks(b, report)
    time.sleep(3)  # let content processes finish sandbox setup

    procs = []
    if SYSTEM == "linux":
        try:
            procs = linux_content_processes(browser.pid)
        except Exception as e:  # noqa: BLE001
            report.record("process_inventory", "not-verified", e)
        report.save("sandbox-processes.json", procs)
    try:
        b.call("session.end", {})
    except Exception:  # noqa: BLE001
        pass
    ws.close()
    time.sleep(1)

    sandbox = None
    try:
        m = Marionette(MARIONETTE_PORT)
        m.cmd("WebDriver:NewSession", {"capabilities": {}})
        m.cmd("Marionette:SetContext", {"value": "chrome"})
        sandbox = m.chrome_js("""
          return (async () => {
            const {Troubleshoot} = ChromeUtils.importESModule("resource://gre/modules/Troubleshoot.sys.mjs");
            const snap = await Troubleshoot.snapshot();
            return snap.sandbox || null;
          })();""")
        report.save("firefox-sandbox-report.json", sandbox)
        report.record("firefox_sandbox_report", "pass" if sandbox else "not-verified",
                      {k: sandbox.get(k) for k in ("contentSandboxLevel", "effectiveContentSandboxLevel", "hasSeccompBPF",
                                                   "hasSeccompTSync", "hasUserNamespaces", "hasPrivilegedUserNamespaces",
                                                   "canSandboxContent", "canSandboxMedia")} if sandbox else "no sandbox section")
        built_in_page_checks(m, report)
        m.quit("eForceQuit")
    except Exception as e:  # noqa: BLE001
        report.record("marionette_session", "not-verified", e)
    sandbox_checks(sandbox, procs, report)
    browser.stop(wait=20)
    shutil.rmtree(profile, ignore_errors=True)
    return True


# ------------------------------------------------- 2. first start, 3. second start of the profile

READ_IDENTITY = """
  const [names, tokens] = arguments;
  return (async () => {
    const {AddonManager} = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
    const {AddonSettings} = ChromeUtils.importESModule("resource://gre/modules/addons/AddonSettings.sys.mjs");
    const {AppConstants} = ChromeUtils.importESModule("resource://gre/modules/AppConstants.sys.mjs");
    const {UpdateUtils} = ChromeUtils.importESModule("resource://gre/modules/UpdateUtils.sys.mjs");
    const updater = AppConstants.MOZ_UPDATER &&
      Cc["@mozilla.org/updates/update-checker;1"].getService(Ci.nsIUpdateChecker);
    await window.delayedStartupPromise;  // before that, menus are incomplete
    const prefs = Services.prefs;
    const read = name => {
      switch (prefs.getPrefType(name)) {
        case prefs.PREF_BOOL: return prefs.getBoolPref(name);
        case prefs.PREF_INT: return prefs.getIntPref(name);
        case prefs.PREF_STRING: return prefs.getStringPref(name);
      }
      return null;
    };
    const brand = Services.strings.createBundle("chrome://branding/locale/brand.properties");
    const [about] = await new Localization(["branding/brand.ftl", "browser/aboutDialog.ftl"])
      .formatMessages([{id: "aboutDialog-title"}]);
    const canvas = new OffscreenCanvas(1, 1).getContext("2d", {willReadFrequently: true});
    const paint = colour => {
      canvas.clearRect(0, 0, 1, 1);
      canvas.fillStyle = colour;
      canvas.fillRect(0, 0, 1, 1);
      return [...canvas.getImageData(0, 0, 1, 1).data];
    };
    const probe = document.createElementNS("http://www.w3.org/1999/xhtml", "div");
    document.documentElement.append(probe);
    const resolve = token => {
      probe.style.color = `var(${token})`;
      return paint(getComputedStyle(probe).color);
    };
    const frame = getComputedStyle(document.body);
    const look = {
      mode: read("ui.systemUsesDarkTheme"),
      dark: matchMedia("(prefers-color-scheme: dark)").matches,
      frame: {colour: paint(frame.backgroundColor), image: frame.backgroundImage},
      colours: Object.fromEntries(tokens.map(token => [token, resolve(token)])),
      bookmarks_toolbar_hidden: document.getElementById("PersonalToolbar").collapsed,
    };
    probe.remove();
    // Is "Your browser is being managed by your organization" to be seen? null: Settings has changed.
    const noticeInSettings = async () => {
      const tab = gBrowser.addTab("about:preferences", {
        triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
      });
      gBrowser.selectedTab = tab;
      try {
        for (let i = 0; i < 150; i++) {
          const page = tab.linkedBrowser.contentDocument;
          if (page?.readyState == "complete" && page.getElementById("mainPrefPane")) {
            const notice = page.getElementById("policies-container-content");
            return notice && !!notice.getClientRects().length;
          }
          await new Promise(done => setTimeout(done, 200));
        }
        return null;
      } finally {
        gBrowser.removeTab(tab);
      }
    };
    return {
      name: Services.appinfo.name,
      vendor: Services.appinfo.vendor,
      version: Services.appinfo.version,
      build: Services.appinfo.appBuildID,
      short_name: brand.GetStringFromName("brandShortName"),
      full_name: brand.GetStringFromName("brandFullName"),
      about_title: about?.attributes?.find(a => a.name == "title")?.value ?? null,
      window_title: document.title,
      update_channel: UpdateUtils.getUpdateChannel(false),
      developer_menu: !!document.getElementById("menu_FileRestartItem"),
      user_agent: Cc["@mozilla.org/network/protocol;1?name=http"].getService(Ci.nsIHttpProtocolHandler).userAgent,
      profile: Services.dirsvc.get("ProfD", Ci.nsIFile).path,
      profile_root: Services.dirsvc.get("UAppData", Ci.nsIFile).path,
      policies: {status: Services.policies.status, notice: await noticeInSettings()},
      updates: {
        built_in: AppConstants.MOZ_UPDATER,
        allowed: Services.policies.isAllowed("appUpdate"),
        address: updater ? await updater.getUpdateURL(updater.BACKGROUND_CHECK) : null,
      },
      settings: Object.fromEntries(names.map(name => [name, [read(name), prefs.prefIsLocked(name)]])),
      category: read("browser.contentblocking.category"),
      themes: (await AddonManager.getAddonsByTypes(["theme"])).filter(t => t.isActive).map(t => t.id),
      look,
      site_isolation: Services.appinfo.fissionAutostart,
      signatures: {preference: read("xpinstall.signatures.required"), enforced: AddonSettings.REQUIRE_SIGNING},
    };
  })();"""


def snapshot(folder):
    """Names, sizes and times of all files below a folder; None if there is no folder."""
    if not os.path.isdir(folder):
        return None
    files = {}
    for base, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(base, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            files[os.path.relpath(path, folder)] = (st.st_size, st.st_mtime_ns)
    return files


def used_profiles(root):
    """Profile folders that a browser has really run with."""
    found = []
    for parent in (root, os.path.join(root, "Profiles")):
        if os.path.isdir(parent):
            found += [os.path.join(parent, name) for name in sorted(os.listdir(parent))
                      if os.path.exists(os.path.join(parent, name, "extensions.json"))]
    return found


def installed_addon(profile, addon_id):
    try:
        addons = read_json(os.path.join(profile, "extensions.json"))["addons"]
    except (OSError, ValueError, KeyError):
        return None  # not written yet, or being written
    return next((a for a in addons if a.get("id") == addon_id), None)


def first_start(program, root, env, report, stand_in):
    """Start without automation, as a user does. Returns the profile folder, or None."""
    browser = Browser(program, [], os.path.join(report.out, "first-start.log"), env)
    try:
        found = wait_for(lambda: used_profiles(root), 90, browser)
        if not found:
            return None
        if stand_in:
            report.record("ublock_origin", "not-verified", "Mozilla's Firefox does not install it")
        else:
            addon = wait_for(lambda: (a := installed_addon(found[0], UBLOCK)) and a.get("active") and a, 90, browser)
            report.record("ublock_origin", *check_ublock(addon or installed_addon(found[0], UBLOCK)))
        time.sleep(5)  # settings reach the disk with a short delay
        return found[0]
    finally:
        browser.stop()


def second_start(program, args, profile, env, report, checks=None):
    """Start a profile with Marionette and read what the browser says about itself. checks(m) is a context
    manager that uses the same browser, which then ends inside of it."""
    # Automation normally changes some defaults. This switches that off, so that the values are
    # the ones that users get.
    with open(os.path.join(profile, "user.js"), "a", encoding="utf-8") as f:
        f.write('user_pref("remote.prefs.recommended", false);\n')
    wait_for(lambda: port_is_free(MARIONETTE_PORT), 60)
    browser = Browser(program, [*args, "--marionette"], os.path.join(report.out, "second-start.log"), automation_env(env))
    try:
        if not wait_for(lambda: not port_is_free(MARIONETTE_PORT), 120, browser):
            raise TimeoutError("Marionette did not come up (see second-start.log)")
        m = Marionette(MARIONETTE_PORT)
        m.cmd("WebDriver:NewSession", {"capabilities": {}})
        m.cmd("Marionette:SetContext", {"value": "chrome"})
        info = m.chrome_js(READ_IDENTITY, [sorted(brizo_defaults()), list(LOOK)])
        try:
            with open(os.path.join(report.out, "window.png"), "wb") as f:
                f.write(base64.b64decode(m.cmd("WebDriver:TakeScreenshot", {"full": False})["value"]))
        except Exception as e:  # noqa: BLE001
            print(f"no picture of the window: {e}")
        with checks(m) if checks else contextlib.nullcontext():
            m.quit("eAttemptQuit")
            browser.stop(wait=30)
        return info
    finally:
        browser.stop()


def same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


class UserFolders:
    """Where a normal start keeps its files, and what was there before this test.

    Make it before the first browser starts: on Windows and macOS, every start creates the folder
    for profiles, even one that uses a profile somewhere else.
    """

    def __init__(self, names, stand_in):
        self.env = {k: v for k, v in os.environ.items() if not (SYSTEM == "linux" and k.startswith("XDG_"))}
        self.home = tempfile.mkdtemp(prefix="brizo-home-") if SYSTEM == "linux" else os.path.expanduser("~")
        if SYSTEM == "linux":
            self.env["HOME"] = self.home
        self.root, self.foreign = profile_roots(names, SYSTEM, self.home, self.env)
        if stand_in:
            self.root, self.foreign = self.foreign[-1], [self.root]
        # Never touch a profile that somebody uses.
        self.fresh = not os.path.exists(self.root)
        self.created = [p for p in (self.root, cache_root(self.root, SYSTEM, self.home, self.env))
                        if self.fresh and not os.path.exists(p)]
        self.before = {folder: snapshot(folder) for folder in self.foreign}

    def changed(self):
        """Folders of the other browser that this test must not have changed, but has."""
        return [folder for folder in self.foreign if snapshot(folder) != self.before[folder]]

    def remove(self):
        """Remove what the test created, and nothing else."""
        for folder in self.created + ([self.home] if SYSTEM == "linux" else []):
            shutil.rmtree(folder, ignore_errors=True)


def user_session(program, names, options, folders, report):
    stand_in, channel = options.stand_in, options.channel
    root, env = folders.root, folders.env
    profile, args = None, []
    try:
        if folders.fresh:
            profile = first_start(program, root, env, report, stand_in)
        if profile is None:
            profile = tempfile.mkdtemp(prefix="brizo-profile-")
            args = ["--no-remote", "--profile", profile]
        if not stand_in:
            report.judge("pin_lock_start", *lock_checks.locked_start(
                lambda name, address: Browser(program, [*args, address], os.path.join(report.out, f"{name}.log"), env), profile))
        info = second_start(program, args, profile, env, report, None if stand_in else lambda m: feature_checks.run(
            m, program, resource_dir(program), names, report, options.composed))
        report.save("identity.json", info)

        if not folders.fresh:
            report.record("profile_location", "not-verified", f"{root} already exists on this computer and was left alone")
        else:
            problems = []
            if args:
                problems.append(f"no profile appeared in {root}")
            elif not same_path(info["profile"], profile):
                problems.append(f"the second start used {info['profile']}, not {profile}")
            if not same_path(info["profile_root"], root):
                problems.append(f"the browser keeps its profiles in {info['profile_root']}, not {root}")
            problems += [f"{folder} was changed" for folder in folders.changed()]
            report.judge("profile_location", problems, f"{info['profile']}; untouched: {', '.join(folders.foreign)}")
        identity = expected_identity(names, stand_in)
        report.judge("brand_name", check_brand(info, identity),
                     ", ".join(f"{k}={info[k]!r}" for k in ("name", "vendor", "full_name", "about_title", "window_title")))
        if options.composed:
            report.record("user_agent", "not-verified", f"compiled by Mozilla: {info['user_agent']}")
        else:
            report.judge("user_agent", check_user_agent(info["user_agent"], names), info["user_agent"])
        report.judge("release_build", check_release_build(info), "channel release, no developer commands")
        report.judge("build_number", check_build(info["build"], program, options.composed), f"{info['build']}, also in the files")
        report.judge("not_managed", check_not_managed(info["policies"]), "no policies, and no notice in Settings")
        if stand_in:
            for name in feature_checks.CHECKS:
                report.record(name, "not-verified", "Mozilla's Firefox does not have Brizo's features")
            report.record("default_settings", "not-verified", "Mozilla's Firefox does not have Brizo's default settings")
            report.record("look", "not-verified", "Mozilla's Firefox has its own colours")
            report.record("updates", "not-verified", "Mozilla's Firefox has Mozilla's updates")
        else:
            address = updates.settings(names, channel, PLATFORM)["UPDATE_URL"] if channel else None
            report.judge("updates", check_updates(info["updates"], has_updater(program), address),
                         f"channel {channel}: {address}" if channel else "a test build without an updater")
            report.judge("default_settings", check_settings(info["settings"], brizo_defaults(), info["category"], info["themes"]),
                         f"{len(info['settings'])} preferences, strict tracking protection, Brizo's theme")
            report.judge("look", check_look(info["look"]),
                         f"dark mode, frame {info['look']['frame']['colour']}, {len(LOOK)} colours in the palette, "
                         "bookmarks toolbar hidden (see window.png)")
        report.judge("site_isolation", [] if info["site_isolation"] is True else ["Fission is off"], "Fission is on")
        report.judge("addon_signatures_required",
                     [] if info["signatures"] == {"preference": True, "enforced": True} else [f"{info['signatures']}"],
                     "xpinstall.signatures.required is true, and the browser enforces it")
    finally:
        if args:
            shutil.rmtree(args[-1], ignore_errors=True)


# --------------------------------------------------------------------------------- package files

def package_checks(program, names, options, report):
    try:
        entries = omni_entries(program)
        report.record("package_contains_settings_ui", "pass" if any(n.endswith("preferences/preferences.xhtml") for n in entries) else "fail")
        report.record("package_contains_addons_manager", "pass" if any(n.endswith("aboutaddons.html") for n in entries) else "fail")
    except Exception as e:  # noqa: BLE001
        report.record("package_static_checks", "not-verified", e)

    report.judge("own_files", own_files.problems_in(resource_dir(program)), ", ".join(own_files.FILES))
    if options.stand_in:
        report.record("package_identity", "not-verified", "this is Mozilla's Firefox")
    else:
        try:
            problems, seen = package_identity(program, names, options.composed)
            report.judge("package_identity", problems, ", ".join(f"{k}={v}" for k, v in seen.items()))
        except (OSError, ValueError, configparser.Error) as e:
            report.record("package_identity", "fail", e)


def use_composed(program):
    """Mozilla's program finds its name, and Brizo's part of the browser, with the help of this file."""
    os.environ["XUL_APP_FILE"] = os.path.join(resource_dir(program), "browser", "application.ini")


def main(argv=None):
    parser = argparse.ArgumentParser(usage="smoke_test.py [--stand-in | --composed] [--channel <name>] <path-to-browser-program> <out-dir>")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--stand-in", action="store_true")
    kind.add_argument("--composed", action="store_true")
    parser.add_argument("--channel", choices=sorted(updates.CHANNELS))
    parser.add_argument("program")
    parser.add_argument("out")
    options = parser.parse_args(argv)
    if options.channel and not PLATFORM:
        parser.error(f"there are no updates for {SYSTEM}")
    os.makedirs(options.out, exist_ok=True)
    program, names, report = os.path.abspath(options.program), brand.load(), Report(options.out)
    if options.stand_in:
        print("NOTE: this is Mozilla's Firefox standing in for Brizo. The results say nothing about Brizo itself.\n")
    if options.composed:
        use_composed(program)
    folders = UserFolders(names, options.stand_in)
    try:
        if automated_session(program, report):
            try:
                user_session(program, names, options, folders, report)
            except Exception as e:  # noqa: BLE001
                report.record("user_session", "fail", f"{type(e).__name__}: {e}")
            package_checks(program, names, options, report)
    finally:
        folders.remove()
        report.save("smoke.json", report.results)
    fails = [r for r in report.results if r["status"] == "fail"]
    print(f"\n{len(report.results)} checks: {len(fails)} failed, "
          f"{sum(r['status'] == 'blocked-by-environment' for r in report.results)} blocked by environment, "
          f"{sum(r['status'] == 'not-verified' for r in report.results)} not verified")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
