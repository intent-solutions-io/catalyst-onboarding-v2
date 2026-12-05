"""Read-only cohort accounting. Existing case services own all decisions and transitions."""

from collections import Counter
from datetime import datetime, time, timezone
from statistics import median
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Exists, F, OuterRef, Q

from agreements.completion import prerequisites
from agreements.models import AgreementInstance, AgreementType
from applications.models import Application, ApplicationEvent, Stage
from assessments import coordinator, policy
from assessments.models import QualificationDecision
from correspondence.models import OutboundMessage, StaffItemResolution
from firstgen.models import ImportedCase
from provisioning.credentials import ITEM_ACTIVATION, ITEM_SETUP
from provisioning.core import automatically_released
from provisioning.models import CommunityAccess, ProvisioningRequest


class InvalidWindow(ValueError):
    """A public-safe cohort selection error."""


def _mailbox(application, events):
    """Match verification, welcome and first activation to one request and setup series."""
    for activation in events.filter(kind="provisioning_activated").order_by(
        "occurred_at"
    ):
        ref = activation.data.get("request")
        try:
            ref = str(UUID(str(ref)))
        except ValueError:
            continue
        request = (
            ProvisioningRequest.objects.filter(
                application=application,
                public_id=ref,
                status="active",
                reservation__application=application,
                reservation__released_at__isnull=True,
            )
            .only(
                "pk",
                "public_id",
                "method",
                "prerequisite_digest",
                "application_id",
                "approved_by",
                "created_at",
            )
            .first()
        )
        if request is None:
            continue
        proof = request.evidence.filter(created_at__lte=activation.occurred_at)
        if request.method == "checklist":
            creator = proof.filter(kind="checklist_created").first()
            verified = (
                creator
                and proof.filter(kind="checklist_attested")
                .exclude(actor_ref=creator.actor_ref)
                .exists()
            )
        else:
            verified = proof.filter(kind="adapter_read").exists()
        if not verified:
            continue
        bound = events.filter(data__request=ref)
        if not bound.filter(
            kind="provisioning_verified", occurred_at__lte=activation.occurred_at
        ).exists():
            continue
        for setup in request.setups.filter(
            state="completed", completed_at__lte=activation.occurred_at
        ).only("mode", "series"):
            if setup.mode == "one_time_password":
                sent = bound.filter(
                    kind="provisioning_welcome_password_sent",
                    data__series=setup.series,
                    occurred_at__lte=activation.occurred_at,
                ).first()
                if sent:
                    return request, max(sent.occurred_at, activation.occurred_at)
            else:
                # The activation worker freezes the welcome in the same transaction.
                sent = (
                    OutboundMessage.objects.filter(
                        application=application,
                        approved_message__kind="welcome",
                        approved_message__authorized_by=activation.actor_ref,
                        approved_message__application=application,
                        status="accepted_by_server",
                        sent_at__isnull=False,
                    )
                    .order_by("sent_at")
                    .only("sent_at")
                    .first()
                )
                if (
                    sent
                    and bound.filter(
                        kind="provisioning_setup_invited", data__series=setup.series
                    ).exists()
                ):
                    return request, max(sent.sent_at, activation.occurred_at)
    return None, None


def _agreements(application, required, request):
    refs, digest, problem = prerequisites(application)
    if problem or digest != request.prerequisite_digest or not required <= refs.keys():
        return False
    verified = AgreementInstance.objects.filter(
        application=application,
        replaced_at__isnull=True,
        signing_status="signing_complete_verified",
        custody_status="stored_verified",
        documents__observation__instance_id=F("pk"),
        documents__stored_at__lte=request.created_at,
        documents__observation__source="read",
        documents__observation__identity_match=True,
        documents__observation__recipients_match=True,
        documents__observation__all_required_signed=True,
    )
    return bool(required) and required <= set(
        verified.values_list("agreement_type__key", flat=True)
    )


def _community_verified(application):
    access = (
        CommunityAccess.objects.filter(application=application)
        .only(
            "revoked",
            "requires_review",
            "desired_roles",
            "verified_roles",
            "revision",
        )
        .first()
    )
    return bool(
        access
        and not access.revoked
        and not access.requires_review
        and access.desired_roles
        and set(access.desired_roles) <= set(access.verified_roles)
        and access.receipts.filter(
            revision=access.revision, outcome="roles_verified"
        ).exists()
    )


def _recovery(history, request, finished):
    return (
        history.filter(
            kind="provisioning_setup_resumed",
            data__request=str(request.public_id),
        ).exists()
        or request.evidence.filter(
            kind="staff_confirmed",
            facts__decision="ours",
            created_at__lte=finished,
        ).exists()
        or StaffItemResolution.objects.filter(
            item__application_id=request.application_id,
            item__dedupe_key=f"provisioning:{request.public_id}",
            resolved_at__lte=finished,
        )
        .filter(
            Q(item__reason_code=ITEM_ACTIVATION, resolution_code="retried")
            | Q(item__reason_code=ITEM_SETUP, resolution_code="reissued")
        )
        .exists()
    )


def _automatic_evidence(application, history, decision, request):
    dispatch = history.filter(
        kind="agreements_activated",
        data__mode="production_workflow",
        data__decision=str(decision.public_id),
    ).exists()
    staff_envelopes = application.agreements.filter(
        replaced_at__isnull=True,
        agreement_type__required=True,
        recipients__who="staff",
        recipients__required=True,
    )
    countersigned = all(
        history.filter(
            kind="agreement_countersigned",
            data__instance=str(ref),
            actor_ref__startswith="pending_action:",
        ).exists()
        for ref in staff_envelopes.values_list("public_id", flat=True).distinct()
    )
    return (
        decision.reason_code == "routine_advance"
        and decision.actor_ref.startswith("policy:routine_advance:")
        and history.filter(
            kind="evidence_collection_complete",
            data__version=str(decision.adopted_version.public_id),
        ).exists()
        and decision.run_id
        and history.filter(
            kind="routine_policy_evaluated",
            data__run=str(decision.run.public_id),
            data__outcome=policy.ADVANCE,
            data__activation=2,
        ).exists()
        and dispatch
        and countersigned
        and request.approved_by == "auto-release"
        and automatically_released(application, request)
    )


def report(start, end):
    """Snapshot now of applications created within a half-open UTC date range."""
    if not 0 < (end - start).days <= 366:
        raise InvalidWindow("Choose an intake window between one and 366 days")
    lower, upper = (
        datetime.combine(day, time.min, timezone.utc) for day in (start, end)
    )
    origins, routes, waits = Counter(), Counter(), Counter()
    counts = dict.fromkeys(
        (
            "native_core_completed",
            "native_active_incomplete_evidence",
            "routine_chain_without_recorded_staff",
            "native_completed_with_staff_account_decision",
            "native_completed_with_recorded_recovery",
            "current_verified_community_access",
            "native_completed_with_case_account_activity",
            "confirmed_intake_profiles",
        ),
        0,
    )
    durations, verification = [], []
    intake_processing, applicant_response, provider_create = [], [], []
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cursor.execute("SELECT transaction_timestamp()")
            observed = cursor.fetchone()[0]
        scoped_events = ApplicationEvent.objects.filter(application_id=OuterRef("pk"))
        cohort = (
            Application.objects.filter(created_at__gte=lower, created_at__lt=upper)
            .annotate(
                adopted=Exists(scoped_events.filter(kind="adopted_existing_member")),
                imported=Exists(
                    ImportedCase.objects.filter(application_id=OuterRef("pk"))
                ),
                native_intake=Exists(
                    scoped_events.filter(
                        kind="submission_received", actor_type="applicant"
                    )
                ),
            )
            .only("id", "stage", "created_at", "public_ref", "contact_verified_at")
        )
        if cohort.count() > 500:
            raise InvalidWindow("More than 500 cases; select a shorter intake window")
        required = set(
            AgreementType.objects.filter(required=True).values_list("key", flat=True)
        )
        down = coordinator.collector_down()
        for application in cohort.iterator():
            events = application.events
            if application.adopted:
                origin = "adopted"
            elif application.imported:
                origin = "imported"
            else:
                origin = "native" if application.native_intake else "unknown"
            origins[origin] += 1
            counts["current_verified_community_access"] += int(
                _community_verified(application)
            )
            if application.stage != Stage.ACTIVE:
                verdict = coordinator.classify(
                    application, mail_down=down, inspect_import_history=False
                )
                # Aggregate defined reasons only; free-form staff reasons never go to stdout.
                wait = (
                    verdict.code
                    if verdict.code
                    in {
                        "paused",
                        "imported_review_or_decision",
                        "provider_outage",
                        "collector_down",
                        "waiting_on_applicant_verification",
                        "waiting_on_applicant",
                        "lapsed_waiting_on_applicant",
                        "waiting_on_signature",
                        "awaiting_qualification_decision",
                        "held_for_activation",
                        "on_hold",
                    }
                    else verdict.kind
                )
                waits[application.stage if verdict.code == "done" else wait] += 1
            if origin != "native":
                continue
            contact = (
                events.filter(kind="contact_verified", actor_type="applicant")
                .order_by("occurred_at")
                .only("occurred_at", "data")
                .first()
            )
            confirmed_version_id = None
            number = contact.data.get("version_number") if contact else None
            if type(number) is int:
                confirmed_version_id = (
                    application.adoptions.filter(
                        submission_version__version_number=number
                    )
                    .exclude(application__email_key__startswith="erased:")
                    .values_list("submission_version_id", flat=True)
                    .first()
                )
                counts["confirmed_intake_profiles"] += int(
                    confirmed_version_id is not None
                )
            if contact and application.created_at <= contact.occurred_at:
                sent = (
                    events.filter(
                        kind="verification_sent",
                        occurred_at__range=(
                            application.created_at,
                            contact.occurred_at,
                        ),
                    )
                    .order_by("occurred_at")
                    .values_list("occurred_at", flat=True)
                    .first()
                )
                if sent:
                    intake_processing.append(
                        (sent - application.created_at).total_seconds()
                    )
                    applicant_response.append(
                        (contact.occurred_at - sent).total_seconds()
                    )
                verification.append(
                    (contact.occurred_at - application.created_at).total_seconds()
                )
            if application.stage != Stage.ACTIVE:
                continue
            request, finished = _mailbox(application, events)
            decision = (
                QualificationDecision.objects.filter(
                    application=application, outcome="admit"
                )
                .select_related("run", "adopted_version")
                .only(
                    "public_id",
                    "actor_ref",
                    "reason_code",
                    "basis",
                    "created_at",
                    "adopted_version_id",
                    "adopted_version__public_id",
                    "run__public_id",
                    "run__status",
                    "run__application_id",
                    "run__adopted_version_id",
                )
                .order_by("-created_at")
                .first()
            )
            if not (
                contact
                and request
                and decision
                and application.created_at
                <= contact.occurred_at
                <= decision.created_at
                <= request.created_at
                <= finished
                and confirmed_version_id == decision.adopted_version_id
                and _agreements(application, required, request)
                and (
                    decision.basis == "human_only"
                    or (
                        decision.run
                        and decision.run.status == "succeeded"
                        and decision.run.application_id == application.pk
                        and decision.run.adopted_version_id
                        == decision.adopted_version_id
                    )
                )
            ):
                counts["native_active_incomplete_evidence"] += 1
                routes["insufficient_completion_evidence"] += 1
                continue
            counts["native_core_completed"] += 1
            durations.append((finished - application.created_at).total_seconds())
            history = events.filter(occurred_at__lte=finished)
            owner_command = history.filter(
                Q(actor_ref__startswith="owner_command")
                | Q(actor_ref__startswith="operator_command:")
            ).exists()
            account_activity = (
                owner_command
                or history.filter(
                    Q(actor_type="staff") | Q(actor_ref__startswith="user:")
                ).exists()
            )
            counts["native_completed_with_case_account_activity"] += int(
                account_activity
            )
            recovery = _recovery(history, request, finished)
            attempt = (
                request.attempts.filter(
                    step="create",
                    outcome="succeeded",
                    finished_at__lte=finished,
                    finished_at__gte=F("started_at"),
                )
                .values_list("started_at", "finished_at")
                .first()
            )
            if attempt:
                provider_create.append((attempt[1] - attempt[0]).total_seconds())
            # Identity of a staff account is evidence of account use only.
            judgment = (
                decision.actor_ref.startswith("user:")
                and decision.reason_code != "routine_advance"
            )
            counts["native_completed_with_recorded_recovery"] += int(recovery)
            counts["native_completed_with_staff_account_decision"] += int(judgment)
            if recovery:
                routes["administrative_recovery_recorded"] += 1
            elif judgment:
                routes["case_specific_qualification_account"] += 1
            elif not account_activity and _automatic_evidence(
                application, history, decision, request
            ):
                counts["routine_chain_without_recorded_staff"] += 1
                routes["routine_chain_operator_provenance_unknown"] += 1
            else:
                routes["intervention_or_actor_unknown"] += 1
    return {
        "intake_from_utc": start.isoformat(),
        "intake_before_utc": end.isoformat(),
        "observed_at": observed.isoformat(),
        "population": sum(origins.values()),
        "origins": dict(origins),
        "native_active_routes": dict(routes),
        "current_nonactive_waits": dict(waits),
        **counts,
        "fully_unattended_count": None if routes else 0,
        "coding_agent_assisted_count": None,
        "median_native_core_completion_seconds": median(durations)
        if durations
        else None,
        "completion_duration_cases": len(durations),
        "median_native_intake_to_contact_seconds": median(verification)
        if verification
        else None,
        "contact_duration_cases": len(verification),
        "median_intake_to_verification_send_seconds": median(intake_processing)
        if intake_processing
        else None,
        "median_first_send_to_contact_seconds": median(applicant_response)
        if applicant_response
        else None,
        "verification_send_timing_cases": len(applicant_response),
        "median_mailbox_create_attempt_seconds": median(provider_create)
        if provider_create
        else None,
        "mailbox_create_timing_cases": len(provider_create),
        "exclusive_wait_cases_eligible": counts["native_core_completed"],
        "exclusive_wait_cases_measured": 0,
        "exclusive_applicant_wait_seconds": None,
        "exclusive_provider_wait_seconds": None,
        "exclusive_internal_processing_seconds": None,
    }
