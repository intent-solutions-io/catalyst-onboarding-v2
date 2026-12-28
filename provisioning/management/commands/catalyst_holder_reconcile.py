"""TEMPORARY (catalyst-v2-bbl.23.2): the one-time reconciliation of people who already hold a company mailbox
(`provisioning.reconcile`). Run as the migration owner. The work list comes on standard input only, never a file in a
checkout: `{"people": [entry, ...]}`.

    catalyst_holder_reconcile --step record|confirm|start --username USER [--apply --approval-ref REF]
                              [--input-sha256 HEX]

A dry run by default, which writes and sends nothing. `confirm` is a separate run by a different named person, whose
username every entry names, against the digest the record step printed. The command cannot prove that two different
people sat at the shell: the second run is a recorded procedure. Output is counts and codes; exit 1 on any refusal.
No personal name belongs in a reason, an evidence reference or a version label.
"""

import json
import re
import sys

from django.core.management.base import BaseCommand, CommandError

from provisioning import reconcile

from .catalyst_existing_mailbox import APPROVAL_REF, require_owner


class Command(BaseCommand):
    help = (
        "One-time reconciliation of existing mailbox holders; a dry run unless --apply."
    )

    def add_arguments(self, parser):
        parser.add_argument("--step", required=True, choices=reconcile.STEPS)
        parser.add_argument("--username", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")
        parser.add_argument("--input-sha256", default="")

    def handle(
        self, *args, step, username, apply, approval_ref, input_sha256, **options
    ):
        require_owner()
        approval_ref = approval_ref.strip()
        try:
            if (apply or approval_ref) and not re.fullmatch(APPROVAL_REF, approval_ref):
                raise reconcile.Refused("approval_ref_invalid")
            report, ok = reconcile.run(
                step,
                username,
                sys.stdin.read(),
                apply=apply,
                approval_ref=approval_ref or "dry-run",
                digest=input_sha256.strip(),
            )
        except (
            Exception
        ) as exc:  # a code only: a message or traceback may quote the input
            code = reconcile._code(exc)
            report = {
                "step": step,
                "dry_run": not apply,
                "outcome": "refused",
                "code": code,
            }
            self.stdout.write(json.dumps(report, sort_keys=True))
            raise CommandError(f"refused ({code})") from None
        self.stdout.write(json.dumps(report, sort_keys=True))
        if not ok:
            raise CommandError("refused (entries_refused): see the codes above")
