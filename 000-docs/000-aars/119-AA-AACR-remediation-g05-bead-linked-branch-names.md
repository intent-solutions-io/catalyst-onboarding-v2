# Catalyst Remediation G05 — Bead-Linked Branch Names

December 6, 2026 UTC. A maintainer can now check that the current implementation branch names the exact active Bead in the authorized Catalyst tracking workspace. The command checks the attached Git branch and reads the Bead's actual state. A matching name alone cannot grant implementation or merge authority.

| Record | Identification |
|---|---|
| Original finding | [Original audit 065](065-AA-AACR-bead-linked-branch-names.md), audit Bead `catalyst-v2-6dt.26`, [audited revision cedaaf76](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f). The then-tracked contributor guide suggested `feature/your-feature-name`. Audit 065 proposed six types, a Bead ID and descriptive scope. Its public copy matches the archived original. Detailed tracker observations remain restricted. |
| Prior implementation | [PR #238](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/238) integrated the Bead-linked example and the sequential workflow. Its contributor guide can be inspected at [584a2034](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/584a203424c376c135502158ffc6317e405d2c03/CONTRIBUTING.md). The convention had no executable check joining the local branch to an exact in-progress tracker record. |
| Predecessor | [G04 guarded integration](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/265#issuecomment-7466550656), merge `3cfcd203124f98a7a0b8e3fa51939b8596f73b83`. The reviewed candidate passed 3,123 tests and 340 acceptance groups with 46.47 hosted runner-minutes. Its checkout and retained-branch inventory remains in [118](118-AA-AACR-remediation-g04-session-preflight-and-reconciliation.md). |
| G05 | Remediation Bead `catalyst-v2-brl`, branch `docs/catalyst-v2-brl-g05-bead-linked-branches`. This candidate's PR and Bead carry the exact-revision review, hosted checks and acceptance disposition. |

## Branch and tracker evidence

From the implementation checkout, pass the exact ID selected under the current directive and the synchronized Beads workspace to the checker. The six allowed types are `feat`, `fix`, `refactor`, `docs`, `test` and `security`. For a child issue, use its entire identifier including the dotted suffix. A returned success supplies evidence of the following conditions. [Workflow contract §8.2](../009-DR-STND-developer-workflow-and-quality-contract.md#82-before-creating-a-branch) · [Checker](../../scripts/check_implementation_branch.py)

1. Git reports an attached branch that resolves to an existing commit and whose type, exact selected ID and nonempty descriptive suffix conform to the convention.
2. The checkout origin points to the canonical Catalyst repository. Beads resolves the explicitly selected workspace to its own Catalyst tracking directory and reports a corresponding configured origin.
3. Read-only Beads lookup returns one record whose ID exactly equals the requested ID and whose status is `in_progress`.

A parent ID cannot substitute for a numbered child. A different project, an unexpectedly resolved workspace, multiple returned records, an unavailable lookup, a completed issue, main, a detached checkout or an unborn branch cannot pass. The check does not select an issue, update it or rename a branch. Historical refs remain under G04's preservation and reconciliation rules.

A stale local database can have the correct origin. Establish its freshness through the existing shared-tracker procedure and verify the primary owner decision before relying on the result. A maintainer must still compare the human-readable scope and actual diff with the approved work. The checker cannot identify another person's unpublished implementation, grant a second slot or approve a merge.

## Callers and verification

The contributor guide and workflow contract call for the check after creating the authorized branch and again before publication. The current numbered-window operator installed it in the existing prepublication sequence and at future G06–G12 branch openings. A refusal stops the calling sequence. These are scoped operator procedures. GitHub's existing CI runs the synthetic regression through the host-side fast-check module. It does not query the operational tracker or install a new required ruleset.

The actual G05 checkout passed against the authorized tracker in **2.04 seconds**. The three new host test methods exercised real disposable Git repositories with controlled Beads responses. They checked all six allowed types, a dotted child, a parent and near-matching ID, main, detached HEAD, an unborn branch, an unlinked branch, invalid type or suffix, a mismatched tracker location or project, and missing, ambiguous, open and closed records. The complete host test module passed **10 tests in 7.010 seconds**. [Host regressions](../../scripts/test_fast_checks.py)

An earlier local run exposed an incompatibility between the project's Python 3.14 formatter target and the host's Python 3.12 parser in the new error handler. The handler now runs on the host interpreter. Negative tests require the checker's intentional refusal message so a syntax error cannot satisfy those assertions. Independent review identified that Git can return a symbolic branch name before its first commit. The strengthened check requires a commit and the disposable regression exercises that case. Locked Ruff lint and formatting passed. No PostgreSQL setup or provider calls were needed for these source and fixture checks. G05's hosted checks and runner utilization are recorded against its own published revision.

The change adds a repository command and tests to the existing host test module. It changes no application tables, runtime authorization, production data, hooks or GitHub protection rules. A reviewed documentation and tooling reversal would also need to reconcile the two window-specific caller sites. Original audit material and retained branches were preserved.

## Candidate verification and integration record

This candidate starts at `3cfcd203124f98a7a0b8e3fa51939b8596f73b83` on `docs/catalyst-v2-brl-g05-bead-linked-branches`. Remediation Bead `catalyst-v2-brl` links original audit `catalyst-v2-6dt.26`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-brl-g05-bead-linked-branches)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
