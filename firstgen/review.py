"""Recorded, human-reviewed continuation of imported cases before signing (bgl.23).

This is a handover attestation, not a command that stops v1. It never removes a pause,
sends a message, invents an answer or adopts a signing envelope.
"""

import hashlib
import json

from django.core.exceptions import PermissionDenied
from django.db import transaction

from applications.models import Application, ApplicationEvent, Stage
from applications.stages import transition
from correspondence.common import Refused
from correspondence.models import Question, StaffItem
from correspondence.staff_items import clean_note
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_sources import SIGNED_COPY

from .models import ImportedCase, ImportedRecord

IMPORT_PAUSE_ACTORS = ("import:first-generation", "system:import:first-generation")
REVIEWED = "legacy_review_prepared"
STAGES = (
    Stage.CONTACT_VERIFIED,
    Stage.ASSESSING,
    Stage.AWAITING_ANSWERS,
    Stage.AWAITING_DECISION,
    Stage.ON_HOLD,
)
SOURCE_STATES = ("requested", "reviewing", "needs_information", "held", "lapsed")


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()


def source_state(application):
    case = ImportedCase.objects.filter(application=application).first()
    if case is None:
        return None
    records = list(
        ImportedRecord.objects.filter(application=application)
        .order_by("pk")
        .values(
            "id",
            "v1_table",
            "v1_id",
            "occurred_at",
            "message_id",
            "target",
            "data",
            "run_ref",
        )
    )
    adoption = application.adoptions.select_related("submission_version").first()
    version = str(adoption.submission_version.public_id) if adoption else ""
    inbox = list(
        application.inbound_messages.order_by("pk").values(
            "public_id",
            "derived_text_sha256",
            "status",
            "classification",
            "identity_state",
            "trust_decision",
        )
    )
    legacy = {
        "case": case.pk,
        "source_state": case.v1_state,
        "resume_state": case.v1_resume_state,
        "run": case.run_ref,
        "version": version,
        "records": records,
    }
    return {
        "case": case,
        "records": records,
        "version": version,
        "sha256": digest({**legacy, "inbox": inbox}),
        # 039 slice D: the first-generation part alone, so a v2-native change (a new reply) is told apart from a
        # late first-generation record.
        "legacy_sha256": digest(legacy),
    }


PROVIDER_TABLES = ("agreement", "mailbox_account", "case_release")


def continuable(state) -> bool:
    """039 slice D: an imported case with no first-generation agreement, mailbox or release record may continue on
    the normal path; one with any of them stays with a person (`legacy_provider_operations_require_reconciliation`)."""
    return not any(r["v1_table"] in PROVIDER_TABLES for r in state["records"])


def native_changes_only(application, receipt, state) -> bool:
    """The review is still current although the full checksum changed: no late first-generation record (same record
    count and, when the receipt has it, the same first-generation digest), the same adopted version, nothing provider-
    side in the history, and no reply still being processed."""
    data = receipt.data
    return (
        continuable(state)
        and data.get("record_count") == len(state["records"])
        and data.get("legacy_sha256", state["legacy_sha256"]) == state["legacy_sha256"]
        and data.get("version") == state["version"]
        and not application.inbound_messages.filter(
            status__in=("received", "awaiting_processing")
        ).exists()
    )


def assessment_context(application):
    """None for native cases, False until current imported history is reviewed, otherwise its receipt."""
    state = source_state(application)
    if state is None:
        return None
    receipt = application.events.filter(kind=REVIEWED).order_by("-pk").first()
    if receipt is None:
        return False
    if receipt.data.get("source_sha256") == state["sha256"]:
        return {
            "review_event": receipt.pk,
            "source_sha256": state["sha256"],
            "version": state["version"],
        }
    if native_changes_only(application, receipt, state):
        # 039 slice D: only v2-native items changed the checksum; the reviewed first-generation history stands.
        return {
            "review_event": receipt.pk,
            "source_sha256": receipt.data["source_sha256"],
            "version": state["version"],
            "legacy_sha256": state["legacy_sha256"],
            "native_changes_since_review": True,
        }
    return False


def stale_reason(application) -> str:
    """Why an imported case has no assessable snapshot: `legacy_review_stale` (a review exists but no longer
    holds) or `legacy_review_missing`; "" for a native case or a current review."""
    if assessment_context(application) is not False:
        return ""
    if application.events.filter(kind=REVIEWED).exists():
        return "legacy_review_stale"
    return "legacy_review_missing"


def can_review(user):
    from assessments.decisions import can_decide

    return can_decide(user) and user.has_perm("applications.view_application")


def import_resume_receipt(application, pause):
    """A staff re-pause can retain the original import review after sending verification.

    Only the append-only receipt written by the reviewed system-pause resume counts.
    A safety pause, ordinary resume, another case or an applicant event is not evidence.
    """
    if pause is None or not pause.actor_ref.startswith("user:"):
        return None
    receipts = application.events.filter(
        kind="automation_resumed",
        actor_type=ApplicationEvent.ActorType.STAFF,
        actor_ref__startswith="user:",
        occurred_at__lte=pause.created_at,
        data__paused_by__in=IMPORT_PAUSE_ACTORS,
        data__system_pause=True,
    ).order_by("-pk")
    for receipt in receipts:
        note = receipt.data.get("note")
        if isinstance(note, str) and len(note.strip()) >= 10:
            return receipt
    return None


def has_import_pause(state):
    pause = state["pause"]
    return pause is not None and (
        pause.actor_ref in IMPORT_PAUSE_ACTORS or state["import_resume"] is not None
    )


def review_state(application):
    source = source_state(application)
    if source is None:
        raise Refused("not_an_imported_case")
    pause = AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).first()
    resume = import_resume_receipt(application, pause)
    return {
        **source,
        "pause": pause,
        "import_resume": resume,
        "digest": digest(
            {
                "source": source["sha256"],
                "stage": application.stage,
                "verified": application.contact_verified_at,
                "pause": pause.pk if pause else None,
                "import_resume": resume.pk if resume else None,
            }
        ),
    }


def pending_native_work(application):
    """Keep onboarding work blocked without depending on back-office CRM timing.

    Import and staff audit events queue a projection when Twenty is enabled. CRM
    runs even while the application is paused and cannot advance onboarding; its
    retries or a concurrent worker claim must not block handover. Leave that work
    and its lease untouched, preserving CRM's independent reconciliation path.

    The signer's own copy of a completed agreement is no onboarding work either (bbl.26):
    nothing waits for it, and it waits out the import pause itself, so counting it would
    refuse every handover step of the case it is queued for.
    """
    return PendingAction.objects.filter(
        subject_type="application",
        subject_id=application.public_ref,
        status__in=("queued", "running", "held"),
    ).exclude(kind__in=("twenty_project", SIGNED_COPY))


def prepare(
    application_id, user, *, expected_digest, source_stopped, history_reviewed, note
):
    if not can_review(user):
        raise PermissionDenied(
            "legacy_review_requires_decision_authority_and_dossier_access"
        )
    note = clean_note(note)
    if source_stopped is not True or history_reviewed is not True:
        raise Refused("handover_and_history_confirmation_required")
    if len(note) < 10:
        raise Refused("review_note_required")
    with transaction.atomic():
        application = Application.objects.select_for_update().get(pk=application_id)
        state = review_state(application)
        case = state["case"]
        if state["digest"] != expected_digest:
            raise Refused("changed_since_shown")
        if application.stage not in STAGES or case.v1_state not in SOURCE_STATES:
            raise Refused("legacy_state_requires_separate_reconciliation")
        # Top-up imports preserve the original case label. A later withdrawal or provider
        # transition must not be overridden by reviewing that stale label.
        later_states = [
            r
            for r in state["records"]
            if r["v1_table"] == "case_event"
            and str(r["run_ref"]) != str(case.run_ref)
            and r["data"].get("subject") == "case"
            and r["data"].get("to_state")
        ]
        if later_states:
            latest = max(
                later_states,
                key=lambda r: (
                    r["occurred_at"].isoformat() if r["occurred_at"] else "",
                    r["id"],
                ),
            )["data"]
            if latest["to_state"] not in SOURCE_STATES or (
                latest["to_state"] == "lapsed"
                and latest.get("from_state") != "needs_information"
            ):
                raise Refused("later_legacy_state_requires_reconciliation")
        if case.v1_state == "lapsed" and case.v1_resume_state not in (
            "",
            "needs_information",
        ):
            raise Refused("legacy_state_requires_separate_reconciliation")
        if not application.contact_verified_at or not state["version"]:
            raise Refused("verified_contact_and_adopted_submission_required")
        prior = application.events.filter(kind=REVIEWED).order_by("-pk").first()
        if prior is None and not has_import_pause(state):
            raise Refused("import_pause_required")
        # An earlier envelope/account remains consequential even when its historical status says closed.
        if not continuable(state):
            raise Refused("legacy_provider_operations_require_reconciliation")
        if (
            application.agreements.exists()
            or application.qualification_decisions.exclude(outcome="hold").exists()
            or (prior is None and application.qualification_decisions.exists())
        ):
            raise Refused("native_progress_requires_separate_review")
        if application.inbound_messages.filter(
            status__in=("received", "awaiting_processing")
        ).exists():
            raise Refused("inbound_review_in_flight")
        if pending_native_work(application).exists():
            raise Refused("native_work_in_flight")
        from assessments.decisions import IDENTITY_ITEMS
        from correspondence.staff_actions import PAUSE_CAUSES

        if StaffItem.objects.filter(
            application=application,
            status="open",
            reason_code__in=(*IDENTITY_ITEMS, *PAUSE_CAUSES),
        ).exists():
            raise Refused("identity_or_safety_item_open")
        if (
            Question.objects.filter(application=application)
            .exclude(status__in=("satisfied", "withdrawn"))
            .exists()
        ):
            raise Refused("native_question_pending")
        if (
            prior
            and prior.data.get("source_sha256") == state["sha256"]
            and application.stage == Stage.AWAITING_DECISION
        ):
            return prior
        transition(
            application.pk,
            STAGES,
            Stage.AWAITING_DECISION,
            event_kind=REVIEWED,
            actor_type=ApplicationEvent.ActorType.STAFF,
            actor_ref=f"user:{user.pk}",
            data={
                "source_sha256": state["sha256"],
                "version": state["version"],
                "record_count": len(state["records"]),
                "legacy_sha256": state["legacy_sha256"],
                "source_stopped_attested": True,
                "import_resume_event": state["import_resume"].pk
                if state["import_resume"]
                else None,
                "history_reviewed": True,
                "note": note,
                "disposition": "prior_questions_to_human_review",
            },
        )
        return ApplicationEvent.objects.filter(
            application=application, kind=REVIEWED
        ).latest("pk")


def continue_assessment(application_id, user, *, note):
    """039 slice D: send a reviewed, continuable imported case awaiting a decision to a fresh assessment on its
    adopted version, so it joins the normal path (the routine policy, then a decision) instead of waiting for a
    human-only decision. Refused with a reason code when the review no longer holds (`legacy_review_stale` or
    `legacy_review_missing`), when first-generation provider records exist, while the case is paused, after native
    progress, or when the assessment cannot be queued (the run's own reason). Nothing changes on a refusal."""
    return _continue(application_id, user=user, note=note)


def continue_from_coordinator(application_id, claim):
    return _continue(
        application_id,
        claim=claim,
        note="Agent coordinator continued the reviewed case.",
    )


@transaction.atomic
def _continue(application_id, *, user=None, claim=None, note):
    from accounts.principals import delegated
    from config import authority
    from assessments.runs import enqueue_assessment
    from assessments.services import actor_ref, require
    from workflow import ledger

    application = Application.objects.select_for_update().get(pk=application_id)
    if claim is None:
        require(user, "rerun_assessment")
        principal, who = ApplicationEvent.ActorType.STAFF, actor_ref(user)
    else:
        try:
            ledger.fence_subject(
                claim,
                kind="coordinate_case",
                subject_type="application",
                subject_id=application.public_ref,
            )
        except ledger.LeaseLost:
            raise Refused("coordinator_claim_required") from None
        if (
            not delegated("reconcile_case")
            or not delegated("routine_admit")
            or not delegated("requeue_missing_assessment")
        ):
            raise Refused("imported_continuation_not_authorized")
        principal, who = (
            ApplicationEvent.ActorType.AGENT,
            authority.actor_ref("coordinator"),
        )
    note = clean_note(note)
    if len(note) < 10:
        raise Refused("review_note_required")
    state = source_state(application)
    if state is None:
        raise Refused("not_an_imported_case")
    if application.stage != Stage.AWAITING_DECISION:
        raise Refused("stage_not_awaiting_decision")
    reason = stale_reason(application)
    if reason:
        raise Refused(reason)
    if not continuable(state):
        raise Refused("legacy_provider_operations_require_reconciliation")
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        raise Refused("continue_refused_while_paused")
    if (
        application.agreements.exists()
        or application.qualification_decisions.exclude(outcome="hold").exists()
    ):
        raise Refused("native_progress_requires_separate_review")
    transition(
        application.pk,
        (Stage.AWAITING_DECISION,),
        Stage.ASSESSING,
        event_kind="legacy_assessment_continued",
        actor_type=principal,
        actor_ref=who,
        data={
            "version": state["version"],
            "note": note,
            **(
                {"pending_action": claim.id, "matrix_version": authority.VERSION}
                if claim
                else {}
            ),
        },
    )
    why = []
    run = enqueue_assessment(
        Application.objects.get(pk=application.pk), "legacy_review_current", why=why
    )
    if run is None:
        raise Refused(why[0] if why else "nothing_to_assess")
    return run
