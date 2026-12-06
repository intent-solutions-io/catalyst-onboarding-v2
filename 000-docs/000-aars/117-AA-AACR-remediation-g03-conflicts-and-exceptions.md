# Catalyst Remediation G03 — Conflicting Work and Attributable Exceptions

December 6, 2026 UTC. Eight implementation PRs were open together for 8 minutes 13 seconds on December 2. Four named the same unmerged dependency. Two branches assigned different migrations the same number. These findings support the December 4 prospective owner rule and identify the evidence a maintainer needs when someone requests an exception.

| Record | Identification |
|---|---|
| Original | [063](063-AA-AACR-conflicts-and-exceptions.md), audit Bead `catalyst-v2-6dt.24`, [audited revision cedaaf76](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f). |
| Predecessor | [G02 integration receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/263#issuecomment-7464460589), merged at `e32bd84cb7f375018a7be982a43b64d7d911e13f`. Its reviewed candidate passed 3,123 tests and 340 acceptance groups with 52.45 hosted runner-minutes. |
| G03 | Remediation Bead `catalyst-v2-6vw`, branch `docs/catalyst-v2-6vw-g03-conflicts`. Its PR and shared Bead carry the candidate revision, independent reviews and hosted results. |

## What happened on December 2

| Claim in 063 | Primary evidence and limits |
|---|---|
| Eight simultaneous slices | For PRs #221–228, take the latest GitHub creation time and the earliest close time. [#228](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/228) opened at 19:27:08 UTC. [#222](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/222) closed at 19:35:21 UTC. The half-open interval contains all eight PRs. The timestamps do not establish concurrent editing, headcount, branch creation times or the number of machines in use. |
| Four explicitly stacked PRs | The bodies of [#224](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/224), [#226](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/226), [#227](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/227) and [#228](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/228) name [#221](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/221) as their parent. Its three original commits are ancestors of all four retained heads. They are absent from the heads of #222, #223 and #225. This establishes a code dependency independent of the PR descriptions. The exact times when individual worktrees acquired it are unknown. |
| Address-change renumbering | The two parents of [3dee37b5](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/3dee37b55f88dc517627d0c31ca5fd29f114e90f) independently assigned correspondence 0029 to address change and knowledge answering, both after 0028. Knowledge answering reached main first. The branch merge at 22:27:13 UTC moved address change to 0030 after 0029_agent_reply. [The #226 squash](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/494dd7d0dbdba12e82d3f8dd8aab2dbc70324e1a) retained that edge and made erasure.0009 depend on correspondence.0030 and erasure.0008. The graph records actual integration work. A production outage, attributable labor hours or a causal link to later production defects remain unestablished. |

These events preceded the prospective December 4 rule. Assess the engineering cost and the authority then in force separately. The December 2 architecture decision described the slices. Later integration alone cannot establish that an owner granted an exception to any contemporaneous rule. [Original slice decision](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) · [A04 migration chronology](094-AA-AACR-remediation-a04-december-change-register.md#december-2-integration-and-migration-sequence)

The original audit also preserved five auxiliary worktrees and a dirty five-file correction. The correction subsequently underwent independent review, which narrowed a blanket exemption to message-specific clearance before integration in #237. G03 observed five retained clean auxiliary worktrees. One still carried a worktree lock. That readback establishes their local condition at inspection. It grants no authority to discard commits or infer the condition of offline copies. [#237 reconciliation](087-AA-AACR-applicant-release-reconciliation.md)

## Prospective exception and return

Document 009 already directed the maintainer to preserve conflicting work, present a reconciliation plan and obtain owner authorization for an emergency exception. It left the relationship between a request, the actual owner grant and the verified return to one active initiative implicit. G03 connects this procedure to the existing consequential decision record and single-slot lifecycle. [Canonical conflict procedure](../009-DR-STND-developer-workflow-and-quality-contract.md#resolving-a-conflict-or-requesting-an-exception)

| Situation | Required disposition |
|---|---|
| A retained branch or worktree is discovered | Identify its revision, unique changes and any overlap. Preserve it. Resume serial work when the separation is established. Keep a material competing implementation paused. |
| A second implementation would overlap | Present the serial alternative and the reason it is insufficient. Before acting, establish the accountable owner's decision, permitted actors, refs and effects, exclusions, effective time, expiry or completion condition and return owner. Research or a proposed plan does not supply the grant. |
| Authority expires, is revoked, or inputs change materially | Stop the exceptional work. Preserve unique changes and owed follow-up. A fresh decision is required for an extension or a changed scope. Existing merge, review, deletion and production controls continue to apply. |
| The team returns to serial work | Compare actual work with the decision, verify main and relevant dependencies, account for every involved PR and worktree, and verify the single active slot. Record unresolved work and its owner on the existing Bead. Missing evidence keeps the affected operation paused. |

G03 exercised the verification procedure against historical records and the current checkout. It did not request an emergency exception or exercise exceptional authority. A future exception remains dependent on its own attributable decision and return evidence.

## Verification and engineering efficiency

The read-only verifier matched the original report to its retained copy, checked eight archived GitHub PR records, recomputed their common open interval, ran 24 source-commit ancestry comparisons, and checked five migration dependency declarations in the recorded Git objects. It also checked the five retained worktrees. The successful run took **0.444 seconds**. An initial comparison incorrectly required GitHub's merge and close timestamps to be identical. #226 closed one second after merge. The corrected check retains both fields and calculates overlap from closure.

To reproduce the evidence, read each PR's `createdAt`, `closedAt`, `mergedAt`, `body`, `headRefOid` and `commits` with `gh pr view`. With the PR head objects available, run `git merge-base --is-ancestor <original-221-commit> <pr-head>` for each pair. Inspect both parents with `git show --no-patch --format=%P 3dee37b5`, then read the migration files at those parents, the integration and the final #226 squash. The restricted receipt retains the observed inputs and full object IDs.

The changes are confined to the workflow contract and this report, with the normal index and register updates. Documentation and source-evidence checks cover the changed behavior. G03 reused the accepted G02 integration evidence and left the hosted candidate gates in place. Actual G03 runner utilization belongs to the final exact-revision receipt. The rollback is a reviewed documentation correction which preserves the original audit, evidence and existing owner decisions.

## Candidate verification and integration record

This December 6, 2026 candidate starts at `e32bd84cb7f375018a7be982a43b64d7d911e13f` on `docs/catalyst-v2-6vw-g03-conflicts`. Remediation Bead `catalyst-v2-6vw` links original audit `catalyst-v2-6dt.24`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-6vw-g03-conflicts)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
