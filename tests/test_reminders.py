"""P2 task 2B.4, reminders and controlled staff intervention (016 section 4 E and F, 3.3, 3.4; owner decisions
D-28 A-5, A-8, D-30): TEST-P2-04, 05, 11, 28 to 31, 35, 45, 50, the 2B.4 services of 52, and G4 to G7.

Synthetic only, against the scripted SMTP and IMAP servers of tests/test_inbound.py. Reminders are made due by
setting `due_at` to the completed-collection watermark, so the watermark rule (4.1) is always exercised.
"""

import types
import uuid
from datetime import datetime, time, timedelta, timezone
from importlib import import_module

import pytest

from tests import support
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models.functions import Now

from applications.models import Application, ApplicationEvent
from correspondence import outbound, processing, reminders, scheduling, staff_actions  # noqa: F401
from correspondence.health import mail_behaviour_health, reminder_health
from correspondence.lifecycle import collector_freshness
from correspondence.models import (
    ApprovedMessage,
    MailboxCursor,
    MessageTemplate,
    MessageTemplateVersion,
    Question,
    QuestionReplyLink,
    StaffItem,
    StaffItemResolution,
    StaffMessageDraft,
)
from correspondence.outbound import Refused
from correspondence.rendering import canonical_digest
from tests.test_inbound import collect, mailbox, reply, sent_question, tls  # noqa: F401  (fixtures and helpers)
from tests.test_outbound import (  # noqa: F401
    QUESTION_SUBJECT,
    ask,
    p2,
    ready,
    run_worker,
    staff,
    verified_application,
)
from workflow import business_days, ledger
from workflow.models import AutomationPause, PendingAction

LAPSE_MIGRATION = import_module("correspondence.migrations.0023_lapse_note")
REMINDER_SUBJECT = "A reminder about your application"
REMINDER_BODY = (
    "Hello $display_name,\n\nWe are still waiting for your answer to this question:\n\n$question_text\n\n"
    "Please reply to this message.\n"
)


@pytest.fixture
def remind(mailbox, settings):
    """`mailbox` plus an approved reminder template and synthetic cadence settings: reminders are scheduled far
    ahead, so each test decides when one falls due; no quiet hours and no gap unless a test sets them."""
    return approve_reminder(mailbox, settings)


def approve_reminder(mailbox, settings):
    settings.CATALYST_REMINDER_MAX = 2
    settings.CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS = (
        0  # the seconds interval below (the pre-bgl.7 synthetic cadence)
    )
    settings.CATALYST_REMINDER_INTERVAL_SECONDS = 3600
    settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS = (
        0  # no lapse unless a test (the bgl.7 group) turns it on
    )
    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 0
    settings.CATALYST_REMINDER_QUIET_START_HOUR = (
        settings.CATALYST_REMINDER_QUIET_END_HOUR
    ) = 0
    settings.CATALYST_REMINDER_RESUME_GRACE_SECONDS = 60
    settings.CATALYST_REMINDER_STALE_DEFERRALS = 3
    settings.CATALYST_REMINDER_STALE_RETRY_SECONDS = 3600
    version = MessageTemplateVersion.objects.filter(
        template__key="question_reminder", version=1
    ).first()
    if (
        version is None
    ):  # the test reset truncated the migration's seed: recreate the same synthetic draft
        template = MessageTemplate.objects.create(
            key="question_reminder", purpose="Remind an applicant"
        )
        version = MessageTemplateVersion.objects.create(
            template=template,
            version=1,
            subject=REMINDER_SUBJECT,
            body_text=REMINDER_BODY,
            variables=["display_name", "question_text"],
            content_sha256=canonical_digest(REMINDER_SUBJECT, REMINDER_BODY),
        )
    outbound.approve_template_version(version.pk, mailbox.owner)
    return mailbox


@pytest.fixture
def clock(monkeypatch):
    """The instant the reminder handler's clock reports. `reminders.db_now` is the one reading quiet hours and the
    minimum gap decide from, so a test sets `clock.now` and the handler sees exactly that; None (the default) is the
    database's real clock. A test that read the clock itself to guess which hour the handler would see failed on main
    when the hour rolled over between the two readings (run 40987508161, 01:59:59 to 02:00:00 UTC).

    `clock.tomorrow(hour, minute, second)` is that UTC time on the day after the database's today: a fixed hour for the
    quiet-hours decision, and later than every timestamp the test has written, which the minimum-gap check subtracts
    from the handler's reading."""
    real = reminders.db_now

    class Clock:
        now = None

        @staticmethod
        def tomorrow(hour, minute=0, second=0):
            return datetime.combine(
                real().date() + timedelta(days=1),
                time(hour, minute, second),
                tzinfo=timezone.utc,
            )

    monkeypatch.setattr(reminders, "db_now", lambda: Clock.now or real())
    return Clock


def actions(question, kind="remind"):
    return list(
        PendingAction.objects.filter(
            kind=kind, input_ref__startswith=str(question.public_id)
        ).order_by("id")
    )


def states(question):
    return [
        (
            a.idempotency_key.rsplit(":", 1)[-1] if a.kind == "remind" else "escalate",
            a.status,
        )
        for a in PendingAction.objects.filter(
            kind__in=scheduling.REMINDER_KINDS,
            input_ref__startswith=str(question.public_id),
        ).order_by("id")
    ]


def fire(kind=None, *, collected_at=None):
    """Complete a collection pass, make every queued reminder due exactly at the new watermark, run the worker."""
    collect()
    watermark = MailboxCursor.objects.get().complete_through_at
    if collected_at:
        # Simulate a completed collection on the advanced clock. Use the
        # database clock for queue eligibility.
        MailboxCursor.objects.update(complete_through_at=collected_at)
    PendingAction.objects.filter(
        kind__in=[kind] if kind else scheduling.REMINDER_KINDS, status="queued"
    ).update(due_at=watermark)
    run_worker()


def mails(env, subject=None, prefix=None):
    """The automated mails the SMTP fake received, by exact subject or by subject prefix."""
    parsed = [env.server.parsed(i) for i in range(len(env.server.messages))]
    return [
        m
        for m in parsed
        if m["Auto-Submitted"] == "auto-generated"
        and (subject is None or m["Subject"] == subject)
        and (prefix is None or str(m["Subject"]).startswith(prefix))
    ]


def reminder_mails(env):
    """Reminders reply in the question's thread (bgl.7): `Re: ` plus the question mail's subject."""
    return mails(env, prefix="Re: ")


def paused(env, app=None):
    return AutomationPause.objects.filter(
        subject_type="application", subject_id=(app or env.app).public_ref
    ).exists()


# --- E1, E2: cadence, maximum, escalation -------------------------------------------------------------------


def test_p2_29_cadence_maximum_and_escalation_after_the_last_reminder(remind):
    question, _ = sent_question(remind)
    assert states(question) == [
        ("1", "queued")
    ]  # scheduled in the acceptance transaction (E1)
    fire()
    assert states(question) == [("1", "done"), ("2", "queued")]
    [mail] = reminder_mails(remind)
    assert (
        mail["Auto-Submitted"] == "auto-generated"
        and question.text in mail.get_content()
    )
    assert ApprovedMessage.objects.filter(kind="reminder").count() == 1
    fire()
    assert states(question) == [("1", "done"), ("2", "done"), ("escalate", "queued")]
    fire()
    assert states(question) == [("1", "done"), ("2", "done"), ("escalate", "done")]
    assert len(reminder_mails(remind)) == 2  # never more than the maximum
    assert (
        StaffItem.objects.filter(
            reason_code="escalate_unanswered", question_id=question.pk, status="open"
        ).count()
        == 1
    )
    assert ApplicationEvent.objects.filter(kind="question_unanswered").count() == 1
    fire()
    assert (
        len(reminder_mails(remind)) == 2
        and StaffItem.objects.filter(reason_code="escalate_unanswered").count() == 1
    )


def test_p2_29_quiet_hours_defer_to_their_end_and_the_minimum_gap_is_kept(
    remind, settings, clock
):
    question, _ = sent_question(remind)
    (
        settings.CATALYST_REMINDER_QUIET_START_HOUR,
        settings.CATALYST_REMINDER_QUIET_END_HOUR,
    ) = 1, 2
    clock.now = clock.tomorrow(
        1, 30
    )  # the handler reads an instant inside the period, half an hour before its end
    fire()
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        "quiet_hours",
        0,
    )
    # Deferred to the period's end: the ledger stamps due_at and updated_at from one transaction clock, so the
    # deferral is exactly the time the handler's reading left in the period.
    assert (
        action.due_at - action.updated_at == timedelta(minutes=30)
        and reminder_mails(remind) == []
    )
    clock.now = None  # the real clock again: the gap is measured from the real time the question was sent
    settings.CATALYST_REMINDER_QUIET_START_HOUR = (
        settings.CATALYST_REMINDER_QUIET_END_HOUR
    ) = 0
    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 7200
    fire()
    action.refresh_from_db()
    assert (action.status, action.last_error) == (
        "queued",
        "minimum_gap",
    ) and reminder_mails(remind) == []
    assert action.due_at > reminders.db_now() + timedelta(seconds=7000)


def test_p2_29_the_quiet_period_ends_on_the_handler_s_clock_not_on_an_earlier_reading(
    remind, settings, clock
):
    """The hour-boundary ordering of main run 40987508161 (e5faa02), made deterministic: the quiet window is derived
    from a clock reading at 01:59:59, then the handler reads 02:00:00. The last second of the period is quiet, and
    the reminder is deferred by exactly that second; the first second after it is not, and the reminder goes out."""
    question, _ = sent_question(remind)
    clock.now = clock.tomorrow(1, 59, 59)
    seen = reminders.db_now()
    (
        settings.CATALYST_REMINDER_QUIET_START_HOUR,
        settings.CATALYST_REMINDER_QUIET_END_HOUR,
    ) = seen.hour, seen.hour + 1
    fire()  # the handler reads the same 01:59:59: the period's last second
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        "quiet_hours",
        0,
    )
    assert (
        action.due_at - action.updated_at == timedelta(seconds=1)
        and reminder_mails(remind) == []
    )
    clock.now = clock.tomorrow(2, 0, 0)
    fire()  # the handler reads the first instant after the period, as it did on main
    assert (
        states(question) == [("1", "done"), ("2", "queued")]
        and len(reminder_mails(remind)) == 1
    )


@pytest.mark.parametrize(
    ("start", "end", "hour", "inside"),
    [
        (21, 7, 22, True),
        (21, 7, 3, True),
        (21, 7, 12, False),
        (8, 17, 8, True),
        (8, 17, 17, False),
        (5, 5, 5, False),
    ],
)
def test_p2_29_quiet_hours_wrap_midnight(settings, start, end, hour, inside):
    (
        settings.CATALYST_REMINDER_QUIET_START_HOUR,
        settings.CATALYST_REMINDER_QUIET_END_HOUR,
    ) = start, end
    assert (
        reminders.quiet_until(datetime(2026, 10, 13, hour, 30, tzinfo=timezone.utc))
        is not None
    ) is inside


# --- the watermark rule (4.1) ---------------------------------------------------------------------------------


def test_p2_28_a_reminder_waits_for_a_complete_collection_after_its_due_time(remind):
    question, _ = sent_question(remind)
    cursor = MailboxCursor.objects.get()
    MailboxCursor.objects.filter(pk=cursor.pk).update(
        complete_through_at=Now() - 2 * collector_freshness()
    )  # bbl.17: a collector really behind (beyond its freshness window), not one that is merely a poll behind the clock
    for attempt in (1, 2, 3):
        PendingAction.objects.filter(kind="remind").update(
            due_at=Now()
        )  # due after the last completed pass
        # A recent partial batch moves last_batch_at past the due time, but not the completed watermark.
        MailboxCursor.objects.filter(pk=cursor.pk).update(
            last_batch_at=Now() + timedelta(hours=1)
        )
        cursor.refresh_from_db()
        assert (
            cursor.complete_through_at
            < PendingAction.objects.get(kind="remind").due_at
            < cursor.last_batch_at
        )
        run_worker()
        [action] = actions(question)
        assert (action.status, action.last_error) == ("queued", "watermark_stale")
        assert StaffItem.objects.filter(reason_code="collector_stale").exists() is (
            attempt == 3
        )
    assert reminder_mails(remind) == []
    fire()  # a completed pass after the due time releases it
    assert states(question)[0] == ("1", "done") and len(reminder_mails(remind)) == 1


# --- E3: the projection, and the reminder race ----------------------------------------------------------------


def test_p2_04_a_pending_reply_holds_the_reminder_and_staff_outcomes_release_or_cancel_it(
    remind,
):
    question, message = sent_question(remind)
    remind.imap.deliver(reply(message))
    collect()
    assert states(question) == [
        ("1", "held")
    ]  # held, never cancelled, by the reply alone
    fire()
    assert states(question) == [("1", "held")] and reminder_mails(remind) == []
    run_worker()  # process_reply: the reply goes to staff
    received = processing.InboundMessage.objects.get()
    processing.confirm_question_outcome(
        received.pk, {question.pk: "partial"}, remind.operator
    )
    assert states(question) == [("1", "queued")]  # a partial answer keeps reminders
    fire()
    assert states(question)[:1] == [("1", "done")] and len(reminder_mails(remind)) == 1
    remind.imap.deliver(
        reply(
            ApprovedMessage.objects.get(kind="reminder"), body="The rest of my answer."
        )
    )
    collect()
    run_worker()
    assert states(question) == [("1", "done"), ("2", "held")]
    received = processing.InboundMessage.objects.order_by("-id").first()
    processing.confirm_question_outcome(
        received.pk, {question.pk: "satisfied"}, remind.operator
    )
    assert states(question) == [("1", "done"), ("2", "cancelled")]
    assert actions(question)[1].last_error == "question_satisfied"


def test_p2_04_a_reminder_claimed_while_a_reply_is_pending_is_held_by_the_handler(
    remind,
):
    question, message = sent_question(remind)
    remind.imap.deliver(reply(message))
    collect()
    PendingAction.objects.filter(kind="remind").update(
        status="queued"
    )  # the race: projection not yet seen
    fire()
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "held",
        "reply_pending",
        0,
    )
    assert reminder_mails(remind) == []


def test_p2_30_the_projection_never_revives_finished_actions_or_creates_reminders(
    remind,
):
    question, _ = sent_question(remind)
    [action] = actions(question)
    PendingAction.objects.filter(pk=action.pk).update(
        attempts=2
    )  # an exhaustion count the projection must keep
    for status in ("done", "failed", "uncertain", "cancelled"):
        PendingAction.objects.filter(pk=action.pk).update(status=status)
        for to in (
            "open",
            "reply_pending",
            "partially_answered",
            "satisfied",
            "withdrawn",
        ):
            assert scheduling.sync_reminders(question, to) == 0
        action.refresh_from_db()
        assert (action.status, action.attempts) == (status, 2)
    PendingAction.objects.filter(pk=action.pk).update(status="queued")
    for to in (
        "reply_pending",
        "open",
    ):  # held, then queued again: counts are never reset
        scheduling.sync_reminders(question, to)
        action.refresh_from_db()
        assert action.attempts == 2
    assert len(actions(question)) == 1  # only E1 creates reminders


def test_p2_35_a_late_reply_to_a_satisfied_question_changes_nothing(remind):
    question, message = sent_question(remind)
    remind.imap.deliver(reply(message))
    collect()
    run_worker()
    processing.confirm_question_outcome(
        processing.InboundMessage.objects.get().pk,
        {question.pk: "satisfied"},
        remind.operator,
    )
    remind.imap.deliver(reply(message, body="One more thing."))
    collect()
    run_worker()
    question.refresh_from_db()
    assert (
        question.status == "satisfied"
        and QuestionReplyLink.objects.filter(question=question).count() == 1
    )
    assert states(question) == [("1", "cancelled")]


# --- 3.3: withdrawal ------------------------------------------------------------------------------------------


def test_p2_50_withdrawal_effects(remind):
    question, message = sent_question(remind)
    other, _ = sent_question(remind, text="A second synthetic question?")
    remind.imap.deliver(reply(message))
    collect()
    run_worker()
    received = processing.InboundMessage.objects.get()
    StaffItem.objects.create(
        reason_code="escalate_unanswered",
        dedupe_key=f"question:{question.public_id}",
        application=remind.app,
        question_id=question.pk,
    )
    withdrawn = staff_actions.withdraw_question(
        question.pk, remind.operator, "asked_in_error", "synthetic note"
    )
    assert (
        withdrawn.status == "withdrawn"
        and withdrawn.withdrawn_by == f"user:{remind.operator.pk}"
    )
    assert withdrawn.withdrawn_reason == "asked_in_error: synthetic note"
    assert (
        states(question) == [("1", "cancelled")]
        and actions(question)[0].last_error == "question_withdrawn"
    )
    assert states(other) == [("1", "queued")]  # only that question's actions
    assert QuestionReplyLink.objects.get(question=question).state == "void_withdrawn"
    received.refresh_from_db()
    assert received.status == "awaiting_processing"  # the reply itself is never dropped
    assert PendingAction.objects.get(kind="interpret_reply").status == "cancelled"
    assert StaffItem.objects.get(reason_code="escalate_unanswered").status == "resolved"
    assert StaffItem.objects.get(reason_code="reply_needs_review").status == "open"
    assert ApplicationEvent.objects.filter(kind="question_withdrawn").count() == 1
    # A reply left with no pending link is closed through D4; withdrawal never counts as an answer.
    processing.close_reply_without_outcome(
        received.pk, remind.operator, reason="questions_withdrawn"
    )
    assert StaffItem.objects.get(reason_code="reply_needs_review").status == "resolved"
    assert (
        staff_actions.withdraw_question(
            question.pk, remind.operator, "asked_in_error"
        ).status
        == "withdrawn"
    )
    from correspondence.inbound import refresh_question_status

    assert (
        refresh_question_status(Question.objects.get(pk=question.pk)) == "withdrawn"
    )  # never reopened
    remind.imap.deliver(reply(message, body="A late answer."))
    collect()
    run_worker()
    assert (
        QuestionReplyLink.objects.filter(question=question).count() == 1
    )  # a late reply changes nothing (P2-35)
    with pytest.raises(Refused, match="unknown_withdrawal_reason"):
        staff_actions.withdraw_question(other.pk, remind.operator, "because")


def test_p2_50_a_satisfied_question_is_not_withdrawn(remind):
    question, message = sent_question(remind)
    remind.imap.deliver(reply(message))
    collect()
    run_worker()
    processing.confirm_question_outcome(
        processing.InboundMessage.objects.get().pk,
        {question.pk: "satisfied"},
        remind.operator,
    )
    with pytest.raises(Refused, match="question_already_satisfied"):
        staff_actions.withdraw_question(
            question.pk, remind.operator, "no_longer_needed"
        )


# --- F, E4: pause and resume ----------------------------------------------------------------------------------


def test_p2_05_a_pause_stops_every_automated_kind_and_resume_spreads_reminders_without_a_burst(
    remind, settings
):
    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 600
    first, _ = sent_question(remind)
    PendingAction.objects.filter(kind="remind").update(
        due_at=Now() - timedelta(days=1)
    )  # no gap pressure on q2
    second, _ = sent_question(remind, text="A second synthetic question?")
    staff_actions.pause(remind.app.pk, remind.operator, "synthetic pause for the test")
    assert staff_actions.pause(
        remind.app.pk, remind.operator, "a second pause changes nothing"
    ).reason.startswith("synthetic")
    third, queued = ask(remind, text="A third synthetic question?")
    fire()
    assert (
        reminder_mails(remind) == [] and len(remind.server.messages) == 2
    )  # nothing automated ran
    assert set(
        PendingAction.objects.filter(kind="remind").values_list("status", flat=True)
    ) == {"queued"}
    assert (
        PendingAction.objects.get(
            kind="send_message", input_ref=str(queued.send_ref)
        ).status
        == "queued"
    )
    statuses = {q.pk: q.status for q in Question.objects.all()}
    moved = staff_actions.resume(remind.app.pk, remind.operator, "back to normal")
    assert moved == 2 and not paused(remind)
    due = sorted(
        PendingAction.objects.filter(kind="remind").values_list("due_at", flat=True)
    )
    now = reminders.db_now()
    assert [round((d - now).total_seconds() / 60) for d in due] == [
        1,
        11,
    ]  # grace, then grace + 1 x gap
    assert {
        q.pk: q.status for q in Question.objects.all()
    } == statuses  # resume changes no question
    paused_event = ApplicationEvent.objects.get(kind="automation_paused")
    resumed_event = ApplicationEvent.objects.get(kind="automation_resumed")
    assert (
        paused_event.data["reason"] == "synthetic pause for the test"
    )  # kept after resume deletes the pause row
    assert (
        resumed_event.data["pause_reason"] == "synthetic pause for the test"
        and resumed_event.data["note"] == "back to normal"
    )
    assert (
        ApplicationEvent.objects.filter(
            kind="automation_pause_requested_while_paused"
        ).count()
        == 1
    )
    with pytest.raises(Refused, match="not_paused"):
        staff_actions.resume(remind.app.pk, remind.operator)
    run_worker()
    assert len(remind.server.messages) == 3  # the held-back question send goes out once


def test_p2_31_a_pause_during_a_running_reminder_and_resume_across_applications(
    remind, settings
):
    question, _ = sent_question(remind)
    collect()
    PendingAction.objects.filter(kind="remind").update(
        due_at=MailboxCursor.objects.get().complete_through_at
    )
    claim = ledger.claim_next(ledger.handlers())
    assert claim.kind == "remind"
    staff_actions.pause(
        remind.app.pk, remind.operator, "paused while the reminder runs"
    )
    reminders.SendReminder().run(claim)
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        "automation_paused",
        0,
    )
    assert ApprovedMessage.objects.filter(kind="reminder").count() == 0
    # A second application, paused too: resuming one never touches the other's reminders.
    other_app = verified_application(email="bob@example.test")
    remind.app, first_app = other_app, remind.app
    other_q, _ = sent_question(remind)
    staff_actions.pause(other_app.pk, remind.operator, "second application paused")
    PendingAction.objects.filter(kind="remind").update(
        due_at=Now() - timedelta(minutes=5)
    )
    staff_actions.resume(first_app.pk, remind.operator)
    mine, theirs = actions(question)[0], actions(other_q)[0]
    assert mine.due_at > reminders.db_now() and theirs.due_at < reminders.db_now()


# --- 3.4: staff messages --------------------------------------------------------------------------------------


def test_p2_11_a_confirmed_staff_message_is_sent_while_paused_and_nothing_automated_runs(
    remind,
):
    question, _ = sent_question(remind)
    staff_actions.pause(
        remind.app.pk, remind.operator, "staff take over this conversation"
    )
    draft = staff_actions.preview_staff_message(
        remind.app.pk,
        remind.operator,
        "About your application",
        "Hello, a synthetic note from staff.",
    )
    assert (
        draft.recipient == "ada@example.test"
        and ApprovedMessage.objects.filter(kind="staff_message").count() == 0
    )
    message = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, remind.operator
    )
    fire()
    message.refresh_from_db()
    assert message.disposition == "accepted_by_server"
    sent = remind.server.parsed(len(remind.server.messages) - 1)
    assert (
        sent["Subject"] == "About your application" and sent["Auto-Submitted"] is None
    )
    assert reminder_mails(remind) == [] and states(question) == [
        ("1", "queued")
    ]  # no reminder ran or was created
    assert paused(remind)  # a staff message never resumes automation
    assert (
        PendingAction.objects.get(input_ref=str(message.send_ref)).kind
        == "send_staff_message"
    )


@pytest.mark.parametrize(
    ("tamper", "code"),
    [
        ("digest", "digest_mismatch"),
        ("address", "recipient_no_longer_verified"),
        ("permission", None),
        ("twice", "draft_already_confirmed"),
        ("author", "only_the_author_confirms"),
        ("expired", "preview_expired"),
    ],
)
def test_p2_45_confirmation_refuses_any_change_since_the_preview(remind, tamper, code):
    draft = staff_actions.preview_staff_message(
        remind.app.pk, remind.operator, "Subject", "A synthetic body."
    )
    digest, user = draft.content_sha256, remind.operator
    if tamper == "digest":
        digest = "0" * 64
    elif tamper == "address":
        Application.objects.filter(pk=remind.app.pk).update(contact_verified_at=None)
    elif tamper == "permission":
        owner = remind.committed.connect("owner", autocommit=True)
        owner.execute("DELETE FROM accounts_user_groups WHERE user_id = %s", [user.pk])
        user = type(user).objects.get(pk=user.pk)
    elif tamper == "twice":
        staff_actions.confirm_staff_message(draft.pk, digest, user)
    elif tamper == "author":
        user = remind.decider
    elif tamper == "expired":
        owner = remind.committed.connect("owner", autocommit=True)
        owner.execute(
            "UPDATE correspondence_staffmessagedraft SET created_at = now() - interval '2 hours' WHERE id = %s",
            [draft.pk],
        )
    before = PendingAction.objects.filter(kind="send_staff_message").count()
    with pytest.raises(PermissionDenied if code is None else Refused, match=code):
        staff_actions.confirm_staff_message(draft.pk, digest, user)
    assert PendingAction.objects.filter(kind="send_staff_message").count() == before


@pytest.mark.parametrize(
    ("subject", "body", "code"),
    [
        (
            "Subject",
            "Use this link: http://catalyst.example.test/confirm/abc/",
            "confirmation_link",
        ),
        (
            "Subject",
            "Use http://catalyst.example.test/%63onfirm/abc/ instead",
            "confirmation_link",
        ),
        ("Subject", "nbsp\u0085 next line", "control_characters"),
        ("Subject", "password: hunter2-synthetic", "credential_like"),
        ("Subject", "key " + "A" * 48, "credential_like"),
        ("Line\nbreak", "Body", "control_characters"),
        ("Subject", "bidi ‮ text", "control_characters"),
        ("", "Body", "subject_and_body"),
    ],
)
def test_p2_45_content_checks_refuse_links_credentials_and_controls(
    remind, subject, body, code
):
    with pytest.raises(Refused, match=code):
        staff_actions.preview_staff_message(
            remind.app.pk, remind.operator, subject, body
        )
    assert StaffMessageDraft.objects.count() == 0


def test_p2_45_a_staff_message_cannot_reach_a_non_test_host(remind, settings):
    from config import guards

    settings.CATALYST_MAIL_HOST = "smtp.example.com"
    assert any("CATALYST_MAIL_HOST" in p for p in guards.mail_problems(settings))


# --- TEST-P2-52: the 2B.4 services need their roles ----------------------------------------------------------


def test_p2_52_each_2b4_service_needs_its_permission_and_a_superuser_is_refused(remind):
    question, _ = sent_question(remind)
    nobody = staff(remind, "nobody")
    root = staff(remind, "root", superuser=True)
    for user in (nobody, root):
        with pytest.raises(PermissionDenied):
            staff_actions.pause(remind.app.pk, user, "a long enough reason")
        with pytest.raises(PermissionDenied):
            staff_actions.resume(remind.app.pk, user)
        with pytest.raises(PermissionDenied):
            staff_actions.withdraw_question(question.pk, user, "asked_in_error")
        with pytest.raises(PermissionDenied):
            staff_actions.preview_staff_message(remind.app.pk, user, "Subject", "Body")
    with pytest.raises(Refused, match="pause_reason_too_short"):
        staff_actions.pause(remind.app.pk, remind.operator, "short")


# --- G4 to G7 -------------------------------------------------------------------------------------------------


def test_g4_g5_g6_reminder_health_reports_each_seeded_anomaly(remind, settings):
    question, _ = sent_question(remind)
    assert reminder_health()["anomalies"] == []
    PendingAction.objects.filter(kind="remind").update(due_at=Now() - timedelta(days=1))
    assert "overdue_reminders" in reminder_health()["anomalies"]
    PendingAction.objects.filter(kind="remind").update(status="held")
    assert "held_reminder_not_reply_pending" in reminder_health()["anomalies"]
    PendingAction.objects.filter(kind="remind").update(status="cancelled")
    assert "question_without_live_reminder" in reminder_health()["anomalies"]
    PendingAction.objects.filter(kind="remind").update(status="queued")
    Question.objects.filter(pk=question.pk).update(status="withdrawn")
    assert "live_reminder_on_withdrawn_question" in reminder_health()["anomalies"]
    staff_actions.pause(remind.app.pk, remind.operator, "seeded pause for G5")
    report = reminder_health()
    assert report["paused_applications"] == 1 and report["oldest_pause"] is not None


def test_g7_mail_behaviour_health(remind):
    _, message = sent_question(remind)
    for n in range(3):
        remind.imap.deliver(
            reply(message, headers=["Auto-Submitted: auto-replied"], body=f"away {n}")
        )
    collect()
    report = mail_behaviour_health()
    assert report["max_automatic_per_application"] == 3 and report["anomalies"] == [
        "automatic_mail_at_loop_threshold"
    ]
    assert (
        report["inbound_received_in_window"] == 3
        and report["automatic_unassociated"] == 0
    )


def test_resolving_an_escalation_needs_resolve_exception(remind):
    question, _ = sent_question(remind)
    fire()
    fire()
    fire()
    [item] = StaffItem.objects.filter(reason_code="escalate_unanswered")
    processing.resolve_exception(item.pk, "acknowledge", remind.operator)
    assert StaffItemResolution.objects.filter(item=item).exists()


# --- review fixes (QA, correspondence, security and monitoring reviews of PR #24) --------------------------


def test_e2_reminders_due_together_never_leave_in_a_burst(remind, settings):
    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 3600
    first, _ = sent_question(remind)
    second, _ = sent_question(remind, text="A second synthetic question?")
    owner = remind.committed.connect(
        "owner", autocommit=True
    )  # age the earlier mail past the gap
    owner.execute(
        "UPDATE correspondence_outboundmessage SET server_accepted_at = now() - interval '2 hours'"
    )
    with (
        owner.transaction()
    ):  # time travel only: the authorization is frozen for every role (9kg.1)
        owner.execute(
            "ALTER TABLE correspondence_approvedmessage DISABLE TRIGGER catalyst_approved_message_frozen"
        )
        owner.execute(
            "UPDATE correspondence_approvedmessage SET authorized_at = now() - interval '2 hours'"
        )
        owner.execute(
            "ALTER TABLE correspondence_approvedmessage ENABLE TRIGGER catalyst_approved_message_frozen"
        )
    fire()
    assert (
        len(reminder_mails(remind)) == 1
    )  # the second waits for the gap after the first is frozen
    deferred = [
        a
        for a in PendingAction.objects.filter(kind="remind")
        if a.last_error == "minimum_gap"
    ]
    assert len(deferred) == 1 and deferred[0].due_at > reminders.db_now() + timedelta(
        minutes=55
    )


def test_e2_a_frozen_reminder_send_follows_its_question(remind, settings):
    question, message = sent_question(remind)
    staff_actions.pause(remind.app.pk, remind.operator, "hold the reminder mail")
    collect()
    PendingAction.objects.filter(kind="remind").update(
        due_at=MailboxCursor.objects.get().complete_through_at
    )
    support.resume_pauses()
    reminders.SendReminder().run(
        ledger.claim_next(ledger.handlers())
    )  # frozen and queued, not yet sent
    send = PendingAction.objects.get(
        kind="send_message",
        input_ref=str(ApprovedMessage.objects.get(kind="reminder").send_ref),
    )
    PendingAction.objects.filter(pk=send.pk).update(
        due_at=Now() + timedelta(hours=1)
    )  # it waits (backoff, say)
    remind.imap.deliver(reply(message))
    collect()  # the reply arrives while the reminder mail waits
    PendingAction.objects.filter(pk=send.pk).update(due_at=Now())
    run_worker()
    send.refresh_from_db()
    assert (send.status, send.last_error) == (
        "queued",
        "reply_pending",
    ) and reminder_mails(remind) == []
    received = processing.InboundMessage.objects.get()
    processing.confirm_question_outcome(
        received.pk, {question.pk: "satisfied"}, remind.operator
    )
    PendingAction.objects.filter(pk=send.pk).update(due_at=Now())
    run_worker()
    send.refresh_from_db()
    assert (send.status, send.last_error) == (
        "cancelled",
        "question_satisfied",
    ) and reminder_mails(remind) == []


def test_dy7915_a_reminder_held_for_the_withdrawal_wait_is_decidable(
    remind, settings, monkeypatch
):
    """The wait-exceeded hold is not only for questions: a refused reminder waits on an open withdrawal, is held after the
    bound with one staff item, and staff can abandon it (the decision is for every kind)."""
    from django.apps import apps
    from django.utils import timezone as clock_module

    from tests.smtp_server import ScriptedSMTP

    settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS = (3600, 3600, 3600, 3600)
    _, _ = sent_question(remind)
    remind.use(ScriptedSMTP({"rcpt": [450, 250]}))
    fire()
    reminder = ApprovedMessage.objects.get(kind="reminder")
    sends = lambda: list(  # noqa: E731
        PendingAction.objects.filter(
            kind="send_message", input_ref=str(reminder.send_ref)
        ).order_by("id")
    )
    assert [a.status for a in sends()] == ["queued"] and remind.server.messages == []
    apps.get_model("provisioning", "WithdrawalConfirmation").objects.create(
        application=remind.app,
        recipient="ada@example.test",
        requested_by="staff:synthetic",
        state="sent",
    )

    class Later:
        now = staticmethod(lambda: clock_module.now() + timedelta(hours=25))

    monkeypatch.setattr(outbound, "timezone", Later)
    PendingAction.objects.filter(pk=sends()[0].pk).update(due_at=Now())
    run_worker()
    assert (sends()[0].status, sends()[0].last_error) == (
        "held",
        "withdrawal_wait_exceeded",
    )
    assert reminder_mails(remind) == []
    [item] = StaffItem.objects.filter(approved_message=reminder)
    assert item.reason_code == "send_withdrawal_wait_exceeded"
    staff_actions.decide_uncertain_send(reminder.pk, remind.decider, "abandon")
    reminder.refresh_from_db()
    assert reminder.disposition == "operator_abandoned"
    assert [a.status for a in sends()] == ["cancelled"]
    assert reminder_mails(remind) == []


def test_e2_an_unapproved_reminder_template_waits_for_staff_and_the_chain_survives(
    remind,
):
    question, _ = sent_question(remind)
    MessageTemplateVersion.objects.filter(template__key="question_reminder").update(
        status="retired"
    )
    fire()
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        "no_approved_reminder_template",
        0,
    )
    assert (
        StaffItem.objects.filter(reason_code="reminder_refused", status="open").count()
        == 1
    )
    # A retired version is final (9kg.1): the owner approves a new version instead.
    retired = MessageTemplateVersion.objects.get(template__key="question_reminder")
    successor = MessageTemplateVersion.objects.create(
        template=retired.template,
        version=2,
        subject=retired.subject,
        body_text=retired.body_text,
        variables=retired.variables,
        content_sha256=retired.content_sha256,
    )
    outbound.approve_template_version(successor.pk, remind.owner)
    fire()
    assert states(question)[0] == ("1", "done") and len(reminder_mails(remind)) == 1


def test_e1_a_released_reminder_waits_at_least_the_grace(remind):
    question, message = sent_question(remind)
    remind.imap.deliver(reply(message))
    collect()
    PendingAction.objects.filter(kind="remind").update(
        due_at=Now() - timedelta(days=1)
    )  # long overdue while held
    processing.confirm_question_outcome(
        processing.InboundMessage.objects.get().pk,
        {question.pk: "partial"},
        remind.operator,
    )
    [action] = actions(question)
    assert action.status == "queued" and action.due_at > reminders.db_now() + timedelta(
        seconds=50
    )


def test_e2_an_incomplete_cursor_makes_the_watermark_stale(remind):
    question, _ = sent_question(remind)
    collect()
    MailboxCursor.objects.create(
        mailbox_ref="applicants", folder="Other", state="ok"
    )  # never completed a pass
    PendingAction.objects.filter(kind="remind").update(
        due_at=MailboxCursor.objects.get(folder="INBOX").complete_through_at
    )
    run_worker()
    assert actions(question)[0].last_error == "watermark_stale"


def test_reconciliation_is_not_held_by_a_pause():
    from correspondence.outbound import ReconcileSend

    assert (
        ReconcileSend.automated is False
    )  # it sends nothing; an unknown staff send stays reconcilable


def test_g4_ignores_closed_applications_and_a_reminder_still_in_flight(remind):
    question, _ = sent_question(remind)
    PendingAction.objects.filter(kind="remind").update(status="done")
    ApprovedMessage.objects.create(
        kind="reminder",
        application=remind.app,
        recipient="ada@example.test",
        template_version=MessageTemplateVersion.objects.get(
            template__key="question_reminder"
        ),
        frozen_subject="s",
        frozen_body="b",
        content_sha256="0" * 64,
        authorized_by="test",
        authority="system_policy",
    )
    from correspondence.models import ApprovedMessageQuestion

    ApprovedMessageQuestion.objects.create(
        approved_message=ApprovedMessage.objects.get(kind="reminder"),
        question=question,
        purpose="reminder",
    )
    assert (
        "question_without_live_reminder" not in reminder_health()["anomalies"]
    )  # its mail is still in flight
    ApprovedMessage.objects.filter(kind="reminder").update(
        disposition="accepted_by_server"
    )
    assert "question_without_live_reminder" in reminder_health()["anomalies"]
    Application.objects.filter(pk=remind.app.pk).update(stage="closed")
    assert "question_without_live_reminder" not in reminder_health()["anomalies"]


def test_health_command_exit_codes(remind, monkeypatch):
    from django.core.management import call_command

    from correspondence import health
    from correspondence.management.commands import correspondence_health as command

    def broken():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(command, "send_health", broken)
    with pytest.raises(SystemExit) as exit_info:
        call_command("correspondence_health")
    assert (
        exit_info.value.code == 2
    )  # a failed check is never reported as a health anomaly
    assert health.send_health  # untouched


def test_p2_54_36_a_staff_message_and_a_reply_to_address_change_no_identity_and_no_recipient(
    remind,
):
    question, message = sent_question(remind)
    adoption = remind.app.adoptions.get().pk
    remind.imap.deliver(reply(message, headers=["Reply-To: elsewhere@example.test"]))
    collect()
    processing.confirm_question_outcome(
        processing.InboundMessage.objects.get().pk,
        {question.pk: "partial"},
        remind.operator,
    )
    draft = staff_actions.preview_staff_message(
        remind.app.pk, remind.operator, "Subject", "Body"
    )
    staff_actions.confirm_staff_message(draft.pk, draft.content_sha256, remind.operator)
    PendingAction.objects.filter(kind="remind").update(due_at=Now())
    fire()
    app = Application.objects.get(pk=remind.app.pk)
    assert (app.stage, app.contact_verified_at is not None, app.adoptions.get().pk) == (
        remind.app.stage,
        True,
        adoption,
    )
    assert {m["rcpts"][0] for m in remind.server.messages} == {
        "ada@example.test"
    }  # never Reply-To or From


def test_p2_50_withdrawal_cancels_held_reminders_and_the_escalation(remind):
    question, message = sent_question(remind)
    remind.imap.deliver(reply(message))
    collect()
    PendingAction.objects.create(
        kind="escalate_unanswered",
        subject_type="application",
        subject_id=remind.app.public_ref,
        input_ref=str(question.public_id),
        idempotency_key=scheduling.escalate_key(question),
        status="held",
    )
    assert {
        a.status
        for a in PendingAction.objects.filter(kind__in=scheduling.REMINDER_KINDS)
    } == {"held"}
    staff_actions.withdraw_question(question.pk, remind.operator, "no_longer_needed")
    assert set(
        PendingAction.objects.filter(kind__in=scheduling.REMINDER_KINDS).values_list(
            "status", "last_error"
        )
    ) == {("cancelled", "question_withdrawn")}


# --- GATE-P2 closeout (owner directive 2026-10-13) --------------------------------------------------------------


def test_p2_08_two_questions_in_separate_messages_a_partial_then_full_answer_touches_only_the_first(
    remind,
):
    first, first_message = sent_question(remind)
    second, _ = sent_question(remind, text="A second synthetic question?")
    second_reminder = actions(second)[0]
    remind.imap.deliver(reply(first_message, body="Part of the first answer."))
    collect()
    received = processing.InboundMessage.objects.get()
    processing.confirm_question_outcome(
        received.pk, {first.pk: "partial"}, remind.operator
    )
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.status, second.status) == ("partially_answered", "open")
    assert states(first) == [("1", "queued")] and states(second) == [("1", "queued")]
    assert (
        actions(second)[0].due_at == second_reminder.due_at
    )  # the second's reminder is untouched
    remind.imap.deliver(reply(first_message, body="The rest of the first answer."))
    collect()
    received = processing.InboundMessage.objects.order_by("-id").first()
    processing.confirm_question_outcome(
        received.pk, {first.pk: "satisfied"}, remind.operator
    )
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.status, second.status) == (
        "satisfied",
        "open",
    )  # only the first is satisfied
    assert states(first) == [("1", "cancelled")] and states(second) == [("1", "queued")]
    app = Application.objects.get(pk=remind.app.pk)
    assert app.stage == remind.app.stage  # no application-wide completion
    assert not StaffItem.objects.filter(question_id=second.pk).exists()
    assert QuestionReplyLink.objects.filter(question=second).count() == 0


# Reminder races (016 E2, E3, section 5) on separate connections. A controlled lock holder (an application-role
# session holding the application row) lets the reply ingestion and the reminder or send check queue in a
# chosen order; releasing it decides which commits first. No two coordinated sessions ever hold the same lock.


def _lock_holder(env):
    holder = env.committed.connect("app")
    holder.execute(
        "SELECT id FROM applications_application WHERE id = %s FOR UPDATE", [env.app.pk]
    )
    return holder


def _in_thread(env, errors, fn, *args):
    def run():
        try:
            fn(*args)
        except Exception as exc:  # a deadlock or any other error fails the test below
            errors.append(repr(exc))

    return env.committed.thread(run)


def _race(env, first, second):
    """Queue `first` then `second` behind the held application lock, release, and join both."""
    from tests.test_intake import wait_for_waiters

    monitor = env.committed.connect("app", autocommit=True)
    holder, errors = _lock_holder(env), []
    threads = [_in_thread(env, errors, first)]
    wait_for_waiters(monitor, 1)
    threads.append(_in_thread(env, errors, second))
    wait_for_waiters(monitor, 2)
    holder.rollback()  # releases the lock: the first waiter proceeds first
    for t in threads:
        t.join(timeout=60)
        assert not t.is_alive(), "a racing transaction did not finish"
    assert errors == []  # no deadlock, no error in either transaction


def _due_reminder(env):
    """Reminder 1 due exactly at a completed watermark, claimed now (so the collector cannot take it)."""
    collect()
    PendingAction.objects.filter(kind="remind").update(
        due_at=MailboxCursor.objects.get().complete_through_at
    )
    claim = ledger.claim_next({"remind": reminders.SendReminder()})
    assert claim is not None and claim.kind == "remind"
    return claim


def _collect_reply():
    collect()


def test_reminder_race_the_reply_commits_before_the_reminder_check_so_no_reminder(
    remind,
):
    question, message = sent_question(remind)
    claim = _due_reminder(remind)
    remind.imap.deliver(reply(message))
    _race(remind, _collect_reply, lambda: reminders.SendReminder().run(claim))
    question.refresh_from_db()
    [action] = actions(question)
    assert question.status == "reply_pending" and (
        action.status,
        action.last_error,
    ) == ("held", "reply_pending")
    assert (
        ApprovedMessage.objects.filter(kind="reminder").count() == 0
        and reminder_mails(remind) == []
    )


def test_reminder_race_the_reminder_check_commits_first_and_its_frozen_send_then_respects_the_reply(
    remind,
):
    question, message = sent_question(remind)
    claim = _due_reminder(remind)
    remind.imap.deliver(reply(message))
    _race(remind, lambda: reminders.SendReminder().run(claim), _collect_reply)
    question.refresh_from_db()
    assert question.status == "reply_pending"
    assert states(question) == [
        ("1", "done")
    ]  # authorized once; no second reminder was scheduled
    [frozen] = ApprovedMessage.objects.filter(kind="reminder")
    run_worker()
    send = PendingAction.objects.get(
        kind="send_message", input_ref=str(frozen.send_ref)
    )
    assert (send.status, send.last_error) == (
        "queued",
        "reply_pending",
    ) and reminder_mails(remind) == []
    processing.confirm_question_outcome(
        processing.InboundMessage.objects.get().pk,
        {question.pk: "satisfied"},
        remind.operator,
    )
    PendingAction.objects.filter(pk=send.pk).update(due_at=Now())
    run_worker()
    send.refresh_from_db()
    question.refresh_from_db()
    assert (
        question.status == "satisfied"
        and send.status == "cancelled"
        and reminder_mails(remind) == []
    )
    assert (
        states(question) == [("1", "done")]
        and ApprovedMessage.objects.filter(kind="reminder").count() == 1
    )


def _frozen_reminder_send(env):
    """A reminder already frozen with its send queued, then claimed now."""
    claim = _due_reminder(env)
    reminders.SendReminder().run(claim)
    frozen = ApprovedMessage.objects.get(kind="reminder")
    send_claim = ledger.claim_next({"send_message": outbound.SendMessage()})
    assert send_claim is not None and send_claim.input_ref == str(frozen.send_ref)
    return frozen, send_claim


def test_reminder_race_a_reply_committed_before_the_frozen_send_check_holds_the_mail(
    remind,
):
    question, message = sent_question(remind)
    frozen, send_claim = _frozen_reminder_send(remind)
    remind.imap.deliver(reply(message))
    _race(remind, _collect_reply, lambda: outbound.SendMessage().run(send_claim))
    send = PendingAction.objects.get(pk=send_claim.id)
    assert (send.status, send.last_error) == (
        "queued",
        "reply_pending",
    ) and reminder_mails(remind) == []
    assert states(question) == [("1", "done")]  # nothing new scheduled


def test_reminder_race_a_frozen_send_past_its_check_completes_once_and_later_reminders_respect_the_reply(
    remind,
):
    question, message = sent_question(remind)
    frozen, send_claim = _frozen_reminder_send(remind)
    remind.imap.deliver(reply(message))
    _race(remind, lambda: outbound.SendMessage().run(send_claim), _collect_reply)
    frozen.refresh_from_db()
    question.refresh_from_db()
    assert (
        frozen.disposition == "accepted_by_server" and len(reminder_mails(remind)) == 1
    )  # the authorized send, once
    assert question.status == "reply_pending"
    assert states(question) == [
        ("1", "done"),
        ("2", "held"),
    ]  # the next reminder exists and waits for the reply
    fire()
    assert len(reminder_mails(remind)) == 1 and states(question) == [
        ("1", "done"),
        ("2", "held"),
    ]


def test_p2_45_a_confirmed_staff_message_to_a_non_test_host_is_refused_before_any_connection(
    remind, settings, monkeypatch
):
    """The protection's boundary: transport.send refuses a host that is not a loopback literal or the named test
    host before opening a socket, so no credential, envelope or content can be transmitted. (The start-up
    guards refuse the same configuration earlier; here it is changed after start-up.)"""
    import socket

    draft = staff_actions.preview_staff_message(
        remind.app.pk, remind.operator, "Subject", "A synthetic body."
    )
    message = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, remind.operator
    )
    before = list(remind.server.commands)
    settings.CATALYST_MAIL_HOST = "smtp.example.com"
    opened = []
    real = socket.create_connection
    monkeypatch.setattr(
        socket, "create_connection", lambda *a, **k: opened.append(a) or real(*a, **k)
    )
    run_worker()
    message.refresh_from_db()
    assert (
        opened == [] and remind.server.commands == before
    )  # no connection, so no AUTH, MAIL or DATA
    assert message.disposition == "transport_blocked"
    assert (
        StaffItem.objects.filter(
            approved_message=message, reason_code="smtp_transport_blocked"
        ).count()
        == 1
    )


# --- bgl.7: the first-generation follow-up cadence (034 rows 20 and 21) ------------------------------------------------

LAPSE_SUBJECT = "Your application"


def lapse_template(env):
    """The `lapse_note` placeholder, re-seeded if the test reset truncated the migration's row, approved by the owner."""
    version = MessageTemplateVersion.objects.filter(
        template__key="lapse_note", version=1
    ).first()
    if version is None:
        LAPSE_MIGRATION.create_template(MessageTemplate, MessageTemplateVersion)
        version = MessageTemplateVersion.objects.get(
            template__key="lapse_note", version=1
        )
    return outbound.approve_template_version(version.pk, env.owner)


@pytest.fixture
def parity(remind, settings):
    """`remind` at the first-generation cadence: one reminder after five business days, the lapse after ten quiet ones,
    approved closing wording, and the application waiting in `awaiting_answers` (the stage a question lapses from)."""
    settings.CATALYST_REMINDER_MAX = 1
    settings.CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS = 5
    settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS = 10
    lapse_template(remind)
    Application.objects.filter(pk=remind.app.pk).update(stage="awaiting_answers")
    remind.app.refresh_from_db()
    return remind


def lapse_actions():
    return list(PendingAction.objects.filter(kind="lapse").order_by("id"))


def stage(env):
    return Application.objects.get(pk=env.app.pk).stage


def test_bgl7_one_reminder_five_business_days_on_in_the_questions_thread_then_the_escalation_and_the_lapse(
    parity,
):
    question, message = sent_question(parity)
    [action] = actions(question)
    # Scheduled in the acceptance transaction from the database clock: midnight UTC of the fifth business day on.
    assert action.due_at == business_days.after(
        action.created_at, 5
    ) and action.due_at.time() == time(0, 0)
    assert business_days.business_days_between(action.created_at, action.due_at) == 5
    run_worker()  # not due yet: the claim rule leaves it where it is
    assert states(question) == [("1", "queued")] and reminder_mails(parity) == []
    fire()
    [mail] = reminder_mails(parity)
    assert mail["Subject"] == f"Re: {QUESTION_SUBJECT}"
    assert (
        mail["In-Reply-To"]
        == mail["References"]
        == outbound.message_id(message.send_ref)
    )
    reminder = ApprovedMessage.objects.get(kind="reminder")
    assert (
        reminder.frozen_subject == f"Re: {QUESTION_SUBJECT}"
        and reminder.disposition == "accepted_by_server"
    )
    assert (
        canonical_digest(reminder.frozen_subject, reminder.frozen_body)
        == reminder.content_sha256
    )
    # After the one reminder: the staff escalation as before, and the lapse ten business days on, both from that acceptance.
    assert states(question) == [("1", "done"), ("escalate", "queued")]
    [lapse] = lapse_actions()
    assert (
        lapse.input_ref == f"question:{question.public_id}" and lapse.status == "queued"
    )
    assert lapse.due_at == business_days.after(lapse.created_at, 10)
    fire()  # the escalation; the lapse is not touched by `fire` and not due
    assert (
        states(question) == [("1", "done"), ("escalate", "done")]
        and len(reminder_mails(parity)) == 1
    )
    assert (
        StaffItem.objects.filter(
            reason_code="escalate_unanswered", question_id=question.pk, status="open"
        ).count()
        == 1
    )
    fire()
    assert (
        len(reminder_mails(parity)) == 1
        and lapse_actions()[0].status == "queued"
        and stage(parity) == "awaiting_answers"
    )


def test_bgl7_the_lapse_falls_exactly_at_ten_quiet_business_days_moves_the_stage_and_sends_one_note_in_the_thread(
    parity,
):
    question, _ = sent_question(parity)
    fire()
    reminder = ApprovedMessage.objects.get(kind="reminder")
    [lapse] = lapse_actions()
    PendingAction.objects.filter(pk=lapse.pk).update(
        due_at=Now() + timedelta(seconds=60)
    )  # not yet due
    run_worker()
    lapse.refresh_from_db()
    assert (
        lapse.status == "queued"
        and stage(parity) == "awaiting_answers"
        and mails(parity, LAPSE_SUBJECT) == []
    )
    fire(
        kind="lapse"
    )  # due at the completed-collection watermark: quiet is proven, not assumed
    assert stage(parity) == "lapsed"
    [moved] = ApplicationEvent.objects.filter(kind="application_lapsed")
    assert moved.data == {
        "from": "awaiting_answers",
        "to": "lapsed",
        "trigger": f"question:{question.public_id}",
    }
    [note] = ApprovedMessage.objects.filter(kind="lapse_note")
    assert (
        note.disposition == "accepted_by_server"
        and note.frozen_subject == LAPSE_SUBJECT
    )
    assert (
        "PLACEHOLDER" in note.frozen_body
        and parity.app.display_name in note.frozen_body
    )
    [mail] = mails(parity, LAPSE_SUBJECT)
    assert (
        mail["In-Reply-To"]
        == mail["References"]
        == outbound.message_id(reminder.send_ref)
    )  # the last thing we said
    lapse.refresh_from_db()
    assert lapse.status == "done"
    # A second run changes nothing: the action is finished, and a replayed claim would find the stage already lapsed.
    fire(kind="lapse")
    run_worker()
    assert ApprovedMessage.objects.filter(kind="lapse_note").count() == 1
    assert (
        ApplicationEvent.objects.filter(kind="application_lapsed").count() == 1
        and len(mails(parity, LAPSE_SUBJECT)) == 1
    )
    # Lapsed is open, not closed: the email key is still held, so a second open application is refused.
    assert Application.objects.filter(email_key=parity.app.email_key).count() == 1
    with pytest.raises(Exception):
        with transaction.atomic():
            Application.objects.create(
                email=parity.app.email,
                email_key=parity.app.email_key,
                display_name="Again",
            )


def test_bgl7_a_replayed_lapse_on_an_already_lapsed_application_cancels_itself(parity):
    """The one-writer rule under a retry: a second lapse action for the same application (the signing trigger, or a
    duplicate from a restore) finds the stage already lapsed and ends cancelled without a second note."""
    question, _ = sent_question(parity)
    fire()
    fire(kind="lapse")
    assert stage(parity) == "lapsed"
    scheduling.create_action(
        "lapse",
        f"lapse:question:{uuid.uuid4()}",
        parity.app.public_ref,
        f"question:{question.public_id}",
        Now(),
    )
    run_worker()
    assert [a.status for a in lapse_actions()] == ["done", "cancelled"]
    assert (
        lapse_actions()[1].last_error == "already_lapsed"
        and ApprovedMessage.objects.filter(kind="lapse_note").count() == 1
    )


def test_bgl7_a_trusted_reply_reopens_a_lapsed_application_to_the_stage_it_lapsed_from(
    parity,
):
    question, message = sent_question(parity)
    fire()
    fire(kind="lapse")
    assert stage(parity) == "lapsed"
    parity.imap.deliver(
        reply(message, body="Sorry for the silence; here is my answer.")
    )
    collect()
    assert stage(parity) == "awaiting_answers"
    [reopened] = ApplicationEvent.objects.filter(kind="application_reopened")
    assert (
        reopened.data["from"] == "lapsed" and reopened.data["to"] == "awaiting_answers"
    )
    assert (
        reopened.data["trigger"].startswith("reply:")
        and reopened.actor_type == "applicant"
    )
    question.refresh_from_db()
    assert (
        question.status == "reply_pending"
    )  # the normal loop continues: staff decide the outcome
    assert (
        lapse_actions()[0].status == "done"
    )  # the finished lapse is never revived; one chain, one note
    collect()
    assert ApplicationEvent.objects.filter(kind="application_reopened").count() == 1


def test_bgl7_quiet_hours_hold_the_closing_note_and_a_pending_reply_holds_the_lapse(
    parity, settings, clock
):
    question, message = sent_question(parity)
    fire()
    (
        settings.CATALYST_REMINDER_QUIET_START_HOUR,
        settings.CATALYST_REMINDER_QUIET_END_HOUR,
    ) = 1, 2
    clock.now = clock.tomorrow(1, 30)
    fire(kind="lapse")
    [lapse] = lapse_actions()
    assert (lapse.status, lapse.last_error, lapse.attempts) == (
        "queued",
        "quiet_hours",
        0,
    )
    assert (
        lapse.due_at - lapse.updated_at == timedelta(minutes=30)
        and stage(parity) == "awaiting_answers"
    )
    clock.now = None
    settings.CATALYST_REMINDER_QUIET_START_HOUR = (
        settings.CATALYST_REMINDER_QUIET_END_HOUR
    ) = 0
    parity.imap.deliver(reply(message))  # a reply arrives before the lapse runs again
    collect()
    lapse.refresh_from_db()
    assert (lapse.status, lapse.last_error) == (
        "held",
        "reply_pending",
    )  # E3 covers the lapse as it covers reminders
    fire(kind="lapse")
    assert (
        stage(parity) == "awaiting_answers"
        and ApprovedMessage.objects.filter(kind="lapse_note").count() == 0
    )
    processing.confirm_question_outcome(
        QuestionReplyLink.objects.get(question=question).inbound_message_id,
        {question.pk: "satisfied"},
        parity.operator,
    )
    lapse.refresh_from_db()
    assert (lapse.status, lapse.last_error) == ("cancelled", "question_satisfied")


def test_bgl7_a_pause_holds_the_lapse_and_a_resume_starts_the_ten_quiet_days_again(
    parity, settings, clock
):
    question, _ = sent_question(parity)
    fire()
    staff_actions.pause(
        parity.app.pk, parity.operator, "Checking the applicant's details first"
    )
    fire(
        kind="lapse"
    )  # fell due during the pause: an automated kind is never claimed while paused
    [lapse] = lapse_actions()
    assert lapse.status == "queued" and stage(parity) == "awaiting_answers"
    PendingAction.objects.filter(pk=lapse.pk).update(due_at=Now() - timedelta(days=1))
    staff_actions.resume(parity.app.pk, parity.operator, "Details checked, carry on")
    lapse.refresh_from_db()
    grace = timedelta(seconds=settings.CATALYST_REMINDER_RESUME_GRACE_SECONDS)
    assert lapse.due_at - reminders.db_now() > grace - timedelta(
        seconds=5
    )  # E4: no closing note right after a resume
    run_worker()
    fire(kind="lapse")  # the grace has passed, the ten quiet days have not
    lapse.refresh_from_db()
    assert (lapse.status, lapse.last_error, lapse.attempts) == (
        "queued",
        "hold_ended",
        0,
    )
    resumed = parity.app.events.get(kind="automation_resumed").occurred_at
    assert lapse.due_at - business_days.after(resumed, 10) < timedelta(minutes=1)
    assert (
        stage(parity) == "awaiting_answers"
        and not ApprovedMessage.objects.filter(kind="lapse_note").exists()
    )
    clock.now = resumed + timedelta(days=16)
    fire(kind="lapse", collected_at=clock.now)
    assert (
        stage(parity) == "lapsed"
        and ApprovedMessage.objects.filter(kind="lapse_note").count() == 1
    )


def test_bgl7_without_approved_closing_wording_the_lapse_waits_with_one_staff_item(
    remind, settings
):
    settings.CATALYST_REMINDER_MAX = 1
    settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS = 10
    Application.objects.filter(pk=remind.app.pk).update(stage="awaiting_answers")
    question, _ = sent_question(remind)
    fire()
    for _ in range(2):
        fire(kind="lapse")
        [lapse] = lapse_actions()
        assert (lapse.status, lapse.last_error, lapse.attempts) == (
            "queued",
            "no_approved_lapse_note_template",
            0,
        )
        assert (
            StaffItem.objects.filter(
                reason_code="lapse_note_refused", status="open"
            ).count()
            == 1
        )
    assert (
        stage(remind) == "awaiting_answers"
        and not ApprovedMessage.objects.filter(kind="lapse_note").exists()
    )
    lapse_template(remind)  # the owner approves: the next look lapses
    fire(kind="lapse")
    assert (
        stage(remind) == "lapsed"
        and ApprovedMessage.objects.filter(kind="lapse_note").count() == 1
    )


def test_bgl7_a_zero_business_day_interval_keeps_the_seconds_cadence_and_a_zero_lapse_never_lapses(
    remind,
):
    """What staging keeps with CATALYST_REMINDER_MAX=2 CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS=0 (the `remind` fixture)."""
    question, _ = sent_question(remind)
    [action] = actions(question)
    assert action.due_at - action.created_at == timedelta(seconds=3600)
    fire()
    fire()
    assert (
        states(question) == [("1", "done"), ("2", "done"), ("escalate", "queued")]
        and lapse_actions() == []
    )


def test_bgl7_the_lapse_handler_is_registered_redeliverable_and_automated_and_the_defaults_are_the_first_generations():
    import os

    handler = ledger.handlers()["lapse"]
    assert (
        type(handler).__name__ == "Lapse"
        and handler.automated
        and handler.redeliverable
    )
    # The shipped defaults (config/settings.py) are the first-generation production cadence, unless this environment set
    # its own values (none of these is set by compose.yaml).
    for name, default in (
        ("CATALYST_REMINDER_MAX", 1),
        ("CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS", 5),
        ("CATALYST_LAPSE_AFTER_BUSINESS_DAYS", 10),
        ("CATALYST_SIGNING_REMINDER_MAX", 1),
        ("CATALYST_SIGNING_REMINDER_BUSINESS_DAYS", 5),
    ):
        assert (
            name in os.environ
            or getattr(__import__("config.settings", fromlist=[name]), name) == default
        ), name


# --- bbl.18.5 (004 J-08, 016 section 5): a person's reply that no question link owns still holds the reminder ------


def test_bbl18_5_question_reminder_holds_for_unlinked_human_reply(remind):
    from correspondence.models import InboundMessage

    question, _ = sent_question(remind)
    message = InboundMessage.objects.create(
        application=remind.app,
        mailbox_ref="applicants",
        derived_text="A question of my own.",
        derived_text_sha256="1" * 64,
        classification="human",
        trust_decision="trusted",
        status="awaiting_processing",
        from_matches_verified_address=True,
    )
    assert not QuestionReplyLink.objects.filter(
        inbound_message=message
    ).exists()  # not a reply to the question
    fire()
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        "human_reply_pending",
        0,
    )
    assert (
        reminder_mails(remind) == []
        and ApprovedMessage.objects.filter(kind="reminder").count() == 0
    )
    fire()
    held = ApplicationEvent.objects.filter(
        application=remind.app, kind=reminders.HELD_FOR_PERSON
    )
    assert (
        held.count() == 1 and held.get().data["reason"] == "human_reply_pending"
    )  # one event for the episode
    InboundMessage.objects.filter(pk=message.pk).update(status="processed")
    fire()
    assert states(question)[0] == ("1", "done") and len(reminder_mails(remind)) == 1


def test_bbl18_5_question_reminder_holds_for_open_reserved_item_but_the_staff_escalation_does_not(
    remind,
):
    """A reserved item holds mail to the applicant; the internal staff escalation (mail=False) never waits for one."""
    from correspondence.staff_items import open_item, resolve_item

    question, _ = sent_question(remind)
    item = open_item(
        "reply_needs_review",
        "inbound:00000000-0000-0000-0000-00000000bb20",
        application=remind.app,
    )
    fire()
    [action] = actions(question)
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        "reserved_item_open",
        0,
    )
    assert reminder_mails(remind) == []
    # the escalation row, made due, is decided without the hold
    escalate = PendingAction.objects.create(
        kind="escalate_unanswered",
        subject_type="application",
        subject_id=remind.app.public_ref,
        input_ref=str(question.public_id),
        idempotency_key=f"escalate_unanswered:synthetic:{question.public_id}",
    )
    decision = reminders.EscalateUnanswered().decide(
        types.SimpleNamespace(
            id=escalate.pk,
            subject_id=remind.app.public_ref,
            input_ref=str(question.public_id),
            kind="escalate_unanswered",
            final=False,
        )
    )
    assert decision.reason != "reserved_item_open"
    resolve_item(item, code="answered", actor_ref="synthetic-staff")
    fire()
    assert states(question)[0] == ("1", "done") and len(reminder_mails(remind)) == 1


# --- bbl.17: a healthy collector never blocks a reminder; a collector really behind still does --------------------


@pytest.fixture
def poll(settings):
    """The shipped collector cadence (a 60 s poll, a stale factor of 3: a 180 s window), whatever the test settings say."""
    settings.CATALYST_MAIL_POLL_SECONDS = 60
    settings.CATALYST_MAIL_COLLECTOR_STALE_FACTOR = 3
    return settings


def claim_at_due(clock, *, watermark_before_due=40, lag=3, kind=None):
    """Run one pass, then make the queued reminder-chain actions (all, or of `kind`) due one second ago and claim them the
    way a worker does: the handler's clock reads `lag` seconds after the due time T, and every cursor's completed watermark
    is `watermark_before_due` seconds before T (a healthy 60 s poll leaves the last completed pass start about 40 s back).
    The row is therefore claimed after its due time and before any later pass has completed, the production shape that
    `fire()` (due exactly at the watermark) hides."""
    collect()
    rows = PendingAction.objects.filter(
        kind__in=[kind] if kind else scheduling.REMINDER_KINDS, status="queued"
    )
    rows.update(due_at=Now() - timedelta(seconds=1))
    due = rows.order_by("id").values_list("due_at", flat=True).first()
    MailboxCursor.objects.update(
        complete_through_at=due - timedelta(seconds=watermark_before_due)
    )
    clock.now = due + timedelta(seconds=lag)
    run_worker()
    clock.now = None


def collector_stale_items():
    return StaffItem.objects.filter(reason_code="collector_stale")


def test_bbl17_healthy_collector_does_not_defer_a_reminder_claimed_at_its_due_time(
    remind, clock, poll
):
    """Due at T, claimed at T+3 s, the last completed pass started at T-40 s: the collector is healthy, so the reminder goes."""
    question, _ = sent_question(remind)
    claim_at_due(clock, watermark_before_due=40, lag=3)
    assert states(question)[0] == ("1", "done")
    assert len(reminder_mails(remind)) == 1
    assert not collector_stale_items().exists()
    assert actions(question)[0].last_error != "watermark_stale"


def test_bbl17_retry_chain_never_opens_collector_stale_with_a_pass_every_poll(
    remind, clock, poll
):
    # The deferral chain of production, as arithmetic: each deferral moves the due time to the claim plus the retry, the
    # collector completes a 20 s pass every 60 s, and the row is claimed 3 s after it falls due. The watermark (a pass
    # start) is always before the due time (so the old comparison was stale on every claim) and always inside the window.
    collect()
    base = reminders.db_now()
    due = base
    for _ in range(8):
        claim = due + timedelta(seconds=3)
        offset = (claim - base).total_seconds()
        start = base + timedelta(seconds=7 + 60 * int((offset - 7 - 20) // 60))
        MailboxCursor.objects.update(complete_through_at=start)
        assert (
            start < due
        )  # `watermark < due_at`: what the retired comparison called stale
        assert not reminders.collection_stale(due, claim)
        due = claim + timedelta(seconds=600)
    # And the whole chain end to end, a pass before every claim: both reminders and the escalation, no item, no deferral.
    question, _ = sent_question(remind)
    for expected in (
        [("1", "done"), ("2", "queued")],
        [("1", "done"), ("2", "done"), ("escalate", "queued")],
        [("1", "done"), ("2", "done"), ("escalate", "done")],
    ):
        collect()
        PendingAction.objects.filter(
            kind__in=scheduling.REMINDER_KINDS, status="queued"
        ).update(due_at=Now())  # due after the pass that just started
        run_worker()
        assert states(question) == expected
    assert not collector_stale_items().exists()
    assert not PendingAction.objects.filter(last_error="watermark_stale").exists()


def test_bbl17_a_collector_behind_the_window_still_defers_opens_one_item_at_the_bound_and_keeps_waiting(
    remind, clock, poll
):
    question, _ = sent_question(remind)
    [row] = actions(question)
    assert row.max_attempts == 3
    for attempt in (1, 2):  # the bound is the third look: the first two queue no item
        claim_at_due(clock, watermark_before_due=3600)
        [row] = actions(question)
        assert (row.status, row.last_error, row.attempts) == (
            "queued",
            "watermark_stale",
            attempt,
        )
        assert not collector_stale_items().exists()
    claim_at_due(
        clock, watermark_before_due=3600
    )  # the final look: one item, attempt refunded
    [row] = actions(question)
    assert (row.status, row.last_error, row.attempts) == (
        "queued",
        "watermark_stale",
        2,
    )
    [item] = collector_stale_items()
    assert item.dedupe_key == f"remind:{question.public_id}:1"
    assert item.pending_action_id == row.pk
    claim_at_due(
        clock, watermark_before_due=3600
    )  # more claims while it stays behind: still one item, still waiting
    claim_at_due(clock, watermark_before_due=3600)
    assert collector_stale_items().count() == 1
    assert states(question)[0] == ("1", "queued") and reminder_mails(remind) == []
    fire()  # a completed pass releases it: exactly one reminder
    assert states(question)[0] == ("1", "done")
    assert len(reminder_mails(remind)) == 1
    assert ApprovedMessage.objects.filter(kind="reminder").count() == 1


def test_bbl17_window_boundary(remind, poll):
    """The oldest watermark must reach the earlier of the due time and the collector's own window before the claim."""
    collect()
    window = collector_freshness()
    assert window == timedelta(
        seconds=180
    )  # 60 s poll times the stale factor of 3: health's definition
    now = reminders.db_now()
    due = now - timedelta(seconds=3)

    def stale(watermark, due_at=due):
        MailboxCursor.objects.update(complete_through_at=watermark)
        return reminders.collection_stale(due_at, now)

    assert stale(now - window) is False  # exactly at the window
    assert stale(now - window - timedelta(seconds=1)) is True  # one second beyond it
    assert stale(now - window + timedelta(seconds=1)) is False
    early = now - timedelta(
        seconds=600
    )  # a due time older than the window: the due time is the bar
    assert stale(early, due_at=early) is False
    assert stale(early - timedelta(seconds=1), due_at=early) is True
    # a call without a claim time reads the database clock
    MailboxCursor.objects.update(complete_through_at=Now())
    assert (
        reminders.collection_stale(reminders.db_now() - timedelta(seconds=1)) is False
    )
    MailboxCursor.objects.update(complete_through_at=Now() - timedelta(hours=1))
    assert reminders.collection_stale(reminders.db_now() - timedelta(seconds=1)) is True


def test_bbl17_a_never_completed_or_second_cursor_keeps_the_watermark_stale(
    remind, clock, poll
):
    question, _ = sent_question(remind)
    collect()
    MailboxCursor.objects.create(
        mailbox_ref="applicants",
        folder="Other",
        state="ok",
        complete_through_at=Now() - timedelta(hours=1),
    )  # a second cursor with an old watermark: the MIN rule
    due = reminders.db_now() - timedelta(seconds=1)
    assert reminders.collection_stale(due, reminders.db_now()) is True
    PendingAction.objects.filter(kind="remind").update(
        due_at=Now() - timedelta(seconds=1)
    )
    run_worker()
    assert actions(question)[0].last_error == "watermark_stale"
    MailboxCursor.objects.filter(folder="Other").update(complete_through_at=Now())
    assert reminders.collection_stale(due, reminders.db_now()) is False
    MailboxCursor.objects.filter(folder="Other").update(
        complete_through_at=None, state="resync"
    )  # resyncing and never completed: stale however fresh the other watermark is
    assert reminders.collection_stale(due, reminders.db_now()) is True


def test_bbl17_escalation_judges_the_collector_by_its_window_too(remind, clock, poll):
    question, _ = sent_question(remind)
    fire()
    fire()
    assert states(question)[2] == ("escalate", "queued")
    claim_at_due(
        clock, kind="escalate_unanswered"
    )  # healthy: due T, claimed T+3 s, watermark T-40 s
    assert states(question)[2] == ("escalate", "done")
    assert StaffItem.objects.filter(
        reason_code="escalate_unanswered", dedupe_key=f"question:{question.public_id}"
    ).exists()
    assert not collector_stale_items().exists()


def test_bbl17_escalation_behind_the_window_opens_one_item_at_the_bound(
    remind, clock, poll
):
    question, _ = sent_question(remind)
    fire()
    fire()
    for _ in range(4):
        claim_at_due(clock, kind="escalate_unanswered", watermark_before_due=3600)
    [escalation] = actions(question, "escalate_unanswered")
    assert (escalation.status, escalation.last_error) == ("queued", "watermark_stale")
    [item] = collector_stale_items()
    assert item.dedupe_key == f"escalate_unanswered:{question.public_id}"
    fire()
    assert states(question)[2] == ("escalate", "done")


def test_bbl17_lapse_is_not_blocked_by_a_healthy_collector(parity, clock, poll):
    question, _ = sent_question(parity)
    fire()
    claim_at_due(clock, kind="lapse", watermark_before_due=40, lag=3)
    assert stage(parity) == "lapsed"
    assert len(mails(parity, LAPSE_SUBJECT)) == 1
    assert not collector_stale_items().exists()


def test_bbl17_lapse_behind_the_window_defers_and_opens_one_item_at_the_bound(
    parity, clock, poll
):
    question, _ = sent_question(parity)
    fire()
    for attempt in (1, 2, 3, 4):
        claim_at_due(clock, kind="lapse", watermark_before_due=3600)
        [lapse] = lapse_actions()
        assert (lapse.status, lapse.last_error) == ("queued", "watermark_stale")
        assert collector_stale_items().count() == (0 if attempt < 3 else 1)
    assert stage(parity) == "awaiting_answers" and mails(parity, LAPSE_SUBJECT) == []
    assert (
        collector_stale_items().get().dedupe_key
        == f"lapse:question:{question.public_id}"
    )
    fire(kind="lapse")  # a completed pass releases it
    assert stage(parity) == "lapsed" and len(mails(parity, LAPSE_SUBJECT)) == 1


def test_bbl17_a_person_owed_hold_burns_no_attempt_and_opens_no_stale_item(
    remind, clock, poll
):
    from correspondence.models import InboundMessage

    question, _ = sent_question(remind)
    message = InboundMessage.objects.create(
        application=remind.app,
        mailbox_ref="applicants",
        derived_text="A question of my own.",
        derived_text_sha256="1" * 64,
        classification="human",
        trust_decision="trusted",
        status="awaiting_processing",
        from_matches_verified_address=True,
    )
    for _ in range(
        4
    ):  # more looks than the bound, the collector behind the window each time
        claim_at_due(clock, watermark_before_due=3600)
        [action] = actions(question)
        assert (action.status, action.last_error, action.attempts) == (
            "queued",
            "human_reply_pending",
            0,
        )
    assert not collector_stale_items().exists()
    InboundMessage.objects.filter(pk=message.pk).update(status="processed")
    claim_at_due(
        clock, watermark_before_due=3600
    )  # the hold is gone: now the stale collector is what waits
    assert actions(question)[0].last_error == "watermark_stale"


def test_bbl17_an_open_collector_stale_item_does_not_hold_the_reminder_it_blocked(
    remind, clock, poll
):
    from correspondence.staff_items import person_owed

    question, _ = sent_question(remind)
    for _ in range(3):
        claim_at_due(clock, watermark_before_due=3600)
    [item] = collector_stale_items()
    assert item.status == "open"
    assert person_owed(remind.app) == (
        "",
        "",
    )  # internal-only: not a reason to hold the case
    claim_at_due(clock, watermark_before_due=40)  # the collector is healthy again
    assert states(question)[0] == ("1", "done")
    assert len(reminder_mails(remind)) == 1
    item.refresh_from_db()
    assert item.status == "open"  # settling it is the resolver's job, not the handler's


# --- bbl.25.10: the shorter times of the owner's decision of December 21, 2026, for what starts after the switch only


def moment(**away) -> str:
    return (reminders.db_now() + timedelta(**away)).isoformat()


def test_bbl25_10_a_question_asked_after_the_switch_has_the_shorter_times(
    parity, settings, clock
):
    settings.CATALYST_SHORTER_TIMES_FROM = moment(minutes=-5)
    question, _ = sent_question(parity)
    [action] = actions(question)
    assert action.due_at == business_days.after(action.created_at, 3)
    fire()
    escalation = PendingAction.objects.get(kind="escalate_unanswered")
    assert escalation.due_at == business_days.after(escalation.created_at, 3)
    [lapse] = lapse_actions()
    assert lapse.due_at == business_days.after(lapse.created_at, 5)
    # A hold of ours that ends starts the same five quiet days again.
    staff_actions.pause(parity.app.pk, parity.operator, "Checking a detail first")
    staff_actions.resume(parity.app.pk, parity.operator, "Checked, carry on")
    fire(kind="lapse")
    [lapse] = lapse_actions()
    resumed = parity.app.events.get(kind="automation_resumed").occurred_at
    assert (lapse.status, lapse.last_error) == ("queued", "hold_ended")
    assert abs(lapse.due_at - business_days.after(resumed, 5)) < timedelta(minutes=1)
    clock.now = resumed + timedelta(days=9)
    fire(kind="lapse", collected_at=clock.now)
    assert stage(parity) == "lapsed"


def test_bbl25_10_a_question_asked_before_the_switch_keeps_its_times_to_the_end(
    parity, settings, clock
):
    question, _ = sent_question(parity)
    [action] = actions(question)
    assert action.due_at == business_days.after(action.created_at, 5)
    settings.CATALYST_SHORTER_TIMES_FROM = moment()  # the switch comes now
    fire()
    escalation = PendingAction.objects.get(kind="escalate_unanswered")
    assert escalation.due_at == business_days.after(escalation.created_at, 5)
    [lapse] = lapse_actions()
    assert lapse.due_at == business_days.after(lapse.created_at, 10)
    staff_actions.pause(parity.app.pk, parity.operator, "Checking a detail first")
    staff_actions.resume(parity.app.pk, parity.operator, "Checked, carry on")
    resumed = parity.app.events.get(kind="automation_resumed").occurred_at
    clock.now = resumed + timedelta(days=9)  # past five business days, short of ten
    fire(kind="lapse")
    [lapse] = lapse_actions()
    assert (lapse.status, lapse.last_error) == ("queued", "hold_ended")
    assert stage(parity) == "awaiting_answers"
    clock.now = resumed + timedelta(days=16)
    fire(kind="lapse", collected_at=clock.now)
    assert stage(parity) == "lapsed"


def test_bbl25_10_a_new_question_does_not_shorten_the_time_of_an_older_open_one(
    parity, settings
):
    """A closing note closes the whole application, whichever question it belongs to."""
    older, _ = sent_question(parity)
    settings.CATALYST_SHORTER_TIMES_FROM = moment()  # the switch comes between the two
    newer, _ = sent_question(parity, text="A second synthetic question?")
    [reminder] = actions(newer)
    assert reminder.due_at == business_days.after(reminder.created_at, 5)
    fire()
    for lapse in lapse_actions():
        assert lapse.due_at == business_days.after(lapse.created_at, 10)
    assert len(lapse_actions()) == 2
    # Once the older one is settled, a question asked now has the shorter times.
    Question.objects.filter(pk=older.pk).update(status="satisfied")
    latest, _ = sent_question(parity, text="A third synthetic question?")
    [reminder] = actions(latest)
    assert reminder.due_at == business_days.after(reminder.created_at, 3)


@pytest.mark.parametrize(
    ("status", "asked", "days"),
    [
        ("open", True, (5, 10)),
        ("partially_answered", True, (5, 10)),
        ("reply_pending", True, (5, 10)),
        ("satisfied", True, (3, 5)),
        ("open", False, (3, 5)),  # a draft that nobody approved
    ],
)
def test_bbl25_10_only_an_older_question_that_is_still_asked_keeps_the_longer_times(
    parity, settings, status, asked, days
):
    from correspondence import cadence

    older = Question.objects.create(
        application=parity.app, text="Which synthetic project came first?"
    )
    if asked:
        outbound.approve_question(older.pk, parity.operator)
    Question.objects.filter(pk=older.pk).update(status=status)
    settings.CATALYST_SHORTER_TIMES_FROM = moment()

    def times(application_id):
        newer = types.SimpleNamespace(
            application_id=application_id, approved_at=reminders.db_now()
        )
        return cadence.question_reminder_days(newer), cadence.question_closing_days(
            newer
        )

    assert times(parity.app.pk) == days
    assert times(parity.app.pk + 1) == (3, 5)  # somebody else's question


@pytest.mark.django_db
def test_bbl25_10_the_shorter_times_never_lengthen_a_wait_and_never_switch_one_on(
    settings,
):
    from correspondence import cadence

    now = reminders.db_now()
    asked = types.SimpleNamespace(approved_at=now, application_id=0)
    ours = types.SimpleNamespace(external_key="ag_" + "0" * 32, created_at=now)
    taken_over = types.SimpleNamespace(external_key="synthetic-v1-key", created_at=now)
    never_approved = types.SimpleNamespace(approved_at=None)
    names = (
        "CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS",
        "CATALYST_SIGNING_REMINDER_BUSINESS_DAYS",
        "CATALYST_LAPSE_AFTER_BUSINESS_DAYS",
    )

    def times(question, instance):
        return (
            cadence.question_reminder_days(question),
            cadence.signing_reminder_days(instance),
            cadence.question_closing_days(question),
            cadence.signing_closing_days(instance),
        )

    for configured, start, expected in (
        ((5, 5, 10), "", (5, 5, 10, 10)),  # the default: nobody has them
        ((5, 5, 10), moment(minutes=5), (5, 5, 10, 10)),  # not yet
        ((5, 5, 10), now.isoformat(), (3, 3, 5, 5)),  # from that very moment on
        ((0, 0, 0), now.isoformat(), (0, 0, 0, 0)),  # off stays off
        ((2, 2, 4), now.isoformat(), (2, 2, 4, 4)),  # shorter stays shorter
    ):
        for name, days in zip(names, configured, strict=True):
            setattr(settings, name, days)
        settings.CATALYST_SHORTER_TIMES_FROM = start
        assert times(asked, ours) == expected, (configured, start)
        # An agreement taken over from the first generation and a question without an approval time keep the others.
        assert times(never_approved, taken_over) == (
            configured[0],
            configured[1],
            configured[2],
            configured[2],
        )


def test_bbl25_10_the_service_refuses_to_start_with_an_unusable_switch(settings):
    from config import guards

    for value in ("", "2026-12-28T09:00:00+00:00", "2026-12-28T09:00:00Z"):
        settings.CATALYST_SHORTER_TIMES_FROM = value
        assert guards.follow_up_problems(settings) == [], value
    for value in ("soon", "2026-12-28", "2026-12-28T09:00:00", "2026-12-24T23:59:59Z"):
        settings.CATALYST_SHORTER_TIMES_FROM = value
        [problem] = guards.follow_up_problems(settings)
        assert problem.startswith("CATALYST_SHORTER_TIMES_FROM"), value
        assert problem in guards.all_problems(settings, {}), value


def associate_reply(env, *, settle):
    from correspondence.models import InboundMessage

    item = StaffItem.objects.get(reason_code="unmatched")
    processing.resolve_exception(
        item.pk, "associate", env.decider, target_application_id=env.app.pk
    )
    if settle:
        run_one_kind("process_reply")
        received = InboundMessage.objects.get()
        if received.status != "processed":
            processing.close_reply_without_outcome(received.pk, env.operator)


@pytest.mark.parametrize("collected_before_clock", [False, True])
def test_bbl25_33_association_is_a_reply_for_closing_only(
    parity, monkeypatch, collected_before_clock
):
    from correspondence import lapse
    from tests.test_processing import _without_slice_j
    from tests.test_signing_reminder import after_ten_quiet_days

    _without_slice_j(monkeypatch)
    _, original = sent_question(parity)
    if not collected_before_clock:
        fire()
    parity.imap.deliver(reply(original, in_reply_to=False))
    collect()
    if collected_before_clock:
        fire()
    [timer] = lapse_actions()
    associate_reply(parity, settle=True)
    assert lapse.heard_from_since(parity.app, timer.created_at)
    assert not lapse.verified_reply_since(parity.app, timer.created_at)
    fire("lapse")
    after_ten_quiet_days(monkeypatch)
    fire("lapse")
    [timer] = lapse_actions()
    assert (timer.status, timer.last_error) == ("cancelled", "applicant_replied")
    assert stage(parity) == "awaiting_answers"
    assert not ApprovedMessage.objects.filter(kind="lapse_note").exists()


def run_one_kind(kind):
    from io import StringIO
    from django.core.management import call_command

    call_command("run_worker", only=kind, exit_when_idle=True, stdout=StringIO())


def freeze_closing(env):
    _, original = sent_question(env)
    fire()
    fire()
    collect()
    watermark = MailboxCursor.objects.get().complete_through_at
    PendingAction.objects.filter(kind="lapse", status="queued").update(due_at=watermark)
    run_one_kind("lapse")
    assert stage(env) == "lapsed"
    note = ApprovedMessage.objects.get(kind="lapse_note")
    assert note.disposition == "active"
    return original, note


@pytest.mark.parametrize("settled", [False, True])
def test_bbl25_33_staff_association_stops_the_frozen_note_before_dispatch(
    parity, monkeypatch, settled
):
    from tests.test_processing import _without_slice_j

    _without_slice_j(monkeypatch)
    original, note = freeze_closing(parity)
    parity.imap.deliver(reply(original, in_reply_to=False))
    PendingAction.objects.filter(kind="collect", status="queued").update(due_at=Now())
    run_one_kind("collect")
    associate_reply(parity, settle=settled)
    before = len(parity.server.messages)
    run_one_kind("send_message")
    send = PendingAction.objects.get(input_ref=note.send_ref)
    assert (send.status, send.last_error) == ("cancelled", "applicant_replied")
    assert len(parity.server.messages) == before
    assert not note.attempts.exists()


def test_bbl25_33_a_late_company_hold_restarts_the_frozen_closing_interval(
    parity, monkeypatch, settings
):
    from correspondence.staff_items import open_item, resolve_item
    from tests.test_signing_reminder import after_ten_quiet_days

    _, note = freeze_closing(parity)
    item = open_item("reply_needs_review", "inbound:late-hold", application=parity.app)
    run_one_kind("send_message")
    send = PendingAction.objects.get(input_ref=note.send_ref)
    assert (send.status, send.last_error, send.attempts) == (
        "queued",
        "reserved_item_open",
        0,
    )
    assert resolve_item(item, code="answered", actor_ref="synthetic-staff")
    PendingAction.objects.filter(pk=send.pk).update(due_at=Now())
    run_one_kind("send_message")
    send.refresh_from_db()
    item.refresh_from_db()
    assert (send.status, send.last_error, send.attempts) == ("queued", "hold_ended", 0)
    assert (
        timedelta()
        <= send.due_at - business_days.after(item.resolution.resolved_at, 10)
        < timedelta(minutes=1)
    )
    assert not note.attempts.exists()
    previous = MailboxCursor.objects.get().complete_through_at
    after_ten_quiet_days(monkeypatch)
    MailboxCursor.objects.update(complete_through_at=previous)

    def retry():
        PendingAction.objects.filter(pk=send.pk).update(due_at=Now())
        run_one_kind("send_message")
        send.refresh_from_db()
        return send.status, send.last_error, send.attempts

    assert retry() == ("queued", "watermark_stale", 0)
    now = reminders.db_now()
    MailboxCursor.objects.update(complete_through_at=now)
    settings.CATALYST_REMINDER_QUIET_START_HOUR = now.hour
    settings.CATALYST_REMINDER_QUIET_END_HOUR = (now.hour + 1) % 24
    assert retry() == ("queued", "quiet_hours", 0)
    assert not note.attempts.exists()
    settings.CATALYST_REMINDER_QUIET_END_HOUR = now.hour
    assert retry()[0] == "done"
    assert note.attempts.filter(status="accepted_by_server").count() == 1
