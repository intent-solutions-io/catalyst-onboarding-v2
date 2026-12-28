"""One case's existing-mailbox record (catalyst-v2-bbl.25.30, `provisioning.holders`): record, confirm, clear or
detach. There is no screen for these, so this is how a wrong attach is corrected, a record held after a restore is
settled and a later holder is recorded. Run as the migration owner.

    catalyst_existing_mailbox record|confirm|clear|detach --case REF --username USER --reason TEXT
                              [--apply --approval-ref REF]

`record` reads `{"mailbox_local_part": ..., "mailbox_evidence_kind": ..., "mailbox_evidence_ref": ...}` from standard
input. `confirm` is the second named person of an attested record. A dry run by default, which writes, journals and
sends nothing; a second `--apply` changes nothing. Nothing is written at the mail host. Output is codes only.

Put no personal name in the reason or the evidence reference: both are kept. The mail host is read inside the case's
transaction; a failure there rolls back and can leave a restrictive "prepare" entry in the journal.
"""

import json
import re
import sys
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from applications import members
from applications.models import Application
from provisioning import core, holders, services
from provisioning.models import ProvisioningRequest
from workflow import journal

APPROVAL_REF = r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}"

ACTIONS = ("record", "confirm", "clear", "detach")
INPUT_KEYS = {"mailbox_local_part", "mailbox_evidence_kind", "mailbox_evidence_ref"}


class _DryRun(Exception):
    pass


class Refused(Exception):
    """The message is a code, never a value from the input."""


def require_owner() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user")
        login = cursor.fetchone()[0]
    if login != settings.CATALYST_DB_ROLES["owner"]:
        raise CommandError("refused (not_the_owner): run this as the migration owner")


def _code(exc: Exception) -> str:
    """Never a message of an unexpected error: it may quote a row."""
    if isinstance(exc, Refused):
        return str(exc)
    if isinstance(exc, PermissionDenied):
        return "actor_not_permitted"
    if isinstance(exc, (services.Refused, members.Refused)):
        return f"core_refused_{exc}"
    return f"unexpected_{type(exc).__name__}"


def _record_input() -> tuple[str, str, str]:
    try:
        data = json.loads(sys.stdin.read())
        if set(data) != INPUT_KEYS or not all(
            isinstance(v, str) for v in data.values()
        ):
            raise ValueError
    except ValueError, TypeError:
        raise Refused("input_invalid") from None
    return (
        data["mailbox_local_part"].strip().lower(),
        data["mailbox_evidence_kind"],
        data["mailbox_evidence_ref"],
    )


def act(action: str, application, user, reason: str, given) -> str:
    """Inside the caller's transaction, the case locked. A repeat of what already stands is "unchanged"."""
    current = holders.state(application)
    waiting = current.code == holders.PREFIX + "needs_confirmation"
    if action == "record":
        local, kind, ref = given
        data = current.event.data if current.event else {}
        if (
            waiting
            and current.reservation.local_part == local
            and current.reservation.domain == settings.CATALYST_PROVISIONING_DOMAIN
            and (data.get("evidence_kind"), data.get("evidence_ref")) == (kind, ref)
        ):
            return "unchanged"
        return holders.record_existing_mailbox(
            application.pk, user, local, kind, ref, reason
        )
    if action == "confirm":
        if current.name in ("verified", "attached"):
            return "unchanged"
        return holders.confirm_existing_mailbox(application.pk, user, reason)
    if action == "clear":
        if current.name == "unmarked":
            return "unchanged"
        holders.clear_existing_mailbox(
            application.pk, user, holders.NOT_A_HOLDER, reason
        )
        return "cleared"
    if current.code == holders.PREFIX + "wrong_holder":
        return "unchanged"
    request = ProvisioningRequest.objects.filter(
        application=application,
        reservation__basis=holders.HOLDER,
        status="active",
    ).first()
    if request is None:
        raise Refused("not_an_attached_mailbox")
    holders.detach_wrong_holder(request.pk, user, reason)
    return "detached"


class Command(BaseCommand):
    help = "Record, confirm, clear or detach one case's existing mailbox; a dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=ACTIONS)
        parser.add_argument("--case", required=True, help="public reference")
        parser.add_argument("--username", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(
        self, *args, action, case, username, reason, apply, approval_ref, **options
    ):
        require_owner()
        approval_ref = approval_ref.strip()
        report = {"action": action, "dry_run": not apply}
        try:
            if apply and not re.fullmatch(APPROVAL_REF, approval_ref):
                raise Refused("approval_ref_invalid")
            if apply and not journal.configured():
                raise Refused("journal_unavailable")
            user = get_user_model().objects.filter(username=username).first()
            if user is None:
                raise Refused("actor_not_permitted")
            try:
                reference = uuid.UUID(case)
            except ValueError:
                raise Refused("case_not_found") from None
            application = Application.objects.filter(public_ref=reference).first()
            if application is None:
                raise Refused("case_not_found")
            given = _record_input() if action == "record" else None
            failures = journal.failures()
            if apply:
                report["outcome"] = self.change(
                    action, application, user, reason, given, approval_ref
                )
            else:
                with journal.replaying():
                    try:
                        with transaction.atomic():
                            report["outcome"] = self.change(
                                action, application, user, reason, given, ""
                            )
                            connection.check_constraints()
                            raise _DryRun
                    except _DryRun:
                        pass
            if journal.failures() > failures:
                raise Refused("journal_append_failed")
        except Exception as exc:  # a code only: a message or traceback may quote a row
            code = _code(exc)
            self.stdout.write(
                json.dumps(
                    {**report, "outcome": "refused", "code": code}, sort_keys=True
                )
            )
            raise CommandError(f"refused ({code})") from None
        current = holders.state(application)
        report |= {"state": current.name, "code": current.code}
        self.stdout.write(json.dumps(report, sort_keys=True))

    def change(self, action, application, user, reason, given, approval_ref) -> str:
        with transaction.atomic():
            application, _ = core.lock(application.pk)
            outcome = act(action, application, user, reason, given)
            if outcome != "unchanged" and approval_ref:
                core.record(
                    application,
                    "existing_mailbox_command",
                    {"action": action, "approval_ref": approval_ref},
                    f"user:{user.pk}",
                    actor_type="staff",
                )
        return outcome
