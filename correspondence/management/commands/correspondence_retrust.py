"""Re-check replies held as unverified under the reply trust rule now in force (9kg.100; owner decision 2026-12-01,
037). Before 037 only a provider DMARC pass trusted a reply, and the production mail host stamps none, so every reply
was held as `reply_unverified` for a manual accept. This owner-run command releases the held replies that pass the
rule today: a person's reply that answered mail we sent (or an imported first-generation Message-ID), from the
applicant's verified address, on an open application. It reads stored columns only (no mailbox access) and releases through the collector's own step, so a
released reply is processed exactly like one collected today.

A dry run by default: it changes nothing and prints what `--apply` would do. `--apply` needs `--approval-ref` (the
owner's go for this run). It refuses while `CATALYST_REPLY_TRUST` is not `sender_and_thread`. Prints counts only:
never an address, a subject or a name. Bob runs the same function over the same candidates in the coordinator sweep
under a standing reference (a28.9, `workflow.standing_backfill`); this command is unchanged."""

import json
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from correspondence import association
from correspondence.processing import retrust_held_reply
from workflow import standing_backfill


class Command(BaseCommand):
    help = "Re-check replies held as reply_unverified under the trust rule in force; a dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(self, *args, apply, approval_ref, **options):
        if association.reply_trust_rule() != association.SENDER_AND_THREAD:
            raise CommandError(
                "CATALYST_REPLY_TRUST is not sender_and_thread: nothing held would pass"
            )
        if apply and not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}", approval_ref.strip()
        ):
            raise CommandError(
                "--apply needs --approval-ref: a short reference (letters, digits, . _ : # / -)"
            )
        # The selection is shared with Bob's standing backfill (a28.9), so the two never disagree about a candidate.
        held = standing_backfill.retrust_held()
        candidates = standing_backfill.retrust_candidates()
        held_before = held.count()
        outcomes = Counter(
            retrust_held_reply(pk, apply=apply, approval_ref=approval_ref.strip())
            for pk in candidates
        )
        self.stdout.write(
            json.dumps(
                {
                    "applied": apply,
                    "held": held_before,
                    "candidates": len(candidates),
                    "outcomes": dict(sorted(outcomes.items())),
                    "still_held": held.count(),
                },
                sort_keys=True,
            )
        )
