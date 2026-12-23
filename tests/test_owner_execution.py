"""An existing reviewer captures one scoped decision; the leased worker consumes it independently."""

import json
import os
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.exceptions import PermissionDenied
from django.db.models.functions import Now

from assessments import owner_proposals
from workflow import owner_execution as execute
from assessments.services import Refused
from correspondence import outbound, processing
from correspondence.models import InboundMessage, Question
from correspondence.staff_items import blocking_items
from tests.test_clarification import ANSWER, assessed_with, proposal
from tests.test_decision import a, c, d, decide, ev, p2, rationale, tls, valid  # noqa: F401
from tests.test_inbound import collect, collecting_mailbox, reply
from tests.test_outbound import run_worker
from workflow.models import PendingAction


# How the rerun over the confirmed answers ends: refused because model advice is suspended, or refused because the
# live assessment version cannot reread answers (AAR 162). Neither makes a model request.
@pytest.fixture(params=["advice_suspended", "cannot_reread"])
def approved_case(request, d, tls, settings, monkeypatch, tmp_path, runtime_agent):
    if request.param == "cannot_reread":
        settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v5"
    app, _ = assessed_with(d, monkeypatch, valid(proposed_questions=[proposal()]))
    question = Question.objects.get(application=app)
    frozen = outbound.approve_question(question.pk, d.author)
    run_worker()
    with collecting_mailbox(d, tls, settings):
        d.imap.deliver(reply(frozen, sender=app.email, body=ANSWER))
        collect()
    message = InboundMessage.objects.get(application=app)
    d.committed.connect("owner", autocommit=True).execute(
        "INSERT INTO accounts_user_user_permissions (user_id,permission_id) SELECT %s,id FROM auth_permission WHERE codename='confirm_question_outcome'",
        [d.decider.pk],
    )
    if request.param == "advice_suspended":
        settings.CATALYST_ASSESSMENT_MODEL = "none"
    settings.CATALYST_ACTION_HANDLERS = {
        **settings.CATALYST_ACTION_HANDLERS,
        execute.KIND: "workflow.owner_execution.ExecuteRecordedAdmission",
    }
    data = {
        "case": str(app.public_ref),
        "message": str(message.public_id),
        "signer": str(d.decider.pk),
        "action": "admit",
        "owner_reported_referral": True,
        "expires": int(time.time()) + 900,
        "evidence_sha256": execute.evidence_digest(message, d.decider),
        "source_sha256": "e" * 64,
        "reason_code": "recorded_owner_decision",
        "reason_text": "Synthetic decision after reviewed evidence.",
        "human_only_reason": "Reviewed the supplied evidence and confirmed clarification.",
        "rationale": rationale(),
        "outcomes": {str(question.public_id): "satisfied"},
    }
    monkeypatch.setattr(owner_proposals, "DIRECTORY", tmp_path)
    monkeypatch.setattr(owner_proposals, "CUSTODIAN_UID", os.getuid())
    path = tmp_path / f"{message.public_id}.json"
    path.write_text(json.dumps(data))
    path.chmod(0o640)
    return message, d.decider, data


def test_worker_executes_the_authenticated_instruction_once(approved_case, monkeypatch):
    message, reviewer, proposal = approved_case
    with pytest.raises(PermissionDenied):
        execute.prepare(message, reviewer, proposal)
    monkeypatch.setattr(
        reviewer, "is_verified", lambda: True, raising=False
    )  # browser test covers actual MFA
    token = execute.prepare(message, reviewer, proposal)
    message.application.withdrawals.create(
        recipient=message.application.email, requested_by="user:1"
    )
    with pytest.raises(Refused, match="admission_case_held"):
        execute.prepare(message, reviewer, proposal)
    message.application.withdrawals.update(state="superseded")
    from correspondence.models import StaffItem
    from correspondence.staff_items import resolve_item

    referral = StaffItem.objects.create(
        application=message.application,
        reason_code="agent_withdrawal",
        dedupe_key="synthetic-review",
    )
    with pytest.raises(Refused, match="admission_case_held"):
        execute.capture(message, reviewer, proposal, token)
    resolve_item(
        referral, code="synthetic_withdrawal_reviewed", actor_ref=f"user:{reviewer.pk}"
    )
    with pytest.raises(Refused):
        execute.capture(
            message, reviewer, {**proposal, "reason_text": "changed decision"}, token
        )
    action = execute.capture(message, reviewer, proposal, token)
    with pytest.raises(Refused):
        execute.capture(message, reviewer, proposal, token)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("done", "")
    app = message.application
    decision = app.qualification_decisions.get()
    receipt = app.events.get(kind=execute.CAPTURE)
    assert receipt.actor_ref == decision.actor_ref == f"user:{reviewer.pk}"
    assert app.events.get(kind=execute.CONSUME).actor_ref == execute.ACTOR
    assert decision.decision_inputs["authenticated_execution"]["capture"] == receipt.pk
    assert receipt.data["owner_reported_referral"] is True
    rerun = app.assessment_runs.order_by("-id").first()
    assert (rerun.status, rerun.requests_used, rerun.error_code, decision.basis) in (
        ("refused", 0, "model_not_authorized", "human_only"),
        ("refused", 0, execute.CANNOT_REREAD, "human_only"),
    )
    # The refused rerun leaves no open item behind: one would hold the mailbox after both agreements are signed.
    assert not app.staff_items.filter(status="open").exists()
    run_worker()
    assert (
        PendingAction.objects.filter(
            idempotency_key=f"issue_nda:{app.public_ref}"
        ).count()
        == 1
    )


@pytest.mark.parametrize(
    "changed", ["grant", "evidence", "instruction", "hold", "second_reply"]
)
def test_worker_holds_a_changed_or_unauthorized_instruction(
    approved_case, monkeypatch, d, changed
):
    from correspondence.models import StaffItem

    message, reviewer, proposal = approved_case
    monkeypatch.setattr(reviewer, "is_verified", lambda: True, raising=False)
    token = execute.prepare(message, reviewer, proposal)
    action = execute.capture(message, reviewer, proposal, token)
    if changed == "grant":
        d.committed.connect("owner", autocommit=True).execute(
            "DELETE FROM accounts_user_user_permissions WHERE user_id=%s",
            [reviewer.pk],
        )
    elif changed == "evidence":
        InboundMessage.objects.filter(pk=message.pk).update(
            derivation_version=message.derivation_version + 1
        )
    elif changed == "hold":
        StaffItem.objects.create(
            application=message.application,
            reason_code="legal_hold",
            dedupe_key="synthetic-hold",
        )
    elif changed == "second_reply":
        InboundMessage.objects.create(
            application=message.application,
            mailbox_ref=message.mailbox_ref,
            classification="human",
            trust_decision="trusted",
            status="awaiting_processing",
            derived_text="A correction.",
        )
    else:
        monkeypatch.setattr(
            owner_proposals,
            "load",
            lambda unused: {**proposal, "reason_text": "replaced"},
        )
    run_worker()
    action.refresh_from_db()
    assert action.status == "held" and action.last_error
    assert message.application.staff_items.filter(
        reason_code="approved_admission_needs_review", status="open"
    ).exists()
    assert not message.application.qualification_decisions.exists()
    assert not PendingAction.objects.filter(kind="issue_nda").exists()


@pytest.mark.parametrize("approved_case", ["cannot_reread"], indirect=True)
@pytest.mark.parametrize("ending", ["a new reading", "another refusal"])
def test_only_the_named_refusal_lets_the_recorded_decision_stand(
    approved_case, monkeypatch, settings, ending
):
    from assessments import pack

    message, reviewer, proposal = approved_case
    monkeypatch.setattr(reviewer, "is_verified", lambda: True, raising=False)
    token = execute.prepare(message, reviewer, proposal)
    action = execute.capture(message, reviewer, proposal, token)
    if ending == "a new reading":  # the pack could read the answers after all
        monkeypatch.setattr(
            pack, "PER_ANSWER_PACKS", pack.PER_ANSWER_PACKS | {"assessment_v5"}
        )
    else:
        monkeypatch.setattr(execute, "UNSENT", execute.UNSENT - {execute.CANNOT_REREAD})
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == (
        "held",
        "new_assessment_requires_review",
    )
    assert not message.application.qualification_decisions.exists()
    assert not PendingAction.objects.filter(kind="issue_nda").exists()


@pytest.mark.parametrize("approved_case", ["cannot_reread"], indirect=True)
def test_the_ordinary_forms_leave_no_item_that_would_hold_the_mailbox(approved_case, d):
    """The same refusal on the reply page and the decision form, without a prepared proposal. The mailbox release stops
    on any row of `blocking_items` (provisioning.mail_holds)."""
    message, reviewer, _ = approved_case
    app = message.application
    question = Question.objects.get(application=app)
    processing.confirm_question_outcome(
        message.pk, {question.pk: "satisfied"}, reviewer
    )
    run_worker()
    rerun = app.assessment_runs.order_by("-id").first()
    assert (rerun.requests_used, rerun.error_code) == (0, execute.CANNOT_REREAD)
    left = blocking_items(app).get()
    assert left.reason_code == "assessment_input_changed"
    app.refresh_from_db()
    decision = decide(d, app, "admit", human_only_reason="Read every item myself.")
    assert (decision.basis, decision.human_only_code) == ("human_only", "run_failed")
    left.refresh_from_db()
    assert left.resolution.effects == {"decision": str(decision.public_id)}
    assert not blocking_items(app).exists()


@pytest.mark.parametrize("approved_case", ["cannot_reread"], indirect=True)
def test_a_persons_decision_settles_an_instruction_the_worker_could_not_finish(
    approved_case, monkeypatch, d
):
    """bbl.24.3: the worker started after the confirmation lapsed. A second confirmation is refused, so the decision form
    is the only way on, and the held instruction's item would otherwise hold the NDA and the mailbox for good."""
    message, reviewer, proposal = approved_case
    app = message.application
    monkeypatch.setattr(reviewer, "is_verified", lambda: True, raising=False)
    token = execute.prepare(message, reviewer, proposal)
    action = execute.capture(message, reviewer, proposal, token)
    late = SimpleNamespace(time=lambda: time.time() + execute.MAX_AGE)
    with monkeypatch.context() as patched:
        patched.setattr(execute, "time", late)
        run_worker()
    action.refresh_from_db()
    assert action.status == "held" and not app.qualification_decisions.exists()
    item = blocking_items(app).get(reason_code="approved_admission_needs_review")
    message.refresh_from_db()
    with pytest.raises(Refused):
        execute.prepare(message, reviewer, proposal)
    app.refresh_from_db()
    decision = decide(d, app, "admit", human_only_reason="Read every item myself.")
    item.refresh_from_db()
    assert (item.resolution.resolution_code, item.resolution.effects) == (
        "decided_on_review",
        {"decision": str(decision.public_id)},
    )
    assert not blocking_items(app).exists()
    assert PendingAction.objects.filter(
        idempotency_key=f"issue_nda:{app.public_ref}"
    ).exists()


@pytest.mark.parametrize("approved_case", ["cannot_reread"], indirect=True)
@pytest.mark.parametrize("outcome", ["admit", "hold"])
def test_an_instruction_left_after_a_persons_final_decision_asks_for_no_review(
    approved_case, monkeypatch, d, outcome
):
    """bbl.24.3: a person decided on the ordinary form while the confirmed instruction still waited for the worker. No
    screen closes the review item, so a final decision leaves none open. A hold still leaves a decision to make."""
    message, reviewer, proposal = approved_case
    app = message.application
    monkeypatch.setattr(reviewer, "is_verified", lambda: True, raising=False)
    token = execute.prepare(message, reviewer, proposal)
    action = execute.capture(message, reviewer, proposal, token)
    instruction = PendingAction.objects.filter(pk=action.pk)
    instruction.update(due_at=Now() + timedelta(hours=1))
    run_worker()  # the reassessment ends first
    app.refresh_from_db()
    decide(d, app, outcome, human_only_reason="Read every item myself.")
    assert not blocking_items(app).exists()
    instruction.update(due_at=Now())
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", "admission_case_held")
    assert app.qualification_decisions.get().outcome == outcome
    assert list(blocking_items(app).values_list("reason_code", flat=True)) == (
        ["approved_admission_needs_review"] if outcome == "hold" else []
    )
