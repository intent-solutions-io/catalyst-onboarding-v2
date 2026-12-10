"""Show what Bob's standing backfill (a28.9, `run_standing_backfill`) would do, command by command.

Read-only: it asks each allow-listed backfill's own service function with `apply` false, so it writes nothing, needs no
approval and sends nothing, and takes no blocking lock (each candidate is read in a savepoint that is rolled back, with the
case row taken `skip_locked`); it is the dry run the acting CTO reviews before naming a command in
`CATALYST_STANDING_BACKFILL_COMMANDS`.
The backfills themselves run only in the coordinator sweep (and, for the owner, in their own commands); this command is
not a second trigger. Prints one JSON object of counts and codes, never an applicant identifier, an address or message
text:

- `state`: `disabled`, or `enabled: <commands>` (`CATALYST_STANDING_BACKFILL_COMMANDS`; the sweep runs only those);
- `enabled_commands`: the commands the sweep would run today, a subset of `commands`;
- `delegated`: whether the matrix, Bob's role and the deny list would also let the sweep run today;
- `commands`: the allow-list, exactly the four commands Bob may run;
- `would_run`: counts by `<command>:<would_outcome>` (`would_release`, `would_settle`, `would_resume`, `would_offer`);
- `stay_held`: counts by `<command>:<why>` for every candidate a predicate refuses.
"""

import json

from django.core.management.base import BaseCommand

from accounts import principals
from workflow import standing_backfill

WOULD = ("would_release", "would_settle", "would_resume", "would_offer")


class Command(BaseCommand):
    help = "Dry run of Bob's standing backfill: counts of what it would run, command by command, and why the rest stay held."

    def handle(self, **options):
        counts = standing_backfill.sweep(dry_run=True)
        report = {
            "state": standing_backfill.state(),
            "delegated": principals.delegated(standing_backfill.ACTION),
            "commands": list(standing_backfill.COMMANDS),
            "enabled_commands": list(standing_backfill.enabled_commands()),
            "would_run": {
                key: n
                for key, n in sorted(counts.items())
                if key.rsplit(":", 1)[-1] in WOULD
            },
            "stay_held": {
                key: n
                for key, n in sorted(counts.items())
                if key.rsplit(":", 1)[-1] not in WOULD
            },
        }
        self.stdout.write(json.dumps(report, sort_keys=True))
