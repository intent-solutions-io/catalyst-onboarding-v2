# 193. The release is live and the mailbox holders are recorded on their cases

## Owner report

**Result.** The combined release you approved is live and verified. The one-time reconciliation ran the same
evening. 41 people who held a company mailbox outside Catalyst now each have one case that carries the mailbox they
already hold: the 40 entries of the work list and one more holder who confirmed their identity during the session.
"Recorded" is the code's term: the verified mailbox is recorded and confirmed on the case, so release can create no
second one. The attach event itself is written at activation. Five of the 41 are active members and have it. 25 have
received their NDA to sign. 11 start on December 30, when their old unsigned User Agreement requests lapse as you
decided. No holder was given a second mailbox, sent a new password or asked to apply again, and nobody was asked to
sign a valid agreement twice. Names, case details and the findings held privately are in the private companion for
you.

**Before and after.** "Before" is the live read at 22:05 UTC on December 28, shortly before your directive.
"After" is the closing read at 00:07 UTC on December 29. The 81 are the mailbox holders outside active membership from
[report 189](189-AA-AACR-company-mailbox-investigation.md).

| Measure | Before | After | Evidence |
|---|---|---|---|
| Production revision | `3d7b5d0` | `cab5bee` | Release record, health read |
| Total company mailboxes | 226 | 226 | Mail host list |
| Unique verified people with one case tied to their mailbox | 136 | 177 | Case register and mail host list |
| Active members | 134 | 141 | Case register |
| Original 81 with a final outcome | 7 | 14 | Private register, state column: active, closed, suspended or excepted |
| Original 81 with a status | 81 | 81 | Private register |
| Original 81 with a dated next action | 78 | 71; the other 10 are final and need none | Private register |
| Existing mailboxes recorded and confirmed on a case | 0 | 41; for the 5 active members the attach event is written too | Case events: 41 record events, 5 attach events |
| Existing agreements credited | 0 | 30 documents of 25 people | On-file records: 40 before, 65 after |
| Signed User Agreements not yet credited | 27 | 2 | Private register |
| NDAs issued by the steps of this report | 0 | 26, all 26 links sent: 25 holders, one listed case | Case events |
| User Agreements issued | 0 | 1 | Signing service record |
| Memberships completed by this session's acts | 0 | 7 | Case register |
| Duplicate questions settled | 6 of 16 | 9 of 16 | Private register, duplicate sheet |
| Access reversibly restricted | 0 | Obsolete training-site accounts, and access changes made on request | Receipts |
| Outstanding identity questions (of the 81) | 26 | 25 | Private register |
| Waiting on the person (of the 81) | 3 | 29 | Private register |
| Waiting on Intent Solutions (of the 81) | 45 | 13, all dated December 30 | Private register |
| Outstanding owner decisions | 6 | 0 of the six; 2 small acts and 1 new question, put to you privately | This report |
| Outstanding counsel decisions | 3 | 3, request dated January 4 | This report |

The mailbox total did not move between the two reads. It is higher than the 218 of report 189 because new members
finished ordinary onboarding since then. The five mailboxes created between 16:30 and 22:05 UTC on December 28
were checked one by one: each belongs to a new member, none to a holder. Beside this work the session admitted one
applicant on a complete answer under your standing decision; they received their NDA. That
NDA is not counted in the table.

Of the 16 duplicate questions, five confirmed pairs and 11 candidates, three were settled in this session: two
were matched to their one case and closed, and one was settled by the holder's own answer. Seven stay open: one is
decided and dated December 30, two wait for the person, four are identity questions already asked. The
second agent also noted five weak resemblances between work-list entries and other people's records. They are
information only and unresolved; nothing was merged on a similar name or address.

The 14 final outcomes among the 81 are six active members and eight closed or excepted records.
The other 67 are not counted as resolved: 25 have their NDA to sign, 11 start on December 30, 25 have an open
identity question, and six wait on one step each: two mailboxes of one decided case on December 30, three
follow-ups due January 8, and one open User Agreement request.

**Decision 1, the release.** Deployment `20261228T190000Z-cab5bee-r1` ran from 22:33:00 to 22:39:23 UTC. All four
services run the approved image. Three migrations applied and none is pending. Health shows the same five standing
codes as before, the public page answers, and the backup taken inside the window completed. The exception for the
missing restore-drill receipt was used once and ended with the window. Before the release the last backup was
checked for freshness, integrity and storage identity, and a late-copy alarm was traced and cleared. The off-host
copy of the backup taken inside the window is NOT VERIFIED. Two finished members whose activations had waited for
the two fixes of reports 191 and 192 became active within three minutes of the release, with no new link and no
password change.

**Decision 2, the three listed cases.** The allowance is in force for exactly three cases and ends on March 31,
2027. The health command reports both. Each case has its next step or its closing step under the ordinary rules:
one received its NDA, one waits on the person's own signature and received nothing new, and one closes by itself
after the ordinary quiet period, with the ordinary closing note, unless the person answers. Nothing was asked again.
The details are held privately.

**Decision 3, the letter.** 24 of the 35 people received the approved letter, one recipient per message, from the
onboarding support address. Each was revalidated first: none had written to the two onboarding mailboxes since
December 20, none had bounced, none had withdrawn or was under a hold. Every message was accepted and has one Sent
copy, the exact recipient and the approved text with the one sentence your directive required, that nobody needs to
apply again. The letter says that access is suspended, reversibly, after 14 days of silence: for these 24 that day
is January 11. The other 11 receive it on December 30, because a letter is sent only when that person's signing
step can start.

**Decision 4, the training site.** Obsolete accounts were deactivated, reversibly. Accounts and history are kept,
and the other accounts stay active. No mail or Catalyst credential was changed and no reset mail went out.

**Decision 5, separate mail credentials.** The inventory is complete and nothing was changed. The next step needs
one act by you. The findings and the plan are held privately (catalyst-v2-bbl.35).

**Decision 6, counsel.** Three matters are held for counsel. A request goes on or after January 4, with a copy to
you.

**The reconciliation in order.**

1. An independent agent with its own staff account rebuilt the work list from the evidence and agreed with all 40
   entries. One more person of the reviewed group has a signed NDA and no User Agreement. The command refuses that
   combination, so they are not among the 41 and are handled individually below.
2. Five people with both agreements on file went first: recorded, confirmed by the second agent, started. All five
   are active. The check afterwards found no mail, no setup link and no provisioning attempt for them.
3. The other 35 were recorded and confirmed the same way. 20 hold a signed User Agreement: it is credited, they got
   the letter and then the NDA. Four of the 15 with nothing signed got the letter and the NDA. The second agent
   found 11 old unsigned User Agreement requests among those 15, two more than my own match; all 11 are held.
4. One more holder confirmed their identity during the session. The second agent checked the evidence. They were
   recorded, confirmed and started, and received their NDA the same hour.

**One case handled individually.** For one case a User Agreement was issued and sent by the existing manual procedure,
because Catalyst has no operation that issues a User Agreement alone (catalyst-v2-bbl.23.6). The valid NDA is kept.
The text of the generated document was compared with the approved template and is identical. Your approval at
signing completes it. No code was changed for this one case.

**Closed cases.** Cases decided for closure were closed through the ordinary screens, not paused. No open item
remains and nothing was deleted.

**One decision I took myself.** The reconciliation command reads a completed earlier agreement only when its
envelope is named in a production setting. The work list needed 29 more of them, and one for the case handled
individually. I added them through the existing reviewed configuration procedure, read-only at the signing service,
with a recorded way back for each step. It affects no person. The defect and the removal of these entries are
recorded in catalyst-v2-bbl.23.7.

**Permissions.** Two named agent accounts did the work: one recorded, the other confirmed, and neither approved its
own entries. Every temporary role is revoked, the second account's password is disabled, no staff session is open,
and the audit reports that every membership and permission matches its latest grant record. Your own sign-in was
never used.

**What happens next, by date.**

| Date | Step | Who |
|---|---|---|
| December 30, after 05:30 UTC | Confirm the 11 old requests expired unsigned, send 11 letters, start 11 NDAs | Engineering agent |
| December 30 | Recheck the thread, then complete one decided duplicate-mailbox case, letter and NDA | Engineering agent |
| December 31, January 4, January 7 | Reminders to the holders asked on December 28 to confirm their mailbox | Engineering agent |
| January 4 | One request to counsel on the three held matters, copy to you | Engineering agent |
| January 8 | Follow-ups to the people asked individually on December 28 and to members whose access is unconfirmed; no unsolicited reset | Engineering agent |
| January 11 | Disposition of holders who stayed silent, including the 24 who got the letter: reversible sign-in suspension only | Engineering agent |
| January 13 | The same for the 11 whose letter goes out on December 30 | Engineering agent |
| Next scheduled copy | Confirm the off-host copy of the in-window backup | Engineering agent, or you: it needs access this session did not have |
| When it is signed | Your approval of the one manual User Agreement | You |
| When convenient | One provider setting | You |

None of the dated steps runs by itself. Each needs a session on that day. Timers set in the working session start
them while that session stays open; catalyst-v2-bbl.23.8 and the checkpoint carry the procedure for a new one. I
did not build a scheduler for a finite group.

**Milestone 2.** It can resume with catalyst-v2-dy7.9.17 after your audit of this session. The dated steps above are
short operations and do not need the development slot.

**The temporary command.** It is not ready for retirement. It is still needed on December 30, for the case
handled individually, and for any holder who confirms their identity while the dated steps run, to January 13. Removal stays with
catalyst-v2-bbl.23.3, together with the setting entries named above.

## 1. Summary and business value

The owner's directive asked for outcomes for people, with no further investigation and no new system. One evening
moved 41 holders from "mailbox without a case" to one case each, completed seven memberships, sent 26 NDAs and
closed, for every holder recorded on a case, the exposure that made agreements for holders unsafe. Holders with an
open identity question are not recorded yet and stay outside the signing path. The remaining work is dated and
assigned.

## 2. Scope and results

| Item | Result |
|---|---|
| Release of `cab5bee` | PASS, verified |
| Allowance for three listed cases | PASS, scope verified by the health command; each case has a dated or pending next step |
| One-time reconciliation, 41 people | PASS for 30 started, 11 recorded and dated December 30 |
| Explanatory letter | 24 sent, 11 dated December 30 |
| Training-site accounts | PASS, obsolete accounts deactivated, reversible |
| Separate mail credentials | Inventory PASS; next step waits on the owner |
| Counsel matters | HELD as directed |
| Code changes | None |

No application code, test, migration, workflow or dependency changed. The repository changes are this report, the
status page, the register, the index, the changelog and one dated update line each in reports 191 and 192.

## 3. Architecture and tradeoffs

Nothing was added to the system. The reconciliation used the temporary command of
[report 191](191-AA-AACR-existing-mailboxes-kept-and-one-time-reconciliation.md) and the existing one-case
commands. The staff screens served the individual closures. The three listed cases use the reviewed setting that
report 191 shipped empty.

Two choices deserve a line. The 11 people with an old open User Agreement request were recorded and confirmed now
and are started later, so their mailbox is protected against a second one today while no contradicting request
goes out. The person with only an NDA received a manual envelope and not a code change, because a change to how
Catalyst refers to an earlier NDA needs counsel's approval of the wording.

## 4. Verification evidence

| Claim | Evidence | Status |
|---|---|---|
| Production serves `cab5bee` | Image digest on all four services, health read after the release | PASS |
| No pending migration | Migration listing in the release record | PASS |
| Work list is right | Independent rebuild by the second agent: 40 of 40 entries agree | PASS |
| 41 mailboxes recorded and confirmed | 41 `existing_mailbox_recorded` events, 41 confirmations by the second account; 5 attach events, one per active member | PASS |
| No second mailbox | Read-only check after each step: 0 credential setups, 0 provisioning attempts for the 41; mail host count unchanged at 226 | PASS |
| 26 NDAs issued and sent | 26 issue events and 26 link-sent events | PASS |
| Letters | 24 receipts: accepted, one Sent copy, exact recipient, exact text | PASS |
| Allowance scope | Health reports three listed cases, in force, until 2027-03-31 | PASS |
| Training-site state | Counts before and after in the receipt; every listed account inactive | PASS |
| Permissions | Audit after the last revocation matches the grant records | PASS |
| Restore drill | Not run; single-use owner exception for this deployment | NOT RUN |
| Off-host copy of the in-window backup | Not yet checked | NOT VERIFIED |
| Hosted checks for this report | Documentation lane on the pull request | NOT RUN when this text was written; the pull request carries the result |

All named evidence is in restricted custody. This repository holds aggregates only.

## 5. Issues and root causes

- **The command could not read earlier envelopes.** It trusts only envelopes named in a setting, and the
  morning trial ran before the release, where that check did not run. Found at 22:49 UTC by the first dry run on
  production, which refused 25 of the 40 entries. Fixed for this run by configuration: 29 envelopes were named. Recorded as catalyst-v2-bbl.23.7.
- **My match of old open requests was short by two.** I matched by one address form. The second agent matched by
  every address and name form on record and found 11. The larger set was held. Without the independent rebuild two
  people would have had two open User Agreement requests.
- **A generated agreement differs from its template byte for byte.** The signing service writes a new file for
  each envelope, so the script's hash check stopped after creating the draft. The extracted text of both documents
  is identical, which is the comparison the earlier manual cases used. Nothing was sent before that comparison.
- **Named rows reached my own terminal several times** while reading mail and results. Nothing left the private
  session.
- **The first draft of this report said too much.** The disclosure review found case histories, counsel detail and
  descriptions of open weaknesses in it. They were removed before anything was pushed and are in the private
  companion. The independent verification found nine wrong or loose statements and, on its second pass, eight smaller
  ones; all are corrected here.
- **One check could not be run.** The keyed comparison against erasure records needs a key this session does not
  hold. The plain comparison by address and name found no match. The keyed check stays open in
  catalyst-v2-bbl.23.2, due before the command is removed.

## 6. Lessons learned

- A trial before a release proves the list, not the command. The first production dry run is the real trial.
- A second agent that rebuilds from evidence finds what a reviewer of my list would not.
- Closing a finished case leaves nothing to flag. Pausing it does not.

## 7. Operational impact and cost

Production restarted twice more after the release, for two setting changes of about 20 seconds each; the web
process answered and the worker heartbeat was at most one second old after each. 26 signing reminders are now scheduled by
the ordinary workflow. No new mailbox, credential or service exists. Provider cost is unchanged.

## 8. Rollback and validation

- Release: the previous image and the pre-deploy backup are recorded in the release record.
- Each setting change: one command restores the previous file, kept beside the current one.
- Training-site accounts: one field per account, listed in the receipt.
- A recorded mailbox on a case: the one-case command clears or detaches it.
- Sent letters and issued NDAs cannot be unsent. Each went to one revalidated person.

## 9. Next steps

The dated table in the owner report is the plan. Open Beads: catalyst-v2-bbl.25.29 (this work, open until January
13), catalyst-v2-bbl.23.2 (the run), catalyst-v2-bbl.23.8 (the December 30 group), catalyst-v2-bbl.23.3 (removal),
catalyst-v2-bbl.23.6 (User Agreement alone), catalyst-v2-bbl.23.7 (envelope reading and the setting entries),
catalyst-v2-bbl.35 (separate mail credentials), catalyst-v2-bbl.30 to 32 (permanent controls).

## SDLC and CI/CD efficiency

| Question | Answer |
|---|---|
| Local checks | Markdown and index checks, the five document test modules, a secret scan and a comparison of the added text with every private name, address and reference |
| Full suite run locally | No. No code changed |
| Reviews | For the run: one independent verification of the work list and of every confirmation, by a second agent with its own account. For this report: one accuracy review against the private evidence and one disclosure review |
| Hosted runs | One planned, the documentation lane on the pull request |
| Rework | Two: the first production dry run refused 25 entries, fixed by configuration in seven minutes; the report was rewritten once after its two reviews |
| What would have been faster | A dry run of the command against production settings before the owner's approval was sought |

## PR handoff

| Field | Value |
|---|---|
| Bead | catalyst-v2-bbl.25.29 |
| Branch | `docs/catalyst-v2-bbl.25.29-release-and-reconciliation-report` |
| Change | This report, status page, register 090, index, changelog, one update line each in reports 191 and 192 |
| Code | None |
| Status | Awaiting independent acceptance by the owner's audit |
