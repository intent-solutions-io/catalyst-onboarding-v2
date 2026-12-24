# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Earlier snapshot | 2026-12-20T19:10Z (`catalyst_health` and named settings in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest operational review | 2026-12-23T23:55Z (read-only production census; the correspondence reconciliation is from 01:54Z) |
| Milestone reports | [165](000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md), [164](000-aars/164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md), [163](000-aars/163-AA-AACR-applicant-recovery-window-and-missing-operations.md), [162](000-aars/162-AA-AACR-reply-continuation-qualification-and-release-readiness.md), [161](000-aars/161-AA-AACR-autonomous-onboarding-operational-acceptance-and-applicant-backlog-recovery.md), [160](000-aars/160-AA-AACR-staff-assistance-and-mail-verification.md), [159](000-aars/159-AA-AACR-private-staff-browser-access.md), [158](000-aars/158-AA-AACR-approved-admissions-and-applicant-progression.md), [157](000-aars/157-AA-AACR-applicant-operations-and-correspondence.md), [156](000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md), [155](000-aars/155-AA-AACR-production-release-and-applicant-recovery.md), [154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md) |

## December 23 operational update

PRs 368 to 371 are integrated, and production has served `c32bea1` since 23:14 UTC. The owner's typed approval now counts as his
decision, and an agent enters it (011 §4.6). [Report 165](000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md) opens with
the current counts, the open decisions and a recommendation for each. Automatic answers to replies stay off: they need a compatible approved
pack and independent qualification.

**Catalyst operational health: attention required.** 13 of the 25 applicants who waited on a company action advanced that evening.
Of 212 application records, 49 are open, and one lapsed case is being recovered. Six people wait for a company action: five of the 25 and one more. 36 people wait for their
own next step within normal response windows. Six more records carry an older pause or staff review, one is an existing member's second
application and one is a new applicant in the automatic steps. Recorded business intent alone cannot complete a protected application action.

The five need one more small release: a pause must also stop the clock of the closing note (`catalyst-v2-bbl.25.14`), and two forms
from one person must count as one case. Until then the pauses stay on. Those applicants can still sign. The sixth waits for a short note that
the owner has to approve. Keep `catalyst-v2-bbl.24` open through independent operational acceptance.

## Revisions

| Item | Value |
|---|---|
| Main at review | `c32bea1` (#371, 2026-12-23) |
| Production | `c32bea1` (#371), index `sha256:d0e9beda5275…d3d7`, deployment `20261223T230800Z-c32bea1-r1`, receipt 23:14 UTC, workflow through 0017 |
| Gap | None in the application. Agreement capture remains disabled. Browser access to the staff site is deployed and not commissioned. |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
the quote-location fix is live, bead `9kg.120`); routine advance level 2 (conforms on its record, 039 section 12.1; clarification questions restored, bead `9kg.124`);
agent correspondence level 2 (kept by the owner on 2026-12-19; the two knowledge-answer approvals were recorded
that day, and no answer has been sent yet); countersign `automatic`; mailbox release `automatic`; onboarding history mode `v2_records` until
2027-01-15 (the owner decided on December 23 to extend it once to 2027-03-31, which needs a code change and a release); credential mode `one_time_link` with the link welcome approved
(template version 73, 2026-12-19T21:44Z); Bob's moot-item resolver on; all five standing backfills on; community
grants off (not configured); hold notice off (wording not approved).

## Operational health on December 20 (historical)

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running on the serving image; worker heartbeat current; collector clean |
| Applicant flow | 107 active members; 64 open cases: 35 with an item waiting on Intent Solutions (oldest 44 days), 26 waiting only on the applicant (oldest 17 days), 3 in provisioning (each holding a live one-time link sent 2026-12-19); 0 waiting on a provider, a model or an unowned item (AAR 152 section 10) |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoffs (3), effect journal never shipped. The provisioning problem cleared with the three reissues |
| Internal queue | 71 operational records with overlapping responsibilities. See report 160 for the later operational review. |
| Stored credentials | contained: the 6 quoted initial passwords were all already dead (login-only check), and the purge removed them from the database on 2026-12-19 (bead `9kg.119`) |
| Backups | protected pre-deploy backup taken inside the release window, finished 2026-12-20T18:34:32Z and bound to the operation |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Current initiative and blockers

- **Milestone 1.5B** remains in progress. Review the restricted dispositions through authorized
  staff channels. The advisory readings of every waiting applicant were settled person by person on December 23. One is
  left, for an active member, and one review item is still open on a reply that has been answered. An accepted outbound email alone cannot prove it addressed an incoming request. The correction
  that restores human review for narrowly defined paused replies is live and was used that evening.
- **Model use** remains `minimax:MiniMax-M3` for all seven approved purposes. There is no
  independently qualified fallback route. See `catalyst-v2-9dx`.
- **January 15** remains the deadline for temporary V2 history in the running code. The owner decided on December 23 to move it once,
  to March 31, 2027, for people who started in this system. Agreement capture is
  deployed and disabled. Seven-source commissioning, independent recovery proof and journal
  shipment remain open: `catalyst-v2-dy7.21.3` for the change of the date, `catalyst-v2-9kg.127` for recovery.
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
