"""Release ledger rows held past the history-wait limit, or held outside Bob's authority (bead catalyst-v2-bbl.12).

A row the ledger held as `onboarding_history_wait_exceeded` is never requeued by the ledger. This owner-run command moves
one such row, or every held row of one kind, back to `queued` so the worker claims it again, but only when the guard's
read-only receipt lookup now finds a current receipt for that row's own scope; otherwise it says `receipt_still_absent`
and changes nothing. `--hold outside_authority` does the same for the a28.5 rows held while `authority.system_permitted`
refused (the User Agreement issue, the countersignature, the one-time-password delivery), once it passes again. The two
holds are never mixed: each selector frees only its own.

Select with `--action-id` or `--kind` (there is no all-kinds mode). A dry run by default: it prints what it would do and
writes nothing. `--apply` needs `--approval-ref` (a plain label for the owner's go). A second `--apply` finds nothing
held and does nothing. Prints counts and codes only, never an identifier, address or message text. Never writes DONE.
The same function runs for Bob in the coordinator sweep (`config.authority` action `release_held_wait`).
"""

import json
import re

from django.core.management.base import BaseCommand, CommandError

from workflow import release_held

APPROVAL_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}"


class Command(BaseCommand):
    help = "Release held ledger rows (dry run unless --apply); select with --action-id or --kind."

    def add_arguments(self, parser):
        parser.add_argument("--action-id", type=int)
        parser.add_argument("--kind", default="")
        parser.add_argument(
            "--hold",
            choices=sorted(release_held.HOLDS),
            default=release_held.WAIT_EXCEEDED,
            help="which hold to release (default wait_exceeded)",
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(self, *args, action_id, kind, hold, apply, approval_ref, **options):
        if (action_id is None) == (not kind):
            raise CommandError("select exactly one of --action-id or --kind")
        if apply and not re.fullmatch(APPROVAL_PATTERN, approval_ref or ""):
            raise CommandError(
                "--apply needs --approval-ref: a plain label of at most 64 characters"
            )
        if action_id is not None:
            ids = [action_id]
        else:
            ids = list(
                release_held.held_rows(hold)
                .filter(kind=kind)
                .order_by("pk")
                .values_list("pk", flat=True)
            )
        outcomes: dict[str, int] = {}
        for pk in ids:
            outcome = release_held.release(
                pk,
                hold=hold,
                by=release_held.OWNER,
                apply=apply,
                approval_ref=approval_ref,
            )
            label = (
                f"{outcome.code}:{outcome.reason}" if outcome.reason else outcome.code
            )
            outcomes[label] = outcomes.get(label, 0) + 1
        self.stdout.write(
            json.dumps(
                {
                    "applied": apply,
                    "hold": hold,
                    "selected": len(ids),
                    "outcomes": outcomes,
                },
                sort_keys=True,
            )
        )
