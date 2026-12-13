# User Journeys — catalyst-onboarding-v2

<!-- Engineer-owned: journey name, personas, trigger, linked RTM, critical flag.
     Observational (rebuilt by journey-mapper-agent each audit): Layer, Test file, Status, Coverage, Gaps. -->

Layers: **L3** unit (no database) · **L4** integration against real PostgreSQL (synthetic provider fakes) ·
**L6** end-to-end (real HTTP + worker over a whole stage chain: `test_p4_journey`, `test_p5_journey`,
`test_agent_scenarios`, the real-worker-process test in `test_worker`, and the Playwright
`tests/browser_phone_check.py`, which runs only through `scripts/browser_check.sh`).
Primary map: the case groups in `tests/acceptance.py` (S1, P2–P6 and supporting entries).
Disposition column = bead `catalyst-v2-bbl.10` baseline of 2026-12-10 (deployment state, not test state).

## Journey: applicant-onboarding

Personas: applicant → staff / decision-maker / countersigner (Bob) → active member
Trigger: applicant submits the public access-request form (000-docs/004 J-01)
Linked RTM: REQ-001–REQ-018, REQ-027, REQ-029–REQ-034 (all MUST in 000-docs/002 §7)
critical: true

| # | Step (004) | bbl.10 disposition | Layer | Test file | Status |
|---|---|---|---|---|---|
| J-01 | Intake | complete | L4, L6 | test_intake, test_intake_fields, test_public_intake, test_invitation (TEST-S1-01/02/05, bgl.2/3, 9kg.43); L6: test_p5_journey::test_p5_24, browser_phone_check.py | ✓ |
| J-02 | Duplicate and concurrent submissions | awaiting deployment | L4 | test_intake (TEST-S1-03/04, concurrency loops), test_onboarding_outcomes, test_onboarding_sources (dy7.11.1) | ✓ (no L6) |
| J-03 | Email verification | complete | L4, L6 | test_confirmation (S1-08–10/22), test_worker (S1-06/07, 17–19), test_hold_and_resend; L6: test_worker::test_intake_to_file_sink_through_a_real_worker_process, test_p5_24, browser_phone_check.py, test_agent_scenarios scenario 6a | ✓ |
| J-04 | Evidence collection | complete | L4 | test_evidence (TEST-P3-05/06, 09–20, 54), test_evidence_transport, test_geographic_review | ✓ (no L6) |
| J-05 | Assessment incl. MiniMax failure | complete | L4, L6 | test_assessment (P3-01–03, 08, 21–33), test_provider_retry (t1x.4), test_human_only, test_injection_markers; L6: test_agent_scenarios scenarios 1–3, test_p5_24 (via `admitted`) | ⚠ model via PydanticAI test model only |
| J-06 | Additional answers (questions) | complete | L4, L6 | test_clarification (P3-07, 34–42, 9kg.99), test_question_dispatch; L6: test_agent_scenarios scenario 8 (service-level) | ✓ |
| J-07 | Inbound receive, correlate, process | complete | L4, L6 | test_inbound (P2-01, 07, 12–24), test_processing (P2-02, 08–10, 43), test_mailbox_takeover, test_address_change; L6: test_p5_journey::test_p5_21, test_agent_scenarios scenario 9 | ✓ |
| J-08 | Reminders, autoresponders, loops | blocked (held effects) | L3, L4 | test_reminders (P2-04, 28–31, 35, 45, 50; bgl.7; bbl.18.5), test_signing_reminder (bgl.7; bbl.18.5), test_coordinator (bbl.18.5), test_business_days (L3) | ✓ (no L6) |
| J-09 | Human takeover (pause / staff message) | complete | L4 | test_reminders (P2-05, 11), test_staff_screens (P2-06, 42), test_pause_guard (9kg.6), test_processing (9kg.2), test_screen_walkthrough | ✓ (no L6) |
| J-10 | Qualification decision | awaiting deployment | L4, L6 | test_decision (P3-04, 43–53), test_owner_execution, test_routine_advance, test_decline_notice (oc4.11); L6: test_p4_journey, test_p5_24 (admit via the `decide` service, not the staff route) | ✓ |
| J-11 | NDA | complete | L4, L6 | test_agreements, test_agreement_completion (P4-01–03, 06), test_agreement_parity (bgl.8); L6: test_p4_journey::test_p4_journey_the_default_gate_journey_over_http, test_p5_24 | ⚠ Documenso fake only |
| J-12 | User Agreement + countersign | complete | L4, L6 | test_agreement_completion (P4-01, 05, 06), test_agreement_recovery (D-41–D-44), test_countersign_release (bgl.9); L6: test_p4_journey, test_p5_24 (signing only; countersign not in any journey) | ⚠ countersign L4 only |
| J-13 | Document custody and retrieval | blocked (OR02 restore gate) | L4, L6 | test_agreement_custody (P4-04, 07, 17, 21, 27), test_custody_encryption, test_custody_rotation, test_custody_health; L6: test_p4_journey (retrieve) | ✓ |
| J-14 | Provisioning | complete | L4, L6 | test_provisioning (P5-01, 02, 06–12, 23), test_provisioning_screen, test_parity_mxroute (bgl.10, 9kg.110), test_staff_clearance (dy7.11.8); L6: test_p5_24 | ⚠ MXroute fake only |
| J-15 | Credential delivery + activation | complete | L4, L6 | test_credentials (P5-03, 13–16), test_parity_mxroute (one-time-password welcome), test_link_reveal_schema (bbl.14.1, inert mode, schema only); L6: test_p5_24, test_p5_journey::test_p5_04, browser_phone_check.py (set-password page) | ✓ |
| J-16 | Withdrawal, closure, recovery | awaiting deployment | L4, L6 | test_closure (P5-05, 17, 18, 21, 22), test_lifecycle (t1x.6, a05), test_applicant_instruction (bbl.18.6), test_post_restore, test_signing_reminder (bbl.18.5 withdrawn/paused); L6: test_p5_24 (emailed-link withdrawal → revocation), test_p5_21, test_p5_22, test_agent_scenarios scenarios 6b/7, browser_phone_check.py (withdrawal page) | ✓ |

Coverage: 16/16 steps have ≥1 test (100%). 16/16 have a PostgreSQL (L4) test, so no step relies on L3 alone.
12/16 have an L6 path. The 4 without one are J-02, J-04, J-08 and J-09.
4 steps are marked ⚠ (J-05, J-11, J-12, J-14) because they use fake providers only or part of the step has no L6 test.

### 2026-12-11 incident class (J-08 / J-16)

- **Reminders sent past an unanswered reply (J-08): now covered at L4.** These are the 29 bbl.18.5 tests from PR #312. They show that signing reminders, lapse notices, question reminders and link re-sends all wait while a trusted reply is unprocessed, an unlinked human reply exists or a reserved staff item is open. They also cover orphaned replies being handed to staff and the health check that flags holds over 72 h. Key tests: `test_reminders::test_bbl18_5_question_reminder_holds_for_unlinked_human_reply`, `test_signing_reminder::test_bbl18_5_remind_signing_holds_for_unprocessed_reply`, `test_coordinator::test_bbl18_5_reown_reply_opens_one_item_then_escalates`.
- **Withdrawal received outside the mailbox (J-16): now covered at L4.** PR #313 added 20 bbl.18.6 tests in `test_applicant_instruction`. They show the owner command closes the case, cancels follow-ups, stops the envelope, leaves signed agreements alone, sends nothing, is idempotent and is attributed to the owner. `test_signing_reminder::test_bbl18_5_withdrawn_case_gets_no_signing_reminder_or_lapse` shows a withdrawn case gets no further reminders or lapse notices.
- **Still open:** no L6 test runs the incident sequence (an out-of-band withdrawal recorded, then the reminder and countersign sweeps run, then nothing is sent). Spotting an out-of-band withdrawal still depends on the owner running the command, so no test can show the system notices it by itself.

### Gaps

| Sev | Step | Gap |
|---|---|---|
| P1 | J-16 / J-08 | No L6 test replays the 2026-12-11 incident sequence (owner-recorded withdrawal or pause, then the worker, reminder, lapse and countersign sweeps send nothing). The pieces are tested only at L4. |
| P1 | J-12 | The automatic countersign (bgl.9, `test_countersign_release`) is not part of any journey test. `test_p4_journey` and `test_p5_24` sign both agreements without the Bob countersign path. |
| P1 | J-08, J-09 | Reminder cadence, pause and resume are not exercised in any end-to-end journey (L4 only). J-08 is also bbl.10-blocked, so its tests will be the only evidence when it is turned on. |
| P1 | J-05, J-11, J-14 | Mocked only: MiniMax (PydanticAI test model), Documenso fake and MXroute fake. There is no contract test against the pinned provider versions. Only J-03 has a live check (`test_live_canary`, live-only). |
| P1 | J-02, J-04 | L4 only. The duplicate check and evidence collection are not in an L6 journey. J-02 is awaiting deployment. |
| P2 | J-10 | Journey tests admit through the `decide` service. The staff decision route from #283 is tested only at L4 (`test_decision`). |
| P2 | J-15 | The `one_time_link` credential mode has schema tests only (bbl.14.1, inert). Delivery behaviour arrives with bbl.14.2, which is not on main yet. |

There are no P0 gaps: every step's linked REQ is MUST, and every step has at least one test.
