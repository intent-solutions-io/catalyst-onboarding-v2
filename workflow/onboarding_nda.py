"""Native evidence for the initial, provider-free NDA handoff on an already admitted case."""

from django.db.models import Q

from agreements.completion import details_confirmed, latest_details_ref, referenced
from agreements.services import template_digest
from agreements.template_versions import approved_version
from applications.identity import email_key
from applications.models import Application, MemberAgreementOnFile, Stage
from config.backup import RESTORE_HOLD
from correspondence.models import AddressChange, StaffItem
from firstgen.agreements import unadopted
from workflow.models import AutomationPause


def nda_template():
    version = approved_version("nda")
    return template_digest(version) if version else None


def nda_evidence(action, app):
    decision = app.qualification_decisions.get(outcome="admit")
    version = approved_version("nda")
    if (
        action.kind != "issue_nda"
        or action.subject_type != "application"
        or action.subject_id != app.public_ref
        or action.status != "queued"
        or action.attempts != 0
        or action.idempotency_key != f"issue_nda:{app.public_ref}"
        or action.input_ref != str(decision.public_id)
        or app.stage != Stage.ADMITTED
        or not app.contact_verified_at
        or email_key(app.email) != app.email_key
        or not decision.actor_ref
        or app.qualification_decisions.exclude(pk=decision.pk).exists()
        or decision.adopted_version.origin != "form"
        or decision.adopted_version.application_id != app.pk
        or app.first_generation_records.exists()
        or not app.adoptions.filter(
            submission_version_id=decision.adopted_version_id
        ).exists()
        or app.events.filter(
            kind__in=(
                "adopted_existing_member",
                "repeat_submission",
                "agreements_started",
                "agreement_issue_refused",
            )
        ).exists()
        or Application.objects.filter(email_key=app.email_key)
        .exclude(pk=app.pk)
        .exists()
        or AddressChange.objects.filter(
            Q(application=app) | Q(new_address__iexact=app.email_key)
        ).exists()
        or MemberAgreementOnFile.objects.filter(email_key=app.email_key).exists()
        or referenced(app)
        or unadopted(app, "nda")
        or app.agreements.exists()
        or app.provisioning_requests.exists()
        or StaffItem.objects.filter(application=app, status="open").exists()
        or AutomationPause.objects.filter(
            Q(subject_type="application", subject_id=app.public_ref)
            | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
        ).exists()
        or version is None
        or not version.approved_by
        or not version.approved_at
        or not details_confirmed(app, version.agreement_type)
    ):
        raise ValueError("initial NDA handoff unresolved")
    activation = app.events.get(
        kind="agreements_activated", occurred_at__gte=decision.created_at
    )
    auth = activation.data
    owner_activation = (
        activation.actor_type == "system"
        and activation.actor_ref == "owner_command"
        and auth.get("activation_version") in (1, "1")
    )
    bound_decision = (
        activation.actor_ref == decision.actor_ref
        and auth.get("mode") == "production_workflow"
        and auth.get("decision") == str(decision.public_id)
        and auth.get("approval_ref") == decision.policy_ref
        and auth.get("activation_version") == 1
    )
    if not auth.get("approval_ref") or not (owner_activation or bound_decision):
        raise ValueError("NDA handoff activation missing")
    return {
        "decision": str(decision.public_id),
        "decision_digest": decision.decision_digest,
        "activation": activation.pk,
        "template": template_digest(version),
        "details": latest_details_ref(app, version.agreement_type),
    }
