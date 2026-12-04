"""Message-scoped evidence for automatic provisioning (owner decision in document 023)."""

import hashlib

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q

from accounts.models import User
from applications.models import Application, ApplicationEvent, Stage
from assessments.decisions import can_decide
from assessments.agent_reply import keyword_escalation
from correspondence.association import from_matches
from config.authority import AGENT_USERNAME
from correspondence.common import Refused, actor_ref
from correspondence.messages import verified_address
from correspondence.models import InboundMessage, StaffItem
from correspondence.staff_items import blocking_items, event

CLEARANCE = "mailbox_message_hold_cleared"
JUSTIFICATIONS = {
    "program_logistics": "It concerns program logistics only.",
    "technical_followup": "It concerns an informational technical follow-up only.",
}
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


def can_clear(user):
    return bool(user and user.get_username() != AGENT_USERNAME and can_decide(user))


def _reviewable(message, application):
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


def _routine(message):
    return (
        message.auto_markers.get("full_plain_reply") is True
        and " ".join(message.derived_text.casefold().split()).rstrip(".!?") in ROUTINE
    )


def routine_for_release(application, message):
    return _routine(message) and _reviewable(message, application)


def review_messages(application, user):
    if application.stage not in (
        Stage.AGREEMENTS_COMPLETE,
        Stage.PROVISIONING,
    ) or not can_clear(user):
        return []
    return [
        message
        for message in application.inbound_messages.filter(
            status=InboundMessage.Status.AWAITING_PROCESSING
        )
        if clearable_items(application, message).exists()
    ]


def _outside_reply(application, message):
    return message.agent_replies.filter(
        application=application,
        status="escalated",
        code="outside_authority",
        text_sha256=message.derived_text_sha256,
    )


def _proof(message, item):
    return {
        "message": str(message.public_id),
        "item": str(item.public_id),
        "digest": message.derived_text_sha256,
        "derivation": message.derivation_version,
        "redaction": message.redaction_version,
    }


def clearable_items(application, message):
    """Items which attest only to this message awaiting a personal answer."""
    ids = _outside_reply(application, message).values_list("staff_item_id", flat=True)
    return StaffItem.objects.filter(
        application=application,
        status="open",
        dedupe_key=f"inbound:{message.public_id}",
    ).filter(Q(reason_code=REVIEW) | Q(reason_code=OUTSIDE, pk__in=ids))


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
    if not can_clear(user):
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
        or not _reviewable(message, application)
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
        clearable_items(application, message)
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
    if any(item.reason_code not in (REVIEW, OUTSIDE, OPERATIONAL) for item in items):
        return "staff_item_open"
    by_message = {}
    for item in items:
        by_message.setdefault(item.dedupe_key, []).append(item)
    # Between collection and processing there may be no staff item yet. Recheck those
    # messages as well as every open item, including after a worker restart.
    messages = application.inbound_messages.filter(
        status=InboundMessage.Status.AWAITING_PROCESSING
    )
    for message in messages:
        related = by_message.pop(f"inbound:{message.public_id}", [])
        if not _reviewable(message, application):
            return "staff_item_open"
        for item in related:
            if item.reason_code == OPERATIONAL:
                if (
                    not _routine(message)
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
            if _routine(message) and (
                item.reason_code == REVIEW
                or (
                    item.reason_code == OUTSIDE
                    and _outside_reply(application, message)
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
        if not related and not _routine(message):
            return "staff_item_open"
    return "staff_item_open" if by_message else ""
