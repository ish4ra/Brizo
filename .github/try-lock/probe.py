"""Temporary: what macOS does with windows that enter and leave full screen, step by step. probe.py <program>"""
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

MAC = sys.platform == "darwin"
PROGRAM = os.path.abspath(sys.argv[1])
T0 = time.time()
if MAC:
    import pyautogui
    import Quartz
    pyautogui.FAILSAFE = False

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

LOCK_WINDOW = """
  const lock = Services.ww.openWindow(null, "chrome://browser/content/additions/lock/lock.xhtml", "_blank", "chrome,dialog=no,titlebar,close,minimizable,resizable", null);
  watch(lock, "LOCK");"""

STEPS = [
    # label, script, seconds afterwards
    ("two windows", "watch(window, 'FIRST'); await open('BASE', 120, 90); await open('ONE', 200, 150);", 1),
    ("ONE enters", "W('ONE').fullScreen = true;", 3),
    ("ONE leaves", "W('ONE').fullScreen = false;", 3),
    ("ONE enters", "W('ONE').fullScreen = true;", 2.5),
    ("A: leaves, hidden at the first event", "W('ONE').fullScreen = false; await heard(W('ONE'), 'sizemodechange'); hide(W('ONE'));", 3),
    ("A: hidden once more", "hide(W('ONE'));", 1),
    ("A: focus()", "W('ONE').focus();", 1.5),
    ("A: shown", "show(W('ONE'));", 1),
    ("A: hidden", "hide(W('ONE'));", 1),
    ("A: shown", "show(W('ONE'));", 1),
    ("ONE enters", "W('ONE').fullScreen = true;", 2.5),
    ("B: leaves, hidden again and again", "W('ONE').fullScreen = false; await heard(W('ONE'), 'sizemodechange'); for (let i = 0; i < 30; i++) { hide(W('ONE')); await sleep(100); }", 1),
    ("B: shown", "show(W('ONE'));", 1),
    ("ONE enters", "W('ONE').fullScreen = true;", 2.5),
    ("C: leaves, hidden after 1.5 s", "W('ONE').fullScreen = false; await sleep(1500); note('hide now'); hide(W('ONE'));", 2),
    ("C: focus()", "W('ONE').focus();", 1),
    ("C: shown", "show(W('ONE'));", 1),
    ("ONE enters", "W('ONE').fullScreen = true;", 2.5),
    ("D: hidden in full screen", "hide(W('ONE'));", 3),
    ("D: shown", "show(W('ONE'));", 3),
    ("D: leaves", "if (W('ONE').fullScreen) { W('ONE').fullScreen = false; }", 3),
    ("ONE enters", "W('ONE').fullScreen = true;", 2.5),
    ("E: a lock window", LOCK_WINDOW, 2),
    ("E: ONE leaves behind it", "W('ONE').fullScreen = false;", 3),
    ("E: hidden", "hide(W('ONE'));", 1),
    ("E: ONE comes back to full screen, the lock window closes", "show(W('ONE')); const over = heard(W('ONE'), 'sizemodechange'); W('ONE').fullScreen = true; W('ONE').focus(); await over; W('LOCK').close();", 3),
    ("E: focus()", "W('ONE').focus();", 1.5),
    ("F: BASE comes to the front", "W('BASE').focus();", 3),
    ("F: ONE leaves", "W('ONE').fullScreen = false;", 3),
    ("F: ONE enters behind BASE, focus at the first event", "W('BASE').focus(); await sleep(300); const over = heard(W('ONE'), 'sizemodechange'); W('ONE').fullScreen = true; await over; W('BASE').focus();", 3),
    ("F: focus() of BASE again", "W('BASE').focus();", 3),
    ("F: ONE and BASE leave, both hidden after a while", "W('ONE').fullScreen = false; await sleep(2000); hide(W('ONE')); hide(W('BASE'));", 2),
    ("F: both are back", "show(W('ONE')); show(W('BASE'));", 1),
    ("G: BASE minimized", "W('BASE').minimize();", 2),
    ("G: restored, hidden at the first event", "W('BASE').restore(); await heard(W('BASE'), 'sizemodechange'); hide(W('BASE'));", 2),
    ("G: shown and minimized", "show(W('BASE')); W('BASE').minimize();", 2),
    ("G: restored", "W('BASE').restore();", 2),
]


def say(*a):
    print(f"{time.time() - T0:7.2f}", *a, flush=True)


def picture(name, width=640):
    try:
        image = (ImageGrab.grab() if MAC else ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))).convert("RGB")
        image = image.resize((width, round(image.height * width / image.width)))
        data = io.BytesIO()
        image.save(data, "JPEG", quality=50)
        print(f"  PICTURE {name} {base64.b64encode(data.getvalue()).decode()}", flush=True)
    except Exception as e:  # noqa: BLE001
        say("no picture", e)


def windows(pid):
    """What is on the screen, the front one first"""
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
            m = smoke_test.Marionette(2828)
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


def full_screen(profile):
    p, m = connect(profile, "about:license")
    sampler = Sampler(p.pid)
    sampler.start()
    time.sleep(2)
    for i, (label, script, wait) in enumerate(STEPS):
        start = time.time()
        say(f"--- {label}")
        try:
            js(m, script)
        except Exception as e:  # noqa: BLE001
            say("FAILED:", str(e)[:600])
        time.sleep(wait)
        timeline(m, sampler, start)
        if ":" in label:
            picture(f"p{i:02d}")
    m.quit("eAttemptQuit")
    p.wait(30)


KEYS = """
  watch(window, 'FIRST');
  await ProfileLock.set("2739");
  ProfileLock.lock();
  await sleep(2500);
  const lock = Services.wm.getMostRecentWindow("profile:lock");
  watch(lock, "LOCK");
  for (const [name, win] of [["hidden", keeper], ["FIRST", window], ["LOCK", lock]]) {
    for (const type of ["command", "keydown", "keypress", "close"]) {
      for (const isCapture of [true, false]) {
        win.addEventListener(type, e => note(name, type, isCapture ? "capture" : "bubble", e.target?.id || e.target?.localName, e.key ?? "", e.metaKey ? "meta" : "", e.defaultPrevented ? "PREVENTED" : ""), isCapture);
      }
    }
  }
  probe.observer = { observe(subject, topic) { let c = ""; try { c = subject.QueryInterface(Ci.nsISupportsPRBool).data; } catch {} note("NOTIFICATION", topic, c); } };
  for (const topic of ["quit-application-requested", "quit-application-granted", "quit-application", "domwindowopened", "domwindowclosed"]) { Services.obs.addObserver(probe.observer, topic); }
  for (const id of ["menu_FileQuitItem", "menu_preferences", "aboutName", "macDockMenuNewWindow", "cmd_quitApplication"]) {
    note("in the hidden window:", id, !!keeper.document.getElementById(id), "in the browser window:", !!document.getElementById(id));
  }
  note("warnOnQuit", Services.prefs.getBoolPref("browser.warnOnQuit"), "shortcut", Services.prefs.getBoolPref("browser.warnOnQuitShortcut", null), "disabled", Services.prefs.getBoolPref("browser.quitShortcut.disabled", null));
"""


def keys(profile):
    """Keys of the application's menu at the lock window"""
    p, m = connect(profile, "about:license")
    sampler = Sampler(p.pid)
    sampler.start()
    time.sleep(2)

    def step(label, action, wait=2):
        start = time.time()
        say(f"--- {label}")
        try:
            action()
        except Exception as e:  # noqa: BLE001
            say("no answer:", str(e)[:200])
        time.sleep(wait)
        if p.poll() is not None:
            say("THE BROWSER ENDED WITH", p.poll())
            return
        timeline(m, sampler, start)
    step("locked", lambda: js(m, KEYS))
    if MAC:
        x, y, w, h = (0, 0, 0, 0)
        for text in windows(p.pid):
            x, y, w, h = map(int, text.split(" alpha")[0].split()[-4:])
            break
        step("a click", lambda: pyautogui.click(x + w // 2, y + h // 5))
        step("Cmd+,", lambda: pyautogui.hotkey("command", ","))
        step("Cmd+H", lambda: pyautogui.hotkey("command", "h"))
        step("a click in the Dock", lambda: subprocess.run(["open", "-a", PROGRAM[:PROGRAM.index(".app") + 4]], check=False), 3)
        step("Cmd+Q", lambda: pyautogui.hotkey("command", "q"), 8)
        picture("q1")
        if p.poll() is None:
            step("Cmd+Q, slowly", lambda: (pyautogui.keyDown("command"), time.sleep(0.2), pyautogui.press("q"), time.sleep(0.2), pyautogui.keyUp("command")), 8)
    if p.poll() is None:
        step("goQuitApplication() in the hidden window", lambda: js(m, "keeper.goQuitApplication({ metaKey: true });"), 6)
    if p.poll() is None:
        step("ProfileLock.quit()", lambda: js(m, "ProfileLock.quit();"), 6)
    if p.poll() is None:
        say("IT STILL RUNS")
        p.kill()


for part in (full_screen, keys):
    profile = tempfile.mkdtemp(prefix="probe-")
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
        for k, v in {"marionette.port": 2828, "remote.prefs.recommended": False, "datareporting.policy.dataSubmissionPolicyBypassNotification": True, "browser.shell.checkDefaultBrowser": False,
                     "browser.aboutwelcome.enabled": False, "app.normandy.enabled": False}.items():
            f.write(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n")
    try:
        part(profile)
    except Exception as e:  # noqa: BLE001
        say("FAILED:", type(e).__name__, str(e)[:900])
    subprocess.run(["pkill", "-f", profile], check=False)
    time.sleep(2)
