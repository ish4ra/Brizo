# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The program that the browser talks to, over native messaging.

A message is JSON, with its length in front as a 32-bit number in the computer's own byte order.
The browser sends {"id": 1, "method": "status", "params": {}} and gets {"id": 1, "result": ...} or
{"id": 1, "error": {"code": ..., "message": ...}}. The public methods of `Host` are what it can ask
for. Answers can arrive in another order than the questions.
"""
import base64
import concurrent.futures
import dataclasses
import inspect
import json
import os
import pathlib
import signal
import struct
import sys
import threading
import traceback
import urllib.parse

from . import GrabberError
from .drm import Protected
from .orchestrator import BadRequest, Downloader, PageJob, check_folder, check_url, find_programs, plan
from .queue import DownloadQueue
from .stream_classifier import Kind, Response, TabStreams

MAX_INCOMING = 64 * 1024 ** 2
MAX_OUTGOING = 1024 ** 2  # Firefox ends the connection if a message is larger
# Firefox gives a native program 3 seconds before it gets rough.
CLOSE_SECONDS = 2.5


class ProtocolError(Exception):
    """The connection can't be used any more."""


def read_message(stream):
    """The bytes of the next message, or None if the browser has closed the connection."""
    header = stream.read(4)
    if not header:
        return None
    if len(header) < 4:
        raise ProtocolError("The connection ended in the middle of a message.")
    size = struct.unpack("=I", header)[0]
    if size > MAX_INCOMING:
        raise ProtocolError(f"The browser sent a message of {size} bytes. The limit is {MAX_INCOMING}.")
    data = stream.read(size)
    if len(data) < size:
        raise ProtocolError("The connection ended in the middle of a message.")
    return data


def encode_message(message):
    data = json.dumps(message, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(data) > MAX_OUTGOING:
        raise GrabberError("The answer is too long for the browser.")
    return struct.pack("=I", len(data)) + data


def check_type(name, value, kind):
    # bool is a kind of int for Python, but not here.
    if not isinstance(value, kind) or isinstance(value, bool) and kind is not bool:
        raise BadRequest(f"{name} has the wrong type.")


RESPONSE_FIELDS = {"url": str, "content_type": str, "status": int, "method": str, "size": int, "content_range": str,
                   "disposition": str, "referer": str, "user_agent": str, "text": str, "start": str, "asked_for": str}


def read_response(values):
    """A network response as the browser describes it. `start` is encoded with Base64."""
    check_type("A response", values, dict)
    values = {name: value for name, value in values.items() if value is not None}
    for name, value in values.items():
        if name not in RESPONSE_FIELDS:
            raise BadRequest(f"A response has no field {name}.")
        check_type(name, value, RESPONSE_FIELDS[name])
    if "url" not in values:
        raise BadRequest("A response has no address.")
    try:
        return Response(**{**values, "start": base64.b64decode(values.get("start", ""), validate=True)})
    except ValueError as error:  # includes binascii.Error
        raise BadRequest("start isn't valid Base64.") from error


# The most interesting kinds come first.
ORDER = (Kind.HLS, Kind.DASH, Kind.VIDEO, Kind.AUDIO, Kind.ARCHIVE, Kind.IMAGE)


def describe_stream(stream):
    """A stream as the browser gets to see it."""
    tracks = [] if stream.protected or not stream.manifest else stream.manifest.tracks
    return {"id": stream.id, "kind": stream.kind, "url": stream.url, "name": stream.name, "size": stream.size,
            "duration": stream.duration, "is_live": stream.is_live, "protected": stream.protected, "problem": stream.problem,
            "unchecked": [] if stream.protected else stream.unchecked(),
            "tracks": [{name: value for name, value in dataclasses.asdict(track).items() if name != "playlist"} for track in tracks]}


def describe_download(download):
    progress = download.progress
    return {"id": download.id, "name": download.name, "state": download.state, "done": progress.done, "total": progress.total,
            "speed": progress.speed, "fraction": progress.fraction, "files": download.files, "error": download.error}


def that_fit(entries):
    """(as many entries as fit into one message, whether these are all)"""
    fitting, room = [], MAX_OUTGOING - 1000
    for entry in entries:
        size = len(json.dumps(entry)) + 1
        if size <= room:
            fitting.append(entry)
            room -= size
    return fitting, len(fitting) == len(entries)


class Host:
    """Answers the browser. `send` gets the finished bytes of every answer."""

    def __init__(self, downloader, send):
        self._downloader = downloader
        self._queue = DownloadQueue(downloader)
        self._streams = TabStreams()
        self._send = send
        self._sending = threading.Lock()
        self._helpers = concurrent.futures.ThreadPoolExecutor(2)  # for questions that take a while

    # What the browser can ask for. The names and types of the arguments are checked before the call.

    def detect_streams(self, *, tab: int, responses: list = (), key_system: str = "", new_page: bool = False):
        """Take note of what a tab has loaded, and list what can be saved.

        `key_system`: the page really uses DRM. `new_page`: forget what was there before.
        """
        responses = [read_response(values) for values in responses]
        if new_page:
            self._streams.forget(tab)
        if key_system:
            self._streams.protect(tab, key_system)
        for response in responses:
            self._streams.add(tab, response)
        found = sorted(self._streams.streams(tab), key=lambda stream: ORDER.index(stream.kind))
        streams, complete = that_fit([describe_stream(stream) for stream in found])
        return {"streams": streams, "complete": complete, "protected": self._streams.protection(tab)}

    def probe_formats(self, *, url: str, tab: int = -1):
        """The qualities of the video on a page. Give the tab that shows the page, if there is one."""
        self._check_page(tab)
        return self._helpers.submit(self._downloader.probe, url)

    def enqueue_download(self, *, stream: str = "", video: str = "", audio: str = "", url: str = "", tab: int = -1,
                         format: str = "", subtitles: list = (), name: str = "", audio_only: bool = False, folder: str = ""):
        """Download a stream from `detect_streams` (with IDs of its tracks), or the video of a page (with a format's ID)."""
        if bool(stream) == bool(url):
            raise BadRequest("Give either a stream or the address of a page.")
        target = check_folder(folder) if folder else None
        if stream:
            found = self._streams.find(stream)
            if not found:
                raise BadRequest("This stream isn't open in any tab.")
            job = plan(found, name, video, audio, audio_only, target)
        else:
            self._check_page(tab)
            for language in subtitles:
                check_type("A subtitle language", language, str)
            host = urllib.parse.urlsplit(check_url(url)).hostname
            job = PageJob(name or f"{'sound' if audio_only else 'video'} from {host}", url, format, audio_only, tuple(subtitles),
                          folder=target)
        self._downloader.check(job)
        return describe_download(self._queue.add(job))

    def pause(self, *, download: str):
        return describe_download(self._queue.pause(download))

    def resume(self, *, download: str):
        """Go on with a paused download, or try a failed one again."""
        return describe_download(self._queue.resume(download))

    def cancel(self, *, download: str):
        return describe_download(self._queue.cancel(download))

    def status(self, *, download: str = ""):
        """One download, or all of them. The newest come first."""
        found = [describe_download(entry) for entry in reversed(self._queue.status(download or None))]
        downloads, complete = that_fit(found)
        return {"downloads": downloads, "complete": complete}

    METHODS = {function.__name__: function for function in (detect_streams, probe_formats, enqueue_download, pause, resume,
                                                            cancel, status)}

    # The machinery

    def _check_page(self, tab):
        if system := self._streams.protection(tab):
            raise Protected(system)

    def handle(self, data):
        """Answer one message."""
        message_id = None
        try:
            try:
                message = json.loads(data)
            except (ValueError, RecursionError) as error:
                raise BadRequest("The message isn't valid JSON.") from error
            check_type("The message", message, dict)
            check_type("id", message.get("id"), int)
            message_id = message["id"]
            result = self._call(message.get("method"), message.get("params", {}))
            if isinstance(result, concurrent.futures.Future):
                result.add_done_callback(lambda future: self._answer(message_id, future.result))
                return
            self._answer(message_id, lambda: result)
        except Exception as error:  # noqa: BLE001 - no message may end the program
            self._refuse(message_id, error)

    def _call(self, name, params):
        method = self.METHODS.get(name) if isinstance(name, str) else None
        if not method:
            raise BadRequest("There is no such method.")
        check_type("params", params, dict)
        known = inspect.signature(method).parameters
        for key, value in params.items():
            if key not in known or key == "self":
                raise BadRequest(f"{name} has no parameter {key}.")
            check_type(key, value, known[key].annotation)
        if missing := [key for key, parameter in known.items() if key != "self" and parameter.default is parameter.empty and key not in params]:
            raise BadRequest(f"{name} needs {' and '.join(missing)}.")
        return method(self, **params)

    def _answer(self, message_id, get_result):
        try:
            self._write(encode_message({"id": message_id, "result": get_result()}))
        except Exception as error:  # noqa: BLE001
            self._refuse(message_id, error)

    def _refuse(self, message_id, error):
        if isinstance(error, GrabberError):
            answer = {"code": error.code, "message": str(error)}
            if urls := getattr(error, "urls", None):
                answer["urls"] = urls
        else:
            traceback.print_exception(error, file=sys.stderr)  # Firefox shows it in the browser console
            answer = {"code": "internal", "message": "Something went wrong in the Media Grabber."}
        try:
            data = encode_message({"id": message_id, "error": answer})
        except GrabberError as too_long:
            data = encode_message({"id": message_id, "error": {"code": too_long.code, "message": str(too_long)}})
        self._write(data)

    def _write(self, data):
        with self._sending:
            try:
                self._send(data)
            except (OSError, ValueError):
                pass  # the browser has gone. The main loop notices it as well

    def close(self):
        """End all programs and remove what isn't finished."""
        self._helpers.shutdown(wait=False, cancel_futures=True)
        self._downloader.close()
        self._queue.close(CLOSE_SECONDS)


def main():
    source, target = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # nothing else may get between the messages
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))

    def send(data):
        target.write(data)
        target.flush()

    folders = [folder for folder in os.environ.get("PATH", "").split(os.pathsep) if folder]
    host = Host(Downloader(find_programs(folders), pathlib.Path.home() / "Downloads"), send)
    try:
        while (data := read_message(source)) is not None:
            host.handle(data)
    except ProtocolError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        host.close()
    return 0
