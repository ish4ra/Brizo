<div align="center">

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/hero-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/hero-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
  <img alt="Brizo — Fast · Private · Lightweight · Open. The Brizo sailboat sails across animated waves. Early development: architecture and foundation." src="assets/readme/hero-light.svg" width="100%">
</picture>

<br>

[![Status: early development](assets/readme/badge-status.svg)](docs/DEVELOPMENT_STATE.md)
[![Phase 3: browser prototype](assets/readme/badge-phase.svg)](docs/ROADMAP.md)
[![Licence: MPL-2.0](assets/readme/badge-licence.svg)](LICENSE)
[![Targets: Windows, macOS, Linux (planned)](assets/readme/badge-targets.svg)](#platform-targets)

**A lightweight, privacy-first, open-source desktop web browser — in its earliest stage.**

[Vision](docs/PROJECT_VISION.md) ·
[Roadmap](docs/ROADMAP.md) ·
[Feature requirements](docs/FEATURE_REQUIREMENTS.md) ·
[Development state](docs/DEVELOPMENT_STATE.md) ·
[Contributing](CONTRIBUTING.md)

</div>

> [!IMPORTANT]
> **Brizo is not ready to use.** There is no release and no public download, and
> no platform is supported yet. The first Brizo-branded build (v0.1 alpha) is
> being prepared for the owner's own testing only. Everything listed below as a
> feature is **planned** unless the [status table](#development-status) says otherwise.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/divider-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/divider-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/divider-dark.svg">
  <img alt="" src="assets/readme/divider-light.svg" width="100%">
</picture>

## Why Brizo

Brizo takes its name from the ancient Greek deity associated with protecting
sailors and seafarers. The project aims to be the same for people on the open
web: a browser that **protects by default, stays out of the way, and respects
the machine it runs on.**

| | Principle |
| --- | --- |
| 🧭 **Freedom** | Free and open source, no lock-in, your choice of extensions. |
| 🛡️ **Privacy** | Strong content and tracker blocking built in and enabled by default. |
| 🪶 **Lightweight** | Measured resource efficiency, never at the expense of security. |
| 🌊 **Open web** | Standards-based, independent, community-reviewable. |

Read the full [project vision](docs/PROJECT_VISION.md).

## Planned core capabilities

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/pillars-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/pillars-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/pillars-dark.svg">
  <img alt="Four planned capabilities: dual extension ecosystem, built-in privacy engine, integrated media grabber, lightweight by design." src="assets/readme/pillars-light.svg" width="100%">
</picture>

<details>
<summary><b>Dual extension ecosystem</b> (Firefox add-ons native; Chrome bridge planned)</summary>

- Firefox WebExtension add-ons (Manifest V2 and V3) run natively on the Gecko engine.
- A best-effort **Chrome `.crx` Compatibility Bridge** for extensions that have no
  Firefox edition: it converts what Gecko can run and says plainly what it can't.
- Both kinds managed in one place, with a strict, transparent permission model.
- Extension signature checks stay on.

Universal Chrome compatibility is **not** promised. The boundaries are listed in
[Feature requirements](docs/FEATURE_REQUIREMENTS.md#chrome-compatibility-boundaries).
</details>

<details>
<summary><b>Built-in privacy engine</b> (planned)</summary>

- Advertisement, tracker and popup blocking enabled by default.
- Cosmetic filtering, EasyList / EasyPrivacy compatibility, custom filter lists.
- Per-site controls, custom rules, an element picker and advanced-user modes.

Goal: basic protection without installing a separate ad blocker.
</details>

<details>
<summary><b>Integrated Media Grabber</b> (planned)</summary>

- Detection of video, audio and images on a page; direct downloads.
- HLS / DASH for **authorised, non-DRM** media; quality selection; audio-only.
- Bulk image download, queue with pause / resume / retry, parallel transfers.
- Audio/video merging and optional local conversion.

Brizo will **not** implement DRM circumvention or unauthorised access:
protected streams are detected and refused. The planned helper programs are
yt-dlp, FFmpeg and aria2 ([licences](THIRD_PARTY_NOTICES.md)).
</details>

<details>
<summary><b>Lightweight performance</b> (planned)</summary>

- Automatic tab sleeping, smart discarding, lazy session restore.
- Memory-pressure handling, battery awareness, on-demand background services.

Sandboxing, site isolation and certificate validation will **never** be
weakened to save memory. No performance numbers will be published until they
are measured and reproducible.
</details>

<details>
<summary><b>Modern desktop experience</b> (planned)</summary>

Horizontal and vertical tabs, tab groups, workspaces, sessions, bookmarks,
history, profiles, password management, light and dark themes,
picture-in-picture, split view, an advanced download manager, optional
userscripts and secure automatic updates. Each one is weighed against the
lightweight philosophy.
</details>

Full detail is in [docs/FEATURE_REQUIREMENTS.md](docs/FEATURE_REQUIREMENTS.md).

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/divider-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/divider-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/divider-dark.svg">
  <img alt="" src="assets/readme/divider-light.svg" width="100%">
</picture>

## Development status

**Early Development: Core browsing prototype (Phase 3), first Beta in preparation.**

"CI-verified" means automated checks passed on a GitHub-hosted runner. It does
not mean that anyone has used the build on a real computer.

| Area | Status |
| --- | --- |
| Project documentation & rules | ✅ In place |
| Licence | ✅ [MPL-2.0](LICENSE) |
| Brand palette & tagline | ✅ Fixed by the owner. The browser's colours are built on the palette ([D-025](docs/DECISIONS.md)) |
| Logo & name | 🟡 Provisional mark; provenance & trademark **unresolved** |
| Browser engine | ✅ Gecko, tracking Firefox Release ([D-020](docs/DECISIONS.md)) |
| Unbranded engine builds | ✅ CI-verified on Linux x64, macOS arm64 and Windows x64 ([evidence](docs/research/GECKO_BUILD_EXPERIMENT.md)) |
| Brizo-branded v0.1 build | 🟡 First builds CI-verified on macOS arm64 and Windows x64 ([evidence](docs/research/GECKO_BUILD_EXPERIMENT.md)). The sailboat icons and Brizo's own colours are written and wait for the next build ([development state](docs/DEVELOPMENT_STATE.md)) |
| Signed updates inside the browser | 🟡 Written ([D-026](docs/DECISIONS.md)). The updater passed its tests with throwaway keys on macOS, Windows and Linux; no Beta exists yet |
| Chrome `.crx` bridge | 🟡 [Standalone core](features/crx-bridge/) with tests; not connected to the browser |
| Media Grabber | 🟡 [Standalone core](features/media-grabber/) with tests; not connected to the browser |
| Tests on a physical device | 🟡 First start on an M1 Mac works; the [checklist](docs/OWNER_TEST_CHECKLIST.md) is not finished, and Windows is untested |
| Releases | ⬜ None exist |

## Technical roadmap

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/roadmap-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/roadmap-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/roadmap-dark.svg">
  <img alt="Roadmap phases 0 to 7: foundation, engine feasibility, free CI build pipeline, core browsing prototype, privacy engine, extension ecosystem, media grabber, public beta. Phases 0 to 2 are done; currently phase 3." src="assets/readme/roadmap-light.svg" width="100%">
</picture>

Later phases are plans, not commitments. See [docs/ROADMAP.md](docs/ROADMAP.md).

### How Brizo is built

The project is designed to need **no local toolchain and no paid
infrastructure**. Free GitHub-hosted runners have compiled, packaged and
launched the unbranded engine for Linux, macOS and Windows
([measured results](docs/research/GECKO_BUILD_EXPERIMENT.md)). The Brizo build
adds a small overlay to the same official source: branding, defaults and
Brizo's own features ([build pipeline](engine/gecko/README.md)).

```mermaid
flowchart LR
  A[Claude Code Cloud] --> B[Development branch]
  B --> C[Pull request]
  C --> D[GitHub Actions<br/>free runners]
  D --> E[Downloadable<br/>test builds]
  E --> F[Owner testing]
  F --> G[Stable release]
```

## Platform targets

Long-term targets: **Windows** x64 / ARM64 · **macOS** Apple Silicon / Intel ·
**Linux** x64 / ARM64.

Initial testing priority: **1.** macOS Apple Silicon → **2.** Windows x64 → **3.** Linux x64.

> [!NOTE]
> No platform is supported today. A platform will be listed as supported only
> after a working build has been produced **and** tested on it.

## Privacy principles

- **Protection by default.** Blocking is on out of the box.
- **No telemetry by default.** Any future diagnostics will be opt-in, documented and minimal.
- **Local first.** Browsing data stays on the device unless the user chooses otherwise.
- **Transparent.** Behaviour is documented and the source is open for review.
- **No dark patterns.** Privacy settings are clear and reversible.

## Performance philosophy

- Measure first; publish only reproducible results.
- Do less in the background; start services on demand.
- Prefer sleeping and discarding idle tabs over keeping everything resident.
- **Security is not a tuning knob.** Sandboxing, site isolation and certificate
  validation stay on.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/divider-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/divider-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/divider-dark.svg">
  <img alt="" src="assets/readme/divider-light.svg" width="100%">
</picture>

## Contributing

Brizo is at a very early stage, and design discussion is the most useful
contribution right now. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[security policy](SECURITY.md) first. Project decisions are recorded in
[docs/DECISIONS.md](docs/DECISIONS.md).

## Licence

Brizo's own code and documentation are licensed under the
[Mozilla Public License 2.0](LICENSE) (MPL-2.0), the same licence as the Firefox
source that Brizo builds on. Third-party components keep their own licences: see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MPL-2.0 grants no trademark rights, and no licence is offered for the “Brizo”
name or the provisional sailboat mark (see below).

Brizo is an independent project. It is not affiliated with or endorsed by Mozilla.
“Firefox” and “Mozilla” are trademarks of the Mozilla Foundation.

## Brand notice

“Brizo” is a working name and has **not** received trademark clearance. The
sailboat in the animated banner is the owner-selected **provisional** Brizo mark,
published by owner decision. Its provenance and usage rights are **unresolved**:
it is not claimed to be independently originated, exclusively owned or legally
cleared. Details: [docs/BRAND_PROVENANCE.md](docs/BRAND_PROVENANCE.md).

<div align="center">
<br>
<sub>Fast · Private · Lightweight · Open</sub>
</div>
