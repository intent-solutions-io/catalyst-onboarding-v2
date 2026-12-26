# The alarm tells known people from a fault

December 26, 2026 UTC • catalyst-v2-dy7.9.23 • [prior evidence](182-AA-AACR-two-lists-that-show-who-is-already-known.md)

## Owner report

**No applicant advances with this change, and nothing of it is live. It is the third piece of the work that has to be finished before March 31, 2027, so that onboarding doesn't stop that day.**

From April 1, 2027 the system asks seven sources about a person before it writes to them or sets something up for them. If one of them knows something that speaks against the step, the step waits. For members and for people from the first system that is intended, and for many of them it is for good. Until now a source that held such a person ended its run with an error, and the health report called the source broken. The first such person would have kept the alarm on for good, and a real fault would have looked exactly the same. None of the seven sources has run on the server yet, so this alarm has never gone off.

Now the health report tells the two apart:

| What happens in a run | How the run ends | What the health report says |
|---|---|---|
| Nobody is held | Well | Nothing |
| Somebody is held because something is known about them | Well. The run's own line says how many and why, never who | Nothing |
| A source can't read its evidence, the evidence is broken or out of date, or a setting that it compares is missing or different | With an error | Names the source |
| Both at once | With an error | Names the source |

Nothing changes for the person. Whoever is held gets nothing from the system until the question is settled, and a step that has waited for six hours still comes to Bob.

**Three more faults showed up in a trial**, in which the programs ran as real services under the version of the service manager that the server has. No test had noticed them, because the tests never start the services themselves. All three are corrected here:

1. The source that reads our own records couldn't open its own directory. It would have held everybody.
2. The health report would have called every source out of date after every good run, even with nobody held. The service manager forgets a run that ended well as soon as it is over, unless another service names it.
3. The health report would also have called a healthy source out of date whenever it looked in the middle of a run. In the trial that happened in 6 of 7 looks. Now it waits until the run is over, and looks again when the next one began meanwhile.

On the server the first two would have stopped the set-up halfway, and the third would have sent false alarms from then on. A server on which the first steps of the set-up are already done would also have kept the older files. The instructions now say how to replace them, and they compare every installed file with the release before the first run.

**The independent review led to one more gap in the instructions.** Two of the services need the settings file of the running application, and the instructions didn't say so. Without that file everybody's signing steps and every new mailbox would have waited from April 1, 2027 on. Now the instructions name the file, and a check shows that both services have the same one. If it is missing, the health report names the source as soon as somebody waits for one of these steps. An outdated file isn't noticed in every case, so a release that changes the file has to give it to both services as well.

**One date to keep in view.** One of the sources can't vouch for the letter with the link to the User Agreement yet. Until March 31, 2027 a temporary rule covers that letter. After that day everybody's User Agreement would wait there. No alarm would report it, because a hold of this kind counts as expected. It would only show in the cases that come to Bob after six hours. The piece that closes this gap is planned (`catalyst-v2-dy7.9.17`) and has to be finished before that day.

**Also done, at the owner's request:** the message about a missing Python version on the development computer. That version is installed again, and the script that picks the tests finds it by itself now.

**Decisions.** None today. The four decisions in [report 182](182-AA-AACR-two-lists-that-show-who-is-already-known.md) are still open. They are needed before the set-up on the server.

**What comes next.** Three of the seven sources can't collect anything yet. The history of the first system and the list of members come next, in one change (`catalyst-v2-dy7.9.1`, `catalyst-v2-dy7.9.4`), then the mailboxes (`catalyst-v2-dy7.9.5`). After that comes the set-up of all sources on the server, which needs the owner's approval. The owner has nothing to do now.

## What was built

| Part | What it does |
|---|---|
| `workflow/onboarding_sources.py` | Two closed lists, 33 reasons that are expected and 12 that are a fault. A run's line has a new number, `faults`. Only a fault ends the run with an error. In each request the evidence is checked for faults before any record in it is judged |
| `workflow/onboarding_receipts.py` | The assembler puts the seven answers together. It reads all of them before it says that one is missing, so a broken source is no longer hidden behind one that only held |
| `catalyst_onboarding_cycle`, `workflow/onboarding_nda.py` | The source that reads our own records. "This case isn't at this step" is an expected hold. A database that doesn't answer, a denied read or a record that exists twice is a fault. So is a setting of the signing steps that differs from the discovery's, a missing signing account or company address, and another release mode than the automatic one. The service's log names the kind |
| `workflow/onboarding_agreements_capture.py`, `workflow/onboarding_correspondence_capture.py` | Two collectors. They write down what stops one person, where they refused before. Two findings are faults with a name of their own: a signed agreement whose stored file doesn't match, and an agreement record of the first system that nobody can place |
| `catalyst-onboarding-source-cycle.service` | The service that runs every minute names every service it starts. That is enough for the service manager to remember when each one last ended |
| `app-health-report.sh` | The health report waits for the end of a run under way, and reads once more when one began during the reading. It waits at most 140 seconds in all. While a service runs, the service manager shows neither the end nor the result of its last run |
| `catalyst-onboarding-source@django_history.service.d` | The source that reads our own records sees its own directory, like the other six |
| [Request 141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md), steps 4, 5 and 8 to 10 | Every reason with what it means and what somebody does about it. The set-up passes with "no fault, and every hold explained", and no longer with "every run succeeds". Step 4 brings a server with older files up to date and names the settings file that two services need. Step 9 names every installed service, starter and health report that isn't this release's |
| `scripts/select_tests.py` | It hands over to Python 3.14 when an older one starts it. The rest of its changed lines are the formatter's |

**Another way was possible:** leave the programs as they were and teach the health report to read each source's line, or let the service manager accept a second exit status. The program decides instead, because it alone knows the reason. The health report only learned to wait for the end of a run, and the script that runs every minute stays as it is.

## Verification

| Check | Where | Result |
|---|---|---|
| The seven sources, the assembler, the run every minute, the source that reads our own records, the three collectors and the roles in the database | Here | 1,224 of 1,224 passed in 9 modules |
| The five modules that read documents, among them the test that binds the two tables of step 9 to the program | Here, final texts | 167 of 167 passed |
| Other modules that use the changed code or read the changed texts | Here | 538 of 538 passed in 9 modules |
| Seven sources, assembler, run every minute and health report as real services under the server's version of the service manager, in containers without a network, with invented people | Here, beside today's `main` | 37 of 37 points as expected. This version, put on a server that already has the files of today's `main`: the comparison names the three older ones, and the commands of steps 4 and 8b replace them. Two known people and a new one raise no alarm, and the new person gets the only clearance. Five different faults among them end the run with an error, and the report names the source each time. It also stays right when it looks in the middle of a run, and when a run begins while it reads. Today's `main`: the report calls every source out of date after good runs and healthy sources out of date during a run, one source can't open its directory, and known people look like a fault |
| The commands of steps 4 and 9 (a) as printed | In the same trial | All 16 services listed, none failed, and the two services that need the settings file name the same one |
| The complete suite, hosted | | It hadn't run when this report was written. It has to pass on the exact head before the merge, and the result is recorded on the pull request |
| Production | | Nothing was changed there |

**Review.** One agent that had no part in the change read the whole of it before it was published: the programs, the service files, the instructions, the tests and all texts, against every acceptance criterion. It also ran 1.2 million generated cases through the old and the new rules of the sources, and nobody whom the old rules held passes the new ones. It approved the change, found nothing that would do harm, and named three corrections and two notes. All five are part of this version:

- A run that begins while the health report is reading could still raise a false alarm. The report now reads once more in that case.
- A missing release mode would have looked as if every new mailbox were not at its turn. It counts as a fault now. Following this up showed that the instructions didn't name the settings file.
- The known limits left out a signed agreement whose stored file and records are both gone.
- One line of the reason table didn't say where the setting of the source of our letters stands, and a comment in a service file promised slightly too much.

The same reader then looked at these corrections, and once more at the corrections to those. Only texts and one test changed. This report had promised that every wrong setting is noticed, and the instructions left out what to do when a release changes the settings file and when the release mode is switched back on purpose. The first answer to the last point was wrong, and the reader found that too. The verdict on the exact version is recorded on the pull request.

## Known limits

- A wrong setting can make people wait and still look expected. Four cases are known. The discovery and the source that reads our own records point to different databases. Both have the same outdated settings file: they are compared with each other and not with the running application, so another company address, for example, goes unnoticed. Only one of them has an outdated file, and what differs are the details that a person has to give before an agreement, or the agreements taken over from the first system: nothing compares those. Or both files of the agreements source name the same outdated version. Step 4 gives both services the database and the settings file of the running application, and asks for the new file in both when a release changes it. The set-up asks for an explanation of every hold, and a step that waits for six hours comes to Bob.
- The sources give the evidence for a new mailbox only in the automatic release mode, which is the one in use. In the other mode nobody could get a mailbox from April 1, 2027 on, not even by hand. The instructions say so.
- A signed agreement whose stored file and records are both gone, for instance after a restore, looks like one that was never stored. That is an expected hold, so no alarm reports it. The runbook says what to compare after a restore (step 8b).
- The link to the User Agreement is an expected hold until `catalyst-v2-dy7.9.17` is built, see above.
- A collector that nobody asks about anybody ends well, even if it couldn't have read its input.
- Cases that the discovery leaves out by itself are only counted in its own line.
- As long as the timer is off, the service manager still forgets good runs. In step 9 the program's own line is the proof that it ran.
- The trial has no database. The discovery, the collectors and the source that reads our own records ran there as real services, with stand-ins that open and write the same files as the real programs. The tests run those programs against a real database.
- Nothing has run on the server.

## Engineering efficiency

| Point | Evidence |
|---|---|
| Period and sources | December 26, 01:53 to about 05:30 UTC, up to the last local test run, from the session's own log, its test outputs and its trials. Later times are on the pull request |
| Engineering time | About three and a half hours, most of it beside running tests and trials |
| Agents | One, the independent reader. The engineering agent did everything else itself |
| Review rounds | One, with three short looks by the same reader at the corrections |
| Local test runs | The 23 modules that the change reaches, twice: 1,922 tests on the version that was read, and 1,929 on this one. Each time in three parts side by side, about 17 minutes. Before that only the modules in work |
| Avoidable repeats | A new test left its settings behind for the next ones, so a module of 8 minutes ran again. The trial ran ten times. It grew with each fault it found, and some runs failed through the trial itself: wrong expectations, a time limit that was too short beside running tests, and a helper in a folder that allows no programs |
| What the trial saved | It found the three faults of the owner's part before anybody set anything up. Each of them would have held everybody or raised false alarms, and no test had seen one |
| What the review saved | A false alarm in about one look of a hundred, and a set-up that would have ended with every signing step held |
| What was lost | The document tests ran once before the texts were final. Two runs of the 23 modules were stopped, after eight and after four minutes, because they had started beside a look of the reader that still changed the texts |
| Not run here on purpose | The complete suite. The hosted run of the exact head does it |
| Billed cost and agent compute | The reader took 12 minutes and about 337,000 tokens for the first reading. The rest isn't measured |

## PR handoff

Business acceptance: A run in which people are held only for one of the closed, expected reasons ends well and says how many and why, never who. A source with a fault ends with an error and is named by the health report, also when known people are held in the same run. The runbook lists every reason with what somebody does, and the set-up passes with "no fault, and every hold explained".

Verification: The tests, the trial and the review listed above for this revision, and the hosted checks of the exact head, recorded on the PR.

Migration: None. No table and no setting of the running application changes. The rules of two collectors get a new number, so a pin from before the change is never accepted after it.

Privacy: No new data. The run's line has counts and fixed reasons, and the log of a fault has only the kind of error, without a name, an address or a case. Synthetic people in all tests and in the trial.

Release prerequisites: Guarded integration, an attested image, and the owner's approval of the release and of the set-up on the server. The four decisions of report 182 stay open. The three sources that can't collect anything yet come first (`catalyst-v2-dy7.9.1`, `catalyst-v2-dy7.9.4`, `catalyst-v2-dy7.9.5`), and so does the link to the User Agreement (`catalyst-v2-dy7.9.17`).

Rollback and external effects: Merging sends nothing and starts nothing, because none of the sources is set up on the server. Reverting the commit brings back runs that end with an error for every held person. A hold still publishes nothing in either version.

Later receipts, including the merge commit and the release, are recorded on the PR and in the shared Bead.
