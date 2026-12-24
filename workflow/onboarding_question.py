"""Django evidence for one previously unattempted first clarification message."""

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
from correspondence.models import (
    AddressChange,
    AddressRetention,
    ApprovedMessage,
    Question,
)
from correspondence.outbound import earlier_exchange, send_key
from correspondence.rendering import canonical_digest
from correspondence.staff_items import holding_items
from workflow.models import AutomationPause
from workflow.onboarding_guard import unreconciled_repeat
from workflow.onboarding_sources import awaiting_release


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
    # dy7.9.2: identifiers only, never the submitted answers or the assessment's snapshot and output.
    adopted = application.adoptions.only("submission_version_id").get(
        submission_version__origin="form"
    )
    version_ref = (
        SubmissionVersion.objects.filter(pk=adopted.submission_version_id)
        .values_list("public_id", flat=True)
        .get()
    )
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
    assessment = AssessmentRun.objects.only("public_id").get(
        application=application,
        adopted_version_id=adopted.submission_version_id,
        round=1,
        status="succeeded",
    )
    return {
        "version": str(version_ref),
        "assessment": str(assessment.public_id),
        "content": message.content_sha256,
        "questions": sorted(
            str(q) for q in eligible.values_list("question__public_id", flat=True)
        ),
    }
