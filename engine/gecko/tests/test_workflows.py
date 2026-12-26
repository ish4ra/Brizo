"""Rules for .github/workflows, checked as text (no YAML library in the standard library)."""
import os
import re
import unittest

import mock_firefox as mock
import brand

FOLDER = os.path.join(mock.REPO, ".github", "workflows")
RELEASE = "gecko-release-beta.yml"
AGAIN = "try-again.yml"
CHECK = "browser-check.yml"
SECRET = "secrets.BRIZO_MAR_SIGNING_KEY"


def workflows(prefix=""):
    found = {}
    for name in sorted(os.listdir(FOLDER)):
        if name.startswith(prefix):
            with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
                found[name] = f.read()
    return found


def without_comments(text):
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def jobs(text):
    """{name: text} of the jobs of a workflow."""
    parts = re.split(r"(?m)^  (\w+):\n", text.split("\njobs:\n", 1)[1])
    return dict(zip(parts[1::2], parts[2::2]))


def steps(job):
    return re.split(r"(?m)^      - ", job.split("    steps:\n", 1)[1])[1:] if "    steps:\n" in job else []


class Workflows(unittest.TestCase):
    def test_actions_are_pinned_to_a_commit(self):
        count = 0
        for name, text in workflows().items():
            for action in re.findall(r"uses:\s*(.+)", text):
                if not action.startswith("./"):
                    self.assertRegex(action, r"^[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$", name)
                    count += 1
        self.assertGreater(count, 30)

    def test_an_action_has_the_same_commit_everywhere(self):
        pins = {}
        for text in workflows().values():
            for action, commit in re.findall(r"uses:\s*([\w-]+/[\w-]+)[\w/-]*@(\w+)", text):
                pins.setdefault(action, set()).add(commit)
        self.assertEqual({a: c for a, c in pins.items() if len(c) > 1}, {})

    def test_browser_builds_start_only_by_hand(self):
        found = workflows("gecko-")
        self.assertEqual(len(found), 7)
        for name, text in found.items():
            events = re.findall(r"^  (\w+):", re.search(r"^on:\n(.*?)^\S", text, re.M | re.S).group(1), re.M)
            wanted = ["workflow_call"] if "-stage-" in name else ["workflow_dispatch"]
            if "-build-" in name and "linux" not in name:
                wanted.append("workflow_call")  # by the release workflow, which starts only by hand
            self.assertEqual(events, wanted, name)
        callers = {name for name, text in found.items() if re.search(r"uses: ./.github/workflows/gecko-build-", text)}
        self.assertEqual(callers, {RELEASE})

    def test_the_browser_check_compiles_and_publishes_nothing(self):
        text = workflows()[CHECK]
        self.assertIn('\non:\n  pull_request:\n    paths: ["engine/gecko/**", "features/**", ".github/workflows/browser-check.yml"]\n'
                      "  workflow_dispatch:\n\n", text)
        self.assertEqual(re.findall(r"platform: ([\w-]+), runner: ([\w-]+)", text),
                         [("linux-x64", "ubuntu-latest"), ("macos-arm64", "macos-latest"), ("windows-x64", "windows-latest")])
        self.assertNotRegex(without_comments(text), r"\bmach\b|continue-on-error")
        for command in ("compose.sh", "smoke_test.py --composed", "acceptance.py --composed"):
            self.assertIn(command, text)
        # Mozilla's programs with Brizo's name stay on the machine.
        [upload] = [step for step in steps(jobs(text)["check"]) if "actions/upload-artifact@" in step]
        self.assertEqual(re.findall(r"\{\{ runner\.temp \}\}/(\S+)", upload), ["metrics", "work/composed/compose.log"])
        build = workflows()["gecko-stage-windows.yml"]
        for name in ("MOZILLABUILD_VERSION", "MOZILLABUILD_SHA256"):
            self.assertEqual(*(re.search(f"(?m)^  {name}: (.+)$", workflow)[1].strip('"') for workflow in (text, build)), name)

    def test_read_only_permissions(self):
        for name, text in workflows().items():
            if "-stage-" not in name:  # they get the permissions of their caller
                self.assertRegex(text, r"(?m)^permissions:\n  contents: read$", name)
            self.assertNotRegex(text, r"write-all|secrets: inherit|toJSON\(secrets", name)
            if name not in (RELEASE, AGAIN):
                self.assertNotRegex(text, r"(?m)^\s+[\w-]+: write\b|secrets\.|environment:", name)

    def test_only_one_job_of_the_release_can_write(self):
        parts = jobs(workflows()[RELEASE])
        self.assertEqual(list(parts), ["ready", "macos", "windows", "sign", "prove", "publish"])
        self.assertEqual([name for name, job in parts.items() if ": write" in job], ["publish"])
        self.assertIn("    permissions:\n      contents: write\n    steps:\n", parts["publish"])
        for name, job in parts.items():  # nothing foreign runs next to the right to write, or next to the key
            if name in ("ready", "sign", "publish"):
                self.assertLessEqual({action.split("@")[0] for action in re.findall(r"uses: (\S+)", job)},
                                     {"actions/checkout", "actions/download-artifact", "actions/upload-artifact"}, name)
                self.assertNotRegex(job, r"pip3? install|npm |curl |setup-python", name)

    def test_the_helper_can_only_repeat_runs_that_a_person_started(self):
        text = workflows()[AGAIN]
        names = [re.search(r"(?m)^name: (.+)$", workflows()[name])[1] for name in (RELEASE, "gecko-build-macos.yml")]
        self.assertIn(f'on:\n  workflow_run:\n    workflows: ["{names[0]}", "{names[1]}"]\n    types: [completed]\n\n', text)
        self.assertEqual(list(jobs(text)), ["again"])
        self.assertIn("    if: github.event.workflow_run.event == 'workflow_dispatch' && ", text)
        self.assertEqual(re.findall(r"(?m)^      ([\w-]+): (read|write)\b", text),
                         [("contents", "read"), ("checks", "read"), ("actions", "write")])
        self.assertNotRegex(text, r"secrets\.|environment:|ref:")  # it runs the script of main, never that of the run
        self.assertEqual(re.findall(r"(?m)^        run: (.+)$", text), ['python3 -B engine/gecko/try_again.py "$RUN" "$ATTEMPT"'])

    def test_the_signing_key_is_seen_by_two_steps_only(self):
        text = workflows()[RELEASE]
        parts = jobs(text)
        found = [(name, step) for name, job in parts.items() for step in steps(job) if "secrets." in step]
        self.assertEqual([name for name, _ in found], ["ready", "sign"])
        self.assertEqual((text.count("secrets."), text.count(SECRET)), (2, 2))
        for name, step in found:
            self.assertEqual(set(re.findall(r"engine/gecko/\S+ (\w+)", step)), {{"ready": "key"}.get(name, name)})
            self.assertIn("    environment: beta\n", parts[name])  # GitHub gives the key to the branch main only
        self.assertEqual(len(re.findall(r"(?m)^    environment:", text)), 2)

    def test_a_release_is_checked_first_and_published_last(self):
        parts = jobs(workflows()[RELEASE])
        needs = {name: re.findall(r"\w+", match[1]) if (match := re.search(r"(?m)^    needs: (.+)$", job)) else []
                 for name, job in parts.items()}
        self.assertEqual(needs, {"ready": [], "macos": ["ready"], "windows": ["ready"], "sign": ["macos", "windows"],
                                 "prove": ["sign"], "publish": ["prove"]})
        self.assertIn("refs/heads/main", parts["ready"])
        # Everything behind "sign" needs it, so a rehearsal ends with the builds.
        self.assertIn("    if: ${{ !inputs.rehearsal }}\n", parts["sign"])
        self.assertNotRegex(parts["prove"] + parts["publish"] + parts["sign"], r"always\(\)|failure\(\)|continue-on-error")
        for name in ("macos", "windows"):
            self.assertIn('with: { channel: beta, rehearsal: "${{ inputs.rehearsal }}" }', parts[name])

    def test_channel_builds_make_an_update_file(self):
        for name, text in workflows("gecko-stage-").items():
            found = steps(jobs(text)["stage"])
            update = next(step for step in found if "id: update\n" in step)
            self.assertIn("if: steps.pkg.outcome == 'success' && env.CHANNEL != ''\n", update, name)
            self.assertIn("OUTCOME_UPDATE: ${{ steps.update.outcome }}", text, name)
            for word in ("pack", "sign", "manifest", "publish_update.py previous", "prove_update.py --rehearsal"):
                self.assertIn(word, update, name)
            # The key of a rehearsal is not the one that published releases trust. So the proof with their own
            # updater is only possible in the release itself.
            release = jobs(workflows()[RELEASE])["prove"]
            self.assertIn("publish_update.py previous", release)
            self.assertNotIn("--rehearsal", release)
            upload = next(step for step in found if step.startswith("name: Upload the update file"))
            self.assertIn("steps.update.outcome == 'success' && !inputs.rehearsal", upload, name)
            self.assertIn("name: update-unsigned-" + ("macos-arm64" if "macos" in name else "windows-x64"), upload)

    def test_a_second_attempt_can_upload_again(self):
        """"Re-run failed jobs" would otherwise fail at the end of a build, because the name is taken."""
        for name, text in {**workflows("gecko-stage-"), **workflows(RELEASE)}.items():
            found = [step for job in jobs(text).values() for step in steps(job) if "actions/upload-artifact@" in step]
            self.assertGreater(len(found), 1, name)
            for step in found:
                self.assertIn("          overwrite: true\n", step, name)

    def test_throwaway_keys_are_for_rehearsals_only(self):
        for name, text in workflows("gecko-stage-").items():
            found = [step for step in steps(jobs(text)["stage"]) if re.search(r"updates\.py throwaway|build-updater\.sh", step)]
            self.assertEqual(len(found), 2, name)
            for step in found:
                self.assertRegex(step, r"\n        if: inputs\.rehearsal && [^|\n]+\n", name)
            # The certificate has to be there before it is built in, and the updater before the stand-in needs it.
            order = [text.index(word) for word in ("updates.py throwaway", "prepare-source.sh", "build-updater.sh", "stand-in.sh")]
            self.assertEqual(order, sorted(order), name)
        others = "".join(text for name, text in workflows().items() if "-stage-" not in name)
        self.assertNotIn("throwaway", others)

    def test_no_firefox_file_names(self):
        for name, text in workflows("gecko-").items():
            if name != "gecko-preflight.yml":  # that one tests Mozilla's own Firefox
                self.assertNotRegex(without_comments(text), r"firefox\.exe|Firefox\.app|MacOS/firefox|firefox/firefox|firefox-\*|gecko-experiment", name)

    def test_names_from_brand_json_exist(self):
        known = {k if k.startswith("FIREFOX_") else "BRIZO_" + k for k in brand.load()}
        used = set()
        for text in workflows().values():
            used |= set(re.findall(r"(?:\$\{?|env\.)((?:BRIZO|FIREFOX)_\w+)", text))
        self.assertIn("BRIZO_ARTIFACT_NAME", used)
        self.assertLessEqual(used, known)

    def test_scripts_exist_and_can_be_run(self):
        for name, text in workflows().items():
            for script in set(re.findall(r"engine/gecko/[\w-]+\.(?:sh|py)\b", text)):
                path = os.path.join(mock.REPO, script)
                self.assertTrue(os.path.isfile(path), f"{name}: {script}")
                if script.endswith(".sh"):
                    self.assertTrue(os.access(path, os.X_OK), f"{name}: {script} is not executable")

    def test_machines_are_free_and_builds_run_on_apple_silicon(self):
        """Standard machines cost nothing in a public repository. The ones called "large" always do."""
        for name, text in workflows().items():
            self.assertNotRegex(without_comments(text), r"-(x?large|\d+-cores?)\b", name)
        self.assertEqual(re.findall(r"runs-on: (.+)", workflows()["gecko-stage-macos.yml"]),
                         ["${{ inputs.rehearsal && inputs.runner || 'macos-latest' }}"])
        self.assertIn("        options: [macos-latest, macos-26-intel]\n        default: macos-latest\n",
                      workflows()["gecko-build-macos.yml"])
        self.assertNotIn("runner:", workflows()[RELEASE])  # a Beta is rehearsed on what it will be built on

    def test_references_to_other_steps(self):
        for name, text in workflows().items():
            ids = set(re.findall(r"^\s+id: (\w+)$", text, re.M))
            self.assertLessEqual(set(re.findall(r"\bsteps\.(\w+)\.", text)), ids, name)

    def test_a_rehearsal_publishes_nothing(self):
        for name, text in workflows("gecko-stage-").items():
            upload = re.search(r"- name: Upload test build\n(.*?)\n\n", text, re.S).group(1)
            self.assertIn("&& !inputs.rehearsal", upload, name)
            for cache in re.findall(r"(?:key|name): (.*sccache-.*)", text):
                self.assertIn("inputs.rehearsal && 'rehearsal-'", cache, "real builds must not use a rehearsal's cache")


if __name__ == "__main__":
    unittest.main()
