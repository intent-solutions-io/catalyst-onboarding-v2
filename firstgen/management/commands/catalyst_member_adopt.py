"""Reconcile an existing member through the owner role without starting onboarding (035 §17).

Use --input with a restricted JSON file or - for stdin and supply --recorded-by.
The members array contains email, display_name, user_agreement_envelope_id and
user_agreement_version. Optional fields are a matching pair of nda_envelope_id and
nda_version, an existing mailbox_local_part in the approved domain, and an explicit
application_ref for a verified active case. Never create around an existing claim.

--discover returns a single private seven-source obligation and performs no write.
--dry-run exercises the same transactions as apply and rolls them all back.
A normal run commits each accepted entry separately. Every new attachment needs
its own authority and receipt. Exit 0 means all entries were adopted, linked or
unchanged. A refusal exits 1 with the private report and never logs personal data.
"""

import json
import logging
import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from applications import members
from firstgen import adoption

logger = logging.getLogger("firstgen.adoption")


class _DryRun(Exception):
    pass


def _read(path: str) -> list:
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            with open(path, encoding="utf-8") as handle:
                raw = handle.read()
        from workflow.onboarding_receipts import _unique_fields

        document = json.loads(raw, object_pairs_hook=_unique_fields)
    except (
        OSError,
        UnicodeDecodeError,
        ValueError,
    ) as exc:  # the class only: a message may quote the content
        raise CommandError(
            f"refused (input_unreadable): {type(exc).__name__}"
        ) from None
    if (
        not isinstance(document, dict)
        or set(document) != {"members"}
        or not isinstance(document["members"], list)
    ):
        raise CommandError(
            'refused (input_not_a_member_list): the file is {"members": [entry, ...]} and nothing else'
        )
    if not document["members"]:
        raise CommandError("refused (input_empty): the member list is empty")
    return document["members"]


class Command(BaseCommand):
    help = "Attach existing first-generation members (completed User Agreement, new or explicitly identified active case) without messaging."

    def add_arguments(self, parser):
        parser.add_argument(
            "--input",
            dest="input_path",
            required=True,
            help="the private JSON file on the host, or - for standard input",
        )
        parser.add_argument(
            "--recorded-by",
            required=True,
            help=f"who records this (a plain label, at most {members.RECORDER_MAX} characters)",
        )
        parser.add_argument(
            "--mailbox-domain",
            default=None,
            help="the domain of the existing mailboxes (default CATALYST_PROVISIONING_DOMAIN)",
        )
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--discover",
            action="store_true",
            help="Print one private owner obligation, without writes",
        )
        mode.add_argument(
            "--dry-run",
            action="store_true",
            help="do everything in one transaction, then roll back",
        )

    def handle(
        self, *args, input_path, recorded_by, mailbox_domain, dry_run, **options
    ):
        try:
            recorder = members.check_recorder(recorded_by)
        except members.Refused as why:
            raise CommandError(f"refused ({why})") from None
        domain = (
            mailbox_domain
            if mailbox_domain is not None
            else settings.CATALYST_PROVISIONING_DOMAIN or ""
        )
        domain = domain.strip().lower()
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user")
            login = cursor.fetchone()[0]
        if login != settings.CATALYST_DB_ROLES["owner"]:
            raise CommandError(
                "refused (not_the_owner): run this as the migration owner"
            )
        entries = _read(input_path)
        if options["discover"]:
            if len(entries) != 1:
                raise CommandError("refused (one_entry_required)")
            try:
                with transaction.atomic():
                    batch = adoption.discover(entries[0], domain)
            except adoption.Refused as why:
                raise CommandError(f"refused ({why})") from None
            self.stdout.write(json.dumps(batch, sort_keys=True))
            return
        if dry_run:  # one transaction around everything, rolled back; each entry is a savepoint inside it
            try:
                with transaction.atomic():
                    report = adoption.run(entries, recorder, domain)
                    raise _DryRun
            except _DryRun:
                pass
        else:  # one transaction per entry (firstgen.adoption.run)
            report = adoption.run(entries, recorder, domain)
        report = {"dry_run": dry_run, **report}
        self.stdout.write(json.dumps(report, indent=1, sort_keys=True))
        counts = report["counts"]
        logger.warning(
            "existing-member adoption %s by %s: %d adopted, %d unchanged, %d refused%s",
            "dry run" if dry_run else "run",
            recorder,
            counts["adopted"],
            counts["unchanged"],
            counts["refused"],
            f", {counts['linked']} linked" if counts.get("linked") else "",
        )
        if counts["refused"]:
            raise CommandError(
                f"{counts['refused']} entr{'y' if counts['refused'] == 1 else 'ies'} refused: see the"
                " report",
                returncode=1,
            )
