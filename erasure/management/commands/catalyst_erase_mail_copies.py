"""Inventory a captured mailbox identity; separately record one reviewed owner decision."""

import json
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from applications.models import ApplicationEvent
from config import runtime
from correspondence import erasure_mail as mail
from workflow.models import PendingAction


class Command(BaseCommand):
    help = "Request a read-only inventory page, approve the exact reviewed UID, hold the subject, or show status."

    def add_arguments(self, parser):
        parser.add_argument("--subject", required=True)
        parser.add_argument("--request", help="Signed erasure intent digest")
        identity = parser.add_mutually_exclusive_group()
        identity.add_argument(
            "--address", default="", help="Previously captured identity; never printed"
        )
        identity.add_argument(
            "--address-file",
            help="Read the identity from a restricted file without placing it in command history",
        )
        parser.add_argument(
            "--reconcile",
            type=int,
            help="Read-only check of a previously attempted approved decision ID",
        )
        parser.add_argument("--status", action="store_true")
        parser.add_argument(
            "--scope-id",
            type=int,
            help="Retire an exact stored lookup scope under its subject/request even during restore",
        )
        parser.add_argument("--folder", choices=["inbox", "sent"])
        parser.add_argument(
            "--scan-ref",
            default="initial",
            help="New bounded reference for a separately requested rescan",
        )
        parser.add_argument(
            "--previous",
            type=int,
            default=0,
            help="Previous inventory page for a continuation",
        )
        parser.add_argument("--after", type=int, default=0)
        parser.add_argument("--inventory-id", type=int)
        parser.add_argument("--uid", type=int)
        parser.add_argument(
            "--approve",
            help="Exact binding from the reviewed inventory; reviewer examined the complete message and established single-subject scope and release of holds",
        )
        parser.add_argument(
            "--review", help="Restricted JSON decision record for this exact binding"
        )
        parser.add_argument(
            "--retire",
            action="store_true",
            help="Remove the lookup tag when its authorized operational purpose ends",
        )
        parser.add_argument("--hold", action="store_true")
        parser.add_argument(
            "--approval-ref", help="Attributable primary case-specific decision"
        )

    def handle(
        self,
        *args,
        subject,
        request,
        address,
        address_file,
        scope_id,
        status,
        folder,
        after,
        previous,
        scan_ref,
        inventory_id,
        reconcile,
        uid,
        approve,
        hold,
        retire,
        review,
        approval_ref,
        **opts,
    ):
        if runtime.process_kind() in runtime.ENFORCED_KINDS:
            raise CommandError("not_a_management_process")
        try:
            subject = str(uuid.UUID(subject))
        except ValueError:
            raise CommandError("malformed_request") from None
        if status:
            actions = PendingAction.objects.filter(
                kind=mail.KIND, subject_id=subject
            ).order_by("id")
            pages = ApplicationEvent.objects.filter(
                application__public_ref=subject, kind=mail.INVENTORY
            ).order_by("id")
            self.stdout.write(
                json.dumps(
                    {
                        "actions": list(
                            actions.values("id", "status", "last_error", "attempts")
                        ),
                        "inventories": list(pages.values("id", "data")),
                        "scopes": list(
                            mail.MailErasureScope.objects.filter(
                                subject_ref=subject
                            ).values("id", "request_ref")
                        ),
                        "decisions": list(
                            mail.MailErasureDecision.objects.filter(
                                scope__subject_ref=subject
                            ).values(
                                "id",
                                "scope_id",
                                "inventory_id",
                                "uid",
                                "decision",
                                "binding",
                                "evidence_sha256",
                                "approval_ref",
                            )
                        ),
                    }
                )
            )
            return
        try:
            if sum(bool(i) for i in (folder, approve, hold, retire, reconcile)) != 1:
                raise mail.Refused("choose_inventory_approval_or_hold")
            if scope_id and not retire:
                raise mail.Refused("scope_id_for_retirement_only")
            if retire and scope_id:
                scope = mail.MailErasureScope.objects.filter(
                    pk=scope_id, subject_ref=subject, request_ref=request
                ).first()
                if not scope:
                    raise mail.Refused("scope_missing")
            elif reconcile:
                prior = (
                    mail.MailErasureDecision.objects.select_related("scope")
                    .filter(
                        pk=reconcile,
                        decision="approve",
                        scope__subject_ref=subject,
                        scope__request_ref=request,
                    )
                    .first()
                )
                if not prior:
                    raise mail.Refused("approval_missing")
                scope = prior.scope
            else:
                if address_file:
                    with Path(address_file).open("rb") as source:
                        raw = source.read(1025)
                    if len(raw) > 1024:
                        raise mail.Refused("invalid_identity")
                    address = raw.decode("utf-8").strip()
                scope = mail.scope_for(subject, request, address)
            if reconcile:
                row = mail.reconcile(scope, reconcile, scan_ref)
            elif folder:
                row = mail.inventory(scope, folder, after, previous, scan_ref)
            elif hold or retire:
                row = mail.decide(scope, "hold" if hold else "retire", approval_ref)
            else:
                event = ApplicationEvent.objects.filter(
                    pk=inventory_id,
                    kind=mail.INVENTORY,
                    application__public_ref=subject,
                ).first()
                if not review:
                    raise mail.Refused("case_specific_review_incomplete")
                with Path(review).open("rb") as source:
                    body = source.read(8193)
                if len(body) > 8192:
                    raise mail.Refused("review_record_too_large")
                row = mail.decide(
                    scope,
                    "approve",
                    approval_ref,
                    event=event,
                    uid=uid or 0,
                    binding=approve,
                    review=json.loads(body),
                )
        except mail.journal.JournalError:
            raise CommandError("journal_unavailable") from None
        except (mail.Refused, ValueError) as exc:
            raise CommandError(
                str(exc) if isinstance(exc, mail.Refused) else "invalid_identity"
            ) from None
        self.stdout.write(
            json.dumps({"id": row.pk, "status": getattr(row, "status", "held")})
        )
