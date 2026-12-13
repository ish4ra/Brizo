# Development State

> Single source of truth for resuming work. Update it at every checkpoint.
> Do not rely on chat history: this file plus `git log` must be enough.
> The **Active state** section is current. Everything under **History** is a
> record of earlier checkpoints and must not be treated as current instructions.

_Last updated: 2026-12-13 · Task 003 close-out (Step A) complete: all three platforms ACCEPTED in CI (Linux #3, macOS #2, Windows #4); PR #3 ready for owner review_

## Active state

### Task
**Task 003 close-out (Step A): complete; awaiting owner merge** on `claude/task-003-gecko-build` / PR
[ish4ra/Brizo#3](https://github.com/ish4ra/Brizo/pull/3). Scope, approved by the owner on 2026-12-12:
record the final retry results, fix the Windows package-collection bug, pin Gecko workflow actions
by commit SHA, remove committed Python bytecode, and re-run **Windows only**.
**Do not merge PR #3** (separate owner approval needed). **Do not start Step B** (Brizo-branded build v0)
until the owner says so.

### Owner decisions finalized 2026-12-12 (formal DECISIONS.md entries are part of Step B)
1. **Engine:** Gecko tracking Firefox Release, native per-platform builds on free GitHub-hosted
   runners. Roadmap direction for Step B: Firefox WebExtensions natively (MV2 + MV3, uBlock Origin);
   Phase 5 best-effort Chrome `.crx` compatibility bridge with honest limits; Phase 6 built-in
   non-DRM media grabber (yt-dlp + FFmpeg + aria2).
2. **PR #3:** close out on the existing branch (this task). Merge is a separate approval.
3. **Licence:** MPL-2.0 (`LICENSE` file and D-021 in Step B; nothing applied yet).
4. **Name:** "Brizo" for owner-only test builds, centralised in one config value (Step B). USPTO
   TSDR serial 98131038 must be verified before any public release.
5. **Sailboat motif: permanent owner decision.** D-015 stands permanently: the README hero
   artwork stays and the sailboat remains the branding direction. This does **not** resolve
   provenance or trademark (BRAND_PROVENANCE); experimental app bundles still follow CLAUDE.md §4
   (no logo-derived files outside the D-015 whitelist).
6. **Testing scope:** ad-hoc-signed macOS and unsigned Windows owner-only test builds accepted.
7. **Tagline:** `Fast · Private · Lightweight · Open` (middle dots), applied in Step B.

### Repository
| Item | State |
| --- | --- |
| `main` | `d36c6d9` (PRs #1, #2, #4, #5, #6 merged). Untouched by Task 003 |
| Experiment branch | `claude/task-003-gecko-build`, draft PR [ish4ra/Brizo#3](https://github.com/ish4ra/Brizo/pull/3), mergeable. **Do not merge without separate owner approval** |
| Merged and finished branches (kept, do not delete) | `claude/great-gates-umqsa8` (PR #1), `claude/task-002-engine-feasibility` (PR #2), `claude/task-003-hero-correction` (PR #4), `claude/task-003-preview-links` (PR #5), `claude/task-003-theme-controls` (PR #6) |

### Build experiment status (Firefox 161.0, tag `FIREFOX_161_0_RELEASE`)
Details and evidence: `docs/research/GECKO_BUILD_EXPERIMENT.md`.
**Verification levels:** CI-verified = automated checks passed on a GitHub-hosted runner.
**Physical-device tests so far: 0.** No platform is supported.
| Platform | Run | Verified result |
| --- | --- | --- |
| Linux x64 #1 | [45580332174](https://github.com/ish4ra/Brizo/actions/runs/45580332174) | Runner lost ~18 min into compile; cause not proven (memory suspected) |
| Linux x64 #2 | [45584240076](https://github.com/ish4ra/Brizo/actions/runs/45584240076) | Compiled and packaged; no artifacts (upload path bug); sandbox "failures" were test-method flaws |
| macOS arm64 #1 | [45581403273](https://github.com/ish4ra/Brizo/actions/runs/45581403273) | Compile timed out (≈ 55% on a 3 CPU / 7 GiB runner) |
| **Linux x64 #3** | [45637464100](https://github.com/ish4ra/Brizo/actions/runs/45637464100) | **ACCEPTED (CI-verified).** Compile 5166 s; 14.76 GiB RAM + 10.93 GiB swap; 12/12 checks incl. seccomp 7/7, userns 7/7. Package 89,652,496 B, sha256 `1c00efc7…010601`, artifact 15040497576 (expires 2026-12-25) |
| **macOS arm64 #2** | [45637464458](https://github.com/ish4ra/Brizo/actions/runs/45637464458) | **ACCEPTED (CI-verified).** Finished in stage 1, compile 2214 s, but the runner reported **14.0 GiB** (vs 7 GiB on #1: hardware varies). sccache 0 requests (stage handoff untested). Ad-hoc signed; `codesign` warning. Sandbox = Firefox's own report (level 3). DMG 108,874,452 B, sha256 `bf6f2393…17a5b`, artifact 15036668411 (expires 2026-12-25) |
| **Windows x64 #1** | [45637464606](https://github.com/ish4ra/Brizo/actions/runs/45637464606) | **NOT accepted.** Compile 8892 s and mach package succeeded; the collect step picked a 264 KB zip, so the smoke test found no `firefox.exe` and the security gate did not run. **Fixed in this task** |
| **Windows x64 #2** | [48963693749](https://github.com/ish4ra/Brizo/actions/runs/48963693749) | **Failed before compiling** (commit `d909535`, 25 m 50 s). All 3 stages: MozillaBuild's MSYS2 `timeout` could not fork on the new runner image 20261207.335.1 (`msys-iconv-2.dll: Loaded to different address`), exit 125, so `mach build` never ran. The collect fix was not reached. **Fixed:** `engine/gecko/budget.sh` replaces `timeout` |
| **Windows x64 #3** | [48976165836](https://github.com/ish4ra/Brizo/actions/runs/48976165836) | **NOT accepted** (commit `fed0676`, 1 h 38 m 53 s). `budget.sh` worked: compile 5392 s exit 0, package 138 s exit 0, real package 141,035,945 B selected correctly. Then the Collect step stopped: `unzip: command not found` (exit 127; Git Bash on image 20261207.335.1 has no `unzip`). Smoke skipped, security gate not run. **Fixed:** `engine/gecko/win_package.py` (Python stdlib) |
| **Windows x64 #4** | [48991023569](https://github.com/ish4ra/Brizo/actions/runs/48991023569) | **ACCEPTED (CI-verified)** (commit `ecfdf03`, 2 h 42 m 58 s). Stage 1 finished: compile 8999 s, package 142 s, smoke 16 s; 10/10 checks incl. content sandbox level 9/9; security gate pass. Package 141,035,899 B, sha256 `d49ac1ff…c622bb5`, artifact 16631111345 (expires 2027-01-11) |

### Step A work (2026-12-12)
- Windows collect step: exact package name, mach cross-check, > 20 MiB, `firefox/firefox.exe`
  required, `dist-zips.txt` diagnostic; tested locally on four simulated layouts.
- Gecko workflows: actions pinned to the commit SHAs GitHub resolved in runs 45637464100/458/606
  (patch-version tags not cross-checkable from this session; see GECKO_BUILD_EXPERIMENT).
- `engine/gecko/__pycache__/*.pyc` untracked; `__pycache__/` and `*.pyc` git-ignored.
- Windows #2 fix: `engine/gecko/budget.sh` (bash-only time budget, exit 124 on overrun, `taskkill /T`
  of the native tree) replaces MSYS2 `timeout` in the Windows compile step; tested locally via `step.sh`.
- Windows #3 fix: `engine/gecko/win_package.py` (Python stdlib `zipfile`/`hashlib`/`shutil`) replaces the
  Git Bash `unzip`/`grep`/`cp`/`sha256sum` commands in Collect and Smoke; tested locally on six layouts.
- Gecko builds start only via `engine/gecko/triggers/<platform>.txt` pushes on this branch (or
  `workflow_dispatch`), so these commits start no Linux or macOS build.

### Windows re-runs
Each is triggered by appending a line to `engine/gecko/triggers/windows.txt` (Windows workflow only).
- **#2** [48963693749](https://github.com/ish4ra/Brizo/actions/runs/48963693749) (commit `d909535`): the pinned
  action SHAs resolved, but the compile never started (MSYS2 `timeout` fork failure on runner image
  20261207.335.1; evidence and root cause in GECKO_BUILD_EXPERIMENT.md "Windows x64 #2").
- **#3** [48976165836](https://github.com/ish4ra/Brizo/actions/runs/48976165836) (commit `fed0676`, stage 1 job 150638017552,
  started 2026-12-12 12:49 UTC): compiled and packaged, then `unzip: command not found` in Collect (see
  GECKO_BUILD_EXPERIMENT.md "Windows x64 #3" for the audit of every post-package step).
- **#4** [48991023569](https://github.com/ish4ra/Brizo/actions/runs/48991023569) (commit `ecfdf03`, stage 1 job 150685323604,
  15:22 → 18:05 UTC): **ACCEPTED in CI.** Result job 150739277949: `stage1 done=true (success)`, stages 2–3
  skipped, `Build finished`. Details in GECKO_BUILD_EXPERIMENT.md "Windows x64 #4".
- Follow-ups found by #2 (not fixed): a non-budget compile failure still chains stages 2–3; stage
  jobs show green because Compile uses `continue-on-error` (only the `result` job shows failure).

### Continuation steps (exact)
1. `git fetch origin && git checkout claude/task-003-gecko-build && git pull`.
2. Step A is complete: Linux #3, macOS #2 and Windows #4 are ACCEPTED in CI, and PR #3 is
   marked ready for review. **Wait for the owner to merge PR #3.** Do not merge it yourself.
3. After the merge, Step B starts on a new branch `claude/task-004-brizo-build-v0` from the
   updated `main`, only when the owner says so.
4. The accepted test packages expire: Linux and macOS on 2026-12-25, Windows on 2027-01-11.
   Owner physical-device testing must download them before then (or they are rebuilt in Step B).
5. Open items before Step B: sccache unused on macOS/Windows (stage handoff untested); C2 (warm
   rebuild) unmeasured; Firefox 161.0 is probably superseded by a newer release (verify).
6. Commit as the owner identity per CLAUDE.md §5a (no AI co-author trailer).

### Branding (current, supersedes older notes below)
- Public README hero = owner-selected **V2 sailing hero** (D-015), **confirmed permanent by the
  owner on 2026-12-12**. Only `assets/readme/hero-{light,dark}.svg` and their static PNGs may
  contain the mark; `validate.mjs` whitelists exactly those files. Everything else (master,
  exports, icons, reference) stays private in git-ignored `branding-private/`.
- Provenance and trademark are **unresolved** (BRAND_PROVENANCE, D-014). Nothing is cleared.
- No manual appearance controls (D-019 removed the D-018 icon links); the hero is automatic
  and theme-aware. Exactly one hero banner is shown on the page.
- Private review pages: v1 brand https://claude.ai/artifact/DV8wzGrqYP72w57aH4X7Yr ·
  hero https://claude.ai/artifact/YKYxLma6FJ5WpT6x1ucn75. Packages `brizo-brand-review-v1.zip`,
  `brizo-hero-review-v2.zip`, `brizo-hero-review-v3-public-motif.zip` were delivered in the Claude
  conversations; the owner keeps copies. To rebuild, restore `source/brizo-mark.svg` into
  `branding-private/source/`.

### Open blockers
1. ~~Windows x64 launch unverified~~ Resolved in CI by Windows #4 (2026-12-12). No platform is device-verified.
2. macOS staged fallback unproven (sccache not used); `macos-latest` hardware varies.
3. No physical-device test on any platform.
4. Logo provenance unknown; "BRIZO" Class 9 registration reported (unverified at USPTO).
5. Sandbox limits: Actions artifact downloads (`*.blob.core.windows.net`) and the action
   repositories' APIs are not reachable from Claude's sandbox; job logs and annotations are.

### Owner decisions pending
Merge PR #3 (ready for review; all three platforms ACCEPTED in CI) · start Step B · trademark and provenance actions ·
whether to rewrite history to remove the historical Claude contributor entry (not recommended,
needs explicit approval).

## History (archived checkpoints — not current instructions)

### Task 003 timeline
- Started from PR #1 `9f6c21f`, PR #2 `e9e29db`, `main` `b68262a`.
- PR #1 merged → `main` `eae736c`. PR #2 retargeted, `main` merged in (`66ffefd`), merged → `5d020fc`.
- Bounded provenance check: no metadata or authorship record (ICC "Google Inc. 2016" only).
  Reported BRIZO Class 9 registration by Delta Faucet Co. (aggregator sources).
- Temporary sloop motif published (`e809bd7`, D-013), then **rejected by the owner**. Superseded by D-015.
- V2 hero published with a `<details>` light/dark preview (PR #4 → `e6cb200`, D-015/D-016). The
  `<details>` showed three banners when expanded, was **rejected by the owner**, and was
  replaced by the icon links (PR #5, D-018).
- Attribution policy D-017 (CLAUDE.md §5a). Historical commits authored as
  `Claude <noreply@anthropic.com>` remain. They are not rewritten without owner approval.

### Task 002 (complete)
Feasibility research and runner probe merged via PR #2: `docs/research/`, `research/probe/`.
Verdict at that time: CONDITIONAL GO on Gecko, pending measured builds (this task).

### Task 001 (complete)
Foundation merged via PR #1: CLAUDE.md, docs, brand tooling `scripts/brand/`, validator and CI,
source-independent README artwork, private logo master and 100 private exports.
Original branch: `claude/great-gates-umqsa8`. Older rule "logo assets may never be public"
is now narrowed by D-015 (hero files only).
