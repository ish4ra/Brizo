<div align="center">

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/hero-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/hero-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
  <img alt="Brizo — Fast · Private · Lightweight · Open. The Brizo sailboat sails across animated waves. Early development, public beta." src="assets/readme/hero-light.svg" width="100%">
</picture>

<br>

[![Status: early development](assets/readme/badge-status.svg)](docs/DEVELOPMENT_STATE.md)
[![Phase: public beta](assets/readme/badge-phase.svg)](docs/ROADMAP.md)
[![Licence: MPL-2.0](assets/readme/badge-licence.svg)](LICENSE)
[![Platforms: macOS arm64, Windows x64](assets/readme/badge-targets.svg)](#platforms)

**A lightweight, privacy-first, open-source desktop web browser, built on Firefox's engine.**

[Download](#download) ·
[Features](#what-brizo-does) ·
[Status](#development-status) ·
[Roadmap](docs/ROADMAP.md) ·
[Vision](docs/PROJECT_VISION.md) ·
[Support Brizo](#support-brizo) ·
[Contributing](CONTRIBUTING.md)

</div>

## Download

The newest public Beta is [`0.1.0-beta.2`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.2) of
2026-12-26. The [Releases page](https://github.com/ish4ra/Brizo/releases) always has the newest version.

| Your computer | The file to take |
| --- | --- |
| Mac with Apple silicon (M1 or newer) | The one that ends with `macos-arm64.dmg`. Open it and drag Brizo to Applications |
| Windows 10 or 11, 64-bit | The one that ends with `windows-x64.zip`. Unpack it and start `brizo.exe` |

macOS and Windows warn at the first start, because the project has no paid certificate from Apple or Microsoft:

- **macOS:** click **Done**, then **System Settings › Privacy & Security › Open Anyway**.
- **Windows:** click **More info › Run anyway**.

After that, Brizo keeps itself up to date: it looks for new versions by itself, or when you choose
**Help › Check for Updates**. [What is new in each version](CHANGELOG.md)

> [!IMPORTANT]
> **Early Development: this is a test version.** It has been tried on few computers, and no platform is officially
> supported yet. It builds on Firefox 161.0.1, which lacks the security fixes of Firefox 162. Please don't use it for
> banking or important accounts.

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
| 🛡️ **Privacy** | Strong content and tracker blocking, enabled by default. |
| 🪶 **Lightweight** | Measured resource efficiency, never at the expense of security. |
| 🌊 **Open web** | Standards-based, independent, community-reviewable. |

Read the full [project vision](docs/PROJECT_VISION.md).

## What Brizo does

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/pillars-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/pillars-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/pillars-dark.svg">
  <img alt="Four capabilities. Private from the first start: uBlock Origin and strict tracking protection are on, telemetry is off. Integrated Media Grabber, new in Beta 3: saves the videos and sounds of a page with one click. Two extension worlds: Firefox add-ons natively and a bridge for Chrome extensions. Lightweight by design: first steps." src="assets/readme/pillars-light.svg" width="100%">
</picture>

<details>
<summary><b>Private from the first start</b></summary>

- **uBlock Origin** blocks ads, trackers and annoying parts of pages. It is the unmodified add-on with Mozilla's
  signature, installed at the first start. You can switch it off or remove it like any other add-on.
- Firefox's tracking protection is set to **Strict**, and websites are told not to sell or share your data (Global
  Privacy Control).
- **No telemetry.** Reports to Mozilla, studies and promotions are off.
- All of these are Brizo's own default settings, not the rules of an administrator. From `0.1.0-beta.2` on, Settings
  therefore no longer says that an organization manages your browser.
</details>

<details>
<summary><b>Integrated Media Grabber</b> (without other programs from <code>0.1.0-beta.3</code> on)</summary>

- Play a video, click the button in the toolbar, choose a quality. **There is nothing to install.**
- It saves single files and streams (HLS and DASH). Many websites, such as Facebook, Instagram and Reddit, keep pictures
  and sound apart: Brizo puts both together in one ordinary MP4 file, without losing quality. "Sound" saves the sound
  alone, and images have a list of their own.
- **Your accounts stay in the browser.** Brizo loads a video the way the page did, so you can also save what you only see
  when you are signed in. No other program gets your cookies.
- **Protected media (DRM) is recognised and refused.** Brizo will never work around it. Save only what you are allowed
  to save.

[What was tried](features/media-grabber/README.md#test-matrix) ·
[What is not possible yet](features/media-grabber/README.md#not-possible-yet)
</details>

<details>
<summary><b>A PIN for each profile</b> (from <code>0.1.0-beta.3</code> on)</summary>

- If other people use your computer, a profile can ask for a PIN of 4 to 8 digits: when Brizo starts, after
  Ctrl+Shift+L (Cmd+Shift+L on a Mac), and after some time without use.
- Until then, only the lock window is on the screen. It is off until you set a PIN in **Settings › Privacy and security**.
- It keeps people away from your tabs, not from the files of the computer. Those need a password for your account and an
  encrypted disk.

[How it works, and what to do if you forget the PIN](docs/PIN_LOCK.md)
</details>

<details>
<summary><b>Two extension worlds</b> (Chrome bridge from <code>0.1.0-beta.2</code> on)</summary>

- **Firefox add-ons** (Manifest V2 and V3) run natively.
- **Chrome extensions** have a page of their own, `about:chrome-extensions`. It looks for the Firefox edition of an
  extension first, and offers it with one button.
- If there is none, the page checks the Chrome package (`.crx`), says plainly what works, what works differently and
  what doesn't, and converts it to a Firefox package (`.xpi`).
- **Every add-on needs Mozilla's signature, and that stays so.** A converted package has none. You can try it until you
  close Brizo, or let Mozilla sign it. Brizo has no way around the check, because harmful software could use it too.

Brizo does **not** promise that every Chrome extension works.
[The boundaries](docs/FEATURE_REQUIREMENTS.md#chrome-compatibility-boundaries)
</details>

<details>
<summary><b>Lightweight by design</b> (first steps)</summary>

- Already there: idle tabs make room when memory runs low, tabs of the last session load when you open them, and the
  background services for telemetry, studies and promotions are off.
- Planned: tabs that go to sleep by themselves, with exceptions, and more care for the battery.

Sandboxing, site isolation and certificate validation will **never** be weakened to save memory. No performance
numbers will be published until they are measured and reproducible.
</details>

<details>
<summary><b>A modern desktop browser</b></summary>

- **Brizo Dark** (default) and **Brizo Light**, both in ocean blue on calm slate.
- Everything that Firefox has: horizontal and vertical tabs, tab groups, split view, profiles, bookmarks, history, a
  password manager and picture-in-picture.
- **Signed updates inside the browser.** Brizo's updater accepts only files with Brizo's signature. It refuses changed
  and older ones, and never asks Mozilla's update server.
- Planned: workspaces, more for sessions, and optional userscripts. Each idea is weighed against the lightweight
  philosophy.
</details>

Full detail is in [docs/FEATURE_REQUIREMENTS.md](docs/FEATURE_REQUIREMENTS.md).

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/divider-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/divider-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/divider-dark.svg">
  <img alt="" src="assets/readme/divider-light.svg" width="100%">
</picture>

## Development status

**Early Development: public Beta. Phases 3 to 7 of the [roadmap](docs/ROADMAP.md) are in progress.**

"CI-verified" means automated checks passed on a GitHub-hosted runner. It does
not mean that anyone has used the build on a real computer.

| Area | Status |
| --- | --- |
| Releases | 🟡 [`0.1.0-beta.2`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.2) for macOS arm64 and Windows x64, a pre-release. Next: `0.1.0-beta.3` |
| Tests on real computers | 🟡 M1 Mac: `0.1.0-beta.1` installs and runs, and updated itself to `0.1.0-beta.2`. The [checklist](docs/OWNER_TEST_CHECKLIST.md) is not finished. Windows PC: not tested |
| Browser engine | ✅ Gecko, tracking Firefox Release ([D-020](docs/DECISIONS.md)). Now Firefox 161.0.1; [162 waits for newer Macs at GitHub](docs/DEVELOPMENT_STATE.md#upstream-version) |
| Signed updates inside the browser | 🟡 Work on a real Mac ([D-026](docs/DECISIONS.md)). On macOS, `0.1.0-beta.2` offers itself again after every restart; `0.1.0-beta.3` repairs that ([D-032](docs/DECISIONS.md)). Not tried on a real Windows PC |
| Dark and light ocean-blue themes | ✅ In the Beta ([D-025](docs/DECISIONS.md)) |
| uBlock Origin and strict protection | ✅ In the Beta, CI-verified |
| Media Grabber (Phase 6) | 🟡 `0.1.0-beta.2` needed other programs and did not work properly on the owner's Mac. `0.1.0-beta.3` does everything itself ([D-034](docs/DECISIONS.md)): tried with [more than 20 websites](features/media-grabber/README.md#test-matrix) on GitHub's computers, not yet with YouTube, and not yet by a person |
| PIN lock for profiles | 🟡 New in `0.1.0-beta.3` ([D-035](docs/DECISIONS.md)). CI-verified, not yet used by a person |
| Bridge for Chrome extensions (Phase 5) | 🟡 Part of `0.1.0-beta.2` ([D-030](docs/DECISIONS.md)). Eight real extensions ran after the conversion. Packages from the Chrome Web Store itself are not tried yet |
| Licence | ✅ [MPL-2.0](LICENSE) |
| Logo & name | 🟡 The sailboat is Brizo's permanent icon. Provenance & trademark **unresolved** |

## Technical roadmap

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/static/roadmap-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/static/roadmap-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/roadmap-dark.svg">
  <img alt="Roadmap phases 0 to 7. Done: foundation, engine feasibility, free CI build pipeline. In progress, side by side: core browsing prototype, privacy engine, extension ecosystem, media grabber, public beta." src="assets/readme/roadmap-light.svg" width="100%">
</picture>

What each phase contains, and when it is done: [docs/ROADMAP.md](docs/ROADMAP.md).

### How Brizo is built

The project needs **no local toolchain and no paid infrastructure**. Free GitHub-hosted runners fetch Mozilla's official
source, check its signature, add Brizo's small overlay (branding, defaults and Brizo's own features), compile, test and
sign it ([build pipeline](engine/gecko/README.md)). Every pull request that changes the browser gets a real, running
Brizo on Linux, macOS and Windows, with the same checks as a release.

```mermaid
flowchart LR
  A[Claude Code Cloud] --> B[Development branch]
  B --> C[Pull request<br/>checked on 3 systems]
  C --> D[Approval by<br/>the owner]
  D --> E[GitHub Actions<br/>build, test, sign]
  E --> F[Beta on the<br/>Releases page]
  F --> G[Update inside<br/>the browser]
  G --> H[Tests on<br/>real computers]
  H --> I[Stable release]
```

## Platforms

Betas exist for **macOS** on Apple silicon and **Windows** x64. **Linux** x64 follows.

Long-term targets: **Windows** x64 / ARM64 · **macOS** Apple Silicon / Intel ·
**Linux** x64 / ARM64.

> [!NOTE]
> No platform counts as supported today. A platform will be listed as supported only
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

## Support Brizo

Brizo is free and open source. It has no ads, no paid features, and no pop-ups that ask for money. If you like it, you
can support its development:

[![Patreon](assets/readme/support-patreon.svg)](https://www.patreon.com/c/ish4ra)
[![Ko-fi](assets/readme/support-kofi.svg)](https://ko-fi.com/ish4ra)
[![GitHub Sponsors](assets/readme/support-github-sponsors.svg)](https://github.com/sponsors/ish4ra)

The same ways are in the browser, in **Settings › Support Brizo**. A star at the top of this page is free, and helps
others to find the project. Testing a Beta and [reporting a problem](https://github.com/ish4ra/Brizo/issues) helps just
as much.

## Contributing

Tests on real computers are the most useful contribution right now. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and
the [security policy](SECURITY.md) first. Project decisions are recorded in [docs/DECISIONS.md](docs/DECISIONS.md).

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
