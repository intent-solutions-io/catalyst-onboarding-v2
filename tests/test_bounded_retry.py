"""dy7.9.15: bounded automatic retry of a first question, a staff service reply or a welcome after the provider
definitively refused it (owner direction 2026-12-20, section 5 C), through the real send handler against the scripted SMTP
server of tests/smtp_server.py. Synthetic only.

One predicate (`correspondence.transport.definitive_refusal`), one ladder per attempt series counted from the durable attempt
rows, refusals refunded to the ledger, and a recheck of the case before every retry. Nothing is retried blind: a 4yz after
the end-of-data marker, a silent drop or an unparseable reply is reconciled, and a 5yz or a hard block is never retried. The
capture, the history guard's publishers and a restore are tested beside the modules that own them (see the acceptance
register's dy7.9.15 group). The fixtures are those of tests/test_outbound.py; this is a separate module so the many modules
that import that one do not each reach the provisioning package.
"""

import sys
from datetime import timedelta

import pytest
from django.apps import apps
from django.db.models.functions import Now

from applications.models import Application, ApplicationEvent
from correspondence import outbound, staff_actions, transport
from correspondence.models import ApprovedMessage, OutboundMessage
from tests import support
from tests.smtp_server import ScriptedSMTP
from tests.test_outbound import (  # noqa: F401  (fixture chain and helpers)
    ask,
    attempts,
    awaiting_answers,
    items,
    no_blind_retry,
    p2,
    ready,
    run_worker,
    sends,
    staff,
)
from workflow.models import AutomationPause, PendingAction


def withdrawal(**fields):
    """A withdrawal request of the provisioning app, by name (nothing here needs the app's code)."""
    return apps.get_model("provisioning", "WithdrawalConfirmation").objects.create(
        recipient="ada@example.test", requested_by="staff:synthetic", **fields
    )


REAL_LADDER = (120, 600, 1800, 7200)


def slow_ladder(settings):
    settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS = (3600, 3600, 3600, 3600)


def due_now(message):
    PendingAction.objects.filter(
        kind__in=("send_message", "send_staff_message"), input_ref=str(message.send_ref)
    ).update(due_at=Now())


def staff_reply(env, text="A synthetic staff reply."):
    draft = staff_actions.preview_staff_message(
        env.app.pk, env.operator, "About your application", text
    )
    return staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, env.operator
    )


def only_action(message):
    return PendingAction.objects.get(
        kind__in=("send_message", "send_staff_message"), input_ref=str(message.send_ref)
    )


def test_dy7915_the_predicate_is_true_only_for_a_definitive_refusal():
    refusal = transport.definitive_refusal
    for phase in (
        "connect",
        "greeting",
        "ehlo",
        "starttls",
        "auth",
        "mail",
        "rcpt",
        "data",
    ):
        assert refusal("transport_blocked", phase) is True
        assert (
            refusal("transport_blocked", phase, hard=True) is False
        )  # a configuration fault is held at once
    assert refusal("rejected_temporary", "rcpt") and refusal(
        "rejected_temporary", "data"
    )
    assert not refusal(
        "rejected_temporary", "end"
    )  # a 4yz after the marker may follow an acceptance
    for outcome in ("rejected_permanent", "unknown", "accepted_by_server", "sending"):
        assert not any(
            refusal(outcome, phase)
            for phase in ("connect", "mail", "rcpt", "data", "end", "body")
        )
    # The stored-row form adds that an accepted or filed attempt is never a refusal.
    row = transport.refused_attempt
    assert row("rejected_temporary", "rcpt", accepted=False, filing="none") and row(
        "transport_blocked", "connect", accepted=False, filing=""
    )
    assert not row("rejected_temporary", "rcpt", accepted=True, filing="none")
    # A stored `transport_blocked` row is a refusal only in a channel phase: the code never writes one in a message phase.
    for phase in transport.CHANNEL_PHASES:
        assert row("transport_blocked", phase, accepted=False, filing="none"), phase
    for phase in ("", "rcpt", "data", "body", "end"):
        assert not row("transport_blocked", phase, accepted=False, filing="none"), phase
    assert transport.CHANNEL_PHASES == (
        "connect",
        "greeting",
        "ehlo",
        "starttls",
        "auth",
        "mail",
    )
    for filing in ("pending", "filed", "failed"):
        assert not row("rejected_temporary", "rcpt", accepted=False, filing=filing)


def test_dy7915_the_ladder_is_a_named_setting_with_the_decided_default_and_a_guard():
    code = "from django.conf import settings; print(settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS)"
    default = support.run(
        [sys.executable, "-c", code], CATALYST_MAIL_REFUSAL_RETRY_SECONDS=None
    )
    assert default.stdout.strip() == str(REAL_LADDER), default.stderr[
        -300:
    ]  # 2 m, 10 m, 30 m, 2 h: five attempts in all
    assert (
        support.run(
            [sys.executable, "-c", code], CATALYST_MAIL_REFUSAL_RETRY_SECONDS="60, 300"
        ).stdout.strip()
        == "(60, 300)"
    )
    for bad in ("", "abc", "0", "-5", "90000", "1,2,3,4,5,6,7,8,9", "120,,600"):
        refused = support.run(
            [sys.executable, "-c", code], CATALYST_MAIL_REFUSAL_RETRY_SECONDS=bad
        )
        assert (
            refused.returncode != 0
            and "CATALYST_MAIL_REFUSAL_RETRY_SECONDS" in refused.stderr
        ), bad


@pytest.mark.parametrize(
    ("script", "first"),
    [
        ({"rcpt": [450, 250]}, "rejected_temporary"),
        ({"data": [451, 354]}, "rejected_temporary"),
        ({"greeting": [421, 220]}, "transport_blocked"),
        ({"mail": [451, 250]}, "transport_blocked"),
    ],
    ids=["rcpt-450", "data-451", "greeting-421", "mail-451"],
)
def test_dy7915_a_question_recovers_after_a_definitive_refusal_with_one_message_and_one_message_id(
    ready, monkeypatch, script, first
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP(script))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    message.refresh_from_db()
    assert attempts(message) == [(1, 0, first), (2, 0, "accepted_by_server")]
    assert (
        message.disposition == "accepted_by_server"
        and len(ready.server.messages) == 1
        and ready.server.connections == 2
    )
    ids = set(
        OutboundMessage.objects.filter(approved_message=message).values_list(
            "message_id", flat=True
        )
    )
    assert ids == {outbound.message_id(message.send_ref)}  # the same logical message
    [action] = sends(message)
    assert (action.status, action.attempts) == (
        "done",
        1,
    )  # the refusal was refunded: only the accepted attempt counted
    assert items(message) == []
    kinds = list(ApplicationEvent.objects.values_list("kind", flat=True))
    assert kinds.count("message_accepted_by_server") == 1


def test_dy7915_a_staff_reply_recovers_after_a_definitive_refusal_with_one_message(
    ready, monkeypatch
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    message = staff_reply(ready)
    run_worker()
    message.refresh_from_db()
    assert attempts(message) == [
        (1, 0, "rejected_temporary"),
        (2, 0, "accepted_by_server"),
    ]
    assert (
        len(ready.server.messages) == 1
        and ready.server.connections == 2
        and message.disposition == "accepted_by_server"
    )
    assert (
        only_action(message).kind == "send_staff_message"
        and only_action(message).status == "done"
    )


@pytest.mark.parametrize(
    "script",
    [
        {"end": [451, 250]},
        {"end": ["silent", 250]},
        {"end": ["garbage", 250]},
        {"end": ["drop", 250]},
    ],
    ids=["4yz-after-the-marker", "silent", "garbage", "drop"],
)
def test_dy7915_no_acceptance_after_the_marker_is_reconciled_and_never_retried(
    ready, monkeypatch, script
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP(script))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    message.refresh_from_db()
    assert attempts(message) == [(1, 0, "unknown")] and message.disposition == "active"
    assert (
        ready.server.connections == 1 and len(ready.server.messages) == 1
    )  # the second (accepting) script was never used
    assert only_action(message).status == "uncertain"
    assert (
        PendingAction.objects.filter(kind="reconcile_send", status="done").count() == 2
    )  # the Sent read ran; nothing resent
    assert [i.reason_code for i in items(message)] == ["send_outcome_unknown"]
    run_worker()
    assert ready.server.connections == 1


def test_dy7915_a_4yz_after_the_marker_records_its_phase_and_code(ready, monkeypatch):
    ready.use(ScriptedSMTP({"end": 451}))
    _, message = ask(ready)
    run_worker()
    [row] = OutboundMessage.objects.filter(approved_message=message).values(
        "status", "protocol_phase_reached", "smtp_reply_code"
    )
    assert row == {
        "status": "unknown",
        "protocol_phase_reached": "end",
        "smtp_reply_code": 451,
    }


@pytest.mark.parametrize(
    "script",
    [
        {"rcpt": [550, 250]},
        {"data": [554, 250]},
        {"end": [554, 250]},
        {"mail": [550, 250]},
    ],
    ids=["rcpt-550", "data-554", "end-554", "mail-550-hard"],
)
def test_dy7915_a_permanent_rejection_or_a_hard_block_is_never_retried(
    ready, monkeypatch, script
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP(script))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    run_worker()
    assert len(attempts(message)) == 1 and ready.server.connections == 1
    assert only_action(message).status in ("failed", "held")


@pytest.mark.parametrize(
    ("script", "reason", "action_status", "disposition"),
    [
        ({"rcpt": 450}, "retries_exhausted", "failed", "retries_exhausted"),
        ({"data": 451}, "retries_exhausted", "failed", "retries_exhausted"),
        ({"greeting": 421}, "smtp_transport_blocked", "held", "transport_blocked"),
    ],
    ids=["rcpt", "data", "channel"],
)
def test_dy7915_five_attempts_in_all_then_one_staff_item_and_never_a_silent_drop(
    ready, monkeypatch, script, reason, action_status, disposition
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP(script))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    message.refresh_from_db()
    assert (
        len(attempts(message)) == 5
        and ready.server.connections == 5
        and ready.server.messages == []
    )
    assert [i.reason_code for i in items(message)] == [
        reason
    ]  # one item, at the end only
    assert (
        message.disposition == disposition
        and only_action(message).status == action_status
    )
    run_worker()
    assert (
        ready.server.connections == 5 and len(items(message)) == 1
    )  # nothing more is tried, nothing more is opened


def test_dy7915_the_ladder_delays_are_two_ten_thirty_minutes_and_two_hours(
    ready, settings, monkeypatch
):
    no_blind_retry(monkeypatch)
    settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS = REAL_LADDER
    ready.use(ScriptedSMTP({"rcpt": 450}))
    awaiting_answers(ready)
    _, message = ask(ready)
    for n, expected in enumerate(REAL_LADDER, start=1):
        run_worker()
        action = only_action(message)
        due, updated = (
            PendingAction.objects.filter(pk=action.pk)
            .values_list("due_at", "updated_at")
            .get()
        )
        assert action.status == "queued" and action.last_error == "rejected_temporary"
        assert (due - updated) == timedelta(seconds=expected), (
            n
        )  # both are the transaction's database clock
        assert (
            action.attempts == 0 and len(attempts(message)) == n
        )  # refunded: the ledger's attempt count bounds crashes only
        run_worker()
        assert len(attempts(message)) == n  # not due yet: nothing is tried early
        due_now(message)
    run_worker()
    assert len(attempts(message)) == 5 and only_action(message).status == "failed"
    assert [i.reason_code for i in items(message)] == [
        "retries_exhausted"
    ] and ready.server.connections == 5


def test_dy7915_a_new_series_counts_its_own_attempts_from_the_durable_rows(
    ready, monkeypatch
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({"rcpt": 450}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    assert [st for _, s, st in attempts(message)] == ["rejected_temporary"] * 5
    message = ApprovedMessage.objects.get(pk=message.pk)
    # A staff resend (016 A7) is series 1: it gets five attempts of its own, never the ones series 0 already used.
    ApprovedMessage.objects.filter(pk=message.pk).update(disposition="active")
    outbound.enqueue_send(message, 1)
    run_worker()
    assert [(s, st) for _, s, st in attempts(message)] == [
        (0, "rejected_temporary")
    ] * 5 + [(1, "rejected_temporary")] * 5
    assert ready.server.connections == 10


def _withdrawal(env):
    withdrawal(application=env.app, state="pending")


def _pause(env):
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=env.app.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )


def _stage_moved(env):
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = 'awaiting_decision' WHERE id = %s",
        [env.app.pk],
    )


def _superseded(env):
    ApprovedMessage.objects.filter(kind="question").update(disposition="superseded")


def _hard_bounce(env):
    outbound.open_item("hard_bounce", "synthetic-bounce", application=env.app)


@pytest.mark.parametrize(
    ("change", "status", "error"),
    [
        (_withdrawal, "queued", "withdrawal_open"),
        (
            _pause,
            "queued",
            "rejected_temporary",
        ),  # a paused case's automated send is never claimed: it waits, unchanged
        (_stage_moved, "cancelled", "question_stage_moved"),
        (_superseded, "cancelled", "message_not_active"),
        (_hard_bounce, "queued", "hard_bounce_open"),
    ],
    ids=["withdrawal-opened", "paused", "stage-moved", "superseded", "hard-bounce"],
)
def test_dy7915_the_case_is_rechecked_before_every_retry(
    ready, settings, monkeypatch, change, status, error
):
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    assert (
        attempts(message) == [(1, 0, "rejected_temporary")]
        and ready.server.connections == 1
    )
    change(ready)
    due_now(message)
    run_worker()
    action = only_action(message)
    assert (
        ready.server.connections == 1 and ready.server.messages == []
    )  # nothing was sent to the server for the retry
    assert (action.status, action.last_error) == (status, error) and attempts(
        message
    ) == [(1, 0, "rejected_temporary")]
    if status == "cancelled":
        assert (
            ApplicationEvent.objects.filter(
                kind="message_send_skipped", data__reason=error
            ).count()
            == 1
        )


def test_dy7915_a_retry_is_refused_after_the_subject_is_erased(
    ready, settings, monkeypatch
):
    """An erasure anonymizes the address the challenge verified (erasure/catalog.py), so the message frozen for it no longer
    matches the case's verified address: the retry is refused with a staff item and nothing is sent."""
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    owner = ready.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_contactchallenge SET email_at_issue = 'erased:synthetic' WHERE application_id = %s",
        [ready.app.pk],
    )
    due_now(message)
    run_worker()
    assert ready.server.connections == 1
    assert (only_action(message).status, only_action(message).last_error) == (
        "failed",
        "recipient_changed",
    )
    assert [i.reason_code for i in items(message)] == ["send_refused"]


def test_dy7915_a_withdrawal_that_clears_lets_the_queued_retry_go_out(
    ready, settings, monkeypatch
):
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS = 1
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    request = withdrawal(application=ready.app, state="pending")
    due_now(message)
    run_worker()
    assert (
        only_action(message).last_error == "withdrawal_open"
        and ready.server.connections == 1
    )
    type(request).objects.filter(pk=request.pk).update(state="expired")
    due_now(message)
    run_worker()
    message.refresh_from_db()
    assert (
        message.disposition == "accepted_by_server"
        and ready.server.connections == 2
        and len(ready.server.messages) == 1
    )


def test_dy7915_a_staff_reply_is_rechecked_for_a_withdrawal_but_not_for_the_question_stage(
    ready, settings, monkeypatch
):
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    message = staff_reply(
        ready
    )  # the case is not awaiting answers, which is only a question's condition
    run_worker()
    withdrawal(application=ready.app, state="sent")
    due_now(message)
    run_worker()
    assert (only_action(message).status, only_action(message).last_error) == (
        "queued",
        "withdrawal_open",
    ) and ready.server.connections == 1


def test_dy7915_a_retry_recheck_covers_every_kind_on_the_ladder(ready):
    """The withdrawal check applies to every message kind, reminders included; the stage check is the question's alone."""
    from types import SimpleNamespace

    withdrawal(application=ready.app, state="uncertain")
    app = Application.objects.get(pk=ready.app.pk)
    for kind in ("question", "staff_message", "welcome", "reminder", "agent_answer"):
        stop = outbound._retry_stop(SimpleNamespace(kind=kind, pk=0), app)
        assert stop is not None and stop.reason in (
            "withdrawal_open",
            "question_stage_moved",
        ), kind
        if kind != "question":
            assert stop.reason == "withdrawal_open", (
                kind
            )  # the stage is not their condition
    assert app.stage != "awaiting_answers"
    apps.get_model("provisioning", "WithdrawalConfirmation").objects.update(
        state="expired"
    )
    assert outbound._retry_stop(SimpleNamespace(kind="reminder", pk=0), app) is None


def test_dy7915_one_set_of_withdrawal_states_is_shared_by_the_send_and_the_capture():
    from correspondence import common
    from workflow import onboarding_correspondence_capture as capture

    assert common.OPEN_WITHDRAWAL_STATES == ("pending", "sent", "used", "uncertain")
    assert outbound.OPEN_WITHDRAWAL_STATES is common.OPEN_WITHDRAWAL_STATES
    assert capture.OPEN_WITHDRAWAL is common.OPEN_WITHDRAWAL_STATES
    assert (
        "expired" not in common.OPEN_WITHDRAWAL_STATES
    )  # an expired request is not open


@pytest.mark.parametrize("state", ["pending", "sent", "used", "uncertain"])
def test_dy7915_every_open_withdrawal_state_stops_a_retry_and_expired_does_not(
    ready, settings, monkeypatch, state
):
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    withdrawal(application=ready.app, state=state)
    due_now(message)
    run_worker()
    assert only_action(message).last_error == "withdrawal_open"
    assert ready.server.connections == 1


class _Clock:
    """A clock for `correspondence.outbound.timezone` only (the global one is left alone)."""

    def __init__(self, later):
        from django.utils import timezone as real

        self.now = lambda: real.now() + later


def test_dy7915_a_retry_that_waits_too_long_on_a_withdrawal_is_held_with_one_staff_item(
    ready, settings, monkeypatch
):
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    assert settings.CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS == 86400
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    withdrawal(application=ready.app, state="sent")
    due_now(message)
    run_worker()
    assert (
        only_action(message).last_error == "withdrawal_open"
    )  # inside the bound: it waits
    assert items(message) == []
    monkeypatch.setattr(outbound, "timezone", _Clock(timedelta(hours=25)))
    due_now(message)
    run_worker()
    action = only_action(message)
    assert (action.status, action.last_error) == ("held", "withdrawal_wait_exceeded")
    assert [i.reason_code for i in items(message)] == ["send_withdrawal_wait_exceeded"]
    assert (
        ready.server.connections == 1 and ready.server.messages == []
    )  # held, never sent
    message.refresh_from_db()
    assert message.disposition == "active"
    # Deduplicated: another pass over the same message opens no second item.
    outbound.open_item(
        "send_withdrawal_wait_exceeded", str(message.send_ref), application=ready.app
    )
    assert len(items(message)) == 1
    run_worker()
    assert ready.server.connections == 1


def _held_for_the_wait(ready, settings, monkeypatch, state="sent"):
    """A question refused once, then held after waiting more than a day on an open withdrawal request."""
    no_blind_retry(monkeypatch)
    slow_ladder(settings)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    run_worker()
    request = withdrawal(application=ready.app, state=state)
    monkeypatch.setattr(outbound, "timezone", _Clock(timedelta(hours=25)))
    due_now(message)
    run_worker()
    assert (only_action(message).status, only_action(message).last_error) == (
        "held",
        "withdrawal_wait_exceeded",
    )
    assert ready.server.connections == 1 and ready.server.messages == []
    return message, request


def _send_actions(message):
    return list(
        PendingAction.objects.filter(
            kind__in=("send_message", "send_staff_message"),
            input_ref=str(message.send_ref),
        ).order_by("id")
    )


def test_dy7915_staff_abandon_a_send_held_for_the_withdrawal_wait(
    ready, settings, monkeypatch
):
    message, _ = _held_for_the_wait(ready, settings, monkeypatch)
    staff_actions.decide_uncertain_send(message.pk, ready.decider, "abandon")
    message.refresh_from_db()
    assert message.disposition == "operator_abandoned"
    assert [(i.reason_code, i.status) for i in items(message)] == [
        ("send_withdrawal_wait_exceeded", "resolved")
    ]
    assert [a.status for a in _send_actions(message)] == ["cancelled"]
    run_worker()
    assert ready.server.connections == 1 and ready.server.messages == []  # no send


def test_dy7915_staff_resend_a_held_send_once_the_withdrawal_is_closed(
    ready, settings, monkeypatch
):
    message, request = _held_for_the_wait(ready, settings, monkeypatch)
    type(request).objects.filter(pk=request.pk).update(state="expired")
    staff_actions.decide_uncertain_send(message.pk, ready.decider, "authorize_resend")
    assert [a.status for a in _send_actions(message)] == ["cancelled", "queued"]
    run_worker()
    message.refresh_from_db()
    assert message.disposition == "accepted_by_server"
    assert (
        ready.server.connections == 2 and len(ready.server.messages) == 1
    )  # exactly one send
    assert [(i.status) for i in items(message)] == ["resolved"]


def test_dy7915_a_resend_authorized_while_the_withdrawal_is_open_is_held_again_never_sent(
    ready, settings, monkeypatch
):
    """The first claim of the resend series has no attempt row; the withdrawal is rechecked all the same."""
    message, _ = _held_for_the_wait(ready, settings, monkeypatch)
    staff_actions.decide_uncertain_send(message.pk, ready.decider, "authorize_resend")
    assert not OutboundMessage.objects.filter(
        approved_message=message, attempt_series=1
    ).exists()
    run_worker()
    assert ready.server.connections == 1 and ready.server.messages == []  # not sent
    message.refresh_from_db()
    assert message.disposition == "active"
    last = _send_actions(message)[-1]
    assert (last.status, last.last_error) == ("held", "withdrawal_wait_exceeded")
    assert sorted(i.status for i in items(message)) == ["open", "resolved"]
    assert [i.reason_code for i in items(message) if i.status == "open"] == [
        "send_withdrawal_wait_exceeded"
    ]
    # And it is decidable again.
    staff_actions.decide_uncertain_send(message.pk, ready.decider, "abandon")
    message.refresh_from_db()
    assert message.disposition == "operator_abandoned"


def test_dy7915_the_withdrawal_wait_is_a_named_setting_with_a_guard():
    code = "from django.conf import settings; print(settings.CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS)"
    default = support.run(
        [sys.executable, "-c", code], CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS=None
    )
    assert default.stdout.strip() == "86400", default.stderr[-300:]
    assert (
        support.run(
            [sys.executable, "-c", code], CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS="3600"
        ).stdout.strip()
        == "3600"
    )
    for bad in ("", "abc", "0", "-5"):
        refused = support.run(
            [sys.executable, "-c", code], CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS=bad
        )
        assert (
            refused.returncode != 0
            and "CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS" in refused.stderr
        ), bad


def _legacy_attempt(message, status, phase, **fields):
    """A row an older image could have written (this code no longer does): the first attempt of the series."""
    return OutboundMessage.objects.create(
        application=message.application,
        pending_action_id=only_action(message).pk,
        attempt_number=1,
        template_key="synthetic",
        template_version="1",
        recipient=message.recipient,
        message_id="<legacy-1@example.test>",
        status=status,
        approved_message=message,
        attempt_series=0,
        rendered_sha256="0" * 64,
        protocol_phase_reached=phase,
        **fields,
    )


@pytest.mark.parametrize(
    ("status", "phase"),
    [
        ("rejected_temporary", "end"),
        ("rejected_temporary", "body"),
        ("rejected_temporary", ""),
        ("transport_blocked", "rcpt"),
        ("transport_blocked", ""),
        ("rejected_permanent", "rcpt"),
    ],
    ids=[
        "4yz-at-end",
        "4yz-at-body",
        "4yz-no-phase",
        "blocked-in-a-message-phase",
        "blocked-no-phase",
        "permanent",
    ],
)
def test_dy7915_a_legacy_attempt_that_is_not_a_definitive_refusal_is_reconciled_never_resent(
    ready, monkeypatch, status, phase
):
    """Whatever an older image left behind: any earlier attempt that the predicate does not call a refusal makes the next
    run reconcile (the attempt is marked unknown), and the message is never sent again."""
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({}))
    awaiting_answers(ready)
    _, message = ask(ready)
    _legacy_attempt(message, status, phase)
    run_worker()
    assert ready.server.connections == 0 and ready.server.messages == []
    assert only_action(message).status == "uncertain"
    assert attempts(message) == [(1, 0, "unknown")]
    message.refresh_from_db()
    assert message.disposition == "active"
    assert [i.reason_code for i in items(message)] == ["send_outcome_unknown"]
    run_worker()
    assert ready.server.connections == 0


def test_dy7915_a_legacy_accepted_or_filed_attempt_of_an_active_message_is_reconciled_never_resent(
    ready, monkeypatch
):
    from django.utils import timezone

    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({}))
    awaiting_answers(ready)
    _, message = ask(ready)
    _legacy_attempt(
        message,
        "rejected_temporary",
        "rcpt",
        server_accepted_at=timezone.now(),
    )
    run_worker()
    assert ready.server.connections == 0
    assert only_action(message).status == "uncertain"


def test_dy7915_a_legacy_accepted_row_keeps_its_status_through_the_reconcile(
    ready, monkeypatch
):
    from django.utils import timezone

    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({}))
    awaiting_answers(ready)
    _, message = ask(ready)
    _legacy_attempt(
        message, "accepted_by_server", "end", server_accepted_at=timezone.now()
    )
    run_worker()
    assert ready.server.connections == 0 and ready.server.messages == []  # never sent
    assert attempts(message) == [
        (1, 0, "accepted_by_server")
    ]  # the acceptance fact is kept
    assert only_action(message).status == "uncertain"
    assert PendingAction.objects.filter(
        kind="reconcile_send"
    ).exists()  # and it is still reconciled


def test_dy7915_a_legacy_refusal_row_is_still_retried_as_a_refusal(ready, monkeypatch):
    """The guard is not wider than the predicate: a 4yz at RCPT TO with no acceptance and no filing is a refusal."""
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({"rcpt": [250]}))
    awaiting_answers(ready)
    _, message = ask(ready)
    _legacy_attempt(message, "rejected_temporary", "rcpt", filed_copy_state="none")
    run_worker()
    message.refresh_from_db()
    assert message.disposition == "accepted_by_server" and ready.server.connections == 1


def test_dy7915_a_crash_after_the_exchange_of_a_retry_is_reconciled_never_resent(
    ready, monkeypatch
):
    no_blind_retry(monkeypatch)
    ready.use(ScriptedSMTP({"rcpt": [450, 250]}))
    awaiting_answers(ready)
    real = outbound._after_send
    crashed = []

    def crash_on_the_accepted_retry(claim, result):
        if result.outcome == "accepted_by_server":
            crashed.append(claim.attempt)
            raise RuntimeError("synthetic: the worker stopped before recording")
        real(claim, result)

    monkeypatch.setattr(outbound, "_after_send", crash_on_the_accepted_retry)
    _, message = ask(ready)
    run_worker()
    assert crashed == [1] and attempts(message) == [
        (1, 0, "rejected_temporary"),
        (2, 0, "sending"),
    ]
    action = only_action(message)
    PendingAction.objects.filter(pk=action.pk).update(
        lease_expires_at=Now() - timedelta(seconds=1)
    )
    run_worker()
    action.refresh_from_db()
    assert action.status == "uncertain" and attempts(message) == [
        (1, 0, "rejected_temporary"),
        (2, 0, "unknown"),
    ]
    assert (
        ready.server.connections == 2 and len(ready.server.messages) == 1
    )  # reconciled, never sent a third time
    assert [i.reason_code for i in items(message)] == ["send_outcome_unknown"]
