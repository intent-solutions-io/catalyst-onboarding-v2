# Operational continuity: everybody counted, the late backup copy caught up, one release prepared for a decision

December 25, 2026 UTC • catalyst-v2-bbl.24, catalyst-v2-bbl.25 • [prior evidence](174-AA-AACR-mail-without-an-application-stays-in-the-report.md)

## Owner report

Catalyst takes an applicant from the form over two agreements to a company mailbox.

**The ordinary route runs without anybody at a terminal: 42 of the 73 members who had joined through this system by December 23 needed no recorded act of staff. An answer to a question, a declined agreement and a lost password
still need a person. Every one of the 215 applications is accounted for.**

15 of the 25 applicants who had waited on us advanced by a real step, and six of them are active members. One of the 25 waits for us again, because a new answer needs the owner's yes. Five applicants in all wait for us.
Two more people are owed an answer, and two members need a new mailbox password; one of these two has no application in this system, so the table below shows only the other. For each of them the next step is prepared. Nobody is stuck on a technical failure.

Since report 166 the system itself completed two more NDAs and three more User Agreements, created three mailboxes and took one more of the 25 to active membership. Five applications ran out on December 25 at 00:00 UTC, as
announced. For one of these people a note of ours came too late.

Not done, because each needs the owner's yes: the release, the six replies, the note to eight people and the copies of signed agreements. The work itself repaired the second copy of the backups, finished three changes (#381 to #383), put the
task records in order and prepared one release. Names and case numbers are in a private companion that the owner has.

### Scoreboard

| Measure | December 23, 16:28 UTC, before the recovery | December 24, 09:36 UTC ([report 166](166-AA-AACR-last-blocked-applicants-and-member-password-reset.md)) | December 25, 03:41 UTC |
|---|---:|---:|---:|
| Of the 25 who waited on us: still waiting on us | 25 | 1 | 1 |
| Of the 25: advanced by a real step | 0 | 15 | 15 |
| Admissions since then | 0 | 13 | 14 |
| NDAs sent | 0 | 13 | 14 |
| NDAs signed by both sides | 0 | 8 | 10 |
| User Agreements sent | 0 | 8 | 10 |
| User Agreements signed by both sides | 0 | 5 | 8 |
| Company mailboxes created | 0 | 6 | 9 |
| Members activated | 0 | 5 | 6 |

The steps include a few people outside the 25.

### Everybody, in one table

All 215 applications, read from production at 03:41 UTC. Three of them are our own tests. Each one stands in exactly one row.

| Group | Applications | What happens next |
|---|---:|---|
| Completed onboarding | 119 | Nothing |
| Members who need help from us | 1 | A new mailbox password. After the release this works without us |
| Waiting on us | 5 | Two complete answers wait for the owner's yes. Three messages are written and wait for the same yes |
| Waiting on the person, within the normal time | 32 | Reminders and closing dates run by themselves, except for two: an old note of ours blocks one closing, and one application has no date at all |
| Held for good reason (identity, a withdrawal, a declined agreement, a second application) | 6 | A person decides, case by case. Two of the six are here only because we never closed them (decision 5) |
| Technical failure | 0 | |
| Inactive: ran out, closed or withdrawn | 52 | Those that ran out come back by an answer or a signature. Closed and withdrawn ones stay closed; a letter from such a person goes to a person here |

**Mail that belongs to no application.** 218 stored messages have no application. Most are notices from our own signing service, and 14 are letters from people outside. Every one was read. One of these people is still owed an
answer, and it waits for the owner's yes. From the next release on, such mail stays in the daily report until somebody has looked at it (report 174).

### The ten points of the work order

| # | Point | Result |
|---|---|---|
| 1 | Census against report 166 | Done, see the table above. Report 166 counted six people outside the 25 as unanswered. Two of them had been answered on December 8: the search had missed a mailbox that no longer exists. Four are still owed an answer. A comparison of all stored mail found two more people. All six texts are written and wait for the owner's yes. One step that the owner had approved on December 23 was still open: ending the pause on an active member's case. The agent entered it on December 25 |
| 2 | The applicant with priority, and the next step of the other 24 | One named person's whole route was verified in private, up to the active account. Every one of the 25 has a valid next step |
| 3 | Backup alert of December 24 | Cause found and repaired, see "The second copy of the backups" |
| 4 | Pull requests and the release | Three more changes finished and merged (#381 to #383), each after the hosted checks of its exact head. The release of #375 to #383 is prepared, see "Production and deployment evidence". It was not carried out, because it needs the owner's approval |
| 5 | The 197 finished agreements | All 197 were found on the signing server, and none was ever sent to its signer. 192 of them (103 people) can be sent by one command, in three steps with a check after each. It needs the release and the owner's yes |
| 6 | Task records and documents | Corrected, synchronized and checked with a fresh download, see below |
| 7 | Known issues stay tracked | Each subject the owner named has an open task. How long people wait on us is still not measured |
| 8 | A baseline for everybody | The two tables above |
| 9 | Bob without anybody at a terminal | The ordinary steps run by themselves, see "Does it run by itself". One real defect was found: since December 9 the daily report had shown only its title. The script is corrected; the receipt of its installation is on the pull request of the backup report. |
| 10 | This report | Here |

### Decisions for the owner

The texts and pictures for 1 to 13 are on one page in the session. "Yes to all" there covers 1 to 13, the two extra rights named below the table, and closing about twenty old entries in our list.

| # | Decision | Recommendation | Exact action |
|---|---|---|---|
| 1 | Two applicants have answered our questions in full | Count both as answered, and admit both | Yes |
| 2 | Six late replies. One of them brings a new mailbox password by email, which needs a one-time exception to the owner's rule against that | Send as written. Without the exception, five go out | Yes |
| 3 | A note to eight people whose country Pearson can't take payment from | Send | Yes |
| 4 | Two people stopped one step before the end of signing | Send both, although our closing email said that we would stop sending reminders: almost nothing was missing | Yes |
| 5 | Two people declined their NDA in November and were told that we would close their request. We never did. A third declined and never heard from us | Close the two now, and the third a week after our letter if no answer comes. A request that is closed this way can't be opened again | Yes |
| 6 | The boxes of the NDA form, two paragraphs in its email, and one sentence in the closing email | Yes to all three. The contract text stays the same. On 60 of 101 signed NDAs part of the postal address is cut off on the page; the full address is stored | Yes |
| 7 | The complete welcome email, and the webmail address on the server | Yes to both | Yes |
| 8 | A standing permission to mark a complete answer as answered the same day. If the approved rule for ordinary members fits, the system then admits the person and sends the NDA without asking the owner | Give it. Every case is reported. Identity, withdrawal, contract terms and contradictions stay with the owner | Yes |
| 9 | Old course pages are still public | Send them to the front page | Yes |
| 10 | One release of everything merged up to `58e0ba5` | Approve it once, knowing three things: no real backup has been restored yet; the password reset works without the extra check of older records that the owner chose on December 9; and the new alarm for unread letters will be on from the first day. If the release fails, the system stops and stays off until the agent has put today's version back; that step was tried with both real versions and made-up data. The texts are as pictured. 33 of the 120 members can't use the password reset, because they never confirmed a private address; they still need a person. To lock somebody out, a new password in the mail panel is no longer enough: pause or close the case, or suspend the mailbox. Afterwards: a note to one member, and a clean-up of stored replies | Yes. The page names the exact version and image |
| 11 | A copy of what people sign | Send it by itself from the release on, then the 192 earlier ones as they are. Five of closed cases only if somebody asks, the 34 members from the first system later as a step of their own | Yes |
| 12 | The shorter waiting times of December 21 | Switch them on a week after the release, for people who are asked after that | Yes |
| 13 | One administrative question | In the private companion | Yes |
| A | The first real restore, before January 15, 2027, then one every 28 days | The five answers recommended in [report 165](165-AA-AACR-production-recovery-access-and-applicant-delivery.md). Once a real restore has passed, releases need no exception any more | Yes, or five short answers |
| B | A second, independent place for the off-host copy | Yes. The copy was late five times in December | Yes |
| C | A second person with decision rights | Name one | A name |
| D | A model assesses applicants, although the role profile is only a draft and the evaluation that the plan asked for first was never made | Keep the three approved criteria as the standard for now, and test them on invented applicants in January | Yes, or a date for the evaluation |
| E | One model, no fallback, and the provider lists it as an older one | Qualify a second one on invented data | Yes |

For 6, 7 and 11 the agent's staff account gets the right to approve email texts, and for 5 the right to close a request, each only for the session that needs it. What only the owner can settle is in the private companion: sign-ins, two questions to partners, and two repairs on the machine with the second copy. One is its connection. The other is an archive job for signed documents that has failed since at least December 2, although the documents do arrive.

## Against the original plan

**We are mostly on the plan.** It has six building phases and, beside them, one track for the records of the first system. Phases 1, 2, 4 and 5 are closed. Phase 3, assessment, and phase 6, operation, are built and in use, and stay open because of the gaps below. The track is open too: the outside records for the check against double onboarding are not connected yet, and that is due before March 31, 2027. In daily work this system has replaced the first one. The three largest gaps:

1. **Recovery.** The plan asked for a proven restore from a real backup before real applicants use the system. That has never been done. The owner's decision of December 18 accepts the risk until January 15, 2027.
2. **The standard for assessing applicants.** The owner approved the model's part, the three criteria and the automatic admission on October 31 and November 2 (blueprint sections 4.3 and 4.4). No decision covers that the approved role
   profile and the evaluation, which section 11 asks for first, are still missing (decision D).
3. **Answers by email.** The model reads them and advises, and a person confirms each one. For more, our own rule (document 039, section 12) asks among other things for 50 readings of which 95 percent match what a person decided
   independently. There are 29, with 90 percent, and these people had seen the model's advice first.

The 42 members without a recorded act of staff are counted in [report 161](161-AA-AACR-autonomous-onboarding-operational-acceptance-and-applicant-backlog-recovery.md).

## Production and deployment evidence

| Item | Value |
|---|---|
| Live version | `52ef73f` (#373), index image `sha256:c3176a1b22f4…fcb0`, deployment `20261224T032000Z-52ef73f-r1`, since December 24, 03:30 UTC |
| Health, 04:19 UTC | Four known findings, no new one: two kinds of old waits, one hand-off that a completed erasure still owes, and the journal without a second copy. A fifth, a reply without an owner, ended on December 25 when the pause on an active member's case was lifted: the system gave that reply an owner by itself. All of them were on the approved list of the last release |
| Merged and not released | #375 to #383: password reset for members, two small corrections (an outdated note closes by itself, and the key of a reset link stays out of the server log), copies of signed agreements, three approved answers, our bookkeeping notes no longer hold a person's step (two other kinds still do), shorter waiting times (off), line breaks of formatted replies, the signing link again after a return, mail without an application in the report. Three migrations, all of them only add |
| Prepared for the release | `58e0ba5`, index image `sha256:8496adfef475…9171`, attested by the main build and loaded on the production host on December 25 at 03:00 UTC without changing a service. The release package was built in a rehearsal, and its evidence allows exactly seven known findings |
| Still missing for the release | The owner's approval of this version, with a new exception for the missing restore. The last exception is used up |

## The second copy of the backups

**No backup was missed.** Every nightly backup on the production host was complete and on time. Late was the encrypted copy that another machine fetches: 46 hours old when the old transfer was ended, and the limit is 30.

The outside monitor reported it on December 24 at 10:23 UTC. Nobody acted on it for 13 hours, until the owner asked. Who acts on this alarm is still open.

The cause was our own script on a weak connection. It fetched all 86 stored sets again on every run, and the newest one comes last. It now fetches only what is missing; the connection is still weak. All missing sets were home on December 25 at 04:10 UTC, the one of that night among them, and sealed at 04:23. The outside monitor then reported "UP", after 18 hours.

It was the fifth late copy in December. From December 9 to 22 the copy was late on about ten days. The causes differ. For the longest gap nobody looked for one, and our script may have played a part in two others. That is why decision B is on the list. The full report is number 290 in the operations repository.

## Task records and documents

- **Corrections.** Four independent agents compared the open tasks with the code, the reports and the decisions. 146 corrections were entered: finished tasks closed, dependencies on closed tasks removed, outdated texts replaced.
- **Closed under the work order.** Four finished epics that report 152 had left to the owner.
- **Synchronized.** Pushed on December 25 at 03:04 UTC. A fresh download holds the same 730 tasks (510 closed, 189 open, 9 in progress, 22 deferred), 1,149 dependencies, 5,907 change entries and 35 shared notes, and the contents of the tables are identical. Later changes are pushed the same way and noted on the pull request.
- **Documents.** The entry files `CLAUDE.md` and `AGENTS.md`, the status page 006, the blueprint, the authority record, the release rules, the index and the changelog match the state of today. The most important correction: the README said that the activation commands only try things out by default. They act at once.
- **Changelog.** 60 of the 67 changes merged since v0.2.0 of December 11 had brought no entry. Each one has one now. From here on a change brings its entry in the same pull request, and a report where one is due.

## Does it run by itself

The ordinary steps do. This was read from the running worker at 03:01 UTC on December 25. Nobody had steered it, apart from two short staff sessions and the release on the morning before.

| What | In the last 24 hours |
|---|---|
| Background steps | 13,593 done, 13 cancelled because they were no longer needed, none failed |
| Steps that are late | 9, all on applications that are paused on purpose |
| Inbox | Read up to half a minute before the check |
| Agreements | 7 prepared and sent. Our own signature and the next document followed by themselves |
| Mailboxes | 5 created and checked |
| Emails | 16 sent, all accepted by the mail server |
| Second tries | In seven days 21 steps needed more than one attempt. All of them were finished in the end |
| Password links that ran out | In seven days six. The system sent the next one by itself |
| Notes for a person | In seven days 87 opened by themselves, 57 of them settled since |
| Watching | The application every 15 minutes, a backup every night, a daily report, and monitors outside our own machines |

In the night of this report a new person applied. Two and a half minutes after sending the form they had confirmed the address, were admitted by the owner's rule and had the link to the NDA. Nobody touched it.

A person is still needed for a complete answer to our question, a declined agreement, a question of identity, and a lost mailbox password.

**One real defect.** Since December 9 the alert channel shows only the first line of a message, and the daily report had its numbers below that line. It also asked the wrong container,
which has other settings, so it said that Bob's helpers were off. The script is corrected; the receipt of its installation is on the pull request of the backup report (report 290 in the operations repository).

## Risks that remain

- No real backup has ever been restored. If the production host is lost, recovery is unproven.
- The temporary rule for the check against double onboarding ends on March 31, 2027. Without the outside records or a new decision, onboarding stops that day.
- The journal of outside effects has no copy on another machine yet.
- One model from one provider does every assessment.
- Everything that needs a person waits for one person.
- Somebody whose request was closed and who applies again from the same address is stopped by the check against double onboarding, before the first email, until a person sorts it out. It has hit nobody yet (`catalyst-v2-bbl.28`).
- Members who hold a mailbox without a signed agreement still have to be brought under one (`catalyst-v2-bbl.23`).

## What to do next, in order

1. The people: decisions 1 to 5, and 13, which has a date. Each one moves or answers somebody.
2. Decisions 6 and 7, so that everybody who gets an NDA or a welcome from now on gets the better one.
3. The release (10). Its first use is by a member who is waiting for it.
4. Copies of signed agreements (11), new ones first, then the earlier ones. A week later the shorter times (12).
5. The first real restore, before January 15 (A), with the second place for the copy (B).
6. Mailbox holders without agreements.
7. The standard for assessing applicants (D), a second model (E) and more compared readings, in this order. Only then more automatic handling of answers.

Milestone 2, part of the work that connects the outside records, stays parked at `e12315b`. It has to resume early enough for March 31, 2027.

## Verification

| Check | Result |
|---|---|
| Counts and scoreboard | Read from production on December 25 at 03:41 UTC, read-only |
| Health and the last 24 hours | Read from the running worker: the last 24 hours at 03:01 UTC, second tries and expired links at 03:40, health at 04:19 |
| Task records | Pushed and compared with a fresh download: identical |
| Links in the 14 changed documents | 393 checked, none broken |
| Markdown lint, document index, personal-data scan, secret scan | Clean |
| Tests that read the production readme | 7 passed |
| Changelog against the merge history since version 0.2.0 | No merged change without an entry |
| Putting today's version back after a failed release | Tried on the development machine with both real versions and made-up data, stopped once before the switch and once after it: 29 checks, all passed. The data stays, the pages answer and the worker goes on |
| The complete suite | NOT RUN here. The hosted run on the exact head decides |
| A restore of a real backup | NOT RUN, see the risks |

**Reviews.** Two independent readers, agents that did not write the change, read the report and its documents one after the other and compared them with the code, the history and the evidence. The first had 18 findings, the second 13 on the corrected version. All are applied. The most important ones: a changelog line had claimed evidence that nobody has collected yet, the report had blamed the entry files for a wrong sentence that stood in the readme, and the section about the plan had left out one open track. Six more readers, three at a time, checked the page with the owner's decisions, the letters and the plan for carrying them out. The second three had 60 findings, and all are worked in. The most important one: the way back that the release plan named didn't exist. The real one is written now and was tried.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| Where the time went | Most of it into the task records and their check, and into the texts for the owner. The software changes were small |
| What a check by hand found that no report showed | One person who was never told that a declined NDA had reached us, a member's question that nobody had answered, two requests that we had promised to close, and a daily report without its numbers |
| My own mistakes | 60 changes had been merged without a changelog entry. The README carried a wrong sentence about the activation commands. Two people stood on the list of unanswered letters although they had been answered. Two prepared letters promised something the system can't do, and the release plan named a way back that didn't exist. Readers caught both before anybody saw or used them. All are corrected. Others are in the private companion |
| Not run here on purpose | The complete suite. This change holds documents only; the hosted run decides |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: The owner can read in one place where every applicant stands, what waits for a decision with a recommendation, what the release holds, and what remains at risk.

Verification: The checks and the review listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Counts only. Names, case references, correspondence and the page with the texts stay outside the repository.

Release prerequisites: None. Documents only.

Rollback and external effects: Reverting the commit restores the former documents. Merging sends nothing and changes nothing in production.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
