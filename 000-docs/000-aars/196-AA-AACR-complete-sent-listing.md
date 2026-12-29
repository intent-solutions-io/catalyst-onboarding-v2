# 196. Complete Sent listings

## Owner report

A mail server could list one message twice in successive searches while reporting two in the
folder. The reader used to publish that partial history as complete. It now stops publication.
The reader can recover from a new arrival once, without another login or a fresh time allowance.
Old files are ineligible until a new read replaces them. Independent review also caught two
ways mail could go missing during a repeat and a malformed header that could hide the recipient.
The revised reader stops on those inconsistencies.

Three kinds of messages still need a provider trial. A setup invitation, a credential link
and a withdrawal link generated in isolation each stopped the independent check when a matching
copy appeared in Sent without a matching delivery record. Changing the message identifier did
not remove the stop. Keep that protection in place. A real provider's copy behaviour is unknown.

No applicant record, message, permission or production service changed. The tests used invented
recipients. A 20,000-message local folder took most of the six seconds allowed. A real folder
may exceed the limit. The next operational step requires a separate service login, timing and
an authorized test of actual copies under [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md).
No owner decision is needed for this engineering change. The restricted companion holds operational evidence.

## 1. Objective and scope

December 29, 2026 UTC. [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix),
REQ-011 and REQ-030 through REQ-032. The first child of `catalyst-v2-dy7.9.18`
covers completeness, bounded recovery, alerts and synthetic evidence for `dy7.9.14`.
Base `f922fcc4b7e1922acfb23855a8eba6e3688df262` includes [195](195-AA-AACR-signing-reminder-evidence.md).
See [006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).

## 2. Results

The supplier checks a read-only folder count and its UID namespace, two complete inventories and
each requested batch. It accepts an explicitly empty folder. A missing result, duplicate identifier,
partial header response, substitution, unexplained loss or changing namespace fails closed.
A failed refresh cannot extend the previous observation. A fresh version 1 file no longer qualifies.

## 3. Design and tradeoffs

At folder selection, UIDNEXT separates existing messages from later arrivals.
[IMAP permits gaps](https://www.rfc-editor.org/rfc/rfc9051.html).
Counting existing identifiers avoids assuming contiguous numbering. A single repeat requires
every previously seen identifier, a new count and a stable final search. A second change stops
the attempt. This preserves the service budget and original observation time on a busy folder.
The stricter parser is confined to the Sent reader. The inbox retains its own search behaviour.

## 4. Verification

| Check | Evidence |
|---|---|
| Read protocol | [Loopback mail server](../../tests/test_sent_supplier.py) exercises empty responses, count and namespace changes, malformed literals, partial batches, pagination, provider failures and deadlines. |
| Previous file | [Correspondence reader](../../tests/test_correspondence_capture.py) rejects the old version and checks a refreshed file. |
| Message copies | [Generated messages](../../tests/test_sent_supplier_copies.py) pass through the supplier and restricted reader. No copy and an unrelated destination are controls. Original and rewritten identifiers at the same destination hold. |
| Notification | [Health transitions](../../tests/test_onboarding_holds.py) exercise a failed notification, retry, persistent failure, recovery and recurrence. |
| Provider | Live timing, copy behaviour and installation were not run. |

## 5. Findings

Two equal short searches were insufficient. The original parser also tolerated an unexpected UID
or missing literal. One negative test first exposed a mixed empty and populated response.
The final reader rejects both ambiguity and partial success. A malformed response cannot become
an empty inventory. The six-second deadline is checked again after encoding, before the atomic write.

Both independent reviewers blocked the first candidate. A second change between the new arrival
and the next selection could restore an old UID or add another. Retained server responses could
contradict the inventory, and a misplaced line could put a recipient outside the parsed headers.
Eight synthetic examples reproduced those findings on the first revision. The repeated count now
has to match the previously seen set exactly. Expunges, namespace updates and contradictory counts
stop the read. Structural defects, unexpected fields and nonempty payloads refuse the listing.
The existing treatment of malformed addresses within a readable To field is unchanged.

## 6. Mission acceptance

This qualifies the synthetic reader. Actual mailbox ownership, folder identity and permissions,
real size, side effects of sending and the installed source cycle still need independent evidence.
A matching message without a place in the delivery ledger remains a hold. No exemption was added.

## 7. Operational impact

No schema change, column grant, new process or additional provider permission.
Listing version 2 and correspondence rules 12 must travel together. The same 8 MiB maximum
applies. The bounded retry can increase load on a changing folder within the existing deadline.

## 8. Rollback and validation

Keep dispatch held. Withdraw the affected publications. Follow 141 to restore a matched supplier,
reader and publisher configuration. Discard incompatible input and verify a new observation.
Do not convert a prior file by changing its version or replay any provider action.

## 9. Next steps

Measure the authorized first start under `dy7.9.18` and test real copy behaviour under `dy7.9.14`.
Keep the technical credential separation under `bbl.35`. Clarification reminders can proceed independently.

## SDLC and CI/CD efficiency

Read-only preparation overlapped the preceding hosted run. Implementation began after the 07:28 UTC
preflight. The first selection passed 94 tests and found one mixed-response failure. The corrected
selection passed 77. After versioning the file, 169 selected PostgreSQL and synthetic checks passed
in 145 seconds of pytest time. Selections overlap. Two stable searches and 40 batches of 500 sufficed
for 20,000 synthetic messages. The first deployment rehearsal was repeated after the file change.
The second startup, smoke and receipt trial passed in 125 seconds alongside the final selection.
The full failure ladder was not repeated. Selection reached 182 of 193 modules. Hosted CI owns the
complete suite. The superseded run was cancelled after review. The PR records verification of
the correction and independent acceptance against the revised head, tree and base.

## PR handoff

Business acceptance: Only a complete stable Sent inventory can support delivery. Unplaced copies still stop dispatch.

Verification: Isolated PostgreSQL, real restricted reader login, loopback IMAP, three synthetic message paths, alert recovery and the first deployment stage.

Migration: No schema or permission change. Replace old input through a fresh supplier read and pair rules 12 with the publisher digest.

Privacy: No message content or recipient is added to the listing. Test recipients are synthetic. Keep operational evidence in restricted custody.

Release prerequisites: Verified integration, attested image, separate owner approval and a valid restore receipt or new single-use exception.

Rollback and external effects: Hold dispatch, withdraw affected publications and restore matching versions. No mail replay, production change or live provider trial.
