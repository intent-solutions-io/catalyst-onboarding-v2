# Catalyst Remediation A05 -- Bob Authority, Service-Boundary Enforcement and Case Ownership

Bob's staff grants previously reached human decision services. An imported continuation used a staff
identity and a pending address change could be finalized after its delegated permission ceased to
apply. The candidate separates human staff checks from runtime delegation and checks both the
current permission and the case evidence where the operation commits. Native routine admission
continues to use its separately authorized deterministic policy.

| Identification | Record |
|---|---|
| Original | Restricted A05/044, audit Bead `catalyst-v2-6dt.5`. Supporting originals 074, 075, 081, 084 and 086. Public predecessors 091–094. |
| Authority | Owner directive A05, December 5, 2026 UTC. Implement and verify the bounded correction. Independent ChatGPT review and explicit exact-revision owner permission precede a guarded merge. |
| Bead and base | `catalyst-v2-0dj`, `fix/catalyst-v2-0dj-bob-authority`, starting main `9b1f4bf07f97f38f8524b7518925fcfb39affdab`. |
| Previous acceptance | Owner accepted 094 and #241 with 2,991 tests and 340 groups. Its integrated revision and closed Bead `catalyst-v2-wdh` are recorded in [090](../090-RA-REFF-remediation-register.md). Historical authorization and operating-evidence limitations continue. |
| Candidate and checks | [PR #242](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/242), [candidate commits](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/242/commits), [required checks](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/242/checks). Read the PR head SHA and the associated check revision together. |
| Evidence custody | A05/095 under the remediation Bead, plus the existing A05/044 private packet. GitHub stores the reviewed candidate, public-safe synthetic results and decision trail. |

## Findings and dispositions

| Original finding | Reconciliation and corrective action |
|---|---|
| A · routine admission | The native worker calls a system policy, with independently approved admission criteria and a separate acting level. The committing service now locks the case, obtains the current run, reconstructs the deterministic verdict and fixes the actor itself. Imported cases additionally require current delegated qualification and an admissible reviewed legacy history. |
| B · reserved human decisions | A direct role grant previously satisfied staff decision checks even on Bob. An owner-managed account designation now survives a rename. Staff endpoints and decision services exclude designated runtime principals and the reserved account name. Human qualification also requires the directly held grant. A supplied actor label grants no staff permission. |
| C · imported attribution | The coordinator previously invoked the human rerun service with Bob's account. Worker continuation now verifies the matching leased job and subject, records an agent event with the action and matrix version, and shares the same reviewed-state checks with human continuation. |
| D · identity mutation | Starting a challenge and changing the effective contact address are separately revocable. The final service locks the case and request, checks both confirmations, current verified address, stage, competing holds and expiry. The existing expiry sweep can finish an eligible paired proof after a temporary hold clears. |
| E · B and C | Marker reassessment and approved retry machinery are bounded system operations. Their autonomous action names remain unavailable. Neither mechanism grants Bob discretionary reruns or additional provider calls. |
| F · unowned cases | An unknown next step and a missing or refused recovery capability now produce technical work. The digest distinguishes that work from human decisions. Existing coordinator-origin exceptions retain their immutable history and are interpreted by their existing source key. Genuine legal and identity decisions remain visible. |

## Principal, grant and runner evidence

An applicant proves an applicant action through the established contact, signature or one-time-link
service. Human decisions require an active eligible staff account and the relevant grant. Reserved
qualification and scoped mailbox clearance require the direct qualification grant and configured
authority. Bob's non-login account carries its historical roles, but those roles route through
`accounts/principals.py` for delegated acts. The worker is an executor. Its lease fences one
action and subject. The deterministic system policy supplies its own versioned actor. Commands writing owner-protected grant tables require owner database access. Other maintenance
commands identify the mechanism and any supplied approval reference. The unmatched-mail maintenance command records its command origin.

The additive accounts migration stores the designation and matches the old reserved non-login
identity with its historical owner-grant evidence. Unmatched legacy identities need owner-side
reconciliation before delegation. The application database role cannot assign the marker or grant
roles. An account marker, command label or matching action receipt cannot attest who operated a
process with privileged host access. Historical events remain intact. A06 owns historical runner and
external-effect reconciliation. No standing operator exception follows from this work.

## Action-to-enforcement map

Controlling decisions are 011 §4.6 and 039 §§3–5 for routine community operations, 037 for fully
satisfied replies, the subsequent routine policy decisions in 011 §§4.3–4.6, and 023 §17 for the human mailbox clearance.
093 separates directly verified delegation from historical details whose authority remains unverified.
Every delegated row below requires the source ceiling, absence from
`CATALYST_AGENT_DISABLED_ACTIONS`, and the active designated non-login principal with its current
role. Unknown actions and Tier 3 fail closed. Role removal is read on subsequent checks. A process
setting takes effect when that process loads its new profile. Source availability alone establishes
neither effective configuration nor production activity.

| Action | Tier / slice | Principal, entry, committing boundary and controls | Synthetic evidence |
|---|---|---|---|
| requeue_provider_failure | 0 / C | Bob unavailable. System provider-retry ledger schedules bounded due times and records the attempt. Fencing and pause remain in the worker. | test_provider_retry |
| recover_failed_assessment | 0 / C | Bob unavailable. Assessment service classifies retryable provider outcomes, reserves budget and records failure or escalation at exhaustion. | test_provider_retry |
| reconcile_case | 0 / H | Read-only staff group on designated principal. Scheduled sweep or operator request may enqueue. CoordinateCase requires a case-bound lease, checks pause and daily cap, records classification and outcome. | test_coordinator |
| requeue_missing_assessment | 0 / H | Assessment operator. Coordinator requires an assessing case without active assessment, checks grant, invokes the existing enqueue service and reclassifies. One attempt per case/verdict/day. | test_coordinator |
| reassess_on_new_marker_set | 0 / B | Bob unavailable. System snapshot and marker version establish whether new assessment work exists. Normal model budgets and ledger limits apply. | test_injection_markers |
| reprepare_legacy_review | 0 / D | No automated committing implementation. A stale or absent review yields a technical capability reason. The authorized reviewer uses the existing evidence and note contract. | test_coordinator, test_legacy_review |
| acknowledge_correspondence | 1 / F | No independent acknowledgement sender. Named source capability supplies no general mail grant. Existing reviewed correspondence and guarded answer paths retain their own boundaries. | test_authority, test_agent_correspondence |
| answer_from_knowledge_base | 1 / F | Correspondence group. Trusted linked human mail, read/act levels, approved purposes, daily model and message budgets, checked grounded draft. Recheck before model passes, freezing and fresh SMTP. Provider receipt records delivery separately. | test_agent_correspondence, test_outbound |
| ask_follow_up_question | 1 / F | No independent discretionary sender. Native clarification uses assessment policy, bounded rounds, approved draft/check and its existing send gate. | test_routine_advance |
| send_withdrawal_confirmation | 1 / E | Correspondence group, trusted case-bound intent, verified contact and open case. One link per message. Worker checks current delegation and pause at dispatch. Only the applicant's valid confirmation can complete this route. | test_lifecycle, test_p5_journey |
| resend_verification | 1 / E | Correspondence group. Native, unverified intake with an expired current challenge, no bounce or pause and resend capacity. Case lock covers reissue; agent receipt binds the delivery action without recording a challenge identifier. Fresh delivery checks current delegation. | test_lifecycle |
| close_verification_incomplete | 1 / E | Correspondence group. Native unstarted case, exhausted resends, last link delivered, expired quiet period and no bounce or pause. Closure service rechecks before the journal and state mutation. | test_lifecycle |
| close_inactive | 1 / E | Correspondence group. Recheck lapsed stage, applicable quiet period and protected history under lock. Writes an administrative closure with its reason. | test_lifecycle |
| challenge_new_address | 1 / G | Correspondence group. Matched outbound thread and human sender, existing verified contact, no conflicting identity or late signing stage. At most one pending and two changes per case. A pause can hold the prepared messages before dispatch. | test_address_change |
| resume_interrupted_workflow | 1 / H | No generic resume operation. Recovery uses the applicable specific service. A staff pause needs the existing authorized human resume transaction and database receipt. | test_pause_guard, test_authority |
| proceed_without_claims | 1 / J | Assessment operator. No-claim collection sends the existing dossier to assessment. Coordinator requeues eligible completed collection once under the case lock. No change to admission criteria. | test_claims_and_unmatched |
| file_unmatched_mail | 0 / J | Correspondence group. Collector either attaches a review item on unique correlation or files the digest. Revocation falls back to the existing unmatched review queue. Operator rollup identifies its execution mechanism separately. | test_claims_and_unmatched |
| judge_answer_materiality | 2 / F | Correspondence group and acting level. Partial outcomes require the companion grant, eligible trusted interpretation, unchanged pending questions and the case's routine-policy gate. Bounded round, message and model budgets apply. | test_agent_correspondence |
| confirm_question_outcome | 2 / F | Agent partial confirmation requires both grants. The separately approved system route for fully satisfied answers has its own evidence, gate and actor. Human confirmation requires its staff permission. | test_agent_correspondence, test_processing |
| routine_admit | 2 / D | Direct qualification grant and configured authority for imported delegation. Import continuation additionally requires assessment and coordination grants and a case-bound lease. Final admission rechecks current snapshot, decision, verified contact, protective holds and acting level. Native routine decision records the system policy. | test_legacy_review, test_routine_advance, test_onboarding_outcomes |
| accept_confirmed_address_change | 2 / G | Correspondence group. Final two-sided proof and current case checks under lock; no new system of identity evidence. Released replies still need admissible message authentication and correlation. | test_address_change |
| decline_application | 3 | Human decision service and direct qualification permission, digest and reason. Bob cannot satisfy the human predicate. | test_authority, test_decision |
| change_agreement_terms | 3 | Human legal approval and existing template/version process. No delegated mutation or tool. | test_authority |
| interpret_agreement_terms | 3 | Human legal judgment. Correspondence keyword and grounded-answer checks escalate. | test_agent_correspondence |
| resolve_identity_conflict | 3 | Authorized human identity resolution. Two-sided routine contact proof cannot close a contested identity. | test_processing, test_address_change |
| act_on_fraud_or_security_concern | 3 | Human protective escalation. No agent grant or override; existing setting, case and staff guards continue. | test_authority, test_pause_guard |
| employment_or_contractor_selection | 3 | Outside community participation. No agent entry, activation, effect or grant. | test_authority |
| compensation_or_commercial_commitment | 3 | Reserved business authority. No authorized agent tool. Knowledge answers screen promises. | test_authority, test_agent_correspondence |
| policy_exception | 3 | Authorized human judgment. The scoped clearance in #237 binds one application, message, digest and hold. Other concerns remain effective. | test_countersign_release |
| resolve_material_evidence_conflict | 3 | Authorized human assessment review, current evidence and explicit rationale. No autonomous exception. | test_decision, test_authority |

A test name in the matrix identifies the relevant module. Static lookup coverage for a reserved
action establishes the declared refusal. It does not demonstrate the existence of a human business
process for employment, contracting or legal negotiation.

## Reentry, concurrency and recovery

Case mutations lock the application before checking the current stage, source evidence and pause.
A worker checks its pending action, lease and subject. The coordinator serializes the daily count
and event transaction across cases. Retries and a newly started worker re-read effective grants.
The mail sender inspects outstanding exchanges by message and attempt series before authorizing
a new exchange. Reconciliation examines evidence of an earlier dispatch. It cannot recall a message
or guarantee that a provider stopped an already-dispatched request. A synthetic uncertain send also exposed a mismatch between frozen agent mail and the MIME text part's final newline. New agent answers and address challenges freeze that terminator before hashing. Existing digests and receipts retain their original values; an unmatchable old exchange remains uncertain. Independent grant changes and
network exchanges cannot share one atomic transaction. A check observes committed state as of its
authorization boundary. Credential-bearing mail, agreements and mailbox release keep their own
established contract and idempotency machinery.

Human, applicant and provider waits retain their existing owners. A staff pause holds routine actions.
A missing capability, exhausted technical recovery or missing next action has a technical reason and
a deduplicated item where applicable. The digest reports technical recovery separately. Routine
unmatched delivery and technical evidence gaps never authorize mailbox release. A withdrawal confirmation cancelled before dispatch because of revocation is technical work. A successful authorized replacement resolves only the corresponding earlier known-unsent withdrawal jobs. An unknown or
already-dispatched effect continues through the existing reconciliation mechanism.

## Review, verification and acceptance

The security review identified the staff session boundary, a role-only legacy-identity backfill and a
coordinator entry that could act without its lease or daily cap. Release engineering identified
revocation after enqueue, incomplete proof recovery after pause, model calls after a pause and
verification waits on an undelivered link. The candidate addresses those findings in the existing
worker, grant checks, role migration and behavioral tests. The PR review and check records identify
the final reviewed revision, remaining findings and exact test results.

The independent security, release-engineering and applicant-workflow reviewers examined the changed services and behavioral tests. Their findings led to changes in lease fencing, staff-session refusal, immutable receipt scope and classification of a known-unsent withdrawal link. The reviewers performed source review. The test executor ran the PostgreSQL suite. Owner acceptance remains separate from both.

### Reproduce the checks

Use a clean checkout of the reviewed runtime revision, `1b01fabdb6cfed947b5acc07b5c78452cd202f3d`. The existing `scripts/test.sh` provisions isolated database roles and uses synthetic providers. Four shards exercise the same full manifest. For a focused run of the final admission, ownership and revocation regressions:

```bash
PYTEST_ARGS='--tb=short tests/test_lifecycle.py::test_a05_withdrawal_link_rechecks_delegation_after_queueing tests/test_lifecycle.py::test_a05_historical_unbound_agent_resend_and_later_applicant_reissue tests/test_routine_advance.py::test_bgl12_only_the_policy_module_reads_the_advisory_fields_and_only_live_imports_the_client tests/test_onboarding_outcomes.py::test_native_intake_to_delivered_mailbox' scripts/test.sh
```

The focused run passed all five cases at runtime revision `1b01fab` in 159.55 seconds. Both A02 cases emitted the existing PydanticAI usage deprecation warning. The A02 journey starts with public intake, uses applicant confirmation and provider fakes, and drives the registered workers. Its manual comparison records a case-specific human countersignature. A passing synthetic journey provides no production observation. The historical resend fixture creates an original-format receipt and a later public reissue in service order. Earlier focused runs covered 95 compatibility cases plus a separate historical receipt case; those evolving runs are iteration evidence.

| Acceptance area | Evidence |
|---|---|
| A04 acceptance and new owner gate | Accepted merge and closed Bead above; 009 §2, both agent instructions, PR and AAR instructions, and shared project memory record pre-merge review. |
| Grants, human decisions and separate policy admission | The application checks persisted grants and case eligibility. Tests exercise named staff, a reserved runtime account, separate native admission and imported continuation. [Principal checks](../../accounts/principals.py), [admission](../../assessments/decisions.py), [legacy continuation](../../firstgen/review.py). |
| Case ownership and technical recovery | Worker tests cover two concurrent coordinators, pausing during interpretation, cancelled delivery, protected legal and identity concerns, and successful replacement with unrelated holds retained. [Coordinator](../../assessments/coordinator.py), [withdrawal and closure](../../provisioning/closure.py), [verification](../../correspondence/verification.py). |
| Dispatch, revocation and attribution | Synthetic tests distinguish refusal before dispatch from reconciliation of an uncertain SMTP outcome. Historical runner identity remains unresolved. [Behavioral evidence](../../tests/test_agent_correspondence.py), [address confirmation](../../tests/test_address_change.py), [runtime identity and audit](../../tests/test_authority.py). |
| Source, runtime and publication | The action names in this report match all 30 entries in `config.authority.ACTIONS`; all 17 named test modules exist. The four-shard aggregate checks every selected test phase and acceptance group. GitHub records the candidate head, test merge and required checks. |

### Verified runtime revision

All three project specialists approved runtime commit `1b01fabdb6cfed947b5acc07b5c78452cd202f3d` after the blocking findings were resolved. Applicant-workflow QA also executed the existing policy architecture assertion against the reviewed source. The publication revision is identified by the PR head and its associated checks. This avoids putting a commit's own hash inside its contents.

| Check | Result at the reviewed runtime revision |
|---|---|
| Full synthetic suite | Python 3.14.8 and PostgreSQL 16.15. All 3,009 tests executed exactly once across four shards and all 340 acceptance groups passed. Independent re-aggregation of the four downloaded artifacts reproduced the result. [Hosted CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47476964549), [aggregate job](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47476964549/job/145542126446). |
| Revision binding | GitHub tested PR merge ref `520097d48b88da865d6ca6dfff916d1e0f6a0993`, with starting main and runtime head as its two parents. Its tree and the branch tree both equal `47882889e7a3875c29b9bca30859cd73d3f0b742`. The focused local run stamped the branch commit directly. |
| Security and documentation | Image build and scan passed. Main-only image attestation was skipped for this PR. Ruff, whitespace, Markdown and index checks passed. The evidence-class disclosure scan found zero hits in ten changed Markdown files. Redacted Git history scanning and manual review supplemented the pattern scanner. [Image run](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47476964592). |
| Negative evidence | Earlier hosted revision `9d9f927` failed compatibility and architecture checks. Corrections preserved the existing human receipt schema, real reviewer grants, release and effect registries, applicant holds and policy rationale boundary. Those earlier runs provide no passing evidence for this revision. |

To reproduce the independent aggregate after downloading the four artifacts from the runtime CI run:

```bash
python3 -m scripts.ci_shards shard-results --count 4 --commit 520097d48b88da865d6ca6dfff916d1e0f6a0993 --run-id 47476964549 --attempt 1
```

Architecture retains Django, PostgreSQL, one worker, one ledger and the existing applicant stages.
The schema addition distinguishes the runtime principal independently of an actor label. Release
review must verify the identity migration, grant readiness and effective profile before activation.
A code rollback restores the earlier, weaker boundaries; an already-dispatched provider effect still
requires reconciliation. There was no deployment, activation or production-case verification in A05.

**Disposition.** Candidate for review on the feature branch. Independent pre-merge acceptance and
owner permission for the exact candidate SHA remain outstanding. A05 stays open. The existing
historical attribution, release and production outcome gaps remain with A06 and A12.
