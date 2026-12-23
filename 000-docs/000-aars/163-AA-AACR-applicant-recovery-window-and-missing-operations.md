# Applicant recovery window and the missing operations behind it

December 23, 2026 UTC • catalyst-v2-bbl.24 • [prior evidence](162-AA-AACR-reply-continuation-qualification-and-release-readiness.md)

## Business outcome

**Operational acceptance failed at this candidate's commit: no original applicant advanced.** Read-only production checks
at 06:36, 07:09 and 07:35 UTC found the same people waiting on the company as the December 22 baseline.

| Metric | Before | After | Verified change |
|---|---:|---:|---|
| Applicants waiting on Intent Solutions | 24 | 24 | None |
| Applicants advanced | 0 | 0 | None |
| Existing approvals executed | 0 of 3 | 0 of 3 | None |
| NDAs issued | 0 | 0 | None |
| User Agreements issued | 0 | 0 | None |
| Agreements completed | 0 | 0 | None |
| Mailboxes provisioned | 0 | 0 | None |
| Credentials redeemed | 0 | 0 | None |
| Applicants activated | 0 | 0 | None |
| Learning access independently verified | 0 | 0 | None |
| Applicants legitimately waiting on their own action | 15 | 15 | None |
| Applicants requiring reserved owner decisions | 2 | 2 | None |

The 15 have an open question or an unsigned agreement and nothing unanswered on our side. For eight of them the last
reminder has passed. The two reserved decisions are the twice-submitted case and one question about agreement terms. Six
more open cases carry an older pause or staff review: three people declined their agreement, one withdrew by another
route, one agreement is handled by hand and one question set predates this system. Earlier baselines did not count those
six. They need a person too.

**Cause.** Every one of the 24 waits for a person signed in to the staff site, or for software that production does not run.
The release that lets the owner sign in from a phone is merged and rehearsed. It is not deployed, because the release
gate asks for a fresh restore receipt or a single-use exception from the owner, and neither existed at this commit.

**What was removed.** Following each case to its next automatic step exposed four software gaps that the first sign-in
would have met next, and independent review exposed a fifth. This change closes them, so one release and one sign-in can
move most of the queue.

## Gaps found and closed

| Gap | Who it stopped | Correction |
|---|---|---|
| An applicant answered from a second address, and the first mailbox could receive mail but not send it. The only confirmation path would have replaced the contact address. | Two identity cases, one with an approved admission | `correspondence_retain_address` asks both mailboxes to confirm and keeps the verified address. A person then reviews the held reply. |
| The live assessment version refuses to reread a confirmed answer and makes no model request. The one-confirmation admission page took that refusal, which its own instruction caused, for a new concern and held the decision. | Cases with confirmed answers | For this named refusal only, the signed-in person's recorded decision stands. Any other failed run still needs a new review. |
| The same refusal left an alert open after the decision. The mailbox step stops on any open alert, so each person would have stalled again after signing both agreements. | The same cases, weeks later | Recording the human-only decision settles the alert it answers. A failed run's own alert stays open. |
| The mail provider delivered one email twice. The second copy could only be acknowledged, which closed the alert and left the copy holding the case with no way to clear it. | One member with both agreements signed and stored | A person who compared the originals can settle the copy as a second delivery. The server refuses unless everything stored is equal, and the acknowledgement that stranded the case is gone. |
| An approved admission can be interrupted by a new email or a late worker. That opened an alert no screen could close, so a later admission on the ordinary form would still have been held. | None yet. Any of the prepared one-confirmation cases could have met it | A person's decision on the case settles the alert, and an instruction that reaches the worker after a final decision no longer opens one. |

The fourth gap was checked against the two originals in the role mailbox. Both stored digests matched, the bodies were
identical byte for byte, and only delivery-route headers differed. After that copy and the case's three ordinary messages
are settled, no open message, alert, withdrawal, address change or pause remains on the case.

One case stays blocked by design. Its applicant submitted twice, and the duplicate-prevention guard has no way to record
that both submissions are the same admitted case. Changing that guard is the owner's decision, so nothing here touches it.

## Access determination

1. Browser activation is merged (#366) and not deployed.
2. The owner's staff account is active, holds the needed permissions and is ready for browser enrollment after the
   release.
3. The assistant has no Catalyst identity. Its mail reaches the role mailbox only when a person approves each send. A staff
   account for it today would expose every application to an outside provider and would count as a human reviewer.
4. Personal sign-in is needed to confirm reply outcomes, record a human-only admission, settle identity questions and
   dismiss held mail. The code refuses the agent for each of these.
5. After a decision is recorded, the worker issues the NDA and User Agreement, countersigns system-issued agreements,
   creates the mailbox and sends the one-time credential link without a person.

The company password manager was tested with a service identity. It signed in and could see no vault. Granting one would
not have helped tonight: Catalyst needs the owner's own enrollment, which the release makes possible from a browser.

## Automation as running

| Step | Production setting | Effect |
|---|---|---|
| Correspondence | 2 | Bob answers within approved policy |
| Routine advance | 2 | Bob records routine admissions and follow-up questions |
| Reply interpretation | 1 | Advisory. A person confirms every outcome |
| Assessment | 1 | Live for the approved pack |
| Agreement countersignature | Automatic | System-issued agreements only |
| Mailbox release | Automatic | Stops on any open message or alert |

Level 2 for reply interpretation is not ready. Report 162 lists the missing evidence under 039 section 12, and none was
manufactured here. Assessment pack v6 would not have released anyone: at reply level 1 a person confirms each outcome
with either pack. It stays a separate decision that needs two permanent journey tests, a reviewed evaluation set and
the owner's model-use approvals. The approved model is listed as legacy by its provider, and no fallback is qualified.

## Restore evidence

The gate accepts a passing drill receipt no older than 35 days. None exists, and nothing in this change creates one. An
honest receipt needs an independent custodian who holds a separate recovery key, a drill script that restores real data
on the host, and a repeat inside 35 days. Until then each release needs its own exception. The proposed end to the recurring
exception is to enroll that custodian and schedule the drill, under beads 9kg.78.4, 9kg.78.6, 9kg.127 and bgl.18.14.

## Verification

| Check | Result |
|---|---|
| Address retention with 30 neighbouring modules, before the last grant edit | 1,606 passed in 57 min 47 s |
| Database, roles, release, rollback, register and address modules, after it | 230 passed in 21 min 13 s, then 60 source-role tests |
| Recorded admission and its staff forms, in three parallel lanes | 107 passed in under 4 min |
| Second delivery: inbound mail and register, then staff screens and item resolver, in two parallel lanes | 182 passed. In the second lane 77 passed and one new test failed because it lacked the agent fixture that production has. Corrected, it passed |
| Test selector, register and admission modules on the final tree, in three parallel lanes | The first run failed: a new test import made one package select the whole suite. The import was removed, then 55 passed |
| Restore rehearsal, drill and journal modules on this tree | Not run locally. A duplicate lane was stopped at 33 percent and is not a result. The hosted run covers them |
| Deployment drill | Not a result on the address commit: the local checkout holds a settings file the image user cannot read. Repeated from a clean clone of the third published commit, with its result on the pull request |
| Hosted run of the first published commit | Three of four shards passed, with the restore, drill and journal modules in them. One test of 1,474 failed in the fourth: a source-text rule that keeps signing vocabulary out of the decision module met that word in a comment. The comment is reworded |
| Corrections after review: recorded admission with register and selector, staff screens and item resolver, duplicate delivery, and the whole address module, in five parallel lanes | 183 passed in about 6 min |
| Other modules the corrections reach: address change; human-only, geographic and ordinary decisions; release notes, rollback and live safety; staff walkthrough and assessment rerun; every test that scans source text | 48, 86, 73, 68 and 146 passed in separate lanes |
| Last correction: an instruction that runs after a decision, and the duplicate check at the final step of an address change | 5 passed. Without the correction the two new tests fail on exactly those two points |
| Hosted checks and independent reviews of the final head | Recorded on the pull request |

Two independent reviewers examined the first address commit and found no blocker. Their findings on silent endings,
duplicate prevention and evidence binding are corrected in the second commit. Three then reviewed the combined commit.
Two approved it and one refused it, because the rollback note promised more than the previous image can do. The third
commit corrects that note, the fifth gap, the stranding acknowledgement and a duplicate-prevention gap. All three then
approved that head, and each saw that an instruction still waiting for the worker could open the same alert after the
decision. The last commit closes that order too and repeats the duplicate check at the final step of an address change.
The same tests also exercise the opposite case each time: another refusal code, another address owner, a changed body,
sender, date, thread, authentication result or attachment, a copy that was cut short and one that names several senders all
keep the case held.

All checks used isolated PostgreSQL and fake mail, signing and mailbox providers. Production reads were read-only.
One operational email went to the assistant, none to an applicant.

## Release and undo

The candidate adds three migrations. They create one table and its constraints, extend the erasure list and grant the
history reader three columns. No row is rewritten, and the release stops every serving process before it migrates. The undo
is the previous image and compose file, and it is safe only until the address command has been applied for anyone. After
that, repair forward: the previous image could offer an applicant an address move they already declined and would not count
a proved second address in duplicate prevention. Do not restore over newer workflow evidence to undo application code.

After release: enable browser access on web and worker, enroll the owner, publish the prepared admission proposals, run
the address command for the two identity cases, then verify each applicant's next step from the ledger and the provider.
The one-confirmation page serves only replies from the verified address, so both identity cases use the ordinary reply and
decision forms after their confirmation.

## Engineering efficiency and accountability

Window 06:26 to 07:55 UTC, from session records and the local logs above.

| Measure | Observed |
|---|---|
| Hosted runs | Three: the first published commit, the corrected head and the final head. The second was replaced before it finished, because reviewers found one more order of events |
| Longest local lane | 57 min 47 s in one serial process, longer than the whole four-part hosted run at about 22 min |
| Work in parallel lanes | 107 tests in under 4 min, later 183 in about 6 min |
| Duplicate or void work | One lane stopped at 33 percent. Two lanes selected almost nothing because of a quoting mistake and were run again |
| Billed cost and agent compute | Not measured |

The serial lane cost most of an hour and repeated modules the hosted run must cover anyway. A local lane expected to pass
ten minutes should be split into parallel parts or left to the hosted run.

The five gaps share one cause: tests stopped at the decision and did not follow the case to its next automatic step. The
new tests assert the next step. The permanent journeys under bbl.24.9 should do the same through activation.

## PR handoff

Business acceptance: Zero original cases advanced. This candidate removes the software stops behind a staff decision. Release, sign-in and each applicant's next step are separate acts.

Verification: The focused and affected-module runs above, the hosted checks and three independent reviews of the exact head, recorded on the PR.

Migration: Three additive migrations, correspondence 0033, erasure 0012 and workflow 0017. No row is rewritten and no same-number group is added.

Privacy: Synthetic test data only. The new table keeps one second address for each attempt, and erasure covers it in every state. No applicant reference, private path or host is published.

Release prerequisites: Guarded integration, an attested image, a rehearsal of that revision, and a restore receipt or a single-use owner exception for that exact release. Then browser access and enrollment.

Rollback and external effects: Merging and deploying send nothing. The previous image is a safe undo until the address command has been applied for anyone. After that, repair forward.

Later receipts, including the merge commit, the release and any applicant's progress, are recorded on the PR and in the shared Bead, because a candidate cannot contain them.
