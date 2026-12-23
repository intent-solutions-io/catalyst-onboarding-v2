"""Start a two-mailbox retention of the verified address for one named application (bbl.24.2,
`correspondence.address_retention`): the applicant answered from a second address and keeps the verified one.

A dry run by default. `--apply` needs `--approval-ref` (the owner's go for this run). Idempotent: a second `--apply`
reports `already_started` and writes nothing. After an expiry, only a new reference restarts it. Prints a code and a count only: never an address, a subject or a name."""

import json
import re
import uuid

from django.core.management.base import BaseCommand, CommandError

from applications.models import Application
from correspondence import address_retention


class Command(BaseCommand):
    help = "Ask both mailboxes to prove a reply from a second address; a dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("--application", required=True, help="public reference")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(self, *args, application, apply, approval_ref, **options):
        if apply and not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}", approval_ref.strip()
        ):
            raise CommandError(
                "--apply needs --approval-ref: a short reference (letters, digits, . _ : # / -)"
            )
        try:
            ref = uuid.UUID(application)
        except ValueError:
            raise CommandError("--application must be the public reference") from None
        pk = (
            Application.objects.filter(public_ref=ref)
            .values_list("pk", flat=True)
            .first()
        )
        code, held = (
            address_retention.start(pk, apply=apply, approval_ref=approval_ref.strip())
            if pk
            else ("application_not_found", 0)
        )
        self.stdout.write(
            json.dumps(
                {"applied": code == "started", "held_replies": held, "outcome": code},
                sort_keys=True,
            )
        )
