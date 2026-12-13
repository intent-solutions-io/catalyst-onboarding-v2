# Requirements Traceability Matrix — Catalyst v2 onboarding
<!-- Managed by rtm-builder-agent. Engineer-edited MoSCoW overrides preserved. -->
<!-- OWNERSHIP BOUNDARY: this file is a DERIVED VIEW. The executable source of truth is tests/acceptance.py
     (enforced by tests/test_acceptance.py and the per-gate report in tests/conftest.py). Change mappings there,
     then rebuild this file. Engineer MoSCoW overrides in the MoSCoW columns below survive rebuilds; an AI
     downgrade of a MUST is refused by escape-scan. -->

Derived from [`tests/acceptance.py`](acceptance.py) (the gated register: case and group ids, mapped test node ids,
P6 partial and live-only evidence), cross-checked against `000-docs/002` §4 (requirements and their priority), §7
(requirement → acceptance test) and its December 4 evidence crosswalk, the case tables in `005`, `016`, `018`,
`021`, `023` and `026`, and the journey stages J-01 to J-16 in `004`. If this file and the register disagree, the
register wins. Rebuilt 2026-12-12 at commit 21c29a5. Covered means at least one gated pytest maps to the row;
it does not certify production activation or operational outcome (`002` crosswalk preamble).

MoSCoW sources: PRD rows carry the **explicit** priority from `002` §4 (all 39 are MUST; some are MUST before pilot or
before real candidate-impacting use). Register rows have no priority in any source; they are tagged **MUST (inferred)**
because every case and supporting group blocks a release gate (`002` §6: a gate passes only when all its cases PASS).
No source defines a SHOULD, COULD or WON'T requirement.

## 1. Summary by tier

| Tier | Rows | Covered | Uncovered | Notes |
|---|---|---|---|---|
| MUST — PRD requirements (explicit, `002` §4) | 39 | 38 | 1 | REQ-023 uncovered (review-check evidence only); REQ-039 covered only indirectly |
| MUST (inferred) — register numbered cases | 227 | 226 | 0 | +1 live-only (TEST-P6-27, drill evidence, not pytest); 13 P6 cases partial with a named residual |
| MUST (inferred) — register supporting groups | 133 | 133 | 0 | design rules, decisions and later-scope beads gated alongside the cases |
| SHOULD | 0 | 0 | 0 | none defined |
| COULD | 0 | 0 | 0 | none defined |
| WON'T | 0 | — | — | none defined |

| Traceability check | Count | Severity |
|---|---|---|
| PRD requirements with no register case | 1 (REQ-023) | P0 by rule; engineer review — PRD itself assigns non-test evidence |
| Register rows with no PRD requirement link | 171 (49 numbered cases, 122 supporting groups) | P1 advisory (orphan or implementation detail; see §3) |
| Test functions named in no register group | 248 of 2719 | P1 advisory (orphaned tests; see §4) |
| PRD §7 ids whose meaning predates the phase spec (stale, not linked) | 8 (TEST-P5-04, P5-06, P6-01 to P6-05; TEST-PL-01 absent) | P1 doc drift in `002` §7 |

## 2. PRD requirements (`002` §4) → register

Links come from `002` §7, the `005` S1.7 requirement column, the §7 extension notes for TEST-P3-09 to 57 and TEST-P4-09
to 32, and the crosswalk's representative tests resolved to the register group that names them today.

| Req ID | MoSCoW | Requirement (crosswalk title) | Journeys | Register cases and groups | Status |
|---|---|---|---|---|---|
| REQ-001 | MUST, invariant | Application dossier | J-01, J-15 | S1 01, 15, 21 | ✓ Covered. Drift: PRD names TEST-P5-04 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-002 | MUST, invariant | Immutable submissions and events | J-02 | S1 03, 15, 21 | ✓ Covered |
| REQ-003 | MUST, invariant | Atomic intake | J-01 | S1 01, 05, 20 | ✓ Covered |
| REQ-004 | MUST, invariant | Durable recoverable jobs | J-03, J-16 | S1 06–07, 17–19 | ✓ Covered |
| REQ-005 | MUST, invariant | Idempotent effects and uncertainty | J-03, J-11, J-14 | P2 03, 25–27, 48–49; P4 03; P5 02; S1 07, 17; D-42 hold, cancel and resume | ✓ Covered |
| REQ-006 | MUST, invariant | One open case per identity | J-02 | S1 03–04, 20 | ✓ Covered |
| REQ-007 | MUST, invariant | Explicit contact confirmation | J-03 | S1 05, 08–10, 22 | ✓ Covered |
| REQ-008 | MUST, invariant | Guarded transitions | J-10, J-11, J-12 | P3 04, 52; P4 01; P5 01; S1 10 | ✓ Covered |
| REQ-009 | MUST | Advisory typed MiniMax output | J-05 | P3 01–03, 07 | ✓ Covered |
| REQ-010 | MUST, invariant | Qualification authority | J-10 | P3 04 | ✓ Covered |
| REQ-011 | MUST, invariant | Verified provider signing completion | J-11, J-12, J-13 | P4 01–02, 08, 31 | ✓ Covered |
| REQ-012 | MUST | Mail policy, bounce and loop handling | J-06, J-07, J-08 | P2 01–02, 04, 07, 12–24, 28–30, 33–38, 40, 43–44, 46–47, 51, 54 | ✓ Covered |
| REQ-013 | MUST | Pause and human takeover | J-09 | P2 05, 11, 31, 45; S1 19; 9kg.6 the pause row is cleared only by an audit… | ✓ Covered |
| REQ-014 | MUST | Staff visibility and resolution | J-09 | P2 06, 32, 39, 41–42, 50, 52–53; S1 12; t1x.9 Bob's coordinator, the reconciler, the ca… | ✓ Covered |
| REQ-015 | MUST | Staff access protections | — | P6 15; S1 11 | ✓ Covered. Drift: PRD names TEST-P6-01 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-016 | MUST, invariant | Mailbox prerequisites and approval | J-14 | P5 01–02 | ✓ Covered |
| REQ-017 | MUST | Welcome after verified provisioning | J-15 | P5 02–03 | ✓ Covered |
| REQ-018 | MUST | Withdraw, close, reopen | J-16 | P5 05, 21; t1x.10 the directive's scenarios run end to end… | ✓ Covered. Drift: PRD names TEST-P5-06 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-019 | MUST, invariant | Public-data exclusion | — | P6 35 | ✓ Covered |
| REQ-020 | MUST, invariant | Logging and token redaction | J-03 | P6 13; S1 16 | ✓ Covered |
| REQ-021 | MUST, invariant | PostgreSQL requirement | — | S1 13 | ✓ Covered |
| REQ-022 | MUST, invariant | Non-production provider isolation | — | P2 40; S1 14 | ✓ Covered |
| REQ-023 | MUST, invariant | No coding-agent product operations | — | (none) | ✗ **Uncovered** — No register case. PRD §7 names a PR review check (no workflow operation from hooks or CI) as the evidence, not a test |
| REQ-024 | MUST, invariant | Preserve legacy records | — | bgl.16 the first-generation import converts eve… | ✓ Covered. Drift: PRD names TEST-PL-01, absent from the register |
| REQ-025 | MUST | Backup and demonstrated restore | — | P6 22, 25 | ✓ Covered. Drift: PRD names TEST-P6-02 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-026 | MUST | Bounded reversible routing | — | P6 12, 26 | ✓ Covered. Drift: PRD names TEST-P6-03 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-027 | MUST | Abuse controls and uniform responses | J-01, J-02 | S1 01–03 | ✓ Covered. Drift: PRD names TEST-P6-04 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-028 | MUST (before pilot) | Retention and deletion | — | 9kg.75 the owner's monthly report lists who is… | ✓ Covered. Drift: PRD names TEST-P6-05 with a meaning its phase spec later changed (stale id, not linked) |
| REQ-029 | MUST, invariant | Restricted evidence collection | J-04 | P3 05–06 | ✓ Covered |
| REQ-030 | MUST | Required details and limited visibility | J-12 | P4 05 | ✓ Covered |
| REQ-031 | MUST, invariant | NDA before User Agreement | J-11, J-12 | P4 06; Removed gates fail (negative controls) | ✓ Covered |
| REQ-032 | MUST, invariant | Custody independent of execution | J-13 | P4 04, 07; Removed gates fail (negative controls) | ✓ Covered |
| REQ-033 | MUST, invariant | Adopted inputs and version lineage | J-03, J-05 | P3 08; S1 08, 22 | ✓ Covered |
| REQ-034 | MUST | Process before applying answers | J-07, J-08 | P2 04, 08–10, 17, 30, 50 | ✓ Covered |
| REQ-035 | MUST (before real candidate-impacting use) | Versioned policy and provenance | — | P3 01, 08; D-35 decision rationale and policy reference | ✓ Covered — PRD §7 says the decision-level test is unassigned; the crosswalk test now in the D-35 rationale group covers it |
| REQ-036 | MUST (before real candidate-impacting use) | Separate capability from strength | — | D-35 decision rationale and policy reference | ✓ Covered — Covered by the D-35 rationale group; PRD §4 states the missing-evidence rule is a flag, not an enforced invariant, and the §7-named flag test is not in the register |
| REQ-037 | MUST (before real candidate-impacting use) | Alternatives, corrections and review | — | D-35 question rules (gap, alternative route, sc… | ✓ Covered — PRD §7 says unassigned; the crosswalk test now in the D-35 question-rules group covers it |
| REQ-038 | MUST (before real candidate-impacting use) | Suspension and human-only path | — | D-35 human-only assessment | ✓ Covered |
| REQ-039 | MUST (before real candidate-impacting use) | Selection evaluation before activation | — | oc4.12 the human-only assessment path completed… | ◐ Indirect: the only linked test (selection report) sits in the oc4.12 human-only group; no case proves evaluation against a versioned set with a blind human baseline |

## 3. Register rows (`tests/acceptance.py`) → requirements

One row per gated case or supporting group, in gate order. Tests: count of mapped node ids (each `module::function`,
optionally one `[id]` instance) and the modules they live in; the node ids themselves are in the register only.
Orphan rows name no PRD requirement: numbered cases are phase-spec requirements the PRD never itemized; supporting
groups are design rules or later-scope decisions whose source the label cites.

| Case / group | Gate | MoSCoW | Description | Tests (modules) | REQ links | Status |
|---|---|---|---|---|---|---|
| TEST-S1-01 | GATE-S1 | MUST (inferred) | valid synthetic submission (005 S1.7) | 5 (intake, onboarding_outcomes) | REQ-001, REQ-003, REQ-027 | ✓ Covered |
| TEST-S1-02 | GATE-S1 | MUST (inferred) | invalid submissions: missing fields, malformed email, over-long fields, too many fields, oversized body, miss… (005 S1.7) | 6 (intake) | REQ-027 | ✓ Covered |
| TEST-S1-03 | GATE-S1 | MUST (inferred) | repeat submissions: same email key with case, whitespace and Unicode variants; a plus-addressed variant (dist… (005 S1.7) | 11 (intake) | REQ-002, REQ-006, REQ-027 | ✓ Covered |
| TEST-S1-04 | GATE-S1 | MUST (inferred) | concurrent submissions with one email key, using a deterministic seam (both requests pass the "no open applic… (005 S1.7) | 5 (intake) | REQ-006 | ✓ Covered |
| TEST-S1-05 | GATE-S1 | MUST (inferred) | database failure injected after the application insert and after the action insert; connection loss before th… (005 S1.7) | 7 (confirmation, intake) | REQ-003, REQ-007 | ✓ Covered |
| TEST-S1-06 | GATE-S1 | MUST (inferred) | worker processes the send action (005 S1.7) | 9 (acceptance, worker) | REQ-004 | ✓ Covered |
| TEST-S1-07 | GATE-S1 | MUST (inferred) | worker interruption: (a) claimed, then stopped before sending; (b) the sink accepted the message, then stoppe… (005 S1.7) | 5 (worker) | REQ-004, REQ-005 | ✓ Covered |
| TEST-S1-08 | GATE-S1 | MUST (inferred) | open the link (GET), then confirm (POST) (005 S1.7) | 6 (confirmation) | REQ-007, REQ-033 | ✓ Covered |
| TEST-S1-09 | GATE-S1 | MUST (inferred) | expired (by database clock), already-used, superseded and tampered tokens; a token signed with a retired key… (005 S1.7) | 8 (confirmation) | REQ-007 | ✓ Covered |
| TEST-S1-10 | GATE-S1 | MUST (inferred) | two concurrent confirmations of one valid link; a confirmation racing a repeat submission (005 S1.7) | 3 (confirmation) | REQ-007, REQ-008 | ✓ Covered |
| TEST-S1-11 | GATE-S1 | MUST (inferred) | access by anonymous, authenticated non-staff, staff without the group, and read-only staff attempting add, ch… (005 S1.7) | 9 (acceptance, staff) | REQ-015 | ✓ Covered |
| TEST-S1-12 | GATE-S1 | MUST (inferred) | read-only staff open the application created in TEST-S1-01; the group's permission set (005 S1.7) | 6 (staff) | REQ-014 | ✓ Covered |
| TEST-S1-13 | GATE-S1 | MUST (inferred) | settings pointed at a non-PostgreSQL engine, checked through `manage.py check`, the worker command and applic… (005 S1.7) | 9 (database, guards, startup +1) | REQ-021 | ✓ Covered |
| TEST-S1-14 | GATE-S1 | MUST (inferred) | provider isolation: SMTP backend or any provider credential variable outside production; network access to a… (005 S1.7) | 14 (acceptance, guards, network_guard +2) | REQ-022 | ✓ Covered |
| TEST-S1-15 | GATE-S1 | MUST (inferred) | history completeness across the whole flow (005 S1.7) | 5 (acceptance, db_roles) | REQ-001, REQ-002 | ✓ Covered |
| TEST-S1-16 | GATE-S1 | MUST (inferred) | log capture across the whole flow, including refused confirmations and 4xx responses, on application and Djan… (005 S1.7) | 3 (acceptance, confirmation) | REQ-020 | ✓ Covered |
| TEST-S1-17 | GATE-S1 | MUST (inferred) | lease fencing: a stale worker's late result after another worker reclaimed the action (005 S1.7) | 2 (worker) | REQ-004, REQ-005 | ✓ Covered |
| TEST-S1-18 | GATE-S1 | MUST (inferred) | poison action: a handler that always crashes the worker, and one that always raises (005 S1.7) | 6 (acceptance, worker) | REQ-004 | ✓ Covered |
| TEST-S1-19 | GATE-S1 | MUST (inferred) | the worker ignores `held` actions and actions of a paused subject; two workers racing for one action; re-runn… (005 S1.7) | 4 (worker) | REQ-004, REQ-013 | ✓ Covered |
| TEST-S1-20 | GATE-S1 | MUST (inferred) | schema integrity: constraints exist by introspection; `makemigrations --check` reports no drift; no `workflow… (005 S1.7) | 13 (acceptance, data_model, database) | REQ-003, REQ-006 | ✓ Covered |
| TEST-S1-21 | GATE-S1 | MUST (inferred) | append-only enforcement on the protected history tables (ADR-14 decided: privileges plus triggers, D-17) (005 S1.7) | 11 (db_roles) | REQ-001, REQ-002 | ✓ Covered |
| TEST-S1-22 | GATE-S1 | MUST (inferred) | intervening unverified submissions: version 1 submitted and its link sent; version 2 (different answers, same… (005 S1.7) | 2 (confirmation) | REQ-007, REQ-033 | ✓ Covered |
| ADR-14 runtime role contract | GATE-S1 | MUST (inferred) | supporting group | 8 (db_roles, staff, worker) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| GATE-S1 enforcement | GATE-S1 | MUST (inferred) | supporting group | 29 (acceptance, ci_lane, ci_shards) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| D-21 test-only privileged reset | GATE-S1 | MUST (inferred) | supporting group | 3 (db_roles) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P2-01 | GATE-P2 | MUST (inferred) | A reply is correlated to its approved message and the questions it carried (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-02 | GATE-P2 | MUST (inferred) | A single autoresponder is classified and never answered, without suppressing or pausing; crossing the loop th… (016 §7) | 2 (processing) | REQ-012 | ✓ Covered |
| TEST-P2-03 | GATE-P2 | MUST (inferred) | An unknown send outcome is reconciled, never blindly retried (016 §7) | 1 (outbound) | REQ-005 | ✓ Covered |
| TEST-P2-04 | GATE-P2 | MUST (inferred) | Reminder race: a reminder is held, not cancelled, while a trusted reply awaits processing (016 §7) | 8 (reminders) | REQ-012, REQ-034 | ✓ Covered |
| TEST-P2-05 | GATE-P2 | MUST (inferred) | A pause stops every automated kind; resume reschedules without a burst and changes no question status (016 §7) | 4 (outbound, reminders, worker) | REQ-013 | ✓ Covered |
| TEST-P2-06 | GATE-P2 | MUST (inferred) | Staff resolve an exception without SSH, leaving an immutable resolution record (016 §7) | 4 (processing, reminders, staff_screens) | REQ-014 | ✓ Covered |
| TEST-P2-07 | GATE-P2 | MUST (inferred) | A `UIDVALIDITY` change resynchronizes with no new downstream effect and alerts staff (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-08 | GATE-P2 | MUST (inferred) | A partial answer leaves the rest open (016 §7) | 4 (processing, reminders) | REQ-034 | ✓ Covered |
| TEST-P2-09 | GATE-P2 | MUST (inferred) | An acknowledgement is not an answer (016 §7) | 2 (processing) | REQ-034 | ✓ Covered |
| TEST-P2-10 | GATE-P2 | MUST (inferred) | An autoresponder satisfies nothing (016 §7) | 1 (processing) | REQ-034 | ✓ Covered |
| TEST-P2-11 | GATE-P2 | MUST (inferred) | A confirmed staff message is sent while paused, and no automated action runs (016 §7) | 1 (reminders) | REQ-013 | ✓ Covered |
| TEST-P2-12 | GATE-P2 | MUST (inferred) | Duplicates cause no new effect: the same UID fetched twice, a question approved twice, identical bytes seen a… (016 §7) | 4 (inbound, outbound) | REQ-012 | ✓ Covered |
| TEST-P2-13 | GATE-P2 | MUST (inferred) | *(revised)* The same Message-ID with different bytes, **including identical Message-ID, size and date**, is k… (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-14 | GATE-P2 | MUST (inferred) | Malformed MIME gives an `exception` row with recorded defects, and the cursor passes it (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-15 | GATE-P2 | MUST (inferred) | An oversize message or part is recorded as omitted, with no body fetch beyond the cap (016 §7) | 2 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-16 | GATE-P2 | MUST (inferred) | A mismatched sender has no effect on questions or reminders and opens a staff item (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-17 | GATE-P2 | MUST (inferred) | *(revised)* One fixture per trust-table row, each a header from the trusted authserv-id unless stated: `dmarc… (016 §7) | 1 (inbound) | REQ-012, REQ-034 | ✓ Covered |
| TEST-P2-18 | GATE-P2 | MUST (inferred) | Unmatched mail reaches the queue; a reply to a closed application is never applied to a newer one (016 §7) | 3 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-19 | GATE-P2 | MUST (inferred) | A collector killed mid-message loses nothing and duplicates nothing (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-20 | GATE-P2 | MUST (inferred) | *(revised)* A lost or regressed cursor enters `recovery` (through the recovery command when the row is missin… (016 §7) | 3 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-21 | GATE-P2 | MUST (inferred) | Two collectors: the fence stops the stale one, including a lease that expires between two messages (016 §7) | 1 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-22 | GATE-P2 | MUST (inferred) | *(revised)* Two workers race for one collect action: one claim, one successor; an ordinary final failure keep… (016 §7) | 2 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-23 | GATE-P2 | MUST (inferred) | *(revised)* An authentication failure blocks the cursor with no successor and no retry chain, and only `resta… (016 §7) | 4 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-24 | GATE-P2 | MUST (inferred) | A plaintext server and a bad certificate are refused (016 §7) | 4 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-25 | GATE-P2 | MUST (inferred) | *(revised)* An unknown outcome becomes `uncertain`. Test-declared provider evidence with the matching Message… (016 §7) | 4 (inbound, outbound) | REQ-005 | ✓ Covered |
| TEST-P2-26 | GATE-P2 | MUST (inferred) | *(revised)* With no admissible evidence the outcome stays unknown and goes to staff. `abandon` records `opera… (016 §7) | 9 (erasure_replay, inbound, outbound) | REQ-005 | ✓ Covered |
| TEST-P2-27 | GATE-P2 | MUST (inferred) | *(revised)* A crash after a 250 reply and before recording leaves the attempt `sending`; the next claim goes… (016 §7) | 3 (outbound) | REQ-005 | ✓ Covered |
| TEST-P2-28 | GATE-P2 | MUST (inferred) | *(revised)* Reminder-race matrix, including a recent partial batch that does **not** satisfy the watermark (016 §7) | 6 (reminders) | REQ-012 | ✓ Covered |
| TEST-P2-29 | GATE-P2 | MUST (inferred) | Cadence, maximum, quiet hours and minimum gap (synthetic settings); escalation after the last reminder (016 §7) | 6 (reminders) | REQ-012 | ✓ Covered |
| TEST-P2-30 | GATE-P2 | MUST (inferred) | *(revised)* Only `satisfied` and `withdrawn` cancel; a partial answer keeps reminders; the projection never r… (016 §7) | 4 (reminders) | REQ-012, REQ-034 | ✓ Covered |
| TEST-P2-31 | GATE-P2 | MUST (inferred) | A pause during a running reminder; resume across several questions and applications causes no burst (016 §7) | 1 (reminders) | REQ-013 | ✓ Covered |
| TEST-P2-32 | GATE-P2 | MUST (inferred) | Staff confirmation racing `process_reply`: exactly one wins (016 §7) | 2 (processing) | REQ-014 | ✓ Covered |
| TEST-P2-33 | GATE-P2 | MUST (inferred) | A hard bounce for our Message-ID and the verified recipient pauses automation; a soft bounce is recorded only… (016 §7) | 2 (processing) | REQ-012 | ✓ Covered |
| TEST-P2-34 | GATE-P2 | MUST (inferred) | The loop threshold pauses automation and opens a staff item (016 §7) | 2 (processing) | REQ-012 | ✓ Covered |
| TEST-P2-35 | GATE-P2 | MUST (inferred) | A late reply to a satisfied or withdrawn question changes nothing (016 §7) | 2 (reminders) | REQ-012 | ✓ Covered |
| TEST-P2-36 | GATE-P2 | MUST (inferred) | The recipient is always the frozen verified address, never `From`, `Reply-To` or typed text (016 §7) | 3 (outbound, question_dispatch, reminders) | REQ-012 | ✓ Covered |
| TEST-P2-37 | GATE-P2 | MUST (inferred) | Template approval and immutability, the allow-list, and enforcement of the secret-bearing flag (016 §7) | 1 (outbound) | REQ-012 | ✓ Covered |
| TEST-P2-38 | GATE-P2 | MUST (inferred) | Header-injection attempts are rejected outbound (016 §7) | 2 (outbound) | REQ-012 | ✓ Covered |
| TEST-P2-39 | GATE-P2 | MUST (inferred) | *(revised)* Schema and grants: column-level UPDATE only, no DELETE, `ApprovedMessage` content fixed after ins… (016 §7) | 5 (inbound, outbound) | REQ-014 | ✓ Covered |
| TEST-P2-40 | GATE-P2 | MUST (inferred) | Guards: start-up refusal, the connect-time peer check before any credential, and refusal of credentials or pr… (016 §7) | 8 (guards, inbound, network_guard +1) | REQ-012, REQ-022 | ✓ Covered |
| TEST-P2-41 | GATE-P2 | MUST (inferred) | *(revised)* Each G query returns its seeded anomaly, tested in the B task named in section 4 G (016 §7) | 10 (inbound, outbound, processing +1) | REQ-014 | ✓ Covered |
| TEST-P2-42 | GATE-P2 | MUST (inferred) | Admin: each named action needs its permission; everything else stays read-only; hostile text is escaped (016 §7) | 29 (admission_proposals, staff, staff_notice +1) | REQ-014 | ✓ Covered |
| TEST-P2-43 | GATE-P2 | MUST (inferred) | A held `interpret_reply` is never claimed; no model client is imported; no network call outside the transports (016 §7) | 15 (processing) | REQ-012 | ✓ Covered |
| TEST-P2-44 | GATE-P2 | MUST (inferred) | Quote stripping and derivation golden cases per `derivation_version` (016 §7) | 3 (inbound, processing) | REQ-012 | ✓ Covered |
| TEST-P2-45 | GATE-P2 | MUST (inferred) | *(revised)* Staff message: preview and confirmation of the exact content and recipient. A changed digest, a c… (016 §7) | 5 (outbound, reminders) | REQ-013 | ✓ Covered |
| TEST-P2-46 | GATE-P2 | MUST (inferred) | A `UIDVALIDITY` change mid-batch, and a crash during resync (016 §7) | 2 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-47 | GATE-P2 | MUST (inferred) | *(revised)* Confirmation links are redacted from base64, quoted-printable (soft breaks), percent-encoded, HTM… (016 §7) | 5 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-48 | GATE-P2 | MUST (inferred) | *(new)* SMTP outcome matrix by protocol phase. Channel phases (connection, greeting, TLS, AUTH, MAIL FROM) gi… (016 §7) | 11 (outbound) | REQ-005 | ✓ Covered |
| TEST-P2-49 | GATE-P2 | MUST (inferred) | *(new)* A restarted worker sends exactly the frozen approved message, even after a new template version is ap… (016 §7) | 2 (outbound) | REQ-005 | ✓ Covered |
| TEST-P2-50 | GATE-P2 | MUST (inferred) | *(new)* Withdrawal: it records actor, reason and an event; cancels only that question's `queued` and `held` r… (016 §7) | 3 (reminders) | REQ-014, REQ-034 | ✓ Covered |
| TEST-P2-51 | GATE-P2 | MUST (inferred) | *(new)* Bootstrap records its start mode, and `from_now` records the omitted history; bootstrap refuses when… (016 §7) | 2 (inbound) | REQ-012 | ✓ Covered |
| TEST-P2-52 | GATE-P2 | MUST (inferred) | *(new)* Role matrix: each service refuses without its permission; identity resolution, unknown-send decisions… (016 §7) | 10 (outbound, processing, reminders +1) | REQ-014 | ✓ Covered |
| TEST-P2-53 | GATE-P2 | MUST (inferred) | *(new)* An unmatched item's resolution leaves an immutable record with no application; no dummy application i… (016 §7) | 1 (processing) | REQ-014 | ✓ Covered |
| TEST-P2-54 | GATE-P2 | MUST (inferred) | *(new)* No association, resolution or staff message changes the verified address, the recipient, an adoption… (016 §7) | 4 (processing, reminders) | REQ-012 | ✓ Covered |
| TEST-P3-01 | GATE-P3 | MUST (inferred) | typed output stored with provenance; citations resolve (018 §9) | 3 (assessment, assessment_narratives) | REQ-009, REQ-035 | ✓ Covered |
| TEST-P3-02 | GATE-P3 | MUST (inferred) | model failure (error, timeout, malformed after repair, budget) goes to staff; no stage change (018 §9) | 3 (assessment) | REQ-009 | ✓ Covered |
| TEST-P3-03 | GATE-P3 | MUST (inferred) | prompt-injection evidence is data; output still schema-bound; flags shown; no side effect (018 §9) | 1 (assessment) | REQ-009 | ✓ Covered |
| TEST-P3-04 | GATE-P3 | MUST (inferred) | no decision without authority (POL-05 undecided refuses everyone, superusers included) (018 §9) | 3 (decision, owner_execution) | REQ-008, REQ-010 | ✓ Covered |
| TEST-P3-05 | GATE-P3 | MUST (inferred) | disallowed and private hosts refused; nothing stored (018 §9) | 4 (evidence) | REQ-029 | ✓ Covered |
| TEST-P3-06 | GATE-P3 | MUST (inferred) | unavailable source path: bounded retry, then `unavailable`, the policy staff item (018 §9) | 1 (evidence) | REQ-029 | ✓ Covered |
| TEST-P3-07 | GATE-P3 | MUST (inferred) | an answer re-enters assessment once; a duplicate trigger is a no-op (018 §9) | 1 (clarification) | REQ-009 | ✓ Covered |
| TEST-P3-08 | GATE-P3 | MUST (inferred) | the run records its explicit input version and ignores a newer unadopted one (018 §9) | 2 (assessment) | REQ-033, REQ-035 | ✓ Covered |
| TEST-P3-09 | GATE-P3 | MUST (inferred) | activation releases only eligible held rows, versioned, with events (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-10 | GATE-P3 | MUST (inferred) | slot creation per claim and approved source; changed adoption refused (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-11 | GATE-P3 | MUST (inferred) | address classification table (mapped, metadata, CGNAT, loopback, ULA, unspecified, decimal, octal, hex) (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-12 | GATE-P3 | MUST (inferred) | mixed DNS answers refuse; connection to the validated IP; peer mismatch refused before bytes (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-13 | GATE-P3 | MUST (inferred) | redirects: unlisted refused, listed followed, https to http refused, more than 3 refused (018 §9) | 2 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-14 | GATE-P3 | MUST (inferred) | byte cap gives truncation with the digest over bytes read; the deadline stops a slow drip (018 §9) | 3 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-15 | GATE-P3 | MUST (inferred) | content type, userinfo and IP-literal URLs refused; refused is never retried (018 §9) | 4 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-16 | GATE-P3 | MUST (inferred) | no cookies, auth headers or proxy use; logs hold host and code only (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-17 | GATE-P3 | MUST (inferred) | captures are immutable; no raw-bytes column; derivative flag enforced (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-18 | GATE-P3 | MUST (inferred) | an unavailable or private source is recorded as unavailable, never as a negative finding (018 §9) | 2 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-19 | GATE-P3 | MUST (inferred) | exactly one run is enqueued when the last two fetches commit concurrently (018 §9) | 2 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-20 | GATE-P3 | MUST (inferred) | a required unavailable item holds for staff; "proceed without" enqueues the run (018 §9) | 2 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-21 | GATE-P3 | MUST (inferred) | the snapshot manifest and digest; foreign captures refused (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-22 | GATE-P3 | MUST (inferred) | a fabricated alias or a quote not found verbatim fails validation, repairs once, then staff (018 §9) | 2 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-23 | GATE-P3 | MUST (inferred) | `admit` with an unsupported required criterion is flagged, not altered (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-24 | GATE-P3 | MUST (inferred) | delimiter and role-marker injection is neutralized; the rendered request keeps its fencing (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-25 | GATE-P3 | MUST (inferred) | malformed output: one repair, never a third request in the attempt; nothing partial stored. Since 2026-12 (`9… (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-26 | GATE-P3 | MUST (inferred) | budgets per run and per application, including a race for the last unit on separate connections (018 §9) | 5 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-27 | GATE-P3 | MUST (inferred) | provider timeout and server error: at most the stated attempts, then `failed` (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-28 | GATE-P3 | MUST (inferred) | input changed between freeze and call: `refused: input_changed`, no call (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-29 | GATE-P3 | MUST (inferred) | minimization: canary values (name, email, identifiers, notes, headers) never appear in the request (018 §9) | 2 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-30 | GATE-P3 | MUST (inferred) | the live-model guard refuses every environment; no key is read; real requests are disabled in tests (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-31 | GATE-P3 | MUST (inferred) | crash after the call: the recorded invocation is counted; at most one result per snapshot (018 §9) | 3 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-32 | GATE-P3 | MUST (inferred) | a provider reasoning part is never persisted (018 §9) | 1 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-33 | GATE-P3 | MUST (inferred) | a tampered prompt pack is refused; a new version keeps old runs intact (018 §9) | 2 (assessment) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-34 | GATE-P3 | MUST (inferred) | a model-proposed question is stored proposed and unsendable until approved; URLs and credential requests refu… (018 §9) | 3 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-35 | GATE-P3 | MUST (inferred) | question deduplication and the round cap (018 §9) | 1 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-36 | GATE-P3 | MUST (inferred) | staff author a question through a screen and it is sent through P2 (018 §9) | 2 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-37 | GATE-P3 | MUST (inferred) | one reply causes at most one interpretation call (coalescing) (018 §9) | 2 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-38 | GATE-P3 | MUST (inferred) | ineligible replies (staff-associated, truncated, degraded, automatic, empty) make no call (018 §9) | 4 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-39 | GATE-P3 | MUST (inferred) | a reply telling the model to mark questions satisfied changes nothing; staff still confirm (018 §9) | 4 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-40 | GATE-P3 | MUST (inferred) | evidence required but absent is reported (018 §9) | 2 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-41 | GATE-P3 | MUST (inferred) | interpretation racing staff confirmation or a re-derivation ends superseded or text changed (018 §9) | 5 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-42 | GATE-P3 | MUST (inferred) | reassessment uses a new snapshot including confirmed answers; rounds bounded (018 §9) | 4 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-43 | GATE-P3 | MUST (inferred) | a decision needs the latest valid run on the current adopted version; a stale run is refused (018 §9) | 1 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-44 | GATE-P3 | MUST (inferred) | decision atomicity and the held P4 follow-on; no model result creates one (018 §9) | 3 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-45 | GATE-P3 | MUST (inferred) | two concurrent decisions: one wins (018 §9) | 1 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-46 | GATE-P3 | MUST (inferred) | decisions are append-only for every role (018 §9) | 2 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-47 | GATE-P3 | MUST (inferred) | an identity staff item blocks a decision; `admit` refused while paused (018 §9) | 2 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-48 | GATE-P3 | MUST (inferred) | the decision screen shows claims, observations, "cannot prove", assessment, limitations and only permitted ou… (018 §9) | 3 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-49 | GATE-P3 | MUST (inferred) | repeat submission after decline follows the fail-closed J-02 rule (018 §9) | 1 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-50 | GATE-P3 | MUST (inferred) | static checks: `assessments` imports nothing from agreements or provisioning; no transition or code branch re… (018 §9) | 3 (assessment, clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-51 | GATE-P3 | MUST (inferred) | a decision is refused after a re-fetch, a newly confirmed answer or a changed question set since the snapshot… (018 §9) | 4 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-52 | GATE-P3 | MUST (inferred) | the stage cannot enter a decided state without a decision row in the same transaction (trigger) (018 §9) | 3 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-53 | GATE-P3 | MUST (inferred) | a superuser is refused after POL-05 is recorded; the authority setting takes only the one rule the code imple… (018 §9) | 2 (decision) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-54 | GATE-P3 | MUST (inferred) | `classify(ip)` has no environment branch; fixtures pass only through a `fixture_only` source refused outside… (018 §9) | 1 (evidence) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-55 | GATE-P3 | MUST (inferred) | `interpret_message` is cancelled by a staff decision; a staff decision before the call stops the disclosure (018 §9) | 1 (clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-56 | GATE-P3 | MUST (inferred) | a crash inside the lease with a recorded invocation yields at most the stated requests per snapshot; no refun… (018 §9) | 4 (assessment, clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| TEST-P3-57 | GATE-P3 | MUST (inferred) | canary values in free text (claim text, page text, reply text) are scrubbed from the request; `names_applican… (018 §9) | 7 (assessment, clarification) | REQ-008, REQ-009, REQ-010, REQ-029, REQ-033, REQ-034 | ✓ Covered |
| D-35 question rules (gap, alternative route, screen) | GATE-P3 | MUST (inferred) | supporting group | 3 (clarification) | REQ-037 | ✓ Covered |
| D-35 decision rationale and policy reference | GATE-P3 | MUST (inferred) | supporting group | 4 (decision) | REQ-035, REQ-036 | ✓ Covered |
| D-35 human-only assessment | GATE-P3 | MUST (inferred) | supporting group | 4 (decision) | REQ-038 | ✓ Covered |
| TEST-P4-01 | GATE-P4 | MUST (inferred) | no next agreement before the previous one passed its gate (021 §12) | 2 (agreement_completion, p4_journey) | REQ-008, REQ-011 | ✓ Covered |
| TEST-P4-02 | GATE-P4 | MUST (inferred) | completion needs a fresh provider read at the moment of use (021 §12) | 3 (agreement_completion, p4_journey) | REQ-011 | ✓ Covered |
| TEST-P4-03 | GATE-P4 | MUST (inferred) | a duplicate create is never sent; one envelope per instance (021 §12) | 2 (agreements) | REQ-005 | ✓ Covered |
| TEST-P4-04 | GATE-P4 | MUST (inferred) | checksum recorded and re-verified; custody stored outside the database and repository (021 §12) | 4 (agreement_custody) | REQ-032 | ✓ Covered |
| TEST-P4-05 | GATE-P4 | MUST (inferred) | an agreement waits for its required details; visibility limited to named roles (021 §12) | 3 (agreement_custody, p4_journey) | REQ-030 | ✓ Covered |
| TEST-P4-06 | GATE-P4 | MUST (inferred) | the User Agreement is neither shown, linked nor created before NDA `signing_complete_verified` (021 §12) | 4 (agreement_completion, agreement_recovery, p4_journey) | REQ-031 | ✓ Covered |
| TEST-P4-07 | GATE-P4 | MUST (inferred) | a custody failure leaves signing verified, issues nothing, and blocks only under the custody gate (021 §12) | 6 (agreement_custody, p4_journey) | REQ-032 | ✓ Covered |
| TEST-P4-08 | GATE-P4 | MUST (inferred) | webhook authentication: a missing or wrong secret is refused, compared in constant time (021 §12) | 3 (agreement_completion) | REQ-011 | ✓ Covered |
| TEST-P4-09 | GATE-P4 | MUST (inferred) | activation releases only eligible held `issue_nda` rows, versioned, with events (021 §12) | 4 (agreements, p4_journey) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-10 | GATE-P4 | MUST (inferred) | the instance and its key are committed before any provider call (021 §12) | 1 (agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-11 | GATE-P4 | MUST (inferred) | an uncertain create reconciles on admissible evidence, else goes to a decision-maker; never a blind retry (021 §12) | 7 (agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-12 | GATE-P4 | MUST (inferred) | distribute re-reads first; an uncertain distribute reconciles without a second send (021 §12) | 7 (agreement_completion, agreement_parity, agreement_recovery +1) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-13 | GATE-P4 | MUST (inferred) | duplicate and out-of-order webhooks are no-ops; a webhook alone never verifies (021 §12) | 5 (agreement_completion, agreement_recovery) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-14 | GATE-P4 | MUST (inferred) | a lost webhook is caught by the reconciliation sweep (021 §12) | 2 (agreement_completion, agreement_recovery) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-15 | GATE-P4 | MUST (inferred) | partial signing, rejection, expiry and cancellation each reach the right status and a staff item (021 §12) | 2 (agreement_completion) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-16 | GATE-P4 | MUST (inferred) | a read showing another template, envelope or `externalId` never verifies (021 §12) | 1 (agreement_completion) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-17 | GATE-P4 | MUST (inferred) | every document retrieval is audited; access needs its permission (021 §12) | 2 (agreement_custody) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-18 | GATE-P4 | MUST (inferred) | 429 with `Retry-After` is honoured within the attempt bound; provider down goes to staff (create and distribu… (021 §12) | 5 (agreement_completion, agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-19 | GATE-P4 | MUST (inferred) | after the last gate: `agreements_complete` and one held provisioning action, nothing more (021 §12) | 2 (agreement_custody, p4_journey) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-20 | GATE-P4 | MUST (inferred) | a real Documenso host and credentials are refused outside an authorized environment (021 §12) | 4 (agreement_completion, agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-21 | GATE-P4 | MUST (inferred) | the staff screen shows the three statuses separately; actions need their permissions; hostile text escaped (021 §12) | 6 (agreement_custody, p4_journey) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-22 | GATE-P4 | MUST (inferred) | a pause stops every automated agreement action; resume reschedules without a burst (create and distribute in… (021 §12) | 4 (agreement_completion, agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-23 | GATE-P4 | MUST (inferred) | webhook flooding is harmless: reads coalesce per instance with a minimum interval; an unknown key gets the sa… (021 §12) | 3 (agreement_completion, agreement_recovery) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-24 | GATE-P4 | MUST (inferred) | signing tokens and links from the provider are never stored, logged or rendered (the fake returns them) (021 §12) | 3 (agreement_completion, agreements, p4_journey) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-25 | GATE-P4 | MUST (inferred) | distribute refuses when the recipient is no longer the verified address, the application is paused or a hard… (021 §12) | 4 (agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-26 | GATE-P4 | MUST (inferred) | protected history, one live instance per type and the D-15 database backstop hold for every role, bypassing s… (021 §12) | 2 (agreement_recovery, agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-27 | GATE-P4 | MUST (inferred) | retrieval: audit written before release, denied attempts recorded, a checksum mismatch refuses and opens a st… (021 §12) | 6 (agreement_custody) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-28 | GATE-P4 | MUST (inferred) | the provider client refuses redirects off host, oversize responses, bad TLS and non-PDF downloads (021 §12) | 2 (agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-29 | GATE-P4 | MUST (inferred) | cancel is reconciled at the provider; a completion on a superseded or cancelled instance goes to staff, never… (021 §12) | 5 (agreement_completion, agreement_recovery) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-30 | GATE-P4 | MUST (inferred) | a late orphan envelope (the old key) is never verified, is cancelled and opens a staff item (021 §12) | 8 (agreement_recovery, agreements) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-31 | GATE-P4 | MUST (inferred) | the next agreement waits for a fresh read at the moment of issue; a recipient set changed at the provider nev… (021 §12) | 2 (agreement_completion) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| TEST-P4-32 | GATE-P4 | MUST (inferred) | withdrawal, closure or a hold during `agreements` cancels every live envelope and issues nothing more (021 §12) | 4 (agreement_completion) | REQ-005, REQ-008, REQ-011, REQ-030, REQ-031, REQ-032 | ✓ Covered |
| D-41 provider email and the cancellation message | GATE-P4 | MUST (inferred) | supporting group | 2 (agreement_recovery) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| D-42 hold, cancel and resume | GATE-P4 | MUST (inferred) | supporting group | 10 (agreement_recovery) | REQ-005 | ✓ Covered |
| D-43 agreement integrity after verification | GATE-P4 | MUST (inferred) | supporting group | 4 (agreement_recovery) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| D-44 reconciliation while paused and bounded watches | GATE-P4 | MUST (inferred) | supporting group | 5 (agreement_recovery) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.1 correspondence evidence is append-only | GATE-P4 | MUST (inferred) | supporting group | 4 (inbound, outbound) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.2 a system pause needs decision-maker review | GATE-P4 | MUST (inferred) | supporting group | 2 (processing) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.3 a hard bounce blocks every send | GATE-P4 | MUST (inferred) | supporting group | 2 (processing) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| Removed gates fail (negative controls) | GATE-P4 | MUST (inferred) | supporting group | 3 (p4_journey) | REQ-031, REQ-032 | ✓ Covered |
| TEST-P5-01 | GATE-P5 | MUST (inferred) | Provisioning starts only through the owner's activation, on an application at `agreements_complete` whose pre… (023 §9) | 4 (p5_journey, provisioning) | REQ-008, REQ-016 | ✓ Covered |
| TEST-P5-02 | GATE-P5 | MUST (inferred) | A changed prerequisite (an integrity hold, custody, details, contact, pause, delivery block, withdrawal) refu… (023 §9) | 7 (p5_journey, provisioning) | REQ-005, REQ-016, REQ-017 | ✓ Covered |
| TEST-P5-03 | GATE-P5 | MUST (inferred) | Activation needs verified provisioning **and** completed credential setup. A sent invitation is not enough. (023 §9) | 4 (credentials) | REQ-017 | ✓ Covered |
| TEST-P5-04 | GATE-P5 | MUST (inferred) | The welcome is queued in the activation transaction and sent later; a welcome bounce opens a staff item. (023 §9) | 2 (credentials, p5_journey) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-05 | GATE-P5 | MUST (inferred) | Withdrawal and closure stop provisioning and record every revocation obligation, without deleting anything. (023 §9) | 4 (closure) | REQ-018 | ✓ Covered |
| TEST-P5-06 | GATE-P5 | MUST (inferred) | Naming: reserved and role addresses are refused; a collision gets the next suffix; an exception needs review;… (023 §9) | 4 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-07 | GATE-P5 | MUST (inferred) | Approval binds the exact address, quota, limit, method and prerequisite digest; a stale screen refuses. (023 §9) | 3 (p5_journey, provisioning, provisioning_screen) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-08 | GATE-P5 | MUST (inferred) | A request and its attempt are committed before any adapter call. (023 §9) | 3 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-09 | GATE-P5 | MUST (inferred) | An uncertain create is reconciled by reading that mailbox. An existing mailbox Catalyst did not create is a c… (023 §9) | 6 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-10 | GATE-P5 | MUST (inferred) | Duplicate or concurrent requests never create a second mailbox or overwrite another. (023 §9) | 3 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-11 | GATE-P5 | MUST (inferred) | On the checklist path, the verifier must differ from the creator. (023 §9) | 1 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-12 | GATE-P5 | MUST (inferred) | An SMTP acceptance alone never verifies a mailbox. (023 §9) | 2 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-13 | GATE-P5 | MUST (inferred) | The setup token is hash-only, single-use and expiring. A repeated or expired link refuses. A new invitation c… (023 §9) | 6 (credentials) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-14 | GATE-P5 | MUST (inferred) | The invitation goes to the verified external address, re-checked at send time and at redemption, never to the… (023 §9) | 5 (credentials) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-15 | GATE-P5 | MUST (inferred) | The chosen password appears in no record, event, log, exception or payload. (023 §9) | 5 (credentials, provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-16 | GATE-P5 | MUST (inferred) | An unknown password-set outcome blocks activation and is never replayed blindly. (023 §9) | 3 (credentials) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-17 | GATE-P5 | MUST (inferred) | Stop intent survives an in-flight create or credential operation. A late mailbox is recovered without a welco… (023 §9) | 5 (closure) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-18 | GATE-P5 | MUST (inferred) | Revocation outcomes are tracked separately. An unsupported check stays unresolved. No whole-account suspend i… (023 §9) | 7 (closure, p5_journey) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-19 | GATE-P5 | MUST (inferred) | The staff screen shows approval, creation, verification, setup, activation and revocation separately; actions… (023 §9) | 17 (provisioning_screen) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-20 | GATE-P5 | MUST (inferred) | Managing access never grants reading applicant mail or signed documents. (023 §9) | 1 (provisioning_screen) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-21 | GATE-P5 | MUST (inferred) | Withdrawal confirmation: GET displays and POST commits; an emailed "withdraw" only creates a review item. (023 §9) | 4 (closure, p5_journey) | REQ-018 | ✓ Covered |
| TEST-P5-22 | GATE-P5 | MUST (inferred) | No automatic no-response closure; reopening inherits nothing. (023 §9) | 5 (closure, p5_journey) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-23 | GATE-P5 | MUST (inferred) | The live adapter and any provider key are refused outside an authorized environment. (023 §9) | 3 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P5-24 | GATE-P5 | MUST (inferred) | The synthetic journey from intake to agreements to mailbox to activation, and from withdrawal to revocation,… (023 §9) | 1 (p5_journey) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| P5 records are append-only for every role | GATE-P5 | MUST (inferred) | supporting group | 2 (credentials, provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 023 11.11 supersession and the bounded watch | GATE-P5 | MUST (inferred) | supporting group | 7 (provisioning) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 023 11.5 bounded credential recovery | GATE-P5 | MUST (inferred) | supporting group | 3 (credentials) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| P5-D-6 the checklist credential is a separate contingency | GATE-P5 | MUST (inferred) | supporting group | 1 (credentials) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| Removed gates fail (P5 negative controls) | GATE-P5 | MUST (inferred) | supporting group | 2 (p5_journey) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-01 | GATE-STAGING | MUST (inferred) | The image: digest-pinned base, hash-locked dependencies, non-root, read-only root filesystem, no secret in an… (026 §11) | 7 (image, release, staging_compose) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: verifying the attestation on the host with the force-command |
| TEST-P6-02 | GATE-STAGING | MUST (inferred) | `check --deploy` is clean under staging settings. (026 §11) | 1 (startup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-03 | GATE-STAGING | MUST (inferred) | The guards accept `staging`, refuse unknown environments and provider variables, and refuse a production-shap… (026 §11) | 12 (guards, startup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-04 | GATE-STAGING | MUST (inferred) | Web, worker and fetcher connect only as their roles (the fetcher's narrower); none has an owner, retention, a… (026 §11) | 10 (fetcher_role, staging_compose, startup +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-05 | GATE-STAGING | MUST (inferred) | `migrate` runs once as the owner and is idempotent; `/readyz` is red while the schema is behind. (026 §11) | 1 (health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-06 | GATE-STAGING | MUST (inferred) | Role provisioning is idempotent; attributes and memberships match; staging credentials differ from test. (026 §11) | 3 (db_roles) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-07 | GATE-STAGING | MUST (inferred) | Liveness makes no database call; readiness fails on a database outage, a wrong role or a schema behind; the p… (026 §11) | 6 (health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-08 | GATE-STAGING | MUST (inferred) | A deploy through the wrapper's hooks goes green; a planted fault auto-reverts and holds; a revert never runs… (026 §11) | 2 (release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-09 | GATE-STAGING | MUST (inferred) | A forward-only release is refused by the auto-revert path. (026 §11) | 6 (release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-10 | GATE-STAGING | MUST (inferred) | The deployment receipt is written and matches the readback; a mismatch fails the deploy. (026 §11) | 7 (or04_rollout, release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-11 | GATE-STAGING | MUST (inferred) | Secrets exist only in tmpfs and never in container configuration; rotation by recreation takes effect. (026 §11) | 9 (secret_rotation, staging_compose, startup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: tmpfs for the secret files on the host |
| TEST-P6-12 | GATE-STAGING | MUST (inferred) | The public proxy forwards only the listed applicant paths, including path-normalization variants. (026 §11) | 4 (cutover, staging_compose, staging_proxy) | REQ-026 | ✓ Covered |
| TEST-P6-13 | GATE-STAGING | MUST (inferred) | Sentinel token and webhook-secret strings appear in no proxy, application, WSGI or database log. (026 §11) | 4 (cutover, image, staging_compose +1) | REQ-020 | ✓ Covered · partial: the webhook secret, mounted only at the pilot |
| TEST-P6-14 | GATE-STAGING | MUST (inferred) | Cookie flags, HSTS, CSP and `no-store` on token paths are present; a spoofed forwarded header is ignored. (026 §11) | 11 (cutover, staging_proxy, startup +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-15 | GATE-STAGING | MUST (inferred) | The staff host is unreachable from any device not enrolled as a named staff device; a login without the secon… (026 §11) | 17 (staff_two_factor, staging_compose, staging_proxy) | REQ-015 | ✓ Covered · partial: the named-device network restriction |
| TEST-P6-16 | GATE-STAGING | MUST (inferred) | The webhook is unmounted by default; enabled, it refuses a bad secret, a wrong method, an oversized body and… (026 §11) | 4 (agreement_completion, staging_proxy) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: live enabled refusals, size and source limits |
| TEST-P6-17 | GATE-STAGING | MUST (inferred) | Stopping the worker raises the liveness alert, and recovery clears it. (026 §11) | 9 (staging_alerts, startup, system_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-18 | GATE-STAGING | MUST (inferred) | Stopping the fake IMAP server raises the collector alert, verified as delivered (dry run first). (026 §11) | 3 (inbound, staging_alerts) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: live, once staging has inbound mail (the pilot) |
| TEST-P6-19 | GATE-STAGING | MUST (inferred) | Planted faults raise the uncertain-send, hard-bounce and custody-failure signals. (026 §11) | 10 (outbound, system_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: the uncertain send and custody states live |
| TEST-P6-20 | GATE-STAGING | MUST (inferred) | Dead man: stopping the health timer alerts; stopping timer and worker together is caught by the sweep. (026 §11) | 5 (staging_alerts, system_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-21 | GATE-STAGING | MUST (inferred) | Backup coherence: dump, custody copy and manifest verify; a row committed mid-backup is absent; a failed run… (026 §11) | 9 (backup_commands, db_roles, staging_alerts) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: the failed run's alert from the scheduled job; the custody key direct… |
| TEST-P6-22 | GATE-STAGING | MUST (inferred) | The full restore drill from the archive, with RPO and RTO recorded and reconciliation before the worker start… (026 §11) | 6 (backup_commands, post_restore, restore_rehearsal +1) | REQ-025 | ✓ Covered |
| TEST-P6-23 | GATE-STAGING | MUST (inferred) | Each restore negative control fails the drill. (026 §11) | 7 (backup_commands, post_restore, restore_rehearsal) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-24 | GATE-STAGING | MUST (inferred) | A deploy is refused when the pre-deploy backup is missing or stale. (026 §11) | 4 (release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-25 | GATE-STAGING | MUST (inferred) | Rollback rehearsal: image N+1 to N against an expanded schema, and the restore path. (026 §11) | 3 (release, restore_rehearsal) | REQ-025 | ✓ Covered |
| TEST-P6-26 | GATE-STAGING | MUST (inferred) | The cutover rehearsal on the staging proxy: switch and rollback, the LMS default byte-identical, R2 paths kep… (026 §11) | 3 (cutover) | REQ-026 | ✓ Covered |
| TEST-P6-27 | GATE-STAGING | MUST (inferred) | A dark deploy makes zero provider calls with every activation held. | live only: scripts/staging_check.sh, the dark deploy | — | Live-only (drill evidence, not pytest) |
| TEST-P6-28 | GATE-STAGING | MUST (inferred) | Staging has no route to production hosts or real providers, and holds no production secret; the fetcher's egr… (026 §11) | 28 (egress, guards, staging_compose) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: the operator-supplied deny list of the estate's real production hosts… |
| TEST-P6-29 | GATE-STAGING | MUST (inferred) | After a restore, every token and session issued before it is refused, a token consumed after the restore poin… (026 §11) | 6 (erasure_replay, post_restore) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-30 | GATE-STAGING | MUST (inferred) | The fetcher reaches only the database and the egress proxy; through the proxy it reaches none of the denied r… (026 §11) | 11 (egress, fetcher_role, startup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-31 | GATE-STAGING | MUST (inferred) | The deploy force-command refuses an image digest without this repository's attestation, and no fork or pull-r… (026 §11) | 2 (release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: the deploy force-command on the host |
| TEST-P6-32 | GATE-STAGING | MUST (inferred) | Django refuses staff, admin and health paths on the public host name, independent of the proxy. (026 §11) | 5 (health, startup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-33 | GATE-STAGING | MUST (inferred) | The proxy's skip matcher equals `PRIVATE_PATHS` (generated from it), and PostgreSQL's logging parameters are… (026 §11) | 3 (staging_compose, staging_proxy) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-34 | GATE-STAGING | MUST (inferred) | Duplicate and replayed webhook deliveries change nothing twice. (026 §11) | 2 (agreement_completion) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: live, with the webhook mounted at the pilot |
| TEST-P6-35 | GATE-STAGING | MUST (inferred) | Backup receipts, alerts and committed evidence contain no personal data; the manifest and output directory ha… (026 §11) | 15 (backup_commands, personal_data_scan, staging_alerts +1) | REQ-019 | ✓ Covered · partial: the receipt step's scan on a host (9kg.40 built it; CI runs it over t… |
| TEST-P6-36 | GATE-STAGING | MUST (inferred) | Each secret-class rotation works as section 5 states, including link fallback and a leak rotation. (026 §11) | 8 (agreement_completion, secret_rotation) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) · partial: the administrator's password and provider tokens (procedures only, 02… |
| TEST-P6-37 | GATE-STAGING | MUST (inferred) | The image has a vulnerability scan and a bill of materials, and contains no test, git or beads content. (026 §11) | 3 (image, release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| TEST-P6-38 | GATE-STAGING | MUST (inferred) | A planted sentinel never reaches an alert delivered to Buzz. (026 §11) | 3 (staging_alerts, system_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.3 injection markers tell technical prose from instructions, and a superseded marker s… | GATE-STAGING | MUST (inferred) | supporting group | 7 (injection_markers) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.12.3 marker set 3: hard markers block, soft markers are only noted, for assessments a… | GATE-STAGING | MUST (inferred) | supporting group | 39 (clarification, injection_markers) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.61 segmented journal recovery and constant-size usage reads | GATE-STAGING | MUST (inferred) | supporting group | 12 (journal_segments) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.12 the live model branch and the routine-advance policy act only under their activati… | GATE-STAGING | MUST (inferred) | supporting group | 38 (evidence_transport, live_workflow_regressions, parity_activation +2) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.2 a system pause resumes only past its cause (pre-staging hardening) | GATE-STAGING | MUST (inferred) | supporting group | 2 (processing) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.33 effects after the backup point are reconciled before the hold lifts (029 section 6… | GATE-STAGING | MUST (inferred) | supporting group | 25 (agreement_recovery, guards, post_restore +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.49 the read-only Sent-folder evidence source and the production mail-host allow-list… | GATE-STAGING | MUST (inferred) | supporting group | 8 (guards, inbound) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.6 applicant mail carries the configured display name and Reply-To, the swap lifts the… | GATE-STAGING | MUST (inferred) | supporting group | 19 (legacy_mailbox_takeover, mailbox_takeover) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.51 every unbounded wait has an age bound in the health report (029 section 5.2) | GATE-STAGING | MUST (inferred) | supporting group | 3 (system_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.57 held send_decline, issue_nda and provision follow-ons (agreements_complete) have t… | GATE-STAGING | MUST (inferred) | supporting group | 2 (system_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.81 optional reviewed community access, protective removal and recovery (036; syntheti… | GATE-STAGING | MUST (inferred) | supporting group | 35 (community_access) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.30 the staff role matrix, the grant command and the append-only grant record (029 sec… | GATE-STAGING | MUST (inferred) | supporting group | 9 (staff_roles) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.56 the read-only grant-ledger audit reconciles memberships and direct permissions wit… | GATE-STAGING | MUST (inferred) | supporting group | 3 (staff_roles) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.50 the hold exit through the decision service and the staff verification resend (018… | GATE-STAGING | MUST (inferred) | supporting group | 7 (hold_and_resend) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.66 the expiry of an unverified application's only link opens one staff item the resen… | GATE-STAGING | MUST (inferred) | supporting group | 5 (hold_and_resend) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.67 every staff resolution and decision button shows a plain label and submits its cod… | GATE-STAGING | MUST (inferred) | supporting group | 3 (staff_screens) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| oc4.12 the human-only assessment path completed for a launch with model advice disabled (… | GATE-STAGING | MUST (inferred) | supporting group | 14 (human_only, selection_report) | REQ-039 | ✓ Covered |
| 9kg.32 the authorized erasure path, audited, retry-safe and recorded outside the backup (… | GATE-STAGING | MUST (inferred) | supporting group | 24 (erasure) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.72 a person invited who never applied is named to the erasure by reference, never by… | GATE-STAGING | MUST (inferred) | supporting group | 2 (erasure_lookup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.71 replay recovers unmatched mail and refuses unresolved digest-only counters | GATE-STAGING | MUST (inferred) | supporting group | 5 (erasure_replay_orphans) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.25 the erasure record replayed after a restore before the review and the lift (029 se… | GATE-STAGING | MUST (inferred) | supporting group | 10 (erasure, erasure_replay) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.28 pulled journal copies require a verified receiver receipt before the source record… | GATE-STAGING | MUST (inferred) | supporting group | 13 (journal_gateway, journal_pull) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.60 the effect journal shipped off the host, its lag paged, and a restore behind the s… | GATE-STAGING | MUST (inferred) | supporting group | 11 (journal_shipping) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.31.11 production is admitted in code with every live refusal in force, and its stack… | GATE-STAGING | MUST (inferred) | supporting group | 12 (guards, staging_compose, startup) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.76 an envelope created after the backup for an agreement the restore dropped opens an… | GATE-STAGING | MUST (inferred) | supporting group | 4 (post_restore) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.77 the confirmation, setup and withdrawal mails leave production only through the pin… | GATE-STAGING | MUST (inferred) | supporting group | 9 (django_mail) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.79 in production only the worker and the post-restore step have a route to the mail h… | GATE-STAGING | MUST (inferred) | supporting group | 1 (staging_compose) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.78.2 the production stack ships the journal off the host and its egress check passes… | GATE-STAGING | MUST (inferred) | supporting group | 2 (egress, staging_compose) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.78.3 the stack check runs against either stack definition and refuses an unknown one… | GATE-STAGING | MUST (inferred) | supporting group | 5 (staging_compose) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.78.1 the deploy adapters name their stack in every alert and verify TLS outside stagi… | GATE-STAGING | MUST (inferred) | supporting group | 6 (release, staging_alerts) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.62 every effect a restore cannot undo is classified, and an unclassified one or a new… | GATE-STAGING | MUST (inferred) | supporting group | 9 (effect_registry) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.80 a live environment sends only owner-approved verification wording and shows no una… | GATE-STAGING | MUST (inferred) | supporting group | 5 (verification_wording) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.84 the provisional POL-10 values ship filled and lock real intake in a live environme… | GATE-STAGING | MUST (inferred) | supporting group | 3 (erasure_registry_lock) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.75 the owner's monthly report lists who is due for erasure, by reference only, exactl… | GATE-STAGING | MUST (inferred) | supporting group | 2 (retention_due) | REQ-028 | ✓ Covered |
| D-53 the real wave 1 wording is added as drafts, never approved by code, and served live… | GATE-STAGING | MUST (inferred) | supporting group | 1 (wave1_wording) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.11 the first generation's wording loads from a private source as new versions with th… | GATE-STAGING | MUST (inferred) | supporting group | 22 (agreement_parity, firstgen_wording, parity_mxroute +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.87 the live browser canary records no address or token, follows only this run's verif… | GATE-STAGING | MUST (inferred) | supporting group | 13 (live_canary) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.87 pages that post a form never send no-referrer, so a real browser's own post is not… | GATE-STAGING | MUST (inferred) | supporting group | 2 (referrer_policy) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.85 a live environment holds the internal cohort to the trial: no decline, nothing rat… | GATE-STAGING | MUST (inferred) | supporting group | 3 (cohort_boundary) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.98 a reply threaded to mail we sent, from the verified address, is trusted without a… | GATE-STAGING | MUST (inferred) | supporting group | 3 (inbound, mailbox_takeover) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.99 at activation level 2 the reply policy applies only a valid, unflagged reading tha… | GATE-STAGING | MUST (inferred) | supporting group | 8 (clarification, decision) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.100 the owner-run re-check releases held replies that pass the rule in force through… | GATE-STAGING | MUST (inferred) | supporting group | 7 (processing) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.104 a rejected assessment answer is asked for once more before a person is, every req… | GATE-STAGING | MUST (inferred) | supporting group | 7 (assessment) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.109 a list the model wrote another way is read as the list it means, a refused answer… | GATE-STAGING | MUST (inferred) | supporting group | 11 (assessment, clarification) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.4 a failed provider call is retried on a widening schedule for up to 24 hours before… | GATE-STAGING | MUST (inferred) | supporting group | 12 (provider_retry) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.110 a mail-host outage costs a mailbox setup no password and no round: the round wait… | GATE-STAGING | MUST (inferred) | supporting group | 9 (parity_mxroute) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.70 the custody key store's faults page under their own codes, an erased document's ab… | GATE-STAGING | MUST (inferred) | supporting group | 9 (custody_health) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.69 the custody wrapping key rotated and the old key retired, so no key opens a remnan… | GATE-STAGING | MUST (inferred) | supporting group | 11 (custody_rotation) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.34 custody sealed at rest with per-document keys outside the backup, recoverable and… | GATE-STAGING | MUST (inferred) | supporting group | 34 (custody_encryption) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.55 one current agreement template preserves historical approvals and legacy continuat… | GATE-STAGING | MUST (inferred) | supporting group | 6 (template_current) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.47 staff screens for the shell-only agreement states (021 section 20) | GATE-STAGING | MUST (inferred) | supporting group | 9 (agreement_screens) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.53 uncertain agreement reconciliation records provider-read evidence and refuses unsu… | GATE-STAGING | MUST (inferred) | supporting group | 4 (agreement_screens) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.54 completed envelopes after uncertain distribution reach normal verification and cus… | GATE-STAGING | MUST (inferred) | supporting group | 2 (agreement_custody) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.73 model provider handoffs follow possible disclosure | GATE-STAGING | MUST (inferred) | supporting group | 4 (erasure_model_handoffs) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.58 restored transaction IDs cannot reuse old resume, decision or signing evidence | GATE-STAGING | MUST (inferred) | supporting group | 2 (restore_transaction_guards) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.6 the pause row is cleared only by an audited resume (database guard) | GATE-STAGING | MUST (inferred) | supporting group | 11 (pause_guard) | REQ-013 | ✓ Covered |
| 9kg.29 every public endpoint is limited per client and per subject, keyed on the proxy's… | GATE-STAGING | MUST (inferred) | supporting group | 9 (throttle) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.43 intake is invitation-only by default, enforced in the service, spent once at confi… | GATE-STAGING | MUST (inferred) | supporting group | 8 (invitation) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.2 the intake mode comes from the environment; open intake accepts anyone on the exact… | GATE-STAGING | MUST (inferred) | supporting group | 18 (brand_assets, live_canary, public_intake +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.52 the data notice renders from one approved template on the intake page and in the i… | GATE-STAGING | MUST (inferred) | supporting group | 17 (intake_notice) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| oc4.11 a decline sends exactly one notice from the owner-approved template through the P2… | GATE-STAGING | MUST (inferred) | supporting group | 20 (decision, decline_notice, hold_notice) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| oc4.9 the lease fence before each request and the repair, the half-lease check, the heart… | GATE-STAGING | MUST (inferred) | supporting group | 29 (live_safety) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| oc4.10 the real-use defects: a dead reservation holds no slot, a handler defect requeues… | GATE-STAGING | MUST (inferred) | supporting group | 7 (human_only, live_safety) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.5 the database freezes inbound provenance and outbound and reply-link identity for ev… | GATE-STAGING | MUST (inferred) | supporting group | 12 (provenance_freezes) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.41 every enabled exceptional state is handled from a supported screen; refused forms… | GATE-STAGING | MUST (inferred) | supporting group | 23 (screen_walkthrough) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 6hl.10 the administrator login reaches only the role-provisioning step (internal-launch b… | GATE-STAGING | MUST (inferred) | supporting group | 3 (db_roles) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.5 every application carries a unique CAT- reference that is never an authenticator; a… | GATE-STAGING | MUST (inferred) | supporting group | 22 (reference_receipt) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 uncertain legacy mailboxes have explicit dispositions and one native successor | GATE-STAGING | MUST (inferred) | supporting group | 10 (legacy_mailbox_recovery) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 current source mailbox and delivery facts govern handover | GATE-STAGING | MUST (inferred) | supporting group | 7 (legacy_mailbox_history) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 release-pending imports enter native provisioning once after reviewed handover | GATE-STAGING | MUST (inferred) | supporting group | 10 (legacy_release) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 imported mailbox ownership precedes native access revocation | GATE-STAGING | MUST (inferred) | supporting group | 9 (legacy_mailboxes) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 legacy signing timers retain delivery evidence, consumed reminders and quiet-perio… | GATE-STAGING | MUST (inferred) | supporting group | 11 (legacy_signing_cadence, legacy_signing_history) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 existing legacy envelopes are adopted without duplicate creation and verified by n… | GATE-STAGING | MUST (inferred) | supporting group | 18 (first_generation_import, legacy_envelopes, member_adopt +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 verified pre-signing legacy cases reach a bound human decision without operation r… | GATE-STAGING | MUST (inferred) | supporting group | 14 (legacy_review) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.23 staff can inspect preserved legacy case history with dossier permissions, safe ren… | GATE-STAGING | MUST (inferred) | supporting group | 6 (legacy_history) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.3 the request form collects the first-generation fields with their limits (parity tra… | GATE-STAGING | MUST (inferred) | supporting group | 11 (intake_fields) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.4 geographic matches require human review before evidence or model use (034 row 8) | GATE-STAGING | MUST (inferred) | supporting group | 6 (geographic_review) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| 9kg.74 historical erasure keys preserve recovery across rotation | GATE-STAGING | MUST (inferred) | supporting group | 6 (erasure_key_history) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.15 staff talent search uses confirmed self-reported profiles (034 row 12) | GATE-STAGING | MUST (inferred) | supporting group | 6 (talent) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.16 the first-generation import converts every v1 record, reports every row and keeps… | GATE-STAGING | MUST (inferred) | supporting group | 8 (first_generation_import) | REQ-024 | ✓ Covered |
| bgl.8 service-sent signing link and cover, the return page, the 300 s poll, the details r… | GATE-STAGING | MUST (inferred) | supporting group | 15 (agreement_parity, onboarding_outcomes, onboarding_sources) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.9 automated company countersignature with a single-writer claim, and the automatic re… | GATE-STAGING | MUST (inferred) | supporting group | 33 (countersign_release, inbound, parity_mxroute) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.10 the live mail-host adapter, the first-name username policy and the one-time-passwo… | GATE-STAGING | MUST (inferred) | supporting group | 33 (onboarding_outcomes, onboarding_sources, parity_mxroute) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.7 the follow-up cadence matches the first generation: business days, one reminder in… | GATE-STAGING | MUST (inferred) | supporting group | 22 (business_days, data_model, lifecycle +3) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.24 the still-in-review note goes once, ten business days into a hold, only behind its… | GATE-STAGING | MUST (inferred) | supporting group | 10 (hold_notice, intake_presentation) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bgl.14 the Twenty projection, the applicant file note and the daily details fill, behind… | GATE-STAGING | MUST (inferred) | supporting group | 22 (effect_registry, twenty_projection) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| asa the worker deletes an erased person's mail copies for the mail_sent and mail_inbox ha… | GATE-STAGING | MUST (inferred) | supporting group | 4 (erasure_mail) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.2 the authority matrix, Bob's agent account and the agent actor type (039 slice A) | GATE-STAGING | MUST (inferred) | supporting group | 6 (authority) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.8 an address change is trusted only when the verified address and the new address bot… | GATE-STAGING | MUST (inferred) | supporting group | 13 (address_change) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.7 Bob answers applicant email from the approved knowledge base and escalates what it… | GATE-STAGING | MUST (inferred) | supporting group | 24 (agent_correspondence, live_safety) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.6 the agent re-sends expired links, closes unverified and inactive cases administrati… | GATE-STAGING | MUST (inferred) | supporting group | 12 (lifecycle) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.5 imported first-generation cases continue on the normal path after their review (039… | GATE-STAGING | MUST (inferred) | supporting group | 6 (legacy_review) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.9 Bob's coordinator, the reconciler, the case timeline, the owner digest and the reco… | GATE-STAGING | MUST (inferred) | supporting group | 22 (coordinator) | REQ-014 | ✓ Covered |
| 9kg.105 and 9kg.106 a case with no claims goes on, and unmatched mail is filed by rule (0… | GATE-STAGING | MUST (inferred) | supporting group | 6 (claims_and_unmatched) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| t1x.10 the directive's scenarios run end to end across the agent slices | GATE-STAGING | MUST (inferred) | supporting group | 19 (agent_scenarios) | REQ-018 | ✓ Covered |
| 9kg.108 and 9kg.109 who accepted an answer is told to the model; refused and stopped mode… | GATE-STAGING | MUST (inferred) | supporting group | 5 (assessment_provenance) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.11.1 an applicant already in progress obtains continuation evidence for its own histo… | GATE-STAGING | MUST (inferred) | supporting group | 6 (onboarding_outcomes, onboarding_sources) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.12.4 owner-decided knowledge entries load, select on their topics, and a proposal is… | GATE-STAGING | MUST (inferred) | supporting group | 8 (knowledge_entries) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.9.2 the django_history source observer runs as its own SELECT-only database role and… | GATE-STAGING | MUST (inferred) | supporting group | 25 (source_role) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.10.1 discovery is bounded, deduplicated by original obligation and backs off in the o… | GATE-STAGING | MUST (inferred) | supporting group | 26 (source_role, source_waits) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.10.2 scheduled publication resumes the original row without recursive refresh | GATE-STAGING | MUST (inferred) | supporting group | 22 (source_cycle) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.21 every onboarding-history role has its own least-privilege unit definition | GATE-STAGING | MUST (inferred) | supporting group | 8 (source_cycle) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.11.2 every guarded effect is discovered, explicitly held or explicitly exempt | GATE-STAGING | MUST (inferred) | supporting group | 48 (address_change, dispatch_coverage, onboarding_outcomes +2) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| nyf.3 the PydanticAI boundary: tool-less, uninstrumented specialists built at one site, o… | GATE-STAGING | MUST (inferred) | supporting group | 30 (live_safety, pydanticai_boundary) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.11.8 staff approval clears through the worker under a scoped receipt | GATE-STAGING | MUST (inferred) | supporting group | 15 (dispatch_coverage, staff_clearance) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.11.8 checklist records are exempt after a strict approval; agreement reissue refuses… | GATE-STAGING | MUST (inferred) | supporting group | 12 (agreement_recovery, staff_clearance) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| dy7.12.6 held mismatch replies held before slice G are offered the two-sided confirmation… | GATE-STAGING | MUST (inferred) | supporting group | 18 (address_change) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| a28.5 system-run onboarding actions are Bob's delegated actions in one authority matrix | GATE-STAGING | MUST (inferred) | supporting group | 15 (staff_roles, system_authority) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bbl.14 the one_time_link credential mode: reveal columns, trigger, sealing module and gua… | GATE-STAGING | MUST (inferred) | supporting group | 44 (link_reveal_schema) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bbl.12 rows held past the history-wait limit have a named owner, a case item and a determ… | GATE-STAGING | MUST (inferred) | supporting group | 46 (decision, held_release, onboarding_outcomes +4) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bbl.18.5 (004 J-08 and 016 section 5: no automated mail while a committed trusted reply a… | GATE-STAGING | MUST (inferred) | supporting group | 29 (coordinator, countersign_release, reminders +1) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| bbl.18.6 (incident bbl.18; 039 section 7) the owner records an applicant's pause or withd… | GATE-STAGING | MUST (inferred) | supporting group | 21 (applicant_instruction, post_restore) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| a28.3 S1 Bob resolves moot routine staff items through a delegated allow-listed resolver | GATE-STAGING | MUST (inferred) | supporting group | 36 (item_resolver, staff_roles) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |
| a28.9 Bob runs the allow-listed owner backfills deterministically under a standing refere… | GATE-STAGING | MUST (inferred) | supporting group | 43 (parity_mxroute, staff_roles, standing_backfill) | — | ✓ Covered · ⚠ Orphan (no PRD REQ) |

## 4. Orphaned tests (named in no register group)

248 of 2719 module-level `test_` functions in `tests/test_*.py` are not named by any case or
supporting group. The register only requires that every name it lists exists; it does not require every test to be
listed (except the P5 modules, which `test_every_p5_test_is_mapped` closes). By module:

`test_db_roles` 28, `test_release_gate` 16, `test_acceptance` 15, `test_evidence` 14, `test_assessment` 12, `test_clarification` 12, `test_agent_correspondence` 10, `test_inbound` 10, `test_lifecycle` 10, `test_member_adopt` 9, `test_model_rate_limits` 8, `test_processing` 7, `test_select_tests` 7, `test_address_change` 6, `test_data_model` 6, `test_legacy_crm_handover` 6, `test_startup` 6, `test_coordinator` 5, `test_guards` 5, `test_parity_activation` 5, `test_assessment_evaluation` 4, `test_authority` 4, `test_database` 4, `test_outbound` 4, `test_assessment_provenance` 3, `test_erasure` 3, `test_erasure_mail` 3, `test_live_safety` 3, `test_agreement_transport` 2, `test_alert_drill` 2, `test_custody_encryption` 2, `test_erasure_replay` 2, `test_legacy_envelopes` 2, `test_legacy_review` 2, `test_network_guard` 2, `test_routine_advance` 2, `test_staff` 2, `test_agreements` 1, `test_intake_fields` 1, `test_intake_presentation` 1, `test_onboarding_outcomes` 1, `test_staff_screens` 1.

Notable: `test_assessment::test_p3_negative_ratings_while_evidence_is_missing_are_flagged` is the test `002` §7 names
for REQ-036 and is not in the register.

## 5. Drift found in `002` §7 (report only; `002` not edited)

- TEST-P6-01 to TEST-P6-05 are named in §7 for REQ-015, 025, 026, 027 and 028 with meanings (MFA and host restriction,
  restore drill, route table, proxy rate limits, retention job) that `026` §11 later renumbered. Linking by id would be
  wrong, so those REQs are linked through their crosswalk tests instead.
- TEST-P5-04 (§7: full dossier) and TEST-P5-06 (§7: repeat after a terminal stage) mean the welcome queue and mailbox
  naming in `023` §9. REQ-001 and REQ-018 keep their other links.
- TEST-PL-01 (REQ-024) was never registered; the first-generation import group (bgl.16) carries the coverage.
- REQ-035 and REQ-037 are still "unassigned" in §7 although the crosswalk names gated tests for them.
