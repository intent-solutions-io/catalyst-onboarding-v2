# Catalyst OR03.7: dispatch coverage and held-effect tracking

## Scope and principals

This report covers bead `catalyst-v2-dy7.11.2` (P0). It makes every effect the onboarding guard can be asked
about explicitly discovered, held or exempt. It also records the Beads work that gives each held effect an
actionable route to resolution, and corrects AAR 137.

| Principal | What it did |
|---|---|
| Owner | Authorized the merge of `01cf986` (#288). Confirmed the two exemptions. Decided password setup (one-time-password delivery for onboarding, issue-bound clearance for member resets). Directed that the injection-marker tiers apply to replies too. Issued the "Bob's controlled operational capabilities" and "PydanticAI framework alignment" directives. |
| Claude Code operator session | Dispositions as acting CTO under the owner's delegation, integration, verification, publication, and every Bead and register record. |
| Builder subagents | The dispatch-coverage candidate and the review fix pass. |
| Review subagents | One panel on the candidate: security and privacy, jobs and correspondence, data, independent QA, and failure modes. Separately: a tracker audit, a capability inventory, a PydanticAI alignment study and an injection-marker design. |

## Correction to AAR 137

AAR 137 listed the held effects that remained after continuation evidence (#284). It understated them. Main as
merged at #284 held these effects with no discovery path, so the guard refused them indefinitely:

- `send_receipt`;
- `start_evidence_collection`, `run_assessment` and `routine_advance`;
- the coordinator's verdict actions;
- staff service correspondence;
- `issue_invitation` and `historical_member_adoption`;
- the withdrawal and address-confirmation messages.

For new applicants this meant a hold before admission, and withdrawal confirmations were held indefinitely. This report
does not describe production state. Release state is governed by document 032.

## What changed

- **Registry.** `workflow/onboarding_sources.py` classifies every guard effect, each with a reason. It holds 21
  discovered, 14 held and 2 exempt effects. The guard refuses an unregistered effect.
- **Discovery.** The cycle discovers the new journey kinds. `workflow/onboarding_journey.py` supplies the
  read-only evidence functions. Retries of internal kinds are attested again while attempts remain. A send kind
  is attested again only while no outbound row exists for that action.
- **Exemptions (owner confirmed).** `withdrawal_confirmation` and `identity_confirmation` skip the seven-source
  receipt. They still honour the immediate hold, the identity and ambiguity checks, and `send_allowed`. A
  withdrawal held for ambiguity opens a staff item.
- **Named suppression.** A staff message to an existing member or a prior mailbox owner is refused as the held
  `member_service_correspondence` effect, not left waiting for evidence. A paused case still accepts the staff
  takeover reply.
- **Address change.** The new-address collision check runs again at dispatch.
- **Observability.** Discovery logs each refusal with a fixed code and reports refused counts by code.
- **Grants.** Migration 0010 grants the source role two columns, `assessmentinvocation.run_id` and
  `outboundmessage.sent_at`. Its reverse revokes exactly those.
- **Closure test.** `tests/test_dispatch_coverage.py` fails on an unclassified guard call site, a stale mapping,
  an effect in zero or two categories, or an empty reason. It recognizes aliased imports, keeps an explicit
  wrapper allowlist and pins the exact exempt set.

## Review panel

No finding was blocking. The High findings were both fixed:

- a retried action could never qualify again;
- a staff reply on a paused case was stranded.

The Medium and Low findings fixed in the same pass were:

- the immediate hold did not cover the exempt effects;
- withdrawals were held silently;
- refusals were not logged;
- the routed member effect was never enforced;
- the derived lists were kept by hand;
- one column grant was missing;
- negative tests and migration tests were missing.

Deferred and recorded on the bead:

- escalating held actions by age;
- collapsing the parallel classification tables;
- the per-row query cost of discovery.

Staff synchronous paths pass no claim to the guard, so their scope can never match a discovered receipt. That
follow-on is `dy7.11.8`.

## Held effects now tracked

Each held effect has an actionable bead. Each bead carries its journey requirement, the reason it is held, the
missing evidence, its authority, its dependencies and measurable acceptance.

| Bead | Covers |
|---|---|
| `dy7.11.4` | reminders |
| `dy7.12.7` | agent answers |
| `dy7.11.5` | lapse and lapse note |
| `dy7.11.6` | decline and hold notice |
| `dy7.11.7` | signing reminder |
| `dy7.11.8` | staff synchronous paths |
| `dy7.11.9` | agreement reissue |
| `dy7.11.10` | staff mailbox approval |
| `dy7.11.12` | retiring the onboarding set-your-own path, and making one-time-password delivery the default |
| `dy7.11.13` | member replies |
| `dy7.11.14` | invitations |
| `dy7.11.15` | historical adoption |
| `dy7.12.8` | imported continuation |
| `dy7.12.1` | legacy review |

The password decision bead, `dy7.11.11`, is closed. None of the held effects is complete. Invitations and
adoption are deferred as owner-run paths.

## Architecture direction recorded

- **Bob's capabilities (`a28`).** An inventory found Bob already holds about half of the journey's capabilities.
  The gaps are beaded:
  - `a28.3`: a delegated staff-item resolver with an allow-list;
  - `a28.4`: failed and uncertain action recovery;
  - `a28.5`: authority-matrix entries with Bob as the actor;
  - `a28.6`: delegated technical retries.
- **PydanticAI (`nyf`).** The pinned version is 2.77.0. The deterministic coordinator stays the executor.
  Catalyst does not adopt toolsets for Bob, deferred tools as authorization, or a durable-execution backend.
  Follow-ups:
  - `nyf.3`: guard tests;
  - `nyf.4`: the decision record;
  - `nyf.5`: an optional proposal agent, gated on measured need;
  - `nyf.6`: a probe of the pinned version.

## Bob's Big Brain residue audit

A deterministic, read-only audit found 81 governed Brain records that mention Catalyst. All are architecture or
operations level, with no email addresses and no phone-like strings. A bare name cannot be detected by pattern,
and no roster cross-check was run, because the applicant roster stays in Catalyst custody. Copies already sent
to model providers by earlier compiles cannot be recalled. The custody exclusions are merged: umbrella #142 and
plugin #110.

## Verification

| Item | Result |
|---|---|
| Candidate lane | PASS: 21 modules, 666 passed. No privilege denials under the source role. |
| Fix pass | PASS: 20 modules, 506 passed, then 79 passed after one test moved. ruff and gitleaks clean. |
| Rebase onto `90d1139` | PASS: no conflicts. The document-reader classifier finds no unclassified reader. Five modules (`test_ci_lane`, `test_acceptance`, `test_select_tests`, `test_dispatch_coverage`, `test_source_role`): 200 passed. |
| Hosted CI | The gate for this candidate. |

## Unfinished

- Merge needs owner authorization of the exact head SHA.
- Deployment and activation need separate authorization.
- The 037 amendment for reply-gate injection tiers belongs to `dy7.12.3`.

## Engineering efficiency

Verification was local and focused. The full suite runs once, on hosted CI. One five-specialist panel ran in
parallel with read-only design work, and the fixes landed in a single pass. The tracker audit reused one bead
and created only the beads that were missing.
