# 151-AA-AACR — The December 20 release: approval health, Bob's routine requeue, the reissue bound and the receipt-step root cause

> Catalyst v2 is the Django system that takes a practitioner from application to an active Intent Solutions member
> with signed agreements and a company mailbox. "Bob" is its onboarding agent: the worker-side policies that act on
> routine cases. Report 150 recorded the second release of 2026-12-19 (`0fd358d`) and left two applicants held
> because two of the owner's recorded model-use approvals no longer matched the code. This report records what
> closed that gap, the release that carried it to production (`46ed92c`), what production showed afterwards, and
> the cause of the release stop that has now happened on two releases in a row. It is written for an independent
> engineer who has no access to the conversation history.

- **Lane:** full
- **Milestone:** production stabilization after the December 19 releases (beads `catalyst-v2-9kg.124`,
  `catalyst-v2-9kg.125`, `catalyst-v2-9kg.126`, `catalyst-v2-0es.3`)
- **Acceptance test:** a reviewer can tell from this report what production runs, which outcomes were observed in
  production rather than in tests, why the release was stopped after it was serving, and what remains open.
- **GitHub:** #352 (link reissue bound), #353 (approval health part and routine requeue); this report's PR (the
  receipt-step fix)
- **Period:** 2026-12-19T22:05Z → evidence cutoff 2026-12-20T03:20Z
- **Author:** engineering agent (Claude Code session, acting-CTO delegation of 2026-12-10)
- **Template:** 000-AA-TMPL v1.0.0

Evidence classes: **Observed** (read on the production host; read-only transactions for every count; named
settings, aggregate counts and codes only), **Repository** (code or documents in main), **Recorded** (from a Bead
or decision record), **Unknown**.

## Executive summary

- Production serves main `46ed92c` since 2026-12-20T03:08:46Z. The guarded rollout passed every stage and
  promoted the image at 03:05:08Z. The receipt step then stopped the services for 3 minutes 17 seconds, and a
  forward recovery started them again on the same image. **Observed.**
- The stop was not a fault in the release. The guard runs the receipt step from a private, verified copy of the
  deploy adapters, and that copy has never included the smoke program the receipt step calls. The call fails,
  its message is discarded, and the receipt records a failed smoke. Every guarded release fails there. This
  report's PR fixes it; the fix is not yet released. **Repository.**
- The owner approved the four outstanding model-use terms on 2026-12-19 and kept agent correspondence at level 2.
  One held applicant received the question round that evening. The other had used all its attempts before the
  approval; after this release Bob queued it once more and the round was sent at 03:15Z. No applicant is now held
  by an approval. **Observed.**
- Health now reports each model-use approval against the terms the running image computes, so a release that
  changes a field list is refused before it can hold applicants silently. All seven purposes read approved.
  **Observed.**
- Bob's limit on reissuing a credential link now counts only rounds that could have reached the member. The two
  members whose links would otherwise have been stranded at expiry can be reissued. **Observed (census); the
  reissue itself has not yet been needed.**

## 1. Intent

Clear the two applicants held by stale approvals, make that failure visible to health and to the release
readback, correct the reissue bound before the first one-time links expire, and release the result. The owner's
direction was to release once the requeue fix merged (reference `owner-2026-12-20-release-when-requeue-merged`).

## 2. What changed

| Change | Bead | PR and commit |
|---|---|---|
| The link reissue bound counts only credential rounds that may have reached the member: a round cancelled before any provider call for the missing link template, or ended only by the login-host outage with nothing sent, is not counted | `catalyst-v2-9kg.125` | #352, `8be5e00` |
| Health part `model_use`: each purpose is `approved`, `stale`, `revoked` or `never` against the terms the image computes; an anomaly only for a purpose an activation puts in use | `catalyst-v2-9kg.124` | #353, `46ed92c` |
| Coordinator action `requeue_routine_advance`: Bob queues one further routine advance for a run whose attempts were used up only by a model-use approval refusal, once the approvals pass; once per run | `catalyst-v2-9kg.124` | #353, `46ed92c` |
| The guard's verified adapters include the smoke program, and the receipt keeps the smoke's failing line | `catalyst-v2-0es.3` | this report's PR; **not released** |

No migration, setting, activation or approval changed with the release. The owner's four approvals were recorded
on 2026-12-19 through the owner-role command, each after its digest was re-read against the one shown to him.

## 3. Verification

### 3.1 The release (Observed)

- Main checks on `46ed92c`: 7 check runs, all passed (image built, scanned and attested).
- Rehearsal on the release commit: `tests/test_or04_rollout.py`, `193 passed in 283.34s`.
- Staged at 02:56:46Z with no service change (deploy `20261220T025646Z-46ed92c-r1`, image `sha256:9a3ce848…129d`).
- Checks with the target image against the live database before the run: no planned migration; the fence readback
  equals the approved activations; one uncertain journal intent, the accepted one that predates the release;
  health shows the five known anomalies and no `model_use` anomaly.
- Run started 03:00:14Z: preflight, fenced, migrated, before-start and serving all passed. Promoted 03:05:08Z.
- Receipt `20261220T030528Z` recorded `smoke_readback: fail`; the guard stopped web, worker and fetcher at
  03:05:29Z and the egress proxy at 03:08:28Z.
- Forward recovery at 03:08:45Z; all four services running on the promoted image at 03:08:46Z; the public form
  answered 200 at 03:09:00Z.
- The adapters' smoke run by hand at 03:11:53Z exited 0. The receipt step run by hand produced receipt
  `20261220T031302Z` with `operation: deploy`, `check_deploy: pass`, `smoke_readback: pass`. The hold files were
  then archived under the forward-recovery decision recorded on bead `catalyst-v2-9kg.126`.

### 3.2 The held question round (Observed)

Before the release, a read-only check found the one stuck case met every condition the new action requires. It
was the only open `routine_advance_failed` item. After the release:

| Time (UTC) | Record |
|---|---|
| 03:15:11 | `routine_advance_requeued` and the staff item resolved, both by the coordinator as the agent |
| 03:15:15 | the routine policy evaluated the case again |
| 03:15:28 | three questions approved by the policy; clarification round started and recorded as sent; the retry row finished on its first of three attempts |
| 03:15:51 | the message was accepted by the mail server |

The case moved to awaiting answers with no open item. Open `routine_advance_failed` items: 0.

### 3.3 Approval health (Observed)

`catalyst_health` on the serving image at 03:11Z: `model_use` configured, seven purposes, all in use, all
`approved`, no anomaly.

### 3.4 The reissue bound (Observed, 03:16Z)

A census with the released code: 79 provisioning requests and 101 credential rounds. 79 rounds count toward the
bound, 19 ended only by the login-host outage, and 3 were cancelled for the missing link template. Every request
counts exactly one round against a bound of three. The three members holding a live one-time link have 2, 5 and
5 rounds in total; under the earlier count the two with five could not have been reissued.

### 3.5 Tests and review

- #352: implementer lane `226 passed`; security and privacy review approved; 11 required checks passed on the
  merged head.
- #353: lanes `275 passed`, `177 passed` and `501 passed` on the first head; a security and privacy review
  (approve) and a workflow and correspondence review (request changes, no blocker). The fix-up added a
  current-run check, the stricter native-case test, a live-readiness check and tests for each; the workflow
  reviewer approved the new head. 11 required checks passed on both heads.
- Not run locally: the full suite. The hosted checks ran it on every head.

## 4. Production state and business outcomes (Observed, 2026-12-20T03:17Z)

| Measure | Before (2026-12-20T01:13Z) | After |
|---|---|---|
| Awaiting a decision | 5 (1 held by an exhausted question round, 4 for a person) | 4 (all for a person) |
| Awaiting answers | 20 | 21 |
| Open staff items | 70 | 69 |
| Applicants held by a model-use approval | 1 | 0 |
| Failed ledger rows since the release | n/a | 0 |
| Proxy 5xx responses since the recovery | n/a | 0 |
| Health anomalies | 5 | the same 5 |

Unchanged: 199 applications, 107 active members, 22 at agreements, 3 in provisioning each holding a live
one-time link (none yet used), 1 with agreements complete. No applicant reply has arrived since the release of
`0fd358d`, so the corrected reply reading still has a forward sample of one.

## 5. Failed attempts and root causes

### 5.1 The receipt step stops every guarded release

**What happened.** On 2026-12-19 and again on 2026-12-20 the guarded rollout passed every stage, promoted the
image and passed its serving check. The receipt step then recorded a failed smoke and the guard stopped the
services. Unplanned stops: about four minutes and 3 minutes 17 seconds.

**Cause (Repository).** `deploy/production/guarded-rollout.sh` copies a fixed list of adapters into a private
verified directory and runs `receipt.sh` from there. `receipt.sh` runs the `smoke.sh` beside it and sends its
output to `/dev/null`. The list does not contain `smoke.sh`. Under the guard the program does not exist; the
shell's "not found" is discarded with everything else; the receipt records `fail`. Run by hand from the host's
repository checkout, where the file exists, the same step passes, which is what both recoveries saw.

**Why it was not found sooner.** The rehearsal replaces `receipt.sh` with a stand-in, so 193 rehearsal tests
pass with the defect present. The adapter list in the guard is checked against a hand-written list in a test,
not against what the adapters actually call. And the receipt step kept no reason for its failure.

**What was ruled out, with production readings.** A long model call holding the worker's heartbeat: the second
run was timed to start just after Bob's sweep, and no model call ran in the window. A stale heartbeat: the
worker beats before every action and completed a row about once a second up to four seconds before the stop; in
steady state both heartbeats are at most five seconds old. Errors in the worker or fetcher: none logged in the
two minutes before the stop.

**A second fault behind the first (Observed, found in review).** The guard's private tree is under `/run`, which
the host mounts `noexec`. The guard therefore starts every program in that tree through `bash`. The receipt step
started its smoke by direct execution. With the missing file restored and nothing else changed, the step would
have failed again, with "permission denied", and stopped a third release. The independent review raised it from
the code; a read-only `findmnt` on the host confirmed the mount option. The discarded output had hidden both.

**Fix (this report's PR).** The guard's verified adapters and the release package carry `smoke.sh`. `receipt.sh`
refuses plainly when its smoke program is missing, starts it through `bash`, and keeps the smoke's failing line
in the receipt and in its message. A test derives the programs each verified adapter calls and requires each to
be in the verified list. The receipt tests run the real step from a tree built from the guard's own lists, with
no execute bit on the smoke. The gate's judgements and what stops services are unchanged.

**Residual risk.** The receipt step's smoke has never passed under the guard on the host; the next release is its
first real run. Three things differ from the host's promotion smoke, which runs the same adapter and passed on
both releases: the copy is the guard's verified one, it lives under `/run`, and it runs about twenty seconds
later. No test here can reproduce the host's mount. If the step fails, the receipt now says why. One thing this
showed and this PR does not change: the promotion smoke takes the adapter from the host checkout, not from the
guard's verified copy (recorded on bead `catalyst-v2-0es.3`).

### 5.2 A watcher that could not fire

The session's check watcher for the merged commit waited for at least ten check runs; main produces seven. It
was noticed when the release was otherwise ready, and the checks were read directly. No effect on the release.

## 6. Recovery posture and accepted risk

Unchanged from report 150: the effect journal has never shipped off the host and no production restore drill
has been run; the owner accepted this until 2027-01-15. This release used a single-use restore-drill exception
under the owner's release go. The pre-deploy backup was taken inside the release window and bound to the
operation.

## 7. Outstanding exceptions and owner actions

- Release the receipt-step fix. It needs the owner's go and a new single-use restore-drill exception.
- From report 149: the hold-notice wording, one member's admin approval in the external organization, four
  qualification decisions and one Tier 3 item.
- Agent correspondence at level 2 still has no sent answer to sample (039 section 12.1).

## 8. Next milestones

- Gate g on the link welcome: the three live links expire near 2026-12-20T22:00Z; Bob's reissue applies to any
  left unopened.
- Seven days of reply readings on the corrected check, measured against the baseline in report 150.
- The exporters and recovery commissioning by 2027-01-15.

## 9. Lessons

- When a step fails the same way twice, read the step's code before theorizing about timing. Two timing theories
  were recorded on the bead and one mitigation was tried in production before the code was read.
- A check that discards the output of the program it runs will hide its own packaging defect, and whatever
  second defect sits behind it.
- An independent review of a release-path fix is worth its twenty minutes. The author's fix was correct and
  would still have stopped the next release.
- A rehearsal that replaces a step with a stand-in proves nothing about that step. The step needs its own test of
  what it requires at run time.
- A list of "files this program needs" should be derived from the program, not written beside it.
- A health part that compares an approval with what the code computes turns a silent hold into a refused
  release.

## 10. Engineering efficiency

- **Pull requests:** two code PRs and this report's PR, one at a time in one checkout.
- **Local checks:** targeted lanes only; the full suite ran once per head in the hosted checks; the rollout
  rehearsal ran once on the release commit.
- **Review:** two specialists on #353 with narrow briefs; the first pass found a real gap (a requeue could settle
  an item for a run no longer current) and the fix-up was re-read by the reviewer who raised it.
- **Release:** one staging and one run. The pre-fence checks with the target image caught nothing because nothing
  in the release was wrong; the stop came from the guard's own packaging.
- **Waste:** one avoidable production stop. The cause was readable in the repository after the first stop on
  2026-12-19; it was found only after the second.
- **Evidence reuse:** each production fact was read once and recorded on its bead; this report cites the beads.
- **Outcome measure:** 1 applicant's question round restored (2 across both days), 0 applicants held by an
  approval, 2 members' credential reissue unblocked, 1 release-path defect explained.
