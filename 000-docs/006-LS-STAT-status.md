# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Last verified | 2026-12-19T07:30Z (named-setting readback in running web and worker, `catalyst_health`, repository state) |
| Classification | Public; aggregate counts only |
| Latest milestone AAR | [149](000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md) |

## Revisions

| Item | Value |
|---|---|
| Main | `78b3cf5` (PR #345, 2026-12-19) |
| Production | `78b3cf5`, image `sha256:779b386514e9…920ea6`, serving since 2026-12-19T06:46:42Z by the guarded rollout (deploy `20261219T064108Z-78b3cf5-v2rec3`); 0 pending migrations |
| Gap | none: production serves main |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
level 2 not ready, bead `9kg.120`); routine advance level 2; agent correspondence level 2; countersign `automatic`;
mailbox release `automatic`; onboarding history mode `v2_records` until 2027-01-15 (owner decision, no automatic
extension); credential mode `one_time_link` (the link welcome is a draft awaiting owner approval, so new credential
rounds stop before any provider call and no password is emailed); Bob's moot-item resolver on; all five standing
backfills on; community grants off (not configured); hold notice off (wording not approved).

## Operational health

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running on the serving image; worker heartbeat current; collector clean |
| Applicant flow | 197 applications, 107 active members; 0 live ledger rows on the 28 withdrawn or closed cases |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoff (1), effect journal never shipped, provisioning problems |
| Staff queue | 72 open items after Bob's first sweep (48 resolved by Bob) |
| Backups | pre-deploy backup taken by the guarded rollout 2026-12-19; recovery material verified the same day |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Active initiative and blockers

- **Active initiative:** stabilize the 2026-12-19 release (bead `catalyst-v2-9kg.111`) and Bob's activation
  (`catalyst-v2-9kg.115`).
- **Owner actions waiting:** approve the link welcome (template version 73) and send new links for the 3 rounds
  cancelled before it; approve the hold-notice wording; one member's admin approval in the external organization.
  Details: AAR 149 section 8.
- **Deadline:** the V2-records mode expires on 2027-01-15; the six exporters (dy7.9.1–7) and commissioning (dy7.21)
  are needed before then.

## Next recommended milestone

The controlled production link check and gate g after the template approval, then the exporters and recovery
commissioning by 2027-01-15, then the release-path audit (epic `catalyst-v2-0es`).

## Authoritative evidence

| Need | Source |
|---|---|
| Requirements and decisions | [002](002-PP-PROD-product-requirements.md), [011](011-PP-PLAN-master-blueprint.md) §4.6 |
| Authority and Bob | [039](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) |
| Release control and exceptions | [032](032-OD-CHNG-release-control-and-host-requests.md), [`deploy/production/guarded-rollout.md`](../deploy/production/guarded-rollout.md) |
| Engineering reports | [000-INDEX](000-INDEX.md), register [090](090-RA-REFF-remediation-register.md) |
| Live production state | `catalyst_health`, `catalyst_owner_digest`, `catalyst_case_status` on the production host (read-only) |
| Work state | Beads (`bd ready`, `bd show catalyst-v2-9kg.111`) |

Refresh this page at each material milestone. Do not add history here; history belongs in AARs.
