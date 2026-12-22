"""Rules for .github/workflows, checked as text (no YAML library in the standard library)."""
import os
import re
import unittest

import mock_firefox as mock
import brand

FOLDER = os.path.join(mock.REPO, ".github", "workflows")


def workflows(prefix=""):
    found = {}
    for name in sorted(os.listdir(FOLDER)):
        if name.startswith(prefix):
            with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
                found[name] = f.read()
    return found


def without_comments(text):
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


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
        self.assertEqual(len(found), 6)
        for name, text in found.items():
            events = re.findall(r"^  (\w+):", re.search(r"^on:\n(.*?)^\S", text, re.M | re.S).group(1), re.M)
            self.assertEqual(events, ["workflow_call" if "-stage-" in name else "workflow_dispatch"], name)

    def test_read_only_permissions(self):
        for name, text in workflows().items():
            if "-stage-" not in name:  # they get the permissions of their caller
                self.assertRegex(text, r"(?m)^permissions:\n  contents: read$", name)
            self.assertNotRegex(text, r"(?m)^\s+[\w-]+: write\b|permissions: write-all|secrets\.", name)

    def test_no_firefox_file_names(self):
        for name, text in workflows("gecko-").items():
            if name != "gecko-preflight.yml":  # that one tests Mozilla's own Firefox
                self.assertNotRegex(without_comments(text), r"firefox\.exe|Firefox\.app|MacOS/firefox|firefox/firefox|firefox-\*|gecko-experiment", name)

    def test_names_from_brand_json_exist(self):
        known = {k if k.startswith("FIREFOX_") else "BRIZO_" + k for k in brand.load()}
        used = set()
        for text in workflows("gecko-").values():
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
