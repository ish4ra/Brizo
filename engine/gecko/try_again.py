#!/usr/bin/env python3
"""GitHub ends a job when it finds no free machine for 15 minutes. With Macs that happens often. If nothing
else stopped a run, this does what a person would do then: "Re-run failed jobs".

  try_again.py <run> <attempt>

Used by .github/workflows/try-again.yml. It never starts anything new, it only continues a run that a person
started. Python standard library only. Exit status 1 if GitHub cannot be asked.
"""
import os
import sys

import publish_update

NO_MACHINE = "not acquired by Runner"  # GitHub's message in full: "The job was not acquired by Runner of type hosted ..."
MOST = 20                              # attempts of one run, so about five hours without a machine


def reason(jobs, messages):
    """Why a person has to look at this run, or None if it only lacked a machine. `messages(job)` is what
    GitHub says about a job."""
    missing = False
    for job in jobs:
        if job["conclusion"] in ("success", "skipped"):
            continue
        if any(NO_MACHINE in message for message in messages(job)):
            missing = True
        elif job["conclusion"] != "failure" or job["labels"] != ["ubuntu-latest"]:
            return f"\"{job['name']}\" ended with '{job['conclusion']}'"
        # What is left is a short job on Linux that adds up the results. It fails because a build is missing.
    return None if missing else "every job had a machine"


def main(argv, github=None):
    if len(argv) != 2 or not all(word.isdigit() for word in argv):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    run, attempt = argv
    github = github or publish_update.GitHub(os.environ["GITHUB_REPOSITORY"], os.environ.get("GH_TOKEN", ""))
    try:
        jobs = github.call("GET", f"/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100")["jobs"]
        why = reason(jobs, lambda job: [note["message"] for note in github.call("GET", f"/check-runs/{job['id']}/annotations")])
        if not why and int(attempt) >= MOST:
            why = f"there was no machine {attempt} times"
        if not why:
            github.call("POST", f"/actions/runs/{run}/rerun-failed-jobs")
    except (publish_update.PublishError, OSError) as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    print(f"::notice::run {run}, attempt {attempt}: " + (f"not repeated, {why}" if why else "GitHub had no machine. Repeated"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
