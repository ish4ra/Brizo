# Brizo's Gecko build

This directory turns Mozilla's official Firefox source into **Brizo**. No Firefox source is
stored here: every build downloads it, verifies it, and applies Brizo's changes to it.

It began as the Task 003 experiment, which built unmodified Firefox 161.0 on free
GitHub-hosted runners ([results](../../docs/research/GECKO_BUILD_EXPERIMENT.md)).
Which builds passed in CI, and what was tried on a real computer, is recorded in
[DEVELOPMENT_STATE](../../docs/DEVELOPMENT_STATE.md). The Betas since
2026-12-25 are on the [Releases page](https://github.com/ish4ra/Brizo/releases), for testing. There is no stable
release.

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

`prepare-source.sh <source> <platform> [<channel>]` runs on every platform after unpacking and
before configure. Every step stops the build if Firefox changed something it relies on. With a
channel (`beta` or `stable`), the browser [updates itself](#updates). Without one it is a **test
build** that has no updater.

| Step | What it does |
| --- | --- |
| [`apply-patches.sh`](apply-patches.sh) | Applies the files listed in [`patches/series`](patches/series), described below. An empty list is fine; a patch that doesn't apply completely stops the build |
| [`apply-branding.py`](apply-branding.py) | Copies Firefox's `unofficial` branding to `browser/branding/brizo`, puts Brizo's texts ([`branding/brizo/`](branding/brizo)) on top, makes a few exact text replacements in build files, and adds the defaults below. It also runs the next three |
| [`additions/`](additions) | Brizo's own parts of the browser: the Media Grabber (D-029, D-034), the PIN lock (D-035), the page for Chrome extensions (D-030), the pages "Media Grabber" and "Support Brizo" in Settings (D-036), and the installation of uBlock Origin. They become the component `browser/components/additions` of the browser |
| [`generate_icons.py`](generate_icons.py) | Draws the sailboat in every icon format Firefox needs, from the paths in the published hero (D-024, D-028). Python only, no image library. The boat's hash is checked first |
| [`brizo_pictures.py`](brizo_pictures.py) | Puts the sailboat in place of Firefox's logo and fox on the browser's own pages, and turns purple and orange pictures blue |
| [`brizo_theme.py`](brizo_theme.py) | Gives Firefox's colour tokens Brizo's values from [`theme/`](theme) (D-025) |
| `mozconfig.common` + `mozconfig.<platform>` + `mozconfig.updates` or `mozconfig.no-updates` | Build options. The crash reporter is not built, and the updater only for a channel. Firefox's own channel is always `release`; see below |

| Patch | Why |
| --- | --- |
| [0001](patches/0001-default-to-strict-tracking-protection.patch) | Strict tracking protection as a default that people can still change |
| [0002](patches/0002-windows-installer-sends-no-telemetry.patch) | Firefox's Windows installer and uninstaller would report to Mozilla. (Brizo publishes only the zip package so far) |
| [0003](patches/0003-macos-test-signing-without-debugging-rights.patch) | Without an Apple certificate, Firefox signs macOS builds for developers: other programs may debug them and load code into them. Brizo's test builds don't allow that |
| [0004](patches/0004-no-developer-restart-command.patch) | Every build that Mozilla did not make itself gets a "Restart (Developer)" command, with a shortcut that restarts the browser without a question |
| [0005](patches/0005-windows-compiler-flags-for-the-cache.patch) | On Windows the compiler cache did not understand Firefox's compiler flags, so almost nothing was cached |
| [0006](patches/0006-start-new-profiles-in-dark-mode.patch) | A new profile starts with Brizo Dark, as if somebody had pressed "Dark" on the Themes page |
| [0007](patches/0007-do-not-switch-on-firefox-suggest-by-country.patch) | In many countries Firefox switches on suggestions of Mozilla's servers and partners in the address bar. In Brizo they stay off until the user wants them |
| [0008](patches/0008-leave-out-features-without-a-policy.patch) | Leaves out Firefox Labs, Mozilla's default bookmarks, the commands for feedback to Mozilla, and the tips in the address bar |
| [0009](patches/0009-show-only-the-boat-in-the-dock.patch) | While Brizo runs, the Dock shows only the sailboat, without the plate that macOS 26 puts behind every icon that isn't a full square (D-028). After an update with a new icon, the Dock gets a fresh tile: it would keep the old picture for ever (D-033) |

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

Nearly all of them are plain default values in [`brizo-defaults.js`](prefs/brizo-defaults.js). **There is no
`policies.json`:** that file is made for the administrator of an organization, and as soon as it exists, Firefox tells
every user "Your browser is being managed by your organization". `0.1.0-beta.1` had one (D-027). Policies that a real
organization sets still work, and Firefox still says so.

| Setting | Where | Can the user change it? |
| --- | --- | --- |
| Telemetry off | `brizo-defaults.js`, `release` channel | No (locked) |
| Studies and remote experiments off | `brizo-defaults.js` | No (locked) |
| No updater in a test build | `mozconfig.no-updates` | No |
| Mozilla's update server is never asked, not even for built-in add-ons and video plug-ins | `brizo-defaults.js` | Only for the video plug-ins |
| Sponsored content, stories, weather, account, VPN and other promotions off; no welcome tour | `brizo-defaults.js` | Yes (Mozilla's VPN is locked off) |
| No messages, tours or offers of Mozilla inside the browser | `brizo-defaults.js` | Yes |
| No suggestions of Mozilla's servers and partners in the address bar | `brizo-defaults.js`, patch 0007 | Yes |
| No automatic DNS over HTTPS with a provider chosen by country; no access to serial ports for websites | `brizo-defaults.js` | Yes |
| Enhanced Tracking Protection **Strict** | [patch 0001](patches/0001-default-to-strict-tracking-protection.patch). Firefox ignores a plain default value for this, and a policy would lock it | Yes |
| Global Privacy Control | `brizo-defaults.js` | Yes |
| Remote debugging and other developer settings off, as in a downloaded Firefox | `brizo-defaults.js` | Yes |
| Background tabs are unloaded when memory runs low | `brizo-defaults.js` | Yes |
| Brizo Dark (D-025); no empty bookmarks toolbar | [`theme/`](theme), `brizo-defaults.js`, patch 0006 | Yes |
| **uBlock Origin**, Mozilla-signed, from addons.mozilla.org | [`DefaultExtensions.sys.mjs`](additions/DefaultExtensions.sys.mjs) | Yes: switch off or remove |

uBlock Origin is downloaded in the background on first launch, once for every profile. Without a network connection
the browser starts normally and tries again after 1, 5, 15 and 60 minutes, and at the next start. Whoever removes it
doesn't get it back. It doesn't run in private windows until the user allows that, as with any add-on.

**Security is not negotiable here.** The sandbox, site isolation, certificate checks and add-on
signature checks stay as Firefox ships them. `tests/test_defaults.py` fails if a default touches them.

### Known gaps

- "Get help" and "Learn more" links open Mozilla's help pages, which are about Firefox.
- Google Safe Browsing (phishing and malware warnings) needs an API key of Brizo's own. Without
  one, those lists are not loaded. Tracker blocking doesn't depend on it.
- Telemetry is off, but Firefox still talks to servers that its functions depend on. A first start
  asks for these names (measured on Linux without an internet connection, so later requests are
  missing here): `firefox.settings.services.mozilla.com` (tracker lists, revoked certificates, add-on
  blocklist), `addons.mozilla.org` and `services.addons.mozilla.org` (uBlock Origin, add-on details),
  `firefox-portal-detection.com` (Wi-Fi login pages), `push.services.mozilla.com` (website
  notifications), `location.services.mozilla.com` (country, for the list of search engines),
  `ciscobinary.openh264.org` and `update.googleapis.com` (video plug-ins), and `support.mozilla.org`.
  A browser with a channel also asks `github.com` for [updates](#updates).

## Updates

Firefox's own updater, with Brizo's keys, channels and address (D-026). Only for macOS arm64 and Windows
x64, and only in a build for a channel:

| | `beta` | `stable` |
| --- | --- | --- |
| Version in `brand.json` | `0.1.0-beta.3` | `0.1.0` |
| Key | [`update/beta.der`](update/README.md) and the matching secret | `update/stable.der`, another key |
| Name in the signed file | `brizo-beta` | `brizo-stable` |
| Address | `<repository>/raw/updates/beta/<platform>.xml` | `…/stable/<platform>.xml` |
| On GitHub | pre-release, never the "latest release" | release (no workflow yet) |

1. Help > **Check for Updates**, the About window, Settings, or an automatic check twice a day reads the
   address. It names only the channel and the system, and the request carries no cookies. GitHub sees what every
   website sees: the IP address and the user agent.
2. If it names a newer version, the browser downloads the update file from the release page.
3. The updater checks the signature over the whole file, the channel, and that it isn't older than itself.
   It then prepares a complete new copy next to the old one, and swaps them at the next start.

[`updates.py`](updates.py) packs, signs and describes an update file, [`mar.py`](mar.py) knows its format, and
[`prove_update.py`](prove_update.py) lets the real updater judge it, [`dock_check.py`](dock_check.py) looks at the Dock of a
Mac afterwards, and [`publish_update.py`](publish_update.py) publishes. No other program touches the key, except `openssl`.

**Good to know**
- A browser compares the build number **inside its program** with the one in the manifest. Firefox's build on macOS used to
  write two different numbers, so `0.1.0-beta.2` wanted itself after every restart. Now the whole build uses one
  (`MOZ_BUILD_DATE` in `mozconfig.common`), `updates.py` refuses an app with two, and `prove_update.py` asks the updated
  browser whether it still wants the manifest that will be published (D-032).
- `UpdateChannel` in the source stays `release`. "beta" would make Firefox switch telemetry on. Only the About
  window names Brizo's channel.
- Firefox compares only its own version numbers, so the updater of 161.0.1 would accept any other signed file
  for 161.0.1, also an older Brizo. Brizo gives the updater a number that contains both versions.
- The signature that macOS sees is "ad hoc" and changes with every version. macOS may therefore ask again for
  permissions such as the camera. It may also want Brizo to be allowed under System Settings > Privacy &
  Security > App Management before Brizo can replace itself. The updater did its work on GitHub's Macs (Apple
  Silicon and Intel), but they may have that permission already. The question from the first start ("Open
  Anyway") should not come back: the updater removes the download mark before it starts the new version. That
  is what the source says. On 2026-12-26 the owner's M1 Mac updated itself from `0.1.0-beta.1` to `0.1.0-beta.2`.
- Firefox's helper for folders that the user cannot change needs an Apple certificate, so such copies have to be
  updated by hand.
- On Windows, a folder `tobedeleted` with one file stays behind after an update: the old updater, because Windows
  cannot delete a running program. The next update clears it.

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
`--disable-crashreporter`, `--disable-tests`. `mozconfig.<platform>` adds the target and the compiler
cache, and `mozconfig.updates` or `mozconfig.no-updates` the rest. Everything else is upstream default (optimised,
non-debug). **No security feature is disabled.** `--disable-tests` only skips test-only
binaries. Mozilla's official branding is never used, as its trademark policy requires for
third-party builds.

**Not here yet:** PGO/LTO, crash reports, and packages signed with a certificate from Apple or Microsoft.

## Starting a build

Builds start **by hand only**: Actions → "Brizo build (macOS arm64)", "(Windows x64)" or
"(Linux x64)" → Run workflow, or through the API:

```bash
gh api -X POST repos/ish4ra/Brizo/actions/workflows/gecko-build-macos.yml/dispatches -f ref=<branch>
```

No commit, pull request or merge starts one. `tests/test_workflows.py` fails if that changes.

**Rehearsal.** The macOS and Windows workflows have a `rehearsal` switch. It runs every step except
the long compile, on the real runners: source, patches, configure, the hand-over of the compiler cache
from stage 1 to stage 2, packaging, signing, all checks and the acceptance gate. Mozilla's own
verified Firefox stands in for the compiled Brizo ([`stand-in.sh`](stand-in.sh)), so the result says
little about Brizo itself, and the package is never uploaded. Use it after changing a workflow or
script, before spending hours on a real build.

One part of a rehearsal is real. Stage 1 prepares and configures a test build, stage 2 a Beta, with a key that is gone
afterwards. Stage 2 then compiles Brizo's **updater** ([`build-updater.sh`](build-updater.sh), a few minutes),
puts it into the stand-in, and lets it judge a right update file and five wrong ones. It also updates the published
Beta that people have now, as the release does later. That one's own updater trusts only the real key, so for this test
its copy gets the updater of the rehearsal (`prove_update.py --rehearsal`).

GitHub often has no free Mac with Apple Silicon. For a rehearsal, `runner` can therefore be `macos-26-intel`. It has
the same macOS and Xcode. Only the updater is compiled for Intel instead, and Mozilla's Firefox contains both.

## Browser check

[`compose.sh`](compose.sh) puts a real, running Brizo together in minutes, without a compile (D-031). Almost everything
that Brizo changes is not compiled. Firefox's own build system makes and packages that part alone, and the compiled
programs come from Mozilla's Firefox of the same version. Use it to look at a change, and for the smoke test
(`--composed`). The result has Mozilla's programs inside, so it is never published.

```bash
engine/gecko/fetch-source.sh work && engine/gecko/fetch-official-binary.sh 161.0.1 official
engine/gecko/prepare-source.sh work/firefox linux-x64
engine/gecko/compose.sh linux-x64 work/firefox official/firefox composed && composed/brizo/brizo
```

The workflow **Browser check** does this for every pull request that changes the browser, on Linux, macOS and Windows. It
runs all checks that a real build has to pass, except those of the compiled part. So a mistake shows within minutes, and
not at the end of a build that takes hours. It also asks the system which windows are really on the screen while the
browser is locked, in full screen too ([`lock_screen_check.py`](lock_screen_check.py)). If GitHub had no free Mac, use **Re-run failed jobs**.

## Making a Beta

Actions → **Brizo Beta release** → Run workflow, on `main` only. The project owner has to make a
[key](update/README.md) once before the first one. For every further Beta, raise `version` in `brand.json`, describe
it at the top of [`CHANGELOG.md`](../../CHANGELOG.md), merge, and start it again.

The switch `rehearsal` is on by default: it checks version, certificate and key, runs the rehearsals of
both platforms, and publishes nothing. Without it, the workflow
1. checks that this version is new and that key and certificate belong together (`ready`),
2. builds macOS and Windows for the channel `beta`, with all checks of a test build (hours),
3. signs both update files (`sign`), the only job besides `ready` that can read the key,
4. shows them to the real updaters, on a Mac and on Windows, also to the updater of the Beta that people have now
   (`prove`),
5. publishes: first a hidden draft whose files are fetched back and compared, then the pre-release, and at
   the very end the small files that browsers read (`publish`, the only job that can write).

If a job fails for a passing reason, **Re-run failed jobs** continues without repeating what worked.

The most common reason is that GitHub has no free Mac for 15 minutes ("The job was not acquired by Runner"). GitHub
names "capacity constraints". On 2026-12-22 and 23 it happened to about 7 of 10 Mac jobs, whatever version of macOS
they asked for. If nothing else went wrong, `try-again.yml` with [`try_again.py`](try_again.py) repeats such jobs by
itself, up to 20 times. It leaves real failures and runs that somebody stopped alone. On 2026-12-25 it repeated the
rehearsal of the first Beta twice and its release once, and both then succeeded. If it doesn't start, use **Re-run failed
jobs** by hand.

Don't change anything in `.github/workflows/` on `main` while a release is running. GitHub lets a workflow
publish a commit only if its workflow files are the same as those on `main`.

## Runners (all standard, free for public repositories)

| Platform | Runner | Measured capacity |
| --- | --- | --- |
| Linux x64 | `ubuntu-latest` | 4 vCPU, 15.6 GiB, ~116 GiB free after cleanup |
| macOS arm64 | `macos-latest` | 3 CPU (M1) and 7 GiB in some runs, 14 GiB in another; ~96 GiB free |
| A rehearsal of macOS, if chosen | `macos-26-intel` | 4 CPU (Intel), 14 GiB, 132 GiB free |
| Windows x64 | `windows-latest` | 4 vCPU, 16 GiB, D: ~220 GiB free |

GitHub ends a job after 6 hours, so jobs are capped at 355 minutes and compiles at 285 (Linux: 300).
That leaves time to save the cache, or to package, test and upload.

## Workflow layout

| Workflow | Shape |
| --- | --- |
| `gecko-build-linux.yml` | One job with 16 GiB of swap |
| `gecko-build-macos.yml` → `gecko-stage-macos.yml` | Up to **3 jobs in a row**. Each repeats verified source and configure, takes over the compiler cache, and compiles until the time budget ([`budget.sh`](budget.sh)) is used up. The job that finishes packages, signs, tests and uploads |
| `gecko-build-windows.yml` → `gecko-stage-windows.yml` | The same with MozillaBuild. Two tools are avoided because they failed on a runner image: MSYS2's `timeout` (Windows #2) and Git Bash's `unzip` (Windows #3) |
| `gecko-release-beta.yml` | [Makes a Beta](#making-a-beta): calls the two above, then signs, proves and publishes |
| `gecko-preflight.yml` | No Brizo and no compile: artifact round-trip, sandbox baseline with Mozilla's Firefox, cache inventory |
| `browser-check.yml` | One job for each system: [Brizo without a compile](#starting-a-build), and all checks. The only one here that a pull request starts |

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
  image. The script then checks that the signature is valid, that it covers Brizo's own files
  ([`own_files.py`](own_files.py)), and that
  every program and library has the hardened runtime. Brizo has no Apple certificate, so the
  signature is "ad hoc": macOS still asks before the first start. The disk image is a plain copy of
  the app: `hdiutil makehybrid`, which Firefox's own packaging uses on a Mac, attached Finder
  information to the programs, and with that the signature of a copied app was no longer valid. The
  smoke test therefore uses the app from the finished disk image, after another check of its signature.
- **Windows** ([`win_package.py`](win_package.py)): takes exactly the zip that `mach package` reports,
  and checks what is in it. Not signed.
- **Linux**: the `.tar.xz` from `mach package`. Not signed.

## What is checked before a build is accepted

[`smoke_test.py`](smoke_test.py) starts the packaged browser five times: under automation, the way a
user starts it, with and without the PIN of a lock, and once more to read what it says about itself and to use Brizo's own
features. [`acceptance.py`](acceptance.py) then **fails the job** unless every stage succeeded and every required check is present and passed.
A check that never ran counts as failed.

| Group | Required checks |
| --- | --- |
| Security | Expired certificate rejected, content sandbox level, site isolation, add-on signatures enforced; on Linux also seccomp and user namespaces per process |
| Function | Launch, HTTPS page, tabs, Settings and Add-ons at runtime and in the package, Firefox's own sandbox report |
| Identity | Name and vendor are Brizo, files in the package carry its names, the profile is in Brizo's folder and Firefox's is untouched, the user agent is an ordinary Firefox, the build follows the release channel and has no developer commands |
| Defaults | Every default setting has its value, and the ones against telemetry and studies are locked. Settings doesn't say that an organization manages the browser, and there is no `policies.json` |
| Look | The final colours in the running browser are Brizo's, dark is the default, the bookmarks toolbar is hidden |
| Updates | A test build has no updater. A build for a channel asks only its own address, trusts only its own keys and accepts only its own channel |
| Brizo's own features | The app icon is the boat alone, see-through up to the edge. "AI controls" has the neutral sliders. The Support page has its four links and no other. The Media Grabber saves the films of a website that is as difficult as the large ones, and each new film plays like the original. It refuses media with DRM, and leaves nothing unfinished behind when the browser ends. The PIN lock can be set, changed and removed, nobody gets past it with keys, clicks, links or wrong PINs, and a start with a PIN loads nothing. The page for Chrome extensions checks a signed package and converts it, and the browser still refuses to install the unsigned result. Brizo's code reports no error |

[`feature_checks.py`](feature_checks.py) holds the last group, with [`media_checks.py`](media_checks.py) and
[`lock_checks.py`](lock_checks.py). It opens its own small websites and a package made for the test, so it needs no other
computer.

Two checks may end as "not verified", because they need addons.mozilla.org: whether uBlock Origin installs itself, and
whether Brizo finds the Firefox edition of an extension for Chrome. A package whose security checks did not all pass is uploaded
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
  the patch the second one comes from the cache, with identical machine code. In the first Windows build with
  the patch, calls that cannot be cached fell from 4,570 to 164. The next build is the first that can profit.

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
| `smoke_test.py`, `feature_checks.py`, `media_checks.py`, `lock_checks.py`, `check_tools.py`, `own_files.py`, `acceptance.py`, `install-apparmor-profile.sh`, `host-sandbox-facts.sh` | Test the package and decide |
| `compose.sh`, `lock_screen_check.py` | [A running Brizo without a compile](#browser-check), and what is on its screen while it is locked |
| `build-updater.sh`, `stand-in.sh` | Rehearsal |
| `updates.py`, `mar.py`, `prove_update.py`, `dock_check.py`, `publish_update.py`, `update/` | [Updates](#updates) and their public certificates |
| `step.sh`, `budget.sh`, `compile-state.sh`, `win-mach.sh` | Time each step, stop a compile at its time budget, tell how it ended, run mach inside MozillaBuild |
| `monitor.sh` / `monitor.py`, `write_env.py`, `summarize.py` | Memory, disk and load during the build; results and job summary |
| `tests/` | Offline tests, run on every push: `python3 -B -m unittest discover -s engine/gecko/tests` |
