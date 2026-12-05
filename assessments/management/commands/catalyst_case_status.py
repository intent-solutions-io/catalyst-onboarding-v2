"""Where one case is, read-only (039 slice H; the tracked replacement for the dev-box status wrapper, bead bgl.25).

`catalyst_case_status CAT-XXXX-XXXX [--timeline] [--json]`: the stage, Bob's classification and the open staff items;
`--timeline` adds every recorded communication and event in time order. Codes, timestamps and digests only.
"""

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from applications.models import Application
from assessments import case_status


class Command(BaseCommand):
    help = "Show one case's status (and --timeline), read-only, without message text or addresses."

    def add_arguments(self, parser):
        parser.add_argument("reference")
        parser.add_argument("--timeline", action="store_true")
        parser.add_argument("--json", action="store_true", dest="as_json")

    def handle(self, reference, timeline=False, as_json=False, **options):
        with transaction.atomic():
            connection.cursor().execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
            )
            try:
                application = case_status.find(reference)
            except Application.DoesNotExist:
                raise CommandError(f"no case {reference!r}") from None
            out = case_status.summary(application)
            if timeline:
                out["timeline"] = case_status.timeline(application)
        if as_json:
            self.stdout.write(json.dumps(out, indent=1, default=str))
            return
        self.stdout.write(
            f"{out['reference']}  stage {out['stage']}  {out['state']} ({out['classification']})"
        )
        self.stdout.write(
            f"  origin {out['origin']}; applied {out['applied'][:10]}; contact verified {out['contact_verified'][:16] or 'not yet'}"
        )
        self.stdout.write(
            f"  open staff items: {', '.join(out['open_staff_items']) or 'none'}"
        )
        for condition in out["obligations"]:
            reasons = ", ".join(condition["reasons"])
            self.stdout.write(
                f"  {condition['owner']} ({condition['scope']}): {condition['text']}"
                + (f" [{reasons}]" if reasons else "")
            )
        for row in out.get("timeline", []):
            facts = " ".join(
                f"{k}={v}" for k, v in row.items() if k not in ("at", "source", "kind")
            )
            self.stdout.write(
                f"  {row['at'][:19]}  {row['source']:<16} {row['kind']:<28} {facts}"
            )
