"""Temporary: streams.py <program>: save real streams in a composed Brizo on this system. The tools are installed with
the command that Settings shows, while the browser runs."""
import glob, http.server, os, re, shutil, subprocess, sys, tempfile, threading, time
REPO = os.environ.get("REPO", os.getcwd()); sys.path.insert(0, os.path.join(REPO, "engine", "gecko"))
import feature_checks as fc
import smoke_test as st

PROGRAM, WINDOWS, MAC, T0 = sys.argv[1], os.name == "nt", sys.platform == "darwin", time.time()
WANT = (sys.argv[2:] or ["install", "local", "pause", "web"])
FAILED = []
def say(*what): print(f"[{time.time() - T0:6.1f}]", *what, flush=True)
def expect(what, right, detail=""):
    say("ok   " if right else "WRONG", what, detail)
    if not right: FAILED.append(what)

work = os.path.realpath(tempfile.mkdtemp(prefix="streams-", dir=os.environ.get("RUNNER_TEMP")))
down, SITE, profile = (os.path.join(work, n) for n in ("downloads", "site", "profile"))
for f in (down, SITE, profile): os.makedirs(f)

# ---- a website with ranges, and a slow half
TYPES = {".html": "text/html", ".mp4": "video/mp4", ".m4s": "video/iso.segment", ".m3u8": "application/vnd.apple.mpegurl", ".mpd": "application/dash+xml"}
SPEED = 2.5e5; HITS = []
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_GET(self):
        path = self.path.split("?")[0]; slow = path.startswith("/slow/"); HITS.append(path)
        file = os.path.join(SITE, *(path[5:] if slow else path).strip("/").split("/")) if path != "/" else os.path.join(SITE, "index.html")
        if not os.path.isfile(file):
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        with open(file, "rb") as f: data = f.read()
        r = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if r:
            a = int(r[1]); b = int(r[2] or len(data) - 1); part = data[a:b + 1]
            self.send_response(206); self.send_header("Content-Range", f"bytes {a}-{a + len(part) - 1}/{len(data)}")
        else: part = data; self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(file)[1], "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(len(part))); self.end_headers()
        if self.command == "GET":
            try:
                step = int(SPEED / 20) if slow else 1 << 20
                for i in range(0, len(part), step):
                    self.wfile.write(part[i:i + step])
                    if slow: time.sleep(0.05)
            except OSError: pass
    do_HEAD = do_GET
    def log_message(self, *_): pass

# ---- the browser, with the PATH of a program that starts with a click
env = st.automation_env(os.environ)
env["PATH"] = os.environ.get("BROWSER_PATH") or (r"C:\Windows\system32;C:\Windows;C:\Windows\System32\Wbem" if WINDOWS else "/usr/bin:/bin:/usr/sbin:/sbin")
with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as f:
    f.write(f'user_pref("browser.download.dir", {fc.json.dumps(down)});\nuser_pref("browser.download.folderList", 2);\nuser_pref("remote.prefs.recommended", false);\n')
browser = st.Browser(PROGRAM, ["--no-remote", "--profile", profile, "--marionette", "about:blank"], os.path.join(work, "browser.log"), env)
def connect():
    try: return st.Marionette(st.MARIONETTE_PORT)
    except OSError: return None
m = st.wait_for(connect, 90, browser)
m.cmd("WebDriver:NewSession", {"capabilities": {}}); m.cmd("Marionette:SetContext", {"value": "chrome"}); m.allow(240)
def js(body, *args): return m.chrome_js(fc.script(body), list(args))

CHECK = """const {MediaHost} = load(`${OWN}media/MediaHost.sys.mjs`); const {python, tools, savesStreams, savesPages} = await MediaHost.check({again: true}); return {python, tools, savesStreams, savesPages};"""
OPEN = """openTab(arguments[0]); await sleep(arguments[1]); const panel = document.getElementById("media-grabber-panel");
  if (!panel?.checkVisibility()) document.getElementById("media-grabber-button").click(); await sleep(2500); return document.getElementById("media-grabber-button").getAttribute("badge");"""
ROWS = """return shown(document.getElementById("media-grabber-panel"), ".media-row").map(r => [words(r.querySelector(".media-name")), words(r.querySelector(".media-details")),
  [...r.querySelectorAll("menulist")].map(l => l.label + " of " + [...l.querySelectorAll("menuitem")].map(i => i.label)).join(" / "), words(r.querySelector(".media-note")), shown(r, "moz-button").map(b => b.label || b.tooltipText || b.title || "").join(",")].filter(t => t).join(" | "));"""
FIND = """const [name, button, quality, language] = arguments; const r = await until(() => shown(document.getElementById("media-grabber-panel"), ".media-row").find(r => (r.title || "").includes(name) || words(r.querySelector(".media-name")).includes(name)), 15); if (!r) return "no row for " + name;
  if (quality) { const list = r.querySelector("menulist"); const items = [...(list?.querySelectorAll("menuitem") ?? [])]; const item = quality == "lowest" ? items.findLast(i => /^\\d+p/.test(i.label)) ?? items[0] ?? {label: ""} : items.find(i => i.label.includes(quality)); if (!item) return "no quality " + quality; if (item.label) list.selectedItem = item; await sleep(300); }
  if (language) { const list = r.querySelectorAll("menulist")[1]; const item = [...(list?.querySelectorAll("menuitem") ?? [])].find(i => i.label == language); if (!item) return "no language " + language; list.selectedItem = item; await sleep(300); }
  const b = await until(() => shown(r, "moz-button").find(b => (b.label || b.tooltipText || b.title || "").includes(button)), 15); if (!b) return "no button " + button; b.click(); await sleep(400); return "clicked " + button + (quality || language ? ", " + ([...r.querySelectorAll("menulist")].map(l => l.label).join(", ") || "the only quality") : "");"""
LIST = """const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`); return MediaDownloads.list(false).map(d => ({name: PathUtils.filename(d.target.path), stopped: d.stopped, ok: d.succeeded, error: d.error ? String(d.error.message || d.error) : "", problem: d.problem?.id || "", bytes: d.currentBytes, progress: d.progress}));"""
def rows():
    for r in js(ROWS): say("      ", r[:230])
def click(name, button, quality="", language=""): a = js(FIND, name, button, quality, language); say("  ", name, "->", a); return a.startswith("clicked")
def finished(seconds, known=0):
    end = time.time() + seconds
    while time.time() < end:
        found = js(LIST)
        if len(found) > known and all(d["stopped"] for d in found): break
        time.sleep(1)
    return found
def files(): return {f: os.path.getsize(os.path.join(down, f)) for f in sorted(os.listdir(down))}
def look(name, ffmpeg):
    text = subprocess.run([ffmpeg, "-hide_banner", "-i", os.path.join(down, name)], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return " ".join(re.findall(r"Duration: [\d:.]+|(?:Video|Audio): \w+|\b\d{3,4}x\d{3,4}\b", text))
def newest(seconds, what, ffmpeg, wanted):
    global known
    found = finished(seconds, known); d = found[0] if len(found) > known else {}; known = len(found)
    seen = look(d["name"], ffmpeg) if d.get("ok") else ""
    expect(what, bool(d.get("ok")) and all(w in seen for w in wanted), f"{ {k: v for k, v in d.items() if v} } {seen}")
known = 0

try:
    before = js(CHECK); say("before:", before)
    if "install" in WANT:
        with open(os.path.join(REPO, "engine/gecko/additions/content/grabber.mjs"), encoding="utf-8") as f: source = f.read()
        command = re.search(rf'{"win" if WINDOWS else "macosx" if MAC else "linux"}: "([^"]+)"', source)[1]; say("Settings says:", command)
        shell = command + " --accept-source-agreements --accept-package-agreements --disable-interactivity" if WINDOWS else command if MAC else "sudo apt-get update -qq; " + command.replace("install", "install -y -qq")
        done = subprocess.run(shell, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
        text = [l for l in (done.stdout + done.stderr).splitlines() if re.search(r"[A-Za-z]{3}", l)]; say("exit", done.returncode); print("\n".join("      | " + l[:200] for l in text[-25:]))
    after = js(CHECK); say("after 'Check again':", after)
    expect("Brizo finds all four programs without a restart", bool(after["python"]) and all(after["tools"].values()), "")
    if WINDOWS:
        import winreg
        links = [os.path.join(os.environ[v], *p) for v, p in (("LOCALAPPDATA", ("Microsoft", "WinGet", "Links")), ("ProgramFiles", ("WinGet", "Links")))]
        for folder in links: say("links:", folder, os.listdir(folder) if os.path.isdir(folder) else "does not exist")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_ALL_ACCESS) as key:
            try: old, kind = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError: old, kind = "", winreg.REG_EXPAND_SZ
            say("the user's PATH in the registry:", old)
            if any(os.path.isdir(f) and os.listdir(f) for f in links):
                # An ordinary account may not make links. winget then notes the folder of each program instead.
                roots = [os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "WinGet", "Packages"), os.path.join(os.environ["ProgramFiles"], "WinGet", "Packages")]
                own = sorted({os.path.dirname(p) for r in roots for n in ("yt-dlp", "ffmpeg", "aria2c", "deno") for p in glob.glob(os.path.join(r, "**", n + ".exe"), recursive=True)}); say("the programs are in", own)
                for folder in links:
                    for name in os.listdir(folder) if os.path.isdir(folder) else []: os.remove(os.path.join(folder, name))
                gone = js(CHECK); say("without the links:", gone["tools"])
                noted = [f.replace(os.environ["LOCALAPPDATA"], "%LOCALAPPDATA%") for f in own]
                winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join([old, *noted]))
                after = js(CHECK); say("like an ordinary account:", after)
                expect("Brizo finds them through the registry", bool(after["python"]) and all(after["tools"].values()), "")
    if "install" in WANT and (update := re.search(rf'  {"win" if WINDOWS else "macosx" if MAC else "none"}: "(\w+ upgrade [^"]+)"', source)):
        shell = update[1] + (" --accept-source-agreements --accept-package-agreements --disable-interactivity" if WINDOWS else "")
        done = subprocess.run(shell, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace"); say("Settings says for updates:", update[1], "-> exit", done.returncode)
        print("\n".join("      | " + l[:200] for l in (done.stdout + done.stderr).splitlines()[-8:] if re.search(r"[A-Za-z]{3}", l)))
    ffmpeg = after["tools"]["ffmpeg"]
    if not ffmpeg: raise SystemExit("there is no FFmpeg")

    def make(*args): subprocess.run([os.environ.get("MAKE_FFMPEG") or ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args], cwd=SITE, check=True)
    for folder in ("hls", "dash"): os.makedirs(os.path.join(SITE, folder))
    make("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=12", "-f", "lavfi", "-i", "sine=frequency=440:duration=12", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "50", "-c:a", "aac", "-shortest", "film.mp4")
    for height, name in ((720, "v720"), (360, "v360")):
        make("-i", "film.mp4", "-an", "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-keyint_min", "50", "-sc_threshold", "0", "-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod", "-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", f"{name}-init.mp4", "-hls_segment_filename", f"hls/{name}-%d.m4s", f"hls/{name}.m3u8")
    make("-i", "film.mp4", "-vn", "-c:a", "copy", "-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod", "-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "a-init.mp4", "-hls_segment_filename", "hls/a-%d.m4s", "hls/a.m3u8")
    make("-i", "film.mp4", "-c", "copy", "-f", "dash", "-seg_duration", "2", "dash/film.mpd")
    import struct
    def tag(seconds):
        frame = b"com.apple.streaming.transportStreamTimestamp\0" + struct.pack(">Q", int(seconds * 90000)); body = b"PRIV" + bytes([0, 0, 0, len(frame)]) + b"\0\0" + frame
        return b"ID3\x04\0\0" + bytes([0, 0, 0, len(body)]) + body
    os.makedirs(os.path.join(SITE, "packed"))
    PACKED = (("ac3", "ac3", "ac3", "ac3", 1536 / 48000, "English"), ("eac3", "eac3", "eac3", "ec3", 1536 / 48000, "German"), ("mp3", "libmp3lame", "mp3", "mp3", 1152 / 48000, "French"), ("aac", "aac", "adts", "aac", 1024 / 48000, "Spanish"))
    for kind, codec, form, ending, length, _ in PACKED:
        make("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=12", "-c:a", codec, "-b:a", "128k", *(("-id3v2_version", "0", "-write_xing", "0") if kind == "mp3" else ()), "-f", form, "whole")
        with open(os.path.join(SITE, "whole"), "rb") as f: data = f.read()
        frames, at = [], 0
        while at < len(data):
            size = (((data[at + 3] & 3) << 11) | (data[at + 4] << 3) | (data[at + 5] >> 5)) if kind == "aac" else 384 if kind == "mp3" else 512
            frames.append(data[at:at + size]); at += size
        assert all(f[:1] == frames[0][:1] for f in frames), kind
        per = round(2 / length); lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:3", "#EXT-X-PLAYLIST-TYPE:VOD"]
        for i in range(0, len(frames), per):
            with open(os.path.join(SITE, "packed", f"{kind}-{i // per}.{ending}"), "wb") as f: f.write(tag(i * length) + b"".join(frames[i:i + per]))
            lines += [f"#EXTINF:{len(frames[i:i + per]) * length:.3f},", f"{kind}-{i // per}.{ending}"]
        with open(os.path.join(SITE, "packed", f"{kind}.m3u8"), "w", newline="\n") as f: f.write("\n".join([*lines, "#EXT-X-ENDLIST"]) + "\n")
    page = lambda title, body: f"<!doctype html><meta charset=utf-8><title>{title}</title><h1>{title}</h1>{body}"
    for name, text in {"hls/master.m3u8": '#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="English",LANGUAGE="en",DEFAULT=YES,URI="a.m3u8"\n#EXT-X-STREAM-INF:BANDWIDTH=1900000,RESOLUTION=1280x720,CODECS="avc1.42c01f,mp4a.40.2",AUDIO="a"\nv720.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=700000,RESOLUTION=640x360,CODECS="avc1.42c01e,mp4a.40.2",AUDIO="a"\nv360.m3u8\n',
                       "packed/master.m3u8": "#EXTM3U\n#EXT-X-VERSION:7\n" + "".join(f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="{kind}",LANGUAGE="{language}",{"DEFAULT=YES," if kind == "ac3" else ""}URI="{kind}.m3u8"\n' for (kind, *_), language in zip(PACKED, ("en", "de", "fr", "es"))) + '#EXT-X-STREAM-INF:BANDWIDTH=700000,RESOLUTION=640x360,CODECS="avc1.42c01e,ac-3",AUDIO="a"\n../hls/v360.m3u8\n',
                       "packed.html": page("Packed sound", '<script>fetch("/packed/master.m3u8")</script>'),
                       "index.html": page("Sea: a \"film\" <3", '<script>for (const u of ["hls/master.m3u8", "dash/film.mpd"]) fetch(u)</script>'.replace("<3", "")), "slow.html": page("Slow boats", '<script>fetch("/slow/hls/master.m3u8")</script>'),
                       "video.html": page("One boat film", '<video controls><source src="/film.mp4" type="video/mp4"></video>')}.items():
        with open(os.path.join(SITE, *name.split("/")), "w", encoding="utf-8", newline="\n") as f: f.write(text)
    server = fc.Server(("127.0.0.1", 0), Handler); server.handle_error = lambda *_: None; threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start(); base = f"http://127.0.0.1:{server.server_address[1]}/"
    say("website ready", {f: len(os.listdir(os.path.join(SITE, f))) for f in ("hls", "dash")})

    if "local" in WANT:
        say("== HLS and DASH; badge", js(OPEN, base, 2500)); rows()
        click("master.m3u8", "Save"); newest(60, "HLS, 720p with its own sound", ffmpeg, ("0:00:12", "1280x720", "Audio"))
        click("master.m3u8", "Save", "360p"); newest(60, "HLS, 360p", ffmpeg, ("0:00:12", "640x360", "Audio"))
        click("master.m3u8", "Save", "Sound"); newest(60, "HLS, only the sound", ffmpeg, ("0:00:12", "Audio"))
        click("film.mpd", "Save"); newest(60, "DASH", ffmpeg, ("0:00:12", "1280x720", "Audio"))
        say("== sound without a container; badge", js(OPEN, base + "packed.html", 2500)); rows()
        for kind, *_, language in PACKED:
            click("master.m3u8", "Save", "360p", language); newest(60, f"HLS with {kind} pieces", ffmpeg, ("0:00:12", "640x360", f"Audio: {kind}"))
        click("master.m3u8", "Save", "Sound", "German"); newest(60, "HLS, only the sound, E-AC-3", ffmpeg, ("0:00:12", "Audio: eac3"))
        say("== a page through yt-dlp", js(OPEN, base + "video.html", 1500)); click("Something", "Look"); time.sleep(12); rows()
        click("One boat film", "Save"); newest(60, "a page's video through yt-dlp", ffmpeg, ("0:00:12", "1280x720", "Audio")); say("files", files())
    if "pause" in WANT:
        say("== pause, continue, cancel; badge", js(OPEN, base + "slow.html", 2500)); click("master.m3u8", "Save"); time.sleep(3); running = js(LIST)[0]; say(running)
        ROW = """const [name, button] = arguments; const get = () => shown(document.getElementById("media-grabber-panel"), ".media-row").filter(r => !r.title && words(r.querySelector(".media-name")).includes(name)).flatMap(r => shown(r, "moz-button")).find(b => (b.label || b.tooltipText || b.title || "").includes(button)); const b = await until(get, 10); if (!b) return "no button " + button; b.click(); await sleep(400); return "clicked " + button;"""
        say(js(ROW, "Slow", "Pause")); time.sleep(3); a = js(LIST)[0]; n = len(HITS); time.sleep(3); b = js(LIST)[0]; expect("pause", a == b and len(HITS) == n and a["stopped"] and not a["ok"], f"{a} hits {n} -> {len(HITS)}"); rows()
        SPEED = 5e6; say(js(ROW, "Slow", "Continue")); time.sleep(1); newest(60, "continue", ffmpeg, ("0:00:12", "1280x720", "Audio"))
        SPEED = 2.5e5; kept = files(); click("master.m3u8", "Save"); time.sleep(3); say(js(LIST)[0]); say(js(ROW, "Slow", "Cancel")); time.sleep(4); expect("cancel leaves nothing behind", files() == kept, f"{files()}"); known = len(js(LIST)); SPEED = 5e6
    if "web" in WANT:
        for what, url, wait, name, quality, seconds, wanted in (
            ("the demo of hls.js", "https://hls-js.netlify.app/demo/", 12000, ".m3u8", "lowest", 240, ("Video", "Audio")),
            ("the demo of dash.js", "https://reference.dashif.org/dash.js/latest/samples/getting-started/auto-load-single-video.html", 12000, ".mpd", "lowest", 240, ("Video", "Audio")),
            ("MDN's page with a video", "https://mdn.github.io/learning-area/html/multimedia-and-embedding/video-and-audio-content/multiple-video-formats.html", 6000, "rabbit", "", 60, ("Video",))):
            try: say("==", what, "; badge", js(OPEN, url, wait)); rows(); click(name, "Save", quality) and newest(seconds, what, ffmpeg, wanted)
            except Exception as e: expect(what, False, repr(e)[:300])
        url = "https://commons.wikimedia.org/wiki/File:Die_Temperaturkurve_der_Erde_(ZDF,_Terra_X)_720p_HD_50FPS.webm"
        try:
            say("== Wikimedia Commons through yt-dlp", js(OPEN, url, 6000)); rows(); click("Something", "Look"); time.sleep(25); rows()
            r = [r for r in js(ROWS) if "Temperaturkurve" in r]; click("Temperaturkurve", "Save", "lowest" if any("p of" in x or "of" in x for x in r) else ""); newest(180, "Wikimedia Commons through yt-dlp", ffmpeg, ("Video", "Audio"))
        except Exception as e: expect("Wikimedia Commons", False, repr(e)[:300])
    if "real" in WANT:
        with open(os.path.join(SITE, "real.html"), "w", encoding="utf-8") as f: f.write(page("Real stream", "<script>fetch(decodeURIComponent(location.search.slice(1))).then(r => r.text(), e => e)</script>"))
        A, G, D = "https://devstreaming-cdn.apple.com/videos/streaming/examples/", "https://storage.googleapis.com/shaka-demo-assets/", "https://dash.akamaized.net/"
        for url in (A + "img_bipbop_adv_example_fmp4/master.m3u8", A + "img_bipbop_adv_example_ts/master.m3u8", A + "bipbop_4x3/bipbop_4x3_variant.m3u8", A + "bipbop_16x9/bipbop_16x9_variant.m3u8",
                    A + "bipbop_adv_example_hevc/master.m3u8", G + "angel-one-hls/hls.m3u8", "https://playertest.longtailvideo.com/adaptive/oceans_aes/oceans_aes.m3u8", "https://cdn.theoplayer.com/video/elephants-dream/playlist.m3u8",
                    "https://bitdash-a.akamaihd.net/content/sintel/hls/playlist.m3u8", "https://demo.unified-streaming.com/k8s/features/stable/video/tears-of-steel/tears-of-steel.ism/.m3u8",
                    "https://cdn.bitmovin.com/content/assets/art-of-motion-dash-hls-progressive/m3u8s/f08e80da-bf1d-4e3d-8899-f0f6155f6efa.m3u8", "https://cph-p2p-msl.akamaized.net/hls/live/2000341/test/master.m3u8",
                    D + "akamai/bbb_30fps/bbb_30fps.mpd", D + "envivio/EnvivioDash3/manifest.mpd", D + "dash264/TestCases/1a/netflix/exMPD_BIP_TC1.mpd", D + "dash264/TestCases/2c/qualcomm/1/MultiResMPEG2.mpd", D + "dash264/TestCases/5b/nomor/6.mpd",
                    G + "angel-one/dash.mpd", G + "angel-one-widevine/dash.mpd", "https://media.axprod.net/TestVectors/v7-Clear/Manifest_1080p.mpd", "https://media.axprod.net/TestVectors/v7-MultiDRM-SingleKey/Manifest_1080p.mpd",
                    "https://rdmedia.bbc.co.uk/testcard/vod/manifests/avc-ctv-stereo-en.mpd", "https://livesim2.dashif.org/livesim2/testpic_2s/Manifest.mpd",
                    "https://cdn.bitmovin.com/content/assets/art-of-motion-dash-hls-progressive/mpds/f08e80da-bf1d-4e3d-8899-f0f6155f6efa.mpd", "https://demo.unified-streaming.com/k8s/features/stable/video/tears-of-steel/tears-of-steel.ism/.mpd",
                    "https://ftp.itec.aau.at/datasets/DASHDataset2014/BigBuckBunny/4sec/BigBuckBunny_4s_simple_2014_05_09.mpd"):
            try:
                badge = js(OPEN, base + "real.html?" + url, 3500); found = [r for r in js(ROWS) if "Real stream" in r]; say("==", url.split("/")[2], "/".join(url.split("/")[-2:]), "; badge", badge); [say("      ", r[:300]) for r in found]
                if not found or not found[0].endswith("Save"): say("   not offered; the server says", js("""const r = await Promise.race([fetch(arguments[0]).catch(String), sleep(15000).then(() => "no answer in 15 seconds")]); return typeof r == "string" ? r : [r.status, r.statusText, r.headers.get("content-type"), r.redirected ? r.url : ""]""", url), "; the browser blocked", js("""const log = JSON.parse(gBrowser.selectedBrowser.getContentBlockingLog() || "{}"); const names = {4096: "a tracker (strict protection)", 65536: "a social tracker", 64: "a fingerprinter", 2048: "a cryptominer", 8192: "level 1 loaded", 1048576: "level 2 loaded"}; return Object.entries(log).flatMap(([site, entries]) => entries.map(([state, yes]) => `${site}: ${names[state] ?? state} ${yes}`))""")); continue
                if click(url.split("/")[-1], "Save", "lowest"): newest(500 if "bbc.co.uk" in url else 200, "/".join(url.split("/")[-2:]), ffmpeg, ("Duration",))
                if js(LIST) and not js(LIST)[0]["stopped"]: say("   too slow, cancelled:", js(LIST)[0]); js("""const {MediaDownloads} = load(`${OWN}media/MediaDownloads.sys.mjs`); await MediaDownloads.remove(MediaDownloads.list(false)[0]); await sleep(1500)"""); known = len(js(LIST))
                last = (js(LIST) or [{}])[0]
                if last.get("problem"): say("   what the panel says:", [r[:260] for r in js(ROWS)][2:3], js("""return Services.console.getMessageArray().map(String).filter(t => /additions\\/|Media Grabber|media-grabber/.test(t)).slice(-2).map(t => t.slice(0, 400))"""))
                for f in files(): os.remove(os.path.join(down, f))
            except Exception as e: expect(url, False, repr(e)[:300])
    say("files", files()); say("messages:", js("""const own = Services.console.getMessageArray().map(String).filter(t => /additions\\/|Media Grabber/.test(t)); return own.slice(-12)"""))
finally:
    m.quit("eForceQuit"); browser.stop(wait=20); time.sleep(1)
    names = subprocess.run("tasklist" if WINDOWS else "ps -axo args", shell=True, capture_output=True, text=True, errors="replace").stdout
    left = [l[:120] for l in names.splitlines() if re.search(r"aria2c|yt-dlp|bin/media-grabber|/media-grabber$|ffmpeg", l) and "streams.py" not in l]; expect("no program is left behind", not left, left)
    shutil.rmtree(work, ignore_errors=True)
say("FAILED:" if FAILED else "everything as it should be", FAILED); sys.exit(bool(FAILED))
