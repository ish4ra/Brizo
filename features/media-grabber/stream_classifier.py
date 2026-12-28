# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Decide what a browser's network responses are, and keep a list of what each tab offers.

`TabStreams` turns the responses of a tab into a list of things to save: videos, sounds, HLS and
DASH streams, images and archives. The many requests of one stream become one entry. Everything with
DRM is marked as protected, and the mark can't be removed.
"""
import dataclasses
import email.message
import enum
import hashlib
import re
import urllib.parse

from . import GrabberError, manifests
from .drm import Protected, check_media, name_of_system
from .manifests import MAX_ADDRESS, MAX_PARTS, Manifest, UnreadableManifest

# Limits for one tab
MAX_STREAMS = 500  # of one kind
MAX_CONTENTS = 64 * 1024 ** 2  # characters in all manifests


class NotChecked(GrabberError):
    """Nobody has looked for DRM in these manifests yet. The browser has to send their content first."""
    code = "content_needed"

    def __init__(self, urls):
        super().__init__("This stream hasn't been checked for DRM yet.")
        self.urls = urls


class Kind(enum.StrEnum):
    VIDEO = "video"
    AUDIO = "audio"
    HLS = "hls"
    DASH = "dash"
    IMAGE = "image"
    ARCHIVE = "archive"


MANIFESTS = (Kind.HLS, Kind.DASH)


@dataclasses.dataclass(frozen=True)
class Response:
    """What the browser saw. `text` is the content of a manifest, `start` the first bytes of a media file."""
    url: str
    content_type: str = ""
    status: int = 200
    method: str = "GET"
    size: int | None = None  # Content-Length
    content_range: str = ""
    disposition: str = ""
    referer: str = ""  # what the browser itself sent with the request
    user_agent: str = ""
    text: str | None = None
    start: bytes = b""
    asked_for: str = ""  # the first address, if a server has sent the page to another one. Manifests have the first one


@dataclasses.dataclass(frozen=True)
class Content:
    """The content of a manifest, and what it says."""
    url: str
    text: str
    manifest: Manifest | None = None
    problem: str = ""
    size: int = 0  # characters that have to be kept for it


@dataclasses.dataclass
class Stream:
    id: str
    tab: int
    kind: Kind
    url: str
    name: str = ""
    mime_type: str = ""
    size: int | None = None
    referer: str = ""
    user_agent: str = ""
    protected: str | None = None  # the name of the DRM system
    contents: dict = dataclasses.field(default_factory=dict)  # address -> Content of the manifests that were checked

    @property
    def manifest(self):
        content = self.contents.get(address(self.url))
        return content.manifest if content else None

    @property
    def problem(self):
        content = self.contents.get(address(self.url))
        return content.problem if content else ""

    @property
    def is_live(self):
        return any(content.manifest and content.manifest.is_live for content in self.contents.values())

    @property
    def duration(self):
        return max((content.manifest.duration or 0 for content in self.contents.values() if content.manifest), default=0) or None

    def unchecked(self, *playlists):
        """The manifests whose content is missing, out of the stream's own and `playlists`."""
        wanted = (self.url, *playlists) if self.kind in MANIFESTS else ()
        return [url for url in wanted if address(url) not in self.contents]

    def check(self, *playlists):
        """Raise an exception unless the stream may be downloaded. `playlists`: what it needs besides its own manifest."""
        if self.protected:
            raise Protected(self.protected)
        if missing := self.unchecked(*playlists):
            raise NotChecked(missing)
        for url in (self.url, *playlists):
            if problem := self.contents.get(address(url), Content(url, "")).problem:
                raise UnreadableManifest(problem)


# --- What is it? -------------------------------------------------------------------------------

HLS_TYPES = {"application/vnd.apple.mpegurl", "application/x-mpegurl", "application/mpegurl", "audio/mpegurl",
             "audio/x-mpegurl"}
DASH_TYPES = {"application/dash+xml", "video/vnd.mpeg.dash.mpd"}
ARCHIVE_TYPES = {"application/zip", "application/x-zip-compressed", "application/x-7z-compressed", "application/vnd.rar",
                 "application/x-rar-compressed", "application/gzip", "application/x-gzip", "application/x-tar",
                 "application/x-bzip2", "application/x-xz", "application/zstd"}
PIECE_TYPES = {"video/mp2t", "video/iso.segment", "audio/iso.segment"}
# These say nothing about the content, so the file name has to.
VAGUE_TYPES = {"", "application/octet-stream", "binary/octet-stream", "application/download", "application/force-download",
               "application/x-download", "application/mp4", "application/ogg", "text/plain"}

EXTENSIONS = {extension: kind for kind, extensions in {
    Kind.VIDEO: "mp4 m4v webm mkv mov avi flv wmv mpg mpeg ogv 3gp",
    Kind.AUDIO: "mp3 m4a aac ogg oga opus flac wav wma weba mka",
    Kind.HLS: "m3u8",
    Kind.DASH: "mpd",
    Kind.IMAGE: "jpg jpeg png gif webp avif svg bmp tif tiff jxl ico",
    Kind.ARCHIVE: "zip 7z rar tar gz tgz bz2 tbz2 xz txz zst",
}.items() for extension in extensions.split()}


def file_name(response):
    """The name that the server gives the file, or the last part of its address."""
    if 0 < len(response.disposition) < 2000:
        header = email.message.Message()
        header["Content-Disposition"] = re.sub(r"[\r\n]", " ", response.disposition)
        if name := header.get_filename():
            return str(name)
    return urllib.parse.unquote(urllib.parse.urlsplit(response.url).path.rpartition("/")[2])


def extension_of(name):
    match = re.search(r"\.([A-Za-z0-9]{1,5})$", name)
    return match[1].lower() if match else ""


def classify(response):
    """The kind of a response, or None if there is nothing to save."""
    if len(response.url) > MAX_ADDRESS:
        return None
    if response.method != "GET" or response.status not in (200, 203, 206, 304):
        return None
    if urllib.parse.urlsplit(response.url).scheme not in ("http", "https"):
        return None
    if response.text is not None:
        # The content counts more than its label. Many servers send manifests as text.
        start = response.text[:2000].lstrip("\ufeff \t\r\n")
        if start.startswith("#EXTM3U"):
            return Kind.HLS
        if start.startswith("<") and re.search(r"<(?:\w+:)?MPD[\s>]", start):
            return Kind.DASH
    mime_type = response.content_type.partition(";")[0].strip().lower()
    extension = extension_of(file_name(response)) or extension_of(urllib.parse.urlsplit(response.url).path)
    if mime_type in HLS_TYPES:
        return Kind.HLS
    if mime_type in DASH_TYPES:
        return Kind.DASH
    if mime_type in PIECE_TYPES or extension in manifests.PIECE_EXTENSIONS:
        return None
    if mime_type in ARCHIVE_TYPES:
        return Kind.ARCHIVE
    if mime_type in VAGUE_TYPES or extension in ("m3u8", "mpd") and mime_type.startswith(("video/", "audio/")):
        return EXTENSIONS.get(extension)
    return next((kind for kind in (Kind.VIDEO, Kind.AUDIO, Kind.IMAGE) if mime_type.startswith(f"{kind}/")), None)


# Players add these to ask for a piece of the same file.
PIECE_PARAMETER = re.compile(r"(?:range|bytestart|byteend|rn|rbuf)(?:=|$)|bytes=[0-9]{1,15}-[0-9]{0,15}$", re.I)


def address(url):
    """What all requests for the same file have in common: the address of the whole file."""
    parts = urllib.parse.urlsplit(url)
    if not parts.path.lower().endswith((".m3u8", ".mpd")):  # there, a range is a part of the programme
        parts = parts._replace(query="&".join(item for item in parts.query.split("&") if not PIECE_PARAMETER.match(item)))
    return parts._replace(scheme=parts.scheme.lower(), netloc=parts.netloc.lower(), fragment="").geturl()


def total_size(response):
    """The size of the whole file, or None if the response tells only the size of a piece."""
    if match := re.fullmatch(r"\s*bytes\s+\d+-\d+/(\d{1,15})\s*", response.content_range):
        return int(match[1])
    query = urllib.parse.urlsplit(response.url).query
    is_piece = response.status == 206 or any(PIECE_PARAMETER.match(item) for item in query.split("&"))
    return response.size if response.size and not is_piece else None


# --- One list for each tab -----------------------------------------------------------------------


@dataclasses.dataclass
class _Tab:
    streams: dict = dataclasses.field(default_factory=dict)  # address -> Stream
    playlists: dict = dataclasses.field(default_factory=dict)  # address -> address of the stream it belongs to
    parts: dict = dataclasses.field(default_factory=dict)  # the same for other files, with a hash of the address to save memory
    moved: dict = dataclasses.field(default_factory=dict)  # address that the page asked for -> address of the stream
    protected: str | None = None


class TabStreams:
    """The streams of all tabs. Call it from one thread only."""

    def __init__(self):
        self._tabs = {}

    def streams(self, tab):
        return list(self._tabs[tab].streams.values()) if tab in self._tabs else []

    def find(self, stream_id):
        """The stream with this ID, or None."""
        return next((stream for tab in self._tabs for stream in self.streams(tab) if stream.id == stream_id), None)

    def forget(self, tab):
        """The tab was closed or shows another page."""
        self._tabs.pop(tab, None)

    def protect(self, tab, key_system):
        """The page plays something with DRM (Encrypted Media Extensions). Trust none of its streams.

        Many players ask what the browser supports and then don't use it. That alone is no reason.
        """
        state = self._tabs.setdefault(tab, _Tab())
        state.protected = state.protected or name_of_system(key_system)
        for stream in state.streams.values():
            self._apply_page_protection(state, stream)

    @staticmethod
    def _apply_page_protection(state, stream):
        if stream.kind not in (Kind.IMAGE, Kind.ARCHIVE):
            stream.protected = stream.protected or state.protected

    def protection(self, tab):
        """The DRM system that the page uses, or None."""
        return self._tabs[tab].protected if tab in self._tabs else None

    def add(self, tab, response):
        """Take note of a response. Returns the stream that it belongs to, or None."""
        state = self._tabs.setdefault(tab, _Tab())
        try:
            key, kind = address(response.url), classify(response)
            first = address(response.asked_for) if 0 < len(response.asked_for) <= MAX_ADDRESS else key
        except ValueError:  # not a valid address
            return None
        # Live streams ask for their manifest again and again, and a server can send them to another address each time.
        manifest = next((at for at in (first, state.moved.get(first)) if at in state.streams and state.streams[at].kind in MANIFESTS), None)
        key = first if first in state.playlists or hash(first) in state.parts else manifest or key
        stream = state.streams.get(state.playlists.get(key) or state.parts.get(hash(key)) or key)
        if stream is None or kind in MANIFESTS and stream.kind not in MANIFESTS:
            if kind is None or sum(other.kind is kind for other in state.streams.values()) >= MAX_STREAMS:
                return None
            stream_id = hashlib.sha256(f"{tab} {key}".encode("utf-8", "replace")).hexdigest()[:16]
            url = response.url if kind in MANIFESTS else key
            stream = state.streams[key] = Stream(stream_id, tab, kind, url, protected=stream and stream.protected)
            if first != key:
                state.moved[first] = key
            self._apply_page_protection(state, stream)
        if key == address(stream.url):
            stream.name = file_name(response) or stream.name
            stream.mime_type = response.content_type.partition(";")[0].strip().lower() or stream.mime_type
            stream.size = total_size(response) or stream.size
            stream.referer, stream.user_agent = response.referer, response.user_agent
        try:
            check_media(response.start)
            if response.text is not None and kind in MANIFESTS and stream.kind in MANIFESTS:
                self._read(state, stream, key, response)
        except Protected as error:
            stream.protected = stream.protected or error.system
        return stream

    def _read(self, state, stream, key, response):
        """Check the content of a manifest and assign its files to the stream."""
        kept = sum(content.size for other in state.streams.values() for name, content in other.contents.items() if name != key)
        try:
            if len(response.text) > manifests.MAX_SIZE:
                raise UnreadableManifest("The manifest is too large.")
            manifest, parts = (manifests.read_hls if stream.kind is Kind.HLS else manifests.read_dash)(response.text, response.url)
            size = len(response.text) + sum(len(track.playlist) for track in manifest.tracks)
            if kept + size > MAX_CONTENTS:
                raise UnreadableManifest("This tab has loaded too many large playlists. Load the page again to save this one.")
            for url in manifest.playlists:
                self._adopt(state, stream, url, is_playlist=True)
            for url in parts:
                self._adopt(state, stream, url)
            content = Content(response.url, response.text, manifest, size=size)
        except UnreadableManifest as error:
            content = Content(response.url, "", problem=str(error))
        stream.contents[key] = content

    @staticmethod
    def _adopt(state, stream, url, is_playlist=False):
        """Assign a file to a stream. If the tab lists it already, it moves there with all that is known about it."""
        key, own = address(url), address(stream.url)
        if key == own:
            return
        if is_playlist:
            state.playlists[key] = own
        else:
            state.parts[hash(key)] = own
            if len(state.parts) > MAX_PARTS:
                del state.parts[next(iter(state.parts))]
        at = key if key in state.streams else state.moved.get(key)
        part = state.streams.get(at)
        if part is None or part is stream:
            return
        del state.streams[at]
        stream.protected = stream.protected or part.protected
        if part.kind in MANIFESTS:
            stream.contents = {key if name == at else name: content for name, content in part.contents.items()} | stream.contents
            for group in (state.playlists, state.parts):
                group.update((other, own) for other, owner in group.items() if owner == at)
