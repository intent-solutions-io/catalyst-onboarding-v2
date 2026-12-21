# Milestone 1.5 — Applicant recovery and automation integrity

## Catalyst operational health — Attention required

December 21, 2026, UTC. The owner reported a possible lost response. The collector had the answer.
A change in address confirmation requirements stranded two applications. A separate activation
check failed after a legitimate replacement link. These are confirmed defects. Neither correction
is deployed. Operations remain open under `catalyst-v2-bbl.24`.

### People needing owner attention

Three distinct qualification cases have low confidence, a security flag or a recommended hold
with repeat intake. Keep admission pending and review the specific evidence. An additional case
at the decision stage needs a corrected clarification after a wording check refused a promise.
Three legal flags on technical answers need human triage before any claim about a legal decision.
Counsel should review actual requests to change terms. Preserve existing terms and pauses meanwhile.
The exact number of decisions exclusive to the owner cannot be inferred from these flags.

### People waiting on Intent Solutions

At 18:36, 22 open cases with separate verified contact keys had a specific company duty.
This is a count of cases with evidence of work owed, not a proven count of natural persons or
of technical failures. Overlapping reasons are retained privately.

| Primary duty | Cases | Responsible party and exit condition |
|---|---:|---|
| Qualification | 3 | Authorized decision-maker records disposition against current evidence |
| Clarification wording | 1 | Reviewer removes unsupported commitment and approves an appropriate question |
| Material answers | 8 | Staff review advisory readings and settle questions, including three legal flags |
| Address proofs | 2 | Identity reviewer preserves original route and verifies a fresh response |
| Paused programme questions | 2 | Correspondence operator verifies approved answers before resumption |
| Agreement questions | 4 | Counsel or agreement operations reconcile terms, association and signer state |
| Mailbox release | 1 | Authorized reviewer reconciles incoming messages before release |
| Activation | 1 | Engineering verifies replacement history on a separately authorized release |

Earliest outstanding alternate-address answer arrived November 17 at 03:38 UTC, about 34 days
15 hours before the second read. An intervening challenge means this is elapsed time since
receipt, not proven continuous company delay. The oldest unresolved unowned pre-signing
correspondence dates to November 25. A November 12 support message belongs to an active member.
Application age and queue age do not measure exclusive company wait. The latter remains unknown
(`catalyst-v2-0es.4`). No contractual resolution time was established.

| Elapsed since first outstanding evidence | Under 1 h | 1–4 h | 4–12 h | 12–24 h | 24–48 h | 2–7 d | 7–14 d | Over 14 d |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Open cases with company work | 0 | 2 | 0 | 2 | 0 | 7 | 5 | 6 |

Use the first unresolved inbound timestamp per case except for decision readiness, refused
clarification, completed signing prerequisite or completed reveal, where the event creating
that duty starts the clock. No age was assigned from an application or item creation date.

### Normal applicant waiting

The next scheduled deadline was still ahead for 12 question cases, 13 signature cases and two
unopened links. No submitted case awaited verification. These 27 provisional applicant waits
exclude linked unresolved replies. A future timer cannot establish successful delivery alone.
The two unredeemed replacement links are at risk of the same activation defect after opening.

### Inactive applications

At 18:39:36 the worker's delegated `inactive_due()` and `unverified_due()` queries returned
empty with collection observed through 18:39:01. No closure was executed. Of 14 lapsed cases,
12 had agreements (four imported, one with expired withdrawal confirmation). Of two native question
lapses, one has an unresolved address change and one has an accepted December 21 00:00:20 lapse
notice. Its earliest quiet-period boundary is January 20, 2027 at 00:00:20 UTC, subject to a
complete fresh observation and all protections. Thus 13 lapsed cases sit outside the 22 company
duties. Five additional restricted cases and one historical one-reminder commitment account for
the remaining six open cases. Preserve the three declined-agreement pauses, two other pauses
and the prior contact promise. A lapse permits reopening. Administrative closure is distinct
from decline and withdrawal and preserves reapplication rights.

| Worker setting | Live | Proposed for prospective policy review |
|---|---|---|
| Verification resend limit and quiet time after final expiry | 3 and 7 calendar days | 1 and 3 calendar days |
| Question and signature reminders | One each after 5 business days | One each after 3 business days |
| Lapse after last automated message | 10 business days | 5 business days |
| Quiet time after accepted native question lapse | 30 calendar days | 7 calendar days |

These are configuration settings. Changing them requires policy, wording and release review.
Existing scheduled deadlines and exclusions need separate treatment. No setting changed.
Agreement and imported-case exclusions are implemented in code and survive shorter timers.

### Automation health and business outcome

Bob had reissued three unopened links before this investigation. One was redeemed. The
coordinator completed successive 15-minute sweeps, with all five backfills and the resolver
enabled in the worker. At 18:30 the coordinator had used zero of its 200 daily interventions.
The management container reported different enablement and heartbeat information. Use the
worker for activation evidence. The isolated health checks reported fresh heartbeats and
one healthy collector. A healthy process alone does not establish progress.

No incident recovery, administrative closure or new completion was verified during these two
reads. The three confirmed technical blocks remain. The true total of stranded people remains
unverified. The two reads are a baseline and a follow-up without intervention. They cannot
demonstrate a production improvement.

## Evidence and reconciliation

The owner authorized diagnosis and routine recovery on December 21, then clarified closure and
reporting. [039 §4](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#4-escalation)
records continuing expectations. [009](../009-DR-STND-developer-workflow-and-quality-contract.md)
and [011](../011-PP-PLAN-master-blueprint.md) preserve authority, privacy and release boundaries.
See [register 090](../090-RA-REFF-remediation-register.md) and [the index](../000-INDEX.md).

At 18:22 the single checkout held unpublished Milestone 2 commit `e12315b` and unrelated
instruction and tracker changes. No competing open PR was found. Shared Dolt history was pulled.
Main was [cad486e](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/cad486e04fa39fde0a44bfee9f6cfd16210868b9),
after [360](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/360) and
[361](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/361).
Worker image `sha256:c526f483b9f7c8b1fbce751484110e7ccbd756cd4ee5958d870d38ccee15f73f`
and start time December 20 18:35:44 match report 152's serving `e53b4e3`. Changes 357–361
were outside that image. History mode remained V2 records through January 15. No commissioning,
provider change, release, recovery exemption or second writer was introduced.

The restricted incident record is indexed by date and Bead in operational custody. Repeat with
read-only PostgreSQL transactions through the management interface. Enumerate every application,
including terminal stages, and use `case_explanation` as a starting point. Join messages, outbound
attempts, question links, reviewed outcomes, assessment and interpretation histories, pauses,
address changes, staff reasons, agreement reads, setups and actions by their own keys. Group
by application before counting distinct verified contact keys. Review unassociated mail separately.
Compare `catalyst_health`, owner digest, item census, standing dry runs and named worker settings.
Use the worker's lifecycle predicates before any individual closure. Reads span multiple statements
and live activity. They are not an atomic snapshot across systems.

| Supporting measure | 18:24:24–34 | 18:35:57–18:36:08 |
|---|---:|---:|
| Applications / active / open / withdrawn / closed | 204 / 108 / 68 / 14 / 14 | 204 / 108 / 68 / 14 / 14 |
| Open cases with identified company duties | 22 | 22 |
| Pending address changes without bound requests | 2 | 2 |
| Messages awaiting processing / distinct cases | 28 / 23 | 28 / 23 |
| Unowned human replies / cases | 6 / 5 | 6 / 5 |
| Unopened invitations / blocked activation | 2 / 1 | 2 / 1 |
| Open internal records / unmatched known-contact records | 77 / 10 | 78 / 11 |
| Review items / sender mismatches / held interpretation rows | 22 / 3 / 20 | 22 / 3 / 20 |

The latest arrival concerned an existing member. Of 28 messages, 14 belong to 11 active members,
nine to eight question cases and five to four agreement cases. Thirteen active cases have open
records overall. Keep account support separate. One withdrawn case also retained historical mail.
No account was revoked. The 65 imported mappings and 150 verified intake keys do not establish
complete cross-generation ownership. The 181 unresolved unassociated records included 175 unmatched
messages, four oversize exceptions and two identifier conflicts across 14 sender keys in total.
Provider notifications dominate. These keys are not applicant identities. Independent legacy archive,
external membership, provider mailbox and off-channel histories remain incomplete. No reliable
all-person zero or exclusive oldest wait follows from the projection.

At follow-up the 78 records comprised 25 unanswered escalations, 22 reply reviews, 11 unmatched
known-contact messages, three sender mismatches, three declines, three legal flags, three stale
collector notices, two repeats, one manual agreement, one legacy wait, one release refusal and
three mailbox-level issues. The three stale notices refer to completed agreement lapses. The
delegation permits question-lapse keys only. The human acknowledgement service requires a human
principal. No impersonation, blanket acknowledgement or expansion of the resolver was used.
Seven failed rows concerned five assessments, one verification and one evidence fetch. The cases
had advanced beyond those steps. Historical attempts remain intact.

## Incident mechanism and corrections

At 18:23–18:26 the restricted trace established one verified intake, successful assessment and
two open questions. A substantive answer arrived from a different address. Two messages matched
threads and failed sender checks. Four were unmatched. A confirmation reply referenced the other
side's challenge. Both outbound requests had SMTP acceptance, neither a confirmation. They preceded
the switch from replies to bound action proofs. Neither pending case has a proof request for either
side. The current backfill refuses a second offer. Expiration escalates a conflict. A trusted
reply in the original question thread from the verified address can enter processing without
changing addresses. It cannot clear identity restrictions by itself. Preserve original recipients,
review the unresolved change and do not transplant answers or generate proof from historical mail.

The new read-only check finds either missing bound request, counts the change once, reports
`replies.address_change_missing_proof`, identifies the case in the restricted digest and replaces
an inaccurate applicant-wait label in the staff explanation. Existing confirmation, trust, expiry
and authority rules remain. The rollout check may refuse the additional anomaly. Reconcile it
through the approved release process, never suppress it for rollout.

At 18:31:49 the activation scope returned no history despite a completed replacement reveal and
clean agreement history. The existing reader required a single series zero. The correction binds
a unique completed replacement only for activation. It requires contiguous same-request history,
the verified recipient, documented pre-send outages or missing-template cancellations, unopened
expiry, authorized reissue and exactly one final reveal. At 18:38–18:43 a separate read confirmed
that a prior cancelled round had been reopened by staff. The staff path requires matching opening
and resolution, same transaction, actor and request item. Unexplained exchanges remain blocked.
The change grants no welcome, reissue, mailbox or credential authority. After deployment verify
the existing action and history again, including any intervening held status, before release.

The worker used MiniMax-M3 with advisory assessment and interpretation, routine advance and agent
correspondence at level two. Seven purposes read approved. The [provider model table](https://platform.minimax.io/docs/api-reference/text-openai-api)
lists M3 and M4. The latter lacks live approval here. Historical interpretation attempts include
invalid output and three timeouts. An agent response attempt reported a rate limit December 16
11:00:23–11:00:38. Affected open assessments with earlier failures had subsequent success.
No model invocation occurred on the mismatched answer. Model errors do not explain either
confirmed defect. No fallback or external model test was run.

The recovery preview found no eligible backfill. Settlement lacked a resolved review on ten
messages, response evidence on six and still had an owner on twelve. Address offers had two
authentication exclusions and one age exclusion. No eligible retrust, setup resume or link
reissue was found. The periodic health monitor reports changes and the digest repeats persistent
warnings. Actual digest receipt and a continuous escalation service to an engineering agent
were not established. Keep this delivery gap on the existing incident Bead. No new service.

## Engineering efficiency and verification

December 21 UTC. The restricted evidence holds readbacks, per-case dispositions, timing and local
logs. No production write or external communication was performed. Synthetic PostgreSQL tests use
local providers. The Python 3.12 selector could not parse project syntax. Python 3.14 selected the
whole suite because the projection is unmapped. Use hosted full CI for the consolidated candidate.
Local checks target actual collector, proof, staff, activation, source grants and denial paths.
No migration, dependency, CI or journal writer changed.

Local runs used `PYTEST_ARGS` with `scripts/test.sh` (Python 3.14, PostgreSQL). Selections
overlap and must not be summed. Earlier runs describe development inputs only.

| UTC start | Selection | Result and reported test duration |
|---|---|---|
| 18:28 | Address change, coordinator, processing, acceptance and selector | FAIL 212 passed, one control fixture at wrong stage, 940.90 s |
| 18:30 | Corrected proof tests, outcomes, acceptance and selector | PASS 97 in 457.15 s |
| 18:33 | Owner replacement and source contracts | PASS 30 in 76.53 s |
| 18:34 | Replacement, acceptance and selector | PASS 42 in 172.30 s |
| 18:38 | Address proof, replacement and effect registry | PASS 30 in 126.25 s |
| 18:40 | Staff and delegated reissue, source grants, mapped tests | PASS 64 in 358.09 s |
| 18:41–18:48 | Same selection after stricter transaction and item binding | PASS 64 in 349.83 s |

Ruff 0.17.6, staged whitespace and redacted Gitleaks scan passed. The checkout Markdown
glob included unrelated historical review files under Git metadata and failed. The isolated
candidate archive passed Markdown and index validation. Full hosted regression, required
security checks, deployment and production acceptance were not run at filing.

Independent static review caught an ineffective stage fixture, welcome scope, recipient,
approval and staff receipt binding gaps. These were corrected and reviewed against Python diff
`43774ec3247043904a0e2e9fcd76c50b9612255fd0fe88ceb0c2500f10cccefa`.
Static review is separate from independent acceptance of the publication commit. Hosted
security, runner seconds, costs, cache ratios, cancellation cost, agent usage, artifact bytes,
time to operational readiness and future defect escape remain unmeasured at filing. No full
local duplicate or reused test result is claimed. See the candidate PR and shared Bead for
subsequent exact-head checks and review. No merge or release timestamp exists at filing.

Created `catalyst-v2-bbl.24`. Keep unanswered work on `bbl.18.4`, delivery on `bbl.14` and
`dy7.9.19`, interpretation on `9kg.120` and fallback qualification on `9dx`. No operational
closure. Preserve the inactive custody branch at `e12315b`. Resume `dy7.9.20`, then `dy7.9.21`,
only after audit and further owner direction. The milestone remains incomplete.

### Candidate correction and operational follow-up

At 19:04 UTC both missing-proof cases and the activation block persisted. Both closure queries
remained empty. The last observed coordinator sweep began at 18:58 UTC. Three apparent legal
flags involved technical or employment terminology. Keep the authorized review requirement.

The first [full run](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50873478714)
on [PR 362](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/362) at `6457d07`
ended at 19:11 UTC with 5,818 passes and one failure. Image scan, CodeQL and documentation passed.
The transaction marker privacy test caught direct access from credential processing. The correction
uses the existing model comparison `recorded_atomically_with` without changing the privacy test.
At 19:12 UTC the focused PostgreSQL run started. All three cases passed in 76.97 seconds including
both staff and delegated replacement paths. Ruff lint and formatting passed. The new revision
requires a fresh full hosted run and independent review. See the PR and shared Bead for results.

## December 21 amendment — integration and release preparation

Jeremy Longshore confirmed independent ChatGPT acceptance of `f543c55` and authorized its protected
merge. [PR 362](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/362#issuecomment-7925322112)
merged at 20:18:28 UTC as `a46a45bd00a24640f03bd9f971fe3dc5a34623f1`. Parent and tree matched.
[Full candidate CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50878500545)
passed 5,819 tests and 397 groups. [Main CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50890045835)
passed with tree reuse. The [main image](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50890041964)
passed the attestation and revision check. The target remains that commit. The approved future
cadence in [011 §4.6](../011-PP-PLAN-master-blueprint.md#46-controlling-decisions-and-historical-authority)
is separate from deployment.

At 20:31 UTC, 205 applications included 110 active and 67 open. Two routine activations completed.
The same 22 open cases still had company obligations. There were 26 normal waits, 13 further lapses
and six restrictions or historical reviews. Both address cases still lacked proof, and the replacement
activation remained blocked. The nine trusted answers on eight applications still had pending question
links. The two reply outcome gaps in the coordinator completeness check involved active members.
A worker dry run inside a read-only transaction hit lock errors. A separate supported dry run returned
the same exclusions as the initial investigation. No incident recovery was established.

At 20:20 UTC a preparatory backup passed verification of 72 table copies and 177 custody documents.
The guarded backup before migration remains mandatory. Rehearsal on the integrated revision passed
212 rollout tests in 365.71 seconds. Migration 0016 requires an isolated role and secret mapping
missing from the host. Keep the capture job disabled. Restore evidence or a fresh single-use owner
exception, verified host preparation, separate release authority and a sealed manifest remain required.
No live release, role grant, interruption or exception occurred.

[PR 363](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/363) addresses a release
preparation refusal. The package builder recognized the new proof warning but missed a live activation
warning generated from the keys of `_waits()`. The candidate reads literal wait keys from the target
revision and recognizes them only under `aged_waits`. No automatic approval follows. Six current worker
warnings and the new proof warning were recognized in a private preview. Only the health catalogue
changed between the two install maps. Recheck every warning before any interruption and stop on drift.
The live worker owns heartbeat evidence. A web-only check lacks the worker heartbeat.

The amendment's engineering checks began at 20:34 UTC. The release package, acceptance and test
selection suite passed 128 tests in 182.61 seconds. The synthetic tests cover rejection of a wrong
section, a misspelling and an action name. Static review found no blocking issue. The package
rebuild changed only its catalogue, with identical target files. These checks do not authorize
deployment or reuse of a previous exception. See PR 363 for the subsequent hosted results.

## PR handoff

Business acceptance: Recognize the observed activation wait for explicit release review and preserve previously promised deadlines.

Verification: Synthetic release package, acceptance and selection checks plus exact-target catalogue comparison. Require full hosted gates and exact revision review.

Migration: No schema or permission changes.

Privacy: Aggregate evidence only. Restricted records remain outside Git and tracker history.

Release prerequisites: Separate owner release authorization, guarded image and recovery evidence, anomaly reconciliation and worker readback.

Rollback and external effects: Revert through reviewed integration. Preserve all receipts and holds. Do not replay or resend.
