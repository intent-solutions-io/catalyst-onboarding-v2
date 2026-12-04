# 040-AA-AACR — What evidence the Catalyst audit can use

**Epic** A01, `catalyst-v2-6dt.1` · **Date** 2026-12-04 · **Author** Codex

**Lane** Lightweight · **Source revision** `cedaaf760c904d4b7f5f323d535faee4c0f7be1f`

**Acceptance** Define permitted investigation and publication, demonstrate the disclosure check
on the report itself, and identify how an authorized reviewer can retrieve supporting evidence.

## What

The owner authorized an independent audit of Catalyst, the service that manages applicant
onboarding. This first epic established which records an engineer can use to support a finding
and what that finding can claim. The owner's current audit instruction is direct evidence of
the audit mandate. Historical claims of owner approval still need their own dated evidence.

| Question | Evidence the audit can use | What to retain in the report |
|---|---|---|
| What changed? | Committed source, Git ancestry, PR diffs, review and CI records | Commit, PR, file and line, plus the behavior observed |
| Does a path work under the test conditions? | Isolated PostgreSQL tests using synthetic people and provider fakes | Revision, command, result, failure boundary and cases exercised |
| Was it running? | Time-bounded reads of deployment metadata, active switches and migration state | Observation time, deployed revision or digest and activation evidence |
| Did an applicant actually progress? | Read-only aggregate queries over state transitions, actions and effect receipts | Counts, window, population and unresolved outcomes, suppressing identifying combinations |
| Who approved it? | Dated owner instruction or attributable decision with its scope | Verified, recorded but unverified, missing or contradictory, with the supporting reference |

## Why

A merged change, passing test, running image, enabled switch and completed applicant action
answer five different questions. For example, a passing mail test can establish how the worker
handles a synthetic delivery receipt. Production mail health requires dated evidence of actual
collection or delivery. Keeping those observations separate makes the eventual backlog and
autonomy findings useful to the owner.

Production reads must return only the fields and time window needed for a question. The audit
excludes production writes, service restarts, deployments, applicant contact or advancement,
provider actions, deletion and remediation. The owner separately requested each epic report
by email. That delivery uses company correspondence outside the onboarding service.

## Verification

- **Source baseline.** The remote main ref and local HEAD both resolved to the revision above.
  The working checkout contained uncommitted application and test changes. The report used a
  Git archive of the committed files. A reviewer can reproduce the baseline with
  `git show cedaaf76:AGENTS.md`. [Pinned revision][rev]
- **Publication boundary.** The workflow contract identifies Beads history as public. Report
  text, PRs and Beads notes use sanitized conclusions. Credentials, applicant identifiers,
  agreement text, message bodies, private paths and transcripts stay outside them. The owner
  can retrieve private receipts from the audit evidence store by epic ID and document number.
  [Workflow contract, sections 1 and 5][contract]
- **Disclosure check.** Run the pinned repository scanner against this Markdown file using
  `python3 -m config.personal_data_scan --class evidence` followed by its path. The scanner
  reports pattern names and line numbers. Review the text separately for identifying
  combinations and internal details the patterns cannot recognize. [Scanner source][scanner]
- **Evidence limits.** A01 required no production connection or runtime test. Production
  health, historical authorizations and unattended onboarding remain open audit questions.

## Rollback

A correction belongs in a dated amendment to this report and its Bead. A production rollback
is unnecessary because this epic inspected repository and planning records only.

## Next

A02 (`catalyst-v2-6dt.2`) maps each applicant milestone to an observable outcome and identifies
where human judgment is required. A06 examines the December operator exception. A12 and A13
establish the deployed state and reconcile the applicant population. Their conclusions require
evidence beyond this scope decision.

[rev]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/cedaaf760c904d4b7f5f323d535faee4c0f7be1f
[contract]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/cedaaf760c904d4b7f5f323d535faee4c0f7be1f/000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#1-one-job-per-system
[scanner]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/cedaaf760c904d4b7f5f323d535faee4c0f7be1f/config/personal_data_scan.py
