"""039 slice H: Bob's coordinator, the reconciler, the case timeline, the owner digest and the record checks.

Synthetic cases only. The coordinator never calls a model; every act it records carries actor type `agent`.
"""

import json
import uuid
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction

from applications.models import Application, ApplicationEvent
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


def run_coordinator(application):
    from workflow import ledger

    coordinator.queue(application)
    handler = coordinator.CoordinateCase()
    claim = ledger.claim_next({coordinator.KIND: handler})
    if claim:
        handler.run(claim)


@pytest.fixture
def case(runtime_agent, p2):
    application = quiet(verified_application())
    return p2, application


def test_t1x9_the_classification_table(case, settings):
    env, app = case
    assert (
        coordinator.classify(app).kind == coordinator.NONE
    )  # contact_verified with nothing pending
    set_stage(env, app, "lapsed")
    assert (
        coordinator.classify(app).code == "lapse_origin_unknown"
    )  # this fixture has no lapse event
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
        run_coordinator(app)
        run_coordinator(app)
    items = StaffItem.objects.filter(
        application=app, reason_code="agent_operational_blocker", status="open"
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
    assert (
        coordinator.classify(app).kind == coordinator.TECHNICAL
    )  # owned by technical recovery


def test_t1x9_a_pause_stops_the_coordinator(case):
    env, app = case
    AutomationPause.objects.create(
        subject_type="application", subject_id=app.public_ref, reason="t", actor_ref="t"
    )
    with transaction.atomic():
        run_coordinator(app)
    assert not ApplicationEvent.objects.filter(
        application=app, kind=coordinator.EVENT
    ).exists()
    assert not StaffItem.objects.filter(
        application=app, reason_code__startswith="agent_"
    ).exists()


def test_t1x9_an_unpermitted_next_action_is_escalated_not_taken(case, monkeypatch):
    env, app = case
    set_stage(env, app, "assessing")
    monkeypatch.setattr(authority, "permitted", lambda name: name == "reconcile_case")
    with transaction.atomic():
        run_coordinator(app)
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


def test_t1x9_a_persistently_refused_action_escalates_once_and_stops_requeuing(
    case, monkeypatch
):
    env, app = case
    set_stage(env, app, "assessing")
    monkeypatch.setitem(
        coordinator.CAPABILITIES,
        "requeue_missing_assessment",
        lambda application: "snapshot_already_assessed",
    )
    with transaction.atomic():
        run_coordinator(app)
    assert (
        StaffItem.objects.filter(
            application=app, reason_code="agent_operational_blocker", status="open"
        ).count()
        == 1
    )
    facts = ApplicationEvent.objects.get(
        application=app, kind="needs_staff_attention", actor_type="agent"
    ).data
    assert facts["facts"]["refusal"] == "snapshot_already_assessed"
    assert coordinator.classify(app).kind == coordinator.TECHNICAL
    rows = coordinator.reconcile(dry_run=False)
    assert not [r for r in rows if r["reference"] == app.reference and r["queued"]]
    with transaction.atomic():
        run_coordinator(app)
    assert (
        ApplicationEvent.objects.filter(application=app, kind=coordinator.EVENT).count()
        == 1
    )
    assert (
        StaffItem.objects.filter(
            application=app, reason_code__startswith="agent_"
        ).count()
        == 1
    )


def test_t1x9_one_attempt_per_verdict_per_day(case, monkeypatch):
    env, app = case
    set_stage(env, app, "assessing")
    calls = []
    monkeypatch.setitem(
        coordinator.CAPABILITIES,
        "requeue_missing_assessment",
        lambda application: calls.append(1) or "queued",
    )
    with transaction.atomic():
        run_coordinator(app)
        run_coordinator(
            app
        )  # the case still reads as assessment_missing: not tried twice today
    assert len(calls) == 1
    assert (
        ApplicationEvent.objects.filter(application=app, kind=coordinator.EVENT).count()
        == 1
    )


def test_t1x9_a_native_case_awaiting_a_decision_is_waiting_not_unowned(case):
    env, app = case
    set_stage(env, app, "awaiting_decision")
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind) == (
        "awaiting_qualification_decision",
        coordinator.WAITING,
    )
    out = StringIO()
    call_command("catalyst_reconcile", "--dry-run", stdout=out)
    assert "0 with no owner" in out.getvalue()
    text = StringIO()
    call_command("catalyst_owner_digest", stdout=text)
    assert (
        "Awaiting your qualification decision: 1" in text.getvalue()
        and app.reference in text.getvalue()
    )


def test_t1x9_dry_run_and_schedule_are_mutually_exclusive(p2):
    with pytest.raises(CommandError):
        call_command(
            "catalyst_reconcile",
            "--dry-run",
            "--schedule",
            stdout=StringIO(),
            stderr=StringIO(),
        )
    assert not PendingAction.objects.filter(kind=coordinator.SWEEP).exists()


def test_t1x9_one_failing_case_never_aborts_the_sweep(case, monkeypatch):
    env, app = case
    other = quiet(verified_application("grace@example.test"))
    open_item("processing_error", "sweep-other", application=other)
    real = coordinator.classify

    def flaky(application, **kwargs):
        if application.pk == app.pk:
            raise RuntimeError("synthetic")
        return real(application, **kwargs)

    monkeypatch.setattr(coordinator, "classify", flaky)
    rows = {r["reference"]: r for r in coordinator.reconcile(dry_run=True)}
    assert rows[app.reference]["kind"] == coordinator.CHECK_FAILED
    assert rows[other.reference]["kind"] == coordinator.STAFF
    with pytest.raises(CommandError, match=app.reference):
        call_command("catalyst_reconcile", "--dry-run", stdout=StringIO())


def test_t1x9_an_unverified_case_with_a_live_link_waits_on_the_applicant_in_any_stage(
    case,
):
    """A case past intake (an imported one, for example) whose contact is not verified, with a live link, is waiting on
    the applicant, never a next action for the agent (a legacy review cannot be prepared before verification)."""
    from applications.services import reissue_challenge

    env, app = case
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET contact_verified_at = NULL WHERE id = %s",
        [app.pk],
    )  # test setup
    set_stage(env, app, "awaiting_decision")
    with transaction.atomic():
        reissue_challenge(app)
    from tests.test_outbound import run_worker

    run_worker()  # record actual acceptance of the newly issued link
    quiet(app)
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind) == (
        "waiting_on_applicant_verification",
        coordinator.WAITING,
    )
    # An open staff item is never hidden behind the applicant wait (PR #230 review).
    open_item("processing_error", "coordinator-probe-wait", application=app)
    assert coordinator.classify(app).kind == coordinator.STAFF


def test_two_workers_share_one_remaining_coordination_slot(case, settings):
    import threading
    from workflow import ledger

    env, first = case
    second = quiet(verified_application("second-coordination@example.test"))
    settings.CATALYST_COORDINATOR_DAILY_CAP = 1
    handler = coordinator.CoordinateCase()
    for application in (first, second):
        coordinator.queue(application)
    claims = [ledger.claim_next({coordinator.KIND: handler}) for _ in range(2)]
    barrier = threading.Barrier(2)

    def run(claim):
        barrier.wait(10)
        handler.run(claim)

    threads = [env.committed.thread(run, claim) for claim in claims]
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    assert ApplicationEvent.objects.filter(kind=coordinator.EVENT).count() == 1
    assert (
        PendingAction.objects.filter(
            kind=coordinator.KIND, status="done", last_error="daily_cap_reached"
        ).count()
        == 1
    )


def test_case_explanation_keeps_simultaneous_holds_work_and_internal_followup(case):
    env, app = case
    set_stage(env, app, "assessing")
    open_item("identity_conflict", "contested", application=app)
    open_item("filed_copy_failed", "filing", application=app)
    PendingAction.objects.create(
        kind="send_receipt",
        subject_type="application",
        subject_id=app.public_ref,
        idempotency_key="concurrent-receipt",
    )
    before = (app.events.count(), PendingAction.objects.count())
    summary = case_status.summary(app)
    assert summary["classification"] == "identity_conflict"
    facts = {x["code"]: x for x in summary["obligations"]}
    assert facts["work_queued"]["reasons"] == ["send_receipt"]
    assert facts["internal_followup"]["scope"] == "internal_only"
    assert facts["assessment_missing"]["owner"] == "System"
    out = StringIO()
    call_command("catalyst_case_status", app.reference, stdout=out)
    assert "send_receipt" in out.getvalue() and "filed_copy_failed" in out.getvalue()
    assert before == (app.events.count(), PendingAction.objects.count())


def test_concurrent_reconciliation_queues_only_one_case_and_one_sweep(case):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import connections

    _, app = case
    start = Barrier(2)

    def submit():
        try:
            start.wait(timeout=10)
            return coordinator.queue(app), coordinator.schedule_sweep()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    assert (
        sum(first for first, _ in results) == sum(second for _, second in results) == 1
    )
    assert (
        PendingAction.objects.filter(
            kind=coordinator.KIND, subject_id=app.public_ref, status="queued"
        ).count()
        == 1
    )
    assert (
        PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").count()
        == 1
    )


def test_same_reason_keeps_human_and_technical_ownership(case):
    _, app = case
    open_item(
        "agent_outside_authority", f"coordinator:{app.public_ref}", application=app
    )
    open_item("agent_outside_authority", "inbound:synthetic", application=app)
    conditions = case_status.summary(app)["obligations"]
    assert conditions[0]["kind"] == coordinator.TIER3
    assert any(row["kind"] == coordinator.TECHNICAL for row in conditions)


def test_unusable_challenge_send_is_owned_by_recovery(case):
    from applications import staff
    from applications.services import reissue_challenge

    env, app = case
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET contact_verified_at = NULL WHERE id = %s",
        [app.pk],
    )
    set_stage(env, app, "submitted")
    with transaction.atomic():
        reissue_challenge(app)
    send = staff.verification_send(staff.active_challenge(app))
    PendingAction.objects.filter(pk=send.pk).update(status="failed")
    outcomes = case_status.summary(app)["obligations"]
    assert outcomes[0]["code"] == "verification_send_needs_recovery"
    assert "waiting_on_applicant_verification" not in {row["code"] for row in outcomes}
    PendingAction.objects.filter(pk=send.pk).update(status="done")
    assert not send.outbound_messages.exists()
    assert coordinator.classify(app).code == "verification_send_needs_recovery"
    assert staff._verification_step(app, False).attention
    assert Application.objects.filter(staff.attention_q(), pk=app.pk).exists()
    open_item("sender_mismatch", "unrelated-held-reply", application=app)
    simultaneous = case_status.summary(app)["obligations"]
    assert simultaneous[0]["code"] == "sender_mismatch"
    assert "verification_send_needs_recovery" in {row["code"] for row in simultaneous}


@pytest.mark.parametrize(
    "new_member", [False, True], ids=["history_arrives", "prior_membership"]
)
def test_coordinator_rechecks_same_action_when_history_arrives(
    p2,
    runtime_agent,
    settings,
    monkeypatch,
    tmp_path,
    reconciled_synthetic_sources,
    new_member,
):
    from django.utils import timezone
    from tests.test_claims_and_unmatched import _run_start, _strip_claims
    from tests.support import on_file
    from workflow import ledger, onboarding_guard

    with monkeypatch.context() as legacy:
        legacy.setattr(authority, "LIVE", authority.LIVE - {"J"})
        app = verified_application()
        _strip_claims(p2, app)
        _run_start(app)
    assert coordinator.classify(app).action == "proceed_without_claims"
    original = PendingAction.objects.get(
        kind="start_evidence_collection", subject_id=app.public_ref
    )
    recovery = PendingAction.objects.filter(
        idempotency_key=f"claims_missing_recovery:{original.pk}"
    )
    settings.CATALYST_ENV = "production"
    assert coordinator.queue(app)
    action = PendingAction.objects.get(kind=coordinator.KIND, subject_id=app.public_ref)
    registry = {action.kind: coordinator.CoordinateCase()}
    empty = tmp_path / "awaiting-coordinator-evidence"
    empty.mkdir(mode=0o700)
    with monkeypatch.context() as absent:
        absent.setattr(onboarding_guard, "DIRECTORY", empty)
        assert ledger.run_one(registry)
        action.refresh_from_db()
        assert (action.status, action.last_error, action.attempts) == (
            "queued",
            onboarding_guard.HISTORY,
            0,
        )
        assert action.due_at > timezone.now()
        assert not recovery.exists()
        assert coordinator.classify(app).code == onboarding_guard.HISTORY
        assert not coordinator.queue(app)
        assert not ledger.run_one(registry)

    if new_member:
        on_file(app.email_key, "--user-agreement", "Synthetic prior membership")
    PendingAction.objects.filter(pk=action.pk).update(due_at=timezone.now())
    assert ledger.run_one(registry)
    action.refresh_from_db()
    assert action.attempts == 1
    if new_member:
        assert (action.status, action.last_error) == (
            "held",
            "onboarding_existing_member",
        )
        assert not recovery.exists()
        assert not coordinator.queue(app)
        for dry in (True, False):
            row = next(
                row
                for row in coordinator.reconcile(dry_run=dry)
                if row["reference"] == app.reference
            )
            assert (row["code"], row["kind"], row["queued"]) == (
                action.last_error,
                coordinator.TECHNICAL,
                False,
            )
    else:
        assert (action.status, action.last_error) == ("done", "")
        assert recovery.get().status == "queued"
        assert not StaffItem.objects.filter(
            application=app, reason_code="claims_missing", status="open"
        ).exists()
    assert (
        PendingAction.objects.filter(
            kind=coordinator.KIND, subject_id=app.public_ref
        ).count()
        == 1
    )


def test_bbl2_the_digest_repeats_every_still_active_health_anomaly_daily(
    case, monkeypatch
):
    from config import system_health

    env, app = case
    monkeypatch.setattr(
        system_health,
        "report",
        lambda: {
            "aged_waits": {
                "anomalies": ["replies_awaiting_processing"],
                "replies_awaiting_processing": {"oldest_seconds": 3 * 86400},
            },
            "journal": {"anomalies": ["effect_journal_never_shipped"]},
            "worker": {"anomalies": []},
        },
    )
    text = StringIO()
    call_command("catalyst_owner_digest", stdout=text)
    out = text.getvalue()
    assert "Health still active: 2" in out
    assert "aged_waits.replies_awaiting_processing  oldest 72 h" in out
    assert "journal.effect_journal_never_shipped  (needs an owning bead" in out
    assert app.email not in out


def test_bbl2_a_failing_health_check_is_reported_and_the_digest_still_goes_out(
    case, monkeypatch
):
    from config import system_health

    def broken():
        raise RuntimeError("synthetic")

    monkeypatch.setattr(system_health, "report", broken)
    text = StringIO()
    call_command("catalyst_owner_digest", stdout=text)
    out = text.getvalue()
    assert "open case(s)" in out and "Health check failed (defect): RuntimeError" in out


def test_bbl2_duplicate_missing_and_empty_health_parts_never_drop_the_digest(
    case, monkeypatch
):
    from config import system_health

    monkeypatch.setattr(
        system_health,
        "report",
        lambda: {
            "journal": {
                "anomalies": ["effect_journal_stale", "effect_journal_stale"],
                "ship_lag_seconds": 7200,
            },
            "odd": {},
            "worker": {"anomalies": []},
        },
    )
    text = StringIO()
    call_command("catalyst_owner_digest", stdout=text)
    out = text.getvalue()
    assert (
        "Health still active: 1" in out
        and "journal.effect_journal_stale  oldest 2 h" in out
    )
    monkeypatch.setattr(system_health, "report", lambda: {"worker": {"anomalies": []}})
    text = StringIO()
    call_command("catalyst_owner_digest", stdout=text)
    assert "Health still active: 0" in text.getvalue()


def test_bbl2_the_real_health_report_runs_inside_the_read_only_digest(case):
    text = StringIO()
    call_command("catalyst_owner_digest", stdout=text)
    out = text.getvalue()
    assert "open case(s)" in out and "Health still active:" in out
    assert "Health check failed" not in out


# --- bbl.18.5: a reply nothing owns is handed to a person, and queued work for the case never counts as its owner -------


def unowned_reply(app, **overrides):
    """A trusted human message awaiting processing, with no item, no question link and no work of its own."""
    fields = dict(
        application=app,
        mailbox_ref="applicants",
        derived_text="A question about the agreement.",
        derived_text_sha256="1" * 64,
        classification="human",
        trust_decision="trusted",
        status="awaiting_processing",
        from_matches_verified_address=True,
    )
    fields.update(overrides)
    return InboundMessage.objects.create(**fields)


def queued_reminder(app):
    """The signing reminder: queued for the case, pinning the agreement and never the reply."""
    return PendingAction.objects.create(
        kind="remind_signing",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="00000000-0000-0000-0000-00000000bb18:1",
        idempotency_key="remind_signing:00000000-0000-0000-0000-00000000bb18:1",
    )


def test_bbl18_5_coordinator_queued_reminder_does_not_own_orphan_reply(case):
    env, app = case
    message = unowned_reply(app)
    reminder = queued_reminder(app)
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind, verdict.action) == (
        "reply_unowned",
        coordinator.NEXT,
        "reown_reply",
    )
    # the source-evidence observers classify without the record-only action: their receipts are for discovered effects
    assert coordinator.classify(app, record_only=False).code == "work_queued"
    # every real owner of the reply still owns it, and a message nobody should answer is not an orphan
    item = open_item(
        "reply_needs_review", f"inbound:{message.public_id}", application=app
    )
    assert coordinator.classify(app).kind != coordinator.NEXT
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    work = PendingAction.objects.create(
        kind="process_reply",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(message.public_id),
        idempotency_key=f"process_reply:{message.public_id}",
    )
    assert coordinator.classify(app).code == "work_queued"
    PendingAction.objects.filter(pk=work.pk).update(status="done")
    assert coordinator.classify(app).code == "reply_unowned"
    InboundMessage.objects.filter(pk=message.pk).update(classification="automatic")
    assert (
        coordinator.classify(app).code == "work_queued"
    )  # the reminder alone, as before
    InboundMessage.objects.filter(pk=message.pk).update(
        classification="human", trust_decision="unverified"
    )
    assert (
        coordinator.classify(app).code == "work_queued"
    )  # an untrusted one has its own protective path
    assert PendingAction.objects.filter(pk=reminder.pk, status="queued").exists()


def test_bbl18_5_reown_reply_opens_one_item_then_escalates(case, monkeypatch):
    env, app = case
    message = unowned_reply(app)
    queued_reminder(app)
    sent_before = app.outbound_messages.count()

    def other_work():  # everything queued for the case but the coordinator's own rows
        return (
            PendingAction.objects.filter(subject_id=app.public_ref)
            .exclude(kind=coordinator.KIND)
            .count()
        )

    work_before = other_work()
    with transaction.atomic():
        run_coordinator(app)
    key = f"inbound:{message.public_id}"
    assert (
        StaffItem.objects.filter(
            application=app,
            reason_code="reply_needs_review",
            dedupe_key=key,
            status="open",
        ).count()
        == 1
    )
    [reopened] = ApplicationEvent.objects.filter(
        application=app, kind="reply_review_reopened"
    )
    assert reopened.data == {"message": str(message.public_id)}
    assert (reopened.actor_type, reopened.actor_ref) == (
        "agent",
        "agent:bob:coordinator",
    )
    PendingAction.objects.filter(kind="remind_signing").update(status="done")
    assert (
        coordinator.classify(app).kind == coordinator.STAFF
    )  # owned by the review item
    # sends nothing and calls no model: no new outbound row, no new work beyond the coordinator's own
    assert app.outbound_messages.count() == sent_before
    assert work_before == other_work()
    # staff resolve it without a response on record: the reply stays waiting and is unowned again
    from correspondence.staff_items import resolve_item

    resolve_item(
        StaffItem.objects.get(dedupe_key=key),
        code="answered",
        actor_ref="synthetic-staff",
    )
    assert InboundMessage.objects.get(pk=message.pk).status == "awaiting_processing"
    assert coordinator.classify(app).code == "reply_unowned"
    monkeypatch.setattr(coordinator, "attempted_today", lambda *args: False)
    with transaction.atomic():
        run_coordinator(app)
    # the second finding does not open another review item: it escalates once, through the existing path
    assert (
        StaffItem.objects.filter(
            application=app, reason_code="reply_needs_review", status="open"
        ).count()
        == 0
    )
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="reply_review_reopened"
        ).count()
        == 1
    )
    assert (
        StaffItem.objects.filter(
            application=app, reason_code="agent_operational_blocker", status="open"
        ).count()
        == 1
    )
    assert coordinator.classify(app).kind == coordinator.TECHNICAL  # owned: no loop


def test_bbl18_5_health_reports_unowned_reply(case):
    from datetime import timedelta

    from django.utils import timezone

    from correspondence.health import reply_health

    env, app = case
    old = timezone.now() - timedelta(hours=25)
    unowned_reply(
        app, received_at=timezone.now() - timedelta(hours=1)
    )  # too young to report
    assert reply_health()["unowned_human_replies"] == 0
    assert "unowned_human_reply" not in reply_health()["anomalies"]
    aged = unowned_reply(app, received_at=old)
    report = reply_health()
    assert (
        report["unowned_human_replies"] == 1
        and report["oldest_unowned_human_reply_seconds"] >= 25 * 3600 - 5
    )
    assert "unowned_human_reply" in report["anomalies"]
    assert app.reference not in json.dumps(report) and str(
        aged.public_id
    ) not in json.dumps(report)
    open_item(
        "reply_needs_review", f"inbound:{aged.public_id}", application=app
    )  # a person owns it now
    assert reply_health()["unowned_human_replies"] == 0
    StaffItem.objects.filter(application=app).update(status="resolved")
    assert reply_health()["unowned_human_replies"] == 1
    set_stage(env, app, "withdrawn")  # a case that ended is not reported
    assert reply_health()["unowned_human_replies"] == 0


def test_bbl18_5_health_reports_mail_held_for_a_person_longer_than_72_hours(case):
    from datetime import timedelta

    from django.utils import timezone

    from correspondence.health import reply_health

    env, app = case

    def held_row(key, reason, hours):
        row = PendingAction.objects.create(
            kind="remind_signing",
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=f"00000000-0000-0000-0000-00000000bb21:{key}",
            idempotency_key=f"remind_signing:00000000-0000-0000-0000-00000000bb21:{key}",
        )
        PendingAction.objects.filter(pk=row.pk).update(
            status="queued", last_error=reason
        )
        ApplicationEvent.objects.create(
            application=app,
            kind="automated_mail_held_for_person",
            actor_type="system",
            actor_ref=f"pending_action:{row.pk}",
            occurred_at=timezone.now() - timedelta(hours=hours),
            data={
                "action": "remind_signing",
                "pending_action": row.pk,
                "reason": reason,
                "cause": f"item:{key}",
                "began": True,
            },
        )
        return row

    held_row("1", "human_reply_pending", 10)  # a hold of ten hours is the expected wait
    report = reply_health()
    assert report["mail_held_for_person_over_72h"] == 0
    assert "mail_held_for_person" not in report["anomalies"]
    held_row("2", "reserved_item_open", 80)
    report = reply_health()
    assert report["mail_held_for_person_over_72h"] == 1
    assert report["oldest_mail_held_for_person_seconds"] >= 80 * 3600 - 5
    assert "mail_held_for_person" in report["anomalies"]
    assert app.reference not in json.dumps(report)


def test_bbl18_5_the_explanation_names_staff_as_the_owner_of_an_unowned_reply(case):
    from config.onboarding_outcomes import case_explanation

    env, app = case
    unowned_reply(app)
    [row] = [r for r in case_explanation(app) if r["code"] == "reply_unowned"]
    assert row["owner"] == "Staff"


def _hold_event(app, row, hours_ago, cause, began):
    from datetime import timedelta

    from django.utils import timezone

    ApplicationEvent.objects.create(
        application=app,
        kind="automated_mail_held_for_person",
        actor_type="system",
        actor_ref=f"pending_action:{row.pk}",
        occurred_at=timezone.now() - timedelta(hours=hours_ago),
        data={
            "action": "remind_signing",
            "pending_action": row.pk,
            "reason": "reserved_item_open",
            "cause": cause,
            "began": began,
        },
    )


def _queued_hold_row(app, key):
    row = PendingAction.objects.create(
        kind="remind_signing",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=f"00000000-0000-0000-0000-00000000bb22:{key}",
        idempotency_key=f"remind_signing:00000000-0000-0000-0000-00000000bb22:{key}",
    )
    PendingAction.objects.filter(pk=row.pk).update(
        status="queued", last_error="reserved_item_open"
    )
    return row


def test_bbl18_5_a_hold_that_changes_cause_keeps_its_first_start(case):
    from correspondence.health import reply_health

    env, app = case
    row = _queued_hold_row(app, "a")
    _hold_event(
        app, row, 80, "inbound:first", began=True
    )  # a reply held it 80 hours ago ...
    _hold_event(
        app, row, 5, "item:second", began=False
    )  # ... and an item took over five hours ago
    report = reply_health()
    assert report["mail_held_for_person_over_72h"] == 1
    assert report["oldest_mail_held_for_person_seconds"] >= 80 * 3600 - 5
    assert "mail_held_for_person" in report["anomalies"]


def test_bbl18_5_a_hold_that_ended_and_began_again_is_measured_from_the_new_start(case):
    from correspondence.health import reply_health

    env, app = case
    row = _queued_hold_row(app, "b")
    _hold_event(
        app, row, 100, "item:old", began=True
    )  # a hold 100 hours ago, then the row was not held ...
    _hold_event(
        app, row, 5, "item:old", began=True
    )  # ... and a new hold began five hours ago
    report = reply_health()
    assert report["mail_held_for_person_over_72h"] == 0
    assert "mail_held_for_person" not in report["anomalies"]


# --- bbl.9: an expired link is an applicant wait, and the coordinator closes its own hand-off -------------------------


def _unverified_case():
    """A submitted, unverified native case whose first verification message was sent."""
    from tests.test_hold_and_resend import submit
    from tests.test_outbound import run_worker

    app = submit()
    run_worker()
    return quiet(app)


def _supersede_links(env, app):
    """Test setup, as the owner: the case holds no active verification link at all (the one way a submitted case is
    unowned: nothing waits and nothing is queued)."""
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_contactchallenge SET superseded_at = now() WHERE application_id = %s",
        [app.pk],
    )


def _reissue(app):
    from applications.services import reissue_challenge

    with transaction.atomic():
        Application.objects.select_for_update().get(pk=app.pk)
        return reissue_challenge(app)


def _own_items(app, *reasons):
    return StaffItem.objects.filter(
        application=app, reason_code__in=reasons or coordinator.OWN_REASONS
    )


def _resolve_own():
    with transaction.atomic():
        return dict(coordinator.resolve_own_items())


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_an_expired_link_within_the_resend_limit_is_an_applicant_wait_not_an_unowned_case(
    p2, settings
):
    from tests.test_hold_and_resend import challenges, expire, sweep

    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 2
    app = _unverified_case()
    expire(
        p2, challenges(app)[-1]
    )  # expired; the next sweep re-sends, a resend being left
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind) == ("verification_expired", coordinator.WAITING)
    row = next(
        r
        for r in coordinator.reconcile(dry_run=False)
        if r["reference"] == app.reference
    )
    assert not row["queued"] and row["kind"] == coordinator.WAITING
    assert not PendingAction.objects.filter(
        kind=coordinator.KIND, subject_id=app.public_ref
    ).exists()
    assert not _own_items(app).exists()
    sweep()  # Bob re-sends: still an applicant wait, now on the new link
    assert app.events.filter(kind="verification_resent").count() == 1
    assert coordinator.classify(app).kind == coordinator.WAITING
    assert not _own_items(app).exists()
    assert not app.events.filter(
        kind=coordinator.EVENT, data__classification="unowned_submitted"
    ).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_past_the_resend_limit_a_person_still_owns_the_expired_link(p2, settings):
    from tests.test_hold_and_resend import challenges, expire, expired_items, sweep

    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 0
    app = _unverified_case()
    expire(p2, challenges(app)[-1])
    sweep()  # no resend is left: the staff item, as before
    assert expired_items().filter(application=app).count() == 1
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind) == ("verification_expired", coordinator.STAFF)
    assert _resolve_own() == {}  # nothing of the coordinator's to close
    assert expired_items().filter(application=app, status="open").count() == 1
    assert not _own_items(app).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_the_coordinator_closes_its_own_hand_off_once_the_case_is_owned_again(p2):
    from tests.test_outbound import run_worker

    app = _unverified_case()
    _supersede_links(p2, app)  # no link, nothing queued: genuinely unowned
    assert coordinator.classify(app).code == "unowned_submitted"
    with transaction.atomic():
        run_coordinator(app)
    (item,) = _own_items(app, "agent_operational_blocker")
    assert item.status == "open" and item.dedupe_key == f"coordinator:{app.public_ref}"
    assert (
        coordinator.classify(app).kind == coordinator.TECHNICAL
    )  # owned only by its own item
    for _ in range(2):  # still unowned underneath: the hand-off stays, pass after pass
        assert _resolve_own() == {"still_unowned": 1}
    item.refresh_from_db()
    assert item.status == "open"

    _reissue(app)  # a link is issued (queued), then sent
    run_worker()
    assert (
        coordinator.classify(app, ignore_items=[item.pk]).code
        == "waiting_on_applicant_verification"
    )
    assert _resolve_own() == {"resolved:waiting_on_applicant_verification": 1}
    item.refresh_from_db()
    assert item.status == "resolved"
    resolution = item.resolution
    assert (resolution.resolved_by, resolution.resolution_code) == (
        coordinator.ACTOR,
        coordinator.OWNED_AGAIN,
    )
    assert resolution.note
    assert resolution.effects["now"] == "waiting_on_applicant_verification"
    assert (
        resolution.effects["was"] == "unowned_submitted"
    )  # the recorded classification
    resolved = app.events.get(
        kind="staff_item_resolved", data__item=str(item.public_id)
    )
    assert (resolved.actor_type, resolved.actor_ref) == ("agent", coordinator.ACTOR)
    assert _resolve_own() == {}  # a second pass is a no-op
    assert (
        app.events.filter(
            kind="staff_item_resolved", data__item=str(item.public_id)
        ).count()
        == 1
    )


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_an_item_the_first_release_opened_under_the_old_reason_is_closed_the_same_way(
    p2,
):
    from correspondence.staff_items import event

    app = _unverified_case()  # an applicant wait
    item = open_item(
        "agent_outside_authority", f"coordinator:{app.public_ref}", application=app
    )
    event(  # the shape the first release wrote: no `item` key
        app,
        "needs_staff_attention",
        {
            "reason": "agent_outside_authority",
            "facts": {"stage": "submitted", "classification": "unowned_submitted"},
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=coordinator.ACTOR,
    )
    assert _resolve_own() == {"resolved:waiting_on_applicant_verification": 1}
    item.refresh_from_db()
    assert item.status == "resolved"
    assert item.resolution.resolved_by == coordinator.ACTOR


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_an_earlier_items_legacy_event_is_not_attributed_to_a_later_item_without_one(
    p2,
):
    from correspondence.staff_items import event

    app = _unverified_case()  # an applicant wait
    key = f"coordinator:{app.public_ref}"
    earlier = open_item("agent_outside_authority", key, application=app)
    event(  # an event of the first release (no `item` key) for the earlier item
        app,
        "needs_staff_attention",
        {
            "reason": "agent_outside_authority",
            "facts": {"stage": "submitted", "classification": "unowned_submitted"},
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=coordinator.ACTOR,
    )
    StaffItem.objects.filter(pk=earlier.pk).update(status="resolved")
    later = open_item("agent_outside_authority", key, application=app)  # no event
    assert later.pk != earlier.pk
    assert _resolve_own() == {"other_classification": 1}
    later.refresh_from_db()
    assert later.status == "open"
    # the other reason never takes the keyless fallback: only the first release's reason had no `item` key
    StaffItem.objects.filter(pk=later.pk).update(status="resolved")
    current = open_item("agent_operational_blocker", key, application=app)
    event(
        app,
        "needs_staff_attention",
        {
            "reason": "agent_operational_blocker",
            "facts": {"stage": "submitted", "classification": "unowned_submitted"},
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=coordinator.ACTOR,
    )
    assert _resolve_own() == {"other_classification": 1}
    current.refresh_from_db()
    assert current.status == "open"


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_a_case_unowned_again_after_the_resolution_gets_a_fresh_keyed_item(p2):
    from tests.test_outbound import run_worker

    app = _unverified_case()
    _supersede_links(p2, app)
    with transaction.atomic():
        run_coordinator(app)
    (first,) = _own_items(app, "agent_operational_blocker")
    _reissue(app)
    run_worker()
    assert _resolve_own() == {"resolved:waiting_on_applicant_verification": 1}
    first.refresh_from_db()
    assert first.status == "resolved"

    _supersede_links(p2, app)  # no link again, nothing queued
    quiet(app)
    assert coordinator.classify(app).code == "unowned_submitted"
    with transaction.atomic():
        run_coordinator(app)
    fresh = _own_items(app, "agent_operational_blocker").get(status="open")
    assert fresh.pk != first.pk and fresh.public_id != first.public_id
    keyed = app.events.filter(
        kind="needs_staff_attention", data__item=str(fresh.public_id)
    ).get()
    assert keyed.data["facts"]["classification"] == "unowned_submitted"
    assert _resolve_own() == {"still_unowned": 1}  # read from its own event
    first.refresh_from_db()
    assert first.status == "resolved"


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_only_the_coordinators_unowned_submitted_item_is_ever_resolved(p2):
    from correspondence.models import StaffItemResolution

    app = (
        _unverified_case()
    )  # an applicant wait, so only the item's own rule can keep an item open
    human = open_item("processing_error", "bbl9-human", application=app)
    other_key = open_item(
        "agent_outside_authority", "inbound:bbl9-synthetic", application=app
    )
    no_event = open_item(
        "agent_outside_authority", f"coordinator:{app.public_ref}", application=app
    )
    assert _resolve_own() == {"other_classification": 1}  # no record of what it was for
    StaffItem.objects.filter(pk=no_event.pk).update(status="resolved")
    other_class = coordinator.escalate(
        app,
        coordinator.Verdict("assessment_missing", coordinator.NEXT),
        tried=[{"action": "requeue_missing_assessment", "outcome": "refused"}],
        recommendation="Check the assessment.",
    )
    assert _resolve_own() == {"other_classification": 1}
    for kept in (human, other_key, other_class):
        kept.refresh_from_db()
        assert kept.status == "open", kept.reason_code
    assert not StaffItemResolution.objects.filter(item__application=app).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_a_pause_keeps_the_hand_off_and_the_delegation_gates_the_step(
    p2, monkeypatch
):
    app = _unverified_case()
    _supersede_links(p2, app)
    with transaction.atomic():
        run_coordinator(app)
    (item,) = _own_items(app)
    _reissue(app)  # owned again underneath ...
    with monkeypatch.context() as undelegated:
        undelegated.setattr(coordinator.principals, "delegated", lambda action: False)
        assert _resolve_own() == {"denied": 1}
    AutomationPause.objects.create(
        subject_type="application", subject_id=app.public_ref, reason="t", actor_ref="t"
    )
    assert _resolve_own() == {"paused": 1}  # ... but a pause is a person's act
    item.refresh_from_db()
    assert item.status == "open"


@pytest.mark.usefixtures("runtime_agent")
def test_bbl9_the_reconcile_sweep_closes_the_hand_off_in_its_fenced_finish(p2):
    from django.db.models.functions import Now

    from workflow import ledger

    app = _unverified_case()
    _supersede_links(p2, app)
    with transaction.atomic():
        run_coordinator(app)
    (item,) = _own_items(app)
    _reissue(app)
    handler = coordinator.ReconcileSweep()

    def claim():
        coordinator.schedule_sweep()
        PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").update(
            due_at=Now()
        )
        return ledger.claim_next({coordinator.SWEEP: handler})

    lost = claim()
    PendingAction.objects.filter(pk=lost.id).update(lease_token=uuid.uuid4())
    handler.run(lost)  # the fence fails: nothing the sweep wrote remains
    item.refresh_from_db()
    assert item.status == "open"
    PendingAction.objects.filter(
        kind=coordinator.SWEEP, status__in=("queued", "running")
    ).update(status="done")
    handler.run(claim())
    item.refresh_from_db()
    assert item.status == "resolved"
    assert item.resolution.resolved_by == coordinator.ACTOR


# --- bbl.22: an active case's orphaned reply is re-owned once, and nothing else is read for a finished case --------------


def _coordinator_events(app):
    return ApplicationEvent.objects.filter(application=app, kind=coordinator.EVENT)


def test_bbl22_an_active_case_with_an_orphan_reply_is_reowned_once_and_only_that(case):
    env, app = case
    set_stage(env, app, "active")
    message = unowned_reply(app)
    queued = PendingAction.objects.filter(subject_id=app.public_ref).count()
    sent_before = app.outbound_messages.count()
    # an active case is not an open case: the sweep's table never lists it and `classify` still says it is done
    assert app.pk not in [a.pk for a in coordinator.open_cases()]
    assert coordinator.classify(app).code == "done"
    with transaction.atomic():
        counts = coordinator.reown_active_replies()
    assert dict(counts) == {"reopened": 1}
    key = f"inbound:{message.public_id}"
    assert (
        StaffItem.objects.filter(
            application=app,
            reason_code="reply_needs_review",
            dedupe_key=key,
            status="open",
        ).count()
        == 1
    )
    [reopened] = ApplicationEvent.objects.filter(
        application=app, kind="reply_review_reopened"
    )
    assert reopened.data == {"message": str(message.public_id)}
    assert (reopened.actor_type, reopened.actor_ref) == ("agent", coordinator.ACTOR)
    # nothing else: no coordinator event, no queued coordinate_case, no send
    assert not _coordinator_events(app).exists()
    assert PendingAction.objects.filter(subject_id=app.public_ref).count() == queued
    assert app.outbound_messages.count() == sent_before
    # a second pass, and a second sweep, find nothing to do
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {}
    # staff resolve the review without settling the reply: it is unowned again but is never reopened a second time
    from correspondence.staff_items import resolve_item

    resolve_item(
        StaffItem.objects.get(dedupe_key=key),
        code="answered",
        actor_ref="synthetic-staff",
    )
    assert InboundMessage.objects.get(pk=message.pk).status == "awaiting_processing"
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {}
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="reply_review_reopened"
        ).count()
        == 1
    )
    assert not StaffItem.objects.filter(application=app, status="open").exists()
    assert not _coordinator_events(app).exists()


def test_bbl22_a_paused_case_is_left_alone(case):
    env, app = case
    set_stage(env, app, "active")
    unowned_reply(app)
    AutomationPause.objects.create(
        subject_type="application", subject_id=app.public_ref, reason="t", actor_ref="t"
    )
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {}
    # the same check under the case lock refuses too (a pause set after the candidate was read)
    with transaction.atomic():
        assert coordinator._reown_active_case(app.pk) == "paused"
    assert not StaffItem.objects.filter(application=app).exists()
    assert not ApplicationEvent.objects.filter(
        application=app, kind="reply_review_reopened"
    ).exists()


def test_bbl22_a_terminal_or_owned_case_is_left_alone(case):
    env, app = case
    set_stage(env, app, "active")
    message = unowned_reply(app)
    for stage in (
        "withdrawn",
        "closed",
    ):  # a declined case needs a recorded decision to reach by setup
        set_stage(env, app, stage)
        with transaction.atomic():
            assert dict(coordinator.reown_active_replies()) == {}
        assert not StaffItem.objects.filter(application=app).exists(), stage
    assert not ApplicationEvent.objects.filter(
        application=app, kind="reply_review_reopened"
    ).exists()
    # a reply something owns is not an orphan: an open item for it, or a pending link, or work of its own
    set_stage(env, app, "active")
    open_item(
        "owner_action_promised", f"owner_action:{message.public_id}", application=app
    )
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {}
    assert StaffItem.objects.filter(application=app).count() == 1
    # an open case keeps its existing path: classified, not handled by this step
    set_stage(env, app, "contact_verified")
    StaffItem.objects.filter(application=app).update(status="resolved")
    assert coordinator.classify(app).code == "reply_unowned"
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {}


def test_bbl22_the_step_is_denied_without_the_delegation_and_capped_by_case(
    case, monkeypatch
):
    env, app = case
    set_stage(env, app, "active")
    unowned_reply(app)
    monkeypatch.setattr(
        coordinator.principals, "delegated", lambda action: action != "reown_reply"
    )
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {"denied": 1}
    assert not StaffItem.objects.filter(application=app).exists()
    monkeypatch.undo()
    # the cap bounds the cases opened in one sweep; the rest wait for the next one
    others = [
        set_stage(env, quiet(verified_application(f"c{n}@example.test")), "active")
        for n in range(2)
    ]
    for other in others:
        unowned_reply(other)
    monkeypatch.setattr(coordinator, "MAX_ACTIVE_REOWN", 2)
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {"reopened": 2}
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {"reopened": 1}
    with transaction.atomic():
        assert dict(coordinator.reown_active_replies()) == {}


def test_bbl22_the_sweeps_fenced_finish_reowns_an_active_cases_reply_and_a_lost_lease_leaves_nothing(
    case,
):
    from django.db.models.functions import Now

    from workflow import ledger

    env, app = case
    set_stage(env, app, "active")
    message = unowned_reply(app)
    handler = coordinator.ReconcileSweep()

    def claim():
        coordinator.schedule_sweep()
        PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").update(
            due_at=Now()
        )
        return ledger.claim_next({coordinator.SWEEP: handler})

    lost = claim()
    PendingAction.objects.filter(pk=lost.id).update(lease_token=uuid.uuid4())
    handler.run(lost)  # the fence fails: nothing the sweep wrote remains
    assert not StaffItem.objects.filter(application=app).exists()
    PendingAction.objects.filter(
        kind=coordinator.SWEEP, status__in=("queued", "running")
    ).update(status="done")
    handler.run(claim())
    assert StaffItem.objects.filter(
        application=app,
        reason_code="reply_needs_review",
        dedupe_key=f"inbound:{message.public_id}",
        status="open",
    ).exists()
    assert not _coordinator_events(app).exists()
