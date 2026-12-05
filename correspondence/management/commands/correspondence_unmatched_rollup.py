"""Re-file the open `unmatched` staff items by the 9kg.106 rule (dry run unless --apply).

The operator command applies the existing filing rule and identifies itself on each resolution:

- the message's sender is the address of exactly one open application: the message is attached to that case
  (`unmatched_known_applicant`, one item there for review) and the old item is resolved `attached_to_applicant`;
- otherwise: the message stays held as `unmatched`, the old item is resolved `rolled_into_digest`, and the one rolling
  `unmatched_mail_digest` item stays open for review.

Refused unless the `file_unmatched_mail` action is live (config.authority). Prints counts only, never an address.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from applications.models import ApplicationEvent
from accounts import principals
from correspondence.inbound import UNMATCHED_DIGEST, known_applicant
from correspondence.models import InboundMessage, StaffItem
from correspondence.staff_items import open_item, resolve_item

ACTOR = "operator_command:correspondence_unmatched_rollup"


class Command(BaseCommand):
    help = "Re-file open unmatched staff items by the 9kg.106 rule (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, apply=False, **options):
        if apply and not principals.delegated("file_unmatched_mail"):
            raise CommandError("file_unmatched_mail is not live (config.authority)")
        counts = {
            "attached_to_applicant": 0,
            "rolled_into_digest": 0,
            "message_missing": 0,
        }
        for item in StaffItem.objects.filter(
            status=StaffItem.Status.OPEN, reason_code="unmatched"
        ).order_by("pk"):
            public_id = (
                item.dedupe_key.split(":", 1)[1]
                if item.dedupe_key.startswith("inbound:")
                else ""
            )
            message = (
                InboundMessage.objects.filter(public_id=public_id).first()
                if public_id
                else None
            )
            if message is None:
                counts["message_missing"] += 1
                continue
            application = known_applicant(message)
            code = (
                "attached_to_applicant"
                if application is not None
                else "rolled_into_digest"
            )
            counts[code] += 1
            if not apply:
                continue
            with transaction.atomic():
                item = StaffItem.objects.select_for_update().get(pk=item.pk)
                if item.status != StaffItem.Status.OPEN:
                    continue
                if not principals.delegated("file_unmatched_mail"):
                    raise CommandError("file_unmatched_mail delegation revoked")
                if application is not None:
                    InboundMessage.objects.filter(pk=message.pk).update(
                        application_id=application.pk,
                        exception_reason="unmatched_known_applicant",
                    )
                    open_item(
                        "unmatched_known_applicant",
                        f"inbound:{message.public_id}",
                        application=application,
                    )
                else:
                    open_item(*UNMATCHED_DIGEST)
                resolve_item(
                    item,
                    code=code,
                    actor_ref=ACTOR,
                    note="9kg.106: unmatched mail filed by rule.",
                    actor_type=ApplicationEvent.ActorType.SYSTEM,
                )
        self.stdout.write(f"{'applied' if apply else 'dry run'}: {counts}")
