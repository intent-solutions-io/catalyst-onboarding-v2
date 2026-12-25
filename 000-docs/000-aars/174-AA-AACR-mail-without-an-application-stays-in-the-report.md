# Mail that belongs to no application stays in the daily report until somebody has looked at it

December 25, 2026 UTC • catalyst-v2-bbl.25.20 • [prior evidence](173-AA-AACR-signing-link-again-after-a-return.md)

## Owner report

**No applicant advances with this change, and nothing of it is live. After the release, a stored letter can no longer drop out of our reports just because the system found no application for it.**

Some people write to us without answering one of our emails, or from an address we don't know. The system stores such a letter and puts it on one common list for a person. That list was in no report. Only somebody who opened it on the staff page saw how long it was and how old its oldest letter was. In this way people waited for weeks, until every message on it was read by hand on December 23 ([report 166](166-AA-AACR-last-blocked-applicants-and-member-password-reset.md)).

| | Today | After the release |
|---|---|---|
| Daily report | Doesn't mention these letters | Says how many nobody has looked at, and since when the oldest waits. It says so every day, also when there are none |
| Alarm | None | After 24 hours, as for a reply that nobody takes care of |
| The list on the staff page | Oldest first, with our own signing notices in between | Letters from other people first, our own notices after them |

Most of the list is not mail from people at all. Our signing service writes to the same mailbox each time an agreement is complete. These notices hid the few real letters among them. They are now counted apart and raise no alarm, and so is mail that a machine marked as automatic. Neither is hidden: anybody can write our address into the sender line, and a person's letter can carry a machine's marks.

A letter leaves the count when somebody has marked it as examined, or has settled its own note. A letter that is kept for a closer look still counts.

The system does not guess which application such a letter belongs to, and it doesn't answer it. A person or an agent does that.

At the first release with this change the alarm comes on at once, because the old letters on the list were read but never marked as examined. That is expected. In the next staff session the letters that need nothing more get marked as examined. A letter that is still owed an answer is kept open for review instead, so it stays in the count until the answer has left.

It goes live with the next release, which needs the owner's yes. He has nothing else to do for it.

## What was built

| Part | What it does |
|---|---|
| One query | Finds the stored mail without an application that nobody has looked at: still on the common list, or with an open note of its own (too large or impossible to read, two different messages with one id, several applications, kept for review). Our own notices and mail marked as automatic are counted apart |
| Health report | Three counts and an age, and the finding `mail_without_a_case` after 24 hours |
| Daily report | One line with the count and the date, also when it is zero. If the check fails, the line says so and the report still goes out |
| Staff page | Says how many of the messages are from somebody else and how many of those are marked as automatic, and lists them first |

Marking our own notices as read by a rule was the other way. It was not taken: the sender line alone would decide, and a forged one would hide a letter for good.

## Verification

| Check | Result |
|---|---|
| Mail without an application: counted until somebody has looked at it, the oldest letter, two letters with one id, our own notices, machine mail, a letter too large to read, a check that fails; and the acceptance register | 45 passed |
| The coordinator with its daily report, and the staff pages | 85 passed |
| The personal-data scan and the test selection | 29 passed |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

The checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers.

**Reviews.** One reader, an agent that did not write this change, followed every way in which the system stores a message without an application. It found that each letter from a person is counted until somebody has examined it, that no name or address gets into a report, and that the note about the release list is right. No person and no other company's model read it.

It made twelve points. Every one about the code is applied: machine mail has a count of its own now, the staff page and the daily report give the same numbers, and two tests hold the age of the oldest letter and the smaller promises. The report was corrected where it promised more than the code does. Two points stay open as limits: no screen can settle a second letter with an id that is already in use, and after a restore one rare case could drop out of the count.

## Known limits

- "Looked at" is not "answered". Whoever marks a letter as examined says that no answer is owed, or that it was given.
- A letter that names our own address as its sender is counted with our notices. It raises no alarm, but the count is in the report.
- Automatic mail is recognised by its headers. A person's mail can carry such headers, for example from some ticket systems. It raises no alarm, but the count is in the report.
- Two different letters with the same message id: no screen can settle the second one yet. It stays in the count and keeps the alarm on. While the alarm is on, a later letter raises no new one; only the daily count shows it. A follow-up task covers this.
- Only the inbox is read. A letter that the mail provider puts into the spam folder is not stored and not counted.
- The daily report reaches our alert channel through a small script outside this repository. The channel shows only the first line of a message, and that was the title. The corrected script puts the numbers there; until it is installed, nobody sees this count in the channel.
- A letter from the address of exactly one open application is put on that application, as before, and is not part of this count.

## Release and undo

There is no migration, no setting and no email text. A release must have the new finding `replies.mail_without_a_case` on its approved list of health findings. Without it the serving check refuses the release and the guard stops the application, as on December 19 ([report 149](149-AA-AACR-december-19-production-release-and-bob-activation.md)). A package that goes back to the previous version must leave the finding off its list, because that version doesn't know it. After a rollback the count is missing again; nothing else changes.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| How it was found | On December 23, a check by hand found six people who were owed an answer ([report 166](166-AA-AACR-last-blocked-applicants-and-member-password-reset.md)). Three of them had no application, so no report showed them. The owner asked on December 24 that this can't happen again |
| What would have found it earlier | A report that adds up: every stored message without an application is either settled or in one of these counts |
| What the reviews cost | One round with one reader. It found four gaps in what the report counted and showed, which are closed, and sentences that promised too much |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: The daily report says how many letters belong to no application and have not been looked at, and since when; after a day it is an alarm; our own signing notices neither hide such a letter nor raise the alarm.

Verification: The lanes and the review listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Counts and dates only. Synthetic data in the tests. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release with the new health finding on its list, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing and changes nothing in production. After a release the daily report has one more line.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
