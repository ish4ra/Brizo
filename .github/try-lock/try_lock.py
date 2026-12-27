"""Temporary: the PIN lock on a real screen of each system, with real keys. try_lock.py <program>"""
import base64
import ctypes
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "gecko")]
import check_tools  # noqa: E402
import smoke_test  # noqa: E402
from PIL import ImageGrab  # noqa: E402

MAC, WIN = sys.platform == "darwin", sys.platform == "win32"
if MAC or WIN:
    import pyautogui
    pyautogui.FAILSAFE = False
else:
    class pyautogui:  # noqa: N801
        run = staticmethod(lambda *a: subprocess.run(["xdotool", *map(str, a)], check=False))
        write = staticmethod(lambda text, interval=0: pyautogui.run("type", text))
        press = staticmethod(lambda key: pyautogui.run("key", {"enter": "Return", "esc": "Escape", "f11": "F11"}[key]))
        hotkey = staticmethod(lambda *keys: pyautogui.run("key", "+".join("F4" if k == "f4" else k for k in keys)))
        click = staticmethod(lambda x, y: (pyautogui.run("mousemove", x, y), pyautogui.run("click", 1)))
        size = staticmethod(lambda: "")
PROGRAM = os.path.abspath(sys.argv[1])
MOD = "command" if MAC else "ctrl"
T0 = time.time()


def say(*a):
    print(f"{time.time() - T0:6.1f}", *a, flush=True)


def picture(name, width=1200):
    image = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY")) if not (MAC or WIN) else ImageGrab.grab()
    image = image.convert("RGB")
    image = image.resize((width, round(image.height * width / image.width)))
    data = io.BytesIO()
    image.save(data, "JPEG", quality=62)
    if os.environ.get("SHOTS"):
        open(os.path.join(os.environ["SHOTS"], name + ".jpg"), "wb").write(data.getvalue())
        return
    print(f"  PICTURE {name} {base64.b64encode(data.getvalue()).decode()}", flush=True)


def windows():
    """What is on the screen: [left, top, width, height, title]"""
    if MAC:
        import Quartz
        found = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
        out = []
        for w in found:
            if "brizo" in str(w.get("kCGWindowOwnerName", "")).lower():
                b = w["kCGWindowBounds"]
                out.append(f"{b['X']:.0f} {b['Y']:.0f} {b['Width']:.0f} {b['Height']:.0f} number {w.get('kCGWindowNumber')} layer {w.get('kCGWindowLayer')} alpha {w.get('kCGWindowAlpha')} {w.get('kCGWindowName', '')}")
        return out
    if WIN:
        from ctypes import wintypes
        user, out = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(h, _):
            name, title, r = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(200), wintypes.RECT()
            user.GetClassNameW(h, name, 100)
            if name.value.startswith("Mozilla") and user.IsWindowVisible(h):
                user.GetWindowTextW(h, title, 200)
                user.GetWindowRect(h, ctypes.byref(r))
                if name.value != "MozillaHiddenWindowClass":
                    out.append(f"{r.left} {r.top} {r.right - r.left} {r.bottom - r.top}{' minimized' if user.IsIconic(h) else ''}{' FRONT' if user.GetForegroundWindow() == h else ''} {name.value} {title.value}")
            return True
        user.EnumWindows(each, 0)
        return out
    r = subprocess.run(["wmctrl", "-l", "-G"], capture_output=True, text=True).stdout
    return [" ".join(line.split()[2:6] + line.split()[7:]) for line in r.splitlines()]


def until_windows(p, seconds=60):
    end = time.time() + seconds
    while not windows() and time.time() < end and p.poll() is None:
        time.sleep(0.2)
    time.sleep(1.5)
    return windows()


def js(m, body, *args):
    out = m.chrome_js("return (async () => {" + check_tools.TOOLS + """
      const { ProfileLock } = load(OWN + "lock/ProfileLock.sys.mjs");
      const all = () => [...Services.wm.getEnumerator(null)].map(w => [w.document.documentElement.getAttribute("windowtype"), "state", w.windowState, w.fullScreen ? "FULL" : "", w.screenX, w.screenY, w.outerWidth, w.outerHeight, w.document.title.slice(0, 40)].join(" "));
      """ + body + "\n}).apply(null, arguments).then(value => ({value}), error => ({error: `${error?.name}: ${error?.message ?? error} ${error?.stack ?? ''}`}));", args)
    if "error" in out:
        raise RuntimeError(out["error"][:1500])
    return out.get("value")


def attempt(f):
    try:
        f()
    except Exception as e:  # noqa: BLE001
        say("FAILED:", type(e).__name__, str(e)[:900])


def type_pin(pin):
    pyautogui.write(pin, interval=0.06)
    time.sleep(0.3)


def click_middle():
    """Into the lock window, as somebody would do when it isn't in front."""
    found = windows()
    if found:
        x, y, w, h = map(int, found[0].split()[:4])
        pyautogui.click(x + w // 2, y + h // 5)
        time.sleep(0.3)


def start(profile, *args, remote=False):
    log = open(os.path.join(profile, "log.txt"), "a")
    return subprocess.Popen([PROGRAM, *([] if remote else ["--no-remote"]), "--profile", profile, *args], stdout=log, stderr=subprocess.STDOUT,
                            env=smoke_test.automation_env(dict(os.environ)))


def app():
    return PROGRAM[:PROGRAM.index(".app") + 4]


def look(folder):
    """The pictures of lock_screen_check.py, for the log."""
    from PIL import Image
    for name in sorted(os.listdir(folder)):
        if name.endswith(".png"):
            image = Image.open(os.path.join(folder, name)).convert("RGB")
            image = image.resize((900, round(image.height * 900 / image.width)))
            data = io.BytesIO()
            image.save(data, "JPEG", quality=60)
            print(f"  PICTURE {name[:-4]} {base64.b64encode(data.getvalue()).decode()}", flush=True)


def session(profile):
    """Several windows, locked and unlocked, with Marionette to look inside."""
    p = start(profile, "--marionette", "about:license")
    for _ in range(90):
        try:
            m = smoke_test.Marionette(2828)
            break
        except Exception:  # noqa: BLE001
            time.sleep(1)
    m.cmd("WebDriver:NewSession", {"capabilities": {}})
    m.cmd("Marionette:SetContext", {"value": "chrome"})
    m.allow(60)
    say("started", windows())
    js(m, """await ProfileLock.set("2739");
      window.moveTo(120, 90); window.resizeTo(900, 600); await sleep(700);
      const open = async (address, x, y) => { const win = OpenBrowserWindow(); await until(() => win.gBrowserInit?.delayedStartupFinished); await sleep(500);
        win.gBrowser.selectedTab = win.gBrowser.addTrustedTab(address); await sleep(700); win.moveTo(x, y); win.resizeTo(760, 520); await sleep(500); return win; };
      const second = await open("about:mozilla", 220, 160); second.minimize(); await sleep(900);
      const third = await open("about:robots", 300, 200); if (Services.appinfo.OS == "Darwin") { third.fullScreen = true; } else { third.maximize(); } await sleep(2500);
      """)
    before = js(m, "return all();")
    say("before", json.dumps(before, indent=1), windows())
    picture("1-before")

    def lock_by_keys():
        pyautogui.hotkey(MOD, "shift", "l")
        time.sleep(4)
        if not js(m, "return ProfileLock.isLocked;"):
            say("THE KEYS DID NOT LOCK IT; focus:", js(m, "return Services.focus.activeWindow?.document.title;"))
            js(m, "ProfileLock.lock(); await sleep(4000);")
    attempt(lock_by_keys)
    say("locked", windows(), js(m, "return all();"))
    picture("2-locked")

    def tries():
        combos = [("n",), ("t",), (",",), ("shift", "p"), ("l",)] if MAC else [("n",), ("t",), ("l",), ("shift", "i"), ("w",)]
        for combo in combos:
            pyautogui.hotkey(MOD, *combo)
            time.sleep(0.4)
        if WIN:
            pyautogui.press("f11")
        time.sleep(1.5)
        say("after shortcuts", windows(), js(m, "return all();"))
        if MAC:
            subprocess.run(["open", "-a", app()], check=False)
            time.sleep(2)
            say("after a click in the Dock", windows())
            pyautogui.hotkey("ctrl", "up")
            time.sleep(2)
            picture("3-mission-control")
            pyautogui.press("esc")
            time.sleep(1.5)
            js(m, "Services.wm.getMostRecentWindow('profile:lock').minimize(); await sleep(2000);")
            say("lock window minimized", windows())
            picture("3-minimized")
            subprocess.run(["open", "-a", app()], check=False)
            time.sleep(2.5)
            say("after a click in the Dock", windows(), js(m, "return all();"))
        else:
            q = start(profile, "about:rights", remote=True)
            try:
                say("a second program ended with", q.wait(20))
            except subprocess.TimeoutExpired:
                say("THE SECOND PROGRAM DID NOT END")
                q.kill()
            time.sleep(1.5)
            say("after a second program", windows())
        if WIN:
            pyautogui.hotkey("win", "tab")
            time.sleep(2)
            picture("3-task-view")
            pyautogui.press("esc")
            time.sleep(1)
            pyautogui.hotkey("win", "d")
            time.sleep(1.5)
            say("after Win+D", windows())
            pyautogui.hotkey("win", "d")
            time.sleep(1.5)
            say("after Win+D again", windows())
        js(m, "for (const win of Services.wm.getEnumerator('navigator:browser')) { win.focus(); await sleep(500); }")
        time.sleep(1)
        say("after focus() of hidden windows", windows())
        picture("4-still-locked")
    attempt(tries)

    js(m, "Services.wm.getMostRecentWindow('profile:lock').focus(); await sleep(500);")
    click_middle()
    READ = "const w = Services.wm.getMostRecentWindow('profile:lock'); return w && [w.document.activeElement?.id, w.document.getElementById('pin').value.length, w.document.getElementById('message').textContent, w.innerWidth, w.innerHeight];"
    type_pin("1111")
    say("typed", js(m, READ))
    pyautogui.press("enter")
    time.sleep(1.5)
    say("wrong", js(m, READ))
    picture("5-wrong")
    type_pin("2739")
    say("typed", js(m, READ))
    pyautogui.press("enter")
    time.sleep(5)
    if js(m, "return ProfileLock.isLocked;"):
        say("STILL LOCKED, help from outside")
        js(m, "await ProfileLock.unlock('2739'); await sleep(4000);")
    after = js(m, "return all();")
    say("after", windows(), "" if after == before else json.dumps(after, indent=1))
    places = [sorted(" ".join(line.split()[:8]) for line in lines) for lines in (before, after)]
    say("THE SAME PLACES AS BEFORE" if places[0] == places[1] else "OTHER PLACES THAN BEFORE")
    picture("6-after")
    say("errors", js(m, """return Services.console.getMessageArray().map(x => String(x.message ?? x)).filter(x => x.includes("additions/lock") || x.includes("content/lock")).map(x => x.slice(0, 500))
      .concat(Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents().filter(e => /additions/.test(e.filename)).map(e => e.arguments.map(String).join(" ").slice(0, 400)));"""))
    # Quit while it is locked
    js(m, "for (const w of [...Services.wm.getEnumerator('navigator:browser')].slice(1)) { w.fullScreen = false; } await sleep(1500); Services.prefs.setIntPref('browser.startup.page', 3); ProfileLock.lock(); await sleep(4000);")
    say("locked again", windows())
    js(m, "for (const win of Services.wm.getEnumerator('navigator:browser')) { win.focus(); win.restore(); await sleep(500); }")
    time.sleep(1)
    say("after focus() and restore() of hidden windows", windows())
    click_middle()
    pyautogui.hotkey(*(("command", "q") if MAC else ("alt", "f4")))
    try:
        say("quit at the lock: the program ended with", p.wait(25))
    except subprocess.TimeoutExpired:
        say("IT DOES NOT END", windows())
        picture("7-does-not-end")
        p.kill()


def locked_start(profile):
    """No automation at all, as a user starts it."""
    prefs = open(os.path.join(profile, "prefs.js"), encoding="utf-8").read()
    say("blank window pref:", "blankWindow" in prefs, "lock file:", os.path.exists(os.path.join(profile, "pin-lock.json")))
    if MAC:
        subprocess.run(["open", "-n", "-a", app(), "--args", "--profile", profile], check=False)
        p = None
    else:
        p = start(profile)
    end, seen = time.time() + 60, []
    while time.time() < end:  # every state of the screen until the lock is there
        now = windows()
        if now and (not seen or seen[-1] != now):
            seen.append(now)
        if seen and time.time() > first + 5:
            break
        if not seen:
            first = time.time()
        time.sleep(0.05)
    say("locked start, in this order:", json.dumps(seen, indent=1))
    picture("8-locked-start")
    type_pin("2739")
    picture("9-typed")
    pyautogui.press("enter")
    time.sleep(7)
    say("open", windows())
    picture("10-open")
    if MAC:
        subprocess.run(["osascript", "-e", f'tell application "{app()}" to quit'], check=False)
        time.sleep(5)
        say("end", windows())
    elif WIN:
        subprocess.run(["taskkill", "/T", "/PID", str(p.pid)], check=False)
        time.sleep(4)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False)
    else:
        p.terminate()


if len(sys.argv) > 2:
    look(sys.argv[2])
    sys.exit()
profile = tempfile.mkdtemp(prefix="lock-")
with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
    # The last one: no test mode, in which windows only pretend to come to the front
    for k, v in {"marionette.port": 2828, "remote.prefs.recommended": False, "datareporting.policy.dataSubmissionPolicyBypassNotification": True, "browser.shell.checkDefaultBrowser": False,
                 "browser.aboutwelcome.enabled": False, "app.normandy.enabled": False}.items():
        f.write(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n")
say("screen", pyautogui.size(), windows())
attempt(lambda: session(profile))
attempt(lambda: locked_start(profile))
print(open(os.path.join(profile, "log.txt"), errors="replace").read()[-2500:])
shutil.rmtree(profile, ignore_errors=True)
