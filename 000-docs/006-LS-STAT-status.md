# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Last verified | 2026-12-19T22:04Z (release readback and `catalyst_health` in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest milestone AAR | [150](000-aars/150-AA-AACR-december-19-second-release-containment-recoveries-and-link-welcome.md) (the morning release: [149](000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md)) |

## Revisions

| Item | Value |
|---|---|
| Main | `0fd358d` (PR #350, 2026-12-19) |
| Production | `0fd358d`, image `sha256:cece04d70a43…f9ba`, promoted 2026-12-19T21:28:43Z by the guarded rollout (deploy `20261219T212305Z-0fd358d-r1`), stopped by the guard at 21:29Z and serving since the forward recovery at 21:32:46Z (AAR 150 section 6); 0 pending migrations; glibc 2.44-r38 |
| Gap | none: production serves main's code (documentation-only commits may follow) |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
the quote-location fix is live, bead `9kg.120`); routine advance level 2 (conforms on its record, 039 section 12.1,
but **cannot ask a clarification question** until the owner approves the changed model-use terms, bead `9kg.124`);
agent correspondence level 2 (kept by the owner on 2026-12-19; the two knowledge-answer approvals were recorded
that day, and no answer has been sent yet); countersign `automatic`; mailbox release `automatic`; onboarding history mode `v2_records` until
2027-01-15 (owner decision, no automatic extension); credential mode `one_time_link` with the link welcome approved
(template version 73, 2026-12-19T21:44Z); Bob's moot-item resolver on; all five standing backfills on; community
grants off (not configured); hold notice off (wording not approved).

## Operational health

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running on the serving image; worker heartbeat current; collector clean |
| Applicant flow | 199 applications, 107 active members, 22 at agreements, 20 awaiting answers, 5 awaiting a decision (1 whose question round ran out of attempts before the approval was recorded, 4 for a person), 3 in provisioning (each holding a live one-time link sent 2026-12-19), 1 with agreements complete, 0 in assessment |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoffs (3), effect journal never shipped. The provisioning problem cleared with the three reissues |
| Staff queue | 70 open items |
| Stored credentials | contained: the 6 quoted initial passwords were all already dead (login-only check), and the purge removed them from the database on 2026-12-19 (bead `9kg.119`) |
| Backups | pre-deploy backup taken inside the release window 2026-12-19T21:27Z and bound to the operation |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Active initiative and blockers

- **Active initiative:** stabilize production on `0fd358d`: watch the first link welcomes (gate g), measure reply
  readings on the corrected check, and release the two merged follow-ups: the link reissue bound
  (bead `catalyst-v2-9kg.125`) and the approval health part with Bob's routine-advance requeue (bead
  `catalyst-v2-9kg.124`).
- **Model-use approvals (2026-12-19, after report 150 was filed):** the owner approved the current terms for
  `clarification_draft`, `clarification_check`, `knowledge_answer_draft` and `knowledge_answer_check` and kept agent
  correspondence at level 2 (reference `owner-2026-12-19-model-use-terms-and-level-2`, approval records 36 to 39).
  All seven purposes pass the pre-call check. One of the two held applicants received the question round at
  23:33Z; the other's attempts had already run out and waits for the requeue to be released.
- **Owner actions waiting:** a new single-use restore-drill exception for the next release; and, from AAR 149,
  the hold-notice wording, one member's admin approval in the external organization, 4 qualification decisions
  and 1 Tier 3 item.
- **Deadline:** the V2-records mode expires on 2027-01-15; the six exporters (dy7.9.1–7) and commissioning (dy7.21)
  are needed before then.

## Next recommended milestone

The owner's model-use decisions, then the two held question rounds; gate g on the link welcome; seven days of reply
readings on the corrected check; then the exporters and recovery commissioning by 2027-01-15.

## Authoritative evidence

| Need | Source |
|---|---|
| Requirements and decisions | [002](002-PP-PROD-product-requirements.md), [011](011-PP-PLAN-master-blueprint.md) §4.6 |
| Authority and Bob | [039](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) |
| Release control and exceptions | [032](032-OD-CHNG-release-control-and-host-requests.md), [`deploy/production/guarded-rollout.md`](../deploy/production/guarded-rollout.md) |
| Engineering reports | [000-INDEX](000-INDEX.md), register [090](090-RA-REFF-remediation-register.md) |
| Live production state | `catalyst_health`, `catalyst_owner_digest`, `catalyst_case_status` on the production host (read-only) |
| Work state | Beads (`bd ready`, `bd show catalyst-v2-9kg.124`) |

Refresh this page at each material milestone. Do not add history here; history belongs in AARs.
