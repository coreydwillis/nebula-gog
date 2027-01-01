# Maintenance and unattended work

## Access checked on 2026-12-22

The maintainer's GitHub CLI login has repository admin access and `repo` and
`workflow` scopes. It can push branches, open pull requests, manage Actions,
merge, and create tags and releases. No additional GitHub token is needed for
these operations. Keep credentials in the OS credential store.

Actions is enabled. Secret scanning, secret push protection, and Dependabot
security updates are enabled. The default branch requires the `linux`, `macos`,
and `windows` checks, resolved conversations, and one code owner review.
Administrators are exempt from that review rule. Auto-merge is currently disabled.
Keep branch protection in place. An authorized maintainer can merge after checking
all results; enabling auto-merge alone would still leave the review requirement.

## What runs automatically

- CI runs the shared tests on Windows, macOS, and Linux, builds the native apps,
  and tests the Windows installer and navigation. It also runs weekly and can be
  started with **Run workflow**.
- Platform parity checks source evidence, builds the native frontends, captures
  Linux, macOS, and Windows game pages, and builds the Flatpak. Evidence checks do not prove that
  a live GOG operation succeeds or that every layout is accessible.
- Security analysis runs CodeQL for Python, C#, and GitHub Actions on pull requests,
  main, and weekly. Swift, shell scripts, third-party binaries, and live account
  behavior still need separate review. A successful analysis job means the scan
  completed; inspect its alerts before merging.
- Dependabot checks Actions monthly and Windows NuGet dependencies weekly.
- A `v*` tag runs the release workflow. It publishes only after all three packaging
  jobs succeed. Tags containing `-` produce prereleases. A manual workflow run
  builds packages without publishing a release.

## Setup that needs the maintainer

For the exact signing setup, environment variables and secrets, see
[Release signing](signing.md). Signing remains disabled until configured.

| Goal | Required setup | Current limitation |
| --- | --- | --- |
| Live GOG integration checks | Sign in through Nebula's GOG login on a test account with representative owned games. Use disposable saves and games for write tests. | Unit tests use fixtures and mocks; never put a GOG password, refresh token, or account store in Actions secrets or issue reports. |
| Trusted macOS distribution | Apple Developer membership, Developer ID Application certificate, and notarization credentials, stored through GitHub environment secrets when signing is implemented. | The current build uses ad-hoc signing. Certificate import, notarization, and stapling still need implementation. |
| Trusted Windows distribution | A code-signing certificate or signing service, with its credential stored through GitHub environment secrets when signing is implemented. | The current build does not use Authenticode signing. |
| Native visual and game tests | macOS hardware, a Linux desktop or Steam Deck, and Windows, with representative native, Wine/Proton, DOSBox, and multiplayer games. | Hosted builds and screenshots do not establish real game compatibility. |
| Scheduled Codex fixes | A separately configured Codex scheduled task with this checkout, network access, and the existing GitHub CLI credential available. | Weekly GitHub workflows detect regressions; they do not start a Codex session or implement fixes. |

No settings change is needed to continue normal development, merge as an authorized
administrator, or publish the existing unsigned/ad-hoc-signed package formats.
Do not disable secret protection or add account credentials to public CI to remove
an interactive login step.

## Release procedure

1. Work on a `codex/` branch and open a draft pull request with the behavior changes
   and validation results. Keep unrelated work in separate pull requests.
2. Run shared tests, the parity contract and checker tests, and native CI. Review
   CodeQL alerts and the UI artifacts for affected screens. Resolve failures.
3. Update `nebula_app/__init__.py`, `platforms/shared/product.json`,
   `platforms/windows/Nebula.csproj`, `packaging/arch/PKGBUILD`, and AppStream release
   history together for a version change.
4. Mark the pull request ready and merge the tested commit. Use an administrator
   merge only within the maintainer's authorization; do not waive failed checks.
5. Tag the merged commit, wait for Release to finish, and verify all expected
   packages and `SHA256SUMS` exist on GitHub. Download the assets and verify the
   manifest against their contents. Record any signing and live-testing limitations in
   release notes. Do not call a failed or partial package build a complete release.

Starting with 1.0.13, Nebula verifies self-update downloads against the SHA-256
digest and size supplied by the fixed GitHub Releases API before installation.
Missing integrity metadata disables automatic installation; the release page
remains available for manual updates. HTTPS redirects must remain HTTPS. Every
new release also includes `SHA256SUMS` for all package formats and sidecar files.
These checks depend on trusted GitHub metadata and do not replace developer
signing, Authenticode, or macOS notarization. See GitHub's
[release asset response](https://docs.github.com/en/rest/releases/assets#get-a-release-asset)
for the `digest` and `size` fields.

See [GOG API coverage](gog-api-coverage.md) for integration coverage and remaining
validation work, and [GitHub's CodeQL workflow reference](https://docs.github.com/en/code-security/reference/code-scanning/workflow-configuration-options)
for scan configuration.
