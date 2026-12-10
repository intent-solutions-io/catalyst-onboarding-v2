"""Reopen the mailbox password setups a mail-host outage stopped (bead catalyst-v2-9kg.110; owner decision 2026-12-02).

A one-time-password round sets a password and then checks it by an IMAP login. While the mail host's IMAP service was
closed, every round ended `login_check_imap_unreachable` and the request stopped at `provisioning_setup_needs_staff`
after the bounded rounds. This command looks at every request waiting at that item and, for the ones whose newest
round ended only because the login host did not answer, opens one new round and resolves the item as
`resumed_after_outage`. The new round waits by itself while the host is still down.

A dry run by default: it prints what it would do and writes nothing. `--apply` needs `--approval-ref` (a plain label
for the owner's go). Owner-run. Prints counts only. Exit 0. Bob runs the same function in the coordinator sweep under a
standing reference, at most once per request (a28.9, `workflow.standing_backfill`); this command is unchanged.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from provisioning import password_welcome
from workflow import standing_backfill


class Command(BaseCommand):
    help = "Open one new round for mailbox password setups a mail-host outage stopped (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(self, *args, apply, approval_ref, **options):
        if apply and not password_welcome.APPROVAL_REF.fullmatch(approval_ref):
            raise CommandError(
                "--apply needs --approval-ref: a plain label of at most 64 characters"
            )
        # The selection is shared with Bob's standing backfill (a28.9), so the two never disagree about a candidate.
        public_ids = standing_backfill.resume_public_ids()
        outcomes: dict[str, int] = {}
        for pk in standing_backfill.resume_candidates(public_ids):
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
