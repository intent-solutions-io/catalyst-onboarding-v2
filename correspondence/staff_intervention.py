"""Staff review of specific clarification and paused correspondence records."""

from django.core import signing
from django.db import transaction
from django.db.models import F, Q

from applications.identity import email_key
from applications.models import Application, ApplicationEvent, Stage, TERMINAL_STAGES
from config import authority
from config.backup import RESTORE_HOLD
from workflow.models import AutomationPause
from workflow.onboarding_receipts import digest

from . import processing
from .association import PROVED, from_matches
from .common import Refused, actor_ref, require
from .models import (
    ApprovedMessage,
    InboundMessage,
    OutboundMessage,
    Question,
    StaffItem,
)
from .rendering import canonical_digest
from .staff_items import (
    IDENTITY_HOLDS,
    PROTECTIVE_REASONS,
    REOWN_EVENT,
    event,
    open_item,
    reply_unowned,
)


SALT = "correspondence.clarification-review.v1"
ACK = "staff_clarification_acknowledged"
REOPEN_SALT = "correspondence.paused-review.v1"


def reopen_binding(message, user):
    """Only a stranded legacy review. Reopening supplies no evidence of an answer."""
    from .messages import verified_address

    app = message.application
    if (
        not app
        or app.stage not in (Stage.AGREEMENTS, Stage.ACTIVE)
        or not app.contact_verified_at
        or app.email_key.startswith("erased:")
        or message.status != "awaiting_processing"
        or message.classification != "human"
        or message.trust_decision not in ("trusted", "staff_associated", PROVED)
        or message.auth_evidence in ("fail", "conflict")
        or message.identity_state != "established"
        or not message.original_sha256
        or not message.derived_text.strip()
        or message.derived_text_sha256 != processing.text_sha256(message.derived_text)
        or message.question_links.exists()
    ):
        return None
    pause = AutomationPause.objects.filter(
        subject_type="application",
        subject_id=app.public_ref,
        actor_ref__startswith="user:",
    ).first()
    if (
        not pause
        or not from_matches([message.from_normalized], verified_address(app))
        or (
            message.trust_decision == "trusted"
            and not message.from_matches_verified_address
        )
        or (
            message.trust_decision == "staff_associated"
            and not app.events.filter(
                kind="inbound_associated_by_staff",
                actor_type=ApplicationEvent.ActorType.STAFF,
                data__message=str(message.public_id),
            ).exists()
        )
        or (
            message.trust_decision == PROVED
            and not app.events.filter(
                kind="address_retention_confirmed",
                data__released__contains=str(message.public_id),
            ).exists()
        )
        or app.events.filter(
            kind=REOWN_EVENT, data__message=str(message.public_id)
        ).exists()
        or app.withdrawals.exists()
        or app.address_changes.exists()
        or app.staff_items.filter(
            status="open", reason_code__in=(*PROTECTIVE_REASONS, *IDENTITY_HOLDS)
        ).exists()
        or AutomationPause.objects.filter(
            subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
        ).exists()
        or not reply_unowned(message)
    ):
        return None
    # A second review, even one since resolved, rules out another reopening.
    try:
        previous = StaffItem.objects.select_related("resolution").get(
            reason_code="reply_needs_review", dedupe_key=f"inbound:{message.public_id}"
        )
    except StaffItem.DoesNotExist, StaffItem.MultipleObjectsReturned:
        return None
    resolution = getattr(previous, "resolution", None)
    if (
        previous.application_id != app.pk
        or previous.status != "resolved"
        or not resolution
        or resolution.resolution_code != "answered_by_agent"
        or resolution.resolved_by != authority.actor_ref("correspondence")
        or resolution.effects != {}
    ):
        return None
    return {
        "previous": str(previous.public_id),
        "message": str(message.public_id),
        "actor": actor_ref(user),
        "binding": digest(
            [
                str(app.public_ref),
                app.stage,
                app.email_key,
                pause.pk,
                message.trust_decision,
                message.original_sha256,
                message.derived_text_sha256,
                message.derivation_version,
                message.redaction_version,
            ]
        ),
    }


def _locked_review(message_id, user, token, salt):
    require(user, "confirm_question_outcome")
    try:
        shown = signing.loads(token, salt=salt, max_age=900)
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
    return app, message, shown


@transaction.atomic
def reopen_review(message_id, user, token):
    """Restore the missing D4 review on request without resuming automation or settling mail."""
    app, message, shown = _locked_review(message_id, user, token, REOPEN_SALT)
    current = reopen_binding(message, user)
    if current is None or current != shown:
        raise Refused("review_changed")
    require(user, "confirm_question_outcome")
    item = open_item(
        "reply_needs_review", f"inbound:{message.public_id}", application=app
    )
    event(
        app,
        REOWN_EVENT,
        {**current, "item": str(item.public_id)},
        actor_type=ApplicationEvent.ActorType.STAFF,
        actor_ref=actor_ref(user),
    )


def scoped_item(message):
    """Select the protected form independently of whether its current evidence qualifies."""
    if (
        not message.application_id
        or not message.approved_message_id
        or message.approved_message.kind != ApprovedMessage.Kind.QUESTION
    ):
        return None
    if message.trust_decision == PROVED:
        return None  # admitted on the applicant's own two-mailbox proof; a person confirms it on the ordinary form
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
    app, message, shown = _locked_review(message_id, user, token, SALT)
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
