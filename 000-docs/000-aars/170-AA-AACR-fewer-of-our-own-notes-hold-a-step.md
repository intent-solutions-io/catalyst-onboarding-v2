# Fewer of our own notes hold an applicant's next step

December 24, 2026 UTC • catalyst-v2-bbl.25.1 • [prior evidence](169-AA-AACR-the-owners-answers-on-ai-tools-and-naming.md)

## Owner report

**No applicant advances with this change. It removes one way in which a note about our own systems could make somebody wait, and nobody was found who did.** Nothing of it is live.

The system puts a note on a case when something on our side needs attention: a copy of a mail was not filed, the CRM did not take an update, or an address on an agreement looks incomplete. The owner's rule of December 4 says that
such a note never delays a person who is doing their part. Most of the system followed the rule. The checks before a question, the NDA and every later step did not: almost every note of this kind held them.

| Observed in production, read-only | Number |
|---|---:|
| Notes about our own systems on cases since November 3 | 106 |
| Of these: the mail collector had stood still when a reminder, a follow-up or a closing was due. This kind still holds the next step while the note is open | 79 |
| Of these: every other kind. None of them holds a step after this change | 27 |
| Open today | 5 |
| Questions that had to wait while such a note was open, of the 51 that were sent | 0 |
| Other steps that began to wait while such a note was open, of the 14 waits that the system has recorded | 0 |

Two kinds still hold the next step, on purpose, because they can be about the person after all:

- **The mail collector stood still.** A reply may be waiting that nobody has seen, and it may be a withdrawal. The note closes by itself once the collector works again, unless the reminder or the closing it belongs to has failed. Then a person closes it.
- **The CRM cannot tell who the person is.** It knows the address as several people, or as a person with another open application. That can be somebody who applied twice. Staff link the right person and close the note. This has not happened since November 3.

The owner's rule names the collector and the CRM as well. He has also said, on December 22, that the protection of a withdrawal and the protection against a second onboarding stay mandatory. That is why these two stay. He can have either of them removed, and it is one line.

If a step has waited six hours for such a note, it is set aside, and an hour later the case is put in front of a person, as before. The message did not say which note it was. Now it does. The step goes on by itself once the note is closed.

One gap made the first kind last for good: a note that was raised when the closing for an unsigned agreement had to be put off did not close by itself. It would have held the next step of a person who signs after all. It closes by itself now. On the live version staff close such a note by hand, and the private companion report has the details.

The owner has nothing to do for this change, unless he wants one of the two exceptions removed. It goes live with a later release, which needs his yes. It is not part of the release that waits for his answer today.

## What was found and corrected

| Found | Corrected |
|---|---|
| The checks before a question, the NDA and every later step counted almost every note about our own systems | They count the two kinds above |
| When a step had waited six hours for such a note, the message to the person who gets it said only that an unresolved scope of the case held it | The message names the note |
| A note about the mail collector stayed open for good when it was raised because the closing for an unsigned agreement had to be put off | It closes by itself like the others, once the collector works again |
| The staff screen had no text for the note about the collector, and the texts for the two CRM notes did not say that the next step waits | All three say it, and what to do |
| The runbook for an outage of the collector (038) said that these notes never close by themselves, and the table of what the system may do by itself (039) did not list the new case | Both say what happens |
| The task said that only the check before a question is in use at the moment | Wrong. The checks before the NDA and before every later step are in use as well. The task is corrected |

A change of December 10 kept the strict list on purpose, with a comment that said so and gave no reason. This change was chosen over dropping it altogether, because the two kinds above can be about the person. It was chosen over single exceptions in each check, because a new kind of note would then have to be entered in several places.

## Verification

| Check | Result |
|---|---|
| The checks in the temporary records mode and the clean-up of notes, with the test selection and the personal-data scan | 188 passed |
| The time limit on waits, the staff screens and the acceptance register | 109 passed |
| The release of a countersignature and the waits on a source | 83 passed |
| The decision on an application and the release of held steps | 94 passed |
| Reminders and closings, with the one older test that was changed | 81 passed |
| The CRM and one test of the signed copies | 22 passed |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

The checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers.

**Reviews.** All readers were agents that did not write the change. No review by a person or by another company's model was made. One read the first draft and found that it would have dropped a sign that
somebody applied twice, and part of the protection of a withdrawal that nobody has read yet. Two read the second draft. One of them found that a step could then wait without a limit, which the author had found as well. The other found untrue
sentences in this report. A fourth reader read the final version, followed every check that uses the rule and approved it. Three staff texts and one comment promised more than the code does and were corrected.

After that only one older test changed. It had used an address note as its example of a note that holds a step, and failed locally, because such a note holds nothing any more. It now uses one of the two kinds that do.

## Known limits

- During an outage of the collector only cases that already have such a note are held. Other cases go on, as before. If nothing may leave, the operator hold is the tool (038).
- Mail that has been collected but not yet processed holds the NDA and every later step. It does not hold a question. That was so before.
- A note that holds nothing stays on the staff screen until it is settled, and most kinds need a person for that. The daily digest does not put it among the items that need the owner.

## Release and undo

Merging changes nothing in production. There is no migration and no setting. The previous image is the way back: there almost every note of ours holds a question, the NDA and every later step again.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | By reading the code during the recovery, not by a failing test and not by an applicant who waited |
| What would have found it earlier | The test that now runs every one of these checks against every kind of note |
| What the readers changed | The first draft let every note of ours pass and would have lost two protections. The second draft kept them, but a step could then have waited without a limit and without anybody seeing it. Both were found before anything was published |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: Our own notes no longer hold a step of an applicant, except two kinds that can be about the person. The one about the mail collector, the most frequent, closes by itself once the collector works again. Nobody was found who had waited because of the old rule.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Counts and synthetic data only. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. Reverting the commit lets almost every open note of ours hold a question, the NDA and every later step again. A question, a signing link, a countersignature or a mailbox that has gone out in the meantime cannot be taken back.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
