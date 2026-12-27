# Roadmap

> Phases that are not marked done are **plans, not commitments**. Their order and
> scope may change. No dates are promised.
>
> "In CI" means verified by automated checks on GitHub-hosted runners. On a physical
> device, only an M1 Mac was tried so far, and not completely, so **no platform is supported**.
>
> Phases 3 to 7 move forward side by side: each has a first version in the Beta, and none has reached its exit
> criteria yet.

| Phase | Name | Goal | Exit criteria | Status |
| --- | --- | --- | --- | --- |
| 0 | Foundation & branding | Docs, rules, brand system, README, continuity | Task 001 PR approved by owner | **Done** (Task 001) |
| 1 | Engine feasibility | Choose a foundation that can be built and maintained on free infrastructure | Written study plus at least one experimental CI build attempt, owner decision recorded | **Done** (Tasks 002–003). Gecko, tracking Firefox Release: [D-020](DECISIONS.md) |
| 2 | Free CI build pipeline | Reproducible unbranded builds on GitHub-hosted runners for the first target | Downloadable test artifact for macOS Apple Silicon | **Done in CI** (Task 003): Linux x64, macOS arm64 and Windows x64 all built and passed the gate. [Evidence](research/GECKO_BUILD_EXPERIMENT.md) |
| 3 | Core browsing prototype | Branded browser: tabs, navigation, bookmarks, history, themes, updates design | Owner can browse daily-test sites on macOS arm64 | **In progress.** In the first Beta: the sailboat, Brizo Dark and Brizo Light, own profile, privacy defaults, signed updates. Open: the owner's [checklist](OWNER_TEST_CHECKLIST.md) |
| 4 | Privacy engine | Default network and cosmetic blocking, per-site controls | Passes a documented blocking test set | **First version** in the Beta: Gecko's Strict tracking protection and uBlock Origin. Open: a blocking test set, and the question of a native engine |
| 5 | Extension ecosystem | Firefox add-ons natively, plus a best-effort Chrome `.crx` Compatibility Bridge | Published compatibility matrix of tested extensions | **First version** in `0.1.0-beta.2` ([D-030](DECISIONS.md)): Firefox add-ons natively, and the page `about:chrome-extensions`, which finds the Firefox edition or checks and converts the Chrome package ([bridge](../features/crx-bridge/)). Open: the adapters for missing functions, and a published list of tested extensions |
| 6 | Media Grabber, "Download Anything" | Detection, queue, HLS/DASH (non-DRM), merge | Documented test matrix | **Second version** in `0.1.0-beta.3` ([D-034](DECISIONS.md)): one click, and nothing to install. The browser loads and puts together everything without DRM ([Media Grabber](../features/media-grabber/)), and a [test matrix](../features/media-grabber/README.md#test-matrix) lists real websites on Linux, macOS and Windows. Open: YouTube on a real computer, live streams, subtitles |
| 7 | Public beta | Windows x64 and Linux x64 builds, signed updates, security review | Owner approval for a public pre-release; name check done ([D-023](DECISIONS.md)) | **Started.** [`0.1.0-beta.1`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.1) is public since 2026-12-25 for macOS arm64 and Windows x64, with signed updates ([D-026](DECISIONS.md)). [`0.1.0-beta.2`](https://github.com/ish4ra/Brizo/releases/tag/v0.1.0-beta.2) was the first update. `0.1.0-beta.3` repairs its two faults on macOS (D-032, D-033), and brings a [PIN lock](PIN_LOCK.md) for profiles (D-035). Open: Linux x64, a security review, the name check |

Platform order: macOS Apple Silicon → Windows x64 → Linux x64 → remaining targets.

## Key risks

- **Build cost.** A cold Gecko compile took between 37 minutes (macOS #2) and 2.5 hours
  (Windows #4) on free runners, and one slower macOS runner did not finish within the 290-minute
  limit of a single job (macOS #1).
  Mitigations: staged jobs and a compiler cache kept between runs. With 55 % of its compiles from the
  cache, the second Brizo build on macOS was 9 minutes faster (95 instead of 104). A build with a full
  cache has not been measured yet.
- **Security updates.** Firefox gets new releases about every four weeks, and dot releases in
  between. Brizo must follow them quickly. The Betas still use Firefox 161.0.1, because GitHub's Macs can't build
  Firefox 162 yet ([details](DEVELOPMENT_STATE.md#upstream-version)). Brizo's updater brought its first update
  to the owner's Mac on 2026-12-26.
- **macOS distribution** without a paid Apple Developer membership means
  ad-hoc signed builds. So macOS warns at the first start, may ask before Brizo updates itself, and puts a light plate
  behind the icon while Brizo is closed ([D-028](DECISIONS.md)).
- **Dual extension support** is technically hard on any single engine. Chrome support stays
  best effort ([boundaries](FEATURE_REQUIREMENTS.md#chrome-compatibility-boundaries)).
- **Brand rights** unresolved (see [BRAND_PROVENANCE.md](BRAND_PROVENANCE.md)). D-023 asks for a check of the name
  against USPTO TSDR serial 98131038 before a public release. No result of such a check is recorded in this repository.
