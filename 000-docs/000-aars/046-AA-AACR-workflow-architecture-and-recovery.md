# 046 — Workflow architecture and recovery

**Preliminary after-action report** · A07 · `catalyst-v2-6dt.7` · 2026-12-04 UTC · Codex

## What

Catalyst still has one durable job system. Domain handlers, timer successors and the coordinator all place
work in the same PostgreSQL ledger. The maintenance cost comes from the number of places that infer what a
case needs next.

## Why

The applicant’s persisted stage alone cannot explain open questions, agreement custody, verification
challenges, staff items, provider outcomes or adoption history. The coordinator prioritizes those facts to
return one verdict, which can hide concurrent obligations.

## Verification

workflow/models.py defines unique idempotency keys, leases and seven statuses. workflow/ledger.py:89 claims
with row locks and skip_locked, :133 finishes under a fence and :164 checks claim ownership. Durable effect
receipts handle the gap between network success and DB commit. correspondence/outbound.py records uncertain
SMTP exchanges. agreements/completion.py verifies provider observations; provisioning uses separate request
and attempt records. Dynamic handler resolution in workflow/ledger.py:75 keeps workflow isolated from domain
imports, but the registry and service edges must still be traced. assessments/coordinator.py:80 prioritizes
done, pause, staff and queued work before many business waits.

## Rollback

This was a read-only investigation. Correct a disputed finding with the source revision or a dated observation
and preserve the earlier conclusion in the review history.

## Next

Keep the ledger, database constraints, outbox-style intents, fakes and provider reconciliation. Consolidate
the read-only next-action explanation and label which actor can resolve each wait. Verify crash boundaries
before removing any reconciliation code.

[Audited source revision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/tree/cedaaf760c904d4b7f5f323d535faee4c0f7be1f)
