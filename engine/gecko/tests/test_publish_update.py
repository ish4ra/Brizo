"""publish_update.py against a stand-in for GitHub on this computer. The stand-in keeps the rules that
matter: who may write, that a draft is not public, that files live on a second server which must not
get the token, that a workflow cannot release a commit with other workflow files than main, and that
GitHub shows an old copy of a changed file for a while."""
import base64
import contextlib
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import threading
import unittest
import unittest.mock
import urllib.parse

import mock_firefox as mock
import brand
import mar
import publish_update
import test_updates
import updates

TOKEN = "token-of-this-job"
PERSON = {"GITHUB_ACTOR": "octo", "GITHUB_ACTOR_ID": "7", "GITHUB_SHA": "c" * 40, "GITHUB_REPOSITORY": "ish4ra/Brizo"}
ADDRESS = "/ish4ra/Brizo"


class FakeGitHub:
    def __init__(self):
        self.refs, self.objects, self.releases, self.log, self.problems = {}, {}, [], [], []
        self.users = {"octo": {"name": "Octo Person"}}
        self.workflows = {None: {"release.yml": "1"}, "c" * 40: {"release.yml": "1"}}  # None is main, as it is now
        self.damage = None      # the name of a file that arrives damaged
        self.fail = None        # (method, part of the path): this request fails once
        self.old_copies = 0     # how often the public address still shows what was there before
        self.before = {}
        self.files = {}
        self.main, self.storage = (self.serve(answer) for answer in (self.answer, self.storage_answer))

    def serve(self, answer):
        class Handler(http.server.BaseHTTPRequestHandler):
            def reply(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                status, content, headers = answer(self.command, self.path, body, self.headers)
                self.send_response(status)
                for key, value in {**headers, "Content-Length": str(len(content))}.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(content)
            do_GET = do_POST = do_PATCH = do_DELETE = reply

            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        return server

    def close(self):
        for server in (self.main, self.storage):
            server.shutdown()
            server.server_close()

    def url(self, server=None):
        return f"http://127.0.0.1:{(server or self.main).server_address[1]}"

    def client(self):
        return publish_update.GitHub("ish4ra/Brizo", TOKEN, api=self.url() + "/api", web=self.url())

    def new(self, value):
        """Store something like git does: under the hash of its content."""
        name = hashlib.sha1(json.dumps(value, sort_keys=True).encode()).hexdigest()
        self.objects[name] = value
        return name

    def branch(self, name="updates"):
        head = self.refs.get("heads/" + name)
        return self.objects[self.objects[head]["tree"]] if head else {}

    def history(self):
        found, at = [], self.refs.get("heads/updates")
        while at:
            found.append(self.objects[at])
            at = (self.objects[at]["parents"] or [None])[0]
        return found

    def send_on(self, content):
        name = hashlib.sha256(content).hexdigest()
        self.files[name] = content
        return 302, b"", {"Location": f"{self.url(self.storage)}/{name}"}

    def storage_answer(self, method, path, body, headers):
        if headers.get("Authorization"):
            self.problems.append("the token was sent to another server")
        content = self.files.get(path[1:])
        return (200, content, {}) if content is not None else (404, b"", {})

    def answer(self, method, path, body, headers):
        path, _, query = path.partition("?")
        query = dict(urllib.parse.parse_qsl(query))
        self.log.append(f"{method} {path}")
        if self.fail and self.fail[0] == method and self.fail[1] in path:
            self.fail = None
            return 500, b"something is wrong", {}
        if not path.startswith("/api/"):
            if headers.get("Authorization"):
                self.problems.append("a public address was asked with a login")
            return self.public(path)
        login = headers.get("Authorization") == "Bearer " + TOKEN
        if method != "GET" and not login:
            return 403, b"no right to write", {}
        if "octet-stream" not in headers.get("Content-Type", ""):
            body = json.loads(body or b"null")
        answer = self.api(method, path.removeprefix("/api").removeprefix("/repos" + ADDRESS), query, body, login, headers)
        if isinstance(answer, tuple):
            return answer
        return (404, b"not there", {}) if answer is None else (200, json.dumps(answer).encode(), {})

    def public(self, path):
        if match := re.fullmatch(ADDRESS + r"/releases/download/([^/]+)/(.+)", path):
            for release in self.releases:
                if release["tag_name"] == match[1] and not release["draft"]:
                    for asset in release["assets"]:
                        if asset["name"] == match[2]:
                            return self.send_on(asset["content"])
        if match := re.fullmatch(ADDRESS + r"/raw/updates/(.+)", path):
            shown = self.branch()
            if self.old_copies:
                self.old_copies, shown = self.old_copies - 1, self.before
            if match[1] in shown:
                return self.send_on(shown[match[1]].encode())
        return 404, b"not there", {}

    def show(self, release):
        return {**release, "assets": [{key: asset[key] for key in ("id", "name")} for asset in release["assets"]],
                "upload_url": f"{self.url()}/api/upload/{release['id']}/assets{{?name,label}}"}

    def api(self, method, path, query, body, login, headers):
        if match := re.fullmatch(r"/users/(\w+)", path):
            return self.users.get(match[1])
        if path == "/contents/.github/workflows":
            return [{"name": name, "sha": sha} for name, sha in self.workflows[query.get("ref")].items()]
        if match := re.fullmatch(r"/contents/(.+)", path):
            text = self.branch(query["ref"]).get(match[1])
            return None if text is None else {"content": base64.encodebytes(text.encode()).decode()}
        if match := re.fullmatch(r"/git/refs?/(.+)", path):
            if method == "PATCH":
                if self.refs[match[1]] not in self.objects[body["sha"]]["parents"] or body["force"]:
                    return 422, b"not a fast forward", {}
                self.before = self.branch()
                self.refs[match[1]] = body["sha"]
            return {"object": {"sha": self.refs[match[1]]}} if match[1] in self.refs else None
        if (method, path) == ("POST", "/git/refs"):
            self.refs[body["ref"].removeprefix("refs/")] = body["sha"]
            return {}
        if match := re.fullmatch(r"/git/commits/(\w+)", path):
            return {"tree": {"sha": self.objects[match[1]]["tree"]}}
        if (method, path) == ("POST", "/git/trees"):
            return {"sha": self.new({**self.objects.get(body.get("base_tree"), {}),
                                     **{item["path"]: item["content"] for item in body["tree"]}})}
        if (method, path) == ("POST", "/git/commits"):
            return {"sha": self.new(body)}
        if (method, path) == ("GET", "/releases"):
            return [self.show(release) for release in self.releases if login or not release["draft"]]
        if (method, path) == ("POST", "/releases"):
            if self.workflows[body["target_commitish"]] != self.workflows[None]:
                return 403, b"Resource not accessible by integration", {}
            self.releases.append({**body, "id": len(self.releases) + 1, "assets": []})
            return self.show(self.releases[-1])
        if match := re.fullmatch(r"(?:/releases|/upload)/(\d+)(/assets)?", path):
            release = self.releases[int(match[1]) - 1]
            if method == "POST":
                if any(asset["name"] == query["name"] for asset in release["assets"]):
                    return 422, b"already_exists", {}
                content = body[:-1] if query["name"] == self.damage else body
                release["assets"].append({"id": len(self.log), "name": query["name"], "content": content})
            elif method == "PATCH":
                release |= body
                if not release["draft"]:
                    self.refs.setdefault("tags/" + release["tag_name"], release["target_commitish"])
            return self.show(release)["assets"] if match[2] else self.show(release)
        if match := re.fullmatch(r"/releases/assets/(\d+)", path):
            for release in self.releases:
                for asset in release["assets"]:
                    if asset["id"] == int(match[1]):
                        if method == "DELETE":
                            release["assets"].remove(asset)
                            return 204, b"", {}
                        if headers["Accept"] == "application/octet-stream":
                            return self.send_on(asset["content"])
        return None


class Publishing(test_updates.WithKeys):
    def setUp(self):
        super().setUp()
        self.github = FakeGitHub()
        self.addCleanup(self.github.close)
        self.version("0.1.0-beta.1")
        for patch in (unittest.mock.patch.object(publish_update, "WAIT", 0),
                      unittest.mock.patch.object(brand, "load", lambda: self.values),
                      unittest.mock.patch.dict(os.environ, {**PERSON, "GH_TOKEN": TOKEN, "no_proxy": "*"})):
            patch.start()
            self.addCleanup(patch.stop)

    def version(self, version):
        self.values = brand.derive({**brand.load_brand(), "version": version}, brand.load_upstream())

    def prepare(self, channel="beta", build=test_updates.BUILD, key=None):
        """The folder that the release job has at its end: packages, signed update files, manifests."""
        folder = self.path("release", self.values["BRAND_VERSION"], build)
        for platform, ending in publish_update.PACKAGES.items():
            package = f"{self.values['ARTIFACT_NAME']}-{platform}{ending}"
            content = f"the package {package}, build {build}"
            mock.write(folder, f"{package[:-4]}/{package}", content)
            mock.write(folder, f"{package[:-4]}/SHA256SUMS.txt", f"{hashlib.sha256(content.encode()).hexdigest()}  {package}\n")
            wanted = updates.settings(self.values, channel, platform)
            with unittest.mock.patch.object(test_updates, "NAMES", self.values):
                app = test_updates.fake_app(self.path("apps", self.values["BRAND_VERSION"], build, platform), platform,
                                            self.certificates[channel], channel, build)
            file = updates.pack(app, wanted["MAR_CHANNEL_ID"], wanted["UPDATE_VERSION"], x86=False)
            place = os.path.join(folder, f"update-signed-{platform}")
            os.mkdir(place)
            file = mar.sign(file, *(key or (self.keys[channel], self.path("update", channel + ".der"))))
            path = os.path.join(place, wanted["UPDATE_FILE"])
            mar.write(path, file)
            mock.write(place, platform + ".xml", updates.manifest(file, os.path.getsize(path), self.values, wanted, build))
            mock.write(place, "must-be-refused-older.mar", "not for the public")
        return folder

    def run_it(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = publish_update.main(list(argv), self.github.client())
        self.assertNotIn(TOKEN, out.getvalue() + err.getvalue())
        self.assertEqual(self.github.problems, [])
        return status, out.getvalue(), err.getvalue()

    def publish(self, folder, channel="beta"):
        status, out, err = self.run_it("publish", channel, folder)
        self.assertEqual(status, 0, err)
        return out

    def refused(self, message, *argv):
        status, out, err = self.run_it(*argv)
        self.assertEqual(status, 1, out)
        self.assertIn(message, err)

    def names(self, release=0):
        return sorted(asset["name"] for asset in self.github.releases[release]["assets"])


class Publish(Publishing):
    def test_first_beta(self):
        folder = self.prepare()
        self.github.old_copies = 3
        out = self.publish(folder)
        release, = self.github.releases
        self.assertEqual((release["draft"], release["prerelease"], release["make_latest"]), (False, True, "false"))
        self.assertEqual((release["tag_name"], release["name"]), ("v0.1.0-beta.1", "Brizo 0.1.0-beta.1"))
        self.assertEqual(self.github.refs["tags/v0.1.0-beta.1"], "c" * 40)
        name = self.values["ARTIFACT_NAME"]
        self.assertEqual(self.names(), ["SHA256SUMS.txt", name + "-macos-arm64.dmg", name + "-macos-arm64.mar",
                                        name + "-windows-x64.mar", name + "-windows-x64.zip"])
        content = {asset["name"]: asset["content"] for asset in release["assets"]}
        sums = content.pop("SHA256SUMS.txt").decode()
        for file, data in content.items():
            digest = hashlib.sha256(data).hexdigest()
            self.assertIn(f"{digest}  {file}\n", sums)
            self.assertIn(f"| `{file}` | `{digest}` |", release["body"])
        self.assertIn("(https://github.com/ish4ra/Brizo/blob/v0.1.0-beta.1/CHANGELOG.md)", release["body"])
        commit, = self.github.history()
        self.assertEqual((commit["parents"], commit["message"]), ([], "Offer Brizo 0.1.0-beta.1 to the beta channel"))
        self.assertEqual(commit["author"], {"name": "Octo Person", "email": "7+octo@users.noreply.github.com"})
        self.assertEqual(commit["author"], commit["committer"])
        self.assertEqual(sorted(self.github.branch()), ["README.md", "beta/macos-arm64.xml", "beta/windows-x64.xml"])
        with open(os.path.join(folder, "update-signed-windows-x64", "windows-x64.xml"), encoding="utf-8") as f:
            self.assertEqual(self.github.branch()["beta/windows-x64.xml"], f.read())
        self.assertEqual(out.count("installed browsers now read the new"), 2)

    def test_browsers_see_it_only_when_everything_is_public(self):
        self.publish(self.prepare())
        log = self.github.log
        public = log.index("PATCH /api/repos/ish4ra/Brizo/releases/1")
        downloads = [i for i, line in enumerate(log) if "/releases/download/" in line]
        offered = log.index("POST /api/repos/ish4ra/Brizo/git/refs")
        self.assertEqual(len(downloads), 2)
        self.assertLess(public, min(downloads))
        self.assertLess(max(downloads), offered)
        self.assertLess(max(i for i, line in enumerate(log) if line.startswith("POST /api/upload")), public)

    def test_second_beta(self):
        self.publish(self.prepare())
        self.version("0.1.0-beta.2")
        self.publish(self.prepare(build="20270101000000"))
        self.assertEqual([commit["message"] for commit in self.github.history()],
                         ["Offer Brizo 0.1.0-beta.2 to the beta channel", "Offer Brizo 0.1.0-beta.1 to the beta channel"])
        self.assertIn('displayVersion="0.1.0-beta.2"', self.github.branch()["beta/macos-arm64.xml"])
        self.assertIn("README.md", self.github.branch())
        self.assertEqual(len(self.github.releases), 2)

    def test_channels_stay_apart(self):
        self.publish(self.prepare())
        beta = {name: text for name, text in self.github.branch().items() if name.startswith("beta/")}
        self.version("0.1.0")
        self.publish(self.prepare("stable"), "stable")
        self.assertEqual({name: text for name, text in self.github.branch().items() if name.startswith("beta/")}, beta)
        self.assertEqual(sorted(name for name in self.github.branch() if name.startswith("stable/")),
                         ["stable/macos-arm64.xml", "stable/windows-x64.xml"])
        self.assertEqual((self.github.releases[1]["prerelease"], self.github.releases[1]["make_latest"]), (False, "true"))
        self.assertNotIn("not finished", self.github.releases[1]["body"])
        self.refused("does not belong to the channel beta", "publish", "beta", self.path("release", "0.1.0"))

    def test_can_be_started_again_after_any_problem(self):
        folder = self.prepare()
        steps = [("POST", "/releases"), ("POST", "/upload/"), ("GET", "/releases/assets/"), ("PATCH", "/releases/"),
                 ("POST", "/git/trees"), ("POST", "/git/commits"), ("POST", "/git/refs")]
        for step in steps:
            self.github.fail = step
            status, _, err = self.run_it("publish", "beta", folder)
            self.assertEqual((status, self.github.fail), (1, None), step)
            self.assertEqual(self.github.branch(), {}, "a browser could see an unfinished release")
        self.publish(folder)
        self.assertEqual((len(self.github.releases), len(self.names()), len(self.github.history())), (1, 5, 1))
        writes = [line for line in self.github.log if not line.startswith("GET")]
        self.publish(folder)
        self.assertEqual([line for line in self.github.log if not line.startswith("GET")], writes, "nothing was left to do")

    def test_a_damaged_upload_stays_hidden(self):
        folder = self.prepare()
        for name in (self.values["ARTIFACT_NAME"] + "-macos-arm64.mar", "SHA256SUMS.txt"):
            self.github.damage = name
            self.refused("are not the files that were built", "publish", "beta", folder)
            self.assertTrue(self.github.releases[0]["draft"])
            self.assertEqual(self.github.branch(), {})
        self.github.damage = None
        self.publish(folder)

    def test_main_got_other_workflows_during_the_builds(self):
        folder = self.prepare()
        for now in ({"release.yml": "2"}, {"release.yml": "1", "another.yml": "1"}, {}):
            self.github.workflows[None] = now
            self.refused("were changed on main after this release was started", "publish", "beta", folder)
        self.assertEqual([line for line in self.github.log if not line.startswith("GET")], [])
        self.github.workflows[None] = {"release.yml": "1"}
        self.publish(folder)
        self.github.workflows[None] = {"release.yml": "2"}
        self.publish(folder)  # nothing is left to do, so it does not matter

    def test_one_version_is_one_build(self):
        self.publish(self.prepare())
        again = self.prepare(build="20270101000000")
        self.refused("is not newer", "publish", "beta", again)
        with unittest.mock.patch.dict(os.environ, {"GITHUB_SHA": "d" * 40}):
            self.refused("is not newer", "publish", "beta", again)
            del self.github.refs["heads/updates"]
            self.refused("is published already", "publish", "beta", again)
        self.assertEqual(self.github.refs["tags/v0.1.0-beta.1"], "c" * 40)
        self.github.releases.append({**self.github.releases[0], "id": 2, "draft": True})
        self.refused("there are 2 releases or drafts", "publish", "beta", again)

    def test_wrong_files_are_refused_before_anything_is_published(self):
        name = self.values["ARTIFACT_NAME"]
        stranger = (mar.throwaway_key(self.path("stranger.der")), self.path("stranger.der"))
        mac, windows = f"{name}-macos-arm64", "update-signed-windows-x64"

        def edit(path, old, new):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertIn(old, text)
            mock.write(os.path.dirname(path), os.path.basename(path), text.replace(old, new))
        cases = {
            f"there are 0 files called {mac}.dmg": lambda folder: os.remove(os.path.join(folder, mac, mac + ".dmg")),
            "there are 2 files called windows-x64.xml": lambda folder: mock.write(folder, "other/windows-x64.xml", ""),
            "is not the file that was built and tested": lambda folder: mock.write(folder, f"{mac}/{mac}.dmg", "changed"),
            "does not describe": lambda folder: edit(os.path.join(folder, windows, "windows-x64.xml"), "/releases/download/", "/other/"),
        }
        for number, (message, change) in enumerate(cases.items()):
            folder = self.prepare(build=f"2026122410150{number}")
            change(folder)
            with self.subTest(message):
                self.refused(message, "publish", "beta", folder)
        self.refused("signature", "publish", "beta", self.prepare(build="20261224101509", key=stranger))
        self.assertEqual([line for line in self.github.log if not line.startswith("GET")], [])

    def test_only_a_person_and_only_the_right_repository(self):
        folder = self.prepare()
        for environment, message in (({"GITHUB_ACTOR": "github-actions[bot]"}, "started by a person"),
                                     ({"GITHUB_REPOSITORY": "someone/Brizo"}, "someone/Brizo cannot publish")):
            with unittest.mock.patch.dict(os.environ, environment):
                self.refused(message, "publish", "beta", folder)
        self.assertEqual([line for line in self.github.log if not line.startswith("GET")], [])
        self.github.users["octo"]["name"] = None
        self.publish(folder)
        self.assertEqual(self.github.history()[0]["author"]["name"], "octo")


class Check(Publishing):
    def test_before_the_builds(self):
        self.assertEqual(self.run_it("check", "beta"), (0, "v0.1.0-beta.1 can be published\n", ""))
        self.refused("does not belong to the channel stable", "check", "stable")
        self.publish(self.prepare())
        self.refused("is published already. Raise the version", "check", "beta")
        del self.github.refs["tags/v0.1.0-beta.1"]
        self.refused("is not newer than the published 0.1.0-beta.1", "check", "beta")
        self.version("0.1.0-beta.2")
        self.assertEqual(self.run_it("check", "beta")[0], 0)

    def test_errors_of_github_are_not_taken_for_an_answer(self):
        self.github.fail = ("GET", "/git/ref/tags/")
        self.refused("GitHub answers 500", "check", "beta")

    def test_the_package_that_people_have(self):
        self.assertEqual(self.run_it("previous", "beta", "macos-arm64", self.path("old")), (0, "", ""))
        self.publish(self.prepare())
        self.version("0.1.0-beta.2")
        for platform, ending in publish_update.PACKAGES.items():
            folder = self.path("old", platform)
            path = f"{folder}/brizo-0.1.0-beta.1-gecko{self.values['FIREFOX_VERSION']}-{platform}{ending}"
            self.assertEqual(self.run_it("previous", "beta", platform, folder), (0, path, ""))
            with open(path, encoding="utf-8") as f:
                self.assertIn("build " + test_updates.BUILD, f.read())
        next(asset for asset in self.github.releases[0]["assets"] if asset["name"].endswith(".zip"))["content"] += b"!"
        self.refused("is not the file that was released", "previous", "beta", "windows-x64", self.path("old", "again"))

    def test_wrong_command(self):
        self.assertEqual(self.run_it("publish", "beta")[0], 2)
        self.assertEqual(self.run_it()[0], 2)


if __name__ == "__main__":
    unittest.main()
