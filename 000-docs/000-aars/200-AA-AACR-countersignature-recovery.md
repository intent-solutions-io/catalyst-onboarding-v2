# 200. Recover a countersignature without signing twice

## Owner report

A provider could accept a signature field and then stop answering. If a later read
still showed the field as empty, the worker could sign it again. Losing the evidence
needed for the next step could also give back the attempt indefinitely.

The worker now reads again and checks both signers. A proven completed signature
finishes the action. An uncertain attempt can only read. At the existing limit it
opens one review asking staff to reconcile the outcome before anyone signs.
A definite denial of the first request still permits a retry.

The synthetic recovery checks reproduced the earlier fault and verified suppression
after a stale read, a worker interruption and a database restore. No live agreement,
signature, account or recovery setting changed. A restricted operational companion
exists. Keep automatic signing on the previous image out of any rollback until
outstanding effects have been reconciled. No new owner decision is needed to test this.

## 1. Objective and scope

December 29, 2026 UTC. `catalyst-v2-dy7.10.3` covers bounded recovery.
The related `dy7.11.18` covers signer identity and ambiguous fields in the same exchange.
See [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix),
REQ-008, REQ-011 and REQ-030 through REQ-032, [011 §4.6](../011-PP-PLAN-master-blueprint.md),
[006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).
Base `5412c176347e2b32e33f8fa7a4c1f74957bc87d1` includes [199](199-AA-AACR-first-verification-evidence.md).

## 2. Results

| Synthetic observation | Required outcome |
|---|---|
| Authority, identity or a source changes before dispatch | No write. Preserve the existing hold or wait on the same action. |
| First request definitely denied | Record the denial. Allow the ordinary bounded retry. |
| First response lost, or a later request denied | Reconcile by reading only, even if a previous field looks empty. |
| Evidence disappears after a field | Spend the attempt. No source wait or second signature. |
| Both approved parties signed | Finish and queue the normal completion read. An observed signature carries no system authorship. |
| Still unresolved at the attempt or time limit | One uncertain action and one review. A sweep cannot replace it. |
| Restored action, prior reservation or later journal entry | Hold the instance through review and suppress repeat signing after disposition. |

## 3. Design and tradeoffs

[The worker](../../agreements/countersign.py) reuses the unique envelope claim.
Only a failed claim with an explicit `no_provider_write` finding can be taken again.
Taking it clears that finding. The action retains the failure reason. The ledger
lease protects the finding and the result together. A crash can cost a manual
review even if no request left. Older failure codes cannot prove that every earlier
attempt was harmless. The worker treats them conservatively.

[The adapter](../../agreements/provider.py) compares the signer pair and document on
the final provider read. It checks the field inventory before sending the first
request. Every field and completion still passes the dispatch guard. A completed
status alone cannot establish the applicant and company signatures.

## 4. Verification

[Recovery tests](../../tests/test_countersign_recovery.py) exercise a lost response,
later denials, evidence loss, the attempt and time limits, replacement leases,
an unavailable journal and restored records on both sides of the backup point.
They count field and completion calls separately. [Existing checks](../../tests/test_countersign_release.py)
cover simultaneous workers, role changes and the normal path through release.
[Adoption tests](../../tests/test_legacy_envelopes.py) retain the reviewed handover.
The isolated deployment trial checks migration, smoke, release capture and readback.

## 5. Findings

A stale worker could record failure outside its lease. A completed envelope with
the wrong parties could be treated as signed. A repeated company field could produce
two writes, and an invalid later field was discovered after signing the first one.
A provider report that somebody had already signed could be attributed to the system.
Independent reviews found two additional races on the first candidate. The second
read could see a completed instrument and refuse it before checking both signers.
A duplicate action could observe both signatures while a definite denial waited
to retry. The older action then wrote against a stale view. Both failures reproduced
on isolated PostgreSQL.

The corrected adapter verifies the document and both parties even on completion.
A verified observation can close a proven no-write claim. During an active exchange
the sibling's recorded observation blocks the next write without taking the lease.
A stale refusal cannot interrupt recovery of an earlier possible effect.
The new tests distinguish a definite first denial from each ambiguous outcome.
The earlier retry tests now use a rate limit for a definite denial. Server errors
remain covered as uncertain outcomes.

## 6. Mission acceptance

The change covers recovery of this one obligation. The normal reader still verifies
completion and custody. Agreement terms, the NDA prerequisite, applicant decisions
and signing authority stay unchanged. Separate trials must qualify the installed
provider, the seven sources together and the restored host.

## 7. Operational impact

[Restore replay](../../agreements/restore.py) and [outward reconciliation](../../config/post_restore.py)
use a common review key. An unresolved reservation can predate the journal anchor.
A later entry can survive the entire database action. A review remains necessary
even when the provider still says pending. A configured journal that cannot record
the beginning stops the write. No migration, grant, new job or external effect.

## 8. Rollback and validation

Hold and drain before changing versions. Preserve claims, action attempts, staff
dispositions and journal entries. An older writer cannot interpret these findings.
Keep signing disabled through rollback. Reconcile every outstanding effect with the
provider and repeat the [141 trials](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md)
under hold. A code rollback cannot undo a signature.

## 9. Next steps

Verify the response contract and recovery path with an authorized synthetic
instrument on the installed provider. Keep the release receipt and independent
restore requirements in force. No deployment or live trial is part of this change.

## SDLC and CI/CD efficiency

December 29 UTC, local logs from 12:40. The selector recommended the full suite
because restore crosses applications. Hosted CI owns that gate. Elapsed times include
container startup. The 22 compatibility checks took 220 seconds, 48 restore and dispatch
checks took 300 seconds and 28 initial recovery checks took 266 seconds. The 15
source and permission checks took 139 seconds. The first 40 acceptance and selection
checks took 212 seconds. These runs overlap. The 21 additional boundary checks took
218 seconds and the 47 final checks took 232 seconds. These ran alongside seven
isolated first-release assertions in 154 seconds and report preparation.
We cancelled the first hosted run on the agreement finding. The revised boundary,
overlapping workers, mapped acceptance, source grants and staging received targeted
checks. The PR and Beads record final results, reviews and hosted timing. Local logs do not
measure billed time.

## PR handoff

Business acceptance: After any possible acceptance the worker can only verify or hand off. A known first denial can recover. A replacement lease or restore cannot authorize another signature.

Verification: Synthetic PostgreSQL workers, provider and journal faults, both signer reads, prior adoptions, restore convergence, permission checks, acceptance mapping, test selection and isolated deployment rehearsal.

Migration: No schema, database grant or source query change. Existing ambiguous claims require reconciliation. Drain older writers before cutover.

Privacy: Synthetic accounts only. Keep recipient tokens, signatures, messages, identifiers and recovery evidence outside public records.

Release prerequisites: Verified integration, attested image, separate release authority, fresh restore receipt or new exception and provider qualification under hold.

Rollback and external effects: Hold and drain. Keep automatic signing disabled on older versions. Preserve the journal, reconcile open effects and verify before any separately authorized lift.
