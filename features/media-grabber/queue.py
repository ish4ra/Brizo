# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The download queue: a state machine that any number of threads may use.

    queued -> downloading -> merging -> completed

A download that waits or runs can be paused, and goes back to "queued" when it is resumed. A failed
one can be tried again the same way. Everything that isn't finished can be cancelled.
"""
import collections
import dataclasses
import enum
import secrets
import threading

from . import GrabberError

MAX_DOWNLOADS = 1000  # finished ones included


class State(enum.StrEnum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    MERGING = "merging"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


NEXT = {
    State.QUEUED: {State.DOWNLOADING, State.PAUSED, State.CANCELLED},
    State.DOWNLOADING: {State.PAUSED, State.MERGING, State.COMPLETED, State.FAILED, State.CANCELLED},
    State.PAUSED: {State.QUEUED, State.CANCELLED},
    State.MERGING: {State.COMPLETED, State.FAILED, State.CANCELLED},
    State.FAILED: {State.QUEUED, State.CANCELLED},
    State.COMPLETED: set(),
    State.CANCELLED: set(),
}
FINISHED = (State.COMPLETED, State.CANCELLED)


class NotPossible(GrabberError):
    code = "not_possible"


class UnknownDownload(GrabberError):
    code = "not_found"


@dataclasses.dataclass(frozen=True)
class Progress:
    done: int | None = None  # bytes
    total: int | None = None
    speed: int | None = None  # bytes per second
    fraction: float | None = None  # 0 to 1
    merging: bool = False  # only this has changed, not the numbers


@dataclasses.dataclass(frozen=True)
class Download:
    """What is known about a download at one moment."""
    id: str
    name: str
    state: State
    progress: Progress = Progress()
    files: tuple = ()  # names of the finished files
    error: str = ""


class Control:
    """The connection between a running download and the queue."""

    def __init__(self, report):
        self._lock = threading.Lock()
        self._stop = []
        self.report = report  # call it with a Progress
        self.stopped = False

    def on_stop(self, function):
        """Call the function when the download is paused or cancelled, or at once if that has happened already."""
        with self._lock:
            if not self.stopped:
                self._stop.append(function)
                return
        function()

    def stop(self):
        with self._lock:
            self.stopped, functions, self._stop = True, self._stop, []
        for function in functions:
            function()


class DownloadQueue:
    """Runs downloads one after another, a few at the same time.

    The worker does the work. `run(id, job, control)` loads everything and returns early if the
    download is stopped. `save(id, job)` then puts the result in its final place and returns the
    names of the files. `discard(id)` removes everything that was loaded so far. The job is
    whatever the worker understands; the queue only reads its name.
    """

    def __init__(self, worker, parallel=3):
        self._worker = worker
        self._parallel = parallel
        self._lock = threading.RLock()
        self._ended = threading.Condition(self._lock)
        self._downloads = collections.OrderedDict()
        self._jobs = {}
        self._running = {}  # id -> Control, until the work has really ended
        self._closed = False

    def add(self, job):
        with self._lock:
            if self._closed:
                raise NotPossible("The download queue is closed.")
            if len(self._downloads) >= MAX_DOWNLOADS:
                old = next((d.id for d in self._downloads.values() if d.state in FINISHED and d.id not in self._running), None)
                if old is None:
                    raise NotPossible("There are too many downloads in the queue.")
                del self._downloads[old], self._jobs[old]
            download = Download(secrets.token_hex(8), job.name, State.QUEUED)
            self._downloads[download.id], self._jobs[download.id] = download, job
            self._start_next()
            return self._downloads[download.id]

    def pause(self, download_id):
        return self._change(download_id, State.PAUSED)

    def resume(self, download_id):
        """Go on with a paused download, or try a failed one again."""
        return self._change(download_id, State.QUEUED)

    def cancel(self, download_id):
        return self._change(download_id, State.CANCELLED)

    def status(self, download_id=None):
        """All downloads in the order they were added, or a single one."""
        with self._lock:
            return list(self._downloads.values()) if download_id is None else [self._get(download_id)]

    def wait(self, timeout=None):
        """Wait until nothing runs any more. Returns False if that takes longer than the timeout."""
        with self._lock:
            return self._ended.wait_for(lambda: not self._running, timeout)

    def close(self, timeout=None):
        """Cancel everything that isn't finished. Returns False if something still runs after the timeout."""
        with self._lock:
            self._closed = True
            for download in list(self._downloads.values()):
                if download.state not in FINISHED:
                    self.cancel(download.id)
        return self.wait(timeout)

    # The methods below are called with the lock held, except for _work.

    def _get(self, download_id):
        if download_id not in self._downloads:
            raise UnknownDownload("This download doesn't exist.")
        return self._downloads[download_id]

    def _move(self, download_id, state, **changes):
        """The only place that changes a state."""
        download = self._get(download_id)
        if state not in NEXT[download.state]:
            action = {State.PAUSED: "paused", State.QUEUED: "resumed", State.CANCELLED: "cancelled"}.get(state, state)
            raise NotPossible(f"A download that is {download.state} can't be {action}.")
        changes = {"progress": dataclasses.replace(download.progress, speed=None), **changes}
        self._downloads[download_id] = dataclasses.replace(download, state=state, **changes)

    def _change(self, download_id, state):
        with self._lock:
            self._move(download_id, state, error="")
            if state is State.QUEUED:
                self._start_next()
            elif download_id in self._running:
                self._running[download_id].stop()  # _work does the rest when the work has ended
            elif state is State.CANCELLED:
                self._worker.discard(download_id)
            return self._downloads[download_id]

    def _start_next(self):
        for download in list(self._downloads.values()):
            if len(self._running) >= self._parallel:
                return
            # A download that was paused and resumed quickly has to wait until its old work has ended.
            if download.state is State.QUEUED and download.id not in self._running:
                self._move(download.id, State.DOWNLOADING)
                control = self._running[download.id] = Control(lambda progress, i=download.id: self._report(i, progress))
                threading.Thread(target=self._work, args=(download.id, self._jobs[download.id], control), daemon=True).start()

    def _report(self, download_id, progress):
        with self._lock:
            download = self._downloads[download_id]
            if download.state not in (State.DOWNLOADING, State.MERGING):
                return
            if not progress.merging:
                self._downloads[download_id] = dataclasses.replace(download, progress=progress)
            elif download.state is State.DOWNLOADING:
                self._move(download_id, State.MERGING)

    def _work(self, download_id, job, control):
        error = None
        try:
            self._worker.run(download_id, job, control)
        except Exception as problem:  # noqa: BLE001 - whatever happens belongs to this download only
            error = problem
        with self._lock:
            # Saving is a quick move. With the lock held, nobody can pause or cancel in the middle of it.
            if not control.stopped:
                try:
                    if error:
                        raise error
                    files = tuple(self._worker.save(download_id, job))
                    done = self._downloads[download_id].progress.done
                    self._move(download_id, State.COMPLETED, files=files, progress=Progress(done, done, fraction=1))
                except Exception as problem:  # noqa: BLE001
                    self._move(download_id, State.FAILED, error=str(problem) or type(problem).__name__)
            elif self._downloads[download_id].state is State.CANCELLED:
                self._worker.discard(download_id)
            del self._running[download_id]
            self._start_next()
            self._ended.notify_all()
