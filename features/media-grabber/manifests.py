# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Read the manifests of streams: HLS playlists (.m3u8) and DASH manifests (.mpd).

`read_hls` and `read_dash` list the qualities and languages, and refuse DRM. `hls_files` and
`dash_files` name the files of one of them. The content always comes from the browser, so what gets
downloaded is exactly what was checked.

Any website can send any manifest. A short one can stand for millions of long addresses, so they
are made one after another, and everything that is kept has a limit.
"""
import collections
import dataclasses
import itertools
import math
import re
import urllib.parse
import xml.etree.ElementTree

from . import GrabberError, drm

MAX_SIZE = 8 * 1024 ** 2  # of a manifest
MAX_ELEMENTS = 200_000  # in a DASH manifest
MAX_TRACKS = 500
MAX_PARTS = 50_000  # files of a stream that are remembered
MAX_FILES = 100_000  # in a download
MAX_ADDRESSES = 64 * 1024 ** 2  # characters in the addresses of a download
MAX_ADDRESS = 8000  # characters

# Pieces of a stream that are useless alone.
PIECE_EXTENSIONS = {"ts", "m4s", "cmfv", "cmfa", "cmft"}
# Pieces of sound without a container. FFmpeg takes them only under their own endings, and all other pieces as .ts
SOUND_ENDINGS = {"aac": ".aac", "mp3": ".mp3", "ac3": ".ac3", "ec3": ".eac3", "eac3": ".eac3"}


class UnreadableManifest(GrabberError):
    """The manifest is damaged or of a kind that can't be handled."""
    code = "unreadable"


@dataclasses.dataclass(frozen=True)
class Track:
    """One quality or language of a stream."""
    id: str
    kind: str  # "video" or "audio"
    playlist: str = ""  # HLS: the address of its playlist
    mime_type: str = ""
    codecs: str = ""
    width: int | None = None
    height: int | None = None
    bandwidth: int | None = None
    language: str = ""
    name: str = ""
    sound: str = ""  # of a video: the track with its sound. Empty: the sound is in the same files


@dataclasses.dataclass
class Manifest:
    tracks: list = dataclasses.field(default_factory=list)
    playlists: list = dataclasses.field(default_factory=list)  # HLS: the playlists of all tracks
    duration: float | None = None
    is_live: bool = False


class _LocalNames(dict):
    """Gives the files of a download short names: address -> name."""

    def __init__(self, prefix, ending=lambda address: ""):
        super().__init__()
        self._prefix, self._ending, self._size = prefix, ending, 0

    def __missing__(self, address):
        self._size += len(address)
        if len(self) >= MAX_FILES or self._size > MAX_ADDRESSES:
            raise UnreadableManifest("The stream has too many pieces.")
        self[address] = f"{self._prefix}{len(self):05}{self._ending(address)}"
        return self[address]

    def files(self):
        return {name: address for address, name in self.items()}


# The characters besides letters and digits that Firefox leaves as they are (xpcom/io/nsEscape.cpp).
IN_PATH = "!$&()*+,-_~'./:;=@[]|%"
IN_QUERY = "!$&()*+,-_~./:;=?@[\\]^`{|}%"
DEFAULT_PORTS = {"http": ":80", "https": ":443"}
BLANKS = "".join(map(chr, range(33)))
HOST = re.compile(r"(?:[^@]*@)?(?:\[[0-9A-Fa-f:.]+\]|[^\x00-\x20#%/:<>?@\[\\\]^|\x7f]+)(?::\d*)?")


def join(base, address):
    """The complete address, written exactly as Firefox writes it. Only then can both be compared.

    Python's urljoin would turn "a//b" into "a/b", which is another file on many servers.
    """
    try:
        base = urllib.parse.urlsplit(base)
        address = re.sub(r"^[^?#]*", lambda start: start[0].replace("\\", "/"), address.strip(BLANKS))
        scheme, netloc, path, query = urllib.parse.urlsplit(address)[:4]
        if (scheme in DEFAULT_PORTS or address.startswith("//")) and not HOST.fullmatch(netloc):
            raise ValueError(netloc)
        if not scheme and not netloc:
            netloc = base.netloc
            if not path and "?" not in address:
                query = base.query
            if not path.startswith("/"):
                path = f"{base.path.rpartition('/')[0]}/{path}" if path else base.path
    except ValueError as error:
        raise UnreadableManifest("The manifest contains an address that isn't valid.") from error
    scheme = scheme or base.scheme
    folders = []
    for name in path.split("/")[1:]:
        dots = name.lower().replace("%2e", ".") if len(name) < 7 else name
        if dots == ".." and folders:
            folders.pop()
        if dots not in (".", ".."):
            folders.append(name)
    if path.endswith(("/.", "/..")):
        folders.append("")
    netloc = netloc.lower().removesuffix(DEFAULT_PORTS.get(scheme, "\n"))
    path = urllib.parse.quote("/" + "/".join(folders), safe=IN_PATH, errors="replace")
    query = urllib.parse.quote(query, safe=IN_QUERY, errors="replace")
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def extension(address):
    return address.partition("?")[0].rpartition(".")[2].lower()


def unclear(names):
    """Leaves out pieces with a telling name, because nobody could take them for a video of its own."""
    return (name for name in names if extension(name) not in PIECE_EXTENSIONS)


def number(text):
    return int(text) if text and re.fullmatch(r"\d{1,15}", text) else None


def is_plain(track):
    """Whether every player can play it, because it contains only H.264 and AAC."""
    return all(re.match(r" *(?:avc|mp4a\.40)", codec) for codec in track.codecs.split(","))


def best(tracks):
    return max(tracks, key=lambda track: (track.height or 0, is_plain(track), track.bandwidth or 0), default=None)


# --- HLS ---------------------------------------------------------------------------------------

ATTRIBUTE = re.compile(r'(?:^|,) *+([A-Z0-9-]++)=("[^"]*"|[^",]*)')
VIDEO_CODEC = re.compile(r"avc|hvc|hev|dvh|dva|av01|vp0?[89]|mp4v")


def attributes_of(line):
    return {name: value.strip('"') for name, value in ATTRIBUTE.findall(line.partition(":")[2])}


def hls_lines(text):
    """The lines of a playlist as (tag, line). The tag is empty for an address."""
    if not text.lstrip("\ufeff \t\r\n").startswith("#EXTM3U"):
        raise UnreadableManifest("The playlist is damaged.")
    for match in re.finditer(r"[^\r\n]+", text.lstrip("\ufeff")):
        if line := match[0].strip():
            yield line.partition(":")[0] if line.startswith("#") else "", line


def read_hls(text, url):
    """Read an HLS playlist: either one with all qualities, or one with the pieces of a single quality.

    Returns the Manifest, and the addresses of other files that belong to the stream.
    """
    manifest, variants, sounds, headers, pieces = Manifest(), [], [], [], []
    seconds, variant, ended = 0.0, None, False
    for tag, line in hls_lines(text):
        if tag in ("#EXT-X-KEY", "#EXT-X-SESSION-KEY"):
            drm.check_hls_key(attributes_of(line), url)
        elif tag == "#EXT-X-FAXS-CM":
            raise drm.Protected("Adobe Access")
        elif tag == "#EXT-X-DEFINE":
            raise UnreadableManifest("The playlist uses variables, which can't be read yet.")
        elif tag == "#EXT-X-STREAM-INF":
            variant = attributes_of(line)
        elif tag in ("#EXT-X-MEDIA", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MAP"):
            values = attributes_of(line)
            if values.get("TYPE") == "AUDIO":
                sounds.append(values)
            else:
                headers.append(values.get("URI", ""))
        elif tag == "#EXTINF":
            length = re.match(r"#EXTINF: *(\d{1,9}(?:\.\d{1,9})?)", line)
            seconds += float(length[1]) if length else 0
        elif tag == "#EXT-X-ENDLIST":
            ended = True
        elif not tag and variant is not None:
            variants.append((variant, join(url, line)))
            variant = None
        elif not tag and len(pieces) < MAX_PARTS:
            pieces.append(line)
        if len(variants) + len(sounds) > MAX_TRACKS:
            raise UnreadableManifest("The playlist lists more qualities than any real video has.")
    if variants:
        _add_hls_tracks(manifest, variants, sounds, url)
    else:
        manifest.duration, manifest.is_live = seconds or None, not ended
    names = itertools.chain(filter(None, headers), unclear(pieces))
    return manifest, (join(url, name) for name in itertools.islice(names, MAX_PARTS))


def _add_hls_tracks(manifest, variants, sounds, url):
    group_sound = {}  # group -> track with the sound that is played by default
    for values in sorted(sounds, key=lambda values: values.get("DEFAULT") != "YES"):
        track_id = ""
        if values.get("URI"):
            track_id = f"audio-{len(manifest.tracks)}"
            playlist = join(url, values["URI"])
            manifest.playlists.append(playlist)
            manifest.tracks.append(Track(track_id, "audio", playlist, language=values.get("LANGUAGE", ""),
                                         name=values.get("NAME", "")))
        group_sound.setdefault(values.get("GROUP-ID"), track_id)
    seen = set()
    for values, playlist in variants:
        manifest.playlists.append(playlist)
        width, _, height = values.get("RESOLUTION", "").lower().partition("x")
        codecs = values.get("CODECS", "")
        # The same quality a second time is a reserve on another server.
        quality = (width, height, codecs, values.get("BANDWIDTH"), values.get("AUDIO"))
        if quality in seen:
            continue
        seen.add(quality)
        kind = "video" if height or not codecs or VIDEO_CODEC.search(codecs) else "audio"
        manifest.tracks.append(Track(
            f"{kind}-{len(manifest.tracks)}", kind, playlist, codecs=codecs, width=number(width), height=number(height),
            bandwidth=number(values.get("BANDWIDTH")), sound=group_sound.get(values.get("AUDIO"), "") if kind == "video" else ""))


# What FFmpeg needs to know about the pieces. Everything else stays out of the local playlist.
KEPT = {"#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION", "#EXT-X-MEDIA-SEQUENCE", "#EXT-X-DISCONTINUITY",
        "#EXTINF", "#EXT-X-BYTERANGE", "#EXT-X-KEY", "#EXT-X-MAP", "#EXT-X-ENDLIST", ""}


def hls_files(text, url, prefix):
    """({local name: address}, local playlist) for the pieces of one quality."""
    names = _LocalNames(prefix, lambda address: SOUND_ENDINGS.get(extension(address), ".ts"))
    lines = []
    for tag, line in hls_lines(text):
        if tag not in KEPT:
            continue
        if tag in ("#EXT-X-KEY", "#EXT-X-MAP"):
            line = re.sub(r'URI=("[^"]*"|[^",]*)', lambda match: f'URI="{names[join(url, match[1].strip(chr(34)))]}"', line)
        elif not tag:
            line = names[join(url, line)]
        lines.append(line)
    if not names:
        raise UnreadableManifest("The playlist has no pieces.")
    return names.files(), "\n".join(lines) + "\n"


# --- DASH --------------------------------------------------------------------------------------


def integer(text):
    value = number(text)
    if value is None:
        raise UnreadableManifest("The manifest is damaged.")
    return value


def read_duration(text):
    """Seconds of a duration like PT1H2M3.5S."""
    match = re.fullmatch(r"P(?:0+Y)?(?:0+M)?(?:(\d{1,9})D)?T?(?:(\d{1,9})H)?(?:(\d{1,9})M)?(?:(\d{1,9}(?:\.\d{1,9})?)S)?", text or "")
    days, hours, minutes, seconds = (float(part or 0) for part in match.groups()) if match else (0, 0, 0, 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds or None


class _Dash:
    """The content of a DASH manifest."""

    def __init__(self, text, url):
        if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
            raise UnreadableManifest("The manifest contains definitions that no player needs. It could be an attack.")
        if text.count("<") > MAX_ELEMENTS:
            raise UnreadableManifest("The manifest is too large.")
        try:
            root = xml.etree.ElementTree.fromstring(text.lstrip("\ufeff \t\r\n"))
        except (xml.etree.ElementTree.ParseError, ValueError) as error:
            raise UnreadableManifest("The manifest is damaged.") from error
        drm.check_dash(root)
        self._children = {}  # element -> {name: [elements]}
        periods = self.children(root, "Period")
        if len(periods) != 1:
            raise UnreadableManifest("The stream consists of several parts, which can't be saved yet." if periods
                                     else "The manifest is damaged.")
        self.duration = read_duration(periods[0].get("duration")) or read_duration(root.get("mediaPresentationDuration"))
        self.is_live = root.get("type") == "dynamic"
        self.url = join(url, "")
        self.qualities = {}  # Track -> its elements from the outside in
        for group in self.children(periods[0], "AdaptationSet"):
            for element in self.children(group, "Representation"):
                self._add(root, periods[0], group, element)

    def children(self, element, name):
        """The children with a name, whatever their namespace is."""
        if element not in self._children:
            found = self._children[element] = collections.defaultdict(list)
            for child in element:
                if isinstance(child.tag, str):  # not a comment
                    found[child.tag.rpartition("}")[2]].append(child)
        return self._children[element].get(name, [])

    def _add(self, *levels):
        def attribute(name):
            return next((level.get(name) for level in reversed(levels) if level.get(name)), "")

        mime_type = attribute("mimeType")
        kind = attribute("contentType") or mime_type.partition("/")[0]
        if kind in ("video", "audio"):
            if len(self.qualities) >= MAX_TRACKS:
                raise UnreadableManifest("The manifest lists more qualities than any real video has.")
            track = Track(f"{kind}-{len(self.qualities)}", kind, "", mime_type, attribute("codecs"), number(attribute("width")),
                          number(attribute("height")), number(attribute("bandwidth")), attribute("lang"))
            self.qualities[track] = levels

    def files(self, track):
        """The addresses of all files of one quality, one after another."""
        levels, base = self.qualities[track], self.url
        for level in levels:  # their addresses build on each other
            base = join(base, next((child.text or "" for child in self.children(level, "BaseURL")), "").strip())
        for name in self._names(levels):
            if not name and (base == self.url or base.endswith("/")):
                raise UnreadableManifest("The manifest doesn't say where the media files are.")
            address = join(base, name)
            if len(address) > MAX_ADDRESS:
                raise UnreadableManifest("The manifest contains an address that isn't valid.")
            yield address

    def _names(self, levels):
        templates = [child for level in levels for child in self.children(level, "SegmentTemplate")]
        lists = [child for level in levels for child in self.children(level, "SegmentList")]
        if templates:
            yield from self._names_from_template(templates, levels[-1])
        elif lists:
            for name, attribute in (("Initialization", "sourceURL"), ("SegmentURL", "media")):
                for element in self.children(lists[-1], name):
                    if element.get(attribute):
                        yield element.get(attribute)
        else:
            yield ""  # the base address is a single file

    def _names_from_template(self, templates, representation):
        settings = {name: value for element in templates for name, value in element.attrib.items()}
        known = {"RepresentationID": representation.get("id", ""), "Bandwidth": representation.get("bandwidth", "")}
        templates_length = len(settings.get("initialization", "")) + len(settings.get("media", ""))
        if templates_length > MAX_ADDRESS or max(map(len, known.values())) > 1000:
            raise UnreadableManifest("The manifest contains an address that isn't valid.")
        if settings.get("initialization"):
            yield fill(settings["initialization"], known)
        first = integer(settings.get("startNumber", "1"))
        for position, start in enumerate(self._starts(templates, settings)):
            yield fill(settings.get("media", ""), {**known, "Number": first + position, "Time": start})

    def _starts(self, templates, settings):
        """The start times of all pieces, as the manifest counts them."""
        scale = integer(settings.get("timescale", "1")) or 1
        timelines = [child for element in templates for child in self.children(element, "SegmentTimeline")]
        if not timelines:
            length = integer(settings.get("duration"))
            if not length or not self.duration:
                raise UnreadableManifest("The manifest doesn't say how many pieces there are.")
            # A last piece of less than a tenth of a second often exists only on paper.
            yield from range(0, max(math.ceil((self.duration - 0.1) * scale / length), 1) * length, length)
            return
        time, entries = 0, self.children(timelines[-1], "S")
        for position, entry in enumerate(entries):
            time = integer(entry.get("t", str(time)))
            length = integer(entry.get("d"))
            if not length:
                raise UnreadableManifest("The manifest is damaged.")
            if entry.get("r", "").startswith("-"):  # as often as it fits
                if position + 1 < len(entries):
                    end = integer(entries[position + 1].get("t"))
                else:
                    end = (self.duration or 0) * scale + (number(settings.get("presentationTimeOffset")) or 0)
                count = max(math.ceil((end - time) / length), 1)
            else:
                count = integer(entry.get("r", "0")) + 1
            yield from range(time, time + length * count, length)
            time += length * count


def fill(template, values):
    """Fill in a template like "piece-$Number%05d$.m4s"."""
    def replace(match):
        if not match[1]:
            return "$"
        if match[1] not in values:
            raise UnreadableManifest("The manifest is damaged.")
        return str(values[match[1]]).zfill(int(match[2] or 0))
    return re.sub(r"\$(\w*)(?:%0(\d{1,2})d)?\$", replace, template)


def read_dash(text, url):
    """Read a DASH manifest. Returns the Manifest, and the addresses of files that belong to the stream."""
    content = _Dash(text, url)
    if not content.qualities:
        raise UnreadableManifest("The manifest lists neither pictures nor sound.")
    # Without a choice, a video gets the best sound in the language that comes first.
    sounds = [track for track in content.qualities if track.kind == "audio"]
    sound = best(track for track in sounds if track.language == sounds[0].language)
    tracks = [dataclasses.replace(track, sound=sound.id) if sound and track.kind == "video" else track for track in content.qualities]
    return Manifest(tracks, [], content.duration, content.is_live), _dash_parts(content)


def _dash_parts(content):
    """The first file of every quality, and then the others."""
    qualities = [content.files(track) for track in content.qualities]
    try:
        yield from [address for files in qualities for address in itertools.islice(files, 1)]
        yield from unclear(itertools.islice(itertools.chain.from_iterable(qualities), MAX_PARTS))
    except UnreadableManifest:
        if not content.is_live:  # the pieces of a live stream can't always be counted
            raise


def dash_files(text, url, track_id, prefix):
    """({local name: address}, list of the local names) for one quality. The files in this order are the media file."""
    content = _Dash(text, url)
    track = next((track for track in content.qualities if track.id == track_id), None)
    if not track:
        raise UnreadableManifest(f"The stream has no track {track_id}.")
    names = _LocalNames(prefix)
    order = dict.fromkeys(names[address] for address in content.files(track))
    if not order:
        raise UnreadableManifest("The manifest doesn't say where the media files are.")
    return names.files(), "".join(f"{name}\n" for name in order)
