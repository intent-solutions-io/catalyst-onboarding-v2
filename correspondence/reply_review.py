"""Evidence for deciding whether an unanswered message still needs a human review (023 §17)."""

import hashlib
from collections import defaultdict
from uuid import UUID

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
# bbl.26: a removal that alone does not change what the staff clearance accepts. A signing link stands in the mail the
# applicant answered, and until redaction version 5 it was stored with the reply.
UNREMARKABLE = {"signing_link"}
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
            or set(message.redactions) - UNREMARKABLE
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


def response_evidence_for(application_id, messages):
    """Read the decisions, frozen responses and transport receipts for these incoming messages.

    All joins are case- and message-bound. A case-wide send, a resolution label, and
    an SMTP acceptance each make different claims. Return only public-safe codes.
    """
    from .models import AgentReply, ApprovedMessage, OutboundMessage, QuestionReplyLink

    messages = {m.pk: m for m in messages if m.application_id == application_id}
    result = {
        key: {
            "response": "unknown_historical_handling",
            "review": "no_review_record",
            "referral": "no_linked_referral",
            "awaiting_flag_superseded": False,
            "referral_approved": False,
        }
        for key in messages
    }
    if application_id is None or not messages:
        return result
    by_dedupe = {f"inbound:{m.public_id}": m.pk for m in messages.values()}
    items = StaffItem.objects.filter(
        application_id=application_id, dedupe_key__in=by_dedupe
    ).values_list(
        "pk",
        "dedupe_key",
        "reason_code",
        "status",
        "resolution__resolution_code",
        "resolution__resolved_by",
        "resolution__effects__reason",
        "resolution__effects__send_ref",
        "resolution__effects__referral_items",
    )
    authorized_referrals = defaultdict(set)
    by_item = {}
    staff_refs = defaultdict(set)
    for item_id, dedupe, reason, status, code, actor, decision, ref, referrals in items:
        key = by_dedupe[dedupe]
        by_item[item_id] = (key, reason, status)
        if reason != REVIEW:
            continue
        facts = result[key]
        if status == "open":
            facts["review"] = "staff_response_outstanding"
        elif facts["review"] == "no_review_record":
            facts["review"] = "review_resolved"
        if code != "closed_without_outcome" or not (actor or "").startswith("user:"):
            continue
        if decision == "informational_no_response":
            facts["response"] = "informational_no_response"
        elif decision == "approved_referral" and isinstance(referrals, list):
            authorized_referrals[key].update(
                item for item in referrals if type(item) is int
            )
        elif decision in ("staff_response_accepted", "passed_to_owner"):
            try:
                staff_refs[UUID(str(ref))].add(key)
            except ValueError:
                continue

    readings = AgentReply.objects.filter(
        application_id=application_id,
        message_id__in=messages,
        status__in=("answered", "escalated"),
    ).values_list(
        "message_id",
        "status",
        "code",
        "staff_item_id",
        "approved_message_id",
        "text_sha256",
    )
    agent_sends = defaultdict(set)
    for key, status, code, item_id, approved_id, digest in readings:
        if not digest or digest != messages[key].derived_text_sha256:
            continue
        if status == "answered" and approved_id:
            agent_sends[approved_id].add(key)
        elif item_id in by_item:
            bound_key, reason, state = by_item[item_id]
            if key == bound_key and reason == f"agent_{code}":
                facts = result[key]
                if item_id in authorized_referrals[key]:
                    facts["referral_approved"] = True
                if state == "open":
                    facts["referral"] = "referral_awaiting_substantive_resolution"
                elif facts["referral"] == "no_linked_referral":
                    facts["referral"] = "referral_recorded"

    approved = (
        ApprovedMessage.objects.filter(application_id=application_id)
        .filter(
            Q(pk__in=agent_sends, kind="agent_answer", authority="agent")
            | Q(send_ref__in=staff_refs, kind="staff_message", authority="staff")
        )
        .values_list(
            "pk",
            "send_ref",
            "kind",
            "authorized_at",
            "reproducible_inputs__reply",
            "disposition",
        )
    )
    sends = defaultdict(set)
    outcomes = defaultdict(set)
    active = {row[0] for row in approved if row[5] == "active"}
    for send_id, ref, kind, at, reply_ref, disposition in approved:
        for key in agent_sends[send_id] if kind == "agent_answer" else staff_refs[ref]:
            incoming = messages[key]
            if at < incoming.received_at or (
                kind == "agent_answer" and reply_ref != str(incoming.public_id)
            ):
                continue
            sends[send_id].add(key)
            if disposition == "accepted_by_evidence":
                outcomes[key].add("provider_acceptance_reconciled")
            elif disposition in (
                "rejected_permanent",
                "retries_exhausted",
                "transport_blocked",
            ):
                outcomes[key].add("send_failed")
            elif disposition in ("operator_abandoned", "superseded"):
                outcomes[key].add("send_closed_without_acceptance")
            else:
                outcomes[key].add("response_prepared")
    for send_id, state, accepted, filing in OutboundMessage.objects.filter(
        application_id=application_id, approved_message_id__in=sends
    ).values_list(
        "approved_message_id", "status", "server_accepted_at", "filed_copy_state"
    ):
        for key in sends[send_id]:
            if (
                state == "accepted_by_server"
                and accepted
                and accepted >= messages[key].received_at
            ):
                outcomes[key].add(
                    "smtp_accepted_filed" if filing == "filed" else "smtp_accepted"
                )
            elif state in ("unknown", "sending"):
                outcomes[key].add("send_outcome_unknown")
            elif state == "transport_blocked" and send_id in active:
                # dy7.9.15: while the message is still active the block is a queued retry (the ladder), not a failure.
                outcomes[key].add("temporary_send_failure")
            elif state in ("rejected_permanent", "transport_blocked"):
                outcomes[key].add("send_failed")
            elif state == "rejected_temporary":
                outcomes[key].add("temporary_send_failure")
    pending = set(
        QuestionReplyLink.objects.filter(
            inbound_message_id__in=messages, state="pending"
        ).values_list("inbound_message_id", flat=True)
    )
    for key, facts in result.items():
        for code in (
            "smtp_accepted_filed",
            "smtp_accepted",
            "provider_acceptance_reconciled",
            "send_outcome_unknown",
            "send_failed",
            "send_closed_without_acceptance",
            "temporary_send_failure",
            "response_prepared",
        ):
            if code in outcomes[key]:
                facts["response"] = code
                break
        facts["awaiting_flag_superseded"] = (
            messages[key].status == "awaiting_processing"
            and key not in pending
            and facts["review"] == "review_resolved"
            and facts["referral"] != "referral_awaiting_substantive_resolution"
            and facts["response"]
            in (
                "smtp_accepted_filed",
                "smtp_accepted",
                "provider_acceptance_reconciled",
                "informational_no_response",
            )
        )
    return result


def response_evidence(message):
    return response_evidence_for(message.application_id, [message])[message.pk]
