"""Action-specific applicant confirmations. The ledger sends immutable instructions, never a stored bearer."""

import hashlib
import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models.functions import Now
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from applications.models import Application
from workflow.models import AutomationPause
from . import address_change, address_retention
from .messages import verified_address
from .models import (
    ApprovedMessage,
    AddressChange,
    QuestionReplyLink,
    ReplyInterpretation,
)
from .staff_items import event, hard_bounce_open

REQUEST = "mail_action_proof_requested"
ACCEPT = "mail_action_proof_confirmed"
VOID = "mail_action_proof_invalidated"
PLACEHOLDER = "[single-use confirmation link]"
LIFETIME = timedelta(hours=24)
PREFIX = "/confirm/action-"


def signer():
    return signing.Signer(
        key=settings.CATALYST_VERIFICATION_KEY,
        fallback_keys=settings.CATALYST_VERIFICATION_FALLBACK_KEYS,
        salt="catalyst.mail-action.v1",
    )


def register(application, message, purpose, subject, binding=""):
    event(
        application,
        REQUEST,
        {
            "send": str(message.send_ref),
            "purpose": purpose,
            "subject": str(subject),
            "binding": binding,
        },
    )


def request_for(message):
    return message.application.events.filter(
        kind=REQUEST, data__send=str(message.send_ref)
    ).first()


def paused(app):
    return AutomationPause.objects.filter(
        subject_type="application", subject_id=app.public_ref
    ).exists()


def current_evidence(app):
    version = app.adoptions.values_list(
        "submission_version__public_id", flat=True
    ).first()
    generation = (
        app.address_changes.filter(state="confirmed")
        .order_by("-resolved_at", "-id")
        .values_list("public_id", flat=True)
        .first()
    )
    return {"version": str(version), "recipient_generation": str(generation)}


def reading_context(reading):
    app = reading.application
    message = reading.message
    pending = list(
        QuestionReplyLink.objects.filter(inbound_message=message, state="pending")
        .order_by("question_id")
        .values_list("question__public_id", flat=True)
    )
    fields = [
        str(app.public_ref),
        current_evidence(app),
        app.events.filter(kind="assessment_queued")
        .order_by("-id")
        .values_list("data__run", flat=True)
        .first(),
        str(reading.public_id),
        str(message.public_id),
        message.derived_text_sha256,
        reading.proposals,
        [str(q) for q in pending],
    ]
    return hashlib.sha256(
        json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def request_reading(app, reading, *, replacing=None):
    reading.refresh_from_db()
    requests = app.events.filter(kind=REQUEST, data__subject=str(reading.public_id))
    if not verified_address(app) or (replacing is None and requests.exists()):
        return
    if replacing:
        if requests.order_by("-id").first() != replacing or requests.count() >= 2:
            return
        event(app, VOID, {"send": replacing.data["send"], "reason": "renewed"})

    message = address_change._freeze(
        app,
        verified_address(app),
        "Confirm the answers for your onboarding request",
        "Please review the answers to be used for your community onboarding request. Open the link and confirm only if these are your answers.\n\n"
        + PLACEHOLDER,
        actor="policy:reply_confirmation",
    )
    register(app, message, "answers", reading.public_id, reading_context(reading))
    return message


def active(message, record, *, allow_expired=False):
    app = message.application
    from config.backup import RESTORE_HOLD

    lifetime = (
        LIFETIME
        if record and record.data.get("purpose") == "answers"
        else timedelta(days=address_change.days())
    )
    if (
        record is None
        or AutomationPause.objects.filter(
            subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
        ).exists()
        or app.events.filter(
            kind__in=(ACCEPT, VOID), data__send=str(message.send_ref)
        ).exists()
        or (
            not allow_expired
            and not app.events.filter(
                pk=record.pk, occurred_at__gt=Now() - lifetime
            ).exists()
        )
        or paused(app)
        or address_change.send_identity_held(message, app)
        or hard_bounce_open(app)
    ):
        return False
    if record.data["purpose"] == "answers":
        reading = (
            ReplyInterpretation.objects.select_related("application", "message")
            .filter(
                application=app, public_id=record.data["subject"], status="completed"
            )
            .first()
        )
        return (
            reading is not None
            and app.stage == "awaiting_answers"
            and verified_address(app) == message.recipient
            and reading.message.status == "awaiting_processing"
            and reading.message.trust_decision == "trusted"
            and reading.message.auth_evidence not in address_change.BAD_EVIDENCE
            and reading.text_sha256 == reading.message.derived_text_sha256
            and reading_context(reading) == record.data["binding"]
            and settings.CATALYST_REPLY_INTERPRETATION_ACTIVATION == 2
        )
    return record.data["purpose"] in (
        "old_address",
        "new_address",
        *address_retention.PURPOSES,
    ) and address_change.send_allowed(message, app)


def wire_body(message, body):
    record = request_for(message)
    if not active(message, record) or PLACEHOLDER not in body:
        return None
    return body.replace(
        PLACEHOLDER,
        settings.CATALYST_PUBLIC_BASE_URL
        + PREFIX
        + signer().sign(message.send_ref.hex)
        + "/",
    )


def _act(message, record):
    app = message.application
    purpose = record.data["purpose"]
    if purpose in address_retention.PURPOSES:
        return address_retention.confirm(app, message, record)
    if purpose in ("old_address", "new_address"):
        change = AddressChange.objects.select_for_update().get(
            application=app, public_id=record.data["subject"], state="pending"
        )
        old = purpose == "old_address"
        if message.pk != (
            change.verified_request_id if old else change.new_address_challenge_id
        ):
            return False
        event(app, ACCEPT, record.data, actor_type="applicant")
        AddressChange.objects.filter(pk=change.pk).update(
            **{("verified_confirmed_at" if old else "new_confirmed_at"): Now()}
        )
        address_change.complete_if_ready(app)
        return True
    from .processing import InterpretMessage, QuestionProposal, reply_policy_refusal

    reading = ReplyInterpretation.objects.select_related("message").get(
        application=app, public_id=record.data["subject"]
    )
    proposals = [
        QuestionProposal(row["question"], row["outcome"]) for row in reading.proposals
    ]
    questions = [
        link.question
        for link in QuestionReplyLink.objects.select_related("question")
        .filter(inbound_message=reading.message, state="pending")
        .order_by("question_id")
    ]
    if reply_policy_refusal(app, reading.message, proposals, reading.flags, questions):
        return False
    with transaction.atomic():
        event(
            app,
            ACCEPT,
            {
                **record.data,
                "message": str(reading.message.public_id),
                "text_sha256": reading.text_sha256,
                **current_evidence(app),
                "outcomes": {p.question_id: p.outcome for p in proposals},
            },
            actor_type="applicant",
        )
        InterpretMessage()._apply_by_policy(
            reading.message, reading, proposals, reading.flags, questions
        )
        if QuestionReplyLink.objects.filter(
            inbound_message=reading.message, state="pending"
        ).exists():
            transaction.set_rollback(True)
            return False
    return True


@require_http_methods(["GET", "POST"])
@transaction.atomic
def confirm(request, token):
    try:
        ref = uuid.UUID(hex=signer().unsign(token))
    except signing.BadSignature, ValueError:
        ref = None
    app = (
        Application.objects.select_for_update()
        .filter(approved_messages__send_ref=ref)
        .first()
        if ref
        else None
    )
    message = (
        ApprovedMessage.objects.filter(application=app, send_ref=ref).first()
        if app
        else None
    )
    record = request_for(message) if message else None
    context = {}
    if (
        record
        and message.disposition in ("accepted_by_server", "accepted_by_evidence")
        and active(message, record)
    ):
        if request.method == "POST":
            context["confirmed"] = _act(message, record)
        else:
            context["purpose"] = record.data["purpose"]
            if context["purpose"] == "answers":
                reading = ReplyInterpretation.objects.get(
                    application=app, public_id=record.data["subject"]
                )
                context["answer"] = reading.message.derived_text
                context["questions"] = [
                    link.question.text
                    for link in QuestionReplyLink.objects.select_related("question")
                    .filter(inbound_message=reading.message, state="pending")
                    .order_by("question_id")
                ]
            elif context["purpose"] in address_retention.PURPOSES:
                retention = address_retention.owning(message)
                context["other"] = retention.other_address
                context["original"] = retention.verified_request.recipient
                context["covered"] = address_retention.covered(retention)
            else:
                change = AddressChange.objects.get(
                    application=app, public_id=record.data["subject"]
                )
                context["destination"] = change.new_address
    elif (
        record
        and record.data["purpose"] == "answers"
        and message.disposition in ("accepted_by_server", "accepted_by_evidence")
        and active(message, record, allow_expired=True)
        and app.events.filter(
            kind=REQUEST, data__subject=record.data["subject"]
        ).count()
        < 2
    ):
        if request.method == "POST" and request.POST.get("renew") == "yes":
            reading = ReplyInterpretation.objects.get(
                application=app, public_id=record.data["subject"]
            )
            context["renewed"] = bool(request_reading(app, reading, replacing=record))
        else:
            context["renew"] = True
    return render(
        request,
        "correspondence/mail_proof.html",
        context,
        status=200
        if context.get("confirmed")
        or context.get("purpose")
        or context.get("renew")
        or context.get("renewed")
        else 410,
    )


def confirms_manifest_answer(application, answer, version):
    """A restored or historical automated decision needs the evidence bound to its original case and answer."""
    link = QuestionReplyLink.objects.filter(
        question__application=application,
        question__public_id=answer["question"],
        inbound_message__public_id=answer["message"],
        state="applied",
        outcome=answer["outcome"],
    ).first()
    if not link:
        return False
    return application.events.filter(
        kind=ACCEPT,
        actor_type="applicant",
        data__version=version,
        data__recipient_generation=current_evidence(application)[
            "recipient_generation"
        ],
        data__message=answer["message"],
        data__text_sha256=answer["text_sha256"],
        data__outcomes__contains={answer["question"]: answer["outcome"]},
    ).exists()


def invalidate_outstanding(cause):
    from applications.models import ApplicationEvent

    requests = ApplicationEvent.objects.filter(
        kind=REQUEST,
        occurred_at__gt=Now() - max(LIFETIME, timedelta(days=address_change.days())),
    ).select_related("application")
    for req in requests.iterator():
        if not req.application.events.filter(
            kind__in=[ACCEPT, VOID], data__send=req.data["send"]
        ).exists():
            event(req.application, VOID, {"send": req.data["send"], "reason": cause})
    address_retention.links_voided()


def _both_accepted(application, subject, sides) -> bool:
    return all(
        application.events.filter(
            kind=ACCEPT,
            actor_type="applicant",
            data__subject=str(subject),
            data__purpose=purpose,
            data__send=str(sent.send_ref),
        ).exists()
        for purpose, sent in sides
    )


def missing_recipient_proofs(entries):
    """Only opaque intent identifiers survive outside the backup. An intent alone never changes an address."""
    from .models import AddressChange, AddressRetention

    for entry in entries:
        if entry.kind not in ("recipient_change", "recipient_retention"):
            continue
        ref = entry.key.removeprefix("case:")
        from config.post_restore import erased

        if Application.objects.filter(erased(), public_ref=ref).exists():
            continue
        if entry.kind == "recipient_retention":
            retention = (
                AddressRetention.objects.filter(
                    application__public_ref=ref,
                    public_id=entry.data["retention"],
                    state="confirmed",
                )
                .select_related("application")
                .first()
            )
            if not retention or not _both_accepted(
                retention.application,
                retention.public_id,
                (
                    (address_retention.ORIGINAL, retention.verified_request),
                    (address_retention.OTHER, retention.other_challenge),
                ),
            ):
                return True
            continue
        change = (
            AddressChange.objects.filter(
                application__public_ref=ref,
                public_id=entry.data["change"],
                state="confirmed",
            )
            .select_related("application")
            .first()
        )
        if not change or not _both_accepted(
            change.application,
            change.public_id,
            (
                ("old_address", change.verified_request),
                ("new_address", change.new_address_challenge),
            ),
        ):
            return True
    return False
