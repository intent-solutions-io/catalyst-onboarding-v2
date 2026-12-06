# Catalyst Remediation G07 — Engineering PR Handoffs

December 6, 2026 UTC. A final numbered PR now identifies the route under which it may be merged or must remain open. Its visible report link, Bead and Git revisions identify one engineering candidate. The business and operational dispositions come from that candidate's committed AAR. Independent decisions and eventual hosted results remain in the existing exact-revision PR receipt and synchronized Bead.

| Record | Identification |
|---|---|
| Original audit | [067](067-AA-AACR-pr-engineering-handoffs.md), original audit Bead `catalyst-v2-6dt.28`. At [cedaaf76](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/cedaaf760c904d4b7f5f323d535faee4c0f7be1f/.github/PULL_REQUEST_TEMPLATE.md), the template requested change type, self-review, tests and related issues. |
| What was already addressed | [#238](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/238) added business justification, traceability, architecture, tests, independent review, operational effects, rollback and acceptance. Later governance amendments added evidence and efficiency requirements. |
| Predecessor | [G06 integration](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/267#issuecomment-7467158926), merge `3202cd073fa48d051adad4a1ce5395c6fb7e7f6c`. Its reviewed candidate passed 3,123 tests and 340 acceptance groups with 48.63 hosted runner-minutes. |
| G07 | Remediation Bead `catalyst-v2-xua`, branch `docs/catalyst-v2-xua-g07-pr-handoffs`. Its exact report URL, revision and final independent and hosted results belong to the candidate PR and Bead. |

## What still failed in practice

The template directed every numbered initiative to wait for new owner authorization naming its SHA. Document 009 §2.3 already recognizes a later, time-bounded owner delegation for named intermediate initiatives. The actual G05 PR used the delegated route under the six-hour directive. GitHub recorded no submitted review in the PR review-state field, while its existing exact-candidate receipt recorded the two independent source reviews, actual checks and conditional acceptance. A template checkbox cannot resolve those differences or authorize a merge. [G05 verification receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/266#issuecomment-7466858900)

The numbered publisher supplies `gh pr create` with a body file. Editing the repository template alone would leave that path unchecked. The prior body linked the report by feature-branch name, and its draft necessarily preceded final hosted results. The correction checks the actual proposed body and pins the report to the candidate commit. A final publication still needs review against the diff, primary authorization, actual check results and unresolved work. [Repository checker](../../scripts/check_pr_handoff.py) · [Canonical procedure](../009-DR-STND-developer-workflow-and-quality-contract.md#commit-and-review-evidence)

Historical examples show why scope matters in test reporting. [#224](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/224) disclosed a broad run with 76 passes and one failure, followed by 14 passes in a narrower selection. [#226](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/226) disclosed 68 passes and one failure followed by a passing file after a fixture correction. Neither reported repeating the broad local run after its fix. Later green hosted checks are separate evidence.

## Proportionate review and decision

For a small editorial change, a short observation can establish acceptance and explain why a migration, privacy review or production activation does not apply. Changes to governance, tests, workflows or approval templates can have material effects. The reviewer should inspect the substance of the diff before deciding the appropriate depth.

For a consequential change, give the actual business acceptance result, migration safety, applicable privacy treatment, release prerequisites, rollback and the disposition of any uncertain external effect. For example, code rollback cannot retract an accepted email. Unknown delivery calls for reconciliation by its owner. An unknown legal or privacy prerequisite can require maintaining a release hold. A handoff may publish such a limitation without claiming the operation succeeded or granting permission to act.

The ordinary route awaits explicit owner authorization for the exact revision. The delegated intermediate route requires the actual owner's directive, eligible phase, designated authority, unexpired time window and required reviews and checks. A reserved final candidate stays open. A matching route label verifies consistency between the proposed body and caller input. The independent reviewer and merge guard verify the real decision. [Current PR template](../../.github/PULL_REQUEST_TEMPLATE.md)

## Verification and efficiency

The checker verifies the base and head are full Git commit IDs with the required ancestry, derives the actual tree and reads the regular AAR at the head. It checks the canonical first-line report link, exact scope and revision bindings, the six phase-specific dispositions and the caller's stated merge route. The accepted wording is read from the committed report. The window's operator prepares the actual body for independent inspection and verifies the same bytes before publication. Neither editable PR prose nor this structural check proves factual accuracy or production success.

A separate 0.800-second disposable integration exercised the actual publisher's body-preparation and byte-verification code against the repository checker and this AAR. Preparation and the unchanged body passed. A CRLF-only edit was refused by comparing the actual file bytes and their SHA-256 immediately before publication. Adding an unreviewed sentence caused verification to refuse.

The 15 host regressions ran together in 11.901 seconds. The new scenarios used real disposable repository objects. A compact correction passed with pending hosted evidence. A distinct consequential candidate passed as a reserved stop while identifying an outstanding privacy determination, a required migration rehearsal and an unknown provider outcome. A wrong Bead, base, head, tree, report target or merge route was refused. Explicit checks cover a stale or conflicting report disposition, an image or inline-code link, comment-only or quoted fields, an unexplained unknown and duplicate routes. Locked Ruff lint and formatting passed. An early host invocation caught an exception-syntax difference between the Python 3.14 formatting target and the publisher's Python 3.12. The final tests exercised the actual CLI on the publisher host. [Behavioral tests](../../scripts/test_fast_checks.py)

No local PostgreSQL or provider setup was necessary. The exact G07 publication body, independent approvals, hosted utilization and verification belong to the existing PR and shared Bead as they become available. An authorized documentation or tool reversal should also update the active publisher's invocation. Preserve existing published messages, review receipts and historic PR records.

## PR handoff

Business acceptance: The supplied PR body must point to the exact committed report, reproduce its six dispositions and match the intended decision route before the numbered publisher proceeds.

Verification: Fifteen host tests passed in 11.901 seconds using real synthetic Git objects and the actual CLI. Independent review and hosted results are recorded against the final candidate in this PR.

Migration: The change affects repository documentation and maintainer Python tooling. It introduces no application schema or application-data migration.

Privacy: The validator reports field names, revision IDs and the public Bead on refusal or success. Operators keep protected evidence and raw private receipts outside the public handoff.

Release prerequisites: Publication requires a reviewed body bound to the committed report and the applicable route. Existing recovery work and separate production release authorization remain outstanding.

Rollback and external effects: Revert the template, checker and caller together through a reviewed successor. Correct an already published inaccurate statement with an attributable amendment. This tooling issues no provider or applicant operation.

## Candidate verification and integration record

This candidate starts at `3202cd073fa48d051adad4a1ce5395c6fb7e7f6c` on `docs/catalyst-v2-xua-g07-pr-handoffs`. Remediation Bead `catalyst-v2-xua` links original audit `catalyst-v2-6dt.28`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-xua-g07-pr-handoffs)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
