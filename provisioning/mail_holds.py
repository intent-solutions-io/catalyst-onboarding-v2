"""Message-scoped evidence for automatic provisioning (owner decision in document 023)."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from accounts.models import User
from applications.models import Application, ApplicationEvent, Stage
from assessments.decisions import can_clear_mailbox_hold
from assessments.agent_reply import keyword_escalation
from correspondence import reply_review
from correspondence.common import Refused, actor_ref
from correspondence.models import InboundMessage
from correspondence.staff_items import blocking_items, event

CLEARANCE = "mailbox_message_hold_cleared"
JUSTIFICATIONS = {
    "program_logistics": "It concerns program logistics only.",
    "technical_followup": "It concerns an informational technical follow-up only.",
}


# dy7.9.2: the reply columns the hold decision reads (reply_review.reviewable and routine_text, and _proof).
REVIEW_FIELDS = (
    "public_id",
    "application_id",
    "status",
    "classification",
    "trust_decision",
    "identity_state",
    "from_matches_verified_address",
    "from_normalized",
    "truncated",
    "omitted_parts",
    "attachments",
    "redactions",
    "auto_markers",
    "derived_text",
    "derived_text_sha256",
    "derivation_version",
    "redaction_version",
)


def _proof(message, item):
    return {
        "message": str(message.public_id),
        "item": str(item.public_id),
        "digest": message.derived_text_sha256,
        "derivation": message.derivation_version,
        "redaction": message.redaction_version,
    }


@transaction.atomic
def clear(
    application_ref,
    message_ref,
    item_ref,
    digest,
    justification,
    user,
    *,
    version,
    source_hash,
):
    # Re-read the current permission and identity, not a cached permission from page display.
    if not user or not user.is_authenticated:
        raise PermissionDenied
    user = User.objects.get(pk=user.pk)
    if not can_clear_mailbox_hold(user):
        raise PermissionDenied
    application = Application.objects.select_for_update().get(
        public_ref=application_ref
    )
    message = (
        InboundMessage.objects.select_for_update()
        .filter(public_id=message_ref, application=application)
        .first()
    )
    if (
        application.stage not in (Stage.AGREEMENTS_COMPLETE, Stage.PROVISIONING)
        or not message
        or not reply_review.reviewable(message, application)
        or message.derived_text_sha256 != digest
        or version != f"{message.derivation_version}.{message.redaction_version}"
        or (
            message.auto_markers.get("full_plain_reply") is not True
            and (not message.original_sha256 or source_hash != message.original_sha256)
        )
        or message.status != InboundMessage.Status.AWAITING_PROCESSING
        or keyword_escalation(message.derived_text)
        or justification not in JUSTIFICATIONS
    ):
        raise Refused("message_clearance_not_available")
    # Only this open personal-answer item can be cleared. A newly opened item gets a new UUID.
    item = (
        reply_review.clearable_items(application, message)
        .select_for_update()
        .filter(public_id=item_ref)
        .first()
    )
    if not item:
        raise Refused("message_hold_changed")
    proof = _proof(message, item)
    if not application.events.filter(
        kind=CLEARANCE,
        actor_type=ApplicationEvent.ActorType.STAFF,
        data__contains=proof,
    ).exists():
        event(
            application,
            CLEARANCE,
            {
                **proof,
                "justification": justification,
                "source": "collector"
                if message.auto_markers.get("full_plain_reply") is True
                else "original_verified",
            },
            actor_type=ApplicationEvent.ActorType.STAFF,
            actor_ref=actor_ref(user),
        )


def problem(application, *, handling=None):
    """Call under the application lock at automatic effect boundaries. Unknowns hold."""
    if application.withdrawals.filter(
        state__in=("pending", "sent", "uncertain", "expired")
    ).exists():
        return "withdrawal_pending"
    open_items = blocking_items(application).exclude(
        reason_code="provisioning_auto_release_refused"
    )
    if handling:
        reason, request_ref = handling
        open_items = open_items.exclude(
            reason_code=reason, dedupe_key=f"provisioning:{request_ref}"
        )
    items = list(open_items)
    if any(
        item.reason_code
        not in (reply_review.REVIEW, reply_review.OUTSIDE, reply_review.OPERATIONAL)
        for item in items
    ):
        return "staff_item_open"
    by_message = {}
    for item in items:
        by_message.setdefault(item.dedupe_key, []).append(item)
    # Between collection and processing there may be no staff item yet. Recheck those
    # messages as well as every open item, including after a worker restart.
    messages = application.inbound_messages.filter(
        status=InboundMessage.Status.AWAITING_PROCESSING
    ).only(*REVIEW_FIELDS)  # dy7.9.2: never the headers or the sender's raw address
    for message in messages:
        related = by_message.pop(f"inbound:{message.public_id}", [])
        if not reply_review.reviewable(message, application):
            return "staff_item_open"
        for item in related:
            if item.reason_code == reply_review.OPERATIONAL:
                if (
                    not reply_review.routine_text(message)
                    or not message.agent_replies.filter(
                        application=application,
                        staff_item_id=item.pk,
                        status="escalated",
                        code="operational_blocker",
                        text_sha256=message.derived_text_sha256,
                        provenance__mail_hold_cause="answer_daily_cap",
                    ).exists()
                ):
                    return "staff_item_open"
                continue
            if reply_review.routine_text(message) and (
                item.reason_code == reply_review.REVIEW
                or (
                    item.reason_code == reply_review.OUTSIDE
                    and reply_review.outside_reply(application, message)
                    .filter(staff_item_id=item.pk)
                    .exists()
                )
            ):
                continue
            if not application.events.filter(
                kind=CLEARANCE,
                actor_type=ApplicationEvent.ActorType.STAFF,
                data__contains=_proof(message, item),
            ).exists():
                return "staff_item_open"
        if not related and not reply_review.routine_text(message):
            return "staff_item_open"
    return "staff_item_open" if by_message else ""
