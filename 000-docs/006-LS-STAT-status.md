# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Last verified | 2026-12-20T03:17Z (`catalyst_health` in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest milestone AAR | [151](000-aars/151-AA-AACR-december-20-release-approval-health-routine-requeue-and-the-receipt-step-root-cause.md) (the December 19 releases: [149](000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md), [150](000-aars/150-AA-AACR-december-19-second-release-containment-recoveries-and-link-welcome.md)) |

## Revisions

| Item | Value |
|---|---|
| Main | `46ed92c` (PR #353, 2026-12-20) plus the receipt-step fix and this status update |
| Production | `46ed92c`, image `sha256:9a3ce8482ac6…129d`, promoted 2026-12-20T03:05:08Z by the guarded rollout (deploy `20261220T025646Z-46ed92c-r1`), stopped by the guard's receipt step at 03:05:29Z and serving since the forward recovery at 03:08:46Z (AAR 151 section 5.1); no migration |
| Gap | the receipt-step fix (bead `catalyst-v2-0es.3`): release tooling only, no application change |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
the quote-location fix is live, bead `9kg.120`); routine advance level 2 (conforms on its record, 039 section 12.1; clarification questions restored, bead `9kg.124`);
agent correspondence level 2 (kept by the owner on 2026-12-19; the two knowledge-answer approvals were recorded
that day, and no answer has been sent yet); countersign `automatic`; mailbox release `automatic`; onboarding history mode `v2_records` until
2027-01-15 (owner decision, no automatic extension); credential mode `one_time_link` with the link welcome approved
(template version 73, 2026-12-19T21:44Z); Bob's moot-item resolver on; all five standing backfills on; community
grants off (not configured); hold notice off (wording not approved).

## Operational health

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running on the serving image; worker heartbeat current; collector clean |
| Applicant flow | 199 applications, 107 active members, 22 at agreements, 21 awaiting answers, 4 awaiting a decision (all for a person), 3 in provisioning (each holding a live one-time link sent 2026-12-19), 1 with agreements complete, 0 in assessment |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoffs (3), effect journal never shipped. The provisioning problem cleared with the three reissues |
| Staff queue | 69 open items |
| Stored credentials | contained: the 6 quoted initial passwords were all already dead (login-only check), and the purge removed them from the database on 2026-12-19 (bead `9kg.119`) |
| Backups | pre-deploy backup taken inside the release window 2026-12-19T21:27Z and bound to the operation |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Active initiative and blockers

- **Active initiative:** stabilize production on `46ed92c`: watch the first link welcomes (gate g), measure reply
  readings on the corrected check, and release the receipt-step fix (bead `catalyst-v2-0es.3`) so a guarded
  release no longer stops after it is serving.
- **Model-use approvals:** the owner approved the current terms for the two clarification and two knowledge-answer
  purposes on 2026-12-19 and kept agent correspondence at level 2 (reference
  `owner-2026-12-19-model-use-terms-and-level-2`). All seven purposes read `approved` in the new `model_use`
  health part. Both held question rounds have been sent; no applicant is held by an approval.
- **Owner actions waiting:** the go and a single-use restore-drill exception for the release that carries the
  receipt-step fix; and, from AAR 149, the hold-notice wording, one member's admin approval in the external
  organization, 4 qualification decisions and 1 Tier 3 item.
- **Deadline:** the V2-records mode expires on 2027-01-15. The publishers and the guard exist for all seven sources;
  what the six external sources lack is a capture producer and its custodian inputs. The shared capture kit and the
  identity source's producer are in main, not released and not commissioned (141 step 8a). Still to build: the
  correspondence, mailbox, agreements and membership producers (dy7.9.4–7), the first-generation archive reader
  (dy7.9.1), then commissioning (dy7.21).

## Next recommended milestone

Release the receipt-step fix; gate g on the link welcome (the three live links expire near 2026-12-20T22:00Z);
seven days of reply readings on the corrected check; then the exporters and recovery commissioning by 2027-01-15.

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
