#!/usr/bin/env python3
"""Final acceptance gate for a Brizo build job.

    acceptance.py [--rehearsal | --composed] [--channel <name>] <metrics-dir> <platform>
    acceptance.py --suffix [--rehearsal] <metrics-dir> <platform>

Reads step outcomes from environment variables OUTCOME_<STEP> (GitHub step outcomes:
success/failure/cancelled/skipped/"") and smoke/smoke.json. Writes acceptance.json and a
job-summary table, and exits 1 unless every required stage passed and every required check is
present with the status "pass". This keeps continue-on-error steps from hiding a failure, and a
check that was never run from looking like one that passed.

--suffix prints suffix=<text> for $GITHUB_OUTPUT: a label for packages whose security checks did
not all pass, so that nobody takes such a package for a normal test build.

--rehearsal: Mozilla's Firefox stood in for Brizo and nothing was compiled. Some checks do not
apply to it, and its package must not have been uploaded.
--composed: Brizo's interface around Mozilla's compiled programs (compose.sh). There are no stages, only
the smoke test, and what is compiled into the programs doesn't count.
--channel: the browser updates itself from this channel, so the job also had to make an update file
from it. So does every rehearsal, which tries that file as well.
"""
import argparse
import json
import os
import sys

STAGES = ("source", "configure", "compile", "package", "smoke", "update", "metrics_upload", "package_upload")
SECURITY = ("certificate_validation", "content_sandbox_level", "site_isolation", "addon_signatures_required")
SECURITY_LINUX = ("linux_content_seccomp", "linux_content_user_namespaces")
FUNCTION = ("launch", "https_navigation", "tabs_open_close", "firefox_sandbox_report",
            "settings_page_runtime", "extension_manager_page_runtime",
            "package_contains_settings_ui", "package_contains_addons_manager")
IDENTITY = ("brand_name", "user_agent", "release_build", "profile_location", "own_files", "not_managed", "build_number")
IDENTITY_BRIZO_ONLY = ("package_identity", "default_settings", "look", "updates")
COMPILED = ("user_agent",)
# Brizo's own features, see feature_checks.py
FEATURES = ("app_icon", "no_ai_stars", "support_page", "media_grabber", "media_protected", "chrome_extensions",
            "pin_lock", "pin_lock_start", "own_code", "media_unfinished")
# Not listed anywhere: ublock_origin and firefox_edition. They depend on addons.mozilla.org being
# reachable, so "not-verified" is acceptable. Like every other check, they must not fail.
DIAGNOSTIC = "-DIAGNOSTIC-security-unverified"


def security_checks(platform):
    return SECURITY + (SECURITY_LINUX if platform.startswith("linux") else ())


def not_passed(smoke, wanted):
    """The wanted checks that are missing or do not have the status pass."""
    found = {r["check"]: r for r in smoke}
    return [{"check": name, "status": found[name]["status"] if name in found else "missing",
             "detail": found[name]["detail"] if name in found else ""}
            for name in wanted if name not in found or found[name]["status"] != "pass"]


def evaluate(outcomes, smoke, platform, rehearsal=False, channel=None, composed=False):
    identity = IDENTITY + (() if rehearsal else IDENTITY_BRIZO_ONLY + FEATURES)
    if composed:
        identity = [name for name in identity if name not in COMPILED]
    stages = [s for s in (() if composed else STAGES) if not (rehearsal and s == "package_upload")
              and not (s == "update" and not rehearsal and not channel)]
    result = {
        "platform": platform,
        "channel": channel,
        "rehearsal": rehearsal,
        "composed": composed,
        "stages": {s: outcomes.get(s) or "not-run" for s in (() if composed else STAGES)},
        "security_failures": not_passed(smoke, security_checks(platform)),
        "other_failures": not_passed(smoke, (*FUNCTION, *identity)),
    }
    listed = {r["check"] for r in result["security_failures"] + result["other_failures"]}
    result["other_failures"] += [r for r in smoke if r["status"] == "fail" and r["check"] not in listed]
    result["security_gate"] = "not-run" if not smoke else "fail" if result["security_failures"] else "pass"
    problems = [f"stage {s}: {result['stages'][s]}" for s in stages if result["stages"][s] != "success"]
    if rehearsal and result["stages"].get("package_upload") not in ("skipped", "not-run"):
        problems.append("a rehearsal package was uploaded")
    result["stage_failures"] = problems
    result["accepted"] = not (problems or result["security_failures"] or result["other_failures"])
    return result


def table(result):
    title = f"## Acceptance gate: {result['platform']}, {result['channel'] or 'test build without updates'}" + (
        " (REHEARSAL with Mozilla's Firefox)" if result["rehearsal"] else
        " (Mozilla's programs, nothing compiled)" if result["composed"] else "")
    lines = [title, "", "| Stage | Outcome |", "| --- | --- |"]
    lines += [f"| {s} | {outcome} |" for s, outcome in result["stages"].items()]
    lines += [f"| **security gate** | **{result['security_gate']}** |", f"| **ACCEPTED** | **{result['accepted']}** |", ""]
    lines += [f"- {problem}" for problem in result["stage_failures"]]
    for kind, key in (("security", "security_failures"), ("check", "other_failures")):
        lines += [f"- {kind} `{r['check']}`: {r['status']}. {str(r['detail'])[:200]}" for r in result[key]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        usage="acceptance.py [--suffix] [--rehearsal | --composed] [--channel <name>] <metrics-dir> <platform>")
    parser.add_argument("--suffix", action="store_true")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--rehearsal", action="store_true")
    kind.add_argument("--composed", action="store_true")
    parser.add_argument("--channel")
    parser.add_argument("metrics")
    parser.add_argument("platform")
    options = parser.parse_args(argv)

    smoke, path = [], os.path.join(options.metrics, "smoke", "smoke.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            smoke = json.load(f)
    if options.suffix:
        print("suffix=" + (DIAGNOSTIC if not_passed(smoke, security_checks(options.platform)) else ""))
        return 0

    outcomes = {s: os.environ.get(f"OUTCOME_{s.upper()}", "") for s in STAGES}
    result = evaluate(outcomes, smoke, options.platform, options.rehearsal, options.channel, options.composed)
    with open(os.path.join(options.metrics, "acceptance.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    text = table(result)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text)
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    sys.exit(main())
