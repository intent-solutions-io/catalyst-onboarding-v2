"""Re-check replies held as unverified under the reply trust rule now in force (9kg.100; owner decision 2026-12-01,
037). Before 037 only a provider DMARC pass trusted a reply, and the production mail host stamps none, so every reply
was held as `reply_unverified` for a manual accept. This owner-run command releases the held replies that pass the
rule today: a person's reply that answered mail we sent (or an imported first-generation Message-ID), from the
applicant's verified address, on an open application. It reads stored columns only (no mailbox access) and releases through the collector's own step, so a
released reply is processed exactly like one collected today.

A dry run by default: it changes nothing and prints what `--apply` would do. `--apply` needs `--approval-ref` (the
owner's go for this run). It refuses while `CATALYST_REPLY_TRUST` is not `sender_and_thread`. Prints counts only:
never an address, a subject or a name."""

import json
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from applications.models import TERMINAL_STAGES
from correspondence import association
from correspondence.models import InboundMessage
from correspondence.processing import retrust_held_reply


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
        held = InboundMessage.objects.filter(
            status=InboundMessage.Status.EXCEPTION, exception_reason="reply_unverified"
        )
        candidates = list(
            held.filter(
                application__isnull=False,
                classification="human",
                from_matches_verified_address=True,
            )
            .exclude(application__stage__in=TERMINAL_STAGES)
            .values_list("pk", flat=True)
            .order_by("pk")
        )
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
