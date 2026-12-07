# Catalyst Remediation G09 — Incomplete Initiative Handoff

December 7, 2026 UTC. An interrupted operator can recover the selected work and its restrictions from the existing Bead, Git and PR. Unpublished work stays with its authorized custodian. A new checkout that reproduces the commit can still be missing staged changes, working files and the only copy of an outstanding fix. Production release remains on HOLD.

## Original finding and current gap

The December 4 audit named its parent Bead, inspected revision, completed research, active-fix conflict and remaining publication. Its historical delivery receipts describe past actions. Today the repository-only report policy applies. The original remediation audit remains associated with `catalyst-v2-6dt.30`. [Original 069](069-AA-AACR-incomplete-initiative-handoff.md) · [Engineering publication contract](../009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims)

The sequential handoff already required the Bead, branch, PR, SHA, work, tests, reviews, authority and next action. G04 supplied actual read-only Git, PR and tracker inventory. The remaining gap was reconstructing **which version of incomplete work** was available and tested. Two checkouts can share a commit, or two observations can have identical changed filenames, without containing the same pending work. The contract now distinguishes index contents, working bytes, untracked files, historical/nested checkouts and unobserved surfaces. [G04](118-AA-AACR-remediation-g04-session-preflight-and-reconciliation.md) · [Interrupted handoff procedure](../009-DR-STND-developer-workflow-and-quality-contract.md#handoff-and-reporting)

## Handoff and safe continuation

The operator appends a dated record to the current shared Bead. It identifies the original acceptance and primary authority, selected branch/worktree, HEAD, base, live references, local-only work and its recoverability, PR or dated absence, implemented and remaining work, current reviews and verification, expiry, production restrictions and the next permitted action. Protected locations and source stay in restricted custody. A failed synchronization has a local-only disposition until an authorized successor can recover the record. [Tracker and checkout inventory](../009-DR-STND-developer-workflow-and-quality-contract.md#82-before-creating-a-branch)

A small read-only command reports branch association, cached Git coordinates, linked/locked state, the separate change counts and an index fingerprint. It recognizes untracked registered worktrees and opaque directory entries. The operator still inventories the individual worktrees, submodules, ignored files and inaccessible roots under §8.2. The fingerprint covers index entries and their blob identities. It cannot authenticate the bytes in an unstaged or ordinary untracked file. Outstanding changes require the original protected input or fresh verification. [Local observation command](../../scripts/handoff_state.py)

At 00:26:54 UTC the selected primary checkout had the G09 branch at the verified G08 main, with the shared Bead in progress. The live main agreed, and the exact G09 feature ref and PR were absent. The local observation counted zero staged entries, four tracked unstaged entries, one ordinary untracked entry and five registered nested checkout roots. Those totals describe this checkout at that instant, including unrelated material. They do not assign all local changes to G09. The separate review and publication records will supersede this prepublication observation. The G08 closure check had already verified its guarded integration while preserving the open recovery obligation. [G08](122-AA-AACR-g08-completion.md)

## Interrupted-session verification

Eight isolated scenarios ran against real Git commits, a local bare remote, a second checkout and an actual disposable embedded Dolt Beads store. A fresh process recovered the selected handoff from the stored issue at successive stages. Hosted PR metadata and primary-authority decisions in these fixtures were synthetic.

| Interrupted condition | Observed disposition |
|---|---|
| Clean, unpublished branch with no PR | Retrieved the existing task, branch, restrictions and next action from the Bead. |
| Staged, unstaged and untracked work | Preserved all three. Changing the tested working bytes left the index fingerprint and counts equal. The independent input comparison refused reuse of the previous result. |
| Replacement checkout | The clone contained the published base and lacked the original unique file, which remained intact in the first checkout. |
| Published draft with review outstanding | The remote feature ref and stored candidate agreed. The next action remained with that PR and outstanding review. |
| Recorded base stale | A real change to the local remote's main left the first checkout's cached main unchanged. The live comparison held integration pending reconciliation. |
| Revoked, expired or unavailable authority (three separate cases) | In each case the recoverable tracker record and commit survived. None supplied authority for the affected operation. |

The first complete host run passed 20 tests in 17.709 seconds. Independent fixture inspection then identified two observable ambiguities: nested checkout roots had been counted with ordinary untracked entries, and the index digest could depend on the invocation directory. The corrected full host module passed 20 tests in 17.889 seconds. It verified separate nested and opaque counts, stable root/subdirectory observations, a locked detached checkout, a missing cached base, a limited-visibility index entry, mixed changes, non-disclosure of unusual names and unchanged real index bytes and timestamp. The separate disposable handoff fixture took 12.260 seconds initially and 11.231 seconds on the final reader. These timings cover synthetic local work; the exact PR records its own hosted utilization. [Behavioral checks](../../scripts/test_fast_checks.py)

This reader does not copy recoverable work or reconstruct a missing machine. It cannot determine whether an owner instruction has been superseded, whether a review is valid or whether a provider accepted an external effect. The operator must verify the primary record and use the corresponding reconciliation path. A clean status omits ignored data and says nothing about another checkout. Missing source, authority or effect evidence leaves the affected action pending. No applicant, provider, production or deployment operation was needed.

## PR handoff

Business acceptance: Recover one interrupted initiative and preserve its staged, working and unique material while identifying the next action that its current authority permits.
Verification: Twenty host checks passed on the corrected reader and eight isolated Git/Beads recovery cases exercised clean, dirty, displaced, pending, stale and unavailable-authority conditions. Hosted results follow in the PR.
Migration: The reader uses existing Git and Beads records without schema, application or tracker migration.
Privacy: Public fields exclude source filenames, raw diffs, lock reasons, custody locations and applicant content. Detailed evidence remains restricted.
Release prerequisites: An authorized successor needs the original task, current primary authority, synchronized tracker and current remote evidence before acting. The existing production HOLD remains in effect.
Rollback and external effects: Revert the documentation and reader through review while preserving the active Bead, original worktree and previous receipts. An uncertain external action still requires reconciliation.

## Engineering closure

Reviewed engineering Bead: `catalyst-v2-god`
Engineering scope SHA-256: `f9b8fa578c08c2c8126b0b7bdeecd578deccdac182db122c92529fdadd66cd1a`
Open operational Bead: `catalyst-v2-9kg.78.4`
Operational scope SHA-256: `6b757616977e22a29faed92665ef104f38fb86e2d8abb1f62857799bc6082d6d`

## Candidate verification and integration record

This candidate starts at `500962b89ee6ff444a5812124216048bcb0887c3` on `docs/catalyst-v2-god-g09-incomplete-handoff`. Remediation Bead `catalyst-v2-god` links original audit `catalyst-v2-6dt.30`. The sole implementation PR carries the immutable candidate SHA, reviewed tree, independent findings, exact required check results, local elapsed time and measured hosted runner utilization. The scoped documentation checks include the canonical index, report links, register ancestry, disclosure, dependency and whitespace checks. GitHub runs its existing mandatory gates. Billing data is unavailable. [Implementation PR and receipts](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pulls?q=head%3Adocs/catalyst-v2-god-g09-incomplete-handoff)

Engineering acceptance, integration and release have separate records. After a guarded integration, register 090 and the shared Bead record the merge SHA. The recovery Bead `catalyst-v2-9kg.78.4` retains the production HOLD. [Remediation register](../090-RA-REFF-remediation-register.md#remediation-status)
