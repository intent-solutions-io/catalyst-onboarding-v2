# Catalyst bbl: live pipeline health tranche

> Catalyst v2 is the live onboarding system, and development continues alongside it. A read-only
> production census on 2026-12-09 found replies stuck behind a permanent false alarm, failed-row counts
> that overstated outstanding work, and held rows that nothing would ever release. This report covers the
> six pull requests and one read-only investigation that addressed those findings between 2026-12-09 and
> 2026-12-10. The epic remains open.

- **Lane:** lightweight
- **Epic or milestone:** Keep the live onboarding pipeline healthy and fully owned while development
  continues (epic `catalyst-v2-bbl`, open). `bbl.14` (credential delivery mode) is in progress.
- **Acceptance test:** the epic's own test is not in the gathered evidence. The governing target, quoted
  on `bbl.12`, is "Directive §5 target: zero unexplained stalls."
- **GitHub:** #291, #293, #294, #296, #305, #306 (below). `bbl.15` had no PR.
- **Period:** 2026-12-09 21:32:11Z → 2026-12-10 13:53:17Z (merge times), plus the `bbl.15` investigation
  on 2026-12-10
- **Author:** Claude Code operator session, drafted 2026-12-11 from PR and Bead records
- **Template:** 000-AA-TMPL v1.0.0

The incident bead `bbl.8` (verification key rotation) belongs to this epic and is reported separately in
[142](142-AA-AACR-incident-verification-key-exposure-and-rotation.md).

## What

| PR | Bead | Merge (short) | Merged (UTC) | Change |
|---|---|---|---|---|
| [#291](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/291) | `bbl.1` | `fb1b6ab` | 2026-12-09 21:32 | `resolve_item` settles a reply to `processed` when its last `reply_needs_review` item resolves. It does so only under a message lock, with no pending question link, no queued, running or held action keyed to the message, and bound response evidence. Adds the owner command `settle_reviewed_replies`, which dry-runs by default; `--apply` requires `--approval-ref` |
| [#293](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/293) | `bbl.2` | `dd7de32` | 2026-12-09 23:47 | The daily owner digest gains a "Health still active: N" section, naming each anomaly with its oldest age. A failing health check is printed as a defect, and the digest still sends |
| [#294](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/294) | `bbl.3` | `d1f1e62` | 2026-12-10 00:02 | `queue_health()` reports `failed_superseded`, `failed_internal` and `failed_outstanding` (with a by-kind breakdown), compared by the monotonic ledger key. These are reported, not paged |
| [#296](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/296) | `bbl.4` | `513904b` | 2026-12-10 03:43 | Test only. The aged-wait health test freezes only `config.system_health`'s clock, so a slow run cannot age the new hold |
| [#306](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/306) | `bbl.13` | `df2a503` | 2026-12-10 12:48 | Test only. The address-change dispatch-collision test pins the worker poll interval and makes the two queued sends due explicitly. Its assertion is unchanged |
| [#305](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/305) | `bbl.12` | `0e81601` | 2026-12-10 13:53 | One receipt-gated release function, `workflow/release_held.py`, used by the owner command `release_wait_exceeded` and by Bob's sweep step (authority slice L). It covers rows held for `wait_exceeded` and `outside_authority`. Each case gets one `agent_wait_exceeded` item owned by Bob, which escalates to the owner after `CATALYST_HELD_WAIT_ESCALATE_SECONDS` (default 7 days). Discovery offers wait-exceeded rows. The clearance screen gains accurate cancelled and uncertain states |

**`bbl.15` (no PR; read-only).** On 2026-12-10, production had six queued rows that had never been
claimed, 7 to 31 days past due. All six were correctly skipped by `claim_next`, because each subject
carries an `AutomationPause` and each kind is automated. The system had paused four after the applicant
declined the agreement, and two were paused on the owner's confirmation. None was a missed company
obligation, and no state was changed. The bead notes that these pauses sit at the class 4 / staff boundary.

**Release and activation status (Existing):** all six PRs are merged on main. None is recorded as
deployed. The `a28.10` production receipt records production serving `cedaaf7` on 2026-12-10. Owner
steps still due after release:

- `settle_reviewed_replies`: a dry run, then `--apply --approval-ref`, for the 18 stuck replies #291
  describes. The release and the apply each need a separate go.
- Bob's release step (#305): takes effect on release, still bounded by the receipt and authority gates.
  The source cycle timer is still off, per #305.

## Why

The 2026-12-09 census found:

- **Stuck replies.** 18 human, identity-established replies were stuck in `awaiting_processing`. This kept
  `aged_waits.replies_awaiting_processing` active, with no owner, from at least 2026-12-06, which hid real
  backlog and could suppress lapse handling.
- **Overstated failures.** 39 failed rows overstated outstanding work.
- **Silent anomalies.** The 15-minute health check reports only on change, so a persistent anomaly went
  quiet after one alert.

The `dy7.11.8` security review then found that no code released a held `provision_create` row, so a
staff-approved mailbox could stall forever and unseen (`bbl.12`). Two flaky tests (`bbl.4`, `bbl.13`)
were costing hosted CI re-runs.

The PRs record these alternatives:

- **Settle inside `resolve_item` over each caller (#291).** Restore replay re-derives the settlement.
- **Extend the existing digest over a new job or channel (#293).**
- **Compare by ledger key over `created_at` (#294).**
- **A receipt-gated release over an attestation override (#305).**
- **Freeze the clock over widening thresholds (#296), and fix the test over changing the product's
  resume behaviour (#306).**

## Verification

Required checks recorded on each PR are identical across all six:

- SUCCESS: "Choose the CI lane", "Build and scan the image", "Markdown lint and doc index check", test
  shards 0/4 to 3/4, and "Runtime checks (Python 3.14.8, PostgreSQL 16.15)".
- SKIPPED: "Attest the image (main only)", by design on pull requests.

A CodeRabbit status is SUCCESS on #291, #293 and #305, and NEUTRAL on #294, #296 and #306. It is not a
gate (009 §2.1). Each bead records a safe-merge with 9 required checks.

| PR | Merged head | Local evidence (as the PR or bead reports it) | Independent review (bead) |
|---|---|---|---|
| #291 | `07ff8ce` (owner-authorized) | The PR reports 185 passed on `0179d28` (rework lane) and 100 passed on `07ff8ce` | Correspondence review BLOCK, then re-review APPROVE |
| #293 | `8fc745a` (owner bounded delegation: authorized `2ca06cd` plus conflict-free main merges, range-diff unchanged) | The PR reports 82 passed | Operations APPROVE with two fixes, both made |
| #294 | `4252012` (same delegation; authorized `8e7450a`) | The PR reports 34 passed, and 79 passed for the adjacent health modules | Operations BLOCK, fixed in `41442dd`; re-review APPROVE |
| #296 | `57c2804` (owner-authorized) | The PR reports the test passing 3 of 3 runs. A deliberate 4 s stall failed without the freeze with the original error and passed with it | Independent review APPROVE |
| #306 | `6dca035` (tree equal to merge `df2a503`) | The PR reports three consecutive runs of 81 passed (440 s, 481 s, 396 s). The CI symptom was reproduced deterministically with a 3600 s poll | Independent QA APPROVE |
| #305 | `39a40f0` | The PR reports "`354 passed in 871.57s`" on `6afc9c0` and 321 passed on `1d32a79`. The bead reports 406 passed on fix commit `0d26039` | Security BLOCK (one high, three medium, one low), fixed in `0d26039`; re-review APPROVE, including an audit showing Bob's item delays no applicant |

`bbl.15` verification: read-only production observation recorded on the bead, counts only. No change was
made, so there is nothing to test. Deployment and operational verification for the PRs: NOT RUN.

## Rollback

Revert the merge commits in reverse order. No PR in this tranche adds a migration; each body records "No
migration" or "Tests only". This drafting session could not run `git show --stat`, so that check was not
repeated.

1. Revert #309 (`6406ee8`) and #310 (`bb19de3`) from report 143 first. Both build on #305.
2. `0e81601` (#305). Released rows are ordinary queued rows that the worker re-guards, per the PR.
3. `df2a503` (#306) and `513904b` (#296). Tests only.
4. `d1f1e62` (#294) and `dd7de32` (#293). Reporting only.
5. `fb1b6ab` (#291). Replies already settled by an applied repair stay settled. The revert does not
   reverse data.

The rollback path was not exercised.

## Next

Epic `bbl` stays open.

- `bbl.14`: the credential delivery mode, for the owner's ruling. In progress. The inert `one_time_link`
  mode (`bbl.14.1`) is committed on an unmerged branch.
- After release, the owner runs `settle_reviewed_replies`: dry run, then apply. The bead also records one
  reply for staff follow-up.
- `bbl.3` follow-ups: recovery paths for internal failures. `twenty_project` http_400 is linked to
  `bgl.18.17`; `file_copy` `mailbox:unreachable` is recorded on `bbl.3`.
- `bbl.12` follow-ups:
  - `crm/projection.py` should use `blocking_items`, so Twenty does not flag Bob's own item;
  - a test for the discovery batch limit with held rows;
  - a test for the held and queued dedupe case.
- `bbl.13` suggestion: a negative control in which no collision lets the pair send.
- `bbl.11`: production has no `LOGGING` configuration (filed from `dy7.10.2`). Its state is not in the
  evidence.
- `9kg.78.4`: the host `restore_drill.overdue` anomaly noted in #293.
- `bbl.8` follow-ups: report 142, section 9.

## Required remediation record

| Section | Content |
|---|---|
| Identification | Not a numbered remediation. Beads `bbl.1`, `.2`, `.3`, `.4`, `.12`, `.13` and `.15`; PRs and merges above |
| Findings addressed | The census findings under Why |
| Engineering verification | Above |
| Architecture impact | One release function shared by the owner and Bob. Health and digest reporting extended. Invariants preserved per the PRs: one ledger and one worker, never DONE on release, re-guard at dispatch |
| Production impact | Merged; not deployed. `bbl.15` was observed in production read-only |
| Remaining risks | Per #305: held rows now compete for the discovery batch (untested), and the held and queued dedupe has no dedicated test |
| Governance compliance | Owner exact-SHA authorization (#291, #296) and the owner's bounded delegation (#293, #294) are recorded on the beads. #305 and #306 rely on the owner's 2026-12-10 direction and the acting-CTO delegation of that date; no per-SHA owner authorization is recorded for them. All six were merged with safe-merge. Classification: Recorded but independently unverified |
| Owner decisions | `bbl.14` credential mode; the release go; the `settle_reviewed_replies` apply go |
| Completion | Partially complete; epic open |

## SDLC and CI/CD efficiency

- **Window and population:** six PRs merged 2026-12-09 21:32Z to 2026-12-10 13:53Z, plus one read-only
  investigation. Sources are the PR records and beads.
- **Lanes:** focused PostgreSQL module lanes ran locally. `select_tests` mapped #291 and #293 to the whole
  suite (119 of 149 and 106 of 149 modules), so the hosted full lane was the gate. No local full-suite
  duplication is recorded.
- **Flake cost recovered:** `bbl.13` traced the two red hosted runs on #300 (heads `6af8f42` and
  `531d0cc`) to a test race. `bbl.4` came from one local failure. Hosted job-seconds lost to these runs
  were not measured.
- **Local durations reported:** 871.57 s (#305), and 440, 481 and 396 s (#306). Others not recorded.
- **Reused evidence:** #293 and #294 merged on heads that differed from the authorized SHA only by
  conflict-free main merges, with range-diff showing the PR's own commits unchanged (bead). Hosted
  required checks re-ran on the merged heads. This is authorization reuse, not test-evidence reuse.
- **Runner job-seconds, wall time, cache hits, billed spend and agent compute:** not measured.
- **Proposed change to required controls:** none.
