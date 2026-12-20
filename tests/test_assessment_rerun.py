"""a28.6 (assessment-rerun slice): Bob requeues an assessment that ended for a technical cause, and only that.

A case in `assessing` whose latest run ended `invalid_output_after_repair` and whose only open item is that run's
`assessment_failed` was left to a person although the cause is a routine model-output failure. The coordinator now
reruns it through `enqueue_assessment(application, "coordinator")` (its existing action `requeue_missing_assessment`,
so no new authority row), settles the item as the agent, and stops after `RERUN_LIMIT` coordinator runs per snapshot
and `RERUN_CASE_LIMIT` per application. A provider failure, `unexpected_model_behavior` and `handler_error` stay with
staff. Synthetic only: the scripted test model, `.test` addresses and the real
worker, coordinator and dispatch-guard discovery (under the read-only source role) run together; nothing under test is
mocked.
"""

import pytest
from django.db import transaction
from django.db.models.functions import Now

from assessments import agent, approval, coordinator, runs
from assessments.models import AssessmentInvocation, AssessmentRun
from correspondence.models import Question, StaffItem
from correspondence.staff_items import open_item
from tests.test_assessment import (  # noqa: F401  (fixtures and helpers)
    a,
    again,
    assessed,
    open_items,
    scripted,
    valid,
)
from tests.test_clarification import c  # noqa: F401  (fixture)
from tests.test_coordinator import run_coordinator, set_stage
from tests.test_evidence import collect, ev, url  # noqa: F401
from tests.test_inbound import tls  # noqa: F401
from tests.test_outbound import p2, run_worker  # noqa: F401
from tests.test_routine_advance import DRAFT, PASS, ask, events, r  # noqa: F401  (fixture and helpers)
from tests.test_source_role import source_grants  # noqa: F401  (fixture)
from workflow.models import AutomationPause, PendingAction

BAD = valid(quote="A quote that appears nowhere in the evidence")
ACTION = "requeue_missing_assessment"


def fails_invalid(a, monkeypatch, settings):
    """The production finding: one attempt, the answer refused after its repair, the case left at `assessing` with the
    run's own `assessment_failed` item: (application, run)."""
    settings.CATALYST_ASSESSMENT_ATTEMPTS = 1
    app, run, _ = assessed(a, monkeypatch, BAD)
    assert (run.status, run.error_code) == (
        "invalid_output",
        "invalid_output_after_repair",
    )
    assert app.stage == "assessing" and open_items(app, "assessment_failed") == 1
    return app, run


def coordinate(app):
    with transaction.atomic():
        run_coordinator(app)


def latest(app):
    return AssessmentRun.objects.filter(application=app).order_by("-id").first()


def test_a286_bob_requeues_an_invalid_output_run_settles_its_item_as_the_agent_and_the_rerun_can_succeed(
    a, runtime_agent, monkeypatch, settings
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind, verdict.action) == (
        "assessment_rerun_1",
        coordinator.NEXT,
        ACTION,  # the existing action: no new authority-matrix row
    )
    scripted(monkeypatch, valid())  # the model answers properly the next time
    coordinate(app)
    new = latest(app)
    assert new.pk != failed.pk and (new.status, new.trigger) == (
        "queued",
        "coordinator",
    )
    assert open_items(app, "assessment_failed") == 0
    item = StaffItem.objects.get(application=app, reason_code="assessment_failed")
    assert (
        item.status == "resolved"
        and item.resolution.resolution_code == "rerun_requested"
    )
    settled = app.events.get(
        kind="staff_item_resolved", data__resolution="rerun_requested"
    )
    assert (settled.actor_ref, settled.actor_type) == (coordinator.ACTOR, "agent")
    requested = app.events.get(kind="assessment_rerun_requested")
    assert (requested.actor_ref, requested.actor_type) == (coordinator.ACTOR, "agent")
    assert requested.data == {"run": str(new.public_id), "rerun": 1}
    acted = app.events.get(kind=coordinator.EVENT)
    assert (acted.actor_type, acted.data["classification"], acted.data["action"]) == (
        "agent",
        "assessment_rerun_1",
        ACTION,
    )
    assert acted.data["outcome"] == "queued"
    assert (
        coordinator.classify(app).code == "work_queued"
    )  # the run is queued: nothing is owed twice
    run_worker()
    app.refresh_from_db()
    assert app.stage == "awaiting_decision" and latest(app).status == "succeeded"


def test_a286_a_provider_failure_stays_with_staff(
    a, runtime_agent, monkeypatch, settings
):
    app, run, _ = assessed(a, monkeypatch, ConnectionError("synthetic reset"))
    settings.CATALYST_PROVIDER_RETRY_WINDOW_SECONDS = 0  # the retry window has closed
    again()
    run.refresh_from_db()
    assert (run.status, run.error_code) == ("failed", "provider_ConnectionError")
    assert open_items(app, "assessment_failed") == 1
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1
    assert open_items(app, "assessment_failed") == 1


def ends_with(app, failed, status, code, ledger_status="done", queued_event=True):
    """Replace the case's latest run by one that ended `status` with `code` (the endings that are hard to provoke
    through the scripted model), with the rows the worker leaves: the run, its ledger row, its queued event and the
    run's own `assessment_failed` item. The earlier run's item is closed, so only this run speaks for the case."""
    StaffItem.objects.filter(application=app, reason_code="assessment_failed").update(
        status="resolved"
    )
    run = AssessmentRun.objects.create(
        application=app,
        adopted_version_id=failed.adopted_version_id,
        trigger="evidence_complete",
        round=failed.round,
        snapshot=failed.snapshot,
        snapshot_sha256=failed.snapshot_sha256,
        prompt_pack=failed.prompt_pack,
        prompt_pack_sha256=failed.prompt_pack_sha256,
        rubric_version=failed.rubric_version,
        schema_version=failed.schema_version,
        marker_version=failed.marker_version,
        status=status,
        error_code=code,
        finished_at=Now(),
    )
    PendingAction.objects.create(
        kind="run_assessment",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(run.public_id),
        idempotency_key=f"run_assessment:{run.public_id}",
        status=ledger_status,
        last_error=code,
    )
    if queued_event:
        runs.event(
            app,
            "assessment_queued",
            {
                "run": str(run.public_id),
                "snapshot": failed.snapshot_sha256[:16],
                "trigger": "evidence_complete",
                "pending_action_id": 0,
            },
        )
    open_item("assessment_failed", f"run:{run.public_id}", application=app)
    return run


def test_a286_the_helper_builds_a_case_the_rerun_reads_as_due(
    a, runtime_agent, monkeypatch, settings
):
    """Positive control for the synthetic endings below: the same rows, with the one technical cause, are due."""
    app, failed = fails_invalid(a, monkeypatch, settings)
    ends_with(app, failed, "invalid_output", "invalid_output_after_repair")
    assert coordinator.technical_rerun(app) == 1


@pytest.mark.parametrize(
    ("status", "code", "ledger_status"),
    [
        ("failed", "provider_ModelHTTPError", "failed"),
        ("failed", "provider_rate_limited", "failed"),
        ("invalid_output", "unexpected_model_behavior", "done"),
        ("abandoned", "handler_error", "failed"),
    ],
)
def test_a286_every_other_ending_stays_with_staff(
    a, runtime_agent, monkeypatch, settings, status, code, ledger_status
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    ends_with(app, failed, status, code, ledger_status)
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).kind == coordinator.STAFF
    before = AssessmentRun.objects.filter(application=app).count()
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == before
    assert open_items(app, "assessment_failed") == 1


def test_a286_a_run_with_no_queued_event_is_not_due(
    a, runtime_agent, monkeypatch, settings
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    ends_with(
        app, failed, "invalid_output", "invalid_output_after_repair", queued_event=False
    )
    assert coordinator.technical_rerun(app) == 0  # absence never establishes a count
    assert coordinator.classify(app).kind == coordinator.STAFF


def test_a286_a_held_run_assessment_row_blocks_the_rerun(
    a, runtime_agent, monkeypatch, settings
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    assert coordinator.technical_rerun(app) == 1
    PendingAction.objects.create(
        kind="run_assessment",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="00000000-0000-0000-0000-000000000118",
        idempotency_key="a286-held-run-row",
        status="held",
    )
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).code == "held_for_activation"


def test_a286_the_per_application_bound_holds_when_the_snapshot_changes(
    a, runtime_agent, monkeypatch, settings
):
    """The per-snapshot count starts again for a changed snapshot (here: a case with no coordinator run for this one), so
    the coordinator's own earlier reruns of the case are what stop the fifth."""
    from applications.models import ApplicationEvent

    app, failed = fails_invalid(a, monkeypatch, settings)

    def asked(actor_ref, actor_type):
        ApplicationEvent.objects.create(
            application=app,
            kind="assessment_rerun_requested",
            actor_type=actor_type,
            actor_ref=actor_ref,
            data={"run": "00000000-0000-0000-0000-000000000118", "rerun": 1},
        )

    for _ in range(coordinator.RERUN_CASE_LIMIT):
        asked("user:1", "staff")  # a person's reruns are not the coordinator's
    assert coordinator.technical_rerun(app) == 1
    for _ in range(coordinator.RERUN_CASE_LIMIT - 1):
        asked(coordinator.ACTOR, "agent")
    assert coordinator.technical_rerun(app) == 1  # one short of the bound
    asked(coordinator.ACTOR, "agent")
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1


def test_a286_the_bound_holds_and_the_third_failure_stays_with_staff(
    a, runtime_agent, monkeypatch, settings
):
    settings.CATALYST_ASSESSMENT_REQUESTS_PER_SNAPSHOT = (
        None  # production has no cumulative quota: the bound is the rerun's
    )
    settings.CATALYST_ASSESSMENT_TOKENS_PER_APPLICATION = None
    app, first = fails_invalid(a, monkeypatch, settings)
    for n in (1, 2):
        assert coordinator.classify(app).code == f"assessment_rerun_{n}"
        coordinate(app)
        run_worker()  # the model still refuses: the rerun fails the same way
        assert (latest(app).status, latest(app).trigger) == (
            "invalid_output",
            "coordinator",
        )
        assert open_items(app, "assessment_failed") == 1
    assert AssessmentRun.objects.filter(application=app).count() == 3
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind) == ("assessment_failed", coordinator.STAFF)
    assert coordinator.technical_rerun(app) == 0
    coordinate(app)
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 3  # no fourth run
    assert open_items(app, "assessment_failed") == 1  # the item stays open for a person
    assert not [
        row
        for row in coordinator.reconcile(dry_run=False)
        if row["reference"] == app.reference and row["queued"]
    ]


def test_a286_a_refused_or_capped_run_is_not_a_technical_cause(
    a, runtime_agent, monkeypatch, settings
):
    settings.CATALYST_ASSESSMENT_DAILY_REQUESTS = 0  # a capped run
    app, run, _ = assessed(a, monkeypatch, valid())
    assert run.status == "capped" and open_items(app, "assessment_capped") == 1
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1


def test_a286_a_refused_run_is_not_a_technical_cause(
    a, runtime_agent, monkeypatch, settings
):
    settings.CATALYST_ASSESSMENT_MODEL = (
        "none"  # model use is not approved: the run is refused
    )
    app = collect(a, work_url_1=url(a, "/w"))
    run_worker()
    run = latest(app)
    assert run.status == "refused"
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1


def test_a286_a_pause_or_another_open_item_leaves_the_case_alone(
    a, runtime_agent, monkeypatch, settings
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    assert coordinator.technical_rerun(app) == 1
    # another open item: the case has a person's business beside the failed run
    other = open_item("identity_conflict", "synthetic-other", application=app)
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1
    StaffItem.objects.filter(pk=other.pk).update(status="resolved")
    # a pause is never stepped over
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="t",
    )
    assert coordinator.classify(app).code == "paused"
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1
    assert open_items(app, "assessment_failed") == 1


def test_a286_a_queued_run_leaves_the_case_alone(
    a, runtime_agent, monkeypatch, settings
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    with transaction.atomic():
        queued = runs.enqueue_assessment(
            app, "staff_rerun"
        )  # a person's rerun is in flight
    assert queued is not None
    assert coordinator.technical_rerun(app) == 0
    assert coordinator.classify(app).code == "work_queued"
    coordinate(app)
    assert (
        AssessmentRun.objects.filter(application=app).count() == 2
    )  # no run of the coordinator's
    assert latest(app).trigger == "staff_rerun"


def test_a286_the_rerun_that_enqueue_refuses_is_the_outcome_and_nothing_is_settled(
    a, runtime_agent, monkeypatch, settings
):
    app, failed = fails_invalid(a, monkeypatch, settings)
    settings.CATALYST_ASSESSMENT_RUNS_PER_APPLICATION = 1  # the request budget is spent
    assert coordinator.classify(app).code == "assessment_rerun_1"
    coordinate(app)
    assert AssessmentRun.objects.filter(application=app).count() == 1  # no run
    assert open_items(app, "assessment_failed") == 1  # the failed item is not settled
    acted = app.events.get(kind=coordinator.EVENT)
    assert acted.data["outcome"] == "application_run_budget"
    assert not app.events.filter(kind="assessment_rerun_requested").exists()
    # enqueue opened its own capped item, so the case is staff's again
    assert open_items(app, "assessment_capped") == 1
    assert coordinator.classify(app).kind != coordinator.NEXT


def test_a286_the_dispatch_guards_discovery_accepts_the_rerun_under_the_read_only_source_role(
    a, runtime_agent, monkeypatch, settings, source_grants
):
    from tests.test_onboarding_outcomes import _Journey

    app, failed = fails_invalid(a, monkeypatch, settings)
    assert coordinator.queue(app)
    action = PendingAction.objects.get(
        kind=coordinator.KIND, subject_id=app.public_ref, status="queued"
    )
    j = _Journey(a, monkeypatch, action)
    assert j.request["effect"] == ACTION and j.request["input"] == ""
    j.accepted()  # under the source role: no column it cannot read is asked for
    j.common_refusals()
    # a second open item makes the case a person's: the same request is no longer discovered
    j.refused_while(
        lambda: open_item("identity_conflict", "synthetic-discovery", application=app),
        lambda: StaffItem.objects.filter(
            application=app, dedupe_key="synthetic-discovery"
        ).update(status="resolved"),
    )
    assert source_grants.denied == []


# --- 9kg.124: Bob requeues a routine advance exhausted only by a model-use approval refusal ----------------------------
#
# Production, 2026-12-19: a release changed two purposes' field lists, their recorded approvals went stale, and every
# "ask a question" outcome was held with `self_caused:ModelUnavailable:model_use_approval_stale` until the owner
# re-approved; one case used up its attempts (`routine_hold_exhausted`, an open `routine_advance_failed` item) and
# nothing re-queued it. The scripted model plays the draft and the check; the approval gate is the real
# `agent.build_model` wrapped so that it refuses the two clarification purposes while the test says the owner has not yet
# approved, and `approval.require` (the coordinator's own read) answers the same way.

REQUEUE = "requeue_routine_advance"
STALE = "model_use_approval_stale"


@pytest.fixture
def gate(monkeypatch):
    """What the owner has recorded: `gate["refuse"]` is the reason code the clarification purposes are refused with, or
    None once the owner approved. It governs both the worker's pre-call and the coordinator's own read."""
    state = {"refuse": STALE, "raise": None}
    real_build = agent.build_model

    def build(use=None):
        if use is not None and use.purpose in (
            "clarification_draft",
            "clarification_check",
        ):
            if state["raise"] is not None:
                raise state["raise"]
            if state["refuse"]:
                raise agent.ModelUnavailable(state["refuse"])
        return real_build(use)

    def require(use):
        if state["refuse"]:
            raise approval.NotApproved(state["refuse"])

    monkeypatch.setattr(agent, "build_model", build)
    monkeypatch.setattr(approval, "require", require)
    return state


def routine_rows(run):
    return PendingAction.objects.filter(
        kind="routine_advance", input_ref=str(run.public_id)
    ).order_by("id")


def drain():
    for _ in range(3):
        run_worker()


def exhausted(r, monkeypatch, gate, *outputs):
    """The production shape: the case's routine advance asked a question, every attempt was refused for the approval, the
    row is done and the case waits with its `routine_advance_failed` item."""
    app, run, _ = assessed(r, monkeypatch, ask(), *outputs)
    drain()
    app.refresh_from_db()
    (row,) = routine_rows(run)
    assert (row.status, row.last_error) == (
        "done",
        f"self_caused:ModelUnavailable:{STALE}",
    )
    assert row.attempts == row.max_attempts == 2
    assert (app.stage, open_items(app, "routine_advance_failed")) == (
        "awaiting_decision",
        1,
    )
    assert events(app, "routine_hold_exhausted")
    return app, run


def owner_approved(gate):
    gate["refuse"] = None


def test_9kg124_the_production_shape_is_requeued_once_and_the_new_row_sends_the_round(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind, verdict.action) == (
        "routine_requeue",
        coordinator.NEXT,
        REQUEUE,
    )
    seen = scripted(
        monkeypatch, DRAFT, PASS
    )  # the model plays the draft and the check next
    coordinate(app)
    first, second = routine_rows(run)
    assert second.idempotency_key == f"routine_advance:{run.public_id}:retry1"
    assert (second.status, second.input_ref, second.max_attempts) == (
        "queued",
        str(run.public_id),
        first.max_attempts,
    )
    item = StaffItem.objects.get(application=app, reason_code="routine_advance_failed")
    assert (
        item.status == "resolved"
        and item.resolution.resolution_code == "routine_requeued"
    )
    settled = app.events.get(
        kind="staff_item_resolved", data__resolution="routine_requeued"
    )
    assert (settled.actor_ref, settled.actor_type) == (coordinator.ACTOR, "agent")
    recorded = app.events.get(kind="routine_advance_requeued")
    assert (recorded.actor_ref, recorded.actor_type, recorded.data["run"]) == (
        coordinator.ACTOR,
        "agent",
        str(run.public_id),
    )
    acted = app.events.get(kind=coordinator.EVENT)
    assert (
        acted.data["classification"],
        acted.data["action"],
        acted.data["outcome"],
    ) == (
        "routine_requeue",
        REQUEUE,
        "queued",
    )
    assert coordinator.classify(app).code == "work_queued"
    drain()
    app.refresh_from_db()
    second.refresh_from_db()
    assert second.status == "done" and second.attempts == 1 and seen["calls"] == 2
    assert app.stage == "awaiting_answers"
    assert len(events(app, "routine_clarification_sent")) == 1
    assert (
        Question.objects.filter(application=app, approval_state="approved").count() == 1
    )
    # the invocations of both rows are distinct attempts of the run: nothing collided, nothing was dropped
    attempts = list(
        AssessmentInvocation.objects.filter(run=run, attempt__gte=1000)
        .order_by("attempt")
        .values_list("attempt", flat=True)
    )
    assert len(attempts) == 6 and len(set(attempts)) == 6
    assert attempts[:4] == [
        1011,
        1012,
        1021,
        1022,
    ]  # the first row's numbers are as they always were
    assert coordinator.classify(app).code != "routine_requeue"


def test_9kg124_a_second_row_cannot_send_a_second_round_for_a_run_that_sent_one(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    scripted(monkeypatch, DRAFT, PASS)
    coordinate(app)
    drain()
    app.refresh_from_db()
    assert (
        app.stage == "awaiting_answers"
        and len(events(app, "routine_clarification_sent")) == 1
    )
    from workflow.models import PendingAction as Row

    again = Row.objects.create(
        kind="routine_advance",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(run.public_id),
        idempotency_key=f"routine_advance:{run.public_id}:synthetic-extra",
        max_attempts=2,
    )
    drain()
    again.refresh_from_db()
    assert (again.status, again.last_error) == ("done", "superseded")
    assert len(events(app, "routine_clarification_sent")) == 1
    assert (
        Question.objects.filter(application=app, approval_state="approved").count() == 1
    )


@pytest.mark.parametrize("code", [STALE, "model_use_not_approved"])
def test_9kg124_an_approval_that_still_refuses_requeues_nothing(
    r, runtime_agent, monkeypatch, gate, code
):
    app, run = exhausted(r, monkeypatch, gate)
    gate["refuse"] = code
    assert coordinator.routine_requeue_due(app) == ""
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert routine_rows(run).count() == 1
    assert open_items(app, "routine_advance_failed") == 1
    assert not app.events.filter(kind="routine_advance_requeued").exists()
    owner_approved(gate)
    assert coordinator.routine_requeue_due(app) == str(run.public_id)


def test_9kg124_the_approval_read_is_the_real_check_of_both_clarification_purposes(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    seen = []

    def require(use):
        seen.append(use.purpose)
        if use.purpose == "clarification_check":
            raise approval.NotApproved("model_use_not_approved")

    monkeypatch.setattr(approval, "require", require)
    # the draft passes and its check refuses: one purpose is not enough
    assert coordinator.routine_requeue_due(app) == ""
    assert seen == ["clarification_draft", "clarification_check"]
    monkeypatch.setattr(approval, "require", lambda use: seen.append(use.purpose))
    assert coordinator.routine_requeue_due(app) == str(run.public_id)


def test_9kg124_another_open_item_leaves_the_case_with_staff(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    open_item("identity_conflict", "synthetic-9kg124", application=app)
    assert coordinator.routine_requeue_due(app) == ""
    assert coordinator.classify(app).code != "routine_requeue"
    coordinate(app)
    assert routine_rows(run).count() == 1


def test_9kg124_an_item_of_another_run_or_key_is_not_the_runs_own(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    r.committed.connect("owner", autocommit=True).execute(
        "UPDATE correspondence_staffitem SET dedupe_key = %s WHERE application_id = %s",
        ["routine:00000000-0000-0000-0000-000000000000", app.pk],
    )  # test setup: the application role may only change an item's status
    assert coordinator.routine_requeue_due(app) == ""


@pytest.mark.parametrize(
    "cause",
    [
        "provider",
        "budget",
        "model_refused",
    ],
)
def test_9kg124_an_exhausted_hold_with_another_cause_stays_with_staff(
    r, runtime_agent, monkeypatch, gate, cause
):
    gate["refuse"] = None
    if cause == "provider":
        app, run, _ = assessed(r, monkeypatch, ask(), OSError("synthetic 503"))
    else:
        gate["raise"] = (
            agent.BudgetStop("usage_limit_exceeded")
            if cause == "budget"
            else agent.ModelRefused(1)
        )
        app, run, _ = assessed(r, monkeypatch, ask())
    drain()
    app.refresh_from_db()
    (row,) = routine_rows(run)
    assert row.status == "done" and not row.last_error.endswith(STALE)
    assert (app.stage, open_items(app, "routine_advance_failed")) == (
        "awaiting_decision",
        1,
    )
    gate["raise"] = None
    assert coordinator.routine_requeue_due(app) == ""
    coordinate(app)
    assert routine_rows(run).count() == 1


def test_9kg124_one_attempt_refused_for_another_reason_keeps_the_case_with_staff(
    r, runtime_agent, monkeypatch, settings, gate
):
    """The last attempt ended with the approval refusal, but an earlier one was a provider failure: not exhausted by the
    approval alone, whatever the row's own last reason says."""
    settings.CATALYST_ROUTINE_RETRY_AFTER_SECONDS = 3600
    gate["refuse"] = None
    gate["raise"] = agent.ProviderError("synthetic_timeout")
    app, run, _ = assessed(r, monkeypatch, ask())
    (row,) = routine_rows(run)
    assert (row.status, row.attempts) == ("queued", 1)
    gate["raise"], gate["refuse"] = None, STALE
    PendingAction.objects.filter(pk=row.pk).update(due_at=Now())
    drain()
    row.refresh_from_db()
    assert (row.status, row.last_error) == (
        "done",
        f"self_caused:ModelUnavailable:{STALE}",
    )
    assert [e["reason"] for e in events(app, "routine_held")] == [
        "self_caused:ProviderError:synthetic_timeout"
    ]
    owner_approved(gate)
    assert open_items(app, "routine_advance_failed") == 1
    assert coordinator.routine_requeue_due(app) == ""


def test_9kg124_it_is_requeued_at_most_once_for_a_run(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    coordinate(app)
    assert routine_rows(run).count() == 2
    gate["refuse"] = (
        STALE  # the owner's approval lapses again; the new row is exhausted too
    )
    drain()
    app.refresh_from_db()
    assert open_items(app, "routine_advance_failed") == 1  # the item is open again
    assert routine_rows(run).filter(status="done").count() == 2
    owner_approved(gate)
    assert coordinator.routine_requeue_due(app) == ""
    assert coordinator.classify(app).kind == coordinator.STAFF
    coordinate(app)
    assert routine_rows(run).count() == 2


def test_9kg124_a_requeue_row_without_the_coordinators_record_still_counts_as_used(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    assert coordinator.routine_requeue_due(app) == str(run.public_id)
    PendingAction.objects.create(
        kind="routine_advance",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(run.public_id),
        idempotency_key=f"routine_advance:{run.public_id}:retry1",
        status="done",
        max_attempts=2,
    )
    assert not app.events.filter(kind="routine_advance_requeued").exists()
    assert coordinator.routine_requeue_due(app) == ""


def test_9kg124_the_coordinators_record_without_a_requeue_row_still_counts_as_used(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    assert coordinator.routine_requeue_due(app) == str(run.public_id)
    app.events.create(
        kind="routine_advance_requeued",
        actor_type="agent",
        actor_ref=coordinator.ACTOR,
        data={"run": str(run.public_id)},
    )
    assert coordinator.routine_requeue_due(app) == ""
    coordinate(app)
    assert routine_rows(run).count() == 1


def test_9kg124_a_paused_case_is_left_alone(r, runtime_agent, monkeypatch, gate):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic pause",
        actor_ref="user:1",
    )
    assert coordinator.routine_requeue_due(app) == ""
    assert coordinator.classify(app).code == "paused"
    coordinate(app)
    assert (
        routine_rows(run).count() == 1
        and open_items(app, "routine_advance_failed") == 1
    )


def test_9kg124_it_does_not_act_below_level_two_or_when_the_action_is_disabled(
    r, runtime_agent, monkeypatch, settings, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    assert coordinator.routine_requeue_due(app) == str(run.public_id)
    settings.CATALYST_ROUTINE_ADVANCE_ACTIVATION = 1
    assert coordinator.routine_requeue_due(app) == ""
    coordinate(app)
    assert routine_rows(run).count() == 1
    settings.CATALYST_ROUTINE_ADVANCE_ACTIVATION = 2
    settings.CATALYST_AGENT_DISABLED_ACTIONS = (REQUEUE,)
    assert coordinator.routine_requeue_due(app) == ""
    coordinate(app)
    assert routine_rows(run).count() == 1
    assert not StaffItem.objects.filter(
        application=app, reason_code__startswith="agent_"
    ).exists()  # a deny-listed action is silent: nothing escalates
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert coordinator.routine_requeue_due(app) == str(run.public_id)


def test_9kg124_a_live_row_or_a_round_already_sent_for_the_run_is_not_due(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    row = routine_rows(run).get()
    PendingAction.objects.filter(pk=row.pk).update(status="queued")
    assert coordinator.routine_requeue_due(app) == ""  # not finished
    PendingAction.objects.filter(pk=row.pk).update(status="done")
    assert coordinator.routine_requeue_due(app) == str(run.public_id)
    app.events.create(
        kind="routine_clarification_sent",
        actor_type="system",
        actor_ref="policy:routine_advance:v3",
        data={"run": str(run.public_id)},
    )
    assert coordinator.routine_requeue_due(app) == ""


def test_9kg124_the_requeue_is_discovered_and_the_new_row_attested_under_the_read_only_source_role(
    r, runtime_agent, monkeypatch, gate, source_grants
):
    from tests.test_onboarding_outcomes import _Journey

    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    assert coordinator.queue(app)
    action = PendingAction.objects.get(
        kind=coordinator.KIND, subject_id=app.public_ref, status="queued"
    )
    j = _Journey(r, monkeypatch, action)
    assert j.request["effect"] == REQUEUE and j.request["input"] == ""
    j.accepted()  # under the source role: no approval record, no column it cannot read is asked for
    j.common_refusals()
    j.refused_while(
        lambda: open_item("identity_conflict", "synthetic-discovery", application=app),
        lambda: StaffItem.objects.filter(
            application=app, dedupe_key="synthetic-discovery"
        ).update(status="resolved"),
    )
    coordinate(app)  # the claimed coordinator row queues the further row
    retry = routine_rows(run).get(
        idempotency_key=f"routine_advance:{run.public_id}:retry1"
    )
    k = _Journey(r, monkeypatch, retry)
    assert k.request["effect"] == "routine_advance"
    assert k.accepted()["run"] == str(run.public_id)
    k.common_refusals()
    # a key that is neither the run's own nor its one further row is not discovered
    k.refused_while(
        lambda: k.sql(
            "UPDATE workflow_pendingaction SET idempotency_key = %s WHERE id = %s",
            f"routine_advance:{run.public_id}:retry2",
            retry.pk,
        ),
        lambda: k.sql(
            "UPDATE workflow_pendingaction SET idempotency_key = %s WHERE id = %s",
            retry.idempotency_key,
            retry.pk,
        ),
    )
    from tests.test_source_role import _estate

    _estate("coordinator[requeue_routine_advance]", source_grants)


# --- 9kg.124 review fix-ups ----------------------------------------------------------------------------------------


def invocations(run):
    return AssessmentInvocation.objects.filter(run=run, attempt__gte=1000)


@pytest.mark.parametrize("shape", ["imported_case", "adopted_member"])
def test_9kg124_an_imported_or_adopted_case_is_not_due(
    r, runtime_agent, monkeypatch, gate, shape
):
    """`onboarding_guard.v2_native`: an imported-case row with no imported records, or an adoption of an existing member,
    keeps the case with staff, as the first-generation records already did."""
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    assert coordinator.routine_requeue_due(app) == str(run.public_id)
    if shape == "imported_case":
        r.committed.connect("owner", autocommit=True).execute(
            "INSERT INTO firstgen_importedcase (application_id, v1_case_id, reference, v1_state, v1_resume_state,"
            " v1_cohort, v1_created_at, v1_state_changed_at, mapped_stage, crm_person_id, crm_note_id, findings,"
            " run_ref) VALUES (%s, 'synthetic-v1-case', 'CAT-SYNTH-1', 'review', '', '', now(), now(),"
            " 'awaiting_decision', '', '', '[]', gen_random_uuid())",
            [app.pk],
        )  # test setup: only the owner role writes imported history
    else:
        app.events.create(
            kind="adopted_existing_member",
            actor_type="system",
            actor_ref="synthetic",
            data={},
        )
    assert coordinator.routine_requeue_due(app) == ""
    assert coordinator.classify(app).code != "routine_requeue"
    assert routine_rows(run).count() == 1


def test_9kg124_a_run_that_is_no_longer_the_current_one_is_not_requeued(
    r, runtime_agent, monkeypatch, gate
):
    from assessments import pack as packs

    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    r.committed.connect("owner", autocommit=True).execute(
        "UPDATE assessments_evidenceitem SET reason_code = 'synthetic_changed' WHERE application_id = %s",
        [app.pk],
    )  # test setup: the case's evidence no longer matches the run's snapshot
    assert coordinator.routine_requeue_due(app) == str(
        run.public_id
    )  # the discovery cannot tell
    with transaction.atomic():
        assert coordinator.CAPABILITIES[REQUEUE](app) == "run_not_current"
    assert routine_rows(run).count() == 1
    assert open_items(app, "routine_advance_failed") == 1
    assert not app.events.filter(kind="routine_advance_requeued").exists()
    # the pack the run was frozen under can no longer be loaded: the handler's own `superseded` reading, too
    r.committed.connect("owner", autocommit=True).execute(
        "UPDATE assessments_evidenceitem SET reason_code = '' WHERE application_id = %s",
        [app.pk],
    )
    monkeypatch.setattr(
        packs, "load", lambda *a, **k: (_ for _ in ()).throw(packs.PackRefused("x"))
    )
    with transaction.atomic():
        assert coordinator.CAPABILITIES[REQUEUE](app) == "run_not_current"
    assert (
        routine_rows(run).count() == 1
        and open_items(app, "routine_advance_failed") == 1
    )


def requeued(r, monkeypatch, gate):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    scripted(monkeypatch, DRAFT, PASS)
    coordinate(app)
    retry = routine_rows(run).get(
        idempotency_key=f"routine_advance:{run.public_id}:retry1"
    )
    assert retry.status == "queued"
    return app, run, retry


def test_9kg124_a_stage_change_between_the_requeue_and_the_claim_supersedes_the_row(
    r, runtime_agent, monkeypatch, gate
):
    app, run, retry = requeued(r, monkeypatch, gate)
    before = invocations(run).count()
    set_stage(
        r, app, "awaiting_answers"
    )  # a person (a decision, a hold) moved the case meanwhile
    drain()
    retry.refresh_from_db()
    assert (retry.status, retry.last_error) == ("done", "superseded")
    assert not events(app, "routine_clarification_sent")
    assert invocations(run).count() == before


def test_9kg124_withdrawn_proposals_between_the_requeue_and_the_claim_send_nothing(
    r, runtime_agent, monkeypatch, gate
):
    app, run, retry = requeued(r, monkeypatch, gate)
    before = invocations(run).count()
    Question.objects.filter(application=app).update(status="withdrawn")
    drain()
    retry.refresh_from_db()
    assert (retry.status, retry.last_error) == ("done", "no_proposal_to_send")
    assert not events(app, "routine_clarification_sent")
    assert invocations(run).count() == before


def test_9kg124_a_pause_between_the_requeue_and_the_claim_leaves_the_row_unclaimed(
    r, runtime_agent, monkeypatch, gate
):
    app, run, retry = requeued(r, monkeypatch, gate)
    before = invocations(run).count()
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic pause",
        actor_ref="user:1",
    )
    drain()
    retry.refresh_from_db()
    assert (retry.status, retry.attempts) == ("queued", 0)
    assert not events(app, "routine_clarification_sent")
    assert invocations(run).count() == before


def test_9kg124_the_daily_send_cap_stops_the_requeued_row_as_it_would_the_first(
    r, runtime_agent, monkeypatch, settings, gate
):
    app, run, retry = requeued(r, monkeypatch, gate)
    before = invocations(run).count()
    settings.CATALYST_ROUTINE_DAILY_SENDS = 0  # the day's sends are spent
    drain()
    retry.refresh_from_db()
    assert (retry.status, retry.last_error) == ("done", "daily_send_cap")
    assert events(app, "routine_cap_stop") == [
        {"run": str(run.public_id), "reason": "daily_send_cap"}
    ]
    assert open_items(app, "routine_send_cap_reached") == 1
    assert not events(app, "routine_clarification_sent")
    assert invocations(run).count() == before
    app.refresh_from_db()
    assert app.stage == "awaiting_decision"


def test_9kg124_a_failure_after_the_row_is_queued_leaves_no_row_and_the_run_still_due(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)

    def fails(*args, **kwargs):
        raise RuntimeError("synthetic failure after the row was queued")

    monkeypatch.setattr(coordinator, "resolve_item", fails)
    with pytest.raises(RuntimeError):
        coordinate(app)  # the coordinator's transaction rolls back as one
    assert routine_rows(run).count() == 1
    assert not app.events.filter(kind="routine_advance_requeued").exists()
    assert open_items(app, "routine_advance_failed") == 1
    assert coordinator.routine_requeue_due(app) == str(run.public_id)


def test_9kg124_the_capability_reports_a_condition_that_cleared_and_never_a_repeat(
    r, runtime_agent, monkeypatch, gate
):
    app, run = exhausted(r, monkeypatch, gate)
    owner_approved(gate)
    gate["refuse"] = STALE  # the approval lapsed again before the capability ran
    with transaction.atomic():
        assert coordinator.CAPABILITIES[REQUEUE](app) == "no_longer_due"
    assert routine_rows(run).count() == 1
    # `already_requeued` is unreachable by design: `routine_requeue_due` itself refuses once the retry key exists, in
    # the same transaction and under the same application lock, so `get_or_create` there always creates.


def test_9kg124_a_larger_retry_limit_and_a_bumped_first_row_never_collide_on_attempt_numbers(
    r, runtime_agent, monkeypatch, settings, gate
):
    from django.db.models import F

    settings.CATALYST_ROUTINE_RETRY_LIMIT = 4
    app, run, _ = assessed(r, monkeypatch, ask())
    for _ in range(6):
        drain()
    (first,) = routine_rows(run)
    assert (first.status, first.attempts, first.max_attempts) == ("done", 5, 5)
    before = sorted(invocations(run).values_list("attempt", flat=True))
    assert before == [
        1011,
        1012,
        1021,
        1022,
        1031,
        1032,
        1041,
        1042,
        1051,
        1052,
    ]  # as before this change
    # the pause path (ledger.py) adds one attempt to a final row it interrupted
    PendingAction.objects.filter(pk=first.pk).update(max_attempts=F("max_attempts") + 1)
    owner_approved(gate)
    scripted(monkeypatch, DRAFT, PASS)
    coordinate(app)
    drain()
    after = sorted(invocations(run).values_list("attempt", flat=True))
    assert after[:10] == before and len(after) == 12 and len(set(after)) == 12
    assert after[10:] == [
        1071,
        1072,
    ]  # past every number the first row could have used (1 + 5 attempts)
    assert len(events(app, "routine_clarification_sent")) == 1
