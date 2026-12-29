"""Independent reminder evidence, from an assessed case through real synthetic transports."""

import time
from datetime import timedelta

import pytest
from django.db import transaction
from django.db.models.functions import Now
from django.test import Client
from django.urls import reverse

from correspondence import outbound, processing
from correspondence.models import (
    ApprovedMessage,
    InboundMessage,
    OutboundMessage,
    Question,
)
from correspondence.roles import TEMPLATE_OWNER
from workflow import onboarding_correspondence_capture as correspondence
from workflow import onboarding_guard as guard
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.management.commands.catalyst_onboarding_capture import declare_capture
from workflow.models import PendingAction

from tests.test_agreements import a, c, d, ev, g, p2, tls  # noqa: F401
from tests.test_assessment import valid
from tests.test_clarification import ASK, assessed_with, proposal
from tests.test_inbound import collecting_mailbox, collect, reply
from tests.test_onboarding_outcomes import _publish
from tests.test_onboarding_sources import publisher_estate, _streams  # noqa: F401
from tests.test_outbound import no_blind_retry, run_worker, staff
from tests.test_reminders import approve_reminder, fire, reminder_mails
from tests.test_source_role import as_source, observe_as_source


def _send(message):
    return PendingAction.objects.get(
        kind="send_message", input_ref=str(message.send_ref)
    )


def _correspondence(settings, request, sent=None):
    now = int(time.time())
    with as_source(settings, "capture_correspondence", "capture_correspondence"):
        declare_capture("correspondence")
        return correspondence.DERIVER.derive(
            {"sent": sent or {}, "until": now + 120}, request, now
        )["streams"]


def _publish_one(estate, settings, action):
    def rows(source, request):
        if source == "correspondence":
            return _correspondence(settings, request)
        return _streams(source, request)

    request = cycle._request(action)
    assert observe_as_source(settings, request)["scope"] == request["scope"]
    chosen, held = _publish(
        estate,
        {"batch_directory": estate.queue, "limit": 128},
        select=lambda item: item["action"] == action.pk,
        rows=rows,
    )
    assert chosen == [request]
    assert not any(held.values()), held
    return request


def _wake(action):
    assert (
        PendingAction.objects.filter(pk=action.pk, status="queued").update(due_at=Now())
        == 1
    )
    action.refresh_from_db()


@pytest.fixture
def asked(c, monkeypatch, settings, tls, publisher_estate, request):
    c.owner = staff(c, "reminder-owner", TEMPLATE_OWNER)
    with collecting_mailbox(c, tls, settings):
        approve_reminder(c, settings)
        if getattr(request, "param", None) == "pair":
            app, _ = assessed_with(
                c,
                monkeypatch,
                valid(
                    proposed_questions=[
                        proposal(),
                        proposal(text="Which synthetic test suite did you write?"),
                    ]
                ),
            )
            question, other = Question.objects.filter(application=app).order_by("pk")
            with transaction.atomic():
                outbound.approve_questions_by_policy(
                    app.pk,
                    [question.pk, other.pk],
                    body=f"{question.text}\n{other.text}",
                    actor="policy:synthetic",
                )
        else:
            app, _ = assessed_with(c, monkeypatch, valid())
            client = Client()
            client.force_login(c.author)
            client.post(
                reverse("assessments_staff:author", args=[app.public_ref]),
                {
                    "text": ASK,
                    "criterion": "contribution",
                    "gap": "No sample shows the applicant's part.",
                    "route": "",
                },
            )
            question = Question.objects.get(application=app)
            client.post(
                reverse("correspondence_staff:approve", args=[question.public_id])
            )
        app.refresh_from_db()
        first = ApprovedMessage.objects.get(application=app, kind="question")
        monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
        _publish_one(publisher_estate, settings, _send(first))
        run_worker()
        first.refresh_from_db()
        assert first.disposition == "accepted_by_server"
        if getattr(request, "param", None) == "pair":
            from correspondence.models import MailboxCursor

            collect()
            assert (
                PendingAction.objects.filter(
                    kind="remind", input_ref=f"{question.public_id}:1"
                ).update(due_at=MailboxCursor.objects.get().complete_through_at)
                == 1
            )
            run_worker()
        else:
            fire("remind")
        message = ApprovedMessage.objects.get(application=app, kind="reminder")
        action = _send(message)
        assert action.last_error == guard.HISTORY and action.attempts == 0
        assert not reminder_mails(c)
        _wake(action)
        # The freshly scheduled interval has not elapsed. Test both the real
        # minimum and the synthetic zero-second policy without sleeping.
        with pytest.raises(ValueError):
            cycle._request(action)
        settings.CATALYST_REMINDER_INTERVAL_SECONDS = 0
        yield c, question, first, message, action


@pytest.mark.parametrize(
    "retry",
    [
        None,
        ("rcpt", [450, 250], "rejected_temporary"),
        ("greeting", [421, 220], "transport_blocked"),
        ("mail", [451, 250], "transport_blocked"),
    ],
    ids=["direct", "rcpt", "greeting", "mail"],
)
def test_two_distinct_reminders_follow_only_the_accepted_question(
    asked, settings, publisher_estate, retry
):
    env, question, first, message, action = asked
    one = _publish_one(publisher_estate, settings, action)
    assert one["effect"] == "reminder"
    settings.CATALYST_REMINDER_INTERVAL_SECONDS = 3600
    run_worker()
    assert not reminder_mails(env)
    settings.CATALYST_REMINDER_INTERVAL_SECONDS = 0
    _wake(action)
    if retry:
        settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS = (3600, 3600, 3600, 3600)
        step, replies, status = retry
        env.server.script[step] = list(replies)
        run_worker()
        assert not reminder_mails(env)
        assert OutboundMessage.objects.get(approved_message=message).status == status
        _wake(action)
        assert _publish_one(publisher_estate, settings, action) == one
    # The next timer needs a new collector watermark after this delivery.
    run_worker()
    message.refresh_from_db()
    assert message.disposition == "accepted_by_server"
    assert len(reminder_mails(env)) == 1
    fire("remind")
    second = ApprovedMessage.objects.filter(kind="reminder").latest("id")
    assert second.pk != message.pk and second.content_sha256 == message.content_sha256
    next_send = _send(second)
    _wake(next_send)
    two = _publish_one(publisher_estate, settings, next_send)
    assert one["scope"] != two["scope"] and one["input"] != two["input"]
    run_worker()
    run_worker()
    assert len(reminder_mails(env)) == 2
    assert (
        OutboundMessage.objects.filter(
            approved_message__kind="reminder", status="accepted_by_server"
        ).count()
        == 2
    )


@pytest.mark.parametrize(
    ("asked", "result"),
    [
        ("one", "satisfied"),
        ("one", "partial"),
        ("one", "not_addressed"),
        ("pair", "partial"),
    ],
    indirect=["asked"],
)
def test_a_reply_invalidates_the_receipt_and_only_an_outstanding_round_can_resume(
    asked, settings, publisher_estate, result
):
    env, question, first, message, action = asked
    before = _publish_one(publisher_estate, settings, action)
    # collect() drains every due job. Sequence the inbound commit before
    # the send claim, exactly the race a published receipt must not win.
    PendingAction.objects.filter(pk=action.pk).update(
        due_at=Now() + timedelta(minutes=10)
    )
    env.imap.deliver(reply(first))
    collect()
    _wake(action)
    question.refresh_from_db()
    assert question.status == "reply_pending"
    with pytest.raises(ValueError):
        cycle._request(action)
    run_worker()
    action.refresh_from_db()
    assert action.status == "queued" and action.last_error == "reply_pending"
    assert not reminder_mails(env)
    received = InboundMessage.objects.get()
    answers = {
        link.question_id: "not_addressed" for link in received.question_links.all()
    }
    answers[question.pk] = result
    processing.confirm_question_outcome(received.pk, answers, env.author)
    _wake(action)
    run_worker()
    assert not reminder_mails(env)
    action.refresh_from_db()
    app = message.application
    app.refresh_from_db()
    if result == "satisfied":
        assert action.last_error == "question_satisfied"
    elif result == "partial" and len(answers) == 1:
        # 018 step 8. The only question was settled. The assessment moved
        # on even though its individual status still says partial.
        assert app.stage in ("assessing", "awaiting_decision")
        with pytest.raises(ValueError):
            cycle._request(action)
    else:
        assert app.stage == "awaiting_answers"
        _wake(action)
        after = _publish_one(publisher_estate, settings, action)
        assert after["scope"] != before["scope"]
        if result == "not_addressed":
            # A restored status that disagrees with its applied reply must
            # not be sent, even with an otherwise matching fresh receipt.
            for outcome in ("satisfied", ""):
                question.reply_links.update(outcome=outcome)
                run_worker()
                assert not reminder_mails(env)
                action.refresh_from_db()
                assert action.last_error == guard.HISTORY
                question.reply_links.update(outcome=result)
                _wake(action)
        run_worker()
        assert len(reminder_mails(env)) == 1


@pytest.mark.parametrize("settled", [False, True])
def test_recovery_does_not_repeat_a_lost_smtp_acceptance(
    asked, settings, publisher_estate, monkeypatch, settled
):
    env, question, first, message, action = asked
    _publish_one(publisher_estate, settings, action)
    no_blind_retry(monkeypatch)
    if settled:
        settings.CATALYST_SEND_EVIDENCE_SOURCE = "tests.smtp_server.ServerEvidence"

    def crash(claim, result):
        raise RuntimeError("stopped after provider")

    monkeypatch.setattr(outbound, "_after_send", crash)
    run_worker()
    assert len(reminder_mails(env)) == 1
    PendingAction.objects.filter(pk=action.pk).update(
        lease_expires_at=Now() - timedelta(seconds=1)
    )
    run_worker()
    run_worker()
    action.refresh_from_db()
    message.refresh_from_db()
    assert message.disposition == ("accepted_by_evidence" if settled else "active")
    assert action.status == ("done" if settled else "uncertain")
    assert len(reminder_mails(env)) == 1
    assert OutboundMessage.objects.get(approved_message=message).status == "unknown"
    if settled:
        fire("remind")
        second = ApprovedMessage.objects.filter(kind="reminder").latest("id")
        assert second.pk != message.pk
        next_send = _send(second)
        _wake(next_send)
        _publish_one(publisher_estate, settings, next_send)
        _age_initial_delivery(env, first)
        settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 3600
        run_worker()
        next_send.refresh_from_db()
        assert next_send.last_error == guard.HISTORY
        assert len(reminder_mails(env)) == 1
        settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 0
        monkeypatch.setattr(outbound, "_after_send", lambda *args: None)
        _wake(next_send)
        run_worker()
        assert len(reminder_mails(env)) == 2
    else:
        assert not PendingAction.objects.filter(kind="remind", status="queued").exists()


def test_foreign_history_and_unrelated_sent_copies_never_clear_the_current_round(
    asked, settings, publisher_estate
):
    from workflow import onboarding_sources as sources
    from workflow.onboarding_digests import address_digest, message_digest

    env, _, first, message, action = asked
    request = cycle._request(action)
    recipient = address_digest(first.recipient)
    prior = OutboundMessage.objects.get(approved_message=first)
    sent = {
        recipient: [
            {"message": message_digest(prior.message_id), "date": int(time.time())}
        ]
    }

    def qualify(current):
        sources.qualify(
            "correspondence",
            current,
            {"streams": _correspondence(settings, current, sent)},
        )

    qualify(request)
    # Matching wording alone cannot account for another delivery or a
    # different case's delivery history. Don't copy a request's own claim.
    with pytest.raises(ValueError):
        qualify({**request, "clarification": "f" * 64})
    sent[recipient].append(
        {"message": message_digest("<another@example.test>"), "date": int(time.time())}
    )
    with pytest.raises(sources.Held, match="held_by_sent"):
        qualify(request)
    _publish_one(publisher_estate, settings, action)
    # After publication a withdrawal confirmation in flight vetoes dispatch.
    from provisioning.models import WithdrawalConfirmation

    WithdrawalConfirmation.objects.create(
        application=message.application,
        recipient=message.recipient,
        requested_by="test",
    )
    with pytest.raises(ValueError):
        cycle._request(action)
    run_worker()
    assert not reminder_mails(env)


def test_missing_and_expired_publication_after_restart_cannot_consume_an_attempt(
    asked, settings, publisher_estate
):
    from tests.test_source_cycle import expired_receipt

    env, _, _, _, action = asked
    estate = publisher_estate
    request = _publish_one(estate, settings, action)
    scope = request["scope"]
    (estate.ready / (scope + ".json")).unlink()
    for stale in (False, True):
        if stale:
            estate.put(
                estate.ready,
                scope + ".json",
                estate.encode(expired_receipt(scope, "reminder")),
                estate.owner,
            )
        run_worker()
        action.refresh_from_db()
        assert (action.status, action.last_error, action.attempts) == (
            "queued",
            guard.HISTORY,
            0,
        )
        assert not reminder_mails(env)
        _wake(action)
    assert _publish_one(estate, settings, action)["scope"] == scope
    run_worker()
    assert len(reminder_mails(env)) == 1


def test_one_frozen_reminder_needs_the_original_approval_and_a_completed_timer(
    asked, settings, publisher_estate
):
    from assessments.models import AssessmentRun
    from correspondence.staff_items import open_item
    from workflow.models import AutomationPause

    env, question, first, message, action = asked
    app = message.application
    before = _publish_one(publisher_estate, settings, action)
    timer = PendingAction.objects.get(
        kind="remind", subject_id=app.public_ref, status="done"
    )

    def pause():
        return AutomationPause.objects.create(
            subject_type="application",
            subject_id=app.public_ref,
            reason="synthetic pause",
            actor_ref="test",
        )

    for change in (
        pause,
        lambda: open_item("agreement_integrity_hold", "test", application=app),
        lambda: PendingAction.objects.filter(pk=timer.pk).update(status="cancelled"),
        lambda: PendingAction.objects.filter(pk=_send(first).pk).update(
            status="uncertain"
        ),
        lambda: Question.objects.filter(pk=question.pk).update(
            approval_state="proposed"
        ),
        lambda: Question.objects.filter(pk=question.pk).update(status="withdrawn"),
    ):
        with transaction.atomic():
            assert change()
            with pytest.raises(ValueError):
                cycle._request(action)
            transaction.set_rollback(True)
    earlier = AssessmentRun.objects.get(application=app)
    with transaction.atomic():
        AssessmentRun.objects.create(
            application=app,
            adopted_version_id=earlier.adopted_version_id,
            round=2,
            trigger="evidence_complete",
            snapshot=earlier.snapshot,
            snapshot_sha256=earlier.snapshot_sha256,
            prompt_pack=earlier.prompt_pack,
            prompt_pack_sha256=earlier.prompt_pack_sha256,
            rubric_version=earlier.rubric_version,
            schema_version=earlier.schema_version,
        )
        with pytest.raises(ValueError):
            cycle._request(action)
        transaction.set_rollback(True)
    # Authorization is immutable even for the schema owner. Present a
    # conflicting copy to the same check without rewriting a frozen row.
    from workflow.onboarding_question import _authority

    conflicting = ApprovedMessage.objects.get(pk=message.pk)
    _authority(app, question, 1, conflicting)
    conflicting.authorized_by = "pending_action:0"
    with pytest.raises(ValueError):
        _authority(app, question, 1, conflicting)
    # The application role cannot rewrite a ledger input or a question
    # round. Set up damaged restore fixtures via the isolated schema owner,
    # then exercise discovery under ordinary application access.
    owner = env.committed.connect("owner", autocommit=True)
    for statement, pk, changed, original in (
        (
            "UPDATE workflow_pendingaction SET input_ref=%s WHERE id=%s",
            timer.pk,
            f"{question.public_id}:2",
            timer.input_ref,
        ),
        ("UPDATE correspondence_question SET round=%s WHERE id=%s", question.pk, 2, 1),
    ):
        try:
            assert owner.execute(statement, [changed, pk]).rowcount == 1
            with pytest.raises(ValueError):
                cycle._request(action)
        finally:
            owner.execute(statement, [original, pk])
    assert cycle._request(action) == before
    Question.objects.filter(pk=question.pk).update(status="withdrawn")
    run_worker()
    action.refresh_from_db()
    assert action.status == "cancelled" and action.last_error == "question_withdrawn"
    assert not reminder_mails(env)


def test_delayed_dispatch_rechecks_collection_quiet_hours_and_gap(
    asked, settings, publisher_estate
):
    from correspondence.models import MailboxCursor
    from workflow import business_days

    env, question, first, message, action = asked
    estate = publisher_estate
    _publish_one(estate, settings, action)

    def refused():
        run_worker()
        action.refresh_from_db()
        assert (action.status, action.last_error, action.attempts) == (
            "queued",
            guard.HISTORY,
            0,
        )
        assert not reminder_mails(env)
        _wake(action)

    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 3600
    refused()
    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 0
    hour = business_days.db_now().hour
    settings.CATALYST_REMINDER_QUIET_START_HOUR = hour
    settings.CATALYST_REMINDER_QUIET_END_HOUR = (hour + 2) % 24
    refused()
    settings.CATALYST_REMINDER_QUIET_START_HOUR = (
        settings.CATALYST_REMINDER_QUIET_END_HOUR
    ) = 0
    MailboxCursor.objects.update(complete_through_at=None)
    refused()
    assert not OutboundMessage.objects.filter(approved_message=message).exists()


def _age_initial_delivery(env, first):
    owner = env.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE correspondence_outboundmessage SET server_accepted_at = now() - interval '2 hours'"
        " WHERE approved_message_id = %s",
        [first.pk],
    )


@pytest.mark.parametrize("asked", ["pair"], indirect=True)
def test_two_delayed_reminders_cannot_reserve_smtp_together(
    asked, settings, publisher_estate
):
    from workflow import ledger

    env, question, first, message, action = asked
    fire("remind")
    other = ApprovedMessage.objects.filter(kind="reminder").exclude(pk=message.pk).get()
    sibling = _send(other)
    _age_initial_delivery(env, first)
    settings.CATALYST_REMINDER_MIN_GAP_SECONDS = 3600
    _wake(action)
    _wake(sibling)
    _publish_one(publisher_estate, settings, action)
    _publish_one(publisher_estate, settings, sibling)
    worker = outbound.SendMessage()
    registry = {worker.kind: worker}
    one = ledger.claim_next(registry)
    two = ledger.claim_next(registry)
    assert (one.id, two.id) == (action.pk, sibling.pk)
    # Independently eligible before either reservation.
    with transaction.atomic():
        assert isinstance(worker.check(two), outbound.Proceed)
        transaction.set_rollback(True)
    # The first worker has committed its reservation and released the
    # application lock. SMTP has yet to return when the second checks.
    assert isinstance(worker.check(one), outbound.Proceed)
    with pytest.raises(ledger.AwaitingSourceEvidence, match=guard.HISTORY):
        worker.check(two)
    assert (
        OutboundMessage.objects.filter(status="sending").update(status="unknown") == 1
    )
    with pytest.raises(ledger.AwaitingSourceEvidence, match=guard.HISTORY):
        worker.check(two)
    assert not OutboundMessage.objects.filter(pending_action=sibling).exists()
    assert not reminder_mails(env)
