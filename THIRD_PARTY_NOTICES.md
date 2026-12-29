# Third-Party Notices

Brizo's own code and documentation are licensed under the
[Mozilla Public License 2.0](LICENSE) (decision D-021). This file lists the
third-party work that Brizo builds on, configures, or plans to use. Each item
keeps its own licence. This is a summary, not legal advice.

**No third-party source code or binary is stored in this repository.** The one
exception is glyph outlines from the Inter font inside the README artwork
(see "Repository tooling").

## 1. Included in Brizo builds

### Mozilla Firefox / Gecko

| | |
| --- | --- |
| Licence | MPL-2.0, plus the licences of the third-party code inside the Firefox source tree |
| Source | Official release source archive from `archive.mozilla.org`. The exact version and SHA-256 are pinned in [`engine/gecko/`](engine/gecko/README.md) |
| How it is used | Downloaded and verified at build time, then compiled with Brizo's overlay. Upstream files are not copied into this repository |
| Full notices | `toolkit/content/license.html` in the source tree; shown inside the browser at `about:license` |

Brizo changes how Firefox is branded and configured. Under MPL-2.0, changed MPL
files stay under MPL-2.0 and their source stays available: Brizo's overlay and
patches are in [`engine/gecko/`](engine/gecko/README.md).

**Trademarks.** Brizo is an independent project. It is not affiliated with,
sponsored by or endorsed by Mozilla. "Firefox", "Mozilla" and the Firefox logo
are trademarks of the Mozilla Foundation. Brizo builds do not use Mozilla's
official branding.

## 2. Installed by default, not bundled

### uBlock Origin

| | |
| --- | --- |
| Licence | GPL-3.0 |
| Author | Raymond Hill and contributors, <https://github.com/gorhill/uBlock> |
| How it is used | On first launch, Brizo installs the **unmodified package signed by Mozilla** from addons.mozilla.org, the way a user would. The browser verifies the signature |
| Bundled with Brizo? | No. It is not in this repository or in the build. It is a separate add-on, and the user can turn it off or remove it |

uBlock Origin is not affiliated with Brizo.

## 3. Used if they are installed, not bundled (Media Grabber)

The [Media Grabber](features/media-grabber/) needs none of these programs: from `0.1.0-beta.3` on, Brizo's own code loads
media and puts them together. Brizo does **not** bundle, download or install them. If somebody already has yt-dlp, the
Media Grabber can also ask it for the video of a page, and runs it as a separate program. If Brizo ships any of them
later, each one will be a separate executable with its licence text and a source offer.

| Tool | Licence | Use |
| --- | --- | --- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense (source). The project's prebuilt PyInstaller binaries are GPL-3.0-or-later | Finding and loading the video of a page, without DRM |
| [FFmpeg](https://ffmpeg.org/) | LGPL-2.1-or-later by default; GPL-2.0-or-later when built with `--enable-gpl` | yt-dlp puts pictures and sound together with it |
| [Python](https://www.python.org/) 3.12 or newer | PSF-2.0 | Runs Brizo's own program that directs yt-dlp |
| [aria2](https://github.com/aria2/aria2) | GPL-2.0-or-later, with an OpenSSL linking exception | Only for the program in [`features/media-grabber/`](features/media-grabber/) when it is used without the browser |

## 4. Repository tooling (not part of the browser)

| Component | Version | Licence | Use |
| --- | --- | --- | --- |
| `@resvg/resvg-js` | 2.6.2 | MPL-2.0 | Renders README artwork to PNG |
| `opentype.js` | 1.3.4 | MIT | Converts text to outlines |
| Inter, via `@fontsource/inter` | 5.2.8 | SIL OFL-1.1 | Text in the README artwork, as outlined glyphs |
| `websockets` | 15.0.1 | BSD-3-Clause | CI only: browser smoke test |
| `psutil` | 7.0.0 | BSD-3-Clause | CI only: memory and disk sampling |
| `sccache` | see the workflows | Apache-2.0 | CI only: compiler cache |

GitHub Actions and Mozilla's build toolchains (MozillaBuild, clang, Rust) also run
in CI, and the browser check runs Mozilla's official Firefox with Brizo's interface.
They are not redistributed with Brizo.

## 5. Not covered by Brizo's licence

- The **name "Brizo"**. MPL-2.0 grants no trademark rights (section 2.3), and the
  name has no trademark clearance (decisions D-014 and D-023).
- The **provisional sailboat mark** in the README banner. Its provenance and usage
  rights are unresolved, so no licence is offered for it. See
  [docs/BRAND_PROVENANCE.md](docs/BRAND_PROVENANCE.md).
