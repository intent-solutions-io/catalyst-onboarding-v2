# Owner decisions: reply trust and automatic continuation (2026-12-01)

The A09 owner directive governs consequential use of mail and two-destination changes. See the
[action and evidence matrix in report 099](000-aars/099-AA-AACR-remediation-a09-mail-trust-and-recovery.md).
Deployment and effective production policy are recorded separately.

December 4 reading: the original full-answer authorization below remains historical. The December 2 partial-answer delegation has its own scope and trust conditions in 011 §4.6 and 039 §9.

| Field | Value |
|---|---|
| Document | 037-AT-DECR-owner-decisions-reply-trust-and-automatic-continuation-2026-12-01 |
| Date | 2026-12-01 |
| Decided by | The owner, in the working session of 2026-12-01 |
| Decisions | Four, recorded in section 3 |
| Status | Decided. Implementation in development (beads `9kg.98`, `9kg.99`, `9kg.100`); not released. Each release step in section 6 needs its own owner go. |
| Amends | `016` section 4 C3 and section 6, `018` section 15 (P3-D-6 and the reply-interpretation rule), `034` row 22 |
| Classification | Public repository: counts and reason codes only; no applicant data, hosts, paths or message content |

## 1. Purpose

Production runs the automated workflow, yet every case stopped the moment an applicant answered a follow-up
question. This record states what was found, what the owner decided, the rule that results and what it does
not change.

## 2. What was found (production, read-only, 2026-12-01; a dated snapshot)

| # | Finding | Effect |
|---|---|---|
| 1 | The reply trust table of `016` C3 needs a provider DMARC result from the configured authserv-id. All 86 stored inbound messages carried `auth_evidence=missing`: the mail provider added no `Authentication-Results` header on delivery. | No reply was ever trusted automatically. 14 human replies that matched a thread were held as `reply_unverified` for a manual accept; 12 were still open (9 on threads v2 started, 3 on first-generation threads). |
| 2 | A trusted reply still needs a staff confirmation: only the staff function hands the round to the answers-settled step, and the model's reading of a reply is advice. | Even with finding 1 fixed, each case would wait on the owner. |
| 3 | The parity inventory (`034` row 22) recorded v2's association and trust as the same mechanism as the first generation's. The first generation trusted a reply on its thread match and the applicant's address; v2 additionally required the provider result. | The difference was not seen before the swap. |

The inbox collector outage of 2026-11-26 (bead `9kg.97`), the missing alert, failed assessment runs and the
smaller dead ends found the same day are separate work and are not decided here.

## 3. The decisions

| # | Question | Owner decision |
|---|---|---|
| 1 | How is a reply trusted when the provider records no authentication result? | Match the first-generation rule: a reply threaded to mail we sent, from the applicant's verified address, is trusted. |
| 2 | What happens after a trusted reply? | The agent reads the answers and continues. An unclear or flagged reply still stops for the owner. A decline stays a human decision. |
| 3 | What about the replies already held? | Ship the fix and let the system clear the held replies itself. |
| 4 | Is outbound mail held meanwhile? | No. Accepted risk: if collection returns before the fix is deployed, a few applicants who already replied may receive a reminder. |

## 4. The rule that results

### 4.1 Reply trust (`CATALYST_REPLY_TRUST`)

Two values. `sender_and_thread` is the default. `provider_dmarc` is the table of `016` C3 before this record
and exists so the rule can be rolled back by configuration (the production profile may set it) without a
release. Start-up refuses any other value, and an unknown value read at run time behaves as `provider_dmarc`.

| Evidence from the trusted authserv-id | `From` matches | Thread match | `sender_and_thread` | `provider_dmarc` |
|---|---|---|---|---|
| DMARC `pass` | yes | any association | `trusted` | `trusted` |
| DMARC `fail` | yes | any | `auth_failed` | `auth_failed` |
| Several contradictory DMARC results (`conflict`) | yes | any | `unverified` | `unverified` |
| None usable: missing, `none`, `temperror`, `permerror`, or only an untrusted authserv-id | yes | a Message-ID we know | **`trusted`** | `unverified` |
| None usable | yes | a `[CAT-...]` subject reference only | `unverified` | `unverified` |
| any | no | any | `sender_mismatch` | `sender_mismatch` |

A thread match is an exact match of `In-Reply-To` or `References` against a Message-ID Catalyst issued, or
one the first generation issued and the import recorded. A subject reference associates a message with its
case but is not a thread match: the reference is printed in every applicant subject, so it never stands in
for the Message-ID.

`auth_evidence` is recorded as before, so the record shows that a reply was trusted without a provider stamp.

Two points are stricter than the wording of decision 1 and were chosen by the implementer; the owner may
widen either: a contradictory provider result stays `unverified`, and a subject-only association stays
`unverified` without a provider pass.

### 4.2 Automatic continuation (`CATALYST_REPLY_INTERPRETATION_ACTIVATION` level 2)

Levels: 0 off, 1 advisory (staff confirm every outcome, the behaviour before this record), 2 apply. The
level is fixed in code or set by the production profile, never by the environment, and start-up refuses
level 2 without the gate named below.

At level 2 the reply policy applies a reading only when all of these hold:

- the reading completed and passed every deterministic check of `018` 5.4. Those checks are structural: the
  questions match, each outcome cites a span of the applicant's own words, and nothing cites quoted text or
  ours. They do not judge whether the cited words answer the question; that is the model's reading;
- no flag was raised (evidence required but absent);
- every pending question of the reply is `satisfied`; any `partial` or `not_addressed` stays with staff;
- no pending question requires evidence. Nothing reads a link or an attachment a reply offers, so such a
  question is always settled by a person;
- the reply is `trusted` by rule, never `staff_associated`;
- fewer than `CATALYST_REPLY_POLICY_MAX_APPLIED` replies (3 in code) were already applied for the application.
  This bounds the loop of reply, reassessment, next question and reply, which no staff act interrupts any more
  and which production's unlimited round setting does not bound. It is not a usage quota;
- the routine-advance side answers that the case may continue without a person
  (`CATALYST_REPLY_APPLY_GATE`): the routine policy acts (level 2), the case is waiting on these answers
  (`awaiting_answers`), the reply carries none of the injection markers the evidence path knows (an instruction
  override, a role claim, a model directive), the internal cohort's trial boundary does not apply, no identity
  item is open, automation is not paused and the contact is verified.

Everything fails closed: no gate, no limit, or a gate answer that is not exactly "may continue", and nothing is
applied.

Applying a reading has exactly the effects of a staff confirmation (`016` D3), recorded under the actor
`policy:reply_interpretation:v1` with actor type `system`: the links are applied, the review item is
resolved as `confirmed_by_policy`, and the round is handed to the existing answers-settled step. That step
starts the reassessment, or returns the case to staff at the round cap. Whether the applicant is admitted is
then decided on the reassessment by the existing routine policy.

When the policy leaves a completed reading with staff at level 2, it records why
(`reply_reading_left_for_staff` with a reason code). The advice and the open review item are unchanged. A
reading that did not complete (invalid, unavailable, superseded) is never considered; its own status says so.

Not changed by this record, and worth knowing: the reassessment prompt still introduces applied answers as
replies "staff confirmed", also when the reply policy applied them. They are marked there as the applicant's
unverified statements either way. Changing that wording needs a new prompt pack and its approval (bead
`9kg.108`).

### 4.3 The held replies (`correspondence_retrust`)

An owner-run command, a dry run unless `--apply`, which needs `--approval-ref`. It selects replies held as
`reply_unverified` that came from the verified address, were written by a person and belong to an open
application. Each is re-decided under the rule in force from stored columns only, with the sender compared
against the address verified now. A reply to one of our own messages is a thread match; a reply to a
first-generation thread is one only when its stored `In-Reply-To` or `References` still resolve to the same
application, so a reply associated by its subject reference alone stays held. A released reply goes through the collector's own step: a
lapsed case reopens, the questions of the answered message are linked and processing is queued. Its staff
item is resolved as `retrusted_by_rule`, a system resolution no staff screen offers, and the application
gets an `inbound_retrusted_by_rule` event with the approval reference. The command prints counts only.

## 5. Why this is acceptable, and what does not change

| Concern | Answer |
|---|---|
| A forged reply | The forger needs a Message-ID of mail sent to the applicant and the applicant's address. What a forged reply can then do: reopen a lapsed case, stop reminders for the questions it answers, and at level 2 settle those questions and start a reassessment. Under the live rubric the routine policy may admit on the applicant's own statements, so a forged, plausible answer can lead to an automatic admission. It cannot change the identity, redirect any mail, or decline. |
| Identity | No row changes the verified identity, the recipient or adopted evidence (`016` C4). Signing mail and the mailbox invitation still go to the verified address. |
| Declines | Never automatic. The reply policy never declines, and the routine policy leaves every decline to a person. |
| A provider that reports a failure | Still refused (`reply_auth_failed`). |
| Prompt injection in a reply | The reply is untrusted data in a fenced block (`018` 5.4). A reply carrying a known injection marker is never applied without a person, and the reassessment has its own injection flags, which the routine policy never acts past. A reply that persuades the reader without such a marker is not caught by a deterministic check: the applicant, not only a forger, can write one. What it gains is a `satisfied` reading and a reassessment that then judges the same words. |
| Rollback | `CATALYST_REPLY_TRUST=provider_dmarc` restores the earlier table; activation level 1 restores staff confirmation. Neither needs a release. |

Residual risk accepted by the owner with decisions 1 and 2: a person who can read the applicant's mail can
answer for the applicant, and no person reads an answer the policy applies. The first was equally true of the
first generation and of the confirmation link.

## 6. Release steps (each needs its own owner go)

1. The pull request merges after required checks and review.
2. Staging on the development host: the staging check and one synthetic applicant who is asked a question,
   replies without any authentication header and reaches the agreement step untouched.
3. Production deploy. Production takes the activation level from its bound profile, so raising it to 2 is a
   profile change made with the deploy, not a code default.
4. `correspondence_retrust` dry run, the count shown to the owner, then `--apply`. It reads stored columns, so
   it does not need the collector. Run it before collection resumes where possible: a released reply holds the
   reminders for its questions, which the returning backlog alone would not.
5. The first released cases are followed through.

Released replies are then read like any trusted reply. With level 2 already in force, every released reply
whose reading satisfies all its questions continues at once, unread by a person; the dry run cannot say how
many, because that depends on the readings. Releasing at level 1 first and raising the level afterwards keeps
the held replies in front of staff. The same holds for `activate_reply_interpretation` at level 2.

## 7. Evidence

- Tests: `tests/test_inbound.py` (the trust table under both rules), `tests/test_mailbox_takeover.py`
  (first-generation threads), `tests/test_clarification.py` (`test_9kg99_*`), `tests/test_processing.py`
  (`test_9kg100_*`), mapped in `tests/acceptance.py`.
- Synthetic only. No production write was made for this record. Section 2 comes from one read-only, counts-only
  query of 2026-12-01.

## 8. Additions of 2026-12-02 (owner, in session)

Recorded the day after, from the owner's answers in the working session. Counts only.

1. **Go for the production release with the agent continuing.** The owner chose "deploy, level 2, release the
   held replies, re-run the failed assessments" over releasing at level 1 first. Carried out the same day:
   deploy `20261202T015740Z-4d4a9c1-reply-continue` with the bound profile changed in one setting
   (`CATALYST_REPLY_INTERPRETATION_ACTIVATION` 1 to 2); `correspondence_retrust --apply` released 9 of 12 held
   replies (3 stay held: associated by subject reference only); `activate_assessment` queued 12 assessments.
2. **Mailbox setups stopped by the provider outage finish by themselves when IMAP returns.** The owner chose
   this over a fallback that would verify the new password over SMTP, and over resending by hand. Built as bead
   `catalyst-v2-9kg.110`; `038` section 6 describes the behaviour and the owner-run command.

What the first released cases showed, and what follows from it, is on beads `catalyst-v2-9kg.109` (the model's
answers that the typed schema refused) and `catalyst-v2-9kg.110`.

## 9. Amendment of 2026-12-09 (owner): injection markers in two tiers

The owner directed, on 2026-12-09, that ordinary discussion of system prompts, agent architectures, prompt
engineering or quoted technical examples must not by itself create a human-review requirement. Real instruction
attempts, ambiguous material evidence and demonstrated security concerns keep their protective treatment. This
amends the reply gate in section 4 and the prompt-injection row in section 5. Bead `catalyst-v2-dy7.12.3`
carries the work.

- **Hard markers hold, as before.** These are an override phrase followed by an imperative aimed at the assessor,
  a role label such as `system:` used as a turn, a narrowed model directive (`you are now`, `respond only with`,
  `output only`), a delimiter lookalike, and a decision directive. A reply carrying a hard marker is never
  applied without a person, and an assessment flag stays blocking.
- **Soft markers inform and never hold.** These are the bare override phrase used descriptively, "system prompt",
  "system message", "developer prompt", and "act as". They are recorded for staff as context and create no human
  obligation.
- **Unchanged.** The reply's independent trust and authorization rules in section 4 still apply in full. The
  model's own injection flag stays independent and blocking. The structural defences in section 5 are untouched.
- **Activation.** Marker set 3 re-assesses snapshots held under set 2 once. Activation in production follows the
  release steps in section 6, with their own owner go.
