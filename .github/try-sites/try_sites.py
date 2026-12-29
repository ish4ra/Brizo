"""Temporary: does the Media Grabber work on real websites? Prints what it finds and saves there. This round: the final code."""
import base64
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "gecko")]
import check_tools  # noqa: E402
import smoke_test  # noqa: E402

SITES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sites.json"), encoding="utf-8"))
START = """
  const {MediaDetector} = load(OWN + "media/MediaDetector.sys.mjs");
  const {MediaDownloads} = load(OWN + "media/MediaDownloads.sys.mjs");
  const tab = () => gBrowser.selectedBrowser.browsingContext;
  const short = text => String(text ?? "").replace(/\\s+/g, " ").slice(0, 90);
  const items = () => MediaDetector.itemsOf(tab()).filter(({kind}) => kind != "image");
  const describe = i => `${i.kind} "${short(i.title)}" ${i.duration?.toFixed(1)} s${i.isLive ? " LIVE" : ""}${i.protectedBy ? " DRM " + i.protectedBy : ""}${i.problem ? " PROBLEM " + i.problem : ""}` +
    ` element ${i.element ? `${i.element.width}x${i.element.height} playing ${i.element.isPlaying} sound ${i.element.hasSound} pieces ${i.element.isInPieces} heights ${i.element.heights}` : "-"} choices ` +
    i.choices.map(c => `${c.isSound ? "sound" : c.height ?? "best"}:${c.size ?? "?"}<${c.sources.map(s => s.stream.kind).join("+") || "player"}>`).join(" ");
  const errors = () => Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents()
    .filter(e => /additions/.test(e.filename)).map(e => e.arguments.map(String).join(" ").slice(0, 300)).slice(-6);
"""


def js(m, body, *args):
    out = m.chrome_js("return (async () => {" + check_tools.TOOLS + START + body + "\n}).apply(null, arguments).then(value => ({value}), "
                      "error => ({error: `${error?.name}: ${error?.message ?? error} ${error?.id ?? ''} ${error?.stack ?? ''}`}));", args)
    if "error" in out:
        raise RuntimeError(out["error"][:1500])
    return out.get("value")


WATCH = """
  // What reaches the engine: the boxes and sizes of the first pieces of every source
  const {MediaFile} = load(OWN + "media/MediaFile.sys.mjs");
  const boxes = data => {
    const bytes = new Uint8Array(data.buffer ?? data), view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), out = [];
    for (let at = 0; at + 8 <= bytes.length && out.length < 6;) {
      const size = view.getUint32(at), type = String.fromCharCode(...bytes.subarray(at + 4, at + 8));
      out.push(/^[\\w ]{4}$/.test(type) ? `${type}:${size}` : `?${[...bytes.subarray(at, at + 8)].map(b => b.toString(16)).join("")}`);
      if (size < 8 || !/^[\\w ]{4}$/.test(type)) { break; }
      if (type == "moov") {
        const text = String.fromCharCode(...bytes.subarray(at, Math.min(at + size, at + 20000)));
        out.push([...text.matchAll(/avc[1-4]|hvc1|hev1|vp0[89]|av01|mp4a|Opus|encv|enca|sinf|trex|bvc2|dvh1/g)].map(m => m[0]).join("/"));
      }
      at += size;
    }
    return out.join(" ");
  };
  if (!window.watched) {
    window.watched = [];
    const add = MediaFile.prototype.add, open = MediaFile.prototype.open;
    MediaFile.prototype.open = function (path, sources, ...rest) { watched.length = 0; watched.push("open " + JSON.stringify(sources)); return open.call(this, path, sources, ...rest); };
    MediaFile.prototype.add = function (source, data, options, ...rest) {
      if (watched.length < 26) { watched.push(`${source} ${data.byteLength} ${JSON.stringify({...options, clock: undefined})} ${boxes(data)}`); }
      return add.call(this, source, data, options, ...rest);
    };
  }
"""


def picture(m, name, width=900):
    """A small picture in the log, because the machine is gone afterwards."""
    png = base64.b64decode(m.cmd("WebDriver:TakeScreenshot", {"full": False})["value"])
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-vf", f"scale={width}:-1", "-q:v", "9", "-f", "mjpeg", "-"], input=png, capture_output=True)
    print(f"  PICTURE {name} {base64.b64encode(r.stdout).decode()}", flush=True)


PAGES = {
    "/youtube": '<iframe width=1100 height=620 allow="autoplay; encrypted-media" src="https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ?autoplay=1&mute=1"></iframe>',
    "/youtube2": '<iframe width=1100 height=620 allow="autoplay; encrypted-media" src="https://www.youtube.com/embed/jNQXAC9IVRw?autoplay=1&mute=1"></iframe>',
    "/vimeo": '<iframe width=1100 height=620 allow="autoplay; encrypted-media" src="https://player.vimeo.com/video/1084537?autoplay=1&muted=1"></iframe>',
    "/redditdash": '<title>A small heart attack</title><p>Reddit\'s own files</p><script>fetch("https://v.redd.it/zv89llsvexdz/DASHPlaylist.mpd").then(r => r.text()).then(t => document.body.append(t.length), e => document.body.append(e))</script>',
    "/reddithls": '<title>A small heart attack</title><p>Reddit\'s own files</p><script>fetch("https://v.redd.it/zv89llsvexdz/HLSPlaylist.m3u8").then(r => r.text()).then(t => document.body.append(t.length), e => document.body.append(e))</script>',
}


class Local(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = ("<!DOCTYPE html><meta charset=utf-8><body>" + PAGES.get(self.path, "")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,duration,nb_frames:format=duration,size", "-of", "compact=p=0", path],
                       capture_output=True, text=True)
    check = subprocess.run(["ffmpeg", "-v", "error", "-t", "60", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
    return " | ".join(r.stdout.split()) + (f" PROBE {r.stderr[:300]}" if r.stderr else "") + (f" DECODE {check.stderr[:400]}" if check.stderr else " decodes without errors")


def compare(m, name, url):
    """Does the page play its sound, without and with the Media Grabber?"""
    print(f"\n##### {name}: {url}", flush=True)
    for enabled in (False, True, False, True):
        print("  Media Grabber", enabled, "|", json.dumps(js(m, """
          const [url, enabled] = arguments;
          Services.prefs.setBoolPref("browser.mediagrabber.enabled", enabled);
          gBrowser.selectedTab = gBrowser.addTab(url, {triggeringPrincipal: Services.scriptSecurityManager.createNullPrincipal({})});
          await sleep(9000);
          const run = code => {
            const mm = gBrowser.selectedBrowser.messageManager;
            const {promise, resolve} = Promise.withResolvers();
            mm.addMessageListener("try:text", function got({data}) { mm.removeMessageListener("try:text", got); resolve(data); });
            mm.loadFrameScript("data:," + encodeURIComponent(`{ const d = content.document; sendAsyncMessage("try:text", (() => { ${code} })()); }`), false);
            return Promise.race([promise, sleep(3000).then(() => "no answer")]);
          };
          const state = `const text = d.body.innerText; return [d.querySelector(".playbackTimeline__timePassed")?.innerText, d.querySelector(".playControl")?.className,
            d.querySelector(".playbackSoundBadge__titleLink")?.title, /can.t be played/.test(text)].map(String).join(" | ").replace(/\\s+/g, " ");`;
          const before = await run(state);
          await run(`(d.querySelector(".fullHero__playButton, .heroPlayButton, .sc-button-play, .playButton") ?? d.body).click(); return "";`);
          const during = [];
          for (let i = 0; i < 4; i++) { await sleep(3000); during.push(await run(state)); }
          const sound = gBrowser.selectedTab.hasAttribute("soundplaying");
          closeTabs();
          return {before, during, sound};""", url, enabled)), flush=True)
    js(m, 'Services.prefs.clearUserPref("browser.mediagrabber.enabled");')


def visit(m, name, url, out):
    print(f"\n##### {name}: {url}", flush=True)
    js(m, """
      gBrowser.selectedTab = gBrowser.addTab(arguments[0], {triggeringPrincipal: Services.scriptSecurityManager.createNullPrincipal({})});""", url)
    playing = False
    for i in range(22):
        time.sleep(1)
        playing = js(m, "return items().some(({element, protectedBy}) => element?.isPlaying || protectedBy);")
        if playing and i > 4:
            break
        if not playing and i in (7, 11, 15):
            x, y = {7: (0.5, 0.42), 11: (0.4, 0.35), 15: (0.33, 0.42)}[i]
            js(m, """
              const {left, top, width, height} = gBrowser.selectedBrowser.getBoundingClientRect();
              const at = [left + width * arguments[0], top + height * arguments[1]];
              for (const type of ["mousemove", "mousedown", "mouseup"]) {
                window.synthesizeMouseEvent(type, ...at, {button: 0, clickCount: type == "mousemove" ? 0 : 1, inputSource: MouseEvent.MOZ_SOURCE_MOUSE}, {isDOMEventSynthesized: false});
              }""", x, y)
    js(m, WATCH)
    for line in js(m, """
      const mm = gBrowser.selectedBrowser.messageManager;
      const {promise, resolve} = Promise.withResolvers();
      mm.addMessageListener("try:meta", ({data}) => resolve(data));
      mm.loadFrameScript("data:," + encodeURIComponent(`{ const d = content.document;
        sendAsyncMessage("try:meta", [...d.querySelectorAll('meta[property^="og:"], meta[name=description], meta[name^="twitter:t"], link[rel=canonical], h1')]
          .map(e => (e.getAttribute("property") ?? e.getAttribute("name") ?? e.localName) + ": " + (e.content ?? e.href ?? e.textContent).slice(0, 160)).slice(0, 24)
          .concat(["says: " + Object.entries(Object.groupBy([...d.documentElement.innerHTML.matchAll(/"(?:has_audio|is_video_playback_muted|original_audio_title|is_music_muted|should_mute_audio|has_sound|music_metadata)[^,}]{0,60}/g)].map(m => m[0]), x => x)).map(([k, v]) => v.length + "x " + k).join(" | ").slice(0, 700)])); }`), false);
      return Promise.race([promise, sleep(2000).then(() => ["no answer"])]);"""):
        if not re.match(r"og:(image|locale|site_name|video:(type|width|height|tag))", line):
            print("  meta:", " ".join(line.split()))
    print("page:", js(m, "return short(gBrowser.contentTitle) + ' | ' + gBrowser.currentURI.spec.slice(0, 120);"), "| playing:", playing, flush=True)
    found = js(m, """
      document.getElementById("media-grabber-button").click();
      const view = await until(() => shown(document, "#media-grabber-panel")[0], 8);
      await sleep(5000);
      const media = MediaDetector.get(tab());
      return {badge: document.getElementById("media-grabber-button").getAttribute("badge"),
        cards: shown(view, ".media-card").slice(0, 6).map(card => words(card.querySelector(".media-text")).slice(0, 150) + " || " + shown(card, ".media-choice").map(words).join(" , ")),
        folds: shown(view, ".media-fold > summary").map(words),
        session: (() => { try { const {title, artist} = tab().mediaController.getMetadata(); return `${title} / ${artist}`; } catch (e) { return "none"; } })(),
        items: items().slice(0, 8).map(describe),
        streams: (media?.streams ?? []).filter(s => !["image", "archive"].includes(s.kind)).slice(-14).map(s =>
          `${s.kind} ${s.mimeType} ${URL.parse(s.url)?.host} ${s.name.slice(0, 40) + " " + URL.parse(s.url)?.pathname.slice(0, 60)} ${JSON.stringify(s.info)} ${s.size} ${s.problem} embedded ${s.isEmbedded} used ${s.isUsed} pending ${s.isPending} [${[...s.assets]}] "${short(s.pageTitle)}" tracks ${s.tracks.map(t => `${t.kind}:${t.codecs}:${t.height ?? ""}`)}`),
        elements: (window.heard ?? []).slice(-4),
        kinds: (media?.streams ?? []).length};""")
    print("badge", found["badge"], "| streams", found["kinds"], "| folds", found["folds"], "| session", found["session"])
    about = js(m, """
      return SpecialPowersLike(gBrowser.selectedBrowser);
      async function SpecialPowersLike(browser) {
        const {MediaDetector} = load(OWN + "media/MediaDetector.sys.mjs");
        const efg = (MediaDetector.get(tab())?.streams ?? []).filter(s => /[?&]efg=/.test(s.url)).slice(-6).map(s => {
          try { return s.kind + " " + atob(new URL(s.url).searchParams.get("efg").replace(/-/g, "+").replace(/_/g, "/")).slice(0, 260); } catch (e) { return String(e); }
        });
        return {efg};
      }""")
    for line in about["efg"]:
        print("  efg:", line)
    for line in js(m, """
      const {loadData} = load(OWN + "media/MediaLoader.sys.mjs");
      const tiny = (MediaDetector.get(tab())?.streams ?? []).filter(s => s.kind == "video" && !s.info && s.source).slice(0, 4);
      return Promise.all(tiny.map(async s => {
        try {
          const data = new Uint8Array(await loadData(s.url, s.source, {range: [0, 95]}));
          return `${s.size} ${s.mimeType} ${s.url.slice(0, 200)} | ${data.length} ${String.fromCharCode(...data.subarray(0, 96)).replace(/[^ -~]/g, ".")}`;
        } catch (e) { return `${s.size} ${s.url.slice(0, 200)} | ${e}`; }
      }));"""):
        print("  unread:", line)
    if not playing or not found["cards"] or os.environ.get("PICTURES"):
        try:
            picture(m, name)
        except Exception as error:
            print("  no picture:", str(error)[:200])
    for key in ("cards", "items", "streams", "elements"):
        for line in found[key]:
            print(f"  {key}: {line}")
    if not found["cards"]:
        print("  nothing found")
    moved = js(m, "return window.moved.splice(0);")
    print("  moved:", len(moved))
    for line in [line for line in moved if not line.startswith("image/")][:6]:
        print("  moved:", line)
    for wanted in ("video", "sound"):
        started = time.time()
        got = js(m, """
          const [wanted, name] = arguments;
          const item = items().find(i => !i.protectedBy && !i.isLive && !i.problem && i.element) ?? items().find(i => !i.protectedBy && !i.isLive && !i.problem);
          if (!item) { return null; }
          const isLong = item.duration > 150;
          const videos = item.choices.filter(c => !c.isSound);
          const choice = wanted == "sound" ? item.choices.find(c => c.isSound) : isLong ? (videos.findLast(c => c.height >= 360) ?? videos.at(-1)) : videos[0];
          if (!choice) { return null; }
          const download = await MediaDownloads.save(window, MediaDetector.get(tab()), item, choice, {name});
          const t = Date.now();
          await until(() => download.stopped, 85);
          const state = {choice: `${choice.id} ${choice.height} from ${choice.sources.map(s => s.stream.kind).join("+") || "player"}`, ok: download.succeeded, stopped: download.stopped,
            seconds: (Date.now() - t) / 1000, bytes: download.currentBytes, total: download.totalBytes, size: download.target.size, path: download.target.path,
            problem: download.problem?.id ?? download.error?.message ?? null, args: download.problem?.args ?? null, errors: errors()};
          if (!download.stopped) { await MediaDownloads.remove(download); }
          return state;""", wanted, f"{name}-{wanted}")
        print(f"  saved {wanted}: {json.dumps(got)}")
        if got and "player" in got["choice"]:
            for line in js(m, "return window.watched;"):
                print("    piece:", line[:300])
        if got and got["ok"]:
            print(f"  file: {probe(got['path'])}")
        if time.time() - started > 80:
            break
    js(m, "document.getElementById('media-grabber-panel')?.closest('panel')?.hidePopup(); closeTabs(); await sleep(200);")


def main(program):
    out = tempfile.mkdtemp(prefix="sites-")
    profile = tempfile.mkdtemp(prefix="profile-")
    prefs = {"marionette.port": 2828, "browser.download.dir": out, "browser.download.folderList": 2, "media.autoplay.default": 0, "browser.aboutConfig.showWarning": False,
             **json.loads(os.environ.get("PREFS", "{}")),
             "datareporting.policy.dataSubmissionPolicyBypassNotification": True, "browser.shell.checkDefaultBrowser": False}
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
        f.writelines(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())
    log = open(os.path.join(out, "log.txt"), "w")
    p = subprocess.Popen([program, "--no-remote", "--profile", profile, "--marionette", "about:blank"], stdout=log, stderr=subprocess.STDOUT,
                         env=smoke_test.automation_env(dict(os.environ)))
    try:
        for _ in range(60):
            try:
                m = smoke_test.Marionette(2828)
                break
            except Exception:
                time.sleep(1)
        m.cmd("WebDriver:NewSession", {"capabilities": {}})
        m.cmd("Marionette:SetContext", {"value": "chrome"})
        m.allow(110)
        m.chrome_js("window.resizeTo(1500, 950);", ())
        js(m, """
          const {setElements, _add} = MediaDetector;
          window.moved = [];
          MediaDetector._add = function (tab, page, response) {
            if (response.askedFor && response.askedFor != response.url) {
              moved.push(`${response.contentType} ${response.askedFor.slice(0, 110)} -> ${response.url.slice(0, 110)}`);
            }
            return _add.call(this, tab, page, response);
          };
          window.heard = [];
          MediaDetector.setElements = function (frame, list) {
            heard.push(list.map(e => `sound ${e.hasSound} pieces ${e.isInPieces} playing ${e.isPlaying} ${e.duration} s ${e.width}x${e.height} area ${Math.round(e.area)} ${String(e.src).slice(0, 70)}`).join(" / "));
            return setElements.call(this, frame, list);
          };""")
        print("formats:", js(m, """return ['video/mp4; codecs="avc1.640028"', 'audio/mp4; codecs="mp4a.40.2"', 'video/webm; codecs="vp9"', 'video/mp4; codecs="av01.0.08M.08"'].map(t => `${t} ${MediaSource.isTypeSupported(t)}`);"""))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Local)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        only = [x for x in os.environ.get("ONLY", "").split(",") if x]
        part, parts = map(int, os.environ.get("PART", "0/1").split("/"))
        for name, url in list(SITES.items())[part::parts]:
            if only and name not in only:
                continue
            try:
                if name.startswith("compare"):
                    compare(m, name, url)
                    continue
                visit(m, name, f"http://127.0.0.1:{server.server_address[1]}{url}" if url.startswith("/") else url, out)
            except Exception as error:
                print(f"  FAILED: {str(error)[:1200]}", flush=True)
                try:
                    js(m, "document.getElementById('media-grabber-panel')?.closest('panel')?.hidePopup(); closeTabs();")
                except Exception as again:
                    print("  and again:", str(again)[:300])
    finally:
        p.terminate()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
