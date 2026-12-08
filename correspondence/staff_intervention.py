"""Acknowledge an exact clarification review without resolving the applicant's reply."""

from django.core import signing
from django.db import transaction
from django.db.models import F, Q

from applications.identity import email_key
from applications.models import Application, ApplicationEvent, TERMINAL_STAGES
from config.backup import RESTORE_HOLD
from workflow.models import AutomationPause
from workflow.onboarding_receipts import digest

from . import processing
from .common import Refused, actor_ref, require
from .models import (
    ApprovedMessage,
    InboundMessage,
    OutboundMessage,
    Question,
    StaffItem,
)
from .rendering import canonical_digest
from .staff_items import PROTECTIVE_REASONS, event


SALT = "correspondence.clarification-review.v1"
ACK = "staff_clarification_acknowledged"


def scoped_item(message):
    """Select the protected form independently of whether its current evidence qualifies."""
    if (
        not message.application_id
        or not message.approved_message_id
        or message.approved_message.kind != ApprovedMessage.Kind.QUESTION
    ):
        return None
    if (
        message.trust_decision == "staff_associated"
        and message.application.events.filter(
            kind="inbound_associated_by_staff",
            actor_type=ApplicationEvent.ActorType.STAFF,
            data__message=str(message.public_id),
        ).exists()
    ):
        return None  # The decision-maker already admitted this exact reply under D3.
    return StaffItem.objects.filter(
        application_id=message.application_id,
        reason_code="reply_needs_review",
        status="open",
        dedupe_key=f"inbound:{message.public_id}",
    ).first()


def accepted_question(message):
    if not message.approved_message_id:
        return None
    return ApprovedMessage.objects.filter(
        pk=message.approved_message_id,
        application_id=message.application_id,
        kind=ApprovedMessage.Kind.QUESTION,
        template_version__secret_bearing=False,
        disposition=ApprovedMessage.Disposition.ACCEPTED_BY_SERVER,
        attempts__application_id=message.application_id,
        attempts__status=OutboundMessage.Status.ACCEPTED_BY_SERVER,
        attempts__recipient=F("recipient"),
        attempts__rendered_sha256=F("content_sha256"),
    ).first()


def _question_snapshot(app, frozen, links):
    by_question = {link.question_id: link for link in links}
    if not any(link.state == "pending" for link in links):
        return None
    snapshot = []
    for question in Question.objects.filter(
        message_links__approved_message=frozen
    ).order_by("pk"):
        link = by_question.pop(question.pk, None)
        if (
            question.application_id != app.pk
            or question.approval_state != Question.Approval.APPROVED
            or (link.state if link else None, question.status)
            not in (
                ("pending", Question.Status.REPLY_PENDING),
                ("void_withdrawn", Question.Status.WITHDRAWN),
                # Collection only attaches questions that were answerable at receipt.
                (None, Question.Status.WITHDRAWN),
                (None, Question.Status.SATISFIED),
            )
        ):
            return None
        snapshot.append(
            [
                str(question.public_id),
                question.text,
                question.status,
                link.state if link else None,
                link.outcome if link else None,
            ]
        )
    if by_question:  # A reply link was outside the frozen set.
        return None
    return snapshot


def review_binding(message, links, frozen, user):
    app = message.application
    if (
        not app
        or app.stage in TERMINAL_STAGES
        or not app.contact_verified_at
        or app.email_key.startswith("erased:")
        or message.status != "awaiting_processing"
        or message.classification != "human"
        or message.trust_decision != "trusted"
        or message.derived_text_sha256 != processing.text_sha256(message.derived_text)
        or not message.from_matches_verified_address
        or email_key(message.from_normalized) != app.email_key
        or not frozen
        or email_key(frozen.recipient) != app.email_key
        or canonical_digest(frozen.frozen_subject, frozen.frozen_body)
        != frozen.content_sha256
    ):
        return None
    questions = _question_snapshot(app, frozen, links)
    if not questions:
        return None
    item = scoped_item(message)
    if (
        not item
        or app.staff_items.filter(
            status="open", reason_code__in=PROTECTIVE_REASONS
        ).exists()
        or AutomationPause.objects.filter(
            Q(subject_type="application", subject_id=app.public_ref)
            | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
        ).exists()
    ):
        return None
    return {
        "item": str(item.public_id),
        "actor": actor_ref(user),
        "binding": digest(
            [
                str(app.public_ref),
                app.stage,
                app.email_key,
                str(message.public_id),
                message.derived_text_sha256,
                message.derivation_version,
                message.redaction_version,
                frozen.content_sha256,
                questions,
            ]
        ),
    }


@transaction.atomic
def record_review(message_id, user, token, outcomes=None, note=""):
    require(user, "confirm_question_outcome")
    try:
        shown = signing.loads(token, salt=SALT, max_age=900)
    except signing.BadSignature as exc:
        raise Refused("review_expired_or_invalid") from exc
    application_id = InboundMessage.objects.values_list(
        "application_id", flat=True
    ).get(pk=message_id)
    if not application_id:
        raise Refused("review_changed")
    app = Application.objects.select_for_update().get(pk=application_id)
    message = InboundMessage.objects.select_for_update().get(pk=message_id)
    if message.application_id != app.pk:
        raise Refused("review_changed")
    message.application = app
    links = list(
        message.question_links.select_for_update()
        .select_related("question")
        .order_by("question_id")
    )
    current = review_binding(message, links, accepted_question(message), user)
    if current is None or current != shown:
        raise Refused("review_changed")
    if (
        not StaffItem.objects.select_for_update()
        .filter(public_id=current["item"], status="open")
        .exists()
    ):
        raise Refused("review_changed")
    require(user, "confirm_question_outcome")
    if not app.events.filter(kind=ACK, data=current).exists():
        event(
            app,
            ACK,
            current,
            actor_type=ApplicationEvent.ActorType.STAFF,
            actor_ref=actor_ref(user),
        )
    if outcomes is not None:
        processing.confirm_question_outcome(
            message_id,
            outcomes,
            user,
            note=note,
            expected_digest=message.derived_text_sha256,
        )
