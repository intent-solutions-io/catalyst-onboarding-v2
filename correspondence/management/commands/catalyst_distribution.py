"""Privately preview a V2 discretionary audience or consume one reviewed destination."""

import json
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from correspondence import distribution
from workflow.onboarding_receipts import _unique_fields


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--preview", metavar="PLAN_DIGEST")
        mode.add_argument("--claim", action="store_true")

    def handle(self, *args, preview, claim, **options):
        try:
            request = None
            if claim:
                raw = sys.stdin.buffer.read(1025)
                if len(raw) > 1024:
                    raise ValueError
                request = json.loads(raw, object_pairs_hook=_unique_fields)
                preview = request["plan"]
            result = distribution.run(preview, request)
        except DatabaseError, OSError, KeyError, TypeError, ValueError, RecursionError:
            raise CommandError(
                "Distribution held. Review the current V2 evidence and approval."
            ) from None
        self.stdout.write(json.dumps(result, sort_keys=True))
