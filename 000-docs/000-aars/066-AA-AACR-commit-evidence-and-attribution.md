# 066 — Commit evidence and attribution

**Preliminary after-action report** · G06 · `catalyst-v2-6dt.27` · 2026-12-04 UTC · Codex

## What

Nine of 24 commit subjects after the baseline matched the Conventional Commit prefix pattern. None of the 24
bodies included all six newly required body labels.

## Why

A terse merge subject is inadequate evidence of scope, local validation, adverse effects or rollback. Later
readers need the reason and actual verification.

## Verification

Inspected git log d957dfd..cedaaf76 using the subject grammar and literal body headings. This measures
formatting rather than engineering quality and is a retrospective comparison to the newly adopted rule. The
prepared .gitmessage includes Why, What, Architecture, Verification, Risk and rollback, and Refs. The
contributor guide documents git commit -t .gitmessage. Global and local Git configuration were left alone.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Apply the template prospectively. Retain truthful authorship, actual check outcomes and an explicit account of
irreversible external effects.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
