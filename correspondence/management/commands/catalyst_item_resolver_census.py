"""Show what Bob's moot-item resolver (a28.3, `resolve_delegated_item`) would resolve, and why the rest stay open.

Read-only: it never writes, never takes a lock and needs no approval, so it is the dry run the acting CTO reviews before
setting `CATALYST_ITEM_RESOLVER_ENABLED`. The resolver itself runs only in
the coordinator sweep; this command is not a second trigger. Prints one JSON object of counts and codes, never an
applicant identifier, an address or message text:

- `state`: `enabled` or `disabled` (`CATALYST_ITEM_RESOLVER_ENABLED`; the sweep resolves nothing while it is disabled);
- `delegated`: whether the matrix, Bob's role and the deny list would also let the sweep resolve today;
- `would_resolve`: counts by `<reason>:<because>`;
- `stay_open`: counts by `<reason>:<why_open>`.
"""

import json

from django.core.management.base import BaseCommand

from accounts import principals
from correspondence import item_resolver


class Command(BaseCommand):
    help = "Dry run of Bob's moot-item resolver: counts of what it would resolve and why the rest stay open."

    def handle(self, **options):
        counts = item_resolver.sweep(dry_run=True)
        prefix = "would_resolve:"
        report = {
            "state": item_resolver.state(),
            "delegated": principals.delegated(item_resolver.ACTION),
            "would_resolve": {
                key.removeprefix(prefix): n
                for key, n in sorted(counts.items())
                if key.startswith(prefix)
            },
            "stay_open": {
                key: n
                for key, n in sorted(counts.items())
                if not key.startswith(prefix)
            },
        }
        self.stdout.write(json.dumps(report, sort_keys=True))
