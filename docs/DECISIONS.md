# Decision Log

Format: ID · date · status (**Accepted** / **Proposed** / **Pending**) · decision · rationale.
Never delete entries. Supersede them with a new entry instead.

## D-001 · 2026-11-24 · Accepted: Project identity
Name **Brizo**, product name **Brizo Browser**. Working tagline
*Fast. Private. Lightweight. Open.* is **Proposed** (owner approval pending).
Trademark clearance not done (see D-004).

**Update 2026-12-22:** the working tagline is superseded by the official one in **D-022**.

## D-002 · 2026-11-24 · Accepted: Brand palette
Primary: `#6FBCEB` rear sail, `#1684D1` front sail, `#174EA4` hull.
Supporting: `#F4F8FC`, `#0B1220`, `#D8E5F3`, `#FFFFFF`, `#0F172A`. Fixed by owner.
Extra neutrals and semantic colours in BRAND_GUIDELINES.md are **Proposed**.

## D-003 · 2026-11-24 · Accepted: Logo direction
Minimalist three-shape sailboat, Balanced variation, flat colours. The vector
candidate (master v1) is **provisional** pending D-004.

## D-004 · 2026-11-24 · Pending: Logo provenance & trademark
Reference image origin and "Brizo" trademark status unknown. Until resolved,
logo assets stay private (git-ignored `branding-private/` plus a private
review page) and public visuals are source-independent.

## D-005 · 2026-11-24 · Resolved by D-021: Project licence
Free and open source, but **no licence is chosen yet**. It will be selected after the
engine decision so that it is compatible with upstream obligations
(Chromium BSD-3-Clause and mixed licences; Brave/Firefox MPL-2.0; GPL components
such as FFmpeg builds or aria2 if used). Until then no `LICENSE` file exists.

## D-006 · 2026-11-24 · Accepted: Asset tooling
Node ≥ 20 scripts in `scripts/brand/` with pinned dependencies:
`@resvg/resvg-js` 2.6.2 (MPL-2.0, rendering), `opentype.js` 1.3.4 (MIT,
text outlining), `@fontsource/inter` 5.2.8 (OFL-1.1 font). ICO/ICNS/BMP
encoders are written in-house to avoid native tools. Rationale: reproducible
on any free CI runner, no system packages.

## D-007 · 2026-11-24 · Accepted: README animation approach
CSS-animated SVGs with outlined text, light/dark variants via `<picture>`,
`prefers-reduced-motion` support, static PNG fallbacks. GitHub does not execute
JavaScript in READMEs or in SVGs loaded via `<img>`.

## D-008 · 2026-11-24 · Accepted: Workflow & cost
Claude Code Cloud → branch → PR → GitHub Actions (free runners) → test builds →
owner testing → release. No paid services without explicit owner approval.
No merges or releases without owner approval.

## D-009 · 2026-11-24 · Resolved by D-020: Browser foundation
Not selected. See TECHNICAL_RESEARCH_PLAN.md (Phase 1).

**Update 2026-11-25 (Proposed, awaiting owner):** Task 002 research recommends a
**CONDITIONAL GO** on a Gecko (Firefox Release) downstream patch set, conditional on
measured free-runner builds (conditions C1–C4). Fallbacks: a Chromium patch set
(needs donated/paid compute), and a CEF prototype shell. See
`docs/research/ARCHITECTURE_DECISION_PROPOSAL.md`. D-005 licence recommendation:
MPL-2.0 (not applied).

## D-010 · 2026-11-25 · Superseded by D-015: Sailing-logo hero stays private until rights are cleared
The animated hero with the exact sailboat mark (boat left, type block moved
right, surge/bob/rock motion, parallax waves, wake) is built by
`scripts/brand/build-private-hero.mjs` from the private master into the
git-ignored `branding-private/hero-v2/`. The public README keeps the
source-independent Task 001 hero. When the owner confirms usage rights, the
switch is one reviewed change (pass the boat renderer to `hero()`), and the
leak check in `validate.mjs` is updated deliberately, never bypassed.
No "distinct" substitute boat was published, so no second boat identity exists.

## D-011 · 2026-11-25 · Accepted: Reduced motion via `<picture>` sources
Measured in Chromium: `@media (prefers-reduced-motion)` inside an SVG loaded by
`<img>` did not stop its CSS animation (inline SVG did). Every animated README
`<picture>` therefore lists reduced-motion `<source>`s that serve the static
PNG fallbacks. `validate.mjs` enforces this. The artwork is unchanged.

## D-012 · 2026-11-25 · Accepted: README appearance control = settings link, not a switch
READMEs cannot run JavaScript or change the viewer's GitHub theme. The hero has
a compact sun/moon note with an accurately labelled link to
`https://github.com/settings/appearance`. A real Sun/Moon toggle is specified
for the future website (`docs/website/`), but is not deployed.

## D-013 · 2026-11-25 · Superseded by D-015: Public hero uses a temporary, distinct sailboat motif
The owner approved hero V2's composition and animation. A bounded provenance check
(BRAND_PROVENANCE) did not establish usage rights for the provisional logo. The
public README hero therefore keeps V2's layout, motion, waves, wake, wordmark
position and colours, but draws an independently constructed generic sloop
(`MOTIF_BOAT`). It is README artwork only, not an application logo. The
exact-logo V2 stays private (`branding-private/hero-v2/`). Switching later means
passing the private boat renderer to `hero()`, after rights are confirmed.

## D-014 · 2026-11-25 · Risk recorded: "BRIZO" Class 9 registration reported
Aggregators report Delta Faucet Company's BRIZO registration covering Class 9.
To be verified in USPTO TSDR; the project name needs owner and legal review before public launch.

## D-015 · 2026-11-25 · Accepted (owner decision): Publish the provisional V2 sailing hero
The owner rejected the temporary sloop (D-013) and chose to publish the approved V2
hero, with the exact provisional mark, geometry and colours, despite the unresolved
provenance. This decision does **not** establish third-party usage rights or
trademark clearance (see BRAND_PROVENANCE, D-014). Scope is limited to
`assets/readme/hero-{light,dark}.svg` and their static PNGs, whitelisted in
`validate.mjs`. All other logo assets (exports, icons, master, reference) stay
private. The temporary motif remains recoverable from git history (commit `e809bd7`).

**Update 2026-12-12 (owner decision): permanent.** The sailboat motif is a permanent
owner decision: the README hero artwork stays and the sailboat remains the branding
direction. Provenance and trademark remain **unresolved** (D-004, D-014); this update
does not clear them and does not widen the D-015 file whitelist. Experimental app
bundles keep following CLAUDE.md §4 until provenance or an original-vector clearance
is resolved.

## D-016 · 2026-11-25 · Superseded by D-018: README appearance previews
The long appearance-settings line was replaced with a collapsed `<details>` control
(sun/moon icons, bottom-right of the hero). It shows explicit light **and** dark
renderings of the banner whatever the viewer's theme, with reduced-motion fallbacks.
It does not change GitHub's theme or the main hero. No scripts, iframes or external services.

## D-017 · 2026-11-25 · Accepted: Commit attribution policy
Future commits are authored as the owner's public GitHub no-reply identity, with no
Claude co-author trailer (CLAUDE.md §5a). Existing history is unchanged.

## D-018 · 2026-11-25 · Superseded by D-019: Preview icons are plain links; D-016 superseded
The `<details>` preview (D-016) showed three banners when expanded and was rejected.
It is replaced by two independent 14 px icon links under the hero: the sun opens
`hero-light.svg` and the moon opens `hero-dark.svg` on raw.githubusercontent.com
(served as `image/svg+xml`). The README always renders exactly one hero banner.
Nothing changes GitHub's theme.

## D-019 · 2026-11-25 · Accepted: Manual preview icons removed (supersedes D-018)
The D-018 icon links opened raw SVGs in the same tab, taking visitors away from the repository.
Bounded investigation on live github.com (temporary probe file, commits `b5717b3`/`5760ce6`):
- **In-place switching is impossible.** GitHub strips `<style>`, `style=`, `class`,
  `<input>` and `<label>`; SVG inside `<img>` can't receive clicks; no JavaScript.
- **Author `target="_blank"` is stripped.** The link got `rel="nofollow"` and navigated the same tab.
- **Viable but not adopted:** GitHub wraps a bare `<img>` in its own
  `<a target="_blank" rel="noopener noreferrer">` to the image's file page. A responsive SVG
  (CSS media query: icon at ≤ 64 px, full artwork otherwise) showed the small variant at 14 px,
  and a click opened a **new tab** with the repository page kept (verified). Full-size display
  in the new tab could not be confirmed from the sandbox (GitHub's file viewer needs JS that
  is blocked there). It also needs two new SVG files that contain the logo, which widens the
  D-015 whitelist and **requires owner approval**.
- `<details>`/anchor previews duplicate banners (rejected under D-016).
So the README keeps exactly one automatic, theme-aware hero, with reduced-motion fallbacks
and no manual controls. The responsive-preview option can be adopted later on owner approval.

## D-020 · 2026-12-22 · Accepted (owner decision, finalized 2026-12-12): Engine and architecture
Resolves D-009. The conditions C1, C3 and C4 were met **in CI** by Task 003 (Linux #3, macOS #2,
Windows #4: unbranded Firefox 161.0 compiled, packaged, launched and passed the gate). On 2026-12-22,
C2 (warm rebuild) was still unmeasured, and no build had been tested on a physical device.
- **Engine:** Gecko, tracking **Firefox Release**. A Brizo build is the verified official source
  archive plus a small overlay: branding, default preferences, a policy file and an ordered patch
  series. No upstream source is committed.
- **Builds:** native per platform on free GitHub-hosted runners (macOS on macOS, Windows on
  Windows, Linux on Linux). The cross-builds in the original proposal are not used.
- **Phase 5, extensions:** Firefox WebExtensions run natively (Manifest V2 and V3, including
  uBlock Origin). Extensions that exist only for Chrome go through a best-effort **`.crx`
  Compatibility Bridge** with published limits. It is never described as universal.
- **Phase 6, media:** a built-in "Download Anything" Media Grabber for **non-DRM** media, using
  yt-dlp, FFmpeg and aria2 as separate programs. DRM-protected streams are detected and refused.
- **Unchangeable:** Gecko's sandbox, Fission site isolation, certificate validation and extension
  signature checks (`xpinstall.signatures.required = true`) stay at upstream strength.

Third-party components and their licences: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## D-021 · 2026-12-22 · Accepted (owner decision, finalized 2026-12-12): Project licence is MPL-2.0
Resolves D-005. Root `LICENSE` holds the unmodified Mozilla Public License 2.0 text
(sha256 `fab3dd6b…863e85`, byte-identical to the copies in Mozilla's Firefox 161.0 source tree);
`validate.mjs` pins it. Rationale: the same licence as the Gecko base, so code can move between
Brizo patches and upstream files; file-level copyleft; GPL-compatible (LICENSE_AUDIT §2).
- **Scope:** Brizo's own code and documentation. Third-party components keep their own licences.
- **Not covered:** the name "Brizo" (MPL-2.0 §2.3 grants no trademark rights) and the provisional
  sailboat mark in the README hero. Its provenance is unresolved (D-004, D-015), so this decision
  makes no claim that the project can license it.

## D-022 · 2026-12-22 · Accepted (owner decision, finalized 2026-12-12): Official tagline
**`Fast · Private · Lightweight · Open`** (middle dots U+00B7, no trailing full stop; "Option B").
Supersedes the working tagline in D-001. Single source: `TAGLINE` in `scripts/brand/lib.mjs`.
`validate.mjs` fails if the README or the hero lacks it or still uses the old form. The sailboat's
geometry and colours did not change, and `validate.mjs` now pins them too (D-002, D-015).

## D-023 · 2026-12-22 · Accepted (owner decision, finalized 2026-12-12): Single-config app identity
The application name, binary name, vendor, profile folder and macOS bundle identifier
(`Brizo` / `io.github.ish4ra.brizo`) come from **one file**, `engine/gecko/brand.json`, so a rename
before public release is a one-file change.
- Builds with this identity are **owner-only test builds**: ad-hoc signed on macOS, unsigned on
  Windows.
- **Mandatory before any public release:** verify USPTO TSDR serial **98131038** (the reported
  Class 9 "BRIZO" registration, D-014) and get an owner and legal decision on the name.
- ~~App icons are neutral geometric placeholders in the Brizo palette. The provisional sailboat
  mark is not used in application bundles.~~ Replaced by D-024.

## D-024 · 2026-12-23 · Accepted (owner decision): The sailboat is Brizo's app icon
Replaces the last point of D-023 (placeholder icons) and the icon rule of CLAUDE.md §4. The owner tried
the first accepted build on an M1 Mac and rejected the neutral diamond icons.
- The approved three-shape sailboat (D-002) becomes the application icon on macOS, Windows and Linux, and
  the logo and favicon inside the browser.
- ~~**macOS:** the boat on a dark ocean plate, on Apple's icon grid (824 of 1024, rounded corners, soft
  shadow).~~ **Windows and Linux:** the bare boat, which stays clear at 16 px. ~~**Private windows:** the
  one-colour boat on the same plate.~~ The plates are gone since D-028.
- Its geometry and colours stay as approved. An icon may only add what a platform expects around it. On
  sizes up to 32 px the hull sits a little lower, as BRAND_GUIDELINES describes.
- **Inside the browser** the sailboat also takes the place of Firefox's logo and fox: empty lists, error
  pages, Settings, side panels. Private windows show Firefox's older mask, which has no fox ears.
- The build draws all of this from the three paths in the published hero (D-015), whose hash is checked. No
  generated icon and no further copy of the mark is committed.
- **Not changed by this decision:** the provenance and the trademark status of the mark are unresolved
  (D-004, D-014, D-015). It must not be described as cleared, owned or independently made. The checks that
  D-023 requires before a public release are still open.

## D-025 · 2026-12-23 · Accepted (owner decision): Brizo Dark first, with Brizo Light
Requested after the same test: no purple, brown or orange, no wallpaper in the window frame, ocean blue for
every accent, and no empty bookmarks toolbar.
- **How:** Firefox 161 draws its interface from named colour tokens. Brizo gives them new values in a
  cascade layer of its own (`engine/gecko/theme/tokens.css`). A theme in the form of an add-on was not
  used: it colours the toolbars, but not Settings, the New Tab page, dialogs and error pages, which would
  have stayed purple.
- **Dark first:** a new profile starts with the "Dark" button of the Themes page pressed. "Light" and
  "Device" work as in Firefox. Existing profiles keep what they had.
- **Accessibility:** Firefox's rules for high contrast and forced colours come after Brizo's layer and win.
  `tests/test_theme.py` measures the contrast of text, buttons, links and focus rings in both modes.
- **Frame:** solid. Windows' Mica and accent colours and Linux desktop colours are off by default.
- **Bookmarks toolbar:** hidden in new profiles. Firefox shows it by itself after bookmarks were imported.
- The smoke test of every build reads the final colours from the running browser and refuses it if one of
  them is not in the palette.

## D-026 · 2026-12-23 · Accepted (owner request): Signed updates from GitHub, in two separate channels
The owner does not want to download every build by hand any more, and asked for "Check for Updates" inside the
browser, automatic updates for the beta channel, and strictly separate `beta` and `stable` channels.
- **How:** Firefox's own updater, with Brizo's keys, channel names and address. It checks a signature over the
  whole file before it uses any of it, prepares a complete new copy, swaps it in at the next start, and goes
  back if that fails. An updater of our own would be new code in the most sensitive place, and Sparkle and
  similar projects cover only one of our two systems.
- **Two channels, nothing in common.** `beta` and `stable` each have their own key, channel name inside the
  signed file, address and version pattern (`0.1.0-beta.1`, `0.1.0`). The updater of one refuses a file of the
  other. Every other build is a **test build without an updater**. Only macOS arm64 and Windows x64 get
  updates for now.
- **Hosting:** update files are attached to GitHub releases. A Beta is always a *pre-release* and never the
  "latest release". Browsers read one small file per channel and system on the branch `updates`, which holds
  nothing else. The address names only the channel and the system, and the request carries no cookies. GitHub
  sees what every website sees: the IP address and the user agent.
- **Never Mozilla's update server.** Firefox also asked it for lists of built-in add-ons and video plug-ins. The
  first is switched off. For the second, Firefox's own built-in list with checksums is used.
- **The key belongs to the owner.** RSA-4096, made on the owner's computer, kept as a secret of the GitHub
  environment `beta` that only the branch `main` can use. Two steps of the release workflow see it. Only the
  public certificate is in the repository. A second certificate can be built in, so that a key can be replaced
  ([guide](../engine/gecko/update/README.md)).
- **No way back to old versions.** The updater refuses a correctly signed file that is older than itself.
  Firefox compares its own version only, so Brizo builds in a number that also contains Brizo's version.
- **Proof before publishing.** On a Mac and on Windows, the real updater must refuse five kinds of wrong files
  and turn an old copy into exactly the new app. (On Windows the old updater program stays in the folder
  `tobedeleted` until the next update, because Windows cannot delete a running program.) Only then does the
  workflow publish, and browsers see it last. Every rehearsal does the same with a freshly compiled updater and a
  key that is gone afterwards.
- Automatic checks are on in both channels, twice a day, and can be changed in Settings. For all of Gecko's other
  decisions, Brizo stays a Firefox *Release*. Calling the build "beta" there would switch on telemetry.
- **Limits:** without a paid certificate from Apple or Microsoft, the first installation still shows a warning,
  and macOS may ask again for permissions such as the camera after an update, or want a permission before Brizo can
  replace itself (App Management). A copy in a folder that the user cannot change has to be updated by hand.
- **Not decided here:** a Beta on a public repository is a public release. D-023 (check of the name, and an owner
  and legal decision) still has to happen before the first one. *(Note of 2026-12-26: the owner published the first Beta on
  2026-12-25. No result of the name check is recorded, so it stays open.)*

## D-027 · 2026-12-25 · Accepted (owner request): Brizo's rules are defaults, not an administrator's policies
On the first Mac, every page of Settings said "Your browser is being managed by your organization". Firefox says that as
soon as it finds a file `policies.json`, and that is how `0.1.0-beta.1` switched telemetry off and installed uBlock Origin.
- **Not chosen:** hiding the sentence. Then a computer that an organization really manages would not say so either.
- **How:** Brizo has no `policies.json` any more. What it did is now done where Firefox has its own defaults:
  default preferences (`prefs/brizo-defaults.js`; the ones against telemetry, studies and changes from outside are
  locked), two small patches (0007, 0008), and a small component that installs uBlock Origin once
  (`additions/DefaultExtensions.sys.mjs`). It checks for Mozilla's signature and respects an administrator's veto.
- **What people gain:** they can now remove uBlock Origin as well, and it stays removed. Before, they could only switch
  it off. Every rule of Brizo stands in one readable file.
- **What is different, too:** `about:telemetry` opens again (it shows that nothing is collected). Firefox's short
  introduction in the translation panel appears once. The program `default-browser-agent.exe`, which belongs to
  Mozilla's installer and reports to Mozilla, is no longer in the Windows package.
- **The update from `0.1.0-beta.1`** needs help: Firefox leaves the folder `distribution/` out of the list of files that an
  update removes, so the old file would stay, and the notice with it. The update file names it explicitly now, and
  `prove_update.py` compares every single file with the new version before anything is published.
- The smoke test reads Settings in the running browser and fails if the sentence is there. A package with a
  `policies.json` is refused.

## D-028 · 2026-12-25 · Accepted (owner decision): Only the sailboat in the icon, and no stars for AI
Both come from the owner's test of `0.1.0-beta.1` on an M1 Mac. The dark box around the icon was rejected, and so were
Firefox's four-pointed stars.

**The icon** is the approved boat on a transparent background and nothing else, the same on macOS, Windows and Linux: no
plate, no box, no shadow. It fills the canvas up to the margin of 1/16 that BRAND_GUIDELINES describes. This replaces the
plates of D-024.
- **Private windows** have the same boat in one colour, `#1684D1`. White alone would vanish on a light task bar. This blue
  shows on both (contrast above 3:1).
- **Windows' start menu** gets transparent tiles as well.
- **macOS 26 and newer** put every icon that isn't a full square on a light grey plate of their own. The ways around it
  were tried with small apps on GitHub's Macs (macOS 26.7.3 and 27.0.1, 2026-12-25). While an app runs, the Dock and
  Cmd+Tab show the image that it sets itself, without a plate. Patch 0009 does that, also under badges and download
  progress *(note of 2026-12-26: it did not work in `0.1.0-beta.2`; see D-033)*. An icon that the user has chosen in the Finder stays.
  While Brizo is **closed**, macOS still draws its plate. To change that, an app needs a paid Apple certificate. Not
  chosen: setting an icon on the app's file. The strict check of the app's signature then fails, and when the app did it
  itself, the Dock showed the plate all the same.

**Stars:** Firefox marks everything about AI with a star. In Brizo, "AI controls" has three sliders, the chatbot a plain
speech bubble, and other places have a sign for what they are. `brizo_pictures.py` replaces the drawings, and stops the
build if a later Firefox brings a new picture with "sparkle" in its name. Google's own logo for Gemini stays: it is
another company's trademark, and it tells people which service they choose.

## D-029 · 2026-12-25 · Accepted (owner request): The Media Grabber is a part of the browser
A button in the toolbar counts the videos, sounds and files of the current tab. Its panel lists them, offers qualities and
languages, and shows the downloads. The button is one of the toolbar's default buttons, next to the downloads, and can be
moved or removed like the others.
- **Two halves.** The browser itself, in JavaScript, finds the media, reads the playlists, recognises DRM and saves
  ordinary files. The tested program in `features/media-grabber/` saves streams, and the videos that only yt-dlp finds.
  So the everyday part works at once on every computer, although most Macs have no Python 3.12.
- **Rules that exist twice** can drift apart. A test therefore asks both sides about 1,700 questions, taken from the
  Python tests, and compares every answer. Nothing is saved before both halves have found no DRM.
- **Helper programs** (yt-dlp, FFmpeg, aria2, Python) are not in the package. They would make it much bigger and bring
  other licences (aria2: GPL), and yt-dlp would need updates of its own, because it has to follow the websites. Settings ›
  Media Grabber shows what is there, gives one command for the rest, and later one that updates yt-dlp. Brizo installs
  nothing by itself, but finds new programs without a restart.
- **Files that play everywhere:** of several versions with the same height, the one in H.264 and AAC comes first, not the
  one with the highest bit rate. That would often be HEVC or AC-3, which many players can't play.
- **Downloads are ordinary downloads of the browser**, with its list, its progress button, and the marks that make macOS
  and Windows careful with files from the internet.
- **Limits on purpose:** no cookies for the helper programs, so nothing that needs a signed-in user. They are not started
  behind a proxy, because they would go around it. A private window has its own list, which disappears with it.
- Not an extension: it would need Mozilla's signature for every version and a manifest for native messaging in the system.
- **Startup:** the part that watches loads after the first window is there, the panel and everything behind it when
  somebody opens it. Measured on 2026-12-25 with a composed Brizo on Linux, two series of six starts each: the first
  picture appeared after 738 and 755 ms with the Media Grabber, and after 742 and 749 ms without it (medians). A switch
  in Settings turns it off completely.

**Update 2026-12-27:** D-034 replaces the two halves, the helper programs, and the limit that nothing can be saved that
needs a signed-in user. The rest still applies.

## D-030 · 2026-12-25 · Accepted (owner request): The Chrome extension bridge is a page of the browser, and the signature rule stays
`about:chrome-extensions` finds the Firefox edition of an extension, or shows what the Chrome version would do in Brizo and
converts it. Ways to it: the add-ons manager, a button on the pages of the Chrome Web Store, and `.crx` files that somebody
opens or drops in the add-ons manager.
- **The Firefox edition comes first.** It is signed, gets updates and works, so it stands above the report with one button.
  The answer comes from Mozilla's own list for people who change from Chrome. The browser loads the whole list and searches
  it on the computer. Mozilla only learns of an extension that it has, when the browser asks for the details.
- **No way to install converted packages.** They have no signature of Mozilla. An installer of Brizo's own for unsigned
  packages would be exactly the hole that the signature rule closes: malware could use it as well, and nobody would check
  or update what comes through it. The page says this openly, and leads to what is possible: Firefox's page for temporary
  add-ons, Mozilla's free signing, and a request to the developer.
- **No downloads from the Chrome Web Store.** Google's terms allow access only through its own interface ([sources](../features/crx-bridge/README.md#no-downloads-from-the-chrome-web-store)).
  Instead the page reads `.crx` files, and extensions that other browsers on the same computer have installed. For many
  people that is easier than finding a `.crx` file. If the owner wants downloads from the store, the terms have to be
  cleared first.
- **A fair report.** Many extensions look whether the browser has a function before they use it. Then they lose only this
  part, so the report says that and takes fewer points off. Real extensions showed the need: uBlock Origin's edition for
  Chromium runs in Brizo, but the first version of the report gave it 45 of 100 points. Now it gets 90.
- **JavaScript in the browser instead of the Python program**, for the same reason as in D-029: most Macs have no Python
  3.12. The Python version stays as the command line tool and the reference. Both share their tables, and a test compares
  their answers.
- **RSA by hand.** Firefox's cryptography refuses keys with 1,024 bits, and many extensions from Chrome's early years have
  one. The check needs no secret, only a power and a comparison with the complete expected block, so the page does this
  itself. The hash and the check of elliptic-curve signatures come from the browser.
- **Startup:** one small module registers the address and looks at the address of each new page. Everything else loads
  with the page.

## D-031 · 2026-12-26 · Accepted (within the owner's Task 005): A running Brizo without a compile, for every pull request
A real build takes hours. Until now, a mistake in the interface could show up only after a release, on the owner's
computer. That is how the dark box around the icon, the stars and the notice about an organization got into a Beta.
- **`engine/gecko/compose.sh`** lets Firefox's own build system make Brizo's whole interface, and Firefox's own packager
  put it together, but without a compiler. The compiled programs come from Mozilla's Firefox of the same version, after a
  check of the signature and the hash. The result starts as Brizo, with its own name and profile.
- **The workflow "Browser check"** does that on Linux, macOS and Windows for every pull request that changes the browser,
  and runs the same smoke test and the same gate as a release. It needs no secret, and it publishes nothing.
- **What it can't show** is everything that needs a compiler: the changes in C++ (the icon without a plate on macOS, the
  dark first window), the names and the icon in Windows' program file, the user agent, and Brizo's updater. The updater
  has the rehearsals, and all of it has the real build.
- **The rehearsals now also update the published Beta.** A rehearsal signs with a key that it has just made, and a
  published updater refuses that key, as it should. So the older app gets the new updater first. The release itself
  tries the real updater with the real key over the last Beta, before it publishes anything. That step would have failed
  for `0.1.0-beta.2`: the script that unpacks a Mac app asked the older version for the files of the new one. A
  rehearsal over the published Beta finds such mistakes in half an hour instead of three.
- **Firefox's mascot** was still in two places on Windows: an animation that never plays, and the empty PDF file behind
  the question "Open with". Both are gone from the package.

## D-032 · 2026-12-26 · Accepted (within the owner's Task 006): One build number, and a Beta must not want itself
On the owner's M1 Mac, `0.1.0-beta.2` found itself as an update after every restart, and loaded it again.
- **Cause:** a Firefox build writes the time of the build into its programs and into `application.ini`. On macOS, the
  build system makes that number anew at its end, after the programs are linked. So the programs of `0.1.0-beta.2` said
  `20261226075707`, and `application.ini` said `20261226081554`. The updater's manifest took the number of the file. A
  running browser knows only the number inside its program, and saw a build that was 19 minutes newer than itself, for
  ever. Windows has the same number in both places, and so no loop.
- **Fix:** the source step chooses one number, and every part of the build uses it (`MOZ_BUILD_DATE`, Firefox's own
  switch for this).
- **Guards, each of which would have stopped `0.1.0-beta.2`:** `updates.py` compares the numbers inside the programs with
  the file before it signs anything. The smoke test asks the running browser for its number, and the gate requires the
  answer. And `prove_update.py` lets the updated browser read the very manifest that will be published, through
  Firefox's own update check: it must not want it. So that this answer means something, the older version must want the
  same manifest, and the updated one must still want a build that is one second newer.
- **Not chosen:** a manifest with the number of the program. It would have hidden the difference instead of removing it.

## D-033 · 2026-12-26 · Accepted (within the owner's Task 006): Brizo cares for its own tile in the Dock
After the update to `0.1.0-beta.2`, the Dock on the owner's M1 Mac still showed the dark box of `0.1.0-beta.1`, also after
`touch` and `killall Dock`. The icon in the update was right: every pixel outside the boat is transparent, and the app has
no `Assets.car` and no `CFBundleIconName` that macOS would prefer. GitHub's Macs with macOS 15.8.3 and 26.7.3 showed the same
fault with the published files. It had two causes:

- **The closed app.** The Dock keeps a drawn picture of each tile and files it under the number of the tile (`GUID`). An
  update does not change that number, so the old picture stays for ever. These did **not** help: a new time or name of the
  icon file, a new registration of the app, moving it away and back, and a restart of the Dock. A tile with a new number
  gets a new picture. **Decision:** five seconds after the start, Brizo gives its own tile a new number and starts the Dock
  again, with Firefox's own code for that. It does so once for each new icon, and only if it has a tile, pinned or among
  the recent apps. Everything else in the Dock's settings stays. The price is that the Dock disappears for a moment.
- **The running app.** D-028 lets the app set its own image. macOS keeps it in a view of the tile, and Firefox removes
  every view when there is no badge and no download to show: soon after the start, and after every download. So nobody has
  ever seen that part of `0.1.0-beta.2`. It had been tried in a small app only. **Decision:** Firefox removes only its own
  view, and Brizo sets its image on every macOS.
- **What stays (D-028):** while Brizo is **closed**, macOS 26 and newer draw their light plate behind the boat. An
  `Assets.car` made from the boat, and an icon in Apple's new format with the background switched off, were tried as well:
  both got a plate.
- **Guard:** no value inside the app was wrong, only the screen. So `dock_check.py` takes pictures of a real Dock before a
  Beta is published: after the update there must be nothing behind the boat of the running app, and no old picture of the
  closed one. It rejects `0.1.0-beta.2` for both reasons, and accepts it with the new code.

## D-034 · 2026-12-27 · Accepted (owner request): The Media Grabber saves everything by itself
The owner tried `0.1.0-beta.2` on an M1 Mac: it did not work properly, and asked for FFmpeg and yt-dlp. The owner's rule is
one click, and nobody has to install anything.

**What was wrong.** Every stream went to a Python program, and from there to aria2 and FFmpeg. These get no cookies, so many
websites refused them. Facebook and Instagram load pictures and sound as two files, and the panel showed two entries that
were of no use. YouTube's player gets its answers in a format of its own, which nothing recognised.

**Decision: the browser does all of it, with code of its own in JavaScript.**
- **Loading.** The browser asks for every piece in the session of the page: with its cookies, its referrer and its
  container. Such a request can do no more than the page itself. So people can save what they can watch, also signed in,
  and the session never leaves the browser.
- **Putting together.** Away from the main thread, `content/media/` reads MPEG-TS, MP4, WebM, AAC, MP3 and Dolby Digital,
  takes off the simple encryption that is a part of HLS (AES-128, with a key for everybody), and writes one ordinary MP4
  file. Pictures and sound are copied as they are. So nothing gets worse, and it takes no longer than loading.
- **Players with a protocol of their own.** A hidden browser opens the page once more, in the same session, and the page's
  own player plays the video there without sound. Brizo keeps the pieces that the player hands to the browser, and jumps
  ahead as soon as one has arrived. No protocol is taken apart, no signature computed, no other app imitated.
- **One quality in one file.** Such players often begin with a low quality and change it later, so parts of the video arrive
  twice, and others only in the wrong quality. Brizo asks the player for the quality that somebody has chosen, lets it load
  once more what is missing, and takes the best piece for every moment. The player's own choice for the next video stays as
  it was.
- **The list.** What plays now comes first, with a button for every quality and one for the sound. Pictures and sound that
  belong together are one entry. What a page has only loaded in advance is behind "more on this page", and the button in
  the toolbar does not count it.
- **DRM.** The rules of D-029 stay as they are, and a test still compares them with the Python version. Every file is checked
  once more while it is saved, and nothing of a protected one stays. If a player asks for the keys of a DRM system, the
  tab counts as protected, and the hidden browser stops as well.

**Not chosen**
- **FFmpeg and yt-dlp in the package**, or loaded in the background. They would need the cookies, which must not leave the
  browser. They would bring other licences and make the package much bigger, and yt-dlp would often need updates of its
  own, because websites change. FFmpeg is also a large program in C that reads files of strangers. In Brizo's own code,
  which is JavaScript, a damaged file can't write over the memory of the program, and it can't demand more memory than a
  fixed limit.
- **FFmpeg as WebAssembly.** It can only put pieces together. Finding, loading and checking them, which is most of the
  work, would be the same.
- **MP3.** Websites send AAC or Opus. "Sound" copies that into an `.m4a` file. Turning it into MP3 would only lose quality.

**What stays of the program in `features/media-grabber/`:** people who have yt-dlp can still ask it for the video of a page.
Only they see that button. For everybody else, it is the second version of the rules in the tests.

**Limits:** no live streams, no subtitles, no manifests with several periods. Some websites send sound as Opus: such an
`.m4a` file plays in browsers, but not in every music program. And a website can change its player at any time.

**Evidence.** On 2026-12-27 and 2026-12-29, GitHub's computers saved videos and sounds from more than 20 real websites,
among them Facebook, Instagram, TikTok, X and Threads ([list](../features/media-grabber/README.md#test-matrix)). **YouTube
could not be tried:** it asks such computers to sign in, "to confirm you're not a bot". The same way of saving worked in the
tests and on TikTok, but only the owner's Mac can show whether it works on YouTube. `media_checks.py` brings a small website
that is as difficult as the large ones, saves its videos, sounds and images in the running browser on Linux, macOS and
Windows, plays every new film, and compares it with the original, picture by picture.

## D-035 · 2026-12-27 · Accepted (owner request): A PIN lock for each profile, which is honest about its limits
Off until somebody sets a PIN. [PIN_LOCK.md](PIN_LOCK.md) says how to use it, how it works, and what it can't do.
- **A window of its own, not a cover.** Something that lies over every window would have to win against each shortcut, menu,
  dialog and developer tool of Firefox, also after every update. Instead, one lock window opens in the place of the browser
  window, and the system takes all others from the screen. They get no input, and new ones are hidden as they open. At the
  start there is nothing to hide yet: the lock comes before the first window and before the last session.
- **It doesn't encrypt the profile, and says so.** A PIN has few digits. With the file at hand, a program has tried all PINs
  of 4 digits in less than an hour, although one try takes a quarter of a second. Encryption would only look safe. Files are
  the job of the computer's account and its disk encryption, and saved passwords have Firefox's Primary Password.
- **No PIN for emergencies.** Who forgets it goes on with another profile, or deletes `pin-lock.json` and keeps everything.
  Whoever can do that could also read the files.
- **Waiting instead of blocking:** 30 seconds after the fifth wrong PIN, and up to an hour later. A try counts before its
  result is known, and neither a restart nor another clock helps.
- **What goes on behind it:** downloads, music, open pages. Links from other programs wait. Closing the window ends Brizo.
- **All windows come back as they were.** For that, macOS has rules that nobody can see from inside the browser. A window in
  full screen has a space of its own there, and macOS goes to it when the window appears again. A window that opens in such a
  space gets full screen as well. And "Quit" in the menu can belong to any window, also to a hidden one. So the lock goes to
  a desktop first, waits while a window is changing, and goes back to the window that was in front.
- **Ways around it that Firefox has** are closed: "Refresh", a copied profile and a backup keep the lock, and a start without
  a screen ends at once.
- **Later, if wanted:** Touch ID and Windows Hello.
- **Guard:** `lock_checks.py` tries to get past the lock in the running browser. `lock_screen_check.py` asks Linux, macOS and
  Windows which windows are really on the screen, because a value inside of the browser can't prove that (D-033).

## D-036 · 2026-12-27 · Accepted (owner request): Support Brizo begins with what is free
The owner found the page ugly and asked for a star on GitHub. The new one thanks people in two sentences next to the
sailboat. Then comes one highlighted card for the star, which costs nothing, and below it three equal cards for GitHub
Sponsors, Patreon and Ko-fi. All icons are drawn for Brizo as vectors, in the colours of Brizo Dark and Brizo Light. They are
signs for what people do there (a heart, a calendar, a cup), not the logos of these companies. The star is the one of
GitHub's button, not a sign for AI (D-028). The whole card is a link, and it can be reached with the keyboard.
