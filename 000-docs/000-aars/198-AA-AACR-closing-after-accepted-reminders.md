# 198. Closing after an accepted signing reminder

## Owner report

A case could close for silence even when the mail server never accepted the final
signing reminder. In the synthetic trial, all three cases with a failed or interrupted
handoff reached the closing stage on the previous code. They now stay open.
A reply linked by staff also stops the old clock, even if collected before staff
found the right case. This does not verify a new address or decide what the person said.

The worker checks the clock at closing and again before sending the note. A hold caused
by the company gives the applicant the full promised interval after it ends.
The existing five- and ten-business-day rules remain in force for their respective cases.
No new signing link, replacement clock after a reply or automatic reopening is authorized here.

Zero live cases changed and zero live messages were sent. The initial tests exposed obsolete
assumptions about queueing and one attempt to alter a protected test field. The revised tests
use the accepted message and leave its recipient intact. Two reviewers then found that a
lower reminder limit could hide a later failed copy. They also found that a delayed closing
could rely on an old collection pass or send during quiet hours. Both checks now use current
evidence and the sender checks quiet hours again. No production deployment, live trial
or seven-source activation was attempted. A restricted operational companion exists.
Keep the live hold and reconcile earlier timers and notes before release. No new business
decision is needed for this engineering correction.

## 1. Objective and scope

December 29, 2026 UTC. `catalyst-v2-bbl.25.9` and related `catalyst-v2-bbl.25.33` under
[002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix), REQ-012, REQ-013,
REQ-018 and REQ-034. The closing rule follows [011 §4.6](../011-PP-PLAN-master-blueprint.md)
and [034 rows 21 and 34](../034-RA-ANLY-first-generation-to-v2-drop-in-parity-inventory.md).
Base `60be3f3bb5715cfcc42a4161291644c8058bd982` contains [197](197-AA-AACR-clarification-reminder-evidence.md).
See [006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).

## 2. Results

| Situation | Required outcome |
|---|---|
| Initial link, nonfinal copy or queued final copy | No ordinary closing clock |
| Final reminder accepted and recorded | One clock, due from that acceptance |
| Interrupted, uncertain or changed reservation | No acceptance inferred and no automatic replay |
| Earlier clock and unproven final copy | Wait for a pending link or hold for investigation |
| Earlier clock moved forward | Preserve the whole quiet interval |
| Staff association after collection | Stop closing without conferring trust |
| A new company delay after the note was frozen | Wait through the renewed interval |

## 3. Design and tradeoffs

[Signing mail](../../agreements/signing_mail.py) checks that exactly one unchanged reservation
still belongs to the claim. Its fenced finish records the accepted attempt, event and ordinary
closing timer together. [The signing reminder](../../agreements/signing_reminder.py) joins
the exact instance, reminder number, timer, send key, system events, verified recipient,
template and attempt. An accepted backend result establishes submission only.
A reply received during the exchange counts from the deciding timer.

[The closing check](../../correspondence/lapse.py) reuses this evidence for existing timers
without rewriting the queue. [The sender](../../correspondence/outbound.py) settles earlier
exchanges first and checks the latest closing event, timer and frozen note under the lock.
[Address change](../../correspondence/address_change.py) keeps its original verified-only test.
[Reviewed transfers](../../firstgen/signing_cadence.py) retain their separately attested
delivery history. A recorded return stating withdrawal still suppresses the link and preserves
the existing conditional clock while the withdrawal remains unconfirmed.

## 4. Verification

- [Signing workers](../../tests/test_signing_reminder.py) cover the mail boundary, a lost
  finish, a changed reservation, a signature or reply during sending, a second numbered copy,
  stale timers, contradictory deliveries and the original interval.
- [Question workers](../../tests/test_reminders.py) associate an unmatched synthetic reply
  on both sides of the timer and between stage change and dispatch. A reserved item after
  freezing defers the note until a full quiet interval passes.
- [Transferred clocks](../../tests/test_legacy_signing_cadence.py) require a reviewed
  spent allowance. [Closure](../../tests/test_lifecycle.py) preserves the original envelope.
  [The acceptance register](../../tests/acceptance.py) links the cases to their checks.

## 5. Findings

The initial PostgreSQL run passed 103 of 118 checks. Fifteen expected closure from an
unproved handoff, a fabricated timer, or an interval shortened by making the row due.
The replacements use the worker, an accepted synthetic copy and explicit passage of time,
or assert the refusal. The database refused a test update to immutable recipient history.
The test now varies the current comparison instead. Permissions are unchanged.

Independent review blocked `5c6eaad`. Four isolated probes reproduced the findings.
A decrease from two reminders to one let an older accepted link stand in for a second,
permanently held copy. A redated timer closed on a collection pass older than the actual
signing deadline. A prepared note went out with stale collection and in a separate trial
during quiet hours. The corrected checks consider later actions and receipts, require
current collection within the normal poll tolerance at both boundaries, and check quiet
hours again at dispatch. The zero-send test now asserts the exact send-count exception.
A second synthetic collection pass initially used an upsert. PostgreSQL refused its
attempt to rewrite the cursor creation time. The corrected fixture advances only the
watermark, as verified against the application role's column privileges.

## 6. Mission acceptance

This establishes local eligibility for closing and its final send. Independent discovery
and evidence for both effects stay with `dy7.11.5`. In particular a restored question
timer can exist after an interrupted attempt. Its existence cannot prove delivery.
A subsequent interval after a settled reply is separate work under `bbl.25.21`.

## 7. Operational impact

No migration, configuration change, new role access, provider write kind or journal format.
The ordinary timer appears later in the same ledger. Missing or conflicting signing
proof for an old timer keeps the case open and surfaces the unavailable reminder.
No bulk correction, new case action or provisioning change.

## 8. Rollback and validation

Hold affected timers and sends. Preserve the accepted and uncertain attempts, holds,
replies and existing keys. Restore the matched prior image only under that hold.
The previous worker can close too early. Reconcile deferred clocks, already frozen
notes and uncertain exchanges before resuming. Never recreate acceptance by sending again.

## 9. Next steps

Run the synthetic sequence in [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md).
Prove both effects against current independent evidence before any separately authorized
trial. Keep receipt, Sent verification and outcome separate.

## SDLC and CI/CD efficiency

Read-only probes during verification of #407 isolated the handoff and late-reply failures.
The selector reached 162 of 194 modules. Hosted PostgreSQL owns full coverage.
Local selections cover the worker, address trust, adoption, recovery, effect and dispatch
inventories, acceptance register and test selection. The staged deployment trial runs
alongside the worker checks. Verification times and review dispositions belong to the
candidate PR and Beads. No migration, role or deployment script changed.
The superseded CI run 52506624480 was cancelled after 98 seconds. The corrected worker
and timing checks, repeat deployment trial and mapping verification overlap. Both
independent reviewers must examine the changed candidate again.

## PR handoff

Business acceptance: A missing signing reminder cannot close a case for silence. Staff-linked replies stop stale notes without approving identity.

Verification: Isolated PostgreSQL workers, scripted mail, interrupted finishes, late replies and holds, reviewed transfers, acceptance and selection checks, deployment trial.

Migration: None. Existing grant counts, source configuration and ledger keys are unchanged.

Privacy: Synthetic cases only. Keep delivery evidence, replies and individual dispositions in restricted custody.

Release prerequisites: Verified integration, an attested image, separate release authorization and a valid restore receipt or fresh exception. Reconcile queued and frozen work under hold.

Rollback and external effects: Hold closing and delivery, restore the matched image and recheck every unresolved exchange without replay. No production action.
