"""bbl.24.2: keep the verified address and accept a reply the applicant sent from another one.

An applicant who answered from a second address is offered an address change (`address_change`), which moves the case.
This is the bounded alternative for an applicant who keeps the verified address: an owner-run command starts it for one
named application, each mailbox confirms in the browser through the mail-proof path (`proofs`), and only then are the
replies held as `sender_mismatch` from that one address admitted. Nothing about the contact record moves: recipient,
email key and verified address stay, `from_matches_verified_address` stays false, and the admitted reply is marked
`proved_both_mailboxes`, which everywhere means what `staff_associated` means (a person decides the outcome; no model
reads it and no policy applies it).

Starting supersedes a pending change, whose links then do nothing. A change that expired unconfirmed (and the
`identity_conflict` item that expiry opened) does not stop a start, and only a completed proof of that same address
settles that item. A denial, a collision, changed evidence or changed held text stops the retention for good. Expiry,
or a link voided by a restore, ends it without approving and opens its own `identity_conflict` item; only another
owner-run `--apply` under a new approval reference restarts it, and nothing is ever resent on its own."""

import hashlib
import json
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone

from accounts import principals
from applications.identity import email_key, lock_recipient
from applications.models import (
    TERMINAL_STAGES,
    Application,
    ApplicationEvent,
    Invitation,
    MemberAgreementOnFile,
)
from config import authority
from config.backup import RESTORE_HOLD
from config.guards import PRODUCTION_DOMAINS

from . import address_change, association
from .models import AddressChange, AddressRetention, InboundMessage, Question, StaffItem
from .staff_items import (
    IDENTITY_HOLDS,
    event,
    hard_bounce_open,
    open_item,
    resolve_item,
)

ACTOR = address_change.ACTOR
COMMAND_ACTOR = "owner_command:correspondence_retain_address"
ORIGINAL, OTHER = "retain_original", "retain_other"
PURPOSES = (ORIGINAL, OTHER)
RESOLUTION = "address_retention_confirmed"
RESTARTED = "address_retention_restarted"
PENDING = AddressRetention.State.PENDING


def owning(message):
    """The retention one of whose two messages this approved message is, or None."""
    return (
        AddressRetention.objects.filter(verified_request=message).first()
        or AddressRetention.objects.filter(other_challenge=message).first()
    )


def pending(application) -> bool:
    return AddressRetention.objects.filter(
        application=application, state=PENDING
    ).exists()


def retained(application, address) -> bool:
    return AddressRetention.objects.filter(
        application=application,
        state=AddressRetention.State.CONFIRMED,
        other_address=address,
    ).exists()


def refused(application, address) -> bool:
    return AddressRetention.objects.filter(
        application=application,
        state=AddressRetention.State.CONFLICT,
        other_address=address,
    ).exists()


def _expired_changes(application):
    return application.address_changes.filter(
        state=AddressChange.State.CONFLICT, conflict_reason="not_confirmed_in_time"
    )


def _expired_retentions(application):
    return application.address_retentions.filter(state=AddressRetention.State.EXPIRED)


def identity_blocked(application) -> bool:
    """Any identity hold except those opened only because the case's own change or retention expired unproved."""
    own = [f"address_change:{c.public_id}" for c in _expired_changes(application)]
    own += [
        f"address_retention:{r.public_id}" for r in _expired_retentions(application)
    ]
    return (
        StaffItem.objects.filter(
            application=application,
            status=StaffItem.Status.OPEN,
            reason_code__in=IDENTITY_HOLDS,
        )
        .exclude(reason_code=address_change.CONFLICT_ITEM, dedupe_key__in=own)
        .exists()
    )


def _case_problem(application) -> str:
    """What stops a retention for now or for good, read under the application lock; empty when nothing does."""
    from workflow.models import AutomationPause

    if application.stage in TERMINAL_STAGES:
        return "case_closed"
    if AutomationPause.objects.filter(
        subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
    ).exists():
        return "restore_hold"
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        return "paused"
    if application.withdrawals.filter(
        state__in=("pending", "sent", "used", "uncertain")
    ).exists():
        return "withdrawal"
    if hard_bounce_open(application):
        return "hard_bounce"
    if address_change.late_stage(application):
        return "late_stage"
    if identity_blocked(application):
        return "identity_held"
    return ""


def second_address_problem(application, address) -> str:
    """Why `address` cannot be this person's second mailbox: it belongs to another case (open or closed), or to an
    existing member, an agreement on file or a company mailbox. The case's own records never count against it."""
    from agreements.models import AgreementRecipient
    from django.contrib.auth import get_user_model
    from provisioning.models import AddressReservation

    key = email_key(address)
    local, _, domain = key.rpartition("@")
    if (
        address_change.address_taken(application, key)
        or Application.objects.exclude(pk=application.pk).filter(email_key=key).exists()
        or AddressChange.objects.exclude(application=application)
        .filter(
            state__in=(AddressChange.State.PENDING, AddressChange.State.CONFIRMED),
            new_address__iexact=key,
        )
        .exists()
        or AddressRetention.objects.exclude(application=application)
        .filter(
            state__in=(PENDING, AddressRetention.State.CONFIRMED),
            other_address__iexact=key,
        )
        .exists()
    ):
        return "address_taken"
    company = {*PRODUCTION_DOMAINS, settings.CATALYST_PROVISIONING_DOMAIN.lower()}
    if (
        domain in company
        or AddressReservation.objects.filter(
            local_part__iexact=local, domain__iexact=domain
        ).exists()
        or MemberAgreementOnFile.objects.filter(email_key=key).exists()
        or AgreementRecipient.objects.exclude(instance__application=application)
        .filter(email__iexact=key)
        .exists()
        or Invitation.objects.filter(email_key=key, used_at__isnull=False).exists()
        or get_user_model().objects.filter(email__iexact=key).exists()
    ):
        return "existing_member"
    return ""


def _covered(messages) -> str:
    """How many replies a proof covers and when they arrived. Never their text."""
    dates = sorted({timezone.localtime(m.received_at).date() for m in messages})
    days = ", ".join(f"{d.day} {d:%B %Y}" for d in dates)
    n = len(messages)
    return (
        f"{n} {'reply' if n == 1 else 'replies'} from that address, received on {days}"
    )


def covered(retention) -> str:
    return _covered(
        list(InboundMessage.objects.filter(public_id__in=retention.held_messages))
    )


def _digest(messages) -> str:
    rows = sorted(
        [str(m.public_id), m.derived_text_sha256, m.approved_message_id]
        for m in messages
    )
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def _still_held(message, application, address) -> bool:
    return (
        (message.status, message.exception_reason)
        == (InboundMessage.Status.EXCEPTION, "sender_mismatch")
        and message.trust_decision == association.SENDER_MISMATCH
        and message.identity_state == "established"
        and address_change.eligible(message, application)
        and association.from_matches([message.from_address], address)
        and association.stored_thread_matches(message, application)
        and association.trust_decision(
            message.auth_evidence, sender_ok=True, threaded=True
        )
        == association.TRUSTED
    )


def _questions(messages) -> dict:
    """Each message's questions, locked in id order before any message is (016 section 5)."""
    ids = [m.approved_message_id for m in messages]
    list(
        Question.objects.select_for_update(of=("self",))
        .filter(message_links__approved_message_id__in=ids)
        .order_by("id")
    )
    return {
        m.pk: list(
            Question.objects.filter(
                message_links__approved_message_id=m.approved_message_id
            ).order_by("id")
        )
        for m in messages
    }


@transaction.atomic
def start(
    application_pk: int, *, apply: bool, approval_ref: str = ""
) -> tuple[str, int]:
    """(code, held replies covered). "would_start" without `apply`, "started" with it, else why nothing was written."""
    from workflow.models import PendingAction

    from . import proofs
    from .inbound import ANSWERABLE, PROCESS_REPLY
    from .messages import verified_address

    application = Application.objects.select_for_update(of=("self",)).get(
        pk=application_pk
    )
    if pending(application):
        return "already_started", 0
    if not principals.delegated("challenge_new_address"):
        return "not_delegated", 0
    refused = application.address_changes.filter(
        state=AddressChange.State.CONFLICT
    ).exclude(conflict_reason="not_confirmed_in_time")
    if refused.exists():
        return "change_refused", 0
    if application.address_retentions.filter(state=AddressRetention.State.CONFLICT):
        return "retention_refused", 0
    if problem := _case_problem(application):
        return problem, 0
    verified = verified_address(application)
    if verified is None:
        return "no_verified_address", 0
    if apply and application.address_retentions.filter(approval_ref=approval_ref):
        return "approval_ref_used", 0
    change = application.address_changes.filter(state=PENDING).first()
    change = change or (
        AddressChange.unsettled()
        .filter(application=application)
        .filter(
            Q(state=AddressChange.State.SUPERSEDED)
            | Q(
                state=AddressChange.State.CONFLICT,
                conflict_reason="not_confirmed_in_time",
            )
        )
        .order_by("-id")
        .first()
    )
    earlier = _expired_retentions(application).order_by("-id").first()
    items = set(
        StaffItem.objects.filter(
            application=application,
            status=StaffItem.Status.OPEN,
            reason_code="sender_mismatch",
        ).values_list("dedupe_key", flat=True)
    )
    held = [
        m
        for m in InboundMessage.objects.filter(
            application=application,
            status=InboundMessage.Status.EXCEPTION,
            exception_reason="sender_mismatch",
        ).order_by("pk")
        if f"inbound:{m.public_id}" in items
        and (address := address_change.proposed_address(m, application))
        and _still_held(m, application, address)
    ]
    if change:
        addresses = {change.new_address.lower()}
    elif earlier:
        addresses = {earlier.other_address.lower()}
    else:
        addresses = {address_change.safe_address(m.from_address).lower() for m in held}
    if len(addresses) > 1:
        return "ambiguous_sender", 0
    held = [m for m in held if m.from_address.strip().lower() in addresses]
    if not held:
        return "no_held_reply", 0
    if any(
        PendingAction.objects.filter(
            idempotency_key=f"{PROCESS_REPLY}:{m.public_id}"
        ).exists()
        for m in held
    ):
        return "already_processed", 0
    other = address_change.safe_address(held[0].from_address)
    lock_recipient(other)
    if problem := second_address_problem(application, other):
        return problem, 0
    questions = _questions(held)
    if not any(q.status in ANSWERABLE for rows in questions.values() for q in rows):
        return "question_answered_elsewhere", 0
    if not apply:
        return "would_start", len(held)
    name = (
        (application.display_name or "").split()[0] if application.display_name else ""
    )
    greeting = f"Hello {name}," if name else "Hello,"
    replies = f"This covers {_covered(held)}."
    asked = address_change._freeze(
        application,
        verified,
        "Please confirm a reply sent from another address",
        f"{greeting}\n\nWe received a reply to our message from {other}. We will keep using this address. Open the "
        f"link and confirm only if you sent what it covers. Reply to this message if you did not.\n\n{replies}\n\n"
        + proofs.PLACEHOLDER
        + address_change.SIGNATURE,
    )
    challenge = address_change._freeze(
        application,
        other,
        "Please confirm this email address",
        "Hello,\n\nPlease confirm control of this mailbox for an onboarding request. Your correspondence will not move "
        f"here. Both addresses must confirm.\n\n{replies}\n\n"
        + proofs.PLACEHOLDER
        + address_change.SIGNATURE,
    )
    retention = AddressRetention.objects.create(
        application=application,
        approval_ref=approval_ref,
        held_message=held[0],
        held_messages=[str(m.public_id) for m in held],
        held_sha256=_digest(held),
        evidence=proofs.current_evidence(application),
        verified_request=asked,
        other_challenge=challenge,
        other_address=other,
        expires_at=timezone.now() + timedelta(days=address_change.days()),
    )
    # A restart settles the expiry item of this address's earlier attempts, and no other.
    _settle(
        application,
        [
            f"address_retention:{r.public_id}"
            for r in _expired_retentions(application).filter(other_address=other)
        ],
        RESTARTED,
        {"retention": str(retention.public_id)},
    )
    AddressChange.objects.filter(application=application, state=PENDING).update(
        state=AddressChange.State.SUPERSEDED, resolved_at=Now()
    )
    proofs.register(application, asked, ORIGINAL, retention.public_id)
    proofs.register(application, challenge, OTHER, retention.public_id)
    event(
        application,
        "address_retention_started",
        {
            "retention": str(retention.public_id),
            "messages": retention.held_messages,
            "approval_ref": approval_ref,
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.SYSTEM,
        actor_ref=COMMAND_ACTOR,
    )
    return "started", len(held)


def send_allowed(retention, application) -> bool:
    from .messages import verified_address

    return (
        principals.delegated("challenge_new_address")
        and application.stage not in TERMINAL_STAGES
        and not address_change.late_stage(application)
        and not identity_blocked(application)
        and not application.withdrawals.filter(
            state__in=("pending", "sent", "used", "uncertain")
        ).exists()
        and AddressRetention.objects.filter(
            pk=retention.pk,
            application=application,
            state=PENDING,
            expires_at__gt=Now(),
            verified_request__recipient=verified_address(application),
        ).exists()
    )


def confirm(application, message, record) -> bool:
    """One side's browser confirmation, inside the proof view's transaction with the application locked."""
    from . import proofs

    retention = AddressRetention.objects.select_for_update().get(
        application=application, public_id=record.data["subject"], state=PENDING
    )
    original = record.data["purpose"] == ORIGINAL
    if message.pk != (
        retention.verified_request_id if original else retention.other_challenge_id
    ):
        return False
    event(application, proofs.ACCEPT, record.data, actor_type="applicant")
    AddressRetention.objects.filter(pk=retention.pk).update(
        **{("verified_confirmed_at" if original else "other_confirmed_at"): Now()}
    )
    complete_if_ready(application)
    return True


def observe(retention, message, application) -> bool:
    """As `address_change.observe`: a denial from the verified address stops it for good, even after it expired; a
    reply to the challenge of a live one is kept for a person and never counts as a confirmation."""
    from .processing import strip_quotes

    message = InboundMessage.objects.get(pk=message.pk)
    if (
        message.auth_evidence in address_change.BAD_EVIDENCE
        or message.classification != "human"
        or message.application_id != application.pk
    ):
        return False
    requests = {retention.verified_request_id} | set(
        application.address_changes.filter(
            state=AddressChange.State.SUPERSEDED
        ).values_list("verified_request_id", flat=True)
    )
    if (
        message.trust_decision == association.TRUSTED
        and message.approved_message_id in requests
        and association.from_matches(
            [message.from_address], retention.verified_request.recipient
        )
    ):
        verdict = address_change.reading(strip_quotes(message.derived_text or ""))
        if verdict in ("contradictory", "deny"):
            conflict(
                retention,
                "contradictory_reply"
                if verdict == "contradictory"
                else "denied_by_verified_address",
            )
        return False
    return (
        retention.state == PENDING
        and retention.expires_at > timezone.now()
        and message.trust_decision == association.SENDER_MISMATCH
        and message.approved_message_id == retention.other_challenge_id
        and association.from_matches(
            [message.from_address] if message.from_address else [],
            retention.other_address,
        )
    )


def _settle(application, keys, code, effects) -> None:
    for item in StaffItem.objects.select_for_update(of=("self",)).filter(
        application=application,
        status=StaffItem.Status.OPEN,
        reason_code=address_change.CONFLICT_ITEM,
        dedupe_key__in=keys,
    ):
        resolve_item(
            item,
            code=code,
            actor_ref=ACTOR,
            effects=effects,
            actor_type=ApplicationEvent.ActorType.AGENT,
        )


def _stop(retention, state, reason: str, kind: str, decision: str) -> bool:
    if (
        not AddressRetention.objects.filter(
            pk=retention.pk, state__in=(PENDING, AddressRetention.State.EXPIRED)
        )
        .exclude(state=state)
        .update(state=state, conflict_reason=reason[:32], resolved_at=Now())
    ):
        return False
    application = retention.application
    open_item(
        address_change.CONFLICT_ITEM,
        f"address_retention:{retention.public_id}",
        application=application,
    )
    event(
        application,
        kind,
        {
            "retention": str(retention.public_id),
            "reason": reason,
            "recommendation": "keep the verified address; contact the applicant there before trusting another",
            "decision_needed": decision,
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )
    return True


def conflict(retention, reason: str) -> None:
    """Refused for good: no later run restarts it."""
    _stop(
        retention,
        AddressRetention.State.CONFLICT,
        reason,
        "address_retention_conflict",
        "whether the other address belongs to the applicant",
    )


def end_unproved(retention, reason: str) -> bool:
    """Out of time or out of links, without approving anything. A person sees it; an explicit new run may restart."""
    return _stop(
        retention,
        AddressRetention.State.EXPIRED,
        reason,
        "address_retention_expired",
        "whether to ask both mailboxes again",
    )


def links_voided() -> None:
    """A retention one of whose links can no longer be used (`proofs.invalidate_outstanding`) can never complete."""
    from .proofs import VOID

    for retention in (
        AddressRetention.objects.filter(state=PENDING)
        .select_related("application", "verified_request", "other_challenge")
        .order_by("pk")
    ):
        if retention.application.events.filter(
            kind=VOID,
            data__send__in=[
                str(retention.verified_request.send_ref),
                str(retention.other_challenge.send_ref),
            ],
        ).exists():
            end_unproved(retention, "links_voided")


@transaction.atomic
def complete_if_ready(application) -> None:
    """Both sides proved: recheck everything under the lock, then admit the held replies. A passing condition (pause,
    hold, bounce) leaves it pending for the sweep until it expires; a changed fact stops it."""
    from workflow import journal
    from workflow.models import PendingAction

    from . import proofs
    from .inbound import PROCESS_REPLY, admit_trusted_reply
    from .messages import verified_address

    application = Application.objects.select_for_update().get(pk=application.pk)
    retention = (
        AddressRetention.objects.select_for_update(of=("self",))
        .filter(application=application, state=PENDING)
        .first()
    )
    if (
        retention is None
        or retention.expires_at <= timezone.now()
        or not (retention.verified_confirmed_at and retention.other_confirmed_at)
        or not principals.delegated("accept_confirmed_address_change")
        or _case_problem(application)
    ):
        return
    for purpose, sent in (
        (ORIGINAL, retention.verified_request),
        (OTHER, retention.other_challenge),
    ):
        if not application.events.filter(
            kind=proofs.ACCEPT,
            actor_type="applicant",
            data__subject=str(retention.public_id),
            data__purpose=purpose,
            data__send=str(sent.send_ref),
        ).exists():
            return
    lock_recipient(retention.other_address)
    if problem := second_address_problem(application, retention.other_address):
        conflict(
            retention,
            "address_in_use" if problem == "address_taken" else "address_is_member",
        )
        return
    if (
        verified_address(application) != retention.verified_request.recipient
        or proofs.current_evidence(application) != retention.evidence
    ):
        conflict(retention, "evidence_changed")
        return
    held = list(
        InboundMessage.objects.filter(public_id__in=retention.held_messages).order_by(
            "pk"
        )
    )
    questions = _questions(held)
    held = list(
        InboundMessage.objects.select_for_update(of=("self",))
        .filter(public_id__in=retention.held_messages)
        .order_by("pk")
    )
    if (
        len(held) != len(retention.held_messages)
        or _digest(held) != retention.held_sha256
        or not all(
            _still_held(m, application, retention.other_address)
            and not PendingAction.objects.filter(
                idempotency_key=f"{PROCESS_REPLY}:{m.public_id}"
            ).exists()
            for m in held
        )
    ):
        conflict(retention, "held_reply_changed")
        return
    if (
        journal.configured()
        and journal.append(
            "recipient_retention",
            f"case:{application.public_ref}",
            {"retention": str(retention.public_id)},
        )
        is None
    ):
        raise journal.JournalError("recipient_intent_not_durable")
    AddressRetention.objects.filter(pk=retention.pk).update(
        state=AddressRetention.State.CONFIRMED, resolved_at=Now()
    )
    effects = {"retention": str(retention.public_id)}
    # This address's expired change and its item are settled by this proof, and only those.
    expired = _expired_changes(application).filter(
        new_address__iexact=retention.other_address
    )
    keys = [f"address_change:{c.public_id}" for c in expired]
    expired.update(state=AddressChange.State.SUPERSEDED)
    _settle(application, keys, RESOLUTION, effects)
    for message in held:
        InboundMessage.objects.filter(pk=message.pk).update(
            trust_decision=association.PROVED
        )
        admit_trusted_reply(message, application, questions[message.pk])
        for item in StaffItem.objects.select_for_update(of=("self",)).filter(
            status=StaffItem.Status.OPEN,
            reason_code="sender_mismatch",
            dedupe_key=f"inbound:{message.public_id}",
        ):
            resolve_item(
                item,
                code=RESOLUTION,
                actor_ref=ACTOR,
                effects={**effects, "message": str(message.public_id)},
                actor_type=ApplicationEvent.ActorType.AGENT,
            )
    event(
        application,
        "address_retention_confirmed",
        {
            **effects,
            "released": retention.held_messages,
            "authority_version": authority.VERSION,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )


def expire_due(limit: int = 100) -> int:
    """From the verification sweep: retry a fully proved retention that was held, then end the expired ones."""
    for row in (
        AddressRetention.objects.filter(
            state=PENDING,
            expires_at__gt=Now(),
            verified_confirmed_at__isnull=False,
            other_confirmed_at__isnull=False,
        )
        .exclude(application__stage__in=(*TERMINAL_STAGES, *address_change.LATE_STAGES))
        .select_related("application")
        .order_by("expires_at", "pk")[:limit]
    ):
        complete_if_ready(row.application)
    n = 0
    for pk, application_id in list(
        AddressRetention.objects.filter(state=PENDING, expires_at__lte=timezone.now())
        .order_by("expires_at", "pk")
        .values_list("pk", "application_id")[:limit]
    ):
        with transaction.atomic():
            Application.objects.select_for_update(of=("self",)).get(pk=application_id)
            retention = (
                AddressRetention.objects.select_for_update(of=("self",))
                .filter(pk=pk, state=PENDING)
                .first()
            )
            if retention is None:
                continue
            reason = (
                "confirmed_but_held"
                if retention.verified_confirmed_at and retention.other_confirmed_at
                else "not_confirmed_in_time"
            )
            n += end_unproved(retention, reason)
    return n
