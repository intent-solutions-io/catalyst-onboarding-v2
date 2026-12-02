"""039 slice G (t1x.8): an applicant moves their case to a new email address, confirmed from both sides.

A reply from an address other than the verified one is held as `sender_mismatch` (016 C3). With slice G live, Bob
(`agent:bob:address_change`) also starts a confirmation:

1. a message to the **verified** address asking the applicant to confirm, by replying from that address, that the
   other address is theirs;
2. a message to the **new** address asking for a reply. Its Message-ID reaches only that mailbox, so a reply threaded
   to it proves the sender receives mail there; a forged From line cannot.

The case trusts the new address only when both arrive: a trusted reply from the verified address with confirming words
(and no denying ones), and a reply from the new address threaded to the second message. Then `verified_address`
returns the new address, the held reply (and any other reply held from that address) is released through the
collector's own step, and the `sender_mismatch` item is resolved. A denial, contradictory words, or no confirmation
within `CATALYST_ADDRESS_CHANGE_DAYS` ends in a Tier 3 `identity_conflict` item with the facts and a recommendation; a
person decides. One signal is never enough.

Bounds: one pending change per application, at most `MAX_CHANGES` per application, none while paused, closed, with an
open hard bounce, or before contact is verified. Idempotent per held message (one change, one pair of messages).
"""

import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Now
from django.utils import timezone

from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from config import authority
from workflow.models import AutomationPause

from . import association
from .models import (
    AddressChange,
    ApprovedMessage,
    InboundMessage,
    Question,
    StaffItem,
    StaffMessageDraft,
)
from .staff_items import event, hard_bounce_open, open_item, resolve_item

ACTOR = authority.actor_ref("address_change")
CONFLICT_ITEM = "identity_conflict"
CONFIRMED_RESOLUTION = "address_change_confirmed"
MAX_CHANGES = 2
CONFIRM = re.compile(
    r"\b(yes|yep|yeah|confirm(?:ed|ing)?|that'?s (?:me|mine|my (?:address|email))|it'?s (?:me|mine)"
    r"|(?:both|the other)(?: addresses?| one)? (?:is|are) mine|is mine|are mine|belongs to me)\b",
    re.IGNORECASE,
)
DENY = re.compile(
    r"\b(not mine|not me|isn'?t mine|is not mine|isn'?t me|don'?t recogni[sz]e|do not recogni[sz]e"
    r"|didn'?t send|did not send|never sent|someone else|not my (?:address|email))\b",
    re.IGNORECASE,
)
SIGNATURE = (
    "\n\nKind regards,\nBob\nOnboarding agent, Intent Solutions\n\n"
    "Bob is Intent Solutions' automated onboarding agent. Anything Bob cannot answer from our published program "
    "information goes to a person."
)


def days() -> int:
    return int(getattr(settings, "CATALYST_ADDRESS_CHANGE_DAYS", 14))


def confirmed_address(application) -> str | None:
    """The address the latest confirmed change moved the case to, or None."""
    change = (
        AddressChange.objects.filter(
            application=application, state=AddressChange.State.CONFIRMED
        )
        .select_related("held_message")
        .order_by("-resolved_at", "-id")
        .first()
    )
    return change.held_message.from_address if change else None


def challenge_allows(message) -> bool:
    """The P2 sender's recipient re-check (outbound): the one message sent to the new address of a pending change."""
    return AddressChange.objects.filter(
        new_address_challenge=message,
        state=AddressChange.State.PENDING,
        held_message__from_address=message.recipient,
    ).exists()


def _freeze(application, recipient, subject, body):
    from .outbound import enqueue_send
    from .rendering import canonical_digest

    digest = canonical_digest(subject, body)
    draft = StaffMessageDraft.objects.create(
        application=application,
        author=ACTOR,
        subject=subject,
        body=body,
        recipient=recipient,
        content_sha256=digest,
    )
    message = ApprovedMessage.objects.create(
        kind=ApprovedMessage.Kind.STAFF_MESSAGE,
        application=application,
        recipient=recipient,
        frozen_subject=subject,
        frozen_body=body,
        content_sha256=digest,
        authorized_by=ACTOR,
        authority=ApprovedMessage.Authority.SYSTEM_POLICY,
        staff_draft=draft,
    )
    enqueue_send(message, 0)
    return message


def start(message, application):
    """Inside the collector's transaction with the application locked, for a reply just held as `sender_mismatch`.
    Returns the change (new or existing for this message), or None when slice G may not act here."""
    from .messages import verified_address

    existing = AddressChange.objects.filter(held_message=message).first()
    if existing is not None:
        return existing
    if not authority.permitted("challenge_new_address"):
        return None
    if application.stage in TERMINAL_STAGES or hard_bounce_open(application):
        return None
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        return None
    message = InboundMessage.objects.get(pk=message.pk)
    verified = verified_address(application)
    if (
        message.classification != "human"
        or not message.from_address
        or verified is None
    ):
        return None
    if association.from_matches([message.from_address], verified):
        return None
    changes = AddressChange.objects.filter(application=application)
    if (
        changes.filter(state=AddressChange.State.PENDING).exists()
        or changes.count() >= MAX_CHANGES
    ):
        return None
    name = (
        (application.display_name or "").split()[0] if application.display_name else ""
    )
    greeting = f"Hello {name}," if name else "Hello,"
    asked = _freeze(
        application,
        verified,
        "Please confirm another email address",
        f"{greeting}\n\nI'm Bob, Intent Solutions' onboarding agent. We received a message about your request from "
        f"another address: {message.from_address}\n\nTo keep your request secure we only act on messages from the "
        "address you applied with. If that other address is yours and you would like us to use it, please reply to "
        "this email from this address and say so. If it is not yours, please reply and tell us; we will not use it."
        + SIGNATURE,
    )
    challenge = _freeze(
        application,
        message.from_address,
        "Please confirm this email address",
        f"{greeting}\n\nI'm Bob, Intent Solutions' onboarding agent. We received a message about your request from "
        "this address. To confirm that this address is yours, please reply to this email from this address. We have "
        "also asked you to confirm from the address you applied with; we use this one only when both replies arrive."
        + SIGNATURE,
    )
    change = AddressChange.objects.create(
        application=application,
        held_message=message,
        verified_request=asked,
        new_address_challenge=challenge,
        expires_at=timezone.now() + timedelta(days=days()),
    )
    event(
        application,
        "address_change_started",
        {
            "change": str(change.public_id),
            "message": str(message.public_id),
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )
    return change


def observe(message, application, *, trusted: bool) -> bool:
    """Inside the collector's transaction with the application locked, for a person's reply associated with it.
    Records a confirmation or a denial for the pending change. Returns True when the reply was the new address's
    confirmation (the caller files it without a review item)."""
    from .processing import strip_quotes

    change = (
        AddressChange.objects.select_for_update(of=("self",))
        .select_related("held_message")
        .filter(application=application, state=AddressChange.State.PENDING)
        .first()
    )
    if change is None or change.expires_at <= timezone.now():
        return False
    message = InboundMessage.objects.get(pk=message.pk)
    if trusted:
        words = strip_quotes(message.derived_text or "")
        deny, confirm = DENY.search(words), CONFIRM.search(words)
        if deny and confirm:
            conflict(change, "contradictory_reply", message)
        elif deny:
            conflict(change, "denied_by_verified_address", message)
        elif confirm and change.verified_confirmed_at is None:
            AddressChange.objects.filter(pk=change.pk).update(
                verified_confirmed_at=Now()
            )
            _maybe_complete(change.pk, application)
        return False
    if (
        message.approved_message_id == change.new_address_challenge_id
        and association.from_matches(
            [message.from_address] if message.from_address else [],
            change.held_message.from_address,
        )
    ):
        if change.new_confirmed_at is None:
            AddressChange.objects.filter(pk=change.pk).update(new_confirmed_at=Now())
            _maybe_complete(change.pk, application)
        return True
    return False


def _maybe_complete(change_pk, application) -> None:
    change = AddressChange.objects.select_related("held_message").get(pk=change_pk)
    if change.state != AddressChange.State.PENDING or not (
        change.verified_confirmed_at and change.new_confirmed_at
    ):
        return
    AddressChange.objects.filter(
        pk=change.pk, state=AddressChange.State.PENDING
    ).update(state=AddressChange.State.CONFIRMED, resolved_at=Now())
    new_address = change.held_message.from_address
    held = list(
        InboundMessage.objects.filter(
            application=application,
            status=InboundMessage.Status.EXCEPTION,
            exception_reason="sender_mismatch",
            from_normalized=change.held_message.from_normalized,
        ).order_by("pk")
    )
    released = [str(m.public_id) for m in held if _release(m, application, change)]
    event(
        application,
        "address_change_confirmed",
        {
            "change": str(change.public_id),
            "released": released,
            "authority_version": authority.VERSION,
            "new_address_is_held_sender": bool(new_address),
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )


def _release(message, application, change) -> bool:
    """A reply held only because its sender was not yet the verified address goes through the collector's own step."""
    from .inbound import PROCESS_REPLY, admit_trusted_reply
    from workflow.models import PendingAction

    if PendingAction.objects.filter(
        idempotency_key=f"{PROCESS_REPLY}:{message.public_id}"
    ).exists():
        return False
    questions = (
        list(
            Question.objects.select_for_update(of=("self",))
            .filter(message_links__approved_message_id=message.approved_message_id)
            .order_by("id")
        )
        if message.approved_message_id
        else []
    )
    InboundMessage.objects.filter(pk=message.pk).update(
        trust_decision=association.TRUSTED, from_matches_verified_address=True
    )
    admit_trusted_reply(message, application, questions)
    for item in StaffItem.objects.select_for_update(of=("self",)).filter(
        status=StaffItem.Status.OPEN,
        reason_code="sender_mismatch",
        dedupe_key=f"inbound:{message.public_id}",
    ):
        resolve_item(
            item,
            code=CONFIRMED_RESOLUTION,
            actor_ref=ACTOR,
            effects={
                "change": str(change.public_id),
                "message": str(message.public_id),
            },
            actor_type=ApplicationEvent.ActorType.AGENT,
        )
    return True


def conflict(change, reason: str, message=None) -> None:
    """Tier 3: the change stops and a person decides, with the facts, what was tried and a recommendation."""
    if not AddressChange.objects.filter(
        pk=change.pk, state=AddressChange.State.PENDING
    ).update(
        state=AddressChange.State.CONFLICT,
        conflict_reason=reason[:32],
        resolved_at=Now(),
    ):
        return
    application = change.application
    open_item(
        CONFLICT_ITEM, f"address_change:{change.public_id}", application=application
    )
    event(
        application,
        "address_change_conflict",
        {
            "change": str(change.public_id),
            "reason": reason,
            "held_message": str(change.held_message.public_id),
            "reply": str(message.public_id) if message is not None else "",
            "verified_side_confirmed": change.verified_confirmed_at is not None,
            "new_side_confirmed": change.new_confirmed_at is not None,
            "attempted": "asked the verified address to confirm; asked the new address for a threaded reply",
            "recommendation": "keep the verified address; contact the applicant there before trusting another",
            "decision_needed": "whether the other address belongs to the applicant",
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )


def expire_due(limit: int = 100) -> int:
    """From the verification sweep: a change not confirmed in time becomes a Tier 3 conflict. Returns the count."""
    due = list(
        AddressChange.objects.filter(
            state=AddressChange.State.PENDING, expires_at__lte=timezone.now()
        )
        .order_by("expires_at", "id")
        .values_list("pk", "application_id")[:limit]
    )
    n = 0
    for pk, application_id in due:
        with transaction.atomic():
            Application.objects.select_for_update(of=("self",)).get(pk=application_id)
            change = (
                AddressChange.objects.select_for_update(of=("self",))
                .select_related("held_message", "application")
                .get(pk=pk)
            )
            if change.state == AddressChange.State.PENDING:
                conflict(change, "not_confirmed_in_time")
                n += 1
    return n
