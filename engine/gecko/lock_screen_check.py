#!/usr/bin/env python3
"""What the screen shows of a browser with a PIN, on Linux, macOS and Windows.

    lock_screen_check.py [--composed] <path-to-browser-program> <out-dir>

lock_checks.py uses the lock from inside the browser. But the browser can't tell which of its windows are on the
screen: for a hidden one, it says the same as for any other. So this asks the system:
  * While the browser is locked, the lock window is the only one, also after somebody has tried to bring the others
    to the front. With the right PIN, all of them are back in their places and on their desktops, minimized, large or
    in full screen as before, and the same one is in front.
  * After a start with a PIN, no other window appears, not even for a moment. Closing the lock window ends the browser.

--composed: the browser comes from compose.sh. The check needs a screen. On Linux, Xvfb is enough, with a window
manager and wmctrl. With Pillow it also keeps pictures. Exit status 1 if something else could be seen.
"""
import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import lock_checks
import smoke_test

SYSTEM = smoke_test.SYSTEM
START = 90  # seconds that the first window may take
LOCKED_START = 6  # seconds in which other windows would have appeared
# macOS itself changes the height of a large window by two pixels, and calls the same one maximized or normal.
NEAR = 4 if SYSTEM == "macos" else 0  # pixels

TOOLS = """
  const describe = win => ({
    title: win.gBrowser.contentTitle,
    state: ["", "maximized", "minimized", "normal", "full screen"][win.windowState],
    // A minimized window has no place on the screen.
    place: win.windowState == win.STATE_MINIMIZED ? [] : [win.screenX, win.screenY, win.outerWidth, win.outerHeight],
    hasFilm: !!win.document.fullscreenElement, // a page fills the screen, and not only the window
    desktop: win.getWorkspaceID(),
    isInFront: win == Services.focus.activeWindow,
  });
  const state = () => windowsOf("navigator:browser").map(describe).sort((a, b) => a.title.localeCompare(b.title));
"""

# A normal window, a minimized one, a large one, and one in full screen, all with something that nobody should see.
# On Linux, the large one is on another desktop. For macOS and Windows, that would need somebody who makes a second one.
OPEN = """
  const [pin] = arguments;
  await ProfileLock.set(pin);
  window.moveTo(120, 90);
  window.resizeTo(900, 600);
  const open = async (address, change) => {
    const win = OpenBrowserWindow();
    await until(() => win.gBrowserInit?.delayedStartupFinished);
    win.gBrowser.selectedTab = win.gBrowser.addTrustedTab(address);
    win.moveTo(220, 160);
    win.resizeTo(760, 520);
    await sleep(700);
    change(win);
    await sleep(1500);
  };
  await open("about:mozilla", win => win.minimize());
  await open("about:buildconfig", win => {
    win.maximize();
    if (AppConstants.platform == "linux") {
      win.moveToWorkspace("1");
    }
  });
  await open("about:robots", win => (win.fullScreen = true)); // on macOS, in a space of its own
  await sleep(1000);
  return state();
"""

# The normal window comes to the front, and on macOS its space as well.
CHANGE_FRONT = "window.focus(); await sleep(2500); return state();"

# A page of this window fills the screen, like a video. On Linux, the lock ends that, so the window is as it was before.
FILM = """
  gBrowser.selectedTab = gBrowser.addTrustedTab("data:text/html,<title>Film</title>");
  await until(() => gBrowser.contentTitle == "Film");
  await sleep(500);
  const before = state();
  const start = "content.document.notifyUserGestureActivation(); content.document.documentElement.requestFullscreen();";
  gBrowser.selectedBrowser.messageManager.loadFrameScript(`data:,${encodeURIComponent(start)}`, false);
  if (!(await until(() => document.fullscreenElement && window.fullScreen))) {
    throw new Error("the page doesn't fill the screen");
  }
  await sleep(2500);
  return AppConstants.platform == "linux" ? before : state();
"""

LOCK = "await ProfileLock.lock(); await sleep(1500); return ProfileLock.isLocked;"

BRING_BACK = """
  for (const win of windowsOf("navigator:browser")) {
    win.focus();
    if (win.windowState == win.STATE_MINIMIZED) {
      win.restore();
    }
    await sleep(500);
  }
  await sleep(1000);
"""

UNLOCK = """
  const isRight = await ProfileLock.unlock(arguments[0]);
  await until(() => !lockWindow());
  await sleep(AppConstants.platform == "macosx" ? 4000 : 1500);
  return isRight && state();
"""


def script(body):
    return lock_checks.script(TOOLS + body)


def is_as_before(now, before):
    """For one window"""
    is_near = [abs(a - b) <= NEAR for a, b in zip(now["place"], before["place"])]
    states = {now["state"], before["state"]}
    return (all(now[name] == before[name] for name in ("title", "hasFilm", "desktop", "isInFront"))
            and (len(states) == 1 or (NEAR and states == {"maximized", "normal"}))
            and len(now["place"]) == len(before["place"]) and all(is_near))


# --------------------------------------------------------------------------------- what is on the screen
# Each returns [(number, title)] of the windows that somebody can see. macOS may keep the titles for itself. It only
# tells about the space that it shows, so this is also how the check knows whether that is the right one.

def titles(windows):
    """Without the windows that macOS adds to one in full screen. They have no title."""
    return sorted(title for _, title in windows if title)


def windows_on_linux(_pid):
    found = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True, check=False).stdout  # number desktop computer title
    return [(line.split()[0], " ".join(line.split()[3:])) for line in found.splitlines()]


def windows_on_macos(pid):
    code = f"""
      ObjC.import("CoreGraphics");
      const options = $.kCGWindowListOptionOnScreenOnly | $.kCGWindowListExcludeDesktopElements;
      const all = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(options, $.kCGNullWindowID)));
      JSON.stringify(all.filter(w => w.kCGWindowOwnerPID == {pid} && w.kCGWindowLayer == 0)
        .map(w => [w.kCGWindowNumber, w.kCGWindowName || ""]));"""
    found = subprocess.run(["osascript", "-l", "JavaScript", "-e", code], capture_output=True, text=True, check=True).stdout
    return [tuple(window) for window in json.loads(found)]


def windows_on_windows(_pid):
    from ctypes import wintypes
    user32, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window, _):
        kind, title = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(200)
        user32.GetClassNameW(window, kind, 100)
        if kind.value.startswith("Mozilla") and user32.IsWindowVisible(window):
            user32.GetWindowTextW(window, title, 200)
            found.append((window, title.value))
        return True
    user32.EnumWindows(look, 0)
    return found


visible = {"linux": windows_on_linux, "macos": windows_on_macos, "windows": windows_on_windows}[SYSTEM]


def close(window, pid):
    """The way that a person closes it."""
    if SYSTEM == "linux":
        subprocess.run(["wmctrl", "-i", "-c", window], check=True)
    elif SYSTEM == "macos":
        # The button in its corner needs a permission that scripts don't have. This is "Quit" in the Dock.
        subprocess.run(["osascript", "-l", "JavaScript", "-e", f"""
          ObjC.import("AppKit"); $.NSRunningApplication.runningApplicationWithProcessIdentifier({pid}).terminate"""], check=True)
    else:
        ctypes.windll.user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE


# ------------------------------------------------------------------------------------------- the check

class Screen:
    def __init__(self, program, out):
        self.program, self.out, self.problems = program, out, []
        self.profile = tempfile.mkdtemp(prefix="brizo-lock-")
        with open(os.path.join(self.profile, "user.js"), "w", encoding="utf-8") as f:
            # Without the settings for automation. With them, windows only pretend to come to the front.
            f.write('user_pref("remote.prefs.recommended", false);\nuser_pref("browser.shell.checkDefaultBrowser", false);\n')

    def start(self, name, *args):
        # On Windows, the program that starts here would otherwise end before the browser does.
        wait = ["--wait-for-browser"] if SYSTEM == "windows" else []
        return smoke_test.Browser(self.program, [*wait, "--no-remote", "--profile", self.profile, *args],
                                  os.path.join(self.out, f"{name}.log"), smoke_test.automation_env(os.environ), headless=False)

    def picture(self, name):
        try:
            from PIL import ImageGrab
            image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"]) if SYSTEM == "linux" else ImageGrab.grab()
            image.convert("RGB").save(os.path.join(self.out, f"{name}.png"))
        except Exception as e:  # noqa: BLE001
            print(f"no picture of {name}: {type(e).__name__}: {e}")

    def expect_one(self, when, windows):
        print(f"{when}: {windows}", flush=True)
        if len(windows) != 1:
            self.problems.append(f"{when}, {len(windows)} windows can be seen: {windows}")

    def session(self):
        browser = self.start("lock-session", "--marionette", "about:license")
        try:
            if not smoke_test.wait_for(lambda: not smoke_test.port_is_free(smoke_test.MARIONETTE_PORT), 120, browser):
                raise TimeoutError("Marionette did not come up")
            m = smoke_test.Marionette(smoke_test.MARIONETTE_PORT)
            m.cmd("WebDriver:NewSession", {"capabilities": {}})
            m.cmd("Marionette:SetContext", {"value": "chrome"})
            m.allow(60)
            for name, change in (("full-screen", OPEN), ("window", CHANGE_FRONT), ("film", FILM)):  # what is in front
                self.lock(m, browser, name, m.chrome_js(script(change), [lock_checks.PIN]))
            m.quit("eAttemptQuit")
        finally:
            browser.stop(wait=30)

    def lock(self, m, browser, name, before):
        seen = visible(browser.pid)
        print(f"{name}: {seen}, {before}", flush=True)
        if not seen:
            self.problems.append("this check can't see the windows of the browser")
        self.picture(f"lock-{name}-1-before")
        m.chrome_js(script(LOCK))
        self.picture(f"lock-{name}-2-locked")
        self.expect_one("locked", visible(browser.pid))
        m.chrome_js(script(BRING_BACK))
        self.picture(f"lock-{name}-3-brought-back")
        self.expect_one("after focus() and restore()", visible(browser.pid))
        after = m.chrome_js(script(UNLOCK), [lock_checks.PIN])
        now = visible(browser.pid)
        print(f"unlocked: {now}, {after}", flush=True)
        self.picture(f"lock-{name}-4-unlocked")
        if titles(now) != titles(seen):
            self.problems.append(f"the screen shows {titles(now)}, not {titles(seen)} as before")
        if not after or len(after) != len(before) or not all(map(is_as_before, after, before)):
            self.problems.append(f"the windows are not as before: {after}, not {before}")

    def locked_start(self):
        browser = self.start("lock-start")
        try:
            states, first = [], None
            end = time.time() + START
            while time.time() < (first + LOCKED_START if first else end) and not browser.ended():
                windows = visible(browser.pid)
                if windows and (not states or states[-1] != windows):
                    states.append(windows)
                    first = first or time.time()
                time.sleep(0.05)
            self.picture("lock-start")
            print(f"a start with a PIN: {states}", flush=True)
            if not states:
                self.problems.append("a start with a PIN shows no window")
                return
            numbers = {number for windows in states for number, _ in windows}
            if len(numbers) != 1:
                self.problems.append(f"a start with a PIN shows more than the lock window: {states}")
            close(states[-1][-1][0], browser.pid)
            smoke_test.wait_for(browser.ended, 30)
            print(f"after closing it, the browser ended with {browser.process.poll()}", flush=True)
            if browser.process.poll() != 0:
                self.problems.append(f"closing the lock window: {browser.process.poll()}, {visible(browser.pid)}")
        finally:
            browser.stop()

    def run(self):
        try:
            for part in (self.session, self.locked_start):
                try:
                    part()
                except Exception as e:  # noqa: BLE001
                    self.problems.append(f"{part.__name__}: {type(e).__name__}: {e}")
        finally:
            shutil.rmtree(self.profile, ignore_errors=True)
        for problem in self.problems:
            print(f"::error::PIN lock: {problem}")
        return 1 if self.problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(usage="lock_screen_check.py [--composed] <path-to-browser-program> <out-dir>")
    parser.add_argument("--composed", action="store_true")
    parser.add_argument("program")
    parser.add_argument("out")
    options = parser.parse_args(argv)
    os.makedirs(options.out, exist_ok=True)
    program = os.path.abspath(options.program)
    if options.composed:
        smoke_test.use_composed(program)
    return Screen(program, options.out).run()


if __name__ == "__main__":
    sys.exit(main())
