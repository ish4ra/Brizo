"""The Media Grabber in the running browser. feature_checks.py calls the three checks in this file.

They bring a small website, which does what makes the large ones difficult:

  /post       One file with pictures and sound, only for browsers that have signed in and come from the page.
  /reel       Pictures and sound in two files on another host, and a player that loads them in parts. The list
              of the files is in the data of the page. Facebook, Instagram and Reddit work like this.
  /stream     The same as HLS: a playlist of playlists, and pieces that are parts of files.
  /film       The same as DASH.
  /lesson     HLS with pieces of H.264 and AAC that are encrypted with AES-128, HLS's own simple encryption.
  /radio      HLS with only sound. The playlist doesn't say so, but its first piece does.
  /clip       A player with a protocol of its own, which nobody else can read. It begins with a low quality, and
              remembers the one that somebody chooses. YouTube works like this.
  /song       A sound, an image, and a playlist with two languages and qualities for old and new players.
  /slow       A download that stops in the middle, for the buttons to pause and to cancel it.
  /drm-...    Media with DRM: FairPlay, Widevine, a protected file, and a player that asks for keys.

Every page is opened like any other one. The panel has to show the right buttons. A click on the first one has to be
enough, and the new file is played in the browser and compared with the original, picture by picture. No tool of the
system takes part.

The third check comes last: the browser ends in the middle of two downloads, and nothing of them may stay behind.

The samples are in tests/media/, and helpers.mjs says where they come from. Most of them are VP9 and Opus, because every
system can play these films. A Linux without FFmpeg has no H.264 and no AAC, and Firefox plays no sound file of the type
audio/mp4 there. For these, the check looks for each picture and each sound of the original in the new file.
"""
import base64
import contextlib
import gzip
import http.server
import io
import json
import os
import random
import re
import struct
import threading
import urllib.parse
import wave
import zlib

from check_tools import Server, script

SAMPLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "media")


def sample(name):
    with open(os.path.join(SAMPLES, name), "rb") as f:
        return f.read()


# ------------------------------------------------------------------------------- what the browser does

# Open a page, wait until the panel has something with exactly these buttons, click one, and wait for the file.
SAVE = """
  const [address, names, wanted = names[0]] = arguments;
  const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`);
  openTab(address);
  const button = document.getElementById("media-grabber-button");
  await until(() => button.getAttribute("badge"));
  button.click();
  const view = await until(() => shown(document, "#media-grabber-panel")[0]);
  const nameOf = choice => words(choice.querySelector(".media-choice-name"));
  const namesOf = card => shown(card, ".media-choice").map(nameOf);
  // It takes a moment until the browser knows what is in a file.
  const card = await until(() => shown(view, ".media-card").find(card => namesOf(card).join() == names.join()));
  const choice = card && shown(card, ".media-choice").find(choice => nameOf(choice) == wanted);
  await textsOf(view);
  const result = {
    badge: button.getAttribute("badge"),
    toolbar: button.closest("toolbar")?.id,
    cards: shown(view, ".media-card").map(card => ({
      title: words(card.querySelector(".media-name")),
      details: words(card.querySelector(".media-details")),
      choices: namesOf(card),
      languages: [...card.querySelectorAll(".media-languages menuitem")].map(item => item.getAttribute("label")),
    })),
  };
  if (choice) {
    const before = MediaDownloads.list(false).length;
    const card = choice.closest(".media-card");
    choice.click();
    const line = await until(() => shown(card, ".media-line.done, .media-line.failed")[0], 60);
    const [download] = MediaDownloads.list(false);  // the latest one
    result.count = MediaDownloads.list(false).length - before;
    await textsOf(card);
    result.state = line && words(line.querySelector(".media-line-state"));
    result.path = line?.classList.contains("done") && download?.succeeded ? download.target.path : null;
    result.error = download?.problem?.id ?? (download?.error ? String(download.error) : null);
  }
  view.closest("panel").hidePopup();
  return result;
"""

# The website is slow, and holds back the second half of a file until somebody asks for /go-on.
STOP_AND_GO = """
  const [address, wanted, folder] = arguments;
  const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`);
  const list = () => MediaDownloads.list(false);
  const files = async () => (await IOUtils.getChildren(folder)).map(PathUtils.filename).sort();
  const tell = what => fetch(new URL(what, address));
  await tell("/hold");
  openTab(address);
  const button = document.getElementById("media-grabber-button");
  await until(() => button.getAttribute("badge"));
  button.click();
  const view = await until(() => shown(document, "#media-grabber-panel")[0]);
  const choice = await until(() => shown(view, ".media-choice").find(choice => words(choice).startsWith(wanted)));
  const card = choice.closest(".media-card");
  const press = name => shown(card, `.media-line [data-l10n-id="media-${name}"]`)[0].click();
  const progress = () => shown(card, ".media-line progress")[0]?.value ?? 0;
  const before = {files: await files(), downloads: list().length};

  choice.click();
  await until(() => progress() > 20);
  const half = progress();
  const state = words(shown(card, ".media-line-state")[0]);
  press("cancel");
  await until(() => list().length == before.downloads);
  await sleep(500);
  const isGone = (await files()).join() == before.files.join() && list().length == before.downloads;

  choice.click();
  await until(() => progress() > 20);
  press("pause");
  await until(() => shown(card, ".media-line.paused")[0]);
  const paused = {stopped: list()[0].stopped, buttons: shown(card, ".media-line moz-button").map(b => b.dataset.l10nId)};
  await tell("/go-on");
  press("resume");
  await until(() => shown(card, ".media-line.done, .media-line.failed")[0]);
  const [{succeeded, target}] = list();
  view.closest("panel").hidePopup();
  return {half, state, isGone, paused, path: succeeded ? target.path : null};
"""

# What the panel says about media with DRM, and what happens if something else asks for it.
REFUSE = """
  const [address, folder] = arguments;
  const {MediaDetector} = load(`${OWN}media/MediaDetector.sys.mjs`);
  const {MediaDownloads, toMediaError} = load(`${OWN}media/MediaDownloads.sys.mjs`);
  const wantsKeys = address.endsWith("/drm-player");
  if (wantsKeys && !Services.prefs.getBoolPref("media.eme.enabled", false)) {
    // Without DRM, which is off on Linux until somebody wants it, ClearKey isn't loaded either.
    const path = PathUtils.join(Services.dirsvc.get("GreD", Ci.nsIFile).path, "gmp-clearkey", "0.1");
    const plugins = Cc["@mozilla.org/gecko-media-plugin-service;1"].getService(Ci.mozIGeckoMediaPluginChromeService);
    plugins.addPluginDirectory(path);
  }
  openTab(address);
  const tab = gBrowser.selectedBrowser.browsingContext;
  const keys = wantsKeys ? await until(() => gBrowser.contentTitle.match(/^With(out)? keys$/)?.[0]) : null;
  if (keys == "Without keys") {
    // ClearKey can't start on this computer, so this is what the browser would say about it.
    const said = JSON.stringify({status: "cdm-created", keySystem: "org.w3.clearkey"});
    const code = `Services.obs.notifyObservers(content, "mediakeys-request", ${JSON.stringify(said)});`;
    gBrowser.selectedBrowser.messageManager.loadFrameScript(`data:,${encodeURIComponent(code)}`, false);
  }
  document.getElementById("media-grabber-button").click();
  const view = await until(() => shown(document, "#media-grabber-panel")[0]);
  await until(() => shown(view, ".media-card.protected")[0]);
  const found = MediaDetector.get(tab);
  const items = MediaDetector.itemsOf(tab);
  const answers = [];
  for (const item of items) {
    for (const choice of [...item.choices, {id: "file", sources: found.streams.map(stream => ({stream, kinds: ["video"]}))}]) {
      try {
        const download = await MediaDownloads.save(window, found, item, choice, {name: "protected"});
        await until(() => download.stopped);
        answers.push(download.succeeded ? "saved" : download.problem?.id);
        await MediaDownloads.remove(download);
      } catch (error) {
        answers.push(toMediaError(error).id);
      }
    }
  }
  await textsOf(view);
  const result = {
    keys,
    cards: shown(view, ".media-card").map(card => words(card.querySelector(".media-details"))),
    buttons: shown(view, ".media-choice").map(words),
    answers,
    files: (await IOUtils.getChildren(folder)).map(PathUtils.filename),
  };
  view.closest("panel").hidePopup();
  return result;
"""

# Clicks the only image of the page, and says what the list of downloads knows.
SAVE_IMAGE = """
  const [address] = arguments;
  const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`);
  openTab(address);
  await until(() => gBrowser.contentTitle.startsWith("Waves"));
  document.getElementById("media-grabber-button").click();
  const view = await until(() => shown(document, "#media-grabber-panel")[0]);
  const fold = await until(() => shown(view, ".media-fold").at(-1));
  if (!fold) {
    return {path: null};
  }
  fold.open = true;
  const image = await until(() => shown(view, ".media-image")[0]);
  const before = MediaDownloads.list(false).length;
  image?.click();
  await until(() => MediaDownloads.list(false).length > before);
  const [download] = MediaDownloads.list(false);
  await until(() => download?.stopped);
  const languages = await until(async () => {
    await textsOf(view);
    return shown(view, ".media-card").map(card => ({
      choices: shown(card, ".media-choice").map(choice => words(choice.querySelector(".media-choice-name"))),
      languages: [...card.querySelectorAll(".media-languages menuitem")].map(item => item.getAttribute("label")),
    })).find(({languages}) => languages.length);
  });
  view.closest("panel").hidePopup();
  return {path: download?.succeeded ? download.target.path : null, ...languages};
"""

COMPARE = """
  const [address] = arguments;
  openTab(address);
  const text = await until(() => gBrowser.contentTitle.startsWith("{") && gBrowser.contentTitle, 40);
  return text ? JSON.parse(text) : {error: "The page with both films gave no answer."};
"""

# One download that ends, and two that can't, because the website keeps back half of every film.
BEGIN = """
  const [address, folder, done, all] = arguments;
  const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`);
  const files = async () => (await IOUtils.getChildren(folder)).map(PathUtils.filename).sort();
  const save = async page => {
    openTab(address + page);
    const button = document.getElementById("media-grabber-button");
    await until(() => button.getAttribute("badge"));
    button.click();
    const view = await until(() => shown(document, "#media-grabber-panel")[0]);
    (await until(() => shown(view, ".media-choice")[0])).click();
    view.closest("panel").hidePopup();
  };
  openTab(`${address}/`);
  await until(() => gBrowser.contentTitle == "Signed in");
  await save("/post");
  await until(() => MediaDownloads.list(false).some(({succeeded, target}) => succeeded && PathUtils.filename(target.path) == done));
  await fetch(`${address}/hold`);
  await save("/slow");
  await save("/stream");
  await until(async () => (await files()).join() == all.join());
  // The browser asks whether it should really end. That is the button for it.
  Services.obs.addObserver(({Dialog}) => Dialog.ui.button0.click(), "common-dialog-loaded");
  return files();
"""

USE_FOLDER = """
  const [folder] = arguments;
  if (folder) {
    Services.prefs.setStringPref("browser.download.dir", folder);
    Services.prefs.setIntPref("browser.download.folderList", 2);
  } else {
    const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`);
    for (const download of MediaDownloads.list(false)) {
      await MediaDownloads.remove(download);
    }
    Services.prefs.clearUserPref("browser.download.dir");
    Services.prefs.clearUserPref("browser.download.folderList");
  }
"""

ENCRYPT = """
  const [key, first, pieces] = arguments;
  const secret = await crypto.subtle.importKey("raw", Uint8Array.fromBase64(key), "AES-CBC", false, ["encrypt"]);
  return Promise.all(pieces.map(async (piece, i) => {
    const iv = new Uint8Array(16);  // the number of the piece, if the playlist says nothing else
    iv[15] = first + i;
    const data = await crypto.subtle.encrypt({name: "AES-CBC", iv}, secret, Uint8Array.fromBase64(piece));
    return new Uint8Array(data).toBase64();
  }));
"""

# The optional program that asks yt-dlp needs Python, which this test runs with.
ASK_HELPER = """
  const {MediaHost} = load(`${OWN}media/MediaHost.sys.mjs`);
  // Somebody installs a program while the browser runs: only Windows' own list has its folder then.
  const known = Services.env.get("PATH");
  Services.env.set("PATH", "");
  const {path} = await MediaHost.check({again: true});
  Services.env.set("PATH", known);
  const seesNewFolders = Services.appinfo.OS != "WINNT" || /\\\\system32(;|$)/i.test(path);
  const {python, tools} = await MediaHost.check({again: true});
  const {downloads} = await MediaHost.ask("status");
  await MediaHost.close();
  return {python, tools, downloads, seesNewFolders};
"""


# --------------------------------------------------------------------------------------- the website

def boxes(data):
    """[(name, first byte, length)] of an MP4 file."""
    at, found = 0, []
    while at < len(data):
        length, name = struct.unpack(">I4s", data[at:at + 8])
        found.append((name.decode(), at, length))
        at += length
    return found


def parts_of(name):
    """Where the parts of a file with pictures or sound are, as [first, last] byte: {init, index, pieces}. `starts` are the
    seconds when the pieces begin."""
    data = sample(name)
    found = boxes(data)
    first, length = next((at, length) for kind, at, length in found if kind == "sidx")
    begins = [at for kind, at, _ in found if kind == "moof"]
    ends = [at + length - 1 for kind, at, length in found if kind == "mdat"]
    [scale] = struct.unpack_from(">I", data, first + 16)
    # At the end of the index, each piece has 12 bytes. Its duration is in the middle of them.
    durations = [struct.unpack_from(">I", data, first + length - 12 * i + 4)[0] / scale for i in range(len(begins), 0, -1)]
    return {"init": [0, first - 1], "index": [first, first + length - 1], "pieces": [list(piece) for piece in zip(begins, ends)],
            "starts": [round(sum(durations[:i]), 3) for i in range(len(durations))]}


def track(name, kind):
    return {"file": name, "type": kind, **parts_of(name)}


PICTURES = track("web-pictures.mp4", 'video/mp4; codecs="vp09.00.10.08"')
SOUND = track("web-sound.mp4", 'audio/mp4; codecs="opus"')
LEVELS = {"small": PICTURES, "tiny": track("web-low.mp4", PICTURES["type"])}  # YouTube's names for 240p and 144p
SECONDS = 4

# Every player loads its pieces in a way of its own.
PLAYER = """<video controls muted autoplay loop width="640" height="360"></video><script>
const load = {
  // The part is in the address.
  reel: async (file, [first, last]) => fetch(`${CDN}/media/${file}?bytestart=${first}&byteend=${last}`),
  stream: async (file, [first, last]) => fetch(`/media/${file}`, {headers: {Range: `bytes=${first}-${last}`}}),
  // The server sends the player to another host.
  moved: async (file, [first, last]) => fetch(`/moved/${file}`, {headers: {Range: `bytes=${first}-${last}`}}),
  clip: async (file, part) => fetch("/own-protocol", {method: "POST", body: JSON.stringify({file, part})}),
};
const read = {clip: data => data.slice(4).map(byte => byte ^ 0x5a)};
const once = (target, type) => new Promise(done => target.addEventListener(type, done, {once: true}));
async function open(types) {
  const source = new MediaSource();
  document.querySelector("video").src = URL.createObjectURL(source);
  await once(source, "sourceopen");
  // Without AAC, Firefox takes no audio/mp4 at all, but it takes the same file under another name.
  const nameOf = type => (MediaSource.isTypeSupported(type) ? type : type.replace("audio/", "video/"));
  const buffers = types.map(type => source.addSourceBuffer(nameOf(type)));
  source.duration = SECONDS;
  return {source, buffers};
}
async function add(buffer, way, file, part) {
  const answer = await load[way](file, part);
  const data = new Uint8Array(await answer.arrayBuffer());
  while (buffer.updating) {
    await once(buffer, "updateend");
  }
  buffer.appendBuffer(read[way]?.(data) ?? data);
  await once(buffer, "updateend");
}
async function play(way, tracks) {
  const {source, buffers} = await open(tracks.map(({type}) => type));
  await Promise.all(tracks.map(async ({file, init, pieces}, i) => {
    for (const piece of [init, ...pieces]) {
      await add(buffers[i], way, file, piece);
    }
  }));
  source.endOfStream();
}
// Loads what is missing where it plays. It takes two pieces with pictures until somebody's choice of the quality counts.
async function playInLevels(way, [levels, sound]) {
  const [video, player] = ["video", "#movie_player"].map(name => document.querySelector(name));
  const names = Object.keys(levels);
  let quality = (localStorage["yt-player-quality"] ??= names.at(-1));
  let count = 0;
  player.getAvailableQualityLevels = () => [...names, "auto"];
  player.getPlaybackQuality = () => (count > 2 ? quality : names.at(-1));
  player.setPlaybackQualityRange = name => (quality = localStorage["yt-player-quality"] = name);
  const {buffers} = await open([levels[quality].type, sound.type]);
  buffers.forEach(async (buffer, i) => {
    for (let last = null; ; ) {
      let time = video.currentTime;
      for (let j = 0; j < buffer.buffered.length; j++) {
        const isThere = buffer.buffered.start(j) <= time + 0.1 && buffer.buffered.end(j) > time;
        time = isThere ? buffer.buffered.end(j) : time;
      }
      if (time > SECONDS - 0.1) {
        await new Promise(done => setTimeout(done, 50));
        continue;
      }
      const track = i ? sound : levels[count++ < 2 ? names.at(-1) : quality];
      if (track != last) {
        await add(buffer, way, track.file, track.init);
        last = track;
      }
      await add(buffer, way, track.file, track.pieces[track.starts.findLastIndex(start => start <= time + 0.01)]);
    }
  });
}
""".replace("SECONDS", str(SECONDS))


def player(way, before="", host="", play="play", tracks=(PICTURES, SOUND)):
    code = PLAYER.replace("${CDN}", host)
    return f"{code}(async () => {{ {before} await {play}({json.dumps(way)}, {json.dumps(tracks)}); }})();</script>"


def manifest(folder, protection=""):
    """A manifest for DASH."""
    def track(kind, name, parts, about):
        first, last = parts["index"]
        return (f'<AdaptationSet contentType="{kind}">{protection}<Representation id="{kind}" bandwidth="90000" {about}>'
                f'<BaseURL>{folder}{name}</BaseURL><SegmentBase indexRange="{first}-{last}">'
                f'<Initialization range="0-{first - 1}"/></SegmentBase></Representation></AdaptationSet>')
    return (f'<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" xmlns:cenc="urn:mpeg:cenc:2013" type="static" '
            f'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011" mediaPresentationDuration="PT{SECONDS}S"><Period>'
            + track("video", "web-pictures.mp4", PICTURES, 'mimeType="video/mp4" codecs="vp09.00.10.08" width="320" height="180"')
            + track("audio", "web-sound.mp4", SOUND, 'mimeType="audio/mp4" codecs="opus" audioSamplingRate="48000"')
            + "</Period></MPD>")


def playlist(name, parts):
    """A playlist for HLS whose pieces are parts of one file."""
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:1", "#EXT-X-PLAYLIST-TYPE:VOD",
             f'#EXT-X-MAP:URI="{name}",BYTERANGE="{parts["init"][1] + 1}@0"']
    for first, last in parts["pieces"]:
        lines += ["#EXTINF:1.0,", f"#EXT-X-BYTERANGE:{last - first + 1}@{first}", name]
    return "\n".join([*lines, "#EXT-X-ENDLIST", ""])


HLS = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="sound",NAME="English",LANGUAGE="en",DEFAULT=YES,URI="sound.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=120000,RESOLUTION=320x180,CODECS="vp09.00.10.08,opus",AUDIO="sound"
pictures.m3u8
"""
LANGUAGES = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="English",LANGUAGE="en",DEFAULT=YES,URI="english.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Français",LANGUAGE="fr-ca",URI="french.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=9000000,RESOLUTION=1920x1080,CODECS="hvc1.1.6.L120.90,ac-3",AUDIO="a"
1080-for-new-players.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2",AUDIO="a"
1080.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,CODECS="avc1.64001f,mp4a.40.2",AUDIO="a"
720.m3u8
"""
FIRST_PIECE = 7  # Playlists of long films seldom begin with 0.
ENCRYPTED = f"""#EXTM3U
#EXT-X-TARGETDURATION:1
#EXT-X-MEDIA-SEQUENCE:{FIRST_PIECE}
#EXT-X-KEY:METHOD=AES-128,URI="secret.key"
""" + "".join(f"#EXTINF:1.0,\npiece{i}.ts\n" for i in range(3)) + "#EXT-X-ENDLIST\n"
KEY = bytes(range(16))
FAIRPLAY = """#EXTM3U
#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://made-up",KEYFORMAT="com.apple.streamingkeydelivery"
#EXTINF:4,
piece.ts
#EXT-X-ENDLIST
"""
WIDEVINE = ('<ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011" value="cenc" cenc:default_KID="00000000-0000-0000-0000-000000000001"/>'
            '<ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>')
# ClearKey is a part of every browser, and asks for its keys in the same way as real DRM.
ASK_FOR_KEYS = """
  const wish = [{initDataTypes: ["cenc"], videoCapabilities: [{contentType: 'video/mp4; codecs="vp09.00.10.08"'}]}];
  try {
    const access = await navigator.requestMediaKeySystemAccess("org.w3.clearkey", wish);
    await document.querySelector("video").setMediaKeys(await access.createMediaKeys());
    document.title = "With keys";
  } catch {
    document.title = "Without keys";
  }
"""

# Both films are played and compared. The title says what was found, because the test can read it from outside.
COMPARING = """<!doctype html><meta charset="utf-8"><title>Comparing</title><script>
const about = new URL(location).searchParams;
const [original, saved] = about.getAll("film");
async function pictures(address, seconds) {
  const video = document.createElement("video");
  video.muted = true;
  video.src = address;
  await new Promise((done, fail) => {
    video.onloadeddata = done;
    video.onerror = () => fail(video.error);
  });
  const {videoWidth: width, videoHeight: height, duration} = video;
  const canvas = new OffscreenCanvas(width || 1, height || 1).getContext("2d", {willReadFrequently: true});
  const shots = [];
  // Never at the moment when one picture follows another: the films have 10 and 12 a second.
  for (let time = 0.04; width && time < seconds; time += 0.5) {
    video.currentTime = time;
    await new Promise(done => (video.onseeked = done));
    if (video.videoWidth != width) {
      throw new Error(`the pictures are ${width} points wide, but ${video.videoWidth} after ${time} seconds`);
    }
    canvas.drawImage(video, 0, 0);
    shots.push(canvas.getImageData(0, 0, width, height).data);
  }
  return {width, height, duration, shots};
}
async function sound(address) {
  const data = await (await fetch(address)).arrayBuffer();
  const buffer = await new OfflineAudioContext(1, 1, 48000).decodeAudioData(data);
  const samples = buffer.getChannelData(0);
  const crossings = samples.filter((value, i) => value >= 0 && samples[i - 1] < 0).length;
  return {seconds: buffer.duration, hertz: Math.round(crossings / buffer.duration)};
}
const isShown = type => document.createElement("video").canPlayType(type) != "";
(async () => {
  if (!isShown(about.get("type"))) {
    return {cannotPlay: true};
  }
  const seconds = Number(about.get("seconds"));
  const [a, b] = [await pictures(original, seconds), await pictures(saved, seconds)];
  const differences = a.shots.map((shot, i) => {
    const other = b.shots[i];
    const isAlike = other?.length == shot.length;
    return isAlike ? shot.reduce((sum, value, j) => sum + Math.abs(value - other[j]), 0) / shot.length : 255;
  });
  const describe = async ({shots, ...film}, address) => ({...film, shots: shots.length, ...await sound(address)});
  return {
    original: await describe(a, original),
    saved: await describe(b, saved),
    difference: Math.max(0, ...differences),
    remembered: localStorage["yt-player-quality"],
  };
})().catch(error => ({error: String(error?.message || error)})).then(result => (document.title = JSON.stringify(result)));
</script>"""


def silence():
    """One second of silence as a .wav file, which every system can play."""
    data = io.BytesIO()
    with wave.open(data, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(bytes(16000))
    return data.getvalue()


def picture(width=80, height=60):
    """A .png file that is not too small to be of interest."""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    noise = random.Random(1)
    rows = b"".join(b"\0" + noise.randbytes(3 * width) for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


HTML, MP4, M3U8, MPD = "text/html; charset=utf-8", "video/mp4", "application/vnd.apple.mpegurl", "application/dash+xml"


def page(title, body, count=""):
    """`count` is the number of new messages, which many websites have in front of the title."""
    return HTML, f'<!doctype html><meta charset="utf-8"><title>{count}{title}</title><h1>{title}</h1>{body}'.encode()


def fetching(address):
    return f'await (await fetch("{address}")).text();'


MOVED = "moved"  # The content is the address where a file is now.


def pages(port):
    """{path: (type, content)}. Everything in /media/ and /moved/ is only for browsers that have signed in."""
    cdn = f"http://localhost:{port}"
    data = json.dumps({"video": {"dash_manifest_xml_string": manifest(f"{cdn}/media/")}}).replace("<", "\\u003C")
    lists = "".join(fetching(f"/hls/{name}.m3u8") for name in ("master", "pictures", "sound"))
    return {
        "/": page("Signed in", ""),
        "/post": page("Sunset at the sea", '<video src="/media/478123905_612093_n.mp4" controls muted autoplay loop></video>', "(2) "),
        "/reel": page("Surfing before breakfast", f'<script type="application/json">{data}</script>' + player("reel", host=cdn)),
        "/stream": page("The harbour at night", player("moved", lists)),
        "/film": page("A walk along the cliffs", player("stream", fetching("/media/film.mpd"))),
        "/lesson": page("Reading the wind", f"<script>(async () => {{ {fetching('/media/lesson.m3u8')} }})();</script>"),
        "/radio": page("News from the lighthouse", f"<script>(async () => {{ {fetching('/hls/sound.m3u8')} }})();</script>"),
        "/clip": page("How to tie a bowline",
                      f'<div id="movie_player">{player("clip", play="playInLevels", tracks=(LEVELS, SOUND))}</div>'),
        "/song": page("Waves and gulls", '<audio src="/media/gulls.wav" preload="auto" controls></audio><img src="/media/gull.png">'
                      f"<script>(async () => {{ {fetching('/hls/languages.m3u8')} }})();</script>"),
        "/slow": page("Slow water", '<video src="/media/478123906_612094_n.mp4" controls muted autoplay></video>'),
        "/drm-fairplay": page("A stream with FairPlay", f"<script>(async () => {{ {fetching('/hls/fairplay.m3u8')} }})();</script>"),
        "/drm-widevine": page("A stream with Widevine", f"<script>(async () => {{ {fetching('/media/widevine.mpd')} }})();</script>"),
        "/drm-file": page("A protected file", '<video src="/media/protected.mp4" controls muted autoplay></video>'),
        "/drm-player": page("A player with keys", player("stream", ASK_FOR_KEYS)),
        "/compare": (HTML, COMPARING.encode()),
        "/media/478123905_612093_n.mp4": (MP4, sample("web.mp4")),
        "/media/478123906_612094_n.mp4": (MP4, sample("web.mp4")),
        "/media/web-pictures.mp4": (MP4, sample("web-pictures.mp4")),
        "/media/web-sound.mp4": ("audio/mp4", sample("web-sound.mp4")),
        "/media/protected.mp4": (MP4, sample("web.mp4").replace(b"vp09", b"encv", 1)),
        "/media/film.mpd": (MPD, manifest("").encode()),
        "/media/widevine.mpd": (MPD, manifest("", WIDEVINE).encode()),
        "/media/lesson.m3u8": (M3U8, ENCRYPTED.encode()),
        "/media/secret.key": ("application/octet-stream", KEY),
        "/media/gulls.wav": ("audio/wav", silence()),
        "/media/gull.png": ("image/png", picture()),
        "/originals/web.mp4": (MP4, sample("web.mp4")),
        "/originals/film.mp4": (MP4, sample("film.mp4")),
        "/originals/web-sound.mp4": ("audio/mp4", sample("web-sound.mp4")),
        "/hls/master.m3u8": (M3U8, HLS.encode()),
        # The playlists have moved, their pieces are where they are now, and from there it goes on to the other host.
        "/hls/pictures.m3u8": (MOVED, "/moved/pictures.m3u8"),
        "/hls/sound.m3u8": (MOVED, "/moved/sound.m3u8"),
        "/moved/pictures.m3u8": (M3U8, playlist("web-pictures.mp4", PICTURES).encode()),
        "/moved/sound.m3u8": (M3U8, playlist("web-sound.mp4", SOUND).encode()),
        "/moved/web-pictures.mp4": (MOVED, f"{cdn}/media/web-pictures.mp4"),
        "/moved/web-sound.mp4": (MOVED, f"{cdn}/media/web-sound.mp4"),
        "/hls/languages.m3u8": (M3U8, LANGUAGES.encode()),
        "/hls/fairplay.m3u8": (M3U8, FAIRPLAY.encode()),
    }


COMPRESSED = {"/hls/languages.m3u8"}  # the way that many servers send texts
COOKIE = "session=made-up"


class Request(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def do_GET(self):  # noqa: N802
        site, (path, _, query) = self.server, self.path.partition("?")
        if path in ("/hold", "/go-on"):
            (site.goes_on.clear if path == "/hold" else site.goes_on.set)()
            return self.answer(200, "text/plain", b"")
        kind, content = site.pages.get(path) or self.saved_file(path) or (None, b"")
        if not kind:
            return self.answer(404, "text/plain", b"")
        if path.startswith(("/media/", "/moved/")) and not self.may_have(path):
            site.refused.append(self.path)
            return self.answer(403, "text/plain", b"")
        if kind == MOVED:
            return self.answer(302, "text/plain", b"", {"Location": content})
        headers = {"Set-Cookie": f"{COOKIE}; Path=/; HttpOnly; SameSite=Lax"} if path == "/" else {}
        if path in COMPRESSED:
            return self.answer(200, kind, gzip.compress(content), {"Content-Encoding": "gzip"})
        half = len(content) // 2 if kind in (MP4, "audio/mp4") else None
        wish = re.fullmatch(r"bytestart=(\d+)&byteend=(\d+)", query)
        if wish:
            return self.answer(200, kind, content[int(wish[1]):int(wish[2]) + 1], half=half - int(wish[1]))
        wish = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if wish:
            first, last = int(wish[1]), min(int(wish[2] or len(content)), len(content) - 1)
            headers["Content-Range"] = f"bytes {first}-{last}/{len(content)}"
            return self.answer(206, kind, content[first:last + 1], headers, half and half - first)
        return self.answer(200, kind, content, {**headers, "Accept-Ranges": "bytes"}, half)

    def do_POST(self):  # noqa: N802
        wish = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.is_signed_in():
            self.server.refused.append(self.path)
            return self.answer(403, "text/plain", b"")
        first, last = wish["part"]
        data = sample(os.path.basename(wish["file"]))[first:last + 1]
        return self.answer(200, "application/vnd.made-up", b"own1" + bytes(byte ^ 0x5A for byte in data))

    def is_signed_in(self):
        return COOKIE in self.headers.get("Cookie", "")

    def may_have(self, path):
        """The files of /reel and /stream come from another host, which has no cookies, but wants to know the page."""
        host = f"http://127.0.0.1:{self.server.server_address[1]}/"
        if self.headers["Host"].startswith("localhost"):
            return self.headers.get("Referer", "").startswith(host)
        return self.is_signed_in() and self.headers.get("Referer", "").startswith(host)

    def saved_file(self, path):
        """What the browser has saved, for the comparison."""
        folder, _, name = path.removeprefix("/").partition("/")
        file = os.path.join(self.server.folder, os.path.basename(urllib.parse.unquote(name)))
        if folder != "saved" or not os.path.isfile(file):
            return None
        with open(file, "rb") as f:
            return MP4, f.read()

    def answer(self, status, kind, content, headers=None, half=None):
        """`half`: where the second half of a film begins. After /hold, the first one needs a second, and this one waits
        for /go-on."""
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": len(content), "Access-Control-Allow-Origin": "*",
                            "Cache-Control": "no-store", **(headers or {})}.items():
            self.send_header(name, str(value))
        self.end_headers()
        with contextlib.suppress(ConnectionError):
            goes_on = self.server.goes_on
            if half is not None and len(content) > half and not goes_on.is_set():
                half, sent = max(half, 0), 0
                for i in range(1, 11):
                    self.wfile.write(content[sent:half * i // 10])
                    sent = half * i // 10
                    goes_on.wait(0.1)
                goes_on.wait(30)
                content = content[half:]
            self.wfile.write(content)

    def log_message(self, *_):
        pass


class Website(Server):
    def __init__(self, folder):
        super().__init__(Request)
        self.folder, self.refused = folder, []
        self.goes_on = threading.Event()
        self.goes_on.set()
        self.pages = pages(self.port)

    def __exit__(self, *_):
        self.goes_on.set()
        super().__exit__()


# ----------------------------------------------------------------------------------------- the checks

# The originals for the comparison: (name, type, seconds)
WEB = ("web.mp4", 'video/mp4; codecs="vp09.00.10.08, opus"', SECONDS)
H264 = ("film.mp4", 'video/mp4; codecs="avc1.4D400A, mp4a.40.2"', 3)
# page: (names of the buttons, name of the new file, original)
FILMS = {
    "/post": (["180p", "Sound"], "Sunset at the sea.mp4", WEB),
    "/reel": (["180p", "Sound"], "Surfing before breakfast.mp4", WEB),
    "/stream": (["180p", "Sound"], "The harbour at night.mp4", WEB),
    "/film": (["180p", "Sound"], "A walk along the cliffs.mp4", WEB),
    "/lesson": (["Save", "Sound"], "Reading the wind.mp4", H264),
    "/clip": (["240p", "144p", "Sound"], "How to tie a bowline.mp4", WEB),
}
# For the last button of each page
SOUNDS = {"/reel": (["180p", "Sound"], "Surfing before breakfast.m4a"), "/radio": (["Save"], "News from the lighthouse.m4a")}
HALF_A_TONE = 13  # Hz, for the tone of 440 Hz in all samples


def compare(m, site, original, name, kind, seconds):
    """What the page with both films says about a file that the browser has saved."""
    query = urllib.parse.urlencode({"film": [f"/originals/{original}", f"/saved/{name}"], "type": kind, "seconds": seconds}, doseq=True)
    return m.chrome_js(script(COMPARE), [f"{site.address}/compare?{query}"])


def differences(found):
    """What is wrong with a new film, after COMPARING has looked at it and at the original."""
    if found.get("error"):
        return [f"it can't be played: {found['error']}"]
    old, new = found["original"], found["saved"]
    problems = [f"{name} is {new[name]}, not {old[name]}" for name in ("width", "height", "shots") if new[name] != old[name]]
    problems += [f"{name} is {new[name]:.2f}, not {old[name]:.2f}" for name in ("duration", "seconds") if abs(new[name] - old[name]) > 0.15]
    if abs(new["hertz"] - old["hertz"]) > HALF_A_TONE:
        problems.append(f"the tone has {new['hertz']} Hz, not {old['hertz']}")
    # The same decoder gives the same pictures. A browser may add a little noise against recognition.
    if found["difference"] > 2:
        problems.append(f"the pictures differ by {found['difference']:.1f} of 255")
    return problems


def parts_of_lesson():
    """All pictures and sounds of the encrypted pieces."""
    units = [unit for unit in re.split(rb"\0\0\0?\x01", sample("pictures.h264")) if unit and unit[0] & 31 in (1, 5)]
    frames, sound, at = [], sample("sound.aac"), 0
    while at < len(sound):
        length = (sound[at + 3] & 3) << 11 | sound[at + 4] << 3 | sound[at + 5] >> 5
        frames.append(sound[at + 7:at + length])
        at += length
    return {"pictures": units, "parts of the sound": frames}


def parts_of_sound():
    data = sample("web-sound.mp4")
    return {"parts of the sound": [data[at + 8:at + length] for kind, at, length in boxes(data) if kind == "mdat"]}


def missing_parts(film, expected):
    """Are all parts in the new file, byte for byte and in the right order? This also shows it where nothing can play it."""
    problems = []
    for name, parts in expected.items():
        at, count = 0, 0
        for part in parts:
            place = film.find(part, at)
            count += place >= 0
            at = max(at, place)
        if count != len(parts):
            problems.append(f"{count} of {len(parts)} {name} have arrived")
    return problems


def save_film(m, site, path):
    """(problems, short description)."""
    names, name, (original, kind, seconds) = FILMS[path]
    found = m.chrome_js(script(SAVE), [site.address + path, names])
    card = found["cards"][0] if len(found["cards"]) == 1 else None
    if not card or found["badge"] != "1" or found["toolbar"] != "nav-bar":
        return [f"the button counts {found['badge']}, and the panel shows {found['cards']}"], ""
    if not found.get("path"):
        return [f"nothing was saved: {found.get('state')} {found.get('error')}; the panel shows {card}"], ""
    problems = []
    if os.path.basename(found["path"]) != name or card["title"] != name.rpartition(".")[0]:
        problems.append(f"{card['title']!r} was saved as {os.path.basename(found['path'])!r}")
    with open(found["path"], "rb") as f:
        film = f.read()
    if path == "/post":
        return problems + ([] if film == sample(original) else ["it is not the file of the website"]), "byte for byte"
    if original == H264[0]:
        problems += missing_parts(film, parts_of_lesson())
    result = compare(m, site, original, name, kind, seconds)
    if result.get("cannotPlay"):
        if original != H264[0]:
            problems.append("nobody knows how it plays, because this browser can't play VP9")
        return problems, "has all pictures and sounds; H.264 can't be played on this computer"
    if path == "/clip" and result.get("remembered", "tiny") != "tiny":
        problems.append(f"the player will choose {result['remembered']} for the next video as well")
    return problems + differences(result), f"plays like the original ({result.get('difference', 255):.1f} of 255)"


def media_grabber(m, shoot, folder):
    folder = os.path.join(folder, "saved")
    os.makedirs(folder)
    problems, seen = [], []
    with Website(folder) as site:
        m.chrome_js(script(USE_FOLDER), [folder])
        pieces = m.chrome_js(script(ENCRYPT), [base64.b64encode(KEY).decode(), FIRST_PIECE, [
            base64.b64encode(sample(f"piece{i}.ts")).decode() for i in range(3)]])
        site.pages |= {f"/media/piece{i}.ts": ("video/mp2t", base64.b64decode(piece)) for i, piece in enumerate(pieces)}
        m.chrome_js(script("openTab(arguments[0]); await until(() => gBrowser.contentTitle == 'Signed in');"), [site.address + "/"])
        for path in FILMS:
            wrong, about = save_film(m, site, path)
            if wrong:
                shoot(f"media{path.replace('/', '-')}")
            problems += [f"{path}: {problem}" for problem in wrong]
            seen.append(f"{path} {about}")
        for check in (only_sound, sound_and_image, stop_and_go):
            wrong, about = check(m, site, folder)
            problems += wrong
            seen.append(about)
        # Players also ask for what they can't have, but not here.
        problems += [f"asked without the session or the page: {address}" for address in sorted(set(site.refused))]
        m.chrome_js(script(USE_FOLDER), [None])
    helper = m.chrome_js(script(ASK_HELPER))
    if helper["downloads"] != []:
        problems.append(f"the optional program gave a wrong answer: {helper['downloads']}")
    if not helper["seesNewFolders"]:
        problems.append("programs that are installed while the browser runs are not found")
    return problems, "; ".join(seen)


def only_sound(m, site, folder):
    """The sound of a film that has it in a file of its own, and a stream that has nothing else."""
    problems = []
    for path, (names, name) in SOUNDS.items():
        found = m.chrome_js(script(SAVE), [site.address + path, names, names[-1]])
        if not found.get("path"):
            problems.append(f"only the sound of {path}: {found}")
            continue
        with open(found["path"], "rb") as f:
            wrong = missing_parts(f.read(), parts_of_sound())
        if os.path.basename(found["path"]) != name:
            wrong.append(f"it is called {os.path.basename(found['path'])}")
        result = compare(m, site, "web-sound.mp4", os.path.basename(found["path"]), 'audio/mp4; codecs="opus"', SECONDS)
        if not result.get("cannotPlay"):
            wrong += differences(result)
        problems += [f"only the sound of {path}: {problem}" for problem in wrong]
    return problems, "only the sound: " + ", ".join(name for _, name in SOUNDS.values())


def sound_and_image(m, site, folder):
    """Two files, which arrive as they are, and the languages and qualities of a playlist."""
    found, problems = m.chrome_js(script(SAVE_IMAGE), [site.address + "/song"]), []
    if found.get("choices") != ["1080p", "720p", "Sound"] or found.get("languages") != ["Usual language", "English", "French (Canada)"]:
        problems.append(f"the qualities and languages are {found.get('choices')} and {found.get('languages')}")
    song = m.chrome_js(script(SAVE), [site.address + "/song", ["Save"]])
    for what, path, name in (("image", found["path"], "gull.png"), ("sound", song.get("path"), "gulls.wav")):
        content = None
        if path:
            with open(path, "rb") as f:
                content = f.read()
        if content != site.pages[f"/media/{name}"][1]:
            problems.append(f"the {what} was not saved: {path}")
    return problems, "a sound and an image, byte for byte"


def stop_and_go(m, site, folder):
    """The buttons to cancel, to pause and to go on."""
    found, problems = m.chrome_js(script(STOP_AND_GO), [site.address + "/slow", "180p", folder]), []
    if not 20 < found["half"] <= 50 or " of 56.6 KB" not in found["state"]:
        problems.append(f"after half of the file, the panel says {found['half']} %, {found['state']!r}")
    if not found["isGone"]:
        problems.append("a cancelled download leaves something behind")
    if not found["paused"]["stopped"] or "media-resume" not in found["paused"]["buttons"]:
        problems.append(f"the paused download looks like this: {found['paused']}")
    content = None
    if found["path"]:
        with open(found["path"], "rb") as f:
            content = f.read()
    if content != sample("web.mp4"):
        problems.append("the file is wrong after a pause")
    return problems, "cancelled, paused, went on"


PROTECTED = {"/drm-fairplay": "FairPlay", "/drm-widevine": "Widevine", "/drm-file": "Common Encryption", "/drm-player": "Clear Key"}


def media_protected(m, shoot, folder):
    folder = os.path.join(folder, "protected")
    os.makedirs(folder)
    problems, seen = [], []
    with Website(folder) as site:
        m.chrome_js(script(USE_FOLDER), [folder])
        m.chrome_js(script("openTab(arguments[0]); await until(() => gBrowser.contentTitle == 'Signed in');"), [site.address + "/"])
        for path, system in PROTECTED.items():
            found = m.chrome_js(script(REFUSE), [site.address + path, folder])
            if len(found["cards"]) != 1 or system not in found["cards"][0] or found["buttons"]:
                problems.append(f"{path}: the panel shows {found['cards']} with the buttons {found['buttons']}")
            if set(found["answers"]) != {"media-error-protected"} or found["files"]:
                problems.append(f"{path}: saving it all the same gave {found['answers']} and {found['files']}")
            seen.append(f"{path} {found['keys'] or ''} {found['cards']}")
        shoot("media-protected")
        m.chrome_js(script(USE_FOLDER), [None])
    return problems, "; ".join(seen)


@contextlib.contextmanager
def unfinished(m, folder):
    """The browser has to end inside of `with`. Afterwards, this says what is left of two downloads that were running:
    with unfinished(m, folder) as result: (the browser ends); problems, detail = result()"""
    folder, done = os.path.join(folder, "unfinished"), "Sunset at the sea.mp4"
    wanted = sorted([done, *(name + end for name in ("Slow water.mp4", "The harbour at night.mp4") for end in ("", ".part"))])
    os.makedirs(folder)
    with Website(folder) as site:
        try:
            m.chrome_js(script(USE_FOLDER), [folder])
            begun = m.chrome_js(script(BEGIN), [site.address, folder, done, wanted])
        except Exception as e:  # noqa: BLE001
            begun = f"{type(e).__name__}: {e}"

        def result():
            left, problems = sorted(os.listdir(folder)), []
            if begun != wanted:
                problems.append(f"the downloads did not begin as they should: {begun}")
            if left != [done]:
                problems.append(f"after the end of the browser, its folder has {left}")
            return problems, f"the browser ended in the middle of two downloads; its folder has {left}"
        yield result
