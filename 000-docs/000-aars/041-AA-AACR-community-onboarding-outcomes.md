# 041 — Community onboarding outcomes

**Preliminary after-action report** · A02 · `catalyst-v2-6dt.2` · 2026-12-04 UTC · Codex

## What

The worker can handle routine community onboarding, but a completed case is insufficient evidence that it did
so unattended. The end-to-end provisioning test deliberately uses staff approval and owner activation.
Separate tests exercise automated admission and automated release.

## Why

The owner needs to know when a human decision is genuinely required. Intake through verification, evidence,
assessment, clarification and reassessment must preserve provenance. Admission permits community
participation. NDA and User Agreement completion precede mailbox setup. Profile, community and certification
access need their own evidence. Closure, retention and erasure have separate completion conditions.

## Verification

At cedaaf76, applications/models.py:41 declares sixteen persisted stages. tests/test_p5_journey.py:94 covers
the staff-assisted path. tests/test_routine_advance.py:507 and tests/test_countersign_release.py:838 cover
narrower automated paths. firstgen/adoption.py also creates active records for existing members. Comparing
route, actor and transition history is necessary before calculating unattended completion.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Use the stage and scenario crosswalk in A08 and population evidence in A13. Track profile completion and
certification enablement distinctly from onboarding membership.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
