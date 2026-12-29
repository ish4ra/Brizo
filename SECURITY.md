# Security Policy

## Current status

Brizo is a **public Beta for testing** ([Releases](https://github.com/ish4ra/Brizo/releases)).
It is built from Firefox 161.0.1 and lacks the security fixes of Firefox 162
([why](docs/DEVELOPMENT_STATE.md#upstream-version)). Please don't use it for banking
or important accounts.

A Beta updates itself, and accepts only files with Brizo's signature
([D-026](docs/DECISIONS.md)). Test builds from GitHub Actions never update
themselves. They are meant for the project owner.

A vulnerability in Firefox itself should go to
[Mozilla's security team](https://www.mozilla.org/security/), not to Brizo.

## Reporting a vulnerability

If you find a security problem in Brizo's own parts of the browser (for example
the Media Grabber, the PIN lock, the page for Chrome extensions or the updates), or in
the build scripts, CI workflows or a dependency, please report it privately using
GitHub's **"Report a vulnerability"** button (private security advisories)
on the repository's *Security* tab. Do not open a public issue.

Please include the affected file or component, reproduction steps and impact.
The project is maintained by volunteers, so response times are best-effort.

## Security principles

- Sandboxing, site isolation, certificate validation, extension signature checks
  and update signature verification are never disabled or weakened, including to
  save memory.
- Upstream engine security fixes must be tracked and shipped promptly.
- Extensions run under an explicit, least-privilege permission model.
- No secrets in the repository. CI uses GitHub's encrypted secrets only when
  necessary, with minimal workflow `permissions`.

## Supported versions

| Version | Security fixes |
| --- | --- |
| The newest Beta | Yes, as an update inside the browser. As fast as volunteers can, without a promise |
| Older Betas and test builds | No. Please update to the newest Beta |
