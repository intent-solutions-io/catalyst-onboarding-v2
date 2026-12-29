# 191. Existing mailboxes are kept, and the historical holders are reconciled once

## Owner report

**Update, December 28, 22:39 UTC.** The owner approved the deployment and it is live and verified. The one-time run
followed the same evening. [Report 193](193-AA-AACR-release-live-and-holders-attached.md) has the result. The text
below is the report as written before the release.

**Result.** The defect that would have given an existing mailbox holder a second mailbox is fixed in the
code and independently reviewed. It is not released: a production release needs the owner's own approval for the exact
deployment, and that single decision is prepared. Until it is live nobody among the 81 holders moved to a new stage,
and no agreement went to an existing holder. The historical group is no longer a product feature. One temporary
command brings the verified people in once, from the private register, and is removed afterwards. Individual work
went on meanwhile: 18 uncertain holders were each asked to confirm, one applicant was admitted, one member set their
password, and one open case was protected from a second mailbox. During the session a new applicant also completed
onboarding without any step on our side.

| Measure | Start | End | Verified change |
|---|---:|---:|---|
| Company mailboxes | 219 | 220 | One new applicant completed onboarding; Catalyst created the mailbox in the ordinary way |
| Cases with an active member | 128 | 129 | The same new applicant |
| Mailboxes outside active membership | 81 | 81 | None closed, none attached yet |
| Of these: both agreements recorded | 6 | 6 | None |
| Of these: NDA missing, User Agreement signed | 23 | 23 | None; they will be asked for the NDA only |
| Of these: User Agreement missing, NDA signed | 4 | 4 | None |
| Of these: neither signed | 48 | 48 | None |
| Signed User Agreements not attached to a case | 27 | 27 | None; the one-time run credits them |
| Existing mailboxes associated with a verified case by this work | 0 | 0 | Built and tested; the run needs the release |
| People with more than one mailbox, confirmed pairs | 5 | 5 | None merged |
| Possible pairs still to settle | 11 | 11 | Covered by questions to the people concerned |
| Open cases protected from a second mailbox | 0 | 1 | The one exposed case was paused; no other case is exposed |
| Mailboxes suspended | 2 | 2 | None newly; no case met the approved conditions |
| People moved forward in the workflow | 0 | 3 | One admission; one member set their password; one new applicant completed onboarding with no company-side step |
| Holders waiting for the company | 41 | 43 | Two moved here from "waiting for the person": each is blocked by a defect this change fixes |
| Holders asked to confirm identity or participation | 28 | 28 | 18 of them have an individual request with a 14-day schedule |
| Holders waiting for their own step | 7 | 5 | See the row above |
| Individual requests inside their response window | 0 | 18 | Day 0 is December 28; day 14 is January 11 |
| Owner decisions open | 6 | 5 | Six applied; five new ones are listed below |

The start is December 28, 07:03 UTC and the end 13:17 UTC. These are overlapping measurements of the same
people; they must not be added together.

**What was done**

- **Second mailbox (catalyst-v2-bbl.25.30).** A case can carry a verified record of the person's existing mailbox. The
  release step then attaches the case to it and creates nothing: no mailbox, no password, no setup link, no welcome.
  The database refuses a second request or reservation for such a case. A signed agreement already on file is
  credited, so only the missing document is sent.
- **One-time reconciliation (catalyst-v2-bbl.23.2).** A temporary command records, confirms and starts the verified
  holders from a private work list. The list of 41 people was built twice, by the lead and by an independent agent
  with its own code, and agrees on every field. The command has not run in production.
- **Three unfinished imported cases (catalyst-v2-bbl.25.31).** The task began with one complete answer that could not
  be credited and now covers all three imported cases with the same cause. They can finish once the owner names them. The switch
  ships empty and changes nothing by itself. The old waiting-reply item can now be closed, with a reason.
- **Leaving (catalyst-v2-bbl.31, first gap).** When a case with a recorded existing mailbox ends, the provisioning
  screen asks whether access is removed or left. For a record nobody confirmed, only "left" can be recorded.
- **Activation after a reissued link (catalyst-v2-bbl.25.32).** A member whose expired link was replaced on the staff
  screen now becomes active after setting the password. Found today on one person; checked read-only against
  production: the corrected check accepts that one history and changes no other answer.
- **People.** 18 uncertain holders received one individual confirmation request each. One person was
  asked about forwarding. One applicant with complete answers was admitted through the existing
  screens. One member received a new setup link and set their password. One open case was paused so that signing
  cannot create a second mailbox.
- **Obsolete setup material** was removed or redacted. The details are private.

**What was not done**

- **No release.** The fix is not live. No holder was attached, no historical agreement was credited in production and
  the paused case was not resumed.
- **No agreement to an existing holder**, for the same reason.
- **No mailbox suspended.** Nobody met the approved conditions today; the 14-day schedule started on December 28.
- **No duplicate merged**, no forwarding path changed, and no person, mailbox, agreement or record deleted.
- **No letter to the group.** One explanatory letter for 35 holders is drafted and waits for the owner's decision under
  the distribution hold.
- **The daily comparison with the mail host** (catalyst-v2-bbl.30) is designed, not built. It follows the reconciliation.
- **MiniMax was not used.** The available harness gives the model a shell on the machine that holds the private
  register. No bounded task justified that.

**Engineering kept, simplified and avoided** (owner's supplemental direction of December 28)

| | What | Why |
|---|---|---|
| Kept, permanent | Release attaches a recorded existing mailbox and creates nothing | Any later verified person who already holds a mailbox; prevents a second mailbox and credential |
| Kept, permanent | Database refusal of a second request or reservation for such a case | Holds under retries, concurrent workers, restore and an earlier program version |
| Kept, permanent | The leaving decision for an attached mailbox on the existing provisioning screen | Offboarding: an attached mailbox is closed or deliberately left, with a record |
| Kept, permanent | One owner-run command for one case: record, confirm, clear, detach | A wrong attach, a record held after a restore, a later holder. Without it these have no exit |
| Kept, permanent | The old waiting-reply item can be acknowledged; a held lapse can be released | Reply processing: a case no longer stays stuck behind an item nobody can close |
| Simplified | The 81 holders are a one-time migration from the private work list | A finite group needs no standing process |
| Simplified | Admission of a verified holder is recorded as such, with no assessment | They are members already; nobody applies again |
| Avoided | A staff screen and queue for recording holders | Would have been a permanent workflow for a group that ends |
| Avoided | A two-person approval feature in the application | The second run is a recorded procedure with a second account |
| Avoided | Finishing the per-member seven-source adoption route for this group | Its sources ended with the first system; the reconciliation replaces it here |
| Avoided | A second membership list, table, queue or service | Catalyst stays the only record |
| Temporary | `catalyst_holder_reconcile`, its module and tests | Removed after the run (catalyst-v2-bbl.23.3) |

**People**

| What happened to actual people | Number |
|---|---:|
| Reconciled into Catalyst from the historical group | 0 (ready: 40 in the run, 1 handled individually) |
| Onboarded further | 3 (one admitted, one set their password, one new applicant onboarded by Catalyst alone) |
| Contacted individually | 20 (18 confirmation requests, one question on forwarding, one setup link) |
| Appropriately deactivated | 0 |
| Protected from a second mailbox | 1 |

Synthetic proof and production evidence are separate. The fix and the command are proven with invented people in
tests. Production evidence today is limited to what the table counts, plus two read-only checks: the activation fix
against the real history, and that the release itself frees no held step.

**Decisions and recommendations**

| Decision | Recommendation | Why it is yours |
|---|---|---|
| Release the reviewed change, with one single-use exception for the missing restore receipt | Approve | Every production release needs your approval for the exact deployment |
| Let the three named imported cases finish on Catalyst's own records until March 31, 2027 | Approve | It changes your rule of December 18 and 23 for those three; one of them is then closed with its closing note |
| One explanatory letter to 35 holders before their signing request | Approve | A repeated single send under the distribution hold; audience, exclusions and wording are in the private report |
| One access clean-up outside Catalyst (details in the private report) | Approve | It changes access for people |
| One provider access change (details in the private report) | Approve | A provider and secret change |

Stated as the plan, not asked: the reconciliation's two runs use two separate agent accounts with permissions for
that session only, under the owner's direction of December 28.

The private companion holds the named register, the work list, evidence and the exact wording of each decision.

## 1. Summary and business value

People who already hold a company mailbox can now finish their paperwork without receiving a second mailbox, a
second password or a second membership. The 81 historical holders stop being a standing problem: one verified run
brings in those who are confirmed, and the rest follow a dated schedule of individual requests. The company did not
build a permanent process for a group that ends.

## 2. Scope and results

**In scope.** The second-mailbox defect (catalyst-v2-bbl.25.30); the one-time reconciliation of the holders outside
active membership (catalyst-v2-bbl.23.2); the three unfinished imported cases (catalyst-v2-bbl.25.31); the first
leaving gap (catalyst-v2-bbl.31); activation after a staff reissue (catalyst-v2-bbl.25.32); individual follow-up under
the owner's response schedule; the reply, access and credential items of the directive.

**Out of scope.** Twenty, the daily comparison with the mail host (designed, catalyst-v2-bbl.30), the recovery work
deferred to January 15, and any permanent workflow for the historical group.

**Stage reached.** Reviewed candidate; the pull request records the guarded merge. Not released. The reconciliation has not run.

## 3. Architecture and tradeoffs

Catalyst V2 stays the only membership record. Three choices shaped the change.

- **Attach, do not create.** A case that carries a verified record of the person's existing mailbox is attached to it at
  release. We chose a record on the case over a lookup by name, because a name never establishes ownership and a
  similar-named new applicant must still get a new address.
- **One migration, not a workflow.** The first design had a staff screen, a queue and a two-person approval for holders.
  The owner's supplemental direction replaced it with one temporary command that reads a verified private work list.
  The screen and the approval feature were not built. What a later case needs stays as one small owner-run command.
- **The database enforces it.** A second request or reservation for a marked case is refused by a trigger, so retries,
  two workers, a restore and an earlier program version cannot create a second mailbox either.

The price: the second confirmation is a recorded procedure with two accounts, which a command cannot prove; and the
temporary command is about 860 lines plus its tests that must be removed after the run (catalyst-v2-bbl.23.3).

## 4. Verification evidence

- **Local runs, focused by change** (the full suite is the hosted run):
  - the core fix: `778 passed, 275 warnings in 4139.69s (1:08:59)`
  - the leaving decision for an attached holder: `132 passed, 71 warnings in 711.30s (0:11:51)`
  - corrections of the core: `1 failed, 194 passed, 59 warnings in 1005.46s (0:16:45)`; the failure was a new test,
    corrected and rerun: `2 passed, 58 deselected, 2 warnings in 62.03s (0:01:02)`
  - the reconciliation commands: `343 passed, 81 warnings in 1240.29s (0:20:40)`
  - the journal entry in a rollout window: `86 passed in 117.87s (0:01:57)`; this one run of the release tests also
    served as the rerun for the next commit
  - the named imported cases: `2 failed, 559 passed, 78 warnings in 1507.97s (0:25:07)`; a register placement and an
    unclassified journal writer, corrected and covered by the run of the release tests named in the line above
  - the decision for an unattached holder: `178 passed, 110 warnings in 1086.83s (0:18:06)`
  - activation after a screen reissue: `581 passed, 131 warnings in 1686.05s (0:28:06)`
  - corrections of the reconciliation: `2 failed, 214 passed, 79 warnings in 1323.52s (0:22:03)`; both in new tests,
    corrected and rerun: `77 passed, 5 warnings in 262.34s (0:04:22)`
  - corrections of the imported-case commit: `865 passed, 76 warnings in 1676.14s (0:27:56)`
  - corrections of the leaving and activation commits: `225 passed, 156 warnings in 1686.60s (0:28:06)`
- **Four independent review rounds.** Three reviewers read the core fix first. The later three rounds each had their
  findings checked by a second agent who tried to refute them: the reconciliation (security, data, QA), the
  imported-case commit (security, jobs and mail, release control), and the leaving and activation commits (security,
  QA). Those three rounds filed 54 findings; 10 stayed blocking after verification, none was refuted outright, and one
  filed as blocking became advisory. Every blocking finding is corrected. Each correction commit was then confirmed
  against its named findings by reviewers who had not built it.
- **One review of the documents.** Two reviewers read this report and the changed specifications at the first
  published revision, one for accuracy against the code and one for disclosure. They found four blocking points: a
  command written with an option it does not have, two statements in specification 023 that the code does not
  support, and one sentence about authorized exceptions that described too small a group. The confirmation of the
  corrections found two more false statements in the corrected sentences themselves. All six are corrected, and so
  are the advisory points that named an open weakness too precisely.
- **Document tests and the final tree:** `156 passed in 452.41s (0:07:32)` for the five document modules; the runbook reader and the document scans on the final texts: `133 passed in 394.88s (0:06:34)`; the release and reconciliation modules on the final tree: `93 passed, 5 warnings in 278.23s (0:04:38)`; the document modules and the runbook reader after the review corrections: `209 passed in 425.36s (0:07:05)`
- **Hosted checks on the final revision:** recorded in the pull request, as the merge guard requires them.
- **Production, read-only:** no case other than the paused one is exposed to a second mailbox; the release frees no
  held step while the imported-case list is empty; the corrected activation check accepts the one waiting history and
  changes no other of 11 answers; none of the three imported cases meets a refusal that must remain.
- **The work list:** 41 of 41 people agree between the lead's list and the independent one. A trial of the input
  generator produced 39 valid entries and left out any entry with an NDA alone on file.
- **Mail:** each of the 19 letters has a provider acceptance and one matching Sent copy. No bounce by the end.

## 5. Issues and root causes

| Issue | Cause | Tracker |
|---|---|---|
| Existing holders would get a second mailbox | The release step took the next free name when an address existed | catalyst-v2-bbl.25.30, fixed in this change |
| A recorded holder who left before the attach got no access decision | Closure looked only at provisioning requests | catalyst-v2-bbl.31, first gap fixed in this change |
| A member stayed at provisioning after setting the password | The activation evidence did not recognise a link reissued on the staff screen after an expiry | catalyst-v2-bbl.25.32, fixed in this change |
| Three imported cases cannot receive an agreement or be closed | They need evidence from sources that ended with the first system | catalyst-v2-bbl.25.31, switch built and empty; owner decision |
| An old waiting-reply item could not be closed by anybody | Its code had no resolution | catalyst-v2-bbl.25.31, fixed in this change |
| A held closing step could not be released | The release tool did not know that kind | catalyst-v2-bbl.25.31, fixed in this change |
| An adopted member could be shown as removed without a host read | The adopted request carries no ownership evidence | catalyst-v2-bbl.33; no case in production |

## 6. Lessons learned

- A finite historical group needs a verified migration, not a product feature. The first design was heading for a
  permanent workflow before the owner stopped it.
- Read what a supported screen action leaves behind for the next automatic step. The reissue on the screen was allowed
  and still left an activation that could never be proven.
- Check the neighbouring task against the new code before closing a change. The leaving gap was found by reading the
  departure criteria against the new mailbox record.
- A second verification with its own code, from raw sources, found the same 41 people and one name form to settle.

## 7. Operational impact and cost

No new service, table of members, queue, schedule or screen. Two commands for the owner's shell account, one of them
temporary. One new start-up check for the imported-case list. Health gains one count. No provider cost: the
reconciliation only reads the signing service and the mail host. Operating cost after the run is zero for the
historical group; the one-case command remains for the rare later holder.

## 8. Rollback and validation

- **Code.** The change adds two migrations to provisioning and one to applications. They only add a permitted value, a
  trigger and constraints; no existing row changes. The guarded deploy does not revert to the previous image after a
  migration, so recovery of a failed deploy is forward. A later deliberate rollback has two conditions, recorded with
  their reasons in `config/release.py`: live requests on cases that carry the mark are superseded first, and every open
  revocation decision on an existing-mailbox reservation is decided first.
- **A wrong record.** `catalyst_existing_mailbox clear` removes a record that was never attached. `catalyst_existing_mailbox detach`
  separates a wrong attach and leaves the mailbox, its contents and its password untouched at the host.
- **The reconciliation.** Each step is a dry run unless `--apply` is given, and each run is preceded by a backup and a
  recorded journal position. A case created by a wrong entry is closed through the ordinary screen; the decision "leave
  the mailbox as it is" is recorded on the provisioning screen; then its record is cleared. Nothing was sent before the
  start step. An agreement wrongly credited is corrected with the existing
  on-file command. No step writes at the mail host or the signing service.
- **The imported-case list.** It ships empty. Emptying it again restores today's behaviour for a case that has not
  yet moved.

## 9. Next steps

1. The owner's five decisions above. The release comes first; the others can follow in any order.
2. After a verified release: record the mailbox on the paused case and resume it; read back that the waiting member
   became active; close the old waiting item with a reason and, with the owner's yes, name the three imported cases.
3. Run the reconciliation by its procedure: fresh snapshot, regenerated and independently verified list, dry run,
   backup, then record, confirm and start in small groups.
4. Reminders on December 31, January 4 and January 7; day 14 is January 11 (catalyst-v2-bbl.23.1).
5. Then catalyst-v2-bbl.30, the rest of catalyst-v2-bbl.31, and catalyst-v2-bbl.32.
6. Remove the temporary command when every reconciled case is active (catalyst-v2-bbl.23.3).
7. catalyst-v2-dy7.11.15 can be closed as replaced by the reconciliation once the run is done; it stays open for
   the owner's audit.

## SDLC and CI/CD efficiency

- One implementer worked through the commits in sequence on one branch; the lead wrote the documents, checked
  production read-only and handled the people. No extra worktree.
- Reviews ran on frozen copies of each commit group while the next commit was being built, so no review waited
  for the build and no build waited for a review.
- Local runs were chosen by change, between two and 28 minutes each on a loaded machine. The full suite ran once,
  hosted, on the final revision.
- The first design was a permanent holder workflow. The owner's supplemental direction replaced it after about two
  hours. The core fix and its tests were kept; the screen and approval design were not built.
- The reviews found two wrong behaviours before release (a rerun could undo a cleared record; one person could reset
  the password of an unconfirmed mailbox on a closed case) and several safety checks without a test that pins them.
- A rollout-window problem was found by the implementer's own test run, not by a reviewer: the new journal entry
  would have been judged an unexpected effect during a release.

## PR handoff

Business acceptance: An existing holder who finishes onboarding keeps their one mailbox, and the historical group is reconciled once by command. Nothing in production changed for them yet.

Verification: Focused local runs, four independent review rounds of the code and one of the documents, hosted checks on the final revision and read-only production checks. The PR records the exact results.

Migration: Provisioning 0015 and 0016 and applications 0013 add a permitted value, constraints and a trigger. No existing row changes. Recovery of a failed deploy after migration is forward only.

Privacy: Aggregates only. Names, addresses, case references, envelope numbers and messages stay in restricted custody. The work list for the run is read from standard input and destroyed after use.

Release prerequisites: The owner's approval for the exact deployment, a restore receipt or a new single-use exception, and the fence values and health allowances read with the target image.

Rollback and external effects: A wrong record is cleared or detached by command and the mailbox stays untouched. The guarded deploy does not revert to the previous image after the migration, and a later deliberate rollback first needs the two conditions recorded in config/release.py. The 19 letters and the admission stand.
