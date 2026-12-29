# Changelog

All notable changes are documented here. Format based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The versions so far are Betas for testing.
The [Releases page](https://github.com/ish4ra/Brizo/releases) shows which one is the newest.

## 0.1.0-beta.3

The Media Grabber works without any other program, a profile can have a PIN, and Support Brizo looks new. It also repairs
the two faults that the first update inside the browser showed on a Mac. It builds on Firefox 161.0.1 as well.

### Added
- **PIN lock** (D-035): a profile can ask for a PIN of 4 to 8 digits when Brizo starts, after Ctrl+Shift+L (Cmd+Shift+L on a
  Mac), and after some time without use. Until then, no tab, no bookmark and no website can be seen. It is off until you
  set a PIN in Settings > Privacy and security. [What it protects, and what to do if you forget
  it](docs/PIN_LOCK.md).
- **Star Brizo on GitHub**, a free way to help, comes first in Settings > Support Brizo (D-036).

### Changed
- **Media Grabber** (D-034): one click saves the video, and there is nothing to install. The browser itself loads HLS and
  DASH streams, puts pictures and sound together, and writes an ordinary MP4 file. It uses your session, so it also saves
  what you can only watch when you are signed in, and gives your cookies to no other program. It understands websites
  that keep pictures and sound apart, such as Facebook, Instagram and Reddit, and players with a protocol of their own.
  Protected media (DRM) is still refused.
- The panel of the Media Grabber is new: what plays now comes first, with small pictures, one button for each quality and
  one for the sound. Videos that a page has only loaded in advance no longer count.
- Settings > Media Grabber no longer asks for yt-dlp, FFmpeg, aria2 and Python. If you have yt-dlp, the panel can still use
  it where Brizo finds nothing.
- Support Brizo has a new design, with its own icons, for Brizo Dark and Brizo Light.

### Fixed
- macOS: after the update to `0.1.0-beta.2`, Brizo found the same version again after every restart, and loaded it again.
  Now it says that it is up to date (D-032).
- macOS: the Dock kept the icon with the dark box of `0.1.0-beta.1`, also after the update and a restart of the Dock. Now
  Brizo cares for its own tile: five seconds after the first start, the Dock starts again once and has the new icon (D-033).
- macOS: while Brizo runs, the Dock really shows only the sailboat. The plate of macOS 26 came back soon after the start,
  because Firefox's code removed Brizo's own image (D-033). While Brizo is closed, macOS 26 and newer still draw their plate.

### Development
- The whole build has one build number. Signing refuses an app with two, the smoke test asks the running browser for its
  number, and the proof of an update ends with the question whether an update is left.
- Before a Beta is published, `dock_check.py` looks at the Dock of a real Mac after the update.
- The tests of the icons look at every single pixel outside the sailboat: all of them are completely transparent.
- The smoke test saves videos from a small website that is as difficult as the large ones, plays each new file in the
  running browser, and compares it with the original, picture by picture. It also refuses four kinds of DRM, and nothing
  unfinished may be left when the browser ends in the middle of two downloads.
- The smoke test tries to get past the PIN lock, and "Browser check" asks Linux, macOS and Windows which windows are really
  on the screen while Brizo is locked.

## [0.1.0-beta.2] - 2026-12-26

The second Beta, and the first one that arrives as an update inside the browser. Like the first, it builds on
Firefox 161.0.1.

### Added
- **Media Grabber** (D-029): a button in the toolbar counts the videos, sounds and files of the current tab. Its panel
  offers qualities, languages and "sound only", and shows the downloads with pause and continue. Ordinary files need
  nothing else; HLS and DASH streams and the videos of some pages need yt-dlp, FFmpeg, aria2 and Python, and Settings >
  Media Grabber says how to get them, and how to update yt-dlp. Protected media (DRM) is refused.
- **Chrome extensions** (D-030): the page `about:chrome-extensions` finds the Firefox edition of an extension. If there
  is none, it shows what would work in Brizo, and converts the package. Ways to it: the add-ons manager, a button on the
  pages of the Chrome Web Store, and `.crx` files. Converted packages have no signature, so Brizo does not install them;
  the page says what is possible instead.
- **Support Brizo** in Settings, with links to Patreon, Ko-fi and GitHub Sponsors. The same links are in the README and
  behind GitHub's Sponsor button. Brizo never asks for money in a pop-up.

### Changed
- The app icon is only the sailboat, on a transparent background, on macOS, Windows and Linux (D-028). macOS 26 and newer
  still put it on a grey plate of their own while Brizo is closed. Private windows have the boat in one colour.
- No more stars as a sign for AI: "AI controls" in Settings has three sliders, and other places have a sign for what they
  are (D-028).

### Fixed
- Settings no longer says "Your browser is being managed by your organization" (D-027). All defaults for privacy are the
  same, and uBlock Origin still installs itself, but Brizo no longer has a policy file for that. uBlock Origin can now be
  removed like any other add-on, and does not come back. If a real organization manages the computer, its rules still
  work, and Settings still says so.
- Windows: two pictures of Firefox's fox and mascot are gone from places where hardly anybody would have seen them.
- Linux: a window in the background keeps Brizo's colours. It turned grey where the system draws the title bar.
- Screen readers no longer read Mozilla's description of itself, and its request for donations, in the About window. Both
  were hidden, but only from the eye.

### Development
- `engine/gecko/compose.sh` puts a running Brizo together in minutes, without a compile. The new workflow "Browser check"
  does that on Linux, macOS and Windows for every pull request that changes the browser.
- The smoke test and the acceptance gate check the icon, the missing stars, the Support page, the Media Grabber and the
  page for Chrome extensions in the running browser.
- The rehearsals also update the published Beta. The release would have refused `0.1.0-beta.1` when it tried the update
  over it; that is fixed.

## [0.1.0-beta.1] - 2026-12-25

The first public Beta, for macOS on Apple silicon and Windows x64, built on Firefox 161.0.1.

### Added — Task 004: signed updates, and a workflow for Betas
- Brizo can update itself on macOS arm64 and Windows x64 (D-026): with Help > Check for Updates, in the About window
  and in Settings, and by itself twice a day. It is Firefox's own updater with Brizo's keys. It asks Brizo's page on
  GitHub and never Mozilla's update server. Test builds still have no updater.
- Two separate channels, `beta` and `stable`, each with its own key. The updater of one refuses files of the other, and
  everything that is older than itself, changed or wrongly signed.
- A workflow that makes a Beta: it builds, signs, shows the update to the real updaters on macOS and Windows, and only
  then publishes a pre-release.
- The public certificate of the `beta` channel, `engine/gecko/update/beta.der`. The project owner made the key.
- A rehearsal now compiles Brizo's updater and lets it judge a right update file and five wrong ones. It passed on
  Windows and on macOS (Apple Silicon and Intel).
- GitHub often has no free Mac and then ends a job after 15 minutes. A small workflow repeats such jobs by itself. It
  leaves real failures alone, and works once it is on `main`. A rehearsal can also use one of GitHub's Intel Macs.
- Settings > About Brizo: "Share ideas and feedback" leads to Brizo's issue page instead of Mozilla's forum.

### Changed — Task 004: the sailboat, and Brizo's own colours
- The sailboat is the app icon on macOS, Windows and Linux and the logo inside the browser (D-024). It also
  replaces Firefox's logo and fox in 53 pictures on its pages and panels. The diamond placeholders are gone.
- Brizo Dark is the default, with Brizo Light next to it (D-025): slate surfaces and ocean blue instead of
  purple, brown and orange, and a solid window frame. The empty bookmarks toolbar is hidden.

### Verified — Task 004: second Brizo builds
- Brizo with Firefox 161.0.1 passed all 21 checks on macOS arm64 and Windows x64, and the acceptance gate.
- First test on a real computer: the macOS build installs and starts on an M1 Mac. Icon, colours and the empty
  bookmarks toolbar did not convince and are being replaced.

### Fixed — Task 004: what the first Brizo builds showed
- The first builds collected extended telemetry in memory, because Firefox took them for the private build of a
  Firefox developer. Nothing was sent, and the acceptance gate refused both builds. Brizo now uses the
  `release` channel.
- Other developer settings are off as well: remote debugging, output to the terminal, and the "Restart
  (Developer)" command with its shortcut. The smoke test checks for them.
- Windows: the compiler cache skipped 4,406 compiles per build because of how Firefox writes three flags. A
  patch changes that. In the second Windows build, only 164 calls were left that it could not store.

### Changed — Task 004: Firefox 161.0.1
- Builds use Firefox 161.0.1 instead of 161.0. The hash comes from Mozilla's signed list.
- The source folder has the same name for every Firefox version, so the compiler cache survives updates.

### Added — Task 004: tests on every push, and a test checklist
- `Validate` runs the offline tests of the build scripts, the extension bridge and the Media Grabber.
- `docs/OWNER_TEST_CHECKLIST.md`: what the owner tests on an M1 Mac and a Windows PC.
- "Submit Feedback" in the About window leads to Brizo's issue page instead of Mozilla.

### Added — Task 004: Media Grabber, standalone core
- `features/media-grabber/` recognises what a tab loads (videos, sounds, HLS and DASH streams, images, archives),
  refuses DRM, and saves the rest with aria2, FFmpeg and yt-dlp in a queue with pause, resume and retry. It
  speaks Firefox's native messaging protocol. Not connected to the browser, and the programs aren't bundled.

### Added — Task 004: Chrome extension bridge, standalone core
- `features/crx-bridge/` checks a Chrome extension package (`.crx`) with its signatures, converts its manifest
  for Gecko and reports what won't work. Not connected to the browser: the result can't be installed in Brizo yet.

### Added — Task 004: packaging, signing and checks
- The macOS app is signed as a whole, with the hardened runtime and without debugging rights, before it
  goes on the disk image, and the image keeps that signature valid. It is still not notarised.
- The acceptance gate now requires Brizo's name, its own profile folder, active policies, default
  settings, site isolation and enforced add-on signatures. A check that never ran counts as failed.
- A rehearsal of the macOS and Windows builds without the compile, with Mozilla's Firefox as a stand-in.
- Patches: Firefox's Windows installer and uninstaller no longer report to Mozilla.

### Changed — Task 004: build workflows
- Browser builds start by hand only. The trigger files of Task 003 are gone.
- Package, app and program names come from `brand.json` everywhere.
- The compiler cache of macOS and Windows builds is kept for the next build. A compile error stops the
  build at once instead of starting the next stage.
- Every GitHub action is pinned to a commit, with its exact version.

### Fixed — Task 004
- `docs/research/GECKO_BUILD_EXPERIMENT.md` said that the compiler cache was not used on macOS and Windows.
  It was; the report now has a list of corrections.

### Added — Task 004: Brizo identity and defaults
- `engine/gecko/brand.json` and `VERSION`: one place for every name, and for the Firefox version with
  its verified hash.
- Branding overlay with generated placeholder icons, and a patch pipeline, run on every platform
  between unpacking and configure.
- Defaults: telemetry, studies, sponsored content and Mozilla's updater off; Strict tracking protection,
  Global Privacy Control, low-memory tab unloading and a dark interface on; uBlock Origin installed from
  addons.mozilla.org on first launch. Signature checks stay on.
- Offline tests for all of it in `engine/gecko/tests/`.

### Added — Task 004: governance
- `LICENSE`: Mozilla Public License 2.0 (D-021), and `THIRD_PARTY_NOTICES.md`.
- Decisions D-020 to D-023: Gecko architecture, licence, official tagline, single-config app identity.
- `validate.mjs` pins the licence text, the official tagline, and the README sailboat's geometry and colours.

### Changed — Task 004: governance
- Official tagline **Fast · Private · Lightweight · Open** (D-022) in the README and its artwork.
- Licence and phase badges and the roadmap graphic show the current state.
- Requirements, roadmap and the other project documents now describe the Gecko base.

### Added — Task 003: Gecko build experiment
- `engine/gecko/` and the `gecko-*` workflows: verified-source builds of unbranded Firefox 161.0 on free
  GitHub-hosted runners for Linux x64, macOS arm64 and Windows x64, with a headless smoke test and a
  security gate. All three passed in CI (`docs/research/GECKO_BUILD_EXPERIMENT.md`).
- Published sailing hero in the README (D-015).

### Added — Task 002 (part B): engine feasibility research
- `docs/research/`: engine comparison, free-build feasibility, extension
  compatibility and test plan, content blocking, Media Grabber, performance
  benchmark plan, security architecture, licence audit, architecture decision
  proposal (CONDITIONAL GO), and a dated source register.
- Bounded zero-cost runner probe workflow and measured results (`research/probe/`).

### Added — Task 002 (part A): hero refinement & appearance
- Sailing-logo hero mode in `build-readme-assets.mjs` and a private build script
  (`build-private-hero.mjs`); output stays in git-ignored `branding-private/`.
- Compact sun/moon appearance note under the README hero, linking to GitHub
  appearance settings (labelled as a link, not a switch).
- Reference website Sun/Moon theme toggle and behaviour test (`docs/website/`).

### Fixed
- README animations now honour reduced motion through `<picture>` sources that
  serve static PNGs (SVG-internal media queries were ignored inside `<img>`).

### Added — Task 001: project foundation
- Project documentation: vision, feature requirements, roadmap, decision log,
  technical research plan, development state tracker.
- `CLAUDE.md` with permanent development, honesty, branding and checkpoint rules.
- Brand guidelines with the fixed palette, theme tokens and measured contrast ratios.
- Brand provenance record documenting unresolved logo and trademark status.
- Reproducible asset tooling in `scripts/brand/` (SVG → PNG/ICO/ICNS/BMP).
- Animated, source-independent README artwork with light/dark variants and static fallbacks.
- Redesigned README presenting the project honestly as early development.
- Locally generated brand-style badges (no third-party badge service).
- Lightweight validation workflow for docs and assets.

[0.1.0-beta.2]: https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.2
[0.1.0-beta.1]: https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.1
