# Proof from outside the application that every signed agreement is stored

December 25, 2026 UTC • catalyst-v2-dy7.9.20 • [prior evidence](176-AA-AACR-release-live-and-recovery-closed.md)

## Owner report

**No applicant advances with this change, and nothing of it is live. It is the first piece of the work that has to be finished before March 31, 2027, so that onboarding doesn't stop that day.**

Before the system takes a step for somebody, it checks that the step wasn't already taken. Until March 31, 2027 it may use its own records for that. After that day, sources outside the application have to confirm it. One of them has to answer: is the agreement this person signed really stored, complete and unchanged? Until now only the application itself said so.

With this change, three sources have to agree before a signed agreement counts as stored:

| Source | What it says |
|---|---|
| The signing service | Which documents belong to the signed agreement |
| Our own records | Which documents we stored, and the fingerprint each sealed file had when it was stored |
| A small separate program on the server | The fingerprint each sealed file has now |

If one of them is missing, older than three minutes or says something else, the person's next step waits. The system doesn't guess.

The separate program can't read an agreement. It has no key, no network and no way into the database. It sees the folder with the sealed files, its own settings and the programs it needs, and nothing else of the server. If one of the places it must not see is there after all, it refuses to work.

**What was wrong before.** The first version was finished on December 21 and would have held every applicant. The signing service leaves two details out of its list of documents, and our test copy of the service had them in it, so no test failed. Now the program asks for the two details in a second step, and the test copy answers like the real service.

**What comes next.** The program is set up on the server by hand, together with the other sources, and that needs the owner's approval once all of them are ready. Until then nothing changes for anybody. The owner has nothing to do now.

**What it doesn't prove.** That the key to a sealed file still exists. And that the stored PDF is the one the signing service has: the application compares them once, when it stores the file.

## What was built

| Part | What it does |
|---|---|
| The second read of the signing service | After the list, the program asks for up to 20 documents in one request and sends at most four requests at the same time. Of each answer it keeps the status, the way of delivery and the fingerprints of the document numbers. Names, typed values and signing links stay in the function that reads the answer |
| The program that measures | New. It has an account of its own on the server and measures every sealed file on every run |
| The comparison | It writes "document verified" only when the three sources agree. It never looks at the application's own note that a document is stored |
| Database | One migration. It lets the program that compares read nine columns: which documents we stored, and the name, fingerprint and size of each sealed file. No key and no fingerprint of the readable text |
| A command that counts | New. It counts how many of our records the measurement covers, by name, content and size, and changes nothing. One of the four tests on the server uses it |
| The set-up on the server | The commands in order, four tests before the first use, and one way back that also works when the set-up stopped halfway ([request 141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md), step 8b) |

**Another way was possible:** to read every document one by one. With several hundred documents that doesn't fit into the time one run has.

**What the reviews changed.** Five specialists read the finished version and found no fault in the programs. Two of them refused it because of the written commands for the server: a group would have been created twice, three settings files were never written, the programs would have started in the wrong order, and the way back would have failed after a set-up that stopped halfway.

Two more reviewers then tried to refute every point, and found more:

- The commands showed only the closing lines of the system and not the answers of the programs. A run in which nobody was due looked like a success. After a failed line the rest of a pasted block would have run on. One of the four tests would also have passed on an old copy of the files.
- A later change to the written commands alone would have been merged without the tests that check them, because a change that touches only documents runs a short list of tests. These tests are on that list now.

The step was written again. Each block now stops at its first failure and says so. A program takes the commands out of the document and tries them on a throwaway copy of a server: from scratch, after an earlier set-up, twice in a row, pasted as a whole, and stopped after every single part.

Three reviewers then read the corrected version. They confirmed every point and found two new ones: after an earlier set-up, the way back would have restored a version that was too old, and one of the tests had counted on a fixed number of test files. After that the trial got harder. Every single command now fails once, and then the block is repeated or taken back. That and one more reading found five more weak places in the way back, all corrected.

Two last readers found two more there. If another part of the set-up had been carried out in between, the way back would have removed files that this part needs, and said nothing. And a second set-up would have used the account numbers of the first. Both are corrected, and the trial covers them now.

That trial was run by hand and isn't part of the repository. The hosted tests check the order of the commands, that every block can be read and stops at its first failure, the settings files, and the counting in two of the four tests.

**What the first hosted run found.** One of 6,618 tests failed. It keeps a rule of this repository: no written step may tell somebody to open the application's programming console. Two checks of the new step did, both only to read something. They use the new command now, and it has tests of its own. The local runs had left out the test file with that rule.

Two readers approved that correction and found two small gaps. The check that counts our records could have passed on an old measurement, so it takes a new one first now. And no test had a case with one document there and one missing. Now there is one.

The throwaway copy has stand-ins for the service manager and the programs, so the first run on the real server still has its own four tests.

## Verification

| Check | Result |
|---|---|
| The correction after the first hosted run: the rule about written steps, the written commands, the new command, the custody keys and their health, the register of the tests, the personal-data scan, the test selection and the short list for documents | All 360 passed |
| The two small changes after that, in the written commands and in one test | The five test files that read our documents ran again: all 138 passed on this version |
| The proof and the measuring program | All passed before these corrections, which change neither: 115 for the proof itself, and 246 for the measuring program together with the written commands and the register |
| The program that reads the signing service, and the comparison | 271 passed. No file these tests use has changed since |
| Everything else the change can reach: the short list for documents, test selection, roles, the cycle, results per person, the personal-data scan | 388 of 390 passed. The two others had counted on a fixed number of test files. They are corrected and pass in the run above |
| The parts of the application that use the changed test copy of the signing service | 262 passed, among them the program that reads our sent mail, which has one changed line |
| The written commands on a throwaway copy of a server, also with a failure at every single command | 391 checks, none wrong. 872 times one command failed and the step was then repeated, and 212 times it was taken back after the failure: every time the throwaway copy was as it should be |
| The finished unit in an isolated test with invented files | It measured the files, saw nothing else of the server, and refused to work when its view was made wider |
| The complete suite, hosted | In the first hosted run 6,617 of 6,618 tests passed (above). On this revision it hadn't run when this report was written. It has to pass on the exact head before the merge, and the result is recorded on the pull request |
| On the production server | Not run. Nothing was set up there |

The checks used isolated PostgreSQL and a local copy of the signing service that answers like the version in production.

**Reviews.** All readers were agents that had no part in writing the change. Seven read the first finished version, three the corrected one, and two more the last corrections and this report (above). One of these two approved. The other asked for the two corrections in the way back, and they are made. Two others approved the version that went into the first hosted run. Two more approved the correction after it and asked for the two small changes. The verdict on the exact head is recorded on the pull request.

## Known limits

- The proof shows that a sealed file is unchanged. It doesn't show that its key still exists, or that the readable text is the document of the signing service.
- Somebody who can write both the database and the folder of sealed files could invent a matching pair, but only for an agreement that the signing service really lists as complete.
- The three sources are read up to three minutes apart. A file that disappears in between still counts until the next measurement.
- An agreement from the first system is kept in another account of the signing service. It has no such proof and stays held.
- The list of the signing service leaves out documents that lie in a folder, that were deleted there, or that the owner of the access key may not see. None may lie in a folder, and the key has to belong to an administrator. The runbook says so and checks the folders.
- At about 600 documents one run no longer fits into its time. Then the pages of the list have to be read at the same time as well.
- One sealed file that other accounts of the server may read stops the whole measurement, for example after a restore with wrong rights. Then every such step waits until the rights are corrected. That is on purpose, and the runbook says how to find the file.

## Release and undo

The migration only gives read rights on nine columns to one database role. There is no setting and no email text. After the release nothing new runs until the programs are set up on the server by hand. Going back to the version before is possible: it ignores the rights, and the migration can be reversed.

## Engineering efficiency and accountability

| Measure | Observed |
|---|---|
| What the plan saved | Before the first line was written, five specialists read the version of December 21 and one measured the real answers of the signing service's version in a local copy. That is how the missing details were found |
| What would have found it earlier | A test copy of the service that is compared with the real one before the code is written against it |
| What the reviews cost | Seven agents read for 53 minutes and used 1.76 million tokens. They found nothing wrong in the programs and seven required corrections in the commands, which a trial on a copy of a server before the review would have found for less. The second reading took three agents three minutes and 0.58 million tokens, the last one two agents two and a half minutes and 0.31 million. The reading of the exact head is not in these numbers. |
| One hosted run too many | About 22 minutes. Five test files read our documents, and all five belong in the local run when a document changes. One was left out |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: A signed agreement counts as stored only when the signing service, our own records and a separate measurement of the sealed files agree; anything missing, old or different holds the next step.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: workflow 0018 grants one database role read access to nine columns. It is reversible and changes no data.

Privacy: Fingerprints, counts and codes only. Synthetic data in the tests. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception. The set-up on the server needs an approval of its own.

Rollback and external effects: Merging sends nothing and changes nothing in production. After a release nothing new runs until the programs are set up on the server.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
