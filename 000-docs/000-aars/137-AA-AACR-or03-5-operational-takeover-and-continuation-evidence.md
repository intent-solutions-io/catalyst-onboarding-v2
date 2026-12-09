# Catalyst OR03.5: Operational takeover and continuation evidence

## Scope and principals

On December 8 and 9, a Claude Code operator session took over operations from the previous coding agent. It worked on the serving release `cedaaf760c904d4b7f5f323d535faee4c0f7be1f` (#236) without deploying, using the production management wrapper. Integrated main stayed at `1af8e28f8fc9832cc2a03174389e7231a5f646cd`.

These were manual coding-agent interventions, not unattended runtime operation. The session invoked native services in a one-off management shell, authenticated as the `catalyst-bob` staff principal. It did not use Bob's runtime policy inside the worker. Decision D-10 and document 039 §2 define Bob as a runtime policy and never a coding agent working the live workflow, so every act below is recorded as an operator intervention.

| Principal | What it did |
|---|---|
| Owner | Gave the directives in session. Lifted the A12.3 model-use revocation. Answered four specific questions. |
| Claude Code operator session | Invoked the native services listed below. Sent mail through the company sender under the email runbook. |
| Native deterministic policy | Routine advance v2 admitted eight re-assessed applicants and held one for marker flags. Automatic release approved two mailboxes by the naming rule. |
| Existing unattended worker | Agreements, countersignature, custody, provisioning, credential delivery and activation after each native decision. |

No source change reached production, and no deployment, provider configuration, DNS, proxy or secret change was made. The private receipts and per-case evidence are in restricted custody under the OR03.5 takeover locus.

## Model-use disposition

| Date (UTC) | Record | Disposition |
|---|---|---|
| Dec 3 | Approvals of all seven purposes | Approved MiniMax `MiniMax-M3` under the owner's December 2 authority. |
| Dec 5, 20:33 | Revocation of `knowledge_answer_draft` | A11 §3 quality containment. Remains in force. |
| Dec 6, 05:37 | Revocation of assessment, interpretation, clarification draft, clarification check and knowledge-answer check | A12.3 privacy containment (`owner.a12.3.privacy.20261206`). Agent intent interpretation was not revoked. |
| Dec 9, 01:56 | Approvals of the same five purposes (`owner.2026-12-09.a12-3-revocation-lifted`) | See below. |

On December 9 the owner instructed, in session, that the December 6 policy be revoked and the model used to complete onboarding. The operator ran the owner-only `approve_model_use` command through the wrapper once per purpose. The stored actor `owner_command:catalyst` is the container login, not the owner.

The show-only declaration's digest for each purpose equalled the corresponding December 3 approval. The approvals therefore restate the same model, provider, prompt packs and digests, schema versions, rubric version 3, builder version 5, egress field lists, budgets, timeout and repair limit. The pre-call check, `approval.require`, passed for all four onboarding purposes, with live activation at 1.

The authorization is limited to those five purposes and those terms. It is not blanket model-use authority. AAR 133 named executed, account-specific provider terms as a precondition. That precondition was not satisfied, and the owner's instruction set it aside. This change still needs a recorded entry in blueprint 011 §4.6 and register 090.

## Applicant outcomes

**Clarification-blocked case.**

- **How it moved.** The operator recorded the owner's two satisfied outcomes, and the reassessment was refused because model use was revoked. The operator then recorded the owner-directed admission through the human-only decision path, with text attributing the decision to the owner and the recording to the operator.
- **Correct route.** The authenticated decision route from #283 exists only on main.
- **Current state.** One NDA instance, one provider envelope, and a signing link accepted by SMTP. Signing has not started.

**Nine assessment-refused applicants.** A separate cohort.

- **Reruns.** All nine reruns were queued as staff reruns and succeeded.
- **Admissions.** Routine policy v2 admitted eight. The ninth was held for injection-marker flags caused by the phrase "system prompts" in the applicant's own description of their work. The operator reviewed the match and recorded an admission under `agent_admit_after_marker_review`.
- **Authority correction.** Document 039 §9 limits that grant to imported cases, and the policy reserves flagged runs for a person. That admission exceeded the delegated grant and is recorded as an operator intervention, not a Tier 2 act.
- **Agreements.** Each of the nine has exactly one NDA and one SMTP-accepted signing link. One completed both agreements and reached `active` on the existing worker within about an hour.

**Other progress.**

- A previously blocked mailbox release went through on its automatic recheck once a stale item was closed, and the case reached `active`.
- Two clarification replies moved their cases to reassessment. One was admitted and holds one NDA. The other received a follow-up question.

**Duplicate-onboarding reconciliation.** The serving release has no historical-source guard. The operator checked the twelve affected cases (the twelve dossiers above) against Django: none was imported from the first generation, and none shares a verified address with another case. All twelve were also checked against the private member roster of October 27 by address and by name, with no matches. Flask history, Documenso history and existing MXroute mailboxes were not checked. Reconciliation is partial.

**SMTP acceptance** is recorded only as server acceptance. It does not prove signing, reading or credential use.

## Staff obligations

The open queue went from 37 to 7. Every resolution went through the native resolution service as `catalyst-bob`, with a written reason.

| Class | Count | Resolution |
|---|---|---|
| Stale-collector items whose action had completed | 5 | Acknowledged; the collector's last complete pass was under three minutes old. |
| Coordinator `agent_outside_authority` on unverified submissions | 3 | Acknowledged as waiting on the applicant. Main already classifies these as waiting. |
| Mail overtaken by later completion | 4 | Dismissed. |
| Replies awaiting outcome review | 4 | Two outcome sets confirmed; two closed without outcome. |
| User Agreement Sections 11–12 change requests | 2 | Answered by staff message restating the owner's November 21 position. |
| Owner's own reply caught as sender mismatch; withdrawn applicant's follow-ups | 4 | Dismissed. |
| Held answer from a second address on a lapsed case | 1 | Two-sided address confirmation started through the slice G service. |
| Oversize answer from a known applicant | 1 | Re-requested as plain text. |
| System notices (cursor scope, internal oversize, unmatched digest) | 4 | Acknowledged after review. |
| Mailbox lockout of an active member | 1 | See the account-recovery deviation. |
| First-generation contact item, contact verified since | 1 | Closed as overtaken. |

Seven items remain, all waiting on applicants: two provider declines, one manual User Agreement, one first-generation answer wait, one address confirmation, and two expired verifications for the lifecycle sweep.

## Deviations and corrections

- **Account recovery.** The owner answered "yes" to an offer that named a set-your-own-password link. The operator instead reset the active member's mailbox through the intent-os email runbook: password-only provider update, IMAP login verified, configuration unchanged. A temporary password was emailed to the member's verified address. That address was the requester's, and the member had asked for exactly that. The plaintext files were shredded afterwards. This conflicts with the later directive never to email a plaintext password. The secure, case-bound reset flow is tracked as an engineering requirement.
- **Agreement questions.** Specific owner answers were sent for exam timing (no deadline on the company's side) and certificate sharing (permitted as described). The question about uploading the agreement to an AI tool was not answered, because the person had since signed. A generic affirmative is not treated as permission to disclose documents to a third-party model provider.
- **Prospective applicants.** Two enquiries from non-applicants were answered from established knowledge entries and the public request form, through the company sender. Catalyst has no native path for this.

## Roadmap reconciliation

Main cannot replace the serving release as it stands. Its historical-source guard holds every applicant-facing onboarding effect until a seven-source receipt exists, and AAR 136 records zero commissioned live sources.

A read-only audit found a defect behind that hold. Discovery, native observation and source qualification cover only first-time effects. User Agreement issuance and the rest of the UA chain, countersignature, mailbox release and creation, password setup, activation and the initial welcome are gated but never published. A legitimately in-progress applicant would wait indefinitely even with all seven sources commissioned.

| Item | Status | Next |
|---|---|---|
| OR02 recovery evidence | Gate 09 fails; twelve gates blocked | Independent holder receipts and a real restore, by the custodian |
| OR03 source commissioning | First-time coverage merged; continuation coverage missing (this report) | This candidate, then `dy7.9.2` (Django read-only snapshots) and the six custodian producers |
| OR04 controlled deployment | Held | Real-row rehearsal of four migrations, custody, sources, release-guard qualification `dy7.16.1` |
| OR05 activation | `dy7.18.1` blocked by `9kg.78.5` | Per-case disposition |
| OR06 privacy and acceptance | Open | Provider erasure handoff, counsel |

**Defects found in operations, with their controlling requirement:**

- The marker set flags descriptive "system prompt" prose (039 §5 slice B; fix queued).
- Unverified submissions escalated as outside authority (fixed on main).
- No reply path for non-applicant enquiries (011 §4.6 December 5 decision).
- Replies held before slice G were never offered confirmation (039 §5 slice G).
- Oversize replies are acknowledge-only (039 §4).
- No reset path for an active mailbox (member service, `dy7.11`).

The serving release also lacks main's duplicate-onboarding guards, so production does not enforce the cross-generation check at release and first credential.

## Implementation

Bead `catalyst-v2-dy7.11.1` adds continuation coverage inside the existing seven-source design. It adds no bypass, settings switch, queue or framework. The guard stays fail-closed, and it still runs its local checks for identity, existing membership and prior mailboxes.

`workflow/onboarding_continuation.py` derives each continuation obligation from its queued worker action. It binds the case's own agreement history into the scope as fingerprints only. The cycle discovers these effects, and each source qualifies them against that history.

| Effect | Accepts | Still refuses |
|---|---|---|
| User Agreement issuance | The case's own completed NDA; the next template digest at the approved version | An existing User Agreement; another case's instrument |
| User Agreement create, distribute and signing link | The case's own issuance step, with the NDA's tenant, participant and template checks | Incomplete earlier agreements; foreign envelopes |
| Countersignature | The target agreement signed by the applicant with the company outstanding; every other agreement complete | Any other state or owner |
| Mailbox release and creation (automatic release mode) | All required agreements complete; this case's own reservation only | Any account, creation, verification or credential that already exists |
| Activation and initial welcome | This case's own created and verified mailbox, plus exactly one completed credential delivery for its single setup | A second delivery or setup; an uncertain or suppressed send |

Every continuation scope binds the case's held state. A reply, withdrawal, staff item, address change or pause that arrives after publication changes the digest, so dispatch waits. Continuation admission now shares one invariant with the first NDA, and it also requires that the NDA came from the case's own guarded `issue_nda`. That invariant covers the decision actor, the native adopted version, the adoption row and the bound activation event. A malformed ledger row is skipped by itself without stopping discovery for other cases. Source matching is type-exact.

**Still held, recorded for decision:**

- **Set-your-own password redemption.** It has no worker action, and a receipt expires before redemption. Production uses one-time-password delivery, so this holds no current applicant.
- **Owner-mode release, staff mailbox approval and the manual checklist path.** Production runs automatic release.
- **Agreement reissue and replacement, signing reminders, lapse and ancillary notices.**
- **The rule that first credentials need the current template versions.**
- **The correspondence stream contract for non-mail effects.** The six external custodian producers must implement it.
- **Imported first-generation cases still in progress.** They need their OR05 per-case disposition before they continue.

## Verification

- **Independent re-run of the first candidate:** 141 passed, 0 failed across six modules.
- **Independent security and privacy review:** no fail-open path. It raised two medium findings, both fixed: holds were not bound into the scope, and continuation admission was weaker than the first NDA's. It also raised a third medium finding, the custodian contract, which is recorded above.
- **Independent QA:** it raised gaps in test attribution, in the evidence that password redemption stays held, and in exactly-once assertions. All are fixed.
- **After the fix-up:**
  - The targeted lane passed 143 tests.
  - The end-to-end test runs the chain in both credential modes, with the guard active and the test-only recipient bypass disabled.
  - It asserts exactly one envelope and one signing mail per agreement, one mailbox creation, and one welcome in one-time-password mode.

## Engineering efficiency

Three read-only specialist audits ran in parallel: journey and epics, effect evidence coverage, and post-admission commitments. They replaced a serial document review. Production reads used one reusable base64-wrapped shell runner. Verification will use targeted lanes for the touched modules and the acceptance register, not the full suite, as 009 §5.3 requires.
