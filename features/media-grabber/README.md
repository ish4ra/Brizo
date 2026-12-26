# Media Grabber

The core of Phase 6, "Download Anything". It recognises videos, sounds, images and archives among the
network responses of a tab, refuses everything with DRM, and saves the rest with
[aria2](https://github.com/aria2/aria2), [FFmpeg](https://ffmpeg.org/) and
[yt-dlp](https://github.com/yt-dlp/yt-dlp). It needs Python 3.12 or newer and no Python packages.

**Status: part of the browser from `0.1.0-beta.2` on** ([how](#in-the-browser)). Tried with real programs and real streams
on GitHub's Linux, macOS and Windows computers ([test matrix](#test-matrix)). No person has used it on a Mac or on Windows
yet.

## Use

`python3 features/media-grabber` waits for messages on its standard input, as Firefox sends them: JSON,
with the length in front. It looks for the three programs in the folders of `PATH`, and saves to
`Downloads` in the user's home folder. This script lists the qualities of a stream:

```python
import json, struct, subprocess, sys

program = subprocess.Popen([sys.executable, "features/media-grabber"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

def ask(method, **params):
    data = json.dumps({"id": 1, "method": method, "params": params}).encode()
    program.stdin.write(struct.pack("=I", len(data)) + data)
    program.stdin.flush()
    return json.loads(program.stdout.read(struct.unpack("=I", program.stdout.read(4))[0]))

playlist = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=1280x720\n720.m3u8\n"
print(ask("detect_streams", tab=1, responses=[{"url": "https://media.example/film.m3u8", "text": playlist}]))
```

| Method | Parameters | Result |
| --- | --- | --- |
| `detect_streams` | `tab`, `responses`, `key_system`, `new_page` | What this tab offers. Each stream has its `tracks` (qualities and languages), the DRM system in `protected`, and in `unchecked` its manifest, if the content is missing |
| `probe_formats` | `url`, `tab` | The qualities and subtitles that yt-dlp finds on a page |
| `enqueue_download` | `stream` with `video` and `audio` (IDs of tracks), or `url` with `tab`, `format` and `subtitles`. For both: `name`, `audio_only`, `folder` (without it: `Downloads`) | The new download |
| `pause`, `resume`, `cancel` | `download` | The download. `resume` also tries a failed one again |
| `status` | `download`, or nothing for all | State, progress, speed, files and error |

A response needs only its `url`. The rest is what the browser knows: `content_type`, `status`, `method`,
`size`, `content_range`, `disposition`, `referer`, `user_agent`, the content of a manifest in `text`, and
the first bytes of a media file in `start` (Base64). `key_system` tells that the page really uses DRM.

An error has a sentence for the user and one of these codes: `protected`, `content_needed` (load `urls`
and send them with `detect_streams`), `unreadable`, `not_supported`, `bad_request`, `program_missing`,
`not_possible`, `not_found`, `failed`, `internal`.

## What it does

| Step | File | |
| --- | --- | --- |
| Talk to the browser | [`native_host.py`](native_host.py) | Checks the type of every parameter. Messages: at most 64 MiB in, 1 MiB out (Firefox's limit) |
| Recognise streams | [`stream_classifier.py`](stream_classifier.py) | One list per tab. The many requests of a stream become one entry |
| Read manifests | [`manifests.py`](manifests.py) | HLS playlists and DASH manifests |
| Find DRM | [`drm.py`](drm.py) | In manifests, in MP4 and WebM files, and in what the page uses |
| Queue | [`queue.py`](queue.py) | Three downloads at a time: queued, downloading, merging, completed, and paused, failed or cancelled |
| Run the programs | [`orchestrator.py`](orchestrator.py) | aria2 loads files, with several connections. FFmpeg puts the pieces, picture and sound together without changing them. yt-dlp handles pages whose video can't be recognised by its requests |

## What counts as DRM

DRM is never removed or worked around. What is protected is refused, and an unknown kind of encryption
counts as protected.

- **HLS:** every encryption, except `AES-128` with a key that anybody can load over http or https. That one
  is part of HLS itself, and every player reads it without a DRM system. (To refuse it as well, change
  `check_hls_key` in `drm.py`.)
- **DASH:** every sign of encryption anywhere in the manifest.
- **Files:** every file is searched for encrypted tracks before it is saved. If there is one, everything that
  was loaded is deleted.
- **The page:** if the browser reports that a page uses DRM, nothing that plays in this tab can be saved, and
  yt-dlp isn't asked. That lasts until the tab shows another page.
- A stream can only be saved after all its manifests were checked. The download uses exactly the content that
  was checked.

## Other rules

- Only `http` and `https`. A redirect to something else, or from `https` to `http`, ends the download.
- There is never a shell. Nothing from a website gets into the arguments of aria2 and FFmpeg; yt-dlp gets the
  page's address and the chosen format and languages, which are checked before.
- aria2 and yt-dlp check the servers' certificates. FFmpeg doesn't (version 6.1.1 loaded the pieces of a
  playlist from a server with a false certificate, even with `-tls_verify 1`). So FFmpeg only gets local files.
- Names of files are cleaned. The ending comes from a fixed list, so a video can't arrive as a program.
  Existing files are never replaced.
- Cookies are never passed on. Files that need a signed-in user can't be saved.
- A small manifest can stand for millions of long addresses. Everything that a website can send has a limit.
- The programs end when the browser closes. Unfinished downloads are deleted, paused ones as well.

## Not possible yet

- Live streams, DASH manifests with several periods, and HLS playlists with variables
- Subtitles of HLS and DASH streams. For pages, yt-dlp saves them
- Converting to another format
- Going on with a download after the browser was closed
- With yt-dlp, the progress starts again for the sound, and other users of the computer can see the page's
  address in the list of processes
- If the program itself is killed, a hidden folder `.media-grabber-…` stays among the downloads

## In the browser

The browser's half is in [`engine/gecko/additions/media/`](../../engine/gecko/additions/media) (D-029).

| Step | File | |
| --- | --- | --- |
| Button in the toolbar | `MediaGrabber.sys.mjs` | The number of videos, sounds and files of the tab. Images and protected media don't count |
| Notice media | `MediaDetector.sys.mjs`, `MediaKeysChild.sys.mjs`, `MediaKeysParent.sys.mjs` | Looks at the responses that a page gets anyway, copies playlists (many servers compress them), and learns from the browser when a page uses DRM |
| The rules | `Streams.sys.mjs`, `Manifests.sys.mjs`, `Drm.sys.mjs` | The same as in the three Python files, in JavaScript. Most computers have no Python |
| Panel | `MediaPanel.sys.mjs` | Qualities, languages, downloads, and the notice that people may only save what they are allowed to |
| Save | `MediaDownloads.sys.mjs` | Every file is an ordinary download of the browser. Single files come from the browser itself, and are checked for DRM when they have arrived |
| Run this program | `MediaHost.sys.mjs` | Starts it when a stream or the video of a page is saved, and ends it after a minute without work |

This folder's Python files are packaged as `media-grabber/`, next to the browser's program. The browser looks for
Python, aria2, FFmpeg and yt-dlp in the `PATH` and where Homebrew, MacPorts, python.org, winget, Scoop and Chocolatey
put them. On Windows, it also reads the current `PATH` from the registry. winget notes FFmpeg only there, and a
running program doesn't learn of it. **Settings › Media Grabber** shows what the browser has found, and a command that
installs the rest. It works without a restart of the browser. Without these programs, single files still work.

yt-dlp has to follow the websites, so it needs updates: `brew upgrade yt-dlp` or `winget upgrade yt-dlp.yt-dlp`. The
packages of Linux distributions are often older. For YouTube, yt-dlp also needs a JavaScript runtime (winget's package
brings one along).

## Tests

```bash
python3 -B -m unittest discover -s features/media-grabber/tests
```

The tests run on every push. They need neither the network nor the three programs; stand-ins take their
place. Their DRM samples, playlists and media files are made in memory. `test_browser_side.py` runs the other tests of
the rules once more, and puts each of their questions to the browser's JavaScript as well (with Node.js). Both sides have
to give the same answer.

GitHub's browser check opens a small test page on Linux, macOS and Windows, for every pull request that changes the
browser. The Media Grabber counts its media, offers the right qualities and languages, saves a sound, refuses a
protected stream, and starts the Python program. That check does not install the other programs.

## Test matrix

On 2026-12-26 a running Brizo, put together with [`compose.sh`](../../engine/gecko/compose.sh), was tried on GitHub's
computers. It started without the programs. Then the command from **Settings › Media Grabber** installed them, and
**Check again** found them without a restart ([results](https://github.com/ish4ra/Brizo/actions/runs/51884427725)).

| | Ubuntu 26.04 | macOS 26, Apple silicon | Windows Server 2025 |
| --- | --- | --- | --- |
| FFmpeg | 8.0.1 | 9.1 | N-129398, a daily build |
| yt-dlp | the one of Ubuntu | 2026.12.12 | 2026.12.12 |
| HLS: two qualities, "sound only" | ✅ | ✅ | ✅ |
| HLS with sound in files without a container: AAC, MP3, AC-3, E-AC-3 | ✅ | ✅ | ✅ |
| DASH | ✅ | ✅ | ✅ |
| The video of a page, through yt-dlp | ✅ | ✅ | ✅ |
| Pause, continue, cancel. No program and no file is left behind | ✅ | ✅ | ✅ |
| The demo pages of hls.js and dash.js, a video on a page of MDN | ✅ | ✅ | ✅ |
| A video of Wikimedia Commons, through yt-dlp | ❌ Ubuntu's yt-dlp doesn't find it | ✅ | ✅ |

On Linux also 26 public test streams, each opened by a page of another website, and saved in the lowest quality:

| Result | Streams |
| --- | --- |
| Saved in full length, with picture and sound (17) | Apple: fMP4, TS, 4×3, 16×9, HEVC · Shaka Player: Angel One, HLS and DASH · Unified Streaming: Tears of Steel, HLS and DASH · THEOplayer: Elephants Dream · Akamai's DASH samples: Big Buck Bunny, Envivio, Netflix, Qualcomm · Axinom: without DRM · ITEC: Big Buck Bunny (it has no sound) · BBC: test card, 1 hour |
| Not offered, and the panel says why (4) | Shaka Player: Angel One with Widevine · Axinom: with PlayReady · a live stream · a manifest with several periods |
| Not there any more (4) | Three addresses of Bitmovin, and the playlists of a live stream of Akamai |
| Blocked by Brizo's strict tracking protection, so the page can't play it either (1) | JW Player: Oceans |

**Not tried yet:** large video websites such as YouTube, and subtitles.
