"""Bounded, two-mailbox changes to an applicant contact address. See document 099."""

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
    AddressRetention,
    ApprovedMessage,
    InboundMessage,
    Question,
    StaffItem,
    StaffMessageDraft,
)
from .staff_items import (
    IDENTITY_HOLDS,
    identity_held,
    event,
    hard_bounce_open,
    open_item,
    resolve_item,
)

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
    from . import address_retention

    return (
        AddressChange.objects.filter(verified_request=message).exists()
        or AddressChange.objects.filter(new_address_challenge=message).exists()
        or address_retention.owning(message) is not None
    )


def late_stage(application):
    if application.stage == "lapsed":
        lapse = (
            application.events.filter(kind="application_lapsed").order_by("-id").first()
        )
        return not lapse or lapse.data.get("from") != "awaiting_answers"
    return application.stage in LATE_STAGES


def address_taken(application, address) -> bool:
    """Another open case already holds the address, or another applicant proved it or is proving it as a second mailbox
    (bbl.24.2): the check `start` makes, and `dispatch_allowed` repeats."""
    from applications.identity import current_address_cases

    return (
        current_address_cases(address).exclude(pk=application.pk).exists()
        or AddressRetention.objects.exclude(application=application)
        .filter(state__in=("pending", "confirmed"), other_address__iexact=address)
        .exists()
    )


def send_identity_held(message, application) -> bool:
    """`identity_held` for one message: a retention's own messages may pass the one item its proof can settle."""
    from . import address_retention

    if address_retention.owning(message) is not None:
        return address_retention.identity_blocked(application)
    return identity_held(application)


def send_allowed(message, application):
    from django.db.models import Q
    from .messages import verified_address
    from . import address_retention

    if retention := address_retention.owning(message):
        return address_retention.send_allowed(retention, application)
    return (
        principals.delegated("challenge_new_address")
        and not identity_held(application)
        and not late_stage(application)
        and application.stage not in TERMINAL_STAGES
        and AddressChange.objects.filter(
            application=application,
            state=AddressChange.State.PENDING,
            expires_at__gt=Now(),
            verified_request__recipient=verified_address(application),
        )
        .filter(Q(verified_request=message) | Q(new_address_challenge=message))
        .exists()
    )


def dispatch_allowed(message, application):
    """`send_allowed`, and the collision check `start` made, repeated as the message is about to go out: another
    case may have appeared at the proposed address, or been verified there, since the change started."""
    from django.db.models import Q

    from . import address_retention

    if not send_allowed(message, application):
        return False
    if retention := address_retention.owning(message):
        return not address_taken(application, retention.other_address)
    change = (
        AddressChange.objects.filter(
            application=application, state=AddressChange.State.PENDING
        )
        .filter(Q(verified_request=message) | Q(new_address_challenge=message))
        .first()
    )
    return change is not None and not address_taken(application, change.new_address)


def challenge_allows(message) -> bool:
    """The P2 sender's recipient re-check (outbound): the one message sent to the new address of a pending change."""
    from .models import AddressRetention

    return (
        AddressChange.objects.filter(
            new_address_challenge=message,
            state=AddressChange.State.PENDING,
            new_address=message.recipient,
        ).exists()
        or AddressRetention.objects.filter(
            other_challenge=message,
            state=AddressRetention.State.PENDING,
            other_address=message.recipient,
        ).exists()
    )


def _freeze(application, recipient, subject, body, *, actor=ACTOR):
    from .outbound import enqueue_send
    from .rendering import canonical_digest

    # EmailMessage.set_content terminates its plain-text part. Freeze those same bytes for evidence matching.
    body = body.rstrip("\n") + "\n"
    digest = canonical_digest(subject, body)
    draft = StaffMessageDraft.objects.create(
        application=application,
        author=actor,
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
        authorized_by=actor,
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


def eligible(message, application) -> bool:
    """Only a reply threaded to one of our own Message-IDs (never a subject-only or first-generation association), from
    a person, with no provider failure, starts anything. Shared by `start` and the backfill's pre-check."""
    return not (
        message.approved_message_id is None
        or message.approved_message.application_id != application.pk
        or message.application_id != application.pk
        or message.classification != "human"
        or message.auth_evidence in BAD_EVIDENCE
    )


def proposed_address(message, application) -> str | None:
    """The sender's address when it is a safe addr-spec that differs from the verified one, else None."""
    from .messages import verified_address

    new_address = safe_address(message.from_address)
    verified = verified_address(application)
    if (
        new_address is None
        or verified is None
        or association.from_matches([new_address], verified)
    ):
        return None
    return new_address


def missing_proof_requests(application=None):
    """Yield pending changes missing either bound request, including pre-link challenges.

    This reports a record gap only. A request alone proves neither delivery nor control.
    """
    from . import proofs

    pending = AddressChange.objects.filter(state=AddressChange.State.PENDING)
    if application is not None:
        pending = pending.filter(application=application)
    for change in pending.select_related(
        "application", "verified_request", "new_address_challenge"
    ):
        for purpose, message in (
            ("old_address", change.verified_request),
            ("new_address", change.new_address_challenge),
        ):
            if not change.application.events.filter(
                kind=proofs.REQUEST,
                data__send=str(message.send_ref),
                data__subject=str(change.public_id),
                data__purpose=purpose,
            ).exists():
                yield change
                break


def change_block(application) -> str | None:
    """`change_pending` or `change_limit` when the case may not start another change, else None."""
    from . import address_retention

    changes = AddressChange.objects.filter(application=application)
    if changes.filter(
        state=AddressChange.State.PENDING
    ).exists() or address_retention.pending(application):
        return "change_pending"
    if changes.count() >= MAX_CHANGES:
        return "change_limit"
    return None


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
    if not eligible(message, application):
        return None
    if application.stage in TERMINAL_STAGES or hard_bounce_open(application):
        return None
    if late_stage(application):
        _escalate_late(message, application)
        return None
    new_address = proposed_address(message, application)
    if new_address is None:
        return None
    from . import address_retention

    if address_retention.retained(application, new_address):
        return None  # bbl.24.2: the applicant proved this address and kept the verified one
    if address_retention.refused(application, new_address):
        return None  # bbl.24.2: denied or refused; the reply stays held for a person
    if address_taken(application, new_address):
        open_item(
            CONFLICT_ITEM,
            f"address_mismatch:{message.public_id}",
            application=application,
        )
        return None
    if change_block(application):
        return None
    verified = verified_address(application)
    name = (
        (application.display_name or "").split()[0] if application.display_name else ""
    )
    greeting = f"Hello {name}," if name else "Hello,"
    from . import proofs

    asked = _freeze(
        application,
        verified,
        "Please confirm another email address",
        f"{greeting}\n\nPlease review the request to move your onboarding correspondence to {new_address}. "
        "Confirm only if you requested this change. Reply if you did not request it.\n\n"
        + proofs.PLACEHOLDER
        + SIGNATURE,
    )
    challenge = _freeze(
        application,
        new_address,
        "Please confirm this email address",
        "Hello,\n\nPlease confirm control of this mailbox for your onboarding request. Both addresses must confirm.\n\n"
        + proofs.PLACEHOLDER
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
    proofs.register(application, asked, "old_address", change.public_id)
    proofs.register(application, challenge, "new_address", change.public_id)
    event(
        application,
        "address_change_started",
        {
            "change": str(change.public_id),
            "message": str(message.public_id),
            "version": proofs.current_evidence(application)["version"],
            "text_sha256": message.derived_text_sha256,
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )
    return change


def observe(message, application) -> bool:
    """Record negative responses and retain other replies to the proposed address challenge for review."""
    from .processing import strip_quotes
    from . import address_retention
    from .models import AddressRetention

    retention = (
        AddressRetention.objects.select_for_update(of=("self",))
        .filter(
            application=application,
            state__in=(
                AddressRetention.State.PENDING,
                AddressRetention.State.EXPIRED,
            ),
        )
        .order_by("-id")
        .first()
    )
    if retention is not None:
        kept = address_retention.observe(retention, message, application)
        if retention.state == AddressRetention.State.PENDING:
            return kept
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
        return False
    if (
        message.trust_decision == association.SENDER_MISMATCH
        and message.approved_message_id == change.new_address_challenge_id
        and association.from_matches(
            [message.from_address] if message.from_address else [], change.new_address
        )
    ):
        return True
    return False


@transaction.atomic
def complete_if_ready(application) -> None:
    """Confirm the two-sided proof under the current case lock and effective delegated authority."""
    from .messages import verified_address

    application = Application.objects.select_for_update().get(pk=application.pk)
    from workflow.models import AutomationPause

    from config.backup import RESTORE_HOLD

    if (
        AutomationPause.objects.filter(
            subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
        ).exists()
        or AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists()
        or not principals.delegated("accept_confirmed_address_change")
        or identity_held(application)
        or hard_bounce_open(application)
        or application.stage in TERMINAL_STAGES
        or late_stage(application)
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
    from applications.identity import current_address_cases, lock_recipient

    lock_recipient(change.new_address)
    if current_address_cases(change.new_address).exclude(pk=application.pk).exists():
        conflict(change, "address_in_use")
        return
    from . import proofs
    from workflow import journal

    for purpose, message in (
        ("old_address", change.verified_request),
        ("new_address", change.new_address_challenge),
    ):
        if not application.events.filter(
            kind=proofs.ACCEPT,
            actor_type="applicant",
            data__subject=str(change.public_id),
            data__purpose=purpose,
            data__send=str(message.send_ref),
        ).exists():
            return
    if (
        journal.configured()
        and journal.append(
            "recipient_change",
            f"case:{application.public_ref}",
            {"change": str(change.public_id)},
        )
        is None
    ):
        raise journal.JournalError("recipient_intent_not_durable")
    AddressChange.objects.filter(
        pk=change.pk, state=AddressChange.State.PENDING
    ).update(state=AddressChange.State.CONFIRMED, resolved_at=Now())
    held = change.held_message
    released = [str(held.public_id)] if _release(held, application, change) else []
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
    from . import proofs

    if (
        not message.approved_message_id
        or not association.stored_thread_matches(message, application)
        or not application.events.filter(
            kind="address_change_started",
            data__change=str(change.public_id),
            data__message=str(message.public_id),
            data__version=proofs.current_evidence(application)["version"],
            data__text_sha256=message.derived_text_sha256,
        ).exists()
    ):
        return False
    if (
        message.application_id != application.pk
        or message.pk != change.held_message_id
        or message.status != InboundMessage.Status.EXCEPTION
        or message.exception_reason != "sender_mismatch"
        or not association.from_matches([message.from_address], change.new_address)
        or message.identity_state != "established"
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
            "attempted": "asked the verified address to confirm; requested independent confirmation from the proposed address",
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


BACKFILL_EVENT = "address_change_offered_backfill"
BACKFILL_ACTOR = "owner_command:correspondence_offer_address_change"


def offer_for_held(
    message_pk: int,
    *,
    apply: bool,
    approval_ref: str = "",
    actor_ref: str = BACKFILL_ACTOR,
    actor_type: str = ApplicationEvent.ActorType.SYSTEM,
) -> str:
    """dy7.12.6: offer the two-sided confirmation to one `sender_mismatch` reply held before slice G went live (`start`
    runs only at collection time, so those replies were never offered it). Run by the owner through
    `correspondence_offer_address_change` and, since a28.9 (the owner directive of 2026-12-10, 039 section 10.2 row 3),
    by Bob's standing backfill in the coordinator sweep (`workflow.standing_backfill`), which passes its own actor and
    its standing reference. Replaying history without a recheck is the one thing onboarding must not do, so every
    predicate below is read again from the case as it stands now, under the locks. Reads stored columns only. Calls `start` unchanged, so every
    guard slice G has (delegation, threading, evidence, collision, the change limit) still applies. Returns "offered"
    (or "would_offer" without `apply`), or the reason nothing was written: already_offered, not_held, item_resolved,
    case_closed, no_verified_address, later_verified_reply, not_eligible, question_answered_elsewhere, late_stage and
    address_taken (both reported only: `start` would open an identity_conflict item, and the backfill never holds a
    case), change_pending, change_limit, or start_refused (delegation withdrawn; known only on `apply`). Every
    condition `start` checks before it writes is checked first, with the same helpers. Lock order: application,
    questions, message (016 section 5)."""
    from workflow.models import AutomationPause

    from config.backup import RESTORE_HOLD

    actor_ref, actor_type = authority.registered_actor(actor_ref, actor_type)

    from .inbound import ANSWERABLE
    from .lapse import heard_from_since
    from .messages import verified_address

    seen = (
        InboundMessage.objects.filter(pk=message_pk)
        .values("application_id", "approved_message_id")
        .first()
    )
    if seen is None or seen["application_id"] is None:
        return "not_held"
    with transaction.atomic():
        application = Application.objects.select_for_update(of=("self",)).get(
            pk=seen["application_id"]
        )
        questions = (
            list(
                Question.objects.select_for_update(of=("self",))
                .filter(message_links__approved_message_id=seen["approved_message_id"])
                .order_by("id")
            )
            if seen["approved_message_id"]
            else []
        )
        message = InboundMessage.objects.select_for_update(of=("self",)).get(
            pk=message_pk
        )
        if AddressChange.objects.filter(held_message=message).exists():
            return "already_offered"
        if (
            (message.status, message.exception_reason)
            != (InboundMessage.Status.EXCEPTION, "sender_mismatch")
            or message.application_id != application.pk
            or (message.application_id, message.approved_message_id)
            != (seen["application_id"], seen["approved_message_id"])
        ):
            return "not_held"
        if not StaffItem.objects.filter(
            status=StaffItem.Status.OPEN,
            reason_code="sender_mismatch",
            dedupe_key=f"inbound:{message.public_id}",
        ).exists():
            return "item_resolved"
        if (
            application.stage in TERMINAL_STAGES
            or identity_held(application)
            or hard_bounce_open(application)
            or AutomationPause.objects.filter(
                subject_type="application", subject_id=application.public_ref
            ).exists()
            or AutomationPause.objects.filter(
                subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
            ).exists()
        ):
            return "case_closed"
        if verified_address(application) is None:
            return "no_verified_address"
        if heard_from_since(application, message.received_at):
            return "later_verified_reply"
        if not eligible(message, application):
            return "not_eligible"  # a first-generation or unthreaded reply, not a person's, or a provider failure
        if not any(question.status in ANSWERABLE for question in questions):
            return "question_answered_elsewhere"
        if late_stage(application):
            return "late_stage"
        new_address = proposed_address(message, application)
        if new_address is None:
            return "not_eligible"
        if address_taken(application, new_address):
            return "address_taken"  # `start` would open an identity_conflict item that holds the case
        blocked = change_block(application)
        if blocked:
            return blocked
        if not apply:
            return "would_offer"
        change = start(message, application)
        if change is None:
            return "start_refused"
        event(
            application,
            BACKFILL_EVENT,
            {
                "change": str(change.public_id),
                "message": str(message.public_id),
                "approval_ref": approval_ref,
                "authority_version": authority.VERSION,
            },
            actor_type=actor_type,
            actor_ref=actor_ref,
        )
    return "offered"
