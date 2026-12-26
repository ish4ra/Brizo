# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Build and run the commands of the download programs: aria2c, FFmpeg and yt-dlp.

Rules that the tests enforce:

- A program gets a list of arguments. There is never a shell.
- Only http and https addresses are loaded. A redirect to another kind of address ends the download,
  and so does one from https to http.
- Nothing from a website gets into the arguments of aria2c and FFmpeg. yt-dlp gets the address of
  the page, and the chosen format and languages.
- Every download has a folder of its own, in which the programs use fixed names. The result moves
  out of it under a cleaned name, and never over an existing file.
- aria2c and yt-dlp check the certificates of servers. FFmpeg doesn't, so it only reads local files.
- The programs' own settings files are ignored. No argument switches off a protection, decrypts
  DRM or starts something else.
"""
import collections
import contextlib
import dataclasses
import itertools
import json
import mmap
import os
import pathlib
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import typing
import unicodedata
import urllib.parse

from . import GrabberError, drm, manifests
from .queue import Progress
from .stream_classifier import EXTENSIONS, MANIFESTS, Kind, address, extension_of

WINDOWS = os.name == "nt"
MAX_PROBE_SIZE = 64 * 1024 ** 2
PROBE_SECONDS = 90
STOP_SECONDS = 2  # for a program that was asked to end


class BadRequest(GrabberError):
    code = "bad_request"


class NotSupported(GrabberError):
    code = "not_supported"


class ProgramMissing(GrabberError):
    code = "program_missing"


class DownloadFailed(GrabberError):
    code = "failed"


# --- Input from outside --------------------------------------------------------------------------


def check_url(url):
    """The address itself, if a download program may load it."""
    try:
        parts = urllib.parse.urlsplit(url) if re.fullmatch(r"[!-~]{1,8000}", url) else None
        # yt-dlp takes instructions from addresses that contain its marker.
        if (parts and parts.scheme in ("http", "https") and parts.hostname and parts.port != 0
                and "@" not in parts.netloc and "__youtubedl_smuggle" not in url):
            return url
    except ValueError:
        pass
    raise BadRequest("Only complete http and https addresses can be downloaded.")


def check_folder(path):
    """The folder as a path. It has to be there already."""
    if (folder := pathlib.Path(path)).is_absolute() and folder.is_dir():
        return folder
    raise BadRequest("The folder for downloads doesn't exist.")


def check_header(value):
    """The value itself, if it is safe as an HTTP header."""
    if not re.fullmatch(r"[ -~]{0,8000}", value):
        raise BadRequest("A header contains characters that aren't allowed.")
    return value


RESERVED = re.compile(r"(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9¹²³]) *(\.|$)", re.I)


def safe_name(text, fallback="download"):
    """A file name without its ending that every system accepts and that can't lead to another folder."""
    text = unicodedata.normalize("NFC", text[:1000])
    # Control characters, and invisible ones that could turn "gpj.exe" around on the screen
    text = "".join(" " if c.isspace() else c for c in text if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
    text = " ".join(re.sub(r'[<>:"/\\|?*]', "_", text).split()).strip(". -")[:120]
    while len(text.encode()) > 180:  # leaves room for " (12).de.srt" within 255 bytes
        text = text[:-1]
    text = text.rstrip(". ")
    if RESERVED.match(text):  # Windows opens a device instead
        text = f"_{text}"
    return text or fallback


def place(results, folder, name):
    """Move finished files [(path, ending)] into the folder. Existing files are never replaced."""
    for attempt in range(10_000):
        stem = f"{name} ({attempt})" if attempt else name
        targets = [folder / f"{stem}{ending}" for _, ending in results]
        reserved = []
        try:
            for target in targets:
                target.open("x").close()  # fails if there is something with this name, even a link
                reserved.append(target)
            for path, _ in results:
                os.replace(path, reserved[0])
                reserved.pop(0)
            return [target.name for target in targets]
        except FileExistsError:
            continue
        finally:
            for target in reserved:
                target.unlink()
    raise DownloadFailed("The download folder has too many files with this name.")


def check_file(path):
    """Refuse a downloaded file with DRM, or a web page that the server sent in its place."""
    with path.open("rb") as file:
        start = file.read(512)
        if not start:
            return
        if start.lstrip(b"\xef\xbb\xbf \t\r\n").lower().startswith((b"<!doctype html", b"<html")):
            raise DownloadFailed("The server sent a web page instead of the file. It probably wants a signed-in user.")
        with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            drm.check_media(data)


# --- Jobs ----------------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Step:
    """One start of a program."""
    program: str
    arguments: tuple
    read: typing.Callable = lambda line: None  # turns a line of the program's output into a Progress
    text: str = ""  # for its standard input
    merging: bool = False


@dataclasses.dataclass(frozen=True)
class _Job:
    """Something to download. A job with unsafe values can't be made."""
    name: str  # of the finished file, without its ending
    folder: pathlib.Path | None = dataclasses.field(default=None, kw_only=True)  # for this file. None: the usual one

    def __post_init__(self):
        object.__setattr__(self, "name", safe_name(self.name))


@dataclasses.dataclass(frozen=True)
class FilesJob(_Job):
    """Files that aria2c loads, and what FFmpeg makes of them."""
    extension: str
    files: dict  # local name -> address
    referer: str = ""
    user_agent: str = ""
    sources: tuple = ()  # lists or playlists for FFmpeg, the picture before the sound. Empty: the file is ready
    texts: dict = dataclasses.field(default_factory=dict)  # their content
    format: str = ""  # what FFmpeg writes
    audio_only: bool = False

    def __post_init__(self):
        super().__post_init__()
        for url in self.files.values():
            check_url(url)
        check_header(self.referer)
        check_header(self.user_agent)
        if len(self.files) * (len(self.referer) + len(self.user_agent)) > manifests.MAX_ADDRESSES:
            raise BadRequest("The headers are too long for so many files.")

    @property
    def programs(self):
        return ("aria2c", "ffmpeg") if self.sources else ("aria2c",)

    def steps(self, folder, programs):
        """The programs to run in the folder."""
        reader = Aria2Reader(folder, self.files)
        if missing := {name: url for name, url in self.files.items() if name not in reader.complete}:
            yield Step("aria2c", aria2_arguments(len(self.files)), reader, aria2_list(missing, self.referer, self.user_agent))
        if len(reader.complete) < len(self.files):
            raise DownloadFailed("Not all files have arrived.")
        if self.sources:
            for name, text in self.texts.items():
                (folder / name).write_text(text, encoding="utf-8", errors="replace", newline="\n")
            yield Step("ffmpeg", ffmpeg_arguments(self.sources, self.format, self.audio_only), merging=True)

    def results(self, folder):
        return [(folder / ("result" if self.sources else next(iter(self.files))), f".{self.extension}")]


@dataclasses.dataclass(frozen=True)
class PageJob(_Job):
    """A video that yt-dlp finds on a page."""
    url: str
    format: str = ""  # an ID from `probe`. Empty: the best quality
    audio_only: bool = False
    subtitles: tuple = ()  # languages
    programs = ("yt-dlp", "ffmpeg")

    def __post_init__(self):
        super().__post_init__()
        check_url(self.url)
        if not re.fullmatch(r"[^\"\\\s]{0,200}", self.format):
            raise BadRequest("This format doesn't exist.")
        # yt-dlp also takes "all" and patterns, which would load hundreds of files.
        if not all(re.fullmatch(r"(?!all$)[A-Za-z][A-Za-z0-9_-]{1,30}", language) for language in self.subtitles):
            raise BadRequest("This subtitle language doesn't exist.")

    def steps(self, folder, programs):
        yield Step("yt-dlp", (*YTDLP, *ytdlp_arguments(self, programs["ffmpeg"])), read_ytdlp)

    def results(self, folder):
        media, subtitles = [], []
        for path in sorted(folder.iterdir()):
            if match := re.fullmatch(r"media\.(\w+)", path.name):
                if EXTENSIONS.get(match[1]) in (Kind.VIDEO, Kind.AUDIO):
                    check_file(path)
                    media.append((path, f".{match[1]}"))
            elif re.fullmatch(r"media\.[\w-]+\.(srt|vtt|ass|lrc|ttml)", path.name):
                subtitles.append((path, path.name.removeprefix("media")))
        if len(media) != 1:
            raise DownloadFailed("No file arrived. Live streams can't be saved yet.")
        return media + subtitles


# --- aria2c --------------------------------------------------------------------------------------

FEW = 2  # A job with more files than this is a stream in pieces, not one or two large files.


def aria2_arguments(count):
    """Load the files that are listed on the standard input."""
    connections, files = (4, 2) if count <= FEW else (1, 6)
    return (
        "--no-conf=true", "--no-netrc=true", "--input-file=-", "--dir=.",
        # A downloaded torrent or metalink file must not start further downloads.
        "--follow-torrent=false", "--follow-metalink=false",
        "--check-certificate=true",
        # Files in the folder are from an earlier try. aria2c goes on where its notes (*.aria2) end,
        # and starts from the beginning if there are none.
        "--allow-overwrite=true", "--auto-file-renaming=false", "--always-resume=false",
        "--auto-save-interval=5", "--file-allocation=none",
        f"--split={connections}", f"--max-connection-per-server={connections}", "--min-split-size=1M",
        f"--max-concurrent-downloads={files}",
        "--max-tries=5", "--retry-wait=2", "--connect-timeout=30", "--timeout=60",
        # Some servers send everything compressed, asked or not. Without this, the files would stay that way.
        "--http-accept-gzip=true",
        "--console-log-level=notice", "--show-console-readout=false", "--summary-interval=1",
        "--human-readable=false", "--enable-color=false", "--download-result=hide",
        f"--stop-with-process={os.getpid()}",
    )


def aria2_list(files, referer="", user_agent=""):
    """The list for the standard input. There, other users of the computer can't see the addresses."""
    headers = "".join(f"  {name}={value}\n" for name, value in (("referer", referer), ("user-agent", user_agent)) if value)
    return "".join(f"{url}\n  out={name}\n{headers}" for name, url in files.items())


class Aria2Reader:
    """Reads aria2c's output, checks every file that arrives, and remembers in a list on the disk which ones are there."""
    SUMMARY = re.compile(r"\[#\w+ (\d+)B/(\d+)B\b.*?(?: DL:(\d+)B)?(?: ETA:\w+)?\]")

    def __init__(self, folder, files):
        self._folder = folder
        self._files = files
        self._secure = all(url.lower().startswith("https:") for url in files.values())
        self._journal = folder / "complete.txt"
        self.complete = set(self._journal.read_text().split()) & files.keys() if self._journal.exists() else set()
        self._bytes = sum((folder / name).stat().st_size for name in self.complete)
        self._active = {}  # name -> (loaded, whole size, speed)
        self._summary = None

    def __call__(self, line):
        if match := self.SUMMARY.match(line):
            self._summary = tuple(int(value or 0) for value in match.groups())
            return None
        _, redirect, target = line.partition(" Redirecting to ")
        if redirect and not target.lower().startswith("https://" if self._secure else ("https://", "http://")):
            raise DownloadFailed("The server redirects to an address that isn't secure.")
        kind, _, path = line.partition(": ")
        name = path.rpartition("/")[2]
        if name not in self._files or name in self.complete:
            return None
        if kind.endswith("Download complete"):
            check_file(self._folder / name)  # A file that doesn't pass stays off the list, so the next try loads it again.
            self._active.pop(name, None)
            self.complete.add(name)
            self._bytes += (self._folder / name).stat().st_size
            with self._journal.open("a") as journal:
                journal.write(f"{name}\n")
        elif kind == "FILE" and self._summary:
            self._active[name], self._summary = self._summary, None
        return self._progress()

    def _progress(self):
        done, total, speed = (sum(numbers[i] for numbers in self._active.values()) for i in range(3))
        done, total, started = done + self._bytes, total + self._bytes, len(self.complete) + len(self._active)
        if len(self._files) > FEW:
            # Nobody knows the sizes of the files that haven't started, so the files are counted.
            parts = sum(loaded / whole for loaded, whole, _ in self._active.values() if whole)
            return Progress(done, None, speed, (len(self.complete) + parts) / len(self._files))
        if started < len(self._files) or not total or not all(whole for _, whole, _ in self._active.values()):
            return Progress(done, None, speed)
        return Progress(done, total, speed, done / total)


# --- FFmpeg --------------------------------------------------------------------------------------

MEDIA_FORMATS = "mov,matroska,mpegts,mpeg,avi,flv,ogg,asf,mp3,aac,flac,wav"


def ffmpeg_arguments(sources, output_format, audio_only=False):
    """Put local files together without changing pictures or sound."""
    arguments = ["-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    for source in sources:
        # The two lists keep FFmpeg away from the network, and from files that only pretend to be media.
        if source.endswith(".m3u8"):
            arguments += ["-protocol_whitelist", "file,crypto", "-format_whitelist", "hls,mpegts,mov,aac,mp3,ac3,eac3",
                          "-f", "hls", "-i", source]
        else:
            arguments += ["-protocol_whitelist", "file,concatf", "-format_whitelist", MEDIA_FORMATS, "-i", f"concatf:{source}"]
    if audio_only:
        arguments += ["-map", "0:a:0"]
    elif len(sources) == 2:
        arguments += ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        arguments += ["-map", "0:v:0?", "-map", "0:a:0?"]
    return (*arguments, "-c", "copy", "-f", output_format, "result")


# --- yt-dlp --------------------------------------------------------------------------------------

YTDLP = ("--ignore-config", "--no-plugin-dirs", "--no-remote-components", "--no-cache-dir", "--no-warnings",
         "--color", "never", "--no-playlist", "--playlist-items", "1")


def ytdlp_arguments(job, ffmpeg):
    arguments = [
        "--quiet", "--progress", "--newline",
        "--progress-template", "download:grabber-load %(progress.downloaded_bytes)s %(progress.total_bytes)s "
                               "%(progress.total_bytes_estimate)s %(progress.speed)s",
        "--progress-template", "postprocess:grabber-step %(progress.postprocessor)s",
        "--output", "media.%(ext)s", "--match-filters", "!is_live", "--concurrent-fragments", "4",
        # yt-dlp would let FFmpeg load some streams. This allows it to work on local files only.
        "--ffmpeg-location", ffmpeg, "--downloader-args", "ffmpeg_i:-protocol_whitelist file",
    ]
    chosen = f'best*[format_id="{job.format}"]'
    if job.audio_only:
        arguments += ["--extract-audio", "--format", chosen if job.format else "bestaudio/best"]
    else:
        arguments += ["--format", f"{chosen}+bestaudio/{chosen}" if job.format else "bestvideo*+bestaudio/best"]
    if job.subtitles:
        arguments += ["--write-subs", "--write-auto-subs", "--sub-langs", ",".join(job.subtitles),
                      "--sub-format", "srt/vtt/best", "--convert-subs", "srt"]
    return (*arguments, "--", job.url)


def read_ytdlp(line):
    word, _, rest = line.partition(" ")
    if word == "grabber-step" and rest in ("Merger", "ExtractAudio"):
        return Progress(merging=True)
    if word != "grabber-load":
        return None
    done, total, estimate, speed = (int(float(text)) if re.fullmatch(r"\d+(\.\d+)?", text) else None for text in rest.split())
    total = total or estimate
    return Progress(done, total, speed, min(done / total, 1) if done and total else None)


NO_VIDEO = "There is no video on this page that yt-dlp can save. If there should be one, a newer yt-dlp may help."


def describe_video(data):
    """What somebody needs to choose a quality, out of everything that yt-dlp says about a video."""
    data = next(iter(data["entries"] or ()), None) if "entries" in data else data
    if not data or not data.get("formats"):
        raise DownloadFailed(NO_VIDEO)
    formats = [{"id": entry["format_id"], "extension": entry.get("ext"), "width": entry.get("width"), "height": entry.get("height"),
                "frame_rate": entry.get("fps"), "bitrate": entry.get("tbr"), "language": entry.get("language"),
                "size": entry.get("filesize") or entry.get("filesize_approx"), "note": entry.get("format_note"),
                "video_codec": entry.get("vcodec"), "audio_codec": entry.get("acodec")}
               for entry in data["formats"] if not entry.get("has_drm") and entry.get("ext") != "mhtml"]
    return {"title": data.get("title") or "", "duration": data.get("duration"), "is_live": bool(data.get("is_live")),
            "formats": formats, "subtitles": sorted((data.get("subtitles") or {}).keys() - {"live_chat"}),
            "automatic_subtitles": sorted(data.get("automatic_captions") or ())}


# --- From a stream to a job ------------------------------------------------------------------------

# FFmpeg's name for the format, ending of the file
MP4, M4A, WEBM, OGG, MKV, MKA = (("mp4", "mp4"), ("mp4", "m4a"), ("webm", "webm"), ("ogg", "ogg"), ("matroska", "mkv"),
                                 ("matroska", "mka"))
ENDINGS = {"video/mp4": "mp4", "video/webm": "webm", "video/x-matroska": "mkv", "video/quicktime": "mov", "video/ogg": "ogv",
           "video/x-msvideo": "avi", "video/x-flv": "flv", "video/3gpp": "3gp", "video/mpeg": "mpg", "audio/mpeg": "mp3",
           "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac", "audio/ogg": "ogg", "audio/webm": "weba",
           "audio/flac": "flac", "audio/wav": "wav", "audio/x-wav": "wav", "image/jpeg": "jpg", "image/png": "png",
           "image/gif": "gif", "image/webp": "webp", "image/avif": "avif", "image/svg+xml": "svg", "image/bmp": "bmp",
           "image/tiff": "tiff", "image/jxl": "jxl", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico",
           "application/zip": "zip", "application/x-zip-compressed": "zip", "application/x-7z-compressed": "7z",
           "application/vnd.rar": "rar", "application/x-rar-compressed": "rar", "application/gzip": "gz",
           "application/x-gzip": "gz", "application/x-tar": "tar", "application/x-bzip2": "bz2", "application/x-xz": "xz",
           "application/zstd": "zst"}


def plan(stream, name="", video="", audio="", audio_only=False, folder=None):
    """The job that saves a stream of the classifier. `video` and `audio` are IDs of tracks, empty for the best ones."""
    stream.check()
    if stream.kind in MANIFESTS:
        return dataclasses.replace(_plan_manifest(stream, name, video, audio, audio_only), folder=folder)
    # The ending always comes from the lists above, so a video can't turn into a program.
    ending = extension_of(stream.name)
    if EXTENSIONS.get(ending) is not stream.kind:
        ending = ENDINGS.get(stream.mime_type, "bin")
    texts, output = {}, ("", ending)
    if audio_only and stream.kind is Kind.VIDEO:
        texts = {"a.txt": "media\n"}
        output = {"mp4": M4A, "m4v": M4A, "mov": M4A, "3gp": M4A, "webm": OGG, "ogv": OGG}.get(ending, MKA)
    job = _files_job(stream, name or stream.name.removesuffix(f".{ending}"), output, {"media": stream.url}, texts, bool(texts))
    return dataclasses.replace(job, folder=folder)


def _files_job(stream, name, output, files, texts, audio_only):
    output_format, ending = output
    return FilesJob(name.removesuffix(f".{ending}"), ending, files, stream.referer, stream.user_agent,
                    tuple(texts), texts, output_format, audio_only)


def _plan_manifest(stream, name, video, audio, audio_only):
    tracks = {track.id: track for track in stream.manifest.tracks}
    for track_id, kind in ((video, "video"), (audio, "audio")):
        if track_id and (track_id not in tracks or tracks[track_id].kind != kind):
            raise BadRequest("This quality or language doesn't exist.")
    picture = tracks[video] if video else manifests.best(track for track in tracks.values() if track.kind == "video")
    if audio:
        sound = tracks[audio]
    elif picture:
        sound = tracks.get(picture.sound)
    else:
        sound = manifests.best(tracks.values())
    audio_only = audio_only or bool(sound and not picture)
    # Without a list of tracks, the stream's own playlist is the only one.
    wanted = [sound] if audio_only and sound else [track for track in (picture, sound) if track] or [None]

    if stream.kind is Kind.HLS:
        playlists = [track.playlist if track else stream.url for track in wanted]
        stream.check(*playlists)
    if stream.is_live:
        raise NotSupported("This is a live stream. Only finished ones can be saved.")
    files, texts = {}, {}
    for position, track in enumerate(wanted):
        prefix = "va"[position]
        if stream.kind is Kind.HLS:
            content = stream.contents[address(playlists[position])]
            new, texts[f"{prefix}.m3u8"] = manifests.hls_files(content.text, content.url, prefix)
        else:
            content = stream.contents[address(stream.url)]
            new, texts[f"{prefix}.txt"] = manifests.dash_files(content.text, content.url, track.id, prefix)
        files.update(new)
    types = {track.mime_type.rpartition("/")[2] for track in wanted if track}
    if types == {"webm"}:
        output = OGG if audio_only else WEBM
    elif len(types) < 2:
        output = M4A if audio_only else MP4
    else:
        output = MKV
    host = urllib.parse.urlsplit(stream.url).hostname
    return _files_job(stream, name or f"{'sound' if audio_only else 'video'} from {host}", output, files, texts, audio_only)


# --- Running programs ------------------------------------------------------------------------------


def find_programs(folders, names=("aria2c", "ffmpeg", "yt-dlp")):
    """{name: path} of the programs that are installed in the folders."""
    found = {}
    for folder, name in itertools.product(map(pathlib.Path, folders), names):
        path = folder / (f"{name}.exe" if WINDOWS else name)
        # A relative folder would mean the current one, where anybody could have put a program.
        if name not in found and folder.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            found[name] = str(path)
    return found


class Program:
    """A running program with everything that it has started itself. It doesn't outlive its `with` block."""

    def __init__(self, command, folder, text=""):
        # An own session (Windows: no window) keeps the program apart from the browser.
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {"start_new_session": True}
        # The output is read by this module, so it may not be translated.
        options["env"] = {**os.environ, "LC_ALL": "C", "LANGUAGE": "C"}
        self._process = subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE if text else subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options)
        self._lock = threading.Lock()
        self._ended = False
        self._force = None
        if text:
            try:
                with self._process.stdin as stdin:
                    stdin.write(text.encode())
            except OSError:
                pass  # it has ended already. Its exit code tells why

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()
        self.wait()
        self._process.stdout.close()

    def lines(self, limit=65536):
        """The output, stdout and stderr together."""
        with self._process.stdout as output:
            while line := output.readline(limit):
                yield line.decode("utf-8", "replace").rstrip("\r\n")

    def wait(self):
        """The exit code."""
        code = self._process.wait()
        with self._lock:
            self._ended = True
            if self._force:
                self._force.cancel()
        return code

    def stop(self):
        """Ask the program to end, and make it end if it takes too long. Returns at once."""
        with self._lock:
            if self._ended or self._force:
                return  # its number may belong to another program by now
            self._force = threading.Timer(STOP_SECONDS, self._signal, ["SIGKILL"])
            self._force.daemon = True
            self._force.start()
            self._signal("SIGTERM")

    def _signal(self, name):
        try:
            if WINDOWS:
                # Windows has no polite way. aria2c saves its notes every few seconds, so little is lost.
                system = pathlib.Path(os.environ["SystemRoot"], "System32", "taskkill.exe")
                subprocess.run([system, "/F", "/T", "/PID", str(self._process.pid)], stdin=subprocess.DEVNULL,
                               capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.killpg(self._process.pid, getattr(signal, name))
        except ProcessLookupError:
            pass


# https://aria2.github.io/manual/en/html/aria2c.html#exit-status
ARIA2_ERRORS = {2: "The server didn't answer in time.", 3: "The file isn't on the server any more.", 6: "The connection failed.",
                9: "There isn't enough space on the disk.", 19: "The server wasn't found.",
                22: "The server refused the request. It may want a signed-in user.",
                24: "The server refused the request. It may want a signed-in user."}


def problem(program, code, output):
    """The exception for a program that failed, with a sentence for the user."""
    lines = [line.strip() for line in output if line.strip()]
    if any("SSL/TLS" in line or "CERTIFICATE_VERIFY_FAILED" in line for line in lines):
        return DownloadFailed("The connection isn't secure: the server's certificate can't be trusted.")
    if program == "aria2c":
        return DownloadFailed(ARIA2_ERRORS.get(code, f"The download failed (aria2c, code {code})."))
    last = next((line for line in reversed(lines) if line.startswith("ERROR:")), lines[-1] if lines else f"code {code}")
    if program == "yt-dlp":
        if "is DRM protected" in last:
            return drm.Protected("found by yt-dlp")
        if "Unsupported URL" in last:
            return DownloadFailed(NO_VIDEO)
        if "ffmpeg exited" in last:
            return NotSupported("Only FFmpeg could load this stream, but it doesn't check certificates. That isn't allowed.")
    # yt-dlp asks for a report if a website has changed since its version.
    hint = ". A newer yt-dlp may help." if "; please report" in last else ""
    last = re.split(r"; please report| \(caused by", last.removeprefix("ERROR:"))[0].strip()
    return DownloadFailed(f"The download failed ({program}): {last[:300]}{hint}")


class Downloader:
    """The worker of the download queue: runs the programs, checks what arrives, and saves it."""

    def __init__(self, programs, folder, start=Program):
        self.programs = programs
        self.folder = pathlib.Path(folder)
        self._start = start
        self._folders = {}  # download -> the folder for its file
        self._probes = set()
        self._closed = False

    def check(self, job):
        """Raise ProgramMissing if a program for the job isn't installed."""
        for name in job.programs:
            if name not in self.programs:
                raise ProgramMissing(f"The program {name} isn't installed. This download needs it.")

    def _work_folder(self, download_id):
        return self._folders.get(download_id, self.folder) / f".media-grabber-{download_id}"

    def run(self, download_id, job, control):
        self.check(job)
        self._folders[download_id] = job.folder or self.folder
        folder = self._work_folder(download_id)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._keep_nothing_protected(download_id):
            for step in job.steps(folder, self.programs):
                if step.merging:
                    control.report(Progress(merging=True))
                output = collections.deque(maxlen=50)
                with self._start([self.programs[step.program], *step.arguments], folder, step.text) as program:
                    control.on_stop(program.stop)
                    for line in program.lines():
                        if progress := step.read(line):
                            control.report(progress)
                        else:
                            output.append(line)
                    code = program.wait()
                if control.stopped:
                    return
                if code:
                    raise problem(step.program, code, output)

    def save(self, download_id, job):
        folder = self._work_folder(download_id)
        with self._keep_nothing_protected(download_id):
            names = place(job.results(folder), folder.parent, job.name)
        self.discard(download_id)
        return names

    @contextlib.contextmanager
    def _keep_nothing_protected(self, download_id):
        try:
            yield
        except drm.Protected:
            self.discard(download_id)
            raise

    def discard(self, download_id):
        shutil.rmtree(self._work_folder(download_id), ignore_errors=True)

    def probe(self, url):
        """Ask yt-dlp which qualities of a page's video exist."""
        self.check(PageJob)
        late = threading.Event()
        command = [self.programs["yt-dlp"], *YTDLP, "--dump-single-json", "--", check_url(url)]
        with tempfile.TemporaryDirectory() as folder, self._start(command, folder) as program:
            timer = threading.Timer(PROBE_SECONDS, lambda: (late.set(), program.stop()))
            timer.start()
            self._probes.add(program)
            if self._closed:
                program.stop()
            try:
                output = list(program.lines(MAX_PROBE_SIZE))
                code = program.wait()
            finally:
                timer.cancel()
                self._probes.discard(program)
        if late.is_set():
            raise DownloadFailed("The page didn't answer in time.")
        if code:
            raise problem("yt-dlp", code, output)
        return describe_video(json.loads(next((line for line in output if line.startswith("{")), "{}")))

    def close(self):
        """Stop the questions that still run. The queue stops the downloads."""
        self._closed = True
        for program in list(self._probes):
            program.stop()
