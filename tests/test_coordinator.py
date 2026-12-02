"""039 slice H: Bob's coordinator, the reconciler, the case timeline, the owner digest and the record checks.

Synthetic cases only. The coordinator never calls a model; every act it records carries actor type `agent`.
"""

import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction

from applications.models import ApplicationEvent
from assessments import case_status, coordinator
from config import authority
from correspondence.models import InboundMessage, StaffItem
from correspondence.staff_items import open_item
from tests.test_outbound import p2, verified_application  # noqa: F401  (fixtures and helpers)
from workflow.models import AutomationPause, PendingAction


def set_stage(env, application, stage):
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = %s WHERE id = %s",
        [stage, application.pk],
    )  # test setup
    application.refresh_from_db()
    return application


def quiet(application):
    """No queued, running or held work for the case: what the coordinator sees as a stall."""
    PendingAction.objects.filter(subject_id=application.public_ref).update(
        status="done"
    )
    return application


@pytest.fixture
def case(p2):
    application = quiet(verified_application())
    return p2, application


def test_t1x9_the_classification_table(case, settings):
    env, app = case
    assert (
        coordinator.classify(app).kind == coordinator.NONE
    )  # contact_verified with nothing pending
    set_stage(env, app, "lapsed")
    assert coordinator.classify(app).code == "lapsed_waiting_on_applicant"
    set_stage(env, app, "assessing")
    verdict = coordinator.classify(app)
    assert (verdict.kind, verdict.action) == (
        coordinator.NEXT,
        "requeue_missing_assessment",
    )
    set_stage(env, app, "contact_verified")
    item = open_item("processing_error", "coordinator-probe", application=app)
    assert coordinator.classify(app).kind == coordinator.STAFF
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    open_item("agent_outside_authority", "coordinator-probe", application=app)
    assert coordinator.classify(app).kind == coordinator.TIER3
    PendingAction.objects.create(
        kind="start_evidence_collection",
        subject_type="application",
        subject_id=app.public_ref,
        idempotency_key="coordinator-probe-held",
        status="held",
    )
    StaffItem.objects.filter(application=app).update(status="resolved")
    assert coordinator.classify(app).code == "held_for_activation"
    AutomationPause.objects.create(
        subject_type="application", subject_id=app.public_ref, reason="t", actor_ref="t"
    )
    assert coordinator.classify(app).code == "paused"
    set_stage(env, app, "withdrawn")
    assert coordinator.classify(app).code == "done"


def test_t1x9_dry_run_exits_1_for_an_unowned_case_and_0_once_it_has_an_owner(case):
    env, app = case
    out = StringIO()
    with pytest.raises(CommandError, match=app.reference):
        call_command("catalyst_reconcile", "--dry-run", stdout=out)
    assert (
        "none" in out.getvalue()
        and not PendingAction.objects.filter(kind=coordinator.KIND).exists()
    )
    open_item("processing_error", "coordinator-owner", application=app)
    out = StringIO()
    call_command("catalyst_reconcile", "--dry-run", stdout=out)
    assert "0 with no owner" in out.getvalue()


def test_t1x9_the_coordinator_escalates_an_unowned_case_once_as_the_agent(case):
    env, app = case
    call_command("catalyst_reconcile", stdout=StringIO())
    assert (
        PendingAction.objects.filter(
            kind=coordinator.KIND, subject_id=app.public_ref, status="queued"
        ).count()
        == 1
    )
    call_command(
        "catalyst_reconcile", stdout=StringIO()
    )  # already queued: not queued twice
    assert (
        PendingAction.objects.filter(
            kind=coordinator.KIND, subject_id=app.public_ref
        ).count()
        == 1
    )
    with transaction.atomic():
        coordinator.coordinate(app)
        coordinator.coordinate(app)
    items = StaffItem.objects.filter(
        application=app, reason_code="agent_outside_authority", status="open"
    )
    assert items.count() == 1
    event = ApplicationEvent.objects.filter(
        application=app, kind=coordinator.EVENT
    ).first()
    assert event.actor_type == "agent" and event.actor_ref == "agent:bob:coordinator"
    assert event.data["matrix_version"] == authority.VERSION
    facts = ApplicationEvent.objects.get(
        application=app, kind="needs_staff_attention", actor_type="agent"
    ).data
    assert {
        "facts",
        "policy",
        "attempts",
        "recommendation",
        "decision_required",
    } <= set(facts)
    assert coordinator.classify(app).kind == coordinator.TIER3  # owned now


def test_t1x9_a_pause_stops_the_coordinator(case):
    env, app = case
    AutomationPause.objects.create(
        subject_type="application", subject_id=app.public_ref, reason="t", actor_ref="t"
    )
    with transaction.atomic():
        coordinator.coordinate(app)
    assert not ApplicationEvent.objects.filter(
        application=app, kind=coordinator.EVENT
    ).exists()
    assert not StaffItem.objects.filter(
        application=app, reason_code__startswith="agent_"
    ).exists()


def test_t1x9_an_unpermitted_next_action_is_escalated_not_taken(case, monkeypatch):
    env, app = case
    set_stage(env, app, "assessing")
    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    with transaction.atomic():
        coordinator.coordinate(app)
    event = ApplicationEvent.objects.get(application=app, kind=coordinator.EVENT)
    assert event.data["outcome"] == "not_permitted"
    assert StaffItem.objects.filter(
        application=app, reason_code="agent_operational_blocker"
    ).exists()


def test_t1x9_the_daily_cap_holds_the_coordinator(case, settings):
    from workflow.ledger import run_one

    env, app = case
    settings.CATALYST_COORDINATOR_DAILY_CAP = 1
    ApplicationEvent.objects.create(
        application=app,
        kind=coordinator.EVENT,
        actor_type="agent",
        actor_ref=coordinator.ACTOR,
        data={},
    )
    coordinator.queue(app)
    while run_one():
        pass
    action = PendingAction.objects.get(kind=coordinator.KIND, subject_id=app.public_ref)
    assert (action.status, action.last_error) == ("done", "daily_cap_reached")
    assert (
        ApplicationEvent.objects.filter(application=app, kind=coordinator.EVENT).count()
        == 1
    )


def test_t1x9_the_sweep_is_scheduled_once(p2):
    assert coordinator.schedule_sweep() is True
    assert coordinator.schedule_sweep() is False


def test_t1x9_the_timeline_is_time_ordered_and_carries_no_personal_data(case):
    env, app = case
    rows = case_status.timeline(app)
    assert rows and [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    assert {"event", "outbound"} <= {r["source"] for r in rows}
    text = json.dumps(rows)
    for value in (app.email, app.display_name, app.email_key):
        assert value not in text
    out = StringIO()
    call_command("catalyst_case_status", app.reference, "--timeline", stdout=out)
    assert app.reference in out.getvalue() and app.email not in out.getvalue()
    with pytest.raises(CommandError):
        call_command("catalyst_case_status", "CAT-0000-0000", stdout=StringIO())


def test_t1x9_the_digest_lists_counts_and_tier3_items_only(case):
    env, app = case
    open_item("agent_outside_authority", "digest-probe", application=app)
    out = StringIO()
    call_command("catalyst_owner_digest", stdout=out)
    text = out.getvalue()
    assert (
        "open case(s)" in text
        and "Needs you (Tier 3): 1" in text
        and app.reference in text
    )
    assert app.email not in text and app.display_name not in text


def test_t1x9_a_processed_reply_with_no_recorded_outcome_is_a_record_gap(case):
    env, app = case
    InboundMessage.objects.create(
        application=app,
        mailbox_ref="applicants",
        derived_text="A reply.",
        derived_text_sha256="1" * 64,
        classification="human",
        trust_decision="trusted",
        status="processed",
        from_matches_verified_address=True,
    )
    assert coordinator.completeness()["reply_without_outcome"] == [app.reference]


def test_t1x9_the_conversation_side_stage_waits_are_counted_without_paging(case):
    from config.system_health import aged_waits_health

    env, app = case
    set_stage(env, app, "awaiting_answers")
    report = aged_waits_health()
    assert {"awaiting_answers", "contact_verified", "submitted", "lapsed"} <= set(
        report
    )
    assert (
        report["awaiting_answers"]["waiting"] >= 1
        and report["awaiting_answers"]["pages"] is False
    )
