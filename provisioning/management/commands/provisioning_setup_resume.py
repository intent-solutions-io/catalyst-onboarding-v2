"""Reopen the mailbox password setups a mail-host outage stopped (bead catalyst-v2-9kg.110; owner decision 2026-12-02).

A one-time-password round sets a password and then checks it by an IMAP login. While the mail host's IMAP service was
closed, every round ended `login_check_imap_unreachable` and the request stopped at `provisioning_setup_needs_staff`
after the bounded rounds. This command looks at every request waiting at that item and, for the ones whose newest
round ended only because the login host did not answer, opens one new round and resolves the item as
`resumed_after_outage`. The new round waits by itself while the host is still down.

A dry run by default: it prints what it would do and writes nothing. `--apply` needs `--approval-ref` (a plain label
for the owner's go). Owner-run. Prints counts only. Exit 0.
"""

import json
import re

from django.core.management.base import BaseCommand, CommandError

from correspondence.models import StaffItem
from provisioning import password_welcome
from provisioning.credentials import ITEM_SETUP
from provisioning.models import ProvisioningRequest

APPROVAL_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}")


class Command(BaseCommand):
    help = "Open one new round for mailbox password setups a mail-host outage stopped (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(self, *args, apply, approval_ref, **options):
        if apply and not APPROVAL_REF.fullmatch(approval_ref):
            raise CommandError(
                "--apply needs --approval-ref: a plain label of at most 64 characters"
            )
        keys = StaffItem.objects.filter(
            reason_code=ITEM_SETUP, status=StaffItem.Status.OPEN
        ).values_list("dedupe_key", flat=True)
        public_ids = [
            key.split(":", 1)[1] for key in keys if key.startswith("provisioning:")
        ]
        outcomes: dict[str, int] = {}
        for pk in (
            ProvisioningRequest.objects.filter(public_id__in=public_ids)
            .order_by("pk")
            .values_list("pk", flat=True)
        ):
            outcome = password_welcome.resume_after_outage(
                pk, apply=apply, approval_ref=approval_ref
            )
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
        self.stdout.write(
            json.dumps(
                {
                    "applied": apply,
                    "waiting_at_the_item": len(public_ids),
                    "outcomes": outcomes,
                },
                sort_keys=True,
            )
        )
