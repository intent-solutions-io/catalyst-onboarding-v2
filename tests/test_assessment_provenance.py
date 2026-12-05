"""9kg.108 and 9kg.109: who accepted an answer is told to the model, and refused or stopped model answers say why.

Synthetic inputs only; no model call leaves the process.
"""

import pytest
from pydantic import BaseModel, ValidationError
from pydantic_ai.exceptions import UsageLimitExceeded

from assessments import agent, decisions, pack, snapshot
from correspondence import outbound, processing
from correspondence.models import Question, QuestionReplyLink
from tests.test_assessment import a, queued, valid  # noqa: F401
from tests.test_clarification import assessed_with, c, proposal, reply_to  # noqa: F401
from tests.test_evidence import ev  # noqa: F401
from tests.test_inbound import tls  # noqa: F401
from tests.test_outbound import p2, run_worker  # noqa: F401


def test_9kg108_the_acceptor_of_an_answer_is_named_from_the_links(c, monkeypatch):
    app, _ = assessed_with(
        c,
        monkeypatch,
        valid(
            proposed_questions=[
                proposal(),
                proposal(text="Which parser tests did you write?"),
            ]
        ),
    )
    human, automatic = Question.objects.filter(application=app).order_by("pk")
    for question in (human, automatic):
        outbound.approve_question(question.pk, c.author)
    message = reply_to(human, "I wrote the parser and tested the synthetic lexer.")
    # Historical input can contain differently accepted question links for a single derivative.
    # Use an immutable, scoped policy decision for one and the current staff service for the other.
    policy_link = QuestionReplyLink.objects.create(
        question=automatic,
        inbound_message=message,
        state="applied",
        outcome="partial",
        actor_ref=processing.REPLY_POLICY_ACTOR,
    )
    app.events.create(
        kind="question_outcomes_confirmed",
        actor_type="system",
        actor_ref=processing.REPLY_POLICY_ACTOR,
        data={
            "message": str(message.public_id),
            "text_sha256": message.derived_text_sha256,
            "outcomes": {str(automatic.public_id): "partial"},
        },
    )
    processing.confirm_question_outcome(message.pk, {human.pk: "satisfied"}, c.author)
    selected = pack.load()
    frozen = snapshot.manifest(app, selected)
    request = snapshot.build_request(app, frozen, selected)
    dispositions = [a["provenance"] for a in frozen["answers"]]
    assert [d["accepted_by"] for d in dispositions] == ["staff", "reply_policy"]
    assert all(
        d["acceptance_event"] and d["confirmation_event"] is None for d in dispositions
    )
    assert f"{human.text}; outcome: satisfied; accepted by: staff" in request.prompt
    assert (
        f"{automatic.text}; outcome: partial; accepted by: the automated reply policy"
        in request.prompt
    )
    assert request.prompt.count("<<DATA alias=A") == 1
    assert (
        message.public_id.hex not in request.prompt
        and str(message.public_id) not in request.prompt
    )
    assert {
        "confirmed_answers[].acceptor_class",
        "confirmed_answers[].applicant_confirmation",
    } <= request.fields
    QuestionReplyLink.objects.filter(pk=policy_link.pk).update(actor_ref="user:98765")
    changed = snapshot.manifest(app, selected)
    assert changed["answers"][1]["provenance"]["accepted_by"] == "unknown"
    assert snapshot.snapshot_sha256(changed) != snapshot.snapshot_sha256(frozen)
    assert snapshot.build_request(app, frozen, selected).sha256 == request.sha256


def test_delayed_run_preserves_original_name_redaction_after_a_display_name_change(
    a, monkeypatch, settings
):
    from applications.models import Application

    app, run, observed = queued(
        a, monkeypatch, settings, valid(), experience="Ada Example built a lexer."
    )
    selected = pack.load(run.prompt_pack)
    original = snapshot.build_request(app, run.snapshot, selected)
    assert "Ada Example" not in original.prompt
    Application.objects.filter(pk=app.pk).update(display_name="Different Reviewer")
    app.refresh_from_db()
    with pytest.raises(ValueError, match="redaction inputs changed"):
        snapshot.build_request(app, run.snapshot, selected)
    run_worker()
    run.refresh_from_db()
    assert run.error_code == "input_changed" and observed["calls"] == 0
    renewed = snapshot.manifest(app, selected)
    assert "Ada Example" not in snapshot.build_request(app, renewed, selected).prompt
    assert renewed["redaction_sha256"] != run.snapshot["redaction_sha256"]


@pytest.mark.parametrize("original", ["assessment_v4", "assessment_v5"])
def test_historical_queued_run_refuses_before_reserving_a_fresh_request(
    a, monkeypatch, settings, original
):
    settings.CATALYST_ASSESSMENT_PROMPT_PACK = original
    manifest = snapshot.manifest
    with monkeypatch.context() as historical:
        historical.setattr(
            snapshot,
            "manifest",
            lambda app, pack: snapshot.historical_manifest(manifest(app, pack)),
        )
        _app, run, observed = queued(a, monkeypatch, settings, valid())
    settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v6"
    run_worker()
    run.refresh_from_db()
    assert (
        run.status == "refused" and run.error_code == "historical_builder_unavailable"
    )
    assert (
        run.prompt_pack == original and run.prompt_pack_sha256 == pack.PINNED[original]
    )
    assert observed["calls"] == 0 and not run.invocations.exists()
    assert decisions.decision_state(_app)["human_only_code"] == "run_failed"


def test_historical_success_keeps_its_identity_after_a_later_failed_run(
    a, monkeypatch, settings
):
    from django.utils import timezone
    from assessments import runs
    from assessments.models import AssessmentRun

    settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v5"
    manifest = snapshot.manifest
    with monkeypatch.context() as historical:
        historical.setattr(
            snapshot,
            "manifest",
            lambda app, pack: snapshot.historical_manifest(manifest(app, pack)),
        )
        app, old, _ = queued(a, monkeypatch, settings, valid())
    # Retained historical records: a complete result and a later unsuccessful attempt under the same pack.
    now = timezone.now()
    AssessmentRun.objects.filter(pk=old.pk).update(
        status="succeeded", output=valid(), finished_at=now
    )
    AssessmentRun.objects.create(
        application=app,
        adopted_version=old.adopted_version,
        prompt_pack=old.prompt_pack,
        prompt_pack_sha256=old.prompt_pack_sha256,
        snapshot=old.snapshot,
        snapshot_sha256=old.snapshot_sha256,
        rubric_version=old.rubric_version,
        schema_version=old.schema_version,
        trigger="staff_rerun",
        status="failed",
        finished_at=now,
    )
    state = decisions.decision_state(app)
    assert state["run"].pk == old.pk and state["snapshot"] == old.snapshot_sha256
    why = []
    assert runs.enqueue_assessment(app, "staff_rerun", why) is None and why == [
        "snapshot_already_assessed"
    ]


def test_9kg108_pack_v5_tells_the_model_an_automatic_acceptance_was_not_read_by_a_person():
    v5 = pack.load("assessment_v5")
    assert "reply policy applied it automatically" in v5.system
    assert "no person has read the reply" in v5.system
    assert v5.rubric == pack.load("assessment_v4").rubric  # only the wording changed


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("EOF while parsing a string at line 1 column 1200", "json:eof:lt10000"),
        (
            "control character (\\u0000-\\u001F) found while parsing a string at line 1 column 57",
            "json:control_character:lt100",
        ),
        ("invalid escape at line 1 column 300", "json:invalid_escape:lt1000"),
        ("trailing characters at line 1 column 15000", "json:trailing:ge10000"),
        ("key must be a string at line 1 column 2", "json:key_not_string:lt100"),
        ("expected `,` or `}` at line 1 column 88", "json:expected_separator:lt100"),
        ("expected value at line 1 column 1", "json:expected_value:lt100"),
        ("something new", "json:other:unknown"),
        ("", "json:other:unknown"),
    ],
)
def test_9kg109_parser_messages_reduce_to_a_fixed_vocabulary(message, code):
    assert agent.json_parser_code(message) == code


class _Probe(BaseModel):
    verdict: str


def test_9kg109_malformed_tool_arguments_record_the_parser_kind_and_position():
    try:
        _Probe.model_validate_json('{"verdict": "pass')  # cut off inside a string
    except ValidationError as cause:
        wrapper = RuntimeError("Exceeded maximum retries for output validation")
        wrapper.__cause__ = cause
        found = agent.schema_problems(wrapper, _Probe)
    assert "schema:json_invalid:" in found
    assert any(code.startswith("json:eof:") for code in found)
    assert all(":pass" not in code for code in found)  # never the model's own text


@pytest.mark.parametrize(
    ("message", "name"),
    [
        ("The next request would exceed the request_limit of 3", "request_limit"),
        (
            "The next tool call would exceed the tool_calls_limit of 3 (tool_calls=3)",
            "tool_calls_limit",
        ),
        (
            "Exceeded the total_tokens_limit of 10 (total_tokens=11)",
            "total_tokens_limit",
        ),
        ("something else", "other"),
    ],
)
def test_9kg109_a_budget_stop_names_the_bound_that_was_reached(message, name):
    assert agent.limit_name(UsageLimitExceeded(message)) == name
    stop = agent.BudgetStop(f"usage_limit_exceeded:{name}", ["finish:tool_call"])
    assert str(stop) == f"usage_limit_exceeded:{name}" and stop.problems == [
        "finish:tool_call"
    ]
