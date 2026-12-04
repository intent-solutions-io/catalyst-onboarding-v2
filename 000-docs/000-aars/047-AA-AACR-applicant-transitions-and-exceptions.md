# 047 — Applicant transitions and exceptions

**Preliminary after-action report** · A08 · `catalyst-v2-6dt.8` · 2026-12-04 UTC · Codex

## What

Sixteen persisted application stages cover the lifecycle. A case can be ACTIVE through native provisioning or
through historical-member adoption. Those two routes have different evidence of verification, signatures and
mailbox creation.

## Why

A single stage value obscures open effects and human interventions. The staff-assisted full journey passes
through a person even though automated component paths can pass independently. An active adopted member can
carry deliberately different prerequisites.

## Verification

The accompanying architecture package contains a row for each stage with its triggers, preconditions, actor,
effect, failure handling and regression coverage. It maps the seventeen requested scenarios to named tests.
applications/models.py:41 is the state enumeration. tests/test_p5_journey.py:94 uses staff intervention, while
firstgen/adoption.py:267 reconstructs existing membership. The separate A14 receipt establishes actual
execution and limitations.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Measure native unattended success as a chain of attributable effects. Keep inherited records and cases
requiring human decisions distinct from software failures.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
