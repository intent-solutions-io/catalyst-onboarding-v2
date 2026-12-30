# Product Requirements: Catalyst v2 onboarding

| Field | Value |
|---|---|
| Document | `002-PP-PROD-product-requirements` (the only PRD for this repository) |
| Version | 0.3.0 (2026-10-14: banner corrected; REQ-035 to REQ-039 and MET-11 added, approved with `019` by D-35. 0.2.0 replaced the seeded template 0.1.0) |
| Status | **PROPOSED.** Requirements become binding when the owner approves this document in a merged PR. |
| Owner | Jeremy Longshore |
| Date | 2026-10-09 |
| Hub | `011-PP-PLAN-master-blueprint.md` (decisions, authority, open policies, work graph) |
| Classification | Public repository; synthetic examples only |

> **Status (2026-10-14):** approved in scope with `011` (section 10); requirement statuses below are kept as
> recorded. P1, P2 and P3 3B.1 to 3B.2 are implemented for synthetic data (`006`). A planned test is not a
> passing test. Status labels follow `011` section 1. (Until 2026-10-10 this banner read "PRELIMINARY, subject to
> review. Nothing here is implemented.")

## 1. Objectives

| ID | Objective | Status |
|---|---|---|
| OBJ-01 | Every person who asks for access gets one recorded, auditable path from first accepted contact to activation, decline or withdrawal. | PROPOSED (derived from the owner's journey, charter `007` section 2) |
| OBJ-02 | Routine onboarding work (acknowledgement, verification, reminders, status checks) runs without a person or a coding agent pushing it along. | PROPOSED |
| OBJ-03 | Authorized staff can see what is happening and resolve every permitted exception in a Django interface. | OWNER-DECIDED in direction (`011` D-07) |
| OBJ-04 | No applicant progresses through an unmet legal, signing or approval prerequisite. | PROPOSED (mandatory invariant) |
| OBJ-05 | Protected information never reaches the public repository, public bead history, CI logs or public assets. | OWNER-DECIDED (`011` D-13; `009` section 3) |

## 2. Users

| Role | Needs | Notes |
|---|---|---|
| Applicant | request access, prove email control, answer questions, sign agreements, receive access | public, unauthenticated until verified; never sees internal assessment |
| Staff reader | see applications, history and pending work | first slice provides only this role (POL-13) |
| Staff operator | pause and resume automation, answer correspondence, resolve exceptions | P2 onward; group defined by POL-13 |
| Decision-maker | admit, decline or hold | authority undecided (POL-05); fail-closed until decided |
| Owner | approves policies, deployments, staff accounts | `011` section 5 |

## 3. Scope

**MVP (all of `004` journey stages J-01 to J-16):** intake, duplicates, verification, evidence,
assessment, clarification, correspondence correlation, reminders and stop rules, human takeover,
qualification decision, NDA, User Agreement and other required agreements, document custody,
provisioning, activation, withdrawal and recovery, staff operations.

**Non-goals:**

- Replacing or migrating the learning site (LMS); only assigned onboarding paths route to Django (`011` D-09).
- Twenty CRM integration (deferred, `011` D-08).
- A second workflow engine, Temporal, or an external queue service (`011` D-03).
- Automated admission or decline by a model (`011` D-04).
- Writing agreement text, choosing legal terms, or deciding retention law (owner and counsel).
- Porting first-generation code or architecture (`011` D-11).
- Bulk import of legacy records in the MVP build phases (separate plan, epic PL).

## 4. Requirements

Priority: MUST (release-blocking), SHOULD, COULD. "Invariant" marks a safety property that may not be
waived by schedule. Component names refer to `003` section "Component design".

| ID | Requirement | Priority | Component / decision | Status |
|---|---|---|---|---|
| REQ-001 | From the first accepted submission, one application record holds a progressive dossier: every submission version, contact verification, evidence item, assessment, question, message, decision, agreement event, provisioning step and staff action is linked to it. | MUST, invariant | `applications`; ADR-14 | PROPOSED |
| REQ-002 | Submission versions are immutable; a correction or repeat submission creates a new version. History events are append-only. | MUST, invariant | `applications`; ADR-14 | PROPOSED |
| REQ-003 | Accepting a submission commits the application (or the existing one it attaches to), the submission version, the history event and the next pending action in one PostgreSQL transaction, or commits none of them. | MUST, invariant | `applications`, `workflow`; ADR-03, ADR-13 | PROPOSED |
| REQ-004 | Every pending system action is a durable PostgreSQL record that survives process crashes and restarts and is resumed by a worker without human help. | MUST, invariant | `workflow`; ADR-03 | PROPOSED |
| REQ-005 | Every external operation (send, sign request, provision) carries an idempotency key; an uncertain outcome is reconciled against the provider where the provider allows it, and is otherwise surfaced to staff instead of blindly retried. | MUST, invariant | `workflow`; ADR-15 | PROPOSED |
| REQ-006 | Duplicate and concurrent submissions never create a second open application for the same applicant identity or duplicate next-stage work. | MUST, invariant | `applications`; POL-01 | PROPOSED; policy NEEDS OWNER DECISION |
| REQ-007 | Contact control is recorded only after an explicit confirmation (a POST, not a link prefetch) of a valid, unexpired, unused challenge, and only once. Confirmation proves control of the address only, not authorship of every submission made with it. | MUST, invariant | `applications`; ADR-16; POL-02 | PROPOSED |
| REQ-008 | No stage transition happens unless its prerequisites hold (verification, required evidence, an authorized decision, every required signature, approval). Transitions happen only through service functions that check prerequisites inside the transaction. | MUST, invariant | `applications`; ADR-13 | PROPOSED |
| REQ-009 | MiniMax assessments run through PydanticAI with typed output that references evidence; output is advisory; a model failure, timeout or malformed output is retried within a bound and then queued for staff, never treated as a decision. | MUST | `assessments`; D-04 | OWNER-DECIDED (layer); details PROPOSED |
| REQ-010 | Admission, decline and hold are recorded only by a human with the authority defined in POL-05, with the actor, time and reason in history. Until POL-05 is decided, the system refuses to record them. | MUST, invariant | `applications`, staff views; POL-05 | NEEDS OWNER DECISION |
| REQ-011 | Signing completion is recorded as verified only when Documenso reports every required participant complete and a fresh provider read confirms it at the moment of use; the system records these provider facts and does not infer legal execution. Webhook requests are authenticated with the installed Documenso version's documented mechanism. | MUST, invariant | `agreements`; D-05; POL-07, POL-08 | PROPOSED |
| REQ-012 | Routine correspondence is automated under written policy; inbound replies are correlated deterministically (no model); automatic replies are recorded and never answered; hard bounces, loops (including repeated automatic replies), opt-outs and reminder limits stop automation and escalate to staff. | MUST | `correspondence`; D-06; POL-06 | PROPOSED; policy NEEDS OWNER DECISION. Wording clarified 2026-10-12 to match the single autoresponder rule in `016` D1 (a single automatic reply neither suppresses nor pauses; a soft bounce is recorded only) |
| REQ-013 | Authorized staff can pause automation for one application; no automated action runs for it until staff resume it. An explicitly authorized staff-authored message can still be sent while paused, without resuming or triggering any automated action. | MUST | `workflow`, staff views | PROPOSED |
| REQ-014 | For every application, authorized staff can see the current stage, who owes the next action, the full history, and pending, failed and uncertain actions, and can resolve permitted exceptions through Django admin or focused views with an audit record, without SSH, database edits or a coding agent. | MUST | staff views; D-07 | PROPOSED |
| REQ-015 | Staff access uses individual accounts, groups with least privilege, MFA where supported, and a separate restricted host; anonymous and unauthorized users are refused. | MUST | staff views; D-12; POL-13, POL-14 | OWNER-DECIDED (design); details NEEDS VERIFICATION |
| REQ-016 | Mailbox provisioning runs only after every prerequisite holds and an authorized approval exists, within the approved scope, idempotently. | MUST, invariant | `provisioning`; D-06; POL-11 | NEEDS OWNER DECISION (scope) |
| REQ-017 | Activation (welcome) is sent only after provisioning is verified, not merely requested. | MUST | `provisioning` | PROPOSED |
| REQ-018 | An applicant can withdraw; staff can close; reopening follows POL-12; history is retained under POL-10. | MUST | `applications`; POL-10, POL-12 | NEEDS OWNER DECISION |
| REQ-019 | No applicant data, agreement text, credentials, private paths or private knowledge in the repository, bead history, CI logs or public static assets. | MUST, invariant | all; `009` section 3 | OWNER-DECIDED |
| REQ-020 | Logs never contain tokens, full email bodies or applicant personal data beyond internal identifiers; token-bearing query strings are redacted at the proxy and in Django. | MUST, invariant | all; `003` security model | PROPOSED |
| REQ-021 | Every environment that runs tests, staging or production uses PostgreSQL; the application refuses to start on any other database engine. | MUST, invariant | settings; D-02 | OWNER-DECIDED |
| REQ-022 | Non-production environments cannot reach real providers (MXroute, Documenso, MiniMax, Twenty); settings refuse provider credentials and non-sink mail hosts outside production. | MUST, invariant | settings; D-10; D-28 | PROPOSED. Amended by D-28 (`016` A-4, 2026-10-12): isolated local SMTP and IMAP test servers are allowed in `development` and `test` only, with a connect-time peer check; real providers stay refused |
| REQ-023 | No development hook, CI job or coding agent operates the live applicant workflow. | MUST, invariant | `009` section 6; D-10 | OWNER-DECIDED. Amended 2026-12-23: an agent may enter a decision that the owner approved by typed approval, through a staff account of its own (`011` section 4.6) |
| REQ-024 | No live first-generation record is discarded; a separate approved compatibility plan precedes cutover. | MUST, invariant | epic PL; D-14; POL-15 | OWNER-DECIDED (principle) |
| REQ-025 | Production data has backups and a demonstrated restore before real applicants use the system. | MUST | operations; P6 | PROPOSED |
| REQ-026 | Only assigned onboarding paths route to Django; the LMS default route is unchanged; the cutover is reversible. | MUST | proxy; D-09 | OWNER-DECIDED (principle) |
| REQ-027 | The public form has abuse controls: rate limits, body-size limits, CSRF, no account enumeration (the same response whether or not the email is known). | MUST | `applications`; `003` security model | PROPOSED |
| REQ-028 | Retention and deletion follow the approved policy and are enforced by a job, with an audit record. | MUST before pilot | `workflow`; POL-10 | NEEDS OWNER DECISION |
| REQ-029 | Evidence is collected only from sources POL-03 allows; outbound fetches are restricted to approved hosts, never private or link-local addresses, with size and time limits; fetched content is stored as untrusted data with its source and checksum. | MUST, invariant | `assessments`; POL-03 | PROPOSED; sources NEEDS OWNER DECISION |
| REQ-030 | Details the agreements or provisioning require are collected from the verified applicant in a recorded submission before the agreement or step that needs them, and are visible only to the staff roles POL-18 names. | MUST | `applications`, `agreements`; POL-18 | NEEDS OWNER DECISION |
| REQ-031 | **Owner requirement (D-15):** verified signing completion of the required NDA precedes any exposure or issuance of the User Agreement (no text, link or envelope before it). | MUST, invariant | `agreements`; D-15 | OWNER-DECIDED; inventory, templates, participants and countersigning NEEDS OWNER DECISION (POL-07, POL-08) |
| REQ-032 | Custody is a separate fact from signing completion, with its own status, evidence and recovery. A custody failure never downgrades signing completion, triggers re-signing or issues another agreement. Progression requires custody as well only where the approved gate policy says so. | MUST, invariant | `agreements`; POL-09 | PROPOSED; gate policy NEEDS OWNER DECISION |
| REQ-033 | Every submission version keeps its origin and trust status (`unverified`, `adopted`). Only a version the verified address owner explicitly confirms is adopted. Every assessment and later decision names its exact input versions; none uses "the latest answers". | MUST, invariant | `applications`, `assessments`; ADR-14 | PROPOSED |
| REQ-034 | A received reply is persisted and correlated before it is interpreted. Receiving it never by itself marks a question answered. Question status changes only after processing (`satisfied`, `partially_answered`, back to `open`). Automated replies satisfy nothing. A relevant reply awaiting processing suppresses reminders without closing the question. | MUST | `correspondence`, `assessments`; POL-04, POL-06 | PROPOSED |
| REQ-035 | Every assessment and every qualification decision names the selection policy (`SP-<role>-<n>`) and the linked prompt, rubric, schema, model, source and derivation versions it used; a new version applies only after a recorded owner activation, never on merge, and never rewrites past assessments or decisions. | MUST before real candidate-impacting use | `assessments`; `011` section 11; `019` section 6 | OWNER-DECIDED 2026-10-14 (D-35, via `019`) |
| REQ-036 | Capability and strength of evidence are recorded separately; missing, private or unavailable evidence is never treated as evidence against the applicant, and no universal numerical score, personality inference, prestige weighting or undefined "culture fit" reason is used. | MUST before real candidate-impacting use | `assessments`, staff views; `019` section 5 | OWNER-DECIDED 2026-10-14 (D-35, via `019`). Today the missing-evidence rule is a prompt rule plus a soft flag (`not_supported_while_evidence_is_missing`), not an enforced invariant |
| REQ-037 | Every criterion offers an equivalent alternative evidence route, and an applicant can correct a claim and ask for review; the route used is recorded. "Review" here is a review of the evidence before a decision; reconsideration of a decision stays with P3-D-11 and POL-12. | MUST before real candidate-impacting use | `assessments`, `correspondence`; POL-17; `019` sections 5 and 6 | OWNER-DECIDED 2026-10-14 (D-35, via `019`) |
| REQ-038 | Model advice can be suspended for a policy version; a suspended or unavailable advice path never rejects or declines an applicant automatically: cases go to human-only review under the amended P3-D-10 (D-35, built in 3B.4). | MUST before real candidate-impacting use | `assessments`; `019` section 10; P3-D-10 as amended (D-35, `018` section 15) | OWNER-DECIDED 2026-10-14 (D-35, via `019`) |
| REQ-039 | A material change to the selection standard is evaluated against the current version on a versioned evaluation set, with a human baseline not shown the model's output, before owner approval. | MUST before real candidate-impacting use | `019` section 8; `011` section 11 | OWNER-DECIDED 2026-10-14 (D-35, via `019`) |

## 5. Operating measures (proposed; no targets)

Measures are derived from the dossier and job tables, so they need no separate instrumentation
store. **No numerical target is set.** A target needs a stated rationale and owner approval (POL-16).
The first measured values are in reports 165, 166 and 175. How long people wait on us is not measured yet (`0es.4`).

| ID | Measure | How measured |
|---|---|---|
| MET-01 | Time from accepted submission to verification message accepted by the mail server | history timestamps: submission event to outbound message accepted |
| MET-02 | Share of accepted submissions that complete verification, and time to complete | history events |
| MET-03 | Pending actions past their due time: count and oldest age | pending-action table |
| MET-04 | Action attempts, retries and terminal failures by action kind | pending-action table |
| MET-05 | Applications waiting on staff: count and oldest age, by reason | stage and next-action owner |
| MET-06 | Assessment runs that failed, timed out or returned invalid output | assessment records |
| MET-07 | Time from agreement issue to verified completion | agreement observations |
| MET-08 | Time from first accepted contact to activation, decline or withdrawal | history events |
| MET-09 | Restore time and data loss window in a restore drill | drill record (P6) |
| MET-10 | Model usage (tokens and cost) per application | PydanticAI usage records stored with each run |
| MET-11 | The selection-quality scorecard: candidate experience, staff effectiveness, assessment quality and later delivery outcomes, each with definition, denominator, source, owner, minimum to interpret, review trigger, response and privacy boundary | defined in `019` section 9 (structure approved, D-35; no targets); counts and case review while numbers are small |

## 6. Release gates

A gate passes only on recorded evidence. "Planned" rows are not evidence.

| Gate | Passes when | Approver |
|---|---|---|
| GATE-S1 | every `TEST-S1-` case in `005` S1.7 is PASS on PostgreSQL in CI at the PR head; none SKIPPED or NOT RUN; independent QA review of the evidence; epic after-action report filed; POL-01 default confirmed or replaced | owner (merge through merge guard) |
| GATE-P2 to GATE-P5 | each phase's planned tests (section 7) PASS in CI with provider fakes or non-production providers; phase AAR filed | owner |
| GATE-STAGING | security and privacy review; staff host, network restriction and MFA configured and tested (POL-13, POL-14); provider guards proven; backups configured. **Scope (D-50, 2026-10-22):** the accepted synthetic, dev-box staging and its disclosed limits (`028` section 4); it authorizes no host, provider, data or routing change | owner, separate deployment authorization |
| GATE-PILOT | policies POL-01 to POL-12 and POL-16 to POL-19 decided (for the first live cohort, each decided for that cohort or recorded as not applicable with a reason; the scoped decision beads `011` section 6 names are the minimum, not a substitute); retention and erasure enforced; restore demonstrated from the production archive with erasure replay and effect reconciliation (MET-09 recorded); approved provider canaries pass in isolation. **Boundary (2026-10-23, `029`):** the readiness and authorization boundary for the first live internal cohort; its sign-off names the exact release, cohort and enabled capabilities and enables nothing else; wider enrollment is a later scope decision | owner (and counsel for POL-07, POL-08, POL-10, POL-17) |
| GATE-CUTOVER | epic PL plan approved and executed; route switch and rollback rehearsed against the current route baseline (the live proxy configuration, re-read read-only at P6; `003`); in-flight first-generation cases handled per POL-15. **Applies** whenever live routing or execution ownership of a first-generation case changes, including at the internal launch if it performs such a switch; a dark deployment is an authorized preflight step, not a cutover | owner |

## 7. Traceability matrix

Requirement → component or decision → epic or bead → acceptance test → required evidence → gate.
Slice tests are specified in `005` S1.7. Tests outside the slice are **planned** (named for
traceability, not written); their phase refines them at handoff A.

| Requirement | Component / decision | Epic / bead | Acceptance test | Required evidence | Gate |
|---|---|---|---|---|---|
| REQ-001 | `applications`, ADR-14 | P1 S1-T3, S1-T4; extended each phase | TEST-S1-01, TEST-S1-15, TEST-S1-21; planned TEST-P5-04 (full dossier from contact to activation) | CI run on PostgreSQL with test report | GATE-S1; GATE-P5 |
| REQ-002 | `applications`, ADR-14 | P1 S1-T3 | TEST-S1-03, TEST-S1-15, TEST-S1-21 | CI run | GATE-S1 |
| REQ-003 | `applications`, `workflow`, ADR-03, ADR-13 | P1 S1-T4 | TEST-S1-01, TEST-S1-05, TEST-S1-20 | CI run incl. forced-failure cases | GATE-S1 |
| REQ-004 | `workflow`, ADR-03 | P1 S1-T5 | TEST-S1-06, TEST-S1-07, TEST-S1-17, TEST-S1-18, TEST-S1-19 | CI run with worker interruption case | GATE-S1 |
| REQ-005 | `workflow`, ADR-15 | P1 S1-T5; P2, P4, P5 | TEST-S1-07, TEST-S1-17; planned TEST-P2-03 (uncertain send), TEST-P2-25 to TEST-P2-27 (unknown outcome, admissible reconciliation evidence, crash after acceptance; `016`), TEST-P2-48 (SMTP outcome classes by protocol phase), TEST-P2-49 (durable approved message), TEST-P4-03 (duplicate envelope), TEST-P5-02 (uncertain provisioning) | CI runs | GATE-S1; phase gates |
| REQ-006 | `applications`, POL-01 | P1 S1-T4 | TEST-S1-03, TEST-S1-04, TEST-S1-20 | CI run with concurrent transactions on PostgreSQL | GATE-S1 |
| REQ-007 | `applications`, ADR-16 | P1 S1-T6 | TEST-S1-05 (confirmation case), TEST-S1-08, TEST-S1-09, TEST-S1-10, TEST-S1-22 | CI run | GATE-S1 |
| REQ-008 | `applications`, ADR-13 | P1 (verification gate); P3, P4, P5 | TEST-S1-10; planned TEST-P3-04 (no decision without authority), TEST-P4-01 (no next agreement before completion), TEST-P5-01 (no provisioning before prerequisites) | CI runs | GATE-S1; phase gates |
| REQ-009 | `assessments`, D-04 | P3 | planned TEST-P3-01 (typed output), TEST-P3-02 (model failure goes to staff), TEST-P3-03 (prompt-injection evidence), TEST-P3-07 (an answer re-enters assessment once) | CI with PydanticAI test model | GATE-P3 |
| REQ-010 | staff views, POL-05 | P3 | planned TEST-P3-04 | CI run | GATE-P3 |
| REQ-011 | `agreements`, D-05 | P4 | planned TEST-P4-01, TEST-P4-02 (fresh re-read), TEST-P4-08 (webhook authentication per installed version) | CI with Documenso fake; staging canary | GATE-P4; GATE-PILOT |
| REQ-012 | `correspondence`, POL-06 | P2 | planned TEST-P2-01 (reply correlation), TEST-P2-02 (autoresponder and loop stop), TEST-P2-04 (reminder race), TEST-P2-07 (`UIDVALIDITY` change); proposed in `016`: TEST-P2-12 to TEST-P2-24 (duplicates, MIME and size limits, sender trust, unmatched mail, collector crash and cursor recovery, TLS), TEST-P2-28 to TEST-P2-30, TEST-P2-33 to TEST-P2-38, TEST-P2-40, TEST-P2-43, TEST-P2-44, TEST-P2-46, TEST-P2-47 (encoded and quoted confirmation links redacted from the stored derivative), TEST-P2-51 (bootstrap versus recovery), TEST-P2-54 (no association changes identity) | CI with local IMAP test server | GATE-P2 |
| REQ-013 | `workflow`, staff views | P1 S1-T5 (worker honours pauses); P2 | TEST-S1-19; planned TEST-P2-05 (pause stops all automated kinds; resume reschedules without a burst), TEST-P2-11 (staff message sent while paused, no automated action runs); proposed in `016`: TEST-P2-31 (pause during a running reminder; resume across applications), TEST-P2-45 (staff message preview, confirmation and tamper refusal) | CI run | GATE-P2 |
| REQ-014 | staff views | P1 S1-T7 (read-only); P2 onward | TEST-S1-12; planned TEST-P2-06 (resolve an exception without SSH); proposed in `016`: TEST-P2-32 (staff confirmation race), TEST-P2-39 (grants), TEST-P2-41 (health queries, each in its B task), TEST-P2-42 (admin permissions), TEST-P2-50 (question withdrawal), TEST-P2-52 (role matrix), TEST-P2-53 (immutable resolution without an application) | CI run; operator walkthrough record | GATE-S1; GATE-P2 |
| REQ-015 | staff views, D-12 | P1 S1-T7 (authorization only); P6 | TEST-S1-11; planned TEST-P6-01 (MFA and host restriction) | CI run; staging check | GATE-S1; GATE-STAGING |
| REQ-016 | `provisioning`, POL-11 | P5 | planned TEST-P5-01, TEST-P5-02 | CI with MXroute fake; staging canary | GATE-P5; GATE-PILOT |
| REQ-017 | `provisioning` | P5 | planned TEST-P5-03 (welcome only after verified provisioning) | CI run | GATE-P5 |
| REQ-018 | `applications`, POL-12 | P5 | planned TEST-P5-05 (withdrawal stops automation, keeps history), TEST-P5-06 (a repeat after a terminal stage creates no new application until POL-01 and POL-12 allow it) | CI run | GATE-P5 |
| REQ-019 | all | every PR | gitleaks in CI (exists); manual sensitive-content review (`009` section 5.1) | CI log; PR review note | every merge |
| REQ-020 | all | P1 S1-T4, S1-T6 | TEST-S1-16 | CI run | GATE-S1 |
| REQ-021 | settings, D-02 | P1 S1-T2 | TEST-S1-13 | CI run | GATE-S1 |
| REQ-022 | settings | P1 S1-T2; P2 (`016` A-4, a PROPOSED amendment for local test mail servers) | TEST-S1-14; proposed in `016`: TEST-P2-40 (mail hosts and connect-time peer check) | CI run | GATE-S1; GATE-P2; GATE-STAGING |
| REQ-023 | `009` section 6 | all | review check: no workflow operation from hooks or CI | PR review | every merge |
| REQ-024 | epic PL | PL | planned TEST-PL-01 (reconciliation counts of migrated versus source records) | migration rehearsal record | GATE-CUTOVER |
| REQ-025 | operations | P6 | planned TEST-P6-02 (restore drill) | drill record with MET-09 | GATE-PILOT |
| REQ-026 | proxy, D-09 | P6 | planned TEST-P6-03 (route table versus baseline, rollback rehearsal) | rehearsal record | GATE-CUTOVER |
| REQ-027 | `applications` | P1 S1-T4 (CSRF, size, enumeration); P6 (rate limits at proxy) | TEST-S1-02, TEST-S1-03; planned TEST-P6-04 | CI run; staging check | GATE-S1; GATE-STAGING |
| REQ-028 | `workflow`, POL-10 | P6 | planned TEST-P6-05 | CI run | GATE-PILOT |
| REQ-029 | `assessments`, POL-03 | P3 | planned TEST-P3-05 (disallowed and private hosts refused), TEST-P3-06 (unavailable source path) | CI run | GATE-P3 |
| REQ-030 | `applications`, `agreements`, POL-18 | P4 | planned TEST-P4-05 (an agreement waits for its required details; visibility limited to named roles) | CI run | GATE-P4 |
| REQ-031 | `agreements`, D-15 | P4 | planned TEST-P4-06 (User Agreement neither shown nor issued before NDA signing completion is verified) | CI with Documenso fake | GATE-P4 |
| REQ-032 | `agreements`, POL-09 | P4 | planned TEST-P4-04 (checksum and custody), TEST-P4-07 (custody failure leaves signing verified, issues nothing) | CI with storage fault injection | GATE-P4 |
| REQ-033 | `applications`, `assessments` | P1 S1-T6; P3 | TEST-S1-22; planned TEST-P3-08 (assessment records its explicit input version) | CI run | GATE-S1; GATE-P3 |
| REQ-034 | `correspondence`, `assessments` | P2 | planned TEST-P2-08 (partial answer), TEST-P2-09 (acknowledgement is not an answer), TEST-P2-10 (autoresponder satisfies nothing), TEST-P2-04 (reminder suppressed, not cancelled, while a reply awaits processing); proposed in `016`: TEST-P2-17 (trust table), TEST-P2-30 (only satisfied or withdrawn cancels), TEST-P2-50 (withdrawal is never an answer) | CI with local IMAP test server | GATE-P2 |
| REQ-035 | `assessments`, `011` section 11 | proposed for 3B.4 (decision records the policy identifier); before real use | existing TEST-P3-01, TEST-P3-08 (run provenance); a decision-level test is unassigned until the owner adds it to 3B.4 | CI run; owner activation record (a decision row in `011` section 4) | GATE-PILOT |
| REQ-036 | `assessments`, staff views | proposed for 3B.4; 3E | existing flag test `test_p3_negative_ratings_while_evidence_is_missing_are_flagged` (a flag, not enforcement); `019` section 8 evaluation cases | CI run; evaluation report | GATE-PILOT |
| REQ-037 | `assessments`, `correspondence`, POL-17 | proposed for 3B.3; before real use | unassigned until the owner adds it to 3B.3 | CI run; approved notice and correction procedure | GATE-PILOT |
| REQ-038 | `assessments` | P3 3B.4; before real use | the D-35 human-only tests (GATE-P3 supporting group); the automatic notice to the applicant is not built (POL-17) | CI run | GATE-P3 (software); GATE-PILOT |
| REQ-039 | `019` section 8 | 3E; every material change | evaluation report per version | evaluation report and owner approval | GATE-PILOT; each activation |

P4 cases are specified in `021` section 12 (PROPOSED): TEST-P4-01 to TEST-P4-08 keep their meaning above; TEST-P4-09 to
TEST-P4-32 extend REQ-005, REQ-008, REQ-011, REQ-030, REQ-031 and REQ-032, each built in its 4B task.

P3 cases are specified in `018` section 9 (PROPOSED): TEST-P3-01 to TEST-P3-08 keep their meaning above; TEST-P3-09
to TEST-P3-57 extend REQ-008, REQ-009, REQ-010, REQ-029, REQ-033 and REQ-034, each built in its 3B task.

### Current evidence crosswalk (December 4, 2026)

Read each ID alongside its business requirement in §4 and its original epic, gate and decision above.
REQ-001–034 originate in the October 9 PRD and bounded build contract. REQ-035–039 are the October 14
selection-quality extension D-35. See blueprint 011 §4.6 for authorization by phase, effective amendments
and unresolved decisions. References below identify source and synthetic coverage at PR #239. They do
not certify the effective production revision, activation or operational outcome of any individual row.
Those fields are **unverified in A03** for every row. For prior observations use 077 (by REQ), 076 and
AAR 092 within their recorded windows. Historical requirement-to-Bead and gate mappings above remain
valid as planning history. Shared Bead `catalyst-v2-bdr` and PR #240 cover this reconciliation.

| Existing ID and business purpose | Implementation and representative verification | Current disposition, amendment and evidence limits |
|---|---|---|
| REQ-001 Application dossier | [applications/models.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/models.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_intake.py#L93) | Implemented under approved dossier contract. An active record alone cannot establish route or milestones (092, #239). |
| REQ-002 Immutable submissions and events | [applications/models.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/models.py) · [versions](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_db_roles.py#L280) · [events](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_db_roles.py#L294) | The application role cannot update or delete submission versions or events. The retained event identifies its recorded actor; operator identity can remain unknown (A06). |
| REQ-003 Atomic intake | [applications/services.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/services.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_intake.py#L491) | Implemented. Atomic synthetic rollback covers the intake transaction only. |
| REQ-004 Durable recoverable jobs | [workflow/ledger.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/workflow/ledger.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_worker.py#L219) | Implemented. Lease recovery has synthetic interruption evidence; a healthy process alone cannot prove progress. |
| REQ-005 Idempotent effects and uncertainty | [correspondence/outbound.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/correspondence/outbound.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_agreement_recovery.py#L52) | Partially implemented across effects. A receipt or reconciliation is needed independently for each uncertain external outcome (A07). |
| REQ-006 One open case per identity | [applications/services.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/services.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_intake.py#L350) | Implemented. Concurrent intake protection does not establish cross-generation identity (A15). |
| REQ-007 Explicit contact confirmation | [applications/confirmation.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/confirmation.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_confirmation.py#L325) | Implemented. Control of the confirmed address is the boundary; later reply acceptance follows 037 and 039 (#214). |
| REQ-008 Guarded transitions | [applications/stages.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/stages.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_decision.py#L142) | Implemented for guarded stages. Separate evidence is needed at each required handoff (092). |
| REQ-009 Advisory typed MiniMax output | [assessments/agent.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/agent.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_assessment.py#L166) | Implemented as advisory under D-34 and D-35. Field evidence and model validation remain distinct (#235, A10). |
| REQ-010 Qualification authority | [assessments/decisions.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/decisions.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_decision.py#L63) | Amended by 011 §4.4 and 039. Routine community admission uses policy. Policy reserves declines and exceptions to humans. Effective exclusion needs boundary verification; service attribution differs (A05). |
| REQ-011 Verified provider signing completion | [agreements/completion.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/agreements/completion.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_agreement_completion.py#L235) | Implemented. Completion requires authorized provider verification. A webhook alone cannot establish signing or document custody. |
| REQ-012 Mail policy, bounce and loop handling | [correspondence/processing.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/correspondence/processing.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_processing.py#L98) | Amended by 037 and 039. Trust profiles and partial-answer policy are separate; effective risk acceptance requires its own evidence (A09). |
| REQ-013 Pause and human takeover | [workflow/models.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/workflow/models.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_pause_guard.py#L86) | Implemented. Staff pause binds routine work. Only the authorized staff path resumes a manual pause (#237). |
| REQ-014 Staff visibility and resolution | [applications/staff.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/staff.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_coordinator.py#L255) | Partially implemented. The coordinator can present an operational problem to staff; resolution requires evidence of subsequent progress (#228, #230). |
| REQ-015 Staff access protections | [accounts/staff_access.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/accounts/staff_access.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_staff_two_factor.py#L59) | Implemented. Verify direct grants and effective access separately from the existence of a staff account (A05). |
| REQ-016 Mailbox prerequisites and approval | [provisioning/services.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/provisioning/services.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_provisioning.py#L113) | Amended by D-54 and #237. Automatic release preserves agreement, identity and pause safeguards. A human clearance is scoped to its message. |
| REQ-017 Welcome after verified provisioning | [provisioning/password_welcome.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/provisioning/password_welcome.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_p5_journey.py#L483) | Implemented under D-54. Verify ownership, credential preparation and welcome delivery individually (092). |
| REQ-018 Withdraw, close, reopen | [provisioning/closure.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/provisioning/closure.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_p5_journey.py#L308) · [amended route](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_agent_scenarios.py#L133) | Amended by 039 §6. Trusted intent initiates confirmation; administrative expiry differs from decline. A quiet period and pause checks still apply (#224). |
| REQ-019 Public-data exclusion | [config/personal_data_scan.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/config/personal_data_scan.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_personal_data_scan.py#L242) | Implemented in part. Automated checks and manual disclosure review have different coverage (009 §2.1, #238). |
| REQ-020 Logging and token redaction | [config/redaction.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/config/redaction.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_staging_proxy.py#L44) | Implemented in part. Redaction of supported patterns provides no assurance about free text or identifying combinations (A11). |
| REQ-021 PostgreSQL requirement | [config/guards.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/config/guards.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_startup.py#L93) | Implemented under ADR-02. The database engine requirement applies to runtime verification. |
| REQ-022 Non-production provider isolation | [config/guards.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/config/guards.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_startup.py#L105) | Implemented for isolated profiles. Synthetic provider exchanges cannot prove production activation or delivery. |
| REQ-023 No coding-agent product operations | [000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) · Historical evidence review 081 | D-10 controls. The December 2 authorization was for one operator session. Historical effect coverage remains incomplete (081, A06). |
| REQ-024 Preserve legacy records | [firstgen/importer.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/firstgen/importer.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_first_generation_import.py#L323) | Partially implemented under D-54 and 034/035. Imports and adopted members require route-specific provenance (#207, #222, A15). |
| REQ-025 Backup and demonstrated restore | [config/backup.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/config/backup.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_restore_rehearsal.py#L136) | Partially verified. A synthetic rehearsal is reproducible; independent recovery of the relevant production evidence and backups remains open (A12, A21). |
| REQ-026 Bounded reversible routing | [deploy/cutover/catalyst-r1.caddy](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/deploy/cutover/catalyst-r1.caddy) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_cutover.py#L32) | Implemented in cutover tooling. Changes in public routing and ownership need separately scoped authorization and receipts (011 §4.6). |
| REQ-027 Abuse controls and uniform responses | [applications/views.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/applications/views.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_intake.py#L124) | Implemented for bounded intake. Aggregate counters cannot establish all misuse was prevented. |
| REQ-028 Retention and deletion | [erasure/management/commands/catalyst_retention_due.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/erasure/management/commands/catalyst_retention_due.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_retention_due.py#L34) | Partially implemented. Provisional retention and one case-specific erasure instruction leave standing destructive authority unresolved (#233, A11). |
| REQ-029 Restricted evidence collection | [assessments/collection.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/collection.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_evidence.py#L209) | Implemented with bounded collection. Source availability and attributable assessment evidence are case-specific (A10). |
| REQ-030 Required details and limited visibility | [agreements/services.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/agreements/services.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_p4_journey.py#L167) | Implemented for restricted required agreement details. Provider operations and legal approval require their own evidence (A11). |
| REQ-031 NDA before User Agreement | [agreements/completion.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/agreements/completion.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_p4_journey.py#L132) | Implemented. Issuance, completion and independent confirmation of both agreements remain distinct. |
| REQ-032 Custody independent of execution | [agreements/custody.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/agreements/custody.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_p4_journey.py#L148) | Partially verified. Custody records and restore/access evidence are separate obligations (A11, A12). |
| REQ-033 Adopted inputs and version lineage | [assessments/snapshot.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/snapshot.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_assessment.py#L196) | Implemented for adopted versioned inputs. Each live binding still needs its own activation evidence (A10). |
| REQ-034 Process before applying answers | [correspondence/processing.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/correspondence/processing.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_processing.py#L187) | Amended by 037 and 039. Fully answered and partial sets differ; neither a correlation nor automated interpretation independently proves identity (A09). |
| REQ-035 Versioned policy and provenance | [assessments/decisions.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/decisions.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_decision.py#L476) · [recorded provenance](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_assessment.py#L166) | Implemented version binding under D-35. Prompt, policy and effective approval for each revision remain separate (A10). |
| REQ-036 Separate capability from strength | [assessments/schema.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/schema.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_decision.py#L403) | Implemented in part. A capability claim, independent substantiation and absence of evidence carry different meanings (019, A10). |
| REQ-037 Alternatives, corrections and review | [assessments/schema.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/schema.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_clarification.py#L1096) | Implemented in part. Alternate work evidence reaches the applicant; universal correction and review coverage remains unverified; missing degree or certification alone does not determine eligibility (092). |
| REQ-038 Suspension and human-only path | [assessments/decisions.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/decisions.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_decision.py#L223) | Implemented for suspension and human-only review. Applicant notice and a human decision require their own evidence (POL register). |
| REQ-039 Selection evaluation before activation | [assessments/scorecard.py](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/assessments/scorecard.py) · [test](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/a651b7daa7bd9a0c00a82695fc87e0b993559ed6/tests/test_selection_report.py#L106) | Partially implemented. Aggregate scorecards cannot replace independent evaluation or the activation receipt for a specific pack (A10). |

**Later product scope.** Existing parity identifiers in 034 and outcome definitions in 092 extend this
matrix. D-54 (October 31) governs automatic countersign, release and welcome, a
Discord invite and the decision to project to Twenty. PR #207 and 035 separately document existing-member adoption. Its implementation does not establish standing authority for an individual import. See `firstgen/adoption.py` and the parity
tests for partial parity. Document 036's optional community role binding requires separate enablement.
Profile completion, community access and certification enablement have separate evidence requirements;
external certification completion lies outside Catalyst (092 and PR #239). ADR-08's initial deferral of
Twenty remains a historical design fact. D-54's later product decision alone cannot establish activation.

The December 2 routine coordinator mandate (039, PRs #221–235) extends correspondence, recovery and
community admission within bounded policy. Section 9 of 039 identifies the effective source paths,
remaining enforcement gaps and Tier 3 reservations. Documents 009 and 090 control engineering
evidence and remediation acceptance (PRs #238–240). None of these later scopes creates a second ledger.

### Operating evidence update, December 29, 2026 UTC

The original matrix above maps every requirement to its specification and checks. These later dispositions
use the serving revision `cab5bee`, status 006 and [report 194](000-aars/194-AA-AACR-later-signing-links.md).
The J-01 through J-16 journey remains tracked in `catalyst-v2-bbl.10`.

| Requirements | Implementation and field evidence | Remaining acceptance |
|---|---|---|
| 001–008, 024, 026–027, 033 | Intake, POST confirmation, adopted submissions and the case register are deployed. Reports 184–187 cover historical evidence and claim suppression. [Report 199](000-aars/199-AA-AACR-first-verification-evidence.md) follows one synthetic verification from discovery through all seven producers, refusal, repair and one delivery. [Report 202](000-aars/202-AA-AACR-request-form-boot-recovery.md) covers form availability and reversible proxy startup under REQ-026. | Verify the service policy at the next boot. Commission all seven sources and prove duplicate suppression at discovery, dispatch and recovery. |
| 009–010, 012–015, 029, 034 | Assessment, correspondence and staff services run under 039 §§9–12. Later delegated routine decisions qualify the original human-only language. Reports 178–181 and 188 explain reply and exception paths. [Report 197](000-aars/197-AA-AACR-clarification-reminder-evidence.md) checks each frozen clarification reminder against the active round, previous sends and settled replies. | Prove the question journey with no routine operator actions, including adopted answers. A technical retry or advisory reading does not settle an answer. |
| 011, 030–032 | Agreement issuance, completion and custody are deployed. Reports 177 and 193 cover independent custody software and operating outcomes. Report 194 covers the later link. [Report 195](000-aars/195-AA-AACR-signing-reminder-evidence.md) exercises timer and send separately with synthetic evidence. [Report 196](000-aars/196-AA-AACR-complete-sent-listing.md) checks complete Sent reads and unplaced copies. [Report 199](000-aars/199-AA-AACR-first-verification-evidence.md) rejects repeated envelope identifiers and malformed inventory versions. [Report 200](000-aars/200-AA-AACR-countersignature-recovery.md) tests signer identity and recovery without a second signature. | Verify real folder size and storage behavior under 141 §8a. Prove provider coverage and custody independently, verify delivery before the closing clock starts, then observe a complete cycle under hold before any activation. |
| 016–018, 028 | Provisioning, link redemption, withdrawal and erasure services exist. Reports 189–193 distinguish reservations, attachment, activation and recovery. [Report 198](000-aars/198-AA-AACR-closing-after-accepted-reminders.md) tests closing after acceptance and the reply veto under 011. | Prove both the lapse and the note against the seven sources. Verify access separately, finish dated exceptions, preserve withdrawal and restore suppression. |
| 019–023, 025 | PostgreSQL, per-role access, local fakes, protected releases and encrypted backup jobs exist. The December 18 production decision temporarily accepted recovery risk. | Independent custody, replicated journal, erasure replay, real restore and release receipt remain separate obligations. |
| 035–039 | Evidence, decisions and a partial read-only scorecard exist. See 018 §15 and 019 §§8–14. | Delivery validity is unknown. Professional qualification stays deferred. |

## 8. Dependencies

Existing services: Documenso (installed version NEEDS VERIFICATION), MXroute (provisioning interface
NEEDS VERIFICATION), MiniMax platform (structured-output support NEEDS VERIFICATION, `008` section 8),
the reverse proxy in front of `learn.intentsolutions.io` (route baseline VERIFIED in `003`).
Libraries: see `005` S1.6 for the first slice; later libraries are chosen at each phase's handoff A.
