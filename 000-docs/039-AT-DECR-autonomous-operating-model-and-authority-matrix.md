# Autonomous operating model and authority matrix (2026-12-02)

| Field | Value |
|---|---|
| Document | 039-AT-DECR-autonomous-operating-model-and-authority-matrix |
| Date | 2026-12-02 |
| Decided by | The owner, in the working session of 2026-12-02 |
| Status | Decided. Slice A (this record, `config/authority.py`, `catalyst_agent_account`, the `agent` actor type) in development; each later slice goes live only when it ships with its tests. |
| Amends | P5-D-11 (automatic closure), P5-D-8 (withdrawal from email intent), the first-generation routine refusal (`record_routine_admit`), POL-05 in `011` section 5, D-10 (one recorded exception, section 7) |
| Epic | Beads `t1x`, "Make Catalyst resolve routine onboarding work without the owner" |
| Classification | Public repository: reason codes and counts only; no applicant data, hosts, paths or message content |

## 1. Purpose

Catalyst should act like a recruitment and onboarding coordinator, not an applicant tracker that hands every
deviation to the owner. On 2026-12-02 almost every case on the owner's "needs your decision" list was there because
of a defect or a missing workflow, not because a judgment was needed. The routine policy knew only "admit" or "stop
for staff", every unknown path became a staff item, and the only staff identity was the owner.

This record names the agent, fixes what it may do on its own, and states what stays with a person.

## 2. The agent

- **Name.** The onboarding agent is **Bob**. Applicants see "Bob, Intent Solutions' onboarding agent". Internal
  identifiers use `catalyst-bob`, because "bob" already names other estate agents and a knowledge store.
- **Identity.** A separate staff account, `catalyst-bob`: never a superuser, with an unusable password (nobody signs
  in as it), created and verified by `catalyst_agent_account` with an approval reference. Nothing the agent does is
  recorded as the owner.
- **Records.** Every agent act on an application records actor type `agent` and actor reference
  `agent:bob:<policy>` (`config.authority.actor_ref`), with the matrix version. The pause-resume guard still counts
  only `staff` events, so the agent can never resume a paused case.
- **Mail.** Mail the agent sends is signed as Bob and says that Bob is an automated agent and that anything it cannot
  answer from published program information goes to a person. Nobody is told a person wrote it. It goes through the
  same `ApprovedMessage` and `OutboundMessage` records as any other message.
- **Where it runs.** A runtime policy inside the worker (ledger action `coordinate_case` and a sweep, slice H). It
  reuses the model call (`run_checked`), the routine policy, clarification, reply interpretation and the application
  services. It is not a coding agent operating the live workflow (D-10).

## 3. The tiers

| Tier | Name | The agent may | Examples |
|---|---|---|---|
| 0 | Autonomous technical operations | Act without individual approval | Retry safe internal jobs; recover failed assessments; detect stalled workflows; reconcile migration records; process inbound mail; check signing status; detect missing assessment jobs; diagnose infrastructure failures; reconcile an uncertain external operation before another attempt |
| 1 | Autonomous administrative operations | Act without individual approval | Acknowledge mail; schedule approved reminders; ask relevant follow-up questions; answer from approved documentation; process authenticated voluntary withdrawals; administratively expire inactive applications; start verification challenges; resume interrupted workflows; correct non-security operational inconsistencies through approved services |
| 2 | Delegated onboarding operations | Act within the established criteria | Judge whether required information is complete; apply the established community criteria; advance an eligible applicant through authorized stages; issue approved NDA invitations; check User Agreement prerequisites; coordinate profile completion; route to the right community path |
| 3 | Human judgment | Prepare, never decide | Unresolved identity conflicts; credible fraud or security concerns; requests to change legal agreements; novel legal interpretation; compensation; binding commercial commitments; policy exceptions; employment or contractor selection or rejection; unresolved material conflicts in evidence; anything outside established authority |

Tier 2 covers community participation and training access only. Employment, contractor selection, commercial
partnership approval and similar consequential decisions are Tier 3.

The executable form is `config/authority.py` (version 1). An action missing from its map is Tier 3. An action is
permitted only when the slice that implements it is listed in `LIVE`.

## 4. Escalation

A Tier 3 hand-off states the facts, the applicable policy, what was already attempted, the recommended resolution and
the specific decision required, under one reason code: `withdrawal`, `identity_conflict`, `legal_change`,
`legal_interpretation`, `applicant_requests_person`, `operational_blocker`, `fraud_or_security`,
`policy_exception`, `material_evidence_conflict` or `outside_authority`.

A problem is not escalated merely because the software lacks a workflow for it; that is a defect to fix.

## 5. Slices and what each unlocks

| Slice | Content | Unlocks (actions in `config/authority.py`) |
|---|---|---|
| A | This record, the authority map, the agent account, the `agent` actor type | The identity and records every later slice uses |
| B | Injection markers that tell technical prose from instructions; a versioned marker set | `reassess_on_new_marker_set` |
| C | Model timeout 120 s with a 480 s lease; provider failures re-queue on a widening schedule for up to 24 h before any staff item, never a negative assessment | `requeue_provider_failure`, `recover_failed_assessment` |
| D | Imported first-generation cases join the normal path; `legacy_review_stale` split from `no_adopted_version` | `reprepare_legacy_review`, `routine_admit` for imports |
| E | Verification re-sent automatically to the limit; closure `verification_incomplete` and `inactive` after quiet periods (never a decline, reapplying allowed); emailed withdrawal intent sends the confirmation link | `resend_verification`, `close_verification_incomplete`, `close_inactive`, `send_withdrawal_confirmation` |
| F | Approved knowledge base; intent classification; checked answers; materiality of partial answers | `acknowledge_correspondence`, `answer_from_knowledge_base`, `ask_follow_up_question`, `judge_answer_materiality`, `confirm_question_outcome` |
| G | Address change confirmed through the verified address | `challenge_new_address`, `accept_confirmed_address_change` |
| H | `coordinate_case`, the 15-minute reconciler, extended aged-wait health, metrics, the daily owner digest, the per-case communication timeline | `reconcile_case`, `requeue_missing_assessment`, `resume_interrupted_workflow` |
| I | The directive's scenarios as synthetic eval fixtures across A to H | None (evidence) |

## 6. Amendments

| Rule | Was | Now |
|---|---|---|
| P5-D-11 | Closure is manual | The agent closes a case administratively after the last verification link expires plus a quiet period (`verification_incomplete`), and after a lapse plus a second quiet period (`inactive`). Never recorded as a decline; the person may apply again. Live with slice E. |
| P5-D-8 | Withdrawal only through the staff-sent one-time link; an emailed request opens an item | A withdrawal intent read from a trusted reply sends the one-time confirmation link and an acknowledgment automatically. The click still confirms. Live with slice E. |
| First-generation routine refusal | `record_routine_admit` refuses every imported case | An imported case whose legacy review is current, with no first-generation agreement, mailbox or release record, is assessed and admitted like a native case. Live with slice D. |
| POL-05 (`011` section 5) | Qualification authority held by the owner | The authority is still explicit and direct. The agent account holds it for Tier 2 community admission only; a decline stays Tier 3. |
| Model timeout | 60 s request timeout | 120 s with a 480 s lease; model-use approvals are re-recorded at deploy. Live with slice C. |

## 7. One-time exception to D-10 (2026-12-02)

To clear the backlog the same day, a Claude Code operator session ran existing application services as the
`catalyst-bob` account, under the owner's go (approval reference `owner-go-2026-12-02-authority`). Each act's note
names the operator session and the approval reference. Those acts carry actor type `staff` with the agent account,
because the `agent` actor type did not yet exist. Future agent acts run inside the worker.

## 8. What does not change

- Agreement wording, legal terms and their interpretation remain with the owner and counsel.
- Declines remain human decisions.
- Model-generated confidence alone never authorizes a consequential act; deterministic checks come first and the
  model is used only for intent and materiality.
- Automation pauses and daily caps bind the agent like every other automated path.
- Protected characteristics, unrelated personal information and proxies for them are never used.
