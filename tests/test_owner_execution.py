"""An existing reviewer captures one scoped decision; the leased worker consumes it independently."""

import json
import os
import time

import pytest
from django.core.exceptions import PermissionDenied

from assessments import owner_proposals
from workflow import owner_execution as execute
from assessments.services import Refused
from correspondence import outbound
from correspondence.models import InboundMessage, Question
from tests.test_clarification import ANSWER, assessed_with, proposal
from tests.test_decision import a, c, d, ev, p2, rationale, tls, valid  # noqa: F401
from tests.test_inbound import collect, collecting_mailbox, reply
from tests.test_outbound import run_worker
from workflow.models import PendingAction


@pytest.fixture
def approved_case(d, tls, settings, monkeypatch, tmp_path, runtime_agent):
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
