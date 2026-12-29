# Development State

> Single source of truth for resuming work. Update it at every checkpoint.
> Do not rely on chat history: this file plus `git log` must be enough.
> The **Active state** section is current. Everything under **History** is a
> record of earlier checkpoints and must not be treated as current instructions.

_Last updated: 2026-12-29 · Task 006, second part (Media Grabber without helper programs, Support Brizo, PIN) is complete, and its
pull request waits for the owner_

## Active state

### Task
**Task 006, second part: still Brizo `0.1.0-beta.3`**, asked for by the owner on 2026-12-27, after the merge of PR #9 and
after a test of `0.1.0-beta.2` on the owner's M1 Mac. `0.1.0-beta.3` is not published, so one Beta brings both parts.

Rules for this task: work only on `claude/optimistic-hamilton-vo2kcm` (from `main` `ad9b449`); never push `main`; open a
PR that is ready for review and do not merge it; no release, no tag, and do not start **Brizo Beta release**; never touch
the signing key; owner authorship with no AI co-author trailer (CLAUDE.md §5a). All repairs of PR #9 stay.

| Part | Content | Status |
| --- | --- | --- |
| 1 | Media Grabber: one click and nothing to install. The browser itself loads streams and puts picture and sound together, for signed-in pages as well. Never anything with DRM | **Done** (D-034), and tried with real websites on GitHub's Linux, macOS and Windows machines ([test matrix](../features/media-grabber/README.md#test-matrix)). **YouTube can't be tried from GitHub or from here**: it asks these machines to sign in. So it is the first point of the owner's checklist |
| 2 | Support Brizo: a new design, and "Star Brizo on GitHub" | **Done** (D-036) |
| 3 | A PIN for a profile, off by default | **Done** (D-035, [PIN_LOCK.md](PIN_LOCK.md)). On a Mac, full screen, several desktops and **Quit** have rules of their own, and the first versions got them wrong. All of that is repaired, and GitHub's Mac has confirmed it: only the lock window could be seen, every window came back as it was, and Brizo ended with Cmd+Q, with the menu and in the Dock |
| 4 | Documents, all checks, screenshots, PR, report. Then stop | **Done.** [Pull request 10](https://github.com/ish4ra/Brizo/pull/10) is open and ready for review. The owner merges it. The scripts that tried real websites and looked at macOS were temporary. They are in the history of the branch: `.github/try-sites/`, `.github/try-lock/` |

### Verification levels
**CI-verified** = automated checks passed on a GitHub-hosted runner.
**A profile of `0.1.0-beta.2`**, opened by the new version on 2026-12-29 (both put together with `compose.sh`, on Linux):
bookmarks, tabs, the place of the Media Grabber's button and its switch were as before, and all new parts worked in it.
**Physical-device tests so far: 4, partial, all on the owner's M1 Mac.** 2026-12-23: a test build. 2026-12-25:
`0.1.0-beta.1` from the Releases page; it installs and runs, and the owner likes the dark ocean-blue look. 2026-12-26:
the update inside the browser to `0.1.0-beta.2`, with the two faults of Task 006. 2026-12-27: its Media Grabber did not work
properly and asked for other programs, and Support Brizo looked ugly. The rest of the [checklist](OWNER_TEST_CHECKLIST.md) is open. Windows PC: not tested. No platform is supported.

### Repository
| Item | State |
| --- | --- |
| `main` | `ad9b449` (PR #9 merged 2026-12-27). Never push to it |
| Task branch | `claude/optimistic-hamilton-vo2kcm` |
| Releases | [`v0.1.0-beta.2`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.2) from `b2d8f4c` and [`v0.1.0-beta.1`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.1) from `f8b6f3a`, both pre-releases |
| Branch `updates` | The small files that installed browsers read. Only the release workflow writes to it |
| Leftover branch | `claude/intelligent-cray-kmwonn` has only temporary tests of Task 005: how macOS draws the icon, the first browser checks, and the Media Grabber with real streams. Nothing from it is needed, and the owner may delete it |
| Merged and finished branches (kept, do not delete) | `claude/great-gates-umqsa8` (PR #1), `claude/task-002-engine-feasibility` (PR #2), `claude/task-003-gecko-build` (PR #3), `claude/task-003-hero-correction` (PR #4), `claude/task-003-preview-links` (PR #5), `claude/task-003-theme-controls` (PR #6), `claude/task-004-brizo-build-v0` (PR #7), `claude/task-005-brizo-beta-2` (PR #8), `claude/peaceful-brahmagupta-o508l6` (PR #9) |

### Upstream version
Builds use the Firefox **161.0.1** source (sha256 `6b87d451…947967`). On 2026-12-22 Mozilla's signature on the
list of hashes, the hash of the archive and the pinned value in `engine/gecko/VERSION` were checked against
each other. Every build repeats that. These builds lack the security fixes of Firefox 162, so they are for
testing only.

**Follow-up: Firefox 162.** Its hash is verified as well (162.0.2: `179f6e20…fd33e9`), and Brizo's patches,
branding and settings fit without a change (checked before Task 005). It needs the macOS SDK 27.2, though. GitHub's
`macos-latest` has nothing newer than Xcode 26.6 (SDK 26.5):
[probe of 2026-12-22](https://github.com/ish4ra/Brizo/actions/runs/51133482645). Start `runner-probe.yml` to look
again. Then set `engine/gecko/VERSION`, run `features/crx-bridge/update_gecko_api.py`, rehearse and build.

### Continuation steps (exact)
1. The owner merges [pull request 10](https://github.com/ish4ra/Brizo/pull/10). If its **Browser check** got no free Mac, use **Re-run failed jobs**. If something has to change
   before that: on `claude/optimistic-hamilton-vo2kcm`, as the owner identity (CLAUDE.md §5a). `engine/gecko/compose.sh`
   shows every change in a running browser.
2. After the merge the owner starts **Actions › Brizo Beta release › Run workflow** on `main`, with `rehearsal` switched
   **off**. It builds, signs, tries the update over `0.1.0-beta.2`, asks the updated browser whether an update is left,
   and publishes. Until it has finished, merge nothing that changes `.github/workflows/`: GitHub would refuse to publish.
3. Then the owner updates the M1 Mac with **Help › Check for Updates** and goes through the
   [checklist](OWNER_TEST_CHECKLIST.md), YouTube first. Record the results here and in the README (the rows *Releases*,
   *Tests on real computers*, *Signed updates*, *Media Grabber* and *PIN lock*).

### Branding (current)
- The README hero is the owner-selected **V2 sailing hero** (D-015), a permanent owner decision. Only
  `assets/readme/hero-{light,dark}.svg` and their static PNGs may contain the mark; `validate.mjs`
  whitelists exactly those files and pins the boat's geometry and colours. Everything else (master,
  exports, icons, reference) stays private in the git-ignored `branding-private/`.
- Official tagline: **Fast · Private · Lightweight · Open** (D-022).
- App icons and the logo inside the browser are the sailboat (D-024), from `0.1.0-beta.2` on without the dark plate
  (D-028). Builds draw them from the hero; nothing generated is committed.
- Provenance and trademark are **unresolved** (BRAND_PROVENANCE, D-014). Nothing is cleared.
- No manual appearance controls (D-019); exactly one automatic, theme-aware hero banner.
- Private review pages: v1 brand https://claude.ai/artifact/DV8wzGrqYP72w57aH4X7Yr ·
  hero https://claude.ai/artifact/YKYxLma6FJ5WpT6x1ucn75. Packages `brizo-brand-review-v1.zip`,
  `brizo-hero-review-v2.zip`, `brizo-hero-review-v3-public-motif.zip` were delivered in the Claude
  conversations; the owner keeps copies. To rebuild the private exports, restore
  `source/brizo-mark.svg` into `branding-private/source/`. The public hero can be rebuilt without it
  (`npm run build:hero`).

### Open blockers
1. Physical-device tests: only the owner's M1 Mac, and only a part of the checklist. Windows is open.
2. Name: "BRIZO" Class 9 registration reported (USPTO serial 98131038, not yet verified in TSDR). D-023 asks for this
   check before a public release. The owner has published the first Beta; a result of the check is not recorded here.
   Logo provenance unknown.
3. macOS runners: the hardware of `macos-latest` varies, and GitHub often has no free machine, which ends a job
   after 15 minutes: about 7 of 10 Mac jobs on 2026-12-22 and 23. GitHub names "capacity constraints". `try-again.yml`
   repeats such jobs by itself: on 2026-12-25 twice for the rehearsal of the first Beta and once for its release. For
   other runs, **Re-run failed jobs** does it. An Intel Mac was there within minutes each time, so a rehearsal can use
   one (`runner`: `macos-26-intel`). If the shortage lasts, Intel Macs could also compile for Apple Silicon; only the
   tests need the right Mac. Not tried.
   Handing the compiler cache from stage to stage worked in rehearsals, but no real build has needed it yet: all
   of them finished in the first stage.
4. Sandbox limits: Actions artifact downloads (`*.blob.core.windows.net`) are not reachable from Claude's
   sandbox; job logs and annotations are. `archive.mozilla.org` is reachable since 2026-12-22 (allowed by the
   owner), so new Firefox hashes can be verified there.

### Owner decisions pending
**Now:** the merge of [pull request 10](https://github.com/ish4ra/Brizo/pull/10), and then the release of `0.1.0-beta.3` · whether to stop the loop of
`0.1.0-beta.2` before that, with one changed number on the branch `updates` (`beta/macos-arm64.xml`: `buildID`
`20261226075707` instead of `20261226081554`) · **Sponsorships** in the repository's
settings, for GitHub's Sponsor button · the name check (D-023).
Later: whether HLS `AES-128` with a key that anybody can load stays allowed in the Media Grabber · an API key for Google
Safe Browsing · trademark and provenance actions · whether to rewrite history to remove the historical Claude contributor
entry (not recommended, needs explicit approval).

## History (archived checkpoints — not current instructions)

### Task 006, first part (complete; PR #9 merged into `main` as `ad9b449` on 2026-12-27)
The text below is the state of that part before the merge.

**Task 006: Brizo `0.1.0-beta.3`**, asked for by the owner on 2026-12-26 after the first update inside the browser
(`0.1.0-beta.1` to `0.1.0-beta.2`) on the owner's M1 Mac. The update worked. The notice about an organization and the
stars are gone, and the Media Grabber and Support Brizo are there. Two faults were left.

Rules for this task: work only on `claude/peaceful-brahmagupta-o508l6` (from `main` `b2d8f4c`); never push `main`; open a
PR that is ready for review and do not merge it; no release, no tag, and do not start **Brizo Beta release**; never touch
the signing key; owner authorship with no AI co-author trailer (CLAUDE.md §5a).

| Part | Content | Status |
| --- | --- | --- |
| 1 | `0.1.0-beta.2` wants itself again after every restart (macOS) | **Repaired** (D-032). The programs and `application.ini` had different build numbers. Seen with the published files: on GitHub's Mac the published `0.1.0-beta.2` wants its own manifest, on Windows it doesn't (run [51933428018](https://github.com/ish4ra/Brizo/actions/runs/51933428018)). Open: a real build of `0.1.0-beta.3` |
| 2 | The Dock keeps the dark box of `0.1.0-beta.1` after the update | **Repaired** (D-033), and tried with the published Betas on GitHub's Macs with macOS 26.7.3 and 15.8.3 (runs [51934143306](https://github.com/ish4ra/Brizo/actions/runs/51934143306), [51934552982](https://github.com/ish4ra/Brizo/actions/runs/51934552982), [51935675667](https://github.com/ish4ra/Brizo/actions/runs/51935675667) and [51936321279](https://github.com/ish4ra/Brizo/actions/runs/51936321279); the scripts were temporary and are in the history of the branch, `engine/gecko/mac-icon/`). They show the same fault, and it is gone when the new code of patch 0009 runs inside the published `0.1.0-beta.2`. `dock_check.py` now looks at the Dock before a Beta is published. Open: the patch compiled into a real build. While Brizo is closed, macOS 26 still draws its light plate |
| 3 | Version `0.1.0-beta.3`, documents, all checks, PR, report. Then stop | **Done.** [Pull request 9](https://github.com/ish4ra/Brizo/pull/9) is open and ready for review. The owner merges it |

### Task 005 (complete; PR #8 merged into `main` as `b2d8f4c` on 2026-12-26)
The owner released [`v0.1.0-beta.2`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.2) on the same day (run
[51917399426](https://github.com/ish4ra/Brizo/actions/runs/51917399426)). The text below is the state of that task before
the merge.

**Task 005: Brizo `0.1.0-beta.2`**, asked for by the owner on 2026-12-25 after `0.1.0-beta.1` was published and
installed on the owner's M1 Mac.

Rules for this task: work only on `claude/task-005-brizo-beta-2` (from `main` `f8b6f3a`); never push `main`; open a
PR and do not merge it; no release, no tag, and do not start **Brizo Beta release**; never touch the signing key; owner
authorship with no AI co-author trailer (CLAUDE.md §5a).

| Part | Content | Status |
| --- | --- | --- |
| 1 | App icon: only the sailboat, transparent, no plate | **Done** (D-028). macOS 26 and newer put any icon that does not fill Apple's rounded square on a grey plate of their own. Patch 0009 removes it while Brizo runs. Its code was tried in a small app on GitHub's Mac with macOS 26.7.3 (run [51835770135](https://github.com/ish4ra/Brizo/actions/runs/51835770135); the second job there, for macOS 27, never got a machine): only the boat in the Dock, also under a progress bar. While Brizo is closed, the plate stays; only a paid Apple certificate could change that. Still open: the patch in a real build, and macOS 27 |
| 2 | No sparkle symbols (AI symbols) in the browser, the README or the artwork | **Done** (D-028). Seen in a composed browser. README and artwork never had any |
| 3 | No "managed by your organization" notice, with all privacy settings and uBlock Origin kept | **Done** (D-027). No notice, policies inactive, every setting has its value. uBlock Origin installs itself from the real addons.mozilla.org: seen on GitHub's Linux, macOS and Windows (part 8). A profile of `0.1.0-beta.1` keeps its bookmarks and its uBlock Origin, and gets all settings |
| 4 | Support Brizo (Patreon, Ko-fi, GitHub Sponsors): Settings, `.github/FUNDING.yml`, README | **Done**, seen in dark and light. GitHub shows its Sponsor button when the file is on `main` and the owner has ticked **Sponsorships** in the repository's settings |
| 5 | Media Grabber in the browser: toolbar button, panel, connection to `features/media-grabber/` | **Done** (D-029), and tried in a composed browser on Linux with real aria2, FFmpeg and yt-dlp: a video, a sound, HLS, DASH, a page through yt-dlp, pause, cancel, a second try, a private window, a proxy, missing programs, DRM in playlists and through the browser's decryption interface. Then on GitHub's Linux, macOS and Windows with the programs that the command from Settings installs, on real websites and with 26 public test streams: [test matrix](../features/media-grabber/README.md#test-matrix). That showed three faults, all repaired: packed playlists (gzip and others) counted as damaged, FFmpeg from winget was not found, and newer versions of FFmpeg refused sound without a container. Still open: large video websites such as YouTube |
| 6 | Chrome extension bridge in the browser: report, suggestion of the Firefox edition, conversion | **Done** (D-030), and tried in a composed browser on Linux. Mozilla's live list answers on GitHub's Linux, macOS and Windows. 308 real packages from npm and Ubuntu made the report fairer; eight of them ran after the conversion ([what was tested](../features/crx-bridge/README.md#what-was-tested)). Still open: packages from the Chrome Web Store itself, and a real Chrome profile |
| 7 | Version `0.1.0-beta.2`, and a safe update from `0.1.0-beta.1` | **Done.** The release would have stopped after 3 hours, because `mac_package.sh` did not accept the published `0.1.0-beta.1`: fixed and tested. The rehearsals now also update the published Beta (`prove_update.py --rehearsal`). Windows [51869524339](https://github.com/ish4ra/Brizo/actions/runs/51869524339): **passed**. The freshly compiled updater refused five wrong files, and made exactly the new app out of the published `0.1.0-beta.1`. The rehearsal lends the older app the new updater, because its key is a throwaway. So the updaters inside the two published files were read as well (2026-12-26): their version number, channel and certificate fit, and they will accept `0.1.0-beta.2`. macOS [51869522321](https://github.com/ish4ra/Brizo/actions/runs/51869522321): **passed** with the same results on Apple Silicon (at the second attempt; the first got no Mac), and the seal of the app's signature stayed whole |
| 8 | Tests, smoke test, gate, and a way to try the whole overlay in a real Firefox without a compile | **Done** (D-031). `engine/gecko/compose.sh` puts a running Brizo together without a compile, and the smoke test runs against it (`--composed`). `feature_checks.py` tries the icon, the signs without stars, the Support page, the Media Grabber and the page for Chrome extensions in the running browser, and the gate requires all of them. They fail on `0.1.0-beta.1`, as they should. The new workflow `browser-check.yml` does all of this for every pull request that changes the browser. It was tried on a temporary branch and **accepted** Brizo on Linux ([51867318498](https://github.com/ish4ra/Brizo/actions/runs/51867318498), where the other two jobs still failed) and on macOS and Windows ([51869670585](https://github.com/ish4ra/Brizo/actions/runs/51869670585)). Not covered, because it is compiled: the user agent and the patches of compiled code |
| 9 | README, roadmap, changelog, decisions, checklist and all other documents up to date | **Done** |
| 10 | All checks, push, `Validate`, PR, report. Then stop | **Done.** [Pull request 8](https://github.com/ish4ra/Brizo/pull/8) is open and ready for review. The owner merges it |

### Task 004 (complete; PR #7 merged into `main` as `f8b6f3a` on 2026-12-25)
The first Beta followed on the same day. The rehearsal [51767218545](https://github.com/ish4ra/Brizo/actions/runs/51767218545)
passed at the third try (no free Mac before), and [51797449273](https://github.com/ish4ra/Brizo/actions/runs/51797449273)
built, signed, tried and published [`v0.1.0-beta.1`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.1) as a
pre-release for macOS arm64 and Windows x64. It took 3 hours and 19 minutes, 25 minutes of them waiting for a Mac.
The text below is the state of that task before the merge.

**Task 004: Brizo v0.1 Alpha**, authorized by the owner on 2026-12-22 after PR #3 was merged. Goal: a
Brizo-branded, privacy-first, dark-first Gecko build pipeline, plus standalone, CI-tested cores for
Phase 5 (Chrome `.crx` Compatibility Bridge) and Phase 6 (Media Grabber).

Rules for this task: work only on `claude/task-004-brizo-build-v0` (from `main` `c2a3a39`); never push
`main`; open a **draft** PR and do not merge it; no release or tag; owner authorship with no AI co-author
trailer (CLAUDE.md §5a); build **macOS arm64 and Windows x64 only** (not Linux yet).

| Part | Content | Status |
| --- | --- | --- |
| 1 | MPL-2.0 licence, notices, tagline, D-020 to D-023, docs sync | **Done** |
| 2 | `brand.json`, branding overlay, placeholder icons, patch pipeline, privacy and dark-first defaults | **Done** (the first builds with it are part 6) |
| 3 | Dynamic package names, macOS signing and sccache fixes, extended smoke gate, workflow triggers | **Done.** Rehearsals passed: [Windows 51085270116](https://github.com/ish4ra/Brizo/actions/runs/51085270116) and [macOS 51131693499](https://github.com/ish4ra/Brizo/actions/runs/51131693499) (an earlier one had found that the disk image broke the app's signature) |
| 4 | `features/crx-bridge/` | **Done**: package check, manifest converter, report, AMO lookup hook, command line, tests, [README](../features/crx-bridge/README.md). Not connected to the browser |
| 5 | `features/media-grabber/` | **Done**: stream list per tab, DRM check, manifests, queue, program runner, native messaging host, tests, [README](../features/media-grabber/README.md). Tried by hand with the real aria2, FFmpeg and yt-dlp on Linux. Not connected to the browser |
| 6 | CI wiring, local verification, draft PR, macOS + Windows builds started | **Done**, draft [PR #7](https://github.com/ish4ra/Brizo/pull/7). First builds (`af75ac3`): [Windows x64 51132204090](https://github.com/ish4ra/Brizo/actions/runs/51132204090) and [macOS arm64 51132445674](https://github.com/ish4ra/Brizo/actions/runs/51132445674) compiled in under 2 hours each and passed 19 of 20 checks. **The gate refused both**: Firefox recorded extended telemetry in memory (nothing was sent). Cause, fix and numbers: [GECKO_BUILD_EXPERIMENT](research/GECKO_BUILD_EXPERIMENT.md#task-004-the-first-brizo-builds-2026-12-22) |
| 6b | Second builds: release channel, developer settings off, working compiler cache on Windows, Firefox 161.0.1 | **Done.** Commit `2bb0db3`: [macOS arm64 51199238783](https://github.com/ish4ra/Brizo/actions/runs/51199238783) and [Windows x64 51199235264](https://github.com/ish4ra/Brizo/actions/runs/51199235264) were **ACCEPTED**, 21 of 21 checks each. Numbers: [GECKO_BUILD_EXPERIMENT](research/GECKO_BUILD_EXPERIMENT.md#task-004-the-second-brizo-builds-accepted-2026-12-23) |
| 7 | Changes the owner asked for after testing on an M1 Mac (2026-12-23) | **Finished**, see below. No Brizo build has them yet |

#### Part 7: what the owner asked for on 2026-12-23

The owner installed the macOS build on an M1 Mac. It starts, has its own profile, says "Brizo", and uBlock Origin
installs itself. The owner rejected the icon, the colours and the empty bookmarks toolbar, and wants updates inside
the browser instead of downloads from GitHub Actions.

| Step | Content | Status |
| --- | --- | --- |
| 7.1 | Record the build results and the M1 test | Done |
| 7.2 | Real sailboat logo in every icon and on every page (D-024) | **Done in the overlay** |
| 7.3 | Brizo Dark (default) and Brizo Light in the ocean-blue palette; no empty bookmarks toolbar | **Done in the overlay** (D-025, `engine/gecko/theme/`, `brizo_theme.py`, patch 0006). Seen in a real Firefox 161.0.1 with Brizo's files on Linux; not yet built. Cause: the "Nova" colours of Firefox 161, [details](research/GECKO_BUILD_EXPERIMENT.md#first-test-on-a-real-computer-m1-mac) |
| 7.4 | In-app "Check for Updates" with signed updates for macOS arm64 and Windows x64; `beta` and `stable` strictly apart; never Mozilla's servers | **Done in the overlay**, not yet built. Update files and signatures (`mar.py`, `updates.py`), the overlay for a channel build, the checks in the smoke test and the gate, `prove_update.py` |
| 7.5 | GitHub workflow for Beta pre-releases. No release or tag without the owner's go | **Written, passes its offline tests.** `gecko-release-beta.yml`, `publish_update.py`, and `try-again.yml` for missing Macs. GitHub can run them only from `main`, so they have never run |
| 7.6 | Look at the result in a real Firefox 161.0.1 with Brizo's files; test the updater with throwaway keys | **Done.** In a browser with Brizo's files on Linux, Help > Check for Updates found, checked and installed an update from a local stand-in for GitHub, and a wrongly signed one changed nothing. **Brizo's own updater**, compiled from the overlay, refused five wrong files and installed the right one exactly: on Linux by hand, on Windows in [51410489739](https://github.com/ish4ra/Brizo/actions/runs/51410489739) and [51415960129](https://github.com/ish4ra/Brizo/actions/runs/51415960129), on an Apple Silicon Mac ([51425768370](https://github.com/ish4ra/Brizo/actions/runs/51425768370)) and an Intel Mac ([51425719422](https://github.com/ish4ra/Brizo/actions/runs/51425719422)). The rehearsals found two mistakes, both fixed: on Windows the old program file stayed behind ([51403994779](https://github.com/ish4ra/Brizo/actions/runs/51403994779), fixed in `56e75cd`), and on a Mac the shortcut that builds only the updater was incomplete ([51417804378](https://github.com/ish4ra/Brizo/actions/runs/51417804378), fixed in `2d77b1b`). [Table](research/GECKO_BUILD_EXPERIMENT.md#task-004-updates-and-the-new-look-tried-without-a-full-build-2026-12-23). Not tried yet: a complete Brizo build with the updater, and an update of a Brizo that somebody uses |

Rules for this part: no private key in Git, logs or artifacts. If the updater needs a key from the owner first, stop
before starting any build and write down the exact steps.

#### Steps that were left before the merge (all done except the checklist)
Part 7 needs the owner now. **No new build was started, and nothing is released.**
1. **Done 2026-12-25:** the owner made the signing key. `engine/gecko/update/beta.der` was checked (RSA-4096, SHA-384, no
   private key in it), and a Beta setup of the real Firefox 161.0.1 source contains it for both platforms. The owner
   reports that the GitHub Environment `beta` (only `main`) holds `BRIZO_MAR_SIGNING_KEY`. Claude's sandbox cannot see
   that. The job `ready` of the first rehearsal checks that the secret and the certificate belong together.
2. Owner: review and merge PR #7. Merging starts no build and publishes nothing.
3. Owner: name check and decision (D-023) before step 4 runs with the switch off, because a Beta on a public
   repository is a public release. A rehearsal publishes nothing and does not need it.
4. On `main`: Actions > **Brizo Beta release**, first with the switch `rehearsal` on (about half an hour if GitHub
   has a free Mac). If it is green and the owner agrees, once more with the switch off. That takes hours: `main`
   cannot use the compiler cache of this branch, so its first build starts without one.
5. Owner: install that Beta by hand once, and go through the [checklist](OWNER_TEST_CHECKLIST.md). The older
   test builds have no updater.
6. The second Beta is the first real update: raise `version` in `engine/gecko/brand.json`, merge, start the release
   again, and do section 6 of the checklist.

To continue the work: `git fetch origin && git checkout claude/task-004-brizo-build-v0 && git pull`. Commit as the
owner identity (CLAUDE.md §5a) and push after every step. Open work that needs no decision: Firefox 162 (above).

The packages of the second builds can be downloaded until 2027-01-22. Don't give out those of the first builds:
they have developer settings.

### Task 003 (complete; PR #3 merged into `main` as `c2a3a39` on 2026-12-22)
Gecko build experiment on `claude/task-003-gecko-build`: unbranded Firefox 161.0 built from verified
source on free runners. All three platforms were ACCEPTED in CI. The owner decisions finalized on
2026-12-12 are now D-020 to D-023, plus the permanent sailboat decision recorded under D-015.

#### Build experiment status (Firefox 161.0, tag `FIREFOX_161_0_RELEASE`)
Details and evidence: `docs/research/GECKO_BUILD_EXPERIMENT.md`.
**Verification levels:** CI-verified = automated checks passed on a GitHub-hosted runner.
**Physical-device tests so far: 0.** No platform is supported.
| Platform | Run | Verified result |
| --- | --- | --- |
| Linux x64 #1 | [45580332174](https://github.com/ish4ra/Brizo/actions/runs/45580332174) | Runner lost ~18 min into compile; cause not proven (memory suspected) |
| Linux x64 #2 | [45584240076](https://github.com/ish4ra/Brizo/actions/runs/45584240076) | Compiled and packaged; no artifacts (upload path bug); sandbox "failures" were test-method flaws |
| macOS arm64 #1 | [45581403273](https://github.com/ish4ra/Brizo/actions/runs/45581403273) | Compile timed out (≈ 55% on a 3 CPU / 7 GiB runner) |
| **Linux x64 #3** | [45637464100](https://github.com/ish4ra/Brizo/actions/runs/45637464100) | **ACCEPTED (CI-verified).** Compile 5166 s; 14.76 GiB RAM + 10.93 GiB swap; 12/12 checks incl. seccomp 7/7, userns 7/7. Package 89,652,496 B, sha256 `1c00efc7…010601`, artifact 15040497576 (expires 2026-12-25) |
| **macOS arm64 #2** | [45637464458](https://github.com/ish4ra/Brizo/actions/runs/45637464458) | **ACCEPTED (CI-verified).** Finished in stage 1, compile 2214 s, but the runner reported **14.0 GiB** (vs 7 GiB on #1: hardware varies). sccache 5,206 requests, 0% hits (corrected 2026-12-22; stage handoff untested). Only linker-signed; Gatekeeper warning. Sandbox = Firefox's own report (level 3). DMG 108,874,452 B, sha256 `bf6f2393…17a5b`, artifact 15036668411 (expires 2026-12-25) |
| **Windows x64 #1** | [45637464606](https://github.com/ish4ra/Brizo/actions/runs/45637464606) | **NOT accepted.** Compile 8892 s and mach package succeeded; the collect step picked a 264 KB zip, so the smoke test found no `firefox.exe` and the security gate did not run. **Fixed in this task** |
| **Windows x64 #2** | [48963693749](https://github.com/ish4ra/Brizo/actions/runs/48963693749) | **Failed before compiling** (commit `d909535`, 25 m 50 s). All 3 stages: MozillaBuild's MSYS2 `timeout` could not fork on the new runner image 20261207.335.1 (`msys-iconv-2.dll: Loaded to different address`), exit 125, so `mach build` never ran. The collect fix was not reached. **Fixed:** `engine/gecko/budget.sh` replaces `timeout` |
| **Windows x64 #3** | [48976165836](https://github.com/ish4ra/Brizo/actions/runs/48976165836) | **NOT accepted** (commit `fed0676`, 1 h 38 m 53 s). `budget.sh` worked: compile 5392 s exit 0, package 138 s exit 0, real package 141,035,945 B selected correctly. Then the Collect step stopped: `unzip: command not found` (exit 127; Git Bash on image 20261207.335.1 has no `unzip`). Smoke skipped, security gate not run. **Fixed:** `engine/gecko/win_package.py` (Python stdlib) |
| **Windows x64 #4** | [48991023569](https://github.com/ish4ra/Brizo/actions/runs/48991023569) | **ACCEPTED (CI-verified)** (commit `ecfdf03`, 2 h 42 m 58 s). Stage 1 finished: compile 8999 s, package 142 s, smoke 16 s; 10/10 checks incl. content sandbox level 9/9; security gate pass. Package 141,035,899 B, sha256 `d49ac1ff…c622bb5`, artifact 16631111345 (expires 2027-01-11) |

#### Step A work (2026-12-12)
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

#### Windows re-runs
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
- Follow-ups found by #2 (fixed in Task 004): a non-budget compile failure still chained stages 2–3; stage
  jobs showed green because Compile uses `continue-on-error` (only the `result` job showed failure).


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
