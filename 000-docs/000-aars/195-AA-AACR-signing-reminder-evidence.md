# 195. Evidence for a signing reminder

## Owner report

No applicant changed stage and no real mail went out. In the isolated trial one unsigned NDA produced
one initial link and one reminder. Replaying the accepted action delivered zero additional copies.
After an executed NDA, the earlier pair of messages no longer blocks the first User Agreement link.
A missing acceptance or unexplained message still stops the next step.
Independent review caught two more cases. Moving the timer forward cannot shorten the interval
since delivery. If the applicant signs between the timer and the send, a proven cancellation
can now clear the way for the next agreement without mailing another copy.

The application previously asked for a receipt that the independent cycle never prepared for this timer.
The timer and its email now each need a separate current receipt. The case's existing agreement, signing
state and earlier deliveries must agree. No new permission, signature authority or mail service is needed.

The first staging export was unreadable by the container. Correcting the export permissions let the
isolated startup and smoke checks pass. PostgreSQL also stopped a test from changing a protected key.
The test now inserts an invalid competing action. The complete hosted gate and independent acceptance
belong to the exact revision in the PR. There was no live provider trial, activation or restore.
The restricted companion holds the operational evidence. No owner decision is needed for this engineering
step. Keep the production hold through the independent trial in [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md).

## 1. Objective and scope

December 29, 2026 UTC. [002 §7](../002-PP-PROD-product-requirements.md#7-traceability-matrix),
REQ-011 and REQ-031, J-11 and J-12. The first child of `catalyst-v2-dy7.11.7` covers the engineering work.
The parent retains the real due delivery and independent supplier requirements.
Base `02bf437bd46f3e3cc9298cee466b313bf2306b5b` includes [194](194-AA-AACR-later-signing-links.md).
See [006](../006-LS-STAT-status.md) and [090](../090-RA-REFF-remediation-register.md).

## 2. Results

Discovery resolves the numbered timer to its own instrument. The native observer checks the issuing
action, agreement sequence, exact completed actions, send times and matching system events. The
correspondence reader checks the recipient, message key, notice, attempt number and prior Sent entries.
The agreements reader still requires an unsigned pending envelope, enrolled participants and the
approved template. A prior instrument needs its own completion and custody evidence.

## 3. Design and tradeoffs

The reminder transaction still enqueues the link. Only the link worker contacts the provider and
reserves SMTP. Combining those effects would lose the second check. `workflow/onboarding_signing.py`
matches one event per instrument and series. The observers verify those events against different
records. A retry number cannot establish the series. Missing or duplicate proof holds even if
there is no matching Sent copy. Existing temporary V2-records decisions retain their own checks.

## 4. Verification

| Parent criterion | Evidence in isolated PostgreSQL with synthetic recipients |
|---|---|
| Discovery and ownership | [Dispatch inventory](../../tests/test_dispatch_coverage.py), [source login and grants](../../tests/test_source_role.py) and the exact ledger key |
| One eligible copy | [Original NDA journey](../../tests/test_onboarding_outcomes.py) runs discovery, all seven publishers and assembly, the worker and a Documenso fake with isolated-recipient bypass disabled |
| Changed facts | [Agreement capture](../../tests/test_agreements_capture.py) rejects foreign, signed, expired, missing, replaced and cancelled envelopes. The journey intervenes after publication. |
| Recovery | [Correspondence capture](../../tests/test_correspondence_capture.py) rejects unplaced events, duplicate rounds, uncertain or missing attempts, wrong timer, recipient and message reuse. [Worker](../../tests/test_worker.py) and [agreement parity](../../tests/test_agreement_parity.py) cover competing claims and SMTP interruption. |
| Real due dispatch | Not run. Supplier access, commissioning and a separately authorized obligation remain open. |

The journey stages the other independent input streams and derives the correspondence projection.
The agreements projection has its own positive and refusal tests. This does not prove an installed
all-source cycle. The candidate PR records results by revision.

## 5. Findings

The earlier rule consumed a completed instrument on its first success. Any reminder then looked like
an additional unexplained success. Every earlier series now needs its own evidence. The existing
closing clock may start before delivery is confirmed. `catalyst-v2-bbl.25.9` owns that correction
before lapse qualification. No promised interval changes here.

Both specialists blocked the first revision. It trusted a re-dated timer and could strand a completed
NDA if the worker cancelled a pending copy after signature. The revised proof measures the interval
from the preceding accepted delivery, including when a queued copy is recovered. The existing immediate
return requires its numbered system event and an inbound record on that case. A skipped send on a
completed earlier instrument requires the matching action, reason, attempt, completion and absence of
outbound mail. A skip never counts as a delivery. The next revision requires fresh review.

## 6. Mission acceptance

The strict path remains unavailable without all current sources. The separate clarification journey,
credential recovery, lifecycle exceptions and the complete synthetic commissioning trial are open.
An authorized reissue cannot use a reminder as proof.

## 7. Operational impact

No migration, additional column access, queue, provider request type or recurring cost. The new
history checks read case-scoped rows. Agreement and correspondence checks use separate projections.
The operational trial still needs installed cycle timing, real provider qualification and recovery proof.

## 8. Rollback and validation

Keep dispatch held. Verify correspondence rules 11 and the matching publisher digest using 141.
Withdraw the pins and receipts on mismatch. Restore the previous image and publisher configuration
together. Verify that reminders wait again. Keep 0021 installed and never replay mail.

## 9. Next steps

Qualify the Sent listing against incomplete searches and partial responses under `dy7.9.18`.
Separate live provider proof in `dy7.9.14` from synthetic qualification. Keep the deadline and
temporary operating decisions in 006 independent of engineering integration.

## SDLC and CI/CD efficiency

Work began at 05:48 UTC. Within 23 minutes the initial selections passed 150, 60 and 58 checks.
The expanded selection passed 203 and exposed three invocations of the same forbidden fixture update.
The three corrected invocations and 29 projection checks passed. The first export used a restrictive mask
and cost one extra staging build. Set ordinary source modes inside the private export before checkout.
The staging trial covered first deployment, smoke and receipt readback. The full failure ladder was
not repeated. Test time overlapped provider analysis, preparation of clarification coverage and the
review of closing clocks. Selection reached 179 of 192 modules. Hosted CI owns the full suite.
After review, three revised checks passed including a timer moved early, recovery of the copy and
the actual transition to the User Agreement after late cancellation. A further 26 selected tests passed
including altered cancellation records, immediate returns and the earlier instrument series.
Hosted CI then flagged the numeric suffix of the child Bead in this report as an IPv4 address.
The report now identifies the first child by its parent. The PR and tracker retain the exact identifier.
Run the committed-evidence scan before publishing. No scanner exception or runtime change was needed.
The PR records timed verification and independent review against the published revision.

## PR handoff

Business acceptance: An eligible unsigned agreement gets one numbered reminder. Each earlier link requires separate evidence.

Verification: Synthetic PostgreSQL, restricted readers, Documenso fake, ledger recovery and first-stage deployment rehearsal.

Migration: No schema or permission change. Keep workflow 0021 and pair correspondence rules 11 with its publisher digest.

Privacy: The existing projections use case metadata and digests. All published examples and trial recipients are synthetic.

Release prerequisites: Verified integration, attested image, separate owner approval and a valid restore receipt or new single-use exception.

Rollback and external effects: Withdraw evidence under hold and restore the matched image and publisher configuration. No replay or live dispatch.
