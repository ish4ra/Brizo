# Brizo's Gecko build

This directory turns Mozilla's official Firefox source into **Brizo**. No Firefox source is
stored here: every build downloads it, verifies it, and applies Brizo's changes to it.

It began as the Task 003 experiment, which built unmodified Firefox 161.0 on free
GitHub-hosted runners ([results](../../docs/research/GECKO_BUILD_EXPERIMENT.md)).
**No Brizo build has been tested on a device yet.** Which ones passed in CI is recorded in
[DEVELOPMENT_STATE](../../docs/DEVELOPMENT_STATE.md). Builds are for the owner's own testing. They
are not releases.

## Names and versions: two files

| File | Holds |
| --- | --- |
| [`brand.json`](brand.json) | App, vendor, binary, profile and bundle names, and Brizo's own version |
| [`VERSION`](VERSION) | The Firefox Release that is built, and Mozilla's SHA-256 of its source |

[`brand.py`](brand.py) reads both and derives every other name (`brizo.exe`, `Brizo.app`, package
names, profile folders). Renaming the browser means editing `brand.json` only. It refuses
Mozilla's own names. The user agent deliberately keeps saying `Firefox/<version>`, so that
websites work and Brizo users don't stand out.

## What Brizo changes in Firefox

`prepare-source.sh <source> <platform>` runs on every platform after unpacking and before
configure. Every step stops the build if Firefox changed something it relies on.

| Step | What it does |
| --- | --- |
| [`apply-patches.sh`](apply-patches.sh) | Applies the files listed in [`patches/series`](patches/series), described below. An empty list is fine; a patch that doesn't apply completely stops the build |
| [`apply-branding.py`](apply-branding.py) | Copies Firefox's `unofficial` branding to `browser/branding/brizo`, puts Brizo's texts ([`branding/brizo/`](branding/brizo)) on top, makes a few exact text replacements in build files, and adds the defaults below. It also runs the next three |
| [`generate_icons.py`](generate_icons.py) | Draws the sailboat in every icon format Firefox needs, from the paths in the published hero (D-024). Python only, no image library. The boat's hash is checked first |
| [`brizo_pictures.py`](brizo_pictures.py) | Puts the sailboat in place of Firefox's logo and fox on the browser's own pages, and turns purple and orange pictures blue |
| [`brizo_theme.py`](brizo_theme.py) | Gives Firefox's colour tokens Brizo's values from [`theme/`](theme) (D-025) |
| `mozconfig.common` + `mozconfig.<platform>` | Build options. Mozilla's updater and crash reporter are not built. The update channel is `release`; see below |

| Patch | Why |
| --- | --- |
| [0001](patches/0001-default-to-strict-tracking-protection.patch) | Strict tracking protection as a default that people can still change |
| [0002](patches/0002-windows-installer-sends-no-telemetry.patch) | Firefox's Windows installer and uninstaller would report to Mozilla. (Brizo publishes only the zip package so far) |
| [0003](patches/0003-macos-test-signing-without-debugging-rights.patch) | Without an Apple certificate, Firefox signs macOS builds for developers: other programs may debug them and load code into them. Brizo's test builds don't allow that |
| [0004](patches/0004-no-developer-restart-command.patch) | Every build that Mozilla did not make itself gets a "Restart (Developer)" command, with a shortcut that restarts the browser without a question |
| [0005](patches/0005-windows-compiler-flags-for-the-cache.patch) | On Windows the compiler cache did not understand Firefox's compiler flags, so almost nothing was cached |

**A build of your own is not a Firefox release.** Without further options Firefox takes it for the
private build of a Firefox developer: it records extended telemetry in memory (locked, so no policy or
default value can change that), tries out unfinished features, and allows remote debugging. Rehearsals
can't show this, because Mozilla's own Firefox stands in for Brizo there. The first two real builds did, and
the acceptance gate refused them. Since then Brizo sets the `release` channel, switches the developer
settings off, and the smoke test looks for both. `MOZILLA_OFFICIAL`, Mozilla's own switch, stays unset: it
would also turn on what belongs to Mozilla, such as sending telemetry.

Brizo keeps its data apart from Firefox: `~/Library/Application Support/Brizo` (macOS),
`%APPDATA%\Brizo\Brizo` (Windows), `~/.config/brizo/brizo` (Linux).

## Default settings

| Setting | Where | Can the user change it? |
| --- | --- | --- |
| Telemetry off | [`policies.json`](policies/policies.json), [`brizo-defaults.js`](prefs/brizo-defaults.js), `release` channel | No (locked) |
| Mozilla's updater, studies and remote experiments off | `policies.json`, `brizo-defaults.js` | No |
| Sponsored content, stories, account, VPN and other promotions off; no welcome tour | both | Yes |
| Enhanced Tracking Protection **Strict** | [patch 0001](patches/0001-default-to-strict-tracking-protection.patch). Firefox ignores a plain default value for this, and a policy would lock it | Yes |
| Global Privacy Control | `brizo-defaults.js` | Yes |
| Remote debugging and other developer settings off, as in a downloaded Firefox | `brizo-defaults.js` | Yes |
| Background tabs are unloaded when memory runs low | `brizo-defaults.js` | Yes |
| Dark browser interface | `brizo-defaults.js` (Gecko's built-in dark theme) | Yes |
| **uBlock Origin**, Mozilla-signed, from addons.mozilla.org | `policies.json` (`normal_installed`) | Can be switched off, not removed |

uBlock Origin is downloaded in the background on first launch. Without a network connection the
browser starts normally and tries again at the next start. It doesn't run in private windows until the user
allows that, as with any add-on.

**Security is not negotiable here.** The sandbox, site isolation, certificate checks and add-on
signature checks stay as Firefox ships them. `tests/test_defaults.py` fails if a default or
policy touches them.

### Known gaps

- Settings shows "Your browser is being managed by your organization", because Firefox says that
  whenever a policy file is active.
- Google Safe Browsing (phishing and malware warnings) needs an API key of Brizo's own. Without
  one, those lists are not loaded. Tracker blocking doesn't depend on it.
- Firefox's fox mascot still appears in some less common places.
- Telemetry is off, but Firefox still talks to servers that its functions depend on. A first start
  asks for these names (measured on Linux without an internet connection, so later requests are
  missing here): `firefox.settings.services.mozilla.com` (tracker lists, revoked certificates, add-on
  blocklist), `addons.mozilla.org` and `services.addons.mozilla.org` (uBlock Origin, add-on details),
  `firefox-portal-detection.com` (Wi-Fi login pages), `push.services.mozilla.com` (website
  notifications), `location.services.mozilla.com` (country, for the list of search engines),
  `aus5.mozilla.org`, `ciscobinary.openh264.org` and `update.googleapis.com` (video plug-ins; the
  first of the three is told Brizo's name and version and the operating system), and
  `support.mozilla.org`.

## Source acquisition (no upstream code is committed here)

`fetch-source.sh` downloads `firefox-<v>.source.tar.xz` from
`archive.mozilla.org` and verifies it in a chain:
1. import `KEY` (Mozilla's release signing key published next to the release),
2. `gpg --verify SHA256SUMS.asc SHA256SUMS`,
3. compare the signed hash with the one pinned in `VERSION`,
4. compare the tarball's SHA-256 with it.

It stops on any mismatch. The tarball (0.77 GiB) is unpacked inside the
runner only. Only Brizo's own files are in git.

## Toolchains

`--enable-bootstrap` lets Firefox's own configure download the **exact
toolchains upstream CI uses** (clang, Rust, cbindgen, nasm, node, Linux sysroot)
from Mozilla's artefact service, pinned by the source tree. Platform SDKs:

| Platform | SDK source | Why |
| --- | --- | --- |
| Linux x64 | Bootstrapped sysroot | Upstream default |
| macOS arm64 | **Xcode 26.6 on the GitHub `macos-latest` runner** (Apple hardware), passed via `--with-macos-sdk` | Firefox 161 requires SDK ≥ 26.5, Firefox 162 already 27.2. Without the flag, bootstrap would download a Mozilla-repackaged Apple SDK, which we avoid for licence reasons. `macos-15-intel` only has Xcode ≤ 26.3 |
| Windows x64 | **Visual Studio + Windows SDK installed on `windows-latest`**, via `VC_PATH` / `WINDOWSSDKDIR` | Without them, configure bootstraps Mozilla's repackaged `vs` bundle (`build/moz.configure/windows-toolchain.configure`) |

Windows additionally uses Mozilla's official **MozillaBuild** environment from
`ftp.mozilla.org`. We have no signed hash for it, so the workflow pins the one that our own
earlier runs recorded, and stops if the file is a different one.

## Build configuration

`mozconfig.common` holds what all platforms share: Brizo's branding, `--enable-bootstrap`,
`--disable-updater`, `--disable-crashreporter`, `--disable-tests`. `mozconfig.<platform>` adds
the target and the compiler cache. Everything else is upstream default (optimised,
non-debug). **No security feature is disabled.** `--disable-tests` only skips test-only
binaries. Mozilla's official branding is never used, as its trademark policy requires for
third-party builds.

**Not here yet:** PGO/LTO, an update channel with its own signing key, crash reports, and
signed packages.

## Starting a build

Builds start **by hand only**: Actions → "Brizo build (macOS arm64)", "(Windows x64)" or
"(Linux x64)" → Run workflow, or through the API:

```bash
gh api -X POST repos/ish4ra/Brizo/actions/workflows/gecko-build-macos.yml/dispatches -f ref=<branch>
```

No commit, pull request or merge starts one. `tests/test_workflows.py` fails if that changes.

**Rehearsal.** The macOS and Windows workflows have a `rehearsal` switch. It runs every step except
the compile, on the real runners: source, patches, configure, the hand-over of the compiler cache
from stage 1 to stage 2, packaging, signing, all checks and the acceptance gate. Mozilla's own
verified Firefox stands in for the compiled Brizo ([`stand-in.sh`](stand-in.sh)), so the result says
nothing about Brizo itself, and the package is never uploaded. Use it after changing a workflow or
script, before spending hours on a real build.

## Runners (all standard, free for public repositories)

| Platform | Runner | Measured capacity |
| --- | --- | --- |
| Linux x64 | `ubuntu-latest` | 4 vCPU, 15.6 GiB, ~116 GiB free after cleanup |
| macOS arm64 | `macos-latest` | 3 CPU (M1) and 7 GiB in some runs, 14 GiB in another; ~96 GiB free |
| Windows x64 | `windows-latest` | 4 vCPU, 16 GiB, D: ~220 GiB free |

GitHub ends a job after 6 hours, so jobs are capped at 355 minutes and compiles at 285 (Linux: 300).
That leaves time to save the cache, or to package, test and upload.

## Workflow layout

| Workflow | Shape |
| --- | --- |
| `gecko-build-linux.yml` | One job with 16 GiB of swap |
| `gecko-build-macos.yml` → `gecko-stage-macos.yml` | Up to **3 jobs in a row**. Each repeats verified source and configure, takes over the compiler cache, and compiles until the time budget ([`budget.sh`](budget.sh)) is used up. The job that finishes packages, signs, tests and uploads |
| `gecko-build-windows.yml` → `gecko-stage-windows.yml` | The same with MozillaBuild. Two tools are avoided because they failed on a runner image: MSYS2's `timeout` (Windows #2) and Git Bash's `unzip` (Windows #3) |
| `gecko-preflight.yml` | No Brizo and no compile: artifact round-trip, sandbox baseline with Mozilla's Firefox, cache inventory |

A stage ends as `done`, `continue` (only when the time budget ran out) or `failed`
([`compile-state.sh`](compile-state.sh)). A real compile error stops the build at once and turns the
job red; it does not start another stage.

## Packaging and signing

All names come from `brand.json`. The published files are called
`brizo-<version>-gecko<firefox version>-<platform>`, each with a `SHA256SUMS.txt`.

- **macOS** ([`mac_package.sh`](mac_package.sh)): `mach package` leaves an app in which only the single
  programs carry the linker's signature. macOS then says "code has no resources but signature
  indicates they must be present", and calls a downloaded copy damaged. So the whole app is signed
  with Firefox's own `mach macos-sign`, with Apple's hardened runtime, before it goes on the disk
  image. The script then checks that the signature is valid, that it covers `policies.json`, and that
  every program and library has the hardened runtime. Brizo has no Apple certificate, so the
  signature is "ad hoc": macOS still asks before the first start. The disk image is a plain copy of
  the app: `hdiutil makehybrid`, which Firefox's own packaging uses on a Mac, attached Finder
  information to the programs, and with that the signature of a copied app was no longer valid. The
  smoke test therefore uses the app from the finished disk image, after another check of its signature.
- **Windows** ([`win_package.py`](win_package.py)): takes exactly the zip that `mach package` reports,
  and checks what is in it. Not signed.
- **Linux**: the `.tar.xz` from `mach package`. Not signed.

## What is checked before a build is accepted

[`smoke_test.py`](smoke_test.py) starts the packaged browser three times: under automation, the way a
user starts it, and once more to read what it says about itself. [`acceptance.py`](acceptance.py)
then **fails the job** unless every stage succeeded and every required check is present and passed.
A check that never ran counts as failed.

| Group | Required checks |
| --- | --- |
| Security | Expired certificate rejected, content sandbox level, site isolation, add-on signatures enforced; on Linux also seccomp and user namespaces per process |
| Function | Launch, HTTPS page, tabs, Settings and Add-ons at runtime and in the package, Firefox's own sandbox report |
| Identity | Name and vendor are Brizo, files in the package carry its names, the profile is in Brizo's folder and Firefox's is untouched, the user agent is an ordinary Firefox, the build follows the release channel and has no developer commands |
| Defaults | Every policy is active (telemetry and Mozilla's updater off), every default setting has its value, `policies.json` is the one in this directory |

Whether uBlock Origin installs itself is checked too, but may end as "not verified" when
addons.mozilla.org cannot be reached. A package whose security checks did not all pass is uploaded
only under the name `…-DIAGNOSTIC-security-unverified`.

## Cache strategy

- **Linux:** [sccache](https://github.com/mozilla/sccache) stores every compiled file in GitHub's cache
  service. Measured: hundreds of write errors per build and at most 26% hits.
- **macOS and Windows:** sccache writes to a local folder. Stages hand it on as an artifact. When a
  build ends, finished or not, the folder is saved in GitHub's cache, and the next build starts from
  it. Until Task 004 it was thrown away after a finished build, so every build started cold.
- **Versions:** on Linux and macOS, Firefox's configure fetches the sccache that belongs to this Firefox
  version (0.18.0 for Firefox 161). On Windows it is told to use a pinned 0.21.0. The statistics are read
  with the same program, because 0.21.0 doesn't understand the server of 0.18.0.
- Preprocessor ("direct") mode is off. It is faster, but it trusts an earlier build's list of header
  files, and with a local cache it
  [can return a wrong object file](https://github.com/mozilla/sccache/issues/2863).
- **Folder names:** sccache compares full file names. The source is therefore unpacked into a folder called
  `firefox`, without the version, so that the cache is still useful after a Firefox update.
- **Limits:** GitHub removes caches that nobody used for 7 days, keeps 10 GB per repository, and doesn't
  show a branch's cache to `main`. The first build after a merge therefore starts cold.
- **Windows:** until patch 0005, sccache gave up on 4,406 of about 5,400 compiles ("multiple input files").
  Firefox writes three flags and their values as separate words, and sccache took the values for
  source files. A test with sccache 0.21.0 and `clang-cl` on Linux: 0 of 2 equal compiles cached before; after
  the patch the second one comes from the cache, with identical machine code. No Windows build has shown
  the gain yet.

## Reproducibility

- Pinned: Firefox version and source hash, toolchains (by the Firefox source), Python 3.12, sccache,
  MozillaBuild, every GitHub action by commit. The runner image is recorded per run.
- Not bit-for-bit reproducible yet: runner images change weekly, and timestamps are embedded.
  Mozilla has reproducible-build work for Linux that Brizo could adopt later.

## Maintenance implications

- Every Firefox release (about 4-weekly) and dot release means: verify Mozilla's signed hash,
  update `VERSION`, run `features/crx-bridge/update_gecko_api.py` on the new source, run all
  platforms, smoke test. If Firefox changed a file that Brizo edits,
  `prepare-source.sh` stops and names it.
- Security releases need a fast cold or warm build. See the measured sustainability
  assessment in the results doc.

## Files

| File | Purpose |
| --- | --- |
| `brand.json`, `VERSION`, `brand.py` | Names and versions (see above) |
| `fetch-source.sh`, `fetch-official-binary.sh` | Download and verify Mozilla's source, or Mozilla's Firefox as a stand-in |
| `prepare-source.sh`, `apply-patches.sh`, `apply-branding.py`, `generate_icons.py`, `brizo_pictures.py`, `brizo_theme.py` | Turn the source into Brizo |
| `mac_package.sh`, `win_package.py` | Sign, pack and check the package |
| `smoke_test.py`, `acceptance.py`, `install-apparmor-profile.sh`, `host-sandbox-facts.sh` | Test the package and decide |
| `stand-in.sh` | Rehearsal |
| `step.sh`, `budget.sh`, `compile-state.sh`, `win-mach.sh` | Time each step, stop a compile at its time budget, tell how it ended, run mach inside MozillaBuild |
| `monitor.sh` / `monitor.py`, `write_env.py`, `summarize.py` | Memory, disk and load during the build; results and job summary |
| `tests/` | Offline tests, run on every push: `python3 -B -m unittest discover -s engine/gecko/tests` |
