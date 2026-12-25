import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock as patching

import mock_firefox  # noqa: F401  (makes the scripts importable)
import acceptance

GOOD_STAGES = dict.fromkeys(acceptance.STAGES, "success")


def checks(platform, **changes):
    names = acceptance.security_checks(platform) + acceptance.FUNCTION + acceptance.IDENTITY \
        + acceptance.IDENTITY_BRIZO_ONLY + acceptance.FEATURES + ("ublock_origin", "firefox_edition")
    status = {**dict.fromkeys(names, "pass"), **changes}
    return [{"check": n, "status": s, "detail": ""} for n, s in status.items() if s]


class Gate(unittest.TestCase):
    def accepted(self, platform="macos-arm64", stages=None, rehearsal=False, channel="beta", **changes):
        result = acceptance.evaluate({**GOOD_STAGES, **(stages or {})}, checks(platform, **changes), platform, rehearsal, channel)
        return result["accepted"]

    def test_everything_passed(self):
        for platform in ("macos-arm64", "windows-x64", "linux-x64"):
            self.assertTrue(self.accepted(platform), platform)

    def test_every_stage_counts(self):
        for stage in acceptance.STAGES:
            for outcome in ("failure", "skipped", "cancelled", ""):
                self.assertFalse(self.accepted(stages={stage: outcome}), f"{stage}: {outcome!r}")

    def test_a_test_build_has_no_update_file(self):
        self.assertTrue(self.accepted(channel=None, stages={"update": "skipped"}))
        self.assertFalse(self.accepted(channel="beta", stages={"update": "skipped"}))
        self.assertFalse(self.accepted(channel=None, updates="fail"))  # an updater in a test build

    def test_every_required_check_counts_even_if_it_never_ran(self):
        required = acceptance.security_checks("linux-x64") + acceptance.FUNCTION + acceptance.IDENTITY \
            + acceptance.IDENTITY_BRIZO_ONLY + acceptance.FEATURES
        for name in required:
            for status in ("fail", "not-verified", "blocked-by-environment", None):
                self.assertFalse(self.accepted("linux-x64", **{name: status}), f"{name}: {status}")

    def test_the_checks_the_owner_asked_for_are_required(self):
        required = set(acceptance.SECURITY + acceptance.FUNCTION + acceptance.IDENTITY + acceptance.IDENTITY_BRIZO_ONLY
                       + acceptance.FEATURES)
        self.assertLessEqual({"launch", "https_navigation", "certificate_validation", "tabs_open_close",
                              "settings_page_runtime", "extension_manager_page_runtime", "content_sandbox_level",
                              "brand_name", "release_build", "profile_location", "not_managed", "own_files", "look",
                              "updates", "app_icon", "no_ai_stars", "support_page", "media_grabber", "chrome_extensions"},
                             required)

    def test_a_missing_store_does_not_block_but_a_broken_extension_does(self):
        self.assertTrue(self.accepted(ublock_origin="not-verified", firefox_edition="not-verified"))
        self.assertFalse(self.accepted(ublock_origin="fail"))

    def test_an_unknown_failed_check_blocks(self):
        self.assertFalse(self.accepted(something_new="fail"))

    def test_no_smoke_test_at_all(self):
        result = acceptance.evaluate(GOOD_STAGES, [], "macos-arm64")
        self.assertFalse(result["accepted"])
        self.assertEqual(result["security_gate"], "not-run")

    def test_rehearsal(self):
        stages = {"package_upload": "skipped"}
        self.assertTrue(self.accepted(rehearsal=True, stages=stages, default_settings="not-verified", package_identity=None,
                                      **dict.fromkeys(acceptance.FEATURES, "not-verified")))
        self.assertFalse(self.accepted(rehearsal=True), "a rehearsal package must never be uploaded")
        for channel in (None, "beta"):  # a rehearsal always tries the update file
            self.assertFalse(self.accepted(rehearsal=True, stages={**stages, "update": "failure"}, channel=channel))
        self.assertFalse(self.accepted(rehearsal=True, stages=stages, site_isolation=None))
        self.assertIn("REHEARSAL", acceptance.table(acceptance.evaluate(stages, [], "macos-arm64", True)))

    def test_a_browser_with_mozillas_programs(self):
        """compose.sh: no stages. Only what is compiled doesn't count, everything else does."""
        def accepted(**changes):
            return acceptance.evaluate({}, checks("linux-x64", **changes), "linux-x64", composed=True)["accepted"]
        self.assertTrue(accepted(user_agent="not-verified", ublock_origin="not-verified"))
        for name in ("https_navigation", "site_isolation", "linux_content_seccomp", "package_identity", "default_settings", "look",
                     "not_managed", *acceptance.FEATURES):
            self.assertFalse(accepted(**{name: "not-verified"}), name)
        self.assertFalse(accepted(user_agent="fail"))
        self.assertIn("nothing compiled", acceptance.table(acceptance.evaluate({}, [], "linux-x64", composed=True)))


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.metrics = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.metrics)

    def run_main(self, *args, smoke=None, stages=GOOD_STAGES):
        if smoke is not None:
            mock_firefox.write(self.metrics, "smoke/smoke.json", json.dumps(smoke))
        env = {"OUTCOME_" + k.upper(): v for k, v in stages.items()}
        env["GITHUB_STEP_SUMMARY"] = os.path.join(self.metrics, "summary.md")
        with patching.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()) as text:
            code = acceptance.main([*args, self.metrics, "windows-x64"])
        return code, text.getvalue()

    def test_label(self):
        bad = f"suffix={acceptance.DIAGNOSTIC}\n"
        self.assertEqual(self.run_main("--suffix"), (0, bad), "no smoke test, no clean name")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main("--rehearsal", "--composed")
        self.assertEqual(self.run_main("--suffix", smoke=checks("windows-x64")), (0, "suffix=\n"))
        self.assertEqual(self.run_main("--suffix", smoke=checks("windows-x64", brand_name="fail")), (0, "suffix=\n"))
        for name in acceptance.SECURITY:
            self.assertEqual(self.run_main("--suffix", smoke=checks("windows-x64", **{name: "not-verified"})), (0, bad))

    def test_exit_code_and_files(self):
        self.assertEqual(self.run_main(smoke=checks("windows-x64"))[0], 0)
        code, text = self.run_main(smoke=checks("windows-x64", site_isolation="fail"))
        self.assertEqual(code, 1)
        self.assertIn("site_isolation", text)
        with open(os.path.join(self.metrics, "acceptance.json"), encoding="utf-8") as f:
            self.assertFalse(json.load(f)["accepted"])
        with open(os.path.join(self.metrics, "summary.md"), encoding="utf-8") as f:
            self.assertIn("ACCEPTED", f.read())


if __name__ == "__main__":
    unittest.main()
