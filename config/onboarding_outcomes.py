"""Read-only cohort accounting. Existing case services own all decisions and transitions."""

from collections import Counter
from datetime import datetime, time, timezone
from statistics import median
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Case, Exists, F, OuterRef, Q, Value, When

from agreements.completion import prerequisites
from agreements.models import AgreementInstance, AgreementType
from applications.models import Application, ApplicationEvent, Stage
from assessments import coordinator, policy
from assessments.models import QualificationDecision
from correspondence.models import OutboundMessage, StaffItemResolution
from firstgen.models import ImportedCase
from provisioning.credentials import ITEM_ACTIVATION, ITEM_SETUP
from provisioning.core import HANDOFF, automatically_released
from provisioning.models import CommunityAccess, ProvisioningRequest
from workflow.models import PendingAction


def with_origin(queryset):
    events = ApplicationEvent.objects.filter(application_id=OuterRef("pk"))
    return queryset.annotate(
        onboarding_origin=Case(
            When(
                Exists(
                    events.filter(kind="adopted_existing_member").exclude(
                        data__contains={"existing_case": True}
                    )
                ),
                then=Value("adopted"),
            ),
            When(
                Exists(ImportedCase.objects.filter(application_id=OuterRef("pk"))),
                then=Value("imported"),
            ),
            When(
                Exists(
                    events.filter(kind="submission_received", actor_type="applicant")
                ),
                then=Value("native"),
            ),
            default=Value("unknown"),
        )
    )


def automatic_mailbox_handoff_pending(application):
    """An outstanding automatic release is already responsible for checking the held handoff."""
    from provisioning.auto_release import AUTO_RELEASE

    return PendingAction.objects.filter(
        subject_type="application",
        subject_id=application.public_ref,
        kind=AUTO_RELEASE,
        status__in=("queued", "running"),
    ).exists()


def case_explanation(application, *, mail_down=None, inspect_import_history=True):
    """Read-only staff projection. Its conditions do not authorize a workflow handler."""
    from provisioning import mail_holds

    labels = {
        "processing_error": (
            "Technical recovery",
            "A processing exception requires investigation",
        ),
        "ledger_uncertain": (
            "Technical recovery",
            "An action has an uncertain result; check the domain receipt before retry",
        ),
        "ledger_failed": (
            "Technical recovery",
            "A failed action is recorded; check for subsequent recovery",
        ),
        "done": ("System", "The recorded application stage is complete"),
        "paused": ("Staff", "Automation is paused until authorized staff resume it"),
        "assessment_missing": (
            "System",
            "The expected assessment is missing; the coordinator checks recovery",
        ),
        "assessment_action_missing": (
            "Technical recovery",
            "An in-flight assessment has no matching live worker action",
        ),
        "ledger_wait_exceeded": (
            "Technical recovery",
            "An action was held after the history-check wait limit; the coordinator releases it when a receipt exists",
        ),
        "ledger_outside_authority": (
            "Technical recovery",
            "An action is held because the authority matrix refused it; the coordinator releases it when it permits",
        ),
        "held_for_activation": ("Blocked", "A recorded action is held for activation"),
        "on_hold": (
            "Staff",
            "On hold: review the existing decision on the decision screen",
        ),
        coordinator.HUMAN_DECISION: (
            "Staff",
            "Awaiting the qualification decision on the decision screen",
        ),
        "waiting_on_applicant_verification": (
            "Applicant",
            "Waiting for contact verification",
        ),
        "verification_expired": (
            "Applicant",
            "The verification link expired; request a new link or check resend recovery",
        ),
        "verification_send_needs_recovery": (
            "Technical recovery",
            "Verification has no successful or live delivery action",
        ),
        "withdrawal_confirmation_sent": (
            "Applicant",
            "A withdrawal confirmation awaits the applicant",
        ),
        "withdrawal_confirmation_pending": (
            "System",
            "Withdrawal confirmation delivery is pending",
        ),
        "withdrawal_confirmation_uncertain": (
            "Technical recovery",
            "Withdrawal confirmation delivery is uncertain",
        ),
        "withdrawal_confirmation_expired": (
            "Staff",
            "The withdrawal confirmation expired; check the recorded request",
        ),
        "waiting_on_applicant": ("Applicant", "An approved question remains open"),
        "lapsed_waiting_on_applicant": (
            "Applicant",
            "A reply or signature can reopen this lapsed case",
        ),
        "assessment_suspended": (
            "Model operations",
            "Model use is restricted. Review the applicable approval or use the authorized human decision path.",
        ),
        "agreement_read_needed": (
            "Agreement operations",
            "An issued envelope has no independent signer read supporting attribution.",
        ),
        "agreement_read_needs_review": (
            "Agreement operations",
            "Reconcile the envelope and signer evidence.",
        ),
        "agreement_cancellation_pending": (
            "Agreement operations",
            "An issued agreement has an unresolved cancellation request.",
        ),
        "awaiting_countersignature": (
            "Authorized countersigner",
            "The provider read records an outstanding company signature.",
        ),
        "waiting_on_signature": (
            "Applicant",
            "Waiting for signature on an issued agreement",
        ),
        "awaiting_remaining_signature": (
            "Signing participants",
            "The agreement has a partial signature",
        ),
        "awaiting_provider_confirmation": (
            "Provider",
            "Signing was observed; independent confirmation or custody remains",
        ),
        "reply_unowned": (
            "Staff",
            "An applicant's reply awaits processing and nothing owns it; the coordinator opens one review item for a person",
        ),
        "reply_awaiting_review": (
            "Reply processing",
            "A received reply awaits interpretation or authorized review",
        ),
        "collector_down": (
            "Technical recovery",
            "Inbound mail collection requires recovery",
        ),
        "internal_followup": (
            "Technical recovery",
            "An internal follow-up remains open",
        ),
    }
    parties = {
        coordinator.NEXT: "System",
        coordinator.QUEUED: "System",
        coordinator.STAFF: "Staff",
        coordinator.TIER3: "Authorized human",
        coordinator.TECHNICAL: "Technical recovery",
        coordinator.NONE: "Technical recovery",
        coordinator.WAITING: "Waiting",
    }
    result = []
    for v in coordinator.explain(
        application, mail_down=mail_down, inspect_import_history=inspect_import_history
    ):
        owner, text = labels.get(
            v.code,
            (parties.get(v.kind, "Technical recovery"), v.code.replace("_", " ")),
        )
        facts = v.detail.get("kinds", v.detail.get("items", []))
        if (
            v.code == "held_for_activation"
            and facts == [HANDOFF]
            and automatic_mailbox_handoff_pending(application)
        ):
            owner, text = (
                "System",
                "The held handoff awaits its queued automatic release check",
            )
        result.append(
            {
                "code": v.code,
                "kind": v.kind,
                "owner": owner,
                "text": text,
                "scope": (
                    "internal_only"
                    if v.code == "internal_followup"
                    else "attempt_history"
                    if v.code in ("ledger_failed", "ledger_uncertain")
                    else "case"
                ),
                "reasons": facts,
            }
        )
    held_history = PendingAction.objects.filter(
        subject_type="application",
        subject_id=application.public_ref,
        status__in=("held", "queued"),
        last_error__startswith="onboarding_",
    )
    if held_history.exists():
        result.append(
            {
                "code": "reconcile_onboarding_history",
                "kind": "technical",
                "scope": "dispatch",
                "owner": "Onboarding operations",
                "text": "Reconcile cross-generation history before the held action.",
                "reasons": sorted(set(held_history.values_list("kind", flat=True))),
            }
        )
    from assessments.approval import APPROVAL_REFUSALS

    if application.stage in (Stage.ASSESSING, Stage.AWAITING_DECISION):
        denied_runs = application.assessment_runs.filter(
            status="refused", error_code__in=APPROVAL_REFUSALS
        )
        for run_ref in denied_runs.values_list("public_id", flat=True):
            if application.staff_items.filter(
                status="open",
                reason_code__in=("assessment_suspended", "assessment_failed"),
                dedupe_key=f"run:{run_ref}",
            ).exists():
                result.append(
                    {
                        "code": "model_approval_refusal",
                        "kind": "waiting",
                        "scope": "assessment",
                        "owner": "Model operations",
                        "text": "An open assessment item has a recorded model approval refusal.",
                        "reasons": [],
                    }
                )
                break
    if inspect_import_history and application.stage in (
        Stage.AGREEMENTS_COMPLETE,
        Stage.PROVISIONING,
    ):
        # The authoritative message-specific rule includes fresh unprocessed mail and scoped clearances.
        # This read explains only the mail prerequisite. The committing service rechecks every prerequisite.
        reason = mail_holds.problem(application)
        result.append(
            {
                "code": reason or "mail_hold_clear",
                "kind": "mailbox_prerequisite",
                "owner": "Staff" if reason else "System",
                "scope": "mailbox_release",
                "text": "Correspondence holds mailbox release"
                if reason
                else "Correspondence permits mailbox release",
                "reasons": [reason] if reason else [],
            }
        )
    from correspondence.address_change import missing_proof_requests

    if any(missing_proof_requests(application)):
        result = [
            row
            for row in result
            if row["code"]
            not in ("waiting_on_applicant", "lapsed_waiting_on_applicant")
        ]
        result.append(
            {
                "code": "address_change_missing_proof",
                "kind": coordinator.TECHNICAL,
                "scope": "case",
                "owner": "Technical recovery",
                "text": "Address confirmation lacks a bound proof request. Keep the verified address and review the held reply before any new challenge.",
                "reasons": [],
            }
        )
    return result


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
            if setup.mode in (
                "one_time_password",
                "one_time_link",
            ):  # bbl.14.3: both carry the credential's welcome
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
            kind__in=("provisioning_setup_resumed", "provisioning_link_reissued"),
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
    stages = dict.fromkeys(Stage.values, 0)
    owners = Counter()
    attempt_history_cases = Counter()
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
        cohort = with_origin(
            Application.objects.filter(created_at__gte=lower, created_at__lt=upper)
        ).only("id", "stage", "created_at", "public_ref", "contact_verified_at")
        if cohort.count() > 500:
            raise InvalidWindow("More than 500 cases; select a shorter intake window")
        required = set(
            AgreementType.objects.filter(required=True).values_list("key", flat=True)
        )
        down = coordinator.collector_down()
        for application in cohort.iterator():
            events = application.events
            stages[application.stage] += 1
            conditions = case_explanation(
                application, mail_down=down, inspect_import_history=False
            )
            owners.update(
                {
                    condition["owner"]
                    for condition in conditions
                    if condition["code"] not in ("done", "mail_hold_clear")
                    and condition["scope"] != "attempt_history"
                }
            )
            attempt_history_cases.update(
                {
                    condition["code"]
                    for condition in conditions
                    if condition["scope"] == "attempt_history"
                }
            )
            origin = application.onboarding_origin
            origins[origin] += 1
            counts["current_verified_community_access"] += int(
                _community_verified(application)
            )
            if application.stage != Stage.ACTIVE:
                primary = conditions[0]
                # Aggregate defined reasons only; free-form staff reasons never go to stdout.
                wait = (
                    primary["code"]
                    if primary["code"]
                    in {
                        "paused",
                        "imported_review_or_decision",
                        "provider_outage",
                        "collector_down",
                        "reply_awaiting_review",
                        "assessment_action_missing",
                        "verification_expired",
                        "awaiting_provider_confirmation",
                        "awaiting_remaining_signature",
                        "waiting_on_applicant_verification",
                        "waiting_on_applicant",
                        "lapsed_waiting_on_applicant",
                        "waiting_on_signature",
                        "awaiting_qualification_decision",
                        "held_for_activation",
                        "ledger_wait_exceeded",
                        "ledger_outside_authority",
                        "on_hold",
                    }
                    else primary["kind"]
                )
                waits[application.stage if primary["code"] == "done" else wait] += 1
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
        "stages": stages,
        "cases_by_concurrent_owner": dict(owners),
        "cases_with_attempt_history": dict(attempt_history_cases),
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
