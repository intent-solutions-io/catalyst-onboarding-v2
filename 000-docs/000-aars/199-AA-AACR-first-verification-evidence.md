# 199. First verification through all seven evidence sources

## Owner report

A verification email could still go out after a new hold or an unanswered reply arrived.
The worker now checks again before sending. The same protection applies to releasing
an older held action. A staff review cannot be bypassed with an earlier positive result.

In the synthetic trial six capture commands and the current case observer supplied all
seven findings. Replacing a good Sent listing with an obsolete one withdrew permission.
No email left the worker and the wait used no delivery attempt. Fresh evidence allowed
the original action to send exactly once. Four mismatched query identities each stopped
the same action. These checks use test accounts and simulated suppliers.

We found two errors in the test setup and corrected both. No live cases changed.
No live messages were sent. No production installation or activation was attempted.
A restricted operational companion exists. Keep the live hold until the host, providers
and recovery safeguards pass their own checks. No new business decision is needed here.

## 1. Objective and scope

December 29, 2026 UTC. The first engineering child of `catalyst-v2-dy7.14.1` joins
the seven findings for first contact. `dy7.9.24` covers supplier input and `dy7.14.2`
covers late holds. See [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix),
REQ-001, REQ-005, REQ-008, REQ-018 and the agreement evidence for REQ-031.
[011 §4.6](../011-PP-PLAN-master-blueprint.md) requires a current check at dispatch.
Base `2779f5d3e2f9634c7c62032c567d3ef92bf0008d` includes
[198](198-AA-AACR-closing-after-accepted-reminders.md).
See [006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).

## 2. Results

| Synthetic condition | Outcome |
|---|---|
| One new verification, all seven findings agree | One current receipt |
| Wrong identity, agreement, membership or mailbox query | Each withdraws the positive |
| Sent listing reverts to the old format | Missing pin, no assembled receipt, original action waits |
| Repair the inventory and observe again | One delivery, no rediscovery |
| A new withdrawal request, pending answer, human mail or reserved review | Both evidence modes stop delivery and release |
| A wait escalation alone, an obsolete challenge item or automated copy | The original action can finish |
| Ambiguous receipt or malformed supplier listing | Refusal before delivery |

## 3. Design and tradeoffs

[The dispatch guard](../../workflow/onboarding_guard.py),
[the observer](../../workflow/management/commands/catalyst_observe_first_verification.py)
and [held release](../../workflow/release_held.py) share the current case check.
An unanswered message still counts toward a bounded wait beside a separately owned
review. A wait cannot keep itself open through its own escalation.
Previously attempted deliveries retain their existing reconciliation path.

[Identity](../../workflow/onboarding_identity_capture.py) requires integer versions
and counts. [Agreements](../../workflow/onboarding_agreements_capture.py) checks
both inventory versions and rejects a repeated envelope identifier anywhere in the
listing. Incomplete coverage can concern another obligation. Rejecting the entire
listing costs availability until the supplier corrects it.

## 4. Verification

- [Supplier tests](../../tests/test_identity_capture.py), [envelope inventories](../../tests/test_agreements_capture.py)
  and [custody](../../tests/test_agreements_custody_proof.py) exercise type, identity and count checks.
- [The joined trial](../../tests/test_verification_evidence.py) runs capture, observation,
  assembly and worker dispatch against isolated PostgreSQL and actual temporary files.
  It uses the restricted database roles, modeled file owners and synthetic provider data.
  Nine late conditions are exercised in each of the two evidence modes.
- [Worker recovery](../../tests/test_worker.py) covers interruption, a lost finish and a
  stale lease. [Source checks](../../tests/test_source_cycle.py) distinguish unavailable
  evidence from invalid evidence. The isolated deployment trial checks backup refusal,
  migration, smoke, receipt readback and release capture.

## 5. Findings

The former final reader accepted repeated JSON fields and a second hard link.
It could also interpret a string as an internal read fault. The shared bounded reader
requires a single regular file, a complete read, unique fields and an object.
An invalid publication must still cause a hard hold beside a late reply.

An early fixture omitted discovery before publishing. Another cleared a question with
a status rejected by PostgreSQL. Both now use the real discovery and status contracts.
The follow-up tests include the two previously failing question cases.

## 6. Mission acceptance

This exercises one obligation from discovery through recovery. The remaining journey,
real supplier completeness, timing, isolation, custody and live dispatch trials remain
open. No agreement sequence, identity policy or authority to contact a person changed.

## 7. Operational impact

Identity and agreement query changes also affect membership and mailbox.
[141 step 9](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md#step-9-the-first-all-seven-cycle-under-hold-a-sandboxed-synthetic-positive-and-the-trials)
records the four digests and the required refusal trials. No new database access,
schema, service, scheduler or effect was introduced.

## 8. Rollback and validation

Assert the immediate hold and drain the workers and cycle. Preserve history and withdraw
prior positives before changing the image or source settings. Restore matching versions,
rebuild evidence and reconcile the original action and any uncertain attempts.
Require fresh proofs under hold before any separately authorized lift.

## 9. Next steps

Repeat the trial with host identities and independently qualified suppliers.
Measure the whole cycle, prove failure notification and repeat on a restored copy.
Keep provider and production actions separately governed.

## SDLC and CI/CD efficiency

December 29 UTC, local gate logs from 11:47 through the candidate checks. The selector
reached 182 of 195 modules. Hosted CI owns the full suite. The supplier selection
passed 52 tests in 123 seconds wall time and the existing role, release and cycle
selection passed 41 in 154 seconds. The first joined trial took 102 seconds.
The 58-test recovery and mapping selection took 203 seconds including setup.
These overlapping runs include repeats. The corrected late-hold tests and deployment
trial ran together. The final run adds the combined invalid receipt and unanswered mail.
The PR and Beads carry final times, hosted results and independent decisions.
Local logs provide no billing, cache or agent compute measurement.

## PR handoff

Business acceptance: First verification stops when evidence or a late hold conflicts. Repair permits one delivery on the original action.

Verification: Synthetic seven-source PostgreSQL trial, supplier refusals, both authority modes, worker recovery, acceptance and selector checks, isolated deployment rehearsal.

Migration: No schema or grant change. Identity and agreement rules change four query identities including membership and mailbox.

Privacy: Synthetic records only. Keep supplier inventories, case keys, messages and operational evidence in restricted custody.

Release prerequisites: Verified integration, attested image, separate release authority and restore receipt or new exception. Prove both readers see the hold and repeat the trials in 141.

Rollback and external effects: Hold and drain, retire stale publications, restore matching code and source configuration and recheck unresolved deliveries without replay. No production action.
