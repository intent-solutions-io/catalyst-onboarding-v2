# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Earlier snapshot | 2026-12-20T19:10Z (`catalyst_health` and named settings in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest operational review | 2026-12-22T01:57Z (worker, production evidence and original cohort readback) |
| Latest milestone AAR | [156](000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md), [155](000-aars/155-AA-AACR-production-release-and-applicant-recovery.md) and [154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md) (earlier reports include [153](000-aars/153-AA-AACR-december-21-milestone-1-correspondence-retry-and-agreements-history-capture.md), [152](000-aars/152-AA-AACR-december-20-milestone-capture-producers-released-census-and-january-15-risk.md), [151](000-aars/151-AA-AACR-december-20-release-approval-health-routine-requeue-and-the-receipt-step-root-cause.md), [150](000-aars/150-AA-AACR-december-19-second-release-containment-recoveries-and-link-welcome.md), [149](000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md)) |

## December 22 operational update

**Catalyst operational health — Attention required.** [Report 156](000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md)
reconciles the original 22 company obligations. The prior activation holds. All 21 other
obligations remain, including three personal qualification decisions. A separate applicant
completed onboarding in this window. All three replacement invitations resulted in activation.
Of 64 open applications, 23 are within normal response windows, 14 are in lapse handling
and six have restrictions or historical commitments in addition to the 21 company cases.
No inactivity closure was due. Keep `catalyst-v2-bbl.24` open through independent acceptance.

## Revisions

| Item | Value |
|---|---|
| Main at review | `c330747` (#364, 2026-12-22) |
| Production | `a46a45b` (#362), index `sha256:538a6323d65e…c125`, deployment `20261221T210000Z-a46a45b-r1`, receipt 23:39:05 UTC, workflow through 0016 |
| Gap | #363 integrated release tooling and policy. #364 recorded release evidence. The serving application stayed at #362. Agreement capture remains disabled. |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
the quote-location fix is live, bead `9kg.120`); routine advance level 2 (conforms on its record, 039 section 12.1; clarification questions restored, bead `9kg.124`);
agent correspondence level 2 (kept by the owner on 2026-12-19; the two knowledge-answer approvals were recorded
that day, and no answer has been sent yet); countersign `automatic`; mailbox release `automatic`; onboarding history mode `v2_records` until
2027-01-15 (owner decision, no automatic extension); credential mode `one_time_link` with the link welcome approved
(template version 73, 2026-12-19T21:44Z); Bob's moot-item resolver on; all five standing backfills on; community
grants off (not configured); hold notice off (wording not approved).

## Operational health on December 20 (historical)

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running on the serving image; worker heartbeat current; collector clean |
| Applicant flow | 107 active members; 64 open cases: 35 with an item waiting on Intent Solutions (oldest 44 days), 26 waiting only on the applicant (oldest 17 days), 3 in provisioning (each holding a live one-time link sent 2026-12-19); 0 waiting on a provider, a model or an unowned item (AAR 152 section 10) |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoffs (3), effect journal never shipped. The provisioning problem cleared with the three reissues |
| Internal queue | 71 operational records with overlapping responsibilities. See report 156 for current business obligations. |
| Stored credentials | contained: the 6 quoted initial passwords were all already dead (login-only check), and the purge removed them from the database on 2026-12-19 (bead `9kg.119`) |
| Backups | protected pre-deploy backup taken inside the release window, finished 2026-12-20T18:34:32Z and bound to the operation |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Current initiative and blockers

- **Milestone 1.5B** remains in progress. Review the restricted dispositions through authorized
  staff channels. Nine advisory interpretations still require individual outcomes. An accepted
  outbound email alone cannot prove it addressed an incoming request. The proposed correction
  restores human review for narrowly defined paused replies. It has no production effect yet.
- **Model use** remains `minimax:MiniMax-M3` for all seven approved purposes. There is no
  independently qualified fallback route. See `catalyst-v2-9dx`.
- **January 15** remains the existing deadline for temporary V2 history. Agreement capture is
  deployed and disabled. Seven-source commissioning, independent recovery proof and journal
  shipment remain open. Preserve the separate December 23 owner decision on commissioning or amending the temporary mode in
  `catalyst-v2-dy7.21.3`
  and recovery work in `catalyst-v2-9kg.127`.
- **Inactivity** uses the existing production intervals. The prospective shorter intervals
  require a separate rollout protecting existing commitments.
- **Earlier business matters** in report 149 include hold-notice wording and an external
  organization approval. This review supplies no evidence of closure for those matters.

## Next milestone

Preserve Milestone 2 at `e12315b`. Resume `dy7.9.20` and `dy7.9.21` only after operational
acceptance, independent review and new owner direction. Review [register 090](090-RA-REFF-remediation-register.md)
before any new implementation.

## Authoritative evidence

| Need | Source |
|---|---|
| Requirements and decisions | [002](002-PP-PROD-product-requirements.md), [011](011-PP-PLAN-master-blueprint.md) §4.6 |
| Authority and Bob | [039](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) |
| Release control and exceptions | [032](032-OD-CHNG-release-control-and-host-requests.md), [`deploy/production/guarded-rollout.md`](../deploy/production/guarded-rollout.md) |
| Engineering reports | [000-INDEX](000-INDEX.md), register [090](090-RA-REFF-remediation-register.md) |
| Live production state | `catalyst_health`, `catalyst_owner_digest`, `catalyst_case_status` on the production host (read-only) |
| Work state | Beads (`bd ready`, `bd show catalyst-v2-bbl.24`) |

Refresh this page at each material milestone. Do not add history here; history belongs in AARs.
