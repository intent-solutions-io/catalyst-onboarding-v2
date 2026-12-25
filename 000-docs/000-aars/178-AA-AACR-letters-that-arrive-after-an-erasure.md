# Letters that arrive after an erasure

December 25, 2026 UTC • catalyst-v2-9kg.128 • [prior evidence](177-AA-AACR-independent-proof-of-stored-agreements.md)

## Owner report

**No applicant advances with this change, and nothing of it is live yet. It removes the reason why a restored system would have stayed locked in the restore test of December 25.**

When somebody asks us to erase their data, the system does it and writes a signed record, so that a restored backup erases the same data again. The record also says which letters we had from this person. If they write to us once more, that letter isn't in the record. A restored system then can't know whether it should be there, and it stays locked. That is what happened when a real backup was restored for the first time.

The lock is right. What was missing was a way to say what should happen with such a letter. Now there is one:

| Step | What happens |
|---|---|
| See | One command lists the letters that came after an erasure: a number, the day, and what was decided. It shows no sender and no text |
| Decide | Somebody who may decide about this case reads the letter. It gets an answer if it needs one. Then it is erased or kept |
| Write down | The decision goes into the signed record first, before anything changes |
| Erase | The text, the sender and the list of attachments disappear from the database |
| After a restore | The system finds the decision and carries it out again by itself |

A letter that nobody has decided about still keeps a restored system locked.

**Somebody who was erased may apply again.** Until now, an old letter from after the erasure would have held the new application at every step. And after a restore, the system would have taken the new application for the erased one and refused. Once such a letter is erased, it no longer holds the new application; a kept or undecided one still does. A restore no longer takes the new application for the erased one.

**What it doesn't do.** No clock erases a letter. The copy in the mailbox and our answer in the sent folder have to be deleted there. The record keeps them as open until somebody has done it and noted it. Some letters can only be kept: one from another address than the erased one, one that the erasure of another application has signed for or may have signed for, and one from which something else was made, such as an answer to one of our questions.

**What comes next.** The change needs a release with the owner's approval. After that the restore test can run to its end, as soon as its other conditions are met. The owner approved such a test every 28 days on December 25. One general rule is still the owner's to decide, and he has it in front of him already: such a letter is answered, and erased two weeks later if nothing more comes. Until then every letter is decided on its own.

**Also in this change: what the owner decided on December 25.** He approved a directive with eight points. In short: agents act on their own by default, members look after their own accounts, and a person steps in only for a genuine exception. The engineering agent may now also enter an admission when somebody has answered our question completely from the confirmed address, the answers meet the three approved criteria and nothing else is open. The decision and its limits are in document 011, section 4.6. It approves no release and no new model for real applicants.

**A correction.** Reports 175 and 176 said that a member had been waiting for a new mailbox password for more than two weeks. That was wrong. The member had already been helped when they asked, and I had overlooked the answer. Report 176 now says so at the top.

## What was built

| Part | What it does |
|---|---|
| The record | A fourth kind of entry: erase or keep, on whose authority, why, and which letters. Each letter is named by a keyed fingerprint. Nobody can read from it who wrote or what |
| The database | One migration with one function. Only the login that may erase can call it. It removes the content and the sender of exactly the named letters. It refuses the whole request if one of them came before the erasure, belongs to another case, or was used for something else, and while the case is on hold |
| The command | `catalyst_erase` got a list and two choices, erase and keep. Before it erases a letter, it checks with the signed record that the letter is really from this person and that no erasure of another application can have signed for it |
| The replay after a restore | First it carries the decisions out again. Then it goes through the cases in the same order as before, compares what is there with each signed record, and stops at everything that isn't explained |
| The release check on the server | It knows the new kind of entry. An erasure during a release is no reason to stop the release |

**Another way was possible:** to run the whole erasure once more and sign for the new letter with it. That leaves the letter's text in the database, it doesn't work for a letter that belongs to no case, and the next letter would lock the system again.

## Verification

| Check | Result |
|---|---|
| The new tests | 74 of 74 passed: the 41 new ones, and 33 that check the register of requirements |
| The existing tests for erasure, replay, key change, release and database | 325 of 325 passed: 156 for erasure, replay, key change and restore, and 169 for database rights, effects, release check and test selection. They ran before the last two corrections, which changed one rule that only the new tests reach |
| What else the change can reach | 430 of 430 passed, also before those two corrections: restore, backup, release, way back and the hand-over of model records |
| The five modules that read the documents | Run on the exact text of this revision. The result is on the pull request |
| The complete suite, hosted | It hadn't run when this report was written. It has to pass on the exact head before the merge, and the result is recorded on the pull request |
| On the production server | Not run. Nothing was changed there. The counts on the status page were read from it again, on December 25 at 18:35 UTC |

One of the new tests takes a real backup, restores it into an empty database and replays the record. Two of its letters were decided before the backup and two after it, and one of the erased people has applied again.

**What the tests found.** An earlier correction first read two columns that the erasing login isn't allowed to read. The tests use the same logins and rights as the production database, so they refused it at once. The erasure now uses what the database function already reports.

**Reviews.** Agents that had no part in writing the change read it in four rounds. The first was five specialists with 21 points, three of them required. Two more agents tried to refute those points, and none fell. The later rounds found four more faults, two of them made by corrections. The most important one: an erased letter without any text would have blocked every later erasure of the same person. All of them are corrected and have tests.

Two more agents then read the version that was meant to be the last, and both asked for changes. One had found a letter that could still be erased although another erasure may have signed for it: the same person had applied again from another address and confirmed the old one. A test on that version showed the damage: the other erasure could never have been finished. The other agent had found three places where the documents said too little or too much about the owner's decisions. All four are corrected.

Two fresh readers read that version. One approved it. The other found that the last correction had made a dead end: when the decision to erase a letter was written down and the run stopped there, and then somebody else with a confirmed second address was erased, nobody could finish the first one any more. It also found sentences that didn't match what the program does. All of it is corrected and covered by tests. The pull request holds the record, and the corrected version is read once more before the merge.

## Known limits

- The database can't know whether a letter that belongs to no case is from the erased person, because the address is gone. The command checks that against the signed record. The login that may erase could call the function directly. The rule is the same as for the erasure itself: only the command calls it.
- A letter that is stored in the very moment in which an erasure is finished can belong to neither side. A restored system stays locked then.
- A letter that is kept or undecided, and one from before the erasure that is still open, hold a new application from the same address, as before.
- A letter from another address than the erased one can only be kept, even when the person had confirmed that address later. So can a letter that the erasure of a second application of the same person has signed for.
- The record doesn't say which second addresses an erasure covered. So a letter that belongs to no case can only be kept when, after it came, somebody with a confirmed second address was erased and that erasure signed for letters without a case. This can also hit the letter of somebody else. Deciding soon after a letter arrives avoids it.
- Somebody can apply again from another address and confirm the erased one as a second address. The list then shows a later letter from it like any other, so whoever decides has to read it first. A restore from that time still stays locked, as before.
- Found while this change was checked, and older than it: once somebody with a confirmed second address has been erased, every backup that is taken later keeps a restored system locked. That is a task of its own (`catalyst-v2-9kg.133`), to be done before such an erasure. The next restore test isn't affected.
- After a restore that goes into service, the mail program can fetch a letter again that is still in the mailbox. The list shows it, and the same command removes it.

## Engineering efficiency

| Point | Evidence |
|---|---|
| What the plan saved | The tests that the change can reach ran in groups of a few minutes each, on a frozen copy, while the next task was written. The complete suite runs once, hosted |
| What was lost | Three runs were worthless by mistakes of the operator: a stopped database, a file changed under a running test, and a query the login may not make. Since then every run uses a frozen copy |
| What would have found it earlier | The task has named both effects since December 23 and 24. The restore test of December 25 confirmed the first one within three minutes |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | Not measured |

## PR handoff

Business acceptance: A letter that arrives after an erasure can be erased or kept by a recorded decision, a restore carries that decision out again, and a letter nobody has decided about still keeps the restored system on hold.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: erasure 0013 adds one function for the retention role and lets that role read four more columns of received mail. It is reversible and changes no data.

Privacy: The record and the command show no sender and no content. Synthetic data in the tests. No applicant reference, private path or host.

Release prerequisites: Guarded integration, an attested image, a rehearsal of the revision, the owner's approval of the release, and a restore receipt or a new single-use exception.

Rollback and external effects: Merging sends nothing and changes nothing in production. The previous image reads the new entries and passes over them; its replay refuses such a letter as before. An erased letter does not come back.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
