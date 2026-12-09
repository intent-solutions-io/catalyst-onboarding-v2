"""The staff exception queue (016 3.8; owner decision D-28, A-2).

`open_item` is idempotent per (reason, dedupe key) while an item is open: a retrying worker never opens a
duplicate. `resolve_item` writes the immutable `StaffItemResolution` (INSERT-only for the application
role) whether or not an application is known, and an append-only event when one is. Items, resolutions
and events carry identifiers and reason codes only: never an address, subject or body.
"""

import re

from django.db import IntegrityError, transaction

from applications.links import CONFIRM_PATH
from applications.models import ApplicationEvent
from workflow import journal

from .common import Refused
from .models import StaffItem, StaffItemResolution

OPEN_KEY = "staff_item_one_open_per_key"
NOTE_LIMIT = 500
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f؜​-‏‪-‮⁦-⁩﻿]")  # controls, bidi, zero-width


class NoteRefused(Refused):
    """A refused note; a `Refused`, so every service surfaces one refusal type."""


def clean_note(note: str) -> str:
    """016 3.8: length-capped, control and bidirectional-override characters removed, and a confirmation
    link refused (D-24)."""
    note = _CONTROL.sub("", note or "").strip()
    if CONFIRM_PATH in note:
        raise NoteRefused("note_contains_confirmation_link")
    return note[:NOTE_LIMIT]


def event(
    application, kind, data, actor_type=ApplicationEvent.ActorType.SYSTEM, actor_ref=""
):
    if application is not None:
        ApplicationEvent.objects.create(
            application=application,
            kind=kind,
            actor_type=actor_type,
            actor_ref=actor_ref,
            data=data,
        )


# Items about our own systems, not about the applicant's case (owner rule, 2026-12-04): a person who is doing their
# part is never delayed because the CRM projection, a filed Sent copy or the inbox collector needs attention, or
# because of an address note whose own wording says nothing is blocked. They still show on the staff screen; they
# only stop counting as a reason to hold the case (`blocking_items`). A test keeps the CRM codes equal to
# `crm.projection.REVIEW_REASONS`.
INTERNAL_ONLY = frozenset(
    {
        "twenty_ambiguous_match",
        "twenty_person_linked_elsewhere",
        "twenty_linked_person_missing",
        "twenty_field_overwritten",
        "twenty_request_rejected",
        "twenty_projection_failed",
        "filed_copy_failed",
        "collector_stale",
        "collector_pass_failed",
        "agreement_address_quality",
    }
)


def blocking_items(application):
    """The open items that may hold this case: every open item except the internal ones."""
    return StaffItem.objects.filter(
        application=application, status=StaffItem.Status.OPEN
    ).exclude(reason_code__in=INTERNAL_ONLY)


# Case-linked identity and delivery disputes requiring a human disposition.
PROTECTIVE_REASONS = frozenset(
    {
        "identity_conflict",
        "sanctions_concern",
        "sender_mismatch",
        "reply_unverified",
        "reply_auth_failed",
        "hard_bounce",
    }
)


IDENTITY_HOLDS = (
    "identity_conflict",
    "agent_identity_conflict",
    "agent_fraud_or_security",
)


def identity_held(application):
    return StaffItem.objects.filter(
        application=application, status="open", reason_code__in=IDENTITY_HOLDS
    ).exists()


def hard_bounce_open(application) -> bool:
    """9kg.3: an unresolved hard bounce blocks every send to the applicant (P2 mail, staff messages, resends and
    Documenso distribution) until a decision-maker resolves it."""
    return StaffItem.objects.filter(
        application=application, reason_code="hard_bounce", status=StaffItem.Status.OPEN
    ).exists()


def open_item(
    reason_code: str,
    dedupe_key: str,
    *,
    application=None,
    approved_message=None,
    pending_action_id=None,
    question_id=None,
    audit: bool = True,
) -> StaffItem:
    existing = StaffItem.objects.filter(
        reason_code=reason_code, dedupe_key=dedupe_key, status=StaffItem.Status.OPEN
    ).first()
    if existing is not None:
        return existing
    try:
        with transaction.atomic():
            item = StaffItem.objects.create(
                reason_code=reason_code,
                dedupe_key=dedupe_key,
                application=application,
                approved_message=approved_message,
                pending_action_id=pending_action_id,
                question_id=question_id,
            )
    except IntegrityError as exc:
        diag = getattr(exc.__cause__, "diag", None)
        if getattr(diag, "constraint_name", None) != OPEN_KEY:
            raise
        return StaffItem.objects.get(
            reason_code=reason_code, dedupe_key=dedupe_key, status=StaffItem.Status.OPEN
        )
    if audit:
        event(
            application,
            "staff_item_opened",
            {"item": str(item.public_id), "reason": reason_code},
        )
    return item


def open_attention(application, reason: str, attention_event) -> StaffItem:
    """CATALYST_ATTENTION_OPENER (016 3.8): one open item per S1 `needs_staff_attention` event. The event is
    the audit record, so no second event is written and S1 histories are unchanged."""
    return open_item(
        reason, f"event:{attention_event.pk}", application=application, audit=False
    )


def resolve_item(
    item: StaffItem,
    *,
    code: str,
    actor_ref: str,
    note: str = "",
    effects: dict | None = None,
    actor_type=ApplicationEvent.ActorType.STAFF,
) -> bool:
    """Compare-and-set the item from open to resolved and record the resolution. Returns False (no change)
    if the item was already resolved."""
    note = clean_note(note)
    if (
        StaffItem.objects.filter(pk=item.pk, status=StaffItem.Status.OPEN).update(
            status=StaffItem.Status.RESOLVED
        )
        != 1
    ):
        return False
    StaffItemResolution.objects.create(
        item=item,
        resolution_code=code,
        resolved_by=actor_ref,
        note=note,
        effects=effects or {},
    )
    event(
        item.application,
        "staff_item_resolved",
        {"item": str(item.public_id), "reason": item.reason_code, "resolution": code},
        actor_type=actor_type,
        actor_ref=actor_ref,
    )
    # 9kg.33: a resolution after a backup survives the restore (codes only; the note stays in the database).
    journal.record(
        "staff_item_resolved",
        f"item:{item.public_id}",
        {"reason": item.reason_code, "resolution": code},
    )
    settle_reviewed_reply(item)
    return True


# bbl.1: review duties tied to one reply. Resolving the last of them is the reply's review outcome.
REPLY_REVIEW_REASONS = frozenset({"reply_needs_review", "unmatched_known_applicant"})


def settle_reviewed_reply(item) -> bool:
    """Settle a reply to `processed` once its last review duty is resolved (bbl.1).

    A reply stays `awaiting_processing` while anything still owns it: an open item for the same message, a
    pending question link (only an outcome for each question settles those), or its own queued or held
    `process_reply` (settling first would make that action skip the reply). Sends nothing. Returns True
    when this call settled the reply."""
    from django.db.models.functions import Now

    from workflow.models import PendingAction

    from .models import InboundMessage, QuestionReplyLink

    key = item.dedupe_key or ""
    if item.reason_code not in REPLY_REVIEW_REASONS or not key.startswith("inbound:"):
        return False
    ref = key.removeprefix("inbound:")
    message = InboundMessage.objects.filter(
        public_id=ref, status=InboundMessage.Status.AWAITING_PROCESSING
    ).first()
    if message is None:
        return False
    if StaffItem.objects.filter(dedupe_key=key, status=StaffItem.Status.OPEN).exists():
        return False
    if QuestionReplyLink.objects.filter(
        inbound_message=message, state="pending"
    ).exists():
        return False
    if PendingAction.objects.filter(
        input_ref=str(message.public_id),
        kind="process_reply",
        status__in=("queued", "held"),
    ).exists():
        return False
    if not InboundMessage.objects.filter(
        pk=message.pk, status=InboundMessage.Status.AWAITING_PROCESSING
    ).update(status=InboundMessage.Status.PROCESSED, processed_at=Now()):
        return False
    if message.application_id:
        event(
            message.application,
            "reply_settled_after_review",
            {"message": str(message.public_id), "item": str(item.public_id)},
            actor_type=ApplicationEvent.ActorType.SYSTEM,
            actor_ref="settle_reviewed_reply",
        )
    # No journal entry of its own: a restore replays `staff_item_resolved` through `resolve_item`, which
    # settles the reply again from the same conditions.
    return True
