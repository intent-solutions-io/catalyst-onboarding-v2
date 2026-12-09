"""Settle replies whose review is already resolved but which were left `awaiting_processing` (bbl.1).

Before bbl.1, resolving a reply's review item through the generic staff or agent resolution left the reply
itself `awaiting_processing`, so health reported a reply backlog that nobody owned. This owner-run command
finds those replies and settles each one through `settle_reviewed_reply`, the step `resolve_item` now runs.
That step leaves a reply waiting while an item for it is still open, a question link is pending or any
queued, running or held action (`process_reply`, `agent_reply`, `interpret_message`, `interpret_reply`) still
holds it, and unless `response_evidence_for` shows an accepted bound response or a staff-recorded
`informational_no_response`. A reply resolved as "answered" with no accepted send behind it stays waiting and is
counted as `no_response_evidence`, apart from `still_owned`. It sends nothing.

A dry run by default: it changes nothing and prints what `--apply` would do. `--apply` needs `--approval-ref`.
Prints counts only, never an address, a subject or a name."""

import json
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from applications.models import Application
from correspondence.models import InboundMessage, StaffItem
from correspondence.staff_items import REPLY_REVIEW_REASONS, settle_outcome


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
        # The count before any change, the same in a dry run and in apply mode.
        # Ids only: the derived text of each reply is never loaded here.
        waiting = list(
            InboundMessage.objects.filter(
                status=InboundMessage.Status.AWAITING_PROCESSING
            )
            .order_by("pk")
            .values_list("public_id", "application_id")
        )
        outcomes = Counter()
        for public_id, application_id in waiting:
            key = f"inbound:{public_id}"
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
                    # Lock order: the application, then the message (settle_outcome locks the message). A running
                    # agent_reply or process_reply takes them in that order, and the settle event insert needs the
                    # application's key-share lock, so message-first here could deadlock with it.
                    if application_id is not None:
                        list(
                            Application.objects.select_for_update()
                            .filter(pk=application_id)
                            .values_list("pk", flat=True)
                        )
                    outcome = settle_outcome(item)
                    if not apply:
                        raise _DryRun
            except _DryRun:
                pass
            outcomes[outcome if outcome != "not_applicable" else "not_awaiting"] += 1
        self.stdout.write(
            json.dumps(
                {
                    "mode": "apply" if apply else "dry_run",
                    "approval_ref": approval_ref.strip() if apply else "",
                    "awaiting_processing": len(waiting),
                    "outcomes": dict(sorted(outcomes.items())),
                },
                sort_keys=True,
            )
        )
