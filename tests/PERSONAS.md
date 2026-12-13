# Personas — catalyst-onboarding-v2

<!-- Declaration blocks (Tier, Permissions, Critical, Key flows) are engineer-owned. The "Test coverage" table and the
"Coverage:" line under each persona are observational and are rebuilt by persona-coverage-agent at each audit. -->

Snapshot 2026-12-12, worktree head `21c29a5` (v0.2.0). Threshold: 80% of flows (default; `tests/TESTING.md` does not
exist yet). No persona is tagged `Critical: true`. The docs declare no critical tier, so the engineer has to set one.

Flows come only from the repo docs: `002` §2 (users), `004` J-01 to J-16 (journey), `039` §§2, 3, 5 and 10 (Bob and
the four authority classes), `016` F, `018` §7, `021` §9 and `023` §§8 and 15 (staff roles, carried by
`accounts/roles.py`), `034`, `035` and the `011` December 6 decision (first-generation members), and `141` (history
sources). Tests are cited by module. Where an acceptance group in `tests/acceptance.py` maps the flow, its key is
given in brackets.

## applicant

Tier: public (unauthenticated until verified)
Permissions: submit request, prove email control, answer questions, sign agreements, receive access (`002` §2)
Critical: unset
Key flows: intake, duplicates, verification, evidence, additional-answers, correspondence, reminders, nda,
user-agreement, credentials, activation, withdrawal, address-change, ask-bob

| Flow | Source | Tests | Status |
|---|---|---|---|
| intake | J-01 | test_intake, test_public_intake, test_intake_fields, test_invitation [TEST-S1-01..04, bgl.2, bgl.3, 9kg.43] | ✓ |
| duplicates | J-02 | test_intake [TEST-S1-03], test_reference_receipt [bgl.5] | ✓ |
| verification | J-03 | test_confirmation [TEST-S1-05, -08..-10, -22], test_hold_and_resend [9kg.66], test_verification_wording [9kg.80] | ✓ |
| evidence | J-04 | test_evidence [TEST-P3-05..-20] | ✓ |
| additional-answers | J-06 | test_clarification [TEST-P3-07, -34..-42] | ✓ |
| correspondence | J-07 | test_inbound, test_processing [TEST-P2-01..-24, 9kg.98] | ✓ |
| reminders | J-08 | test_reminders, test_signing_reminder, test_business_days [TEST-P2-04, -28..-31, bgl.7, bbl.18.5] | ✓ |
| nda | J-11 | test_agreements, test_p4_journey, test_agreement_parity [TEST-P4-01..-03, bgl.8] | ✓ |
| user-agreement | J-12 | test_agreement_completion, test_p4_journey [TEST-P4-08..-16] | ✓ |
| credentials | J-14 | test_credentials, test_p5_journey, test_link_reveal_schema [TEST-P5-03, -04, -13..-16, bbl.14] | ✓ |
| activation | J-15 | test_p5_journey, test_closure [TEST-P5-18, -21, -22] | ✓ |
| withdrawal | J-16 | test_lifecycle [t1x.6], test_closure, test_applicant_instruction [bbl.18.6] | ✓ |
| address-change | 039 slice G | test_address_change [t1x.8, dy7.12.6] | ✓ |
| ask-bob | 039 slice F | test_agent_correspondence, test_knowledge_entries [t1x.7, dy7.12.4] | ✓ |

Coverage: 14/14 flows (100%)

## first-generation-member

Tier: existing member (imported from Flask v1)
Permissions: none new. Agreements and mailbox already on file (`034`, `035`, `011` Dec 6 duplicate-onboarding decision)
Critical: unset
Key flows: import, duplicate-suppression, agreement-on-file, continue-after-review, envelope-adoption,
signing-timers, mailbox-ownership, release-pending-handover, reply-association, continuation-evidence

| Flow | Source | Tests | Status |
|---|---|---|---|
| import | 035, bgl.16 | test_first_generation_import [bgl.16] | ✓ |
| duplicate-suppression | 011 Dec 6 | test_member_adopt, test_staff_clearance (verified existing member refuses), test_onboarding_outcomes | ✓ |
| agreement-on-file | 011 Dec 6, 9kg.52 | test_intake_notice [9kg.52] | ✓ |
| continue-after-review | 039 slice D | test_legacy_review [t1x.5, bgl.23] | ✓ |
| envelope-adoption | 034 | test_legacy_envelopes, test_member_adopt [bgl.23] | ✓ |
| signing-timers | 034 | test_legacy_signing_cadence, test_legacy_signing_history [bgl.23] | ✓ |
| mailbox-ownership | 034 | test_legacy_mailboxes, test_legacy_mailbox_recovery, test_legacy_mailbox_history, test_legacy_mailbox_takeover [bgl.23, bgl.6] | ✓ |
| release-pending-handover | 034 | test_legacy_release [bgl.23] | ✓ |
| reply-association | 034 | test_mailbox_takeover, test_legacy_mailbox_takeover [bgl.6] | ✓ |
| continuation-evidence | dy7.11.1 | test_onboarding_outcomes, test_onboarding_sources [dy7.11.1] | ✓ |

Coverage: 10/10 flows (100%)

## read-only-staff

Tier: internal staff (group `Read-only staff`, S1-T7, D-23)
Permissions: view application, version, event, challenge, pending action, pause, outbound message
Critical: unset
Key flows: view-applications, view-history, view-pending-work

| Flow | Source | Tests | Status |
|---|---|---|---|
| view-applications | 002 §2 | test_staff [TEST-S1-11, -12] (every write path refused) | ✓ |
| view-history | 002 §2 | test_staff [TEST-S1-12], test_legacy_history [bgl.23] | ✓ |
| view-pending-work | 002 §2 | test_staff [TEST-S1-12] (attention items set apart) | ✓ |

Coverage: 3/3 flows (100%)

## correspondence-decision-maker

Tier: internal staff (group, `016` F)
Permissions: approve_question, decide_uncertain_send, restart_collector, confirm_question_outcome, resolve_exception,
resolve_identity_exception, withdraw_question, send_staff_message, pause/resume_automation
Critical: unset
Key flows: approve-question, decide-uncertain-send, restart-collector, confirm-outcome, resolve-exceptions,
pause-resume, staff-message

| Flow | Source | Tests | Status |
|---|---|---|---|
| approve-question | 016 F | test_outbound, test_clarification, test_question_dispatch [TEST-P2-36] | ✓ |
| decide-uncertain-send | 016 F | test_outbound, test_decline_notice | ✓ |
| restart-collector | 016 F | test_inbound, test_outbound, test_database | ✓ |
| confirm-outcome | 016 F | test_processing, test_clarification, test_staff_notice | ✓ |
| resolve-exceptions | 016 F, J-09 | test_outbound, test_item_resolver, test_screen_walkthrough, test_staff_screens [TEST-P2-42, 9kg.41, 9kg.67] | ✓ |
| pause-resume | J-09, 9kg.2 | test_pause_guard, test_hold_and_resend, test_processing [9kg.6, 9kg.2] | ✓ |
| staff-message | 016 F | test_outbound, test_reminders | ✓ |

Coverage: 7/7 flows (100%)

## qualification-decision-maker

Tier: internal staff (direct grant, `018` §7, POL-05; refused unless `CATALYST_QUALIFICATION_AUTHORITY` is set)
Permissions: record_qualification_decision
Critical: unset
Key flows: record-decision, human-only-path, hold-exit, decline-notice, legacy-bound-decision, authority-gate

| Flow | Source | Tests | Status |
|---|---|---|---|
| record-decision | J-10 | test_decision [TEST-P3-43..-53] | ✓ |
| human-only-path | 018 §20 | test_human_only, test_selection_report [oc4.12, D-35] | ✓ |
| hold-exit | 018 §19 | test_hold_and_resend [9kg.50], test_hold_notice [bgl.24] | ✓ |
| decline-notice | D-55, oc4.11 | test_decline_notice, test_decision [oc4.11] | ✓ |
| legacy-bound-decision | bgl.23 | test_legacy_review | ✓ |
| authority-gate | POL-05 | test_staff_roles [9kg.30], test_authority | ✓ |

Coverage: 6/6 flows (100%)

## provisioning-operator-and-decision-maker

Tier: internal staff (groups `Provisioning operator`/`Provisioning decision-maker`; direct `provisioning-approver`, `023` §§8, 15)
Permissions: operate_provisioning, close_application, approve_provisioning (direct), approve_community_access (direct, optional)
Critical: unset
Key flows: operate, approve, close, credential-recovery, checklist-credential, approval-through-worker, community-access

| Flow | Source | Tests | Status |
|---|---|---|---|
| operate | 023 §15 | test_provisioning, test_provisioning_screen [TEST-P5-06..-12, -19, -20] | ✓ |
| approve | 023 §8, P5-D-3 | test_provisioning [TEST-P5-01, -02], test_staff_roles | ✓ |
| close | 023 §15, POL-12 | test_closure [TEST-P5-05, -17] | ✓ |
| credential-recovery | 023 §11.5 | test_credentials [023 11.5] | ✓ |
| checklist-credential | P5-D-6 | test_credentials [P5-D-6] | ✓ |
| approval-through-worker | dy7.11.8 | test_staff_clearance, test_dispatch_coverage [dy7.11.8] | ✓ |
| community-access | 036 | test_community_access [9kg.81] | ✓ |

Coverage: 7/7 flows (100%)

## agreement-template-owner

Tier: internal staff (group, `021` §9, POL-07)
Permissions: approve_agreement_template
Critical: unset
Key flows: approve-template, current-template-continuity, no-approval-by-code

| Flow | Source | Tests | Status |
|---|---|---|---|
| approve-template | 021 §9 | test_agreements, test_agreement_screens | ✓ |
| current-template-continuity | 9kg.55 | test_template_current [9kg.55] | ✓ |
| no-approval-by-code | D-53, bgl.11 | test_wave1_wording [D-53], test_firstgen_wording [bgl.11] | ✓ |

Coverage: 3/3 flows (100%)

## owner

Tier: owner (class-4 authority, owner-run commands; `002` §2, `039` §10.1)
Permissions: staff accounts and grants, activations, policies and wording, deploy, erasure, restore, key rotation
Critical: unset
Key flows: grant-roles, agent-account, activations, approve-wording, erasure, restore, key-rotation, release,
record-outside-instruction, owner-backfills, owner-digest, reserved-decisions, mail-hold-clearance, legal-hold

| Flow | Source | Tests | Status |
|---|---|---|---|
| grant-roles | POL-13, 029 §17.1 | test_staff_roles [9kg.30, 9kg.56], test_db_roles [6hl.10] | ✓ |
| agent-account | 039 §2 | test_authority [t1x.2] | ✓ |
| activations | 039 §11 | test_routine_advance, test_parity_activation, test_countersign_release [bgl.12, bgl.9] | ✓ |
| approve-wording | D-53, 031 | test_wave1_wording, test_verification_wording [D-53, 9kg.80] | ✓ |
| erasure | 011 §4.6, A11 | test_erasure*, test_retention_due [9kg.32, 9kg.75, 9kg.72] | ✓ |
| restore | 039 §10.1 | test_post_restore, test_restore_rehearsal, test_erasure_replay [TEST-P6-22, -23, -29, 9kg.25] | ✓ |
| key-rotation | 039 §10.1 | test_custody_rotation, test_secret_rotation [9kg.69, TEST-P6-11] | ✓ |
| release | 002 §2, 032 | test_release, test_or04_rollout [TEST-P6-08..-10] | ✓ |
| record-outside-instruction | bbl.18.6 | test_applicant_instruction [bbl.18.6] | ✓ |
| owner-backfills | 039 §10.2 | test_processing [9kg.100], test_address_change [dy7.12.6], test_parity_mxroute [9kg.110] | ✓ |
| owner-digest | 039 slice H | test_coordinator [t1x.9] | ✓ |
| reserved-decisions | 039 §10.1 | test_authority, test_system_authority | ✓ |
| mail-hold-clearance | 039 §10.1 | test_countersign_release (positive clear), test_authority (Bob and ungranted staff refused) | ✓ |
| legal-hold | 011 §4.6, 039 §10.1 | (none). No test records a hold with scope, authority, reason and review date. Only the effect of an open `legal_hold` item is tested (see counsel) | ✗ |

Coverage: 13/14 flows (93%)

## bob (catalyst-bob)

Tier: runtime agent (staff account, never superuser, unusable password; tiers 0 to 2, `039` §§2, 3)
Permissions: delegated actions in `config/authority.py`; class 4 is prepare-only
Critical: unset
Key flows: process-inbound, answer-from-knowledge, lifecycle-admin, address-change, provider-retry, routine-advance,
countersign, held-release, resolve-moot-items, standing-backfills, coordinator, escalate, attribution-and-pause-bound,
imported-continue, unmatched-mail, quiet-while-owed

| Flow | Source | Tests | Status |
|---|---|---|---|
| process-inbound | Tier 0 | test_inbound, test_processing [TEST-P2-01..-24] | ✓ |
| answer-from-knowledge | slice F | test_agent_correspondence, test_live_safety, test_knowledge_entries [t1x.7, dy7.12.4] | ✓ |
| lifecycle-admin | slice E | test_lifecycle [t1x.6] | ✓ |
| address-change | slice G | test_address_change [t1x.8] | ✓ |
| provider-retry | Tier 0 | test_provider_retry [t1x.4] | ✓ |
| routine-advance | Tier 2 | test_routine_advance [bgl.12] | ✓ |
| countersign | slice K | test_countersign_release [bgl.9] | ✓ |
| held-release | slice L | test_held_release, test_system_authority [bbl.12] | ✓ |
| resolve-moot-items | slice M | test_item_resolver [a28.3] | ✓ |
| standing-backfills | slice N | test_standing_backfill [a28.9] | ✓ |
| coordinator | slice H | test_coordinator, test_agent_scenarios [t1x.9, t1x.10] | ✓ |
| escalate | 039 §4 | test_system_authority, test_agent_correspondence, test_coordinator [a28.5] | ✓ (partial; see summary) |
| attribution-and-pause-bound | 039 §2 | test_authority [t1x.2] | ✓ |
| imported-continue | slice D | test_legacy_review [t1x.5] | ✓ |
| unmatched-mail | slice J | test_claims_and_unmatched [9kg.105] | ✓ |
| quiet-while-owed | bbl.18.5 | test_reminders, test_signing_reminder, test_coordinator [bbl.18.5] | ✓ |

Coverage: 16/16 flows (100%)

## counsel

Tier: external (legal; outside the system; acts through the owner or a recorded hold)
Permissions: none in the application
Critical: unset
Key flows: record-legal-hold, hold-blocks-automation, terms-to-a-person, pol10-intake-lock, texts-approved-by-person

| Flow | Source | Tests | Status |
|---|---|---|---|
| record-legal-hold | 011 §4.6, 039 §10.1 | (none). No recording flow exists in code: `legal_hold` appears only as a staff-item reason code that `catalyst_retention_due` and `erasure/catalog.py` read | ✗ |
| hold-blocks-automation | 039 §10.1 | test_retention_due, test_erasure_mail | ✓ |
| terms-to-a-person | 039 §10.1 | test_authority, test_system_authority (`change_agreement_terms`, `interpret_agreement_terms` are Tier 3) | ✓ |
| pol10-intake-lock | 033, 9kg.84 | test_erasure_registry_lock [9kg.84], test_intake_notice (counsel slots) | ✓ |
| texts-approved-by-person | POL-07 | test_agreements, test_agreement_screens, test_wave1_wording | ✓ (in-system half only) |

Coverage: 4/5 flows (80%). At the threshold, not below it

## source-custodians-and-observers

Tier: read-only (seven history-source publishers, six `catalyst-cust-<ext>` custodians, the django_history SELECT-only role; `141`)
Permissions: SELECT on granted columns only, no secrets beyond the login, no network
Critical: unset
Key flows: observe-read-only, least-privilege-units, bounded-waits, scheduled-publication, custodian-capture,
custodian-attestation

| Flow | Source | Tests | Status |
|---|---|---|---|
| observe-read-only | dy7.9.2 | test_source_role [dy7.9.2] | ✓ |
| least-privilege-units | dy7.21 | test_source_cycle [dy7.21] | ✓ |
| bounded-waits | dy7.10.1 | test_source_waits, test_source_role [dy7.10.1], test_held_release [bbl.12] | ✓ |
| scheduled-publication | dy7.10.2 | test_source_cycle [dy7.10.2] | ✓ |
| custodian-capture | 141 §2 | test_onboarding_sources, test_source_cycle (`capture_uid`, contradiction refusal) | ✓ |
| custodian-attestation | dy7.11.8 | test_agreement_recovery, test_staff_clearance [dy7.11.8] | ✓ |

Coverage: 6/6 flows (100%)

## Summary

| Persona | Flows | Covered | % | Below 80%? |
|---|---|---|---|---|
| applicant | 14 | 14 | 100 | no |
| first-generation-member | 10 | 10 | 100 | no |
| read-only-staff | 3 | 3 | 100 | no |
| correspondence-decision-maker | 7 | 7 | 100 | no |
| qualification-decision-maker | 6 | 6 | 100 | no |
| provisioning-operator-and-decision-maker | 7 | 7 | 100 | no |
| agreement-template-owner | 3 | 3 | 100 | no |
| owner | 14 | 13 | 93 | no |
| bob | 16 | 16 | 100 | no |
| counsel | 5 | 4 | 80 | no (at threshold) |
| source-custodians-and-observers | 6 | 6 | 100 | no |

Personas declared: 11. Under threshold: 0. P1 advisories: none fired.

Gaps to note (advisory):

1. **Recording a legal hold** (owner and counsel). `011` §4.6 needs scope, authority, reason, effective date and a
   ninety-day review. Neither a test nor an implementation exists. Only the downstream signal (an open `legal_hold`
   staff item holds retention) is tested. If RTM marks this MUST and a persona is later tagged critical, it becomes
   P0. This is an implementation gap as well as a test gap.
2. **Bob escalation reason codes** (`039` §4). The tests exercise hand-offs, but no test names `applicant_requests_person`.
   Per-code coverage of all ten codes is unverified.
3. **Counsel sits exactly at 80%.** Any new counsel touchpoint added without a test drops the persona below the threshold.
4. **No persona carries `Critical: true`.** The engineer should decide whether `applicant`, `bob` and `owner` are critical.
   If they are, the 100% rule applies and the owner's legal-hold gap triggers.
