"""When is a run repeated? The cases and messages are those of real runs of this repository in December 2026."""
import contextlib
import io
import unittest

import mock_firefox  # noqa: F401  (finds the scripts)
import publish_update
import try_again

LOST = "The job was not acquired by Runner of type hosted even after multiple attempts"
SLOW = "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."
FAILED = "Process completed with exit code 1."


def job(name, conclusion, *messages, on="macos-latest"):
    return {"name": name, "conclusion": conclusion, "labels": [on], "messages": messages}


RESULT = job("result", "failure", FAILED, "No stage finished the build and passed its acceptance gate", on="ubuntu-latest")
NO_MAC = [job("stage1 / stage", "cancelled", LOST, SLOW), job("stage2", "skipped"), RESULT]


class StandIn:
    """GitHub, as far as this script asks it."""

    def __init__(self, jobs, broken=""):
        self.jobs, self.broken, self.sent = [{"id": number, **job} for number, job in enumerate(jobs, 501)], broken, []

    def call(self, method, path):
        if self.broken and self.broken in path:
            raise publish_update.PublishError(f"{method} {path}: GitHub answers 403")
        if method == "GET" and path == "/actions/runs/77/attempts/2/jobs?per_page=100":
            return {"jobs": self.jobs}
        if method == "GET" and path.startswith("/check-runs/"):
            number = int(path.removeprefix("/check-runs/").removesuffix("/annotations"))
            return [{"message": message} for message in self.jobs[number - 501]["messages"]]
        self.sent.append((method, path))


class TryAgain(unittest.TestCase):
    def run_it(self, jobs, *argv, broken=""):
        github = StandIn(jobs, broken)
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            status = try_again.main(list(argv or ("77", "2")), github)
        return status, github.sent, out.getvalue() + err.getvalue()

    def test_a_missing_machine_is_repeated(self):
        release = [job("ready", "success", on="ubuntu-latest"), job("macos / stage1 / stage", "cancelled", LOST, SLOW),
                   {**RESULT, "name": "macos / result"}, job("windows / stage1 / stage", "success", on="windows-latest"),
                   job("sign", "skipped")]
        for jobs in (NO_MAC, release):
            status, sent, text = self.run_it(jobs)
            self.assertEqual((status, sent), (0, [("POST", "/actions/runs/77/rerun-failed-jobs")]))
            self.assertIn("Repeated", text)

    def test_everything_else_is_left_to_a_person(self):
        stopped = job("stage1 / stage", "cancelled", "The run was canceled by @somebody.", SLOW)
        cases = {
            "every job had a machine": [job("stage1 / stage", "success")],
            "\"stage1 / stage\" ended with 'cancelled'": [stopped, RESULT],
            "\"stage1 / stage\" ended with 'failure'": [job("stage1 / stage", "failure", FAILED), RESULT],
            "\"windows / stage1 / stage\" ended with 'failure'":  # hours of work would be repeated for nothing
                [*NO_MAC, job("windows / stage1 / stage", "failure", FAILED, on="windows-latest")],
            "\"windows / stage2 / stage\" ended with 'timed_out'":
                [*NO_MAC, job("windows / stage2 / stage", "timed_out", on="windows-latest")],
            "\"macos / result\" ended with 'cancelled'":
                [*NO_MAC, job("macos / result", "cancelled", "The run was canceled by @somebody.", on="ubuntu-latest")],
        }
        for why, jobs in cases.items():
            status, sent, text = self.run_it(jobs)
            self.assertEqual((status, sent), (0, []), why)
            self.assertIn("not repeated, " + why, text)
        # A step on Linux that failed by itself has no missing machine next to it.
        self.assertEqual(self.run_it([job("publish", "failure", FAILED, on="ubuntu-latest")])[1], [])

    def test_it_gives_up_after_some_hours(self):
        github = StandIn(NO_MAC)
        github.call = lambda method, path, real=github.call: real(method, path.replace("/attempts/20/", "/attempts/2/"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(try_again.main(["77", "20"], github), 0)
        self.assertEqual(github.sent, [])
        self.assertIn("there was no machine 20 times", out.getvalue())

    def test_problems_are_reported(self):
        for part in ("/jobs", "/check-runs/", "/rerun"):
            status, sent, text = self.run_it(NO_MAC, broken=part)
            self.assertEqual((status, sent), (1, []), part)
            self.assertIn("::error::", text)
        for argv in (("77",), ("77", "2; echo"), ("", "2")):
            self.assertEqual(self.run_it(NO_MAC, *argv)[:2], (2, []))


if __name__ == "__main__":
    unittest.main()
