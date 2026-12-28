# Master Blueprint: Catalyst v2 build contract

| Field | Value |
|---|---|
| Document | `011-PP-PLAN-master-blueprint` (the only master blueprint for this repository) |
| Version | 1.7.3 (the decision record on the session closeout, December 25, 2026; 1.7.2: the decision record on the member password reset, December 24, 2026; 1.7.1: the decision record on credential delivery by one-time link, December 11, 2026, amends D-54's welcome row in section 4.3; 1.7.0: section 5 refreshed for the acting CTO delegation of 2026-12-10 and the four authority classes of `039`; 1.6.0 D-55 recorded: the owner-approved decline-notice wording and the default-off still-in-review note, 2026-11-07; 1.5.0 D-54 mirrored from the owner decision notes in `bgl.1`, status reconciled 2026-10-31; 1.4.0 recorded D-51, the council record `030` adopting the `029` section 14 decisions provisionally, 2026-10-23; 1.3.0 recorded D-50, the gate boundaries for one internal production launch and the PL-A task table, 2026-10-23; 1.2.0 corrected the status and added the selection-quality contract, section 11, 2026-10-14; 1.1.0 recorded the ADR decisions of 2026-10-10) |
| Status | **APPROVED IN SCOPE** (section 10 and dated decisions in section 4). P1-P5 and staging have their recorded synthetic sign-offs. D-53 authorized bounded wave-one production on 2026-10-29; D-54 mirrors the owner's nine parity decisions recorded in Beads on 2026-10-31, effective at activation under the swap plan and provider canaries. The replacement workflow has run in production since November 2026, and the first-generation service was retired on 2026-11-11. Current evidence is in `006`; open policies retain their recorded limits. |
| Owner | Jeremy Longshore (product owner and approver) |
| Reviewers | `catalyst-django-architect` (build design), `catalyst-independent-qa` (independent review); results in section 9 |
| Date | 2026-10-09 (section 5 revised 2026-12-10; decision record added 2026-12-13) |
| Classification | Public repository. No applicant data, agreement text, credentials, private paths or private knowledge. |
| Conventions | Intent Blueprint Docs 3.0.0 (stable IDs, evidence status, lifecycle links); doc-filing v4.5 |
| Supersedes | nothing; the earlier planning drafts named in section 2 were not available |

> **Status reconciled 2026-12-25:** this system is production, and the first-generation service was retired on
> 2026-11-11. A restore from a real backup and automatic handling of replies (level 2) are not proven. Read `006` for the
> dated evidence snapshot, [report 181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md) section 8 for the position of every phase, and Beads for current task state. Earlier synthetic-only statements describe their
> original scopes; later owner decisions apply only as recorded. D-54 mirrors existing owner answers, not new
> agent-created approvals.

## 1. How to read the build contract

A fresh session reads this file first, then follows the links. Each fact has one home:

| Question | Canonical home |
|---|---|
| What are we building, for whom, what is out of scope, which requirements are mandatory, how success is proved | `002-PP-PROD-product-requirements.md` (objectives `OBJ-`, requirements `REQ-`, measures `MET-`, gates `GATE-`, traceability matrix) |
| Which components exist, how they talk, which architecture decisions apply | `003-AT-ARCH-architecture.md` (components, data flow, security model, decision records `ADR-`) |
| What happens at every stage of the applicant journey, including failures | `004-UC-USER-user-journey.md` (stages `J-01` to `J-16`) |
| What the first implementation slice includes, excludes and must prove | `005-AT-DSGN-technical-spec.md` section S1 (tests `TEST-S1-`) |
| Who may authorize what, which policies are still open, how work is phased | this document, sections 4 to 7 |
| Where the project stands today | `006-LS-STAT-status.md` |
| How development work is authorized, checked and published | [009 §1.1](009-DR-STND-developer-workflow-and-quality-contract.md#11-finding-the-governing-source) (authority and workflow contract), `010` (hooks and memory), `007`/`008` (specialist agents) |
| Who owns candidate selection quality, how the selection standard changes, which milestone needs what | this document, section 11; methods and validation in `019` |

Task state lives only in Beads. Bead identifiers appear in this document once, in section 7, so the
work graph can be found from the repository.

### Status vocabulary

| Label | Meaning |
|---|---|
| **OWNER-DECIDED** | the owner stated it, with the source named. Changes only by a new owner decision. |
| **PROPOSED** | a recommendation by the planning session or a specialist. Not binding until the owner approves it. |
| **NEEDS OWNER DECISION** | a business, legal or authority question only the owner (and counsel where named) can answer. |
| **NEEDS VERIFICATION** | a factual question about a system, version or provider that a check must settle. |

Evidence labels for work: MERGED (on `main`), DRAFT (open draft PR), LOCAL-ONLY (not pushed),
VERIFIED (observed by a named check), NOT VERIFIED.

## 2. Inputs reviewed and inputs not available

| Input | Status |
|---|---|
| `CLAUDE.md`, `AGENTS.md`, `000-INDEX.md`, `007` to `010`, `003` routing and staff-access sections | read at `main` `95b7537` (MERGED) |
| `001`, `002`, `004`, `005`, `006` | seeded templates with no project content before this revision |
| Beads (installed `bd` 1.1.2) | read; planning epic open, one workflow task in progress |
| Pull requests | #3 to #6 MERGED; #1 and #2 open Dependabot action bumps, unrelated to this contract |
| **Planning ZIP and earlier planning drafts** | **NOT AVAILABLE.** No ZIP or earlier blueprint draft exists in this repository, its Git history, or the maintainer's projects folder (searched 2026-10-09). Nothing in this contract claims to reflect their contents. |
| Earlier document numbering | the brief notes that earlier drafts used `009` and `010` for other purposes. In this repository `009` is the workflow contract and `010` the hook and memory register (MERGED, PR #5). Neither is renumbered. This blueprint takes the next free number, `011`. |
| Earlier phase identifiers and A/B/C handoff labels | **not found** in this repository. Section 7 defines engineering epic identifiers `P0` to `P6` and `PL`. If the owner's earlier identifiers surface, map them onto section 7 rather than adding a parallel plan. |
| First-generation (legacy) implementation | not browsed. Its behaviour enters only through sanitized evidence packets assigned to `catalyst-legacy-analyst` (ADR-12). |

## 3. The product in one paragraph

Catalyst v2 is a new Django application that takes a person who asks for access at
`learn.intentsolutions.io` through a recorded, auditable onboarding: a safely stored application,
proof that they control their email address, deterministic evidence collection, a bounded advisory
assessment by MiniMax through PydanticAI, clarifying questions answered by email, a qualification
decision made by an authorized human, an NDA whose verified completion must come before the User
Agreement is shown or issued (D-15), then the User Agreement and any other required agreements, signed through the existing Documenso installation by every required participant, a
company mailbox provisioned through the existing MXroute service, and activation with a welcome. One
PostgreSQL database holds a progressive dossier of everything that happened. Routine correspondence is
automated under written policy, with explicit stop and escalation rules, and authorized staff can see
and resolve every permitted exception through Django admin and focused Django views, without SSH,
direct database edits or a coding agent. The learning site itself is not replaced.

## 4. Owner decisions and boundaries

### 4.1 Recorded owner direction (source of D-01 to D-11 and D-14 to D-44)

The owner gave this project direction in the build-contract instruction of 2026-10-09, in the
invoking session. It is recorded here verbatim so a fresh session can check the source. The owner
confirms or amends the record by approving or changing this document's pull request.

> - One new Django-native project, with a small number of cohesive apps.
> - PostgreSQL for development database tests, staging, and production; no silent SQLite fallback.
> - One durable PostgreSQL-backed background execution mechanism.
> - MiniMax through PydanticAI for bounded assessments.
> - Existing Documenso for signing.
> - Existing MXroute services for correspondence and approved mailbox provisioning.
> - Django Admin and focused Django views for staff operations.
> - Twenty deferred beyond the MVP.
> - The learning site is not being replaced by default; explicit routing assigns onboarding requests
>   to Django.
> - Development hooks and coding agents never operate the live applicant workflow.
> - The legacy implementation is not the architectural template. Use approved, sanitized
>   behavior/integration evidence; no unrestricted legacy browsing or copying.
>
> "A clean repository does not authorize discarding live records."
>
> "An assistant recommendation is not owner approval. Merging documentation is not automatically
> approval to deploy."

**Amendment of 2026-10-09** (owner-directed amendment to this pull request, recorded verbatim):

> "Verified completion of the required NDA must precede exposure or issuance of the User Agreement.
> The full agreement inventory, templates, versions, participants, countersigning, and additional
> custody prerequisites remain open."
>
> "Email confirmation proves contact control, not authorship or approval of every submission made using
> the address."
>
> "Keep P0-P6 and PL as engineering epic identifiers. Record how they map to numbered A/B/C owner
> handoffs, delivered one at a time and expandable as needed."

**ADR decisions of 2026-10-10** (owner instruction, against the `012` evidence at PR #8 head
`62a4a9dee2f5cb89efb2a123120dd109f2a2a07b`), recorded verbatim in their essentials:

> "ADR-03: Approve the custom PostgreSQL pending-action ledger and Django management-command worker for
> the bounded Catalyst MVP. This is not authorization to build a reusable queue framework, distributed
> scheduler, plugin architecture, or second execution engine."
>
> "ADR-14: Approve privileges plus triggers for the protected append-only tables, with separate
> migration-owner, application, and retention roles. Ordinary operational tables may still be updated
> through approved services. Do not make the whole application database append-only." "Approve the
> capability for a separately authorized, audited retention operation--not a default permission to
> delete real records. POL-10 stays open."
>
> "ADR-17: Approve this initial application baseline: Python 3.14.8, Django 5.2.18 LTS, PostgreSQL
> 16.15, Psycopg 3.3.6." "The test-tool versions reported in 012 were not run." "Pin container images
> by digest."
>
> "ADR-18: Approve a minimal accounts.User subclass of AbstractUser with AUTH_USER_MODEL established
> before the first migration. Applicants remain dossier records, not automatically created accounts."

The full conditions (fair comparison, unproven worker behaviours, role boundaries, retention limits,
test-tool verification) are recorded on each ADR row in `003`.

**S1 recovery policy, 2026-10-10** (owner closeout instruction for PR #9):

> "For S1 only, approve redelivery of the identical verification invitation to the local test sink after
> an interrupted attempt. This does not mean uncertain outcomes cannot occur. S1 still requires attempts,
> bounded recovery, lease fencing, interruption tests, and no duplicate challenge/adoption/next-stage
> action. Provider-specific reconciliation is deferred to P2 or the appropriate later integration phase,
> before real external actions are enabled."

**PR #11 closeout, 2026-10-10** (owner instruction against PR #11 head
`1fb0f1c09332209053ae2bc0c1d506a5e6a62d62`), recorded verbatim in its essentials:

> "Use a test-only privileged reset for the disposable test database where real-transaction/concurrency
> tests require it. Do not create a fresh database for every ordinary test by default. Application
> behavior must execute under the restricted application role with all normal grants, constraints and
> protection triggers enabled." "Do not use a global replication-role switch or blanket constraint
> disabling as the default solution." "Do not add a TESTING bypass to production trigger functions or
> give the application role owner/retention privileges."
>
> "Treat VersionAdoption as protected history." "For this milestone, do not grant the retention role a
> new deletion capability for adoptions. POL-10 stays open." "Do not introduce a cascade or relax
> foreign keys merely to make cleanup easier." "Preserve the stated owner/superuser limitations: owners
> can alter protections; the system is not administrator-proof."
>
> "Keep E002 as a useful diagnostic and add the smallest shared runtime enforcement needed to refuse
> privileged database use by the web process before application operations. The later worker must use
> that same contract when implemented." "A stale environment value naming a migration/management
> process must not silently exempt the actual web entry point."
>
> "Django Admin: Approve necessary session/admin-log grants and creation of the read-only staff group's
> permissions in S1-T7, not in this closeout. Use least privilege and an authorized setup/migration
> path. The runtime application must not gain authority to grant itself staff, superuser or group
> permissions."
>
> "Confirmation: Retain the signed-challenge design specified in 005/ADR-16. The raw
> ContactChallenge.public_id is not sufficient authorization. A valid signature and the existing
> database checks are required. Do not display or export the complete token, signature or usable
> signing link through the staff interface. Do not log them or save them in ApplicationEvent." "No
> read-only staff action may mint applicant confirmation links."
>
> "Retention: POL-10 must include adopted versions and associated records. No real deletion, retention
> schedule or retention UI is authorized."

**P2 decisions, 2026-10-12** (source of D-27 to D-32). The owner reviewed `016` version 0.3.2 at PR #20 head
`70818a6` and decided, in the invoking session (quoted from the owner's authorization):

> "I approve the revised P2 architecture in document `016`, version 0.3.2, with the decisions below. This
> authorizes recording the decisions, merging the documentation PR after normal checks, and proceeding
> with 2B.1 only."
>
> "Approve ADR-15's generalized reconciliation-before-retry contract for non-redeliverable sends,
> preserving D-20 exclusively for the S1 verification invitation." "Internal, idempotent collection and
> reply-processing jobs may retry under their documented recovery rules. External sends with uncertain
> outcomes may not blindly resend."
>
> "Approve architecture decisions A-1 through A-11 exactly as specified in version 0.3.2." A-6: "Do not
> build aggregation unless needed." A-5: "for synthetic testing only." A-4: "Real MXroute remains
> prohibited."
>
> "Approve POL-06 for synthetic P2 sending authority: Owner approves template versions. Authorized
> operators approve applicant-specific questions. Only approved/frozen messages may be executed. No real
> applicant-facing message wording or production cadence is approved."
>
> "Approve POL-13's P2 role matrix in section F for synthetic operation only. Identity-affecting
> resolutions, uncertain-send decisions, and collector restarts require elevated decision-maker
> authorization. Template approval remains owner-controlled."
>
> "Approve POL-19's fail-closed identity-dispute handling: mismatches and unverifiable identity produce
> staff exceptions, not automatic identity or dossier changes."
>
> "Approve document 015 as public-safe technical documentation, with future public PDF renderings using
> appropriate unclassified labeling."
>
> "None of these decisions authorizes real email, applicant-data ingestion, provider credentials,
> deployment, or a production staff-access change."

**GATE-P2 sign-off, 2026-10-13** (source of D-33). The owner reviewed the GATE-P2 closeout, draft PR #27 (code
head `1ce791e`, CI run 38439993244). The closeout report proposed this sign-off statement:

> "I accept GATE-P2 for synthetic P2 at main after PR #27, on CI run evidence GATE-S1 25/25 and GATE-P2 54/54, with the case dispositions and scope boundaries in `016` §10.12. This does not authorize real mail, applicant data, model use, P3, release or deployment. The three correction beads (append-only evidence, automatic-pause review, hard-bounce send block) and POL-10 must close before real use."

The owner replied in the invoking session: "plz contunen o approve" (please continue, I approve). This is
recorded as acceptance of the proposed statement and of the `016` §10.12 dispositions, and as authority to
merge PR #27. It authorizes nothing the statement excludes.

**P3 specification and 3B.1 release, 2026-10-14** (source of D-34). The owner reviewed `018` version 0.2.1 at
draft PR #28 (head `57a3041`, CI run 38453711663) and wrote in the invoking session: "approve 018 and release
3B.1". Asked whether that meant a versioned `/release`, the owner chose "Just start building 3B.1"; asked whether
to move the repository to the owner's personal GitHub account now, the owner chose "Later, not now" (the move is
tracked as a separate task). This is recorded as approval of `018` 0.2.1 with its recommended defaults
`P3-D-1` to `P3-D-16` for synthetic P3, and as the release of 3B.1 only.

**Selection-quality contract, 2026-10-14** (source of D-35). The owner reviewed draft PR #33 (head `003c8d4`, CI
run 38653570269 green; independent review applied) and wrote in the invoking session: "approve 019 and merge 33".
This is recorded as approval of `019` (as version 1.0.0) and of section 11 of this document, which makes their
contents the governing contract for selection quality: the three assessment purposes, the six criteria and
evidence rules as the draft of `SP-L2-1`, the selection-policy record and change rules (merging never activates),
the evaluation process, the scorecard structure, the cadence and corrective actions, and the amendment to P3-D-10
(a recorded human-only assessment when model advice is unavailable or suspended, applied when 3B.4 is built). It
authorizes no code, no release of 3B.3 or 3B.4, no live model call, no real data, and no activation of a
selection policy (none exists yet). Still open, because they need names or inputs the approval does not give: the
domain expert for the role profile, the operational delegate role, the private location for real evaluation
material, the scorecard's minimum counts, and what clears a capped assessment snapshot.

**GATE-P3 sign-off, 2026-10-17** (source of D-36). The owner reviewed the 3C closeout, draft PR #36 (head `069b39c`,
CI run 39002427812: 846 passed; GATE-S1 PASS 25, GATE-P2 PASS 54, GATE-P3 PASS 60), with the proposed statement in
after-action report `020` section 9, and wrote in the invoking session: "approve GATE-P3 and merge 36". This is
recorded as acceptance of that statement, including its limits (a passing case means its mapped tests passed, with
the gaps listed in `020` section 4; not a validation of selection quality), and as authority to merge PR #36. It
authorizes no live model use, real fetching, real applicant data, release or deployment, and records no POL-05
decision: nobody can decide until POL-05 is recorded.

**P4 specification, 2026-10-17** (source of D-37). The owner reviewed `021` version 0.2.0 at draft PR #37 (head
`f93ea4a`, CI run 39030231519 green; the independent security and privacy review applied) and wrote in the invoking
session: "approve 021 and merge 37". This is recorded as approval of `021` 0.2.0 with its recommended defaults
`P4-D-1` to `P4-D-20` for synthetic P4, and as authority to merge PR #37. It does not release 4B.1 (each 4B task needs
its own release), and it does not itself authorize the read-only check of the installed Documenso version that
P4-D-2 recommends "authorized separately". No real Documenso use, agreement text, real data, release or deployment
is authorized.

**Documenso check and 4B.1, 2026-10-17** (source of D-38). The owner wrote in the invoking session: "authorize the
documenso check and release 4B.1". This is recorded as authority for one read-only check of the installed Documenso
(its version and its published API schema, with no credential, no write and no envelope; findings in `021` section
15) and as the release of 4B.1 (`catalyst-v2-hdg.2`) for synthetic work against a local fake Documenso. It does not
authorize any request that uses a provider credential, any envelope, webhook or email from the real installation,
real agreement text or data, release or deployment, and it does not release 4B.2.

**4B.2, 2026-10-17** (source of D-39). After 4B.1 merged (PR #38), the owner wrote in the invoking session: "release
4B.2". This is recorded as the release of 4B.2 (`catalyst-v2-hdg.3`) for synthetic work against the local fake
Documenso. The open 4B.1 items (the draft-orphan handling, the bounded watch, the public version tag) were not
answered, so their recorded defaults stand (`021` sections 15 and 16). It authorizes no real Documenso request,
webhook or email, no public webhook exposure (P6), no agreement text or real data, and not 4B.3, release or
deployment.

**Bounded autonomous build, 2026-10-18** (source of D-40 to D-44). After PR #39 (4B.2), the owner gave a written
instruction in the invoking session titled "CATALYST V2 -- OWNER DECISIONS AND BOUNDED AUTONOMOUS BUILD". It is
summarized here by decision. Its full scope is recorded in D-40.

- **D-40, scope.** The instruction authorizes, for synthetic work only, a finite development batch:
  - **P4 delivery:** merging PR #39 after review; the 4B.2 corrections and tests (`catalyst-v2-hdg.6`); 4B.3
    (`hdg.4`); 4C (`hdg.5`), with the acceptance PR left as a draft for the owner.
  - **Pre-production hardening:** suite profiling (`egz`); `9kg.1` to `.3`; `oyu`; a read-only check of the
    effective GitHub protections; a reconciliation of earlier audit findings.
  - **Preparation only:** the 5A specification, a POL-11 and POL-12 decision brief, and P6 and PL readiness
    planning.
  - **Rules:** merges go only through the merge guard, after independent review and green required checks on the
    exact head.
  - **The GATE-P4 result is not pre-approved.**
  - **Not authorized:**
    - deployment, live providers, real data or agreements;
    - real mailboxes, policy activation, credential use;
    - a versioned release, organization or protection changes;
    - P5 implementation.
- **D-41, Documenso cancellation email.** Accepted for synthetic development only.
  - Upstream `v2.20.0` cancel (`cancel-envelope.ts` calls `cancel-document.ts`, which queues
    `send.document.cancelled.emails`) can email recipients. The handler checks owner and organization eligibility,
    recipient eligibility, quotas and the derived `documentDeleted` setting.
  - Catalyst uses the supported per-envelope suppression: `emailSettings.documentDeleted = false`, on create and on
    distribute.
  - The fake models provider email. Provider-owned email is inventoried separately from Catalyst's.
  - Protective cancellation stays possible while paused or delivery-blocked, with a fixed generic reason and never
    staff notes.
  - Before real provider use: a separately authorized synthetic-recipient canary, or the owner's narrow written
    acceptance of the risk.
- **D-42, agreement hold, cancel and resume** (amends P4-D-20).
  - An explicit agreement hold cancels unfinished live envelopes, including partially signed ones, through
    reconciled actions. An ordinary automation pause does not.
  - The stop intent is durable even while an exchange is in flight: it is recorded first, and the cancel follows
    reconciliation.
  - Verified signing, completed agreements, observations and stored copies are kept.
  - Resume is an explicit decision-maker act after cancellation and review. It reissues only the unfinished
    agreements still needed, as new instances.
  - Withdrawal and closure are not resumable here (POL-12, P5).
- **D-43, agreement integrity.** A verified agreement whose provider recipients later differ gets an
  agreement-integrity hold.
  - The hold is recorded separately from the earlier verified fact.
  - It blocks User Agreement progression and the P5 hand-off until a permissioned resolution, and generic resume
    does not clear it.
  - Continuing needs a fresh matching read. Replacement makes a new agreement generation with prior records kept
    and an explicit change of the eligible instance.
  - The expected recipient is never changed to match the provider's.
  - No software disposition claims to void an agreement. Legal questions stay blocked for the owner and counsel.
- **D-44, carried defaults.**
  - **Late envelopes.** A late draft is kept at the provider, excluded and left with staff. A late pending envelope
    gets a reconciled protective cancel. A late completed envelope is an exception, never verified.
  - **The orphan watch** is bounded but never silently ends. Exhaustion records an unresolved-uncertainty staff
    obligation, with a permissioned, bounded re-arm. Its six checks are a labelled synthetic default, not a
    production horizon.
  - **Cancelled and superseded instances** get bounded follow-up reconciliation.
  - **Protective cleanup** (read-only reconciliation and authorized cancellation) may run while paused or stopped.
    It never issues, distributes, advances or provisions.
  - **The `v2.20.0` reference** stays as dated compatibility evidence.
  - **The same-transaction verification backstop** stays, proven by direct database tests. It is not tamper-proof
    against a compromised privileged role.

**D-51, the council record (2026-10-23, PROVISIONAL).** The owner, in session ("act as council and thinker canon
where need be and complete the work; I would like to move to the new system as soon as possible"), designated
Claude Code as acting head of board for the decision brief of `029` section 14. A seven-seat council (`030`)
adopted, provisionally and subject to the owner's ratification at the go/no-go or earlier: a dedicated v2 host name
for the cohort (D-A, amending P6-D-11 for the cohort only); a separate Documenso team, with agreements disabled
rather than a shared team if a second team cannot be created (D-B); the erasure chain built now as repo-only work
with every retention value shipped as "undecided: refuse", POL-10 and POL-09 recorded with counsel before the
first real submission and the go/no-go (D-C); the cohort's legal posture with per-member verified completion
recorded by hand, countersignature only in v2's team, custody keys outside the application backup's rollback
domain and model advice off (D-D, D-D2, D-E); the starting values as provisional with named holds (D-D3 to D-H);
both gates hard (D-I, D-K); the protections now by the owner's own hand, a scoped agent token, the repository move
after launch or never (D-J); the cohort not candidate-impacting selection on four recorded flip conditions, with a
data notice, an approved decline notice, POL-10 and the scorecard not deferred (D-M). The owner's instruction is
read as covering the repo-only batch, the erasure chain and the preparation of every later go; the host lane
(including the read-only preflight, because this record's D-50 wording excluded reading Learn's live proxy
configuration), the provider canaries and the launch each keep their own go, bundled into three. Nothing in D-51
authorizes a host, provider, real-data or launch act; any owner override is recorded as a later decision.

**D-50, GATE-STAGING (2026-10-22).** The owner signed off GATE-STAGING in session ("i sign off gate-staging, go
build the pilot plan"); the statement then before the owner was the one proposed in `028` section 9, and this
record reads the sign-off against it: synthetic staging on the dev box only, on the full-run gate at the final head
of PR #80 (CI run 39797287619 at `d1e67e0`, merged as `45f8b93`; 1353 passed; GATE-STAGING PASS 38, GATE-S1 25,
P2 54, P3 60, P4 40, P5 29; FAIL 0, INCOMPLETE 0, NOT RUN 0; the counts are recorded in the PR #80 comment) and
the live drills recorded in `026` section 16. The owner accepts that 17 cases are only partly proven, with the gaps
listed in `028` section 4 and carried on beads `9kg.27` and `9kg.25` and, originally, `9kg.20` and `9kg.22`,
re-homed to `9kg.28` when those two closed on 2026-10-22; later split as `029` section 13 states. TEST-P6-26 is
proven on a synthetic stand-in of the Learn site only. Not authorized by D-50: a persistent staging or pilot host;
a production deploy; reading or changing Learn's live proxy configuration; enabling the webhook or real inbound
mail; live provider keys; real applicants or real personal data in any backup (erasure replay first). The RPO and
RTO targets, alert thresholds, rotation intervals and scan policy remain open (`029` section 14). The owner's next
direction of 2026-10-23 ("Our pilot will be go live and we dogfood ourselves") is the planning instruction for
handoff PL-A (`029`), not a launch authorization.

**Suspension record, 2026-10-23 (PROPOSED default; `019` section 10, under the D-35 amendment of P3-D-10).** Historical:
it covered the internal launch, and the production profile approved on 2026-11-02 (§4.4) replaced it. Model
advice is suspended for the whole internal launch: `CATALYST_ASSESSMENT_MODEL` stays `none`, no model request is
made, and every case that reaches the decision stage is assessed by a person against the same criteria and the same
snapshot, recorded as a human-only decision whose structured reason is `advice_suspended` and cites this record
(`CATALYST_MODEL_ADVICE_SUSPENSION_REF`, `011:4.1:2026-10-23:model-advice-suspended`). This is the recommended
default of `029` D-E ("model advice off for the internal launch; human-only assessment"), built on by `oc4.12` as
section 13.3 of `029` allows; it becomes the owner's decision when `211.7.4` is recorded, and lifting it is a separate
recorded act (`019` section 10: suspension and rollback are the owner's). Nothing here declines anyone
automatically; a run refused under the suspension is labelled "refused by suspension", not an assessment failure.
Internal dogfooding under this record is not evidence of selection validity (`029` D-M) and is never covert staff
appraisal: participants are told what is recorded and what leaves the system (nothing leaves under this record).
Design record: `018` section 20.

### 4.2 Decision summary

Decision records with rationale live in `003` section "Architecture decisions". This table is the
summary a reader needs first.

| ID | Boundary | Status | Source |
|---|---|---|---|
| D-01 | One new Django-native project with a small number of cohesive apps | OWNER-DECIDED | section 4.1; README "Why a new repository" (first-generation decision 22, 2026-10-09) |
| D-02 | PostgreSQL for development tests, staging and production; no silent SQLite fallback | OWNER-DECIDED | section 4.1 |
| D-03 | One durable PostgreSQL-backed background execution mechanism; no Temporal, no second workflow engine | OWNER-DECIDED | section 4.1; charter `007` section 3 |
| D-04 | MiniMax through PydanticAI for bounded assessments; model output never authorizes a transition | OWNER-DECIDED | section 4.1; charter section 3 |
| D-05 | Existing Documenso installation for signing | OWNER-DECIDED | section 4.1 |
| D-06 | Existing MXroute services for correspondence and approved mailbox provisioning | OWNER-DECIDED | section 4.1 |
| D-07 | Django admin and focused Django views for staff operations | OWNER-DECIDED | section 4.1 |
| D-08 | Twenty CRM deferred beyond the MVP | OWNER-DECIDED | section 4.1 |
| D-09 | The learning site is not replaced; explicit proxy routing assigns onboarding paths to Django | OWNER-DECIDED | section 4.1; current routing checked read-only on 2026-10-09 (PR #5); the live proxy configuration is the authoritative baseline (`003`) |
| D-10 | Development hooks and coding agents never operate the live applicant workflow | OWNER-DECIDED | section 4.1; `009` section 6 |
| D-11 | The legacy implementation is not the architectural template; only approved, sanitized behaviour and integration evidence is used | OWNER-DECIDED | section 4.1; charter section 3 |
| D-12 | Staff interface on a separate authenticated hostname with network restriction and MFA where supported; hostname and method still to be verified | OWNER-DECIDED (design); details NEEDS VERIFICATION | `009` section 9 decision 5 |
| D-13 | Bead history is public; sanitized engineering work only | OWNER-DECIDED | `009` section 9 decision 2 |
| D-14 | A clean repository does not authorize discarding live first-generation records | OWNER-DECIDED | section 4.1 |
| D-15 | Verified completion of the required NDA must precede exposure or issuance of the User Agreement | OWNER-DECIDED | section 4.1 (amendment) |
| D-16 | ADR-03: custom PostgreSQL pending-action ledger and management-command worker, bounded to the MVP | OWNER-DECIDED | section 4.1 (ADR decisions 2026-10-10); `003` ADR-03 |
| D-17 | ADR-14: privileges plus triggers on protected history tables, three roles; retention capability only, no real deletion until POL-10 | OWNER-DECIDED | section 4.1; `003` ADR-14 |
| D-18 | ADR-17: Python 3.14.8, Django 5.2.18 LTS, PostgreSQL 16.15, psycopg 3.3.6; locked dependencies; digest-pinned images | OWNER-DECIDED | section 4.1; `003` ADR-17 |
| D-19 | ADR-18: minimal `accounts.User(AbstractUser)` before the first migration; applicants are not accounts | OWNER-DECIDED | section 4.1; `003` ADR-18 |
| D-20 | S1 recovery policy: only the identical verification invitation may be redelivered to the local sink after an interrupted attempt; S1 still proves attempts, bounded recovery, lease fencing, interruption and no duplicate challenge, adoption or next-stage action; provider-specific reconciliation is P2 or later, before real external actions | OWNER-DECIDED | section 4.1 (2026-10-10 closeout); `003` ADR-15 |
| D-21 | Test cleanup: the suite runs as the application role; tests that commit use a test-only privileged reset of a test database this run created (no `--reuse-db`; identity-marker check; only the named `catalyst_no_truncate` triggers disabled for the reset, trigger and privilege state re-verified, failure fails the run); no bypass in trigger functions, no replication-role switch | OWNER-DECIDED | section 4.1 (PR #11 closeout); `tests/conftest.py` |
| D-22 | `VersionAdoption` is protected history: no role may update, delete or truncate it; no retention path for adoptions until POL-10; same-application foreign keys unchanged | OWNER-DECIDED | section 4.1 (PR #11 closeout); `003` ADR-14; migration `applications.0003` |
| D-23 | Django Admin in S1-T7: only the session and admin-log grants it needs, and the read-only staff group's permissions, created through an authorized setup or migration path; the runtime application never grants itself staff, superuser or group rights | OWNER-DECIDED | section 4.1 (PR #11 closeout); bead S1-T7 |
| D-24 | Confirmation token contract: the signed challenge `public_id` (ADR-16); the raw `public_id` is not authorization, a valid signature plus the database checks are; the token, signature and link are never shown, exported, logged or stored in events, and no staff action can mint a link | OWNER-DECIDED | section 4.1 (PR #11 closeout); `003` ADR-16; bead S1-T6 |
| D-25 | POL-01 confirmed for the first slice with its PROPOSED defaults (`005` S1.3): the identity key is the trimmed, Unicode-normalized, case-folded email with plus-addressing kept distinct and IDN domains in ASCII form; one open application per key; a repeat becomes a new submission version; a repeat after verification is recorded unverified with a staff item and never overwrites verified data; terminal applications do not count as open. Duplicates around terminal stages (decline, withdrawal, reopening) stay with POL-12 (P5) | OWNER-DECIDED 2026-10-11 | owner, in session after the S1-T8 handoff ("ok please do it", answering the request to sign off GATE-S1 and confirm POL-01) |
| D-26 | GATE-S1 signed off: every TEST-S1 case PASS on PostgreSQL in CI at one head (CI run 38109732065 on `93fc22c`, merged as `3bd31ac`; 315 passed; PASS 25, FAIL 0, INCOMPLETE 0, NOT RUN 0), independent QA review of the evidence (`catalyst-independent-qa`, confirmed), after-action report `014` filed, POL-01 confirmed (D-25). The first-slice epic `catalyst-v2-6hl` closes; deployment gates (`006` Blockers), `catalyst-v2-2xy` and `catalyst-v2-6hl.10` stay open | OWNER-DECIDED 2026-10-11 | owner, same instruction; evidence `013`, `014` |
| D-27 | ADR-15 generalized: every non-redeliverable external send reconciles before any further send (`016` A3 to A6: outcome classes by protocol phase, admissible evidence only, unknown stays unknown and goes to staff). D-20 remains the only redelivery exception (the S1 verification invitation). Internal idempotent jobs (`collect`, `process_reply`) may retry under their documented recovery rules | OWNER-DECIDED 2026-10-12 | section 4.1 (P2 decisions); `003` ADR-15; `016` |
| D-28 | Architecture choices A-1 to A-11 of `016` 0.3.2 approved as specified: questions in `correspondence`; `StaffItem` with immutable `StaffItemResolution`; staff services in `correspondence/staff_actions.py`; isolated local test mail servers with connect-time peer checks (amends REQ-022; real MXroute prohibited); previewed, digest-confirmed staff messages for synthetic testing only; per-message hashed deduplication with no aggregation unless needed; the `due_at` and `fence()` ledger extensions; explicit question withdrawal; sanitized derivatives and metadata only, no persistent original MIME bytes in synthetic P2; explicit bootstrap and recovery modes that never silently skip; immutable `ApprovedMessage` records distinct from attempts | OWNER-DECIDED 2026-10-12 | section 4.1; `016` section 8.5 |
| D-29 | POL-06, synthetic P2 send authority only: the owner approves each template version; authorized operators approve applicant-specific questions; only approved, frozen messages execute. No real applicant-facing wording, production cadence, quiet hours, limits or stop thresholds are approved | OWNER-DECIDED 2026-10-12 (partial) | section 4.1; `016` 8.1 |
| D-30 | POL-13, P2 role matrix (`016` section F) for synthetic operation only: operators handle routine correspondence; identity-affecting resolutions, uncertain-send decisions and collector restarts need the decision-maker role; template approval stays with the owner. MFA, network restriction and production staff access remain undecided | OWNER-DECIDED 2026-10-12 (P2 slice) | section 4.1; `016` F |
| D-31 | POL-19 fail-closed: a mismatched or unverifiable identity produces a staff exception with no automatic positive effect and no identity or dossier change; only the decision-maker resolves identity-affecting cases | OWNER-DECIDED 2026-10-12 | section 4.1; `016` C3, C4, F |
| D-34 | `018` (P3 evidence, assessment and qualification specification) version 0.2.1 approved with its recommended defaults `P3-D-1` to `P3-D-16` for synthetic P3; 3B.1 (`catalyst-v2-oc4.2`) released. Not authorized: a live model call, real fetching, real applicant data, 3B.2 to 3C (each needs its own release), a versioned release or a deployment. The decisions marked for GATE-PILOT or later (real fetching, the applicant notice, retention, live model use) stay conditions at those gates | OWNER-DECIDED 2026-10-14 | section 4.1; `018` section 8 |
| D-53 | Wave 1 goes live before counsel answers. Owner's words (2026-10-29): "we need this to go live, act as counsel make the call", then "Yes, go" to one question covering four acts: (1) launch wave 1 before counsel answers, the owner accepting the legal risk, on the session's recommendation (not legal advice): wave 1 only (the owner plus members with both agreements on file), nothing signed, rated or declined, no model, owner-only access, erasure within 30 days of a request, the strictest common US notice and access rules where location is unknown; (2) the host go: host preparation, the dark deploy with intake locked, the restore drill and the erasure of the synthetic subjects; (3) the agent's shell access to the production host accepted for wave 1 (D-52 Q8 binding met by written acceptance); (4) a note to counsel replacing the facts sheet, which no record holds (sent 2026-10-29). Also "you can keep your github access": the `032` section 1 step 3 residual (the agent's login keeps administrator rights) accepted. Still the owner's: approving the three applicant wordings on the template screen, generating the erasure key outside any agent session, and wave 2 (signing, members without both agreements), which waits for counsel. The provisional lock is cleared by a reviewed release after the owner approves the wording | OWNER-DECIDED 2026-10-29 | owner, in session; `032` sections 1.8 and 2.3 |
| D-54 | The nine first-generation parity choices are decided as recorded in `bgl.1` on 2026-10-31; see section 4.3. Reversals take effect only at activation under the swap plan and provider canaries. Model data-use wording and counsel-dependent items remain distinct. | OWNER ANSWERS RECORDED IN BEADS; mirrored 2026-10-31 | `catalyst-v2-bgl.1` notes; `034` section 3.6 |
| D-55 | Applicant notices (2026-11-07). The decline notice's wording is approved by the owner (owner, 2026-11-07, in session), exactly as in section 4.5: no reason, no other link, the receipt's sender. A once-only still-in-review note goes ten business days after a hold, behind `CATALYST_HOLD_NOTICE_ENABLED`, default `false` (off); turning it on is the owner's. The decline notice keeps its existing behaviour and no new switch. Both wordings enter as drafts and are served live only after the owner approves each version on the template screen (D-29). | OWNER-DECIDED 2026-11-07 (in session) | section 4.5; bead `catalyst-v2-bgl.24` |
| D-52 | The 211.7.x decision backlog adopted provisionally by the seven-seat council with two non-voting legal advisors on 2026-10-28 (`033`): POL-10 as proposed in `031` section 2 with R4 running from receipt, R3 from an owner-recorded engagement end, an agreement-obligations hold before key destruction and "pseudonymous record" wording; the registry filled now behind a coded "provisional" lock that refuses invitations and intake until counsel answers; anonymize-and-replay accepted for the cohort with POL-18 empty and refused if not; the counsel packet recommended for sending now; custody as `031` section 3 with the escrow outside every agent-reachable key; option (a) only where counsel clears it; the wording returned for rework, not approved; owner-only, unrated results; D-51 coexistence final in three parts; the owner as sole staff, agent shell access to production removed or accepted before real intake; built defaults with a 24-hour challenge and corrected quiet hours; a two-wave launch (wave 1: the owner plus members with both agreements on file, signing off; wave 2 adds signing). Counsel-dependent values stay provisional until counsel answers; the counsel packet was sent on 2026-10-28. Not authorized: wording approval, any host, provider, real-data or launch act | OWNER-RATIFIED 2026-10-28 (two waves adopted; counsel packet sent) | `033` |
| D-51 | The `029` section 14 decision brief (D-A to D-M) adopted provisionally by the seven-seat council of 2026-10-23 (`030`), with binding minority constraints: a dedicated v2 host name; a separate Documenso team or agreements disabled; the erasure chain built now with values "undecided: refuse" and POL-10/POL-09 before the first real submission; the legal posture with per-member verified completion; provisional starting values with named holds; both gates hard; protections now by the owner's hand with a scoped agent token and the repository move after launch or never; the cohort not candidate-impacting selection on four flip conditions with the data notice, decline notice, POL-10 and scorecard not deferred. Authority: the repo-only batch, the erasure chain and go preparation proceed; three bundled goes remain the owner's (host, providers, launch). Not authorized: any host, provider, real-data or launch act | COUNCIL-ADOPTED 2026-10-23, PROVISIONAL (owner ratification pending) | owner's designation in session; `030`; `029` section 14 |
| D-50 | GATE-STAGING signed off for synthetic staging on the dev box: the full-run gate at PR #80's final head (CI run 39797287619, counts in the PR #80 comment; GATE-STAGING PASS 38 with every other gate PASS) and the live drills in `026` section 16; the 17 partly proven cases accepted with their gaps carried on beads (`9kg.27`, `9kg.25`, and `9kg.20` and `9kg.22` re-homed to `9kg.28`); TEST-P6-26 proven on a stand-in only. Not authorized: a persistent staging or pilot host, a production deploy, reading or changing Learn's live proxy configuration, the webhook or real inbound mail, live provider keys, real applicants or real personal data in any backup. Open: RPO and RTO, alert thresholds, rotation intervals, the scan policy | OWNER-DECIDED 2026-10-22 | owner, in session ("i sign off gate-staging, go build the pilot plan"); `028` section 9; section 4.1 |
| D-49 | `026` (P6 staging, deployment, backup and cutover specification) version 0.1.1 approved with every recommendation, P6-D-1 to P6-D-15: staging on the dev box on demand with secrets only in tmpfs; a `staging` environment with test-strict fakes; staff access from named staff devices with two-factor (option C rejected); the webhook on its own Caddy site, POST only; a CI-built attested image and the `main` ruleset and protected `release` environment before any deploy credential; settings read per-secret files, no `env_file`, a narrow guard change at pilot; a fourth backup role, nightly plus pre-deploy backups; the production data directory outside the archive roots with a `093` exception; R1/R2 separation and a separate v2 mailbox as the cutover premise; D-09 kept; never the commit over HTTP; erasure replay now and crypto-shredding before pilot; a separate fetcher process with no provider secret; the per-class rotation procedures. Released: 6B tasks 1 to 10a and 14 (repository-local, synthetic). Not authorized: the host tasks 11 to 13 (each needs its own go), any VPS, DNS, proxy, secret or provider change, real data, pilot, cutover, release, deployment. Still the owner's: RPO and RTO targets, alert thresholds and paging, rotation intervals, applying the GitHub protections | OWNER-DECIDED 2026-10-19 | owner, in session ("approve 026 as recommended and merge 58"); `026` section 10 |
| D-48 | GATE-P5 signed off for synthetic P5: every TEST-P5 case and the five supporting groups (append-only records, 11.11 supersession and the watch, 11.5 credential recovery, P5-D-6, the removed-gate controls) PASS on PostgreSQL in CI at one head (CI run 39165187400 on `f3d7503`; 1144 passed; GATE-P5 PASS 29, GATE-P4 PASS 40, GATE-P3 PASS 60, GATE-P2 PASS 54, GATE-S1 PASS 25; FAIL 0, INCOMPLETE 0, NOT RUN 0), the independent QA and security reviews of each 5B task, the two-round independent traceability review (no blocker or high), after-action report `025` filed with its partial clauses (section 4) and its statement (section 9). The owner accepts the disclosed partials of TEST-P5-02, 04, 06, 07, 10, 12, 15, 17, 22 and 23 for synthetic work. Not a live-provider proof. Not authorized: a live MXroute adapter or key, a real domain or limits, real mailboxes or passwords, real applicant data, real role grants, release, deployment. Still open: the host-side collision check before the create (TEST-P5-06, P5-D-1), the withdrawal link's production lifetime and any notice after withdrawal | OWNER-DECIDED 2026-10-18 | owner, in session ("approve GATE-P5 and merge 57"); `025` |
| D-47 | P5 decisions P5-D-1 to P5-D-11 for synthetic work, and the release of the amended 5A and 5B.1 to 5B.3 (`023` 0.2.0 section 8). Summary: one configured domain with staff-confirmed `firstname.lastname` and a numeric suffix, `example.test` only now; 1024 MB and 100 messages a day as labelled synthetic defaults, never unlimited or quota-0; the owner approves, delegates only by named grant; API-first against a local fake with a recorded checklist fallback, one adapter, no account-wide key in web or routine worker settings; verification by an authoritative mailbox read or a different named verifier, SMTP acceptance never proof, unknown accounts are conflicts; credentials by a one-time set-your-own-password flow (option a), option (b) only by separate approval; company mailbox only; explicit verified withdrawal (GET shows, POST commits); revoke without deleting, outcomes tracked separately, unsupported checks stay unresolved, never a whole-account suspend; no generic reopening; no automatic no-response closure. Not authorized: live MXroute or Documenso access, provider keys, real data, real mailboxes or passwords, real role grants, deployment, release; 5C and GATE-P5 stay with the owner | OWNER-DECIDED 2026-10-18 | owner directive after D-45; `023` sections 3 and 8 |
| D-46 | Two carried P4 answers. (1) Agreement causes: the explicitly designated correspondence decision-maker may resolve routine declined, expired or cancelled agreement causes with a reason and the existing permitted remedy (`agreement_decided`, 9kg.2). It grants no blanket document access, no identity-change authority and no automatic readmission. It does not bypass a separate integrity or delivery block or a provider fact. Legal disputes escalate to the owner and counsel. (2) Required details: the same qualified person may record and confirm a details version when holding both permissions, as two separate audited actions on the exact version. This does not replace any required applicant adoption, signature or consent (amends POL-18 for synthetic work; the production field list stays open) | OWNER-DECIDED 2026-10-18 | owner directive after D-45; `021` section 18 |
| D-45 | GATE-P4 signed off for synthetic P4: every TEST-P4 case and the eight supporting groups (D-41 to D-44, 9kg.1 to 9kg.3, the removed-gate controls) PASS on PostgreSQL in CI at one head (CI run 39103156421 on `f11ca36`; 1000 passed; GATE-P4 PASS 40, GATE-P3 PASS 60, GATE-P2 PASS 54, GATE-S1 PASS 25; FAIL 0, INCOMPLETE 0, NOT RUN 0), the final independent QA and security reviews, after-action report `022` filed with its limits (section 4) and its proposed statement (section 9). Not a live-provider proof. Not authorized: real templates, real signing, real applicant data, provider credentials, provisioning, release, deployment. The four production limits stay carried and are not accepted for real use (pause row without a database guard, plaintext custody, no erasure path, webhook shared secret without a production secret path) | OWNER-DECIDED 2026-10-18 | owner, in session ("approve GATE-P4 and merge 47"); `022` |
| D-44 | Carried defaults. Late envelopes: a draft is kept and excluded; a pending one is cancelled; a completed one is an exception. The bounded orphan watch ends visibly, with a bounded re-arm. Closed instances get a bounded follow-up. Protective reads and cancels run while paused. The v2.20.0 reference stays as dated evidence. The verification backstop is kept and is not tamper-proof | OWNER-DECIDED 2026-10-18 | section 4.1; `021` section 17 |
| D-43 | Agreement integrity: a separate hold, recorded apart from verified history, blocks progression and P5 until a permissioned, reasoned, state-bound resolution (continue on a fresh matching read, replace as a new generation, or escalate) | OWNER-DECIDED 2026-10-18 | section 4.1; `021` section 17 |
| D-42 | Agreement hold, cancel and resume (amends P4-D-20): the stop intent is durable while an exchange is in flight; resume is a decision-maker act that reissues only unfinished agreements as new instances; withdrawal and closure are not resumable here | OWNER-DECIDED 2026-10-18 | section 4.1; `021` section 17 |
| D-41 | Documenso cancellation email: accepted for synthetic development only; per-envelope `documentDeleted` suppression; a generic reason; a canary or a narrow owner acceptance before real use | OWNER-DECIDED 2026-10-18 | section 4.1; `021` section 17 |
| D-40 | Bounded autonomous build: the P4 close-out (#39, hdg.6, 4B.3, 4C with the acceptance PR left for the owner), egz, 9kg.1 to .3, oyu, a read-only protection check, audit reconciliation, and 5A/P6/PL preparation. Not authorized: deployment, live providers, real data, policy activation, a versioned release, P5 implementation; the GATE-P4 result is not pre-approved | OWNER-DECIDED 2026-10-18 | section 4.1 |
| D-39 | 4B.2 released for synthetic work against the local fake Documenso: webhooks as hints, observations, the sweep, database-visible completion verification, the D-15 sequence, decline, expiry, cancel at the provider, withdrawal during agreements. Not authorized: real Documenso use, public webhook exposure, agreement text, real data, 4B.3, release, deployment | OWNER-DECIDED 2026-10-17 | section 4.1; `021` section 16 |
| D-38 | The read-only check of the installed Documenso (version and published API schema; no credential, write or envelope) authorized and done (`021` section 15); 4B.1 released for synthetic work against a local fake Documenso. Not authorized: credentialed provider requests, real envelopes, webhooks or email, agreement text, real data, 4B.2, release, deployment | OWNER-DECIDED 2026-10-17 | section 4.1; `021` section 15 |
| D-37 | `021` (P4 agreements specification) version 0.2.0 approved with its recommended defaults `P4-D-1` to `P4-D-20` for synthetic P4 (a local fake Documenso, synthetic placeholder PDFs). Not authorized: 4B.1 to 4C (each needs its own release), the read-only Documenso version check (P4-D-2, separately), real Documenso use, agreement text, real data, release, deployment | OWNER-DECIDED 2026-10-17 | section 4.1; `021` section 11 |
| D-36 | GATE-P3 signed off for synthetic P3: every TEST-P3 case and the three D-35 groups PASS on PostgreSQL in CI at one head (CI run 39002427812 on `069b39c`; 846 passed; GATE-P3 PASS 60, GATE-P2 PASS 54, GATE-S1 PASS 25; FAIL 0, INCOMPLETE 0, NOT RUN 0), one independent QA review of the closeout, after-action report `020` filed with its limits. Not a validation of selection quality. Not authorized: live model use, real fetching, real data, release, deployment; POL-05 stays open | OWNER-DECIDED 2026-10-17 | section 4.1; `020` |
| D-35 | `019` (candidate selection quality and validation) approved as version 1.0.0 together with section 11: assessment purposes, criteria and evidence rules as the draft of `SP-L2-1`, the selection-policy record and change rules (merging never activates), evaluation, scorecard structure, cadence and corrective actions, and the P3-D-10 amendment (human-only assessment when model advice is unavailable or suspended, for 3B.4). Not authorized: code, the 3B.3 or 3B.4 release, live model use, real data, policy activation. Open: domain expert, operational delegate, private evaluation location, scorecard minimums, capped-snapshot path | OWNER-DECIDED 2026-10-14 | section 4.1; `019` section 13 |
| D-33 | GATE-P2 signed off for synthetic P2: every TEST-P2 case PASS on PostgreSQL in CI at one head (CI run 38439993244 on `1ce791e`; 624 passed; GATE-P2 PASS 54 and GATE-S1 PASS 25, FAIL 0, INCOMPLETE 0, NOT RUN 0), one independent QA review of the closeout, after-action report `017` filed, case dispositions and scope boundaries in `016` §10.12 accepted. The P2 epic `catalyst-v2-7hu` closes. Not authorized: real mail, applicant data, model use, P3, release or deployment. Before real use: the three correction beads (append-only evidence, automatic-pause review, hard-bounce send block) and POL-10 | OWNER-DECIDED 2026-10-13 | section 4.1; `016` 10.12; `017` |
| D-32 | `015` is public technical documentation, provided its content stays public-safe; future public PDF renderings use unclassified labelling, not the theme's "Confidential" footer | OWNER-DECIDED 2026-10-12 | section 4.1; `016` 8.6; `015` errata item 6 |

**Contradictions found:**

1. `README.md` promised a Twenty projection and an unnamed email and LLM provider. Corrected in this
   change to match D-04, D-06 and D-08.

### 4.3 D-54: recorded parity decisions (2026-10-31)

Source: the owner-answer notes already recorded on `catalyst-v2-bgl.1` on 2026-10-31. This section mirrors that
record to close its documentation gap; it does not claim a fresh owner decision or completed production action.

| Choice | Recorded answer | Earlier boundary affected at activation |
|---|---|---|
| Keep the same Learn entry address | Yes | D-51 and `211.7.3`: the swap may move the onboarding entry. |
| Let the model advance routine applicants to the NDA | Yes | D-53's no-model condition; model data-use wording remains with `211.7.4`. |
| Have Catalyst send signing mail and the cover, with provider distribution off | Yes (the later note resolves the initially pending item 3) | P4-D-4 and P4-D-14. |
| Automate company countersigning | Yes | Carry the first-generation decision 12 as recorded in the bead. |
| Release automatically after the required agreements and details | Yes | P4-D-13. |
| Send the one-time mailbox password in the welcome | Yes (delivery amended 2026-12-11: the password is shown once on a one-time link's page instead of being emailed; see the decision record of December 11, 2026) | P5-D-6. |
| Include the Discord invite and full welcome content | Yes | P5-D-7 for the invite; this does not establish automated Discord role grants. |
| Use the agreements sender and take over its replies at the swap | Yes | P6-D-10/M8; the single-writer mailbox handover still has to be executed. |
| Project records to Twenty | Yes | D-08. |

The bead explicitly retains activation with the swap plan (`bgl.17`, `bgl.18`) and provider canaries. These answers
do not prove template approval, live provider compatibility, completed import, preservation of in-flight cases,
backup/restore readiness, counsel clearance or a successful cutover. They must not be presented as unanswered
product choices, or as evidence that the associated code is already enabled.

### 4.4 Production admission and notice activation (2026-11-02)

The owner directed completing the replacement workflow after being presented with the recommendation to preserve
three admission criteria and the concrete production data notice. The approved criteria are a specific work example,
a description of personal contribution, and a technical practice goal. Applicant statements may satisfy these
criteria; they are not independent proof of authorship, competence or credentials. Missing detail calls for a focused
follow-up. Declines and exceptions remain human decisions.

`assessment_v4` records this production rubric. It is explicitly selected by the digest-bound deployment profile;
the historical synthetic packs remain unchanged. Model approvals bind each actual purpose and prompt separately.
The approved notice discloses public-link research, MiniMax processing and routine automatic advancement; its exact
text and approval digest are held in the private deployment record and the application's versioned template record.
This supersedes the internal-trial notice for the public replacement, not the retention or recovery requirements.

Under this bound production activation, an admit queues its NDA handoff automatically when the signing provider
is configured and an approved NDA template exists. The decision, handoff and activation event commit together;
the signing worker still checks the decision, verified contact, pauses and template before any provider effect.
Outside that activation, the historical held handoff and owner-run release command remain in place.

The workflow repair removes the 300-character finding-summary and 600-character recommendation-explanation
caps: a longer explanation alone must not stop an application. Text is preserved without truncation. Evidence,
citation, unsafe-text and decision checks remain in force, as do request-rate pacing, timeouts and bounded
repairs. This widens the existing output shape; historical output remains readable. Builder version 3 requires
renewed model-use records before live requests under the changed contract.

This decision authorizes activation. It does not assert that the release, case import, provider checks or traffic
transfer have completed. Those remain measured production operations under `bgl.18`.

### 4.5 D-55: applicant notice wording and the hold note (2026-11-07)

Source: the owner's instruction in session on 2026-11-07, recorded on bead `catalyst-v2-bgl.24`. Approval of the
decline wording: owner, 2026-11-07, in session.

**Decline notice (existing, `assessments.decline`; template `decline_notice`).** Subject "Your Intent Solutions
access request". Greeting by first name only ("Hello" and the first word of the applicant's name), then: "Thanks for
your request to join the Intent Solutions practitioner community. We are not able to advance it right now. We keep
requests on file for twelve months and then delete them; if anything changes on your side, reply to this email. Our
privacy and data-retention notices are at intentsolutions.io/privacy/ and intentsolutions.io/data-retention/." No
reasons and no other links; the same sender and Reply-To as the receipt (`config.mail`). The send path, the
decision-maker's withhold choice and the staff items are unchanged, and no switch is added.

**Still-in-review note (new, `assessments.hold`; template `hold_notice`).** Subject "Your Intent Solutions access
request: still in review". The same first-name greeting, then: "Your request is still in review; no action is needed
from you. We will write when there is a decision. If you have a question, reply to this email." One note per
application, due ten business days (Monday to Friday by the UTC date, as the lapse counts) after the hold is recorded;
it is cancelled if the application leaves the hold first, and waits for quiet hours, a pause and approved wording like
the other automated mail. It is queued only while `CATALYST_HOLD_NOTICE_ENABLED` is `true`; the shipped default is
`false`, so a deployment queues and sends nothing new. Turning it on is the owner's act after approving the wording.

**How the wording becomes live.** Both texts are in `correspondence/wording.py`. `manage.py catalyst_seed_wording`
adds each as a new draft, non-synthetic version; a live environment serves a version only after the owner approves
it on the template screen (D-29). Approving the decline version clears the health report's
`decline_notice_unapproved`; `hold_notice_unapproved` is reported only while the hold switch is on. This record
approves the wording; it does not perform the in-application approval, a deployment or a send.

### 4.6 Controlling decisions and historical authority

**Owner decisions of December 28, 2026: people who already hold a company mailbox (`catalyst-v2-bbl.25.30`, `catalyst-v2-bbl.23.2`).**
The owner gave two written directives that day. They are recorded here in public form; names and evidence stay in restricted custody.

- **Who stays.** Authorized existing members keep their access. A valid signature is credited once it is independently verified and
  correctly associated. Nobody applies again because our records were incomplete, and nobody signs the same valid agreement twice.
  Two family mailboxes and legal counsel are authorized exceptions; counsel stays under the existing NDA, outside the applicant
  and certification workflow, and receives no further agreement automatically.
- **Suspension.** Reversible suspension is approved for an individually verified inactive or unauthorized account, with contents and
  recovery preserved. Inactivity alone is not enough. Identity, membership, business purpose, correspondence, agreements and
  dependencies are confirmed first. No person, mailbox, agreement or evidence is deleted.
- **Response policy, prospective only.** Request on day 0, reminders on days 3 and 7, final notice on day 10, supported closure or
  reversible suspension on day 14. The clock starts only after a valid, actionable request has gone to a verified contact without a
  known delivery failure. It pauses while the company owes an answer, a defect prevents completion, identity is disputed, delivery
  is uncertain or a legal exception exists.
- **Credentials.** Old training passwords are remedied by a controlled, staged plan with self-service creation and recovery. No
  mass reset, no test sign-in to a member's account, no exposure of a credential.
- **One-time reconciliation.** The historical holders are a finite group. They are reconciled once, as a verified data migration
  from a temporary private work list, through a narrowly scoped, tested, idempotent command with a dry run, independent
  verification and a recoverable procedure. No permanent administrative workflow, new interface, additional approval system,
  parallel membership system or recurring manual process is built for them. Permanent engineering is kept only where a named
  recurring scenario needs it: duplicate identity and mailbox prevention, the comparison of mailboxes with membership, offboarding
  and access revocation, reply processing, prevention of unauthorized mailbox creation and correct onboarding of new applicants.
  [023 §19](023-AT-DSGN-p5-provisioning-specification.md#19-a-person-who-already-holds-a-company-mailbox-bbl2530) and
  [035 §19](035-AT-DSGN-first-generation-import-mapping.md#19-one-time-reconciliation-of-the-historical-mailbox-holders-bbl232)
  describe the result. For this group they take the place of the seven findings of 035 §17, which stay the rule for every other
  attachment of an earlier member.

These decisions authorize no production release by themselves. A release still needs the owner's word for the exact deployment.

**Open, not decided (`catalyst-v2-bbl.25.31`).** Imported cases keep the seven-source requirement under the decisions of December 18
and 23. Since the first system was retired no source can publish that evidence, so three imported cases cannot receive an agreement
or be closed. A switch that lets a short, named list of imported cases pass on this system's own records is built and ships empty.
Filling the list changes the December rule and needs the owner's explicit decision.

**Owner decision of December 27, 2026, catalyst-v2-bbl.25.29.** Catalyst V2 is the only
operational membership and onboarding population, including every verified current member
regardless of original intake, approved agreement version or mailbox origin. Keep provenance
for evidence, retention, agreement verification and duplicate prevention. Use only current V2
records and applicable current provider evidence for routine work. Show current case references,
status and obligations. No grouping by origin and no outside roster, application lookup or
archive reference. The independent case register review covers all records, including those
without an assigned case. Keep historical provenance in protected evidence.

The November 21 direction stands. Use [035 §17](035-AT-DSGN-first-generation-import-mapping.md#17-existing-members-outside-any-case-attachment-dy75)
for one independently authorized attachment. Do not infer ownership, consent or eligibility
from a name, an address, a signature alone or a working mailbox. Preserve withdrawals,
erasure, termination, holds and suppression. A historical correction authorizes no external
effect. The [operating matrix](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#4-escalation)
controls discretionary communications, including sequences of individual messages.
Keep the feedback distribution and corrections held for specific owner direction.

Jeremy Longshore, December 21, 2026, supplemental operational directive (`catalyst-v2-bbl.24`).
[039 §4](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#4-escalation) governs business reporting,
routine resolution, engineering escalation and policy-based inactivity closure. Existing authority limits remain.

**Decision 2026-12-21-inactivity (prospective only).** Jeremy Longshore approved the timing proposed
in [report 154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md#inactive-applications)
in his December 21 Milestone 1.5 acceptance directive following [PR 362](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/362).
The restricted owner instruction is indexed by date and `catalyst-v2-bbl.24`. No expiry was specified.

After a separate controlled configuration rollout, allow one verification resend and three calendar
days of quiet after final verification expiry. Allow one question reminder and one signature reminder,
each after three business days. Lapse after five business days from the last applicable automated
message. Allow administrative closure after seven calendar days from an accepted eligible question
lapse notice. These clocks supersede the earlier cadence only for newly covered obligations.

Preserve earlier promises, agreement and import exclusions, evidence, reapplication rights and every
identity, delivery and lifecycle protection. Before activation, verify wording, existing deadlines
and the effect of global settings on previously issued requests. Defer the switch if existing
obligations would be shortened. Verify the worker settings, due dates and closure previews afterward.
Only existing authorized services may act on eligible cases. This decision changes no permissions
and does not activate the policy in the incident release.

**Built and switched off (`catalyst-v2-bbl.25.10`, December 24, 2026).** Both reminders after three business days and the closing note
after five are in the code (`correspondence/cadence.py`). They hold for questions approved and agreements created from the moment
in `CATALYST_SHORTER_TIMES_FROM` on. The setting is empty, so nobody has them. Whoever was asked earlier keeps the earlier times to
the end. A new question keeps them too while an older one is still open, because the closing note closes the whole application. Not
built yet: the single verification resend with its three quiet days, and the administrative closure after seven days. The closing
note promises that the person can answer whenever it suits them, so its text comes first. Setting the moment needs a release that
contains the code and the owner's yes. It must still lie ahead when the services restart with it, and after an undo the old one is
never set again: a moment in the past would shorten the time of people already asked
([report 171](000-aars/171-AA-AACR-shorter-times-for-new-requests-only.md)). The code has been live since December 25, 2026. On that day
the owner said yes to switching it on one week after the release, about January 1, 2027, for people who are asked after the switch.

**Decision 2026-12-23-typed-approval.** Jeremy Longshore does not sign in to the staff site. His typed approval is his
decision and his sign-off, and an agent may sign in and enter it. He said so in the operator session on December 23, 2026 at
22:54 UTC (`catalyst-v2-bbl.24`). His exact words and the list of decisions he had in front of him are in the restricted
operator record. This amends the rule that a reserved step needs a signed-in person (039 §§9 and 10.1) as follows.

- The owner decides and an agent enters. The agent enters only what he approved for that case after it was shown to him.
- One act needs no listed approval: a pause that stops a closing note which our own delay or mistake would have caused. It rests
  on his directive of December 23 not to close people for company delays. It is reported to him, and only his approval lifts it.
- He named the external assistant as one that may sign in and act with his full authority. Applying this to the engineering agent
  is the operator's reading, and it was reported to him. The record is narrower than his words. It allows one separate staff
  account that is named as the agent's, with three roles: correspondence decision-maker, assessment operator and qualification
  decision-maker. The owner's own account is not used.
- To confirm that two forms are one case, the account also needs the read-only role, because a person has to be able to read both
  forms. That role opens every application, not one. It was added to this record on December 24, 2026. The account gets it for one
  session at a time, and only after the owner has said yes to it.
- For this account it amends the decision that the owner is the only staff member and works from two named devices (033, Q8). How
  the account connects is in the restricted operations record. The connection is open only during a session. The devices and the
  gate for people stay as they are.
- The system records these entries as made by staff. They are entries by an agent, and each rests on a typed approval of the
  owner. Every entry that takes a note or a reason says so. The restricted record lists the others with their session.
- The account never declines, links a message to a person, settles an identity or address question, clears a mailbox hold,
  decides about an agreement or sends an applicant a message of its own wording that the owner has not approved. Those keep their
  own proof or authority. The one exception is the confirmation that two forms are one case, where the owner has decided exactly
  that for the case. One relevant follow-up question where the owner asked for one stays within 039 §3, class 1. Its text is
  reported to him.
- The account has its own password and second factor. After each session its roles are revoked, and the password, second factor and
  sessions are removed. A later session enters only what the owner has already approved in writing and nobody has entered yet, or
  what he newly approves.
- On December 25, 2026 at 08:15 UTC the owner approved, in one line, a list he had seen on one page (`catalyst-v2-bbl.24`). His
  exact words, the list and how the line was read are in the restricted operator record. Two parts of it need roles beyond the
  three above, each for the session that needs it. With `provisioning-decision-maker` the account closes two requests of people
  who had declined their NDA, and a third one if no answer comes. With `template-owner` it puts exactly the email texts into use
  that he had read. Those roles could do more, and the account does not.

**Decision 2026-12-25-complete-answers.** In the same approval the owner gave a standing permission (decision 8 of
[report 175](000-aars/175-AA-AACR-operational-continuity-and-consolidated-release.md)). When a person fully answers a
question we asked, from the confirmed address, the engineering agent may record it as answered without asking him each time. The rule
for ordinary members then decides about the admission. Where that rule does not admit the person, the admission stays a decision of
the owner (changed on the same day by the next decision). The agent reports every one. Identity, a withdrawal, contract terms, and an answer that contradicts the application or
itself stay with him. He can end the permission at any time. It does not switch on the automatic reading of replies (level 2). Today
the rule never fires after a question, because the assessment version in use does not read answers (`catalyst-v2-bbl.24.1`). This
permission is the one standing exception to the two rules above: the agent enters only what he approved for that case, or what he
newly approves.

**Decision 2026-12-25-standing-operations.** On December 25, 2026 at 17:39 UTC the owner approved a written directive with eight
points in the operator session (`catalyst-v2-bbl.24`). His exact words, and how they were read, are in the restricted operator
record. His principle: agents act on their own by default, members look after their own accounts through secure self-service, and
a person steps in only for a genuine exception.

- **Admission after a complete answer.** The engineering agent may also enter the admission when the answers from the confirmed
  address meet the three approved criteria (section 4.4) and nothing else is open on the case. The owner gets a report of each one
  on the same day, with the evidence it rests on. A decline, an identity or address question, a security concern, a withdrawal, a
  contract question and a contradiction stay with him.
- **A lost password.** A member resets it alone, through a single-use link that expires and goes to a private address that is proven
  to be theirs. No password is sent by email, and nobody needs a terminal for it (`023` section 18, `catalyst-v2-bbl.25.25`).
- **The open cases.** The open password case is followed until the member is really back in. The two people who asked to end their
  NDA get our confirmation when counsel has confirmed what the law requires. It is prepared with counsel and not sent before that.
- **More than one model.** Several providers are tested with invented applicants and rated independently, against the criteria and
  thresholds in use (`039` section 12, `catalyst-v2-9dx`). No real application goes to a new model or provider without its own approval.
- **Recovery.** An isolated restore test every 28 days, an encrypted copy of the journal away from the production host, and the
  preparation of a second outside backup. The owner hears of a new recurring cost before anybody commits to it. The recovery key
  stays with a person.
- **Assessment.** The three criteria stay in force. The evaluation of a role profile that is still missing is carried out, with
  independent and blinded ratings where they are needed (`catalyst-v2-f1u.9`).
- **Who does what.** The external assistant helps within its own authenticated and delegated authority (`039` section 4). Counsel
  reviews legal text and administers no computer. Routine business administration must not need a terminal.
- **Training and certification.** Supported ways to confirm that somebody has access to the training or has passed an examination
  are looked into. What only the owner can do reaches him as one short request.

It approves no release, no exception for a release, no new model for real applicants, and not the proposed rule for letters that
arrive after an erasure.

**Decision 2026-12-25-session-closeout.** On December 25, 2026 at 20:35 UTC the owner ended the running engineering session with a
written directive (`catalyst-v2-0es.1`). His exact words are in the restricted operator record. The directive confirms what is in
force and sets how engineering sessions work from now on (`009` section 2.5).

- **Objective.** Autonomous onboarding is the first business objective. Routine operational work belongs to Bob and the authorized
  operational agents.
- **Standing authority survives a change of session,** within its original scope and until its end. That includes the admission
  after a complete answer and all eight points of the decision above.
- **Who does what.** The external assistant stays the designated operational assistant within its authenticated authority. Counsel
  handles legal matters. Approved contracts and legal protections stay unchanged unless he authorizes a change.
- **Waiting and closing.** People who don't answer are handled by the established inactivity and closing rules. The normal time an
  applicant takes is kept apart from a delay that the company causes.
- **Reporting.** Distinct people and real obligations count (`039` section 4).
- **Models.** Continuity and several qualified fallbacks stay an engineering priority.
- **Infrastructure.** The project uses its existing, authorized infrastructure and resources. It uses neither AWS nor Astra.
- **Protections.** Those for recovery, privacy, identity and production releases stay as they are.

It approves no release, no exception, no new model and none of the open decisions in
[report 181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md), section 15. A recommendation is never recorded as his approval.

**Closing after a hold of ours (`catalyst-v2-bbl.25.14`).** The quiet days before a closing note (ten, or five for whoever has the
shorter times) start again when our own hold on the case ends: a pause is lifted, an item that reserves the case for a person is resolved, a waiting reply is settled, or a person
confirms that a second form is the same case. This carries out the owner's directive of December 23, 2026 not to close people for
company delays. The end of a restore hold does not start them again. Mail is collected before any closing then, and a reply cancels it.

**Decision 2026-12-24-person-first.** On December 24, 2026 at 06:15 UTC the owner decided in the operator session: before any
document for a firm is sent, the NDA and the User Agreement are done as an individual. The person who speaks for the firm
therefore joins like everybody else, and only then does the firm get agreements of its own. The system knows individuals only, so
nothing changes in it. Documents for a firm are sent by hand after the owner's yes. The public guides and pages describe this order
(`catalyst-v2-bbl.24`).

**Reading order (December 4, 2026).** PRD 002 §§4 and 7 owns business requirements and their
implementation crosswalk. Document 003 owns architectural decisions. This register owns cross-domain
scope and supersession. The recommendations in parity inventory 034 acquire authority only through a later decision. Domain decisions 037 and 039 apply within the scopes below.
Document 035 covers migration operations; 038 covers collector recovery. Neither is permission to
operate. Document 009 §§2.1–2.2 controls proof and future decision recording. Use 090 for acceptance.

| Date and record | Attributable scope and disposition | Controlling interpretation |
|---|---|---|
| Oct 9 · first-generation decision 24 (originally 22 in v1 PR #124), D-01–11 and PR #7 | **Verified** owner mandate for a separate Django-native platform, PostgreSQL, one execution mechanism, bounded providers and staff interface. D-16 selected the PostgreSQL pending-action ledger on October 10. The first-generation Flask writer continued during replacement development. | An unmerged v1 Temporal design was suspended. Single-writer continuity survives migration. Architecture does not confer release or provider authority. |
| Oct 9–11 · D-25/26, GATE-S1 | **Verified** bounded first-slice build and engineering continuation. **Recorded but independently unverified** for the specifically named GATE-S1 sign-off. | Preserve D-26's historical account. Implementation and later promotion are corroboration for engineering history only. |
| Oct 12–18 · 016, 018/019, 021, 023; D-33, D-35/36, D-45, D-48 | **Verified** phase direction: P2 correspondence, P3 assessment and quality, P4 agreements, P5 provisioning. P4 gate evidence includes an owner-submitted handoff; it has narrower provenance than a separate gate vote. | Synthetic phase checks and gate releases do not activate applicant mail, real signing or mailbox effects. Selection policy keeps advice bounded. |
| Oct 22–29 · D-50–53, 030/031/033 | **Verified** synthetic staging sign-off and owner instruction to proceed with the bounded first wave despite unresolved counsel questions. Council records represent provisional recommendations where so marked. | Launch risk was accepted within that wave. Counsel approval of terms, a settled retention policy and standing erasure authority are **missing** from that instruction. |
| Oct 31–Nov 2 · D-54 and §4.4 | **Recorded but independently unverified** at the individual decision level in this review. D-54 records nine parity choices, including routine advancement, countersign, release, welcome and agreements-mailbox reply takeover. November profile uses a work example, personal contribution and technical practice goal. | Effective activation needs its own receipt. Supersedes earlier blanket manual gates only for the approved cohort, templates and profile. A degree, certification or employment relationship is not an admission prerequisite. |
| Nov 3 · production handover | **Verified** owner direction to stop the first-generation service and operate v2 subject to the candidate-flow condition, after discussion of retained data and the handover plan. Restricted index 093 locates the proposal and response together. | Authority to change the operating writer is distinguishable from proof of cutover execution, final host state, source deletion or every exception during migration. |
| Nov 7 · D-55 | **Recorded but independently unverified** for the specific wording decision in this review. The dated record specifies decline-notice wording and a hold note. | The authority to send approved wording does not authorize Bob to decline an applicant. |
| Dec 1–2 · 037, PR #214 | **Verified** bounded trust change for a matching sender and a reply threaded to mail sent to the verified address when provider evidence is absent. The original automatic-continuation decision covered a fully answered set. | An explicit authentication failure or conflicting identity remains protective. A correlation alone cannot establish identity. Activation and accepted risk beyond this profile need evidence (A09). |
| Dec 2 · 039, PRs #221–235 | **Verified** delegated routine community coordination, bounded interpretation, partial answers, verification, recovery and escalation. Later direction allowed contextual interpretation. | Supersedes the full-set-only processing limit within trusted correspondence. Partial materiality assessment does not confer blanket identity assurance or a blanket release of incomplete answers. Nonscoped implementation details are engineering discretion only while safeguards hold. |
| Dec 2 · D-10 exception, 039 §7, restricted 081 | **Verified** single operator-session permission for bounded backlog work using existing services. | D-10 remains controlling outside that exception. The account label, notes and permission do not identify every actor or effect. A06 retains that investigation. |
| Dec 2 · specific erasure request, PR #233 | **Verified** case-specific instruction. **Missing** independent standing approval for permanent matching-message deletion across cases or shared records. | A provider capability or completed merge cannot supply the missing policy. Hold-sensitive, historical and third-party material needs separate authority and verification (A11). |
| Dec 4 · PR #237, Bead t1x.14 | **Verified** owner instruction for case- and message-specific mailbox-hold clearance by the existing qualification decision-maker. | Preserve actor, time, case, message, justification and all independent holds. Bob has no override. New correspondence requires a new evaluation. |
| Dec 4 · PRs #238–240, Beads fex, s76, bdr | **Verified** A01 engineering acceptance, then A02 acceptance and A03 documentation/guarded-merge authority. The latest owner instruction makes engineering reports repository-only under 009 §2.1. | Historic evidence and production limitations remain open. No deployment, activation, destructive effects or later remediation was authorized by A03. |
| Dec 16–17 · `owner-2026-12-16-catalyst-release`, Beads 9kg.111, 9kg.112, bbl.14 | **Recorded in Beads, not independently verified in this review.** Conditional production go bound to the exact qualified revision through the release-approval mechanism; the Builder 8 model-purpose approval under an exact-diff condition; approval of the content of the link welcome wording. | The go is not a deployment. It lists mandatory prerequisites and is the `owner_approval_ref` of the rollout evidence. Builder 8 is recorded in the deploy window only if the terms differ by exactly the reviewed fields. The wording approval covers content; the exact version is still published as a draft and approved with `approve_template_version` (038 §9, gate b). |
| Dec 18 · `owner-2026-12-18-catalyst-production-first`, 032 §4, PR #340 | **Recorded** owner decision: deploy and operate the reviewed release before independent recovery is proven. Recovery and custody verification, journal receiver commissioning, off-host journal shipping and the production restore drill are deferred to the 2027-01-15 milestone. The owner accepts the residual risk. One deployment may proceed without a restore-drill receipt. | Supersedes the recovery sequencing of the Dec 16 go and the journal-shipping and restore-drill criteria in §5. Authorizes no production action: the deploy needs its own go. The deferred items are not complete, the exception is single use and host-recorded, and every later release needs the drill receipt. |
| Dec 18 · `owner-2026-12-18-catalyst-temporary-v2-history-mode`, Bead 9kg.111.1 | **Recorded** owner decision approving a temporary V2-records mode: V2-native applicants pass the onboarding guard on V2's own records; imported cases keep the seven-source requirement. It amends the Dec 6 duplicate-onboarding rule and the Dec 10 decision against interim deactivation within that scope. The owner accepts the residual risk of incomplete cross-generation coverage for V2-native applicants. | See "Owner decision on a temporary V2-records mode" below. Time-limited (outside expiry 2027-01-15, moved once to 2027-03-31 by the owner on December 23, 2026), no automatic extension, seven-source policy the default. Authorizes no production action by itself. |
| Dec 18 · `owner-2026-12-18-catalyst-remove-72h-history-wait`, Bead 9kg.111.1 | **Recorded** supplement: the 72-hour history-evidence wait no longer gates exception handling; waits are classified by cause (owned case condition, unavailable dependency, transient failure), and held eligible rows resume through the existing release sweep. | See the supplement under "Owner decision on a temporary V2-records mode" below. Applicant response, legal notice, agreement expiry and reminder periods unchanged. |

**Evidence limits.** A dated entry can verify one permission and leave another missing. For the historical
review, 042/084 used fifteen top-level project Claude sessions with October and December entries. A03
also searched retained Codex records and compared owner turns to their immediate proposal, Git history,
release records and the crosswalk in 077. The November finding extends the original search. A PR,
deployment receipt, agent-authored identifier or uploaded plan alone does not independently verify intent.
Where an older design conflicts with a later attributable directive, apply the narrower dated amendment.
Reserve **contradictory** for incompatible evidence on the same scope and date; record both sides.
An enforcement mismatch is an implementation finding, not evidence of owner approval or misconduct.

**Decisions still requiring judgment.** Existing scopes continue while these questions remain open.

| Decision and dependency | Evidence, current behavior and impact | Options, recommendation and interim boundary |
|---|---|---|
| What standing scope, if any, permits irreversible mailbox erasure (A11)? | PR #233 implements a permanent operation. The verified request concerned one case. Shared correspondence, legal holds and security evidence can have other owners or obligations. | Retain case-specific authorization or adopt a counsel-reviewed standing rule with explicit exclusions and receipt requirements. Recommend case-specific handling pending review. Do not treat an address match as standing authority. No production change is made by this record. |
| Which retention schedule and holds may be applied routinely (A11)? | D-52/53 permitted a bounded launch with open legal questions. Scheduled eligibility and external-provider completion are distinct. Unresolved policy affects both premature loss and indefinite retention. | Owner with counsel may adopt, amend or decline the provisional schedule. Recommend a signed scope covering custody, holds, external handoffs and restoration. Pending that, keep any destructive exception bounded to its actual approval. |
| May lower-assurance correspondence authorize a new consequential identity or eligibility action beyond 037/039 (A09/A05)? | Partial-answer processing was delegated; changing the effective identity assurance or removing an independent hold changes accepted risk. | Keep the current scoped decisions, or separately authorize a defined expansion with evidence and exclusions. Recommend retaining the existing scope; escalate genuine conflicts to a person. Engineering can reconcile attribution and tests without a new policy vote. |

#### Corporate retention and privacy decision, December 5, 2026

The owner adopted the two December 5 directives on legal, privacy, retention and erasure policy and corporate policy reconciliation. They resolve the fourteen business questions in report 101 and supersede the schedule placeholders in POL-10, 031, 033 Q1 and earlier rows of this register. Preserve those historical records. Independent counsel review is pending. No effective date for a new public version has been set.

Apply mandatory law first, applicable contractual and client obligations second, published corporate policy third, then approved product notices, internal standards and application configuration. Record any specific conflict, its authority, affected classes and review date. The published schedule applies to legacy records from their original event dates. The owner may amend policy following legal review. Product-specific guidance, configurations and an earlier delivery or launch exception cannot reduce a published protection. [Corporate Data Retention Policy v1.0.1, effective November 2, 2026](https://intentsolutions.io/data-retention/)

**Controlling schedule.** Use the corporate schedule by record class, including CRM attachments, project working files, technical logs and diagnostic captures. Its clocks distinguish selection, ordinary membership and executed contracts. R1 runs twelve calendar months from the later substantive selection or final disposition, separately per application. R2 runs ninety days after final invitation or challenge expiry, supersession or effective revocation in the absence of a substantive application. Review open evaluation after ninety inactive days. R3 separates ordinary membership plus twelve months from contractual evidence plus seven calendar years after final termination or expiry. Use attributable relationship records and document later completion, dispute or other specific extensions. Review continuing obligations and active-record necessity annually. Review ordinary assessment material by twelve months after onboarding. Review partial signatures individually. R4 runs from each request's receipt, including duplicates. Acknowledge internally within three business days, against the published five-business-day target. Substantively respond within twenty-eight calendar days or earlier when required. Verification, provider waits and reassignment preserve the original deadline.

**Protective treatments adopted by the owner.**

- A person may submit a request without an account through the published Support mailbox or an existing company contact channel. Record receipt, type, scope, proportionate identity verification, applicable deadlines, responsible human, exceptions, communications, provider work and disposition. Link duplicates and retain each receipt. Process eligible undisputed portions, give attributable reasons and communicate any delay, refusal, recourse or lawful retention.
- A named owner, authorized counsel or specifically authorized legal custodian records the scope, authority, reason, effective date, classes, preservation, review date and release conditions of a legal hold. Restrict affected records, review every ninety days and recalculate eligibility on attributable release. Preserve the clock on the privacy request. A staff pause has its own purpose.
- Keep necessary incident evidence for twenty-four calendar months after documented resolution. Limit disputed identity and ongoing investigations to affected evidence, with exceptional retention reviewed every ninety days. Restrict shared and third-party material. Separate or redact where feasible, document the reason and next review for retained material, and require attributable subject and message scope.
- Contractual evidence includes the instrument, version, execution, integrity, provider and custody evidence needed for the obligation. Custody-key disposal requires a specific document and subject, an established disposal basis, clearance of all applicable obligations and holds, case-specific authority, inventory of plaintext and all usable primary, mirror and recovery keys, recorded execution and independent verification. Provider copies have their own disposition. Automatic destruction remains disabled.
- Retire purpose-bound historical identity lookup tags within thirty calendar days of satisfying their purpose unless a documented continuing obligation applies. Pseudonymous links remain restricted. Before tag or key retirement verify backup coverage, holds, outstanding provider work and integrity of accountability evidence. Minimize the retained references.
- Retain minimum privacy-request accountability evidence for twenty-four calendar months following final disposition, longer where needed for affected recoverable copies, authorized obligations, holds or applicable law. Classify other journal entries by their own purposes. Keep the independent journal sufficient for authenticated replay. A ninety-day rolling horizon for routine operational backups is an internal target pending operational verification. Restrict recovery copies from ordinary use and reconcile suppressed identities, recipients, custody keys and handoffs before reactivation.
- Record provider, case scope, operator, action, request date, acknowledgment, evidence, next review and limitations separately for each actual destination. Distinguish outstanding, requested, in progress, acknowledged, operator-reported complete, independently verified, lawfully retained, failed and unknown. A pending handoff keeps its obligation open.
- Purpose-specific model egress must minimize information. Onboarding collection supplies no authority for training, fine-tuning, reusable evaluation, public demonstrations, marketing or unrelated development. Use synthetic or separately authorized appropriately sanitized evaluation data. Verify provider-specific terms, training, retention, security and deletion controls before making assurances.
- Routine eligibility reporting is read-only. A due date opens a review. Each irreversible operation requires its own scope, applicable authority, hold review, activation and verifiable outcome. Bob may route and track requests within existing authority. Human custodians own consequential privacy decisions.

**A letter that arrives after an erasure (`catalyst-v2-9kg.128`, December 25, 2026).** The signed erasure does not cover it.
A person with the authority for that case decides about each one. It is answered first if it needs an answer, and then
erased or kept. The decision is recorded before anything changes, and a restore carries it out again. No timer and no
matching address decides. A general rule is proposed to the owner and not decided yet: such a letter is answered, and
erased two weeks later if nothing more comes. Until then each letter needs its own decision. Document 026 section 16 says
how it is carried out.

Future privacy changes must demonstrate minimization, subject and third-party scope, record classification, access restrictions, valid authorization, hold enforcement, provider evidence, safe retries, accurate completion, immutable accountability and suppression across restore. Use proportionate behavioral tests. [A12 evidence, publication sources and proposed public amendments](000-aars/102-AA-AACR-remediation-a12-release-readiness-and-corporate-retention.md)

## 5. Who may authorize what

The table records the original phase restrictions. Apply the dated amendments in §4.6 before using a row. POL-05 now permits bounded routine community admission; D-54 qualifies POL-08 and POL-11, and D-10 retains its single historical exception.

**Refreshed 2026-12-10.** On that date the owner directed the integration lead to act as acting CTO and decide queued engineering, design and policy questions, each recorded on its bead with reasoning, and gave a conditional authorization for production release (directive of 2026-12-10, item 3), whose testable condition is in the deploy row below. Rows that named the owner for routine engineering and operations now name the acting CTO. Decisions that need a person with actual executive, legal, security or human authority are class 4 of the four classes in [039 §3](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#3-the-four-classes-and-the-tiers) and [§10](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#10-class-4-and-the-automation-backlog); they are unchanged here. Applicant-facing wording and legally binding acts keep their own owner go. [009 §2.2](009-DR-STND-developer-workflow-and-quality-contract.md#22-recording-consequential-decisions) still reserves production activation and agent powers to the competent owner: every promotion of an activation level, including routine advance, is a reserved owner decision. Meeting the criteria of [039 §12](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#12-promotion-criteria) makes a promotion READY, and the acting CTO records the evidence and reports it to the owner; the acting CTO alone may demote without the owner. Neither `catalyst-bob` nor the model it calls ever produces, approves or applies a promotion.

| Action | Authority | Status |
|---|---|---|
| Approve this contract or a PRD revision | owner, in a merged PR that records the approval | OWNER-DECIDED (`009` section 2) |
| Approve an ADR or an architecture or design decision within the approved scope | acting CTO, recorded on its bead with the reasoning, and in a merged PR where it changes a document. A change to scope, authority or a policy in §6 stays with the owner. | ACTING-CTO-DECIDED (2026-12-10 delegation) |
| Merge code or documents | acting CTO, through the estate merge guard (`safe-merge`, never `--admin`), for a change independently reviewed and green on the exact head. Numbered remediations follow `009` section 2.3 unless a dated owner directive meeting the 009 §2.3 delegation conditions names the initiative. | ACTING-CTO-DECIDED (2026-12-10 delegation; `009` section 5.5) |
| Routine deploy to staging or production, and host configuration (units, drop-ins, monitoring, read-only roles, commissioning) | acting CTO, as a separate act from merge approval, under the owner's conditional authorization of 2026-12-10 (directive item 3). A production release happens only after a consolidated final release decision is recorded on the release epic bead. It names the candidate SHA, the evidence for each mandatory criterion and the rollback. The mandatory criteria are: the commissioning steps for the release (evidence: the step receipts of [141](141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md)), a fresh protected pre-deployment backup with verified access to the recovery material, required checks green on the candidate, an independent review, and no applicant freeze from the deploy (evidence: a dry-run of pending actions against the candidate showing no newly held applicant-facing rows). Journal shipping and a restore drill were criteria here until the owner decision of 2026-12-18 (`032` §4) deferred them to the 2027-01-15 milestone; one deployment may proceed without the drill receipt under that decision. That decision also requires the owner's own go for each production deployment; the acting CTO's release decision prepares it and does not replace it. `009` §2.2 still reserves production activation and agent powers to the owner. | ACTING-CTO-DECIDED within that condition (2026-12-10 delegation; `009` section 2) |
| Promote an activation level (`039` section 12) | owner. Meeting the `039` section 12 criteria makes a promotion READY; the acting CTO, after a reviewer independent of the builder and the deciding session has read the evidence, records it and reports it to the owner as a reserved decision at a milestone (`009` §2.2). The acting CTO may demote an activation level without the owner, and any party may request a demotion. | OWNER-DECIDED (promotion); ACTING-CTO-DECIDED (demotion) |
| Change proxy, DNS, provider account configuration or secrets | owner, as a separate act, except where a dated owner directive names the change | OWNER-DECIDED (`009` section 2) |
| Restore from backup, and response to a leaked or exposed key | class 4: a person with security authority, with a recorded go for each incident. The acting CTO coordinates and prepares; the dated go decides. The isolated restore test every 28 days has the owner's standing approval (§4.6, standing operations) | OWNER-DECIDED (class 4, `039` section 10) |
| Choose the test lane and the local verification for a change | acting CTO or the implementer under the risk-based rules of `009` section 5.3; the hosted full suite remains the merge gate | ACTING-CTO-DECIDED (2026-12-10 delegation) |
| Admit, decline or hold an applicant | Routine community admission under the three approved criteria: the routine policy (§§4.3 and 4.4), or the engineering agent after a complete answer (§4.6, standing operations). Any other admission, and every decline or hold: a person with the qualification grant (POL-05, `039` section 10.1) | Admission and decline: OWNER-DECIDED (2026-10-31, 2026-11-02 and 2026-12-25). Hold: the rule the application enforces; no dated decision names it |
| Approve agreement texts and the agreement inventory | owner with counsel (POL-07) | OWNER-DECIDED (`039` section 10.1) |
| Countersign agreements | Agreements the system issued: automatic under the approved policy (§4.3, POL-08; D-54 as qualified in §4.6). An agreement sent by hand: the owner | OWNER-DECIDED (2026-10-31; sent by hand: 2026-12-04, `catalyst-v2-t1x.12`) |
| Approve mailbox provisioning for an applicant | Automatic release after the required agreements and details (§4.3, POL-11; D-54 as qualified in §4.6). A held message is cleared by a person with the qualification grant | OWNER-DECIDED (2026-10-31 and 2026-12-04) |
| Create or change staff accounts and groups | owner (POL-13) | PROPOSED |
| Pause or resume automation for one application | staff in a group the owner names (POL-13) | PROPOSED |
| MiniMax assessment output | advisory only; never an authorization | OWNER-DECIDED (D-04) |
| Coding agents and hooks | no authority over the live workflow. Amended on December 23, 2026: an agent with a staff account of its own may enter a decision that the owner has approved by typed approval (§4.6, typed approval). Amended on December 25, 2026: with that account it may also record a complete answer, and enter the admission that follows from it, under the owner's standing permission (§4.6, complete answers and standing operations) | OWNER-DECIDED (D-10; 2026-12-23; 2026-12-25) |

## 6. Open policy register

Read the first-slice handling as historical. Sections 4.3–4.6 control subsequent approved scope, including staged reply trust, ordinary community admission, agreement release and remaining legal decisions.

Nothing here is invented. Each entry states the question, who decides, and the earliest milestone it
actually blocks. Where the first slice needs a working value, it uses a labelled PROPOSED default
that the owner can change without code redesign. Tracked by the bead "Obtain owner decisions on the
open product policies listed in the master blueprint" (`catalyst-v2-211.7`), which since 2026-10-23 has scoped
decision children so a task waits only on the policy it needs: POL-10 (`211.7.1`), POL-16 (`211.7.2`), POL-15 and
the coexistence rules (`211.7.3`), POL-07, POL-08 and POL-17 for the internal cohort (`211.7.4`), POL-13 and
POL-14 (`211.7.5`), POL-11 and POL-12 for existing members (`211.7.6`), POL-02 and POL-06 production values
(`211.7.7`), POL-05, POL-03 and POL-18 for the cohort (`211.7.8`), POL-09 custody (`211.7.9`). The recommended
defaults are in `029` section 14. Every policy a live cohort depends on is decided for that cohort or recorded as
not applicable before GATE-PILOT (`002` section 6).

| ID | Open question | Decides | Earliest milestone blocked | First-slice handling |
|---|---|---|---|---|
| POL-01 | Applicant identity key and duplicate policy: is "same applicant" the normalized email address; may a person hold more than one open application; what happens after a decline or withdrawal | owner | GATE-S1 acceptance sign-off (the slice encodes a default) | **DECIDED for the slice (D-25, 2026-10-11)**: the `005` S1.3 defaults are confirmed; terminal-stage duplicates (decline, withdrawal, reopening) stay with POL-12 (P5) |
| POL-02 | Verification link lifetime, resend limits, what an expired link offers | owner | GATE-STAGING | PROPOSED default: lifetime is a setting; no number is approved; tests use a short synthetic value |
| POL-03 | Which evidence is required and how it is collected (and from which sources the system may fetch); the final intake form fields | owner | P3 start (evidence); GATE-PILOT (form fields shown to real applicants) | S1 uses a synthetic placeholder field set (name, email, reason) only. **Synthetic P3 defaults approved (D-34: `018` P3-D-1, P3-D-2, P3-D-3)**; real sources and real form fields stay open |
| POL-04 | Assessment rubric, what the model may see, what it may recommend | owner | P3 start (synthetic); before real candidate-impacting use (production rubric) | **Synthetic P3 defaults approved (D-34: P3-D-4 rubric shape without a numeric score, P3-D-5 staff-approved questions, P3-D-6 data-use boundary)**; the five-criterion rubric in code is synthetic. The production standard (role, criteria, evidence rules, versioning) is proposed in `019` and governed by section 11; **open** |
| POL-05 | Qualification authority: who may admit, decline or hold; whether two people are needed; appeal or reconsideration | owner | P3 decision stage (J-10) | Synthetic P3 recommendations P3-D-9 to P3-D-11 approved with `018` (D-34) for 3B.4; the authority setting stays unset until POL-05 itself is recorded; a P3-D-10 amendment is proposed in `019` section 7 |
| POL-06 | Communications policy: approved templates, reminder cadence and maximum, quiet hours, stop rules for autoresponders, bounces and loops, when staff take over | owner | P2 start | slice sends one verification message only, to a local sink. **DECIDED for synthetic P2 send authority only (D-29, 2026-10-12)**; production wording, cadence, quiet hours, limits and stop thresholds stay open |
| POL-07 | Agreement inventory: the exact approved NDA and User Agreement templates and versions, any other required agreements and their order after the NDA (the NDA-before-User-Agreement rule itself is decided, D-15) | owner with counsel | P4 start | not in slice |
| POL-08 | Signing roles: required participants, signing order, countersigner | owner with counsel | P4 start | not in slice |
| POL-09 | Document custody and its gate: where signed documents are stored, encryption, who may retrieve them, audit, and whether verified custody is required (in addition to verified signing completion) before the next agreement or stage | owner | P4 start | not in slice |
| POL-10 | Retention and deletion for applications, declined and withdrawn records, messages, documents and logs; must cover adopted submission versions together with their adoption records, challenges and audit evidence (D-22) | owner with counsel | GATE-PILOT (no real applicant data before) | synthetic data only; no deletion, retention schedule or retention UI is authorized |
| POL-11 | Provisioning scope: mailbox naming, aliases, any other access granted at activation; who approves | owner | P5 start | not in slice |
| POL-12 | Withdrawal, closure and reopening rules | owner | P5 (J-16); duplicate interaction affects POL-01 | not in slice |
| POL-13 | Staff roles and groups (read-only, operator, decision-maker), MFA package | owner | GATE-STAGING | slice uses one PROPOSED read-only group, local only. **P2 role matrix DECIDED for synthetic operation (D-30, 2026-10-12)**; MFA, network restriction and production access stay open |
| POL-14 | Staff hostname and network access method | owner | GATE-STAGING | not in slice (local only) |
| POL-15 | Legacy data: which live first-generation records move, coexistence period, cutover rules | owner | GATE-CUTOVER | not in slice; separate epic |
| POL-16 | Numerical operating targets for the measures in `002` (`MET-`) | owner | GATE-PILOT | measures defined, no targets |
| POL-17 | Applicant-facing notices (privacy notice, what the applicant is told about automated assessment) | owner with counsel | GATE-PILOT | placeholder synthetic text only |
| POL-18 | Required details: which personal or business details the agreements and provisioning need, when they are collected and who may see them | owner with counsel | P4 start | not in slice |
| POL-19 | Identity disputes: what staff do when a repeat submission, a reply or a signer conflicts with the verified identity, and who resolves it | owner | P2 start (first staff item from an unverified repeat appears in S1 but needs no resolution there) | S1 records the conflict as a staff item only. **DECIDED fail-closed (D-31, 2026-10-12)**: staff exception, no automatic positive effect; decision-maker resolves |

## 7. Phased work graph

`P0` to `P6` and `PL` are **engineering epic identifiers**. Delivery to the owner happens in
**numbered A/B/C handoffs**, one at a time, each released by the owner before it starts:

| Handoff | Content | Ends with |
|---|---|---|
| `<n>A` | specify and decide: checks, comparisons and bead decomposition for phase `P<n>`; no application code | owner decisions recorded |
| `<n>B` | implement: one branch and one PR per task bead; expandable as `<n>B.1`, `<n>B.2`, ... when a real dependency needs more than one step | each PR's required checks green |
| `<n>C` | verify: run the phase's acceptance plan, independent review, the epic after-action report (`009` section 10) | the phase gate |

Mapping so far, without inventing earlier lettered handoffs: P0 is still in review (its exit gate, the
owner's approval, is not met) and has no lettered handoffs; its earlier merged setup work is not
relabelled. The first
lettered handoff is **1A: S1-T1 compatibility and comparison checks only** (`005` S1.6a), followed by the
owner's S1-D decisions; then 1B (S1-T2 to S1-T7) and 1C (S1-T8, GATE-S1). If the owner's own handoff
numbering differs, this table is adjusted to it; no second roadmap is created. A phase starts only when
its predecessor's gate passes and the policies it needs are decided. Later epics stay coarse until then.

| Phase | Epic bead (title) | Bead | Depends on | Exit gate |
|---|---|---|---|---|
| P0 | Develop the master blueprint, PRD, architecture and phased execution plan before any code is written | `catalyst-v2-211` | none | owner approves this contract (bead `catalyst-v2-211.6`) |
| P1 | Build the first working slice: synthetic intake, email verification to a local mail sink, and a read-only staff view | `catalyst-v2-6hl` | contract approval (bead `catalyst-v2-211.6`, on S1-T1); not the open policy beads (corrected 2026-10-10) | GATE-S1 |
| P2 | Run the applicant correspondence loop: outbound policy, inbox correlation, reminders, stop rules and human takeover | `catalyst-v2-7hu` | P1; POL-06, POL-19 (P2 decisions D-27 to D-31 recorded 2026-10-12 for synthetic P2; still open: POL-06 production values, POL-02, POL-10 for messages and POL-13 MFA before any real mail) | GATE-P2 |
| P3 | Collect evidence, run the bounded MiniMax assessment, and record the authorized qualification decision | `catalyst-v2-oc4` | P2; POL-03, POL-04, POL-05 | GATE-P3 |
| P4 | Issue and verify the NDA, User Agreement and other required agreements through Documenso with protected custody | `catalyst-v2-hdg` | P3; POL-07, POL-08, POL-09, POL-18; POL-10 for the provider's copy; a read-only check of the installed Documenso version before 4B.1 (`021` P4-D-2) | GATE-P4 |
| P5 | Provision the approved mailbox, activate the applicant, and support withdrawal and recovery | `catalyst-v2-tuc` | P4; POL-11, POL-12 | GATE-P5 |
| P6 | Prepare staging, deployment, backup with demonstrated restore, monitoring and the reversible Learn routing cutover | `catalyst-v2-9kg` | P5, PL; POL-10, POL-13, POL-14 | GATE-STAGING (signed off, D-50), GATE-PILOT (the internal launch milestone `9kg.31`), GATE-CUTOVER |
| PL | Plan legacy data compatibility so no live first-generation record is discarded, and coexistence with the live first-generation service | `catalyst-v2-dy7` | P0 | feeds GATE-PILOT (coexistence) and GATE-CUTOVER |

P6 is listed last for dependency, not as one late phase: staging preparation (environments, backups,
monitoring) can be decomposed and started after P1 once the owner authorizes it. Every phase ships
working, tested behaviour; no phase defers all integration to the end.

**First-slice tasks (P1), in order:**

| Key | Bead | Title | Depends on |
|---|---|---|---|
| S1-T1 | `catalyst-v2-6hl.1` | Select and verify the Django, Python, PostgreSQL, driver and job-runner versions for the first slice | owner approval (`catalyst-v2-211.6`) |
| S1-D | `catalyst-v2-6hl.9` | Obtain the owner's decisions on ADR-03, ADR-14, ADR-17 and ADR-18 before the first migration | S1-T1 (decided 2026-10-10: D-16 to D-19) |
| S1-T2 | `catalyst-v2-6hl.2` | Create the Django project skeleton with PostgreSQL-only settings, provider guards and the CI runtime lane | S1-D |
| S1-T3 | `catalyst-v2-6hl.3` | Model the application, submission versions, history events and pending actions with their constraints | S1-T2 |
| S1-T4 | `catalyst-v2-6hl.4` | Accept the public access-request form with validation, duplicate handling and one atomic commit | S1-T3 |
| S1-T5 | `catalyst-v2-6hl.5` | Run the durable worker that sends the verification message to the local mail sink and recovers after interruption | S1-T4 |
| S1-T6 | `catalyst-v2-6hl.6` | Confirm contact control once through an explicit, expiring, single-use confirmation | S1-T5 |
| S1-T7 | `catalyst-v2-6hl.7` | Give authorized staff a read-only view of applications and their history, and refuse everyone else | S1-T4 |
| S1-T8 | `catalyst-v2-6hl.8` | Prove the first slice against its acceptance plan and record the evidence | S1-T6, S1-T7 |

**Correspondence loop tasks (P2), specified in handoff 2A (`016`).** Handoff 2A is the P2 specification and
the owner's P2 decision brief (`016` section 8); 2B is the four implementation tasks, one PR each, and 2C
is the GATE-P2 verification. The owner approved `016` 0.3.2 and recorded D-27 to D-32 on 2026-10-12,
which unblock 2B.1 (`016` 8.1). The owner released 2B.1 on 2026-10-12 and 2B.2 to 2B.4 and 2C on
2026-10-13; the items in `016` 8.2 not covered by D-27 to D-31 use the synthetic defaults recorded in `016`
section 10, and GATE-P2 sign-off stays the owner's. The 2026-10-13 release was an autonomous build (source quoted in
`016`'s status note); the owner's closeout direction of the same day limits it to P2, so it does not extend to
P3, a release or a deployment (`016` 10.12).

| Key | Bead | Title | Depends on |
|---|---|---|---|
| 2A | `catalyst-v2-7hu.1` | Specify the P2 correspondence design and prepare the owner's P2 decisions | GATE-S1 (D-26) |
| 2B.1 | `catalyst-v2-7hu.2` | Build the outbound communication foundations: versioned templates, a generalized send handler, the uncertain status and SMTP-fake reconciliation | 2A; the owner decisions in `016` section 8.1 (ADR-15 generalization, A-11, A-4, A-1, A-2, A-3, A-7, the POL-13 role matrix, POL-06 send authority) |
| 2B.2 | `catalyst-v2-7hu.3` | Collect inbound mail from the local IMAP test server and correlate it durably with outbound messages | 2B.1; `016` 8.2 (A-9, A-10, trust table, POL-19 default part, A-6) |
| 2B.3 | `catalyst-v2-7hu.4` | Process replies deterministically and route judgment to staff confirmation or a held interpretation action | 2B.2; POL-19 resolution part; the autoresponder rule |
| 2B.4 | `catalyst-v2-7hu.5` | Run reminders and controlled staff intervention: suppression, stop rules, pause and resume, staff messages and exception resolution | 2B.3; POL-06 cadence (synthetic settings); A-5, A-8 |
| 2C | `catalyst-v2-7hu.6` | Verify the correspondence loop: the GATE-P2 acceptance run, independent QA and the after-action report (health and reconciliation behaviour is built in 2B.1 to 2B.4) | 2B.1 to 2B.4 |

**Evidence and assessment tasks (P3), specified in handoff 3A (`018`, approved 0.2.1, D-34).** The owner asked for 3A
after GATE-P2 (D-33). 3A is the specification and the owner's P3 decision brief (`018` section 8, proposals `P3-D-1` to `P3-D-16`). The
owner approved `018` 0.2.1 and released 3B.1 on 2026-10-14 (D-34), then 3B.2 the same day ("release 3B.2");
3B.3 and 3B.4 each need their own release; 3C is the GATE-P3 verification. Live model use and
real fetching are not authorized by any of these. 3B.1 merged as `d564bfa` (PR #30) and 3B.2 as `8086508`
(PR #32); the owner released 3B.3 on 2026-10-16 ("release 3B.3") and 3B.4 on 2026-10-17 ("release 3B.4"), merged as `2bb3281` (PR #34) and `25603b0` (PR #35); 3C was
released the same day ("release 3C"); GATE-P3 was signed off on 2026-10-17 (D-36; after-action report `020`). Selection-quality work (section 11) attaches to 3B.3, 3B.4, 3C and 3E without changing their release or
gate.

| Key | Bead | Title | Depends on |
|---|---|---|---|
| 3A | `catalyst-v2-oc4.1` | Specify the P3 evidence collection and bounded MiniMax assessment, and prepare the owner's P3 decisions | GATE-P2 (D-33) |
| 3B.1 | `catalyst-v2-oc4.2` | Collect versioned applicant claims and deterministic, fixture-backed evidence observations that staff can see, without any model call | 3A approval; `018` P3-D-1, P3-D-2, P3-D-12, P3-D-14 |
| 3B.2 | `catalyst-v2-oc4.3` | Run the bounded assessment over a frozen snapshot with PydanticAI test models, budgets, invocation records and failure routing to staff | 3B.1; P3-D-4, P3-D-6, P3-D-7, P3-D-8 |
| 3B.3 | `catalyst-v2-oc4.4` | Run the clarification loop: model-proposed questions through P2 approval, staff question authoring, coalesced reply interpretation, reassessment | 3B.2; P3-D-5, P3-D-6 |
| 3B.4 | `catalyst-v2-oc4.5` | Record the authorized qualification decision with its exact inputs and hand admitted applicants to P4 as held work | 3B.2; P3-D-9, P3-D-10, P3-D-11, P3-D-16 |
| 3C | `catalyst-v2-oc4.6` | Verify P3: the GATE-P3 acceptance run, one independent QA review and the after-action report | 3B.1 to 3B.4 |
| 3E | `catalyst-v2-oc4.7` | Evaluate MiniMax compatibility and quality on synthetic applications under a stated budget, once separately authorized (not part of GATE-P3) | owner authorization, API entitlement, provider review, P3-D-6; the evaluation set `catalyst-v2-f1u.3`; the live-call protections `catalyst-v2-oc4.9` |
| (3B.2 follow-up) | `catalyst-v2-oc4.8` | Decide what clears a capped assessment snapshot and give staff that path without a shell | owner decision; not a GATE-P3 blocker unless the owner says so |
| (3B.2 follow-up) | `catalyst-v2-oc4.9` | Build the live-call protections before any live model call | before any live call, including 3E |

**Agreement tasks (P4), specified in handoff 4A (`021`, approved 0.2.0, D-37).** The owner released 4A on 2026-10-17 ("release
4A") after GATE-P3 (D-36). 4A is the specification and the owner's P4 decision brief (`021` section 11, proposals
`P4-D-1` to `P4-D-20`); 4B.1 to 4B.3 each need their own release; 4C is the GATE-P4 verification. No real Documenso
use is authorized by any of these. The read-only version check was done and 4B.1 released on 2026-10-17 (D-38).

| Key | Bead | Title | Depends on |
|---|---|---|---|
| 4A | `catalyst-v2-hdg.1` | Specify the P4 agreements lifecycle on Documenso and prepare the owner's P4 decisions | GATE-P3 (D-36) |
| 4B.1 | `catalyst-v2-hdg.2` | Create and distribute agreement envelopes against a local fake Documenso without ever creating two | 4A approval; P4-D-1 to P4-D-4, P4-D-8, P4-D-13; the read-only version check |
| 4B.2 | `catalyst-v2-hdg.3` | Verify signing completion by a fresh read, enforce NDA before User Agreement, and handle webhooks as hints | 4B.1; P4-D-5, P4-D-9, P4-D-10 |
| 4B.3 | `catalyst-v2-hdg.4` | Keep signed documents in audited custody, collect required details, and hand completed applicants to P5 | 4B.2; P4-D-6, P4-D-7, P4-D-11 |
| 4C | `catalyst-v2-hdg.5` | Verify P4: the GATE-P4 acceptance run, one independent QA review and the after-action report | 4B.1 to 4B.3 |

**Candidate selection-quality tasks (section 11, approved D-35).** Epic `catalyst-v2-f1u`, "Improve candidate selection
through a versioned standard, a small evaluation and operational feedback". It does not block GATE-P3.

| Bead | Title | Depends on | Earliest gate |
|---|---|---|---|
| `catalyst-v2-f1u.1` | Specify the candidate selection-quality contract and amend the blueprint, PRD, P3 specification and status | none | owner review of `019` |
| `catalyst-v2-f1u.2` | Complete the supervised-delivery role profile and behavioural criteria with a domain expert as draft selection policy SP-L2-1 | `f1u.1` | before real use |
| `catalyst-v2-f1u.3` | Write the versioned synthetic evaluation set with separate development and held-out cases | `f1u.2` | 3E |
| `catalyst-v2-f1u.4` | Approve a private location with access and retention rules for real evaluation material | `catalyst-v2-211.7` (the policy-decisions bead, where POL-10 is tracked; the coarse coupling is intentional until POL-10 has its own bead) | before any real case review |
| `catalyst-v2-f1u.5` | Define candidate notices, alternative evidence routes, the correction path and reviewer preparation | `f1u.2` | GATE-PILOT |
| `catalyst-v2-f1u.6` | Approve and activate the first selection policy SP-L2-1 on its evaluation evidence | `f1u.2`, `f1u.3`, `f1u.4`, `f1u.5`, `catalyst-v2-oc4.7` (and through it `oc4.9`), `catalyst-v2-9kg.1` to `.3` | before real use |
| `catalyst-v2-f1u.7` | Build the selection-quality scorecard and the one-page owner report from existing records | `f1u.6` | pilot (P6) |
| `catalyst-v2-f1u.8` | Validate selection against delivery outcomes after the pilot | `f1u.7` | after pilot |

**Gate boundaries for one internal production launch (recorded 2026-10-23, handoff PL-A, `029`; no gate definition
is weakened):**

- **GATE-STAGING** concerns the accepted synthetic, dev-box scope and its disclosed limits (D-50). It authorizes no
  host, provider, data or routing change.
- **GATE-PILOT** is the readiness and authorization boundary for the first live internal cohort: the owner's
  go/no-go on the completed package (`029` section 11), after the policies it names are decided, retention and
  erasure are enforced, a restore from the production archive is demonstrated with erasure replay and effect
  reconciliation, and the approved provider canaries pass in isolation. Its sign-off is recorded under its own
  decision id with its exact scope; it enables only the capabilities the launch manifest names.
- **GATE-CUTOVER** applies whenever live routing or execution ownership of a first-generation case changes,
  including at the internal launch if that launch performs such a switch. A dark deployment on the target is an
  explicitly authorized preflight step of the launch, never a second operating pilot service.
- **Wider enrollment** (public intake on v2, more recipients, higher budgets, model data use, further access
  products) needs a later scope decision and the additional evidence that applies; it is not a second deployment
  architecture.

**Internal launch and PL tasks (handoff PL-A, `029` section 13; created 2026-10-23).** The planning handoff is
`dy7.1`; the milestone is `9kg.31`. Every host, provider, data and launch task is executable only under its own
authorization; an authority label is not permission.

| Bead | Title (short) | Depends on | Earliest boundary |
|---|---|---|---|
| `catalyst-v2-dy7.1` | Compare the live first-generation workflow, the approved journey and v2, and plan the internal launch | GATE-STAGING (D-50) | — |
| `catalyst-v2-dy7.2` | Record ownership of every live first-generation case, mailbox poller, envelope, webhook target and timer; the cross-system guards | `9kg.42` (the live facts), `dy7.4` (the legacy evidence packet) | the launch manifest |
| `catalyst-v2-dy7.3` | Rehearse routing, the error-log filter, socket ownership, reconciliation and rollback against the live baseline (awaits a go) | `9kg.42`, `9kg.28`, `dy7.2`, `211.7.3` | any routing change; the Documenso canary; the go/no-go; the deployment |
| `catalyst-v2-9kg.42` | The read-only production-host preflight (awaits a go) | the owner's go | host preparation |
| `catalyst-v2-9kg.28` | Host preparation: secrets, database access, backups with receipts, timers, the force-command (awaits a go) | `9kg.42`, `9kg.35`, `211.7.3`, `211.7.5` | the dark deploy |
| `catalyst-v2-9kg.32`, `9kg.25`, `9kg.33`, `9kg.34` | The erasure path; erasure replay; effect reconciliation after restore; custody encryption | none since D-51 (the council's provisional adoption, `030`; not yet ratified by the owner): built and merged with every value undecided (all four closed by 2026-10-26); POL-10 (`211.7.1`) and POL-09 (`211.7.9`) now gate their real use, not their build | release preparation (the drilled digest must carry them); real-data storage; the launch |
| `catalyst-v2-9kg.35`, `9kg.36` | The `main` ruleset, the release environment, the merge-guard registration; the image scan in the required contract | the owner (GitHub-admin) | any deploy credential |
| `catalyst-v2-9kg.37` to `9kg.40` | Receipt and pre-deploy-backup gates; the N+1 revert drill; egress deny of production hosts; the personal-data scan | — | release preparation; enabling fetching |
| `catalyst-v2-9kg.43`, `9kg.29`, `9kg.30`, `9kg.44`, `9kg.47`, `9kg.49`, `9kg.50`, `9kg.51` | Invitation mode; rate limits; the permission command; the evidence register; the agreements screens for the shell-only states; the live Sent reader and mail allow-list; the on-hold exit and verification resend; the aged-waits bounds | — | release preparation |
| `catalyst-v2-9kg.41` | The screen and exceptional-state walkthrough | `9kg.47`, `9kg.50`, `9kg.51` | the go/no-go package |
| `catalyst-v2-9kg.48` | Align the package version with `version.txt`; hash-pin the docs job's one unpinned dependency | — | none (not a launch blocker) |
| `catalyst-v2-oc4.11`, `oc4.12` | The decline notice; the human-only assessment path | `211.7.4` (template); `oc4.12` builds on `oc4.8`'s recommended default without waiting for it | release preparation |
| `catalyst-v2-211.7.1` to `211.7.9` | The scoped policy decisions, each a blocker of the go/no-go | the owner (and counsel) | see `029` section 14 |
| `catalyst-v2-9kg.31` | The internal launch milestone (GATE-PILOT) | none of its own; its go/no-go child waits on `dy7.2` and the policy decisions | — |
| `catalyst-v2-dy7.4` | The approval-gated legacy evidence packet for the coexistence unknowns (awaits a go) | the owner's go | `dy7.2` |
| `catalyst-v2-9kg.31.1` to `.3` | The mail, Documenso and MXroute canaries, run from the dark-deployed stack (await a go) | `9kg.31.5` and, respectively, `211.7.3`, `dy7.2` and `9kg.49`; `211.7.4`, `211.7.9`, `dy7.2`, `dy7.3`, `9kg.69` and `9kg.70`; `211.7.6` | enabling each capability |
| `catalyst-v2-9kg.31.4` to `.10` | Release preparation; the dark deploy; the go/no-go; the deployment; verification and observation; the defect queue; the wider-enrollment decision | in that order, with the beads above | the launch; wider enrollment |

## 8. Definition of success

The product is proved by the gates in `002` section 6, not by this document. In short: every
mandatory requirement has an acceptance test, every test result is recorded as PASS, FAIL, SKIPPED,
NOT RUN or BLOCKED with its evidence, and each gate names who approves it. A planned test is not a
passing test, a written agent definition is not a verified runtime, a saved document is not an
executed agreement, a sent email is not proof of delivery, a backup is not proof of restore, and an
LLM recommendation is not an authorized decision.

## 9. Review record

Both reviews ran on 2026-10-09 with the read-only specialists. Summaries (local paths removed) are
posted as comments on the pull request; the findings and where each landed are listed here.

**`catalyst-django-architect`** reviewed the working tree before the first commit. Verdict: accept with
fixes. All findings adopted:

| Finding | Landed in |
|---|---|
| B1 lease without fencing, clock source or poison rule | `005` S1.4 ledger rules 1-8; `003` ADR-03, ADR-15, error handling; TEST-S1-17, TEST-S1-18 |
| B2 `workflow` foreign key to `applications` creates a dependency cycle | `005` S1.4 subject-generic `PendingAction` and `AutomationPause`; `003` component table and layer rule; `004` J-09; TEST-S1-20 |
| B3 no custom user model decision | `003` ADR-18; `005` S1.4, S1.9; bead S1-D |
| S1 challenge "active" predicate cannot encode expiry | `005` S1.2, S1.4; `004` J-02 |
| S2 race handling: named constraint only, version counter, lock order, email key, no reference on the received page | `005` S1.2 to S1.4; `004` J-03 |
| S3 repeat submission could write into a verified dossier | `005` S1.2, S1.3; `004` J-02; POL-01, POL-19 |
| S4 race and crash tests could pass without exercising the race | `005` S1.7 preamble, TEST-S1-04, TEST-S1-07 |
| S5 token: one expiry authority, random id, dedicated key, logging, headers, CSRF cookie, base URL | `003` ADR-16; `005` S1.2, S1.5; TEST-S1-06, 08, 09, 16 |
| S6 system checks do not run under web servers | `005` S1.5; TEST-S1-13 |
| S7 admin permissions cannot enforce append-only | `003` ADR-14; TEST-S1-21 |
| S8 oversized requests are a 400, not a form error | `005` S1.5; TEST-S1-02 |
| 13 missing test cases | TEST-S1-03, 04, 09, 10, 12, 16 extended; TEST-S1-17 to 20 added |

**`catalyst-independent-qa`** reviewed commit `f6d18b2` (the first commit of this branch). Verdict: accept
with fixes. Disposition:

| # | Finding | Landed in |
|---|---|---|
| 1 | OWNER-DECIDED rows cited an unfiled chat instruction | section 4.1 records the direction verbatim; rows cite it |
| 2 | evidence collection and required details had no requirement | `002` REQ-029, REQ-030; POL-18; `004` J-04, J-12 |
| 3 | TEST-S1-15 had two conditional outcomes | split: TEST-S1-15 (completeness) and TEST-S1-21 (enforcement chosen by ADR-14 before S1-T3) |
| 4 | ADR decisions gating S1 had no bead | bead S1-D (section 7) |
| 5 | S1-T7 depended on the wrong task | now depends on S1-T4 |
| 6 | "refusal record" undefined | removed: refused confirmations are logged (redacted), not written to history |
| 7 | no database-failure case for confirmation | TEST-S1-05 extended |
| 8 | open-stage set and count wrong | `004` section 2 lists the open set |
| 9 | J-02 terminal branch not reachable in S1 | marked "from P5" in `004` J-02 |
| 10 | identity disputes missing | POL-19; `004` J-02 |
| 11 | thin template fields in J-09, J-10, J-12, J-15; envelope expiry | filled in `004` |
| 12 | NDA-first stated as fact | hedged in section 3 and `004` J-11 |
| 13 | verification labels overstated | scoped in `006`, `008` section 5.1, `003` ADR-17, `005` S1.6 |
| 14 | review record unsupported | this section |
| 15 | S1 form fields under a later milestone | POL-03 |
| 16 | README promised Twenty | README corrected |
| notes | later planned tests missing from the matrix | `002` section 7 |

The reviewer also noted that the live route table merged in PR #5 published operational detail; the
owner later directed its removal (amendment item 5 below). **Re-review** of the fixes at commit `9cdce56` by the same reviewer: accept with fixes, nothing blocking.
Findings 1 to 13 and 15 to 16 resolved. Finding 14 was partially resolved: the full reports are
summarized on the pull request, not filed in the repository. A label residual on finding 13 and five
new small problems were fixed in the third commit, and the reviewer then checked those edits (pull
request comment):

| New problem | Landed in |
|---|---|
| POL-18 and POL-19 missing from phase dependencies and GATE-PILOT | section 7 (P2, P4); `002` section 6 |
| J-12 cited POL-07 for required details | `004` J-12 now cites POL-18 |
| this section claimed a re-review before it ran | this paragraph |
| J-02 terminal-stage rule had no test | `004` J-02 and `002` REQ-018 name planned TEST-P5-06 |
| version not bumped; README stated the agreement order as fact | header; README |
| `006` labelled the parent-permission point VERIFIED | `006` relabelled |

**Owner-directed amendment (2026-10-09)** to the reviewed head `d0c632a`:

| # | Item | Disposition |
|---|---|---|
| 1 | NDA gate | restored as D-15 and REQ-031; `004` J-11 and J-12; planned TEST-P4-06. This reverses the QA disposition of finding 12 above, which had wrongly made the order open; only the inventory details stay open (POL-07) |
| 2 | Replies and question status | `004` J-07 rewritten (persist and correlate, then process); J-08 reminder suppression; J-09 staff messages while paused; REQ-013 and REQ-034; `005` S1.4 rule 8; planned TEST-P2-08 to TEST-P2-11 |
| 3 | Signing versus custody | `004` "Agreement facts", J-11 to J-14; REQ-011 and REQ-032; `003` ADR-05 and trust boundary (webhook authentication per installed version); planned TEST-P4-07 and TEST-P4-08 |
| 4 | Submission versions and verification | `004` J-03 and J-05; REQ-007 and REQ-033; `005` S1.2, S1.4 (`VersionAdoption`); TEST-S1-08 extended, TEST-S1-22 added; planned TEST-P3-08 |
| 5 | Public route detail | `003` "Current routing" reduced to a summary; the authoritative baseline stays in the live proxy configuration and private operations records; Git history not rewritten |
| 6 | Delivery handoffs | section 7 maps P-phases to numbered A/B/C handoffs; the next handoff at the time of the amendment was 1A (since delivered: `012`) |
| 7 | Decisions before implementation | `003` ADR-03, ADR-14, ADR-17 and ADR-18 marked PENDING OWNER DECISION; `005` S1.6a defines what S1-T1 returns; beads S1-T1 and S1-D updated |

Independent review of the amended clauses (fresh `catalyst-independent-qa` invocation, commit `a264b97`):
**accept with fixes**, nothing blocking. Items 1, 2, 3 and 7 satisfied; 4, 5 and 6 partial. The six
should-fix findings were applied in the next commit: the pause exemption for staff-class kinds in ledger
rule 1; resume reschedules instead of dropping reminders (`004` J-09); `PendingAction` gains an input
reference; S1 staff items are defined as `needs_staff_attention` events, raised at confirmation for newer
unverified versions, with a refusal case for a foreign or unknown version (TEST-S1-09); stale route-table
references removed from `003`, this section and `009` P5; the P0 handoff sentence and the section 2 label
corrected. Notes applied: hedged webhook wording in `003`, D-15 in section 4.1's heading, S1-D blocking
S1-T2 stated consistently, the `workflow` row described as the ADR-03 mechanism, "ordinary code" in
`005` S1.4. The reviewer's check of those edits is recorded on the pull request.

## 10. Approval record

**Owner approval, 2026-10-09**, of PR #7 at revision `e8a7a4c6ae39062f9b3bdbebbffb2dce5072be60`,
recorded verbatim:

> "I approve the amended build contract and first-slice scope represented by PR #7 at
> e8a7a4c6ae39062f9b3bdbebbffb2dce5072be60. This approves the project direction, the amended
> requirements, and the bounded synthetic first-slice scope. It does NOT approve the four pending ADRs,
> the 19 unresolved policies, application implementation, provider writes, deployment, or a release."

| In scope of the approval | Not approved by it |
|---|---|
| D-01 to D-15 and the project direction (section 4) | ADR-03, ADR-14, ADR-17, ADR-18 (pending; bead S1-D) |
| the amended requirements REQ-001 to REQ-034 (`002`) | POL-01 to POL-19 (open at their milestone gates, section 6) |
| the bounded synthetic first slice S1 and its acceptance plan (`005` S1) | any application code, migration or 1B work |
| the phase and A/B/C handoff structure (section 7), starting handoff 1A only | provider writes, deployment, staging, release |

Approving the contract does not turn planned tests into run tests: all 22 `TEST-S1-` cases remain
NOT RUN. Items labelled PROPOSED in other sections remain proposals unless they are listed in the left
column. Changes after `e8a7a4c` and before the merge: this approval record, the markdownlint version
pin correction (`009` section 5.1, `CLAUDE.md`, `008` section 4.1) and the residual-risk note below; no
requirement or scope changed.

**Residual risk recorded by owner instruction:** non-secret routing descriptions removed from `003` in the
amendment remain available in this public repository's Git history. History is not rewritten. This is
not acceptance of credentials, live tokens, applicant data or confidential agreement content; any such
material found would be reported as a separate exposure.

**ADR decisions, 2026-10-10:** ADR-03, ADR-14, ADR-17 and ADR-18 were decided by the owner against the
`012` evidence (D-16 to D-19, section 4.1). The same instruction authorized handoff **1B.1 only**, to start after PR #8 merges (S1-T2:
skeleton, PostgreSQL-only configuration, provider guards, reproducible environment, minimal CI runtime
lane). The 19 policies, provider writes, deployment and release remain unapproved; all 22 `TEST-S1-`
cases remain NOT RUN until their tasks run them.

## 11. Candidate selection quality

**Status: APPROVED 2026-10-14 (D-35)** for the governing contract; it authorizes no code, release, live use, real
data or policy activation (section 4.1). Items still open are listed in D-35. Methods, criteria, the evaluation protocol and the scorecard live in `019`; this
section holds only authority, lifecycle and phase mapping.

**Purpose.** The standard by which people are selected must improve through evidence, controlled revisions and
operational feedback, never through ad hoc prompt changes. A model's reading is advice to a human (D-04); this
section governs the standard that both the human and the model apply.

**What is approved today and what is not:**

| Item | Status |
|---|---|
| Advisory model, human decision, no numeric score, staff-approved questions, no decision without an assessment | APPROVED DIRECTION for synthetic P3 (D-04, D-34: P3-D-4, P3-D-5, P3-D-10) |
| The five-criterion rubric and prompt pack in code | IMPLEMENTED (3B.2), synthetic only; not a production standard |
| The role being selected for, the criteria and evidence rules for real candidates, the selection-policy record, the evaluation process, the scorecard, the review cadence | APPROVED as the governing contract (D-35, `019` sections 3 to 12); the role profile itself and `SP-L2-1` are drafts until completed and activated |
| Whether any assessment predicts delivery quality | UNRESOLVED until after a pilot |

**Ownership.** The owner approves every selection policy version and its activation. A named
operational delegate role prepares reviews and carries out suspensions and rollbacks under a standing authorization
the owner records in advance in section 4, naming the triggers it covers (`019` section 10). Coding agents and hooks have no authority over the standard or the live workflow
(D-10).

**Lifecycle of a selection policy.** A selection policy (`SP-<role>-<n>`, `019` section 6) is drafted,
evaluated against the current version (`019` section 8), reviewed, approved by the owner, and then **activated by
a separate recorded owner act with an effective date** (a decision row in section 4); merging a document or code change never activates it. It
can be suspended (model advice off; human-only review under the amended P3-D-10, D-35; never automatic rejection) or rolled back. Historical
assessments and decisions keep the versions they used; nothing is silently rescored.

**Change authority.** A material change (`019` section 6: role, criteria, evidence rules, exercises,
decision authority, model or provider, prompt pack or rubric, evidence source or derivation, notices) needs a
stated reason, affected uses, an evaluation comparison, a reviewer, owner approval, an effective date and a
rollback procedure. Non-material changes (wording that `019`'s change rules exclude) follow the ordinary PR path.

**Phase mapping (no new P-phase).** Each addition sits at its earliest milestone; synthetic P3 is never
blocked on real-world outcome data, and production policy is never inferred from synthetic defaults:

| Milestone | Selection-quality addition | Proves |
|---|---|---|
| 3B.3 | clarification tied to evidence gaps, alternative evidence routes, candidate-safe questions, staff usability | software behaviour |
| 3B.4 | the decision records per-criterion rationale, the snapshot digest and the policy identifier; human-only assessment under the amended P3-D-10 (D-35) | software behaviour |
| 3C (GATE-P3) | software, permissions, provenance and workflow | not selection quality |
| 3E | synthetic evaluation against human-reviewed examples and a non-model baseline | evidence, not predictive validity |
| Before real candidate-impacting use | approved role profile and `SP-L2-1`, data-use boundary, notices and alternatives (POL-17), reviewer preparation, legal review where counsel names it, live-call protections, correction beads, POL-10 | GATE-PILOT conditions |
| Pilot (P6) | the scorecard and the review cadence | operating records |
| After pilot | outcome validation and reviewed improvements as new policy versions | outcome review |

Task state lives in Beads under the epic "Improve candidate selection through a versioned standard, a small
evaluation and operational feedback", which does not block GATE-P3.

## Development governance amendment (2026-12-04)

The owner requires one authorized initiative through independently reviewed merge, recorded acceptance,
cleanup and main synchronization before the next implementation begins. The governing procedure and
emergency exception terms are in the [workflow contract](009-DR-STND-developer-workflow-and-quality-contract.md#owner-governance-for-sequential-development-2026-12-04).
Deployment, activation and verified applicant outcomes have separate evidence.

Apply [009 §2.1](009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims) to authority, delivery and acceptance claims.

## Numbered remediation approval amendment (effective A05)

Document 009 §2.3 supersedes earlier standing merge authority for numbered initiatives. The owner must authorize the reviewed HEAD after independent pre-merge review.

## Owner decision on duplicate onboarding, December 6, 2026

Before any applicant-facing communication or automated onboarding action, reconcile the same person's complete Flask and Django histories, previous and current verified identities, membership, company mailbox ownership, agreements and prior correspondence. Existing membership or a previously provisioned mailbox excludes fresh onboarding, including a newly submitted or imported case. Shared addresses and name matches require investigation. Independently verify missing history and uncertain effects before releasing work. Retain the original attempts and any provider reconciliation obligation.

Enforce this rule when dispatching, including verification, welcome and credentials, issuing or distributing an agreement and creating or activating a mailbox. A genuinely new applicant can receive the verified initial credential delivery once for the same newly created mailbox. Previously satisfied obligations stay satisfied across providers, queue retries, identity changes, migrations, restoration and staff actions. Every remediation, migration, recovery and deployment test uses synthetic recipients. This directive is owner-approved for implementation. Operational verification of the serving revision and deployment authority are separate.

**Supplement of December 26, 2026.** The owner accepted the completed import as the history of the retired writer.
The imported cases and their records now belong to this system. Being listed in the old system alone does not create
a second claim to the same address. Check the reconciled import and retirement receipt once, and verify the stored
inventory against that evidence. No separate archive address list is needed. For a signer without a case, use the
signing service and the mail host. A missing or disputed record still holds the affected step.

**Implementation evidence.** [Report 185](000-aars/185-AA-AACR-mailbox-and-first-credential-evidence.md) records the mailbox
producer. The case must show its own reservation, creation after a verified absence, a matching provider
read and the exact first delivery where required. The current listing must agree. The separate decision
on that coverage is due before commissioning.

**Supplement of December 23, 2026: two forms from one person (`catalyst-v2-bbl.24`).** The owner decided for one case that two forms
count as one application. The system can now record such a decision. A person who may read the submissions confirms it on the case's
staff item, with a reason. The record names exactly the forms it covers, so a later form holds the case again. It is refused when
anything points to another person or an earlier journey, and nothing records it automatically. The case's own agreement or mailbox is
no such sign. Steps that only this hold had stopped run again once every form is covered, and each one is checked again first.

### Evidence required to release one dispatch

The existing estate reconciliation operator must bind a clearance to the internal case, normalized confirmed identities, specific effect, immutable input, current stage, action and relevant history. Use `workflow.onboarding_guard.obligation_scope` and `workflow.onboarding_receipts.digest`. A retry may use the same obligation only while its observations remain current. After restore, leave the independent evidence mount empty until the restore hold, journal, identity and provider reconciliation have been verified. Applicant forms, model output and queue payloads cannot publish observations.

Each authoritative source supplies its scoped finding, observation and expiry times, and a restricted receipt digest. The source owner must establish scope completeness from the underlying records. An unobserved alias, ambiguous match, unreachable provider or missing record with unknown coverage leaves the obligation unresolved. For first credentials, establish the provider account belongs to this case's newly created, verified reservation. A prior welcome or uncertain credential exchange requires reconciliation. A company mailbox appearing in a provider query alone is insufficient.

On the existing independent reconciliation host, `python -m workflow.onboarding_receipts --scope SCOPE_DIGEST --effect EFFECT --observations SOURCE_EXPORT_DIRECTORY` validates the seven source exports using the project's supported Python. Source directories must be restricted to their authorized publishers. Only successful output may be atomically published as the matching digest-named JSON file on the runtime's read-only reconciliation mount. Limit consumers to the intended service roles, expire stale files and keep the underlying evidence in restricted custody. The runtime rechecks each finding with a maximum freshness interval of fifteen minutes. This command evaluates supplied observations. Operational commissioning must demonstrate source coverage, updater ownership, failure detection and absence of runtime write access before activation.

## Owner decision on model use, December 9, 2026

The owner directed, in session, that the December 6 A12.3 privacy revocation be lifted so that the model can be used to complete onboarding. The direction covers the five purposes that the revocation covered: assessment, reply interpretation, clarification drafting, clarification checking and knowledge-answer checking. They are approved on terms identical to the December 3 approvals, under the reference `owner.2026-12-09.a12-3-revocation-lifted`.

The December 5 revocation of knowledge-answer drafting remains in force until its quality and authority requirements are met. This direction sets aside the AAR 133 precondition of executed account-specific provider terms for these five purposes. It grants no blanket model-use authority. Any change to the terms, a new purpose or another provider needs its own approval. The approvals were recorded by a Claude Code operator session through the owner-only command. [Report 137](000-aars/137-AA-AACR-or03-5-operational-takeover-and-continuation-evidence.md)

## Owner decision on credential delivery by one-time link, December 11, 2026

**Earlier record (December 9, bead `dy7.11.11`).** The owner chose A for onboarding (set-your-own-password redemption is
retired for onboarding; the one-time-password delivery of D-54 is the first-credential path) and B for the member reset
(a set-your-own link whose clearance is bound when it is issued, `dy7.11.3`). The bead recorded it; this section records
it here and amends the delivery half of A.

**Decision (December 11, 2026, owner, plan approved in session; bead `bbl.14`).** Generation is unchanged: the worker sets
a generated password at the mail host and proves it by an IMAP login. Delivery changes: the welcome carries a one-time
expiring link and the password is not emailed. The link's page shows the password once. The member becomes active when the
password is revealed, not when the welcome is sent. A link that is unopened or lost opens a staff item, and a fresh link with
a fresh password is sent by an owner command that Bob may run. This amends D-54's "send the one-time mailbox password in the
welcome" and the delivery half of the December 9 decision A, and follows the owner's standing rule against emailing a
plaintext password and the directive of December 10 (no plaintext passwords or reusable secrets by email). Emailing
the password was rejected by that rule.

**Implementation of the decision (slices 5 and 6; `039` section 5, slices K and N).** The credential mode is the new
immutable `one_time_link`. The owner command is `provisioning_link_reissue`. Bob may run it under his standing reference
for the stale-link item only (an unopened expiry or a series whose password cannot be opened; a reveal whose response was
lost needs the member's request and is the owner command with an approval reference), and it ships off until the acting CTO
enables it after a dry-run census. A series is never reopened automatically.

**Acting CTO decisions (December 13, 2026, under the December 10 delegation; recorded on bead `bbl.14.4`).** Two decisions,
and a confirmation of the owner's:

1. The reveal is EXEMPT from the seven-source receipt. It is retrieval with no provider call, and the receipt gate
   already ran on the worker round that set and sent the credential (`provision_welcome_password`).
2. The web process holds the custody wrapping key, from which a separate derived key seals and opens the password (HKDF).
   Start-up guards refuse the link mode, and the canary list, without a valid key; rotation needs web and worker stopped
   (`027`).

The acting CTO confirmed the owner's decision above (a lost link) to cover a lost reveal too: it is recovered by a fresh link with a fresh password,
never by showing the same password again.

**Unchanged and limits.** The December 6 duplicate-onboarding rule applies as before: the individual and the specific
obligation are rechecked at dispatch, nothing is blindly replayed, and a wait ends HELD, never DONE. This record does not
approve the link welcome wording, a release, a canary, a change of
`CATALYST_PROVISIONING_CREDENTIAL_MODE` or any production action; each is a separate act (`038` section 9 lists the gates).
The owner approved the content of the link welcome wording on 2026-12-17 (bead `bbl.14`; the
wording is kept outside this repository) and the exact version (73) on 2026-12-19. Status: live since December 19, 2026.
Production runs `one_time_link` for every new round (`039` §11), and Bob may run `provisioning_link_reissue` (report 150).

## Member password reset, December 24, 2026

**Decided.** The owner approved building the reset on 2026-12-24 (bead `dy7.11.3`), as the set-your-own link chosen on
December 9. An active member asks on a public page, a link goes to the verified private address, and the member chooses
the password; the worker sets it (`023` section 18, `039` slice O). The release, and every text a member sees, need
separate approval.

**One departure from the choice of December 9.** That choice bound the history clearance to the link when it was issued.
The reset has no such clearance: the onboarding guard exempts it from the history receipt, for active members only,
because the receipt exists to stop a second onboarding and a reset starts none (`023` section 18.3). With the clearance, a
member imported from the first generation could not use the page, and at the latest from the end of the V2-records mode
nobody could, until the external history sources run. The integration lead decided this and the rest of the design as
acting CTO. On December 25, 2026 the owner approved this departure, the wording of the pages and of the email, and the release,
after the departure had been put to him in plain words. The rest of the design remains the integration lead's decision.

**Why.** A member who lost the mailbox password had no way back without a person.

**Rejected.** An operator command (a person for every lost password); triggering it by email (the member who needs it
may have no working mailbox, and mail does not authenticate); giving the web process the mail host key (the split
between web and worker stays).

**Consequence.** Changing a leaver's password only in the mail panel no longer removes access; removing access means
closing or pausing the case, or suspending the mailbox. 35 of 116 members could not use the page on the day it was built, most of
them because they never confirmed a private address, and 33 of 122 on the day of the release (`catalyst-v2-bbl.25.25`).

**Addendum, December 25, 2026: the members who were never asked to confirm an address (`catalyst-v2-bbl.25.25`).** The owner
approved self-service password recovery for them too (section 4.6, decision 2026-12-25-standing-operations). The integration lead
decided how. The link may go to the address on file when the person's own completed User Agreement was signed from that address.
The import kept that fact, and nothing in the application can write it (`023` section 18.1). Built, not released
([report 179](000-aars/179-AA-AACR-a-password-link-without-a-confirmed-address.md)). Rejected:

- **A person checks each of them.** That is what the owner's decision ends.
- **Ask them to confirm the address first.** Whoever opens such a mail controls the address. That does not show that it belongs to the
  member. The signature does.
- **Count the imported addresses as confirmed from now on.** The proof is enough for one link. A confirmed contact would let every
  other mail and check use it, and nobody has decided that.

## Owner decision on a temporary V2-records mode, December 18, 2026

**Decision `owner-2026-12-18-catalyst-temporary-v2-history-mode`.** Until the six external history sources are
commissioned, an eligible V2-native applicant may pass the onboarding guard on V2's own authoritative records instead of
the seven-source receipt. It amends the [December 6 decision](#owner-decision-on-duplicate-onboarding-december-6-2026)
and the acting-CTO decision of December 10 against interim deactivation, within this scope only. The owner accepts the
temporary residual risk of incomplete cross-generation coverage for otherwise eligible V2-native applicants.

**What stays.** Every deterministic protection in the guard runs before the mode is consulted: identity and alias
checks, another application or confirmed address change on the same address, membership and agreements on file, prior
mailbox ownership and provisioning evidence, the new-mailbox and agreement-writer checks, held and blocked scopes, case pauses and the restore hold, and
duplicate suppression at each dispatch site. A V2-native application alone does not
establish that the person never took part before: any agreement on file for the address holds the case, and a
withdrawn or closed case takes no onboarding effect (`onboarding_case_ended`). Staff-approved, content-bound service
replies and invitations pass on their existing local checks, so member service is not interrupted; a service reply to a
withdrawn case is still refused and the restore hold still stops it. Imported cases,
historical member adoption, imported-assessment effects and web password redemption keep the seven-source requirement.

**Residual gap the owner accepted.** First-generation rows that were never attached to a case were imported without
their identity columns, so V2 cannot match an applicant against them. Only the external exporters (`dy7.9.x`) close it.

**Bounds.** The mode is explicit (`CATALYST_ONBOARDING_HISTORY_MODE=v2_records` in the digest-bound parity profile, with
an end date and the decision reference), observable (`catalyst_health` reports it, the release readback records the effective mode, and a lapsed mode reads
`seven_sources`),
reversible (remove it and recreate web and worker; that is also the stop for every V2-native clearance, because the
first guarded release runs with no receipt mount and so has nowhere to place the operator's immediate hold) and time-limited: the code refuses an end date after 2027-03-31 (until
`catalyst-v2-bbl.25.14`: after 2027-01-15), the mode lapses by itself at the end of its date, and nothing extends it. `catalyst_health` pages seven days before the end
and again if the mode has lapsed, so the reversion to the seven-source policy is never silent. Commissioning the sources
(`141`) retires it earlier. It authorizes no production action: the deploy keeps its own owner go.

**Decision `owner-2026-12-23-v2-records-until-march-31`.** On December 23, 2026 the owner decided to move the end date once, to
March 31, 2027, for V2-native applicants. Imported cases keep the full check, and nothing extends the mode further. The code
accepts the date since `catalyst-v2-bbl.25.14`. The decision has been in force since 2026-12-24T03:39Z, after the release of
`52ef73f` and the change of the server's profile ([guarded rollout](../deploy/production/guarded-rollout.md), History mode).
The mode ends on March 31, 2027.

**Supplement `owner-2026-12-18-catalyst-remove-72h-history-wait` (same day).** The 72-hour onboarding-history evidence
wait is no longer the gate to exception handling. An eligible V2-native applicant proceeds as soon as the deterministic
checks pass. Every remaining wait is classified by its cause:

- **A case condition with an owner** (a pause, a hold stage, the restore hold, an open applicant-facing staff item, an
  open hard bounce or a pending address change of the case), when it is the only cause: the row looks again on the
  existing capped backoff and never takes the time-limit hold. It resumes by itself when the condition clears. Internal
  bookkeeping items never count as an owner, and an unowned cause beside an owned one (a blocked or unresolved scope, a
  pending withdrawal, an unprocessed reply or a settled address change) makes the wait transient.
- **A dependency that cannot arrive by itself** (a receipt is required and no receipt directory exists, as in the first
  fail-closed release): the row is held on its first look, and the owned exception opens at once, with the reason and
  the action that resolves it (publishing the history receipt through the `dy7.9` exporters, or an owner decision on the
  case).
- **A transient failure** (the directory exists but the receipt is absent or cannot be read, or an unowned cause
  above): bounded retries on the
  existing backoff. The default limit drops from 72 hours to 6 hours. At the limit the row is held and Bob owns it at
  once; one he cannot release within an hour goes to the owner as an actionable item (was seven days).

Bob's existing release sweep re-evaluates held rows and resumes them through the existing ledger once the cause
resolves. For a V2-native row under the mode, that is the guard's own answer. The owner's release command stays
dry-run first and idempotent. Elapsed time or a missing record never releases an imported case, an identity conflict
or a withdrawn case. The supplement does not change applicant response periods, legal notice periods, agreement
expiry or reminder schedules.
