# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
import dataclasses
import random
import threading
import unittest
from unittest import mock

import samples  # noqa: F401 - loads the package
from media_grabber import queue
from media_grabber.queue import NEXT, Control, DownloadQueue, NotPossible, Progress, State, UnknownDownload

SECONDS = 10  # Nothing takes that long. If it does, the test fails instead of waiting for ever.


@dataclasses.dataclass
class Job:
    name: str = "film"


class Worker:
    """Its downloads run until the test lets them go on."""

    def __init__(self):
        self.log = []
        self.active = 0
        self.most_active = 0
        self.changed = threading.Condition()
        self.commands = {}  # download ID -> what it does next

    def run(self, download_id, job, control):
        with self.changed:
            self.active += 1
            self.most_active = max(self.active, self.most_active)
            self.log.append(("run", download_id))
            self.changed.notify_all()
        control.on_stop(lambda: self.tell(download_id, "stop"))
        try:
            while True:
                with self.changed:
                    if not self.changed.wait_for(lambda: self.commands.get(download_id), SECONDS):
                        raise TimeoutError
                    command = self.commands.pop(download_id)
                if command in ("stop", "finish"):
                    return
                if isinstance(command, Exception):
                    raise command
                control.report(command)
                with self.changed:
                    self.log.append(("reported", download_id))
                    self.changed.notify_all()
        finally:
            with self.changed:
                self.active -= 1

    def tell(self, download_id, command):
        with self.changed:
            self.commands[download_id] = command
            self.changed.notify_all()

    def wait_for(self, *entry, times=1):
        with self.changed:
            if not self.changed.wait_for(lambda: self.log.count(entry) >= times, SECONDS):
                raise TimeoutError(entry)

    def save(self, download_id, job):
        self.log.append(("save", download_id))
        return [f"{job.name}.mp4"]

    def discard(self, download_id):
        self.log.append(("discard", download_id))


class Case(unittest.TestCase):
    def setUp(self):
        self.worker = Worker()
        self.queue = DownloadQueue(self.worker, parallel=2)
        self.addCleanup(self.queue.close, SECONDS)

    def add(self, name="film"):
        return self.queue.add(Job(name)).id

    def states(self):
        return [str(download.state) for download in self.queue.status()]

    def get(self, download_id):
        return self.queue.status(download_id)[0]

    def finish(self, download_id, command="finish"):
        self.worker.tell(download_id, command)
        with self.queue._ended:
            self.assertTrue(self.queue._ended.wait_for(lambda: download_id not in self.queue._running, SECONDS))


class Life(Case):
    def test_a_download_runs_and_is_saved(self):
        download = self.add()
        self.assertEqual("downloading", self.get(download).state)
        self.worker.tell(download, Progress(50, 100, 10, 0.5))
        self.worker.wait_for("reported", download)
        self.assertEqual(Progress(50, 100, 10, 0.5), self.get(download).progress)
        self.worker.tell(download, Progress(merging=True))
        self.worker.wait_for("reported", download, times=2)
        self.assertEqual(("merging", 50), (self.get(download).state, self.get(download).progress.done))
        self.finish(download)
        result = self.get(download)
        self.assertEqual(("completed", ("film.mp4",), Progress(50, 50, None, 1)), (result.state, result.files, result.progress))

    def test_only_a_few_run_at_the_same_time_and_in_order(self):
        downloads = [self.add() for _ in range(4)]
        self.assertEqual(["downloading", "downloading", "queued", "queued"], self.states())
        self.finish(downloads[1])
        self.assertEqual(["downloading", "completed", "downloading", "queued"], self.states())
        self.queue.pause(downloads[3])
        self.finish(downloads[0])
        self.assertEqual(["completed", "completed", "downloading", "paused"], self.states())
        self.finish(downloads[2])
        self.queue.resume(downloads[3])
        self.finish(downloads[3])
        self.assertEqual(["completed"] * 4, self.states())
        self.assertEqual(2, self.worker.most_active)

    def test_pause_and_resume(self):
        download = self.add()
        self.worker.tell(download, Progress(50, 100, 10, 0.5))
        self.worker.wait_for("reported", download)
        self.assertEqual("paused", self.queue.pause(download).state)
        self.assertEqual(Progress(50, 100, None, 0.5), self.get(download).progress, "it has no speed any more")
        self.assertTrue(self.queue.wait(SECONDS))
        self.assertNotIn(("discard", download), self.worker.log)
        self.queue.resume(download)
        self.finish(download)
        self.assertEqual([("run", download), ("reported", download), ("run", download), ("save", download)], self.worker.log)

    def test_a_download_that_is_resumed_at_once_waits_until_the_old_program_has_ended(self):
        download = self.add()
        self.worker.wait_for("run", download)
        with mock.patch.object(self.worker, "tell"):  # the program doesn't react to the request yet
            self.queue.pause(download)
            self.assertEqual("queued", self.queue.resume(download).state)
        self.assertEqual(1, self.worker.log.count(("run", download)))
        self.worker.tell(download, "stop")
        self.worker.wait_for("run", download, times=2)
        self.finish(download)
        self.assertEqual(("completed", 1), (self.get(download).state, self.worker.most_active))

    def test_cancel(self):
        running, second, waiting = self.add(), self.add(), self.add()
        self.queue.cancel(waiting)
        self.assertEqual("cancelled", self.queue.cancel(running).state)
        self.finish(second)
        self.assertTrue(self.queue.wait(SECONDS))
        self.assertEqual(["cancelled", "completed", "cancelled"], self.states())
        for download in (running, waiting):
            self.assertIn(("discard", download), self.worker.log)
            self.assertNotIn(("save", download), self.worker.log)

    def test_a_failed_download_can_be_tried_again(self):
        download = self.add()
        self.finish(download, OSError("The disk is full."))
        self.assertEqual(("failed", "The disk is full."), (self.get(download).state, self.get(download).error))
        self.assertNotIn(("discard", download), self.worker.log, "what is there already helps the next try")
        self.assertEqual("", self.queue.resume(download).error)
        self.finish(download, ValueError())
        self.assertEqual("ValueError", self.get(download).error)
        self.queue.cancel(download)
        self.assertEqual(("discard", download), self.worker.log[-1])

    def test_an_error_while_saving(self):
        download = self.add()
        with mock.patch.object(self.worker, "save", side_effect=OSError("No access")):
            self.finish(download)
        self.assertEqual(("failed", "No access"), (self.get(download).state, self.get(download).error))

    def test_a_result_that_comes_too_late_changes_nothing(self):
        for command in ("finish", OSError("ended by a signal")):
            download = self.add()
            self.worker.wait_for("run", download)
            with mock.patch.object(self.worker, "tell"):
                self.queue.pause(download)
            self.finish(download, command)
            self.assertEqual(("paused", ""), (self.get(download).state, self.get(download).error))
            self.assertNotIn(("save", download), self.worker.log)


class Rules(Case):
    def test_every_transition(self):
        self.assertEqual(set(State), set(NEXT))
        for state in State:
            for action, target in ((self.queue.pause, State.PAUSED), (self.queue.resume, State.QUEUED), (self.queue.cancel, State.CANCELLED)):
                with self.subTest(state=str(state), action=action.__name__):
                    download = queue.Download("id", "film", state)
                    self.queue._downloads["id"], self.queue._jobs["id"] = download, Job()
                    with mock.patch.object(self.queue, "_start_next"):
                        if target in NEXT[state]:
                            self.assertEqual(target, action("id").state)
                        else:
                            with self.assertRaises(NotPossible):
                                action("id")
                            self.assertEqual(state, self.get("id").state)
        del self.queue._downloads["id"]

    def test_the_final_states_are_final(self):
        self.assertEqual([set(), set()], [NEXT[state] for state in queue.FINISHED])
        self.assertNotIn(State.PAUSED, NEXT[State.MERGING])
        for state, following in NEXT.items():
            self.assertNotIn(state, following)

    def test_unknown_downloads(self):
        for action in (self.queue.pause, self.queue.resume, self.queue.cancel, self.queue.status):
            with self.assertRaises(UnknownDownload):
                action("nothing")

    def test_old_finished_downloads_make_room(self):
        with mock.patch.object(queue, "MAX_DOWNLOADS", 2):
            first, second = self.add("a"), self.add("b")
            with self.assertRaisesRegex(NotPossible, "too many"):
                self.add("c")
            self.finish(second)
            self.finish(self.add("d"))
            self.assertEqual([first], [download.id for download in self.queue.status() if download.name == "a"])
            self.assertEqual(["a", "d"], [download.name for download in self.queue.status()])

    def test_close_ends_everything(self):
        running, waiting = [self.add(), self.add()], self.add()
        failed = self.add()
        self.queue.pause(failed)
        self.assertTrue(self.queue.close(SECONDS))
        self.assertEqual(["cancelled"] * 4, self.states())
        self.assertEqual({*running, waiting, failed}, {download for entry, download in self.worker.log if entry == "discard"})
        with self.assertRaises(NotPossible):
            self.add()

    def test_control_calls_a_late_function_at_once(self):
        calls, control = [], Control(None)
        control.on_stop(lambda: calls.append(1))
        control.stop()
        control.stop()
        control.on_stop(lambda: calls.append(2))
        self.assertEqual([1, 2], calls)


class ManyThreads(unittest.TestCase):
    def test_the_states_stay_correct_whatever_happens_at_the_same_time(self):
        seen, problems = {}, []

        class Restless:
            def __init__(self):
                self.running, self.saved, self.discarded, self.lock = set(), set(), set(), threading.Lock()

            def run(self, download_id, job, control):
                with self.lock:
                    if download_id in self.running:
                        problems.append("two workers for one download")
                    self.running.add(download_id)
                for step in range(3):
                    control.report(Progress(step, 3, merging=step == 2))
                with self.lock:
                    self.running.remove(download_id)
                if random.random() < 0.2:
                    raise OSError("by chance")

            def save(self, download_id, job):
                self.saved.add(download_id)
                return []

            def discard(self, download_id):
                self.discarded.add(download_id)

        worker = Restless()
        downloads = DownloadQueue(worker, parallel=4)
        original = downloads._move

        def move(download_id, state, **changes):
            before = downloads._downloads[download_id].state
            original(download_id, state, **changes)
            seen.setdefault(download_id, [before]).append(state)

        downloads._move = move

        def disturb(seed):
            generator = random.Random(seed)
            for _ in range(60):
                own = downloads.add(Job()).id
                for _ in range(3):
                    try:
                        generator.choice((downloads.pause, downloads.resume, downloads.cancel, downloads.resume))(own)
                    except NotPossible:
                        pass

        threads = [threading.Thread(target=disturb, args=(seed,)) for seed in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(SECONDS)
        self.assertTrue(downloads.wait(SECONDS))
        self.assertEqual([], problems)
        states = {download.id: download.state for download in downloads.status()}
        self.assertEqual(300, len(states))
        self.assertLessEqual(set(states.values()), {State.COMPLETED, State.CANCELLED, State.PAUSED, State.FAILED})
        self.assertEqual({key for key, state in states.items() if state is State.COMPLETED}, worker.saved)
        self.assertEqual({key for key, state in states.items() if state is State.CANCELLED}, worker.discarded)
        for path in seen.values():
            for before, after in zip(path, path[1:]):
                self.assertIn(after, NEXT[before])


if __name__ == "__main__":
    unittest.main()
