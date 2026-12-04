# 043 — December change register

**Preliminary after-action report** · A04 · `catalyst-v2-6dt.4` · 2026-12-04 UTC · Codex

## What

Twenty-four single-parent commits followed the November 25 baseline through current main. The original
comparison contained 23 commits and 127 changed files. PR 236 brings the current comparison to 132 files.

## Why

The number of commits alone obscures why the changes landed and which introduced new authority or operational
effects.

## Verification

The attached register verifies 25 merged PRs including baseline PR 209, source and test deltas, review records
and merge ordering. Eight December 2 PRs were open simultaneously. PRs 226 and 227 selected the same migration
number; a later commit renumbered it. The observed collision establishes integration cost. No comparable
causal link to both production escapes was established.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Resolve missing historic authorization and activation evidence per row. Treat a green CI record as synthetic
evidence.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
