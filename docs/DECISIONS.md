# Decision Log

Format: ID · date · status (**Accepted** / **Proposed** / **Pending**) · decision · rationale.
Never delete entries. Supersede them with a new entry instead.

## D-001 · 2026-11-24 · Accepted: Project identity
Name **Brizo**, product name **Brizo Browser**. Working tagline
*Fast. Private. Lightweight. Open.* is **Proposed** (owner approval pending).
Trademark clearance not done (see D-004).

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

## D-005 · 2026-11-24 · Pending: Project licence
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

## D-009 · 2026-11-24 · Pending: Browser foundation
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
