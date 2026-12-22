# Brizo's Gecko build

This directory turns Mozilla's official Firefox source into **Brizo**. No Firefox source is
stored here: every build downloads it, verifies it, and applies Brizo's changes to it.

It began as the Task 003 experiment, which built unmodified Firefox 161.0 on free
GitHub-hosted runners ([results](../../docs/research/GECKO_BUILD_EXPERIMENT.md)).
**No Brizo-branded build has passed CI or been tested on a device yet.** Builds are for the
owner's own testing. They are not releases.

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
| [`apply-patches.sh`](apply-patches.sh) | Applies the files listed in [`patches/series`](patches/series). An empty list is fine; a patch that doesn't apply completely stops the build |
| [`apply-branding.py`](apply-branding.py) | Copies Firefox's `unofficial` branding to `browser/branding/brizo`, puts Brizo's texts ([`branding/brizo/`](branding/brizo)) and generated icons on top, makes a few exact text replacements in build files, and adds the defaults below |
| [`generate_placeholder_icons.py`](generate_placeholder_icons.py) | Draws neutral placeholder icons (nested diamonds in Brizo's palette) in every format Firefox needs. The provisional sailboat is **not** used in builds (D-023) |
| `mozconfig.common` + `mozconfig.<platform>` | Build options. Mozilla's updater and crash reporter are not built |

Brizo keeps its data apart from Firefox: `~/Library/Application Support/Brizo` (macOS),
`%APPDATA%\Brizo\Brizo` (Windows), `~/.config/brizo/brizo` (Linux).

## Default settings

| Setting | Where | Can the user change it? |
| --- | --- | --- |
| Telemetry off | [`policies.json`](policies/policies.json), [`brizo-defaults.js`](prefs/brizo-defaults.js) | No (locked by policy) |
| Mozilla's updater, studies and remote experiments off | `policies.json`, `brizo-defaults.js` | No |
| Sponsored content, stories, account, VPN and other promotions off; no welcome tour | both | Yes |
| Enhanced Tracking Protection **Strict** | [patch 0001](patches/0001-default-to-strict-tracking-protection.patch). Firefox ignores a plain default value for this, and a policy would lock it | Yes |
| Global Privacy Control | `brizo-defaults.js` | Yes |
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
| macOS arm64 | **Xcode 26.6 on the GitHub `macos-latest` runner** (Apple hardware), passed via `--with-macos-sdk` | Firefox 161 requires SDK ≥ 26.5. Without the flag, bootstrap would download a Mozilla-repackaged Apple SDK, which we avoid for licence reasons. `macos-15-intel` only has Xcode ≤ 26.3 |
| Windows x64 | **Visual Studio + Windows SDK installed on `windows-latest`**, via `VC_PATH` / `WINDOWSSDKDIR` | Without them, configure bootstraps Mozilla's repackaged `vs` bundle (`build/moz.configure/windows-toolchain.configure`) |

Windows additionally uses Mozilla's official **MozillaBuild** environment from
`ftp.mozilla.org` (its SHA-256 is recorded in the metrics artifact).

## Build configuration

`mozconfig.common` holds what all platforms share: Brizo's branding, `--enable-bootstrap`,
`--disable-updater`, `--disable-crashreporter`, `--disable-tests`. `mozconfig.<platform>` adds
the target and the compiler cache. Everything else is upstream default (optimised,
non-debug). **No security feature is disabled.** `--disable-tests` only skips test-only
binaries. Mozilla's official branding is never used, as its trademark policy requires for
third-party builds.

**Not here yet:** PGO/LTO, an update channel with its own signing key, crash reports, and
signed packages.

## Runners (all standard, free for public repositories)

| Platform | Runner | Measured capacity (probe, Task 002) |
| --- | --- | --- |
| Linux x64 | `ubuntu-latest` | 4 vCPU, 15.6 GiB, ~116 GiB free after cleanup |
| macOS arm64 | `macos-latest` | 3 CPU (M1), 7 GiB, ~96 GiB free |
| Windows x64 | `windows-latest` | 4 vCPU, 16 GiB, D: ~220 GiB free |

Jobs are capped at 355 min (GitHub limit: 360). Compiles are capped at 290 min
so logs, metrics and partial sccache state are still saved after a timeout.

## Workflow layout (after attempt 2 / attempt 1 findings)

| Workflow | Shape |
| --- | --- |
| `gecko-build-linux.yml` | One job (cold compile measured at 1 h 45 m with a 16 GiB swapfile) |
| `gecko-build-macos.yml` → `gecko-stage-macos.yml` | Up to **3 chained jobs**. Each repeats verified source + configure, restores a local sccache dir from the previous stage (artifact), compiles for ≤ 285 min, then hands the cache on. The finishing stage packages, smoke-tests and uploads |
| `gecko-build-windows.yml` → `gecko-stage-windows.yml` | Same staged design on `windows-latest` with MozillaBuild. The compile budget uses `budget.sh` (bash only), not MSYS2 `timeout`, which cannot fork on runner image 20261207.335.1 (Windows #2). Package selection, verification, checksums and extraction use `win_package.py` (Python stdlib), because that image's Git Bash has no `unzip` (Windows #3). Windows #4 (run 48991023569) was ACCEPTED in CI |
| `gecko-preflight.yml` | No compile: artifact round-trip on 3 OSes, 2 GiB handoff timing, official-Firefox sandbox baseline, cache inventory |

Every job ends with `acceptance.py`. It records source, configure, compile, package, smoke,
security, metrics-upload and package-upload outcomes separately, and **fails the job**
unless all required stages and the security checks pass. Packages that fail the security
gate are uploaded only as `…-DIAGNOSTIC-security-unverified`. Uploaded paths are canonical
`RUNNER_TEMP` paths. Attempt 2 lost its artifacts to a `..` path.

## Cache strategy

Linux: sccache with the GitHub Actions cache backend (`SCCACHE_GHA_ENABLED`,
`mozilla-actions/sccache-action@v0.0.9`). Measured: 859 (Linux) and 461 (macOS) write
errors, with 6,601 entries totalling 4.03 GiB, so the errors are not a size-limit effect.
macOS/Windows: a **local-disk sccache dir handed between stages as an artifact**
(preflight: 2 GiB uploaded in 25 s and arrived intact). Objects are written during the
compile, so a timed-out run still warms the next one. Limits: 10 GB per
repository, entries evicted after 7 days unused (GitHub docs). All three
platforms share this budget, so expect eviction thrash. Measured sizes are in
the results doc.

## Reproducibility

- Pinned: upstream version and tarball hash (logged), toolchains (pinned by the
  upstream tree), Python 3.12, sccache action version, runner image (logged per run).
- Not yet bit-for-bit reproducible. Runner images change weekly and
  timestamps are embedded. Mozilla has reproducible-build work for Linux that
  Brizo could adopt later.

## Starting builds

Edit `triggers/<linux|macos|windows>.txt` on `claude/task-003-gecko-build` and
push. Nothing else starts a build. Check the previous run's metrics artifact
before re-running a configuration.

## Maintenance implications

- Every Firefox release (about 4-weekly) and dot release means: verify Mozilla's signed hash,
  update `VERSION`, run all platforms, smoke test. If Firefox changed a file that Brizo edits,
  `prepare-source.sh` stops and names it.
- Security releases need a fast cold or warm build. See the measured sustainability
  assessment in the results doc.

## Files

| File | Purpose |
| --- | --- |
| `fetch-source.sh` | Download and verify official source |
| `prepare-source.sh` | Turn it into Brizo (see above) |
| `tests/` | Offline tests: `python3 -B -m unittest discover -s engine/gecko/tests` |
| `step.sh` | Time each step into `timings.csv` |
| `monitor.sh` / `monitor.py` | 15-second RAM/disk/load sampler (Linux / portable) |
| `smoke_test.py` | Headless WebDriver BiDi smoke test of the packaged build |
| `summarize.py`, `write_env.py` | Results JSON and job summary |
| `win-mach.sh` | Run mach inside MozillaBuild |
| `triggers/*.txt` | Per-platform build start switches |
