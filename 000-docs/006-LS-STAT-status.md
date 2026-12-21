# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Earlier snapshot | 2026-12-20T19:10Z (`catalyst_health` and named settings in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest operational review | 2026-12-21T19:04Z (worker follow-up, census at 18:36 UTC) |
| Latest milestone AAR | [154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md) (earlier reports include [153](000-aars/153-AA-AACR-december-21-milestone-1-correspondence-retry-and-agreements-history-capture.md), [152](000-aars/152-AA-AACR-december-20-milestone-capture-producers-released-census-and-january-15-risk.md), [151](000-aars/151-AA-AACR-december-20-release-approval-health-routine-requeue-and-the-receipt-step-root-cause.md), [150](000-aars/150-AA-AACR-december-19-second-release-containment-recoveries-and-link-welcome.md), [149](000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md)) |

## December 21 operational update

**Catalyst operational health — Attention required.** [Report 154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md)
supersedes the December 20 flow counts below. At 18:36 UTC, 22 open cases had an internal next step,
27 had a scheduled applicant wait, 13 further cases had lapsed and six had separate restrictions or historical
review. No case qualified for administrative closure at 18:39 UTC. Main `cad486e`, serving `e53b4e3`.
Milestone 1.5 (`catalyst-v2-bbl.24`) preempts Milestone 2 through independent audit and further direction.

## Revisions

| Item | Value |
|---|---|
| Main | `c16111e` (#360, 2026-12-21) plus #361 (agreements capture producer, report 153); #357 to #361 are merged and not deployed |
| Production | `e53b4e3`, image `sha256:c526f483b9f7…f73f`, deploy `20261220T182925Z-e53b4e3-r1`, serving since 2026-12-20T18:35:44Z after one guarded attempt with no intervention (receipt `smoke_readback: pass`); migrations `workflow.0012` and `0013` (capture role grants) |
| Gap | main is ahead of production by #357 to #361 (migrations `workflow.0014` to `0016`, grant-only); next release needs an owner go |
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
| Applicant flow | 107 active members; 64 open cases: 35 with an item waiting on Intent Solutions (oldest 44 days), 26 waiting only on the applicant (oldest 17 days), 3 in provisioning (each holding a live one-time link sent 2026-12-19); 0 waiting on a provider, a model or an unowned item (AAR 152 section 10) |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoffs (3), effect journal never shipped. The provisioning problem cleared with the three reissues |
| Staff queue | 71 open items |
| Stored credentials | contained: the 6 quoted initial passwords were all already dead (login-only check), and the purge removed them from the database on 2026-12-19 (bead `9kg.119`) |
| Backups | protected pre-deploy backup taken inside the release window, finished 2026-12-20T18:34:32Z and bound to the operation |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## December 20 initiative and blockers

- **Active initiative:** stabilize production on `e53b4e3`: watch the first link welcomes (gate g), measure reply
  readings on the corrected check, and settle how the January 15 transition is met.
- **Model use:** production runs `minimax:MiniMax-M3`; all seven purposes are approved for it and read `approved`.
  MiniMax-M4 is neither configured nor approved, and there is no independent fallback route (epic
  `catalyst-v2-9dx`, research and backlog only).
- **January 15 (at risk):** after 2027-01-15 every onboarding effect needs a receipt from all seven history
  sources. The identity and correspondence producers are released but not commissioned; the first-generation,
  membership, mailbox and agreements producers do not exist; no source has input suppliers; production has no
  receipt mount (Inferred from the production profile, not read on the host). The owner's decision between commissioning all seven and amending the temporary mode is due
  2026-12-23 (bead `catalyst-v2-dy7.21.3`; AAR 152 section 14).
- **Owner actions waiting:** that decision; model key posture and routes (`catalyst-v2-9dx.1`); and, from AAR 149,
  the hold-notice wording, one member's admin approval in the external organization, 4 qualification decisions
  and 1 Tier 3 item.

## Next recommended milestone

The owner's January 15 decision, then the remaining producers, the signing-link derivation and the Sent supplier
under it; gate g on the link welcome (the three live links expire near 2026-12-20T22:00Z); independent recovery by
2027-01-15 (bead `catalyst-v2-9kg.127`).

## Authoritative evidence

| Need | Source |
|---|---|
| Requirements and decisions | [002](002-PP-PROD-product-requirements.md), [011](011-PP-PLAN-master-blueprint.md) §4.6 |
| Authority and Bob | [039](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) |
| Release control and exceptions | [032](032-OD-CHNG-release-control-and-host-requests.md), [`deploy/production/guarded-rollout.md`](../deploy/production/guarded-rollout.md) |
| Engineering reports | [000-INDEX](000-INDEX.md), register [090](090-RA-REFF-remediation-register.md) |
| Live production state | `catalyst_health`, `catalyst_owner_digest`, `catalyst_case_status` on the production host (read-only) |
| Work state | Beads (`bd ready`, `bd show catalyst-v2-dy7.21.3`) |

Refresh this page at each material milestone. Do not add history here; history belongs in AARs.
