# 063 — Conflicts and exceptions

**Preliminary after-action report** · G03 · `catalyst-v2-6dt.24` · 2026-12-04 UTC · Codex

## What

The proposed contract prohibits stacked or simultaneous implementation PRs, competing branches, hidden WIP,
unreviewed bypasses and premature closure. It requires an explicit owner exception, justification and return
path.

## Why

Concurrent experiments can be reviewed in isolation. Concurrent changes to migrations or authority policy can
alter the assumptions of the branch that lands first.

## Verification

The December record includes four PRs whose bodies described stacking and eight simultaneous slices.
Renumbering the address-change migration was a demonstrated cost. The current inventory preserves all five
auxiliary worktrees and the unique dirty fix. Historical activity predates the new prohibition.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Apply the approved exception process prospectively. Do not infer a historical breach of the December 4 policy
from an earlier working pattern.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
