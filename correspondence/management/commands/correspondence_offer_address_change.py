"""Offer the two-sided address confirmation to replies held as `sender_mismatch` before slice G went live (dy7.12.6;
039 section 3 Tier 1 and section 5 slice G). `address_change.start` runs only when a reply is collected, so a reply
held before the slice was live was never offered it. This owner-run command offers it once to that finite backlog.

A dry run by default: it changes nothing and prints what `--apply` would do. `--apply` needs `--approval-ref` (the
owner's go for this run). Idempotent: a held reply that already has a change is reported as `already_offered`, so a
second `--apply` writes nothing. Reads stored columns only (no mailbox access). Prints counts only: never an
address, a subject or a name. It was deliberately owner-run only (a finite backlog, and the rule that onboarding never
blindly replays history); the owner directive of 2026-12-10 (039 section 10.2 row 3) moved it into Bob's standing
backfill in the coordinator sweep (a28.9, `workflow.standing_backfill`), which runs the same function over the same
candidates and rechecks every predicate from the case as it stands. This command is unchanged."""

import json
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from correspondence.address_change import offer_for_held
from workflow import standing_backfill


class Command(BaseCommand):
    help = "Offer the two-sided address confirmation to held sender_mismatch replies; a dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(self, *args, apply, approval_ref, **options):
        if apply and not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}", approval_ref.strip()
        ):
            raise CommandError(
                "--apply needs --approval-ref: a short reference (letters, digits, . _ : # / -)"
            )
        # The selection is shared with Bob's standing backfill (a28.9), so the two never disagree about a candidate.
        candidates = standing_backfill.offer_candidates()
        outcomes = Counter()
        for pk in candidates:
            try:
                outcomes[
                    offer_for_held(pk, apply=apply, approval_ref=approval_ref.strip())
                ] += 1
            except Exception as exc:  # one message never stops the run; its text could carry an address
                outcomes[f"error:{type(exc).__name__}"] += 1
        errors = sum(n for code, n in outcomes.items() if code.startswith("error:"))
        self.stdout.write(
            json.dumps(
                {
                    "applied": apply,
                    "candidates": len(candidates),
                    "outcomes": dict(sorted(outcomes.items())),
                },
                sort_keys=True,
            )
        )
        if errors:
            raise CommandError(f"{errors} message(s) failed; see the error: counts")
