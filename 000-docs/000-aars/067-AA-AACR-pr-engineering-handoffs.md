# 067 — PR engineering handoffs

**Preliminary after-action report** · G07 · `catalyst-v2-6dt.28` · 2026-12-04 UTC · Codex

## What

The existing PR template asks for a short summary, change type, testing, self-review and related issues. It
omits explicit independent review evidence, activation, rollback, owner approval and several requested
traceability fields.

## Why

A reviewer cannot reliably infer production activation or approval from green checks or a PR narrative. A
template helps collect evidence but does not enforce it.

## Verification

Inspected .github/PULL_REQUEST_TEMPLATE.md at cedaaf76 and prepared a replacement covering business purpose,
exclusions, affected invariants, alternatives, independent review, test evidence, production effects,
rollback, Bead acceptance and merge readiness. The historical change register identifies PRs where narrow
reruns were disclosed.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Adopt the proposed template through review. Use actual evidence links and explicitly identify tests that were
not run.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
