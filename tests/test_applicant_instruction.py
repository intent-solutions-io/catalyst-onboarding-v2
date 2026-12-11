"""Bead catalyst-v2-bbl.18.6 (incident bbl.18): the owner records an applicant's pause or withdrawal that reached the
owner outside the onboarding mailbox. Synthetic only: the fake Documenso and the `s` fixture chain of the signing
reminder tests, whose issued, unsigned envelope gives the case something to stop.
"""

import json
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from agreements import signing_reminder
from applications.models import Application, ApplicationEvent
from config import authority
from correspondence import staff_actions
from correspondence.models import ApprovedMessage, OutboundMessage
from correspondence.outbound import Refused
from correspondence.roles import DECISION_MAKER, OPERATOR
from correspondence.staff_items import open_item
from provisioning import closure, instruction
from tests.test_outbound import staff
from tests.test_signing_reminder import (  # noqa: F401  (fixture chain and helpers)
    a,
    activate,
    admitted,
    approve,
    c,
    d,
    ev,
    events,
    g,
    grant,
    issued,
    lapses,
    nda,
    p2,
    reads_now,
    reminders_for,
    run_worker,
    s,
    tls,
)
from workflow import standing_backfill
from workflow.models import AutomationPause, PendingAction

ACTOR = "owner_command:record_applicant_instruction"
EVIDENCE = "owner-mailbox-2026-12-04-a"
APPROVAL = "owner-go-2026-12-11"
REASON = "The applicant asked the owner to stop onboarding"


def run(app, instruction="withdraw", *, apply=False, evidence=EVIDENCE, **extra):
    args = {
        "case": app.reference,
        "instruction": instruction,
        "evidence_ref": evidence,
        "received_at": "2026-12-04",
        "reason": REASON,
        "apply": apply,
        "approval_ref": APPROVAL if apply else "",
        **extra,
    }
    out = StringIO()
    call_command("catalyst_record_applicant_instruction", stdout=out, **args)
    return json.loads(out.getvalue())


def recorded(app):
    return list(
        ApplicationEvent.objects.filter(
            application=app, kind="applicant_instruction_recorded"
        )
    )


def writes(app):
    """Everything the command could change for one case, as counts."""
    return (
        Application.objects.get(pk=app.pk).stage,
        ApplicationEvent.objects.filter(application=app).count(),
        AutomationPause.objects.count(),
        sorted(PendingAction.objects.values_list("id", "status")),
    )


def test_bbl186_a_dry_run_reports_counts_and_codes_and_writes_nothing(s, monkeypatch):
    app = issued(s, monkeypatch)
    signing_reminder.schedule_lapse(nda(app))
    before = writes(app)
    report = run(app)
    assert report == {
        "case": app.reference,
        "instruction": "withdraw",
        "stage": "agreements",
        "paused": False,
        "identity_held": False,
        "live_unsigned_agreements": 1,
        "queued_followups": 2,
        "outcome": "would_apply",
        "mode": "dry_run",
        "approval_ref": "",
    }
    assert writes(app) == before and recorded(app) == []
    assert run(app, "pause")["instruction"] == "pause"
    assert writes(app) == before


def test_bbl186_apply_needs_an_approval_reference_and_nothing_is_written_without_one(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    before = writes(app)
    for approval in ("", "two words", "a@example.test", "x" * 65):
        with pytest.raises(CommandError, match="approval_ref_needed"):
            run(app, "pause", apply=True, approval_ref=approval)
    assert writes(app) == before and recorded(app) == []


def test_bbl186_a_pause_is_attributed_to_the_owner_command_and_is_idempotent(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    report = run(app, "pause", apply=True)
    assert report["outcome"] == "recorded" and report["approval_ref"] == APPROVAL
    pause = AutomationPause.objects.get(subject_id=app.public_ref)
    assert pause.actor_ref == ACTOR and pause.reason == REASON
    [paused] = events(app, "automation_paused")
    assert (paused.actor_type, paused.actor_ref) == ("system", ACTOR)
    assert paused.data == {"by": "owner_command", "reason": REASON}
    [instruction] = recorded(app)
    assert (instruction.actor_type, instruction.actor_ref) == ("system", ACTOR)
    assert instruction.data == {
        "instruction": "pause",
        "evidence_ref": EVIDENCE,
        "received_at": "2026-12-04T00:00:00+00:00",
        "approval_ref": APPROVAL,
        "legal_effect": "not_determined",
    }
    assert not any(
        e.actor_ref.startswith(("user:", "agent:bob:"))
        for e in ApplicationEvent.objects.filter(
            application=app, kind__in=("automation_paused", instruction.kind)
        )
    )
    after = writes(app)
    again = run(app, "pause", apply=True)
    assert again["outcome"] == "already_recorded" and writes(app) == after


def test_bbl186_pausing_a_case_staff_already_paused_adds_no_second_pause(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    operator = staff(s, "instruction-operator", OPERATOR)
    staff_actions.pause(app.pk, operator, "Checking the applicant's details first")
    pauses = ApplicationEvent.objects.filter(
        application=app, kind__startswith="automation_pause"
    ).count()
    assert run(app, "pause", apply=True)["outcome"] == "recorded"
    assert AutomationPause.objects.filter(subject_id=app.public_ref).count() == 1
    assert (
        AutomationPause.objects.get(subject_id=app.public_ref).actor_ref
        == f"user:{operator.pk}"
    )  # the earlier pause is kept as it was
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind__startswith="automation_pause"
        ).count()
        == pauses
    )
    assert len(recorded(app)) == 1  # the instruction itself is still on the record


def test_bbl186_the_staff_pause_is_unchanged_by_the_shared_step(s, monkeypatch):
    app = issued(s, monkeypatch)
    operator = staff(s, "staff-pause-operator", OPERATOR)
    row = staff_actions.pause(
        app.pk, operator, "Checking the applicant's details first"
    )
    assert row.actor_ref == f"user:{operator.pk}"
    [paused] = events(app, "automation_paused")
    assert (paused.actor_type, paused.actor_ref) == ("staff", f"user:{operator.pk}")
    assert paused.data == {
        "by": "staff",
        "reason": "Checking the applicant's details first",
    }
    assert staff_actions.pause(app.pk, operator, "Checking again to be sure") == row
    [repeat] = events(app, "automation_pause_requested_while_paused")
    assert (repeat.actor_type, repeat.data) == (
        "staff",
        {"reason": "Checking again to be sure"},
    )
    assert len(events(app, "automation_paused")) == 1
    from workflow import journal

    assert [
        e.data
        for e in journal.read()
        if e.kind == "automation_pause" and e.key == f"pause:{app.public_ref}"
    ] == [
        {"state": "paused", "by": "staff", "phase": "prepare"},
        {"state": "paused", "by": "staff", "phase": "done"},
    ]  # the staff entry carries no actor, as before


def test_bbl186_a_withdrawal_closes_the_case_cancels_follow_ups_and_stops_the_envelope(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    instance = nda(app)
    signing_reminder.schedule_lapse(instance)
    assert run(app, apply=True)["outcome"] == "recorded"
    assert Application.objects.get(pk=app.pk).stage == "withdrawn"
    assert [
        (x.kind, x.status, x.last_error) for x in reminders_for(instance) + lapses()
    ] == [
        ("remind_signing", "cancelled", "application_closed"),
        ("lapse", "cancelled", "application_closed"),
    ]
    [withdrawn] = events(app, "application_withdrawn")
    assert (withdrawn.actor_type, withdrawn.actor_ref) == ("system", ACTOR)
    assert withdrawn.data == {
        "reason": REASON,
        "from": "agreements",
        "to": "withdrawn",
    }
    [instruction] = recorded(app)
    assert instruction.data["instruction"] == "withdraw"
    assert instruction.data["legal_effect"] == "not_determined"
    run_worker()  # the provider cancel is a queued ledger action, as for a staff closure
    instance.refresh_from_db()
    assert instance.issue_status == "cancelled"
    assert s.fake.envelopes[instance.envelope_id]["status"] == "CANCELLED"
    assert len(s.fake.calls("POST", "/envelope/cancel")) == 1


def test_bbl186_a_withdrawal_leaves_a_signed_agreement_untouched(s, monkeypatch):
    app = issued(s, monkeypatch)
    instance = nda(app)
    s.fake.sign(instance.envelope_id)
    reads_now()
    assert nda(app).signing_status == "signing_complete_verified"
    assert run(app, apply=True)["outcome"] == "recorded"
    run_worker()
    instance.refresh_from_db()
    assert instance.signing_status == "signing_complete_verified"
    assert instance.issue_status != "cancelled"
    assert s.fake.envelopes[instance.envelope_id]["status"] == "COMPLETED"
    assert s.fake.calls("POST", "/envelope/cancel") == []
    assert Application.objects.get(pk=app.pk).stage == "withdrawn"


def test_bbl186_a_terminal_case_is_refused_and_nothing_is_written(s, monkeypatch):
    app = issued(s, monkeypatch)
    closer = grant(s, staff(s, "instruction-closer"), "close_application")
    closure.close_application(
        app.pk, closer, "closed", "Programme ended for this applicant"
    )
    before = writes(app)
    assert (
        run(app, "withdraw")["outcome"] == "refused_already_closed"
    )  # the dry run says so
    for kind in ("withdraw", "pause"):
        with pytest.raises(CommandError, match="already_closed"):
            run(app, kind, apply=True)
    assert writes(app) == before and recorded(app) == []


def test_bbl186_the_same_case_instruction_and_locator_changes_nothing_the_second_time(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    assert run(app, apply=True)["outcome"] == "recorded"
    after = writes(app)
    assert (
        run(app, apply=True)["outcome"] == "already_recorded"
    )  # a withdrawn case too: not a refusal
    assert run(app)["outcome"] == "already_recorded"
    assert writes(app) == after and len(recorded(app)) == 1


def test_bbl186_a_different_locator_is_a_new_record_for_the_same_case(s, monkeypatch):
    app = issued(s, monkeypatch)
    assert run(app, "pause", apply=True)["outcome"] == "recorded"
    assert (
        run(app, "pause", apply=True, evidence="owner-mailbox-2026-12-05-b")["outcome"]
        == "recorded"
    )
    assert len(recorded(app)) == 2
    assert AutomationPause.objects.filter(subject_id=app.public_ref).count() == 1


@pytest.mark.parametrize(
    "evidence",
    [
        "I withdraw my application",  # a sentence
        "line one\nline two",
        "ada@example.test",
        " ",
        "",
        "x" * 65,
        "_leading-underscore",
        "folder/with space",
    ],
)
def test_bbl186_a_locator_that_looks_like_message_content_is_refused(
    s, monkeypatch, evidence
):
    app = issued(s, monkeypatch)
    before = writes(app)
    for apply in (False, True):
        with pytest.raises(CommandError, match="evidence_ref_not_a_label"):
            run(app, "pause", apply=apply, evidence=evidence)
    assert writes(app) == before


def test_bbl186_the_other_inputs_are_checked_before_anything_is_written(s, monkeypatch):
    app = issued(s, monkeypatch)
    before = writes(app)
    future = (timezone.now() + timedelta(days=2)).date().isoformat()
    for extra, code in (
        ({"received_at": "last tuesday"}, "received_at_not_iso"),
        ({"received_at": future}, "received_at_in_the_future"),
        ({"reason": "short"}, "reason_needed"),
        (
            {"reason": "password: hunter2 and more words"},
            "note_looks_like_a_credential",
        ),
        ({"case": "CAT-0000-0000"}, "unknown_case"),
    ):
        with pytest.raises(CommandError, match=code):
            run(app, "pause", apply=True, **extra)
    assert writes(app) == before


def test_bbl186_nothing_is_sent_to_the_applicant_and_no_send_is_queued(s, monkeypatch):
    app = issued(s, monkeypatch)
    messages = (OutboundMessage.objects.count(), ApprovedMessage.objects.count())
    sends = PendingAction.objects.filter(kind__startswith="send").count()
    run(app, "pause", apply=True)
    run(app, "withdraw", apply=True, evidence="owner-mailbox-2026-12-06-c")
    run_worker()
    assert (
        OutboundMessage.objects.count(),
        ApprovedMessage.objects.count(),
    ) == messages
    assert PendingAction.objects.filter(kind__startswith="send").count() == sends
    assert not PendingAction.objects.filter(
        kind__startswith="send",
        subject_id=app.public_ref,
        status__in=("queued", "held"),
    ).exists()


def test_bbl186_the_command_is_owner_only_and_never_bobs_or_a_user(s):
    assert (
        "catalyst_record_applicant_instruction"
        not in authority.STANDING_BACKFILL_COMMANDS
    )
    assert "catalyst_record_applicant_instruction" not in standing_backfill.COMMANDS
    assert not ACTOR.startswith(("user:", "agent:bob:"))
    assert ACTOR != authority.actor_ref("standing_backfill")
    assert instruction.ACTOR == ACTOR and instruction.ACTOR_TYPE == "system"


def test_bbl186_the_actor_is_not_one_the_shared_backfill_services_accept(s):
    """The reference is this service's own constant: `registered_actor`, which the retrust, settle, address-change and
    password-welcome services call, refuses it under every actor type."""
    assert ACTOR not in authority.OWNER_COMMAND_ACTORS
    for kind in ("system", "agent", "staff", "applicant"):
        with pytest.raises(ValueError):
            authority.registered_actor(ACTOR, kind)
    for ref in (
        authority.OWNER_COMMAND_ACTORS
    ):  # and no other owner command's reference is written here
        assert ref != ACTOR


def test_bbl186_a_withdrawal_is_refused_under_an_identity_hold_but_a_pause_is_not(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    open_item("identity_conflict", f"identity:{app.pk}", application=app)
    before = writes(app)
    dry = run(app)
    assert dry["outcome"] == "refused_identity_hold" and dry["identity_held"] is True
    with pytest.raises(CommandError, match="refused_identity_hold"):
        run(app, "withdraw", apply=True)
    assert writes(app) == before and recorded(app) == []
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    paused = run(app, "pause", apply=True)
    assert paused["outcome"] == "recorded" and paused["identity_held"] is True
    assert AutomationPause.objects.filter(subject_id=app.public_ref).count() == 1


def test_bbl186_the_printed_report_is_assessed_under_the_lock_before_the_change(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    signing_reminder.schedule_lapse(nda(app))
    report = run(app, apply=True)
    assert (report["stage"], report["live_unsigned_agreements"]) == ("agreements", 1)
    assert (report["queued_followups"], report["outcome"]) == (2, "recorded")


def test_bbl186_a_busy_case_ends_as_a_clean_lock_timeout_refusal(s, monkeypatch):
    app = issued(s, monkeypatch)
    monkeypatch.setattr(instruction, "LOCK_TIMEOUT", "200ms")
    holder = s.committed.connect("app")
    holder.execute(
        "SELECT id FROM applications_application WHERE id = %s FOR UPDATE", [app.pk]
    )
    before = writes(app)
    try:
        with pytest.raises(CommandError, match="refused_lock_timeout"):
            run(app, "pause", apply=True)
    finally:
        holder.rollback()
        holder.close()
    assert writes(app) == before and recorded(app) == []
    assert (
        run(app, "pause", apply=True)["outcome"] == "recorded"
    )  # nothing was left held


def test_bbl186_an_owner_recorded_pause_is_lifted_only_with_a_decision_makers_review(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    run(app, "pause", apply=True)
    row = AutomationPause.objects.get(subject_id=app.public_ref)
    assert staff_actions.is_system_pause(row)
    operator = staff(s, "owner-pause-operator", OPERATOR)
    decider = staff(s, "owner-pause-decider", OPERATOR, DECISION_MAKER)
    with pytest.raises(Refused, match="decision_maker_review_required"):
        staff_actions.resume(app.pk, operator, "Looks fine to me now")
    with pytest.raises(Refused, match="reason_needed"):
        staff_actions.resume(app.pk, decider, "ok")
    assert AutomationPause.objects.filter(subject_id=app.public_ref).exists()
    staff_actions.resume(app.pk, decider, "The applicant confirmed they wish to go on")
    assert not AutomationPause.objects.filter(subject_id=app.public_ref).exists()
    [resumed] = events(app, "automation_resumed")
    assert resumed.data["paused_by"] == ACTOR and resumed.data["system_pause"] is True


def test_bbl186_the_journal_keeps_who_recorded_an_owner_pause(s, monkeypatch):
    from workflow import journal

    owner_case = issued(s, monkeypatch)
    run(owner_case, "pause", apply=True)
    mine = [
        e
        for e in journal.read()
        if e.kind == "automation_pause" and e.key == f"pause:{owner_case.public_ref}"
    ]
    assert [e.data for e in mine] == [
        {"state": "paused", "by": "owner_command", "actor": ACTOR, "phase": "prepare"},
        {"state": "paused", "by": "owner_command", "actor": ACTOR, "phase": "done"},
    ]
