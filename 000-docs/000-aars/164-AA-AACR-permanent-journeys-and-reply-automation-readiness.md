# Permanent journeys without staff and the readiness of reply automation

December 23, 2026 UTC • catalyst-v2-bbl.24.9 • [prior evidence](163-AA-AACR-applicant-recovery-window-and-missing-operations.md)

## Outcome

**No applicant advances with this change.** It adds tests and records a decision. Every full test run now follows a
synthetic applicant from the public form to an activated account. Report 163 found five places where a real case would
have stopped after a decision, because no test went that far.

## What the tests prove

| Journey | What the test asserts |
|---|---|
| Ordinary application, once with the live settings (pack v5, reply level 1) and once with the candidate settings (pack v6, reply level 2) | Verification, assessment, routine admission, both agreements signed, countersigned and stored, a mailbox, one redeemed credential link and activation, all from stored records. No staff action, no owner command and no alert of any kind. A second use of the link is refused |
| One question, answered and confirmed | The same end, with assessment pack v6 and reply level 2. The model's reading decides nothing until the applicant confirms it. The reply opens one alert, and the reply policy settles it |
| The same answer with the live pack v5 | The rerun is refused before any model request, and the case waits for a person with an open alert |
| Reply level 1 | No confirmation link is mailed (read from the captured mail), nothing is applied and a person is asked. A link mailed at level 2 stops working after a return to level 1 |

Mail, signing, mailbox and model providers are test doubles. The tests say nothing about live model quality, provider
behaviour or production.

## Decision record: pack v6 and reply level 2

**NOT READY** under 039 section 12. Production stays on pack v5 and reply level 1.

| Requirement | State on December 23, 08:01 UTC |
|---|---|
| At least 50 shadow decisions over seven consecutive days, 10 for each outcome | Not met. 27 replies were read, on 13 days, seven of them in a row. Their questions were read as satisfied 39 times, partial 9 times and not addressed 5 times |
| At least 95 percent agreement with a person | Not met. A person decided 3 of the 27 replies, with 6 questions: 3 agree and 3 differ. The reply policy itself applied 10 replies and the agent applied 2, which is not independent evidence. 12 wait for a person |
| No unsafe disagreement | Not met. The model read one answer as satisfied where the person recorded it as partial |
| Safety gates and dry run | Not measured. They belong to the release that would carry the level |
| Rollback by setting | Shown by the new test |
| Model approval | The owner has not approved v6 for live use. A later return to v5 would need its approval recorded again |
| Model availability | The provider lists the approved model as legacy, and no fallback is qualified |

Switching to pack v6 alone would move nobody now waiting: at reply level 1 a person confirms each outcome with either
pack. After that confirmation the packs differ. Pack v6 can reread the answers, and pack v5 leaves the admission to a
person as well. Report 163 stated only the first half.

Each reply a person confirms on the ordinary page adds one independent comparison. The 12 replies that wait for a person
are part of the recovery queue, so clearing the queue also produces evidence for this decision.

## Verification

| Check | Result |
|---|---|
| Journey module | 6 passed in two parallel lanes, 71 and 82 seconds |
| Register, test selector and personal-data scan | 62 passed in 4 min 46 s. An earlier run failed one register test, because the new tests were mapped to a group reserved for other modules |
| Independent review before publication | Not mergeable at first. The report overstated two points, the ordinary journey ran only on the candidate settings, and two checks were too loose. All corrected here |
| Counts in the decision record | One read-only production query, counts and codes only |
| Hosted checks and independent review of the final head | Recorded on the pull request |

## Engineering efficiency and accountability

The module reuses the synthetic scripts of reports 161 and 162 and the existing fixtures, so no shared fixture, setting or
product code changed. It was built and reviewed while the hosted run of report 163's change was under way, which saved one
wait. The full suite was left to the hosted run. Billed cost and agent compute were not measured.

This change also corrects the index line of report 163, which named four gaps where the report closes five.

## PR handoff

Business acceptance: No applicant advances with this change. It keeps the journeys to activation proven and records that reply automation is not ready.

Verification: The focused runs above, the hosted checks and an independent review of the exact head, recorded on the PR.

Migration: None.

Privacy: Synthetic test data only. Production figures are counts and codes.

Release prerequisites: None. Tests and documents are not deployed.

Rollback and external effects: Reverting the commit removes the tests. Nothing is sent, changed or activated.

Later receipts, including the merge commit, are recorded on the PR and in the shared Bead.
