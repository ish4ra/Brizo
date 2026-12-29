# Media Grabber

Phase 6 of Brizo, "Download Anything": one click saves a video, a sound or an image from the page in the current tab.
There is nothing to install, and nobody needs a second program. Everything with DRM is refused.

**Status: in the browser from `0.1.0-beta.2` on, without other programs from `0.1.0-beta.3` on**
([D-034](../../docs/DECISIONS.md)). Tried with real websites on GitHub's Linux, macOS and Windows computers
([test matrix](#test-matrix)). The new version has not been used by a person yet, and YouTube could not be tried.

- [How it works](#how-it-works) · [What counts as DRM](#what-counts-as-drm) · [Other rules](#other-rules) ·
  [Not possible yet](#not-possible-yet)
- [The program in this folder](#the-program-in-this-folder), which most people don't need
- [Tests](#tests) · [Test matrix](#test-matrix)

## How it works

The browser does everything itself. Its part is in
[`engine/gecko/additions/media/`](../../engine/gecko/additions/media), and
[`content/media/`](../../engine/gecko/additions/content/media) has the parts that read and write files.

| Step | Files | |
| --- | --- | --- |
| Button in the toolbar | `MediaGrabber` | The number of videos, sounds and files that the page shows. Images, protected media, and videos that a page has only loaded in advance don't count |
| Notice media | `MediaDetector`, `MediaPageChild`, `PageData`, `FileInfo` | Looks at the responses that a page gets anyway, at what plays, and at the manifests that Facebook and Instagram write into their pages. The beginning of a file says whether it has pictures, sound or both |
| The rules | `Streams`, `Manifests`, `Drm`, `MediaKeysChild` | What is media, and what is protected. The browser itself says when a page uses DRM |
| The list | `Items`, `Titles` | Turns the many files of a video into one entry with a choice of qualities, and finds a name for it. A video that people hear is never saved without its sound |
| The panel | `MediaPanel` | What plays now comes first. A button for each quality and one for the sound, and the progress with pause and cancel |
| Load | `MediaDownloads`, `StreamJob`, `Pieces`, `MediaLoader` | Every file is an ordinary download of the browser. Six pieces at a time, asked for like the page did: with its cookies, its referrer and its container |
| Players with a protocol of their own | `PlaybackJob`, `MediaPlaybackChild`, `Players` | A hidden browser opens the page once more, in the same session. The page's own player plays the video without sound, and Brizo keeps the pieces that it hands to the browser. If the player begins with a low quality, it loads that part again in the chosen one |
| Put together | `MediaFile`, `content/media/` | A worker reads MPEG-TS, MP4, WebM, AAC, MP3 and Dolby Digital, and writes one ordinary MP4 file. Pictures and sound are copied, not encoded again. If something has arrived twice, `arrange.mjs` takes the better one |
| yt-dlp | `MediaHost` | Starts [the program in this folder](#the-program-in-this-folder), if somebody has yt-dlp |

## What counts as DRM

DRM is never removed or worked around. What is protected is refused, and an unknown kind of encryption
counts as protected.

- **HLS:** every encryption, except `AES-128` with a key that anybody can load over http or https. That one
  is part of HLS itself, and every player reads it without a DRM system. (To refuse it as well, change
  `checkHlsKey` in `Drm.sys.mjs` and `check_hls_key` in `drm.py`.)
- **DASH:** every sign of encryption anywhere in the manifest.
- **Files:** every file is searched for encrypted tracks while it is saved. If there is one, everything that
  was loaded is deleted.
- **The page:** if the browser reports that a page uses DRM, nothing that plays in this tab can be saved, and
  yt-dlp isn't asked. That lasts until the tab shows another page. The hidden browser stops for the same reason.
- A stream can only be saved after all its manifests were checked. The download uses exactly the content that
  was checked.

## Other rules

- **No request can do more than the page itself.** The addresses come from the page, so it also counts as the one who
  asks. A secret that a script of the page has added, such as a token, only goes to the server that got it from the page.
- No other program gets cookies or files. Only yt-dlp gets something: the address of the page, if somebody has it and asks it.
- The browser only looks at what pages load anyway. There is one exception: when somebody opens the panel, it asks for the
  beginning of files whose size or quality is not known yet.
- The list lives in the memory, as long as the page. Nothing is written down, and nothing leaves the computer.
- Names of files are cleaned. The ending comes from the kind of the file, so a video can't arrive as a program.
  Existing files are never replaced.
- A small manifest can stand for millions of long addresses. Everything that a website can send has a limit.
- Unfinished files are removed when the browser closes, paused ones as well.

## Not possible yet

- Live streams, DASH manifests with several periods, and HLS playlists with variables
- Subtitles
- Converting to another format. "Sound" gives an `.m4a` file with the sound as the website sent it. If that is Opus, it
  plays in browsers, but not in every music program
- Players with a protocol of their own: at most 1080p, and the page has to be able to play the video. If such a player
  shows more than two minutes, and more than a tenth of a video, in a lower quality, that part stays as it is
- Going on with a download after the browser was closed

## The program in this folder

These Python files were the first version of the Media Grabber (`0.1.0-beta.2`, D-029). Now they have two uses:

- **For people who have [yt-dlp](https://github.com/yt-dlp/yt-dlp).** If the browser finds yt-dlp, FFmpeg, and Python 3.12
  or newer, the panel offers to look for the video of a page with yt-dlp, and **Settings › Media Grabber** mentions it.
  Everybody else sees nothing of it. Brizo doesn't bring these programs along ([licences](../../THIRD_PARTY_NOTICES.md)),
  and never gives them cookies: yt-dlp only sees what a visitor without an account sees.
- **As the second version of the rules.** The tests put the same questions to Python and to the browser's JavaScript, and
  both have to give the same answer.

The files are packaged as `media-grabber/`, next to the browser's program. The browser looks for the programs in the
`PATH` and where Homebrew, MacPorts, python.org, winget, Scoop and Chocolatey put them. On Windows, it also reads the
current `PATH` from the registry. The program starts when it is needed, and ends after a minute without work.

yt-dlp has to follow the websites, so it needs updates: `brew upgrade yt-dlp` or `winget upgrade yt-dlp.yt-dlp`. The
packages of Linux distributions are often older. For YouTube, yt-dlp also needs a JavaScript runtime (winget's package
brings one along).

### Use without the browser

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
`size`, `content_range`, `disposition`, `referer`, `user_agent`, the content of a manifest in `text`,
the first bytes of a media file in `start` (Base64), and in `asked_for` the first address, if a server has
sent the page to another one. `key_system` tells that the page really uses DRM.

An error has a sentence for the user and one of these codes: `protected`, `content_needed` (load `urls`
and send them with `detect_streams`), `unreadable`, `not_supported`, `bad_request`, `program_missing`,
`not_possible`, `not_found`, `failed`, `internal`.

### Its files

It can also save streams, with [aria2](https://github.com/aria2/aria2) and [FFmpeg](https://ffmpeg.org/). The browser no
longer uses that part.

| Step | File | |
| --- | --- | --- |
| Talk to the browser | [`native_host.py`](native_host.py) | Checks the type of every parameter. Messages: at most 64 MiB in, 1 MiB out (Firefox's limit) |
| Recognise streams | [`stream_classifier.py`](stream_classifier.py) | One list per tab. The many requests of a stream become one entry |
| Read manifests | [`manifests.py`](manifests.py) | HLS playlists and DASH manifests |
| Find DRM | [`drm.py`](drm.py) | In manifests, in MP4 and WebM files, and in what the page uses |
| Queue | [`queue.py`](queue.py) | Three downloads at a time: queued, downloading, merging, completed, and paused, failed or cancelled |
| Run the programs | [`orchestrator.py`](orchestrator.py) | aria2 loads files, with several connections. FFmpeg puts the pieces, picture and sound together without changing them. yt-dlp handles pages whose video can't be recognised by its requests |

### Its rules

- Only `http` and `https`. A redirect to something else, or from `https` to `http`, ends the download.
- There is never a shell. Nothing from a website gets into the arguments of aria2 and FFmpeg; yt-dlp gets the
  page's address and the chosen format and languages, which are checked before.
- aria2 and yt-dlp check the servers' certificates. FFmpeg doesn't (version 6.1.1 loaded the pieces of a
  playlist from a server with a false certificate, even with `-tls_verify 1`). So FFmpeg only gets local files.
- With yt-dlp, the progress starts again for the sound, and other users of the computer can see the page's
  address in the list of processes.
- If the program itself is killed, a hidden folder `.media-grabber-…` stays among the downloads.

## Tests

```bash
python3 -B -m unittest discover -s features/media-grabber/tests    # the rules, in Python and in JavaScript
python3 -B -m unittest discover -s engine/gecko/tests -p "test_media*.py"
```

They run on every push, offline, in a few seconds. The second line tries the parts that need no browser with small films
and pages like those of real websites.

[`media_checks.py`](../../engine/gecko/media_checks.py) is the test in the running browser, on Linux, macOS and Windows, for
every pull request that changes the browser and for every build. It brings a small website that does what makes the large
ones difficult:

| Page | What makes it difficult |
| --- | --- |
| A post | One file, which the server only gives to a browser that has signed in and comes from the page |
| A reel, as on Facebook, Instagram and Reddit | Pictures and sound in two files on another host, loaded in parts |
| Three streams | HLS and DASH with several qualities, and HLS with AES-128. The server sends the first one's playlists to another address, and their pieces to another host |
| A radio | HLS with only sound: the playlist doesn't say so, but its first piece does |
| A clip, as on YouTube | A player with a protocol that nobody else can read. It begins with a low quality, changes it in the middle, and forgets what it has played |
| A song | Two languages, qualities for old and new players, and "only the sound" |
| Four pages with DRM | FairPlay, Widevine, a protected file, and a player that asks for keys: nothing may be offered or saved |

A click on the first button in the panel has to be enough. The browser then plays every new film, and the check compares
it with the original, picture by picture.

## Test matrix

### Real websites, `0.1.0-beta.3`

On 2026-12-27 and 2026-12-29 a running Brizo, put together with [`compose.sh`](../../engine/gecko/compose.sh), opened real
pages on GitHub's computers. Nobody was signed in. The test saved the video that was playing, in its best quality or, if it was long, in a
smaller one, and then only its sound. In the last round, that made 129 files from 48 addresses. FFmpeg decoded the first
minute of every file without an error, and in every film, pictures and sound had about the same length. An empty field
means: no result there. "Player for other websites" is the page that other websites show in a frame. The test opened it by
its own address.

| | Saved | Linux | Windows | macOS |
| --- | --- | --- | --- | --- |
| Facebook: reels and Watch | 720p with sound | ✅ | ✅ | ✅ |
| Instagram: reels and posts | 640p and 720p with sound | ✅ | ✅ | ✅ |
| TikTok: a video | 540p with sound | ✅ | ✅ | ✅ |
| TikTok: the page of a profile, as a file or through the hidden browser | 540p and 720p with sound | ✅ | ✅ | |
| Bluesky | 720p with sound | ✅ | ✅ | ✅ |
| Reddit's video server | 360p with sound | ✅ | ✅ | ✅ |
| X | 720p with sound | ✅ | ✅ | ✅ |
| Vimeo's player for other websites | 360p with sound | ✅ | ✅ | ✅ |
| Dailymotion | 288p with sound | ✅ | ✅ | ✅ |
| VK, a clip on Twitch | 1080p with sound | ✅ | | |
| Threads, Tumblr, Odysee, Streamable, Wikimedia Commons, TED, archive.org, CNN, Telegram, LinkedIn, 9GAG | 360p to 720p with sound | ✅ | | |
| Imgur | 390p, a video without sound | ✅ | | |
| The players of Facebook, X and TikTok for other websites | 540p and 720p with sound | ✅ | | |
| The players of SoundCloud and Bandcamp for other websites | sound | ✅ | | |
| Coub | the video and its sound as two files, as the website has them | ✅ | | |

- **YouTube could not be tried.** It asks these computers to sign in, "to confirm you're not a bot". The same goes for
  bilibili, Rumble, Pinterest, Mixcloud, and the pages of Reddit and Vimeo. YouTube is the first point of the
  [checklist for the owner](../../docs/OWNER_TEST_CHECKLIST.md).
- **Not tried: pages that need an account.** The website of the checks has a page like that. SoundCloud's own page wanted one
  in the last round. In earlier rounds, songs could be saved from it.
- Some videos have no sound for visitors without an account. One reel on Facebook was like that. On Instagram, the page itself
  says so.
- On the Mac, the click of the test opened a link on TikTok's profile pages, and not a video.
- A video on Vimeo with PlayReady was refused, as it should be.
- Websites change. This list says what worked on those days.

### `0.1.0-beta.2`, with the other programs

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
