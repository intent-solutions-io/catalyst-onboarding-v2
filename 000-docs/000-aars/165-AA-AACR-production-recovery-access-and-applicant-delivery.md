# Production recovery, administrative access and applicant delivery

December 23, 2026 UTC • catalyst-v2-9kg.78.9 • [prior evidence](164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md)

## Owner report

**Operational acceptance failed: none of the applicants who wait on us advanced.** The engineering described here is a candidate. It is not
merged and not deployed. Names, case numbers and correspondence are in a private companion that the owner has.

| Measure | Result, read-only check at 21:39 UTC |
|---|---:|
| Applicants waiting on Intent Solutions before this work | 25 |
| Applicants waiting on Intent Solutions after it | 24 |
| Applicants actually advanced | 0 of the 24. One other person, by the running system |
| Existing approvals executed | 0 of 3 |
| NDAs issued | 0 |
| User Agreements issued | 1, to that other person |
| Agreements completed | 1 NDA, by that other person |
| Mailboxes provisioned | 0 |
| Credential links redeemed | 0 |
| Applicants activated | 0 |
| Learning access independently verified | 0 |
| Applicants legitimately waiting on their own action | 18 |
| People who need a reserved owner decision | 6 |

"Before" is 16:28 UTC, when the owner's directive arrived: the 24 of report 163 and one new applicant with questions
about the NDA. The number fell by one because one person got an answer to a signing question. A person who came back after a
closing note was answered the same day and has the next step. An answer is not an advance.
Seven more open records are counted in neither group: six carry an older pause or staff review, and one is an existing member's
second application, which a person has to settle and nobody waits for. The running automation also took an ordinary application
from the form to an active account the same day, with no staff step. That was before this work and is not in the table. During the
work one person who was not waiting on us signed the NDA. The running system added the company signature and sent the User
Agreement by itself. That is normal operation and not a result of this work.

**Why none of the 24 advanced.** Each of the 24 waits for at least one of three things: a release, the owner's first staff sign-in, or a
short answer from the owner. No agent may give any of them.

| Still missing | People |
|---|---:|
| The release and the sign-in | 14 |
| Only the sign-in, checked on the running version | 3 |
| Probably only the sign-in, not checked | 3 |
| A short answer from the owner | 4 |

One of the last four also needs a small change to the duplicate check and a release (decision 12). The six people who need a
reserved decision are those four and two active members (decisions 3 and 5).

**The identity cases.** Unchanged since report 163. After the release an owner command asks both mailboxes of such an applicant
for one confirmation. Then a signed-in person settles the held reply and records the decision, and the NDA follows without a
person. The running version does not have that command. Nothing that was answered will be asked again, and no reminder or
closing step runs while a person here owes the next step.

**The six satisfactory answers.** All six stand and none is recorded yet. After the release three need one confirmation
each, two need one small step first and one needs the decision form.

**The three earlier approvals.** Two need only the owner's sign-in. They could move today on the running version. The third
is one of the identity cases.

**Password manager.** The agents' service identity signs in and has been given nothing to read. What it may read is fixed when it
is created, and a personal, private or default shared vault can never be given to one. What is missing is one dedicated vault and a
new service account that can only read it. Only the owner can create them. This holds up no applicant.

**The external assistant.** It can keep a checklist and track dates. It cannot work unattended, send results by itself, hold a
recovery key or act in Catalyst. It has no Catalyst account and needs none today. A practice review with invented data was
requested at 18:12 UTC and had no answer at the time of the check. The owner has since decided to use it only when it is needed.
Nothing in this work needs it. What was tested is in the private companion.

**Independent recovery.** No technical step depends on the nontechnical custodian any more. The tasks and the draft request
that did are changed. This change adds the missing part: a command that restores a real backup, checks it, removes it and
writes the receipt the release gate asks for. Checking it showed that a real recovery would have stopped at the erasure
step for two reasons. One is fixed here. The other needs a privacy decision (item 7 below). No approved procedure yet brings an
off-host backup set to the production host, so the first runs can only prove a restore of the host's own sets
(`catalyst-v2-9kg.130`). No real restore has been made.

**Release.** None was made. The candidate `af81a41` was built, attested, loaded and rehearsed by 08:22 UTC. The two rehearsals that
had failed pass with corrected drill scripts, 60 of 60 and 75 of 75 checks. A release needs the owner's approval, and that approval
has to accept, for one use, that no real restore has been proved yet. The window prepared for it ended at 20:30 UTC without one.
The next candidate should carry this change too. Production still serves `a46a45b` and is healthy.

**A defect found in time.** The reminder to sign an NDA cannot leave under the duplicate check that production runs, while the
closing clock keeps running. Reminders are due from December 25. It is fixed here. Links held before the fix is
live go out by themselves afterwards, and the closing date then counts from the day the link left. The change has to be live
before 00:00 UTC on January 8, 2027. From then on the running version closes people who never got the reminder.

**Four mistakes of mine, caught before publication.** My first version of that fix could have left a mailbox release waiting
without end. My first answer to a signing link that leaves late stopped only one of the two ways in which a person could get two
copies at once. My second answer could have waited without end for a link that never leaves. In my third, a waiting reminder
could have stopped the release of the very link it waited for, so that neither left. Nobody would have heard of the first and the
third, and nobody could have cleared the fourth. Independent reviews found all four. Each is corrected and tested.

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

Filed under `catalyst-v2-bbl.25`, because each needs its own tests: twelve gaps, and one task that holds twelve smaller ones.
Among them are internal alerts that stop an applicant, a person's clearance that the duplicate check ignores, and a company
signature that is never tried again after half an hour. The newest came from a live case during this work: a person who writes back
after a closing note gets no new signing link and waits for someone to read the message.

Still in force by decision: a person signs in for every reserved step (011 §4.6, 039 §10), each release needs a restore receipt or
an exception (032 §4), an unread message or open item stops the next step (011 §4.6), and the records rule ends on
January 15, 2027 (011 §4.6). These need the owner if they are to change.

### Models

All seven approved uses depend on one model that its provider lists as legacy. No second one is qualified. If it fails,
cases go to staff and nothing unsafe is sent. That is safe, and it stops automatic progress. The dependency is recorded
under `catalyst-v2-9dx`. The provider's terms changed on December 20, after our last review of them. No applicant data
went to another provider, no threshold changed and no model was promoted.

### Decisions for the owner

| # | Decision | Recommendation | Exact action |
|---|---|---|---|
| 1 | One release | Approve one release of main after this change is merged. It replaces `af81a41`, whose window has passed | One line in the session: one release of the main commit that contains this change, accepting for one use that no real restore has been proved yet and that the system shows six known health warnings. The warnings are listed before the line is given |
| 2 | First staff sign-in | Today. On the running version it already lets two approvals and one follow-up question move | Before the release: two commands on the server, in the owner's own terminal, a sign-in over the private network, then three staff forms. After it: about five minutes on the phone, once the operator has switched browser access on |
| 3 | Programme questions that wait for an answer: the use of AI tools, naming the company on a CV, reuse of an answer already given, how the company benefits | Yes to all, as drafted | Reply to the drafts in the session. One of the people concerned also needs the sign-in |
| 4 | The records rule ends on January 15. The decision is due today | One dated extension for people who started in this system. Imported cases keep the full check | One sentence with a date. The end is also fixed in the code, so a change and a release must follow before January 15. Without them the same steps are held again |
| 5 | A member who loses the mailbox password has no way back | The system sets a new one and a one-time page shows it once | Confirm who sets it, and that the records mode may clear it. It then needs a software change, a review and a release |
| 6 | Password vault for the agents | One dedicated vault and one read-only service account | Create both and delete the earlier service accounts, as listed in the private companion. Never paste the token in a chat |
| 7 | Recovery: who holds the independent key, when the off-host journal copy starts, a standing go for the monthly restore, where an off-host set may be opened, and what happens to mail that arrives after an erasure | The owner holds the key. The copy starts now. The go never releases the hold. A set is opened on the production host only. Later mail is erased too, once nothing in it still needs an answer | Five short answers |
| 8 | Recording a written approval | Let the operator record it with the owner named as the one who decided, after the same checks | One sentence |
| 9 | One person holds every decision right | Name one second reviewer | A name |
| 10 | One model, no fallback | Qualify one independent route on invented data | Approve the cost and the provider |
| 11 | This change | Merge after review and green checks | Nothing more. The owner approved the merges on December 23 |
| 12 | A second application form from the same person | Count it as a new version of the same case | Yes or no. A yes alone moves nobody: the duplicate check needs a small change, a review and a release, and then the sign-in |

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
corrected. The check of the final head is recorded on the pull request. All reviewers were agents that did not write the code. No review by a person or by another company's model was made.

## Release and undo

This change has no migration, and merging it sends nothing. It takes effect only with a later release. After that release signing
reminders leave when they are due, links that were held leave by themselves, and mailbox releases that wait try again. The undo is
the previous image. It recalls nothing that was sent. Reminders would then be held again, and the release check would again count a
finished erasure as uncertain.

The first release that carries the restore command still needs an exception. After one verified off-host journal cycle and
one real restore, a run every 28 days that passes and has the owner's go keeps the gate satisfied without one.

## Engineering efficiency and accountability

Window 16:28 to 20:12 UTC, and from 21:06 UTC to publish, from session records and local logs.

| Measure | Observed |
|---|---|
| Parallel work | Up to four test lanes or drills at once, beside two background builders and eight groups of reviewers |
| Longest local lane | 33 min 22 s, longer than a hosted run at about 22 min. It repeated modules that the hosted run covers |
| Void or repeated work | One lane lost to a time limit. One staging drill void because it sent a form before the proxy listened. One drill repeated because template directories in the local checkout were not readable by the image. The restore drills ran again after each round of corrections that touched them. Two hosted runs of about 21 minutes each were repeated for faults in tests, none in the product. I had picked the test modules around the backup by hand and missed one, although the test selector answers with the whole suite for that file. And one of my tests had a name that differs per machine, which no run on a single machine shows |
| Slow machine | Other work on the shared machine kept its load between 10 and 50 on 8 cores. A lane took two to three times as long as on a quiet one |
| Wrong first answers | An early message overstated which reminders were at risk. The independent rule check overturned four draft recommendations. Five of my own corrections needed another one |
| Billed cost and agent compute | Not measured |

Two lessons apply beyond this change. A check that every release accepts by hand should be read again, because the accepted
item can be a defect of the check. And a test that ends at "queued" proves nothing about sending: the reminder tests
stopped there, so nobody saw that the link could not leave.

## PR handoff

Business acceptance: None of the 24 applicants who wait on us advanced. This change removes a reminder defect that reaches applicants from December 25 and builds the way out of repeated release exceptions.

Verification: The lanes, drills and reviews listed here, and the hosted checks of the exact head, recorded on the PR.

Migration: None.

Privacy: Synthetic test data only. Counts from production, no applicant reference, private path or host. By policy a restore run handles real data on the production host only, and it removes that data.

Release prerequisites: Guarded integration, an attested image, a rehearsal of that revision, a restore receipt or a single-use owner exception, and the owner's acceptance of the health warnings listed for that release. The accepted number of uncertain effects changes from 1 to 0 and is read with the target image first.

Rollback and external effects: Merging sends nothing. After a deployment signing reminders leave when due, links that were held leave by themselves, and mailbox releases that wait try again. The previous image is a safe undo and recalls nothing that was sent.

Later receipts, including the merge commit, the release and any applicant's progress, are recorded on the PR and in the shared Bead.
