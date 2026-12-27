# Feature Requirements

Brizo is built on Gecko and tracks Firefox Release (D-020). That changes what each
requirement needs, so every table has a status:

| Status | Meaning |
| --- | --- |
| **Gecko** | The Firefox base already provides it. Brizo adds no code of its own |
| **In the browser** | Part of a Beta, and checked in CI. Not tested enough on real computers |
| **In progress** | Some of it is in the browser, some of it is missing |
| **Planned** | Agreed goal, not started |
| **Research** | Feasibility unknown |

**No requirement is complete.** On a physical device, only an M1 Mac was tried so far, and not completely.
"Gecko" describes the base, not a tested Brizo release.

Priority: **P0** first usable build · **P1** early beta · **P2** later.

## A. Dual extension ecosystem

Firefox add-ons are the native ecosystem. Chrome extensions are a best-effort
second one, through the Phase 5 **`.crx` Compatibility Bridge**. (Before D-020 this
section assumed a Chromium base, with the priorities the other way round.)

| ID | Requirement | Priority | Status | Notes |
| --- | --- | --- | --- | --- |
| EXT-1 | Run Chrome extensions that have no Firefox edition | P2 | In progress | The [bridge](../features/crx-bridge/) checks an extension, reports what won't work and converts it. The result can only be tried as a temporary add-on, because it has no signature (D-030). All shims are still missing. See the boundaries below |
| EXT-2 | Install and run Firefox WebExtension add-ons | P0 | Gecko | Manifest V2 and V3, including blocking `webRequest`, so uBlock Origin runs at full strength |
| EXT-3 | Unified extension manager UI | P1 | Planned | One list, one permission model. Converted extensions carry a visible label |
| EXT-4 | Chrome Web Store integration | P2 | In progress | A button on the store's pages checks the extension. Brizo loads no packages from the store, because its terms don't permit it (D-030) |
| EXT-5 | Mozilla Add-ons (AMO) integration | P0 | Gecko | Nobody has read Mozilla's terms for third-party browsers yet. That stays open |
| EXT-6 | Local CRX / XPI install | P2 | XPI: Gecko · CRX: convert only | XPI files must be signed. A converted CRX isn't, so Brizo saves it and explains what is possible. Signature checks are never turned off, and there is no way around them (D-030) |
| EXT-7 | Manifest V2 / V3 compatibility analysis | P1 | In progress | The page `about:chrome-extensions` shows what is missing or different, with a score. Adjusted with about 300 real extensions, eight of which ran after the conversion. Packages from the store itself are not tested yet |
| EXT-8 | Secure, transparent permission prompts | P0 | Gecko | No silent permission escalation. The bridge offers the Firefox edition first, with the browser's usual question |

Acceptance: compatibility is measured against a published test list of real
extensions. No "works with all extensions" claim.

### Chrome compatibility boundaries

Taken from the WebExtension API schemas in the Firefox 161.0 source tree.

| Class | What it means | Examples |
| --- | --- | --- |
| **Native on Gecko** | The same API exists; at most small differences | `action`, `alarms`, `bookmarks`, `commands`, `contextMenus`, `cookies`, `declarativeNetRequest`, `downloads`, `history`, `notifications`, `scripting`, `storage`, `tabs`, `tabGroups`, `userScripts`, `webNavigation`, `webRequest`, `windows` |
| **Shimmable** | Gecko has an equivalent with a different shape, so conversion or a small adapter is needed. The conversion exists, the adapters don't | Converted: MV3 `background.service_worker` → `background.scripts`, `side_panel` → `sidebar_action`. Needs an adapter: `sidePanel` functions → `sidebarAction`; Chrome `proxy` settings → Firefox `proxy`; `declarativeContent`; `tts` |
| **Unsupported** | No Gecko equivalent, or it depends on Google services | `identity.getAuthToken` (Google sign-in), `gcm`, `debugger`, `offscreen`, `enterprise.*`, `tabCapture`, `desktopCapture`, ChromeOS-only APIs |

A converted extension may still fail for reasons that no manifest check can see, such as code
that expects Chrome-only web platform features. The report is a prediction, not a guarantee.

## B. Built-in privacy engine

v0.1 relies on two existing parts: Gecko's Enhanced Tracking Protection in Strict mode, and
the unmodified, Mozilla-signed uBlock Origin add-on, which Brizo installs on first launch. Both are Brizo's own default
settings, not an administrator's policies (D-027). A native Brizo engine stays a Phase 4 question.

| ID | Requirement | Priority | Status | v0.1 approach |
| --- | --- | --- | --- | --- |
| PRV-1 | Network ad & tracker blocking, on by default | P0 | In the browser | ETP Strict + uBlock Origin |
| PRV-2 | EasyList / EasyPrivacy filter syntax compatibility | P0 | In the browser | uBlock Origin |
| PRV-3 | Cosmetic (element-hiding) filtering | P1 | In the browser | uBlock Origin |
| PRV-4 | Custom filter lists and custom rules | P1 | In the browser | uBlock Origin |
| PRV-5 | Per-site protection toggle and status UI | P0 | In the browser | Gecko's shield panel; uBlock Origin's popup |
| PRV-6 | Element picker | P2 | In the browser | uBlock Origin |
| PRV-7 | Popup blocking | P0 | Gecko | On by default upstream |
| PRV-8 | Advanced-user controls (dynamic filtering-style) | P2 | In the browser | uBlock Origin's advanced mode |
| PRV-9 | Filter list updates over HTTPS with integrity checks | P0 | Planned | uBlock Origin fetches its lists over HTTPS; extra integrity checks are not evaluated |
| PRV-10 | Global Privacy Control on, upstream telemetry and studies off | P0 | In the browser | Default preferences; those against telemetry and studies are locked |

Later building block to evaluate: Brave `adblock-rust` (MPL-2.0) as an optional native layer.

## C. Integrated Media Grabber, "Download Anything" (Phase 6)

The [Media Grabber](../features/media-grabber/) is a part of the browser from `0.1.0-beta.2` on. From `0.1.0-beta.3` on, it
does everything itself, and nobody has to install anything ([D-034](DECISIONS.md)). It was tried on GitHub's Linux, macOS and
Windows computers with real websites, among them Facebook, Instagram, TikTok and X
([test matrix](../features/media-grabber/README.md#test-matrix)). YouTube could not be tried there.

| ID | Requirement | Priority | Status | Notes |
| --- | --- | --- | --- | --- |
| MED-1 | Detect video / audio / image resources on a page | P1 | In the browser | From response types, addresses, contents, what plays, and the data that some websites write into their pages |
| MED-2 | Direct file download | P1 | In the browser | An ordinary download of the browser, with the session of the page |
| MED-3 | HLS & DASH download for authorised, non-DRM media | P1 | In the browser | The browser loads the pieces and puts them together. For players with a protocol of their own, a hidden browser plays the video and keeps its pieces. **DRM is refused**; [what counts as DRM](../features/media-grabber/README.md#what-counts-as-drm). Live streams: Planned |
| MED-4 | Quality selection; audio-only extraction | P1 | In the browser | One entry for a video, with a button for every quality and one for the sound |
| MED-5 | Bulk image download | P2 | Planned | The panel lists the images of a page. They are saved one by one |
| MED-6 | Queue with pause / resume / retry | P1 | In the browser | Not across a restart of the browser |
| MED-7 | Parallel segmented downloads where servers allow | P2 | In the browser | Six pieces at a time, for streams and for files that are put together. A single file that needs no work comes through one connection |
| MED-8 | Audio + video merge; optional local conversion | P2 | In progress | Merge: in the browser, without encoding again. Conversion to other formats: Planned |

Hard rule: **no DRM circumvention, no bypassing access controls.** Only non-DRM media
that the user is entitled to save.
Only yt-dlp is still a separate program. It is an extra for people who have it, and not bundled
([licences](../THIRD_PARTY_NOTICES.md)).

## D. Lightweight performance

| ID | Requirement | Priority | Status |
| --- | --- | --- | --- |
| PERF-1 | Automatic tab sleeping with exclusions | P0 | Planned |
| PERF-2 | Smart tab discarding under memory pressure | P1 | Gecko (tab unloading), switched on by Brizo's defaults |
| PERF-3 | Lazy session restore | P0 | Gecko |
| PERF-4 | Reduced / on-demand background services | P1 | In progress (telemetry, studies and promotions off) |
| PERF-5 | Battery-aware behaviour | P2 | Planned |
| PERF-6 | Efficient extension execution (suspend idle background pages) | P2 | Gecko, for event-page extensions |
| PERF-7 | Reproducible benchmark suite before any public performance claim | P1 | Planned |

Constraint: sandboxing, site isolation, certificate validation and other
security protections are **never** reduced to save resources.

## E. Desktop experience

| ID | Requirement | Priority | Status |
| --- | --- | --- | --- |
| UX-1 | Horizontal tabs | P0 | Gecko |
| UX-2 | Vertical tabs | P1 | Gecko |
| UX-3 | Tab groups | P1 | Gecko |
| UX-4 | Workspaces | P2 | Planned |
| UX-5 | Session management | P1 | Gecko (basic); more is Planned |
| UX-6 | Bookmarks & history | P0 | Gecko |
| UX-7 | Profiles | P1 | Gecko. In the browser: an optional [PIN lock](PIN_LOCK.md) for each profile ([D-035](DECISIONS.md)) |
| UX-8 | Password manager | P1 | Gecko |
| UX-9 | Light & dark themes, customisation | P0 | In the browser: Brizo Dark (default) and Brizo Light ([D-025](DECISIONS.md)). More themes: Gecko |
| UX-10 | Picture-in-picture | P1 | Gecko |
| UX-11 | Split-screen browsing | P2 | Gecko (split view, on by default in Firefox 161.0) |
| UX-12 | Advanced download manager | P1 | In progress (see section C) |
| UX-13 | Optional userscript manager | P2 | Available through add-ons; built-in is Planned |
| UX-14 | Secure, signed automatic updates | P0 | In the browser for macOS arm64 and Windows x64: Firefox's updater with Brizo's own keys, channels and address ([D-026](DECISIONS.md)). A real M1 Mac updated itself to `0.1.0-beta.2` on 2026-12-26. **Test builds do not update themselves** |

New features must be justified against the lightweight philosophy.
