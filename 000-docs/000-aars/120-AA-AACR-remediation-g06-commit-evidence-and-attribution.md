# Catalyst Remediation G06 — Commit Evidence and Attribution

December 6, 2026 UTC. The 24 historical main commits each recorded why and what changed. Nine subjects matched the Conventional Commit form. None contained all six evidence headings later adopted by the owner. The new prepublication check inspects every proposed source commit against the selected Bead and identifies the specific commit and missing field when a handoff is incomplete.

| Record | Identification |
|---|---|
| Historical audit | [066](066-AA-AACR-commit-evidence-and-attribution.md), original audit Bead `catalyst-v2-6dt.27`. The public document matched the archived original. |
| Previous integration | [G05 integration receipt](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/266#issuecomment-7466867648), merge `618dbb4afd36ad63db113183ebb8aca1add03fb6`. Its reviewed candidate passed 3,123 tests and 340 acceptance groups with 43.48 hosted runner-minutes. |
| G06 | Remediation Bead `catalyst-v2-hlg`, branch `docs/catalyst-v2-hlg-g06-commit-evidence`. The candidate PR and shared Bead retain the exact source revision, reviews, hosted verification and acceptance disposition. |

## What the original 24 commits establish

The exclusive [baseline d957dfd9](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/d957dfd979b79abd15d5124c36a4dc3a12443a6a) through the inclusive [audit head cedaaf76](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/cedaaf760c904d4b7f5f323d535faee4c0f7be1f) yields 24 single-parent main commits. The first integrated on December 1 at 23:16:06 UTC and the last on December 4 at 05:57:42 UTC by Git committer time. Each corresponds to a different merged PR. All 24 main SHAs differ from their PR's recorded source head. The collector change already at the baseline is outside this denominator. [A04 change register and source pairs](094-AA-AACR-remediation-a04-december-change-register.md)

| Evidence in main history | Observed |
|---|---|
| Conventional-style subject | 9 of 24. The lexical check does not establish imperative wording or the adequacy of the description. |
| Individual body fields | Why 24, What 24, Refs 16. Architecture, Verification, and Risk and rollback each appeared as a literal field in zero bodies. Zero of 24 had all six. Evidence expressed under another name or in a PR lies outside this count. |
| Attribution | All 24 carried a co-author trailer. None had the explicit Prepared-by or Directed-by fields used prospectively. Git author, committer and trailer data alone cannot identify the actual preparing agent, an independently acting reviewer, an approving human or a production operator. |

The new rule is prospective. Neither a missing heading nor a recorded co-author establishes that the historical work lacked review, authority or substantive verification. Applying today's checker to old branches is unnecessary.

## What changes for the next maintainer

Document 009 and the tracked commit template already required Why, What, Architecture, Verification, Risk and rollback, and Refs. The inspected checkout had the managed Beads preparation hook and the chained staged-file check, no active commit-message validation hook, and no configured Git commit template. Using the optional template could help an author prepare a message. It could not ensure a candidate's earlier source commits included the evidence.

The repository command now checks the entire source range from a full verified base SHA through the exact candidate head. It requires nonempty ancestry, a Conventional Commit subject, populated evidence fields, the exact active Bead in Refs and explicit preparer and direction fields. It rejects an incomplete earlier commit even if the tip's handoff is complete. It reports the failing SHA and field without printing the body. The maintainer supplies the Bead selected under the existing branch and authority preflight. The check reads repository history and leaves commit objects and Git configuration intact. [Checker](../../scripts/check_commit_evidence.py) · [Canonical procedure](../009-DR-STND-developer-workflow-and-quality-contract.md#commit-and-review-evidence) · [Commit template](../../.gitmessage)

| Attribution or evidence | Who verifies it |
|---|---|
| Git author and committer | Inspect the source object's recorded identities and timestamps. Preserve them when tracing the integrated object. |
| Actual preparer and directing authority | The preparer identifies the human or engineering agent and cites the directing decision or authorized remit. Missing direction stays explicit. The reviewer checks the primary decision for a consequential operation. |
| Independent reviewer and merge authorization | Preserve actual reviewer dispositions against the exact revision and the applicable authorization separately in the PR and Bead. A co-author or direction trailer cannot substitute for either. |
| Effect and rollback | For a spelling correction, short entries can record the actual proofreading, unchanged architecture and reversible edit. A change to policy, a template, a hook, executable code or deployment can affect controls. Review the diff and its actual verification, effects and recovery limits, regardless of the subject prefix or filename. |

The source and integrated records can differ after a squash. G04's source and squash both had a short summary and Bead link. Its fuller verification was in its PR and report. In G05, the source `5f08c5aea2c17ef7dbd4377f89c1dbea726e01c0` and its verified squash shared a tree and retained the populated evidence and attribution fields. The squash gained its PR number and a co-author trailer. Both records passed the new structural check. Neither result proves the truth of a field. The source and integration receipts let an independent reviewer inspect both. [G04](118-AA-AACR-remediation-g04-session-preflight-and-reconciliation.md) · [G05](119-AA-AACR-remediation-g05-bead-linked-branch-names.md)

## Verification, efficiency and limits

The restricted source check took **0.475 seconds** to reconcile 24 parent–child links, 24 archived PR merges, the subject and body counts, original document digest and the G05 source/squash comparison. Its first comparison incorrectly presumed that the G05 squash lost the rich body. Direct inspection showed the fields survived. Both original commit objects were preserved.

The complete host-side regression module passed **13 tests in 9.702 seconds**. Three new tests cover a two-commit material/editorial history, preservation of raw commit attribution, an earlier incomplete commit beneath a complete tip, empty and reversed ranges, unpinned input, template placeholders, duplicate fields, a conflicting Bead trailer, near-matching child Beads and substitution of co-authorship or review for actual direction. The unchanged G05 branch tests ran in the same host process. No database, provider or deployment setup was needed. [Host regressions](../../scripts/test_fast_checks.py)

The existing numbered-window publisher calls the read-only range check after independent source review and before publication. Hosted CI exercises its synthetic behavior through the existing host test module. G06's actual candidate-range check, hosted results, elapsed time and runner utilization belong to its own PR and Bead. The templates and tool grant no merge, release or production authority. A reviewed change can amend the procedure and its caller. Existing history and independent evidence remain available for correction by a later linked record.

## Candidate verification and integration record

This candidate starts at `618dbb4afd36ad63db113183ebb8aca1add03fb6` on `docs/catalyst-v2-hlg-g06-commit-evidence`. Remediation Bead `catalyst-v2-hlg` links original audit `catalyst-v2-6dt.27`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-hlg-g06-commit-evidence)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
