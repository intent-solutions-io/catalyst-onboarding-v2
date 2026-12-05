"""039 slice G (t1x.8): an applicant moves their case to a new email address, confirmed from both sides.

A reply from an address other than the verified one is held as `sender_mismatch` (016 C3). With slice G live, Bob
(`agent:bob:address_change`) also starts a confirmation, but only for a reply threaded to one of our own Message-IDs,
with no provider failure, from a conservative ASCII address, at a stage before agreements:

1. a message to the **verified** address (`verified_request`) asking the applicant to confirm that the other address
   is theirs, by replying to that message;
2. a message to the **new** address (`new_address_challenge`) asking for a reply to that message.

Each Message-ID reaches only one mailbox, so each side confirms only by a reply **threaded to the message sent to that
side**, with no provider `fail` or `conflict`. An attacker who controls the new address receives only the challenge's
Message-ID: a reply forged as the verified address and threaded to the challenge is not a confirmation, nor is any
other "yes" from the verified address. The verified side must also use confirming words without denying or negated
ones ("can't confirm" is not a confirmation).

When both sides have confirmed, `verified_address` returns the stored `new_address`, every reply held from that
address (the original and the confirmation reply itself) goes through the collector's own step to normal
processing, and the `sender_mismatch` items are resolved. A denial, contradictory words, no confirmation within
`CATALYST_ADDRESS_CHANGE_DAYS`, or a mismatch at a stage from agreements on ends in a Tier 3 `identity_conflict` item
with the facts and a recommendation; a person decides. One signal is never enough.

Bounds: one pending change per application, at most `MAX_CHANGES`, none while closed, with an open hard bounce, or
before contact is verified. Bob's two messages are held by an automation pause like other automated mail. Idempotent
per held message.
"""

import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Now
from django.utils import timezone

from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from accounts import principals
from config import authority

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
CONFIRMATION_REPLY = "address_change_reply"
MAX_CHANGES = 2
# From agreements on, an address carries signing and mailbox consequences: a mismatch there is a person's decision.
LATE_STAGES = ("agreements", "agreements_complete", "provisioning", "active")
BAD_EVIDENCE = ("fail", "conflict")
ADDR_SPEC = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._+-]{0,62}[A-Za-z0-9])?@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\.[A-Za-z]{2,24}"
)
NEGATED = re.compile(
    r"\b(?:can'?t|cannot|can not|don'?t|do not|won'?t|will not|not|never|unable to)\s+(?:\w+\s+){0,2}?"
    r"(?:confirm\w*|say yes|agree)",
    re.IGNORECASE,
)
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


def safe_address(value: str) -> str | None:
    """A conservative ASCII addr-spec (no quoted local part, no comments, no display name), lower-cased domain."""
    value = (value or "").strip()
    if len(value) > 254 or not ADDR_SPEC.fullmatch(value) or ".." in value:
        return None
    local, domain = value.rsplit("@", 1)
    return f"{local}@{domain.lower()}"


def reading(words: str) -> str:
    """`deny`, `contradictory`, `confirm` or `none` for the verified side's own words (quotes already stripped)."""
    negated = NEGATED.search(words)
    remaining = NEGATED.sub(" ", words)
    deny, confirm = DENY.search(words), CONFIRM.search(remaining)
    if deny and confirm:
        return "contradictory"
    if deny:
        return "deny"
    if negated:
        return "none"  # "can't confirm": not a confirmation, and not a denial of the address either
    return "confirm" if confirm else "none"


def confirmed_address(application) -> str | None:
    """The address the latest confirmed change moved the case to, or None."""
    change = (
        AddressChange.objects.filter(
            application=application, state=AddressChange.State.CONFIRMED
        )
        .order_by("-resolved_at", "-id")
        .first()
    )
    return change.new_address if change else None


def is_change_message(message) -> bool:
    """Whether an approved message is one of Bob's address-change messages (held by an automation pause)."""
    return (
        AddressChange.objects.filter(verified_request=message).exists()
        or AddressChange.objects.filter(new_address_challenge=message).exists()
    )


def send_allowed(message, application):
    from django.db.models import Q
    from .messages import verified_address

    return (
        principals.delegated("challenge_new_address")
        and not identity_held(application)
        and application.stage not in (*LATE_STAGES, *TERMINAL_STAGES)
        and AddressChange.objects.filter(
            application=application,
            state=AddressChange.State.PENDING,
            expires_at__gt=Now(),
            verified_request__recipient=verified_address(application),
        )
        .filter(Q(verified_request=message) | Q(new_address_challenge=message))
        .exists()
    )


def challenge_allows(message) -> bool:
    """The P2 sender's recipient re-check (outbound): the one message sent to the new address of a pending change."""
    return AddressChange.objects.filter(
        new_address_challenge=message,
        state=AddressChange.State.PENDING,
        new_address=message.recipient,
    ).exists()


def _freeze(application, recipient, subject, body):
    from .outbound import enqueue_send
    from .rendering import canonical_digest

    # EmailMessage.set_content terminates its plain-text part. Freeze those same bytes for evidence matching.
    body = body.rstrip("\n") + "\n"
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


def _escalate_late(message, application) -> None:
    """A mismatch at a stage from agreements on: no automatic change, a Tier 3 item with the facts instead."""
    key = f"address_mismatch:{message.public_id}"
    if StaffItem.objects.filter(reason_code=CONFLICT_ITEM, dedupe_key=key).exists():
        return
    open_item(CONFLICT_ITEM, key, application=application)
    event(
        application,
        "address_change_escalated",
        {
            "message": str(message.public_id),
            "stage": application.stage,
            "reason": "late_stage",
            "recommendation": "keep the verified address; confirm with the applicant there before any change",
            "decision_needed": "whether the other address belongs to the applicant",
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )


IDENTITY_HOLDS = (
    "identity_conflict",
    "agent_identity_conflict",
    "agent_fraud_or_security",
)


def identity_held(application):
    return StaffItem.objects.filter(
        application=application,
        status=StaffItem.Status.OPEN,
        reason_code__in=IDENTITY_HOLDS,
    ).exists()


@transaction.atomic
def start(message, application):
    """Inside the collector's transaction with the application locked, for a reply just held as `sender_mismatch`.
    Returns the change (new or existing for this message), or None when slice G may not act here."""
    from .messages import verified_address

    application = Application.objects.select_for_update().get(pk=application.pk)
    if identity_held(application):
        return None
    existing = AddressChange.objects.filter(held_message=message).first()
    if existing is not None:
        return existing
    if not principals.delegated("challenge_new_address"):
        return None
    message = InboundMessage.objects.get(pk=message.pk)
    # Only a reply threaded to one of our own Message-IDs (never a subject-only or first-generation association), with
    # no provider failure, starts anything.
    if (
        message.approved_message_id is None
        or message.approved_message.application_id != application.pk
        or message.application_id != application.pk
        or message.classification != "human"
    ):
        return None
    if message.auth_evidence in BAD_EVIDENCE:
        return None
    if application.stage in TERMINAL_STAGES or hard_bounce_open(application):
        return None
    if application.stage in LATE_STAGES:
        _escalate_late(message, application)
        return None
    new_address = safe_address(message.from_address)
    verified = verified_address(application)
    if (
        new_address is None
        or verified is None
        or association.from_matches([new_address], verified)
    ):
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
        f"another address: {new_address}\n\nTo keep your request secure we only act on messages from the address you "
        "applied with. If that other address is yours and you would like us to use it, please reply to this email "
        "and say so. If it is not yours, please reply and tell us; we will not use it."
        + SIGNATURE,
    )
    challenge = _freeze(
        application,
        new_address,
        "Please confirm this email address",
        f"{greeting}\n\nI'm Bob, Intent Solutions' onboarding agent. We received a message about your request from "
        "this address. To confirm that this address is yours, please reply to this email. We have also asked you to "
        "confirm from the address you applied with; we use this one only when both replies arrive."
        + SIGNATURE,
    )
    change = AddressChange.objects.create(
        application=application,
        held_message=message,
        verified_request=asked,
        new_address_challenge=challenge,
        new_address=new_address,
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


def observe(message, application) -> bool:
    """Inside the collector's transaction with the application locked, for a person's reply associated with it.
    Records a confirmation or a denial for the pending change, each only from a reply threaded to the message sent to
    that side. Returns True when the reply was the new address's confirmation: the caller files it as
    `address_change_reply` without a review item and then calls `complete_if_ready`; it is released to normal
    processing when the change completes."""
    from .processing import strip_quotes

    change = (
        AddressChange.objects.select_for_update(of=("self",))
        .filter(application=application, state=AddressChange.State.PENDING)
        .first()
    )
    if change is None or change.expires_at <= timezone.now():
        return False
    message = InboundMessage.objects.get(pk=message.pk)
    if message.auth_evidence in BAD_EVIDENCE or message.classification != "human":
        return False
    if message.application_id != application.pk:
        return False
    if (
        message.trust_decision == association.TRUSTED
        and message.approved_message_id == change.verified_request_id
        and association.from_matches(
            [message.from_address], change.verified_request.recipient
        )
    ):
        verdict = reading(strip_quotes(message.derived_text or ""))
        if verdict == "contradictory":
            conflict(change, "contradictory_reply", message)
        elif verdict == "deny":
            conflict(change, "denied_by_verified_address", message)
        elif verdict == "confirm" and change.verified_confirmed_at is None:
            AddressChange.objects.filter(pk=change.pk).update(
                verified_confirmed_at=Now()
            )
            complete_if_ready(application)
        return False
    if (
        message.trust_decision == association.SENDER_MISMATCH
        and message.approved_message_id == change.new_address_challenge_id
        and association.from_matches(
            [message.from_address] if message.from_address else [], change.new_address
        )
    ):
        if change.new_confirmed_at is None:
            AddressChange.objects.filter(pk=change.pk).update(new_confirmed_at=Now())
        return True
    return False


@transaction.atomic
def complete_if_ready(application) -> None:
    """Confirm the two-sided proof under the current case lock and effective delegated authority."""
    from .messages import verified_address

    application = Application.objects.select_for_update().get(pk=application.pk)
    from workflow.models import AutomationPause

    if (
        AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists()
        or not principals.delegated("accept_confirmed_address_change")
        or identity_held(application)
        or hard_bounce_open(application)
        or application.stage in (*TERMINAL_STAGES, *LATE_STAGES)
    ):
        return
    change = (
        AddressChange.objects.select_for_update(of=("self",))
        .filter(application=application, state=AddressChange.State.PENDING)
        .first()
    )
    if (
        change is None
        or change.expires_at <= timezone.now()
        or verified_address(application) != change.verified_request.recipient
        or not (change.verified_confirmed_at and change.new_confirmed_at)
    ):
        return
    AddressChange.objects.filter(
        pk=change.pk, state=AddressChange.State.PENDING
    ).update(state=AddressChange.State.CONFIRMED, resolved_at=Now())
    held = [
        m
        for m in InboundMessage.objects.filter(
            application=application,
            status=InboundMessage.Status.EXCEPTION,
            exception_reason__in=("sender_mismatch", CONFIRMATION_REPLY),
        ).order_by("pk")
        if association.from_matches(
            [m.from_address] if m.from_address else [], change.new_address
        )
    ]
    released = [str(m.public_id) for m in held if _release(m, application, change)]
    event(
        application,
        "address_change_confirmed",
        {
            "change": str(change.public_id),
            "released": released,
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )


def _release(message, application, change) -> bool:
    """A reply held only because its sender was not yet the verified address goes through the collector's own step."""
    if (
        message.application_id != application.pk
        or message.classification != "human"
        or message.approved_message_id is None
        or message.approved_message.application_id != application.pk
        or association.trust_decision(
            message.auth_evidence, sender_ok=True, threaded=True
        )
        != association.TRUSTED
    ):
        return False
    from workflow.models import PendingAction

    from .inbound import PROCESS_REPLY, admit_trusted_reply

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
    change = AddressChange.objects.select_related("application", "held_message").get(
        pk=change.pk
    )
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
    ready = AddressChange.objects.filter(
        state=AddressChange.State.PENDING,
        expires_at__gt=Now(),
        new_confirmed_at__isnull=False,
        verified_confirmed_at__isnull=False,
    )
    from workflow.models import AutomationPause

    # Filter known holds before spending the bounded batch; the final service rechecks under lock.
    ready = (
        ready.exclude(application__stage__in=(*TERMINAL_STAGES, *LATE_STAGES))
        .exclude(
            application__public_ref__in=AutomationPause.objects.filter(
                subject_type="application"
            ).values("subject_id")
        )
        .exclude(
            application_id__in=StaffItem.objects.filter(
                status=StaffItem.Status.OPEN,
                reason_code__in=(*IDENTITY_HOLDS, "hard_bounce"),
            )
            .exclude(application_id=None)
            .values("application_id")
        )
    )
    if principals.delegated("accept_confirmed_address_change"):
        for change in ready.select_related("application").order_by("expires_at", "pk")[
            :limit
        ]:
            complete_if_ready(change.application)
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
            change = AddressChange.objects.select_for_update(of=("self",)).get(pk=pk)
            if change.state == AddressChange.State.PENDING:
                reason = (
                    "confirmed_but_held"
                    if change.verified_confirmed_at and change.new_confirmed_at
                    else "not_confirmed_in_time"
                )
                conflict(change, reason)
                n += 1
    return n
