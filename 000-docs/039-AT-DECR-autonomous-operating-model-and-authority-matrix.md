# Autonomous operating model and authority matrix (2026-12-02)

The A09 owner directive governs consequential use of mail and two-destination changes. See the
[action and evidence matrix in report 099](000-aars/099-AA-AACR-remediation-a09-mail-trust-and-recovery.md).
Deployment and effective production policy are recorded separately.

| Field | Value |
|---|---|
| Document | 039-AT-DECR-autonomous-operating-model-and-authority-matrix |
| Date | 2026-12-02 |
| Decided by | The owner, in the working session of 2026-12-02 |
| Status | Decided December 2. Section 5 records the slice design. Section 9 reconciles the merged code at PR #239, including independently gated services. Production activation requires separate evidence. |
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
- **Attribution contract (see §9 for implementation differences).** Every agent act on an application records actor type `agent` and actor reference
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

The executable form is `config/authority.py` (version 1). An action missing from its map is Tier 3. Its permission function
requires a listed slice in `LIVE` and a tier below 3. Section 9 identifies which services consult that function.

## 4. Escalation

A Tier 3 hand-off states the facts, the applicable policy, what was already attempted, the recommended resolution and
the specific decision required, under one reason code: `withdrawal`, `identity_conflict`, `legal_change`,
`legal_interpretation`, `applicant_requests_person`, `operational_blocker`, `fraud_or_security`,
`policy_exception`, `material_evidence_conflict` or `outside_authority`.

A problem is not escalated merely because the software lacks a workflow for it; that is a defect to fix.

## 5. Slices and what each unlocks

This was the December 2 implementation plan. Section 9 controls current interpretation of slice availability.

| Slice | Content | Unlocks (actions in `config/authority.py`) |
|---|---|---|
| A | This record, the authority map, the agent account, the `agent` actor type | The identity and records every later slice uses |
| B | Injection markers that tell technical prose from instructions; a versioned marker set | `reassess_on_new_marker_set` |
| C | Model timeout 120 s with a 480 s lease; provider failures re-queue on a widening schedule for up to 24 h before any staff item, never a negative assessment | `requeue_provider_failure`, `recover_failed_assessment` |
| D | Imported first-generation cases join the normal path; `legacy_review_stale` split from `no_adopted_version` | `reprepare_legacy_review`, `routine_admit` for imports |
| E | Verification re-sent automatically to the limit; closure `verification_incomplete` and `inactive` after quiet periods (never a decline, reapplying allowed); emailed withdrawal intent sends the confirmation link | `resend_verification`, `close_verification_incomplete`, `close_inactive`, `send_withdrawal_confirmation` |
| F | Approved knowledge base; intent classification; checked answers; materiality of partial answers | `answer_from_knowledge_base`, `judge_answer_materiality`, `confirm_question_outcome` (`acknowledge_correspondence` and `ask_follow_up_question` were retired by a28.5, section 9) |
| G | Address change confirmed through the verified address | `challenge_new_address`, `accept_confirmed_address_change` |
| H | `coordinate_case`, the 15-minute reconciler, extended aged-wait health, metrics, the daily owner digest, the per-case communication timeline | `reconcile_case`, `requeue_missing_assessment`, `resume_interrupted_workflow` |
| I | The directive's scenarios as synthetic eval fixtures across A to H | None (evidence) |
| K | The system-run onboarding actions in the one matrix (a28.5) | `issue_nda`, `issue_user_agreement`, `countersign_agreement`, `release_mailbox`, `deliver_one_time_password` |
| L | Bob releases a held row once its stated cause no longer holds (bbl.12) | `release_held_wait` |

## 6. Amendments

| Rule | Was | Now |
|---|---|---|
| P5-D-11 | Closure is manual | The agent closes a case administratively after the last verification link expires plus a quiet period (`verification_incomplete`), and after a lapse plus a second quiet period (`inactive`). Never recorded as a decline; the person may apply again. Live with slice E. |
| P5-D-8 | Withdrawal only through the staff-sent one-time link; an emailed request opens an item | A withdrawal intent read from a trusted reply sends the one-time confirmation link and an acknowledgment automatically. The click still confirms. Live with slice E. |
| First-generation routine refusal | `record_routine_admit` refuses every imported case | An imported case whose legacy review is current, with no first-generation agreement, mailbox or release record, is assessed and admitted like a native case. Live with slice D. |
| POL-05 (`011` section 5) | Qualification authority held by the owner | The authority is still explicit and direct. The agent account holds it for Tier 2 community admission only; a decline stays Tier 3. |
| Model timeout | 60 s request timeout | 120 s with a 480 s lease; model-use approvals are re-recorded at deploy. Live with slice C. |
| Held rows (`bbl.12`, owner decision 2026-12-10) | Only the owner released a row the ledger held after the history-wait limit or held as `outside_authority` | Bob (`agent:bob:held_release`) releases it in the coordinator sweep, by the same function as the owner's `release_wait_exceeded` command, only when the preconditions below hold. Live with slice L. |

## 7. One-time exception to D-10 (2026-12-02)

To clear the backlog the same day, a Claude Code operator session ran existing application services as the
`catalyst-bob` account, under the owner's go (operator-generated reference `owner-go-2026-12-02-authority`; the restricted owner selection establishes permission). The historical account describes staff-attributed notes referencing the session. The one-session
permission is verified. Complete attribution, receipts, duration and effects remain open under A06.
Standing runtime permission applies only to the worker.

## 8. What does not change

- Agreement wording, legal terms and their interpretation remain with the owner and counsel.
- Declines remain human decisions.
- Model-generated confidence alone never authorizes a consequential act; deterministic checks come first for consequential effects.
  Advisory assessment, clarification, intent, materiality and knowledge-answer drafting or checking use bounded model calls.
- Automation pauses and daily caps bind the agent like every other automated path.
- Protected characteristics, unrelated personal information and proxies for them are never used.

## 9. Source and policy reconciliation

At PR #239, matrix version 1 lists A, D, E, F, G, H and J in `LIVE`. The name describes inclusion
in a source allowlist. Deployment, effective profile, provisioned permissions and completed operations
require independent evidence. B and C have service implementations outside that allowlist. I is test
coverage. The December 2 delegation in 011 §4.6 controls routine work. Its scope stops at community
participation, the authorized operating profile and each service's prerequisites.

| Slice and tier | Action names | Implementation, effective gates and limits |
|---|---|---|
| A · identity | No action entry | `config/authority.py`, `catalyst_agent_account`, `tests/test_authority.py`. Account setup requires separate authority. Unknown names resolve to Tier 3. The actor formatter alone cannot prove attribution at a service boundary. |
| B · 0 | `reassess_on_new_marker_set` | Absent from LIVE. Evidence and marker logic in `assessments/runs.py` can re-enter assessment under its own rules (#223). No independent permission for discretionary repeated reassessment follows. |
| C · 0 | `requeue_provider_failure`, `recover_failed_assessment` | Absent from LIVE. Bounded provider retry and timeout handling in `assessments/runs.py` run under service rules (#216, #225). A matrix change alone does not switch these services. |
| D · 0 and 2 | `reprepare_legacy_review` (0), `routine_admit` (2) | `assessments/coordinator.py` returns `capability_not_deployed` for re-preparation. Imported continuation checks the routine-admit entry before invoking first-generation review. Native routine admission in `assessments/decisions.py` uses the versioned policy, snapshot, pause and cohort checks, with a system-policy actor. The routine-advance profile must permit acting. |
| E · 1 | `resend_verification`, `close_verification_incomplete`, `close_inactive`, `send_withdrawal_confirmation` | `correspondence/lifecycle.py` checks the relevant permissions. Resend limits, quiet periods, closure conditions and withdrawal confirmation govern each operation. An emailed intent can initiate the link; the applicant confirms withdrawal. |
| F · 1 and 2 | `answer_from_knowledge_base` (1); `judge_answer_materiality`, `confirm_question_outcome` (2) | `assessments/agent_reply.py`, `correspondence/processing.py`, `config/guards.py`. Knowledge-base eligibility and partial-answer materiality have explicit permission checks. a28.5 retired `acknowledge_correspondence` and `ask_follow_up_question` (both Tier 1): no code consulted either. Acknowledging a submission is the `send_receipt` system policy and a clarification question is sent by the routine policy, each under its own activation, so neither is a delegated action; `config.authority.RETIRED_ACTIONS` keeps the two names valid in the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` so a host that listed one still starts. Effective interpretation/correspondence levels, sender trust, data sufficiency, escalation and communication caps apply. |
| G · 1 and 2 | `challenge_new_address` (1), `accept_confirmed_address_change` (2) | `correspondence/address_change.py` checks the challenge permission on initiation. Finalization locks the case and pending change, rechecks the acceptance delegation, both confirmations, current verified recipient, expiry and protective conditions. Identity conflict remains reserved (#226, A05/A09). |
| H · 0 and 1 | `reconcile_case`, `requeue_missing_assessment` (0), `resume_interrupted_workflow` (1) | `assessments/coordinator.py` classifies cases, checks the mapped capability, enforces budgets and records an agent event. A missing capability can still create a staff item. Scheduling, eligibility, daily attempts and effective profile each require evidence. Resumption never authorizes lifting a staff pause. |
| I · fixtures | No action entry | `tests/test_agent_scenarios.py` covers synthetic operating cases (#232). No grant or activation follows. |
| J · 1 and 0 | `proceed_without_claims` (1), `file_unmatched_mail` (0) | `assessments/collection.py`, `correspondence/inbound.py` and the coordinator consult these entries (#234). Absence of claims permits a request for evidence. Filing unmatched mail establishes neither identity nor resolution. |
| K · 2 | `issue_nda`, `issue_user_agreement`, `countersign_agreement`, `release_mailbox`, `deliver_one_time_password` | a28.5. The worker policies that issue the NDA and User Agreement (`agreements/handlers.py`, `agreements/completion.py`), countersign approved agreements (`agreements/countersign.py`), release and approve the derived mailbox (`provisioning/auto_release.py`) and deliver the one-time password to the applicant's own verified address (`provisioning/password_welcome.py`) ran with no matrix entry, which left them at Tier 3 on paper while section 3 lists issuing approved agreements and advancing an eligible applicant as Tier 2. They are Bob's Tier 2 actions. Each service consults `config.authority.system_permitted` at its effect boundary and waits (held, or queued for a recheck) when the matrix refuses; the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also binds them. Their activation settings, prerequisites and guards are unchanged, and no account grant authorizes them (`principals.delegated` refuses them). Recorded actors are unchanged strings that the matrix maps to Bob: `pending_action:<id>` on the ledger kinds `issue_nda`, `advance_agreements`, `countersign_agreement` and `provision_welcome_password`, and `auto-release` on the release and approval, resolve through `config.authority.accountable_actor` to `agent:bob:<policy>` (`issue_nda`, `issue_user_agreement`, `countersign`, `auto_release`, `password_welcome`). The strings stay because the duplicate-onboarding guards, post-restore reads and rows written before this change match them. The countersignature is the existing counsel-approved owner rule; it signs for no other agreement and adds no signing authority. Delivering the first credential to the applicant is the existing one-time delivery; no credential is shown to staff or to Bob's account, and credential disclosure otherwise stays Tier 3 by default. |
| L · 2 | `release_held_wait` | bbl.12, by the owner decision of 2026-12-10 ("as autonomous as possible in regards to bob"), which resolves the question the design had reserved. A row the ledger held as `onboarding_history_wait_exceeded`, or held as `outside_authority` by the a28.5 services, is requeued by one function (`workflow/release_held.py`) that the owner's dry-run-first command `release_wait_exceeded` and Bob's step in the coordinator sweep (`assessments/coordinator.py`) both run. It is a deterministic step, never a model decision, and the worker still re-guards at dispatch. A wait-exceeded row is released only when the guard's read-only receipt lookup now finds a current receipt for that row's own scope (a missing receipt never establishes absence, and there is no attestation override); an `outside_authority` row only when `config.authority.system_permitted` passes again. A terminal case, an automation pause, the custodian's `IMMEDIATE_HOLD` and a kind with no handler refuse, as does a stopped case, an open identity hold or a live sibling (a queued, running or older releasable row for the same obligation). The release locks the application, then the row, compares and sets on the held status and cause, requeues (never DONE), and records an event (`source_wait_released` or `authority_hold_released`) with actor `agent:bob:held_release` and the standing approval reference recorded in code. One `agent_wait_exceeded` item per case (key `held_wait:<case>`, left out of `blocking_items` and so out of the staff-item mail holds, and out of the onboarding history evidence checks through `holding_items`; checks that count any open item, such as the CRM projection and the erasure mail hold, still see it) names Bob as owner while a wait-exceeded row is held and is resolved when none remains; the owner gets a second item only when a release is refused for a reason other than an absent receipt, or when the row has stayed held past `CATALYST_HELD_WAIT_ESCALATE_SECONDS` (seven days by default). `system_health` reports `held_wait_without_item` for a held row with no open item. The deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also binds it, and then the case goes to the owner. |
| Reserved · 3 | `decline_application`, `change_agreement_terms`, `interpret_agreement_terms`, `resolve_identity_conflict`, `act_on_fraud_or_security_concern`, `employment_or_contractor_selection`, `compensation_or_commercial_commitment`, `policy_exception`, `resolve_material_evidence_conflict` | All are refused by this map. Policy reserves each to an authorized human; this row establishes the map result only. Community admission grants no authority to engage a worker or bind the company. |

Base routine and correspondence levels default to zero. Off, shadow and act have different effects;
`config/guards.py` validates acting profiles. The coordinator writes an agent event; routine admission
writes a versioned system-policy event. Preserve that difference when classifying unattended outcomes
(092). Human qualification requires the direct grant on an eligible human staff principal. The same named grant on the designated runtime account permits only delegated imported routine admission under the acting policy. PR #237 explicitly
excludes the agent from human mailbox-hold clearance. Clearance covers one case, message and hold;
separate legal, security, identity, withdrawal, eligibility and pause conditions remain binding.
The [A05 enforcement map](000-aars/095-AA-AACR-remediation-a05-bob-authority-and-case-ownership.md) records principal, final service, revocation and recovery for each action. Source availability in LIVE is an upper bound. The deployed profile, current database grants and case evidence govern each operation.

## Historical operator scope and current controls

A06 reconciles the bounded December 2 selection, separately dated directions and remaining effect gaps in [096](000-aars/096-AA-AACR-remediation-a06-operator-authority-effects-and-engineering-efficiency.md). Document 009 §2.4 governs future exceptions. The worker continues to use its existing approved grants. Historical classifications and provider receipts retain their original meanings.
