# Contributing to Brizo

Thank you for your interest. Brizo is in **Phase 3 (core browsing prototype)**:
a Gecko-based build pipeline exists, and there is no public release. The most
valuable contributions right now are:

- Feedback on the [vision](docs/PROJECT_VISION.md), [requirements](docs/FEATURE_REQUIREMENTS.md) and [roadmap](docs/ROADMAP.md).
- Reviews of the [build pipeline](engine/gecko/README.md): correctness, security, free-runner limits.
- Documentation fixes.

## Before you start

1. Open an issue to discuss anything non-trivial.
2. Read [`CLAUDE.md`](CLAUDE.md). Its honesty, security and branding rules apply to human contributors too.
3. Check open pull requests and branches. `main` is not always the newest work.

## Pull requests

- Branch from the latest relevant branch. Never push to `main` directly.
- Keep changes focused and commits descriptive.
- Do not describe planned features as implemented, and do not add benchmarks
  or compatibility claims without reproducible evidence.
- Do not add proprietary assets (logos, icons, fonts) from other browsers or vendors.
- Do not add the Brizo logo to further tracked files while its provenance is unresolved
  ([BRAND_PROVENANCE.md](docs/BRAND_PROVENANCE.md)). Builds draw their icons from the published hero.
- Generated assets in `assets/readme/` must come from `scripts/brand/`; run
  `npm run build:readme && npm run validate` in `scripts/brand/`.
- Pull requests are merged only with owner approval.

## Licence of contributions

Brizo is licensed under the [Mozilla Public License 2.0](LICENSE) (D-021). By
submitting a contribution you agree that it is released under MPL-2.0, and you
confirm that you have the right to submit it. If you add third-party work,
name its source and licence and update
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Security issues

Please do **not** open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).
