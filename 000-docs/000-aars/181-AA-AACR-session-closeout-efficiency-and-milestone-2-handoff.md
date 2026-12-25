# Catalyst Onboarding V2: session closeout, operational reconciliation, engineering efficiency and Milestone 2 handoff

December 25, 2026 UTC • catalyst-v2-0es.1 • [prior evidence](180-AA-AACR-a-broken-model-connection-is-retried.md)

The owner ended the running engineering session on December 25, 2026 at 20:35 UTC and asked for this account. It starts nothing new. Names, case numbers and a few private points are in a private handover index, kept with the restricted operator record.

## 1. Executive summary for the owner

1. **Two people wait on Intent Solutions.** Both asked early in December to end their signed NDA. The final confirmation is still open, because counsel decides on the end date and the wording first (`catalyst-v2-bbl.18.1`).
2. **The system is live and healthy**, as version `58e0ba5`, apart from four known findings (section 4). Of 216 applications 123 have completed onboarding, 34 wait for the person's own next step, and nobody is stuck on a technical failure.
3. **Four finished changes are merged and not live:** reports 177 to 180. They need one release, and that needs the owner's approval (section 19).
4. **Members join without help only on the quiet route.** Of 85 people who became members in this system, 45 did so without anybody's help, as far as the records show. Of the nine since December 23 it was one. The other eight were people whom the recovery freed.
5. **The session cost too much for what it delivered.** In 66 hours 19 pull requests were merged, and 316 helper agents were started for it. On December 25 about a quarter of my writing went into documents and reports. Section 9 says what that bought, what it didn't, and what I did wrong.
6. **The next session starts with one piece** that is built, tested, reviewed and parked: the two lists that show who is already known (`catalyst-v2-dy7.9.21`).
7. **Ten decisions are open** (section 15). Two have a date: the release early in January, and who keeps the recovery key, before January 15.

## 2. The objective and what success means

Catalyst takes a person from the first form over two agreements to a working company mailbox. Everybody gets one recorded path to activation, a decline or a withdrawal. Routine work runs without a person or a coding agent pushing it along. Nobody passes an unmet legal, signing or approval step ([002](../002-PP-PROD-product-requirements.md) section 1, OBJ-01 to OBJ-05). The owner confirmed on December 25 that autonomous onboarding is the first business objective.

Success is proved by the gates in 002 section 6, not by a document. A merged change isn't a live one, a sent email isn't a delivery, a backup isn't a restore, and a model's advice isn't a decision ([011](../011-PP-PLAN-master-blueprint.md) section 8).

## 3. Work completed

The span is December 23, 02:58 UTC to the merge of this report. Reports 163 to 176 describe the work up to the release.

| Report | Change | Built | Merged | Live | Set up or used in production |
|---|---|---|---|---|---|
| [163](163-AA-AACR-applicant-recovery-window-and-missing-operations.md) to [174](174-AA-AACR-mail-without-an-application-stays-in-the-report.md) | Recovery of the applicants who waited on us, a page for a lost password, copies of signed agreements, fewer holds of our own | Yes | #368 to #383 | Yes | Yes, except the shorter waiting times, which are switched off on purpose |
| [175](175-AA-AACR-operational-continuity-and-consolidated-release.md), [176](176-AA-AACR-release-live-and-recovery-closed.md) | Account of every applicant, the release, the end of the recovery | Documents | #384, #385 | Not needed | Not needed |
| [177](177-AA-AACR-independent-proof-of-stored-agreements.md) | Proof from outside the application that a signed agreement is stored | Yes | #386 | No | No, its programs aren't set up on the server |
| [178](178-AA-AACR-letters-that-arrive-after-an-erasure.md) | A decision about letters that arrive after an erasure | Yes | #387 | No | No |
| [179](179-AA-AACR-a-password-link-without-a-confirmed-address.md) | The password link for members who never confirmed an address | Yes | #388 | No | No |
| [180](180-AA-AACR-a-broken-model-connection-is-retried.md) | A broken connection to the model provider is retried | Yes | #389 | No | No |
| 182, planned | The two lists that show who is already known, and the corrected key check for all three collectors | Yes, reviewed and tested | **No, parked** | No | No |

Also done and recorded in private: letters to applicants under the owner's approvals, one form of the NDA corrected for new signers, tests of several models with invented applicants, and a page with which a person can make the recovery key. That page isn't ready (section 15).

## 4. Production

Read on December 25, 2026 at 20:38 UTC, without changing anything.

| Item | Value |
|---|---|
| Version | `58e0ba5` (#383), image `sha256:8496adfef475…9171`, deployment `20261225T090000Z-58e0ba5-r1`, live since 09:13 UTC. State file and all four running services agree |
| Services | Web, worker, collector and outgoing gateway run. The database is healthy. The timers for health, backup and the outside copy are active, and today's outside copies succeeded |
| Known findings | Four. The application reports three: agreements that have waited long for a signature, an erasure whose copies outside the system still need a note, and an effect journal that has never been copied off the server. The server's own check adds the fourth: the receipt of a complete restore is overdue |
| Behind `main` | Reports 177 to 180, with two migrations: workflow 0018 and erasure 0013. No setting changes |
| Restore | The first restore of a real backup ran on December 25. Data, roles, migrations and journal passed. It then stopped at a letter that had arrived after an erasure. Report 178 removes that reason. There is no receipt of a complete restore |
| Hosted checks | Green on `main`. Section 10 has the runs |

This closeout changed nothing in production.

## 5. Applicants and what we owe

Read at 20:41 UTC. Each application stands in one row. Our own nine tests are among the inactive ones.

| Group | Applications | What comes next |
|---|---:|---|
| Completed onboarding, active members | 123 | Nothing |
| Waiting on us | 1 | The final answer about ending the NDA. The second person with the same request is among the withdrawn |
| To sign | 22 | 14 NDAs, 8 User Agreements. Bob reminds them, then closes |
| To answer a question | 7 | One reminder, a closing note, a closing date |
| To use the link to the mailbox password | 4 | Bob sends the next link by himself |
| To confirm the address | 1 | The person presses the link in our first email |
| Held for good reason | 4 | A declined NDA; a replaced NDA together with an agreement made by hand; an older question that the person still has to answer, without a deadline; a possible second request of a member |
| Stuck on a technical failure | 0 | |
| Inactive | 54 | 24 ran out, 16 closed, 14 withdrawn. One of them still has to confirm two mailboxes |

- **34 people have the next step themselves.** 31 of them are within the time they were promised, and Bob reminds or closes them by himself. Two get no automatic reminder, and the closing of one waits behind an old note of ours. The engineering agent has to look after these three.
- **Letters:** none about onboarding is without an answer. Agreements inbox, sender mailbox and the owner's mail were read again at 20:45 UTC. Five letters still carry an open mark in the system although they were answered by hand: three of one member, who hasn't used the page for a new password yet, and two older ones that were never linked to a case.
- **Signed copies:** the mail host accepted 201 of the 202 promised copies. One is held back until the question about that agreement is settled. Returned mail wasn't checked.
- **Passwords:** one member was shown the page and hasn't used it. Another was asked whether everything works (section 6).
- **The two endings of an NDA:** nothing has changed since counsel was asked. The letters are prepared and locked until counsel confirms.

**How many needed no help.** 85 people became members in this system. "Nobody" is an upper limit, because work on the server or by phone leaves no record in a case.

| Who helped before the activation | All | Since December 23, 16:28 UTC |
|---|---:|---:|
| Nobody | 45 (53 %) | 1 |
| An engineering agent | 22 (26 %) | 0 |
| The owner's typed approval or a staff account | 13 (15 %) | 8 |
| A command on the server | 5 (6 %) | 0 |

**How long people waited on us**, by the clock, nights and weekends included. These are finished waits.

| From … to … | Middle | Nine of ten were shorter than | Since December 23 |
|---|---:|---:|---|
| Address confirmed → first answer | 1.3 minutes | 7.4 days | 4 waits, all of them minutes |
| Answer received → decision or next question | 2.6 days | 11.9 days | Too few to say |
| NDA signed → User Agreement | 1.5 minutes | 2.0 minutes | 15 waits, nine of ten under 2.2 minutes |
| User Agreement signed → link to the mailbox password | 2.7 minutes | 24.2 hours | 12 waits, nine of ten under 12.9 minutes |
| Any other letter → answer | 4.0 days | 23.0 days | None was answered by a letter from the system |
| All 399 waits | 2.4 minutes | 5.1 days | 33 waits, middle 2.2 minutes, nine of ten under 74.5 minutes |

What a rule decides takes minutes. What needed a person took days.

## 6. Corrections to earlier reports

- **A member was not ignored.** Reports 175 and 176 and the status page said that a member was still waiting for a new password. In fact the member had been helped. The answer had gone out from a mailbox that I hadn't searched. Report 176 carries the correction at its top.
- **Help given isn't access confirmed.** The password from that help no longer works, so the member has most likely signed in and changed it. Nobody has confirmed that. We have asked and have no answer yet. The case stays open until there is one.
- **The set-up that report 176 asked of the owner** (its decision 1) isn't needed any more.
- **"40 open applications"** in one of my counting tools includes a case that has run out. It is 39.

## 7. What Bob can do alone, and what he can't

[Report 176](176-AA-AACR-release-live-and-recovery-closed.md) has the test by five independent reviewers. It still holds.

| Situation | Today |
|---|---|
| Quiet route: no question from us, no letter from the applicant, no doubt in the assessment | The system does everything between the applicant's own steps |
| Somebody answers a question of ours | An agent has to accept the answer. Since December 25 it may also enter the admission, when the answer is complete, comes from the confirmed address, meets the three approved criteria and nothing else is open. It reports each one the same day |
| Somebody writes to us on the way | The next step waits until the letter is settled (`catalyst-v2-bbl.25.24`) |
| Identity, a withdrawal, contract terms, a contradiction, a refusal | A person decides. That is meant to be so |
| The model provider fails | Assessments wait. There is no second approved provider (`catalyst-v2-9dx`) |
| Training and certification | Not proven for a single member (`catalyst-v2-bbl.25.28`) |

Bob reads replies, but only as advice. He may act on them once 50 readings by him and a person can be compared and 95 percent agree ([039](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) section 12). Report 176 counted 29, with 90 percent.

## 8. Position against the blueprint

The phases are those of 011 section 7. Gates that a person signed off are dated there.

| Phase | Position | What is open |
|---|---|---|
| P0 Planning and policies | Contract approved October 9 | Policy questions (`catalyst-v2-211`) |
| P1 Intake and verification, P2 Correspondence, P4 Agreements, P5 Provisioning | Complete, in daily use | Nothing in the phase itself |
| P3 Assessment and qualification | Gate signed off October 17, in daily use with advice only | Role profile and evaluation set (`catalyst-v2-f1u`), automatic reading of answers (`catalyst-v2-9kg.120`, `catalyst-v2-bbl.24.1`) |
| P6 Staging, pilot, cutover | In production since November 3. The first system was retired November 11 | Recovery (`catalyst-v2-9kg.127`) |
| Parity with the first system | In use | Journal copy (`catalyst-v2-bgl.18.14`) |
| Milestone 2: evidence from outside the application | **Operational but incomplete.** A temporary rule stands in for it until March 31, 2027 | Below |

| Workstream | Position on December 25 |
|---|---|
| Historical evidence, seven sources (`catalyst-v2-dy7.9`) | Two were built earlier, custody is merged, identity is parked. Missing: the first system's history, membership, mailboxes. None runs in production (`catalyst-v2-dy7.21`) |
| Agreement custody | Built and merged (report 177), not set up |
| Restore | One real restore ran and stopped, see section 4. It needs the next release and a second attempt |
| Journal outside the server | Never copied. Losing the server today loses it. Eight steps are written down, and the first is a person who keeps the key |
| Automatic answers to replies | Advice only |
| Quality of the assessment | The three approved criteria are in use. The planned evaluation was never made |
| Second model | Several were tried with invented applicants, for form and speed only. Their quality is unrated until a person has rated eight cases. None is approved for real applicants |
| Unattended onboarding, waiting times | Measured by scripts (section 5). The system doesn't record the waits itself yet (`catalyst-v2-0es.4`) |
| Training and certification | A way without the partner's systems is found: the member's public badge link. Wording and approval are open |
| January 15, 2027 | One real restore with a receipt, the scheduled journal copy seen twice, a release check on that receipt, a named key holder who has opened a test file with the key. **None of the four is met** |
| March 31, 2027 | All seven sources run, or the owner decides anew. Otherwise onboarding stops that day |

**The critical path:**

1. The owner approves the release with reports 177 to 180 and one new exception for it.
2. The restore runs to its end and writes a receipt. The journal is copied. A person holds the key. By January 15.
3. The two lists are merged, then an expected hold is told apart from a fault, then the three missing sources are built.
4. All sources are set up on the server together and run long enough to be trusted. In March at the latest.
5. A decision is made, or something is built, for the steps that no source can clear, such as invitations, reminders and closings. Decide by the end of January.

The qualification of replies, the assessment and a second model run beside it. They decide how many people need no help. They don't decide whether onboarding goes on after March 31.

## 9. Engineering efficiency retrospective

"Observed" is counted from records. "Judged" is my conclusion. Billed cost isn't available here.

### What it took (observed)

| Measure | December 23, 02:58 UTC to December 25, 20:38 UTC | Of that December 25 from 04:05 UTC |
|---|---:|---:|
| Time by the clock | 65.7 hours | 16.6 hours |
| Merged pull requests | 19 | 4 (#384 to #387) |
| Requests by the main agent | 6,697 | 2,124 |
| Tokens written by the main agent | 10.5 million | 3.3 million |
| Helper agents | 316 | 108 |
| Tokens written by helper agents | 15.0 million | 4.2 million |
| Times the conversation was cut down to a summary | 175 | 56 |

| On December 25 | Observed |
|---|---|
| What the main agent wrote, sorted by keywords, so only roughly | Programs and reading code 30 %, documents and reports 26 %, reading production and mail 12 %, tests 10 %, task records 8 %, publishing 4 %, the rest 10 % |
| Lines changed in #384 to #388 | 2,106 of programs, 5,899 of tests, 2,249 of documents |
| Start of a helper agent | In the middle 46,000 tokens before its first own step. 86 KB of instruction files are part of that |
| Size of the conversation | In the middle 285,000 tokens for each request. It was cut at about 369,000 and went on with about 83,000 |
| Repeated reading | Document 141 is named in 97 commands, the status page and the blueprint in 46 each. Edits are part of that |

### What went well

- **Judged:** the order was right. People came first, then the release, then building. The 25 people who waited on us on December 23 don't any more.
- **Observed:** no change reached production unreviewed, and none had to be taken back.
- **Observed:** the first real restore showed within three minutes what stops a restore. The task had only suspected it for two days.

### Which reviews prevented real defects

| Found by a review | Report |
|---|---|
| An erased letter without text would have blocked every later erasure of the same person | 178 |
| A letter could be erased although another erasure had signed for it. That erasure could then never have been finished | 178 |
| The correction of that point made a dead end after a crash at one place | 178 |
| Two corrections changed the order of the replay so that it could have stopped a restore that works today | 178 |
| The way back of a set-up step would have removed what another step had installed | 177 |
| The instructions for members without a case didn't ask whether the person is still a member | 179 |
| The headline of a report promised more than the program does | 180 |

### Which reviews brought little

- The later rounds over texts. A correction of three sentences cost 256,711 tokens of a helper agent.
- The rounds over an unchanged program after a change of the text around it.
- Reviews by several agents where one had enough to say. Report 177 was read by 22 agents in seven rounds. After the build they found nothing wrong in its programs, only in the set-up commands and the texts.

### Mistakes of mine

1. **I let one conversation carry everything:** mail, release, recovery, building, reports. After a cut I had to find facts again that I had already checked. One test result was quoted for a newer version than the one it had run on.
2. **I searched four of five mail stores and called a member ignored.** It went into two reports and the status page. One look at the list of our own sending mailboxes would have prevented it.
3. **I changed files while a test or a reader was using them,** at least twice. Since then each test uses a frozen copy.
4. **I corrected in a hurry.** Three later faults in report 178 came from my own corrections.
5. **I left out one of five test files before publishing report 177.** That cost a hosted run of 22 minutes.
6. **I corrected texts after publishing.** Two runs were cancelled for a few sentences.
7. **I counted too often.** On December 25, 41 command lines dealt with counting applicants. The numbers hardly moved.
8. **I prepared the next pieces while one was in review.** That used the waiting time, but every piece had to be moved to a new base and renumbered, and all of them filled the same conversation.

### Where our own process slows delivery

- **One new sentence in a pull request with code starts all tests again:** 22 to 27 minutes, and the approval of the exact version is gone.
- **Every change gets a complete report,** an index line, a status line, a register entry, a changelog line, a private companion, a review comment and a receipt. Document 009 section 10 asks for a report per epic, "not per pull request", and allows a short form. We have used the long form for nearly everything.
- **The release needs an exception each time,** because no restore has passed yet. That ends with the first receipt.

### Where owner directives contributed

He asked for this openly.

- **Observed:** ten written orders came in four days, each with its own list, and they overlapped. Each one needed a reading, a record and changes to documents.
- **Observed:** the session ran with a setting that asks for many agents and the highest effort. The rule from earlier in December asks for one main reviewer. Both can't be followed. I followed the more expensive one for too long.
- **Judged:** "never sit idle" and "one branch at a time" pull against each other. The way out is a task that needs no second change set, such as reading the next task.
- **Judged:** the demand for the complete report in every record is worth its price for a release or an incident. For a small fix it isn't.

## 10. Agents, tests and reviews

| Report | Agents that read it | Rounds | Required corrections, first round and later | Hosted runs in minutes |
|---|---:|---:|---|---|
| 175 | 2 | 1 | 31 points together | 25.9 |
| 176 | 5 | 2 | 19, then 3, all in texts | 22.3, and 2.9 cancelled |
| 177 | 22, five of them before the first line | 7 | 8 before the build, 7 in the set-up commands, then 2 and 1 | 25.2, 25.1 cancelled, 22.4 failed |
| 178 | 17 | 7 | 3, then 1 and 1. Two more rounds had points without that label that also had to be corrected | 23.8 |
| 179 | 9 | 4 | 3, then 1, then one question in the report | 27.5, and 6.2 cancelled |
| 180 | 2, and one for the exact version | 2 | One of the two asked for changes, all are in. The reader of the exact version asked for one that was wrong and withdrew it after a trial of two minutes | 27.8 |
| 182, parked | 14, two of them before the first line | 3 | None with that label, all points corrected | None yet |

- **Hosted:** The complete suite passed once for each merged change, about 25 minutes each time. Another 56.6 minutes went into one failed and three cancelled runs.
- **Local, from 17:41 UTC on:** 32 runs with a result, 236 minutes together. At least four more had none, or an invalid one. The same password tests ran twice for 22 to 24 minutes. The five test files that read documents ran for 7 to 9 minutes after nearly every change of a text.
- **What found defects cheaply:** a trial of the server commands on a throwaway copy, the tests with the real database logins, and one real restore.

**What a cheap test would have found earlier**

| Problem | The cheap test | What it cost instead |
|---|---|---|
| Wrong commands in the set-up of report 177 | The trial on a throwaway copy, before the review | A review by seven agents, 53 minutes and 1.76 million tokens |
| The failed hosted run of report 177 | The fifth test file, eight minutes | 22 minutes, then a new version and a new approval |
| The dead ends of report 178 | A table of all cases before the first line: which address, which order, a second application, a crash in between | Five further rounds |
| Collectors that refuse their key on the server | Starting them once the way the server does | Found only while the next piece was tested, after the first two had been finished |

## 11. Root causes of avoidable delay

1. **No end to the session.** Nothing in our rules said when a conversation is over. So it grew, was summarized and went on.
2. **Review was used in place of testing.** Agents read what a trial would have shown.
3. **Publishing before the text was final.** The rules protect an exact version. Every later sentence is therefore expensive.
4. **No list of all places to look.** This caused the wrong report about a member.
5. **Discoveries became work at once.** Some were needed. Others could have waited in their task.
6. **Conflicting instructions weren't raised.** I should have named the conflict between "many agents" and "one reviewer" on the first day.

## 12. Standing decisions and delegated authority

The controlling record is 011 section 4.6. A standing grant stays valid after a change of session, within its scope and until its end.

| Decision | State |
|---|---|
| The owner's typed approval counts. An agent enters it through an account of its own, for one session | Stands |
| An agent may accept a complete answer and enter the admission, under the limits in section 7 | Stands, he can end it at any time |
| The eight points of December 25: self-service passwords, the open cases, delegated authority, several models, recovery, the three criteria, the external assistant, certification | Stand |
| The engineering agent merges its own pull requests after an independent approval and all required checks. Numbered remediations follow 009 section 2.3 | Stands |
| Person first, then firm. Agreement changes only after counsel's yes | Stands |
| Shorter waiting times from about January 1, for people who are asked after that | Approved, not switched on |
| Session, review, CI, scope and reporting practices (section 13) | New, stand |
| The release of `58e0ba5` and its restore exception | **Used up** |

Reserved, each with its own yes: a release, a change on the server, a new provider or model for real applicants, wording to applicants he hasn't seen, contracts, identity decisions, every refusal, and new recurring cost.

The project uses its existing, authorized infrastructure. It uses neither AWS nor Astra.

## 13. How sessions work from now on

[009 section 2.5](../009-DR-STND-developer-workflow-and-quality-contract.md) has the practices he set, and [039 section 4](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) the ones for reporting. In short: one bounded goal for each session, its criteria written down first, one qualified review for a routine change, cheap tests and trials before the review, all texts final before publishing, discoveries into their task, and people as the measure.

## 14. Task records

The shared task database (Beads) was compared with what this session touched.

| Point | Result |
|---|---|
| Tasks | 746: 518 closed, 197 open, 9 in progress, 22 deferred |
| State of the pieces in section 3 | Each task says what is implemented, merged, live, set up and checked in production |
| New order | The three missing sources now wait for the two lists. An expected hold against a fault is a task of its own (`catalyst-v2-dy7.9.23`) |
| Corrections | One closed task had no reason and has one now. The work on a second model (`catalyst-v2-9dx`) went up to priority 1. No duplicate was found among the open tasks, and no outdated blocker among those this session touched |
| Project memory | The entries on the current state, the business outcomes and the working practices were renewed |
| Remote copy | Compared with a fresh download after the last push. The result is in the merge receipt on the pull request, because the last push comes after the merge |

## 15. Risks, dependencies and open decisions

**None of these is approved. The third column is a recommendation.**

| # | Decision | Recommendation | Needed by |
|---|---|---|---|
| 1 | Release of one exact version with reports 177 to 180, and one new exception, because no restore has passed yet | Yes, once the version has been rehearsed and is named to him | Early January |
| 2 | Who keeps the recovery key | He does, on a device of his own. The page for it needs corrections first (`catalyst-v2-9kg.127.1`) | Before January 15 |
| 3 | A second place outside the server for the backup | Yes, in storage the company already uses, for less than five dollars a month (`catalyst-v2-9kg.132`) | With 2 |
| 4 | Who rates the eight invented applicants, so that the models can be compared | He, or somebody he names. About ten minutes | January |
| 5 | Two texts: a letter to one member about choosing a new password, and a request to members for their public badge link | Yes to both | No date |
| 6 | A general rule for letters after an erasure: answered, then erased two weeks later if nothing more comes | Yes | With 1 |
| 7 | A second person who may decide when he can't, and for what | Name one | No date |
| 8 | For Milestone 2: a second copy of the mail host's key, a key for the fingerprints, how long the first system's list is kept | In `catalyst-v2-dy7.21.1` | Before the set-up |
| 9 | What clears the steps that no source can clear after March 31 | A proposal comes with the missing sources | End of January |
| 10 | The model provider's new terms, and documents for firms | Counsel first | No date |

**Risks:**

- The server is the only place that holds the effect journal. Without it our rules forbid a restart after a loss.
- One model provider carries all assessments.
- Four merged changes wait for a release. The longer they wait, the more one release changes at once.
- After somebody with a confirmed second address is erased, every later backup stays locked at the restore (`catalyst-v2-9kg.133`). Don't make such an erasure before that is fixed.

## 16. How the next session goes on

1. Read this report and the [status page](../006-LS-STAT-status.md). No other public document is needed to start.
2. Check the state: `git fetch --prune origin`, `git status`, `gh pr list --state open` (expected: none), `bd show catalyst-v2-dy7.9.21`.
3. Read the private handover index. The engineering agent's own memory names its place, and so do Codex's instructions on the same computer. It lists every parked file with its checksum. A session that has neither asks the owner for the restricted operator record.
4. Build one thing: the initiative in section 18. Don't combine it with the release. The dated steps in section 4 of the private index still apply. They are small and separate.
5. If the owner has approved the release in the meantime, that is a session of its own and comes first.
6. Look at the mail for the open obligations of section 5 once a day, not in every step. `catalyst-v2-bbl.18.1` and `catalyst-v2-dy7.11.3` hold what to look for.

## 17. The next three initiatives, in order

| # | Initiative | Why in this order |
|---|---|---|
| 1 | The two lists that show who is already known, with the corrected key check (`catalyst-v2-dy7.9.21`, `catalyst-v2-dy7.21.8`) | Finished except for publishing. Everything after it builds on it |
| 2 | Tell a person who is held on purpose apart from a fault (`catalyst-v2-dy7.9.23`) | Today one expected hold would make every run of the sources look broken |
| 3 | The first system's history and the membership list, in one change (`catalyst-v2-dy7.9.1`, `catalyst-v2-dy7.9.4`) | Both read the same archive. The mailbox source (`catalyst-v2-dy7.9.5`) comes after them |

## 18. When initiative 1 is done

1. The parked change is on a branch from the then current `main`, as report 182. The only differences to the parked version are the lines in index, status page, register and changelog, and what a moved base makes necessary.
2. All criteria of `catalyst-v2-dy7.9.21` and `catalyst-v2-dy7.21.8` hold, each with a named test or a recorded trial. One of them is a trial in a real service, the way the server's service manager runs it. The most important ones: a missing, old, changed or shortened list holds the person and never lets them pass. The collectors accept their key as a protected file of their own or exactly as the server's service manager hands it over, and refuse every other form.
3. The commands of step 8c, which the parked change adds to [document 141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md), and their way back run as printed on a throwaway copy of a server.
4. Before publishing: the modules named in the handover, the five test files that read documents, Markdown, secret scan. The parked version passed 329, 1,170 and 73 tests on December 25.
5. **One** independent reader approves the exact version. Another round only for a named finding.
6. The complete hosted suite passes, and the change is merged through the guard.
7. The tasks say "merged, not set up". Nothing is changed on the server. That needs its own approval, together with the other sources.

## 19. What the next release needs

- The owner's approval that names the exact version, and one new exception for the missing restore receipt.
- A rehearsal of that version. The rehearsal tool still expects the server's former configuration and has to be adapted first.
- Two migrations, workflow 0018 and erasure 0013. Both only add. The way back is described in [032](../032-OD-CHNG-release-control-and-host-requests.md).
- Afterwards: health and settings read back, the page for a lost password checked, letters after an erasure decided one by one if there are any, and the restore test repeated.

The new collectors of report 177 aren't started by a release. They are set up separately.

## 20. Final disposition

Everything finished in this session is merged or parked in a state that can be recovered. The parked pieces: initiative 1 of section 17 as commit, patch and bundle with checksums, the page for the recovery key with the findings against it, the model tests with their sealed answers, and the plans for the second backup and the journal copy. Local branches with the original commits of merged pull requests, and one older review state that was never published, are bundled and listed in the private index. Nothing was deleted.

No helper agent and no command keeps running after this report. Reminders that ended with the session are in the tasks with their dates.

Whether the closeout is complete depends on the merge and the last comparison of the task records. The merge receipt on the pull request says so.

## PR handoff

Business acceptance: The owner and a new session find in one place where every applicant stands, what is live, what is only merged or parked, what each open decision needs, what the session cost, and exactly which piece comes next.

Verification: The checks and the independent review of this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None. Documents only.

Privacy: Counts of groups only. No name, case number, private path, host or letter. The private handover index holds the rest.

Release prerequisites: None for this change. The next release is described in section 19.

Rollback and external effects: Merging sends nothing and changes nothing in production. Reverting the commit restores the former documents.

Later receipts, including the merge commit and the comparison of the task records, are recorded on the PR and in the shared Bead.
