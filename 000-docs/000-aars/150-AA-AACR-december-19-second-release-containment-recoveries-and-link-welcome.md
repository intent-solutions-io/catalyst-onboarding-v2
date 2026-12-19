# 150-AA-AACR — The second December 19 release: credential containment, Bob's recoveries and the first link welcomes

> Catalyst v2 is the Django system that takes a practitioner from application to an active Intent Solutions member
> with signed agreements and a company mailbox. "Bob" is its onboarding agent: the worker-side policies that act on
> routine cases. Report 149 recorded the release of main to production on the morning of 2026-12-19 (`78b3cf5`)
> and listed the work that release left open. This report records the engineering done on that list during the
> rest of the day, the second release that carried it to production (`0fd358d`), and what production showed
> afterwards. It is written for an independent engineer who has no access to the conversation history.

- **Lane:** full
- **Milestone:** production stabilization after the December 19 releases (beads `catalyst-v2-9kg.118` to
  `9kg.125`, `catalyst-v2-a28.6`, `catalyst-v2-bbl.14`, `catalyst-v2-0es.3`)
- **Acceptance test:** a reviewer can tell from this report what production runs, which outcomes were observed in
  production rather than in tests, what failed on the way, and which acts only the owner can take.
- **GitHub:** #347 (glibc floor), #348 (stored-password redaction), #349 (Bob's two recoveries), #350 (reply
  quote location); this report's PR (docs lane)
- **Period:** 2026-12-19T07:30Z → evidence cutoff 2026-12-19T22:05Z
- **Author:** engineering agent (Claude Code session, acting-CTO delegation of 2026-12-10)
- **Template:** 000-AA-TMPL v1.0.0

Evidence classes: **Observed** (read on the production host; read-only transactions for every count; named
settings, aggregate counts and codes only), **Repository** (code or documents in main), **Recorded** (from a Bead
or decision record), **Unknown**.

## Executive summary

- **Production serves main `0fd358d`**, promoted at 2026-12-19T21:28Z by the guarded rollout and serving without
  interruption since 21:33Z. The release was code
  only: no migration, no setting change. The image carries glibc 2.44-r38 (the floor is r34; the previous image
  had r26). *Observed.*
- **The release cost about five minutes of downtime, about four of them avoidable.** Every guard stage passed and
  the serving check passed. The receipt step then repeated the smoke test, which failed once, and the guard
  stopped a healthy release. Services were restarted on the approved image four minutes later (section 6).
- **The stored-password exposure is contained.** Six stored replies held a member's quoted initial mailbox
  password. A login-only check showed all six passwords are already dead (each member had changed theirs), so no
  rotation was needed. The purge then removed the six values from the database. *Observed.*
- **Three members who were waiting for their mailbox credentials have been sent a one-time link.** The owner
  approved the link welcome; Bob reopened the one round inside his bound by himself, and the engineering agent ran
  the staff reissue for the other two at the owner's instruction. These are the first link welcomes sent in
  production. None had been opened at the cutoff. *Observed.*
- **Bob recovered the failed assessment by himself** at his first sweep on the new release; the rerun succeeded
  in 18 seconds. *Observed.*
- **The reply-reading fix recovered one real failure.** A reply whose reading had failed twice on 2026-12-11 for
  the quotation check was read without a problem on the next attempt, from the same stored text. That is a sample
  of one, and it exercises the quote location only: no new reply has yet been stored as a single alternative.
  *Observed.*
- **A new problem was found and needs the owner.** Since the morning release, two model-use approvals no longer
  match the terms the code computes, so Bob cannot draft clarification questions. Two applicants, both of whom applied
  on 2026-12-19, are waiting on that; the first was held at 19:37Z. Recording a model-use approval is the owner's act (section 8, item 1).

## 1. Intent

The owner's direction on 2026-12-19 was to continue from report 149 without re-planning: finish the open beads
in priority order, release them, and then verify actual production behaviour rather than stop at merge: the
security update running, the credential redaction executed, the affected credentials investigated, Bob's two
recoveries, reply reading, the unchanged protections, and the reply backlog reconciled without rewriting
historical evidence. During the day the owner approved the pending items put to him (the link welcome, the three
cancelled rounds and the release) and later authorized investigating and rotating the six credentials where
required. Both instructions are recorded on bead `catalyst-v2-9kg.123`.

## 2. What changed

| Change | PR, commit | Bead | State |
|---|---|---|---|
| glibc 2.44-r34 floor for the image scan | #347, `2698350` | `9kg.122` | In production: r38 in the running worker and web |
| A password that follows a password label in an inbound reply is replaced by `[credential removed]` at intake (redaction version 4). `correspondence_rederive` is a dry run unless `--apply`; `--redaction-only` rewrites only stored text that changes and prints counts only | #348, `db4a690` | `9kg.119` | In production; purge executed |
| Bob's standing backfill and the owner command reopen a one-time-link round that was cancelled before any provider call only because no link welcome was approved | #349, `b394210` | `9kg.118` | In production; observed once |
| Bob requeues an assessment whose run ended `invalid_output_after_repair`, at most twice per snapshot and four times per case | #349, `b394210` | `a28.6` (one slice) | In production; observed once |
| A quoted span is located across line breaks and repeated spaces, within the 2000-character span limit; a new reply stores one alternative (plain text, else HTML) instead of both (derivation version 2) | #350, `0fd358d` | `9kg.120` | In production; observed on one re-read |

Production records written by this work, all through existing commands or services: the purge (6 texts), one
template approval, three credential rounds, one re-read request. No setting was changed.

## 3. Verification

### 3.1 The release (Observed)

| Step | Time (UTC) | Result |
|---|---|---|
| Read-only checks with the new image against the live database, before anything stopped | 21:17 | No planned migration; fence values equal to the approved set; 1 uncertain effect (the known open erasure intent); role contract true; anomalies equal to the allow-list; glibc r38 in the image |
| Rollout rehearsal on the release commit | before 21:17 | `193 passed` |
| Preflight, fence, migrate, before-start | 21:23:51 to 21:27:54 | All `ok`; fenced at 21:27:05; pre-deploy backup finished 21:27:19 |
| Promotion | 21:28:43 | Smoke green |
| Serving check | about 21:29 | `ok`: no guarded effect since the fence |
| Receipt step | 21:29:02 | Second smoke failed once; guard stopped web, worker, fetcher and egress |
| Forward recovery | 21:32:46 | Services started on the approved image; the public form answered 200 at 21:33:02 |
| Afterwards | 21:34 | Manual smoke exit 0; receipt re-run: operation `deploy`, `check --deploy` pass, smoke pass, 0 pending migrations |

The squash commit's tree equals the reviewed head of #350, on which the hosted four-shard suite passed. The
package was built with the host programs checked byte for byte against the serving release's payload; the
first-release acknowledgement was not needed. The restore-drill receipt was replaced by a single-use owner
exception, as report 149 section 7 describes.

### 3.2 Stored passwords (Observed)

- **Before:** 253 stored inbound messages; 6 held a quoted initial mailbox password, each from a different active
  member. The wording is V2's own password welcome (report 149 called it first-generation; that was wrong). The
  values were in one column only, were never sent to the model provider, and no recorded reading pinned their
  digests.
- **Investigation:** each of the six values was tried once against the mail host with the login-only check the
  provisioning code already uses (log in, log out, nothing selected or read). All 6 were refused. A control login
  with a known-good account in the same process was accepted, so a refusal means the credential no longer works.
  Every affected member had already changed the initial password. No rotation was required.
- **Purge:** dry run (257 examined, 6 would change, 251 would be stamped, 0 residual suspects, 0 changed
  meanwhile), then apply (6 changed, 251 stamped). A second dry run examined 0. An independent read afterwards
  found 0 messages holding a labelled password value, 6 holding the removal marker and 0 residual suspects.
- **Not removed:** copies in backups taken before the purge, which age out with retention, and the original
  messages in the onboarding mailbox. Both hold only dead values.

### 3.3 The link welcome and the three cancelled rounds (Observed)

- The owner approved the wording on 2026-12-17 and, at 19:59Z on 2026-12-19, the pending items put to him, which
  included this exact version. The approval of template version 73 was recorded at 21:44:14Z through the template
  service with the content digest pinned. The record names the owner's account; the engineering agent typed it at
  his word, and bead `catalyst-v2-bbl.14` says so.
- The reissue census then showed 3 stale links: 1 inside Bob's bound and 2 refused with `series_limit_reached`.
- **Bob, unprompted:** at his 21:58:50Z sweep he reissued the eligible request and resolved its staff item. The
  welcome round ran once: password set at the mail host 21:59:05, login proof passed, link welcome sent 21:59:10.
- **The other two:** each had four series and had never received a credential: three password rounds ended by the
  mail host's login outage on 2026-12-17, then the template-cancelled link round. They were reissued through the
  staff reissue, which the bound leaves to staff, at 22:02:03; welcomes sent 22:02:12 and 22:02:24. The
  engineering agent ran it under the owner's operator account, the only account with that permission, at the
  owner's instruction of 19:59Z; each record's reason says so (bead `catalyst-v2-9kg.118`).
- **Checks on all three sends:** one welcome per case; state `invited`, 24-hour expiry; no stored body (the kind
  is secret-bearing by design); no line holding a setup path or a secret in the worker, web, proxy or fetcher
  logs; an unknown link answers 410.
- **Not yet observed:** the member's half of the link check: opening the link, the single reveal, the login, the
  refused second reveal and activation. No test recipient exists in production, so these are read from the three
  members' own records as they act (gate g, the first ten members). At the cutoff none had opened the link.

### 3.4 The failed assessment (Observed)

At 21:28:55Z, the first sweep on the new release, Bob requested the rerun and resolved the run's own failure
item. The rerun succeeded at 21:29:13 and the case left the assessment stage. That is eleven seconds after the
receipt step failed: the stop is graceful, and the worker finished the action it held before it exited
(inferred from the two timestamps; the container's stop time was not read). After the forward recovery, routine
advance chose "ask a question" at 21:32:56 and was held by the stale model-use approval described in section 6.

### 3.5 Reply readings (Observed)

Baseline before the fix: 45 attempts on 28 messages; 21 completed, 19 invalid, 3 provider timeouts, 1 too long,
1 not approved; 14 of the 15 coded failures were `quote_not_found_once_in_the_applicants_own_text`.

The backlog of 25 replies awaiting processing held exactly one eligible re-read: a reply whose two readings on
2026-12-11 both failed with that code. It was queued through the existing owner command
(`activate_reply_interpretation --again`: 1 queued, 24 skipped). The third reading completed in 5 seconds with one
proposal and no problem. The stored message was not rewritten. Of the other 24, 6 already hold a completed
reading and wait for confirmation at the advisory level, and 18 have no pending question to read against.

No reply arrived between the release and the cutoff, so the forward measurement against the baseline has a
sample of one. It continues on bead `catalyst-v2-9kg.120`.

### 3.6 Protections after the release (Observed, 22:03Z)

| Protection | Evidence |
|---|---|
| Withdrawn and closed cases | 28 ended cases: 0 live ledger rows, 0 events, 0 outbound mail and 0 credential rounds since the fence |
| Lapsed cases | 0 events since the fence |
| Duplicate onboarding | Exactly 1 welcome for each of the 3 recovered cases; 0 credential rounds and 0 onboarding sends for already-active members |
| Access | Database role contract all true, read with the new image before the fence |
| Credentials | Sealed passwords exist only for the 3 live link series; logs clean; purge verified |
| Work queue | 0 failed ledger rows since the fence; 0 uncertain sends |

### 3.7 Tests and review

| PR | Local targeted lanes | Hosted checks | Independent review |
|---|---|---|---|
| #348 | `161 passed` | 11 required checks passed on `65fd995` | Security and privacy specialist: changes requested, then APPROVE |
| #349 | `251 passed`, `449 passed`, fix-up `284 passed` | 11 required checks passed on `83fdb9e` | Security and privacy specialist: APPROVE. Assessment-layer specialist: changes requested, then APPROVE |
| #350 | `109 passed`, `456 passed`, `181 passed` | 11 required checks passed on `4caeac7` | Assessment-layer specialist: changes requested, then APPROVE. Correspondence specialist: APPROVE with findings, one further defect, then APPROVE |

Each merge used the guarded merge tool, which refuses unless every required check passed on the exact head. The
full suite ran in the hosted checks only.

## 4. Conformance check (039 section 12.1)

| Level | Sample | Finding |
|---|---|---|
| Routine advance, level 2 | 169 evaluations on 37 days: 100 admits, 60 ask-a-question outcomes (35 rounds sent, 71 questions), 5 handed to a person, 3 held, 1 with no outcome recorded. 0 admits reversed by staff for cause; 2 of 71 questions withdrawn; 0 of 135 acts while paused or after a terminal stage | Conforms on its record. Since the morning release it cannot ask a question (section 6) |
| Agent correspondence, level 2 | 29 readings of 22 messages on 10 days: 13 recorded, 3 escalated, 13 unavailable, 0 answers sent | Cannot qualify yet: no answer can be sent |

Agent correspondence has sent nothing for three separate reasons, found in this order: the quotation check
refused 9 of its 12 invalid outputs (fixed by #350); it answers only a reply that is exactly one known question;
and the model-use approval for drafting an answer has been revoked since 2026-12-05 as a quality containment
(remediation A11 section 3) and was never recorded for the current answer pack. The third alone means level 2
cannot produce a sent answer whatever the model reads. The shortfall rule in 039 section 12 demotes within one
release unless the owner records otherwise. The owner's direction of 2026-12-19 says the existing level 2
qualification "resumes and completes when the legitimate evidence requirements are satisfied". The acting CTO
read that as the owner's word to keep level 2 and did not demote with this release. That reading is the acting
CTO's, so section 8 asks the owner to confirm it. Level 2 also needs the approval in section 8 before it can
gather the evidence the criteria ask for.

No blind human sample was taken and no independent reviewer read the check, so this is a conformance record and
not a promotion record.

## 5. Production state and business outcomes (Observed, 2026-12-19T22:04Z)

- **Applicants:** 199 applications: 107 active members, 22 at agreements, 19 awaiting answers, 6 awaiting a
  decision, 3 in provisioning (each now holding a live one-time link), 1 with agreements complete, 41 lapsed,
  withdrawn or closed. Two applications arrived during the day.
- **Members moved forward today:** 3 were sent the one-time link to the credentials they were waiting for (two
  since 2026-12-17, one since the morning); none had opened it at the cutoff. 1 applicant's assessment completed
  after Bob's rerun.
- **Members and applicants still waiting on us:** 2 applicants who applied on 2026-12-19, whose clarification
  questions cannot be drafted (section 6); 4 older cases awaiting a qualification decision by a person.
- **Bob since the morning release:** 70 recorded acts, 6 of them on the new release (1 rerun request, 1 coordination
  record, 1 link reissue, 1 setup round opened, 2 items resolved). Staff queue: 70 open items, down from 73.
- **Health:** worker heartbeat current, collector clean, 0 uncertain sends, host health check OK. Anomalies fell
  from 6 to 5: the provisioning problem cleared. Remaining: aged issued agreements, 25 replies awaiting
  processing, 6 unowned human replies, 3 owed erasure handoffs, the effect journal never shipped.

## 6. Failed attempts and root causes

- **The guard stopped a healthy release.** After the serving check passed, the receipt adapter ran the smoke test
  a second time and it failed once. The adapter discards the smoke's output, so the failing line is not known. A
  manual smoke minutes later passed. Two candidates: the smoke refuses a worker or fetcher heartbeat older than
  30 seconds while the worker beats only between actions, and the deploy adapter recreates the egress container
  after the other services start, which can stall the fetcher's first collection. Report 149 recorded a different
  refusal at the same late point. Both stopped services after the release was already serving correctly. Bead
  `catalyst-v2-0es.3`.
- **Two model-use approvals went stale at the morning release and nobody saw it.** The released code added two
  identifiers to the fields sent when drafting and checking a clarification question (the rubric criterion id on
  the question and on the criterion; no applicant data). The approvals recorded on 2026-12-09 no longer match,
  so every "ask a question" outcome since that release has been held. The first applicant to need a
  question was held at 19:37Z (`model_use_approval_stale`: 3 holds, 2 applicants, by the cutoff). The morning release re-recorded only the assessment purpose, under the owner's explicit decision
  for it. No release check compares each purpose's approval with the target image's terms. Bead
  `catalyst-v2-9kg.124`.
- **Bob's reissue bound counted rounds that never reached the member.** Two of the three cancelled rounds were
  outside the bound of three series although no credential had ever been delivered. Those members would have
  waited indefinitely without a staff reissue. Bead `catalyst-v2-9kg.125`.
- **Earlier in the day** (before the release): the redaction change broke the test selector through a test
  helper's import, which the builder reported as unrelated; the code scan failed #348 on synthetic test values
  named as passwords; the first reviews of #348, #349 and #350 each found a real defect (too narrow a gap rule
  and no compare-and-set; a rerun cause that matched every provider failure; a located span that could exceed
  the size limit and a version stamp on text that had not been re-read). All were fixed before merge. One local
  lane showed `1 failed, 547 passed`; the failure was a new test's own wrong assertion.

## 7. Recovery posture and accepted risk

Unchanged from report 149 section 7: the effect journal has never shipped off-host and no production restore
drill exists; the owner accepted that until 2027-01-15. This release used one more single-use restore-drill
exception. A pre-deploy backup was taken inside the window and bound to the operation. The release has no
migration, so the previous image (`78b3cf5`, which already serves the link reveal page) remains a usable revert
target.

## 8. Outstanding exceptions and owner actions

One request to the owner:

1. **Approve the model-use terms for `clarification_draft` and `clarification_check`.** The only difference from
   the terms approved on 2026-12-09 is two added rubric identifiers. Two applicants wait on this now, and so
   does every later applicant with an evidence gap.
2. **Decide on `knowledge_answer_draft` and `knowledge_answer_check`.** The draft purpose has been revoked since
   2026-12-05; the check purpose is stale by one added knowledge-entry identifier. Until both are approved, agent
   correspondence at level 2 cannot send an answer and its qualification cannot complete. With that decision,
   confirm that agent correspondence stays at level 2 (section 4); without it the shortfall rule demotes it to
   advisory at the next release.
3. Still open from report 149: the hold-notice wording, one member's admin approval in the external
   organization, community credentials if wanted, 4 qualification decisions and 1 Tier 3 item.
4. For 2027-01-15: the custodian's age recipient and the receiver's first journal cycle.

Tracked engineering items:

| Bead | Item |
|---|---|
| `9kg.124` | The stale approvals, and a pre-fence release check of every purpose against the target image. |
| `9kg.125` | Which credential rounds count toward Bob's reissue bound. |
| `0es.3` | The receipt step that stopped a healthy release; keep the smoke's failing line. |
| `9kg.120` | Forward measurement of reply readings against the baseline. |
| `bbl.14` | Gate g: the first ten members on the link welcome, starting with these three. |
| `9kg.117` | The open erasure intent, carried as one accepted uncertain effect. |
| `dy7.9.1–7`, `dy7.21` | The six exporters and commissioning, before the V2-records mode expires on 2027-01-15. |

## 9. Next milestones

1. The owner's two model-use decisions; then the two held question rounds go out and the level 2 sample resumes.
2. Gate g on the link welcome: the three members' opens, reveals and activations, then the next seven.
3. Seven days of reply readings on the corrected check, then the 039 section 12 record for reply interpretation.
4. The six exporters and recovery commissioning by 2027-01-15.

## 10. Lessons

- A guard that can stop services should not run after the release is already proven serving, and it must keep
  the line that made it stop. Twice in one day the last check stopped a working release.
- An approval bound to computed terms needs a check that shows the terms changed. The approvals were stale for
  fifteen hours, and held the first applicant for two, before a verification query found them.
- A bound on retries should count what reached the person, not every attempt the system made on its own.
- A rule written for stored text should be run against the real stored text, read-only, before it merges. The
  purge changed exactly the six messages the measurement predicted.
- Reading the credential's state before acting saved six needless password resets.
- A builder's "this failure is unrelated" is a claim to check.

## 11. Engineering efficiency

- **Pull requests:** three code PRs and this report, one at a time in one checkout.
- **Local checks:** targeted lanes only; the full suite ran once per head in the hosted checks; the rollout
  rehearsal ran once on the release commit.
- **Review:** one specialist per domain with a narrow brief; every first pass found a real defect.
- **Release:** one staging and one run. The pre-fence checks with the target image caught nothing because nothing
  was wrong; the one failure came from a step those checks cannot reach.
- **Evidence reuse:** each production fact was read once and recorded on its bead; later steps cite the bead.
- **Waiting:** hosted checks took about 20 minutes per head; release preparation and the credential
  investigation were done during those waits.
- **Outcome measure:** 3 members sent their credential link, 1 applicant's assessment completed, 6 exposed values
  removed, 1 failed reading recovered;
  2 applicants newly found blocked and put to the owner.
