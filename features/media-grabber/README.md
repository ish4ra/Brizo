# Media Grabber

The core of Phase 6, "Download Anything". It recognises videos, sounds, images and archives among the
network responses of a tab, refuses everything with DRM, and saves the rest with
[aria2](https://github.com/aria2/aria2), [FFmpeg](https://ffmpeg.org/) and
[yt-dlp](https://github.com/yt-dlp/yt-dlp). It needs Python 3.12 or newer, no Python packages, and has
nothing to do with the browser build.

**Status: a tested program that speaks Firefox's native messaging protocol, not connected to Brizo.**
There is no button for it in the browser yet ([what is missing](#before-brizo-can-use-it)).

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
| `enqueue_download` | `stream` with `video` and `audio` (IDs of tracks), or `url` with `tab`, `format` and `subtitles`. For both: `name`, `audio_only` | The new download |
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
- If the program itself is killed, a hidden folder `.brizo-…` stays among the downloads

## Before Brizo can use it

1. The browser's part: a panel, and code that reports responses and the use of DRM.
2. A packaged program. Most computers have no Python.
3. aria2, FFmpeg with ffprobe, and yt-dlp, in fixed versions with checked hashes and with their licences
   ([notices](../../THIRD_PARTY_NOTICES.md)). For YouTube, yt-dlp also needs a JavaScript runtime.
4. The marks that make macOS and Windows careful with files from the internet.
5. The browser's proxy, download folder and private windows.
6. A clear notice that people may only save what they are allowed to.

## Tests

```bash
python3 -B -m unittest discover -s features/media-grabber/tests
```

The tests run on every push. They need neither the network nor the three programs; stand-ins take their
place. Their DRM samples, playlists and media files are made in memory.

The real programs were tried by hand on Linux (2026-12-22) with a server on the same computer: aria2 1.37.0,
FFmpeg 6.1.1 and 9.0.2, yt-dlp 2026.12.12. **Not tried yet:** a real browser at the other end, real
websites, macOS and Windows.
