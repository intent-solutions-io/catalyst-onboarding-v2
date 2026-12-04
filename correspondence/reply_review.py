"""Evidence for deciding whether an unanswered message still needs a human review (023 §17)."""

import hashlib

from django.db.models import Q

from applications.models import Stage
from .association import from_matches
from .messages import verified_address
from .models import InboundMessage, StaffItem

# Whole messages only. Extra questions, a quoted instruction, attachments or omitted content
# require review. Nothing here authorizes an answer or resolves the underlying staff item.
ROUTINE = frozenset(
    {
        "are there any fees to join the programme at all",
        "thanks",
        "thank you",
        "thank you for the update",
        "thanks for the update",
        "how do i register for the exam",
        "when will i receive my company mailbox",
    }
)
REVIEW = "reply_needs_review"
OUTSIDE = "agent_outside_authority"
OPERATIONAL = "agent_operational_blocker"


def reviewable(message, application):
    return (
        message.application_id == application.pk
        and message.classification == "human"
        and message.trust_decision == "trusted"
        and message.identity_state == "established"
        and message.from_matches_verified_address
        and from_matches([message.from_normalized], verified_address(application))
        and not (
            message.truncated
            or message.omitted_parts
            or message.attachments
            or message.redactions
        )
        and bool(message.derived_text.strip())
        and hashlib.sha256(message.derived_text.encode()).hexdigest()
        == message.derived_text_sha256
        and not message.question_links.filter(state="pending").exists()
    )


def routine_text(message):
    return (
        message.auto_markers.get("full_plain_reply") is True
        and " ".join(message.derived_text.casefold().split()).rstrip(".!?") in ROUTINE
    )


def needs_personal_review(application, message):
    """A checked answer may settle this reply only when the signed case has complete routine mail."""
    return application.stage in (
        Stage.AGREEMENTS_COMPLETE,
        Stage.PROVISIONING,
    ) and not (routine_text(message) and reviewable(message, application))


def review_messages(application):
    if application.stage not in (
        Stage.AGREEMENTS_COMPLETE,
        Stage.PROVISIONING,
    ):
        return []
    return [
        message
        for message in application.inbound_messages.filter(
            status=InboundMessage.Status.AWAITING_PROCESSING
        )
        if clearable_items(application, message).exists()
    ]


def outside_reply(application, message):
    return message.agent_replies.filter(
        application=application,
        status="escalated",
        code="outside_authority",
        text_sha256=message.derived_text_sha256,
    )


def clearable_items(application, message):
    """Items which attest only to this message awaiting a personal answer."""
    ids = outside_reply(application, message).values_list("staff_item_id", flat=True)
    return StaffItem.objects.filter(
        application=application,
        status="open",
        dedupe_key=f"inbound:{message.public_id}",
    ).filter(Q(reason_code=REVIEW) | Q(reason_code=OUTSIDE, pk__in=ids))
