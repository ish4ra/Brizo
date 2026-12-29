"""The PIN lock in the running browser. Two checks:

  pin_lock        Somebody sets a PIN in Settings, locks the browser, tries wrong PINs, has to wait, opens it with
                  the right PIN, changes the PIN and turns the lock off, all with the keyboard. While the browser is
                  locked, its windows and menus do nothing but quit, and nothing opens, whatever other programs ask for.
                  feature_checks.py calls this one.
  locked_start    A profile with a PIN gets an address at the start and doesn't load it, or anything else. This start
                  has no screen, so nobody could enter a PIN, and it ends at once. Without the file of the lock, the
                  same start loads the address. smoke_test.py calls this one.

lock_screen_check.py looks at the screen, which the browser can't see itself. The tests in tests/lock/ go through
the rules for PINs one by one.
"""
import base64
import hashlib
import http.server
import json
import os
import re
import time

import check_tools

FILE = "pin-lock.json"
MIN_ROUNDS = 600_000  # what OWASP recommends for PBKDF2 with SHA-256
FREE_TRIES, FIRST_WAIT = 4, 30  # seconds, after the fifth wrong PIN
PIN, NEW_PIN, WRONG_PINS = "271828", "31415926", ("1111", "271829", "27182", "0000", "82818272")

TOOLS = """
  const {ProfileLock} = load(`${OWN}lock/ProfileLock.sys.mjs`);
  const {AppConstants} = load("resource://gre/modules/AppConstants.sys.mjs");
  const CTRL = AppConstants.platform == "macosx" ? "Meta" : "Control";
  const windowsOf = type => [...Services.wm.getEnumerator(type)];
  const lockWindow = () => windowsOf("profile:lock")[0];
  // Keys take the same way as those of a real keyboard: they go to the element with the focus.
  const press = (win, key, ...modifiers) => {
    const keyboard = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
    keyboard.beginInputTransactionForTests(win);
    const keys = [...modifiers, key].map(name => new KeyboardEvent("", {key: name}));
    keys.forEach(event => keyboard.keydown(event));
    keys.reverse().forEach(event => keyboard.keyup(event));
  };
  const type = (win, text) => [...text].forEach(key => press(win, key));
  const click = (win, element) => {
    const {x, y, width, height} = element.getBoundingClientRect();
    for (const name of ["mousedown", "mouseup"]) {
      const options = {button: 0, clickCount: 1, inputSource: MouseEvent.MOZ_SOURCE_MOUSE};
      win.synthesizeMouseEvent(name, x + width / 2, y + height / 2, options, {isDOMEventSynthesized: false});
    }
  };
  const deep = (root, selector) => [
    ...root.querySelectorAll(selector),
    ...[...root.querySelectorAll("*")].flatMap(e => (e.shadowRoot ? deep(e.shadowRoot, selector) : [])),
  ];
  // The parts of "PIN lock" in Settings that somebody can see now
  const settings = async () => {
    if (gBrowser.currentURI.spec != "about:preferences#privacy") {
      openTab("about:preferences#privacy");
    }
    const group = await until(() => page()?.querySelector('setting-group[groupid="pinLock"]'));
    const parts = () => deep(group, "moz-box-item, moz-button, moz-box-button, moz-select, moz-box-link")
      .filter(e => e.checkVisibility());
    await until(() => parts().length);
    return parts;
  };
  const pressSetting = async id => {
    const parts = await settings();
    const part = await until(() => parts().find(e => e.dataset.l10nId == id));
    part.scrollIntoView({block: "center", behavior: "instant"});
    part.click();
  };
  const dialog = () => [...page().querySelectorAll(".dialogFrame")].map(frame => frame.contentDocument)
    .find(doc => doc?.documentElement?.id == "pin-dialog"); // An empty document has no element yet.
  // Fill the fields of the dialog one after the other and press Enter. Returns what it says then, or null if it closes.
  const fill = async (...pins) => {
    const isReady = () => {
      const field = dialog()?.hasFocus() && dialog().activeElement;
      return field?.localName == "moz-input-password" && !field.disabled; // They are off while it checks a PIN.
    };
    await until(isReady);
    pins.forEach((pin, i) => {
      if (i) {
        press(window, "Tab");
      }
      type(window, pin);
    });
    press(window, "Enter");
    await until(() => !dialog() || isReady());
    return dialog()?.getElementById("message").dataset.l10nId ?? null;
  };
  const commands = () => ["key_lockProfile", "menu_lockProfile"].filter(id => document.getElementById(id));
"""

SET_PIN = """
  const [pin] = arguments;
  const before = {isSet: ProfileLock.isSet, commands: commands()};
  await pressSetting("pin-lock-set");
  // With one other digit at the end, and a letter, which is no digit at all
  const notTheSame = await fill(pin, `x${pin.slice(0, -1)}${(Number(pin.at(-1)) + 1) % 10}`);
  const wasSet = ProfileLock.isSet;
  press(window, "Backspace");
  const says = await fill(pin.at(-1));
  const parts = await settings();
  await until(() => parts().some(e => e.dataset.l10nId == "pin-lock-now"));
  return {before, notTheSame, wasSet, says, isSet: ProfileLock.isSet, commands: commands(), folder: PathUtils.profileDir,
          settings: parts().map(e => e.dataset.l10nId).filter(Boolean)};
"""

# Two windows, one of them with a website, and then the keys that lock the browser.
LOCK = """
  const [address] = arguments;
  openTab(address);
  await until(() => gBrowser.contentTitle == "Holiday plans");
  gURLBar.focus();
  const second = OpenBrowserWindow();
  await until(() => second.gBrowserInit?.delayedStartupFinished);
  window.focus();
  await until(() => Services.focus.activeWindow == window);
  press(window, "L", CTRL, "Shift");
  await until(() => lockWindow()?.document.hasFocus());
  const doc = lockWindow().document;
  await until(() => doc.getElementById("name").textContent);
  return {isLocked: ProfileLock.isLocked, windows: windowsOf(null).length, title: doc.title, focus: doc.activeElement.id,
          texts: words(doc.body)};
"""

# What somebody can try who sits at the computer, and what other programs ask for.
TRY = """
  const [address] = arguments;
  const browsers = windowsOf("navigator:browser");
  const state = () => [windowsOf(null).length, ...browsers.map(win => `${win.gBrowser.tabs.length} ${win.gURLBar.value} ${win.PanelUI.panel?.state}`)].join(", ");
  const before = state();
  const shortcuts = [["t", CTRL], ["n", CTRL], ["w", CTRL], ["l", CTRL], [",", CTRL], ["P", CTRL, "Shift"], ["T", CTRL, "Shift"],
                     ["I", CTRL, "Shift"], ["J", CTRL, "Shift"], ["F12"], ["F6"], ["F1"], ["x"], ["Enter"]];
  for (const win of [...browsers, lockWindow()]) {
    for (const [key, ...modifiers] of shortcuts) {
      press(win, key, ...modifiers);
    }
  }
  for (const win of browsers) {
    for (const id of ["new-tab-button", "tabs-newtab-button", "PanelUI-menu-button", "urlbar"]) {
      const element = win.document.getElementById(id);
      if (element?.checkVisibility()) {
        click(win, element);
      }
    }
  }
  // On macOS, the menus of the program and of its icon in the Dock belong to a window that is never on the screen.
  const items = browsers.map(win => [win, ["menu_newNavigatorTab", "menu_newNavigator", "menu_openAddons", "aboutName"]]);
  if (Services.appShell.hasHiddenWindow) {
    const ids = ["menu_settings", "aboutName", "menu_newNavigator", "macDockMenuNewWindow", "macDockMenuNewPrivateWindow"];
    items.push([Services.appShell.hiddenDOMWindow, ids]);
  }
  for (const [win, ids] of items) {
    ids.forEach(id => win.document.getElementById(id).doCommand());
  }
  // Only "Quit" works. macOS can take it from the menu of any window.
  let quits = 0;
  const refuse = subject => {
    subject.QueryInterface(Ci.nsISupportsPRBool).data = true;
    quits++;
  };
  Services.obs.addObserver(refuse, "quit-application-requested");
  items.forEach(([win]) => win.document.getElementById("menu_FileQuitItem").doCommand());
  const quitsByMenu = quits;
  press(lockWindow(), "Q", CTRL, ...(AppConstants.platform == "win" ? ["Shift"] : []));
  Services.obs.removeObserver(refuse, "quit-application-requested");
  // Another program opens a link, somebody starts the browser once more, and an extension opens a window.
  const run = (...words) => {
    // The browser does the same with a command line. Scripts can't call that part of it.
    const line = Cu.createCommandLine(words, null, Ci.nsICommandLine.STATE_REMOTE_AUTO);
    for (const {data} of [...Services.catMan.enumerateCategory("command-line-handler")]) {
      const contract = Services.catMan.getCategoryEntry("command-line-handler", data);
      Cc[contract].getService(Ci.nsICommandLineHandler).handle(line);
    }
  };
  run("-url", address);
  run("-profiles-updated", "-url", address); // Alone, the first word may pass.
  run();
  await sleep(1500);
  const after = state();
  const third = OpenBrowserWindow();
  await until(() => third.document.readyState == "complete" && !third.document.isInitialDocument);
  await until(() => lockWindow().document.hasFocus());
  const opacity = [...browsers, third].map(win => win.getComputedStyle(win.document.documentElement).opacity);
  const front = Services.focus.activeWindow == lockWindow();
  third.close();
  return {before, after, opacity, front, quitsByMenu, quitsByKey: quits - quitsByMenu, menus: items.length,
          tools: windowsOf("devtools:toolbox").length + windowsOf("devtools:webconsole").length};
"""

# Wrong PINs, until somebody has to wait. Then the right one doesn't help either.
WRONG = """
  const [wrong, right] = arguments;
  const doc = lockWindow().document;
  const field = doc.getElementById("pin");
  const answers = [];
  for (const pin of wrong) {
    type(lockWindow(), pin);
    press(lockWindow(), "Enter");
    await until(() => !field.value && doc.getElementById("message").dataset.l10nId);
    await until(() => !doc.getElementById("form").classList.contains("busy"));
    answers.push([doc.getElementById("message").dataset.l10nId, ProfileLock.triesLeft, ProfileLock.secondsLeft]);
  }
  const isOff = field.disabled;
  const isRight = await ProfileLock.unlock(right);
  const says = await until(() => words(doc.getElementById("message")));
  return {answers, isOff, isRight, isLocked: ProfileLock.isLocked, says};
"""

UNLOCK = """
  const [pin] = arguments;
  const doc = lockWindow().document;
  await until(() => !ProfileLock.secondsLeft && !doc.getElementById("pin").disabled, 40);
  type(lockWindow(), pin);
  press(lockWindow(), "Enter");
  await until(() => !ProfileLock.isLocked && !lockWindow());
  const browsers = windowsOf("navigator:browser");
  const titles = () => browsers.flatMap(win => win.gBrowser.browsers.map(browser => browser.contentTitle)).filter(Boolean);
  await until(() => titles().includes("A link"));
  const opacity = browsers.map(win => win.getComputedStyle(win.document.documentElement).opacity);
  browsers.filter(win => win != window).forEach(win => win.close());
  window.focus();
  const count = gBrowser.tabs.length;
  press(window, "t", CTRL);
  await until(() => gBrowser.tabs.length > count);
  return {isLocked: ProfileLock.isLocked, titles: titles(), opacity, keysWork: gBrowser.tabs.length == count + 1,
          address: gURLBar.value};
"""

CHANGE_AND_REMOVE = """
  const [pin, newPin, wrong] = arguments;
  await pressSetting("pin-lock-change");
  const answers = [await fill(wrong, newPin, newPin), await fill(pin)];
  await pressSetting("pin-lock-remove");
  answers.push(await fill(pin));
  const isStillSet = ProfileLock.isSet;
  answers.push(await fill(newPin));
  await ProfileLock.lock(); // does nothing without a PIN
  const parts = await settings();
  await until(() => parts().some(e => e.dataset.l10nId == "pin-lock-set"));
  return {answers, isStillSet, isSet: ProfileLock.isSet, isLocked: ProfileLock.isLocked, commands: commands(),
          file: await IOUtils.exists(PathUtils.join(PathUtils.profileDir, "pin-lock.json")),
          settings: parts().map(e => e.dataset.l10nId).filter(Boolean)};
"""


def script(body):
    return check_tools.script(TOOLS + body)


class Website(check_tools.Server):
    """Answers with one of two pages, and remembers what the browser has asked for."""
    PAGES = {"/": "Holiday plans", "/link": "A link"}

    def __init__(self):
        super().__init__(Page)
        self.asked = []


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        title = Website.PAGES.get(self.path)
        if title:
            self.server.asked.append(self.path)
        data = f"<!doctype html><title>{title}</title><h1>{title}</h1>".encode()
        self.send_response(200 if title else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def problems_in_file(text, pin):
    """The file must not say the PIN, and must be slow to try out. This computes the same with another program."""
    record = json.loads(text)
    salt, wanted = (base64.b64decode(record[name]) for name in ("salt", "hash"))
    problems = []
    if pin in text:
        problems.append("the PIN is in the file")
    if record["method"] != "PBKDF2-SHA-256" or record["rounds"] < MIN_ROUNDS or len(salt) < 16:
        problems.append(f"it is easy to try out PINs: {record['method']}, {record['rounds']} rounds, {len(salt)} bytes of salt")
    elif hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, record["rounds"]) != wanted:
        problems.append("the file doesn't fit the PIN")
    if set(record) != {"version", "method", "rounds", "salt", "hash", "failures"}:
        problems.append(f"the file says more than it should: {sorted(record)}")
    return problems


def pin_lock(m, shoot):
    problems = []

    def expect(what, found, wanted):
        if found != wanted:
            problems.append(f"{what}: {found}, not {wanted}")

    with Website() as site:
        done = m.chrome_js(script(SET_PIN), [PIN])
        shoot("pin-lock-settings")
        expect("before", done["before"], {"isSet": False, "commands": []})
        expect("two different PINs", (done["notTheSame"], done["wasSet"]), ("pin-dialog-different", False))
        expect("commands with a PIN", done["commands"], ["key_lockProfile", "menu_lockProfile"])
        for name in ("pin-lock-now", "pin-lock-change", "pin-lock-remove", "pin-lock-idle", "pin-lock-forgot"):
            if name not in done["settings"]:
                problems.append(f"Settings do not have {name}: {done['settings']}")
        if not done["isSet"]:
            return problems + [f"no PIN was set: {done['says']}"], ""
        with open(os.path.join(done["folder"], FILE), encoding="utf-8") as f:
            text = f.read()
        problems += problems_in_file(text, PIN)

        locked = m.chrome_js(script(LOCK), [f"{site.address}/"])
        expect("locked with the keyboard", (locked["isLocked"], locked["windows"], locked["focus"]), (True, 3, "pin"))
        if "Holiday plans" in locked["title"] + locked["texts"]:
            problems.append(f"the lock window tells what is open: {locked}")

        tried = m.chrome_js(script(TRY), [f"{site.address}/link"])
        expect("the browser after keys, clicks, menus and links", tried["after"], tried["before"])
        expect("what can be seen of the windows behind the lock", set(tried["opacity"]), {"0"})
        expect("the lock window is in front", tried["front"], True)
        expect("windows with developer tools", tried["tools"], 0)
        expect("menus in which Quit works", tried["quitsByMenu"], tried["menus"])
        expect("times that the lock window has understood the shortcut for Quit", tried["quitsByKey"], 1)
        expect("pages that were loaded meanwhile", site.asked, ["/"])

        wrong = m.chrome_js(script(WRONG), [list(WRONG_PINS), PIN])
        expect("answers to wrong PINs", [answer[:2] for answer in wrong["answers"]],
               [["lock-wrong", tries] for tries in range(FREE_TRIES, 0, -1)] + [["lock-wait", 0]])
        if not FIRST_WAIT - 3 <= wrong["answers"][-1][2] <= FIRST_WAIT or any(answer[2] for answer in wrong["answers"][:-1]):
            problems.append(f"the time to wait: {wrong['answers']}")
        if not re.search(r"\b0:\d\d\b", wrong["says"]):
            problems.append(f"the lock window doesn't say how long somebody has to wait: {wrong['says']!r}")
        expect("the right PIN while somebody has to wait", (wrong["isRight"], wrong["isLocked"], wrong["isOff"]), (False, True, True))
        if not wrong["isLocked"]:
            return problems, ""

        opened = m.chrome_js(script(UNLOCK), [PIN])
        expect("after the right PIN", (opened["isLocked"], set(opened["opacity"]), opened["keysWork"]), (False, {"1"}, True))
        expect("tabs after the right PIN", sorted(set(opened["titles"]) & {"Holiday plans", "A link"}), ["A link", "Holiday plans"])

        end = m.chrome_js(script(CHANGE_AND_REMOVE), [PIN, NEW_PIN, WRONG_PINS[0]])
        expect("a wrong PIN and the right one, to change it and to turn it off", (end["answers"], end["isStillSet"]),
               (["lock-wrong", None, "lock-wrong", None], True))
        expect("after turning it off", (end["isSet"], end["isLocked"], end["commands"], end["file"]), (False, False, [], False))
        expect("Settings without a PIN", "pin-lock-set" in end["settings"], True)
    return problems, (f"{json.loads(text)['rounds']} rounds of PBKDF2; behind the lock: {tried['before']}; "
                      f"{len(WRONG_PINS)} wrong PINs: \"{wrong['says']}\"; then opened, changed, turned off")


# ----------------------------------------------------------------------------------- the start with a PIN

def write_lock(profile, pin):
    salt, rounds = os.urandom(16), MIN_ROUNDS
    encoded = {name: base64.b64encode(data).decode()
               for name, data in (("salt", salt), ("hash", hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, rounds)))}
    with open(os.path.join(profile, FILE), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "method": "PBKDF2-SHA-256", "rounds": rounds, **encoded, "failures": 0}, f)


def locked_start(start, profile, seconds=60):
    """`start(name, address)` starts smoke_test.py's Browser with this profile, and an address to open."""
    problems = []

    def toolbars():
        path = os.path.join(profile, "prefs.js")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [line for line in f if "browser.uiCustomization.state" in line]

    def try_it(name):
        with Website() as site:
            browser = start(name, f"{site.address}/link")
            try:
                end = time.time() + seconds
                while time.time() < end and not browser.ended() and not site.asked:
                    time.sleep(0.2)
                return browser.process.poll(), site.asked
            finally:
                browser.stop()

    write_lock(profile, PIN)
    before = toolbars()
    code, asked = try_it("locked-start")
    if code != 1 or asked:
        problems.append(f"with a PIN, the browser ended with {code} and loaded {asked}")
    if toolbars() != before:
        problems.append(f"the locked start changed the toolbars from {before} to {toolbars()}")
    os.remove(os.path.join(profile, FILE))
    code, asked = try_it("unlocked-start")
    if asked != ["/link"]:
        problems.append(f"without the file of the lock, the browser ended with {code} and loaded {asked}")
    return problems, "with a PIN, the browser ended at once and loaded nothing; without the file of the lock, it loaded the address"
