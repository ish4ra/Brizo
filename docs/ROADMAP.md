# Roadmap

> Phases that are not marked done are **plans, not commitments**. Their order and
> scope may change. No dates are promised.
>
> "In CI" means verified by automated checks on GitHub-hosted runners. On a physical
> device, only the first start of one build was tested (M1 Mac), so **no platform is supported**.

| Phase | Name | Goal | Exit criteria | Status |
| --- | --- | --- | --- | --- |
| 0 | Foundation & branding | Docs, rules, brand system, README, continuity | Task 001 PR approved by owner | **Done** (Task 001) |
| 1 | Engine feasibility | Choose a foundation that can be built and maintained on free infrastructure | Written study plus at least one experimental CI build attempt, owner decision recorded | **Done** (Tasks 002–003). Gecko, tracking Firefox Release: [D-020](DECISIONS.md) |
| 2 | Free CI build pipeline | Reproducible unbranded builds on GitHub-hosted runners for the first target | Downloadable test artifact for macOS Apple Silicon | **Done in CI** (Task 003): Linux x64, macOS arm64 and Windows x64 all built and passed the gate. [Evidence](research/GECKO_BUILD_EXPERIMENT.md) |
| 3 | Core browsing prototype | Branded browser: tabs, navigation, bookmarks, history, themes, updates design | Owner can browse daily-test sites on macOS arm64 | **In progress** (Task 004, v0.1). In CI: branding overlay, own profile, privacy defaults. Written, not built yet: the sailboat icons, Brizo's colours, signed updates |
| 4 | Privacy engine | Default network and cosmetic blocking, per-site controls | Passes a documented blocking test set | Planned. v0.1 starts with Gecko's Strict tracking protection and uBlock Origin |
| 5 | Extension ecosystem | Firefox add-ons natively, plus a best-effort Chrome `.crx` Compatibility Bridge | Published compatibility matrix of tested extensions | Planned. The [bridge core](../features/crx-bridge/) exists with tests (Task 004), **not connected to the browser** |
| 6 | Media Grabber, "Download Anything" | Detection, queue, HLS/DASH (non-DRM), merge | Documented test matrix | Planned. The [core](../features/media-grabber/) exists with tests (Task 004), **not connected to the browser** |
| 7 | Public beta | Windows x64 and Linux x64 builds, signed updates, security review | Owner approval for a public pre-release; name check done ([D-023](DECISIONS.md)) | Planned. The updater and the release workflow for macOS and Windows are written ([D-026](DECISIONS.md)); no Beta exists |

Platform order: macOS Apple Silicon → Windows x64 → Linux x64 → remaining targets.

## Key risks

- **Build cost.** A cold Gecko compile took between 37 minutes (macOS #2) and 2.5 hours
  (Windows #4) on free runners, and one slower macOS runner did not finish within the 290-minute
  limit of a single job (macOS #1).
  Mitigations: staged jobs and a compiler cache kept between runs. With 55 % of its compiles from the
  cache, the second Brizo build on macOS was 9 minutes faster (95 instead of 104). A build with a full
  cache has not been measured yet.
- **Security updates.** Firefox gets new releases about every four weeks, and dot releases in
  between. Brizo must follow them quickly. Its updater is written, but has not brought an update to anybody yet.
- **macOS distribution** without a paid Apple Developer membership means
  unsigned or ad-hoc signed test builds, so Gatekeeper prompts are expected.
- **Dual extension support** is technically hard on any single engine. Chrome support stays
  best effort ([boundaries](FEATURE_REQUIREMENTS.md#chrome-compatibility-boundaries)).
- **Brand rights** unresolved (see [BRAND_PROVENANCE.md](BRAND_PROVENANCE.md)). The name must be
  checked against USPTO TSDR serial 98131038 before any public release (D-023).
