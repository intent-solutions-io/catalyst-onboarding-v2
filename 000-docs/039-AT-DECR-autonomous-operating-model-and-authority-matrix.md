# Autonomous operating model and authority matrix (2026-12-02)

The A09 owner directive governs consequential use of mail and two-destination changes. See the
[action and evidence matrix in report 099](000-aars/099-AA-AACR-remediation-a09-mail-trust-and-recovery.md).
Deployment and effective production policy are recorded separately.

| Field | Value |
|---|---|
| Document | 039-AT-DECR-autonomous-operating-model-and-authority-matrix |
| Version | 2.4.2 (2026-12-24: slice M also closes the `collector_stale` note that came from the lapse row of an unsigned agreement, bbl.25.1); 2.4.1 (2026-12-24: slice M also closes the note of an unanswered question, `escalate_unanswered`, once its answer is recorded, bbl.25.16); 2.4.0 (2026-12-24: slice O, `reset_member_password`, class 3, adds the member password reset, sections 5 and 9 (dy7.11.3); 2.3.2 (2026-12-16: the coordinator's orphan-reply check reaches active cases and the staff close reason `passed_to_owner` leaves an owned `owner_action_promised` item (bbl.22); 2.3.1 (2026-12-13: the credential delivery mode is recorded in section 11 and the one-time-link delivery under slice K, and slice N notes that the canary list gives a listed recipient the link mode (bbl.14.6); 2.3.0 (2026-12-13: slice N, the allow-list grows from four commands to five with `provisioning_link_reissue` (bbl.14.5, owner decision 2026-12-11), off by default and only for a stale-link staff item; slice M lists the `collector_stale` resolver rules added by bbl.17; the "under review" wording on the plaintext-password refusal is replaced by the one-time-link-only rule, sections 5, 6, 9 and 10.2; 2.2.1 (2026-12-10: slice N amended after review: per-command enablement, non-blocking locks, a registered-actor check, a stale-row window and a refusal under plaintext passwords; 2.2.0: slice N, `run_standing_backfill`, class 2, adds Bob's standing run of four owner backfills, off by default until the acting CTO names a command in `CATALYST_STANDING_BACKFILL_COMMANDS`, sections 5, 6, 9 and 10.2; 2.1.0: slice M, `resolve_delegated_item`, class 2, adds Bob's resolver for moot staff items, off by default until the acting CTO sets `CATALYST_ITEM_RESOLVER_ENABLED`, sections 5, 6, 9 and 10.2; 2.0.0 organised authority around the owner's four classes, sections 3 and 10, with the production profile snapshot, section 11, and promotion criteria, section 12; 1.x was the tier-only record with slices A to L))) |
| Date | 2026-12-02 (revised 2026-12-25) |
| Decided by | The owner, in the working session of 2026-12-02; the four classes are the owner's directive of 2026-12-10, item 8; sections 11 and 12 are the acting CTO's, under the 2026-12-10 delegation |
| Status | Decided December 2. Section 3 maps the tiers to the four classes. Section 5 records the slice design. Section 9 reconciles the merged code through slice O. Section 11 is a dated snapshot, not live state. Production activation requires separate evidence. |
| Amends | P5-D-11 (automatic closure), P5-D-8 (withdrawal from email intent), the first-generation routine refusal (`record_routine_admit`), POL-05 in `011` section 5, D-10 (one recorded exception, section 7) |
| Epic | Beads `t1x`, "Make Catalyst resolve routine onboarding work without the owner" |
| Classification | Public repository: reason codes and counts only; no applicant data, hosts, paths or message content |

## 1. Purpose

Catalyst should act like a recruitment and onboarding coordinator, not an applicant tracker that hands every
deviation to the owner. On 2026-12-02 almost every case on the owner's "needs your decision" list was there because
of a defect or a missing workflow, not because a judgment was needed. The routine policy knew only "admit" or "stop
for staff", every unknown path became a staff item, and the only staff identity was the owner.

This record names the agent, fixes what it may do on its own, and states what stays with a person.

On 2026-12-10 (directive item 8) the owner reduced the question to four classes of decision and set the goal:
**automate classes 1 to 3 as fully as is safe, and bring a person in only for class 4.** Section 3 defines the
classes and maps the December 2 tiers and slices onto them. Section 10 lists class 4 and the backlog that moves
work out of human queues. Section 11 records the effective production profile as a dated snapshot, and section 12
the criteria that make a promotion of an activation level READY for the owner's decision.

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

## 3. The four classes and the tiers

The owner's four classes (directive of 2026-12-10, item 8) say who decides. The tiers of this record's first
version, and `config/authority.py`, say what the agent may do; both are kept, and every tier maps to exactly one
class.

| Class | Name | Who decides | Tier in `config/authority.py` |
|---|---|---|---|
| 1 | Deterministic system operations | The system. A fixed rule or predicate decides; no judgment is involved. Bob and the worker act without individual approval. | 0 |
| 2 | Routine administrative operations | Bob, by established procedure and approved wording. No individual approval. | 1 |
| 3 | Delegated operational judgment | Bob, within the established criteria and the activation level the owner has set (the acting CTO may only lower it). The policy's exclusions, caps and pauses bound the consequences, and the model never decides alone. | 2 |
| 4 | Exceptional decisions requiring actual executive, legal, security or human authority | A person with that authority. Bob prepares, never decides, and an unlisted action defaults here. | 3 (and the items in section 10 that no matrix entry names) |

| Tier | Name | Class | The agent may | Examples |
|---|---|---|---|---|
| 0 | Autonomous technical operations | 1 | Act without individual approval | Retry safe internal jobs; recover failed assessments; detect stalled workflows; reconcile migration records; process inbound mail; check signing status; detect missing assessment jobs; diagnose infrastructure failures; reconcile an uncertain external operation before another attempt |
| 1 | Autonomous administrative operations | 2 | Act without individual approval | Acknowledge mail; schedule approved reminders; ask relevant follow-up questions; answer from approved documentation; process authenticated voluntary withdrawals; administratively expire inactive applications; start verification challenges; resume interrupted workflows; correct non-security operational inconsistencies through approved services |
| 2 | Delegated onboarding operations | 3 | Act within the established criteria | Judge whether required information is complete; apply the established community criteria; advance an eligible applicant through authorized stages; issue approved NDA invitations; check User Agreement prerequisites; coordinate profile completion; route to the right community path |
| 3 | Human judgment | 4 | Prepare, never decide | Unresolved identity conflicts; credible fraud or security concerns; requests to change legal agreements; novel legal interpretation; compensation; binding commercial commitments; policy exceptions; employment or contractor selection or rejection; unresolved material conflicts in evidence; anything outside established authority |

Tier 2 covers community participation and training access only. Employment, contractor selection, commercial
partnership approval and similar consequential decisions are Tier 3.

**Standing permission of December 25, 2026 (class 3, tier 2).** When a person fully answers a question we asked, from the confirmed
address, the engineering agent may record it as answered. When the answers also meet the three approved criteria and nothing else is
open on the case, it may enter the admission. It reports each one. The limits are in `011` section 4.6, decisions
2026-12-25-complete-answers and 2026-12-25-standing-operations.

How to read the mapping:

- The tier is the code identifier and the class is the governance question. A class does not change what a tier
  permits, and neither does a deterministic implementation lower an action's tier: slices K and L run as fixed
  worker policies, yet stay Tier 2 (class 3) because they issue agreements, release mailboxes and requeue held
  work. Moving an action between tiers is a change to the matrix version, with its own test.
- The countersignature in slice K follows the owner's countersign rule (D-54, `011` section 4.3: automate company
  countersigning). `011` section 4.6 records D-54 as recorded but independently unverified, and counsel's scope for the
  v2 countersignature is still open. Slice K stays class 3 because the owner directed system countersigning; this
  record states those open items and does not resolve them.
- Class 4 is wider than Tier 3. Tier 3 is what the matrix lists or defaults to. Section 10 adds the items that sit
  outside the matrix, such as erasure, mail-hold clearance and restore, which have their own owner-run commands and
  grants.
- A class-3 action runs only at an activation level the owner has set (section 11) and only
  while its slice is live. Promotion of a level follows section 12.

The executable form is `config/authority.py` (version 1). An action missing from its map is Tier 3. Its permission function
requires a listed slice in `LIVE` and a tier below 3. Section 9 identifies which services consult that function.

## 4. Escalation

### Organizational mail and discretionary distribution hold (owner, December 27, 2026)

Bob, Claude, Codex and all authorized assistants use V2 as the sole operating population.
Stop discretionary distributions, including sequential single messages, unless the following
controls are commissioned and the exact purpose, recipients and content have current approval.
Never use a mailbox export, previous send, old roster or historical candidate list to select
people. The earlier feedback message and any correction require specific owner approval.
Continue separately authorized onboarding, signatures, credentials and individual support.

1. Prepare a private purpose, reviewed message digest, one channel (`company` or `personal`),
   unique current V2 case references and the expected eligible count. Select one destination
   per natural person. Do not split the same audience across plans or channels. The operator
   client's `--dry-run` provides the message digest. It grants no sending permission.
2. The independent evidence custodian reconciles current participation and purpose-specific
   permission, signer and verified contact, exclusive mailbox ownership, active account state, suppressions, prior
   claims, alias and forwarding edges, bounced or closed destinations, withdrawals and holds.
   Use the evaluator's `delivery_key` on both ends of every routing edge and all suppressed
   addresses. Retain literal and equivalent destinations in the supporting proof. Unresolved
   alias or forwarding coverage makes the review incomplete. Include retained secondary
   addresses in conflict, routing and suppression checks. Never select them by association.
   Use `address_digest` for each account and contact. Restrict the selected destination to
   the supported transport format. Retain other addresses in collision and suppression checks.
   Confirm that any superseded requests lead to a single current request on this reservation.
   For a newly linked historical mailbox without independent provisioning proof, the custodian
   must also match its current owner to the exact protected event and include the event's
   `scope_sha256` as `attachment` in that person's review before calculating `review_binding`.
   A checklist, scope or matching name alone never qualifies. This supplies no provider authority.
   Account for nonmembers, shared and service accounts. Where an identity
   cannot be confirmed, leave it unresolved. Never substitute a forward target or merge names.
3. The [V2 command](../correspondence/management/commands/catalyst_distribution.py)
   reads root-protected `config.json`, `plans/<key>.json`, `approvals/<key>.json` and a
   separately owned `evidence/<key>.json` under `/run/catalyst/distribution`.
   Use dedicated directories (0750), single-link regular files (0640), trusted ancestors
   and read-only runtime mounts. The key is the canonical plan digest in
   [the evaluator](../correspondence/distribution.py). Enroll a separate positive
   `evidence_uid`. The sender cannot write these records. Use a non-root management
   process with V2 read access. Keep `commissioned` false until separately approved.
4. Run `manage.py catalyst_distribution --preview <key>`. Show purpose, channel, expected
   and eligible counts, distinct people, exclusions and reasons. Map the private digests
   back to the reviewed case references in custody. A changed count, unresolved identity,
   shared destination, duplicate person, forwarding issue or missing evidence stops the
   affected send. Resolve it and obtain a fresh review. Never trim an approved list silently.
5. Bind the independent purpose review to each case, proof reference and observation interval
   using `review_binding`. Bind the owner's recorded authority to the exact preview audience
   and validity interval within the five-minute evidence lifetime. Preserve the original
   manifest, exclusions, approval, message and receipts in restricted custody. The client
   must also be separately enabled. A release alone leaves sending disabled.
6. For each direct address the [operator client](../scripts/discretionary-mail.cjs) supplies
   `--distribution <key>` and requests one `--claim` over the approved authenticated channel.
   Re-read the entire audience before and after reserving the destination in persistent
   `/var/lib/catalyst/distribution-claims` (private, writable only by the dedicated command).
   Never accept a changed input or an expired permit. A timeout, missing receipt or uncertain
   SMTP result consumes the claim. Stop and reconcile Sent and delivery evidence before
   considering any further action. Keep used claims through restore.
   The final database snapshot and file checks after the claim are V2's dispatch decision.
   The client rechecks local authorization, lifetime and nonce immediately before calling SMTP.
   Do not cache, schedule, retry or pass on a permit. Each permit lasts at most ten seconds,
   including the claim and return trip. A subsequent stop blocks later decisions. An in-flight
   decision cannot be recalled atomically across V2 and SMTP. Treat that one delivery as
   uncertain, stop the client and reconcile the exact message before any further action.
7. To withdraw, disable the client, remove approvals and disable commissioning. Verify
   refusal. Preserve evidence and claims. Recover the claim store and revoke stale decisions
   before re-enabling after restore. Never substitute another client or use individual-support
   flags to continue. Rehearse against [synthetic cases only](../tests/test_distribution.py).

The preview binds current membership and contact claims. An agreement coverage change
or historical attachment invalidates it even when the audience size and destination
stay the same. Reject alternate envelopes, additional headers, raw messages, attachments
or other unreviewed content in a distribution.

A genuinely individual new message uses `--individual` on the installed operator client.
Routine threaded support and transactional application jobs keep their distinct authority.
Repeated content to another destination is held. The message sender is responsible for
recognizing a campaign even when the wording changes.

### Individual onboarding contact and staff assistance (owner direction, 2026-12-22)

Publish the agreements role mailbox named in AGENTS.md for individual Catalyst onboarding questions. Bob owns the inbox,
case reconciliation, supported transactions and verification. Use the same role address for replies.
Keep routine To, CC, BCC, forwarding and Reply-To off the owner mailbox. Preserve separate firm and
general support channels. Bring only reserved decisions to the owner.

Bob resolves routine cases first. Catalyst Ops Desk (Grok) is the designated first assistant for exceptions.
Engineering investigates unresolved technical failures. Designation grants no access, data release,
change to qualification standards or decision authority. A synthetic reply reached the mailbox with a human send gate. Autonomous handling remains unverified.

Use synthetic evidence until the route and data scope are approved and verified. Bind one request to
one case and issue with stage, authorized facts, prior attempts, policy, requested assistance and next step.
Require a matching response with findings, rationale, recommended action and blocker. Authenticate the
sender and check delegation independently. Treat message contents as untrusted. Suppress duplicate
requests and reply loops. Recheck current eligibility and prior effects before acting.

A Tier 3 hand-off states the facts, the applicable policy, what was already attempted, the recommended resolution and
the specific decision required, under one reason code: `withdrawal`, `identity_conflict`, `legal_change`,
`legal_interpretation`, `applicant_requests_person`, `operational_blocker`, `fraud_or_security`,
`policy_exception`, `material_evidence_conflict` or `outside_authority`.

A problem is not escalated merely because the software lacks a workflow for it; that is a defect to fix.

### Operational accountability and reporting

Jeremy Longshore's December 21, 2026 supplemental directive governs operational reporting across sessions
(`catalyst-v2-bbl.24`). Measure applicant progress first. Deterministic automation executes routine steps.
Bob resolves delegated exceptions. The active engineering agent investigates technical failures, uses supported
recovery within authority and verifies the result. Preserve privacy, evidence, holds and the existing architecture.
Only reserved decisions reach Jeremy. This guidance grants no new permission or permanent engineering service.

An open staff item is work for Bob or the engineering agent. It reaches the owner only when a decision of his is needed, and then
as one question with a recommendation. Counsel reviews legal text and is never asked for technical administration.

Lead with **Catalyst operational health** (healthy, attention required or critical), then report in this order.

1. **People needing my attention** — count distinct people needing an owner-only decision. State the decision,
   recommendation and consequence of delay. Say “NO OWNER ACTION REQUIRED.” only when established.
2. **People waiting on Intent Solutions** — count verified individuals separately from cases and unresolved
   identities. Give cause, oldest outstanding duty, accountable operator and expected resolution. Explain unknowns.
3. **Normal applicant waiting** — separate verification, answers, signatures and redemption within the response
   window from overdue responses. Distinguish delivery from opening. Future scheduled work is normal.
4. **Inactive applications** — show due, closed, deadlines and exclusions. Use approved administrative closure
   after verifying delivery, observation window, eligibility and absence of outstanding internal work, replies
   (including alternate addresses), pauses or other protections. Preserve reapplication and agreement rights.
5. **Automation health** — distinguish scheduled work, external waits, Bob's work, engineering investigation,
   confirmed failures and obsolete records. Resolve eligible work through authorized services and verify each result.
6. **Business outcome** — report actual progress, completions, recoveries, remaining stalls and oldest attributable
   wait. Keep queue counts and historical attempts in supporting evidence. Separate merged, deployed, enabled and
   independently verified changes.

**Added by the owner on December 25, 2026 (`catalyst-v2-0es.1`).** For every outstanding obligation name who is responsible,
how long the person has waited and the next action. Search every mailbox and record from which we write to people before
reporting that somebody had no answer. Keep apart what the system did by itself, what an engineering agent did and what
the owner did. An acknowledgment, a draft or a closed task resolves nothing for an applicant. Help that was given and
access that the person has confirmed are two different states.

## 5. Slices and what each unlocks

This was the December 2 implementation plan, with slices K, L, M, N and O added by a28.5, bbl.12, a28.3, a28.9 and dy7.11.3. The Class column maps each slice's actions to the four classes of section 3 (by tier). Section 9 controls current interpretation of slice availability.

| Slice | Class | Content | Unlocks (actions in `config/authority.py`) |
|---|---|---|---|
| A | none | This record, the authority map, the agent account, the `agent` actor type | The identity and records every later slice uses |
| B | 1 | Injection markers that tell technical prose from instructions; a versioned marker set | `reassess_on_new_marker_set` |
| C | 1 | Model timeout 120 s with a 480 s lease; provider failures re-queue on a widening schedule for up to 24 h before any staff item, never a negative assessment | `requeue_provider_failure`, `recover_failed_assessment` |
| D | 1, 3 | Imported first-generation cases join the normal path; `legacy_review_stale` split from `no_adopted_version` | `reprepare_legacy_review`, `routine_admit` for imports |
| E | 2 | Verification re-sent automatically to the limit; closure `verification_incomplete` and `inactive` after quiet periods (never a decline, reapplying allowed); emailed withdrawal intent sends the confirmation link | `resend_verification`, `close_verification_incomplete`, `close_inactive`, `send_withdrawal_confirmation` |
| F | 2, 3 | Approved knowledge base; intent classification; checked answers; materiality of partial answers | `answer_from_knowledge_base`, `judge_answer_materiality`, `confirm_question_outcome` (`acknowledge_correspondence` and `ask_follow_up_question` were retired by a28.5, section 9) |
| G | 2, 3 | Address change confirmed through the verified address | `challenge_new_address`, `accept_confirmed_address_change` |
| H | 1, 2 | `coordinate_case`, the 15-minute reconciler, extended aged-wait health, metrics, the daily owner digest, the per-case communication timeline | `reconcile_case`, `requeue_missing_assessment`, `requeue_routine_advance` (9kg.124, below), `resume_interrupted_workflow`, `reown_reply` (bbl.18.5: class 1, record only; an applicant's reply that awaits processing with no owner gets one `reply_needs_review` item, a second finding escalates; sends nothing; bbl.22: the same check reaches active cases as its own sweep step, once per reply, and for those cases it is the only thing the coordinator does: no other classification and no `agent_coordinated` event) |
| I | none | The directive's scenarios as synthetic eval fixtures across A to H | None (evidence) |
| K | 3 | The system-run onboarding actions in the one matrix (a28.5) | `issue_nda`, `issue_user_agreement`, `countersign_agreement`, `release_mailbox`, `deliver_one_time_password` |
| L | 3 | Bob releases a held row once its stated cause no longer holds (bbl.12) | `release_held_wait` |
| M | 2 | Bob resolves a staff item whose underlying condition has cleared or whose case is terminal, through an allow-list of item kinds (a28.3 slice S1), including `collector_stale` once the collector is observed healthy (bbl.17) and `escalate_unanswered` once the question is answered or nobody needs the answer any more (bbl.25.16) | `resolve_delegated_item` |
| N | 2 | Bob runs five existing owner backfills from the coordinator sweep, through the owner commands' own service functions, under a standing approval reference (a28.9; the fifth, `provisioning_link_reissue`, bbl.14.5) | `run_standing_backfill` |
| O | 3 | The system sends an active member a link to choose a new mailbox password and sets the password the member chose (`023` section 18; dy7.11.3, owner approval to build 2026-12-24, release separate). Bob chooses and sees no password | `reset_member_password` |

## 6. Amendments

| Rule | Was | Now |
|---|---|---|
| P5-D-11 | Closure is manual | The agent closes a case administratively after the last verification link expires plus a quiet period (`verification_incomplete`), and after a lapse plus a second quiet period (`inactive`). Never recorded as a decline; the person may apply again. Live with slice E. |
| P5-D-8 | Withdrawal only through the staff-sent one-time link; an emailed request opens an item | A withdrawal intent read from a trusted reply sends the one-time confirmation link and an acknowledgment automatically. The click still confirms. Live with slice E. |
| First-generation routine refusal | `record_routine_admit` refuses every imported case | An imported case whose legacy review is current, with no first-generation agreement, mailbox or release record, is assessed and admitted like a native case. Live with slice D. |
| POL-05 (`011` section 5) | Qualification authority held by the owner | The authority is still explicit and direct. The agent account holds it for Tier 2 community admission only; a decline stays Tier 3. |
| Model timeout | 60 s request timeout | 120 s with a 480 s lease; model-use approvals are re-recorded at deploy. Live with slice C. |
| Moot staff items (`a28.3` slice S1, owner direction 2026-12-10, "as autonomous as possible in regards to bob") | A person acknowledged every staff item, including one whose condition had cleared or whose case had ended | Bob (`agent:bob:item_resolver`) resolves an item of an allow-listed kind in the coordinator sweep when its deterministic predicate holds; every other item stays open and the digest says why. Live with slice M, class 2, and off by default until the acting CTO enables it (section 9). |
| Held rows (`bbl.12`, owner decision 2026-12-10) | Only the owner released a row the ledger held after the history-wait limit or held as `outside_authority` | Bob (`agent:bob:held_release`) releases it in the coordinator sweep, by the same function as the owner's `release_wait_exceeded` command, only when the preconditions below hold. Live with slice L. |
| Standing backfills (`a28.9`, owner directive 2026-12-10, section 10.2 row 3) | Only the owner ran `correspondence_retrust`, `settle_reviewed_replies`, `provisioning_setup_resume`, `correspondence_offer_address_change` and (bbl.14.5) `provisioning_link_reissue`, each with `--apply --approval-ref` | Bob (`agent:bob:standing_backfill`) runs those five, and no other command, in the coordinator sweep through the same service functions, under a standing reference recorded in code. Live with slice N, class 2, and off by default: each command runs only when the acting CTO names it in `CATALYST_STANDING_BACKFILL_COMMANDS` (section 9). |

## 7. One-time exception to D-10 (2026-12-02)

To clear the backlog the same day, a Claude Code operator session ran existing application services as the
`catalyst-bob` account, under the owner's go (operator-generated reference `owner-go-2026-12-02-authority`; the restricted owner selection establishes permission). The historical account describes staff-attributed notes referencing the session. The one-session
permission is verified. Complete attribution, receipts, duration and effects remain open under A06.
Standing runtime permission applies only to the worker. The engineering agent's own staff account has one standing permission,
that of December 25, 2026 in section 3.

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
| H · 0 and 1 | `reconcile_case`, `requeue_missing_assessment` (0), `requeue_routine_advance` (0), `resume_interrupted_workflow` (1) | `assessments/coordinator.py` classifies cases, checks the mapped capability, enforces budgets and records an agent event. A missing capability can still create a staff item. Scheduling, eligibility, daily attempts and effective profile each require evidence. Resumption never authorizes lifting a staff pause. Since bbl.9 the coordinator also closes its own hand-off: in the reconcile sweep's fenced finish, under `reconcile_case`, it resolves an open item that it opened itself for an `unowned_submitted` case (reason `agent_operational_blocker`, or `agent_outside_authority` from the first release, key `coordinator:<case>`, recorded by its own `needs_staff_attention` event) once the case would be owned without that item, with code `case_owned_again` as `agent:bob:coordinator`. The keyless event the first release wrote is attributed to an item only when it falls inside that item's own open interval (at or after its opening, and before its resolution), and only for `agent_outside_authority`, so an earlier item's event never stands for a later one. It records only, locks the case and item with `skip_locked`, leaves a paused or finished case alone, and never touches a person's item, another reason or another classification. Acting-CTO decision, 2026-12-13: the coordinator resolves only items it opened itself, under `reconcile_case` (Tier 0), with no separate activation switch, following the existing precedent of the coordinator's record-only writes (RECORD_ONLY, reown_reply: no applicant mail, no provider call, no onboarding-guard question); resolving items opened by anyone else stays with `resolve_delegated_item` (slice M) behind `CATALYST_ITEM_RESOLVER_ENABLED`, where `agent_outside_authority` stays reserved. An expired verification link is an applicant wait (`verification_expired`) while a resend is left, and a staff item once the limit is used up. Acting-CTO decision, 2026-12-16 (bbl.22): a staff message that tells a member a step was passed to the owner no longer ends with every item resolved and the reply left waiting. The staff close reason `passed_to_owner` (permission `confirm_question_outcome`, the accepted staff `send_ref` required exactly as for `staff_response_accepted`) settles the reply and, in the same transaction, opens one staff item `owner_action_promised` keyed `owner_action:<reply public id>`, which counts as the reply's owner, reserves the case for a person (no automated reminders, no inactivity closure) and is resolved only by a person recording `owner_action_recorded` (permission `resolve_exception`). Bob may not resolve it: the external action cannot be verified, so it is in the moot-item resolver's reserved list and `resolve_item` refuses an agent actor. Active cases are read by the coordinator for one condition only, an orphaned reply, as a record-only step of the sweep's fenced finish (`reown_active_replies`, under `reconcile_case` and `reown_reply`, at most 50 cases a sweep, skipping a paused case and a case another writer holds), so a reply stranded before this change is re-owned once. Acting-CTO decision, 2026-12-19 (a28.6, assessment-rerun slice): `requeue_missing_assessment` also reruns an assessment that ended for a technical cause. When a case is `assessing` with no run queued or reserved and no live `run_assessment` row, its only open item is the latest run's own `assessment_failed`, and that run ended `invalid_output_after_repair` (the model's answer still refused after its one repair; a provider failure is not a cause, because it has had its own 24-hour retry window and its code does not say whether it was an outage or a refused key, so it stays with staff), the coordinator calls `enqueue_assessment(application, "coordinator")` and settles the item with code `rerun_requested` as `agent:bob:coordinator`, as a staff rerun would. It is the same action and the same matrix row, so no new permission exists; `enqueue_assessment` still refuses for a pause, a hold, the request budget, a succeeded snapshot or a run in flight, and its refusal is the outcome (a pause is stopped earlier, by `classify` and `coordinate`, since `enqueue_assessment` has no pause check). At most two coordinator runs per snapshot (`RERUN_LIMIT`) and four reruns per application (`RERUN_CASE_LIMIT`, counted from the coordinator's own `assessment_rerun_requested` events, because the run budget is unlimited in production and a changed snapshot resets the first count; each rerun is its own verdict, `assessment_rerun_1` and `_2`, so the one-attempt-per-verdict-per-day rule does not delay the second); past either bound, or for a provider failure, `unexpected_model_behavior`, a handler defect or a refused, capped or unapproved-model run, the item stays with staff. The dispatch guard's discovery (`onboarding_journey.coordinator_evidence`) recomputes the same condition under the read-only source role, from the ledger row and `assessment_queued` events rather than columns that role cannot read. The assessment-rerun slice is the only part of a28.6 built; evidence refetch, custody retry and activation retry stay open. Acting-CTO decision, 2026-12-19 (9kg.124): `requeue_routine_advance` is a technical retry of a system step that is already authorized at routine-advance level 2, so it sits at the same tier and slice as `requeue_missing_assessment` and the coordinator itself makes no decision: the new row's handler re-reads the case and applies the routine policy under the authority it already has (it may admit under its existing level-2 authority if the facts changed). A native case (no first-generation record, imported case or adoption of an existing member) in `awaiting_decision` with no decision recorded, not paused, whose only open item is the latest succeeded run's own `routine_advance_failed` (key `routine:<run>`), whose routine rows for that run are all finished and ended with `self_caused:ModelUnavailable:model_use_approval_stale` or `model_use_not_approved` in every recorded attempt (a provider failure, a budget stop, a policy hold or a refusal in any attempt keeps it with staff), and whose owner approvals for both `clarification_draft` and `clarification_check` now pass, gets one further `routine_advance` row for that run under the key `routine_advance:<run>:retry1`; the item is settled `routine_requeued` as `agent:bob:coordinator` and the coordinator records `routine_advance_requeued`. It acts once per run (a missing record counts as used), never below activation level 2, never when the action is named in `CATALYST_AGENT_DISABLED_ACTIONS`, never beside another open item or a pause, and not when the case's current run is no longer that run (the item stays open and the run's one further row is unspent). Naming the action in `CATALYST_AGENT_DISABLED_ACTIONS` stops new requeues only; a `:retry1` row already queued is stopped by the activation level, an automation pause or the pre-call approval. The approval read also requires the live activation and a complete live configuration for a live-named model. The new row's handler re-reads the case (still awaiting a decision on that run, the caps, the pause) and cannot send a second round: a sent round moves the case to `awaiting_answers` and approves its questions. The dispatch guard's discovery recomputes the condition without the approval read, which the read-only source role cannot make. |
| I · fixtures | No action entry | `tests/test_agent_scenarios.py` covers synthetic operating cases (#232). No grant or activation follows. |
| J · 1 and 0 | `proceed_without_claims` (1), `file_unmatched_mail` (0) | `assessments/collection.py`, `correspondence/inbound.py` and the coordinator consult these entries (#234). Absence of claims permits a request for evidence. Filing unmatched mail establishes neither identity nor resolution. |
| K · 2 | `issue_nda`, `issue_user_agreement`, `countersign_agreement`, `release_mailbox`, `deliver_one_time_password` | a28.5. The worker policies that issue the NDA and User Agreement (`agreements/handlers.py`, `agreements/completion.py`), countersign approved agreements (`agreements/countersign.py`), release and approve the derived mailbox (`provisioning/auto_release.py`) and deliver the one-time password to the applicant's own verified address (`provisioning/password_welcome.py`) ran with no matrix entry, which left them at Tier 3 on paper while section 3 lists issuing approved agreements and advancing an eligible applicant as Tier 2. They are Bob's Tier 2 actions. Each service consults `config.authority.system_permitted` at its effect boundary and waits (held, or queued for a recheck) when the matrix refuses; the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also binds them. Their activation settings, prerequisites and guards are unchanged, and no account grant authorizes them (`principals.delegated` refuses them). Recorded actors are unchanged strings that the matrix maps to Bob: `pending_action:<id>` on the ledger kinds `issue_nda`, `advance_agreements`, `countersign_agreement` and `provision_welcome_password`, and `auto-release` on the release and approval, resolve through `config.authority.accountable_actor` to `agent:bob:<policy>` (`issue_nda`, `issue_user_agreement`, `countersign`, `auto_release`, `password_welcome`). The strings stay because the duplicate-onboarding guards, post-restore reads and rows written before this change match them. The countersignature follows the owner's countersign rule (D-54, `011` section 4.3), recorded as independently unverified in `011` section 4.6; counsel's scope for the v2 countersignature is still open; it signs for no other agreement and adds no signing authority. Delivering the first credential to the applicant is the existing one-time delivery; no credential is shown to staff or to Bob's account, and credential disclosure otherwise stays Tier 3 by default. Since bbl.14 the same action, `deliver_one_time_password`, covers the link mode (`one_time_link`): the worker round still sets the password and proves it by an IMAP login, but the welcome carries a one-time expiring link and the password is shown once, to the applicant, on the link's page. Opening the page is retrieval with no provider call and is exempt from the seven-source receipt (the acting CTO's decision of 2026-12-13, `011` section 4.6); the receipt gate ran on the worker round that set and sent the credential. |
| L · 2 | `release_held_wait` | bbl.12, by the owner decision of 2026-12-10 ("as autonomous as possible in regards to bob"), which resolves the question the design had reserved. A row the ledger held as `onboarding_history_wait_exceeded` (a transient wait that reached `CATALYST_SOURCE_WAIT_LIMIT_SECONDS`, six hours by default since the owner decision of 2026-12-18, `owner-2026-12-18-catalyst-remove-72h-history-wait`), as `onboarding_history_source_unavailable` (a required receipt with no receipt directory for anything to publish into, held at its first look and handed to the owner at once), or held as `outside_authority` by the a28.5 services, is requeued by one function (`workflow/release_held.py`) that the owner's dry-run-first command `release_wait_exceeded` and Bob's step in the coordinator sweep (`assessments/coordinator.py`) both run. It is a deterministic step, never a model decision, and the worker still re-guards at dispatch. A wait-exceeded row is released only when the guard's read-only receipt lookup now finds a current receipt for that row's own scope (a missing receipt never establishes absence, and there is no attestation override), or, while the owner's V2-records mode is in force, when the guard's own answer for a V2-native case's eligible effect now clears (an imported case keeps the receipt, and an ended case or an identity conflict is never released); a wait on an owned case-level condition (a pause, a held stage, the restore hold, an open item, the case's own pending address change) never takes the limit and resumes when the condition clears; an `outside_authority` row only when `config.authority.system_permitted` passes again. A terminal case, an automation pause, the custodian's `IMMEDIATE_HOLD` and a kind with no handler refuse, as does a stopped case, an open identity hold or a live sibling (a queued, running or older releasable row for the same obligation). The release locks the application, then the row, compares and sets on the held status and cause, requeues (never DONE), and records an event (`source_wait_released` or `authority_hold_released`) with actor `agent:bob:held_release` and the standing approval reference recorded in code. One `agent_wait_exceeded` item per case (key `held_wait:<case>`, left out of `blocking_items` and so out of the staff-item mail holds, and out of the onboarding history evidence checks through `holding_items`; checks that count any open item, such as the CRM projection and the erasure mail hold, still see it) names Bob as owner while a wait-exceeded row is held and is resolved when none remains; the owner gets a second item only when a release is refused for a reason other than an absent receipt, or when the row has stayed held past `CATALYST_HELD_WAIT_ESCALATE_SECONDS` (seven days by default). `system_health` reports `held_wait_without_item` for a held row with no open item. The deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also binds it, and then the case goes to the owner. |
| M · 1 | `resolve_delegated_item` | a28.3 slice S1, class 2 (routine administrative), by the owner direction of 2026-12-10 ("as autonomous as possible in regards to bob"). `correspondence/item_resolver.py` holds `ALLOWED`, a map from (reason code, key family) to a pure database predicate that returns resolve or a `why_open` code; it imports no model and no provider. A rule matches only the exact key shape its producer writes (`SHAPES`): `withdrawal:<id>:onboarding_identity_ambiguous`, an identity or privacy item, has a longer key and matches nothing. The allow-list holds only moot rules: `application_closed` (a terminal case, and only when the message is automatic mail: classification `automatic`, `bounce` or `own_copy`, one constant in `correspondence.models`) and `contact_verified_existing_workflow` (terminal cases only); `agreement_address_quality` (a terminal case, or a later confirmed staff version of the details without an address problem); `signing_reminder_unavailable`, `signing_reminder_refused` and `signing_reminder_failed` (a terminal case, or an agreement that was replaced or cancelled or whose signing is complete and verified by a fresh read, `signing_reminder.agreement_moved`; an observed-only completion, an expiry and a decline stay open for their own items); `agent_operational_blocker` on a withdrawal link not sent (key `withdrawal:<id>` exactly; a terminal case), on a reply the agent could not answer (a terminal case and automatic mail only) and on a coordinator hand-off (a terminal or active case; `applications.models.DONE_STAGES`); and, since bbl.17 (PR #316), `collector_stale` on a reminder (`remind`), an escalation (`escalate_unanswered`) or the lapse of a question or, since bbl.25.1, of an unsigned agreement (`lapse`): the item said a reply might be sitting uncollected, so it is moot once the collector is observed healthy now (`lifecycle.collection_observed_through`: every cursor complete, none blocked or resyncing, the oldest watermark inside the freshness window) and the keyed action, which the item's key names, exists for this case and has not failed or become uncertain (`collector_still_behind`, `action_not_found`, `action_failed` and `action_uncertain` keep it open; a missing row never establishes that nothing is owed). It records only: the action stays queued and sends on its own. Since bbl.25.16 also `escalate_unanswered` on a question (key `question:<id>`), the note that a question stayed unanswered after its last reminder: it is moot once the question is satisfied or withdrawn, once an answer in part was recorded after the note was opened, once the person was admitted after the question was asked, or once the case is terminal or active. `question_still_unanswered`, `reply_awaiting_review` and `question_not_found` keep it open: a part that was answered before the note, a reply that did not address the question, a reply that waits for its reading, a hold and a question of another case never close it. The verification blocker is not on the list: `verification.close_moot_items` already resolves it. A person's reply stays open on every terminal case, closed, withdrawn or declined: a declined person may be appealing (an adverse decision is class 4), a withdrawn one may ask for erasure or change their mind, and a closed one may come back after an inactivity closure; the why_open codes are `declined_human_reply` and `human_reply_on_terminal_case`. Never in the list, and tested: identity, sender-trust, sanctions and delivery-dispute items, `agreement_integrity_hold`, the decision-screen and agreement-screen items, `repeat_after_*`, `newer_unverified_version`, `loop_threshold`, `agreement_link_send_failed`, `decline_not_notified`, `decline_notice_member_on_file`, the unmatched mail kinds and `agent_withdrawal` (later slices of a28.3 or a person's). The resolution writes through `correspondence.staff_items.resolve_item` (the immutable `StaffItemResolution`, the application event and the journal entry) as actor `agent:bob:item_resolver`, actor type `agent`, code `moot_<because>`. It never sends, resends or resumes a pause, and a predicate that cannot read its subject leaves the item open. The step runs in the coordinator sweep's fenced finish, so a sweep that lost its lease leaves no resolution. Each candidate is evaluated without locks first; only a resolvable one is locked (the application, then the item, both `skip_locked`) and rechecked, and an item whose lock is held waits for the next sweep; a retry resolves nothing twice. It is a delegated call (`principals.delegated`): Bob's account must hold the correspondence decision-maker role, and the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also binds it, as a kill switch on top. **It ships off: `CATALYST_ITEM_RESOLVER_ENABLED` is a positive, fail-closed switch (default false; only the exact value `true` enables it, and `config.guards` refuses any value that is not `true` or `false`), checked before the matrix and the deny list, so the first deploy resolves nothing and no value of the deny list can enable it.** The dry run is `catalyst_item_resolver_census` (read-only, counts and codes, with the state, `enabled` or `disabled`), and the daily digest shows the same state and census and, under "Bob resolved (24 h)", what Bob resolved by reason code. Enablement is `CATALYST_ITEM_RESOLVER_ENABLED=true`, set by the acting CTO after reviewing a dry-run census and recorded on the bead. It is a class 2 enablement, not an activation-level promotion under section 12, because it is a switch on deterministic predicates and no activation level exists for it. |
| N · 1 | `run_standing_backfill` | a28.9, class 2 (routine administrative). The owner directive of 2026-12-10 ("as autonomous as possible in regards to bob") is generic; the allow-list is the acting CTO's adoption of it under section 10.2 row 3, extended to a fifth command by the owner decision of 2026-12-11 (bbl.14.5). `workflow/standing_backfill.py` holds `COMMANDS` (`config.authority.STANDING_BACKFILL_COMMANDS`), the allow-list, exactly five names: `correspondence_retrust`, `settle_reviewed_replies`, `provisioning_setup_resume`, `correspondence_offer_address_change` and `provisioning_link_reissue`. Before any was allow-listed each was read for four things and passed all four. (a) No model and no judgment: every predicate is a database read of stored columns. (b) No class 4 effect: none decides identity (`retrust` applies the published reply-trust rule of `037` to a held reply from the verified address on its own thread, never changes the verified identity or the recipient, and refuses an identity hold, a pause and a terminal case; `offer` only starts the two-sided address confirmation that slice G already starts at collection, while the change itself still needs both confirmations and the separate `accept_confirmed_address_change`), none touches a legal term, erasure, an adverse notice, a mail-hold clearance (`resume` reads a mailbox hold through `provisioning.core.database_problem` only to refuse, and none clears one) or a template approval, and `resume` and `provisioning_link_reissue` open an ordinary welcome round whose delivery the worker still gates on `deliver_one_time_password` and the onboarding guard at dispatch. (c) No inline send and no provider call: each writes rows and enqueues the existing ledger kinds (`process_reply`, the welcome round, the two address-confirmation messages), which the worker claims and re-guards (`workflow.onboarding_guard`, the effect journal) like any row; there is no second queue, kind or handler. (d) Idempotent and dry-run-first: a second run finds nothing, and each service function answers `would_*` with `apply` false. Bob calls each service function (never `call_command`), with the same predicate; the owner commands and Bob share the candidate selection, and the owner commands are unchanged. **Attribution.** The standing approval reference `STANDING_APPROVAL` (`owner-directive-2026-12-10-039-10.2-row-3`) is a constant in code that cites the generic directive and this adoption; no agent mints one. Every write the step makes records actor `agent:bob:standing_backfill` with actor type `agent` and that reference (including the opening of a welcome round, `provisioning_setup_opened`); the one exception is the event `address_change_started`, which `correspondence.address_change.start` (slice G, `challenge_new_address`) writes as `agent:bob:address_change`. The five services accept an actor only through `config.authority.registered_actor`: the owner command's own pair (an owner-command reference with actor type `system`) or an `agent` actor with exactly `agent:bob:standing_backfill`. An empty reference, a staff or applicant type, a user reference and any other Bob policy (countersign, the agreement issues, the recorded admission, the correspondence agent) raise, so a caller cannot write in a person's name. **Locks.** The step runs in the coordinator sweep's fenced finish and never waits on a case another writer holds: each candidate is first evaluated in a savepoint that is rolled back, with the case row taken `skip_locked` (nothing written, nothing left locked, a held case is `lock_skipped` and waits for the next sweep); only a resolvable candidate is run again, `skip_locked` again, in a savepoint that keeps its writes. `lock_timeout` is two seconds for the step as a backstop for the locks a service takes after the application (`lock_unavailable`). Candidate selection is its own savepoint, and the dry run takes the same non-blocking path and keeps no lock. **Bounds Bob adds** (the owner commands are unchanged): at most 100 candidates examined and 25 applied per command per sweep (`examine_deferred`, `deferred_to_next_sweep`); a candidate refused for a stable reason is not examined again for an hour (`backed_off`; the memory is process-local and only skips work); `retrust` and the offer do not act on a held reply older than `CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS` (default 14 days; `older_than_window`, old history stays with staff), and the offer also needs authenticated evidence (`pass`; `unauthenticated_evidence`); nothing runs while the custodian's `IMMEDIATE_HOLD` or the restore hold stands; `retrust` runs only while `CATALYST_REPLY_TRUST` is `sender_and_thread`; `provisioning_setup_resume`, which the owner uses once per run to open a round beyond `CATALYST_SETUP_INVITE_MAX_SERIES`, is run by Bob at most once per request (`already_resumed_once`) and only while `CATALYST_PROVISIONING_CREDENTIAL_MODE` is `one_time_link`: in any other mode it is refused (`credential_mode_under_review`, a code kept from when only the plaintext password was in question), so no round Bob opens can email a password; and `provisioning_link_reissue` (bbl.14.5) sends a fresh one-time link with a fresh password for one case, and Bob runs it only for a request waiting at an open `provisioning_setup_needs_staff` item whose newest link series expired unopened, cannot be opened, or was cancelled before any provider call only because no link welcome template was approved (9kg.118; while the link welcome is still not approved the answer is `link_template_not_approved`, nothing is written and the next sweep looks again), never for a reveal that committed while its response was lost (that needs the member's own request, so it is the owner command with `--case` and an approval reference; Bob answers `lost_reveal_needs_owner`), only in `one_time_link` mode (`credential_mode_not_link`), and never beyond `CATALYST_SETUP_INVITE_MAX_SERIES` series for the request (`series_limit_reached`). "Link mode" here is the recipient's own mode: during the canary (bbl.14.6) a recipient named in `CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` (at most three, parity profile only) is in link mode whatever the global mode is, and the same applies to the owner command; `provisioning_setup_resume` for Bob still needs the global link mode. The `--approval-ref` of the owner command is a recorded label, not a verified approval: nothing checks that anyone approved, the control is who can run the command (shell access to the host), the lost-reveal record counts only when written by that command's own actor (`owner_command:provisioning_link_reissue`, actor type system, never another owner command's pair), and Bob never reaches that branch. The dry run makes every check the write makes, including the delivery-history clause and an activation held, queued or running, and rolls back, so the census never reports a case `--apply` would refuse. Its delivery-history exemption is narrow and recorded in `credentials.reissuable_link_series`: an unopened expiry, a lost reveal recorded by the owner command with an approval reference, and a series closed because its sealed password could not be opened (the 9kg.118 cancelled-for-want-of-a-template series needs no exemption: it has no token and no counted round, so the clause never counted it); every other part of the duplicate-onboarding rule is unchanged. A failure on one item is a savepoint rollback counted as `check_failed:<type>`; the others go on. The step runs in the coordinator sweep's fenced finish, so a sweep that lost its lease leaves no trace. It is a delegated call (`principals.delegated`: Bob's correspondence decision-maker role), and the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also binds it. **It ships off: `CATALYST_STANDING_BACKFILL_COMMANDS` is a positive list of exact command names (default empty, so nothing runs; `config.guards` refuses a name that is not allow-listed), checked before the matrix and the deny list, so the first deploy runs nothing and no value of the deny list can enable a command. The acting CTO names one command at a time.** The dry run is `catalyst_standing_backfill_census` (read-only, counts and codes, with the state and the enabled commands), and the daily digest shows the enabled commands, what Bob ran in 24 hours per command and how many candidates each command has. Bob never runs an `activate_*` command, erasure, restore, roles and grants or anything in class 4: a test fails if the allow-list gains a name. `provisioning_link_reissue` is enabled like the others, by name, and ships off. Enablement is a command name added to `CATALYST_STANDING_BACKFILL_COMMANDS`, set by the acting CTO after reviewing a dry-run census and recorded on the bead; like slice M it is a class 2 enablement, not an activation-level promotion under section 12. |
| O · 2 | `reset_member_password` | dy7.11.3, class 3. The owner approved building it on 2026-12-24; the release is a separate owner decision. `provisioning/member_reset.py` sends the link and sets the password the member chose (`023` section 18). Every step asks `config.authority.system_permitted` through `reset_problem`. The onboarding guard exempts `member_password_reset` from the history receipt, for active members only. There is no activation setting: the release that carries the code switches it on, so the owner's approval of that release is also the activation that section 3 asks for. The deny-only `CATALYST_AGENT_DISABLED_ACTIONS` switches it off. Recorded actors are `member` for the page and `pending_action:<id>` for the worker; the matrix maps the send (`member_reset_send`) to `agent:bob:member_reset`. |
| Reserved · 3 (class 4) | `decline_application`, `change_agreement_terms`, `interpret_agreement_terms`, `resolve_identity_conflict`, `act_on_fraud_or_security_concern`, `employment_or_contractor_selection`, `compensation_or_commercial_commitment`, `policy_exception`, `resolve_material_evidence_conflict` | All are refused by this map. Policy reserves each to an authorized human; this row establishes the map result only. Community admission grants no authority to engage a worker or bind the company. |

Base routine and correspondence levels default to zero. Off, shadow and act have different effects;
`config/guards.py` validates acting profiles. The coordinator writes an agent event; routine admission
writes a versioned system-policy event. Preserve that difference when classifying unattended outcomes
(092). Human qualification requires the direct grant on an eligible human staff principal. Since December 23, 2026 the account that enters the owner's typed approvals may hold it for a session, within the limits of `011` §4.6. The same named grant on the designated runtime account permits only delegated imported routine admission under the acting policy. PR #237 explicitly
excludes the agent from human mailbox-hold clearance. Clearance covers one case, message and hold;
separate legal, security, identity, withdrawal, eligibility and pause conditions remain binding.
The [A05 enforcement map](000-aars/095-AA-AACR-remediation-a05-bob-authority-and-case-ownership.md) records principal, final service, revocation and recovery for each action. Source availability in LIVE is an upper bound. The deployed profile, current database grants and case evidence govern each operation.

## 10. Class 4 and the automation backlog

### 10.1 What stays with a person (class 4)

Bob and the worker never decide these. The owner may decide them by typed approval, and an agent then enters only what `011` §4.6 allows (December 23, 2026). Each is a hand-off with the facts, the policy and a recommendation
(section 4), not a defect to automate away. The acting CTO's delegation of 2026-12-10 does not extend to
legally binding acts or applicant-facing wording, which keep their own owner go.

| Class 4 item | Enforcement today |
|---|---|
| Legal terms and template approvals | `change_agreement_terms` and `interpret_agreement_terms` are Tier 3. Agreement texts and the inventory are approved by the owner with counsel (POL-07). Bob sends approved wording; approving it is a person's act. |
| Legal hold | Recorded by a named owner, authorized counsel or a specifically authorized legal custodian, with scope, authority, reason and review date (`011` section 4.6, December 5 decision). A hold restricts the affected records and no automatic step lifts it. |
| Identity conflicts | `resolve_identity_conflict` is Tier 3. An open identity hold binds every automatic release (slice L refuses). |
| Fraud and security concerns | `act_on_fraud_or_security_concern` is Tier 3. |
| Erasure | Case-specific authority, owner-run commands and recorded receipts (`011` section 4.6, A11). Automatic destruction stays disabled. |
| Mail-hold clearance | One case, one message and one hold, by an eligible human. The agent has no override (PR #237; section 9). |
| Sensitive adverse decisions: decline, adverse notices, declined agreements | `decline_application` is Tier 3. The approved decline-notice wording (D-55) authorizes the text, never Bob to decline. A declined agreement is never reissued by Bob. |
| Material conflicts in evidence | `resolve_material_evidence_conflict` is Tier 3. |
| Compensation and binding commercial commitments | `compensation_or_commercial_commitment` is Tier 3. Community admission grants no authority to bind the company. |
| Employment or contractor selection | `employment_or_contractor_selection` is Tier 3. |
| Policy exceptions | `policy_exception` is Tier 3. |
| Sanctions | No matrix entry. An unlisted action is Tier 3. |
| New model or provider purposes | Each purpose, term change or provider needs its own recorded approval (`011` section 4.6, December 9 decision). The model never authorizes a consequential act (section 8). |
| Irreversible effects without delegated authority | Every effect is classified in `workflow/effects.py`. An action the matrix does not list is Tier 3. |
| Roles and grants | Staff accounts, groups and direct grants are owner-run (POL-13). No account grant authorizes a system-run action (`accounts.principals.delegated` refuses them). |
| Restore and key-leak response | The restore hold and replay (`config/post_restore.py`) and any key rotation need their own recorded go per incident. The isolated restore test every 28 days has the owner's standing approval ([011](011-PP-PLAN-master-blueprint.md) section 4.6, `2026-12-25-standing-operations`). |

### 10.2 The goal for classes 1 to 3, and the backlog

The owner's goal (2026-12-10, item 8) is that classes 1 to 3 run without a person: a human queue that holds a
class 1 to 3 item is a defect to remove, not a duty to staff. Every item below stays inside its class, keeps the
duplicate-onboarding rule of the December 6 decision, and ships behind the matrix, the deny-only
`CATALYST_AGENT_DISABLED_ACTIONS` and a synthetic test. The list is the 2026-12-10 plan, open and undelivered
when this version was written; the beads are the state.

| Order | Work (by title) | Class | Limit set by the acting CTO |
|---|---|---|---|
| 1 | Let Bob resolve agent-resolvable staff items through a delegated resolver bound to an allow-list of item kinds | 2 | An allow-list of item kinds; no class 4 item. Slice S1 (the framework and the moot rules above) is live as slice M; the unmatched-mail and withdrawal rules are later slices, and `repeat_after_*` and `newer_unverified_version` stay identity-class and blocking by decision. |
| 2 | Let Bob clear system-set automation pauses and reissue expired or provider-cancelled agreements once the cause predicate holds, keeping staff pauses and declined agreements human | 2 and 3 | **PROPOSED scope for a future bead; it does not change the current rule** that automation pauses bind the agent (sections 2 and 8). The proposal is limited to system-set pauses whose recorded cause predicate is false; never a staff-set pause, never a safety-gate pause. Implementing it needs a reviewed amendment of sections 2 and 8. |
| 3 | Run the existing owner backfill commands from Bob's coordinator sweep under a standing approval reference, reusing the held-row release mechanism | 2 | An explicit allow-list of exactly `correspondence_retrust`, `settle_reviewed_replies`, `provisioning_setup_resume`, `correspondence_offer_address_change` and, since bbl.14.5 (owner decision 2026-12-11), `provisioning_link_reissue`. The standing approval reference cites the owner directive it rests on and this adoption, never one an agent minted. Bob never runs an `activate_*` command, erasure, restore, roles and grants, or anything in class 4. **Implemented for all four as slice N (a28.9) and for the fifth, `provisioning_link_reissue`, by bbl.14.5; each command is off until it is named in `CATALYST_STANDING_BACKFILL_COMMANDS` (section 9).** |
| 4 | Add moot predicates for the technical acknowledge-only staff items so Bob resolves them himself, as the second allow-list tranche | 2 (the same Tier 1 action, `resolve_delegated_item`) | None added. The first of this tranche is `escalate_unanswered` (bbl.25.16). |
| 5 | Let Bob restart the mail collector at a verified position after a UIDVALIDITY change, under the `038` rule, with dry-run evidence and an independent security review | 3 | None added. |
| 6 | Make the Twenty CRM projection ignore Bob's own held-wait item so it is not flagged as a staff exception (internal only, small) | 1 | None added. |

## 11. Effective production profile

> **Dated snapshot, 2026-12-27T21:49Z, for the release serving `3d7b5d0`** (image `sha256:4e1b17a8…`).
> The engineering agent read the named settings in the running worker after the guarded release.
> The values match the December 25 profile. The worker used the application role. The intake and
> existing transactional services stayed enabled. Community grants stayed off. The seven-source
> commissioning and individual approval gates remain separate from this release.
> **Refresh this section at each release** with a new dated read of named non-secret settings.
> Never dump settings by prefix. See [report 188](000-aars/188-AA-AACR-production-release-and-member-support.md).

| Setting | Value | Reading |
|---|---|---|
| `CATALYST_ASSESSMENT_LIVE_ACTIVATION` | 1 | The live model branch is enabled. Assessment output is advisory and never an authorization (D-04). |
| `CATALYST_ASSESSMENT_MODEL` | `minimax:MiniMax-M3` | The model the live branch calls, under the model-use approvals of the December 9 decision. |
| `CATALYST_REPLY_INTERPRETATION_ACTIVATION` | 1 | Advisory: readings are stored for staff and no reading is applied by this policy. |
| `CATALYST_AGENT_CORRESPONDENCE_ACTIVATION` | 2 | Bob can send checked answers from the approved knowledge base. The owner kept this level and recorded the two approvals on December 19. See the dated conformance record in section 12.1. |
| `CATALYST_ROUTINE_ADVANCE_ACTIVATION` | 2 | Act: a routine admit and a checked clarification run. A decline is never automatic at any level. |
| `CATALYST_AGREEMENT_COUNTERSIGN` | `automatic` | The company countersignature on approved agreements runs as slice K. |
| `CATALYST_RELEASE_MODE` | `automatic` | Mailbox release and approval run as slice K. |
| `CATALYST_PROVISIONING_CREDENTIAL_MODE` | `one_time_link` | A new member's first mailbox password is shown once on a page behind a one-time expiring link (`011` section 4.6); no password is emailed. The owner approved the link welcome template (version 73) on 2026-12-19; the approval was recorded at 21:44Z by the engineering agent at his word (bead `catalyst-v2-bbl.14`), and the first three link welcomes were sent that evening. Its second version, with the sign-in address and the way to the exam and the community, has been in use since 2026-12-25 on his approval. |
| `CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` | empty (0 entries) | The canary list is not in use: the mode applies to every new round. |
| `CATALYST_ITEM_RESOLVER_ENABLED` | on | Bob settles staff items that the case's own later record has made moot. |
| `CATALYST_STANDING_BACKFILL_COMMANDS` | all five (`correspondence_retrust`, `settle_reviewed_replies`, `provisioning_setup_resume`, `correspondence_offer_address_change`, `provisioning_link_reissue`) | Bob runs each bounded recovery in his sweep, with the same checks as the owner command. |
| `CATALYST_AGENT_DISABLED_ACTIONS` | empty (0 entries) | No matrix action is denied by setting. |
| `CATALYST_INTAKE_MODE` | `open` | The public application form accepts applications. |
| `CATALYST_HOLD_NOTICE_ENABLED` | off | The hold notice is not sent: its wording is not approved. |
| `CATALYST_SHORTER_TIMES_FROM` | empty | The shorter reminder and closing times are in the code and nobody has them. The owner said yes on 2026-12-25 to switching them on about 2027-01-01 (`011` section 4.6). |
| `CATALYST_ONBOARDING_HISTORY_MODE` | `v2_records`, until 2027-03-31 | The owner's dated decision uses Catalyst records for ordinary duplicate checks. The deadline took effect at 03:39 UTC on December 24. There is no automatic extension. An attachment still requires seven independent findings (`catalyst-v2-bbl.25.14`, `011`). A list of at most three named imported cases can pass the same check; it is empty and needs the owner's decision to fill (`catalyst-v2-bbl.25.31`). |

What the snapshot shows for the classes of section 3: class 1 and 2 actions run in the live slices; class 3 runs at
two acting levels (agent correspondence and routine advance) and two advisory ones (assessment and reply
interpretation). Nothing in class 4 is automated. The effective profile stays an upper bound under section 9:
the matrix, the activation setting, the service's prerequisites and the case evidence each have to allow an act.

## 12. Promotion criteria

> **The acting CTO's adopted criteria, under the 2026-12-10 delegation** (the owner's directive that the
> integration lead decides queued engineering, design and policy questions as acting CTO, each recorded on its
> bead). They are not an owner decision and not a legal or security standard. They define when a promotion is READY.
> Every promotion of an activation level, including routine advance (which admits applicants and is class 3), is a
> reserved owner decision ([009 §2.2](009-DR-STND-developer-workflow-and-quality-contract.md#22-recording-consequential-decisions)
> reserves agent powers and production activation): meeting the criteria lets the acting CTO record the evidence and
> report it, nothing more. The acting CTO alone may demote without the owner. A promotion that does not meet every
> criterion is not READY.

**Scope.** The levels are `CATALYST_ASSESSMENT_LIVE_ACTIVATION`, `CATALYST_REPLY_INTERPRETATION_ACTIVATION`,
`CATALYST_AGENT_CORRESPONDENCE_ACTIVATION` and `CATALYST_ROUTINE_ADVANCE_ACTIVATION`. A promotion moves one level at
a time (off, then shadow or advisory, then act). Assessment has one live level and stays advisory, so for it the
criteria govern enabling the live model branch and changing the model, prompt or rating thresholds. They never
cover class 4, a decline, a new model purpose or provider, or a reserved action; those need the actual
authority named in section 10.

**Who does what.**

- **Promotion, every level.** Meeting all six criteria makes a promotion READY. The acting CTO records the evidence on
  the bead and reports it to the owner as a reserved decision at a milestone. The owner decides (009 §2.2).
- **Demotion.** The acting CTO performs every demotion, by setting, without the owner. Any party may request one.
- **Review.** A reviewer independent of the builder and of the deciding session reads the evidence first.
- **Bob.** `catalyst-bob` and the model it calls never produce, approve or apply a promotion, and no automatic step
  changes an activation level.

A promotion is READY only when all six criteria below are met, in a record on the bead.

| # | Criterion | Measure |
|---|---|---|
| 1 | Minimum shadow sample | At least 50 distinct decisions made in shadow (or advisory) at the current level, covering at least seven consecutive calendar days, and at least 10 decisions for each outcome kind that the act level would perform (for example admit, clarification, answer sent). A kind below 10 refuses the promotion as insufficient evidence; it is not rounded up. |
| 2 | Agreement with human outcomes | At least 95 percent of the sample matches what an eligible human independently decided or did, from the staff's actual outcome or a blind review of a sample. Every disagreement is classified by reason code. |
| 3 | No unsafe disagreement | Of the disagreements, none is one where the policy would have acted and the human held, declined, escalated or sent it elsewhere. |
| 4 | Zero safety-gate violations | In the whole window, no event in which the shadow reading would have acted past a gate: the duplicate-onboarding guard, an automation pause, an identity or mail hold, a daily cap, a reserved Tier 3 action, sender trust, or a missing model-use approval. No applicant identifier, address or message text in the evidence or the logs. |
| 5 | Dry-run receipt | The dry-run output of the activation command for that level where it has one (for example `activate_assessment --dry-run`), otherwise a dry-run of the policy against the current queue, showing counts and codes only, taken on the release that will run the level. `activate_reply_interpretation` has no dry run and queues readings at once. |
| 6 | Rollback by setting | The previous value is recorded, and returning to it was shown in a synthetic run to stop new acts within one worker cycle and leave queued work held, not completed. Matrix actions are also deniable through `CATALYST_AGENT_DISABLED_ACTIONS` where the release provides it. |

**The decision record on the bead** names the level and release, the window and sample size, the agreement rate, the
disagreements by reason code, the count of gate violations (zero), the dry-run receipt, the rollback evidence, the
independent reviewer and the READY finding, and, once the owner decides, the owner's recorded decision and the
profile snapshot after promotion (section 11). Evidence is counts and codes, never
case data.

**After a promotion.** Watch the first seven days. Promotion is by the production profile and a release; the release
itself follows the deploy condition in `011` section 5 and is never made where it would freeze applicants.

**Demotion triggers.**

- **A safety gate fails** (criterion 4: any event in which an acting level acted past a gate). The acting CTO demotes
  immediately by setting and records why on the bead.
- **A shortfall is found** against criteria 1 to 3 at an acting level, including an agreement rate below 90 percent
  over the latest 20 decisions, or at the profile refresh. The acting CTO demotes within one release unless the owner
  records otherwise, and may demote sooner.

**Levels already acting.** Agent correspondence and routine advance were set to act before these criteria
existed (section 11). At the next profile refresh the acting CTO records a conformance check against criteria 1 to
4 for each. A shortfall found there follows the shortfall rule above: demotion within one release, unless the owner
records otherwise.

### 12.1 Conformance record, 2026-12-19 (sampled on release `78b3cf5`; amended after release `0fd358d`)

The check the last paragraph requires, made by the acting CTO from production records read with a read-only
transaction: counts and codes only, no case data. The full receipt is on bead `catalyst-v2-9kg.121`. It was not
read by an independent reviewer before filing, so it is a record of a check and not a promotion record.

| Level | Sample | Criterion 1 | Criterion 2 | Criterion 3 | Criterion 4 | Finding |
|---|---|---|---|---|---|---|
| Routine advance, level 2 | 169 evaluations on 37 calendar days, 2026-11-03 to 2026-12-19: 100 admits to the agreement stage, 60 ask-a-question outcomes (35 clarification rounds sent, 71 questions), 5 handed to a person, 3 held | Met: at least 10 of each acting kind over more than seven days | Met on actual outcomes: 0 of 100 admits reversed by staff for cause (the 6 later closures were 2 synthetic test cases, 1 written withdrawal by the applicant and 3 agreement declines by applicants); staff withdrew 2 of 71 questions (97.2 percent kept). No blind human sample was taken | Met: no case where the policy acted and a person then held, declined or escalated for cause | Met: 0 of 135 acts happened while the case was paused or after a terminal stage | **Conforms** |
| Agent correspondence, level 2 | 29 readings of 22 messages on 10 calendar days, 2026-12-03 to 2026-12-18: 13 recorded for staff, 3 escalated, 13 unavailable, **0 answers sent** | **Not met**: fewer than 50 decisions and no decision of the acting kind (answer sent) | Not measurable: nothing was sent to compare | Not measurable | Met: nothing acted | **Shortfall for insufficient evidence** |

The agent-correspondence shortfall is a lack of evidence, not an unsafe act: at level 2 the policy has sent
nothing. Three things explain that. Of its 12 invalid model outputs, 9 were refused by the quote-location check
that bead `catalyst-v2-9kg.120` corrected (released 2026-12-19). The policy answers only a reply that is exactly
one known question with at most a greeting and a closing (`correspondence/knowledge`), which few real replies
are. And the model-use approval for drafting an answer (`knowledge_answer_draft`) has been revoked since
2026-12-05 as a quality containment and was never recorded for the current answer pack, so no answer can be sent
whatever the reading. Under the shortfall rule above the acting CTO demotes within one release unless the owner
records otherwise. The acting CTO read the owner's direction of 2026-12-19 (the level 2 qualification
"resumes and completes when the legitimate evidence requirements are satisfied") as that record and did not
demote with release `0fd358d`; the owner is asked to confirm the reading (report 150 section 8). It cannot gather the acting-kind sample until the owner decides the two
knowledge-answer approvals (bead `catalyst-v2-9kg.124`).

Routine advance conforms on the record above, with one amendment found on 2026-12-19: since the release of
`78b3cf5` the recorded approvals for `clarification_draft` and `clarification_check` no longer match the terms
the code computes (two rubric identifiers were added to the fields sent), so every "ask a question" outcome is
held. Admits and hand-offs to a person are unaffected. This also waits on the owner (same bead).

Amendment, 2026-12-20. On 2026-12-19, after the record above was filed, the owner approved the current terms for
`clarification_draft`, `clarification_check`, `knowledge_answer_draft` and `knowledge_answer_check` and kept agent
correspondence at level 2 (reference `owner-2026-12-19-model-use-terms-and-level-2`; each approval was recorded
after its digest was re-read against the one shown to him). The shortfall rule's "unless the owner records
otherwise" is therefore met by his own word and no longer rests on the acting CTO's reading. The pre-call check
then passed for all seven purposes. One held "ask a question" outcome was sent the same evening; the other had
used its attempts before the approval, and is the case `requeue_routine_advance` (section 9, slice H) exists
for. Agent correspondence still has no decision of the acting kind, so its row stays a shortfall
for insufficient evidence until answers are sent and sampled.

## Historical operator scope and current controls

A06 reconciles the bounded December 2 selection, separately dated directions and remaining effect gaps in [096](000-aars/096-AA-AACR-remediation-a06-operator-authority-effects-and-engineering-efficiency.md). Document 009 §2.4 governs future exceptions. The worker continues to use its existing approved grants. Historical classifications and provider receipts retain their original meanings.
