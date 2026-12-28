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
PARTS = sys.argv[2:] or ["spaces", "desktops", "menus_1", "menus_3", "ending"]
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
  watch(lock, "LOCK");
  for (const type of ["keydown", "keypress", "command"]) {
    lock.windowRoot.addEventListener(type, e => note("LOCK", type, e.target?.id || e.target?.localName, e.key ?? "", e.metaKey ? "meta" : "", e.defaultPrevented ? "PREVENTED" : ""));
  }"""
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
    ("7: only FIRST, in full screen", "for (const name of ['ONE', 'BASE']) { W(name).close(); } await sleep(500); window.focus(); window.fullScreen = true;", 3),
    ("7: locked", LOCK, 3.5),
    ("7: the lock window is minimized", "Services.wm.getMostRecentWindow('profile:lock').minimize();", 2),
    ("7: it is back", "Services.wm.getMostRecentWindow('profile:lock').focus();", 2),
    ("7: unlocked", UNLOCK, 3),
    ("8: a page in full screen", "window.focus(); window.fullScreen = false; gBrowser.selectedTab = gBrowser.addTrustedTab('data:text/html,<title>FILM</title><body style=\"background:%23063;color:white\"><h1>FILM'); await sleep(2500); gBrowser.selectedBrowser.messageManager.loadFrameScript('data:,' + encodeURIComponent('content.document.notifyUserGestureActivation(); content.document.documentElement.requestFullscreen();'), false); await sleep(2000); note('fullscreenElement', document.fullscreenElement?.localName, ...Services.console.getMessageArray().map(m => String(m.errorMessage ?? m.message ?? m)).filter(m => /fullscreen/i.test(m)));", 3),
    ("8: locked", LOCK, 3.5),
    ("8: unlocked", UNLOCK, 3),
    ("8: Escape", "gBrowser.selectedBrowser.messageManager.loadFrameScript('data:,' + encodeURIComponent('content.document.exitFullscreen();'), false);", 2),
    ("5: two more windows", "window.moveTo(30, 50); window.resizeTo(800, 500); await open('BASE', 120, 90); await open('ONE', 200, 150);", 1),
    ("5: locked while ONE enters full screen", "W('ONE').fullScreen = true; await sleep(200);" + LOCK, 5),
    ("5: unlocked", UNLOCK, 4),
    ("5: ONE leaves", "W('ONE').fullScreen = false;", 2.5),
    ("5b: locked while ONE enters full screen, BASE has the focus", "W('ONE').focus(); W('ONE').fullScreen = true; await sleep(300); W('BASE').focus(); await sleep(100);" + LOCK, 5),
    ("5b: unlocked", UNLOCK, 4),
]

DESKTOPS = [
    ("two windows", "await ProfileLock.set('2739'); watch(window, 'FIRST'); window.moveTo(30, 50); window.resizeTo(800, 500); await open('BASE', 120, 90);", 1),
    ("D: another desktop", "desktop", 1),
    ("D: TWO on it", "await open('TWO', 60, 80);", 1.5),
    ("D1: locked on the second desktop", LOCK, 3.5),
    ("D1: the first desktop meanwhile", "back", 1.5),
    ("D1: a click in the Dock", "dock", 2),
    ("D1: unlocked", UNLOCK, 3),
    ("D: back to the first desktop", "back", 1.5),
    ("D: BASE in front", "W('BASE').focus();", 1.5),
    ("D2: locked on the first desktop", LOCK, 3.5),
    ("D2: the second desktop meanwhile", "forth", 1.5),
    ("D2: a click in the Dock", "dock", 2),
    ("D2: unlocked", UNLOCK, 3),
    ("D: ONE in full screen", "await open('ONE', 200, 150); W('ONE').fullScreen = true;", 3),
    ("D3: locked in full screen", LOCK, 4),
    ("D3: unlocked", UNLOCK, 4),
    ("D: TWO comes to the front", "W('TWO').focus();", 2),
    ("D4: locked on the second desktop", LOCK, 3.5),
    ("D4: unlocked", UNLOCK, 4),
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


def desktop(number):
    if MAC:
        pyautogui.hotkey("ctrl", "right" if number else "left")
    elif WIN:
        pyautogui.hotkey("win", "ctrl", "right" if number else "left")
    else:
        subprocess.run(["wmctrl", "-s", str(number)], check=False)


def click_in_dock():
    if MAC:
        subprocess.run(["open", "-a", PROGRAM[:PROGRAM.index(".app") + 4]], check=False)


def do(m, sampler, name, label, script, wait):
    start, wait = time.time(), wait * FASTER
    say(f"--- {label}")
    try:
        if script == "desktop":
            another_desktop()
        elif script in ("back", "forth"):
            desktop(int(script == "forth"))
        elif script == "dock":
            click_in_dock()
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


def go_through(profile, steps, short):
    p, m = connect(profile, "about:license")
    sampler = Sampler(p.pid)
    sampler.start()
    time.sleep(2)
    for i, (label, script, wait) in enumerate(steps):
        if os.environ.get("ONLY") and i and label.split(":")[0] not in os.environ["ONLY"].split(","):
            continue
        do(m, sampler, f"{short}{i:02d}", label, script, wait)
    m.quit("eAttemptQuit")
    p.wait(30)


def spaces(profile):
    go_through(profile, SPACES, "s")


def desktops(profile):
    go_through(profile, DESKTOPS, "d")


# Before the lock, so that it can't keep an event away from this
WATCH_ALL = """
  const all = [["hidden", keeper], ...Object.entries(probe.windows)];
  for (const [name, win] of new Map(all)) {
    for (const type of ["command", "keydown", "close"]) {
      win.windowRoot.addEventListener(type, e => note(name, type, e.target?.id || e.target?.localName, e.key ?? "", e.metaKey ? "meta" : ""), true);
    }
  }
  probe.observer = { observe(subject, topic) { let c = ""; try { c = subject.QueryInterface(Ci.nsISupportsPRBool).data; } catch {} note("NOTIFICATION", topic, c); dump(`NOTIFICATION ${Date.now()} ${topic} ${c}\\n`); } };
  for (const topic of ["quit-application-requested", "quit-application-granted", "quit-application", "domwindowopened", "domwindowclosed"]) { Services.obs.addObserver(probe.observer, topic); }
"""


def click_middle(p):
    found = [w for w in windows(p.pid) if "Brizo" in w]
    x, y, w, h = map(int, found[0].split()[-4:]) if found else (0, 31, 1000, 600)
    pyautogui.click(x + w // 2, y + h // 5)


def keys(p, *names):
    def press():
        click_middle(p)
        time.sleep(1)
        pyautogui.hotkey(*names)
    return press


def ask_menu(p, what):
    """Asks macOS for the menu with the name of the program, or uses it, like somebody with a mouse."""
    r = subprocess.run(["osascript", "-e", f'tell application "System Events" to tell (first process whose unix id is {p.pid}) to {what} of menu 1 of menu bar item 2 of menu bar 1'],
                       capture_output=True, text=True, timeout=30, check=False)
    say("  menu:", (r.stdout or r.stderr).strip()[:900])


def quit_by_mouse():
    """Opens the menu, goes up from there to its last item, and presses Enter."""
    pyautogui.click(70, 14)
    time.sleep(1)
    picture("menu")
    pyautogui.press("up")
    time.sleep(0.5)
    picture("menu-quit")
    pyautogui.press("enter")


TABS = "for (const win of Services.wm.getEnumerator('navigator:browser')) { note('tabs', win.gBrowser.contentTitle, win.gBrowser.browsers.map(b => b.currentURI.spec.slice(0, 40)).join(' ')); }"


def menus(profile, count):
    """The menu bar and its keys, with one window or several: before the lock, during it and afterwards"""
    log = os.path.join(profile, "keys")
    os.environ.update(MOZ_LOG="KeyboardHandler:5", MOZ_LOG_FILE=log)
    try:
        p, m = connect(profile, "about:license")
    finally:
        del os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"]
    sampler = Sampler(p.pid)
    sampler.start()
    time.sleep(2)
    more = "await open('BASE', 120, 90); await open('ONE', 200, 150);" if count > 1 else ""
    items = lambda: ask_menu(p, "get {name, enabled} of every menu item")  # noqa: E731
    settings = lambda: ask_menu(p, 'click (first menu item whose name starts with "Settings")')  # noqa: E731
    steps = [("windows", f"await ProfileLock.set('2739'); watch(window, 'FIRST'); {more}" + WATCH_ALL, 1),
             ("M: Cmd+H", keys(p, "command", "h"), 1.5), ("M: the Dock", "dock", 1.5), ("M: items", items, 0.5),
             ("M: locked", LOCK, 3), ("M: Cmd+,", keys(p, "command", ","), 1), ("M: Cmd+H", keys(p, "command", "h"), 1.5), ("M: the Dock", "dock", 1.5),
             ("M: items", items, 0.5), ("M: Settings with the mouse", settings, 1), ("M: tabs", TABS, 0),
             ("M: unlocked", UNLOCK, 3), ("M: Cmd+H", keys(p, "command", "h"), 1.5), ("M: the Dock", "dock", 1.5), ("M: items", items, 0.5),
             ("M: Settings with the mouse", settings, 2), ("M: tabs", TABS, 0), ("M: locked", LOCK, 3)]
    for i, (label, script, wait) in enumerate(steps):
        if callable(script) and not MAC:
            continue
        do(m, sampler, f"m{count}-{i:02d}", label, script, wait)
    has_ended(p, m, sampler, "Quit with the mouse", quit_by_mouse)
    for name in sorted(os.listdir(profile)):
        if name.startswith("keys"):
            for line in open(os.path.join(profile, name), errors="replace"):
                if "handled=" in line or "characters=" in line:
                    print("      LOG", line.strip()[:420], flush=True)


def menus_1(profile):
    menus(profile, 1)


def menus_3(profile):
    menus(profile, 3)


def terminate(p):
    """"Quit" in the menu of the icon in the Dock"""
    subprocess.run(["osascript", "-l", "JavaScript", "-e", f'ObjC.import("AppKit"); $.NSRunningApplication.runningApplicationWithProcessIdentifier({p.pid}).terminate'], check=False)


HIDDEN_ONES = ALL + " { win.focus(); win.restore(); await sleep(500); }"


def ending(_):
    """Whether the browser ends while it is locked, with one window in the Dock and two others"""
    for name, between, how in [("Cmd+Q", [], lambda p: keys(p, "command", "q")()),
                               ("Cmd+Q after focus() and restore() of all", [("Q: focus() and restore() of all", HIDDEN_ONES, 1)], lambda p: keys(p, "command", "q")()),
                               ("Quit in the Dock", [], terminate)]:
        say(f"===== ending: {name}")
        try:
            p, m = connect(new_profile(), "about:license")
            sampler = Sampler(p.pid)
            sampler.start()
            time.sleep(2)
            steps = [("windows", "await ProfileLock.set('2739'); watch(window, 'FIRST'); await open('BASE', 120, 90); W('BASE').minimize(); await sleep(900); await open('ONE', 200, 150);" + WATCH_ALL, 1),
                     ("Q: locked", LOCK, 3), *between]
            for i, (label, script, wait) in enumerate(steps):
                do(m, sampler, f"q{i}", label, script, wait)
            if not MAC:
                how = lambda _: js(m, "setTimeout(() => W('ONE').document.getElementById('menu_FileQuitItem').doCommand(), 100);")  # noqa: E731
            has_ended(p, m, sampler, name, lambda: how(p))  # noqa: B023
        except Exception as e:  # noqa: BLE001
            say("FAILED:", type(e).__name__, str(e)[:900])


def has_ended(p, m, sampler, name, how):
    start = time.time()
    say(f"--- Q: {name}")
    if MAC or not name.startswith("Quit with"):
        how()
    try:
        code = p.wait(12)
        say(f"THE BROWSER ENDED WITH {code} after {time.time() - start:.1f} s")
    except subprocess.TimeoutExpired:
        say("IT DOES NOT END", windows(p.pid))
        picture("q9")
        try:
            timeline(m, sampler, start)
        except Exception as e:  # noqa: BLE001
            say("NO ANSWER:", str(e)[:300])
        p.kill()


def new_profile():
    profile = tempfile.mkdtemp(prefix="probe-")
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
        for k, v in {"marionette.port": PORT, "remote.prefs.recommended": False, "datareporting.policy.dataSubmissionPolicyBypassNotification": True, "browser.shell.checkDefaultBrowser": False,
                     "browser.aboutwelcome.enabled": False, "app.normandy.enabled": False, "full-screen-api.warning.timeout": 0}.items():
            f.write(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n")
    return profile


for part in [globals()[name] for name in PARTS]:
    say(f"===== {part.__name__}")
    try:
        part(new_profile())
    except Exception as e:  # noqa: BLE001
        say("FAILED:", type(e).__name__, str(e)[:900])
    time.sleep(3)
