# Two corrections before the next release

December 24, 2026 UTC • catalyst-v2-bbl.25.16, catalyst-v2-dy7.11.3 • [prior evidence](166-AA-AACR-last-blocked-applicants-and-member-password-reset.md)

## Owner report

**No applicant advances with this change today. It puts two things right before the next release: an outdated note that would have stopped people
at the mailbox, and a one-time key that would have reached a log.** Nothing of this is live. Both can go out in the same release as the password reset
of report 166.

### An outdated note no longer stops people at the mailbox

When somebody does not answer our question, the system reminds them and then opens a note for staff: no answer. If the answer came later, nothing closed that
note. An open note of this kind stops the automatic mailbox, any further question, and an admission that the owner has approved and that waits to be entered. So a
person who answered late could sign both agreements and then wait for a mailbox until somebody closed the outdated note by hand.

| Measure | Result, read-only checks of production between 10:28 and 10:34 UTC on December 24 |
|---|---:|
| Open cases, also those that ran out of time and can still answer | 66 |
| Nothing on our side would stop the mailbox | 48 |
| Would be stopped at the mailbox by this note alone. None of them has answered since, so the note is right today | 10 |
| Would be stopped for a reason that somebody has to look at, for example a declined agreement or an answer to read | 8 |
| Open notes of this kind, one for each unanswered question | 25, on those 10 cases |
| Of these questions answered since | 0, so nobody waits because of it today |
| Notes of this kind that were ever closed | 6, all of them by staff, none by the system |
| Applicants advanced by this change | 0 |

The onboarding agent already closes outdated notes on its own, every 15 minutes, for a fixed list of kinds. This kind is now on that list. The note closes when one
of these is on record:

| On record | Why the note is outdated |
|---|---|
| The question is answered, or we withdrew it | There is nothing left to wait for |
| It was answered in part after the note was opened | The person did write. Once no question of that round is open or waiting to be read, the case moves on to the assessment or to a decision |
| The person was admitted after the question was asked, and no reply to it waits to be read | Nobody needs that answer any more |
| The case is finished, or the person is an active member | The same |

Otherwise the note stays open, and it still stops the mailbox: while the person is silent, while a reply waits to be read, when a reply did not answer the question, when
only a part was answered before the note, and while a decision is only on hold. An answer to another question or in another case never closes it.

### The key of a reset link stays out of the web server's log

After a member has chosen a new password, the page sends the browser back to the same page. That instruction carried the full address of the page, and in it the
one-time key of the link. Our web server writes such instructions to its log. A reset link works again when the mail host refused the password or did not
answer, for up to 24 hours and three tries. So in that time anybody who can read the log could have set the member's password.

The independent reader of report 166's last revision found it before anything was live. In production no key has reached that log: 0 of 18,438 lines
in the last ten days. The links for a first password do not send the browser on, so they are not affected.

The page now sends the browser back with a fixed short address that contains no key. A test looks at every header of the page's ordinary answers: the form, a refused entry, the choice, a second choice, the wait and the end.

One older gap stays. When a private link is opened without its final slash, the framework sends the browser on, and that instruction carries the key. Our mails
always write the slash, and the log shows no such case. Closing it takes one more line in the web server's settings. That is a separate change with its own approval, and
it is recorded as a task (`catalyst-v2-dy7.11.17`).

### What the owner needs to do

Nothing for this change alone. His yes to the next release covers it. The reset should not go live without the second correction.

## What was found and corrected

| Found | Corrected |
|---|---|
| Nothing closed the note after a late answer. In one case the system itself had accepted the answers, and staff closed the note more than a day later | A rule in the existing list, for exactly this kind of note |
| My first version closed the note after any decision, also after a hold. A hold is not an admission: the answer can still matter | Only an admission counts |
| Two of my first tests used a question that was never sent. A decision withdraws such a question, so one of them could not pass and the other did not show the real case. And no test noticed a late reply that does not answer the question | The tests use a question as it stands after it was sent, and the missing cases have tests |
| The redirect after a password choice carried the key of the link | A fixed relative address, and a test over the headers of the page's ordinary answers. The specification of the log rules says it too (`026`, Logs) |
| Report 166 said that both faults of one test run were in new tests, and that the complete hosted suite "ran twice" while the second run was still ahead | Both sentences are exact now |

No new permission, setting, table or message. The agent may do exactly what it could do before: close a note on its fixed list, with its name, the reason and the time on
record. The switch that turns the list off still turns all of it off. The authority record had planned a second group of such notes without naming one. It names this one now
(`039` section 9, slice M).

## Verification

| Check | Result |
|---|---|
| Countersignature and mailbox release, with the new path from a late answer to the released mailbox | 44 passed |
| The rules for closing notes, the register, the test selection, the staff roles and the personal-data scan | 135 passed |
| Reminders, reply handling, authority and the standing backfills | 210 passed |
| Every test of the password reset, in three parts | 91 passed |
| Again after the last points of the readers: the three tests that they changed | 6 passed |
| The new tests with eight faults put in on purpose, in five runs | Every fault was caught, 18 test cases failed |
| Production, read-only | The figures above, and none of the 25 open notes is outdated on December 24 at 10:28 UTC |
| This revision: the complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

All checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers. The production reads were read-only.

**Not run and not proved.** Neither correction has run in production. After the release, the first sweep closes every note for which one of the conditions holds. On December 24 at
10:28 UTC that was none of the 25.

**Reviews.** All reviewers were agents that did not write the code. No review by a person or by another company's model was made. One of them read the last revision of the password reset
and found the key in the log. Two more read the new rule, one its behaviour on every path of a question and one the tests and every sentence, and a third tried to refute their ten points. The
rule stood on every path. All ten points stood too: two about one test that could not pass as written, two about cases without a test, and six about sentences that said a little too much. All
are corrected.

Two new readers then read the final version before it was published, one the code and the tests, one every sentence. The code stood again. They had ten more points, two about the tests and eight
about the texts. Nine are corrected. The tenth asked whether the open log gap should be named in public. It stays named, because using it takes access to the server's log.

## Release and undo

Merging changes nothing in production. There is no migration and no setting. After a release the previous image is the way back, and
`CATALYST_ITEM_RESOLVER_ENABLED=false` stops the whole list. A note that was closed stays closed. The record says why, and staff can read it on the case.
Closing itself sends nothing, but the steps that waited then run, for example the mailbox release and its mail. A mailbox that was released that way stays released.

## Engineering efficiency and accountability

Both corrections were built in separate copies while the last hosted run of report 166's change was under way, so they cost no waiting time. The implementation branch
starts from the merged revision, as the one-branch rule asks.

| Measure | Observed |
|---|---|
| How the note was found | By reading what each kind of open note stops, and then by asking the system for every open case whether it would stop at the mailbox. The second question gives the answer directly and is the better first step next time |
| How the key was found | An independent reader followed the redirect into the log settings. Those cover the address of a request and the page it came from, not the headers of an answer, and nobody had asked about them before |
| Void or repeated work | One new test tried to change a question's date, which the database refuses to the application. The test now sets the date at the start. Two wider test groups were stopped and started again when two tests had to change. The last readers came before the first push this time, so their points cost no second hosted run. I first counted notes as people, 25 instead of 10, and corrected it before anything was published |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: After the release, an outdated note no longer keeps a person from the mailbox once the answer is recorded, and a reset link's key stays out of the log.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Synthetic test data only. Counts from production, no applicant reference, private path or host. The change removes a one-time key from a log.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. Reverting the commit takes both corrections away, and notes that were closed stay closed. After a release, closing a note itself sends nothing and moves no case, but the steps that waited for it then run, for example the mailbox release and its mail.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
