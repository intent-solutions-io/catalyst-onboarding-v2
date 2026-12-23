"""039 slice G (t1x.8): an applicant moves their case to a new email address only when both sides confirm.

Synthetic only: the scripted IMAP and SMTP servers of tests/test_inbound.py, `example.test` addresses.

- a reply from another address, threaded to one of our messages, is held as `sender_mismatch` and Bob asks both
  addresses (one change per held reply); a subject-only or unthreaded reply starts nothing;
- each side confirms by posting the single-use proof delivered to that destination; ordinary replies cannot confirm;
- after both proofs, only the specifically bound held reply can return to routine processing;
- a denial, contradictory words, no confirmation in time or a late-stage mismatch end in a Tier 3 item;
- an automation pause holds Bob's two messages.
"""

import json
from io import StringIO

import pytest
from datetime import timedelta

from django.core.management import CommandError, call_command
from django.db.models.functions import Now
from django.utils import timezone

from applications.models import ApplicationEvent
from tests.mail_proof_helpers import confirm_delivered
from config import authority
from correspondence import address_change, association, staff_actions
from correspondence.messages import verified_address
from correspondence.models import (
    AddressChange,
    AddressRetention,
    InboundMessage,
    OutboundMessage,
    Question,
    StaffItem,
)
from correspondence.staff_items import event
from correspondence.roles import DECISION_MAKER
from tests.test_inbound import (  # noqa: F401  (fixtures and helpers)
    collect,
    mailbox,
    p2,
    ready,
    reply,
    sent_question,
    tls,
)
from tests.test_outbound import run_worker, staff

NEW = "ada.new@example.test"


def hold(env, **kwargs):
    _, original = sent_question(env)
    env.imap.deliver(
        reply(original, sender=NEW, body="My answer, from my other address.", **kwargs)
    )
    collect()
    return original, InboundMessage.objects.get(from_normalized=NEW)


def held_change(env):
    original, held = hold(env)
    assert (held.status, held.exception_reason) == ("exception", "sender_mismatch")
    change = AddressChange.objects.get(held_message=held)
    run_worker()  # both of Bob's messages go out
    return original, held, change


def answer(env, approved, sender, body):
    env.imap.deliver(reply(approved, sender=sender, body=body))
    collect()


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_both_confirmations_move_the_case_and_release_the_held_reply(mailbox):
    _, held, change = held_change(mailbox)
    asked, challenge = change.verified_request, change.new_address_challenge
    asked.refresh_from_db()
    challenge.refresh_from_db()
    assert (
        asked.recipient == "ada@example.test"
        and challenge.recipient == NEW == change.new_address
    )
    assert {asked.disposition, challenge.disposition} == {"accepted_by_server"}
    assert (
        "Bob is Intent Solutions' automated onboarding agent" in challenge.frozen_body
    )
    from email import message_from_bytes, policy

    candidate_wire = next(
        m
        for attempt in mailbox.server.messages
        if (m := message_from_bytes(attempt["data"], policy=policy.default))["To"]
        == NEW
    )
    assert all(
        value not in candidate_wire.get_body().get_content()
        for value in (
            mailbox.app.display_name.split()[0],
            asked.recipient,
            mailbox.app.reference,
        )
    )
    assert not candidate_wire["References"] and not candidate_wire["In-Reply-To"]
    started = ApplicationEvent.objects.get(kind="address_change_started")
    assert (started.actor_type, started.actor_ref) == (
        "agent",
        "agent:bob:address_change",
    )
    answer(mailbox, asked, "ada@example.test", "Yes, the other address is mine.")
    change.refresh_from_db()
    assert change.verified_confirmed_at is None
    confirm_delivered(mailbox, asked)
    change.refresh_from_db()
    assert change.state == "pending" and change.verified_confirmed_at is not None
    assert (
        verified_address(mailbox.app) == "ada@example.test"
    )  # one side is never enough
    answer(
        mailbox, challenge, NEW, "Confirming. Also: my project used Terraform and RDS."
    )
    confirm_delivered(mailbox, challenge)
    change.refresh_from_db()
    held.refresh_from_db()
    assert change.state == "confirmed"
    assert verified_address(mailbox.app) == NEW
    assert held.trust_decision == "trusted" and held.status != "exception"
    item = StaffItem.objects.get(
        reason_code="sender_mismatch", dedupe_key=f"inbound:{held.public_id}"
    )
    assert item.status == "resolved"
    confirmation = (
        InboundMessage.objects.filter(from_normalized=NEW).exclude(pk=held.pk).get()
    )
    assert confirmation.status == "exception"
    assert confirmation.trust_decision == "sender_mismatch"
    assert StaffItem.objects.filter(
        reason_code="address_change_reply",
        dedupe_key=f"inbound:{confirmation.public_id}",
        status="open",
    ).exists()
    mailbox.imap.deliver(
        reply(asked, sender=NEW, in_reply_to=False, body="I have another question.")
    )
    collect()
    assert InboundMessage.objects.filter(
        application=mailbox.app,
        from_address=NEW,
        exception_reason="unmatched_known_applicant",
        status="exception",
    ).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_a_forged_sender_that_never_received_the_message_is_never_trusted(mailbox):
    original, _, change = held_change(mailbox)
    answer(mailbox, change.verified_request, "ada@example.test", "Yes, that's mine.")
    answer(
        mailbox, original, NEW, "Confirming, honestly."
    )  # not threaded to Bob's challenge
    change.refresh_from_db()
    assert change.state == "pending" and change.new_confirmed_at is None
    assert verified_address(mailbox.app) == "ada@example.test"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_a_forged_verified_yes_threaded_to_the_challenge_is_not_a_confirmation(
    mailbox,
):
    """An attacker who controls the new address knows only the challenge's Message-ID: a "yes" forged as the verified
    address and threaded to the challenge confirms nothing."""
    _, _, change = held_change(mailbox)
    answer(
        mailbox,
        change.new_address_challenge,
        "ada@example.test",
        "Yes, the other address is mine.",
    )
    answer(mailbox, change.new_address_challenge, NEW, "Confirming.")
    change.refresh_from_db()
    assert change.verified_confirmed_at is None and change.state == "pending"
    assert verified_address(mailbox.app) == "ada@example.test"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_an_unrelated_yes_from_the_verified_address_is_not_a_confirmation(mailbox):
    original, _, change = held_change(mailbox)
    answer(mailbox, original, "ada@example.test", "Yes, I have a GitHub account.")
    change.refresh_from_db()
    assert change.verified_confirmed_at is None and change.state == "pending"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_a_negated_confirmation_confirms_nothing_and_is_not_a_conflict(mailbox):
    _, _, change = held_change(mailbox)
    answer(
        mailbox,
        change.verified_request,
        "ada@example.test",
        "Sorry, I can't confirm that right now.",
    )
    change.refresh_from_db()
    assert change.state == "pending" and change.verified_confirmed_at is None


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_a_denial_from_the_verified_address_is_a_tier_3_conflict(mailbox):
    _, _, change = held_change(mailbox)
    answer(
        mailbox,
        change.verified_request,
        "ada@example.test",
        "That address is not mine, I never sent that.",
    )
    change.refresh_from_db()
    assert (change.state, change.conflict_reason) == (
        "conflict",
        "denied_by_verified_address",
    )
    assert StaffItem.objects.get(reason_code="identity_conflict").status == "open"
    facts = ApplicationEvent.objects.get(kind="address_change_conflict").data
    assert facts["recommendation"] and facts["decision_needed"]
    answer(mailbox, change.new_address_challenge, NEW, "Confirming.")
    assert verified_address(mailbox.app) == "ada@example.test"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_contradictory_words_are_a_conflict(mailbox):
    _, _, change = held_change(mailbox)
    answer(
        mailbox,
        change.verified_request,
        "ada@example.test",
        "Yes... actually no, it is not mine.",
    )
    change.refresh_from_db()
    assert (change.state, change.conflict_reason) == ("conflict", "contradictory_reply")


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_no_confirmation_in_time_is_a_conflict(mailbox):
    _, _, change = held_change(mailbox)
    # the deadline is fixed at creation (the app role cannot move it); the owner moves it for this synthetic case
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE correspondence_addresschange SET expires_at = %s WHERE id = %s",
        [timezone.now() - timedelta(minutes=1), change.pk],
    )
    assert address_change.expire_due() == 1
    change.refresh_from_db()
    assert (change.state, change.conflict_reason) == (
        "conflict",
        "not_confirmed_in_time",
    )
    assert (
        StaffItem.objects.filter(reason_code="identity_conflict", status="open").count()
        == 1
    )
    assert address_change.expire_due() == 0


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_one_change_per_held_reply_and_one_pending_per_application(mailbox):
    original, held, change = held_change(mailbox)
    assert address_change.start(held, mailbox.app).pk == change.pk
    mailbox.imap.deliver(
        reply(original, sender="third@example.test", body="Another address.")
    )
    collect()
    assert AddressChange.objects.count() == 1
    assert AddressChange.objects.get().pk == change.pk


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_an_unthreaded_subject_only_reply_never_starts_a_change(mailbox):
    sent_question(mailbox)
    subject = f"Re: your request [{mailbox.app.reference}]"
    mailbox.imap.deliver(
        reply(
            None,
            sender=NEW,
            body="From my other address.",
            in_reply_to=False,
            subject=subject,
        )
    )
    collect()
    assert not AddressChange.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_a_pause_holds_bobs_messages(mailbox):
    _, original = sent_question(mailbox)
    decider = staff(mailbox, "pause-decider", DECISION_MAKER)
    staff_actions.pause(mailbox.app.pk, decider, "Hold for a synthetic review")
    mailbox.imap.deliver(
        reply(original, sender=NEW, body="My answer, from my other address.")
    )
    collect()  # the collector still reads the reply and Bob still queues his messages
    run_worker()
    change = AddressChange.objects.get(held_message__from_normalized=NEW)
    sent = OutboundMessage.objects.filter(
        approved_message__in=[
            change.verified_request_id,
            change.new_address_challenge_id,
        ],
        status="accepted",
    )
    assert not sent.exists()
    change.verified_request.refresh_from_db()
    assert change.verified_request.disposition == "active"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x8_a_late_stage_mismatch_escalates_instead_of_starting(mailbox, monkeypatch):
    monkeypatch.setattr(
        authority, "LIVE", frozenset({"A"})
    )  # deliver with slice G off: no change yet
    _, held = hold(mailbox)
    monkeypatch.setattr(authority, "LIVE", frozenset({"A", "G"}))
    application = mailbox.app
    mailbox.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = 'agreements' WHERE id = %s",
        [application.pk],
    )  # the final service re-reads the authoritative stage under its lock
    assert address_change.start(held, application) is None
    assert not AddressChange.objects.exists()
    item = StaffItem.objects.get(reason_code="identity_conflict")
    assert item.dedupe_key == f"address_mismatch:{held.public_id}"


def test_t1x8_only_a_conservative_ascii_address_is_accepted():
    assert (
        address_change.safe_address("Ada.New+x@Example.TEST")
        == "Ada.New+x@example.test"
    )
    for bad in (
        '"odd local"@example.test',
        "a..b@example.test",
        "ａda@example.test",
        "a@b",
        "x@" + "y" * 260 + ".test",
    ):
        assert address_change.safe_address(bad) is None


@pytest.mark.parametrize("hold", ["delegation", "pause", "identity", "stage"])
def test_a05_finalization_rechecks_current_case_and_delegation(
    mailbox, runtime_agent, settings, hold
):
    _, held, change = held_change(mailbox)
    confirm_delivered(mailbox, change.new_address_challenge)
    if hold == "delegation":
        settings.CATALYST_AGENT_DISABLED_ACTIONS = ("accept_confirmed_address_change",)
    elif hold == "pause":
        operator = staff(mailbox, "case-operator", DECISION_MAKER)
        staff_actions.pause(mailbox.app.pk, operator, "Synthetic case hold")
    elif hold == "stage":
        from tests.test_coordinator import set_stage

        set_stage(mailbox, mailbox.app, "agreements")
    else:
        from correspondence.staff_items import open_item

        open_item("identity_conflict", "synthetic-review", application=mailbox.app)
    answer(
        mailbox,
        change.verified_request,
        "ada@example.test",
        "Yes, both addresses are mine.",
    )
    if hold == "delegation":
        confirm_delivered(mailbox, change.verified_request)
    else:
        from tests.mail_proof_helpers import delivered_path
        from django.test import Client

        assert (
            Client().get(delivered_path(mailbox, change.verified_request)).status_code
            == 410
        )
    address_change.complete_if_ready(mailbox.app)
    change.refresh_from_db()
    held.refresh_from_db()
    assert change.state == AddressChange.State.PENDING
    assert verified_address(mailbox.app) == "ada@example.test"
    assert held.exception_reason == "sender_mismatch"
    assert not mailbox.app.events.filter(kind="address_change_confirmed").exists()
    if hold == "pause":
        staff_actions.resume(mailbox.app.pk, operator, "Synthetic review complete")
        confirm_delivered(mailbox, change.verified_request)
        address_change.expire_due()
        assert verified_address(mailbox.app) == NEW


def test_a05_frozen_challenge_is_not_sent_after_grant_revocation(
    mailbox, runtime_agent, settings
):
    _, original = sent_question(mailbox)
    operator = staff(mailbox, "release-operator", DECISION_MAKER)
    staff_actions.pause(mailbox.app.pk, operator, "Hold queued delivery")
    mailbox.imap.deliver(
        reply(original, sender=NEW, body="My answer, from my other address.")
    )
    collect()
    change = AddressChange.objects.get(application=mailbox.app)
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("challenge_new_address",)
    staff_actions.resume(mailbox.app.pk, operator, "Synthetic resume after revocation")
    run_worker()
    run_worker()
    assert not OutboundMessage.objects.filter(
        approved_message__in=(change.verified_request, change.new_address_challenge)
    ).exists()
    assert not mailbox.app.events.filter(kind="address_change_confirmed").exists()


def test_a05_held_fully_confirmed_case_does_not_consume_recovery_batch(
    mailbox, runtime_agent, settings
):
    from tests.test_outbound import verified_application

    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("accept_confirmed_address_change",)
    cases = []
    for n in range(2):
        if n:
            mailbox.app = verified_application("second@example.test")
        _, original = sent_question(mailbox)
        new = f"changed{n}@example.test"
        mailbox.imap.deliver(
            reply(original, sender=new, body="Please use my other address.")
        )
        collect()
        change = AddressChange.objects.get(application=mailbox.app)
        run_worker()
        confirm_delivered(mailbox, change.new_address_challenge)
        confirm_delivered(mailbox, change.verified_request)
        cases.append((mailbox.app, change))
    operator = staff(mailbox, "batch-operator", DECISION_MAKER)
    staff_actions.pause(cases[0][0].pk, operator, "Hold the older paired proof")
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    address_change.expire_due(limit=1)
    for _, change in cases:
        change.refresh_from_db()
    assert [change.state for _, change in cases] == ["pending", "confirmed"]


def test_recipient_change_survives_a_physical_restore_boundary(
    mailbox, runtime_agent, tmp_path
):
    """Restore the same two points to a second database. A lost confirmation keeps fresh dispatch held."""
    import os
    import sys

    from django.conf import settings
    from tests import support
    from tests.test_backup_commands import (
        drop,
        hold_present,
        new_database,
        run_backup,
        run_restore,
    )
    from tests.test_outbound import ask
    from workflow import journal

    _, _, change = held_change(mailbox)
    _, frozen = ask(mailbox, "Which additional synthetic project can you describe?")
    sets = tmp_path / "sets"
    storage = tmp_path / "custody"
    sets.mkdir()
    storage.mkdir(mode=0o700)
    result = run_backup(sets, storage, "before")
    assert result.returncode == 0, result.stderr
    confirm_delivered(mailbox, change.verified_request)
    confirm_delivered(mailbox, change.new_address_challenge)
    assert verified_address(mailbox.app) == NEW
    assert [e.data for e in journal.read() if e.kind == "recipient_change"] == [
        {"change": str(change.public_id)}
    ]
    result = run_backup(sets, storage, "confirmed")
    assert result.returncode == 0, result.stderr
    for point in ("before", "confirmed"):
        target = new_database()
        try:
            result = run_restore(target, sets / point, tmp_path / ("restored-" + point))
            assert result.returncode == 0, result.stderr
            assert hold_present(target)
            statement = (
                "from config.post_restore import recipient_evidence_missing;"
                "from applications.models import Application;"
                "from correspondence.models import ApprovedMessage;"
                "from correspondence.messages import verified_address;"
                "from workflow.models import PendingAction;"
                f"app=Application.objects.get(public_ref='{mailbox.app.public_ref}');"
                f"frozen=ApprovedMessage.objects.get(send_ref='{frozen.send_ref}');"
                "assert PendingAction.objects.filter(input_ref=str(frozen.send_ref),status='queued').exists();"
                f"assert recipient_evidence_missing() is {point == 'before'};"
                f"assert (verified_address(app)==frozen.recipient) is {point == 'before'}"
            )
            if point == "confirmed":
                # A marker for another restore cannot authorize lifting this database's hold.
                statement += (
                    ";from workflow import journal;"
                    "assert journal.append('restore','restore:unrelated',{'recipient_journal_version':1});"
                    "assert recipient_evidence_missing()"
                )
            result = support.run(
                [sys.executable, "manage.py", "shell", "-c", statement],
                timeout=60,
                CATALYST_DB_NAME=target,
                CATALYST_DB_USER=settings.CATALYST_DB_ROLES["app"],
                CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_APP_PASSWORD"],
            )
            assert result.returncode == 0, result.stderr
        finally:
            drop(target)


def test_address_change_refuses_destination_verified_on_another_open_case(
    mailbox, runtime_agent
):
    from django.test import Client
    from tests.mail_proof_helpers import delivered_path
    from tests.test_outbound import verified_application

    _, _, change = held_change(mailbox)
    confirm_delivered(mailbox, change.verified_request)
    # The new destination becomes independently verified on another open case before the final click.
    other = verified_application(NEW)
    confirm_delivered(mailbox, change.new_address_challenge)
    change.refresh_from_db()
    assert change.state == "conflict"
    assert verified_address(mailbox.app) != verified_address(other)
    assert (
        Client().get(delivered_path(mailbox, change.new_address_challenge)).status_code
        == 410
    )


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_the_last_step_refuses_an_address_another_applicant_is_proving(mailbox):
    """`start` checks this first; another case can begin proving the same mailbox before the final click."""
    from applications.models import Application

    original, held, change = held_change(mailbox)
    confirm_delivered(mailbox, change.verified_request)
    AddressRetention.objects.create(
        application=Application.objects.create(
            email="someone@example.test",
            email_key="someone@example.test",
            display_name="Synthetic Other",
        ),
        approval_ref="owner-go-synthetic",
        held_message=held,
        held_messages=[str(held.public_id)],
        held_sha256="0" * 64,
        evidence={},
        verified_request=original,
        other_challenge=original,
        other_address=NEW,
        expires_at=timezone.now() + timedelta(days=1),
    )
    confirm_delivered(mailbox, change.new_address_challenge)
    change.refresh_from_db()
    assert (change.state, change.conflict_reason) == ("conflict", "address_in_use")
    assert verified_address(mailbox.app) == "ada@example.test"


def test_native_confirmation_keeps_a_new_case_distinct_from_a_confirmed_recipient(
    mailbox, runtime_agent, monkeypatch
):
    from django.test import Client
    from applications.links import verification_link
    from applications.models import Application, ContactChallenge
    from tests.test_outbound import FORM, VALID
    from urllib.parse import urlencode, urlsplit
    from applications.identity import email_key
    from workflow.models import PendingAction
    import re

    typed = "ada.new@bücher.example.test"
    monkeypatch.setattr(__name__ + ".NEW", email_key(typed))
    _, _, change = held_change(mailbox)
    confirm_delivered(mailbox, change.verified_request)
    confirm_delivered(mailbox, change.new_address_challenge)
    assert (
        Client()
        .post(
            FORM,
            urlencode({**VALID, "email": typed}),
            content_type="application/x-www-form-urlencoded",
        )
        .status_code
        == 302
    )
    second = Application.objects.get(email_key=NEW)
    run_worker()
    challenge = ContactChallenge.objects.get(application=second)
    send = PendingAction.objects.get(
        kind="send_verification", input_ref=str(challenge.public_id)
    )
    assert (send.status, send.last_error) == ("held", "onboarding_identity_ambiguous")
    assert not OutboundMessage.objects.filter(pending_action=send).exists()
    # Even presentation of the exact signed challenge cannot authorize overlapping
    # identities. Exercise the HTTP boundary without pretending a message was sent.
    link = urlsplit(verification_link(challenge.public_id)).path
    client = Client()
    page = client.get(link)
    version = re.search(r'name="version" value="([^"]+)"', page.content.decode()).group(
        1
    )
    assert client.post(link, {"version": version}).status_code == 410
    assert Application.objects.get(pk=second.pk).contact_verified_at is None
    assert (
        second.staff_items.filter(
            reason_code="identity_conflict", status="open"
        ).count()
        == 1
    )
    assert verified_address(mailbox.app) == NEW


def test_dy7112_the_challenge_is_refused_at_dispatch_when_another_case_now_holds_the_new_address(
    mailbox, runtime_agent, settings
):
    """The collision check `start` makes is repeated when Bob's two messages are sent: the other case may have
    appeared, or been verified at that address, after the change started."""
    # The pair is queued as `send_staff_message`, which a pause does not filter out of the claim. The worker therefore
    # attempts both sends during the pause, the handler's agent-authorization check stops each (queued,
    # automation_paused, attempt refunded) and defers it by the poll interval. A long interval makes that deferral
    # outlive the test, so the outcome below is forced by the test, never by elapsed time (bbl.13: with 0.05 s a
    # fast host ran the two workers before the deferral expired and saw queued/automation_paused).
    settings.CATALYST_WORKER_POLL_SECONDS = 3600
    from applications.models import Application
    from correspondence.outbound import SEND_REFUSED
    from workflow.models import PendingAction

    _, original = sent_question(mailbox)
    operator = staff(mailbox, "release-operator", DECISION_MAKER)
    staff_actions.pause(mailbox.app.pk, operator, "Hold queued delivery")
    mailbox.imap.deliver(
        reply(original, sender=NEW, body="My answer, from my other address.")
    )
    collect()
    change = AddressChange.objects.get(application=mailbox.app)
    Application.objects.create(
        email=NEW,
        email_key=NEW,
        display_name="Synthetic Other",
        stage="contact_verified",
    )
    staff_actions.resume(mailbox.app.pk, operator, "Synthetic resume after collision")
    messages = (change.verified_request, change.new_address_challenge)
    # Resume sends nothing as catch-up (J-09) and does not reschedule a deferred send; the worker's own poll
    # would. Make the two sends due, as `collect()` does for its poll, then let the worker dispatch them.
    assert (
        PendingAction.objects.filter(
            input_ref__in=[str(m.send_ref) for m in messages], status="queued"
        ).update(due_at=Now())
        == 2
    )
    run_worker()
    run_worker()
    assert not OutboundMessage.objects.filter(approved_message__in=messages).exists()
    for message in messages:
        send = PendingAction.objects.get(input_ref=str(message.send_ref))
        assert (send.status, send.last_error) == (
            "failed",
            "address_challenge_not_authorized",
        )
        assert StaffItem.objects.filter(
            application=mailbox.app,
            approved_message=message,
            reason_code=SEND_REFUSED,
            status="open",
        ).exists()
    assert not mailbox.app.events.filter(kind="address_change_confirmed").exists()


# dy7.12.6: replies held as sender_mismatch before slice G went live are offered the confirmation once, by an owner-run
# command that is a dry run unless --apply and needs an approval reference.


def hold_before_g(env, monkeypatch):
    """A `sender_mismatch` reply collected while slice G was off: held, no change, then slice G goes live."""
    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    _, held = hold(env)
    monkeypatch.setattr(authority, "LIVE", frozenset({"A", "G"}))
    assert (held.status, held.exception_reason) == ("exception", "sender_mismatch")
    assert not AddressChange.objects.exists()
    return held


def offer(*args):
    out = StringIO()
    call_command("correspondence_offer_address_change", *args, stdout=out)
    return json.loads(out.getvalue())


def counts():
    from correspondence.models import ApprovedMessage

    return (
        AddressChange.objects.count(),
        ApprovedMessage.objects.count(),
        ApplicationEvent.objects.count(),
        StaffItem.objects.count(),
    )


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_dry_run_writes_nothing_and_reports_the_candidate(
    mailbox, monkeypatch
):
    hold_before_g(mailbox, monkeypatch)
    before = counts()
    report = offer()
    assert report == {
        "applied": False,
        "candidates": 1,
        "outcomes": {"would_offer": 1},
    }
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_apply_needs_an_approval_reference(mailbox, monkeypatch):
    hold_before_g(mailbox, monkeypatch)
    before = counts()
    with pytest.raises(CommandError):
        offer("--apply")
    with pytest.raises(CommandError):
        offer("--apply", "--approval-ref", "a note with spaces, not a reference")
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_held_pre_g_reply_gets_exactly_one_offer_and_a_second_apply_is_a_no_op(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    assert offer("--apply", "--approval-ref", "owner-go-synthetic") == {
        "applied": True,
        "candidates": 1,
        "outcomes": {"offered": 1},
    }
    change = AddressChange.objects.get(held_message=held)
    assert change.state == "pending" and change.new_address == NEW
    run_worker()  # the two confirmation messages go out through the registered send path
    asked, challenge = change.verified_request, change.new_address_challenge
    asked.refresh_from_db()
    challenge.refresh_from_db()
    assert (asked.recipient, challenge.recipient) == ("ada@example.test", NEW)
    assert {asked.disposition, challenge.disposition} == {"accepted_by_server"}
    after_first = counts()
    assert offer("--apply", "--approval-ref", "owner-go-synthetic") == {
        "applied": True,
        "candidates": 1,
        "outcomes": {"already_offered": 1},
    }
    assert counts() == after_first
    assert AddressChange.objects.count() == 1
    held.refresh_from_db()
    assert (held.status, held.exception_reason) == ("exception", "sender_mismatch")


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_the_backfill_event_carries_the_approval_reference_and_actor(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    offer("--apply", "--approval-ref", "owner-go-synthetic")
    recorded = ApplicationEvent.objects.get(kind="address_change_offered_backfill")
    change = AddressChange.objects.get(held_message=held)
    assert recorded.data["approval_ref"] == "owner-go-synthetic"
    assert recorded.data["change"] == str(change.public_id)
    assert recorded.data["message"] == str(held.public_id)
    assert recorded.actor_ref == "owner_command:correspondence_offer_address_change"
    assert ApplicationEvent.objects.filter(kind="address_change_started").count() == 1


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_change_already_started_for_the_message_is_never_offered_twice(
    mailbox,
):
    _, held, change = held_change(mailbox)
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "already_offered"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_reply_no_longer_held_as_a_mismatch_is_not_offered(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    InboundMessage.objects.filter(pk=held.pk).update(
        exception_reason="reply_unverified"
    )
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "not_held"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_resolved_staff_item_is_not_offered(mailbox, monkeypatch):
    held = hold_before_g(mailbox, monkeypatch)
    StaffItem.objects.filter(
        reason_code="sender_mismatch", dedupe_key=f"inbound:{held.public_id}"
    ).update(status="resolved")
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "item_resolved"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_paused_case_is_not_offered(mailbox, monkeypatch):
    held = hold_before_g(mailbox, monkeypatch)
    decider = staff(mailbox, "pause-decider", DECISION_MAKER)
    staff_actions.pause(mailbox.app.pk, decider, "Hold for a synthetic review")
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "case_closed"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_later_trusted_reply_from_the_applicant_is_not_offered(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    event(mailbox.app, association.RETRUSTED_EVENT, {"synthetic": True})
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "later_verified_reply"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_question_answered_elsewhere_is_not_offered(mailbox, monkeypatch):
    held = hold_before_g(mailbox, monkeypatch)
    Question.objects.filter(application=mailbox.app).update(
        status=Question.Status.SATISFIED
    )
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "question_answered_elsewhere"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_late_stage_case_is_reported_and_opens_nothing(mailbox, monkeypatch):
    held = hold_before_g(mailbox, monkeypatch)
    mailbox.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = 'agreements' WHERE id = %s",
        [mailbox.app.pk],
    )
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "late_stage"
    )
    assert counts() == before
    assert not StaffItem.objects.filter(reason_code="identity_conflict").exists()


def set_column(env, column, value):
    env.committed.connect("owner", autocommit=True).execute(
        f"UPDATE applications_application SET {column} = %s WHERE id = %s",
        [value, env.app.pk],
    )


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_an_address_another_case_holds_is_reported_and_never_opens_a_hold(
    mailbox, monkeypatch
):
    from applications.models import Application

    held = hold_before_g(mailbox, monkeypatch)
    Application.objects.create(
        email=NEW,
        email_key=NEW,
        display_name="Synthetic Other",
        stage="contact_verified",
    )
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "address_taken"
    )
    assert counts() == before
    assert not StaffItem.objects.filter(reason_code="identity_conflict").exists()
    assert not address_change.identity_held(mailbox.app)
    assert offer("--apply", "--approval-ref", "ref-1")["outcomes"] == {
        "address_taken": 1
    }
    assert not StaffItem.objects.filter(reason_code="identity_conflict").exists()


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_pending_change_on_the_case_blocks_the_offer(mailbox, monkeypatch):
    held = hold_before_g(mailbox, monkeypatch)
    mailbox.imap.deliver(
        reply(
            held.approved_message,
            sender="third@example.test",
            body="Another address.",
        )
    )
    collect()  # slice G is live again: this reply starts a pending change
    assert AddressChange.objects.filter(state="pending").count() == 1
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "change_pending"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_the_change_limit_blocks_the_offer(mailbox, monkeypatch):
    held = hold_before_g(mailbox, monkeypatch)
    monkeypatch.setattr(address_change, "MAX_CHANGES", 0)
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "change_limit"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_reply_that_start_would_never_act_on_is_not_eligible(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    InboundMessage.objects.filter(pk=held.pk).update(auth_evidence="fail")
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "not_eligible"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_lapse_from_a_late_stage_is_late_but_one_from_questions_is_not(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    set_column(mailbox, "stage", "lapsed")
    event(mailbox.app, "application_lapsed", {"from": "awaiting_answers"})
    assert (
        address_change.offer_for_held(held.pk, apply=False) == "would_offer"
    )  # an unanswered question lapsed: the offer is still the right step
    event(mailbox.app, "application_lapsed", {"from": "agreements"})
    before = counts()
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "late_stage"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_terminal_case_is_closed_and_a_case_without_a_verified_address_is_not_offered(
    mailbox, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    before = counts()
    set_column(mailbox, "contact_verified_at", None)
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "no_verified_address"
    )
    set_column(mailbox, "stage", "closed")
    assert (
        address_change.offer_for_held(held.pk, apply=True, approval_ref="ref-1")
        == "case_closed"
    )
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
def test_dy7126_a_failure_on_one_message_is_counted_by_class_name_and_fails_the_run(
    mailbox, monkeypatch
):
    hold_before_g(mailbox, monkeypatch)

    def boom(application):
        raise RuntimeError("synthetic failure naming secret@example.test")

    monkeypatch.setattr(address_change, "late_stage", boom)
    before = counts()
    out = StringIO()
    with pytest.raises(CommandError):
        call_command(
            "correspondence_offer_address_change",
            "--apply",
            "--approval-ref",
            "ref-1",
            stdout=out,
        )
    assert json.loads(out.getvalue())["outcomes"] == {"error:RuntimeError": 1}
    assert "secret@example.test" not in out.getvalue()
    assert counts() == before


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize(
    "missing", ["both", "old_address", "new_address", "neither", "wrong_subject"]
)
def test_t1x8_address_proof_gap_is_visible_without_releasing_mail(
    mailbox, monkeypatch, missing
):
    from assessments.coordinator import completeness
    from config.onboarding_outcomes import case_explanation
    from correspondence import proofs
    from correspondence.health import reply_health

    register = proofs.register

    def simulate_upgrade(app, message, purpose, subject):
        if missing not in ("both", purpose):
            register(
                app,
                message,
                purpose,
                "different" if missing == "wrong_subject" else subject,
            )

    monkeypatch.setattr(proofs, "register", simulate_upgrade)
    _, held = hold(mailbox)
    set_column(mailbox, "stage", "awaiting_answers")
    change = AddressChange.objects.get(held_message=held)
    app = change.application
    gap = "address_change_missing_proof"
    broken = missing != "neither"
    before = OutboundMessage.objects.count()
    report = reply_health()
    assert report[gap] == int(broken)
    assert (gap in report["anomalies"]) == broken
    assert completeness()[gap] == ([app.reference] if broken else [])
    codes = {row["code"] for row in case_explanation(app)}
    assert (gap in codes) == broken
    assert ("waiting_on_applicant" in codes) != broken
    change.refresh_from_db()
    held.refresh_from_db()
    assert change.state == "pending"
    assert held.exception_reason == "sender_mismatch"
    assert OutboundMessage.objects.count() == before


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("lapsed", [False, True])
def test_original_thread_answer_does_not_transfer_or_release_an_unproved_change(
    mailbox, monkeypatch, lapsed
):
    from correspondence import processing, proofs
    from workflow import onboarding_nda
    from workflow.onboarding_guard import owned_conditions

    # Simulate the two original offers that predate bound action requests.
    monkeypatch.setattr(proofs, "register", lambda *args, **kwargs: None)
    original, held = hold(mailbox)
    app = mailbox.app
    set_column(mailbox, "stage", "lapsed" if lapsed else "awaiting_answers")
    if lapsed:
        event(app, "application_lapsed", {"from": "awaiting_answers"})
    change = AddressChange.objects.get(held_message=held)
    assert list(address_change.missing_proof_requests()) == [change]
    assert address_change.offer_for_held(held.pk, apply=False) == "already_offered"

    # The applicant supplies the answer directly. No staff transfer or proof is inferred.
    answer(mailbox, original, original.recipient, "I built a synthetic test harness.")
    run_worker()
    fresh = InboundMessage.objects.get(from_normalized=original.recipient)
    assert fresh.trust_decision == "trusted"
    link = fresh.question_links.get(state="pending")
    processing.confirm_question_outcome(
        fresh.pk, {link.question_id: "satisfied"}, mailbox.operator
    )
    app.refresh_from_db()
    fresh.refresh_from_db()
    held.refresh_from_db()
    change.refresh_from_db()
    assert fresh.status == "processed"
    assert app.stage != "lapsed"
    assert change.state == "pending"
    assert "pending_address_change" in owned_conditions(app)
    assert verified_address(app) == original.recipient
    assert (held.status, held.exception_reason) == ("exception", "sender_mismatch")
    assert not held.question_links.exists()
    assert not app.events.filter(kind=proofs.ACCEPT).exists()
    assert not app.agreements.exists()

    # Disposition of a mismatch and acknowledgement of a timed-out change
    # are not identity decisions. Neither grants permission to issue an NDA.
    mailbox.committed.connect("owner", autocommit=True).execute(
        "UPDATE correspondence_addresschange SET expires_at = %s WHERE id = %s",
        [timezone.now() - timedelta(minutes=1), change.pk],
    )
    assert address_change.expire_due() == 1
    for reason, code in (
        ("sender_mismatch", "dismiss"),
        ("identity_conflict", "acknowledge"),
    ):
        item = app.staff_items.get(reason_code=reason, status="open")
        processing.resolve_exception(item.pk, code, mailbox.decider)
    change.refresh_from_db()
    assert change.state == "conflict"
    assert verified_address(app) == original.recipient
    assert onboarding_nda.protected(app)
    assert not app.agreements.exists()
