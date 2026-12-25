# A broken connection to the model provider is retried for up to a day

December 25, 2026 UTC • catalyst-v2-9dx.8 • [prior evidence](179-AA-AACR-a-password-link-without-a-confirmed-address.md)

## Owner report

**When this is released, an assessment or the reading of a reply no longer stops for a person because the connection to our model provider was refused or broke off. The system tries again by itself for up to a day. We found no such case in the records. Nothing of it is live yet, no applicant advances with it, and the owner has nothing to do now.**

A model reads each application and prepares the assessment, and it reads the replies to our questions. If its provider can't be reached, the system is meant to try again after five minutes, then after longer and longer breaks, for up to 24 hours. Only then is a person asked. That rule has existed since December 2.

It didn't cover every kind of failure. If the provider refused the connection, or it broke off in the middle, the system took that for a mistake in our own program: it tried twice and then handed the case to a person. The people at Intent Solutions can't repair the provider's connection either, so the applicant would have waited for nothing.

| What goes wrong | Until now | After the release |
|---|---|---|
| The provider refuses the connection, or it breaks off | Two tries, then a person | Tried again for up to a day, then a person |
| The provider doesn't answer, is overloaded or reports a fault of its own | Tried again for up to a day, then a person | The same |
| Our key or the name of the model is wrong | Two tries, then a person | The same. Waiting doesn't help there |
| The answer arrives whole, but can't be read | Two tries, then a person | The same. It can come from a page that isn't the model at all, and nobody should wait a day for that |

The table is about the assessment and the reading of replies. The model also writes our questions to an applicant and prepares Bob's answers. There the system gives up earlier when the connection fails, and this change doesn't touch that: after three tries an hour apart for a question, and after two tries for an answer of Bob's, a person takes over. That is a task of its own (`catalyst-v2-9dx.9`).

A failed connection is never counted against an applicant. That was so before and stays so.

**Why nobody had noticed.** The tests used simple stand-ins for the failure. The library that talks to the provider packs the same failure into an error of its own, and our list of errors didn't name that one. The new tests use the same program that our system uses to talk to the provider, and let the connection fail on the test computer itself.

**What comes next.** The change goes live with the next release, which needs the owner's approval. This is one part of the work on not depending on a single provider. The other part is a second model that may step in. Candidates are tested with invented applicants only, and none of them reads a real application without an approval of its own (`catalyst-v2-9dx`).

## What was built

| Part | What it does |
|---|---|
| `assessments/live.py`, `transport_errors` | Names the library's error for a connection that was refused, broke off or ran out of time. All seven approved uses of the model go through this list. Two of them, the assessment and the reading of a reply, have the schedule of up to 24 hours. The rest of the difference in this file is formatting |
| `tests/test_provider_retry.py` | An assessment asks a port of the test computer through the real client library: nobody listens there, the connection is closed at once, the answer breaks off in the middle, or the key is refused |
| `tests/test_routine_advance.py`, `tests/acceptance.py` | The list of errors is checked by name, and the new tests stand in the register of requirements |
| [Specification 018](../018-AT-DSGN-p3-evidence-assessment-specification.md), section 14 | A dated note. Some passages still described two tries for every failed call, which hadn't been true since December 2 |

No setting, table, migration, prompt or text changes, and the model receives exactly what it received before. So the approval of the model stays valid.

**Another way was possible:** to try again after every error of the library. Then an answer that can't be read would also have been asked for again for a whole day, without telling anybody.

## Verification

| Check | Result |
|---|---|
| The new retry tests with six modules around the model call: routine decisions, live safety rules, request limits, assessment, evidence, the agents' scenarios | 289 of 289 passed |
| The other users of the model call and the two inventories of tests: clarification, the agents' correspondence, the library's boundary, the register, the selection map | 331 of 331 passed |
| The retry tests without the change | 3 of 19 fail, the ones for a connection that is refused or breaks off. So they notice |
| What else the change can reach | The selection names 139 of the 187 test modules for this one file, because so much is built on it. That is the complete suite in all but name, and the hosted run does it |
| Which errors the real client raises, without a network | Refused, closed and cut-off connections all arrive as the one error that was missing. Every error with a status of the provider was already covered |
| The complete suite, hosted | It hadn't run when this report was written. It has to pass on the exact head before the merge, and the result is recorded on the pull request |
| Production | Nothing was changed there. No assessment, reading or answer of an agent since November 2 is recorded with a refused or broken connection. A first try that failed and was followed by a good one leaves no code, so such a case could have passed unseen |

**Reviews.** Two agents that had no part in writing the change read it, one for the code and one for the texts. The first approved the code. The second found that this report promised the longer retry for every use of the model, that specification 018 still described two tries, and that a sentence about the past claimed more than the records show. All of it is corrected. One more reader checks the exact head before the merge, and the verdict is recorded on the pull request.

## Known limits

- The window is one day. A provider that stays away longer needs a person, or a second model that is approved for the same work.
- A fault on our own side can look the same: a name that can't be looked up, a certificate that fails its check, a blocked way out. It is now also tried again for up to a day. Each try is written in the case history, but no alarm reads it yet (`catalyst-v2-9dx.9`).
- A time-out that the provider itself reports, with status 408, still ends after two tries.
- The tests replace the provider by a port of the test computer. How the real provider fails can't be tried on purpose.

## Engineering efficiency

| Point | Evidence |
|---|---|
| What the plan saved | A small trial without a network showed the exact error first. The change is one name in one list |
| What was lost | One test run. The test settings limit how often the model may be asked for one application, and the live settings don't. The new tests now run without that limit, as the live system does |
| What the review found | The first version of this report promised the longer retry for every use of the model. It holds for two of seven |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: During an assessment or the reading of a reply, a refused or broken connection to the model provider is retried on the widening schedule for up to 24 hours, without a staff item and without an assessment outcome. A refused key still ends after two tries.

Verification: The lanes and the review listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None. No table, setting, prompt or production text changes.

Privacy: Unchanged. The model receives the same fields as before, and nothing new is stored. Synthetic data in the tests.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. After a release the previous image goes back to two tries and a staff item for such a failure; a run that waits for its next try simply runs under the old rule.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
