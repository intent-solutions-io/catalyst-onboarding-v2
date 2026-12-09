"""Settle replies whose review is already resolved but which were left `awaiting_processing` (bbl.1).

Before bbl.1, resolving a reply's review item through the generic staff or agent resolution left the reply
itself `awaiting_processing`, so health reported a reply backlog that nobody owned. This owner-run command
finds those replies and settles each one through `settle_reviewed_reply`, the step `resolve_item` now runs.
That step leaves a reply waiting while an item for it is still open, a question link is pending or its own
`process_reply` is queued or held. It sends nothing.

A dry run by default: it changes nothing and prints what `--apply` would do. `--apply` needs `--approval-ref`.
Prints counts only, never an address, a subject or a name."""

import json
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from correspondence.models import InboundMessage, StaffItem
from correspondence.staff_items import REPLY_REVIEW_REASONS, settle_reviewed_reply


class _DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Settle replies whose review is resolved but which still await processing; a dry run unless --apply."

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
        waiting = InboundMessage.objects.filter(
            status=InboundMessage.Status.AWAITING_PROCESSING
        ).order_by("pk")
        outcomes = Counter()
        for message in waiting:
            key = f"inbound:{message.public_id}"
            item = (
                StaffItem.objects.filter(
                    dedupe_key=key,
                    reason_code__in=REPLY_REVIEW_REASONS,
                    status=StaffItem.Status.RESOLVED,
                )
                .order_by("-pk")
                .first()
            )
            if item is None:
                outcomes["no_resolved_review"] += 1
                continue
            try:
                with transaction.atomic():
                    settled = settle_reviewed_reply(item)
                    if not apply:
                        raise _DryRun
            except _DryRun:
                pass
            outcomes["settled" if settled else "still_owned"] += 1
        self.stdout.write(
            json.dumps(
                {
                    "mode": "apply" if apply else "dry_run",
                    "approval_ref": approval_ref.strip() if apply else "",
                    "awaiting_processing": waiting.count()
                    if apply
                    else sum(outcomes.values()),
                    "outcomes": dict(sorted(outcomes.items())),
                },
                sort_keys=True,
            )
        )
