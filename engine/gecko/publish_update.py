#!/usr/bin/env python3
"""Publish a browser version on GitHub, so that installed browsers find it and update themselves.

    publish_update.py check <channel>                          may the version in brand.json be published?
    publish_update.py previous <channel> <platform> <folder>   fetch the package that people have now
    publish_update.py publish <channel> <folder>               all of the steps below

`publish` finds the packages, the signed update files and their manifests anywhere in <folder>:
  1. It checks that they belong together and are signed with the key of this channel.
  2. It makes a draft of the release, which the public cannot see. Every file goes there, is fetched
     back, and must be the same.
  3. It makes the draft public. A Beta is a "pre-release" on GitHub and never the "latest release".
     The update files must now be there for everybody, without a login.
  4. One commit on the branch `updates` changes the manifests of all platforms together. Only this
     step makes installed browsers find the new version.
If it stops anywhere, no browser gets half an update, and the same job can be started again.

`previous` prints the path of the package, or nothing if the channel has no release yet.
$GH_TOKEN is GitHub's own short-lived key for the job. Only `publish` needs the right to write.
Python standard library only.
"""
import base64
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brand  # noqa: E402
import mar  # noqa: E402
import updates  # noqa: E402

PACKAGES = {"macos-arm64": ".dmg", "windows-x64": ".zip"}
SUMS = "SHA256SUMS.txt"
WAIT = 10  # seconds between two looks at something that GitHub may still be spreading
ABOUT_THE_BRANCH = """# Update information for installed browsers

Installed copies of {APP_NAME} read the files on this branch to find out whether there is a new version.
The release workflow changes them. Please do not edit them by hand, and do not delete this branch.

The code is on the branch `main`. `engine/gecko/updates.py` explains how updates work.
"""


class PublishError(Exception):
    pass


class GitHub:
    """The few requests that publishing needs. `web` is where everybody downloads from."""

    def __init__(self, repository, token="", api="https://api.github.com", web="https://github.com"):
        self.repository, self.token, self.api, self.web = repository, token, api, web

    def open(self, url, method="GET", body=None, login=True, **headers):
        request = urllib.request.Request(url, body, method=method, headers={
            "User-Agent": "release-script", **{key.replace("_", "-"): value for key, value in headers.items()}})
        if login and self.token:
            # "Unredirected": GitHub sends downloads on to another server, which must not get it.
            request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        return urllib.request.urlopen(request, timeout=300)

    def call(self, method, path, data=None, absent=False):
        """One request to the API. With `absent`, a missing thing is None and not an error."""
        url = path if "://" in path else f"{self.api}/repos/{self.repository}{path}"
        body = None if data is None else json.dumps(data).encode()
        try:
            with self.open(url, method, body, Accept="application/vnd.github+json") as answer:
                text = answer.read()
        except urllib.error.HTTPError as e:
            with e:
                if absent and e.code == 404:
                    return None
                reason = e.read(400).decode(errors="replace")
            raise PublishError(f"{method} {path}: GitHub answers {e.code} {reason}") from None
        return json.loads(text) if text else None

    def upload(self, release, path):
        url = f"{release['upload_url'].split('{')[0]}?{urllib.parse.urlencode({'name': os.path.basename(path)})}"
        with open(path, "rb") as f:
            try:
                self.open(url, "POST", f, Content_Type="application/octet-stream",
                          Content_Length=str(os.path.getsize(path))).close()
            except urllib.error.HTTPError as e:
                with e:
                    raise PublishError(f"upload of {path}: GitHub answers {e.code}") from None

    def fetch(self, url, target=None, login=False, tries=1, **headers):
        """Download a file and return its SHA-256 hash."""
        for left in reversed(range(tries)):
            try:
                with self.open(url.replace("https://github.com", self.web), login=login, **headers) as answer:
                    return copy_and_hash(answer, target)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if not left:
                    raise PublishError(f"{url} cannot be downloaded: {e}") from None
                time.sleep(WAIT)


def copy_and_hash(source, target=None):
    found = hashlib.sha256()
    with open(target or os.devnull, "wb") as out:
        while block := source.read(1 << 20):
            found.update(block)
            out.write(block)
    return found.hexdigest()


def sha256(path):
    with open(path, "rb") as f:
        return copy_and_hash(f)


# ------------------------------------------------------------------- what is there now

def published(github, channel, platform):
    """The manifest that installed browsers read now, or None before the first release."""
    found = github.call("GET", f"/contents/{channel}/{platform}.xml?ref={updates.BRANCH}", absent=True)
    return base64.b64decode(found["content"]).decode() if found else None


def check(github, channel, values):
    """Ask this before the builds, which take hours."""
    tag = updates.settings(values, channel)["RELEASE_TAG"]
    if github.call("GET", f"/git/ref/tags/{tag}", absent=True):
        raise PublishError(f"{tag} is published already. Raise the version in engine/gecko/brand.json")
    for platform in updates.PLATFORMS:
        if text := published(github, channel, platform):
            updates.check_newer_version(values["FIREFOX_VERSION"], values["BRAND_VERSION"], updates.read_manifest(text))
    print(f"{tag} can be published")


def previous(github, channel, platform, folder):
    """The package that belongs to the manifest that installed browsers read now."""
    text = published(github, channel, platform)
    if not text:
        return None
    url = updates.read_manifest(text)["URL"].removesuffix(".mar") + PACKAGES[platform]
    place, name = url.rsplit("/", 1)
    os.makedirs(folder, exist_ok=True)
    path, sums = f"{folder}/{name}", f"{folder}/{SUMS}"
    github.fetch(f"{place}/{SUMS}", sums, tries=3)
    if github.fetch(url, path, tries=3) != read_sums(sums).get(name):
        raise PublishError(f"{url} is not the file that was released")
    return path


# ------------------------------------------------------------------- what we have

def read_sums(path):
    with open(path, encoding="utf-8") as f:
        return {name.lstrip("*"): digest for digest, name in (line.split() for line in f if line.strip())}


def collect(folder, channel, values):
    """Find the files, and make sure that they are the right ones. Returns ({path: hash}, {platform: manifest})."""
    found = {}
    for base, _, names in os.walk(folder):
        for name in names:
            found.setdefault(name, []).append(os.path.join(base, name))

    def only(name):
        if len(found.get(name, [])) != 1:
            raise PublishError(f"there are {len(found.get(name, []))} files called {name} in {folder}, not 1")
        return found[name][0]
    files, manifests, trusted = {}, {}, updates.certificates(channel)
    for platform in updates.PLATFORMS:
        wanted = updates.settings(values, channel, platform)
        package = only(values["ARTIFACT_NAME"] + "-" + platform + PACKAGES[platform])
        files[package] = sha256(package)
        if read_sums(os.path.join(os.path.dirname(package), SUMS)).get(os.path.basename(package)) != files[package]:
            raise PublishError(f"{os.path.basename(package)} is not the file that was built and tested")
        update = only(wanted["UPDATE_FILE"])
        files[update] = sha256(update)
        file = mar.read(update)
        mar.verify(file, trusted[0])
        build = updates.inspect(file, values, wanted, platform, trusted)
        with open(only(platform + ".xml"), encoding="utf-8") as f:
            manifests[platform] = f.read()
        if manifests[platform] != updates.manifest(file, os.path.getsize(update), values, wanted, build):
            raise PublishError(f"{platform}.xml does not describe {wanted['UPDATE_FILE']}")
    return files, manifests


def notes(values, channel, files):
    """The text on the release page. GitHub shows a line break where there is one, so a paragraph is one line."""
    name, firefox = values["APP_NAME"], values["FIREFOX_VERSION"]
    what = ("a test version. It is not finished, and it has been tried on few computers. Please do not depend on it"
            if channel == "beta" else "a stable version")
    return "\n".join([
        f"{name} {values['BRAND_VERSION']} is {what}. It is built from Firefox {firefox}.",
        "",
        f"[What is new in this version]({values['REPOSITORY_URL']}/blob/v{values['BRAND_VERSION']}/CHANGELOG.md)",
        "",
        "**Download**",
        f"- Mac with Apple silicon: the file that ends with `macos-arm64.dmg`. Open it and drag {name} to Applications.",
        "- Windows 10 or 11, 64-bit: the file that ends with `windows-x64.zip`. Unpack it, then start "
        f"`{values['WINDOWS_EXE']}`.",
        "",
        "macOS and Windows show a warning at the first start, because this project has no paid certificate from Apple or "
        f"Microsoft. After that, {name} finds new versions of the {channel} channel by itself, or with Help > Check for "
        "Updates. The files that end with `.mar` are for that. Nobody has to download them by hand.",
        "",
        "| File | SHA-256 |",
        "| --- | --- |",
        *(f"| `{os.path.basename(path)}` | `{digest}` |" for path, digest in sorted(files.items())),
        "",
        "Source code: this repository at this version, and [Mozilla's source code of Firefox "
        f"{firefox}](https://archive.mozilla.org/pub/firefox/releases/{firefox}/source/). {name} is an independent "
        "project. It is not affiliated with or endorsed by Mozilla.",
        ""])


# ------------------------------------------------------------------- publish

def person(github):
    """Who started the workflow, under the public address that GitHub gives everybody."""
    login, number = os.environ.get("GITHUB_ACTOR", ""), os.environ.get("GITHUB_ACTOR_ID", "")
    if not login or not number.isdigit() or login.endswith("[bot]"):
        raise PublishError("a release has to be started by a person on GitHub")
    user = github.call("GET", f"{github.api}/users/{login}")
    return {"name": user.get("name") or login, "email": f"{number}+{login}@users.noreply.github.com"}


def same_workflows(github, commit):
    """GitHub refuses a release from a commit whose workflow files are not those of the default branch, if
    a workflow asks for it. Its own answer would be "Resource not accessible by integration"."""
    built, now = ({file["name"]: file["sha"] for file in github.call("GET", "/contents/.github/workflows" + ref)}
                  for ref in (f"?ref={commit}", ""))
    if built != now:
        raise PublishError("the files in .github/workflows were changed on main after this release was started, and "
                           "GitHub then refuses to publish it. Take that change back on main, choose \"Re-run failed "
                           "jobs\" here, and merge the change again afterwards")


def make_release(github, channel, values, commit, files, text):
    """The public release with exactly these files. A draft may be left from an earlier attempt."""
    tag = updates.settings(values, channel)["RELEASE_TAG"]
    facts = {"tag_name": tag, "target_commitish": commit, "name": f"{values['APP_NAME']} {values['BRAND_VERSION']}",
             "body": text, "draft": True, "prerelease": channel != "stable"}
    known = [release for release in github.call("GET", "/releases?per_page=100") if release["tag_name"] == tag]
    if len(known) > 1:
        raise PublishError(f"there are {len(known)} releases or drafts for {tag}; delete the wrong ones on GitHub")
    if not known or known[0]["draft"]:
        same_workflows(github, commit)
    if not known:
        if github.call("GET", f"/git/ref/tags/{tag}", absent=True):
            raise PublishError(f"the tag {tag} exists already")
        release = github.call("POST", "/releases", facts)
    elif known[0]["draft"]:
        release = github.call("PATCH", f"/releases/{known[0]['id']}", facts)
        for asset in release["assets"]:
            github.call("DELETE", f"/releases/assets/{asset['id']}")
    elif known[0]["target_commitish"] == commit:
        release = known[0]
    else:
        raise PublishError(f"{tag} is published already. Raise the version in engine/gecko/brand.json")
    if release["draft"]:
        for path in files:
            print(f"uploading {os.path.basename(path)}", flush=True)
            github.upload(release, path)
    there = {asset["name"]: github.fetch(f"{github.api}/repos/{github.repository}/releases/assets/{asset['id']}",
                                         login=True, Accept="application/octet-stream")
             for asset in github.call("GET", f"/releases/{release['id']}/assets?per_page=100")}
    if there != {os.path.basename(path): digest for path, digest in files.items()}:
        raise PublishError(f"the files of {tag} on GitHub are not the files that were built")
    if release["draft"]:
        github.call("PATCH", f"/releases/{release['id']}",
                    {"draft": False, "prerelease": facts["prerelease"], "make_latest": str(channel == "stable").lower()})
    print(f"public: {values['REPOSITORY_URL']}/releases/tag/{tag}", flush=True)


def publish_manifests(github, channel, values, manifests, who):
    """One commit for all platforms, or none if they are there already."""
    if all(published(github, channel, platform) == text for platform, text in manifests.items()):
        print(f"the branch {updates.BRANCH} is up to date already")
        return
    files = {f"{channel}/{platform}.xml": text for platform, text in manifests.items()}
    head = github.call("GET", f"/git/ref/heads/{updates.BRANCH}", absent=True)
    before = [head["object"]["sha"]] if head else []
    if not head:
        files["README.md"] = ABOUT_THE_BRANCH.format(**values)
    tree = {"tree": [{"path": path, "mode": "100644", "type": "blob", "content": text} for path, text in files.items()]}
    if head:
        tree["base_tree"] = github.call("GET", f"/git/commits/{before[0]}")["tree"]["sha"]
    commit = github.call("POST", "/git/commits", {
        "message": f"Offer {values['APP_NAME']} {values['BRAND_VERSION']} to the {channel} channel",
        "tree": github.call("POST", "/git/trees", tree)["sha"], "parents": before, "author": who, "committer": who})
    if head:
        github.call("PATCH", f"/git/refs/heads/{updates.BRANCH}", {"sha": commit["sha"], "force": False})
    else:
        github.call("POST", "/git/refs", {"ref": f"refs/heads/{updates.BRANCH}", "sha": commit["sha"]})
    print(f"the branch {updates.BRANCH} now offers {values['BRAND_VERSION']}", flush=True)


def publish(github, channel, values, folder, commit):
    files, manifests = collect(folder, channel, values)
    who = person(github)
    for platform, text in manifests.items():
        now = published(github, channel, platform)
        if now and now != text:
            updates.check_newer(channel, text, now)
    sums = os.path.join(folder, SUMS)
    text = notes(values, channel, files)
    with open(sums, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(f"{digest}  {os.path.basename(path)}\n" for path, digest in sorted(files.items()))
    updates_only = {path: digest for path, digest in files.items() if path.endswith(".mar")}
    make_release(github, channel, values, commit, {**files, sums: sha256(sums)}, text)
    for path, digest in updates_only.items():
        address = f"{values['REPOSITORY_URL']}/releases/download/v{values['BRAND_VERSION']}/{os.path.basename(path)}"
        if github.fetch(address, tries=6) != digest:
            raise PublishError(f"{address} is not the file that was signed")
    print("everybody can download the update files", flush=True)
    publish_manifests(github, channel, values, manifests, who)
    for platform, text in manifests.items():
        look_like_a_browser(github, updates.settings(values, channel, platform)["UPDATE_URL"], text)


def look_like_a_browser(github, address, text):
    """GitHub keeps copies of such files for five minutes, so the new one may take a moment."""
    for _ in range(40):
        try:
            if github.fetch(address) == hashlib.sha256(text.encode()).hexdigest():
                print(f"installed browsers now read the new {address}", flush=True)
                return
        except PublishError:
            pass
        time.sleep(WAIT)
    print(f"::warning::{address} still shows the old version. It should change by itself within minutes")


def main(argv, github=None):
    try:
        values = brand.load()
        repository = values["REPOSITORY_URL"].removeprefix("https://github.com/")
        here = os.environ.get("GITHUB_REPOSITORY", repository)
        if here.lower() != repository.lower():
            raise PublishError(f"browsers look for updates at {repository}, so {here} cannot publish them")
        github = github or GitHub(repository, os.environ.get("GH_TOKEN", ""))
        word, args = argv[0] if argv else "", argv[1:]
        if (word, len(args)) == ("check", 1):
            check(github, args[0], values)
        elif (word, len(args)) == ("previous", 3):
            print(previous(github, *args) or "", end="")
        elif (word, len(args)) == ("publish", 2):
            publish(github, args[0], values, args[1], os.environ["GITHUB_SHA"])
        else:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
    except (PublishError, updates.UpdateError, mar.MarError, brand.BrandError, OSError, ValueError, KeyError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
