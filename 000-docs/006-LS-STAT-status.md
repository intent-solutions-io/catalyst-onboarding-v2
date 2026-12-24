# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Earlier snapshot | 2026-12-20T19:10Z (`catalyst_health` and named settings in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest operational review | 2026-12-24T09:36Z (read-only production census; every open case and every message without a case was compared on December 24) |
| Milestone reports | [166](000-aars/166-AA-AACR-last-blocked-applicants-and-member-password-reset.md), [165](000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md), [164](000-aars/164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md), [163](000-aars/163-AA-AACR-applicant-recovery-window-and-missing-operations.md), [162](000-aars/162-AA-AACR-reply-continuation-qualification-and-release-readiness.md), [161](000-aars/161-AA-AACR-autonomous-onboarding-operational-acceptance-and-applicant-backlog-recovery.md), [160](000-aars/160-AA-AACR-staff-assistance-and-mail-verification.md), [159](000-aars/159-AA-AACR-private-staff-browser-access.md), [158](000-aars/158-AA-AACR-approved-admissions-and-applicant-progression.md), [157](000-aars/157-AA-AACR-applicant-operations-and-correspondence.md), [156](000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md), [155](000-aars/155-AA-AACR-production-release-and-applicant-recovery.md), [154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md) |

## December 24 operational update

PR 373 is integrated, and production has served `52ef73f` since 03:30 UTC. The rule for V2 records now ends on March 31, 2027. The owner's
typed approval counts as his decision, and an agent enters it (011 §4.6). [Report 166](000-aars/166-AA-AACR-last-blocked-applicants-and-member-password-reset.md) opens with the
current counts, the open decisions and a recommendation for each. Automatic answers to replies stay off: they need a compatible approved
pack and independent qualification.

**Catalyst operational health: attention required.** The causes that held the 25 applicants are gone. One of them has answered a question since, and that answer waits for the owner's yes. 15 of them
advanced and five are active. Of 213 application records, 46 are counted as open: 38 people wait for their own next step, one answer waits for us, and seven more records are in neither group: agreements
that were declined or withdrawn, one that was prepared by hand and never opened, a second application of a member, and one person with two
questions. Six people outside the 25, that person among them, are owed a reply, which waits for the owner's yes.

A member who loses the mailbox password still has no way back in production. The reset is built (`catalyst-v2-dy7.11.3`) and needs one
release. Keep `catalyst-v2-bbl.24` open through independent operational acceptance.

## Revisions

| Item | Value |
|---|---|
| Main at review | `52ef73f` (#373, 2026-12-24) |
| Production | `52ef73f` (#373), index `sha256:c3176a1b22f4…fcb0`, deployment `20261224T032000Z-52ef73f-r1`, live 03:30 UTC, workflow through 0017 |
| Gap | None in the application. Agreement capture remains disabled. Browser access to the staff site is deployed and not commissioned. |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
the quote-location fix is live, bead `9kg.120`); routine advance level 2 (conforms on its record, 039 section 12.1; clarification questions restored, bead `9kg.124`);
agent correspondence level 2 (kept by the owner on 2026-12-19; the two knowledge-answer approvals were recorded
that day, and no answer has been sent yet); countersign `automatic`; mailbox release `automatic`; onboarding history mode `v2_records` until
2027-03-31 (moved once, by the owner's decision of December 23, in force since 2026-12-24T03:39Z); credential mode `one_time_link` with the link welcome approved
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
- **March 31, 2027** is the last day of the temporary V2 history, for people who started in this system. It was moved once and is
  not extended again by itself. Agreement capture is
  deployed and disabled. Seven-source commissioning, independent recovery proof and journal
  shipment remain open: `catalyst-v2-9kg.127` for recovery.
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
