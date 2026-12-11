# 146-AA-AACR — Incident: withdrawn applicants received an automated User Agreement reminder

| Field | Value |
|---|---|
| Lane | Full (incident) |
| Incident bead | `catalyst-v2-bbl.18` (P0) under `catalyst-v2-bbl` |
| Reported | 2026-12-11 by the owner |
| Serving revision | `cedaaf7` (web, worker, fetcher) |
| Engineering corrections | PR #312 (`815a77e`), PR #313 (`e383576`) |
| Status | Engineering complete and merged; **not deployed**. Operational containment done; operational follow-ups and the legal matter remain open |

Restricted evidence (case state before containment, the case lookup, the legal handoff draft) is kept in the owner's
private incident store with SHA-256 digests. This report carries no case references and carries no applicant data,
correspondence or agreement content.

## 1. Summary and business value

Two related applicants told the owner, in correspondence with the owner's own mailbox and outside the onboarding
mailbox, that their applications were withdrawn and that they wanted their signed NDAs terminated; the instruction
for the second applicant came through the first. Catalyst never recorded the withdrawal or the pause agreed in
between, so five business days after the User Agreement was issued its own signing reminder sent the User Agreement
link again to both. One reported it. One case is now withdrawn; the second is paused while authority to act for
that person is decided. Containment used only native services; the population audit found a
related, wider failure (replies with pre-signing questions left unanswered and unowned while reminders and lapse
notices stayed queued) and contained it too. Two engineering corrections merged the same day. The business value is
trust: an applicant who has said no, or who is waiting on us, must not be chased by automation.

## 2. Scope — planned, completed, deferred

**Completed (verified):**

- Trace of the offending message from origin to delivery (Section 5).
- Containment through native services, attributed and reasoned (Section 7).
- Read-only population audit (Section 4).
- PR #312: automatic applicant-facing follow-ups hold while a person owes the applicant a reply; orphaned replies are
  re-owned; health anomalies for unowned replies and long holds.
- PR #313: an owner-only, dry-run-first command to record a pause or withdrawal received outside the onboarding
  mailbox, attributed to an owner command.
- A restricted legal handoff draft for counsel (not sent; the owner sends it).

**Open:** `bbl.18.1` counsel's determinations (reserved); `bbl.18.2` whether the second case may be withdrawn on the
first applicant's instruction (reserved); `bbl.18.3` and `bbl.18.4` answering the unanswered pre-signing questions,
then lifting the protective pauses; `bbl.18.7` journal the instruction evidence event; `bbl.18.8` database resume
guard for owner-command pauses; `bbl.17` the stale-collector reminder race (found earlier the same day by the
read-only production census for `bbl.16`, before this incident was reported); release of the
corrections (reserved, `9kg.111`); attribution of earlier agent-run production actions (`6dt.6.2`, reopened).

## 3. Architecture and tradeoffs

Withdrawal is an application lifecycle fact; NDA termination is a separate legal question. The native closure
(`provisioning.closure._commit_closure`) is the right tool for the first: it cancels unsigned envelopes at the
provider, cancels queued follow-ups, leaves signed agreements untouched and records the outcome in the effect
journal. Nothing in software decides a termination date.

The correction holds follow-ups on the existing QUEUED-with-refund path rather than adding a state or cancelling them:
no new lifecycle state, no attempt burned, no mail, and the follow-up resumes by itself once the reply is handled.
Chosen over cancelling (which loses the obligation) and over a new pause kind (a second state machine). The rule was
already specified for question reminders (journey step J-08; specification 016 §5); the signing reminder and lapse,
added later, never inherited it.

The owner command records only an evidence locator, never content, and uses its own actor (not the Bob runtime
account), refusing withdrawal while an identity hold is open; pause stays allowed.

## 4. Verification evidence

**Trace (production, read-only, 2026-12-11):** both cases applied in early December; NDAs signed, verified and stored
the same day; User Agreements issued and their link mail sent that day. No pause, closure, withdrawal event or inbound
reply existed in Catalyst. On 2026-12-11 at 00:00 UTC the signing reminder (`remind_signing:<instance>:1`) queued the
link mail again for both cases; both were accepted by the mail server within twenty seconds. Lapse notices for both
were queued for two weeks later. Provider readback: all four envelopes use distribution `NONE`, so the provider sent no
mail; the User Agreements were `PENDING` and the NDAs `COMPLETED`.

**Population audit (read-only):** no terminal case sent mail after its terminal event; no terminal case had queued,
held or running onboarding actions; no paused case sent mail while paused; no live unsigned envelope sat on a
terminal case. 15 non-terminal cases had a human reply awaiting processing, 13 with no owning staff item, the oldest
from 2026-11-12. Four signing-stage cases had unanswered pre-signing questions with a lapse queued (the first due three days
later), and one more case at the agreements stage had unanswered questions about agreement terms with an NDA reminder
already sent and a lapse queued.

**Corrections:**

- PR #312: three heads, each with a green hosted CI run (48755351137 on `77cf4c5`, 48761902099 on `3558085`,
  48765329754 on `15c61f7`); nine required checks on `15c61f7`; merged `815a77e` by the merge guard (tree equal to the
  reviewed head). Local evidence: 14 modules, 472 passed on `3558085`; on `15c61f7` six modules gave 2 failed, 187
  passed locally (one new test missing a field, fixed and passing alone; one existing 3-second wall-clock health test
  failing under a host load average near 20), and that head then passed the hosted suite. Independent reviews: security APPROVE; QA BLOCK twice (episode dedupe, trust filter, incident-path
  test, hold coverage; then a health-clock reset) and APPROVE on `15c61f7`.
- PR #313: three heads, each with a green hosted CI run (48778938716 on `2084ac2`, 48782970259 on `6b3422d`,
  48786006487 on `38e2cdb`); `38e2cdb` is a merge of main into the branch (no branch code change after the reviewed
  `6b3422d`); merged `e383576`. Local: 9 modules, 213 passed on `6b3422d`. Security review only: BLOCK (withdrawal
  under an identity hold; shared actor registry; resume of owner pauses; restore provenance; lock timeout), then
  APPROVE on `6b3422d`. No separate QA review was recorded for #313.

**Production verification of containment:** fresh provider readback showed the withdrawn case's User Agreement
`CANCELLED` and its NDA still `COMPLETED`; pause rows present for every paused case.

## 5. Issues and root causes

**Root cause (verified):** the applicants' instructions were given outside the onboarding mailbox and never entered
into Catalyst; the serving release behaved as designed.

**Contributing causes:**

1. No supported way to record an instruction received outside the onboarding mailbox (fixed by PR #313).
2. The signing reminder and lapse ignored an unprocessed human reply or an open reserved item (fixed by PR #312).
3. An unprocessed reply could sit with no owner, because any queued row (for example the reminder) counted as
   ownership (fixed by PR #312).
4. Agent sessions ran production staff services as the Bob runtime account earlier in December (including a qualification
   admission on the owner's live instruction), beyond the one-time exception in 039 §7, so those actions are
   indistinguishable from Bob's. The 2026-12-11 containment used the same account, with reasons naming the incident;
   the gap is recorded, not hidden (`6dt.6.2`).

## 6. Lessons learned

- A rule written for one follow-up must be checked against every follow-up added later; the hold now lives in one
  predicate used by all four send sites.
- "Something is queued" is not ownership. Ownership of a reply is an open item, a pending link or owning work.
- An instruction that arrives anywhere other than the system must have a recorded, attributed path into it.
- Containment through native services was enough: no database edits, no provider deletions, signed evidence intact.
- Governed lessons were captured in the brain (incident class, withdrawal versus termination, hold rule):
  `qmd://kb-guides/46919941-ed8c-52df-af17-001881e23c11.md`.

## 7. Operational impact, including cost

Containment (2026-12-11, 07:37–07:55 UTC and later, native services only, owner-directed):

- One case closed as withdrawn; its unsigned User Agreement cancelled at the provider (verified).
- Protective pauses on the second case (authority question open) and on five cases with unanswered questions
  (four signing-stage cases with pre-signing questions, one agreements-stage case with questions on agreement
  terms); all reversible.
- The closure queued no applicant mail (verified on the case). The pause service sends nothing by design (it
  writes the pause row, an event and a journal entry); that no mail followed the later pauses is inferred, not
  separately observed. No legal correspondence sent; the owner coordinates any further
  contact.

No migration, setting or secret change in either correction. Cost: agent and runner time only (Section on
efficiency).

## 8. Rollback procedure and validation

- Corrections: revert `815a77e` or `e383576` on main; neither has a migration. Neither is deployed.
- Containment: a pause is lifted through the resume service (owner-recorded pauses need decision-maker review); the
  withdrawal is final by design (POL-12) and is not rolled back.

## 9. Next steps

1. The owner sends the counsel handoff (`bbl.18.1`) and decides the second case (`bbl.18.2`).
2. Answer the unanswered pre-signing questions and lift the pauses (`bbl.18.3`, `bbl.18.4`).
3. Fix the stale-collector reminder race (`bbl.17`).
4. Release the corrections with the next production release (`9kg.111`, reserved).

## Required remediation record

| Item | Disposition |
|---|---|
| Engineering closure | Complete: PR #312 merged with independent security and QA reviews, PR #313 with an independent security review; both on green required checks |
| Operational closure | Partial: containment verified; replies, second case and deployment open |
| Legal closure | Open: counsel's determinations outstanding; no termination date decided in software |

## SDLC and CI/CD efficiency (both lanes)

- Window: 2026-12-11, 09:34–13:07 UTC (first to last hosted run of the two PRs). Population: PRs #312 and #313.
- Hosted runs: six CI runs, one per pushed head, all green (run ids in section 4). Each took 15–17 minutes from
  creation to completion (GitHub run records). Runner job-seconds and billed amounts: not measured.
- Local: focused lanes only; no full local suite. Locally, one custody timing test failed once and passed on re-run
  (recorded on the bead), and one 3-second wall-clock health test failed under heavy host load and passed in hosted
  CI; neither has been investigated further (candidate for `bbl` test-hygiene work).
- Reviews: #312 had a security review and three QA passes; #313 a security review and a delta verification. Defects
  caught before merge: hold events deduplicated per action instead of per episode, the trust scope of the hold, the
  long-hold health clock resetting on a change of cause, the hold delaying the internal staff escalation, and
  withdrawal allowed under an identity hold, among others recorded on the beads.
- Agent compute: not measured.
