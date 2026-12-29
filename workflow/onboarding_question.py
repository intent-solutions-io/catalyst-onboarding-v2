"""Django evidence for the first clarification and its individual follow-ups."""

from datetime import timedelta

from django.conf import settings
from django.db.models import Q

from applications.identity import email_key
from applications.models import (
    Application,
    MemberAgreementOnFile,
    Stage,
    SubmissionVersion,
)
from assessments.models import AssessmentRun
from config.backup import RESTORE_HOLD
from correspondence import cadence, scheduling
from correspondence.models import (
    AddressChange,
    AddressRetention,
    ApprovedMessage,
    Question,
)
from correspondence.outbound import earlier_exchange, send_key
from correspondence.rendering import canonical_digest
from correspondence.staff_items import holding_items
from workflow import business_days
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_receipts import digest
from workflow.onboarding_guard import unreconciled_repeat
from workflow.onboarding_sources import awaiting_release, require


def _assessed_version(application):
    # dy7.9.2: identifiers only, never the submitted answers or the assessment's snapshot and output.
    adopted = application.adoptions.only("submission_version_id").get(
        submission_version__origin="form"
    )
    version_ref = (
        SubmissionVersion.objects.filter(pk=adopted.submission_version_id)
        .values_list("public_id", flat=True)
        .get()
    )
    assessment = AssessmentRun.objects.only("public_id").get(
        application=application,
        adopted_version_id=adopted.submission_version_id,
        round=1,
        status="succeeded",
    )
    return {
        "version": str(version_ref),
        "assessment": str(assessment.public_id),
    }


def question_evidence(action, application):
    """Called inside the publisher's repeatable read-only snapshot; never send or approve."""
    message = ApprovedMessage.objects.get(
        application=application,
        send_ref=action.input_ref,
        kind=ApprovedMessage.Kind.QUESTION,
        disposition=ApprovedMessage.Disposition.ACTIVE,
        supersedes__isnull=True,
        template_version__status="approved",
        template_version__template__key="question_request",
    )
    if (
        action.kind != "send_message"
        or action.subject_type != "application"
        or action.subject_id != application.public_ref
        or not (action.status == "queued" or awaiting_release(action))
        or action.attempts != 0
        or action.idempotency_key != send_key(message.send_ref, 0)
        or application.stage != Stage.AWAITING_ANSWERS
        or not application.contact_verified_at
        or email_key(message.recipient) != application.email_key
        or email_key(application.email) != application.email_key
        or canonical_digest(message.frozen_subject, message.frozen_body)
        != message.content_sha256
        or application.first_generation_records.exists()
        or application.events.filter(kind="adopted_existing_member").exists()
        or unreconciled_repeat(application)
        or Application.objects.filter(email_key=application.email_key)
        .exclude(pk=application.pk)
        .exists()
        or AddressChange.unsettled()
        .filter(
            Q(application=application) | Q(new_address__iexact=application.email_key)
        )
        .exists()
        or AddressRetention.objects.filter(
            application=application, state="pending"
        ).exists()
        or MemberAgreementOnFile.objects.filter(
            email_key=application.email_key
        ).exists()
        or application.provisioning_requests.exists()
        or earlier_exchange(application, message, action)
        or holding_items(application).exists()
        or AutomationPause.objects.filter(
            Q(subject_type="application", subject_id=application.public_ref)
            | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
        ).exists()
    ):
        raise ValueError("unreconciled clarification")
    links = message.question_links.all()
    eligible = links.filter(
        purpose="initial",
        question__application=application,
        question__approval_state=Question.Approval.APPROVED,
        question__status=Question.Status.OPEN,
        question__round=1,
    )
    if (
        not eligible.exists()
        or eligible.count() != links.count()
        or eligible.filter(question__reply_links__isnull=False).exists()
    ):
        raise ValueError("question no longer awaiting initial dispatch")
    return {
        **_assessed_version(application),
        "content": message.content_sha256,
        "questions": sorted(
            str(q) for q in eligible.values_list("question__public_id", flat=True)
        ),
    }


def _delivery(app, message):
    """A completed send and its acceptance event. An evidence resolution
    intentionally leaves the attempt unknown. A filing is never acceptance."""
    ref = str(message.send_ref)
    send = PendingAction.objects.get(
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=ref,
        kind="send_message",
        idempotency_key=send_key(message.send_ref, 0),
        status="done",
        completed_at__isnull=False,
    )
    recovered = message.disposition == "accepted_by_evidence"
    require(
        message.disposition_at
        and (recovered or message.disposition == "accepted_by_server")
    )
    acceptance = app.events.get(
        kind__in=("message_accepted_by_server", "message_accepted_by_evidence"),
        data__send_ref=ref,
    )
    require(
        acceptance.actor_type == "system"
        and acceptance.actor_ref == message.disposition_by
    )
    if recovered:
        require(
            acceptance.kind == "message_accepted_by_evidence"
            and acceptance.data.get("evidence_origin") == "provider"
        )
    else:
        require(
            acceptance.kind == "message_accepted_by_server"
            and acceptance.actor_ref == f"pending_action:{send.pk}"
        )
    app.outbound_messages.filter(
        approved_message=message,
        pending_action=send,
        status="unknown" if recovered else "accepted_by_server",
        server_accepted_at__isnull=recovered,
    ).values_list("pending_action_id", flat=True).get()
    return [ref, message.content_sha256, send.pk, message.disposition]


def _authority(app, question, number, message):
    """Verify the initial approval or this exact timer's authority to freeze."""
    data = {"question": str(question.public_id), "send_ref": str(message.send_ref)}
    approval = app.events.get(
        kind="reminder_queued" if number else "question_approved",
        data__send_ref=data["send_ref"],
        data__question=data["question"],
    )
    require(approval.actor_ref == message.authorized_by and bool(message.authorized_by))
    if number:
        timer = PendingAction.objects.get(
            subject_type="application",
            subject_id=app.public_ref,
            kind=scheduling.REMIND,
            idempotency_key=scheduling.remind_key(question, number),
            input_ref=f"{question.public_id}:{number}",
            status="done",
            completed_at__isnull=False,
        )
        require(
            message.authority == "system_policy"
            and approval.actor_type == "system"
            and approval.actor_ref == f"pending_action:{timer.pk}"
            and type(approval.data.get("n")) is int
            and approval.data == {**data, "n": number}
            # The ledger fences and timestamps the timer before its write callback freezes the message.
            and timer.due_at <= timer.completed_at <= message.authorized_at
        )
    elif message.authority == "system_policy":
        # A single policy-approved letter may ask several distinct questions.
        require(
            approval.actor_type == "system"
            and approval.data == {**data, "authority": "system_policy"}
        )
    else:
        require(
            message.authority == "staff"
            and approval.actor_type == "staff"
            and approval.data == data
        )


def reminder_binding(app, ref, action_id):
    """Reconstruct this obligation at discovery, native observation and dispatch.

    The independent mail reader can reproduce the prior-delivery digest from
    attempt metadata. Only opaque digests leave this snapshot. In particular,
    a reply and its resolution invalidate a receipt even if the status returns
    to open and every round has the same rendered text.
    """
    from workflow.onboarding_nda import protected

    require(
        app.stage == Stage.AWAITING_ANSWERS
        and app.contact_verified_at
        and email_key(app.email) == app.email_key
        and not protected(app)
        and not app.first_generation_records.exists()
        and not app.events.filter(kind="adopted_existing_member").exists()
        and not unreconciled_repeat(app)
        and not app.provisioning_requests.exists()
        and not MemberAgreementOnFile.objects.filter(email_key=app.email_key).exists()
        and not Application.objects.filter(email_key=app.email_key)
        .exclude(pk=app.pk)
        .exists()
    )
    message = ApprovedMessage.objects.get(
        application=app,
        send_ref=ref,
        kind="reminder",
        disposition="active",
        template_version__status="approved",
        template_version__secret_bearing=False,
    )
    action = PendingAction.objects.get(
        pk=action_id,
        subject_type="application",
        subject_id=app.public_ref,
        kind="send_message",
        input_ref=str(message.send_ref),
        idempotency_key=send_key(message.send_ref, 0),
    )
    require(not earlier_exchange(app, message, action))
    # A case can return to awaiting_answers in another assessment round.
    # Its previous partial answer must not revive that round's reminder.
    assessed = _assessed_version(app)
    require(not AssessmentRun.objects.filter(application=app, round__gt=1).exists())
    link = message.question_links.values("question_id", "purpose").get()
    require(link["purpose"] == "reminder")
    question = Question.objects.only(
        "public_id", "application_id", "status", "approved_at"
    ).get(
        pk=link["question_id"],
        application=app,
        approval_state="approved",
        approved_at__isnull=False,
        status__in=("open", "partially_answered"),
        round=1,
    )
    replies = list(
        question.reply_links.order_by("pk").values_list(
            "pk", "inbound_message_id", "state"
        )
    )
    require(all(state == "applied" for _, _, state in replies))
    if question.status == "partially_answered":
        require(bool(replies))
    series = list(
        ApprovedMessage.objects.filter(question_links__question=question)
        .select_related("template_version__template")
        .defer(
            "template_version__body_text",
            "template_version__body_html",
            "reproducible_inputs",
        )
        .order_by("pk")[: settings.CATALYST_REMINDER_MAX + 2]
    )
    require(
        1 <= len(series) - 1 <= settings.CATALYST_REMINDER_MAX and series[-1] == message
    )
    history = []
    for n, current in enumerate(series):
        require(
            current.application_id == app.pk
            and current.supersedes_id is None
            and current.kind == ("reminder" if n else "question")
            and current.template_version_id is not None
            and current.template_version.template.key
            == ("question_reminder" if n else "question_request")
            and email_key(current.recipient) == app.email_key
            and canonical_digest(current.frozen_subject, current.frozen_body)
            == current.content_sha256
            and current.question_links.filter(
                question=question, purpose="reminder" if n else "initial"
            ).exists()
            and (not n or current.question_links.count() == 1)
        )
        _authority(app, question, n, current)
        if current != message:
            history.append(_delivery(app, current))
    days = cadence.question_reminder_days(question)
    last = series[-2].disposition_at
    due = (
        business_days.after(last, days)
        if days
        else last + timedelta(seconds=settings.CATALYST_REMINDER_INTERVAL_SECONDS)
    )
    require(last <= message.authorized_at and business_days.db_now() >= due)
    return {
        "clarification": digest([question.pk, history]),
        "content": message.content_sha256,
        "state": digest(
            [
                assessed,
                question.status,
                replies,
                question.approved_at.isoformat(),
                last.isoformat(),
                due.isoformat(),
                message.template_version_id,
            ]
        ),
    }


def dispatch_ready(app, ref):
    """Worker-only E2 recheck under the case lock, including after a slow
    publication or a restore. The source login never needs reply outcomes,
    mailbox cursor access or the ability to refresh a question."""
    from correspondence.inbound import projected_question_status
    from correspondence.reminders import collection_stale, quiet_until

    now = business_days.db_now()
    if quiet_until(now) or collection_stale(now, now):
        return False
    # A sibling may have reserved its SMTP attempt and released the case
    # lock, or its acceptance may have been proved after a crash. Neither
    # has a server timestamp. Never send into that gap.
    cutoff = now - timedelta(seconds=settings.CATALYST_REMINDER_MIN_GAP_SECONDS)
    if (
        app.outbound_messages.filter(
            Q(server_accepted_at__gt=cutoff)
            | Q(status="sending")
            | (
                Q(status="unknown")
                & ~Q(approved_message__disposition="accepted_by_evidence")
            )
        ).exists()
        or app.approved_messages.filter(
            disposition="accepted_by_evidence", disposition_at__gt=cutoff
        ).exists()
    ):
        return False
    question = Question.objects.filter(
        application=app,
        message_links__approved_message__send_ref=ref,
        message_links__purpose="reminder",
    ).first()
    return (
        question is not None
        and question.status in ("open", "partially_answered")
        and not question.reply_links.exclude(
            state="applied", outcome__in=("satisfied", "partial", "not_addressed")
        ).exists()
        and projected_question_status(question) == question.status
    )
