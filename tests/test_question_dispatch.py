"""First clarification eligibility after publication and before committing a send."""

import time

import pytest

from correspondence.models import Question
from tests.test_clarification import reply_to
from tests.test_outbound import ask, attempts, p2, ready, run_worker, sends  # noqa: F401
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts


@pytest.mark.parametrize(
    ("change", "expected"),
    (
        ("unchanged", ("done", "")),
        ("linked_reply", ("held", "initial_question_needs_review")),
        ("satisfied", ("cancelled", "question_satisfied")),
    ),
)
def test_first_question_rechecks_its_obligation_before_dispatch(
    ready, monkeypatch, change, expected
):
    question, message = ask(ready)
    ready.app.refresh_from_db()
    [action] = sends(message)
    scope = guard.obligation_scope(
        ready.app,
        "question",
        input_ref=message.send_ref,
        aliases={ready.app.email_key},
        action_id=action.pk,
    )
    key = receipts.digest(scope)
    stamp = int(time.time())
    observation = {
        source: {
            "scope": key,
            "finding": finding,
            "receipt_sha256": receipts.digest(source),
            "observed_at": stamp,
            "expires_at": stamp + 180,
        }
        for source, finding in receipts.required_findings("question").items()
    }
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    monkeypatch.setattr(
        guard,
        "read_receipt",
        lambda requested: observation if requested == key else None,
    )
    assert guard.independent_disposition(scope) == ""
    if change == "linked_reply":
        reply_to(question, "Synthetic clarification already supplied.")
    elif change == "satisfied":
        Question.objects.filter(pk=question.pk).update(status=Question.Status.SATISFIED)
    run_worker()
    action.refresh_from_db()
    assert action.status == expected[0]
    if change == "unchanged":
        assert len(ready.server.messages) == 1
    else:
        assert action.last_error == expected[1]
        assert not attempts(message) and not ready.server.messages
