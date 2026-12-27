"""Temporary: the PIN lock with windows in full screen, on other desktops and in the Dock, step by step. probe.py <program>"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "gecko")]
import check_tools  # noqa: E402
import smoke_test  # noqa: E402
from PIL import ImageGrab  # noqa: E402

MAC, WIN = sys.platform == "darwin", sys.platform == "win32"
PROGRAM = os.path.abspath(sys.argv[1])
PARTS = sys.argv[2:] or ["spaces", "ending"]
PORT = int(os.environ.get("PORT", 2828))
FASTER = float(os.environ.get("FASTER", 1))
T0 = time.time()
if MAC or WIN:
    import pyautogui
    pyautogui.FAILSAFE = False
if MAC:
    import Quartz
if WIN:
    import ctypes
    from ctypes import wintypes

TOOLS = check_tools.TOOLS + r"""
const { ProfileLock } = load(OWN + "lock/ProfileLock.sys.mjs");
const keeper = Services.appinfo.OS == "Darwin" ? Services.appShell.hiddenDOMWindow : window; // only macOS has one
const probe = (keeper.probe ??= { record: [], windows: {} });
const W = name => probe.windows[name];
const note = (...a) => probe.record.push([Date.now(), a.join(" ")]);
const baseOf = win => win.docShell.treeOwner.QueryInterface(Ci.nsIInterfaceRequestor).getInterface(Ci.nsIAppWindow).QueryInterface(Ci.nsIBaseWindow);
const hide = win => { baseOf(win).visibility = false; };
const show = win => { baseOf(win).visibility = true; };
const heard = (win, type, most = 4000) => new Promise(r => { win.addEventListener(type, r, { once: true }); setTimeout(r, most); });
const state = win => ["", "max", "min", "normal", "FULL"][win.windowState] + ` ${win.screenX} ${win.screenY} ${win.outerWidth} ${win.outerHeight} space ${win.getWorkspaceID()}` +
  (win.isFullyOccluded ? " occluded" : "") + (win == Services.focus.activeWindow ? " ACTIVE" : "");
const watch = (win, name) => {
  probe.windows[name] = win;
  for (const type of ["activate", "deactivate", "sizemodechange", "occlusionstatechange", "resize", "fullscreen", "unload"]) {
    win.addEventListener(type, e => { if (e.target == win || e.target == win.document) { note(name, type, state(win)); } }, true);
  }
  let last = "";
  const look = () => { if (win.closed) { return; } const now = state(win); if (now != last) { last = now; note(name, "is", now); } win.setTimeout(look, 40); };
  look();
  return win;
};
const open = async (name, x, y) => {
  const win = OpenBrowserWindow();
  await until(() => win.gBrowserInit?.delayedStartupFinished);
  watch(win, name);
  win.gBrowser.selectedTab = win.gBrowser.addTrustedTab(`data:text/html,<title>${name}</title><h1>${name}`);
  await sleep(500);
  win.moveTo(x, y);
  win.resizeTo(700, 450);
  await sleep(500);
  return win;
};
"""


LOCK = """
  ProfileLock.lock().then(() => note("lock() IS OVER"));
  const lock = await until(() => Services.wm.getMostRecentWindow("profile:lock"));
  watch(lock, "LOCK");"""
UNLOCK = """
  note("unlock", await ProfileLock.unlock("2739"));
  await until(() => !Services.wm.getMostRecentWindow("profile:lock"));"""
ALL = "for (const win of Services.wm.getEnumerator('navigator:browser'))"

SPACES = [
    # label, script or function, seconds afterwards
    ("two more windows", "await ProfileLock.set('2739'); watch(window, 'FIRST'); window.moveTo(30, 50); window.resizeTo(800, 500); await open('BASE', 120, 90); await open('ONE', 200, 150);", 1),
    ("1: ONE is in front, in full screen", "W('ONE').fullScreen = true;", 2.5),
    ("1: locked", LOCK, 3.5),
    ("1: focus() of all", ALL + " { win.focus(); await sleep(300); }", 1),
    ("1: unlocked", UNLOCK, 3),
    ("1: BASE comes to the front", "W('BASE').focus();", 2),
    ("2: locked, BASE in front, ONE in its space", LOCK, 3.5),
    ("2: unlocked", UNLOCK, 3),
    ("3: BASE is large, then minimized, ONE is in front", "W('BASE').focus(); await sleep(1000); W('BASE').maximize(); await sleep(800); W('BASE').minimize(); await sleep(1000); W('ONE').focus();", 2),
    ("3: locked", LOCK, 5),
    ("3: unlocked", UNLOCK, 3),
    ("3: BASE leaves the Dock", "W('BASE').focus();", 2),
    ("4: locked while ONE leaves the full screen", "W('ONE').focus(); await sleep(1500); W('ONE').fullScreen = false; await sleep(200);" + LOCK, 5),
    ("4: unlocked", UNLOCK, 3),
    ("5: locked while ONE enters full screen", "W('ONE').focus(); W('ONE').fullScreen = true; await sleep(200);" + LOCK, 5),
    ("5: unlocked", UNLOCK, 3),
    ("6: ONE leaves", "W('ONE').fullScreen = false;", 2.5),
    ("6: another desktop", "desktop", 1),
    ("6: TWO on it", "await open('TWO', 60, 80);", 1.5),
    ("6: locked", LOCK, 3.5),
    ("6: unlocked", UNLOCK, 3),
    ("6: BASE hidden, then shown with moveToWorkspace()", "const space = W('BASE').getWorkspaceID(); W('TWO').focus(); await sleep(1500); note('space of BASE', space); hide(W('BASE')); await sleep(700); W('BASE').moveToWorkspace(space); show(W('BASE'));", 2),
    ("6: back to the first desktop", "back", 1.5),
    ("7: only FIRST, in full screen", "for (const name of ['ONE', 'BASE', 'TWO']) { W(name).close(); } await sleep(500); window.focus(); window.fullScreen = true;", 3),
    ("7: locked", LOCK, 3.5),
    ("7: the lock window is minimized", "Services.wm.getMostRecentWindow('profile:lock').minimize();", 2),
    ("7: it is back", "Services.wm.getMostRecentWindow('profile:lock').focus();", 2),
    ("7: unlocked", UNLOCK, 3),
    ("8: a page in full screen", "window.focus(); window.fullScreen = false; gBrowser.selectedTab = gBrowser.addTrustedTab('data:text/html,<title>FILM</title><body style=\"background:%23063;color:white\"><h1>FILM'); await sleep(2500); gBrowser.selectedBrowser.messageManager.loadFrameScript('data:,' + encodeURIComponent('content.document.notifyUserGestureActivation(); content.document.documentElement.requestFullscreen();'), false); await sleep(2000); note('fullscreenElement', document.fullscreenElement?.localName, ...Services.console.getMessageArray().map(m => String(m.errorMessage ?? m.message ?? m)).filter(m => /fullscreen/i.test(m)));", 3),
    ("8: locked", LOCK, 3.5),
    ("8: unlocked", UNLOCK, 3),
    ("8: Escape", "gBrowser.selectedBrowser.messageManager.loadFrameScript('data:,' + encodeURIComponent('content.document.exitFullscreen();'), false);", 2),
]


def say(*a):
    print(f"{time.time() - T0:7.2f}", *a, flush=True)


def picture(name, width=640):
    try:
        image = (ImageGrab.grab() if MAC or WIN else ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))).convert("RGB")
        image = image.resize((width, round(image.height * width / image.width)))
        data = io.BytesIO()
        image.save(data, "JPEG", quality=50)
        print(f"  PICTURE {name} {base64.b64encode(data.getvalue()).decode()}", flush=True)
    except Exception as e:  # noqa: BLE001
        say("no picture", e)


def windows(pid):
    """What is on the screen, the front one first"""
    if WIN:
        user, found = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(h, _):
            name, title, r, cloaked = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(200), wintypes.RECT(), ctypes.c_int()
            user.GetClassNameW(h, name, 100)
            if name.value.startswith("Mozilla") and user.IsWindowVisible(h):
                user.GetWindowTextW(h, title, 200)
                user.GetWindowRect(h, ctypes.byref(r))
                ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), 14, ctypes.byref(cloaked), 4)
                if r.right - r.left > 1:
                    found.append(f"{title.value} {r.left} {r.top} {r.right - r.left} {r.bottom - r.top}" + (" minimized" if user.IsIconic(h) else "") + (" on another desktop" if cloaked.value else "") + (" FRONT" if user.GetForegroundWindow() == h else ""))
            return True
        user.EnumWindows(each, 0)
        return found
    if not MAC:
        out = subprocess.run(["wmctrl", "-l", "-G"], capture_output=True, text=True).stdout
        return [" ".join(line.split()[7:]) + " " + " ".join(line.split()[2:6]) for line in out.splitlines()]
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    out = []
    for w in Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID):
        if w.get("kCGWindowOwnerPID") == pid:
            b = w["kCGWindowBounds"]
            out.append(f"{w.get('kCGWindowNumber')}:{w.get('kCGWindowName', '') or '-'} {b['X']:.0f} {b['Y']:.0f} {b['Width']:.0f} {b['Height']:.0f}" + (f" alpha {w.get('kCGWindowAlpha'):.1f}" if w.get("kCGWindowAlpha") != 1 else ""))
    return out


class Sampler(threading.Thread):
    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.log, self.last = pid, [], None

    def run(self):
        while True:
            try:
                now = windows(self.pid)
                if now != self.last:
                    self.last = now
                    self.log.append((time.time(), "SCREEN " + " | ".join(now)))
            except Exception as e:  # noqa: BLE001
                self.log.append((time.time(), f"SCREEN? {e}"))
            time.sleep(0.03)


def js(m, body, *args):
    out = m.chrome_js("return (async () => {" + TOOLS + body + "\n}).apply(null, arguments).then(value => ({value}), error => ({error: `${error?.name}: ${error?.message ?? error} ${error?.stack ?? ''}`}));", args)
    if "error" in out:
        raise RuntimeError(out["error"][:1500])
    return out.get("value")


def connect(profile, *args):
    log = open(os.path.join(profile, "log.txt"), "a")
    p = subprocess.Popen([PROGRAM, "--no-remote", "--profile", profile, "--marionette", *args], stdout=log, stderr=subprocess.STDOUT, env=smoke_test.automation_env(dict(os.environ)))
    for _ in range(90):
        try:
            m = smoke_test.Marionette(PORT)
            break
        except Exception:  # noqa: BLE001
            time.sleep(1)
    m.cmd("WebDriver:NewSession", {"capabilities": {}})
    m.cmd("Marionette:SetContext", {"value": "chrome"})
    m.allow(60)
    return p, m


def timeline(m, sampler, start):
    found = [(at / 1000, text) for at, text in js(m, "return probe.record.splice(0);")]
    shown, sampler.log = sampler.log, []
    for at, text in sorted(found + shown):
        print(f"      {at - start:+6.2f} {text}", flush=True)


def another_desktop():
    """In Mission Control, with the button in the corner"""
    if WIN:
        pyautogui.hotkey("win", "ctrl", "d")
        time.sleep(1.5)
        return
    if not MAC:
        subprocess.run(["wmctrl", "-s", "1"], check=False)
        return
    width, height = pyautogui.size()
    pyautogui.hotkey("ctrl", "up")
    time.sleep(1.5)
    pyautogui.moveTo(width * 0.967, height * 0.05, 0.4)
    time.sleep(1)
    pyautogui.click(width * 0.967, height * 0.0944)
    time.sleep(1)
    picture("desktops")
    pyautogui.press("esc")
    time.sleep(1.2)
    pyautogui.hotkey("ctrl", "right")
    time.sleep(1)


def first_desktop():
    if MAC:
        pyautogui.hotkey("ctrl", "left")
    elif WIN:
        pyautogui.hotkey("win", "ctrl", "left")
    else:
        subprocess.run(["wmctrl", "-s", "0"], check=False)


def do(m, sampler, name, label, script, wait):
    start, wait = time.time(), wait * FASTER
    say(f"--- {label}")
    try:
        if script == "desktop":
            another_desktop()
        elif script == "back":
            first_desktop()
        elif callable(script):
            script()
        else:
            js(m, script)
    except Exception as e:  # noqa: BLE001
        say("FAILED:", str(e)[:600])
    time.sleep(wait)
    try:
        timeline(m, sampler, start)
        for line in js(m, "return Object.entries(probe.windows).filter(([, win]) => !win.closed).map(([name, win]) => name + ' ' + state(win));"):
            print("      =", line, flush=True)
        print("      = SCREEN", " | ".join(sampler.last or []), flush=True)
    except Exception as e:  # noqa: BLE001
        say("NO ANSWER:", str(e)[:300])
    if ":" in label:
        picture(name)


def spaces(profile):
    p, m = connect(profile, "about:license")
    sampler = Sampler(p.pid)
    sampler.start()
    time.sleep(2)
    for i, (label, script, wait) in enumerate(SPACES):
        if os.environ.get("ONLY") and i and label[0] not in os.environ["ONLY"]:
            continue
        do(m, sampler, f"s{i:02d}", label, script, wait)
    m.quit("eAttemptQuit")
    p.wait(30)


WATCH_ALL = """
  const lock = Services.wm.getMostRecentWindow("profile:lock");
  const all = [["hidden", keeper], ["LOCK", lock], ...Object.entries(probe.windows)];
  for (const [name, win] of new Map(all)) {
    for (const type of ["command", "keydown", "close"]) {
      win.addEventListener(type, e => note(name, type, e.target?.id || e.target?.localName, e.key ?? "", e.metaKey ? "meta" : ""), true);
    }
  }
  probe.observer = { observe(subject, topic) { let c = ""; try { c = subject.QueryInterface(Ci.nsISupportsPRBool).data; } catch {} note("NOTIFICATION", topic, c); dump(`NOTIFICATION ${Date.now()} ${topic} ${c}\\n`); } };
  for (const topic of ["quit-application-requested", "quit-application-granted", "quit-application", "domwindowopened", "domwindowclosed"]) { Services.obs.addObserver(probe.observer, topic); }
"""

FLUSH = """
  const { TabStateFlusher } = ChromeUtils.importESModule("moz-src:///browser/components/sessionstore/TabStateFlusher.sys.mjs");
  for (const win of Services.wm.getEnumerator("navigator:browser")) {
    for (const browser of win.gBrowser.browsers) {
      const start = Date.now();
      const isDone = await Promise.race([TabStateFlusher.flush(browser).then(() => true, e => String(e)), sleep(3000)]);
      note("flush", browser.currentURI.spec, browser.remoteType, browser.isConnected ? "" : "lazy", isDone, Date.now() - start);
    }
  }
"""


def click_middle(p):
    found = [w for w in windows(p.pid) if "Brizo" in w]
    x, y, w, h = map(int, found[0].split()[-4:]) if found else (0, 31, 1000, 600)
    pyautogui.click(x + w // 2, y + h // 5)


def ending(profile):
    """The same as in try_lock.py, where Cmd+Q did not end the browser"""
    with open(os.path.join(profile, "user.js"), "a", encoding="utf-8") as f:
        f.write('user_pref("browser.sessionstore.loglevel", "Trace");\nuser_pref("browser.sessionstore.log.appender.dump", "Trace");\nuser_pref("browser.dom.window.dump.enabled", true);\n'
                'user_pref("browser.startup.page", 3);\n')
    p, m = connect(profile, "about:license")
    sampler = Sampler(p.pid)
    sampler.start()
    time.sleep(2)
    steps = [
        ("windows", "await ProfileLock.set('2739'); watch(window, 'FIRST'); await open('BASE', 120, 90); await W('BASE').openPreferences(); await sleep(1500); W('BASE').minimize(); await sleep(900); await open('ONE', 200, 150); W('ONE').fullScreen = true; await sleep(2500); W('ONE').fullScreen = false;", 2.5),
        ("Q: locked", LOCK, 4),
        ("Q: listeners", WATCH_ALL, 0.5),
        ("Q: focus() and restore() of all", ALL + " { win.focus(); win.restore(); await sleep(500); }", 1),
        ("Q: tabs", FLUSH, 0.5),
    ]
    for i, (label, script, wait) in enumerate(steps):
        do(m, sampler, f"q{i}", label, script, wait)
    if MAC and not os.environ.get("NO_KEYS"):
        do(m, sampler, "q5", "Q: Cmd+,", lambda: (click_middle(p), time.sleep(0.4), pyautogui.hotkey("command", ",")), 2)
        do(m, sampler, "q6", "Q: Cmd+N", lambda: pyautogui.hotkey("command", "n"), 2)
        do(m, sampler, "q7", "Q: About, by the menu", lambda: js(m, "keeper.document.getElementById('aboutName').doCommand(); keeper.document.getElementById('macDockMenuNewWindow').doCommand();"), 2)
    start = time.time()
    say("--- Q: Cmd+Q")
    if MAC:
        click_middle(p)
        time.sleep(0.4)
        pyautogui.hotkey("command", "q")
    else:
        js(m, "setTimeout(() => window.goQuitApplication({}), 100);")
    try:
        code = p.wait(12)
        say(f"THE BROWSER ENDED WITH {code} after {time.time() - start:.1f} s")
    except subprocess.TimeoutExpired:
        say("IT DOES NOT END", windows(p.pid))
        picture("q8")
        try:
            timeline(m, sampler, start)
        except Exception as e:  # noqa: BLE001
            say("NO ANSWER:", str(e)[:300])
        try:
            code = p.wait(60)
            say(f"THE BROWSER ENDED WITH {code} after {time.time() - start:.1f} s")
        except subprocess.TimeoutExpired:
            say("AND STILL NOT")
            p.kill()
    for at, text in sampler.log:
        print(f"      {at - start:+6.2f} {text}", flush=True)


for part in [globals()[name] for name in PARTS]:
    profile = tempfile.mkdtemp(prefix="probe-")
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
        for k, v in {"marionette.port": PORT, "remote.prefs.recommended": False, "datareporting.policy.dataSubmissionPolicyBypassNotification": True, "browser.shell.checkDefaultBrowser": False,
                     "browser.aboutwelcome.enabled": False, "app.normandy.enabled": False, "full-screen-api.warning.timeout": 0}.items():
            f.write(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n")
    say(f"===== {part.__name__}")
    try:
        part(profile)
    except Exception as e:  # noqa: BLE001
        say("FAILED:", type(e).__name__, str(e)[:900])
    if part is ending:
        print(open(os.path.join(profile, "log.txt"), errors="replace").read()[-9000:])
    time.sleep(3)
