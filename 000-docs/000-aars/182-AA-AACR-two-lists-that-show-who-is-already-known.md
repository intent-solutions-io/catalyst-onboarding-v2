# Two lists that show who is already known

December 25, 2026 UTC • catalyst-v2-dy7.9.21 • [prior evidence](181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md)

## Owner report

**No applicant advances with this change, and nothing of it is live. It is the second piece of the work that has to be finished before March 31, 2027, so that onboarding doesn't stop that day.**

Before the system writes to somebody for the first time, it has to know: does this address belong to this person alone, or does somebody else already have a claim to it? It could be one of our own mailboxes, or the address of somebody who came through the first system. Today the system answers that from its own records. After March 31, 2027 sources outside of it have to confirm the answer. With this change there are two:

| List | Where it comes from | How old it may be |
|---|---|---|
| All company mailboxes and forwarding addresses | The mail host, asked again in every run | Three minutes |
| The addresses of everybody who had a case in the first system | Its archive, read once. That system has ended, so nothing in it can change any more | No limit, but it must be exactly the file we approved |

Neither list contains an address. Both hold only fingerprints, and the system compares those. If a list is missing, too old or changed, the person's next step waits. The system doesn't guess. Two gaps stay. The mail host doesn't say how many entries there should be, so a list that has lost only a few of them can go unnoticed. And somebody who only signed in the first system, without a case, isn't in the second list.

**What was wrong before.** Trying the programs on a computer that starts them the same way as the live server showed a fault in the two earlier programs that also need a key. The server hands a program its key in a file that belongs to the administrator. The programs accepted only a file of their own, so both would have refused their key and done nothing. No test had noticed, because the tests made that file themselves. All three programs share one corrected check now.

**Four decisions come before the set-up on the server.** None of them is needed today. An answer like "1 yes, 2 no, 3 yes, 4 yes" is enough.

| # | Question | Recommendation |
|---|---|---|
| 1 | The mail host has no key that can only read. May the new program hold a second copy of our key, which can also create and delete mailboxes? Only its own code keeps it to two reads. Its surroundings limit what it can see on the server, but not yet where it can connect | Yes. Before the set-up we check whether the mail host keeps its network addresses. If it does, the program may connect only there |
| 2 | Do the fingerprints get a secret key of their own? Without one, somebody who can read such a file and guesses an address can check the guess | No. On the server only the programs of this source and the administrator can read the files |
| 3 | The list of the first system is kept as long as this source runs, and somebody's line comes out when their data is erased. Is that right? | Yes. Taking a line out still has to be built |
| 4 | The engineering agent makes that list, once, on the computer that has the archive, and the owner keeps the archive's key. Is that right? | Yes |

**What comes next.** The health report has to tell somebody who is held on purpose from a fault (`catalyst-v2-dy7.9.23`). Then come the sources that are still missing, and then the set-up of all of them together, which needs the owner's approval. The owner has nothing to do now.

## What was built

| Part | What it does |
|---|---|
| `workflow/onboarding_mailhost_supplier.py` | New. Asks the mail host for the mailboxes and the forwarders of one domain and writes one file with their fingerprints. It has an account of its own, no way into the database, and sees almost nothing of the server. A list without a known mailbox, or shorter than expected, is refused |
| `workflow/onboarding_firstgen_list.py` | New. Runs once, on the computer that can open the archive, and never on the server. It prints the list only when it has read every case it was told to expect |
| `workflow/onboarding_identity_capture.py` | Takes the second list only when its fingerprint is the approved one. It has no age limit any more, and an empty list is refused |
| `workflow/onboarding_sources.py`, `read_credential` | One check of the key file for all three programs. It accepts a file of the program's own, or one exactly as the server's service manager hands it over (`catalyst-v2-dy7.21.8`) |
| The run every minute and the health report | They start the new program beside the others and name it when it fails. The time limit of a run stays the same |
| The set-up on the server | Step 8c of [request 141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md): the commands in order. The way back of step 8b takes them along |

**Another way was possible:** to read the first system's archive again and again, as the other sources do. That would have needed the key of the archive on the live server. The archive can't change any more, so one list and its fingerprint are enough.

## Before it is set up on the server

1. The owner has approved a release that has this change in it.
2. His four decisions above are recorded (`catalyst-v2-dy7.21.1`, `catalyst-v2-dy7.21.6`).
3. The health report tells somebody who is held on purpose from a fault (`catalyst-v2-dy7.9.23`). Everybody from the first system is held on purpose. Without this, the alarm would stay on as soon as one of them has an open step.
4. The earlier steps that step 8c names are recorded as done, and the server has exactly the Python version that document 141 pins.
5. The list of the first system is made, and its fingerprint is written down.
6. The owner has approved the commands of step 8c on the server. The publisher of this source and the timer come later in the same document.

## Verification

The change was built on December 25 on `main` at `97fcaa9`, parked, and moved to `8fb5fca` in this session without a conflict. Of its 28 files four differ from the parked version: the register of tests by the lines that `main` had gained, and three texts that this session corrected, namely this report, two sentences of step 8c in document 141 and one in the server's README. "Here" means this session's version, "parked" the earlier one.

| Check | Where | Result |
|---|---|---|
| The programs, the producer that uses the lists, the shared key check, the run every minute, and the registers of requirements, tests and effects | Here | 403 of 403 passed in 8 modules |
| The five modules that read documents, among them the written commands of step 8c with stand-ins for the archive | Here | 164 of 164 passed |
| Other modules that use the changed code: the two earlier programs with a key, the custody program, the publisher, the health reports, the roles | Parked. The hosted run repeats them | 1,170 of 1,170 passed in 15 modules, three of them also in the first row |
| Steps 8b and 8c with their way back, as printed, on four throwaway copies of a server | Here | 468 points as expected, none wrong |
| The same with every single command failing once, before and after its work | Parked. The step's commands, its units and its programs are the same | 802 faults: 762 stopped the block, 40 are tolerated on purpose, none left the host wrong. 170 more were followed by the way back: the host was what it had been |
| From an encrypted backup file to the list, with invented people | Here | The list was made in 25 of 25 runs. Nine further points as expected, among them an archive that is damaged at its end and one without a table |
| The programs with a key as real services, under the version of the service manager that the live server has, in containers without a network | Here, beside today's `main` | 26 points as expected. With today's `main` the two earlier programs refuse their key. With this change all three read it: the new one writes its list from a stand-in for the mail host, the two others go on to their network step. An answer that is too short, lacks a known mailbox, announces a further page or breaks off is refused, and the earlier list stays as it was. After a refused key the next run waits and asks nothing |
| The code scan, hosted | The first published version | One point, in a new test and not in a program: the code of the stand-in for the mail host didn't say that it refuses versions of TLS older than 1.2. Python 3.14 refuses them by default, so nothing was open. One line says it now, and the 54 tests of that file passed again |
| The complete suite, hosted | | It hadn't run when this report was written. It has to pass on the exact head before the merge, and the result is recorded on the pull request |
| Production | | Nothing was changed there |

**Reviews.** Two agents worked on the design before the first line, one to propose it and one to challenge it. Four more that had no part in writing the change read the result: security and privacy, the code, the set-up on the server, and the tests with the texts. Another four tried to refute what they had found. Eight points held and are corrected. The most important ones: this report had left out one of the owner's decisions and had promised that a shortened list is always noticed, three texts claimed that the program's surroundings keep it to reading, and the set-up named another reason than the one the server shows for somebody from the first system. In this session one more agent, again without a part in the work, read the whole change before it was published. It approved it and named three incomplete texts: this report didn't tell the owner that the second list knows only people with a case, and step 8c didn't say where the reason of a failed start stands, or that a passing fault of the mail host looks like a changed answer. All three are corrected. A second agent looked at these corrections and at the later one for the code scan. The verdict on the exact version is recorded on the pull request.

## Known limits

- Everybody who came over from the first system is held by this source. That is meant to be so until the agreement and history sources can say more about them.
- A person who signed in the first system without ever having a case isn't in the list. The archive keeps only a fingerprint of such an address, made in a way that can't be compared.
- The mail host doesn't say how many entries there should be. A list that was cut short above the expected minimum, and still has the known mailboxes, passes.
- The fingerprints have no key, see the second decision above. Who may read the files is limited.
- An erasure reaches neither the first system's list nor its archive. That belongs to the third decision above.
- The new program's network isn't limited to the mail host's addresses yet.
- Neither program has run against the real mail host or the real archive. Of the mail host only the form of its answers was checked.
- A second confirmed address of an applicant isn't compared yet (`catalyst-v2-dy7.9.22`).
- The programs need exactly the Python version that document 141 pins. With an older build on the development computer the new program couldn't start a thread in its service. It refused and wrote nothing.

## Engineering efficiency

| Point | Evidence |
|---|---|
| Period and sources | The build: December 25, 17:18 to 20:53 UTC, from its commits, its test outputs and report 181. This session: from 23:29 UTC to the finished text, from its own log. Later times are on the pull request |
| Engineering time | The build: at most three and a half hours, beside the work on three other changes. This session: about 40 minutes to the finished text, most of it beside running tests |
| Agents | The build: 14. Four read the code, two worked on the design, four reviewed the result and four tried to refute the findings. This session: two. One read the whole change, one looked at the corrections after it |
| Review rounds | Three for the build. One in this session, with two short looks at the corrections after it |
| Local test runs | The build: three, 32 minutes together. This session: 403 tests in 5.4 minutes, the 164 document tests in 6.4 minutes in four parts side by side, and three trials in 5 minutes. The document tests ran three more times in full, because texts still changed after the reading and after the code scan |
| Avoidable repeats | The trial with real services needed four attempts. All three faults were in the trial: the key wasn't visible inside the container, this computer's older Python build, and more starts in ten seconds than the service manager allows. They cost about a minute of running time. The document tests were started twice before the texts were final. The hosted run had to start a second time: the code scan doesn't run on the development computer, and it found the line named above. Five older stand-ins on `main` have the same open finding (`catalyst-v2-6dt.32.8`), so a look at that list before the push would have saved it |
| What the plan saved | Four readings of the code, one design and one challenge came before the first line. The trial with the server's service manager found the fault in the key file before anybody set anything up |
| What was lost | The step for the server was written after the programs and needed several rounds, because it depends on step 8b. Two sentences about test results in the parked report were wrong and are corrected here |
| What the parking cost | No conflict in the programs. The lines in four other documents had to be written again, because the closeout had changed the text around them |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | The reader of this session took 3 minutes and 201,913 tokens. The rest isn't measured |

## PR handoff

Business acceptance: The identity source reads a fresh list of the mail host and one approved list of the first system. A missing, stale or changed list, or one below its minimum, holds the obligation and never clears it. The three suppliers accept the key as the service manager hands it over.

Verification: The lanes and the reviews listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None. No table and no setting of the running application changes. The producer's rules get a new number, so a pin from before the change is never accepted after it.

Privacy: Both lists hold fingerprints without a key and no address. Whether they get a key, how long the first system's list is kept, and what an erasure does to it, is decided by the owner before that list is put on the host. Synthetic data in the tests.

Release prerequisites: Guarded integration, an attested image, the owner's approval of the release and of the host change of step 8c, his four decisions named above, and a health report that tells somebody who is held on purpose from a fault (`catalyst-v2-dy7.9.23`).

Rollback and external effects: Merging sends nothing and starts nothing. The units are installed by hand only. The way back of step 8b removes them and puts back what was there before.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
