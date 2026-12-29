# 194. A signing link after the verified NDA

## Owner report

The first User Agreement link can now pass the correspondence evidence check in a synthetic case.
Previously the check stopped every later agreement, even when both parties had signed the NDA.
It also counted the earlier NDA email as a duplicate. The candidate verifies the sequence and still
holds a duplicate or uncertain send. No applicant advanced through this change. It sends no messages.

Production still serves `cab5bee`. The December 29 read found automatic countersigning and mailbox release
enabled and reply interpretation advisory. The temporary records mode covers ordinary work through March 31,
2027. The seven-source cycle is disabled. The repository release `v0.3.0` does not change those settings.

The immediate priorities are a verified recovery by January 15, the dated operations in
[193](193-AA-AACR-release-live-and-holders-attached.md) and finishing the missing evidence paths.
Operational follow-up has been scheduled separately. First execution and delivery of failure notices
remain unverified. The restricted companion holds the current obligations and evidence limits.
Keep the current holds and commission nothing from this report. Every previous release exception is spent.

The first synthetic deployment failed because the local checkout restricted a template to its owner.
A clean export passed the initial deployment, form check and receipt readback. The first test runs
exposed an incomplete fixture, a column ordering mismatch and a reserved SQL identifier. The checks
and corrections are described below. Independent acceptance, hosted verification, integration and a
production release require separate receipts. No new business decision is needed for this engineering scope.

## 1. Objective and scope

The original goal remains one auditable path from contact to activation or an explicit ending, with
no routine company intervention. See [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix),
[006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).
The owner resumed Milestone 2 under `catalyst-v2-dy7.9.17` after reports 186–193.
Reports 177 and 182–185 established the capture paths. Reports 178–181 distinguish recovery,
credentials and model retry from the remaining evidence work.

## 2. Results and remaining coverage

All seven producers exist in the serving tree. None has a demonstrated current production cycle.
The observer discovers a specific case, action and scope. Separate publishers check enrollment,
freshness and completeness before assembly. The dispatch guard rechecks the obligation.
A missing receipt holds an effect that requires one. A pin lasts at most 180 seconds and is
bounded by its input. Independent roles can still share a supplier and therefore share a failure.

| Source | Implemented evidence and owner | Proof still needed |
|---|---|---|
| V2 case register | `onboarding_history_capture.CaseRegister` checks the completed import and coverage | Reconcile inventory and unlinked claims under hold |
| Current case | Django observer and `onboarding_sources` bind the native action, case and stage | Positive and stale-action controls in the installed cycle |
| Identity | `onboarding_identity_capture` checks verified addresses and supplier evidence | Alias coverage and identity conflicts |
| Membership | `onboarding_history_capture.Membership` checks participation and external observations | Supplier coverage, ambiguous links and member-specific obligations |
| Mailbox | `onboarding_mailbox_capture` checks absence, reservation and first credential | Mail host coverage, conflicting owners and recovery |
| Agreements | `onboarding_agreements_capture` checks envelopes, signatures and stored custody | Verified tenant coverage and independently readable custody evidence |
| Correspondence | `onboarding_correspondence_capture` checks attempts, replies, withdrawals and Sent | This candidate, real supplier behavior and reminder coverage |

## 3. Design and tradeoffs

Reuse the existing provider binding, read-only capture and publisher. The database requires a matching
provider read before verified signing. For later links, compare all preceding instruments of the case,
starting with the NDA, against the bound history. Require issued status, verified completion, distinct
envelopes, order, the applicable custody gate, no replacement or cancellation and no open integrity hold.
The agreements source remains responsible for independent provider and document proof.

Keep the earlier attempt in Sent matching. Exempt only a successful same-case signing attempt with the
matching system event, instrument, kind, recipient, notice, action and attempt number. An unexplained send
still holds. The new query identity invalidates older capture assumptions. A second scheduler, provider
call or parallel agreement state machine would duplicate existing controls.

## 4. Verification

The local Docker selection uses Python 3.14.10, Django 5.2.20 and PostgreSQL 16 with synthetic inputs.
It crosses the actual read-only login, capture, publisher qualification, database grants and reversal.
The success case builds the binding through the real signing action and provider binding. Negative cases
cover absent or inconsistent history, conflicting custody, an integrity hold, a different notice, withdrawal,
an uncertain attempt and an already sent link. The database also rejects premature User Agreement creation.

The first selection stopped at 63 passes when the test lacked the completed advance action.
The next selection had 458 passes and two failures. The live role probe needed a quoted column name
and the declared projection had two columns out of canonical order. Corrected both and refreshed
the pinned query digest. The rollback suite passed against the corrected serving baseline.
Final test results and hosted checks are recorded against the candidate in the PR and Bead.

Hosted run 52444962814 caught a stale release readback test. The correspondence role had
17 readable tables before 0021. It now reads three hold metadata columns on one additional
table. The release readback independently expects 18. The exact column matrix, reversal and
zero-write assertions remain in force. This correction changes no runtime code or permissions.

## 5. Findings

The previous signing rule equated every link with the first link. Suppressing the unsupported case
prevented a false technical alarm but left a real coverage gap. The old task title also conflated
the January recovery date with the March operating deadline. The release rehearsal still referenced
the previous serving migrations. It now targets the verified `cab5bee` leaves.

Security review of the first candidate found that a success event without its outbound attempt
could be missed after recovery. Each system success must now match a distinct earlier instrument
and accepted attempt. Any unmatched event stops capture. A synthetic User Agreement success
without a corresponding attempt exercises that refusal. The 12 focused cases passed. The rule
version changed again to invalidate earlier pins. No live duplicate was observed.

## 6. Mission acceptance

Keep ordinary and clarification journeys separate. Prove confirmation, automatic assessment and
decision, both signatures and custody for each agreement, mailbox verification, redemption and activation
on the same eligible case with zero routine operator actions. A model reading alone cannot accept an answer.
The two verified journeys and recovery proof remain outstanding. The deferred research in
[019 §14](../019-DR-STND-candidate-selection-quality-and-validation.md#14-deferred-capability-research-december-29-2026-utc)
does not alter those gates, admission or member standing.

## 7. Operational impact

Workflow 0021 adds reversible column reads across rows for agreement state and order, staff case,
reason and status, and outbound template and attempt. No new contact, document or message body access.
The extra reads are bounded to the case for a later link. No new service, credential, production change
or recurring spend. Check installed cycle time separately under `dy7.21.7`.

## 8. Rollback and validation

Follow [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md) under hold.
Verify the producer and publisher digest, privileges, synthetic positives and refusals. To revert,
stop the cycle, withdraw pins, restore matching configuration and image, reverse 0021 to 0020 and
compare the grants. Never replay a prior message. The deployment trial covered the initial stage only.
The complete wrapper failure ladder and a production restore were not run to completion here.

## 9. Next steps

After guarded integration, prioritize signing reminders (`dy7.11.7`) and synthetic Sent coverage
(`dy7.9.14`, subject to provider authorization). Keep clarification reminders, lapse, credential
retry and constrained lifecycle exceptions visible before the all-source trial. Independent recovery
(`9kg.127`) has its own deadline. No release, model promotion or operating extension follows from merge.

## SDLC and CI/CD efficiency

Work began at 03:18 UTC on December 29. The first 23 minutes included takeover, operational verification,
implementation and local checks. The broad selector recommends the full suite because release metadata
changed. Hosted CI owns that gate. The local selection covered the changed release facts, rollback,
database, correspondence and both test inventories. The retry adds source-cycle and runbook checks and
reuses unchanged rollback evidence. The failed local smoke cost a second image build. A clean export
avoids this repeat. Review and hosted time are measured separately in the PR.
The local selection missed the independent role count in the release readback. Include that
check with the projection and reversal tests for future changes to capture grants.

## PR handoff

Business acceptance: The later link requires a verified NDA and does not excuse another send of the same link.

Verification: Synthetic PostgreSQL and initial deployment rehearsal. Exact revision gates remain separate.

Migration: Apply workflow 0021 and verify the capture role and query identity before commissioning.

Privacy: Column-level reads only. No applicant evidence or live captures in the report.

Release prerequisites: Guarded integration, attested image, owner approval and a real restore receipt or fresh one-use exception.

Rollback and external effects: Restore the matched pair under hold and reverse 0021. No external send or replay.
