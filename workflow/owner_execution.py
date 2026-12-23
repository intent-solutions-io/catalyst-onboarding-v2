"""Consume a named reviewer's MFA-confirmed admission instruction through the native ledger."""

import re
import secrets
import time
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q

from accounts.principals import delegated, human_permission
from applications import members
from applications.identity import email_key
from applications.models import Application, ApplicationEvent, Stage
from config import authority
from config.backup import RESTORE_HOLD
from correspondence import proofs, staff_intervention
from correspondence.common import Refused as MailRefused
from correspondence.models import InboundMessage
from correspondence.processing import text_sha256
from correspondence.rendering import canonical_digest
from correspondence.staff_items import blocking_items, open_item
from workflow import ledger
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_guard import has_post_admission_history
from workflow.onboarding_receipts import digest

from assessments import approval, decisions, snapshot
from assessments.services import Refused

KIND = "execute_recorded_admission"
CAPTURE = "owner_admission_authenticated"
CONSUME = "owner_admission_executed"
SALT = "assessments.owner-admission.review.v1"
MAX_AGE = 900
ACTOR = authority.actor_ref(KIND)
# The live assessment version cannot reread confirmed answers, so it refuses the rerun without a model request.
CANNOT_REREAD = "answer_provenance_pack_required"
UNSENT = approval.APPROVAL_REFUSALS | {"model_not_authorized", CANNOT_REREAD}
FIELDS = {
    "action",
    "case",
    "message",
    "signer",
    "source_sha256",
    "evidence_sha256",
    "outcomes",
    "reason_code",
    "reason_text",
    "human_only_reason",
    "rationale",
    "expires",
    "owner_reported_referral",
}


class Waiting(Exception):
    """The exact native reassessment authorized in the captured instruction is pending."""


def _rerun_items(run_ref):
    """The item the bound rerun opened itself: a consequence of this instruction, never a new concern."""
    return Q(
        dedupe_key=f"run:{run_ref}",
        reason_code__in=("assessment_suspended", "assessment_input_changed"),
    )


def _signer_grants(user):
    return decisions.can_decide(user) and human_permission(
        user, "correspondence.confirm_question_outcome"
    )


def _require_reviewer(user, proposal):
    if not (
        getattr(user, "is_verified", lambda: False)()
        and _signer_grants(user)
        and proposal.get("signer") == str(user.pk)
    ):
        raise PermissionDenied("authenticated_case_reviewer_required")


def _inputs(message, proposal, *, run_ref=""):
    from assessments.owner_proposals import load

    app = message.application
    if (
        not app
        or not isinstance(proposal, dict)
        or set(proposal) != FIELDS
        or proposal["action"] != "admit"
        or proposal["case"] != str(app.public_ref)
        or proposal["message"] != str(message.public_id)
        or not isinstance(proposal["source_sha256"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", proposal["source_sha256"])
        or type(proposal["expires"]) is not int
        or time.time() >= proposal["expires"]
        or type(proposal["owner_reported_referral"]) is not bool
        or not isinstance(proposal["outcomes"], dict)
        or not proposal["outcomes"]
        or any(value != "satisfied" for value in proposal["outcomes"].values())
        or not isinstance(proposal["human_only_reason"], str)
        or not proposal["human_only_reason"].strip()
        or len(proposal["human_only_reason"]) > 300
        or not isinstance(proposal["reason_code"], str)
        or not decisions._REASON_CODE.fullmatch(proposal["reason_code"])
        or not isinstance(proposal["reason_text"], str)
        or len(proposal["reason_text"]) > decisions.NOTE_MAX
    ):
        raise Refused("prepared_admission_invalid")
    if load(message.public_id) != proposal:
        raise Refused("prepared_admission_changed")
    blockers = blocking_items(app).exclude(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{message.public_id}"
    )
    if run_ref:
        blockers = blockers.exclude(_rerun_items(run_ref))
    if (
        not app.contact_verified_at
        or email_key(app.email) != app.email_key
        or not message.from_matches_verified_address
        or email_key(message.from_normalized) != app.email_key
        or message.classification != "human"
        or message.trust_decision != "trusted"
        or message.derived_text_sha256 != text_sha256(message.derived_text)
        or members.on_file(app)
        or has_post_admission_history(app)
        or app.qualification_decisions.exists()
        or app.withdrawals.filter(state__in=("pending", "sent", "uncertain")).exists()
        or app.address_changes.filter(state__in=("pending", "conflict")).exists()
        or app.address_retentions.filter(state="pending").exists()
        or app.inbound_messages.filter(classification="human")
        .exclude(pk=message.pk)
        .exclude(status="processed")
        .exists()
        or Application.objects.filter(email_key=app.email_key)
        .exclude(pk=app.pk)
        .exists()
        or AutomationPause.objects.filter(
            Q(subject_type="application", subject_id=app.public_ref)
            | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
        ).exists()
        or blockers.exists()
    ):
        raise Refused("admission_case_held")
    return app


def _identity(message):
    return [
        message.application.email_key,
        str(message.application.contact_verified_at),
        proofs.current_evidence(message.application),
        str(message.public_id),
        message.derived_text_sha256,
        message.derivation_version,
        message.redaction_version,
        list(
            message.application.inbound_messages.filter(classification="human")
            .exclude(pk=message.pk)
            .order_by("pk")
            .values_list(
                "pk",
                "status",
                "derived_text_sha256",
                "derivation_version",
                "redaction_version",
            )
        ),
    ]


def _reviewed_findings(app):
    findings = []
    for run in app.assessment_runs.filter(status="succeeded").order_by("pk"):
        if snapshot.snapshot_sha256(run.output) != run.output_sha256:
            raise Refused("assessment_findings_changed")
        findings.append([str(run.public_id), run.output_sha256])
    return findings


def _before(message, user, proposal):
    app = _inputs(message, proposal)
    _require_reviewer(user, proposal)
    if app.stage != Stage.AWAITING_ANSWERS or not delegated(KIND):
        raise Refused("admission_not_available")
    review, pending, state, evidence = _review_evidence(message, user)
    if set(proposal["outcomes"]) != pending:
        raise Refused("clarification_evidence_changed")
    if evidence != proposal["evidence_sha256"]:
        raise Refused("admission_evidence_changed")
    if (
        not state["manifest"]
        or state["geographic_review"]
        or any(run["status"] in ("queued", "reserved") for run in state["runs"])
    ):
        raise Refused("admission_evidence_unavailable")
    rationale = decisions._rationale(state["pack"], proposal["rationale"])
    if decisions.cohort_boundary() and any(
        (v["capability"], v["evidence_strength"]) != decisions.UNRATED
        for v in rationale.values()
    ):
        raise Refused("cohort_criteria_must_be_unrated")
    binding = digest([proposal, evidence])
    return review, binding, str(state["run"].public_id) if state["run"] else ""


def _review_evidence(message, user):
    links = list(
        message.question_links.select_related("question").order_by("question_id")
    )
    frozen = staff_intervention.accepted_question(message)
    review = staff_intervention.review_binding(message, links, frozen, user)
    if not review:
        raise Refused("clarification_evidence_changed")
    state = decisions.decision_state(message.application)
    evidence = digest(
        [
            _identity(message),
            review,
            state["digest"],
            settings.CATALYST_ASSESSMENT_MODEL,
            _reviewed_findings(message.application),
        ]
    )

    pending = {
        str(link.question.public_id) for link in links if link.state == "pending"
    }
    return review, pending, state, evidence


def evidence_digest(message, user):
    """Read-only pin for the restricted proposal preparer; grants no execution authority."""
    return _review_evidence(message, user)[3]


def prepare(message, user, proposal):
    _, binding, _ = _before(message, user, proposal)
    return signing.dumps(
        {"binding": binding, "nonce": secrets.token_hex(16)}, salt=SALT
    )


def _post_snapshot(message, state, run_ref):
    app = message.application
    frozen = staff_intervention.accepted_question(message)
    if (
        not frozen
        or canonical_digest(frozen.frozen_subject, frozen.frozen_body)
        != frozen.content_sha256
    ):
        raise Refused("clarification_evidence_changed")
    items = app.staff_items.filter(status="open")
    if run_ref:
        items = items.exclude(_rerun_items(run_ref))
    return digest(
        [
            _identity(message),
            app.stage,
            message.status,
            frozen.content_sha256,
            list(
                message.question_links.order_by("question_id").values_list(
                    "question_id",
                    "question__text",
                    "question__status",
                    "state",
                    "outcome",
                    "actor_ref",
                )
            ),
            state["manifest"],
            state["policy_ref"],
            state["pack_sha256"],
            state["questions"],
            state["geographic_review"],
            state["evidence_manifest"],
            _reviewed_findings(app),
            [r for r in state["runs"] if r["run"] != run_ref],
            settings.CATALYST_ASSESSMENT_MODEL,
            settings.CATALYST_MODEL_ADVICE_SUSPENSION_REF,
            list(items.order_by("pk").values_list("pk", "reason_code")),
        ]
    )


@transaction.atomic
def capture(message, user, proposal, token):
    try:
        shown = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature as exc:
        raise Refused("admission_confirmation_invalid") from exc
    app = Application.objects.select_for_update().get(pk=message.application_id)
    message = InboundMessage.objects.select_for_update().get(pk=message.pk)
    if message.application_id != app.pk:
        raise Refused("admission_case_changed")
    message.application = app
    review, binding, reviewed_run = _before(message, user, proposal)
    if (
        not isinstance(shown, dict)
        or shown.get("binding") != binding
        or not re.fullmatch("[a-f0-9]{32}", str(shown.get("nonce", "")))
    ):
        raise Refused("admission_confirmation_changed")
    if app.events.filter(kind=CAPTURE, data__nonce=shown["nonce"]).exists():
        raise Refused("admission_already_captured")
    question_ids = {
        str(link.question.public_id): link.question_id
        for link in message.question_links.select_related("question").filter(
            state="pending"
        )
    }
    try:
        staff_intervention.record_review(
            message.pk,
            user,
            signing.dumps(review, salt=staff_intervention.SALT),
            {question_ids[q]: v for q, v in proposal["outcomes"].items()},
        )
    except MailRefused as exc:
        raise Refused("clarification_evidence_changed") from exc
    message.refresh_from_db()
    app.refresh_from_db()
    message.application = app
    state = decisions.decision_state(app)
    pending = [r for r in state["runs"] if r["status"] in ("queued", "reserved")]
    run_ref = pending[0]["run"] if pending else ""
    if (
        app.stage not in (Stage.AWAITING_DECISION, Stage.ASSESSING)
        or len(pending) > 1
        or (
            run_ref
            and not app.assessment_runs.filter(
                public_id=run_ref,
                trigger="answers_confirmed",
                snapshot_sha256=state["snapshot"],
            ).exists()
        )
    ):
        raise Refused("unexpected_reassessment")
    receipt = app.events.create(
        kind=CAPTURE,
        actor_type="staff",
        actor_ref=f"user:{user.pk}",
        data={
            "nonce": shown["nonce"],
            "proposal": digest(proposal),
            "message": str(message.public_id),
            "source_sha256": proposal["source_sha256"],
            "owner_reported_referral": proposal["owner_reported_referral"],
            "bound": binding,
            "post": _post_snapshot(message, state, run_ref),
            "reviewed_run": reviewed_run,
            "run": run_ref,
            "expires": min(proposal["expires"], int(time.time()) + MAX_AGE),
        },
    )
    return PendingAction.objects.create(
        kind=KIND,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(receipt.pk),
        idempotency_key=f"{KIND}:{app.public_ref}:{receipt.pk}",
    )


@dataclass(frozen=True)
class _Execution:
    claim: object
    receipt: ApplicationEvent
    proposal: dict

    def provenance(self):
        return {
            "executor": ACTOR,
            "action": self.claim.id,
            "capture": self.receipt.pk,
            "source_sha256": self.proposal["source_sha256"],
        }


def _eligible(execution):
    receipt, proposal, claim = execution.receipt, execution.proposal, execution.claim
    app = receipt.application
    ledger.fence_subject(
        claim, kind=KIND, subject_type="application", subject_id=app.public_ref
    )
    if (
        str(receipt.pk) != claim.input_ref
        or not delegated(KIND)
        or time.time() >= receipt.data["expires"]
        or receipt.kind != CAPTURE
        or receipt.actor_type != "staff"
        or receipt.actor_ref != f"user:{proposal['signer']}"
        or receipt.data["proposal"] != digest(proposal)
        or not PendingAction.objects.filter(
            pk=claim.id,
            input_ref=str(receipt.pk),
            idempotency_key=f"{KIND}:{app.public_ref}:{receipt.pk}",
        ).exists()
        or app.events.filter(kind=CONSUME, data__capture=receipt.pk).exists()
    ):
        raise Refused("admission_instruction_invalid")
    persisted = app.events.filter(
        pk=receipt.pk,
        kind=CAPTURE,
        actor_type="staff",
        actor_ref=receipt.actor_ref,
        data=receipt.data,
    ).first()
    confirmations = app.events.filter(
        kind="question_outcomes_confirmed",
        actor_type="staff",
        actor_ref=receipt.actor_ref,
        data__message=receipt.data["message"],
        data__outcomes=proposal["outcomes"],
    )
    if (
        persisted is None
        or not persisted.recorded_atomically_with(receipt)
        or not any(
            persisted.recorded_atomically_with(event)
            for event in confirmations.iterator()
        )
    ):
        raise Refused("admission_instruction_invalid")
    signer = get_user_model().objects.filter(pk=proposal["signer"]).first()
    if not _signer_grants(signer):
        raise Refused("admission_authority_revoked")
    message = InboundMessage.objects.get(
        application=app, public_id=receipt.data["message"]
    )
    message.application = app
    _inputs(message, proposal, run_ref=receipt.data["run"])
    state = decisions.decision_state(app)
    run_ref = receipt.data["run"]
    if _post_snapshot(message, state, run_ref) != receipt.data["post"]:
        raise Refused("admission_evidence_changed")
    human_only = {
        "advice_suspended",
        "model_approval_unavailable",
        "returned_without_reassessment",
    }
    if run_ref:
        run = app.assessment_runs.get(public_id=run_ref)
        if run.status in ("queued", "reserved"):
            raise Waiting
        if (
            run.status != "refused"
            or run.error_code not in UNSENT
            or run.requests_used != 0
            or run.snapshot_sha256 != state["snapshot"]
            or run.trigger != "answers_confirmed"
        ):
            raise Refused("new_assessment_requires_review")
        if run.error_code == CANNOT_REREAD:
            # Only this refusal: any other failed run needs a new review.
            human_only.add("run_failed")
    if state["run"] is not None:
        if run_ref or str(state["run"].public_id) != receipt.data["reviewed_run"]:
            raise Refused("new_assessment_requires_review")
        return state["digest"], ""
    if state["human_only_code"] not in human_only:
        raise Refused("human_only_admission_unavailable")
    return state["digest"], proposal["human_only_reason"]


def authorized_execution(
    execution,
    app_id,
    outcome,
    expected_digest,
    rationale,
    reason_code,
    reason_text,
    human_only_reason,
):
    if (
        not isinstance(execution, _Execution)
        or execution.receipt.application_id != app_id
    ):
        return False
    p = execution.proposal
    return (outcome, rationale, reason_code, reason_text) == (
        "admit",
        p["rationale"],
        p["reason_code"],
        p["reason_text"],
    ) and _eligible(execution) == (expected_digest, human_only_reason)


class ExecuteRecordedAdmission:
    kind, automated, redeliverable = KIND, True, True

    def lock_subject(self, claim):
        Application.objects.select_for_update().filter(
            public_ref=claim.subject_id
        ).first()

    def record(self, claim, kind, data):
        app = Application.objects.get(public_ref=claim.subject_id)
        if app.qualification_decisions.filter(
            outcome__in=("admit", "decline")
        ).exists():
            return  # a person decided on the ordinary form first: nothing is left to review, and no screen closes this
        open_item(
            "approved_admission_needs_review",
            f"approved-admission:{claim.id}",
            application=app,
        )

    @transaction.atomic
    def run(self, claim):
        from assessments.owner_proposals import load

        self.lock_subject(claim)
        ledger.fence_subject(
            claim, kind=KIND, subject_type="application", subject_id=claim.subject_id
        )
        try:
            if not re.fullmatch(r"[1-9][0-9]{0,18}", claim.input_ref):
                raise Refused("admission_instruction_invalid")
            receipt = (
                ApplicationEvent.objects.select_related("application")
                .filter(
                    pk=claim.input_ref,
                    kind=CAPTURE,
                    application__public_ref=claim.subject_id,
                )
                .first()
            )
            if receipt is None:
                raise Refused("admission_instruction_invalid")
            proposal = load(receipt.data["message"])
            execution = _Execution(claim, receipt, proposal)
            expected, human_only_reason = _eligible(execution)
            with transaction.atomic():
                decision = decisions._record_authorized(
                    receipt.application_id,
                    reviewer=None,
                    execution=execution,
                    outcome="admit",
                    reason_code=proposal["reason_code"],
                    reason_text=proposal["reason_text"],
                    human_only_reason=human_only_reason,
                    rationale=proposal["rationale"],
                    expected_digest=expected,
                )
                receipt.application.events.create(
                    kind=CONSUME,
                    actor_type="agent",
                    actor_ref=ACTOR,
                    data={
                        **execution.provenance(),
                        "decision": str(decision.public_id),
                    },
                )
                if not ledger.finish(claim, self, status="done"):
                    raise ledger.LeaseLost
        except Waiting:
            ledger.finish(
                claim,
                self,
                status="queued",
                error="awaiting_bound_reassessment",
                refund_attempt=True,
                due_in=timedelta(seconds=30),
            )
        except (Refused, PermissionDenied) as exc:
            code = (
                str(exc) if isinstance(exc, Refused) else "admission_execution_refused"
            )
            ledger.finish(
                claim,
                self,
                status="held",
                error=code,
                write=lambda: self.record(claim, code, {}),
            )
