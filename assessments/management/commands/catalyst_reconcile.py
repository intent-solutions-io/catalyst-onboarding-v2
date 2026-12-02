"""Classify every open case and say who owns it (039 slice H; assessments.coordinator).

- `--dry-run`: read-only. One line per open case: reference, stage, state, classification and the next action. Exit 1
  when any open case has no owner (no next action, no queued work, no waiting condition, no staff item).
- no flag: the same classification, and `coordinate_case` is queued for each case with a next action or no owner.
- `--schedule`: queue the recurring `reconcile_sweep` if none is queued (idempotent; run at every deployment).
- `--json`: the rows as JSON instead of text.
"""

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from assessments import coordinator


class Command(BaseCommand):
    help = "Classify every open case; queue Bob's coordinator for those that need it (or --dry-run, read-only)."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--schedule", action="store_true")
        parser.add_argument("--json", action="store_true", dest="as_json")

    def handle(self, dry_run=False, schedule=False, as_json=False, **options):
        if schedule:
            self.stdout.write(
                "queued" if coordinator.schedule_sweep() else "already scheduled"
            )
            return
        if dry_run:
            with transaction.atomic():
                connection.cursor().execute("SET TRANSACTION READ ONLY")
                rows = coordinator.reconcile(dry_run=True)
        else:
            rows = coordinator.reconcile(dry_run=False)
        if as_json:
            self.stdout.write(json.dumps(rows, indent=1, default=str))
        else:
            for r in rows:
                step = r["action"] or r["code"]
                mark = " queued" if r["queued"] else ""
                self.stdout.write(
                    f"{r['reference']}  {r['stage']:<20} {r['kind']:<12} {step}{mark}"
                )
        # A case whose check failed counts as unowned: the dry run must not report green over it.
        unowned = [
            r["reference"]
            for r in rows
            if r["kind"] in (coordinator.NONE, coordinator.CHECK_FAILED)
        ]
        for name, refs in coordinator.completeness().items():
            self.stdout.write(
                f"record gap {name}: {len(refs)}"
                + (f" ({', '.join(refs)})" if refs else "")
            )
        self.stdout.write(f"{len(rows)} open case(s); {len(unowned)} with no owner")
        if dry_run and unowned:
            raise CommandError(
                "open case(s) with no next action, waiting condition or staff item: "
                + ", ".join(unowned)
            )
