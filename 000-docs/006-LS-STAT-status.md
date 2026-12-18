# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Last verified | 2026-12-18T17:45Z (read-only production readback and repository state) |
| Classification | Public; aggregate counts only |
| Latest milestone AAR | [148](000-aars/148-AA-AACR-december-milestone-checkpoint-and-independent-review-handoff.md) |

## Revisions

| Item | Value |
|---|---|
| Main | `579255f` (PR #340, 2026-12-18) |
| Production | `cedaaf7` (PR #236), image `sha256:c53a405a68ee…5459e7`, deployed 2026-12-04T06:12:40Z by the plain rollout; 0 pending migrations |
| Gap | 106 commits and 10 migrations on main are not in production; oldest undeployed merge 13.8 days |
| Released tag | `v0.2.0` (`21c29a5`), not deployed |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory); reply interpretation level 1 (advisory); routine advance level 2; agent
correspondence level 2; countersign `automatic`; mailbox release `automatic`; credential mode `one_time_password`
(plaintext password by email); reply trust `sender_and_thread`; community grants off; hold notice off. Bob's item
resolver, standing backfills and the one-time link mode are on main only. Comparison with the recommended profile:
AAR 148 section 7.

## Operational health

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running; health timer every 15 minutes |
| Applicant flow | 193 applications, 106 active members; 23 activations in 2026-12-09 → 12-18 |
| Health anomalies | aged issued agreements (29), replies awaiting processing (25, oldest 2026-11-12), owed erasure handoff (1), effect journal never shipped, provisioning problems (2) |
| Staff queue | 103 open items (48 probably moot after a 2026-12-10 collector outage) |
| Backups | nightly logical backup and off-host ciphertext staging succeeded 2026-12-18 |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Active initiative and blockers

- **Active initiative:** the next production release of main (bead `catalyst-v2-9kg.111`) under owner decision
  `owner-2026-12-18-catalyst-production-first` (032 §4), using the single-use restore-drill exception (PR #340).
- **Blocker:** main's always-on seven-source onboarding-history guard needs six exporters that are not built
  (dy7.9.1–7). Deploying as-is would hold first-time applicant effects. The owner must choose: time-limited
  v2-records mode, build the exporters first, or deploy and accept the pause.
- **Outstanding owner decisions:** the guard gap; the deploy go; 4 qualification decisions; 2 Tier 3 items; paused
  applicants and counsel items from incident bbl.18; link-mode rollout gates; activation promotions; custodian key
  enrolment. Full list: AAR 148 section 10.

## Next recommended milestone

One guarded production release of main, then enabling Bob's resolver after its census, then recovery commissioning by
2027-01-15 (9kg.78.4, 9kg.78.6, bgl.18.14, dy7.17).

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
