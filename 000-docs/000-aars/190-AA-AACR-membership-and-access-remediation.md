# 190. What changed for the 81 mailbox holders, and what still blocks them

## Owner report

**Result.** All 81 holders outside active membership now have a status, a next action, a responsible party and, where
something is open, a follow-up date. None of the 81 moved to a new stage. Finishing onboarding would normally
give an existing holder a second mailbox, because Catalyst V2 does not recognize the first one. We found this before sending any agreement and
stopped there.

| Measure | Before | After | Verified change |
|---|---:|---:|---|
| Company mailboxes | 218 | 219 | One new person signed both agreements. V2 then created the mailbox in the ordinary way |
| Active members | 127 | 127 | None. The new person is in setup |
| Mailboxes outside active membership | 81 | 82 | The original 81, plus the new person in setup |
| Of these, without a direct case reference | 78 | 76 | Two match cases that already existed |
| Without both recorded agreements | 75 | 75 | None |
| Open and without both agreements | 72 | 72 | None |
| Signed User Agreements not attached to a case | 27 | 27 | None |
| Confirmed duplicate pairs | 5 | 5 | None merged. Three holders were asked |
| Candidate pairs | 11 | 11 | Five are covered by a question to the person or a colleague |
| People waiting for a company decision | 4 | 3 | One admitted. One waits for a missing step, the others for advice |
| Unconfirmed access outcomes | 2 | 2 | No answer yet |
| Agreements issued through this work | 0 | 1 | One NDA after an admission |
| People moved forward in the workflow by this work | 0 | 1 | The same person |
| Mailboxes newly secured or suspended | 0 | 0 | No case met the approved conditions |

The start is December 28, 05:49 UTC and the end 06:14 UTC. Except for the first and third rows, the counts describe the
original 81 or the group named in the row.

**What was done**

- Two replies that had waited without a case were linked. One led to an admission under the owner's standing permission.
- Seven people received an individual question about a second mailbox, a legal name, a forwarding path or who still
  takes part. Each message has a provider acceptance and one matching Sent copy. None is answered yet.
- The mailbox tool now also refuses a mailbox that exists already.
- Obsolete setup material was reviewed. The details are private.
- Authorized exceptions are recorded privately, outside membership counts and distributions.

**What was not done**

- No agreement went to an existing mailbox holder, because of the second-mailbox defect (catalyst-v2-bbl.25.30).
- No mailbox was closed for missing activity. The mail host does not report sign-ins, and the approved inactivity rule covers
  applications, not mailboxes. Two mailboxes that were suspended before remain suspended.
- Twelve unsigned requests are left to lapse on December 30, as the owner decided. No reminder or second request was sent.
- The 14-day schedule for holders has not started. Its clock would run against people while the obstacle is ours.

**Decisions and recommendations**

| Decision | Recommendation | Action |
|---|---|---|
| Lock mailboxes with no sign of use, reversibly and with contents kept | Approve | Answer in the private report |
| Pause the one open case where a signature would create a second mailbox | Approve until the defect is fixed | Answer in the private report |
| Remaining private points on exceptions and old material | In the private report | Answer in the private report |

The private companion holds the named register, separate work lists, evidence and the full decision wording.

## 1. Summary and business value

The company now knows for each holder who has to act next. It also avoided issuing second mailboxes to people who were
only asked to finish their paperwork.

## 2. Scope and results

| Status of the 81 | Mailboxes |
|---|---:|
| Waiting for the company | 41 |
| Identity or continued participation to confirm | 28 |
| Waiting for the person | 7 |
| Exception, closed or suspended | 5 |
| **Total** | **81** |

The 78 mailboxes without a direct case reference were checked in both directions against every V2 case, by address,
address history and full name. Two match existing cases: one by a personal address, one by full name and a contact shared with the
other mailbox, which the holder still has to confirm. No case was found for the others. One of the three references counted
earlier rests on a name only and is unproven. No link was recorded and nothing was merged on these matches.

## 3. Architecture and tradeoffs

Catalyst V2 stays the only membership record. The earlier workbook was used as evidence. We chose to hold agreements until
the defect is fixed over sending them now, because a second mailbox and a second first password would be harder to undo than a delay.

## 4. Verification evidence

- A snapshot at the start and one at the end compared mailboxes, forwarding, cases and signing requests.
- The admission was read back: decision, NDA issue and link delivery to the mail server followed within a minute.
- The staff session for each entry was closed and the permission audit was clean.
- The mailbox tool passes 37 tests with a simulated host. Two deliberate faults each made a test fail.
  An independent reviewer approved the exact commit, as recorded in the pull request
  ([intent-os PR 1140](https://github.com/intent-solutions-io/intent-os/pull/1140)).
- An independent recount of the totals and a disclosure comparison are recorded in this report's pull request.

## 5. Issues and root causes

| Issue | Cause | Tracker |
|---|---|---|
| Existing holders would normally get a second mailbox | The release step takes the next free name when an address exists | catalyst-v2-bbl.25.30 |
| Signed agreements cannot be attached | The guarded attachment waits for its recorded prerequisites | catalyst-v2-dy7.11.15 |
| A complete answer cannot be credited | The question was sent as a letter outside the case | catalyst-v2-bbl.25.31 |

## 6. Lessons learned

- Test what completion does before asking people to complete something.
- A tool that relies on another system to refuse should ask that system first.
- Missing evidence of use is a reason to ask, not proof that a mailbox is abandoned.

## 7. Operational impact and cost

One case advanced through V2. Seven individual messages were sent. No distribution was sent, and no membership, mailbox or
forwarding path was changed by this work.

## 8. Rollback and validation

Reverting this record changes nothing in production. The tool change can be reverted alone. The admission follows
the ordinary withdrawal and closure rules.

## 9. Next steps

1. Fix catalyst-v2-bbl.25.30 first. It unblocks most of the 41 people who wait for the company.
2. Fix catalyst-v2-bbl.25.31, then build catalyst-v2-bbl.30, catalyst-v2-bbl.31 and catalyst-v2-bbl.32.
3. Then start the 14-day schedule, one person at a time.
4. catalyst-v2-bbl.23, catalyst-v2-bbl.25.29 and catalyst-v2-dy7.11.15 stay open for the owner's audit.

## SDLC and CI/CD efficiency

- One lead did the work, with one reviewer for the tool change and one for this record.
- The first review of the tool change found two untested faults. Both now have a test.
- Only Markdown changed in this repository, so the documentation lane applies. The tool change ran the intent-os checks.
- The pull requests carry the hosted run times. The first intent-os run was replaced by the corrected commit, and the
  second waited several minutes for a free runner.
- MiniMax was asked for invented test cases. The request timed out and was not needed.

## PR handoff

Business acceptance: Each holder has a status and a next action. The blocking defects are named and tracked.

Verification: Independent recount, document checks, disclosure comparison and review of the exact commit.

Migration: None.

Privacy: Aggregates only. Names, addresses, case references and messages stay in restricted custody.

Release prerequisites: None. No application code changed.

Rollback and external effects: Reverting the documents does not recall the messages or the admission.
