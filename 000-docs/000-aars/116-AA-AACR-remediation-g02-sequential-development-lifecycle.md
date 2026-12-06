# Catalyst Remediation G02: Sequential Development Lifecycle

December 6, 2026 UTC. The five consecutive engineering PRs from A18 through G01 each integrated on the preceding verified main. Each sampled Bead closed before the next was created. By the next preflight the preceding feature branch was absent from the remote, its branch had no attached worktree, and no implementation PR remained open. These observations establish the handoff in the inspected repository and synchronized tracker. They cannot inventory an offline machine or supply an exact timestamp for deletion.

| Record | Identification |
|---|---|
| Original | [062](062-AA-AACR-sequential-development-lifecycle.md), audit `catalyst-v2-6dt.23`, historical [revision cedaaf76](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f). The document described a staged lifecycle and an occupied development slot. Later integration of the published guidance is recorded in [G01](115-AA-AACR-remediation-g01-durable-instruction-hierarchy.md). |
| Predecessor | [G01 integration receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/262#issuecomment-7464095555), merge `f3d4b43a22c8b627028da255c7a466e7a4101740`. Its reviewed candidate passed 3,123 tests and 340 acceptance groups with 48.08 hosted runner-minutes. |
| Current candidate | Remediation `catalyst-v2-fd4`, branch `docs/catalyst-v2-fd4-g02-sequential-lifecycle`. Its PR and shared Bead carry its own exact-revision review and gate results. |

## Authorization at the point of merge

The published lifecycle already required a single implementation slot. Two gaps mattered in use. Document 009 described only the ordinary revision-naming owner instruction. The later six-hour owner directive explicitly permitted guarded integration of named intermediate candidates after two independent approvals, while reserving the final candidate for a separate owner decision. Also, the candidate's own register row cannot contain a future squash SHA. Treating a stale row as the final integration record would misstate the actual branch or authorize duplicate work.

The amended procedure keeps the ordinary stop-before-merge rule. A designated maintainer relying on a later bounded directive must verify its source, scope, time window, acceptance authority, actual reviewed head, tree, base, applicable checks and stopping point immediately before guarded integration. A changed candidate, expired scope or named final unmerged candidate requires a stop. The current window reserves G04. Neither engineering publication nor guarded integration grants permission to deploy, activate a model, contact applicants or replay an external effect. [Exact-revision procedure](../009-DR-STND-developer-workflow-and-quality-contract.md#23-numbered-remediation-pre-merge-acceptance)

Following integration, the fetched main revision, parent and tree establish what actually landed. Record immediate acceptance and merge receipts in the existing PR and shared Bead. Carry an explicitly pending register update into the next governed change, checking the remote merge before interpreting a lagging row. Preserve the applicable acceptance criteria. Some prior milestones, including A12.1–A12.3, were specifically accepted for engineering with the same open recovery Bead carrying separate operational work. That handoff requires the outstanding scope and its responsible actor. An unfulfilled engineering criterion still blocks the successor. [A12.3 operational disposition](105-AA-AACR-a12-3-independent-recovery-and-privacy-containment.md) · [Sequential lifecycle](../009-DR-STND-developer-workflow-and-quality-contract.md#from-selection-through-integration)

## What the chronological evidence can establish

The restricted check joined each public merged PR and published acceptance comment to two independent reviewer statements on the exact candidate and tree, its three successful required checks, GitHub's tested merge parents and tree, the guarded squash result, the current Git ancestry, the synchronized Bead record and the following preflight. All five integrations occurred inside the named owner window. In each case the verification receipt was public before the PR merged.

| Initiative | Public PR and receipt | Merge, closure and next selection (UTC, December 6) |
|---|---|---|
| A18 | [#258 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/258#issuecomment-7462942731) | 18:58:03 / 18:58:07 / 18:58:27 |
| A19 | [#259 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/259#issuecomment-7463214586) | 19:15:52 / 19:15:56 / 19:16:15 |
| A20 | [#260 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/260#issuecomment-7463526551) | 19:35:21 / 19:35:25 / 19:35:45 |
| A21 | [#261 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/261#issuecomment-7463811578) | 19:54:20 / 19:54:39 / 19:54:57 |
| G01 | [#262 receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/262#issuecomment-7464095555) | 20:13:28 / 20:13:32 / 20:13:51 |

The times are GitHub’s merge time, the synchronized Bead’s closure time and the next Bead’s creation time. The next preflight establishes the absence of the specific prior branch and attached worktree at that inspection. Other historical worktrees were preserved. Public merge times and preflight snapshots cannot date individual local or remote deletion, remote auto-deletion, or a Dolt push.

**Observed ordering discrepancy.** Before the prospective correction, the operator and an independent reviewer observed that the runner verified integrated main and retired the local branch before it closed and synchronized the Bead. The full handoff was complete before successor selection in this sample. The observed local order differed from 009's prescribed close-and-synchronize-then-cleanup sequence. The earlier runner has no separately retained authenticated snapshot. A remote branch disappearing on merge can be independent of local cleanup.

For upcoming eligible integrations, the operator separated post-guard work. The revised process verifies fetched main and tree, closes and synchronizes the engineering Bead, then checks worktree occupancy and conditionally retires the local ref by exact object ID. A synthetic Git check in 0.623 seconds preserved a different commit with the same tree, detected locked occupancy and retired an unoccupied ref at the expected ID. This is prospective protection. Its first real execution and remaining acceptance checks belong to the actual integration receipt.

## Verification and remaining scope

The successful read-only chronology check took 19.496 seconds. It checked five guarded integrations, ten independent review records, fifteen required check results, five GitHub test-merge objects and five successor preflights. Early evidence-checker iterations tried to resolve a temporary GitHub merge object from the local clone and assumed the old cleanup command while the runner was being revised. The completed check used GitHub's immutable objects and separated observed historical ordering from prospective runner assertions.

G02 changes the procedure in 009 and its two agent entry points. It does not change GitHub rules, authorize a production operation or establish that an unobserved machine has no work. Isolated verification on the active initiative remains compatible with one implementation branch and PR. Preserve explicitly open recovery and privacy obligations. The candidate PR and shared Bead will record G02's exact SHA, independent reviews, required hosted checks and measured runner use. [Register 090](../090-RA-REFF-remediation-register.md#remediation-status)

## Candidate verification and integration record

This December 6, 2026 candidate starts at `f3d4b43a22c8b627028da255c7a466e7a4101740` on `docs/catalyst-v2-fd4-g02-sequential-lifecycle`. Remediation Bead `catalyst-v2-fd4` links original audit `catalyst-v2-6dt.23`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-fd4-g02-sequential-lifecycle)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
