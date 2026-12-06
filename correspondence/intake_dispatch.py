"""Durable dispatch boundary shared by the first receipt and contact-verification email."""

from django.db.models.functions import Now

from .models import OutboundMessage
from workflow.models import PendingAction

UNCERTAIN = "intake_mail_acceptance_unknown"


def may_have_dispatched(claim):
    return OutboundMessage.objects.filter(pending_action_id=claim.id).exists()


def previous_result(claim, application, recipient, templates, success_kind):
    """Only a matching attempt and committed success event can settle a stale queue."""
    attempts = OutboundMessage.objects.filter(pending_action_id=claim.id)
    recorded = application.events.filter(
        kind=success_kind, actor_type="system", actor_ref=f"pending_action:{claim.id}"
    )
    verified = attempts.filter(
        application=application,
        recipient=recipient,
        template_key__in=templates,
        status="accepted",
        sent_at__isnull=False,
    ).values_list("attempt_number", flat=True)
    if any(recorded.filter(data__attempt=n).exists() for n in verified):
        return PendingAction.Status.DONE, "intake_mail_already_accepted"
    if attempts.exists() or recorded.exists():
        # Historical 'failed' attempts did not record the SMTP phase. An incomplete
        # receipt or a success event alone is likewise sufficient to prevent replay.
        return PendingAction.Status.UNCERTAIN, UNCERTAIN
    return None


def mark_uncertain(claim, handler):
    OutboundMessage.objects.filter(pending_action_id=claim.id, status="sending").update(
        status="unknown"
    )
    handler.record(claim, UNCERTAIN, {"attempt": claim.attempt})


def record_acceptance(attempt):
    if (
        OutboundMessage.objects.filter(pk=attempt.pk, status="sending").update(
            status="accepted", sent_at=Now()
        )
        != 1
    ):
        raise RuntimeError("intake_mail_reservation_changed")
