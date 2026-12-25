# Gecko Build Experiment: Measured Results (Tasks 003 and 004)

Firefox **161.0** (`FIREFOX_161_0_RELEASE`), unmodified and unbranded, on standard free
GitHub-hosted runners. The builds of **Brizo** itself are at the end: [the first two](#task-004-the-first-brizo-builds-2026-12-22), which were refused, and [the second two](#task-004-the-second-brizo-builds-accepted-2026-12-23), which were accepted. The [last chapter](#task-004-updates-and-the-new-look-tried-without-a-full-build-2026-12-23) shows what was tried without a build. Method: [`engine/gecko/README.md`](../../engine/gecko/README.md).
Every number below comes from the cited job log (attempts 1–2 checked on 2026-11-25; the
final retries Linux #3, macOS #2 and Windows #1 checked on 2026-12-12 from their job logs and
run annotations via the GitHub API).
A green step is never taken as proof: compile, package, runtime and security outcomes are
recorded separately.

> **Verification levels.** "CI-verified" means an automated check passed on a GitHub-hosted
> runner. One build has also been tried on a physical device: the owner started the second macOS build of
> Brizo on an M1 Mac ([what was seen](#first-test-on-a-real-computer-m1-mac)). That was a first look and not the
> complete checklist, so no platform is "supported".

## Corrections (2026-12-22, Task 004)

A second reading of the raw job logs showed that some statements in this report were wrong. They
are corrected below, and marked "corrected".

- **sccache did run on macOS #2 and Windows #1.** The report said "0 compile requests". That number
  came from the report that `sccache-action` prints at the end of a job. By then the workflow had
  stopped the sccache server, and without one, sccache reports only zeros. The statistics
  taken before the stop say 5,206 executed requests on macOS and 951 on Windows, all without a hit.
- **Why macOS got nothing out of the cache:** the runs started with an empty cache folder, and the
  folder was kept only if a stage did *not* finish. The workflows now save it after every build.
- **Windows sends only 951 of roughly 5,000 compiles through sccache**, in #1, #3 and #4 alike. The
  earlier logs left out sccache's list of reasons. The first Brizo build logged it; see
  [the cause](#the-compiler-cache).
- **"code has no resources but signature indicates they must be present"** was printed by `spctl`
  (Gatekeeper), not by `codesign`. The app as a whole had never been signed, only its programs.
- **The action versions could be checked after all**, against the official repositories' tags:
  `checkout` v4.4.0, `setup-python` v5.6.0, `upload-artifact` v4.6.2, `download-artifact` v4.3.0,
  `sccache-action` v0.0.9.

## Summary

| Platform | Run | Source verify | Configure | Compile | Package | Runtime smoke | Security gate | Artifacts |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Linux x64 #1 | [45580332174](https://github.com/ish4ra/Brizo/actions/runs/45580332174) | ✅ 26 s | ✅ 107 s | ❌ runner lost at ~18 min | — | — | — | none |
| Linux x64 #2 | [45584240076](https://github.com/ish4ra/Brizo/actions/runs/45584240076) (job 139101652546) | ✅ 34 s | ✅ 128 s | ✅ **6270 s** (1 h 44 m 30 s), exit 0 | ✅ 59 s | ✅ partial (below) | ❌ not passed | ❌ **none uploaded** (path bug) |
| macOS arm64 #1 | [45581403273](https://github.com/ish4ra/Brizo/actions/runs/45581403273) (job 139092070436) | ✅ 209 s | ✅ 236 s | ❌ **timed out**: 17,401 s, exit 142 (290 min alarm) | skipped | skipped | — | metrics only (`gecko-macos-arm64-metrics`, id 15029122780, 49,659 B) |
| **Linux x64 #3** | [45637464100](https://github.com/ish4ra/Brizo/actions/runs/45637464100) (job 139286683014) | ✅ 30 s | ✅ 160 s | ✅ **5166 s** (1 h 26 m), exit 0 | ✅ 62 s | ✅ 12/12 | ✅ **pass** (gate: ACCEPTED) | ✅ package 15040497576, metrics 15040916990 (expire 2026-12-25) |
| **macOS arm64 #2** | [45637464458](https://github.com/ish4ra/Brizo/actions/runs/45637464458) (job 139286684706) | ✅ 112 s | ✅ 84 s | ✅ **2214 s** (37 m) in stage 1, exit 0 | ✅ 23 s | ✅ 10/10 | ✅ **pass** (gate: ACCEPTED) | ✅ package 15036668411, metrics 15037821184 (expire 2026-12-25) |
| **Windows x64 #1** | [45637464606](https://github.com/ish4ra/Brizo/actions/runs/45637464606) (job 139286684935) | ✅ 180 s | ✅ 256 s | ✅ **8892 s** (2 h 28 m) in stage 1, exit 0 | ✅ 150 s (mach) / ❌ collect step picked the wrong zip | ❌ `firefox.exe` not found | **not run** (gate: NOT accepted) | metrics 15046553459; `…-DIAGNOSTIC-security-unverified` 15045059930 (264,809 B, not a browser) |
| **Windows x64 #2** | [48963693749](https://github.com/ish4ra/Brizo/actions/runs/48963693749) (jobs 150598524129, 150601391927, 150603983375) | ✅ 188 / 144 / 108 s | ✅ 267 / 254 / 176 s | ❌ **never started**: MSYS2 `timeout` could not fork (exit 125, 0 s) in all 3 stages | — | — | — | metrics only |
| **Windows x64 #3** | [48976165836](https://github.com/ish4ra/Brizo/actions/runs/48976165836) (job 150638017552) | ✅ 104 s | ✅ 183 s | ✅ **5392 s** (1 h 30 m) in stage 1, exit 0 | ✅ 138 s (mach) / ❌ collect: `unzip: command not found` (exit 127) | skipped | **not run** (gate: NOT accepted) | metrics only |
| **Windows x64 #4** | [48991023569](https://github.com/ish4ra/Brizo/actions/runs/48991023569) (job 150685323604) | ✅ 175 s | ✅ 259 s | ✅ **8999 s** (2 h 30 m) in stage 1, exit 0 | ✅ 142 s | ✅ 10/10 | ✅ **pass** (gate: ACCEPTED) | ✅ package 16631111345, metrics 16631116274 (expire 2027-01-11) |

GitHub showed macOS #1 as a green ✅ even though compilation failed: the Compile step used
`continue-on-error`. Linux #2 showed ❌ even though it compiled and packaged: only the artifact
upload failed. Both conclusions were misleading. The workflows are being fixed (see "Workflow corrections").

## Linux x64 attempt 1: runner lost

The runner received a shutdown signal (exit 143) about 18 min into compile. The `always()` steps
could not run, so no metrics survived. **Cause not proven.** Attempt 2 measured very high memory
use in the same phase of the build (next section), which is *consistent with* memory
exhaustion in a 15.6 GiB VM without swap.

## Linux x64 attempt 2: compiled and packaged; artifacts lost

| Metric | Value |
| --- | --- |
| Runner | `ubuntu-latest`, 4 vCPU, 15.61 GiB RAM, plus a 16 GiB swapfile |
| Compile | exit 0, **6270 s** |
| Peak RAM used | **15.06 GiB** (of 15.61) |
| Peak swap used | **11.2 GiB**. Sample at 09:52 UTC (min 27, `dom/ipc`): 15.4 GB RAM + 9.8 GB swap |
| Peak disk used / min free | 67.4 GiB / 76.9 GiB |
| sccache | 5,230 compiles; hit rate 26.10% (C/C++ 18.15%, Rust 69.30%); **859 cache write errors** |
| Package | `brizo-gecko-experiment-161.0-linux-x86_64.tar.xz`, **89,694,928 bytes** |
| SHA-256 | `e08f899c0364a6219b23df8b1966db2edcc1c264be6198e0ea28d6f4385a41ba` |
| Upload | ❌ `Invalid pattern '/home/runner/work/Brizo/Brizo/../metrics'. Relative pathing '.' and '..' is not allowed.` The metrics upload failed and the package upload was skipped. **The artifact API lists 0 artifacts.** The package existed only on the terminated VM and **cannot be recovered** |

Smoke test of the packaged build (headless, WebDriver BiDi):

| Check | Result |
| --- | --- |
| Launch | ✅ firefox 161.0 |
| HTTPS navigation | ✅ example.com over https |
| Invalid certificate rejected | ✅ `about:certerror … SEC_ERROR_EXPIRED_CERTIFICATE` |
| Open and close tabs | ✅ 1 → 2 → 1 contexts |
| Settings UI / Add-ons Manager present in the package | ✅ / ✅ (`omni.ja`) |
| Content sandbox (seccomp) | ❌ 9/10 "content" processes in seccomp filter mode |
| User-namespace isolation | ❌ 0/10 |
| Settings / Add-ons Manager at runtime | ⚠️ not verified: BiDi refuses `about:preferences` and `about:addons` |

The security findings are under investigation (see "Sandbox investigation"). They are **not**
waived.

## macOS arm64 attempt 1: timed out at ~55%

| Metric | Value |
| --- | --- |
| Runner | `macos-latest`, arm64, 3 CPU, 7.0 GiB |
| SDK | MacOSX26.5.sdk from Xcode 26.6 (accepted by configure) |
| Compile | **exit 142**: 290 min alarm after 17,401 s |
| Peak RAM / swap | 5.9 GiB / 2.1 GiB |
| Peak disk / min free | 11.8 GiB / 74.8 GiB |
| sccache | 2,885 compiles; hit rate 2.76%; **461 write errors** |
| Progress at timeout | compiling `js/src/debugger` (log). Linux #2 reached the same `js/src/builtin` point at minute 59 of 104.5 (≈ 56%). macOS also did 2,885 of the ≈ 5,230 compiles Linux needed (≈ 55%). **Estimated cold build ≈ 8.5 h**, which exceeds the 6 h job limit |

## Interpretation at 2026-11-25 (superseded by "Final retries" below)

- **Linux x64:** a free runner can compile and package Firefox in about 1 h 45 m, but only with
  swap: memory peaked at 15.1 GiB RAM + 11.2 GiB swap. That is feasible, but it has no margin.
- **macOS arm64:** a single free job cannot finish a cold build. A staged build is needed,
  with resumable compiler cache handed between jobs. See the workflow corrections.
- **Windows x64:** no data yet.
- No package is downloadable yet. No platform is "supported".

## Artifact upload failure (Linux #2): root cause and fix

Root cause: `actions/upload-artifact` rejects paths with `.`/`..` segments, and the workflow
uploaded `${{ github.workspace }}/../metrics`. The metrics upload failed and the package upload
never ran. **Fix:** every uploaded path is now a canonical `RUNNER_TEMP` path. **Preflight**
([45635212713](https://github.com/ish4ra/Brizo/actions/runs/45635212713),
[45635843712](https://github.com/ish4ra/Brizo/actions/runs/45635843712)): dummy metrics and
packages round-tripped with SHA-256 verification on `ubuntu-latest`, `windows-latest` and
`macos-latest`. A 2 GiB payload uploaded from macOS in **25 s** and downloaded intact.

## Sandbox investigation: resolved methodology flaws, no Firefox defect found

Baseline: **Mozilla's official Firefox 161.0 Linux build** (verified via KEY → signed SHA256SUMS
→ hash `3e9b1e51…25733`), preflight [45637174497](https://github.com/ish4ra/Brizo/actions/runs/45637174497):

| Evidence | Without AppArmor profile | With Ubuntu-style AppArmor userns profile |
| --- | --- | --- |
| Host | `kernel.apparmor_restrict_unprivileged_userns = 1` (Ubuntu default on the runner) | same |
| Firefox's own report (`Troubleshoot.snapshot().sandbox`) | level 6 configured / 6 effective, seccomp-BPF ✓, **`hasUserNamespaces: false`** | level 6/6, seccomp-BPF ✓, **`hasUserNamespaces: true`** |
| Web-content ("tab") processes in seccomp filter mode | **7/7** | **7/7** |
| Web-content processes in their own user namespace | blocked by environment | **7/7** |
| Other children | fork server seccomp 0 (unsandboxed by design: it forks content processes, which sandbox themselves); rdd 2; utility 2 | same |
| about:preferences / about:addons at runtime (Marionette chrome context) | ✅ "Settings" / ✅ "Add-ons Manager" | ✅ / ✅ |

Conclusions:
1. Attempt 2's "9/10 seccomp" counted the **fork server** as a content process. That was a
   classification flaw in the test, not a sandbox failure. The test now classifies processes by type.
2. Attempt 2's "0/10 user namespaces" was **environmental**: Ubuntu's AppArmor restriction
   blocks unprivileged user namespaces for binaries without a profile. Ubuntu's own Firefox package
   ships a profile granting `userns` for this reason. With an equivalent profile, the official
   build shows full namespace isolation. The build workflow now installs that profile before
   testing. **Nothing is disabled or relaxed. The profile enables Firefox's namespace layer.**
3. BiDi refuses privileged `about:` pages by design. They are now tested through Marionette's
   privileged context, with Mozilla's documented `MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1` opt-in
   for the test process only.
4. A user namespace reported as unavailable is recorded as **`blocked-by-environment`**, never as a pass.

## Cache findings

- Actions cache at preflight: **6,601 entries, 4.03 GiB** (limit 10 GiB). The 859 (Linux) and
  461 (macOS) sccache write errors are therefore **not** a size-limit effect. Throttling of many
  small cache writes is the likely cause [A].
- macOS/Windows now use a local-disk sccache directory handed between chained jobs as an
  artifact, which avoids the cache service entirely.

## Final retries (one each, commit `838e02b`, triggered 2026-11-25 14:45 UTC)

All three ran the same Firefox 161.0 source (sha256 `c649de11…296a5a`). Action versions are the
commit SHAs GitHub resolved for these runs (now pinned in the workflows, see below).

### Linux x64 #3: ACCEPTED (CI-verified)

| Metric | Value |
| --- | --- |
| Runner | `ubuntu-latest`, 15.33 GiB RAM, plus a 16 GiB swapfile; job 14:45:10 → 16:17:54 UTC |
| Step times | free disk 98 s · fetch/verify 30 s · configure 160 s · **compile 5166 s** · package 62 s · smoke 10 s |
| Peak RAM / swap | **14.76 GiB / 10.93 GiB**. Memory is still the limiting resource: no margin without swap |
| Disk | peak used 66.0 GiB, minimum free 78.3 GiB |
| sccache (GHA backend) | 84 hits, 5127 misses (2%), 3 errors. The previous run's cache gave almost no benefit |
| Package | `brizo-gecko-experiment-161.0-linux-x86_64.tar.xz`, 89,652,496 B, sha256 `1c00efc7748080225671e32ab8c41e55a10b4dae52fc866f92354f144c010601` |
| Smoke + security (12 checks, 0 failed, 0 blocked, 0 not verified) | launch ✅ · HTTPS ✅ · expired certificate rejected ✅ · tabs ✅ · about:preferences / about:addons at runtime ✅ · sandbox level 6/6 ✅ · **seccomp 7/7** web-content processes ✅ · **user namespaces 7/7** (with the AppArmor userns profile) ✅ |

### macOS arm64 #2: ACCEPTED (CI-verified), with important caveats

| Metric | Value |
| --- | --- |
| Runner | `macos-latest` (image macos-26-arm64 20261117.0516.1). The job reported **14.0 GiB RAM** and a peak 1-minute load of 44.59. The probe and macOS #1 measured **3 CPU / 7.0 GiB** on the same label. **Hardware under `macos-latest` varied between runs; the cause is unverified.** Job 14:45:11 → 15:27:27 UTC |
| Step times | fetch/verify 112 s · configure 84 s · **compile 2214 s (stage 1 finished; stages 2–3 skipped)** · package 23 s · smoke 15 s |
| Peak RAM / swap / disk | 8.85 GiB / 0 GiB / 11.8 GiB (minimum free 81.3 GiB) |
| sccache (corrected) | 5,206 compile requests executed, 0% hits, 0 write errors; cache folder 1.3 GB (sccache counts 935 MiB). Stage 1 finished, so the stage-to-stage cache handoff is **untested** |
| Package | `brizo-gecko-experiment-161.0-macos-arm64.dmg`, 108,874,452 B, sha256 `bf6f2393b52db91015c583c383a79312ceaa262af3b233a033070d7074c17a5b` |
| Signature | ad-hoc, linker-signed (`flags=0x20002(adhoc,linker-signed)`, no TeamIdentifier). `spctl` (corrected; not `codesign`) printed: *"code has no resources but signature indicates they must be present"*. Not Developer ID signed, not notarised |
| Smoke + security (10 checks, 0 failed) | launch (arm64) ✅ · HTTPS ✅ · expired certificate rejected ✅ · tabs ✅ · about:preferences / about:addons ✅ · content sandbox level 3 configured / 3 effective ✅. **The macOS sandbox evidence is Firefox's own report only**; no per-process Seatbelt check was made |

Interpretation: a cold macOS arm64 build **can** finish in one free job **when the runner has
~14 GiB**, but macOS #1 on a 3 CPU / 7 GiB runner timed out at ≈ 55%. A pipeline must not
assume the faster hardware: the staged fallback stays, and its cache handoff must be proven
before it can be relied on.

### Windows x64 #1: compiled and packaged; package collection bug (NOT accepted)

| Metric | Value |
| --- | --- |
| Runner | `windows-latest`, 15.99 GiB RAM; MozillaBuild with the runner's installed VS 2026 / Windows SDK (no repackaged `vs`); job 14:45:11 → 17:25:47 UTC |
| Step times | fetch/verify 180 s · configure 256 s · **compile 8892 s (stage 1 finished)** · package 150 s |
| Peak RAM / swap / disk | 8.99 GiB / 3.9 GiB / 20.4 GiB used (minimum free 129.6 GiB) |
| sccache (corrected) | 951 compile requests executed, 0% hits, 0 write errors; cache folder 916 MB |
| mach package | exit 0; mach printed `Created package: …/dist/firefox-161.0.en-US.win64.zip` and built the NSIS installer |
| Collect step | `ls dist/firefox-*.zip \| head -1` picked a **264,367 B** zip that is not the browser package. Windows #3's `dist-zips` listing identified it as `firefox-161.0.en-US.win64.xpt_artifacts.zip` (264,367 B); the real package `firefox-161.0.en-US.win64.zip` was 141,035,945 B |
| Smoke | `FileNotFoundError` launching `firefox/firefox.exe`, so the security gate **did not run**. Acceptance gate: **NOT accepted** |

**Fix (this change):** the collect step now selects exactly `firefox-${FIREFOX_VERSION}.en-US.win64.zip`,
cross-checks it against mach's `Created package:` line, requires it to be larger than 20 MiB and
to contain `firefox/firefox.exe`, and records every `dist/*.zip` with its size
(`dist-zips.txt`) in the metrics artifact. The smoke step also asserts that `firefox.exe` exists
after unzipping. The logic was tested locally against four simulated `dist/` layouts (correct
package, too small, no `firefox.exe`, missing). (After Windows #3 the same checks moved into
`engine/gecko/win_package.py`, because `unzip` is missing on the new image; see Windows #3.)
Windows re-run #2 did **not** reach this step
(next section); re-run #3 is the first runner test of it.

### Windows x64 #2: compile never started (MSYS2 `timeout` fork failure)

Run [48963693749](https://github.com/ish4ra/Brizo/actions/runs/48963693749), commit `d909535`,
2026-12-12 10:32 → 10:58 UTC (25 m 50 s). All three stages failed identically, and the `result`
job reported `No stage finished compiling Firefox`. Stage 1 log (job 150598524129, Compile step):

```
      0 [main] timeout 1464 child_info_fork::abort: \??\C:\mozilla-build\msys2\usr\bin\msys-iconv-2.dll: Loaded to different address: parent(0xE10000) != child(0xE70000)
timeout: fork system call failed: Resource temporarily unavailable
##[notice]compile took 0 s (exit 125)
```

Stages 2 and 3 (jobs 150601391927, 150603983375) show the same two lines, with different addresses.

| Evidence | Windows #1 (compiled, 8892 s) | Windows #2 (compile never started) |
| --- | --- | --- |
| Runner image | `windows-2025-vs2026` **20261116.315.1** | `windows-2025-vs2026` **20261207.335.1** |
| Hosted Compute Agent | 20261111.635 | 20261207.648 |
| MozillaBuild | 4.2.1, installer sha256 `8EF5B3D2…F1E3D8` | **same** |
| Compile command, `win-mach.sh`, `step.sh`, mozconfig | `timeout 285m engine/gecko/win-mach.sh … build` | **unchanged** (commit `2104272` only changed the Collect step and the action pins) |
| bash fork/exec in MozillaBuild | works | **works** (step.sh `$(date +%s)` and the whole configure step) |

**Root cause:** MozillaBuild's MSYS2 coreutils `timeout` cannot fork on runner image
20261207.335.1 (a Cygwin/MSYS2 fork failure: `msys-iconv-2.dll` mapped at a different address in
the child). The 125 exit code is `timeout`'s own failure code, so `mach build` never ran. The
change is in the runner image, not in this repository. Why the newer image triggers it was not
investigated.

**Fix:** the Windows compile step now uses `engine/gecko/budget.sh 17100` (the same 285 min budget)
instead of `timeout 285m`. `budget.sh` uses only bash's own fork/exec, which works on the new
image. It returns the command's exit code, or 124 when the budget runs out (the same as
`timeout`), and stops the native `mach` process tree with `taskkill /T` via the MSYS
`/proc/<pid>/winpid` link. Tested locally on Linux through `step.sh` (success, exit 3
pass-through, arguments with spaces, budget overrun → 124). Windows #3 then compiled with it (5392 s, exit 0). The `taskkill` path only runs on
Windows and only if the budget runs out (Windows #1 compiled in 148 min of 285), so it is
**untested**. Linux and macOS are unchanged (Linux uses Ubuntu's `timeout`; macOS does not
use `timeout`).

Two further problems that this run exposed (both fixed in Task 004: a stage now reports `done`,
`continue` or `failed`, and only `continue` starts the next one):
- A compile failure that is **not** a budget overrun still chains stages 2 and 3, which repeat
  the same failure (≈ 16 extra runner minutes here, potentially hours for a real compile error).
- The stage jobs show green (✅) because the Compile step uses `continue-on-error`, and the
  acceptance gate only runs when compile succeeded. Only the `result` job shows the failure.

### Windows x64 #3: compiled and packaged; collect step stopped on a missing `unzip` (NOT accepted)

Run [48976165836](https://github.com/ish4ra/Brizo/actions/runs/48976165836), commit `fed0676`, job
150638017552, 2026-12-12 12:49 → 14:27 UTC (1 h 38 m 53 s), image `windows-2025-vs2026` 20261207.335.1.

| Metric | Value |
| --- | --- |
| Step times | fetch/verify 104 s · configure 183 s · **compile 5392 s (exit 0; `budget.sh` worked)** · package 138 s (exit 0) |
| Peak RAM / swap / disk | 10.26 GiB (of 15.99) / 2.75 GiB / 16.5 GiB used (minimum free 203.5 GiB) |
| sccache (corrected) | 951 compile requests executed, 0% hits (the same number as in #1 and #4) |
| dist/*.zip | `firefox-161.0.en-US.win64.xpt_artifacts.zip` 264,367 B and `firefox-161.0.en-US.win64.zip` **141,035,945 B**. mach reported the latter; the exact-name selection chose it correctly |
| Collect step | stopped at `unzip -Z1`: `D:\a\_temp\f8877c8b-….sh: line 15: unzip: command not found`, then `Process completed with exit code 127` |
| Gate | package (collect) failure, smoke skipped, security gate not run: **ACCEPTED False**. The `result` job reported `A stage failed its acceptance gate` |

**Root cause:** the Git Bash on runner image 20261207.335.1 has no `unzip`. Windows #1 (image
20261116.315.1) ran `unzip -q` successfully in its smoke step, so the tool disappeared with the image.

**Audit of every post-package step** (default shell: Git Bash `bash --noprofile --norc -e -o pipefail`;
"proven" = ran without error on image 20261207.335.1 in Windows #2 or #3):

| Step | Commands before this change | Status on the new image | Change |
| --- | --- | --- | --- |
| Stop sccache | `$SCCACHE_PATH`, `du`, `tee`, `grep` | proven | none |
| Collect package | `ls`, `tee`, `sed`, `tail`, `basename`, `stat` (proven); **`unzip`** (missing); `grep`, `cp`, `sha256sum` (not reached) | failed | replaced by `python engine/gecko/win_package.py collect` (stdlib `zipfile`, `hashlib`, `shutil`) |
| Smoke and security test | `mkdir`, **`unzip`** (missing), `test`, `step.sh` (`date`, proven), `python smoke_test.py` | would fail | extraction by `python engine/gecko/win_package.py extract` (requires `firefox/firefox.exe`); `PYTHONIOENCODING=utf-8` so console encoding can never crash the test |
| `smoke_test.py` internals | Popen of `firefox.exe`, BiDi and Marionette over localhost, `zipfile` for `omni.ja`; Linux-only process checks are guarded | never ran on Windows past the launch (Windows #1 crashed at launch) | none; first real Windows run in #4 |
| Classify, Summarise, Upload ×2, Acceptance gate | `python` heredoc, `kill`, `cat`, `write_env.py`, `summarize.py`, `acceptance.py`, upload-artifact | proven (Windows #3) | none |

`win_package.py` was tested locally against simulated `dist/` layouts: valid package with the stray
`xpt_artifacts` zip sorting first (selected correctly, copied, SHA256SUMS verifies, extract finds
`firefox.exe`), package too small, no `firefox.exe`, package missing, mach naming a different zip,
and a corrupt zip. All failure cases exit 1 with a `::error::` line. It has not yet run on Windows
itself; Windows re-run #4 is its first test there.

### Windows x64 #4: ACCEPTED (CI-verified)

Run [48991023569](https://github.com/ish4ra/Brizo/actions/runs/48991023569), commit `ecfdf03`, image
`windows-2025-vs2026` 20261207.335.1, 2026-12-12 15:22:37 → 18:05:36 UTC. Stage 1 job 150685323604
finished the build; stages 2–3 were skipped. The `result` job 150739277949 logged
`stage1 done=true (success)` and `Build finished; see the finishing stage's acceptance gate.`

| Metric | Value |
| --- | --- |
| Step times | fetch/verify 175 s · configure 259 s · **compile 8999 s (exit 0, via `budget.sh`)** · package 142 s · smoke 16 s |
| Peak RAM / swap / disk | 9.23 GiB (of 15.99) / 3.79 GiB / 20.8 GiB used (minimum free 129.2 GiB) |
| sccache (local dir) | 951 compile requests executed, 0.00% hits, 0 write errors; cache dir 917 MB |
| dist/*.zip | `firefox-161.0.en-US.win64.xpt_artifacts.zip` 264,367 B; `firefox-161.0.en-US.win64.zip` 141,035,899 B (mach reported the latter) |
| Collect (`win_package.py`) | `selected firefox-161.0.en-US.win64.zip (141035899 bytes)`; extract: `firefox/firefox.exe present (1140224 bytes)` |
| Package | `brizo-gecko-experiment-161.0-windows-x86_64.zip`, 141,035,899 B, sha256 `d49ac1ffa69b5166b5e14f7321daad5c85683a69c4be571d524f3dc90c622bb5`. Artifact `brizo-gecko-experiment-161.0-windows-x86_64` (no `-DIAGNOSTIC` suffix), id 16631111345, 141,036,341 B, expires 2027-01-11 |
| Signature | none (unsigned owner-only test build; SmartScreen warnings expected) |
| Smoke + security (10 checks, 0 failed, 0 blocked, 0 not verified) | launch (`firefox 161.0`, AMD64) ✅ · HTTPS (`Example Domain`, `https:`) ✅ · expired certificate rejected (`about:certerror … nssBadCert`) ✅ · tabs 1 → 2 → 1 ✅ · about:preferences "Settings" ✅ · about:addons "Add-ons Manager" ✅ · Firefox sandbox report ✅ · **content sandbox level 9 configured / 9 effective** ✅ · Settings UI and Add-ons Manager in the package ✅ |
| Acceptance gate | source, configure, compile, package, smoke, metrics upload, package upload: success · **security gate: pass** · **ACCEPTED: True** |

Limits of this evidence: the Windows sandbox evidence is Firefox's own report (level 9); no
per-process check of Windows sandbox tokens or integrity levels was made. Compile took 8999 s here vs
5392 s in #3 on the same image and configuration; the cause of the variation was not investigated.


### Conditions C1–C4 (from ARCHITECTURE_DECISION_PROPOSAL)

| # | Condition | Status |
| --- | --- | --- |
| C1 | Linux opt build < 5.5 h, peak RAM < 15 GiB, disk fits | **Met in CI** (Linux #3: 1 h 26 m compile; 14.76 GiB RAM, but only with 10.93 GiB swap) |
| C2 | Warm-cache rebuild clearly faster | **Not measured.** The sccache hit rate was 2% on Linux #3. macOS #2 and Windows #1, #3 and #4 started with an empty cache (corrected) |
| C3 | macOS arm64 app launches on `macos-latest` | **Met in CI with a native build** (not the Linux cross-build C3 describes) |
| C4 | Windows x64 build launches on `windows-latest` | **Met in CI with a native build** (Windows #4: ACCEPTED, 10/10 checks, sandbox level 9/9; not a Linux cross-build) |

### Workflow hygiene (this change)

- Third-party actions in the Gecko workflows are pinned to full commit SHAs. Source of each SHA:
  the `Download action repository '…' (SHA:…)` lines in the job logs of runs 45637464100,
  45637464458 and 45637464606, identical across all three. These are exactly the action versions
  that produced the results above. The exact versions were checked later (see Corrections).
- Committed Python bytecode (`engine/gecko/__pycache__/*.pyc`) removed; `__pycache__/` and
  `*.pyc` are now git-ignored.

## Task 004: the first Brizo builds (2026-12-22)

Commit `af75ac3`, Firefox 161.0 with Brizo's patches, branding and defaults. Both builds compiled, were
packaged and started, and both were **refused by the acceptance gate**, for the same single reason.

| | Windows x64 [51132204090](https://github.com/ish4ra/Brizo/actions/runs/51132204090) | macOS arm64 [51132445674](https://github.com/ish4ra/Brizo/actions/runs/51132445674) |
| --- | --- | --- |
| Fetch and verify / configure | 146 s / 216 s | 146 s / 114 s |
| **Compile** (stage 1, exit 0) | **6154 s** (1 h 43 m) | **6258 s** (1 h 44 m) |
| Package / smoke test | 158 s / 45 s | 41 s + 58 s for signing and disk image / 38 s |
| Memory: total, peak, swap | 15.99, 9.51, 2.85 GiB | 7.0, 5.81, 0.83 GiB |
| Compiler cache | 840 requests, 0 hits, 830 misses. 4,570 calls not cacheable | 4,961 requests, 85 hits, 4,854 misses. 268 calls not cacheable |
| Package | `brizo-0.1.0-alpha-gecko161.0-windows-x64.zip`, 136,885,030 B, sha256 `c0cc62894507b7918f7eb62e265070187c3c9c5b9e4394650c52237b4e5dbb22` | `brizo-0.1.0-alpha-gecko161.0-macos-arm64.dmg`, 100,468,666 B, sha256 `feac8e4dd98e618391fa013ab054aa1d05c91e799eb7fcebe67412c87b97a2d0` |
| Signature | none | whole app, ad hoc, valid: 21 programs and libraries, all with the hardened runtime |
| Checks | 19 of 20 passed | 19 of 20 passed |
| Security gate | **pass** (content sandbox level 9) | **pass** (content sandbox level 3) |
| uBlock Origin | version 1.78.0, installed itself and active | the same |
| Acceptance gate | **NOT accepted** | **NOT accepted** |

The macOS build ran on a machine with 7 GiB of memory, like macOS #1, which had not finished within 290
minutes. GitHub had no free macOS machine at first, so this was the second attempt.

### Why the gate refused them

`default_settings`: `toolkit.telemetry.enabled is True, not False`. Nobody had asked for that. Firefox sets
this preference itself at every start, and locks it: on for test versions, and also on for builds that a
Firefox developer makes on their own computer. It recognises those by the update channel, which is
`default` unless a build says otherwise. Mozilla's own Firefox, which stands in for Brizo in rehearsals, has
the channel `release`, so no rehearsal could show it.

**No data was sent.** Firefox only sends telemetry from Mozilla's official builds, the upload setting was off
and locked, and the newer part of the telemetry code is compiled without its upload function. The browser
would have recorded extended measurements in its own memory, though, which is not what Brizo promises.

**Fixed:** `--enable-update-channel=release`. The search for other traces of a developer's build found three
more, also fixed: remote debugging and output to the terminal were on by default, and the File menu had a
"Restart (Developer)" command. The smoke test now checks the channel and the menu as well.

### The compiler cache

sccache listed 4,406 calls on Windows as "multiple input files". Firefox's configure passes the folders of
Visual Studio and the Windows SDK as separate words (`-vctoolsdir <folder>`). sccache 0.21.0 doesn't know
these flags and takes each folder for one more source file. Reproduced on Linux with `clang-cl` 18: separate
words are never cached, joined ones (`-vctoolsdir<folder>`) are, and the machine code is identical. Patch 0005
joins them. Firefox's own configure tests still pass with it, once they are told about the new spelling.

## Task 004: the second Brizo builds, accepted (2026-12-23)

Commit `2bb0db3`, Firefox **161.0.1** with Brizo's patches, branding and defaults. Both builds passed all
**21 of 21** checks and the security gate, and the acceptance gate accepted both.

| | Windows x64 [51199235264](https://github.com/ish4ra/Brizo/actions/runs/51199235264) | macOS arm64 [51199238783](https://github.com/ish4ra/Brizo/actions/runs/51199238783) |
| --- | --- | --- |
| Fetch and verify / prepare / configure | 143 s / 2 s / 216 s | 191 s / 2 s / 138 s |
| **Compile** (stage 1, exit 0) | **6547 s** (1 h 49 m) | **5699 s** (1 h 35 m) |
| Package / smoke test | 147 s / 54 s | 73 s with signing and disk image / 33 s |
| Memory: total, peak, swap | 15.99, 8.98, 3.17 GiB | 7.0, 5.81, 0.81 GiB |
| Compiler cache | 5,246 requests, 72 hits, 5,141 misses. 164 calls not cacheable | 4,961 requests, 2,729 hits (55.3 %), 2,210 misses. 268 calls not cacheable |
| Package | `brizo-0.1.0-alpha-gecko161.0.1-windows-x64.zip`, 136,815,329 B, sha256 `e5238020c881e31ef31501392575ec7a8d486f9f143feffc6bce1acdf06d3048` | `brizo-0.1.0-alpha-gecko161.0.1-macos-arm64.dmg`, 100,463,114 B, sha256 `446166b9b9da62f624284e3c61f89417d2d16601350c8766f11097d9d088e82c` |
| Signature | none | whole app, ad hoc, valid: 21 programs and libraries, all with the hardened runtime |
| Checks | **21 of 21 passed** | **21 of 21 passed** |
| Security gate | **pass** (content sandbox level 9) | **pass** (content sandbox level 3) |
| uBlock Origin | version 1.78.0, installed itself and active | the same |
| Acceptance gate | **ACCEPTED** | **ACCEPTED** |
| Artifact | 17615905832, kept until 2027-01-22 | 17616251320, kept until 2027-01-22 |

The macOS build is the second attempt of its run: GitHub had no free machine for the first one.

- **The fix for the refused builds holds.** `default_settings` and `release_build` passed on both platforms.
- **Patch 0005 works in a real Windows build.** Calls that sccache could not cache fell from 4,570 to 164, and
  "multiple input files" is gone from its list of reasons. This build filled the cache, so the next one is the
  first that can profit from it.
- **macOS got 55 % of its compiles from the cache** of the build before and took 9 minutes less, although it moved
  from Firefox 161.0 to 161.0.1.

### First test on a real computer (M1 Mac)

On 2026-12-23 the owner installed the macOS package on an Apple Silicon M1 Mac and sent screenshots. This is the
first test of any Brizo build on a physical device.

| Seen | |
| --- | --- |
| Installs, and opens after the usual Gatekeeper confirmation. No "damaged" message | works |
| Own profile, separate from Firefox | works |
| Name "Brizo" in the browser | works |
| uBlock Origin installed itself and is active in the toolbar on the first start | works |
| Icon: blue diamond placeholder | **rejected by the owner** |
| Purple to brown bar at the top, orange border of the active tab, lavender focus ring and buttons | **rejected by the owner** |
| Empty bookmarks toolbar with "Import bookmarks…" | **rejected by the owner** |

Not reported yet: the version of macOS and the rest of the [checklist](../OWNER_TEST_CHECKLIST.md). The Windows
package has not been tried on a real PC. So no platform is "supported".

**Where the colours came from.** Not from the wallpaper: on macOS, Firefox only lets the desktop shine through
with its *native* theme, and that is off there by default (`browser.theme.native-theme`), so Brizo's window was
opaque. It is the design of Firefox 161 itself, called "Nova" in the source code (`browser.nova.enabled`). The
built-in dark theme has no colours of its own, it only says "dark". Nova then paints
`linear-gradient(96deg, #3e315f 50 %, #701c07 50 %)` over the bar (`--toolbox-background-gradient`), draws the active
tab with a border from `#b89cff` to `#ff9565` (`--tab-border-color-accent`), and uses the same violet
(`--color-accent-primary`) for the focus ring, the buttons and the new tab page.

## Task 004: updates and the new look, tried without a full build (2026-12-23)

No Brizo build has the new look or the updater yet, because the first one with an updater needs the owner's signing
key. This is what could be tried without it.

### The look

Every file of the interface that Brizo changes (163 files) was put into Mozilla's Firefox 161.0.1 for Linux, to look at it
and to run the smoke test. 18 of its 24 checks passed. The other six cannot pass there: three need the internet, and three
look for a name that is compiled into the program. To see whether a build would contain the same files, Firefox's own build system processed the
prepared source with `mach build faster`, which does everything except compiled code. It ended without an error or a
warning, and **all 163 files were the same, byte for byte**.

Some of Brizo's changes exist only on Windows, and only a full build gets to them. They were tried here with the tools
that such a build uses, so that a slip doesn't end it after two hours:

| Change | Tried with | Result |
| --- | --- | --- |
| Colours and dark mode of the window that Windows shows while Brizo starts (theme and patch 0006) | Clang 19 with the headers of Firefox 161.0.1, only the changed sections | compiles |
| All eight icon files (`.ico`) | `llvm-rc`, the resource compiler | accepted |
| Name, icon and pictures in the uninstaller | Firefox's own scripts and NSIS 3.09 | the program is made |

Whether the icons look right on macOS and Windows can only be seen in a build for those systems.

### The updater

The second stage of a rehearsal now compiles Brizo's own updater, with a signing key that exists for that run only.
`prove_update.py` then offers it five wrong update files and the right one, in the way the browser does.

| Where | Commit | Certificate format | Configure | Compile the updater | Update file | Five wrong files | The right file |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Linux x64, by hand | `56e75cd` | 1 | 32 s | 124 s | 52 files, 106.6 MB | refused | **installed, every file identical** |
| Windows x64, [51403994779](https://github.com/ish4ra/Brizo/actions/runs/51403994779) | `0da2319` | 3 | 251 s | 241 s | 76 files, 103.8 MB | refused | installed, but one old file stayed behind |
| Windows x64, [51410489739](https://github.com/ish4ra/Brizo/actions/runs/51410489739) | `56e75cd` | 3 | 269 s | 183 s | 76 files, 103.8 MB | refused | **installed, every file identical** |
| Windows x64, [51415960129](https://github.com/ish4ra/Brizo/actions/runs/51415960129) | `97a49df` | 1 | 264 s | 197 s | 76 files, 103.8 MB | refused | **installed, every file identical** |
| macOS, Intel Mac, [51425719422](https://github.com/ish4ra/Brizo/actions/runs/51425719422) | `2d77b1b` | 1 | 442 s | 226 s | 109 files, 147.9 MB | refused | **installed, every file identical** |
| macOS arm64, [51425768370](https://github.com/ish4ra/Brizo/actions/runs/51425768370) | `2d77b1b` | 1 | 177 s | 126 s | 109 files, 147.8 MB | refused | **installed, every file identical** |

The five wrong files: without a signature, signed by somebody else, changed after signing (error 19 each), for another
channel (22), and older than the browser (23). After each of them, every file of the browser was still the same.

- **The first try on Windows** found a mistake. Everything was right except one file that stayed behind:
  `tobedeleted/rep…`. Windows cannot delete a program while it runs, so the updater moves its old self into that folder.
  Now every update for Windows begins by clearing the folder. At most one old updater is left, until the next update.
- **Certificates have two formats.** The command for the owner's key was tried with LibreSSL, because macOS has it instead
  of OpenSSL. It works, but the certificate has the old format 1. All of Mozilla's certificates for the updater have
  format 3, and so had the first rehearsals on Windows. Rehearsals now use format 1 everywhere,
  because the owner's key was expected to have it. The owner's `beta.der` (2026-12-25) has format 3 after all, like Mozilla's.
  The updater reads only the public key from either.
- **The first try on a Mac** ([51417804378](https://github.com/ish4ra/Brizo/actions/runs/51417804378), an Intel Mac) did not get as
  far as the updater. The program compiled, but the shortcut that builds only the updater left out the texts of the
  small app around it. A full build makes them: other helpers of the browser come from the same rule, and they were in the accepted
  build. Fixed in `2d77b1b`, after the same error had been reproduced on Linux with the Mac's rules.
- **Both kinds of Mac** then agreed: nothing changed by the wrong files, and the right one installed exactly. The seal of
  the app's signature was still whole afterwards. Packing took long there because the stand-in holds the code for
  both kinds of processor. GitHub's Macs may already have the permission "App Management". The Mac of a person may ask for it.
- **An older release.** On Linux, the right file also turned an older copy of the browser, with such a leftover in it,
  into exactly the new one. The release workflow repeats that with the Beta that people have at that time.
- **In a browser.** On Linux, Help > Check for Updates found, checked and installed an update from a local stand-in
  for GitHub, and a wrongly signed one changed nothing. No browser on macOS or Windows has done that yet.

### GitHub's Macs

GitHub ends a job when it finds no free machine for 15 minutes. On 2026-12-22 and 23, that happened to 23 of 33 jobs
for Apple Silicon. Asking for another version of macOS did not help: a [probe](https://github.com/ish4ra/Brizo/actions/runs/51412834210)
for `macos-latest`, `macos-26` and `macos-15` at the same time got none. An Intel Mac was there
within seconds ([probe](https://github.com/ish4ra/Brizo/actions/runs/51417190686)) or minutes, so a rehearsal can now use `macos-26-intel`.
`try_again.py` repeats jobs that got no machine. Started by hand, it did so with two real
runs ([51410484088](https://github.com/ish4ra/Brizo/actions/runs/51410484088) and [51425768370](https://github.com/ish4ra/Brizo/actions/runs/51425768370)). The second one went on
with stage 2 and did not repeat stage 1. The workflow that will start it, `try-again.yml`, works
only on `main`.
