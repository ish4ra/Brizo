"""The website of media_checks.py and what the check thinks about the answers of a browser. Here, the browser is only
played. The scripts themselves run in a real one (smoke_test.py)."""
import contextlib
import gzip
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request

import mock_firefox  # noqa: F401  (it says where the build scripts are)
import media_checks as checks
from media_checks import sample

SCRIPTS = ("SAVE", "STOP_AND_GO", "REFUSE", "SAVE_IMAGE", "BEGIN", "COMPARE", "USE_FOLDER", "ENCRYPT", "ASK_HELPER")


def get(address, **headers):
    with urllib.request.urlopen(urllib.request.Request(address, headers=headers), timeout=10) as answer:
        return answer.status, answer.read(), answer.headers


def h264_film():
    """Everything that belongs into the film of /lesson, one after the other."""
    pictures = [unit for unit in re.split(rb"\0\0\0?\x01", sample("pictures.h264")) if unit]
    return b"--".join(pictures) + sample("sound.aac")


def sound_file():
    return b"--".join(checks.parts_of_sound()["parts of the sound"])


class Browser:
    """Does what the Media Grabber should do, except for `changes`: {name of the script, or this with a page: changes}."""

    def __init__(self, changes):
        self.changes = {(key if isinstance(key, tuple) else (key, None)): change for key, change in changes.items()}

    def chrome_js(self, script, args=()):
        name = next((name for name in SCRIPTS if checks.script(getattr(checks, name)) == script), None)
        if not name:
            return True  # It opens a page.
        page = urllib.parse.urlparse(args[0]).path if args and str(args[0]).startswith("http") else None
        answer = getattr(self, name.lower())(*args)
        for key in ((name, None), (name, page)):
            if key in self.changes:
                answer = self.changes[key](answer) if callable(self.changes[key]) else {**answer, **self.changes[key]}
        content = answer.pop("content", None) if isinstance(answer, dict) else None
        if content is not None and answer.get("path"):
            with open(answer["path"], "wb") as f:
                f.write(content)
        return answer

    def use_folder(self, folder):
        self.folder = folder or self.folder

    def encrypt(self, _key, _first, pieces):
        return pieces

    def save(self, address, names, wanted=None):
        page = urllib.parse.urlparse(address).path
        if wanted:
            name, content = checks.SOUNDS[page][1], sound_file()
        elif page == "/song":
            name, content = "gulls.wav", checks.silence()
        else:
            name, content = checks.FILMS[page][1], h264_film() if page == "/lesson" else sample("web.mp4")
        card = {"title": name.rpartition(".")[0], "details": "", "choices": names, "languages": []}
        return {"badge": "1", "toolbar": "nav-bar", "cards": [card], "count": 1, "state": "", "error": None,
                "path": os.path.join(self.folder, name), "content": content}

    def compare(self, address):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(address).query)
        is_sound = query["type"][0].startswith("audio")
        film = {"width": 0 if is_sound else 320, "height": 0 if is_sound else 180, "shots": 0 if is_sound else 8,
                "duration": 4.0, "seconds": 4.0, "hertz": 440}
        return {"original": film, "saved": dict(film), "difference": 0.0, "remembered": "tiny"}

    def save_image(self, _address):
        return {"path": os.path.join(self.folder, "gull.png"), "content": checks.picture(), "choices": ["1080p", "720p", "Sound"],
                "languages": ["Usual language", "English", "French (Canada)"]}

    def stop_and_go(self, _address, _wanted, folder):
        return {"half": 49, "state": "28.3 of 56.6 KB", "isGone": True, "paused": {"stopped": True, "buttons": ["media-resume", "media-cancel"]},
                "path": os.path.join(folder, "Slow water.mp4"), "content": sample("web.mp4")}

    def ask_helper(self):
        return {"python": "/python3", "tools": {}, "downloads": [], "seesNewFolders": True}

    def begin(self, _address, folder, _done, names):
        for name in names:
            with open(os.path.join(folder, name), "wb"):
                pass
        return names

    def refuse(self, address, _folder):
        system = checks.PROTECTED[urllib.parse.urlparse(address).path]
        return {"keys": None, "cards": [f"Protected with {system}. It can’t be saved."], "buttons": [],
                "answers": ["media-error-protected"] * 3, "files": []}


class Decisions(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.pictures = []

    def problems(self, check=checks.media_grabber, **changes):
        return self.problems_with({name.upper(): change for name, change in changes.items()}, check)

    def problems_with(self, changes, check=checks.media_grabber):
        folder = tempfile.mkdtemp(dir=self.folder)
        return check(Browser(changes), self.pictures.append, folder)[0]

    def test_everything_right(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.pictures, [], "pictures are only of interest if something is wrong")
        self.assertEqual(self.problems(checks.media_protected), [])

    def test_what_the_panel_shows(self):
        for change in ({"badge": "2"}, {"badge": None}, {"toolbar": None}, {"cards": []}, {"path": None, "error": "media-error-load"}):
            with self.subTest(change):
                [problem] = self.problems_with({("SAVE", "/stream"): change})
                self.assertTrue(problem.startswith("/stream: "), problem)
        other_title = lambda answer: {**answer, "cards": [{**answer["cards"][0], "title": "master"}]}  # noqa: E731
        self.assertEqual(len(self.problems_with({("SAVE", "/film"): other_title})), 1)
        twice = lambda answer: {**answer, "cards": answer["cards"] * 2}  # noqa: E731
        self.assertEqual(len(self.problems_with({("SAVE", "/reel"): twice})), 1)
        self.assertIn("media-reel", self.pictures)

    def test_the_new_files(self):
        self.assertEqual(self.problems_with({("SAVE", "/post"): {"content": b"another file"}}), ["/post: it is not the file of the website"])
        half = h264_film()[:len(h264_film()) // 2]
        self.assertEqual(len(self.problems_with({("SAVE", "/lesson"): {"content": half}})), 2, "pictures and sound")
        half = sound_file()[:len(sound_file()) // 2]
        for page in checks.SOUNDS:
            self.assertEqual(self.problems_with({("SAVE", page): {"content": half}}),
                             [f"only the sound of {page}: 2 of 5 parts of the sound have arrived"])
        for change in ({"path": None}, lambda answer: {**answer, "path": answer["path"].replace(".m4a", ".mp4")}):
            self.assertEqual(len(self.problems_with({("SAVE", "/radio"): change})), 1, "a radio has no pictures")
        for page, name in (("/song", "gulls.wav"), ("/slow", None)):
            script = "SAVE" if name else "STOP_AND_GO"
            self.assertEqual(len(self.problems_with({(script, page): {"content": b"another file"}})), 1, page)
        self.assertEqual(len(self.problems(save_image={"content": b"another file"})), 1)

    def test_how_the_new_films_play(self):
        count = len(checks.FILMS) - 1 + len(checks.SOUNDS)  # /post is the file of the website, byte for byte.
        self.assertEqual(len(self.problems(compare={"error": "The media could not be loaded"})), count)
        self.assertEqual(len(self.problems(compare={"difference": 11.0})), count)
        for name, value in (("width", 640), ("height", 90), ("shots", 3), ("duration", 3.2), ("seconds", 5.0), ("hertz", 0), ("hertz", 415)):
            def wrong(answer, name=name, value=value):
                return {**answer, "saved": {**answer["saved"], name: value}}
            self.assertEqual(len(self.problems(compare=wrong)), count, name)
        # Decoders and containers may differ a little.
        almost = lambda answer: {**answer, "difference": 1.2, "saved": {**answer["saved"], "duration": 4.02, "hertz": 441}}  # noqa: E731
        self.assertEqual(self.problems(compare=almost), [])
        self.assertEqual(self.problems(compare={"remembered": "small"}), ["/clip: the player will choose small for the next video as well"])

    def test_a_computer_without_h264_and_aac(self):
        """There, the parts of the files count."""
        class Linux(Browser):
            def compare(self, address):
                [kind] = urllib.parse.parse_qs(urllib.parse.urlparse(address).query)["type"]
                return super().compare(address) if "vp09" in kind else {"cannotPlay": True}
        self.assertEqual(checks.media_grabber(Linux({}), print, self.folder)[0], [])
        problems = self.problems(compare={"cannotPlay": True})
        self.assertEqual([problem.partition(":")[0] for problem in problems], ["/reel", "/stream", "/film", "/clip"], "every browser has VP9")

    def test_buttons_qualities_and_languages(self):
        for change in ({"half": 0}, {"half": 100}, {"state": "Starting…"}, {"isGone": False}, {"path": None},
                       {"paused": {"stopped": False, "buttons": ["media-resume"]}}, {"paused": {"stopped": True, "buttons": []}}):
            self.assertEqual(len(self.problems(stop_and_go=change)), 1, change)
        for change in ({"choices": ["1080p", "1080p", "720p", "Sound"]}, {"languages": ["English"]}, {"path": None}):
            self.assertEqual(len(self.problems(save_image=change)), 1, change)

    def test_the_optional_program(self):
        for change in ({"python": None, "downloads": None}, {"seesNewFolders": False}):
            self.assertEqual(len(self.problems(ask_helper=change)), 1, change)

    def test_requests_without_the_session(self):
        class Forgetful(Browser):
            def save(self, address, *names):
                with contextlib.suppress(urllib.error.HTTPError) as _, contextlib.closing(
                        urllib.request.urlopen(urllib.parse.urljoin(address, "/media/film.mpd"), timeout=10)):
                    pass
                return super().save(address, *names)
        [problem] = checks.media_grabber(Forgetful({}), print, self.folder)[0]
        self.assertEqual(problem, "asked without the session or the page: /media/film.mpd")

    def test_protected_media(self):
        for change in ({"cards": []}, {"cards": ["Video stream"]}, {"buttons": ["180p"]}, {"files": ["protected.mp4"]},
                       {"answers": ["media-error-protected", "saved"]}, {"answers": []}, {"answers": ["media-error-load"]}):
            self.assertEqual(len(self.problems(checks.media_protected, refuse=change)), len(checks.PROTECTED), change)


    def test_what_is_left_after_the_end(self):
        def problems(*left, **changes):
            """`left`: the files that stay when the browser ends."""
            folder = tempfile.mkdtemp(dir=self.folder)
            with checks.unfinished(Browser(changes), folder) as result:
                for name in os.listdir(os.path.join(folder, "unfinished")):
                    if name not in left:
                        os.remove(os.path.join(folder, "unfinished", name))
            return result()[0]

        def fail(_):
            raise RuntimeError("no answer")
        done = "Sunset at the sea.mp4"
        self.assertEqual(problems(done), [])
        self.assertEqual(len(problems(done, "Slow water.mp4", "Slow water.mp4.part")), 1)
        self.assertEqual(len(problems()), 1, "a file that has arrived has to stay")
        self.assertEqual(len(problems(done, BEGIN=lambda _: [done])), 1, "nothing was running")
        self.assertEqual(problems(done, BEGIN=fail), ["the downloads did not begin as they should: RuntimeError: no answer"])


class Website(unittest.TestCase):
    """The website is as difficult as it claims to be."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.site = checks.Website(self.folder).__enter__()
        self.addCleanup(self.site.__exit__)
        self.signed_in = {"Cookie": checks.COOKIE, "Referer": f"{self.site.address}/post"}

    def status(self, address, **headers):
        try:
            return get(address, **headers)[0]
        except urllib.error.HTTPError as error:
            error.close()
            return error.code

    def test_files_need_the_session_and_the_page(self):
        film, (_, content) = "/media/478123905_612093_n.mp4", checks.pages(1)["/media/478123905_612093_n.mp4"]
        self.assertIn(checks.COOKIE, get(self.site.address + "/")[2]["Set-Cookie"])
        self.assertEqual(get(self.site.address + film, **self.signed_in)[1], content)
        self.assertEqual(self.site.refused, [])
        for name in self.signed_in:
            self.assertEqual(self.status(self.site.address + film, **{name: self.signed_in[name]}), 403)
        # The other host gets no cookies, but wants to know the page.
        other = self.site.address.replace("127.0.0.1", "localhost") + "/media/web-sound.mp4"
        self.assertEqual(self.status(other), 403)
        self.assertEqual(self.status(other, Referer=self.signed_in["Referer"]), 200)
        self.assertEqual(self.site.refused, [film, film, "/media/web-sound.mp4"])
        self.assertEqual(self.status(self.site.address + "/other"), 404)

    def test_parts_of_files(self):
        address, content = self.site.address + "/media/web-pictures.mp4", sample("web-pictures.mp4")
        status, data, headers = get(address, Range="bytes=100-199", **self.signed_in)
        self.assertEqual((status, data, headers["Content-Range"]), (206, content[100:200], f"bytes 100-199/{len(content)}"))
        self.assertEqual(get(address, Range="bytes=40000-", **self.signed_in)[1], content[40000:])
        self.assertEqual(get(address + "?bytestart=5&byteend=9", **self.signed_in)[1], content[5:10])
        body = json.dumps({"file": "web-sound.mp4", "part": [0, 9]}).encode()
        request = urllib.request.Request(self.site.address + "/own-protocol", body, {"Cookie": checks.COOKIE})
        with urllib.request.urlopen(request, timeout=10) as answer:
            data = answer.read()
        self.assertEqual((data[:4], bytes(byte ^ 0x5A for byte in data[4:])), (b"own1", sample("web-sound.mp4")[:10]))

    def test_playlists_and_pieces_that_have_moved(self):
        for name, file in (("pictures", "web-pictures.mp4"), ("sound", "web-sound.mp4")):
            request = urllib.request.Request(f"{self.site.address}/hls/{name}.m3u8", headers=self.signed_in)
            with urllib.request.urlopen(request, timeout=10) as answer:
                self.assertEqual(answer.url, f"{self.site.address}/moved/{name}.m3u8")
                self.assertIn(f"\n{file}\n", answer.read().decode())
            # The pieces are where the playlist is now, and not where it was. From there it goes on to the other host.
            self.assertEqual(self.status(f"{self.site.address}/hls/{file}", **self.signed_in), 404)
            self.assertEqual(self.site.refused, [])
            self.assertEqual(self.status(f"{self.site.address}/moved/{file}"), 403)
            self.assertEqual(self.site.refused.pop(), f"/moved/{file}")
            request = urllib.request.Request(f"{self.site.address}/moved/{file}", headers=self.signed_in | {"Range": "bytes=0-9"})
            with urllib.request.urlopen(request, timeout=10) as answer:
                self.assertEqual(answer.url, self.site.address.replace("127.0.0.1", "localhost") + f"/media/{file}")
                self.assertEqual(answer.read(), sample(file)[:10])

    def test_a_compressed_text_and_a_saved_file(self):
        _, data, headers = get(self.site.address + "/hls/languages.m3u8")
        self.assertEqual((headers["Content-Encoding"], gzip.decompress(data).decode()), ("gzip", checks.LANGUAGES))
        with open(os.path.join(self.folder, "A film.mp4"), "wb") as f:
            f.write(b"film")
        self.assertEqual(get(self.site.address + "/saved/A%20film.mp4")[1], b"film")
        secret = os.path.join(os.path.dirname(self.folder), os.path.basename(self.folder) + ".txt")
        with open(secret, "w", encoding="utf-8") as f:
            f.write("another file of this computer")
        self.addCleanup(os.remove, secret)
        for path in ("/saved/", f"/saved/..%2F{os.path.basename(secret)}", f"/saved/../{os.path.basename(secret)}"):
            self.assertEqual(self.status(self.site.address + path), 404, path)

    def test_the_slow_file_waits(self):
        self.site.goes_on.clear()
        address = f"{self.site.address}/media/478123906_612094_n.mp4"
        with urllib.request.urlopen(urllib.request.Request(address, headers=self.signed_in), timeout=10) as answer:
            content = sample("web.mp4")
            half = answer.read(len(content) // 20 * 10)
            self.assertFalse(self.site.goes_on.is_set())
            get(self.site.address + "/go-on")
            self.assertEqual(half + answer.read(), content)

    def test_the_samples_have_pieces(self):
        for name in ("web-pictures.mp4", "web-low.mp4", "web-sound.mp4"):
            parts = checks.parts_of(name)
            pieces = [parts["init"], parts["index"], *parts["pieces"]]
            self.assertEqual([piece[0] for piece in pieces[1:]], [piece[1] + 1 for piece in pieces[:-1]], "nothing in between")
            self.assertEqual(pieces[0][0], 0)
            self.assertGreaterEqual(len(parts["pieces"]), checks.SECONDS)
            self.assertEqual(len(parts["starts"]), len(parts["pieces"]))
        self.assertEqual([track["starts"] for track in checks.LEVELS.values()], [[0, 1, 2, 3], [0, 0.75, 1.5, 2.25, 3, 3.75]])
        self.assertTrue(all(abs(start - i) < 0.05 for i, start in enumerate(checks.SOUND["starts"])), checks.SOUND["starts"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_grammar_of_the_pages(self):
        code = [part for kind, content in self.site.pages.values() if kind == checks.HTML
                for part in re.findall(r"<script>(.*?)</script>", content.decode(), re.S)]
        self.assertGreater(len(code), 8)
        run = subprocess.run(["node", "--check", "-"], input="".join(f"{{ {part} }}\n" for part in code), capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
