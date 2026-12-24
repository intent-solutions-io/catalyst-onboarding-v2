# Production recovery, administrative access and applicant delivery

December 23, 2026 UTC • catalyst-v2-9kg.78.9 • [prior evidence](164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md)

## Owner report

**13 of the 25 applicants who waited on us advanced. Five still wait on us, and each of them needs one more small release.** The
corrections are merged and have run in production since 23:14 UTC on December 23. Names, case numbers and correspondence are in a
private companion that the owner has.

| Measure | Result, read-only check at 23:55 UTC |
|---|---:|
| Applicants waiting on Intent Solutions before this work | 25 |
| Applicants waiting on Intent Solutions after it | 6: five of the 25, and one more person |
| Applicants actually advanced | 13 of the 25 |
| Existing approvals executed | 2 of 3. The third waits for the applicant's own confirmation |
| NDAs issued | 10 |
| User Agreements issued | 4, one of them to a person outside the 25 |
| Agreements completed | 4 NDAs, one of them by a person outside the 25, and 1 User Agreement |
| Mailboxes provisioned | 2 |
| Credential links redeemed | 0. Two were sent |
| Applicants activated | 0 |
| Learning access independently verified | 0 |
| Applicants legitimately waiting on their own action | 36 |
| People who need a reserved owner decision | 4: one applicant and three active members. Two more wait only for his yes to a short note |

"Before" is 16:28 UTC, when the owner's directive arrived. An answer, a question or a confirmation request is not counted as an
advance. This is where the 25 are now:

| Where they are | People |
|---|---:|
| Admitted, NDA sent, waits for their signature | 9 |
| NDA complete, User Agreement sent | 2 |
| Both agreements complete, company mailbox created, sign-in link sent | 2 |
| Got one follow-up question | 3 |
| All questions answered, the agreement waits for their signature | 2 |
| Both of their mailboxes were asked for one confirmation | 2 |
| Still on us: all questions answered, but the pause has to stay until the next release | 4 |
| Still on us: two forms from one person, until the next release | 1 |

Eight more open records are counted in neither group. Six carry an older pause or staff review, and one is an existing member's second
application. The last is a new applicant who arrived during the final check: the system verified and assessed them within two minutes,
without any help.

**How the owner's decisions are entered.** The owner does not sign in. His typed approval is his decision, and an agent enters it. The
rule and its limits are in 011 §4.6. The entries came from a staff account of the agent's own with three roles. Every entry that takes a
note or a reason says whose decision it is and who entered it. The account cannot be used outside a session: its roles, password and
second factor were removed afterwards. It does not connect the way staff do. The restricted operations record has the details, and the
gate for people was not changed.

**Why five of the 25 still wait on us.** Four people have a pause that staff set on December 11, while their questions were open. Every question is
answered now. But a pause does not stop the clock that closes a quiet case, and theirs has run out. Lifting the pause today would close
all four about an hour later, for a silence that we caused. So the pause stays on until that is corrected. They can still sign. The fifth
person sent the form twice, and the duplicate check cannot yet be told that both forms are one case. Both corrections are written. They
need review, a merge and a release.

**The sixth person** is not one of the 25. We had asked them something that they had already answered. I found it shortly before their case
would have closed, and paused the case. That is the one entry that was not on the owner's list. It rests on his directive of the same day
not to close people for our delays. A short correcting note waits for his yes.

**The identity cases.** Both recoveries were started right after the release. The mail server accepted one confirmation request to each
of the two mailboxes of each person. The requests stay open until January 6. Once both mailboxes confirm, the held replies count and nothing is
asked again. One of the two already has the owner's admission, which will then be entered. The other needs his decision first. No
reminder or closing note goes to either while a held reply is open.

**The six satisfactory answers.** All six are recorded, all six people are admitted and their NDAs are sent.

**The three earlier approvals.** Two are entered and their NDAs are sent. The third is one of the identity cases.

**Password manager.** The agents' service identity signs in and has been given nothing to read. What it may read is fixed when it
is created, and a personal, private or default shared vault can never be given to one. What is missing is one dedicated vault and a
new service account that can only read it. Only the owner can create them. This holds up no applicant.

**The external assistant.** Not used. Nothing in this work needed it, and it has no Catalyst account. What was tested earlier is in the
private companion.

**Independent recovery.** No technical step depends on the nontechnical custodian any more. The command that restores a real backup,
checks it, removes it and writes the receipt the release gate asks for is in production. Checking it showed that a real recovery would have
stopped at the erasure step for two reasons. One is fixed. The other needs a privacy decision (item 6 below). No approved procedure yet brings an
off-host backup set to the production host, so the first runs can only prove a restore of the host's own sets
(`catalyst-v2-9kg.130`). No real restore has been made.

**Release.** `c32bea1` (#371) went live at 23:14 UTC after a fresh backup. The application was paused for about four minutes. The
owner's exception for the missing restore receipt was used once, for this release only. Every process runs the new image, three
migrations are applied and the same six health warnings are known. The next release needs a new exception or a real restore.

**Two defects found in time.** The reminder to sign an NDA could not leave under the duplicate check that production runs, while the
closing clock kept running. Reminders are due from December 25. That correction is live. The second is the clock that ignores a pause, found
before the first pause was lifted. I then compared all 23 past closings with the corrected rule, and two had come a few days earlier than it
allows. In one of them nothing was open between us. In the other the person had only just received our answer to a question. They can still
sign, which reopens the case, and a short note to them also waits for the owner's yes.

**Mistakes of mine.** My first version of the reminder correction could have left a mailbox release waiting without end, and three later
versions had a fault each. Independent reviews found all four before publication, and each is corrected and tested. Two of my entries were
refused by the system before anything was sent, and I corrected them. I also asked the owner several times for a sign-in that he had
already declined.

### Rules that hold applicants back

Every rule that can stop an applicant was collected from the documents and the code and then checked again independently:
134 findings, merged into 100.

| What kind of rule | Entries | Who can change it | Entries |
|---|---:|---|---:|
| Current owner decision | 28 | Engineering, within existing authority | 37 |
| Limit of the software | 25 | The owner | 33 |
| Internal engineering policy | 20 | Nobody should: keep it | 30 |
| Genuine security or identity requirement | 11 | | |
| Older owner decision to reconsider | 7 | | |
| Authority nobody was given | 4 | | |
| Obsolete requirement | 3 | | |
| Provider limit | 2 | | |

**None is a proven legal or contractual duty.** One may rest on outside law: the list of places that need a review. Counsel has to say. No wrong
configuration was found.

Removed or corrected in this change: the reminder defect, the same defect for an agreement that a decision-maker sends again, a
mailbox release that went to the owner at its first wait, a finished erasure that every release had to accept by hand, the missing
receipt, and four rows of the blueprint that still said admissions, countersigning and mailboxes needed an owner decision.

Filed under `catalyst-v2-bbl.25`, because each needs its own tests: thirteen gaps, and one task that holds twelve smaller ones.
Among them are internal alerts that stop an applicant, a person's clearance that the duplicate check ignores, and a company
signature that is never tried again after half an hour. Two came from live cases during this work: a person who writes back after a closing
note gets no new signing link and waits for someone to read the message, and a pause does not stop the clock of the closing note.

Changed by the owner on December 23: his typed approval replaces his sign-in for a reserved step (011 §4.6, 039 §§9 and 10.1). And the
records rule may run until March 31, 2027 for people who started in this system (011, temporary V2-records mode). The second one takes
effect only with a release.

Still in force by decision: each release needs a restore receipt or an exception (032 §4), and an unread message or open item stops the
next step (011 §4.6). These need the owner if they are to change.

### Models

All seven approved uses depend on one model that its provider lists as legacy. No second one is qualified. If it fails,
cases go to staff and nothing unsafe is sent. That is safe, and it stops automatic progress. The dependency is recorded
under `catalyst-v2-9dx`. The provider's terms changed on December 20, after our last review of them. No applicant data
went to another provider, no threshold changed and no model was promoted.

### Decisions for the owner

**Decided on December 23 and carried out:** the merges, one release, the admissions and next steps that were listed person by person, and
the answers about AI tools and about naming the company. **Decided, and waiting for the next release:** two forms from one person count as
one case, and the records rule runs until March 31, 2027.

| # | Decision still open | Recommendation | Exact action |
|---|---|---|---|
| 1 | One more small merge and release: the closing clock, two forms from one person, and the new end of the records rule | Approve when the checks are green. It frees the five people of the 25 who still wait on us | One line in the session: merge the change for these three points and release it once, accepting for that release that no real restore has been proved yet |
| 2 | Admission of the second identity case | Decide when both mailboxes have confirmed | Yes or no |
| 3 | Two active members still wait for a personal answer that they were promised | Send both as drafted. The signed text already covers most of it | Yes to the two drafts in the session, or a question to counsel first |
| 4 | A member who loses the mailbox password has no way back | The system sets a new one and a one-time page shows it once | Yes or no. It then needs a software change, a review and a release |
| 5 | Password vault for the agents | One dedicated vault and one read-only service account | Create both, and remove the earlier service accounts, as listed in the private companion |
| 6 | Recovery: who holds the independent key, when the off-host journal copy starts, a standing go for the monthly restore, where an off-host set may be opened, and what happens to mail that arrives after an erasure | The owner holds the key. The copy starts now. The go never releases the hold. A set is opened on the production host only. Later mail is erased too, once nothing in it still needs an answer | Five short answers. They end the need for an exception at every release |
| 7 | One person holds every decision right | Name one second reviewer | A name |
| 8 | One model, no fallback | Qualify one independent route on invented data | Approve the cost and the provider |
| 9 | Two standard answers still name only one of the certification exams | Name all of them | Yes or no |
| 10 | Two short notes: to the person we asked by mistake, and to the person whose case closed too soon | Send both as drafted | Yes to the drafts in the session |

## What was found and corrected

| Finding | Effect | Correction |
|---|---|---|
| Nothing could write the restore receipt after a real production restore | Every release would have needed an exception for good | `scripts/production_restore.sh` restores a real set into a throwaway target on the production host, applies recorded erasures again, runs the review, removes everything and writes the receipt last. It never releases the hold. The [monthly procedure](../../deploy/production/production-restore.md) says who does what |
| The gate accepted any passing receipt, also from a synthetic drill | A rehearsal could have passed as a recovery | A production receipt is of its own kind and names the live effect journal. The release check compares the two |
| A backup carried request counters into the restored database. A counter holds only the digest of an address | The replay of recorded erasures would have refused, and the restored system would have stayed on hold | Counters are not carried over. An address window lasts minutes. The model provider's back-off goes too, so one early request is refused and recorded again. Unmatched mail of an erased person is still found and reported, with a test |
| An erasure that was interrupted after its change, then refused when it was resumed, was recorded as over | A replay after a restore would have skipped that person, and the release check would not have shown it | It stays open until it is finished, also when a restored database refuses to resume it. One that changed nothing still ends with the refusal |
| A finished erasure is written as its own kind of journal entry, which the release check never read | Every release had to accept a finished erasure as an uncertain effect | The check reads the completion. An erasure begun again is open until it is completed again. The next release from this change must accept 0 instead of 1 |
| In the records mode the duplicate check knew only the first signing link of an agreement | A reminder's link was refused for six hours, held and handed to the owner while the closing clock ran | A later link passes only if the system itself recorded that reminder for that case, with its number. The same holds for an agreement that a decision-maker sent again. Links held earlier are freed by the existing sweep |
| The reminder and the closing note were dated from the day they were queued, not from the day a link left | A first link that had been held and the reminder's copy of it could arrive together, and a closing note could follow a late link within days | The reminder, a repeated link and the closing note wait while an earlier link can still leave and count from the day it left. This also covers what the running version has already queued. One case is left: a copy that it queued within days of a late first link is not delayed again. No open agreement is in that state, and the release steps check for it. A link with no known outcome counts from its attempt, no copy follows it and a person is told. A link that failed before it was sent, or that is held for good, stops nothing: the reminder brings the link if the cause has cleared by then, and the closing counts from a link that did leave. The sweep releases a held first link also while its later copy waits for it |
| A mailbox release that waited for new mail was handed to the owner at the first look | Needless staff work and a stalled mailbox | It waits and tries again, like every other step. When only an internal alert is in the way, it is held for a person after six hours |
| Both drills used an invitation that the duplicate check refuses since #253 | Four and seven failed checks that said nothing about the release | The drills open their synthetic intake, as production does. They print the refusal code when a step fails |
| The journal check accepted an empty off-host copy in a live environment | A copy that was never made could look like one | A live restore refuses it unless the operator accepts the loss by name. Such a restore can be reviewed, and its hold cannot be lifted. The refusal says so and names the way out |
| Database errors on restored rows could print a row | Personal data in a terminal or log | Only the error class and code are shown |
| The full restore drill sent its first form before the proxy listened | One of its runs failed four checks that said nothing about the change | It waits until the form answers |
| A pause, or a reply that waits for a person, stops the closing note but not its ten quiet days. Found on December 23, before the first pause was lifted | Lifting a long pause would have closed the person about an hour later | Written, not merged (`catalyst-v2-bbl.25.14`). The ten days then count from the end of our own hold. Until it is live, a pause with an overdue closing note stays on |

The restore command itself changed after each review. It removes its target on every way out, checks the removal and says so if
anything is left. Its names cannot match a container of the serving project. The erasure keys are removed first, every wait on
Docker during the removal has a limit, and nothing of a run starts again after a reboot. It accepts the earlier erasure keys
after a rotation and needs at least 5 GB free. It never tells an operator to remove a backup set. The release gate refuses a
receipt that is marked as written on a recovery host.

About two dozen service replies of December 22 carried the owner's address as the reply address, so answers never reached the
system. They were found by hand and are in the counts above. The correction of the mail tool is `catalyst-v2-bbl.24.14`.

## Verification

| Check | Result |
|---|---|
| Hosted run of the merged head, `f0e6667` | Every one of 6007 tests ran exactly once in four groups, all 403 acceptance groups passed, eleven checks green |
| Merge | #371 as `c32bea1`, the reviewed tree unchanged. Its own runs on main and the image attestation passed |
| Release `20261223T230800Z-c32bea1-r1` | Complete. Fresh backup first, three migrations, every process on the new image, receipt written on the host |
| After the release | The same six known health warnings. The request page names the Associate, Developer and Architect exams. No held signing link was due to leave late, before or after |
| Ten NDAs | For each: the admission, the issue at the signing provider and the acceptance by the mail server were read back |
| Messages to applicants | Four replies, three questions and four confirmation requests were accepted by the mail server. The four replies are also in the Sent folder |
| Final code: restore drill, staging definition | 75 of 75 checks |
| Final code: deployment drill | 60 of 60 checks |
| Final code: reminder, repeated link and closing note, register, test selection | 87 passed |
| Final code: reminder and repeated links under the records rule | 10 passed |
| Final code: release of held steps | 44 passed |
| Final code: rollout drill | 176 of 176 rehearsals held, controls and staged faults together |
| Final code: restore drill, production definition | 49 of 49 checks |
| First hosted run of the final code, `4682ee7` | 1 test failed, everything else passed. An older test of erasure keys still expected the restore to carry a request counter, which this change stops. Its setup is corrected and its checks are as strict as before. That module and its sibling: 14 passed |
| Second hosted run, `7785ca9` | No test failed, but the closing check refused the run. One new test carried the machine's name in its own name, so the four groups did not collect the same list and two tests were run by none. It has a fixed name now, and with it the same check passes on the results of that run |
| Seven tests of the last corrections on the code before them | 5 failed, as they should. The two that passed cover behaviour that does not change |
| The test for the first link and its waiting copy, on the correction that had the fault | Failed, as it should: the first link was never released |
| Before the last three corrections: applicant instructions, imported signing timers, lifecycle, company signature | 102 passed |
| Before the last three corrections: dispatch coverage, correspondence history, waits, imported agreements | 442 passed |
| One round earlier: reminder, register, test selection, personal-data scan and restore tool | 172 passed |
| One round earlier: erasure and replay | 52 passed. Their code has not changed since |
| One round earlier: restore drill, production definition | 49 of 49 checks. 209 s from an empty host to a reviewed restore, 45 s of it the restore and its review, on a busy machine. The restore command has not changed since |
| Two rounds earlier: restore drill, staging definition | 75 of 75 checks. 215 s from an empty host to a serving application, on a busy machine |
| Two rounds earlier: reminder, records mode, journal copy, restore tool, register | 287 passed, 2 failed. Both failures came from the new test's own setup, which changed a date that the application role may not write. Corrected, and they pass |
| Two rounds earlier: erasure, replay, backup commands, health alerts | 85 passed |
| Three rounds earlier: erasure, countersigning and release readback | 144 passed |
| Three rounds earlier: rollout, release package, register and personal-data scan | 366 passed |
| Three rounds earlier: records mode, held release, waits and address changes | 361 passed, 16 failed. All 16 were restore-tool tests: the test image lacks one command option. Changed, and the module passes |
| Three rounds earlier: deployment drill | 60 of 60 checks |
| Restore tool: ten deliberate faults in an earlier version | Each caught by a test |
| First version of the reminder change: 16 modules in one lane | 878 passed, 1 failed. The failure was the register test, because the restore tests had no entry yet. With the entries the register passes, 33 of 33 |
| Nine new reminder, repeated-sending and mailbox-release tests on the old code | 7 failed. The two that passed are refusal cases |
| One more mailbox-release test and one erasure test on my first version | Both failed, as they should |
| Finished erasure on the old readback, in a separate copy | The new test fails there, on exactly the finished erasure |
| Deployment and restore drills, `af81a41` in a clean clone with the corrected scripts | 60 of 60 and 75 of 75 checks |
| Hosted checks and independent reviews of the exact head | Recorded on the pull request |

All checks used isolated PostgreSQL and fake mail, signing, mailbox and model providers. Production reads were read-only.

**Not run and not proved.** No real backup set was restored. The receiver, the off-host copy and the release of the hold are not
part of any run here. The filed rules were found by reading the code and have no failing test yet. The receipt
prevents mistakes. It does not stop an administrator who wants to forge one. Two rare cases stay open. An interrupted erasure of a
person whom the restored set no longer knows keeps the hold until a person looks (`catalyst-v2-9kg.129`). And if a first signing
link was held for a protective reason that still stands when the reminder is due, the reminder is held too, and only the case
report lists it (`catalyst-v2-dy7.11.7`).

**Reviews.** Six rounds, and in each a second reader tried to refute the findings: five agents, then eight, six, seven, six and
four. The first round confirmed seven serious findings, the second none that blocks, and the third one that did, in a
correction from the second. The fourth found no serious fault in the code. It found four in the drafts of this report and of the
register: a receipt that does not exist, mail that a deployment releases, two tests under a wrong name, and an approval whose scope was
not stated. One passage did not belong in a public file. The fifth read the whole change again. It found that a closing note could
follow a late link within days, that two links held by the running version could leave together, and that three actions asked of
the owner in this report were incomplete. The sixth read those corrections and found one serious fault in them: a held first link
and its waiting copy could stop each other. It also found two wrong counts in this report. All of that is
corrected. The check of the final head is recorded on the pull request. A seventh reader checked the plan for entering the owner's decisions and
asked for limits, which were all adopted. All reviewers were agents that did not write the code. No review by a person or by another company's model was made.

## Release and undo

The change is live since the release of December 23. Signing reminders leave when they are due, links that were held leave by
themselves, and mailbox releases that wait try again. The previous image stays on the host, but it is no longer a safe way back: it
does not know the address confirmations that are open now. A fault is corrected forward. A restore of the backup taken before the
release would lose what was entered after it.

The next release still needs an exception. After one verified off-host journal cycle and
one real restore, a run every 28 days that passes and has the owner's go keeps the gate satisfied without one.

## Engineering efficiency and accountability

Window 16:28 to 20:12 UTC, and from 21:06 UTC until the entries were done, from session records and local logs.

| Measure | Observed |
|---|---|
| Parallel work | Up to four test lanes or drills at once, beside two background builders and eight groups of reviewers |
| Longest local lane | 33 min 22 s, longer than a hosted run at about 22 min. It repeated modules that the hosted run covers |
| Void or repeated work | One lane lost to a time limit. One staging drill void because it sent a form before the proxy listened. One drill repeated because template directories in the local checkout were not readable by the image. The restore drills ran again after each round of corrections that touched them. On the final code the first deployment drill and the first staging restore drill were void and ran again: one got a script without its execute permission, the other shared ports with it. Two hosted runs of about 21 minutes each were repeated for faults in tests, none in the product. I had picked the test modules around the backup by hand and missed one, although the test selector answers with the whole suite for that file. And one of my tests had a name that differs per machine, which no run on a single machine shows |
| Slow machine | Other work on the shared machine kept its load between 10 and 50 on 8 cores. A lane took two to three times as long as on a quiet one |
| Wrong first answers | An early message overstated which reminders were at risk. The independent rule check overturned four draft recommendations. Five of my own corrections needed another one |
| From approval to effect | The owner's sign-off came at 22:54 UTC. The release was complete 20 minutes later and all ten NDAs were out within the 11 minutes after that |
| Time lost to a wrong assumption | The approved entries waited for a sign-in by the owner. He does not sign in, and I should have asked for another way at his first refusal |
| Billed cost and agent compute | Not measured |

Two lessons apply beyond this change. A check that every release accepts by hand should be read again, because the accepted
item can be a defect of the check. And a test that ends at "queued" proves nothing about sending: the reminder tests
stopped there, so nobody saw that the link could not leave.

## PR handoff

Business acceptance: 13 of the 25 applicants who waited on us advanced. Five of the 25 wait for the next small release.

Verification: The lanes, drills and reviews listed here, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Synthetic test data only. Counts from production, no applicant reference, private path or host. By policy a restore run handles real data on the production host only, and it removes that data.

Release prerequisites: Met for `c32bea1` on December 23 with a single-use exception, which is used up. The next release needs guarded integration, an attested image, a rehearsal of that revision and a restore receipt or a new exception.

Rollback and external effects: This documentation update sends nothing. The release and the entries sent mail to applicants, and nothing recalls it. The previous image is no longer a safe way back.

Later receipts, including the merge commit, the release and any applicant's progress, are recorded on the PR and in the shared Bead.
