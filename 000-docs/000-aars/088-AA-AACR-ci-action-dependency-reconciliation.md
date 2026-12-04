# CI action dependency reconciliation

**A01.1 · PR #212 · December 4, 2026 · Merged**

| Record | Reference |
|---|---|
| Bead | `catalyst-v2-pjf` |
| Branch | `dependabot/github_actions/github-actions-58dc4d2b89` |
| Original dependency head | `161dfe93901db209893ca5636f0549558d7816c4` |
| Starting main | `8629b876d99e6356d9b92c497ab3542c9d13f5c9` |
| Reviewed implementation | `9deeb5ca1e575310abef72db9ff8b155e069781d` · tree `42beedf760362f5faef38ba2e1c9647789c22ebd` |
| Verified merge on main | `3b54168607e95318da02c2d5a88730f2b1c0c773` |

## Problem, cause and disposition

The open maintenance PR advanced three pinned workflow actions. Its original green build was 25 main commits behind. The grouped updater changed the hosted Markdown action without synchronizing the repository's separately pinned local checker. Main still used all three older actions. Independent release operations matched the new pins to upstream release tags and confirmed the Markdown bundle from its lockfile.

The existing branch was brought up to date with main. The correction aligns the local command and documents 008 and 009. The security threshold, workflow permissions, image target, sharding and main-only attestation were preserved. The latest scanner release addresses its mutable installer reference. The SBOM release updates Syft and reports fixes to its bundled dependencies. These are build-tool updates. They make no application eligibility or production configuration change.

[Lint release](https://github.com/DavidAnson/markdownlint-cli2-action/releases/tag/v25.1.0) · [SBOM release](https://github.com/anchore/sbom-action/releases/tag/v0.24.4) · [Scan release](https://github.com/anchore/scan-action/releases/tag/v7.4.3)

## Verification and handoff

- `scripts/check-docs.sh` on the archived final tree used CLI 0.24.2 and core 0.42.2. All 64 files passed and the document index was complete.
- The independent specialist approved all five files after reviewing tag provenance, scope, shell syntax and whitespace. The final delta passed the redacted secret scan.
- Hosted runtime evidence recorded “PASS: all 2989 tests executed exactly once across 4 shards; all 340 acceptance groups passed”. The Markdown and image checks passed on the same head. Main-only attestation was skipped on the PR.
- The guard executed the squash merge. The main tree matched the approved tree. The shared Bead was closed and synchronized. The completed dependency branch was removed. Work stayed on one active initiative after PR #237.
- Scanner outcomes depend on the image and the vulnerability database at observation. Deployment, activation and applicant outcomes were outside this initiative. No outstanding owner decision was identified.

[PR](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/212) · [Merge](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/3b54168607e95318da02c2d5a88730f2b1c0c773) · [CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47437168532) · [Image](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47437168504)
