# Applicant operations and correspondence

## 1. Catalyst operational health — Attention required

**The company contacted all 21 applicants. All 21 still need a company action.**
One of the original 22 had already recovered in [report 155](155-AA-AACR-production-release-and-applicant-recovery.md).
No further application advanced in this production pass. The worker was running and collecting mail.
Operational acceptance remains open under `catalyst-v2-bbl.24`.

| Business measure | Before | After |
|---|---:|---:|
| Original company obligations resolved, cumulative | 1 of 22 | 1 of 22 |
| Applicants with a remaining company obligation | 21 | 21 |
| Applicants in that group with a service message accepted this pass | 0 | 21 |
| Normal response windows | 24 | 24 |
| Lapsed outside the company group | 14 | 14 |
| Other restrictions or prior commitments | 6 | 6 |
| Open applications | 65 | 65 |
| Eligible inactive or incomplete verification closures | 0 | 0 |

**People needing an owner decision.** Three individual qualification decisions remain.
A separate earlier approval stands. Its original identity, questions and authenticated record
still need reconciliation. Counsel retains decisions about contractual interpretation.
Routine correspondence also needs an authenticated reviewer to settle questions under the current settings.

**People waiting on the company.** The oldest outstanding evidence dates from November 17 at
03:38 UTC, about 35 days and one hour before the final census. An intervening challenge and
new assistance prevent attributing that whole interval to company delay. The oldest trusted
answer in the eight-case review dates from December 9 at 03:40 UTC.

**Normal applicant waiting.** Twelve applicants have time left to answer questions and twelve
have time left to sign. None in this group owe verification or credential redemption.
No reminder was added.

**Inactive applications.** Of 15 lapsed applications, one has an unresolved response already
counted in the 21. Thirteen agreement lapses are outside the question closure procedure.
One accepted question lapse notice starts an existing 30-day period ending January 20, 2027
at the earliest. Eligibility must be rechecked then. The six other cases cover three declined
instruments, one manual agreement, one protected notice and a historical reminder commitment.

**Automation and business outcome.** The live coordinator ran without queuing a repair.
The operator answered existing correspondence and clarified who owed the next action.
The operator verified provider acceptance and Sent copies for 26 individual service emails to
25 contacts. These include four active members and one response to a new follow-up.
There were zero newly confirmed question outcomes, NDAs, User Agreements, countersignatures,
provisioned mailboxes, credential deliveries, activations or administrative closures.

## 2. Scope and acceptance

This full incident report follows [report 154](154-AA-AACR-applicant-recovery-and-automation-integrity.md)
and [report 156](156-AA-AACR-operational-recovery-and-applicant-obligations.md).
The December 22, 2026 owner directive authorized routine operations through existing channels.
Codex performed the operations and recorded individual receipts privately under
[009 §2.4](../009-DR-STND-developer-workflow-and-quality-contract.md#24-exceptional-production-operators).
The acceptance test requires no person unnecessarily waiting for a company action within
existing authority. The remaining restrictions and lack of verified progression leave this
test **open**. Independent operational acceptance is pending.

The case record covers all 206 applications, including 113 active, 14 closed and 14 withdrawn.
The 21 carried cases have distinct verified contacts. No alternate address was assumed to
belong to an applicant. An additional ordinary signing wait explains the change from the
64 open applications at the end of report 156. No imported record was replayed.

## 3. Production and authority

Web, worker and fetcher served [a46a45b](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/a46a45bd00a24640f03bd9f971fe3dc5a34623f1)
from image index `sha256:538a6323d65e41bf928289019e5b1b03c6dd39840eb1a7e38399be352558c125`.
Main remained [c330747](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/c33074731d33bc7b1d6b542f44b2514d2e2ee36c).
The sole implementation branch `fix/catalyst-v2-bbl.24-paused-reply-review` and
[draft PR 365](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/365) stayed at
[a9ec543](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/a9ec54348e21abbcfea2aa25e22719f9b6e9dd43).
This local report has no integration or release. No runtime change, deployment, new identity,
model change, access expansion or new service was performed.

The [authority matrix](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md)
applies together with effective settings. Routine advancement was at level two, reply
interpretation at level one. The deployed worker used MiniMax-M3. Approval records and recent
successful assessments agreed. No active M4 route, alternate fallback or current model outage
was established. Temporary V2 history mode remains in force through January 15, 2027.
Coverage of unattached first-generation history remains incomplete.

## 4. Verification evidence

All times below are December 22 UTC. The restricted evidence is keyed by the incident and
observation time. Contact identities, text, private links and provider identifiers stay there.

| Time | Evidence and result |
|---|---|
| 04:10:54 | Operations scope, exclusions and responsible operator recorded |
| 04:12:22–04:12:32 | First read-only case census, historical membership, signatures, message and action comparison |
| 04:12:54–04:13:34 | Ten production previews completed, including the resolver and five standing backfills |
| 04:15:29–05:07:18 | Individual, reviewed service correspondence through the approved company sender |
| 04:33:20–04:33:26 | Compared signing provider templates with registered digests and checked the controlled User Agreement original |
| 04:42:25–04:42:31 | Live `catalyst_reconcile --json` examined 65 open cases and queued zero repairs |
| 04:43–04:46 | Effective grants, decision eligibility, reviewer access and saved evidence checked |
| 04:54:46 | Existing countersignature successor deferred again on the history guard |
| 04:55:01–04:55:38 | Second set of ten previews completed, with no eligible recovery |
| 04:57:34 | Bounded provider listing and 30 matching envelope checks completed |
| 05:00–05:03 | Legacy chronology, unmatched rollup preview and reminder-to-question comparisons |
| 05:07:29 | Independent Sent readback matched 26 unique Message-IDs, sole recipients, headers and subjects against SMTP receipts |
| 05:08:39–05:09:18 | Runtime, final census, closure selectors, ledger, provider holds and health checks |

Reproduce the comparison in the authorized production context with read-only snapshots.
Start with `config.onboarding_outcomes.case_explanation`. Join by case and verified contact
to the original 22, the recovered activation and the previous 21. Compare individual
question links, interpretations, address proofs, accepted sends, provider custody,
restrictions, assessment and decision history, current actions and actual stage events.
Inspect the sender mailbox, monitored correspondence and available direct replies separately.
The listing covered three pages of 50 records plus known envelopes read individually as needed.
It does not establish the absence of older unlinked records outside that sample.

The production previews used `catalyst_reconcile --dry-run --json`,
`catalyst_item_resolver_census`, `catalyst_standing_backfill_census`,
`release_wait_exceeded` for countersignature and activation, `correspondence_retrust`,
`settle_reviewed_replies`, `correspondence_offer_address_change`,
`provisioning_setup_resume` and `provisioning_link_reissue`.
The separate `correspondence_unmatched_rollup` preview found no eligible match.
Both `inactive_due()` and `unverified_due()` returned empty under deployed settings.

The web intake, liveness and database readiness probes returned HTTP 200.
The worker heartbeat was five seconds old. Through 05:09:07, the worker completed 56
collections, 396 agreement reads, four reconciliation sweeps and four verification
expiry sweeps. There was no application event during the measured interval.
The production health command exited 1. Six warnings remained for aged issued agreements,
unprocessed replies, an erasure handoff, absent journal shipping, missing address proofs
and unowned human replies. None were suppressed.

## 5. Remaining obligations and causes

Every row below remains open at the application level. Each contact received a response
or status update accepted by the sender. No receipt proves inbox delivery or acceptance of terms.

| Primary group | People | What was done | Responsible party and completion evidence |
|---|---:|---|---|
| Original address recovery | 2 | Sent original-thread instructions to verified addresses. Preserved prior answers and approval where given. | Applicant replies from original address. Identity reviewer reconciles the pending change. A trusted response alone cannot clear missing proof. Verify questions and subsequent qualification before any NDA. |
| Submitted answers | 8 | Read nine trusted messages, acknowledged all eight people and identified three technical or occupational references unrelated to changes in agreement terms. | Authorized reviewer confirms 19 pending links to 17 questions. Preserve a substantive reply alongside its later status inquiry. Verify reassessment or a specific remaining gap. |
| Qualification | 3 | Prepared individual evidence and recommendations. Answered a new timing inquiry. | Owner decides on each record. Authorized review must capture the rationale and verify any resulting agreement handoff. |
| Clarification | 1 | Confirmed that no request had gone out. The rejected draft implied an unsupported benefit. | Question approver chooses only missing information in neutral language. Verify one accepted request. |
| Program questions | 2 | Answered outstanding exam route, timing and prerequisite questions. | Correspondence reviewer binds the actual replies and checks authority to resume both pauses. |
| Agreement correspondence | 4 | Addressed administrative gaps, document access and signature status. | Two paused reviews need response reconciliation and any remaining terms determinations. One needs counsel on use and disclosure. One needs matched correspondence before the existing company signature can continue. |
| Mailbox release | 1 | Verified both executed documents in custody and answered access questions. | Identity and provisioning reviewers reconcile three messages and a separate identifier collision. Verify one release, provider acceptance, redemption and activation in order. |
| **Total** | **21** | **21 distinct verified contacts** | **Zero verified exits from the original outstanding group** |

The two address cases have four historical confirmation sends and no bound proof on either
side. Expiry creates a conflict. The deployed path cannot record a safe cancellation retaining
the original address. Neither case has an NDA created, issued or accepted for delivery.
See [address reconciliation](../../correspondence/address_change.py#L254) and
[admission guards](../../workflow/owner_execution.py#L127).

The nine readings proposed five complete, three partial and one unaddressed result.
[Reply application](../../correspondence/processing.py#L1130) stops below level two.
The manual route checks a [human principal](../../accounts/principals.py#L8).
Business direction in chat does not create an authenticated application receipt. The approved
operator context had no usable staff session or equivalent terminal action. No protected
decision was attributed to another person.

Across six unowned messages on five paused records, prior resolutions lack linked response
evidence. One record belongs to an active member. The pending review correction in PR 365
has no production effect. Three completed agreement lapses failed the resolver's supported
key check. Two active records have historical replies lacking outcome evidence. These
overlaps and all 81 open administrative records were checked separately from applicant counts.

## 6. Lessons and prevention

Use the evidence on file first. Ask only for what the current obligation actually needs.
Read a person's later follow-up together with the original submission. Preserve company
service receipts for duplicate checks because they do not create native reply links.
Never sign again, issue an invitation or clear a pause because a service message was sent.

The deployed reminder limit applies to each question. The 30 accepted reminders attached
to cases still awaiting answers covered 30 distinct questions. A partial answer can precede
a reminder. One such case also has a newer response awaiting company review. Preserve that
response and check every pending question before lapse. The shorter policy approved in
[011](../011-PP-PLAN-master-blueprint.md) remains prospective. Current settings allow
three verification resends, seven quiet days after final expiry, one reminder per question
or agreement after five business days, lapse after ten business days and thirty days after
an eligible accepted question lapse notice. No promised deadline changed.

## 7. Operational impact and age

| Observation | Under 1 h | 1–4 h | 4–12 h | 12–24 h | 24–48 h | 2–7 d | 7–14 d | Over 14 d |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 04:12 | 0 | 0 | 1 | 0 | 2 | 7 | 5 | 6 |
| 05:08 | 0 | 0 | 0 | 1 | 2 | 7 | 5 | 6 |

Intervals start from the outstanding response, review, blocked clarification or completion creating the
duty. They measure evidence age. Continuous time attributable exclusively to the company
is unmeasured. No stale staff-item age was substituted. No separate provider outage was
confirmed. Costs were unmeasured. Recovery objectives and independent restore obligations
are unchanged.

## 8. Rollback and validation

Accepted emails cannot be recalled. Compare each individual receipt and any subsequent
reply before further contact. Stop on a new conflict or uncertain send. The signature
successor owns the outstanding effect. Both older held attempts stayed held. No release,
migration, permission change, new credential or restore exception needs rollback.
No restore drill ran. No recovery-time claim follows from service availability.

## 9. Next steps and handoff

Keep `catalyst-v2-bbl.24` open with [register 090](../090-RA-REFF-remediation-register.md).
Record actual transitions before updating acceptance. Preserve the original-address decision
gap, historical review gap, individual lapse acknowledgements and protected active-member
access recovery for subsequent direction. Related records include `bbl.18.4`, `bbl.14`,
`9kg.120`, `dy7.11.3`, `0es.4` and `9dx`. Milestone 2 stays parked at `e12315b`
for `dy7.9.20` and `dy7.9.21`. Independent audit and new direction are required.

## SDLC and CI/CD efficiency

The work used the live worker, provider reads and individual company service messages.
The measured production checks spanned 04:10:54–05:09:18 UTC. The prior release evidence
establishes the comparison revision. Actual service state was read again. The two preview
sets bracketed live reconciliation. The final census followed all sends. Runtime tests,
image builds, hosted jobs and integration were skipped under the operations-only freeze.
No duplicate full suite, hosted cancellation or new runner allocation occurred. Agent
compute, billing and coverage outside the restricted sources were unmeasured.
The initial Markdown scan also traversed dependency and prior review material under local
Git metadata. Its 49 errors were confined to those eight nonrepository files. The clean
snapshot check uses the same repository script on the candidate export with just this report
and its two index changes overlaid. The incident Bead records verification and limitations.
