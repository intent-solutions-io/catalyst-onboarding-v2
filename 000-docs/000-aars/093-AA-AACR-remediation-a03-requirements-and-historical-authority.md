# Catalyst Remediation A03 -- Requirements and Historical Authority

| Identification | Record |
|---|---|
| Original | Restricted report 042, audit Bead `catalyst-v2-6dt.3`; supporting authority crosswalk 084 |
| Remediation | `catalyst-v2-bdr`, branch `docs/catalyst-v2-bdr-requirements-authority`, December 4, 2026 (US Central) |
| Starting main | `a651b7daa7bd9a0c00a82695fc87e0b993559ed6`, [A02 merge](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/239) |
| Final revision, CI and merge | [Implementation PR #240](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/240) and [checks](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/240/checks). Use the PR head and checks for the reviewed revision. After merge its merge record and the verified SHA in the shared Bead establish integration. |
| Materials | Restricted evidence index: original 042, 077, 081 and 084; follow-up `A03-QA-PRIMARY-20261205` under the remediation Bead (21 primary record locators). Reviewer access requires existing custodial authority. |

The owner accepted A02 within its engineering scope. Register 090 and the shared A02 Bead record PR #239,
the merge above, 2,991 passing tests and 340 passing acceptance groups. Deployment (A12), historical
attribution (A06), actual fully unattended outcomes and incomplete timing (A08/A13) remain open.

## Findings, causes and corrections

| Original problem | Verified cause and corrective action | Disposition and remaining limit |
|---|---|---|
| The governing design had to be reconstructed across generations. | The initial contract separately specified a durable ledger and worker while first-generation implementation and planning continued elsewhere. Preserved the October ADRs; linked current PRD, blueprint and phase records. | Corrected in documentation. The coordinator schedules through the existing ledger. No additional workflow engine was required. |
| Requirements, implementation, deployment and authority had been conflated. | The PRD retained its planned acceptance IDs while later decisions changed admission, release and correspondence. Its existing §7 now links all 39 business requirements to pinned source, representative verification, controlling amendments and evidence limits. | Corrected in the PRD. Source references and historical synthetic results cannot establish current activation or universal coverage. |
| Earlier evidence collection left the November handover unsupported by primary material. | Its fifteen top-level project Claude files contained no November entries. A separate retained Codex conversation includes the proposal and an attributable November 3 operating-handover instruction. | The operating direction is verified. Permission for a particular independent live effect or irreversible exception still needs its own evidence. |
| Scope and exceptions were hard to distinguish from standing authority. | The phase records mix engineering permission, launch risk, subsequent amendments and operating observations. Blueprint 011 §4.6 dates the decisions; 009 §2.2 records consequential future decisions and permission types. | Original records preserved. A named GATE-S1 approval, standing bulk erasure authority and legally settled retention remain separate evidence questions. |
| Document 039 and the index conflated planned slices with effective permission. | Subsequent PRs added actions, independent service controls and test fixtures without replacing the original plan. 039 §9 maps the names, implementation, gating, attribution and reserved decisions. | Corrected in documentation. Comprehensive service-boundary enforcement belongs to A05, operational attribution to A06. |
| Report-delivery instructions had conflicting destinations. | Older rules still required delivery and receipt handling after a repository publication. The owner superseded them. Both agent entry points, shared memory, 009, the AAR and PR templates now point to repository-only publication. | Reports, status and private evidence references remain recoverable through the PR, index, register and shared Bead. Independent private-store recovery and backup restoration remain separate limitations. |

## Current controls and owner decisions

- **Business requirements and implementation:** [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix) retains the original phase dependencies and adds revision-specific evidence and limitations. Adoption and external enablement have separate provenance.
- **Architecture and authority:** [003](../003-AT-ARCH-architecture.md) governs Django/PostgreSQL. [011 §4.6](../011-PP-PLAN-master-blueprint.md#46-controlling-decisions-and-historical-authority) distinguishes verified, recorded but independently unverified, missing and contradictory authority. Later approved amendments retain their effective dates and narrower scope.
- **Bob:** [039 §9](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#9-source-and-policy-reconciliation) records allowlisted A/D/E/F/G/H/J. B/C services implement some technical behavior separately. A permitted legacy-review action remains unavailable. Automated policy admission and agent-attributed coordination produce different records. Human decline, legal, security and commercial decisions, staff pauses and the message-specific human clearance retain their policy boundaries.
- **Owner-reserved decisions:** the decision table in 011 §4.6 explains the options and consequences for standing destructive authority, retention and any expansion of identity assurance risk. Pending decisions do not grant additional permission. Engineers can correct documentation, tests and internal implementations within approved behavior (009 §2.2).

## Verification, review and governance

The project architecture reviewer compared pinned v1 and v2 sources, the calling services and the actual
test assertions. Review corrected the distinction between D-54 and subsequent member adoption, replaced
weak test references for immutable submissions/events and alternative evidence, and separated intended
human reservations and model use from effective source behavior. The historical authority reviewer
compared attributable user turns with the preceding proposal and separated the November operating
handover from operational execution. The implementation PR and shared Bead are the records for final independent dispositions and exact-revision checks before guarded merge.

Local checks on the candidate:

- `scripts/check-docs.sh` on the exported index linted 86 Markdown files with zero issues. Every numbered file appeared in the index.
- `git diff --cached --check` passed. The requirements review resolved 80 source and test links against the pinned Git objects, checked the 39 IDs in order and compared all 30 names to `config.authority.ACTIONS` and the seven entries in `LIVE`.
- `python3 -m config.personal_data_scan --class evidence` over the changed Markdown files and `git diff --cached | gitleaks stdin --redact --no-banner` check public disclosure. The publication review also examined contextual and identifying combinations manually. The PR records final results and required hosted checks. No new production observation was required for this documentation change.

| Acceptance area | Evidence and disposition |
|---|---|
| Baseline, amendments, authority and unresolved policy | 002, 003, 011 and 039. Historical results preserved, genuine remaining decisions assigned to their domain reviews. |
| Entry points, status and publication | README, AGENTS, CLAUDE, 006, 009, AAR and PR templates, 034/035/037/038 reading notes, index, register 090 and shared Beads. |
| Scope and single active initiative | A02 was merged before this branch. Five retained worktrees mapped to merged PRs and had no edits. Unrelated local Beads exports and old worktree directories were preserved. One documentation PR carries the authorized work. |
| Release and operational impact | Documentation only. No change to runtime, database, model authority, provider settings, retention, deployment or live records. To reverse an interpretation, preserve its history and record the superseding decision. |
| Independent acceptance | Eligible after independent engineering checks and guarded merge. Register 090 and the shared Bead retain **Awaiting independent acceptance** upon merge. |

Restricted historical evidence remains with its existing custodian. This review neither certifies that every
historical decision was retained nor establishes present operational outcomes. Follow-up B and C service
enforcement belongs to A05, operator effects to A06, identity assurance to A09, and deletion/retention to
A11. None of those remediations was started.
