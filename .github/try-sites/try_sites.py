"""Temporary: does the Media Grabber work on real websites? Prints what it finds and saves there."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "gecko")]
import feature_checks  # noqa: E402
import smoke_test  # noqa: E402

SITES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sites.json"), encoding="utf-8"))
START = """
  const {MediaDetector} = load(OWN + "media/MediaDetector.sys.mjs");
  const {MediaDownloads} = load(OWN + "media/MediaDownloads.sys.mjs");
  const tab = () => gBrowser.selectedBrowser.browsingContext;
  const short = text => String(text ?? "").replace(/\\s+/g, " ").slice(0, 90);
  const items = () => MediaDetector.itemsOf(tab()).filter(({kind}) => kind != "image");
  const describe = i => `${i.kind} "${short(i.title)}" ${i.duration?.toFixed(1)} s${i.isLive ? " LIVE" : ""}${i.protectedBy ? " DRM " + i.protectedBy : ""}${i.problem ? " PROBLEM " + i.problem : ""}` +
    ` element ${i.element ? `${i.element.width}x${i.element.height} playing ${i.element.isPlaying} heights ${i.element.heights}` : "-"} choices ` +
    i.choices.map(c => `${c.isSound ? "sound" : c.height ?? "best"}:${c.size ?? "?"}<${c.sources.map(s => s.stream.kind).join("+") || "player"}>`).join(" ");
  const errors = () => Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents()
    .filter(e => /additions/.test(e.filename)).map(e => e.arguments.map(String).join(" ").slice(0, 300)).slice(-6);
"""


def js(m, body, *args):
    out = m.chrome_js("return (async () => {" + feature_checks.TOOLS + START + body + "\n}).apply(null, arguments).then(value => ({value}), "
                      "error => ({error: `${error?.name}: ${error?.message ?? error} ${error?.id ?? ''} ${error?.stack ?? ''}`}));", args)
    if "error" in out:
        raise RuntimeError(out["error"][:1500])
    return out.get("value")


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,duration,nb_frames:format=duration,size", "-of", "compact=p=0", path],
                       capture_output=True, text=True)
    check = subprocess.run(["ffmpeg", "-v", "error", "-t", "60", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
    return " | ".join(r.stdout.split()) + (f" PROBE {r.stderr[:300]}" if r.stderr else "") + (f" DECODE {check.stderr[:400]}" if check.stderr else " decodes without errors")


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
    print("page:", js(m, "return short(gBrowser.contentTitle) + ' | ' + gBrowser.currentURI.spec.slice(0, 120);"), "| playing:", playing, flush=True)
    found = js(m, """
      document.getElementById("media-grabber-button").click();
      const view = await until(() => shown(document, "#media-grabber-panel")[0], 8);
      await sleep(5000);
      const media = MediaDetector.get(tab());
      return {badge: document.getElementById("media-grabber-button").getAttribute("badge"),
        cards: shown(view, ".media-card").slice(0, 6).map(card => short(words(card.querySelector(".media-text"))) + " || " + shown(card, ".media-choice").map(words).join(" , ")),
        items: items().slice(0, 8).map(describe),
        streams: (media?.streams ?? []).filter(s => !["image", "archive"].includes(s.kind)).slice(-14).map(s =>
          `${s.kind} ${s.mimeType} ${URL.parse(s.url)?.host} ${s.name.slice(0, 40)} ${JSON.stringify(s.info)} ${s.size} ${s.problem} embedded ${s.isEmbedded} used ${s.isUsed} pending ${s.isPending}`),
        kinds: (media?.streams ?? []).length};""")
    print("badge", found["badge"], "| streams", found["kinds"])
    for key in ("cards", "items", "streams"):
        for line in found[key]:
            print(f"  {key}: {line}")
    if not found["cards"]:
        print("  nothing found")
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
        print("formats:", js(m, """return ['video/mp4; codecs="avc1.640028"', 'audio/mp4; codecs="mp4a.40.2"', 'video/webm; codecs="vp9"', 'video/mp4; codecs="av01.0.08M.08"'].map(t => `${t} ${MediaSource.isTypeSupported(t)}`);"""))
        only = [x for x in os.environ.get("ONLY", "").split(",") if x]
        for name, url in SITES.items():
            if only and name not in only:
                continue
            try:
                visit(m, name, url, out)
            except Exception as error:
                print(f"  FAILED: {str(error)[:1200]}", flush=True)
                try:
                    js(m, "document.getElementById('media-grabber-panel')?.closest('panel')?.hidePopup(); closeTabs();")
                except Exception as again:
                    print("  and again:", str(again)[:300])
    finally:
        p.terminate()
        shutil.rmtree(profile, ignore_errors=True)


main(sys.argv[1])
