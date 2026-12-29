# 192. A member becomes active after a login-host outage closed the first setup round

## Owner report

**Update, December 28, 22:41 UTC.** The change was released with the deployment of
[report 193](193-AA-AACR-release-live-and-holders-attached.md), and the member who waited became active two minutes
later with no new link and no password change. The text below is the report as written before the release.

**Result.** A new member who signs both agreements and sets their password now becomes active even when the mail
host's login check failed once during setup. The change is small, tested with invented data and reviewed by two
independent specialists, with no blocking finding. It is not released: it goes out with the release that [report 191](191-AA-AACR-existing-mailboxes-kept-and-one-time-reconciliation.md)
is waiting for, on one owner approval for the exact deployment.

**What happened.** The closing read of session 191 found one new applicant on December 28 who had done everything:
both agreements signed, mailbox created, password set through the one-time link. The case stayed at provisioning,
and no staff item said why. The person is not one of the historical mailbox holders.

**Why.** After Catalyst sets the first password it checks that the mail host accepts it. That day the check could
not reach the mail host once. Catalyst did the right thing: it closed that setup round before any link or mail went
out, opened a second round with a new password, and sent the link. The member opened it. The activation step then
looks at the history of setup rounds and accepted a second round only when the first had expired unopened. A first
round closed by the outage was not on that list, so the activation waited for evidence that could never arrive.

**What the member has and lacks.** Their mailbox and password work, and they received their welcome, which in this
mode is the mail with the link. They lack only the active status in Catalyst. Nothing was sent twice and no
password was exposed: the first round never produced a link.

**The fix.** The activation step now also accepts a completed round whose previous round was closed only by the
login-host outage. Every earlier round must still be accounted for exactly once by its own record. A round with a
sent mail, a link, another closing reason, mixed reasons, an extra record or another recipient is refused as
before. The round before the outage round may itself be an unopened expiry or a cancellation for a missing welcome
template that was properly reissued; that is accepted on purpose and tested. Checked read-only against the real
record: with the corrected rule the waiting activation is accepted, and nothing else about the case holds it.

**After the release.** The waiting activation completes with no new link and no change to the person's password.
While it is still queued it runs again by itself. Its wait has a six-hour limit; past that it is held with a staff
item, and the existing release of held waits (`workflow/release_held.py`) puts it back once the corrected rule
accepts it. We read back the stage. The same applies to anybody this happens to before the release.

**How often.** Each brief outage of the mail host's login service at the moment of a first welcome would have left
one more finished member waiting. One person is affected today.

**Numbers at the closing read (16:30 UTC, December 28), read-only.**

| Measure | Start of session 191 | Closing read |
|---|---:|---:|
| Cases | 221 | 224 |
| Active members | 128 | 129 |
| Company mailboxes | 219 | 221 |
| Historical holders still holding their mailbox | 81 | 81 |
| Historical holders suspended | 2 | 2 |
| Forwarding rules | 15 | 15 |
| Finished members waiting for activation because of this defect | not known | 1 |

The two new mailboxes belong to new applicants who went through ordinary onboarding. No historical holder moved,
and none was suspended or deleted.

**Synthetic and real evidence, kept apart.** The proof that the fix works is synthetic: invented applicants in the
test suite, through the real welcome step, the real link page and the real worker. The real evidence is read-only:
the one waiting case, and the corrected rule evaluated on its record inside a read-only transaction. No real case
was changed.

**Open, with owner and date.**

| Item | Why open | Who | Next | When |
|---|---|---|---|---|
| Release | Needs the owner's approval for the exact deployment and one single-use restore exception | Owner | The release decision of report 191, now for the revision that includes this change | On his answer |
| The waiting member | Activation waits until the release | Agents | Read back the stage after the release | Day of the release |
| Three neighbouring histories that still wait | Same family, no live case, left out on purpose: a template cancellation followed directly by the opened round; a round cancelled after waiting out a long outage and then resumed; the one-time-password mode, which production does not use | Agents | Recorded in catalyst-v2-bbl.25.34 | Next session |

Names, the case reference, addresses and times of the person's steps are in the private companion of session 191.

## 1. Summary and business value

A person who did their whole part became stuck at the last internal step because of a short outage they never saw.
The fix removes that stall for every future member, without a manual step and without touching their password.

## 2. Scope and results

**In scope.** The entry condition of the activation evidence for a link round after round 0
(catalyst-v2-bbl.25.35), its tests and their register entry.

**Out of scope.** A round cancelled for a missing welcome template followed directly by the opened round; a round
cancelled after waiting the outage limit and then resumed; the one-time-password mode; any change to when a round
is closed or reopened. The first three are recorded in catalyst-v2-bbl.25.34.

**Stage reached.** Reviewed candidate; the pull request records the guarded merge. Not released.

## 3. Architecture and tradeoffs

The rule that recognizes a round closed only by the login-host outage already existed
(`provisioning.credentials._ended_only_by_login_outage`), and the receipt check already counted such a round. Only
the entry condition refused it first. The change widens that one condition. We chose this over a recovery command
for the waiting case, because a command would have to be run for every person after every outage, and over
reissuing the link, because that would make a finished member set a password again.

The condition stays strict: only an unopened expiry or an outage-only closure may stand directly before the opened
round. Nothing about delivery, reveal or the reissue bound changes.

## 4. Verification evidence

| Check | Result |
|---|---|
| New tests without the fix | `2 failed, 70 deselected` (the two journeys that must activate) |
| New tests with the fix, first version | `11 passed, 94 deselected` |
| Final tests: the thirteen new cases, the direct tests of the same proof, the register and the selection checks | `76 passed, 38 deselected, 36 warnings in 690.53s (0:11:30)` |
| Document readers on the final texts | Recorded in the pull request |
| Lint and format on the touched files | Pass |
| Read-only check on the real record | Refused by the live rule, accepted by the corrected rule; history bound, no hold |
| Independent review of the exact code commit | Two specialists, one on the evidence rule and one on the tests: both approve, no blocking finding. Their advisories were applied (two combined histories tested, one sharper refusal case, a narrower register statement) or recorded in catalyst-v2-bbl.25.34 |
| Hosted checks | Recorded in the pull request |

The database's own protections showed up in the tests: the runtime role may not edit or delete a history record or
change a round's recipient. Two refusal cases are therefore built another way, and a third was dropped because an
existing test of the same rule already pins its clause.

## 5. Issues and root causes

- **Root cause.** The outage-only rule was written to count setup rounds toward the reissue bound
  (catalyst-v2-9kg.125). The activation evidence took it into its receipt check, but its entry condition still named
  the expiry alone, so that branch was unreachable for the simplest history: outage, then opened.
- **Why no test caught it.** The outage tests ended at the count of rounds and at the one-time-password mode. No
  test ran outage, link opened, activation under the V2-records mode in one journey.
- **Why no alarm said so.** The wait is classed as temporary and opens a staff item only at its six-hour limit, so
  nothing pointed at it in its first hours.

## 6. Lessons learned

- A rule added to a shared check needs a journey test for each consumer, not only for the one that motivated it.
- A closing read of production after a long session is worth its few minutes: this was found there, not by a test.
- The database refusing a test's tampering is evidence of its protection; build the refusal case another way.

## 7. Operational impact and cost

No migration, no setting, no new command, no provider call, no mail. One finished member waits until the release. The cost
was one more hosted run and a later release candidate.

## 8. Rollback and validation

The change is one condition in one function. Reverting the commit restores the previous behaviour; a member already
activated stays active. After the release: read the waiting activation's result and the case stage, and release the
held wait if the limit passed first. No further mail goes to the member: in the link mode the welcome is the link mail.

## 9. Next steps

1. Release together with report 191's change, on the owner's approval for the exact deployment.
2. Read back the waiting member's stage.
3. Decide the three neighbouring histories in catalyst-v2-bbl.25.34.

## SDLC and CI/CD efficiency

- One small change on one branch after the previous pull request had merged; no extra worktree.
- The cause was confirmed on the real record read-only before any code was written, so the first change was the
  final one.
- The new tests were shown to fail without the fix. A first run lost three refusal cases to the database's own
  protections; two were rebuilt, one was dropped, and the run was repeated, about three minutes each.
- Local runs were the new tests and the direct tests of the same proof. A wider local run of three modules was
  stopped unfinished after about a quarter of an hour on a loaded machine, because the hosted run covers them. The
  full suite ran once, hosted.
- One review round by two specialists on the exact code commit, under two minutes; their advisories cost one
  more local run and no further round.
- Cost of finding it late: a second hosted run in the same session and a replaced release candidate. A journey test
  at the time of the outage rule would have cost a few minutes.

## PR handoff

Business acceptance: A member who signs and sets their password becomes active even when the login check failed once during setup. Nothing in production changed yet.

Verification: New tests shown to fail without the fix and pass with it, the direct tests of the same proof locally, one independent review round of the exact code commit by two specialists, hosted checks on the final revision and a read-only check on the real record.

Migration: None.

Privacy: Aggregates only. The person, the case reference and the times of their steps stay in restricted custody.

Release prerequisites: The owner's approval for the exact deployment and a restore receipt or a new single-use exception, as for report 191.

Rollback and external effects: Revert the commit. No provider call, message or record is created by the change itself; in the link mode an activation it allows sends no further mail.
