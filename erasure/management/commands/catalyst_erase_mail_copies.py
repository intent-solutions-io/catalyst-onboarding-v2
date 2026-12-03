"""Delete an erased person's mail copies through the worker (bead asa).

    manage.py catalyst_erase_mail_copies --subject <public reference> --address <the person's address>
    manage.py catalyst_erase_mail_copies --subject <public reference> --status

Run by the owner (connected as the owner role, like the other setup commands; the retention login may not write the
ledger). The first form checks that the application with that public reference is erased (its identity key is the
erasure tombstone), then queues one `erase_mail_copies` action carrying only a keyed digest of the address
(correspondence.erasure_mail). The address typed here is never stored or printed. The worker, the only process that may
open the mailbox, deletes the matching copies from the filed-sent and collected folders. `--status` prints the action's
state and its counts. Once it reads `done`, record each owed handoff with the retention login, as for any provider:
`catalyst_erase --subject <ref> --handoff mail_sent --completed-on <date>` (and `mail_inbox`).
Prints one JSON line; exit 0 on success, 1 when refused.
"""

import json
import uuid

from django.core.management.base import BaseCommand

from applications.models import Application
from config import runtime
from correspondence import erasure_mail
from workflow.models import PendingAction


class Command(BaseCommand):
    help = "Queue the deletion of an erased person's mail copies by the worker, or show its state."

    def add_arguments(self, parser):
        parser.add_argument(
            "--subject", required=True, help="the erased application's public reference"
        )
        parser.add_argument(
            "--address",
            default="",
            help="the person's address (never stored or printed)",
        )
        parser.add_argument(
            "--status", action="store_true", help="show the deletion's state"
        )

    def refuse(self, code):
        self.stderr.write(f"mail erasure refused: {code}")
        raise SystemExit(1)

    def handle(self, *args, subject, address, status, **options):
        if runtime.process_kind() in runtime.ENFORCED_KINDS:
            self.refuse("not_a_management_process")
        try:
            subject = str(uuid.UUID(subject))
        except ValueError:
            self.refuse("malformed_request")
        if bool(address) == bool(status):
            self.refuse("give_either_address_or_status")
        if status:
            action = PendingAction.objects.filter(
                kind=erasure_mail.KIND, subject_id=subject
            ).first()
            if action is None:
                self.refuse("not_queued")
            self.stdout.write(
                json.dumps(
                    {
                        "subject": subject,
                        "state": action.status,
                        "result": action.last_error,
                        "attempts": action.attempts,
                    },
                    sort_keys=True,
                )
            )
            return
        application = Application.objects.filter(public_ref=subject).first()
        if application is None or not application.email_key.startswith("erased:"):
            self.refuse(
                "not_erased"
            )  # only an erased person's copies are deleted this way
        try:
            action = erasure_mail.queue(subject, address)
        except ValueError:
            self.refuse("not_an_email_address")
        self.stdout.write(
            json.dumps(
                {"status": "queued", "subject": subject, "state": action.status},
                sort_keys=True,
            )
        )
