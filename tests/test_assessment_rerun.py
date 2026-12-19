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

from assessments import coordinator, runs
from assessments.models import AssessmentRun
from correspondence.models import StaffItem
from correspondence.staff_items import open_item
from tests.test_assessment import (  # noqa: F401  (fixtures and helpers)
    a,
    again,
    assessed,
    open_items,
    scripted,
    valid,
)
from tests.test_coordinator import run_coordinator
from tests.test_evidence import collect, ev, url  # noqa: F401
from tests.test_inbound import tls  # noqa: F401
from tests.test_outbound import p2, run_worker  # noqa: F401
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
