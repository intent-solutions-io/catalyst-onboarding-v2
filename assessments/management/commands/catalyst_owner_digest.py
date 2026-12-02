"""Print the owner's daily digest (039 slice H): counts by stage and state, unowned cases, and Tier 3 items only.

Read-only and text only: no names, addresses or message text. Delivery is the host's job (its scheduled notifier pipes
this output to the team channel), so the application opens no network connection of its own for it.
"""

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from assessments import coordinator


class Command(BaseCommand):
    help = "Print the owner's daily onboarding digest (counts and Tier 3 items only)."

    def handle(self, *args, **options):
        with transaction.atomic():
            connection.cursor().execute("SET TRANSACTION READ ONLY")
            self.stdout.write(coordinator.digest())
