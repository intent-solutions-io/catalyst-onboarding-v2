"""The staff exception queue (016 3.8; owner decision D-28, A-2).

`open_item` is idempotent per (reason, dedupe key) while an item is open: a retrying worker never opens a
duplicate. `resolve_item` writes the immutable `StaffItemResolution` (INSERT-only for the application
role) whether or not an application is known, and an append-only event when one is. Items, resolutions
and events carry identifiers and reason codes only: never an address, subject or body.
"""

import re
import uuid

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.db.models import CharField, Exists, Max, OuterRef, Q, Value
from django.db.models.functions import Cast, Concat

from applications.links import CONFIRM_PATH
from applications.models import ApplicationEvent
from config import authority
from workflow import journal
from workflow.onboarding_guard import REPEAT_CONFIRMED

from .common import Refused
from .models import (
    AUTOMATED_CLASSIFICATIONS,
    InboundMessage,
    StaffItem,
    StaffItemResolution,
)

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
# only stop counting as a reason to hold the case (`blocking_items`), with the exception below (`HOLDS_A_STEP`). A test
# keeps the CRM codes equal to `crm.projection.REVIEW_REASONS`.
#
# Bob's own wait item must never hold a step: the receipt that frees the held row is published through exactly the
# checks that read `holding_items`, so counting the item would block its own cure.
HELD_WAIT_REASON = "agent_wait_exceeded"
# bbl.26: the copy of a signed agreement did not leave, or may not have. Nothing in a case waits for the copy, so this
# item holds nothing either, the next agreement and the mailbox included (`holding_items`).
SIGNED_COPY_ITEM = "signed_copy_send_failed"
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
        # bbl.12: a row held after the history-wait limit has Bob as its owner; the item makes the stall visible on the
        # staff screen and the digest until the row moves, and is not a reason to hold the case (`blocking_items`).
        HELD_WAIT_REASON,
        # dy7.11.3: a stranger can cause it by typing a member's address, so it holds nothing of the member, and an open
        # one never stops the next reset.
        "member_reset_needs_staff",
        SIGNED_COPY_ITEM,
    }
)


# bbl.25.1: the exception. These can be about the person after all, so they still hold a question, the NDA and each later
# step (`holding_items`): mail from this person may be sitting uncollected, a withdrawal included, or the CRM cannot tell
# who the person is (several people with this address, or one with another open application), and that can be somebody
# who applied twice. The first closes by itself once the collector is healthy again (`item_resolver`), the others stay
# until staff acknowledge them, after linking the right person.
HOLDS_A_STEP = frozenset(
    {
        "collector_stale",
        "twenty_ambiguous_match",
        "twenty_person_linked_elsewhere",
    }
)


def blocking_items(application):
    """The open items that may hold this case: every open item except the internal ones."""
    return StaffItem.objects.filter(
        application=application, status=StaffItem.Status.OPEN
    ).exclude(reason_code__in=INTERNAL_ONLY)


def holding_items(application):
    """The open items that hold the next step before the applicant hears from us: those of `blocking_items`, and the
    internal ones in `HOLDS_A_STEP`. Until bbl.25.1 nearly every internal item held these steps. An internal item is still
    no owner of the wait (011 section 4.6, `onboarding_guard.owned_conditions`): a step that waits for one runs to the
    wait limit, and the item a person then gets names it."""
    return StaffItem.objects.filter(
        application=application, status=StaffItem.Status.OPEN
    ).exclude(reason_code__in=INTERNAL_ONLY - HOLDS_A_STEP)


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
    if the item was already resolved. An agent actor resolving a reply's review is held to
    `agent_reply_resolution_refusal` first (bbl.5), and must be a registered Bob pair (bbl.21): it raises `Refused` and
    changes nothing."""
    note = clean_note(note)
    if item.reason_code == OWNER_ACTION_REASON and _agent_actor(actor_ref, actor_type):
        # bbl.22: the owner's action happens outside Catalyst, so no agent can verify it; only a person records it.
        raise Refused("owner_action_needs_a_person")
    if _agent_actor(actor_ref, actor_type) and item.reason_code in REPLY_REVIEW_REASONS:
        refusal = (
            ""
            if authority.is_registered_agent(actor_ref, actor_type)
            else "agent_actor_not_registered"
        ) or agent_reply_resolution_refusal(item, code, effects or {})
        if refusal:
            raise Refused(refusal)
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


# bbl.5: the two resolutions Bob may give a reply's review, and what each must carry. Bob never claims an answer that was
# not frozen for this reply, and never records a person's decision (`closed_without_outcome`, whatever its reason) as
# his own: `response_evidence_for` counts `informational_no_response` only from a `user:` actor, and this keeps an agent
# from writing one that would be read as a person's.
AGENT_REPLY_RESOLUTION = "agent_answer_queued"
AGENT_POLICY_RESOLUTION = "confirmed_by_policy"  # Bob applied the question outcomes under the materiality policy
_LIVE_SEND_DISPOSITIONS = ("active", "accepted_by_server", "accepted_by_evidence")


def _agent_actor(actor_ref: str, actor_type) -> bool:
    """Whether the actor is held to the agent's rules (bbl.21). The caller's word is not enough either way: the agent
    type, the `agent:` prefix however it is spelled and the agent's own names all count, so a call that says `staff` but
    carries Bob's reference is gated. A staff reference is `user:<primary key>` and cannot look like Bob's."""
    return authority.is_agent_actor(actor_ref, actor_type)


def agent_reply_resolution_refusal(item, code: str, effects: dict) -> str:
    """The refusal code when an agent may not resolve this reply-review item as `code` with these effects, or an empty
    string. Two resolutions are allowed. `confirmed_by_policy`: Bob applied the reply's question outcomes under the
    materiality policy, so a question link of this reply is applied and the effects name the outcomes.
    `agent_answer_queued` carries the `send_ref` of the agent answer frozen for this very reply: an `AgentReply` of
    this case and message, status `answered`, over the same text derivative, bound to an `agent_answer` message of
    the agent's authority whose reproducible inputs name this reply and which no failure or abandonment has closed.
    The label `answered_by_agent`, a person's decision and any other code are refused, so an item is never marked
    answered with nothing sent. Read only."""
    from .models import AgentReply, QuestionReplyLink

    if code not in (AGENT_REPLY_RESOLUTION, AGENT_POLICY_RESOLUTION):
        return "agent_reply_resolution_not_allowed"
    key = item.dedupe_key or ""
    try:
        message_ref = uuid.UUID(key.removeprefix("inbound:"))
    except ValueError:
        return "accepted_send_required"
    if item.application_id is None or not key.startswith("inbound:"):
        return "accepted_send_required"
    if code == AGENT_POLICY_RESOLUTION:
        # Bob applied the reply's question outcomes under the materiality policy (`processing._apply_outcomes`):
        # its links are applied (in the same transaction, before this call) and the resolution names the outcomes.
        applied = QuestionReplyLink.objects.filter(
            inbound_message__public_id=message_ref,
            inbound_message__application_id=item.application_id,
            state="applied",
        ).exists()
        outcomes = (effects or {}).get("outcomes")
        return (
            ""
            if applied and isinstance(outcomes, dict) and outcomes
            else "applied_outcomes_required"
        )
    try:
        send_ref = uuid.UUID(str((effects or {}).get("send_ref")))
    except ValueError:
        return "accepted_send_required"
    bound = AgentReply.objects.filter(
        application_id=item.application_id,
        message__public_id=message_ref,
        message__application_id=item.application_id,
        status=AgentReply.Status.ANSWERED,
        text_sha256=models.F("message__derived_text_sha256"),
        approved_message__send_ref=send_ref,
        approved_message__application_id=item.application_id,
        approved_message__kind="agent_answer",
        approved_message__authority="agent",
        approved_message__disposition__in=_LIVE_SEND_DISPOSITIONS,
        approved_message__reproducible_inputs__reply=str(message_ref),
    ).exists()
    return "" if bound else "accepted_send_required"


# bbl.1: the review duty tied to one reply. Resolving the last of them is the reply's review outcome. Only
# `reply_needs_review` counts: an `unmatched_known_applicant` message is held as `exception`, never
# `awaiting_processing`, so it has nothing to settle, and the response evidence below reads no other reason.
REPLY_REVIEW_REASONS = frozenset({"reply_needs_review"})
# The coordinator and staff share the one-reopening limit for each message.
REOWN_EVENT = "reply_review_reopened"

# bbl.22: the obligation left when the applicant was told a step was passed to the owner (close reason `passed_to_owner`).
# Keyed `owner_action:<reply public id>`, so `reply_unowned` reads it as owning that reply (every key for a reply carries its
# public id) and one reply opens one item. Only a person resolves it (`owner_action_recorded`).
OWNER_ACTION_REASON = "owner_action_promised"


def owner_action_key(message) -> str:
    return f"owner_action:{message.public_id}"


_OWNING_ACTION_STATES = ("queued", "running", "held")


def _owned_by_pending_work(message) -> bool:
    """True while a queued, running or held action still holds this reply. `process_reply` and
    `interpret_reply` pin the bare public id or `<id>:<question>:<pin>`; `agent_reply` and `interpret_message`
    pin `<id>:<text sha>`. One match on the id (exact, or followed by a colon) covers every kind."""
    from django.db.models import Q

    from workflow.models import PendingAction

    ref = str(message.public_id)
    return PendingAction.objects.filter(
        Q(input_ref=ref) | Q(input_ref__startswith=f"{ref}:"),
        status__in=_OWNING_ACTION_STATES,
    ).exists()


def reply_unowned(message) -> bool:
    """bbl.18.5: True when nothing owns this reply: no open item names it (any reason: every item for a reply carries its
    public id in the key), no question link is pending on it and no queued, running or held action still holds it. Read
    only. A queued reminder for the case is not an owner: it pins the agreement, never the reply."""
    from .models import QuestionReplyLink

    return not (
        StaffItem.objects.filter(
            status=StaffItem.Status.OPEN, dedupe_key__contains=str(message.public_id)
        ).exists()
        or QuestionReplyLink.objects.filter(
            inbound_message=message, state="pending"
        ).exists()
        or _owned_by_pending_work(message)
    )


def unowned_human_replies(application=None, *, open_cases_only: bool = False):
    """bbl.18.5: the replies a person must answer that nothing owns, oldest first: a human message the case can act on
    (trusted, or associated by staff: the ones a reviewer may decide, processing `_decidable`) still `awaiting_processing`
    with no owner (`reply_unowned`). For one application, or for every application when none is given;
    `open_cases_only` leaves out the cases that ended (declined, withdrawn, closed)."""
    messages = InboundMessage.objects.filter(
        status=InboundMessage.Status.AWAITING_PROCESSING,
        classification="human",
        trust_decision__in=("trusted", "staff_associated", "proved_both_mailboxes"),
        application__isnull=False,
    )
    if application is not None:
        messages = messages.filter(application=application)
    if open_cases_only:
        from applications.models import TERMINAL_STAGES

        messages = messages.exclude(application__stage__in=TERMINAL_STAGES)
    return [m for m in messages.order_by("received_at", "pk") if reply_unowned(m)]


def from_our_own_address():
    """Mail whose sender line is the address this service writes from: the signing service sends its notices from it."""
    return Q(from_address__iexact=settings.DEFAULT_FROM_EMAIL)


def mail_without_a_case():
    """bbl.25.20: the stored mail that belongs to no application and that nobody has looked at yet, oldest first, as three
    queries: what somebody else sent, what came from our own address, and what somebody else's machine sent, by its
    headers. Nobody has looked at it while it is still on the rolling digest's list (`unmatched`) or an open item of its
    own names it (too large or impossible to read, two messages with one id, several applications, kept for review). Our
    own notices are most of this mail and would hide a letter among them. They and the machine's mail are counted apart
    and not dropped: anyone can write a sender line, a person's mail can carry a machine's headers, and a bounce can be
    about our own mail."""
    rows = (
        InboundMessage.objects.filter(
            application__isnull=True, status=InboundMessage.Status.EXCEPTION
        )
        .filter(
            Q(exception_reason="unmatched")
            | Exists(
                StaffItem.objects.filter(
                    status=StaffItem.Status.OPEN,
                    dedupe_key=Concat(
                        Value("inbound:"),
                        Cast(OuterRef("public_id"), CharField()),
                        output_field=CharField(),
                    ),
                )
            )
        )
        .order_by("received_at", "pk")
    )
    others = rows.exclude(from_our_own_address())
    machine = Q(classification__in=AUTOMATED_CLASSIFICATIONS)
    return (
        others.exclude(machine),
        rows.filter(from_our_own_address()),
        others.filter(machine),
    )


def technical_items():
    """The open items about Bob's own operation, not about the applicant (what the coordinator treats as technical)."""
    return (
        Q(reason_code="agent_operational_blocker")
        | Q(
            reason_code="agent_outside_authority", dedupe_key__startswith="coordinator:"
        )
        # bbl.12: Bob's own item for a row held past the history-wait limit; the escalated one (another key) is the owner's.
        | Q(reason_code="agent_wait_exceeded", dedupe_key__startswith="held_wait:")
    )


# bbl.18.5 (004 J-08, 016 section 5): while a person owes the applicant an answer, automated mail that would sit beside
# that answer (the signing reminder, the lapse note, the question reminder) waits. Reasons that reserve the case for a
# person: the protective and identity items, the review of a reply, and every Tier 3 agent item (`agent_*` that is not
# technical, `technical_items`).
# The same reasons as the inactivity closure's list (`lifecycle._without_open_closure_concerns`), so a case that may not be
# closed for silence is also not mailed while it waits: protective, identity, the review of a reply, a reply from a known
# applicant that matched no case, an address-change reply, and the Tier 3 agent items. A sender that is not trusted
# (`reply_unverified`, `reply_auth_failed`, `sender_mismatch`) is covered here through its own review item.
RESERVED_REASONS = (
    PROTECTIVE_REASONS
    | frozenset(IDENTITY_HOLDS)
    | REPLY_REVIEW_REASONS
    | frozenset(
        {
            "unmatched_known_applicant",
            "address_change_reply",
            OWNER_ACTION_REASON,
            # bbl.25.31: a first-generation reply still waiting on us holds the reminder and the lapse too.
            "legacy_questions_waiting_existing_reply",
        }
    )
)
HUMAN_REPLY_PENDING = "human_reply_pending"
RESERVED_ITEM_OPEN = "reserved_item_open"


def reserved_items():
    """The items that reserve a case for a person: `RESERVED_REASONS` and the Tier 3 agent items."""
    return Q(reason_code__in=RESERVED_REASONS) | (
        Q(reason_code__startswith="agent_") & ~technical_items()
    )


def person_owed(application) -> tuple[str, str]:
    """`(reason, cause)`: why a person (not Bob) still owes this applicant something, and what the hold is about, or two
    empty strings. The cause names the hold episode: `inbound:<message>` for the oldest reply still waiting, or
    `item:<item>` for the oldest reserved item, so a new reply or a new item is a new episode and the same one is not.

    `human_reply_pending`: a human message from the applicant that the case may act on (`trusted`, or `staff_associated`:
    016 section 5, "a committed trusted reply"; the same filter as `unowned_human_replies`) is still `received` or
    `awaiting_processing`. A sender that is not trusted is covered by its own review item (`RESERVED_REASONS`).
    `reserved_item_open`: an open staff item holds the case for a person (`RESERVED_REASONS`, or a Tier 3 agent item).
    Read only; it never settles, resolves or sends anything."""
    message = (
        InboundMessage.objects.filter(
            application=application,
            status__in=(
                InboundMessage.Status.RECEIVED,
                InboundMessage.Status.AWAITING_PROCESSING,
            ),
            classification="human",
            trust_decision__in=("trusted", "staff_associated", "proved_both_mailboxes"),
        )
        .order_by("pk")
        .first()
    )
    if message is not None:
        return HUMAN_REPLY_PENDING, f"inbound:{message.public_id}"
    item = (
        StaffItem.objects.filter(application=application, status=StaffItem.Status.OPEN)
        .filter(reserved_items())
        .order_by("pk")
        .first()
    )
    if item is not None:
        return RESERVED_ITEM_OPEN, f"item:{item.public_id}"
    return "", ""


def person_owes_applicant(application) -> str:
    """The reason of `person_owed`, or an empty string when nobody owes the applicant anything."""
    return person_owed(application)[0]


def hold_ended(application):
    """When the last hold of ours on this case ended: its pause was lifted, its last reserved item was resolved, or a
    person confirmed that a repeated form is this same case. None when there was none. Until then the silence was ours,
    so the closing note counts its quiet days from here."""
    lifted = application.events.filter(
        kind__in=("automation_resumed", REPEAT_CONFIRMED)
    ).aggregate(at=Max("occurred_at"))["at"]
    resolved = StaffItem.objects.filter(
        reserved_items(), application=application
    ).aggregate(at=Max("resolution__resolved_at"))["at"]
    return max(filter(None, (lifted, resolved)), default=None)


def settle_outcome(
    item,
    *,
    actor_ref: str = "settle_reviewed_reply",
    actor_type=ApplicationEvent.ActorType.SYSTEM,
    approval_ref: str = "",
) -> str:
    """Settle a reply to `processed` once its last review duty is resolved, and say what happened (bbl.1).

    Returns `settled`, `not_applicable` (not a reply review item, or the reply no longer awaits processing),
    `still_owned` or `no_response_evidence`. The reply stays `awaiting_processing` while anything still owns it
    (an open item for the same message, a pending question link, or a queued, running or held action for it),
    and unless `reply_review.response_evidence_for` shows an accepted bound response or a staff-recorded
    `informational_no_response`: a review resolved as "answered" with no accepted send behind it must stay
    visible as actionable. Sends nothing. Runs in its own atomic block (a savepoint inside the caller's), with
    the message row locked before any check. The defaults record the system actor the step always had; Bob's standing
    backfill (a28.9) passes its own actor and its standing reference, which the event then carries. The actor must be
    a registered one (`config.authority.registered_actor`)."""
    from config import authority

    actor_ref, actor_type = authority.registered_actor(actor_ref, actor_type)
    from django.db.models.functions import Now

    from . import reply_review
    from .models import InboundMessage, QuestionReplyLink

    key = item.dedupe_key or ""
    if item.reason_code not in REPLY_REVIEW_REASONS or not key.startswith("inbound:"):
        return "not_applicable"
    try:
        ref = uuid.UUID(key.removeprefix("inbound:"))
    except ValueError:
        return "not_applicable"
    with transaction.atomic():
        message = (
            InboundMessage.objects.select_for_update()
            .filter(public_id=ref, status=InboundMessage.Status.AWAITING_PROCESSING)
            .first()
        )
        if message is None:
            return "not_applicable"
        if (
            StaffItem.objects.filter(
                dedupe_key=key, status=StaffItem.Status.OPEN
            ).exists()
            or QuestionReplyLink.objects.filter(
                inbound_message=message, state="pending"
            ).exists()
            or _owned_by_pending_work(message)
        ):
            return "still_owned"
        if not reply_review.response_evidence(message)["awaiting_flag_superseded"]:
            return "no_response_evidence"
        InboundMessage.objects.filter(pk=message.pk).update(
            status=InboundMessage.Status.PROCESSED, processed_at=Now()
        )
        if message.application_id:
            event(
                message.application,
                "reply_settled_after_review",
                {
                    "message": str(message.public_id),
                    "item": str(item.public_id),
                    **({"approval_ref": approval_ref} if approval_ref else {}),
                },
                actor_type=actor_type,
                actor_ref=actor_ref,
            )
    # No journal entry of its own: a restore replays `staff_item_resolved` through `resolve_item`, which
    # settles the reply again from the same conditions.
    return "settled"


class _DryRun(Exception):
    """Rolls the dry run's savepoint back after the outcome is known."""


def settle_waiting_reply(
    public_id,
    application_id,
    *,
    apply: bool,
    actor_ref: str = "settle_reviewed_reply",
    actor_type=ApplicationEvent.ActorType.SYSTEM,
    approval_ref: str = "",
) -> str:
    """One reply still `awaiting_processing`: settle it when its review item is resolved and nothing else owns it
    (`settle_outcome`), or say why not. The one step the owner's `settle_reviewed_replies` command and Bob's standing
    backfill (a28.9) both run. Returns `settled`, `still_owned`, `no_response_evidence`, `not_awaiting` (the reply no
    longer awaits processing) or `no_resolved_review`. Without `apply` it computes the same outcome and writes nothing
    (the savepoint is rolled back). Sends nothing. The actor must be a registered one
    (`config.authority.registered_actor`)."""
    from django.db import transaction

    from config import authority

    actor_ref, actor_type = authority.registered_actor(actor_ref, actor_type)

    from applications.models import Application

    key = f"inbound:{public_id}"
    item = (
        StaffItem.objects.filter(
            dedupe_key=key,
            reason_code__in=REPLY_REVIEW_REASONS,
            status=StaffItem.Status.RESOLVED,
        )
        .order_by("-pk")
        .first()
    )
    if item is None:
        return "no_resolved_review"
    try:
        with transaction.atomic():
            # Lock order: the application, then the message (settle_outcome locks the message). A running
            # agent_reply or process_reply takes them in that order, and the settle event insert needs the
            # application's key-share lock, so message-first here could deadlock with it.
            if application_id is not None:
                list(
                    Application.objects.select_for_update()
                    .filter(pk=application_id)
                    .values_list("pk", flat=True)
                )
            outcome = settle_outcome(
                item,
                actor_ref=actor_ref,
                actor_type=actor_type,
                approval_ref=approval_ref,
            )
            if not apply:
                raise _DryRun
    except _DryRun:
        pass
    return outcome if outcome != "not_applicable" else "not_awaiting"


def settle_reviewed_reply(item) -> bool:
    """True when this call settled the reply (see `settle_outcome`)."""
    return settle_outcome(item) == "settled"
