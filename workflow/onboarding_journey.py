"""dy7.11.2: Django evidence for the pre-agreement journey's first-time effects.

Each function runs inside the observer's repeatable, read-only snapshot and reads identifiers
only, never submitted answers, assessment snapshots or outputs, or message text beyond the
digest it recomputes. Each refuses with ValueError unless the queued action is the case's
own, still unfulfilled obligation and the case carries no history another source must
reconcile. Nothing here sends, approves, queues or writes; the snapshot is READ ONLY, so a
write anywhere on these paths would fail the observation rather than happen.
"""

from uuid import UUID

from django.db.models import Q

from applications.confirmation import start_evidence_collection_key
from applications.identity import email_key
from applications.models import (
    Application,
    MemberAgreementOnFile,
    Stage,
    SubmissionVersion,
)
from applications.services import send_receipt_key
from assessments.models import AssessmentRun, QualificationDecision
from config.backup import RESTORE_HOLD
from correspondence.models import AddressChange, AddressRetention, ApprovedMessage
from correspondence.outbound import SEND_STAFF, earlier_exchange, send_key
from correspondence.rendering import canonical_digest
from correspondence.staff_items import blocking_items, hard_bounce_open
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_guard import unreconciled_repeat

from . import onboarding_sources as sources

require = sources.require
OPEN = ("queued", "running", "held", "uncertain")
# Before admission: no agreement, mailbox or membership can exist yet.
PRE_NDA = (
    Stage.CONTACT_VERIFIED,
    Stage.EVIDENCE,
    Stage.ASSESSING,
    Stage.AWAITING_ANSWERS,
    Stage.AWAITING_DECISION,
    Stage.ON_HOLD,
)


def native_journey(application, action, *, retriable=False, staff=False):
    """The invariant the first verification established, shared by every first-time effect.

    One native case with one identity: no first-generation record, repeat or adoption, no
    other application or confirmed or pending address change on that identity, no member
    agreement on file, no agreement or mailbox request yet, nothing paused or bounced.

    `retriable` admits a requeued action (a retry or a lease-expiry recovery is still the
    same unfulfilled obligation) while attempts remain. A send kind passes it only after its
    own outbound-row checks, which are what fence a second send. `staff` is a human-approved
    send: a pause on the case does not hold it (correspondence.outbound), the restore hold does.
    """
    require(
        action.subject_type == "application"
        and action.subject_id == application.public_ref
        and (
            action.status == PendingAction.Status.QUEUED
            or sources.awaiting_release(action)
        )
        and (
            action.attempts == 0
            or (retriable and action.attempts < action.max_attempts)
        )
    )
    key = application.email_key
    require(
        key and not key.startswith("erased:") and email_key(application.email) == key
    )
    require(
        not application.first_generation_records.exists()
        and not application.events.filter(kind="adopted_existing_member").exists()
        and not unreconciled_repeat(application)
    )
    require(
        not Application.objects.filter(email_key=key)
        .exclude(pk=application.pk)
        .exists()
    )
    require(
        not AddressChange.unsettled()
        .filter(Q(application=application) | Q(new_address__iexact=key))
        .exists()
    )
    require(
        not AddressRetention.objects.filter(
            application=application, state="pending"
        ).exists()
    )
    require(not MemberAgreementOnFile.objects.filter(email_key=key).exists())
    require(
        not application.provisioning_requests.exists()
        and not application.agreements.exists()
    )
    pauses = Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
    if not staff:
        pauses |= Q(subject_type="application", subject_id=application.public_ref)
    require(not AutomationPause.objects.filter(pauses).exists())
    require(not hard_bounce_open(application))


def _single_action(action, kind, **match):
    """No other live action of the same kind for this case (or this input)."""
    require(action.kind == kind)
    require(
        not PendingAction.objects.filter(
            kind=kind,
            subject_type="application",
            subject_id=action.subject_id,
            status__in=OPEN,
            **match,
        )
        .exclude(pk=action.pk)
        .exists()
    )


def _verified(application):
    require(application.contact_verified_at is not None)


def _only_adoption(application):
    adoption = application.adoptions.only("submission_version_id").get()
    return (
        SubmissionVersion.objects.filter(
            pk=adoption.submission_version_id, application=application
        )
        .values_list("pk", "public_id")
        .get()
    )


def receipt_evidence(action, application):
    """The one intake receipt of a new submission, before its challenge is answered."""
    _single_action(action, sources.RECEIPT)
    require(action.idempotency_key == send_receipt_key(application.public_ref))
    # The challenge may be answered before the receipt goes out; the receipt is still owed.
    require(
        (
            application.stage == Stage.SUBMITTED
            and application.contact_verified_at is None
        )
        or (
            application.stage == Stage.CONTACT_VERIFIED
            and application.contact_verified_at is not None
        )
    )
    version = application.versions.only("public_id").get(
        public_id=UUID(action.input_ref), version_number=1, origin="form"
    )
    require(not application.versions.exclude(pk=version.pk).exists())
    received = application.events.only("pk").get(
        kind="submission_received", actor_type="applicant", data__version_number=1
    )
    require(
        not application.events.filter(kind="receipt_sent").exists()
        and not application.outbound_messages.filter(
            Q(pending_action=action) | Q(pending_action__kind=sources.RECEIPT)
        ).exists()
        and not PendingAction.objects.filter(
            kind=sources.RECEIPT,
            subject_type="application",
            subject_id=application.public_ref,
        )
        .exclude(pk=action.pk)
        .exists()
    )
    native_journey(application, action, retriable=True)
    return {"version": str(version.public_id), "submitted_event": received.pk}


def evidence_collection_evidence(action, application):
    """Evidence collection for the one adopted version, before any assessment run.

    The coordinator's claims-missing recovery re-queues the finished first action once under
    its own key; that is the only other start action this case may have.
    """
    _single_action(action, sources.EVIDENCE)
    first = start_evidence_collection_key(application.public_ref)
    others = list(
        PendingAction.objects.filter(
            kind=sources.EVIDENCE,
            subject_type="application",
            subject_id=application.public_ref,
        )
        .exclude(pk=action.pk)
        .values("pk", "status", "idempotency_key", "input_ref")
    )
    if action.idempotency_key == first:
        require(not others)
    else:
        require(len(others) == 1)
        original = others[0]
        require(
            original["status"] == PendingAction.Status.DONE
            and original["idempotency_key"] == first
            and original["input_ref"] == action.input_ref
            and action.idempotency_key == f"claims_missing_recovery:{original['pk']}"
        )
    require(application.stage == Stage.CONTACT_VERIFIED)
    _verified(application)
    _, version = _only_adoption(application)
    require(str(version) == action.input_ref)
    require(not AssessmentRun.objects.filter(application=application).exists())
    native_journey(application, action, retriable=True)
    return {"version": str(version)}


def assessment_evidence(action, application):
    """The case's own queued run, with no invocation recorded and no decision yet."""
    run = AssessmentRun.objects.only("public_id", "status", "adopted_version_id").get(
        application=application, public_id=UUID(action.input_ref)
    )
    _single_action(action, sources.ASSESS)
    require(action.idempotency_key == f"{sources.ASSESS}:{run.public_id}")
    require(application.stage == Stage.ASSESSING)
    _verified(application)
    if action.attempts == 0:
        require(
            run.status == AssessmentRun.Status.QUEUED and not run.invocations.exists()
        )
    else:
        # A retry follows its own earlier attempts: a rejected answer requeues the run, a dead
        # worker leaves it reserved with an invocation still started. At most one invocation per
        # attempt, and the run is neither finished nor decided.
        require(
            run.status in (AssessmentRun.Status.QUEUED, AssessmentRun.Status.RESERVED)
            and run.invocations.count() <= action.attempts
        )
    require(
        not AssessmentRun.objects.filter(
            application=application, status__in=("queued", "reserved")
        )
        .exclude(pk=run.pk)
        .exists()
    )
    adopted, _ = _only_adoption(application)
    require(run.adopted_version_id == adopted)
    require(not QualificationDecision.objects.filter(application=application).exists())
    native_journey(application, action, retriable=True)
    return {"run": str(run.public_id)}


def routine_evidence(action, application):
    """The routine decision on the case's current, succeeded run, with no decision recorded."""
    run = AssessmentRun.objects.only("public_id", "status").get(
        application=application, public_id=UUID(action.input_ref)
    )
    _single_action(action, sources.ROUTINE)
    key = f"{sources.ROUTINE}:{run.public_id}"
    if action.idempotency_key != key:
        # 9kg.124: the one further row the coordinator queues for a run (`routine.requeue`), under its own key, and only
        # after the coordinator recorded it and with no clarification yet sent or refused for the run.
        require(action.idempotency_key == f"{key}:retry1")
        require(
            application.events.filter(
                kind="routine_advance_requeued", data__run=str(run.public_id)
            ).exists()
            and not application.events.filter(
                kind__in=(
                    "routine_clarification_sent",
                    "routine_clarification_refused",
                ),
                data__run=str(run.public_id),
            ).exists()
        )
    require(application.stage == Stage.AWAITING_DECISION)
    _verified(application)
    require(run.status == AssessmentRun.Status.SUCCEEDED)
    latest = (
        AssessmentRun.objects.filter(application=application)
        .order_by("-id")
        .values_list("pk", flat=True)
        .first()
    )
    require(latest == run.pk)
    require(not QualificationDecision.objects.filter(application=application).exists())
    native_journey(application, action, retriable=True)
    return {"run": str(run.public_id)}


def coordinator_evidence(action, application, effect):
    """The coordinator's verdict for this case, recomputed in this snapshot.

    `classify` only reads: it is the coordinator's own primary dispatch condition, and the
    snapshot is READ ONLY. Only the two pre-decision actions and the routine-advance requeue
    (9kg.124, an awaiting_decision case) are ever discovered. The requeue's owner-approval read is
    left out (`approvals=False`): this role cannot read it and the receipt attests the obligation.
    """
    from assessments import coordinator

    require(effect in sources.COORDINATOR)
    _single_action(action, coordinator.KIND)
    require(
        action.input_ref == ""
        and action.idempotency_key.startswith(
            f"{coordinator.KIND}:{application.public_ref}:"
        )
    )
    verdict = coordinator.classify(application, record_only=False, approvals=False)
    require(verdict.kind == coordinator.NEXT and verdict.action == effect)
    _verified(application)
    items = set(blocking_items(application).values_list("reason_code", flat=True))
    if effect == "requeue_missing_assessment":
        # a28.6: the one open item a technical rerun may stand beside is the failed run's own `assessment_failed`.
        require(
            application.stage == Stage.ASSESSING
            and (
                not items
                or (
                    items == {"assessment_failed"}
                    and coordinator.technical_rerun(application)
                )
            )
        )
        require(
            not AssessmentRun.objects.filter(
                application=application, status__in=("queued", "reserved")
            ).exists()
        )
    elif effect == coordinator.ROUTINE_REQUEUE:
        require(
            application.stage == Stage.AWAITING_DECISION
            and items == {"routine_advance_failed"}
            and coordinator.routine_requeue_due(application, approvals=False)
        )
    else:
        require(
            application.stage == Stage.CONTACT_VERIFIED and items == {"claims_missing"}
        )
        require(not AssessmentRun.objects.filter(application=application).exists())
    require(not QualificationDecision.objects.filter(application=application).exists())
    native_journey(application, action, retriable=True)
    return {"verdict": verdict.code}


def service_reply_evidence(action, application, content):
    """One human-approved staff reply, never sent, to a pre-NDA applicant's verified address."""
    message = ApprovedMessage.objects.only(
        "send_ref",
        "recipient",
        "content_sha256",
        "frozen_subject",
        "frozen_body",
    ).get(
        application=application,
        send_ref=action.input_ref,
        kind=ApprovedMessage.Kind.STAFF_MESSAGE,
        authority=ApprovedMessage.Authority.STAFF,
        staff_draft__isnull=False,
        disposition=ApprovedMessage.Disposition.ACTIVE,
        supersedes__isnull=True,
    )
    _single_action(action, SEND_STAFF, input_ref=action.input_ref)
    require(action.idempotency_key == send_key(message.send_ref, 0))
    require(application.stage in PRE_NDA)
    _verified(application)
    require(
        message.content_sha256 == content
        and canonical_digest(message.frozen_subject, message.frozen_body) == content
        and email_key(message.recipient) == application.email_key
    )
    require(not earlier_exchange(application, message, action))
    native_journey(application, action, retriable=True, staff=True)
    return {"message": str(message.send_ref), "content": content}


def evidence(action, application, request):
    effect = request["effect"]
    if effect == sources.RECEIPT:
        return receipt_evidence(action, application)
    if effect == sources.EVIDENCE:
        return evidence_collection_evidence(action, application)
    if effect == sources.ASSESS:
        return assessment_evidence(action, application)
    if effect == sources.ROUTINE:
        return routine_evidence(action, application)
    if effect in sources.COORDINATOR:
        return coordinator_evidence(action, application, effect)
    require(effect == sources.SERVICE_REPLY)
    return service_reply_evidence(action, application, request["content"])
