# Shorter reminder and closing times, for new requests only

December 24, 2026 UTC • catalyst-v2-bbl.25.10 • [prior evidence](170-AA-AACR-fewer-of-our-own-notes-hold-a-step.md)

## Owner report

**No applicant advances with this change. It prepares the shorter times the owner approved on December 21. They are switched off, and switching them on needs its own yes.**

Somebody who doesn't answer a question or doesn't sign gets one reminder. If they stay quiet after it, the application closes with one last email. It opens again by itself when they answer or sign.

| Step | Today | Approved on December 21 |
|---|---:|---:|
| Reminder after a question or a signing link | 5 business days | 3 business days |
| Closing after the last automated email | 10 business days | 5 business days |
| Both together, for somebody who never answers | 15 business days | 8 business days |

The owner's condition was that nobody who has already been asked loses time. So the day a person was asked decides. Whoever got a question or an agreement before the switch keeps the longer times to the end, also after a pause, after a hold of ours and after a restore. If they get another question after the switch while the old one is still open, the longer times hold for both, because the last email closes the whole application. Agreements taken over from the first system always keep the longer times.

What the shorter times could change. These counts were read from the live system without changing anything:

| Since the start of this system | Number |
|---|---:|
| Agreements sent | 240 |
| Signed without a reminder, half of them within about half an hour | 189 |
| Got a reminder | 35 |
| Signed after the reminder | 8 |
| Questions answered without a reminder | 57 |
| Questions answered after a reminder | 4 |
| Questions with a reminder and still no answer | 33 |

Most people who go on do so before any reminder is needed. So the shorter times mainly close quiet applications sooner. For the few whom a reminder helps, it comes two business days earlier. Two of the 8 signed more than a week after their reminder. With the shorter times their application would have closed first, and the signature would have opened it again.

Two parts of the December 21 decision are not built yet, so nothing changes for those two:

- **Filing a quiet application away seven days after the last email, instead of thirty.** This isn't a refusal, and the person may apply again. But the last email says that they can answer whenever it suits them. That text has to change first, and the wording is the owner's.
- **One more verification email instead of three, and three quiet days instead of seven.** It would only close, sooner, applications whose email address was never confirmed. Nobody is waiting for us there.

The owner has nothing to do now. When this is in a release, the switch is one setting, and he is asked before it is set.

## What was built

| Part | What it does |
|---|---|
| One place for the times | It holds the approved times and decides who has them: by the approval of the question or the creation of the agreement |
| The reminder, the staff note about a missing answer and the closing | They ask that one place instead of the settings. So do a signing link that is sent again and the wait after a hold of ours |
| The switch | One setting with the exact moment from which the shorter times hold. It is empty, and empty means that nobody has them |
| The check at the start | The service refuses to start if the setting is no moment with a time zone, or a moment before December 25, 2026 |

The plain way would have been to change the three numbers in the settings. It was not taken, because those numbers are read again whenever a next step is planned. Somebody who was asked last week would then have lost five business days before the closing.

## How to switch it on, later

1. Ask the owner, with the date.
2. Set a moment that still lies ahead when the services restart with it. A moment in the past would shorten the time of everybody asked since then, and the check at the start cannot see that. The setting belongs in the environment that all processes share, not in the production profile: an image from before this change refuses to start with a profile that names a setting it doesn't know.
3. Then read, without writing: the setting in the web process and in the worker, the due dates of all open reminders and closings, and that none of the questions and agreements from before the moment has a shorter one.

To undo it, empty the setting. Reminders and closings that are already planned keep their day, or come later when a hold of ours has ended meanwhile or the signing link left on a later day. After that, choose a new moment and never set the old one again.

## Verification

| Check | Result |
|---|---|
| Reminder and closing of a question, with the acceptance register | 120 passed |
| Reminder and closing of an agreement, with the agreements taken over from the first system | 58 passed |
| The checks at the start, the test selection and the personal-data scan | 77 passed |
| The new tests again on this version, with the restore tests that touch reminders and closings | 53 passed |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

The checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers. The first two ran before the last correction, which changed one comment in the settings and the documents.

**Reviews.** All readers were agents that did not write the change. No review by a person or by another company's model was made. Three read an earlier version, and each approved it with small changes. One followed every timer, one read the tests and the texts, and one tried to break the rule with unusual orders of events. They found that a drafted question counted as an older one, that two tests depended on the speed of the machine, that the wait of a signing link sent again had no test, and that the instruction for the switch allowed a moment in the past. All of that was corrected.

A fourth reader read the corrected version and approved it with small changes. A line in it let the production profile carry the setting, and with such a profile the previous image wouldn't start. The line was taken out. Apart from that only sentences in the documents and that comment changed.

## Known limits

- An agreement that is issued again, and a question that is asked again, count as new.
- An NDA that is replaced after its stored copy failed a check counts as new as well. If an older User Agreement is still unsigned then, the closing for the new NDA can come before the older agreement's own. For real addresses the system refuses such a replacement today.
- The switch goes by the moment a question was approved or an agreement was created, not by when the release went out. The check at the start refuses only a moment before December 25, 2026.
- No question, reminder, signing email or closing email says how many days the person has, and neither do the public pages. So nothing has to be reworded for the two times that are built.

## Release and undo

Merging changes nothing in production. There is no migration. The setting is empty until the owner says yes. The previous image is the way back. It doesn't know the setting, so everything that is planned from then on has the longer times. A reminder or a closing that is already planned keeps its day, or comes later when a hold of ours has ended meanwhile or the signing link left on a later day (corrected with report 172).

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | It was not a defect. The owner approved the times on December 21, and they waited for the fix of the signing reminder |
| What nearly went wrong | The first draft gave a new question the shorter times while an older one was still open. The closing would then have come before the older one's time was up. In production, 4 of the 47 applications that were asked questions got a later one more than an hour after the first |
| What the reviews found | The corrected rule also counted a drafted question that nobody had sent. The person would have kept the longer times for no reason. A test now covers an older question that is open, partly answered, waiting for us, settled or never sent. The instruction for choosing the moment allowed one in the past, which would have cost people the days this change protects. And a line that let the production profile carry the setting would have kept the previous image from starting, so it was taken out again |
| What would have found it earlier | The test that now asks two questions, one before and one after the switch |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: The times the owner approved on December 21 are ready for new requests, and nobody who was asked before the switch loses a day. They stay off until the owner says yes.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Counts and synthetic data only. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception. The switch needs its own yes.

Rollback and external effects: Merging sends nothing. With the switch on, a reminder or a closing email that has gone out cannot be taken back. A closed application opens again when the person answers or signs.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
