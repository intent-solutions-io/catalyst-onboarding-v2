# 061 — Durable instruction hierarchy

**Preliminary after-action report** · G01 · `catalyst-v2-6dt.22` · 2026-12-04 UTC · Codex

## What

The staged governance text designates workflow contract 009 as the canonical procedure. Both agent entry
points, the master blueprint and the contributor guide point to it. The owner directive is also recorded in
durable Beads memory.

## Why

The two agent entry points are separate files. A rule visible in only one, or only in machine-local memory,
can disappear at the next handoff. The project-installed Beads skill is not tracked in the audited commit.
PROJECT.md is absent.

## Verification

Compared the tracked tree and working installation, then prepared revisions of AGENTS.md, CLAUDE.md,
CONTRIBUTING.md, 009, 011, the existing PR template and a commit-message template. The templates express the
policy without installing hooks or changing Git config. Sections 8 and the new governance section of 009 now
require an owner exception for simultaneous implementation. Public tracked instructions remain at cedaaf76
pending review.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Publish the prepared governance changes on the sole authorized audit branch, retain the owner instruction in
shared Beads, and verify both entry points from a clean clone.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
