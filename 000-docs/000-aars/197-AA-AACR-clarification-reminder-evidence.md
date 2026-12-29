# 197. Evidence for a clarification reminder

## Owner report

The independent checks could clear the first question but could never clear its reminder.
They now distinguish two follow-ups even when both use the same wording. In an isolated trial
the applicant received one copy of each. The worker sent no second copy after an interruption
between acceptance by the mail server and recording that acceptance.

A reply pauses delivery while its meaning is pending. If the person answered the question,
the reminder is cancelled. A partial answer can leave a question outstanding while another
question is open. When the assessment has already moved on, the earlier reminder stays held.
That difference emerged when the first partial-answer test correctly refused to send.

Zero real applicants changed and no live message was sent. The change needs a database
permission for one time field and a matching correspondence configuration before use.
The installed cycle and an authorized test of a real due reminder remain open. Keep the
production hold. No business decision is needed to integrate this engineering change.
A restricted operational companion is maintained separately.

## 1. Objective and scope

December 29, 2026 UTC. [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix),
REQ-012, REQ-013 and REQ-034. The first child of `catalyst-v2-dy7.11.4` covers criteria 1–4.
Base `3c42c61e21d46c9f447ed2080e715e88d748aa18` includes [196](196-AA-AACR-complete-sent-listing.md).
See [006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).

## 2. Results

Discovery now offers an active frozen reminder through the existing `send_message` action.
The timer creates the letter. Only the separate send can use its evidence.
A retry after a temporary refusal still needs the same question, message and delivery history.
An uncertain outcome goes through reconciliation. Recovered provider acceptance leaves the
attempt unknown and permits the next numbered reminder only after a separate check.

## 3. Design and tradeoffs

The [native observer](../../workflow/onboarding_question.py) checks the adopted version and
first assessment, approval, completed timer, authority, recipient, cadence and preceding deliveries.
The [correspondence reader](../../workflow/onboarding_correspondence_capture.py) independently
reconstructs the digest of the prior letters from approved messages and delivery attempts.
A repeated template can be legitimate. A missing, foreign, duplicated or unexplained attempt
cannot establish that sequence. The reader retains the original Sent accounting.

At dispatch the worker rechecks the current question under the case lock. It uses the
[existing reply projection](../../correspondence/inbound.py) without writing an outcome.
It also rechecks collection freshness, quiet hours and minimum spacing. These checks use the
worker's existing access. The temporary V2-records path retains its existing authority.

## 4. Verification

| Acceptance | Isolated evidence |
|---|---|
| 1. Discover the right action | [Dispatch coverage](../../tests/test_dispatch_coverage.py) and [registry](../../tests/test_onboarding_sources.py) bind the effect to one handler and the frozen proof. |
| 2. Distinguish accepted copies | [Worker trials](../../tests/test_clarification_reminders.py) exercise both restricted readers, the seven synthetic inputs, receipt publication, identical reminders, temporary refusal and a foreign proof. |
| 3. Respect changed answers | The same trials sequence an inbound commit before the send claim, settle a single question and a pair, and exercise withdrawal, staff holds, an altered timer and a changed round. See also [E2 and E3](../../tests/test_reminders.py). |
| 4. Recover without replay | The trials remove or expire the receipt and interrupt SMTP after acceptance, with and without admissible evidence. [Source access](../../tests/test_source_role.py) and [release checks](../../tests/test_release.py) cover the grant and reversal. |

The candidate PR carries check results, the reviewed revision and outstanding gate status.
Full hosted CI, independent acceptance and verified integration are separate from this report.

## 5. Findings

The initial test helper treated a dictionary as an object. The first reply race drained a due
worker before fetching the reply. The revised fixture explicitly orders the two commits.
An attempted corruption test hit the application's column protection. Only the isolated schema
owner now prepares those damaged rows. A read-only scan rejected an in-memory update call.
The implementation uses explicit local assignments and retains the scan. A zero-second test
retry originally completed before inspection. The revised fixture isolates the two exchanges.

Independent review found three gaps. A temporary SMTP channel fault followed by a successful
retry stranded the next reminder. A delayed sibling could race a reservation or a recovered
acceptance. A damaged reply could be marked applied with no outcome. The reader now verifies
the contiguous chain on one action, including temporary channel faults. The worker respects
unsettled sends and the time of a recovered acceptance. It requires a recorded reply decision.
The database also prevented simulated edits to a completed run and a frozen letter. The tests
create a later run and present a conflicting copy without changing those records.

## 6. Mission acceptance

The eligible case has a verified address, an approved open first-round clarification, and no
conflicting history. Other assessment rounds, revised letters, adopted cases, existing members
and unresolved identity evidence do not acquire authority here. No change to selection,
answer interpretation, signing order, withdrawal rules or reminder limits.

## 7. Operational impact

[Workflow 0022](../../workflow/migrations/0022_question_cadence_grant.py) grants the native
source read access to the approval timestamp across question rows. This preserves the prospective
cadence for older questions. No new table, write permission, question text or reply outcome.
Correspondence rules 13 and the new query digest in [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md)
must move together. Old proofs cannot authorize this newly discovered effect.

## 8. Rollback and validation

Hold dispatch and withdraw affected pins and receipts. Restore compatible reader, publisher,
worker and settings. Reverse only 0022 to 0021, compare column access, and confirm the old
independent cycle holds the reminder. Preserve the ledger, journal and uncertain outcomes.
Never reconstruct a receipt or resend a message to test recovery.

## 9. Next steps

Criterion 5 remains with the parent. Require real source enrollment, an authorized due case,
receipt and matching Sent copy in restricted custody. Continue independent synthetic integration
and correcting the closing clock for a signing reminder that never reached the server.

## SDLC and CI/CD efficiency

The read-only trace and crash trial overlapped CI for #406. Implementation started after its
verified integration and the 08:24 UTC preflight. The selector chose the whole suite because
the deployment drill changed. Hosted CI owns that gate. Local PostgreSQL selections cover
the changed roles, migrations, worker, projections, acceptance register and selection inventory.
The staging rollback ladder ran alongside the reply, retry and interruption checks. The PR
records measured results and follow-up checks. The ledger and provider contracts are unchanged.

Hosted CI 52488819404 caught one outdated release inspection assertion. The timer still
decides whether to queue a reminder. The cycle now discovers the resulting message for
independent verification. The corrected test checks both roles explicitly, including the
guarded message classification. Release inspection, application code and grants are
unchanged by this correction. Future changes to the discovery registry need the release
inspection checks alongside the dispatch inventory.

## PR handoff

Business acceptance: Each due clarification reminder needs its own prior delivery evidence and must still be owed at dispatch.

Verification: Isolated PostgreSQL, seven synthetic inputs, both restricted logins, scripted mail, reply and recovery races, grant reversal, staging drill and acceptance mapping.

Migration: Apply workflow 0022 after 0021. Compare the native observer's approval timestamp grant and verify the correspondence query in 141.

Privacy: The request carries digests. No question or answer text is added to evidence. Test inputs are synthetic. Retain real evidence in restricted custody.

Release prerequisites: Verified integration, attested image, separate owner release approval and a valid restore receipt or new single-use exception.

Rollback and external effects: Hold dispatch, withdraw publications, restore the previous matched configuration and reverse 0022. No replay, live provider trial or production change.
