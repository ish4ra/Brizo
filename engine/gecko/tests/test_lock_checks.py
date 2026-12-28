"""What lock_checks.py and lock_screen_check.py think about the answers of a browser. Here, the browser is only played.
The scripts themselves run in a real one (smoke_test.py). tests/lock/ has the tests for the rules of the lock."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
import urllib.request

import mock_firefox  # noqa: F401  (it says where the build scripts are)
import lock_checks as checks
import lock_screen_check as screen

SCRIPTS = ("SET_PIN", "LOCK", "TRY", "WRONG", "UNLOCK", "CHANGE_AND_REMOVE")
SETTINGS = ["pin-lock-on", "pin-lock-now", "pin-lock-change", "pin-lock-remove", "pin-lock-idle", "pin-lock-forgot"]
COMMANDS = ["key_lockProfile", "menu_lockProfile"]


class Browser:
    """Does what the lock should do, except for `changes`: {name of the script: changes of its answer}."""

    def __init__(self, folder, **changes):
        self.folder, self.changes = folder, changes

    def chrome_js(self, script, args=()):
        [name] = [name for name in SCRIPTS if checks.script(getattr(checks, name)) == script]
        return {**getattr(self, name.lower())(*args), **self.changes.get(name.lower(), {})}

    def set_pin(self, pin):
        checks.write_lock(self.folder, pin)
        return {"before": {"isSet": False, "commands": []}, "notTheSame": "pin-dialog-different", "wasSet": False, "says": None,
                "isSet": True, "commands": COMMANDS, "folder": self.folder, "settings": SETTINGS}

    def lock(self, address):
        urllib.request.urlopen(address, timeout=10).close()
        return {"isLocked": True, "windows": 3, "title": "Brizo", "focus": "pin", "texts": "Default profile Enter your PIN"}

    def try_(self, address):
        if self.changes.get("opens_links"):
            urllib.request.urlopen(address, timeout=10).close()
        return {"before": "3, 3 closed", "after": "3, 3 closed", "opacity": ["0", "0", "0"], "front": True, "tools": 0,
                "quitsByMenu": 2, "quitsByKey": 1, "menus": 2}

    def wrong(self, pins, _right):
        answers = [["lock-wrong", 4 - i, 0] for i in range(len(pins) - 1)] + [["lock-wait", 0, 30]]
        return {"answers": answers, "isOff": True, "isRight": False, "isLocked": True, "says": "Too many wrong PINs: 0:29."}

    def unlock(self, _pin):
        return {"isLocked": False, "titles": ["Settings", "Holiday plans", "A link", "New Tab"], "opacity": ["1", "1"],
                "keysWork": True, "address": ""}

    def change_and_remove(self, _pin, _new_pin, _wrong):
        return {"answers": ["lock-wrong", None, "lock-wrong", None], "isStillSet": True, "isSet": False, "isLocked": False,
                "commands": [], "file": False, "settings": ["pin-lock-none", "pin-lock-set", "pin-lock-forgot"]}

    def __getattr__(self, name):
        return self.try_ if name == "try" else super().__getattribute__(name)


class PinLock(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        fewer = unittest.mock.patch.object(checks, "MIN_ROUNDS", 1000)  # so that the tests are quick
        fewer.start()
        self.addCleanup(fewer.stop)

    def problems(self, **changes):
        return checks.pin_lock(Browser(self.folder, **changes), lambda _: None)[0]

    def test_everything_right(self):
        self.assertEqual(self.problems(), [])

    def test_every_answer_counts(self):
        wrong = Browser(self.folder).wrong(checks.WRONG_PINS, "")["answers"]
        for name, changes in {
            "set_pin": [{"before": {"isSet": True, "commands": []}}, {"notTheSame": None}, {"wasSet": True}, {"commands": []},
                        {"settings": SETTINGS[:-1]}],
            "lock": [{"isLocked": False}, {"windows": 2}, {"focus": ""}, {"title": "Holiday plans — Brizo"}, {"texts": "Holiday plans"}],
            "try": [{"after": "3, 4 closed"}, {"opacity": ["0", "1", "0"]}, {"front": False}, {"tools": 1}, {"quitsByMenu": 1},
                    {"quitsByKey": 0}],
            "wrong": [{"answers": wrong[:-1]}, {"answers": [*wrong[:-1], ["lock-wait", 0, 5]]}, {"isRight": True}, {"isLocked": False},
                      {"isOff": False}, {"says": ""}, {"says": "Too many wrong PINs."}],
            "unlock": [{"isLocked": True}, {"opacity": ["1", "0"]}, {"keysWork": False}, {"titles": ["Holiday plans"]}, {"titles": ["A link"]}],
            "change_and_remove": [{"answers": [None, None, None, None]}, {"isStillSet": False}, {"isSet": True}, {"isLocked": True},
                                  {"commands": COMMANDS}, {"file": True}, {"settings": SETTINGS}],
        }.items():
            for change in changes:
                self.assertGreater(len(self.problems(**{name: change})), 0, (name, change))

    def test_a_link_that_opens_behind_the_lock(self):
        [problem] = self.problems(opens_links=True)
        self.assertIn("'/link'", problem)

    def test_without_a_pin_there_is_nothing_more_to_try(self):
        self.assertEqual(self.problems(set_pin={"isSet": False, "says": "pin-dialog-failed"}), ["no PIN was set: pin-dialog-failed"])

    def test_a_lock_that_opens_too_early_ends_the_check(self):
        """There is no lock window any more, in which the check could enter the next PIN."""
        self.assertEqual(len(self.problems(wrong={"isRight": True, "isLocked": False}, unlock={"isLocked": True})), 1)

    def test_what_the_file_may_say(self):
        checks.write_lock(self.folder, checks.PIN)
        with open(os.path.join(self.folder, checks.FILE), encoding="utf-8") as f:
            record = json.load(f)
        judge = lambda pin=checks.PIN, **changes: len(checks.problems_in_file(json.dumps({**record, **changes}), pin))  # noqa: E731
        self.assertEqual(judge(), 0)
        self.assertEqual(judge("2718"), 1, "another PIN")
        for change in ({"rounds": 999}, {"method": "SHA-256"}, {"salt": "AAAA"}, {"hash": record["salt"]}, {"digits": 6}):
            self.assertEqual(judge(**change), 1, change)
        self.assertEqual(judge(hint=checks.PIN), 2, "it is there, and nothing else should be either")

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_browser_understands_the_file_of_this_check(self):
        """Python and the browser have the same rules, or the start with a PIN would only try a damaged file."""
        with unittest.mock.patch.object(checks, "MIN_ROUNDS", 600_000):
            checks.write_lock(self.folder, "0815")
        rules = os.path.join(os.path.dirname(checks.__file__), "additions", "lock", "PinCode.sys.mjs")
        code = f"""
          import {{ readFileSync }} from "node:fs";
          import {{ pathToFileURL }} from "node:url";
          const {{ parseRecord, matches }} = await import(pathToFileURL({json.dumps(rules)}));
          const record = parseRecord(readFileSync({json.dumps(os.path.join(self.folder, checks.FILE))}, "utf8"));
          console.log(await matches(record, "0815"), await matches(record, "0816"));"""
        run = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, encoding="utf-8")
        self.assertEqual(run.stdout.strip(), "true false", run.stderr)


class Start:
    """Stands in for smoke_test.py's Browser at a start with an address."""

    def __init__(self, address, code):
        """`address`: a page that this browser loads, or None."""
        if address:
            urllib.request.urlopen(address, timeout=10).close()
        self.process, self.code, self.stopped = self, code, False

    def poll(self):
        return self.code

    def ended(self):
        return self.code is not None

    def stop(self):
        self.stopped = True


class LockedStart(unittest.TestCase):
    def setUp(self):
        self.profile = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.profile)
        self.starts = []

    def save(self, *buttons):
        state = json.dumps(json.dumps({"placements": {"nav-bar": buttons}}))
        with open(os.path.join(self.profile, "prefs.js"), "w", encoding="utf-8") as f:
            f.write(f'user_pref("app.version", "1");\nuser_pref("browser.uiCustomization.state", {state});\n')

    def problems(self, code=1, loads=False, loads_later=True, buttons=("back-button", "urlbar-container")):
        self.save("back-button", "urlbar-container")

        def start(name, address):
            has_pin = os.path.exists(os.path.join(self.profile, checks.FILE))
            self.starts.append((name, has_pin))
            if has_pin:
                self.save(*buttons)
                return Start(address if loads else None, code)
            return Start(address if loads_later else None, None)
        return checks.locked_start(start, self.profile, seconds=0.5)[0]

    def test_with_and_without_the_file(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.starts, [("locked-start", True), ("unlocked-start", False)])

    def test_a_browser_that_opens(self):
        for change in ({"code": 0}, {"code": None}, {"loads": True}, {"code": None, "loads": True}, {"buttons": ["back-button"]}):
            self.assertEqual(len(self.problems(**change)), 1, change)

    def test_a_browser_that_never_loads_anything_proves_nothing(self):
        self.assertEqual(len(self.problems(loads_later=False)), 1)


class OnTheScreen(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.out)

    OPEN, LOCKED = [(1, "a"), (2, "b")], [(3, "lock")]
    RIGHT = [OPEN, LOCKED, LOCKED, OPEN]  # what the system says while it is open, locked, brought back and unlocked
    LARGE = {"title": "a", "state": "maximized", "place": [0, 25, 1400, 830], "hasFilm": False, "desktop": "1", "isInFront": True}
    SMALL = {"title": "b", "state": "minimized", "place": [], "hasFilm": False, "desktop": "1", "isInFront": False}
    PLACES = [LARGE, SMALL]

    def run_check(self, session=RIGHT * 3, start=None, code=0, after=(PLACES,) * 3):
        """`session`: for a window in full screen in front, for another one, and for a film. `after`: what the browser says
        about its windows after each of them. `start`: one state after the other of the screen."""
        browser = unittest.mock.Mock(pid=1)
        ended = {"it": False}
        browser.ended.side_effect = lambda: ended["it"]
        browser.process.poll.side_effect = lambda: code if ended["it"] else None
        seen, after = iter(session), iter(after)
        states = iter(start or [[], self.LOCKED])
        last = {"windows": []}

        def visible(_pid):
            if m.quit.called:
                last["windows"] = next(states, last["windows"])
                return last["windows"]
            return next(seen)
        m = unittest.mock.Mock()
        answers = {screen.script(body): lambda: self.PLACES for body in (screen.OPEN, screen.CHANGE_FRONT, screen.FILM)}
        answers[screen.script(screen.UNLOCK)] = lambda: next(after)
        m.chrome_js.side_effect = lambda script, args=(): answers.get(script, lambda: None)()
        close = unittest.mock.Mock(side_effect=lambda *_: ended.update(it=True))
        with unittest.mock.patch.multiple(screen, visible=visible, close=close, START=1, LOCKED_START=0.2), \
                unittest.mock.patch.multiple(screen.smoke_test, Browser=lambda *_, **__: browser, Marionette=lambda _: m,
                                             port_is_free=lambda _: False), \
                unittest.mock.patch.object(screen.Screen, "picture"), contextlib.redirect_stdout(io.StringIO()) as said:
            result = screen.main(["/x/brizo", self.out])
        return result, [line for line in said.getvalue().splitlines() if line.startswith("::error")], close.call_args

    def test_only_the_lock_window(self):
        self.assertEqual(self.run_check(), (0, [], unittest.mock.call(3, 1)))

    def test_macos_adds_windows_without_a_title(self):
        with_more = [[*self.OPEN, (4, ""), (5, "")], self.LOCKED, self.LOCKED, [*self.OPEN, (6, "")]]
        self.assertEqual(self.run_check(session=with_more * 3)[:2], (0, []))

    def test_other_windows(self):
        two = [(1, "a"), (3, "lock")]
        wrong = [[two, two, self.LOCKED, two], [two, self.LOCKED, two, two], [two, [], self.LOCKED, two],
                 [[], self.LOCKED, self.LOCKED, []], [two, self.LOCKED, self.LOCKED, [(2, "b")]]]
        right, other = self.PLACES, [{**self.LARGE, "hasFilm": True}, self.SMALL]
        for change in (*({"session": self.RIGHT * n + session + self.RIGHT * (2 - n)} for n in range(3) for session in wrong),
                       {"start": [[(1, "a")], self.LOCKED]}, {"start": [self.LOCKED, two]}, {"start": [[]]},
                       {"after": ([self.SMALL], right, right)}, {"after": (right, False, right)}, {"after": (right, right, other)},
                       {"code": 1}):
            result, errors, _ = self.run_check(**change)
            self.assertEqual((result, len(errors)), (1, 1), (change, errors))

    def test_as_before(self):
        for near, changes in ((0, ()), (4, ({"place": [0, 25, 1400, 828]}, {"state": "normal"}))):  # another system, and macOS
            is_right = lambda **change: screen.is_as_before({**self.LARGE, **change}, self.LARGE)  # noqa: E731
            with unittest.mock.patch.object(screen, "NEAR", near):
                self.assertTrue(is_right())
                self.assertTrue(screen.is_as_before(self.SMALL, self.SMALL))
                for change in ({"place": [0, 25, 1400, 828]}, {"state": "normal"}, {"place": [0, 25, 1400, 820]}, {"state": "full screen"},
                               {"state": "minimized", "place": []}, {"desktop": "0"}, {"isInFront": False}, {"title": "c"},
                               {"hasFilm": True}):
                    self.assertEqual(bool(is_right(**change)), change in changes, (near, change))

    def test_linux(self):
        text = "0x00800003  0 runner Licenses — Brizo\n0x0080001b  0 runner Brizo\n"
        with unittest.mock.patch.object(subprocess, "run", return_value=unittest.mock.Mock(stdout=text)):
            self.assertEqual(screen.windows_on_linux(1), [("0x00800003", "Licenses — Brizo"), ("0x0080001b", "Brizo")])

    def test_a_composed_browser_needs_its_file(self):
        with unittest.mock.patch.dict(os.environ), unittest.mock.patch.object(screen.Screen, "run", return_value=0), \
                unittest.mock.patch.object(screen.smoke_test, "resource_dir", return_value="/x"):
            os.environ.pop("XUL_APP_FILE", None)
            screen.main(["/x/brizo", self.out])
            self.assertNotIn("XUL_APP_FILE", os.environ)
            screen.main(["--composed", "/x/brizo", self.out])
            self.assertEqual(os.environ["XUL_APP_FILE"], os.path.join("/x", "browser", "application.ini"))


if __name__ == "__main__":
    unittest.main()
