# The last blocked applicants and a password reset for members

December 24, 2026 UTC • catalyst-v2-bbl.25.14, catalyst-v2-dy7.11.3, catalyst-v2-dy7.12.10 • [prior evidence](165-AA-AACR-production-recovery-access-and-applicant-delivery.md)

## Owner report

**The causes that held the 25 applicants are gone. 15 of them advanced, and five are active members.** One of them answered our question on the morning of December 24, and that
answer waits for the owner's yes. The correction that freed the last five has
run in production since 03:30 UTC on December 24. A way back for a member who loses the mailbox password is built and in this revision. It
needs one release. Names, case numbers and correspondence are in a private companion that the owner has.

| Measure | Result, read-only check at 09:36 UTC on December 24 |
|---|---:|
| Applicants waiting on Intent Solutions before this work, December 23 at 16:28 UTC | 25 |
| Applicants waiting on Intent Solutions now | 1 of the 25, and only since the morning of December 24: a new answer to our question. Six people outside the 25 are owed an answer, see below |
| Applicants actually advanced | 15 of the 25 |
| Existing approvals executed | 4 of 4 |
| Admissions | 13, one of them a new applicant whom the routine rule admitted without help |
| NDAs issued | 13, one of them to that new applicant |
| User Agreements issued | 8, one of them to a person outside the 25 |
| Agreements completed | 8 NDAs, one of them by a person outside the 25, and 5 User Agreements |
| Mailboxes provisioned | 6 |
| Credential links redeemed | 5 |
| Applicants activated | 5 |
| Learning access independently verified | 0. The system cannot see it: the person registers at the academy |
| Applicants legitimately waiting on their own action | 38 |
| Applicants who need a reserved owner decision | 1, the new answer. One admission is approved already and waits for both mailboxes to confirm |

This is where the 25 are now:

| Where they are | People |
|---|---:|
| Active: both agreements complete, mailbox created, sign-in link used | 5 |
| NDA complete and User Agreement sent, or both complete and the sign-in link sent | 3 |
| Admitted, NDA sent, waits for their signature | 7 |
| All questions answered, the agreement waits for their signature | 6 |
| Got one follow-up question, which one of them has answered, or were asked for one confirmation from both of their mailboxes | 4 |

Seven more open records are counted in neither group: agreements that were declined or withdrawn, one that was prepared by hand and
never opened, a second application of an existing member, and one with two questions that the stricter check below found.

**A stricter check found six more people.** The counts above look at open items and pauses, so they miss a message that nobody ever matched
to a case. For all 213 cases I compared our last message with the last thing the person did, and I read every message without a case. For
the 25 it found nobody whom we had missed. Outside them, six people got no answer or an incomplete one, the oldest since October. Six
short replies are written and wait for the owner's yes. An open task (`catalyst-v2-dy7.12.5`) would let the onboarding agent answer
people without an application with our standard answers and the link to the public request form. It would cover three of the six.

**What happened on December 24.** The owner approved a list of points with one line at 03:14 UTC. One of them is the admission of the second identity
case of report 165, which is entered once both mailboxes confirm. The release (#373) was live 16 minutes later. In
one staff session of five minutes the agent confirmed two pairs of forms as one person each, entered the last of the four earlier
approvals, closed an answered reply, withdrew a question that had been asked by mistake and lifted five pauses. Eight short messages went
out with the owner's words: four answers, and four notes that the agreement can be signed. At 06:08 UTC the owner approved the next list. In a
second, shorter session the agent settled one answered message that would have held a mailbox. After each session it was closed again: roles,
password and second factor are gone.

**A new applicant needed nobody.** The form, the confirmed address, the assessment and the NDA took five minutes together.

**A temporary rule ends later.** For people who started in this system, the check for an earlier onboarding relies on this system's own
records for now. That rule ends on March 31, 2027 instead of January 15. The server has used the new date since 03:39 UTC. My first attempt waited for a signal that these processes
never give, timed out after three and a half minutes and put the old setting back by itself. Nothing was lost. The second attempt worked.

**A gap in the welcome.** The short welcome with the one-time link says neither where to sign in, nor how to register for an exam, nor how
to join the group. That was meant to follow in a separate message, and nobody built it. Twelve members came in this way. With the owner's yes
each of them got a note that says where to sign in and what comes next. The complete welcome message is written, and the owner is looking at
its design (`catalyst-v2-bbl.14.8`). It needs no release.

**The password reset.** A member who loses the mailbox password had no way back without a person. Now the member asks on a public page,
gets a link at the private address we already verified, and chooses a new password alone. Nobody here sees or picks it. It is built,
reviewed and in this revision, and it is not live. The release and the texts that members read each need the owner's yes. On the day it was
built, 35 of 116 members could not use it, most of them because we have no private address for them that was ever confirmed. They still need
a person.

**The public site.** The public guides and the two pages on joining now say what the agreements say, in plainer words. They also carry the
order the owner set on December 24: the person signs the NDA and the User Agreement as an individual first, and only then does a firm get
documents of its own. Both sites are live since 08:13 UTC on December 24. Reading Anthropic's own pages again turned up something that matters more than wording: Pearson can't take
exam payments from some countries, and Anthropic says there is no other way to pay or register from there. Nine open or active
records are affected. The pages now say it before anybody applies, and the request form says it from the next release.

### Decisions for the owner

| # | Decision still open | Recommendation | Exact action |
|---|---|---|---|
| 1 | One of the 25 has answered the follow-up question, with a concrete account of their own work | Count it as answered, and admit | Yes to that person, by name, in the session. Then one short staff session |
| 2 | One release of this revision, with the texts that members read in the password reset, and one departure from the choice of December 9 (see "What was built") | Approve all three. 35 of 116 members still need a person afterwards, the others help themselves | One line in the session that names the release, the texts, the departure and a new single-use restore exception (permission to release once although no real backup has been restored and checked yet). |
| 3 | The address of the webmail page in the settings of the server. It is empty today | Set it now. The page behind the one-time link then shows every new member where to sign in | Yes to one setting. It needs no release |
| 4 | The look of the complete welcome message. A preview is in the owner's inbox | Approve | Yes, or what to change. It needs one short session with one more role, and no release |
| 5 | A note to the people whose country Pearson can't take payment from | Send it. They should not find out at the checkout | Yes to the text shown in the session |
| 6 | Six short replies to people outside the 25 | Send them as drafted | Yes to the texts shown in the session |
| 7 | Members get no copy of what they sign (see below) | Put a private link to each signed document into the next mail | Yes to building it |
| 8 | Course pages of the retired learning platform are still public | Send them to the front page of the Learn site | Yes to one change at the web server |
| 9 | Password vault for the agents, a second person with decision rights, and one more qualified model | Unchanged from [report 165](165-AA-AACR-production-recovery-access-and-applicant-delivery.md) | As listed there |
| 10 | Recovery: the independent key holder, the first restore from a real set, the off-host journal copy, and mail that arrives after an erasure | Unchanged from report 165 | As listed there |

## What was found on the way

- **Members get no copy of what they sign.** Our envelopes are sent without the signing service's own mail, because our mail carries the link.
  In that mode the service sends the completed document only to us. Decision P4-D-14 (`021`) still names that mail as the delivery to the
  signer. One member asked for copies and was told by hand how to get them. No public page promises a copy. Follow-up: `catalyst-v2-bbl.26`.
- **A count of open items misses people whom nobody matched.** Six people outside the 25 were owed an answer. The check that found them compares
  our last message with the last thing the person did, for every case, and reads every message without a case.
- **The system does not know firms.** The owner's order, first the person and then the firm, needs no change in it: the person who speaks for
  a firm joins like everybody else. The decision is recorded in `011` section 4.6.
- **Pages can agree with the contract and still mislead.** Independent readers who read both sites as a first-time visitor found steps that were
  true and incomplete: opening the link is not enough, one has to choose Confirm. A person with something to report must wait for the answer
  before signing, because the mailbox follows the signature by itself.

## What was built

**A password reset for members** (`023` section 18).

- **Asking.** `/setup/new-password/` takes a company address. Every company address gets the same answer after the same minimum time, so
  the page does not reveal who is a member. A link goes only to the private address that the person confirmed, at most three times in 24 hours.
- **Choosing.** The link works once and for 24 hours. The current password stays valid until the new one is set.
- **Setting.** The web process cannot reach the mail host, and that stays so. It seals the chosen password for the worker. The worker destroys
  the sealed copy in the same statement that starts the change, sets the password and proves that the sign-in works.
- **Every check again at every step.** An active case without a stop, pause, identity question or address change, a working private address,
  and a mailbox that is provably ours. The last check runs directly before the change.
- **An unknown result is never repeated.** The member is told so, and one staff item opens.
- **Limits.** Per client, per address and for the page as a whole. Each answer holds a web process for a second, so without the
  last limit a flood could hold them all. With it, a few clients can keep this page closed while they continue, and slow the others for some seconds.
- **The last page** links to the webmail page once its address is set on the server. Today that setting is empty.
- **Endings.** Closing a case, removing access, a restore and an erasure all end an open reset.
- **Database.** Migration 0013 adds the table. Migration 0014 adds the rules that the database enforces itself.

**One departure from an earlier choice of the owner.** On December 9 the owner chose a link that the member uses to set the password, with one
condition: the check for a second onboarding is done when the link is issued, and its result is tied to that link. The reset has no such tie. It
is exempt from that check, for active members only, because the check exists to stop a second onboarding and a reset starts none. Its own
checks run at every step instead. With that condition, a member who came over from the first system could not use the page, and at the latest from
April 1, 2027 nobody could, until the external history sources run. The integration lead, the agent that leads this work, decided this as
acting CTO. The owner has not decided on it, so it is part of the question about the release (`011`, "Member password reset, December 24, 2026").

**Two standard answers name all three exams.** The answers about the company mailbox and about exam deadlines named only one.

**The request pages match what happens.** The page after the form said that a receipt comes. What comes is a link that has to be opened within
24 hours, and the page now says so. The form page says that the person signs for themselves, that the User Agreement is signed and not only
reviewed, and that Pearson can't take payment from some countries.

**The list of served migrations** (`config/release.py`) names the version that serves since December 24. The rollback rehearsal therefore
undoes exactly what the next release adds: the two new migrations.

## Verification

**This revision** (`catalyst-v2-dy7.11.3`). Three states of the code appear in the table. "Final" is this revision. "Before the last words" lacks at
most one log line and the last wording of some sentences. "Reviewed" is the code with every correction from the review. It lacks the limit for the whole
page, the webmail link, the layout of the two forms, the page texts and the list of served migrations.

| Check | Result |
|---|---|
| Final: the staff pages, with the texts that staff read | 78 passed |
| Final: request pages, standard answers, register, test selection, personal-data scan, and the reset tests about staff items | 77 passed |
| Before the last words: request pages, standard answers, staff roles, the authority catalog, the register and the personal-data scan | 139 passed |
| Before the last words: the limit of the page, its log line, the waiting page and the personal-data scan | 31 passed |
| Before the last words: every test of the password reset, in three parts | 89 passed |
| Before the last words: request pages, standard answers, limits, release readback, register, test selection | 144 passed |
| Before the last words: the page of the first credential link, which shares the view | 37 passed |
| Before the last words: rollback rehearsal from the new migrations to the version that serves now and forward again, and the release rules | 24 passed |
| Reviewed: restore drill and rehearsal, journal shipping, transaction rules, health | 147 passed |
| Reviewed: closing a case, restore review, pause | 69 passed |
| Reviewed: staff pages, health alerts, settling of staff items | 196 passed |
| Reviewed: first credential link, its page and its database rules | 133 passed |
| Reviewed: mailbox provisioning | 42 passed |
| Reviewed: erasure | 85 passed, 1 failed and 1 did not start. Both were faults in two new tests. That module, corrected: 30 passed |
| Reviewed: every test of the password reset, in three parts | First run: 82 passed, 4 failed. Second run: 85 passed, 1 failed. Each failure was in the setup of a new test, which wrote a row that a database rule refuses. Corrected: 86 passed |
| Reviewed: effects, dispatch, authority, guards, limits, answers, register | 257 passed |
| First version, before the review: fourteen groups | 2,222 passed |
| New and stricter tests on the code before the corrections | 17 failed, as they should. 17 passed, because they prove behaviour that was already right |
| The proofs on a copy with its safeguards taken out in ten places | 9 failed, as they should. 3 passed: two are the allowed counterparts, and one was too weak. It is stricter now and fails on that copy |
| The pages in a phone-sized browser view | Nothing wider than the screen. The fields of both forms stood too close together and are corrected |
| Production, read-only | The counts above. The webmail address is not set there yet |
| Complete suite | Not run when this report was written. The hosted run of the exact head has to pass before the merge, and its result is recorded on the pull request |

All checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers. Production reads were read-only.

**Not run and not proved.** The reset has never touched the real mail host: its first real use is after the release. The time that an answer takes was
not measured under load. Two moments stay open by design. A pause that is placed between the last check and the change does not stop that one
change (`023` section 18.5). And somebody who floods the page can keep it closed while the flood lasts. The log then says so, and members can still write to us.

**Reviews.** Before anything was built, two agents compared the design with the code and raised 20 points. Two of them would have stopped it:
closing a case could have left a leaver with a working password, and one database rule would have broken every new installation. The design was
changed first. Three more agents read the finished code from three sides: security, timing and endings, and proof. They raised 21 points.
The two serious ones were missing tests, not faults. Another agent then checked every correction. 20 were complete and one was half done. One small
point was new: many clients together could have kept all three web processes busy. Both are closed in this revision.

Two more agents then read the finished difference, one the code and one every text against the code, and a third tried to refute their
12 points. Ten stood and two did not. Two of the ten mattered, and both were about the record, not the code. The decision record said that the reset
follows the owner's choice of December 9 and left out that one condition of that choice is not met. And the table that says what
the system may do alone had no line for the reset. The other eight were sentences that promised a little too much, or said a little too little.
All ten are corrected in this revision.

A last agent read this report, the status documents and those corrections, and another one tried to refute its nine points. All nine stood and
are corrected. The most useful one: the text that staff read said that the member had asked for the reset, although anybody who knows the address can ask.

All reviewers were agents that did not write the code. No review by a person or by another company's model was made.

## Release and undo

Merging changes nothing in production. The release needs the owner's yes, his approval of the texts that members read, his yes to the
departure named above, and a restore receipt (the record that a real backup was restored and checked) or a new single-use exception. There is no switch: the release itself turns the page on. It carries two migrations. They only add a table and its rules, so the image that runs now also works
with them. Going back to that image takes the page away, and a link that is open at that moment stops working. The member's current password
is not affected.

## Engineering efficiency and accountability

Window 01:20 UTC to 09:37 UTC on December 24, from session records and local logs.

| Measure | Observed |
|---|---|
| From approval to effect | The owner's line came at 03:14 UTC. The release was live at 03:30, and the last of the five people was free and had a note by 03:49 |
| Parallel work | One background group built and reviewed the password reset while the release, the messages and both public sites went on. Up to five test groups at once |
| Longest local lane | 22 min 56 s, the staff pages in the first version |
| Void or repeated work | The first change of the end date timed out and put itself back. The tests of the password reset ran in several rounds, because the points of the review were corrected step by step. One run was stopped after a minute and a half, because the form still needed a change. The pages were rewritten in three rounds: the comparison with the agreements, the owner's order of the documents, and the joint read by new readers. The pull request was opened twice: the first branch name lacked the task number that the slot check asks for. |
| Found late | That Pearson can't take payment from some countries stands on a page that our own study page names as a source. I read it to the end only on December 24 |
| Slow machine | Load up to 38 on 8 cores while the test groups ran, some of it from the nightly backup |
| Billed cost and agent compute | Not measured |

Two lessons apply beyond this change. Read a page as the person who has to act on it, not only against its source. And count the people who are
owed something from the correspondence itself, not from the list of open items.

## PR handoff

Business acceptance: A member with a lost password can get back in without anybody here choosing or seeing a password, once it is released.

Verification: The lanes and reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: Two, provisioning 0013 and 0014. Both only add: one table, its rules in the database, and the erasure functions that also cover it.

Privacy: Synthetic test data only. Counts from production, no applicant reference, private path or host. The typed address is never logged, and the chosen password never appears in a log, an event, a staff item or the journal.

Release prerequisites: Guarded integration, an attested image, a rehearsal of this revision, the owner's approval of the release, of the texts that members read and of the departure from December 9, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing. There is no switch: the release itself turns the page on, and `CATALYST_AGENT_DISABLED_ACTIONS` can turn it off. After a release the previous image is the way back. A mail that was sent and a password that was changed at the mail host stay as they are.

Later receipts, including the merge commit, the release and any applicant's progress, are recorded on the PR and in the shared Bead.
