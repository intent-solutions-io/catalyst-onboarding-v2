# Catalyst Remediation A21: Independent Audit Handoff and Publication

**Public retrieval verified. Restricted retrieval by a second authorized person remains open.** On December 6, 2026 at 19:36 UTC, an anonymous HTTPS client retrieved the GitHub source archive for the exact A20 integration, seven public PR records and the three published A18–A20 engineering receipts. Twenty-five public files matched the bytes in the pinned Git tree. Under the existing owner's restricted access, the original audit report and its three supporting references also matched their recorded digests. These two checks establish different access boundaries.

| Record | Identification and disposition |
|---|---|
| Original investigation | Audit 060, `catalyst-v2-6dt.21`, [audited revision cedaaf76](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f), December 4. The investigation preserved working changes and proposed a governance patch under the one-initiative rule. Its preliminary distribution was private. |
| Public handoff | [A01 evidence standard and publication](091-AA-AACR-remediation-a01-evidence-integrity-and-governance.md), [register 090](../090-RA-REFF-remediation-register.md) and the public-safe amendments below. Each report retains its own date, scope and decision. |
| Cutoff | [A20 integration 06f58273](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/06f58273dac383f256a092d1c29d5c1154182469). The prospective A21 engineering record is `catalyst-v2-d8p`, branch `docs/catalyst-v2-d8p-a21-audit-handoff`. Its candidate and checks belong to its own PR. |
| Accountable open work | The evidence owner and designated custodian retain the restricted retrieval obligation on original audit Bead `catalyst-v2-6dt.21`. Production recovery remains separate on `catalyst-v2-9kg.78.4`. |

## How the original publication block was resolved

At the audit cutoff, five modified files and two outstanding dependency PRs occupied the development slot. The private distribution included the proposed publication handoff, patch and local assembly checks. It did not establish a repository merge. An anonymous read of the actual merged PRs and verification of their commit-parent links reproduced this sequence on December 4.

| Merged UTC | Integrated change | Evidence and boundary |
|---|---|---|
| 22:17:26 | [PR #237](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/237), `8629b876d99e6356d9b92c497ab3542c9d13f5c9` | The original five-file patch was preserved and checked against the audited starting point. Independent review found its blanket five-reason exemption too broad. The accepted correction used message-specific clearance. Its engineering and provider-effect limits are recorded in [087](087-AA-AACR-applicant-release-reconciliation.md). |
| 22:32:00 | [PR #212](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/212), `3b54168607e95318da02c2d5a88730f2b1c0c773` | The grouped CI action update followed #237 on main. Its review and verification are recorded in [088](088-AA-AACR-ci-action-dependency-reconciliation.md). |
| 22:52:56 | [PR #213](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/213), `7b05d156b010eee4c5f23125553613a8bda74f28` | The second dependency change followed #212. Its scope and verification belong to [089](089-AA-AACR-python-dependency-reconciliation.md). |
| 23:17:37 | [PR #238](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/238), `584a203424c376c135502158ffc6317e405d2c03` | The public-safe corpus and governing documentation integrated after the previous three changes. This resolves the original repository filing block. The protected evidence retains a separate access decision. |

The original restricted archive has 51 members. All 50 listed member checksums and the archive checksum matched. Across the 33 individual historical reports, the public tree contains 14 byte-identical originals and one formatting-only revision, 040. Its text matches after whitespace normalization. The other 18 individual originals and the 14 consolidated source documents remain restricted. Register 090 identifies the public-safe descriptions. A01 also identified 23 text receipts and nine analyses outside the archive. Reproducing the archive alone cannot recover those underlying materials or prove all historical claims.

## Public verification from a fresh source copy

Use the immutable A20 revision below to reproduce this report's comparison. The register and index on a later main revision may legitimately change. The verification used GitHub's public archive in memory and compared selected file bytes against Git blobs. It supplied no credentials, cookies or authorization headers. A reviewer with a fresh public clone can run the same file checks using ordinary Git.

```sh
git clone --no-checkout https://github.com/intent-solutions-io/catalyst-onboarding-v2.git catalyst-handoff
cd catalyst-handoff
revision=06f58273dac383f256a092d1c29d5c1154182469
git rev-parse "$revision^{tree}"
git ls-tree -r --name-only "$revision" -- 000-docs/000-aars
git show "$revision:000-docs/090-RA-REFF-remediation-register.md" | sha256sum
git show "$revision:000-docs/000-aars/111-AA-AACR-remediation-a18-owner-audit-evidence.md" | sha256sum
git show "$revision:000-docs/000-aars/112-AA-AACR-remediation-a19-remediation-roadmap.md" | sha256sum
git show "$revision:000-docs/000-aars/113-AA-AACR-remediation-a20-owner-briefing-scorecard.md" | sha256sum
```

The tree should be `1a08296d125b1532050bdabf9aa487fbae4ce10a`. Register 090 should hash to `675c6dd0aaa3fc722324a9aeb77b96c9d90d46377509df04afd75262c19c4cfd`. Compare the three report checksums below, then follow each public PR receipt to its candidate, tree and check links. Each of the three receipts records 3,123 tests, 340 acceptance groups and three successful required checks for that candidate. The aggregate figures have separate exact-revision inputs.

| Integrated public report | SHA-256 of report bytes at cutoff | Evidence for the integration and its own hosted utilization |
|---|---|---|
| 111, [A18 evidence reconciliation](111-AA-AACR-remediation-a18-owner-audit-evidence.md) | `97f02a5361c67ed918e090537d374cbc44890ed2729a30fa16a8708d7544550c` | Merge `54c6df874cf7c307b325132b9e869518d5621333`, 49.08 runner-minutes. [PR #258 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/258#issuecomment-7462942731) |
| 112, [A19 roadmap](112-AA-AACR-remediation-a19-remediation-roadmap.md) | `8be2cd25434d42d0303c14f84bac8dcde36671fd9294f4821b07bdf5bad58160` | Merge `c03532b101fe706ad589322b1db7df539c1e5e3d`, 42.55 runner-minutes. [PR #259 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/259#issuecomment-7463214586) |
| 113, [A20 owner briefing](113-AA-AACR-remediation-a20-owner-briefing-scorecard.md) | `0b66e0fbcc52d9b9f7fa4ec682977bc2da5c9b09f9cffe3e02a8c92a3ba89f23` | Merge `06f58273dac383f256a092d1c29d5c1154182469`, 48.83 runner-minutes. [PR #260 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/260#issuecomment-7463526551) |

## Restricted retrieval decision

The protected original 060, its historical SMTP handoff, its per-report receipt and the supporting documentation check each matched the historical index. The report also matched the copy in the archived release payload. The bounded local evidence examination used the same filesystem principal as earlier checks. Thirty-four available campaign SMTP logs had one destination, including the original A21 handoff and archive transfer. These are evidence of recorded transmission and filing. They establish neither a person's reading of an attachment nor independent access to the underlying evidence store.

A separate search of maintained authorization and recovery records found no positive grant covering this exact independent retrieval and no attributable receipt from another principal. The search does not decide the status of unexamined external arrangements. Operational backup access, monitoring, agreement custody, and cooperation by different reviewers using one account each address different obligations.

1. The evidence owner first checks for an existing attributable, class-scoped authorization. If none applies, the owner must designate a separate reviewer and authorize read-only retrieval of original 060 and one selected supporting receipt, with an independently identified checksum reference, through an approved restricted channel. An audit assignment by itself confers no access.
2. The designated reviewer uses their own authenticated identity to locate the two objects, read their bytes and compare their SHA-256 digests with the identified reference. Do not copy the package to the public repository, widen access to the private collection or reuse another person's credentials.
3. The custodian records the authorization reference, bounded scope, UTC time, attributable principal or role, channel, expected and observed digests and disposition in restricted evidence. Denied access, missing objects or a digest mismatch remain actionable outcomes. Only a matching, separately attributable read satisfies this criterion. A public status summary may point to the original audit Bead without publishing the private objects, credentials or identities.

**Disposition.** The public handoff is reproducible from a pinned revision. Separate-principal restricted retrieval is **unverified** and remains owned by the evidence custodian on the open original audit Bead. Engineering acceptance of report 114 cannot close that obligation or authorize distribution, deployment or recovery.

## Engineering verification

The restricted checker performed the anonymous and authorized local comparisons above in 4.378 seconds. It also verified the main ancestry of all seven PR merges, the public bytes of the three historical PR receipts, and the independent checksum record for the scoped authority search. The A21 work changes documentation. Its own scoped Markdown, index, link, disclosure and required hosted results, timing and runner utilization belong to the candidate PR and Bead. Reuse earlier exact-revision evidence at its original scope. [Governing workflow](../009-DR-STND-developer-workflow-and-quality-contract.md)

## Candidate verification and integration record

This December 6, 2026 candidate starts at `06f58273dac383f256a092d1c29d5c1154182469` on `docs/catalyst-v2-d8p-a21-audit-handoff`. Remediation Bead `catalyst-v2-d8p` links original audit `catalyst-v2-6dt.21`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-d8p-a21-audit-handoff)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
