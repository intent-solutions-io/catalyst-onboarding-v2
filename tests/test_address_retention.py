"""bbl.24.2: an applicant keeps the verified address and both mailboxes prove a reply sent from another one.

Synthetic only: the scripted IMAP and SMTP servers of tests/test_inbound.py, `example.test` addresses.
"""

import json
import threading
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import connections
from django.test import Client
from django.utils import timezone

from applications.identity import email_key
from applications.models import Application
from correspondence import address_change, address_retention, association, processing
from correspondence.messages import verified_address
from correspondence.models import (
    AddressChange,
    AddressRetention,
    InboundMessage,
    Question,
    StaffItem,
)
from correspondence.staff_items import event, identity_held
from provisioning.models import WithdrawalConfirmation
from tests.mail_proof_helpers import confirm_delivered, delivered_path
from tests.test_address_change import NEW, answer, held_change, set_column
from tests.test_inbound import (  # noqa: F401  (fixtures and helpers)
    collect,
    mailbox,
    p2,
    ready,
    reply,
    sent_question,
    tls,
)
from tests.test_outbound import run_worker
from workflow import onboarding_guard, onboarding_nda
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_continuation import _held as continuation_held

OLD = "ada@example.test"
THIRD = "ada.third@example.test"


def retain(env, *args):
    out = StringIO()
    call_command(
        "correspondence_retain_address",
        "--application",
        str(env.app.public_ref),
        *args,
        stdout=out,
    )
    assert "@" not in out.getvalue()
    return json.loads(out.getvalue())


def apply(env):
    return retain(env, "--apply", "--approval-ref", "owner-go-synthetic")


def started(env):
    """A held change, then a retention with both of its messages delivered."""
    _, held, change = held_change(env)
    assert apply(env)["outcome"] == "started"
    run_worker()
    retention = AddressRetention.objects.get()
    return held, change, retention


def post(path):
    client = Client(enforce_csrf_checks=True)
    page = client.get(path)
    if page.status_code != 200:
        return page.status_code
    return client.post(
        path, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value}
    ).status_code


def owner_sql(env, statement, params):
    env.committed.connect("owner", autocommit=True).execute(statement, params)


def unchanged(env, held):
    held.refresh_from_db()
    assert (held.status, held.exception_reason, held.trust_decision) == (
        "exception",
        "sender_mismatch",
        "sender_mismatch",
    )
    assert not held.question_links.exists()
    assert not env.app.events.filter(kind="address_retention_confirmed").exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_dry_run_writes_nothing_and_a_second_start_is_refused(mailbox):
    _, held, change = held_change(mailbox)
    before = (
        AddressRetention.objects.count(),
        mailbox.app.events.count(),
        StaffItem.objects.count(),
        PendingAction.objects.count(),
    )
    assert retain(mailbox) == {
        "applied": False,
        "held_replies": 1,
        "outcome": "would_start",
    }
    with pytest.raises(CommandError):
        retain(mailbox, "--apply")
    change.refresh_from_db()
    assert change.state == "pending"
    assert before == (
        AddressRetention.objects.count(),
        mailbox.app.events.count(),
        StaffItem.objects.count(),
        PendingAction.objects.count(),
    )
    assert apply(mailbox)["outcome"] == "started"
    sends = PendingAction.objects.count()
    assert apply(mailbox)["outcome"] == "already_started"
    assert (AddressRetention.objects.count(), PendingAction.objects.count()) == (
        1,
        sends,
    )


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_both_confirm_the_address_stays_and_a_person_continues_to_the_nda(
    mailbox, settings, monkeypatch
):
    held, change, retention = started(mailbox)
    change.refresh_from_db()
    assert change.state == "superseded"
    assert onboarding_nda.protected(mailbox.app)
    assert continuation_held(mailbox.app)
    assert "pending_address_change" in onboarding_guard.owned_conditions(mailbox.app)
    # The superseded change's delivered links can no longer act.
    for sent in (change.verified_request, change.new_address_challenge):
        assert Client().get(delivered_path(mailbox, sent)).status_code == 410
    original = Client().get(delivered_path(mailbox, retention.verified_request))
    other = Client().get(delivered_path(mailbox, retention.other_challenge))
    assert NEW in original.content.decode() and OLD in original.content.decode()
    assert OLD not in other.content.decode()
    for page in (original, other):
        assert "My answer" not in page.content.decode()
    assert "My answer" not in retention.other_challenge.frozen_body
    assert "My answer" not in retention.verified_request.frozen_body

    confirm_delivered(mailbox, retention.verified_request)
    unchanged(mailbox, held)
    confirm_delivered(mailbox, retention.other_challenge)  # the replay is a 410
    retention.refresh_from_db()
    held.refresh_from_db()
    assert retention.state == "confirmed"
    app = Application.objects.get(pk=mailbox.app.pk)
    assert verified_address(app) == OLD and app.email_key == email_key(OLD)
    assert (held.trust_decision, held.from_matches_verified_address) == (
        association.PROVED,
        False,
    )
    assert held.status == "awaiting_processing"
    assert (
        StaffItem.objects.get(
            reason_code="sender_mismatch", dedupe_key=f"inbound:{held.public_id}"
        ).status
        == "resolved"
    )
    run_worker()
    held.refresh_from_db()
    assert processing.eligible(held) and not processing.interpretable(held)
    assert (
        processing.reply_policy_refusal(app, held, [], [], []) == "not_trusted_by_rule"
    )
    assert not PendingAction.objects.filter(
        kind="interpret_message", input_ref__startswith=str(held.public_id)
    ).exists()
    assert not held.agent_replies.exists()
    link = held.question_links.get(state="pending")
    processing.confirm_question_outcome(
        held.pk,
        {link.question_id: "satisfied"},
        mailbox.operator,
        legacy_staff_form=True,
    )
    held.refresh_from_db()
    assert held.status == "processed"

    app = Application.objects.get(pk=app.pk)
    assert not onboarding_nda.protected(app)
    assert not continuation_held(app)
    assert onboarding_guard.owned_conditions(app) == []
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-01-15"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = "owner-go-synthetic"
    monkeypatch.setattr(onboarding_guard, "_isolated_recipient", lambda aliases: False)
    assert onboarding_guard.problem(app, "issue_nda", input_ref="synthetic") == ""


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_lapsed_case_with_its_expired_change_reopens_on_both_proofs(mailbox):
    _, held, change = held_change(mailbox)
    set_column(mailbox, "stage", "lapsed")
    event(mailbox.app, "application_lapsed", {"from": "awaiting_answers"})
    past = timezone.now() - timedelta(minutes=1)
    owner_sql(
        mailbox,
        "UPDATE correspondence_addresschange SET expires_at = %s WHERE id = %s",
        [past, change.pk],
    )
    assert address_change.expire_due() == 1
    assert identity_held(mailbox.app)
    assert apply(mailbox)["outcome"] == "started"
    run_worker()
    retention = AddressRetention.objects.get()
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    retention.refresh_from_db()
    change.refresh_from_db()
    assert retention.state == "confirmed" and change.state == "superseded"
    assert change.expires_at == past  # never extended or reset
    assert not identity_held(mailbox.app)
    app = Application.objects.get(pk=mailbox.app.pk)
    assert app.stage == "awaiting_answers"
    assert verified_address(app) == OLD


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("item", ["agent_identity_conflict", "identity_conflict"])
def test_bbl242_any_other_identity_item_refuses_the_start(mailbox, item):
    from correspondence.staff_items import open_item

    held_change(mailbox)
    open_item(item, "synthetic:other", application=mailbox.app)
    assert apply(mailbox)["outcome"] == "identity_held"
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_denied_change_refuses_the_start(mailbox):
    _, _, change = held_change(mailbox)
    answer(mailbox, change.verified_request, OLD, "That address is not mine.")
    assert apply(mailbox)["outcome"] == "change_refused"
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_one_side_only_expires_without_approving(mailbox):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    assert address_retention.expire_due() == 0
    unchanged(mailbox, held)
    owner_sql(
        mailbox,
        "UPDATE correspondence_addressretention SET expires_at = %s WHERE id = %s",
        [timezone.now() - timedelta(minutes=1), retention.pk],
    )
    path = delivered_path(mailbox, retention.other_challenge)
    assert post(path) == 410
    assert address_retention.expire_due() == 1
    retention.refresh_from_db()
    assert retention.state == "expired"
    unchanged(mailbox, held)
    assert onboarding_nda.protected(mailbox.app)
    assert apply(mailbox)["outcome"] == "already_started"  # one per held reply


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_denial_from_the_original_address_stops_it(mailbox):
    held, _, retention = started(mailbox)
    answer(mailbox, retention.verified_request, OLD, "I never sent that. Not me.")
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == (
        "conflict",
        "denied_by_verified_address",
    )
    assert StaffItem.objects.filter(
        reason_code="identity_conflict",
        dedupe_key=f"address_retention:{retention.public_id}",
        status="open",
    ).exists()
    assert post(delivered_path(mailbox, retention.other_challenge)) == 410
    unchanged(mailbox, held)


def _pause(env):
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=env.app.public_ref,
        reason="synthetic",
        actor_ref="user:synthetic",
    )


def _withdraw(env):
    WithdrawalConfirmation.objects.create(
        application=env.app, recipient=OLD, requested_by="user:synthetic"
    )


def _bounce(env):
    from correspondence.staff_items import open_item

    open_item("hard_bounce", "synthetic:bounce", application=env.app)


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("hold", [_pause, _withdraw, _bounce])
def test_bbl242_a_hold_between_the_two_confirmations_admits_nothing(
    mailbox, monkeypatch, hold
):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    other = delivered_path(mailbox, retention.other_challenge)
    hold(mailbox)
    assert post(other) == 410
    retention.refresh_from_db()
    assert retention.state == "pending" and retention.other_confirmed_at is None
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("hold", [_pause, _withdraw, _bounce])
def test_bbl242_the_final_step_rechecks_holds_under_the_lock(
    mailbox, monkeypatch, hold
):
    """Both sides recorded, then a hold before the admission: the sweep's recheck refuses."""
    held, _, retention = started(mailbox)
    final = address_retention.complete_if_ready
    monkeypatch.setattr(address_retention, "complete_if_ready", lambda app: None)
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    monkeypatch.setattr(address_retention, "complete_if_ready", final)
    hold(mailbox)
    address_retention.expire_due()
    retention.refresh_from_db()
    assert retention.state == "pending"
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize(
    "change,reason",
    [
        ("evidence", "evidence_changed"),
        ("text", "held_reply_changed"),
        ("collision", "address_in_use"),
    ],
)
def test_bbl242_a_changed_fact_between_the_confirmations_is_a_conflict(
    mailbox, change, reason
):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    if change == "evidence":
        owner_sql(
            mailbox,
            "UPDATE correspondence_addressretention SET evidence = %s WHERE id = %s",
            [json.dumps({"version": "synthetic"}), retention.pk],
        )
    elif change == "text":
        owner_sql(
            mailbox,
            "UPDATE correspondence_inboundmessage SET derived_text_sha256 = %s WHERE id = %s",
            ["0" * 64, held.pk],
        )
    else:
        Application.objects.create(
            email=NEW, email_key=email_key(NEW), display_name="Synthetic Other"
        )
    confirm_delivered(mailbox, retention.other_challenge)
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == ("conflict", reason)
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_collision_refuses_the_start(mailbox):
    held_change(mailbox)
    Application.objects.create(
        email=NEW, email_key=email_key(NEW), display_name="Synthetic Other"
    )
    assert apply(mailbox)["outcome"] == "address_taken"
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_the_same_sender_is_covered_and_a_third_address_is_untouched(mailbox):
    original, held, _ = held_change(mailbox)
    answer(mailbox, original, NEW, "A second note from my other address.")
    answer(mailbox, original, THIRD, "A note from somewhere else.")
    second = (
        InboundMessage.objects.filter(from_normalized=NEW).exclude(pk=held.pk).get()
    )
    third = InboundMessage.objects.get(from_normalized=THIRD)
    assert apply(mailbox) == {
        "applied": True,
        "held_replies": 2,
        "outcome": "started",
    }
    run_worker()
    retention = AddressRetention.objects.get()
    assert set(retention.held_messages) == {str(held.public_id), str(second.public_id)}
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    for message in (held, second):
        message.refresh_from_db()
        assert message.trust_decision == association.PROVED
        assert not StaffItem.objects.filter(
            reason_code="sender_mismatch",
            dedupe_key=f"inbound:{message.public_id}",
            status="open",
        ).exists()
    third.refresh_from_db()
    assert (third.status, third.trust_decision) == ("exception", "sender_mismatch")
    assert StaffItem.objects.filter(
        dedupe_key=f"inbound:{third.public_id}", status="open"
    ).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_two_unproposed_senders_are_ambiguous(mailbox, monkeypatch):
    from config import authority

    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    original, message = sent_question(mailbox)
    for sender in (NEW, THIRD):
        answer(mailbox, message, sender, "My answer.")
    monkeypatch.setattr(authority, "LIVE", frozenset({"A", "G"}))
    assert not AddressChange.objects.exists()
    assert apply(mailbox)["outcome"] == "ambiguous_sender"


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_later_reply_from_the_retained_address_offers_no_move(mailbox):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    question = Question.objects.filter(application=mailbox.app).get()
    approved = question.message_links.get(purpose="initial").approved_message
    answer(mailbox, approved, NEW, "One more note.")
    assert AddressChange.objects.count() == 1


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_concurrent_confirmations_admit_exactly_once(mailbox):
    held, _, retention = started(mailbox)
    paths = [
        delivered_path(mailbox, retention.verified_request),
        delivered_path(mailbox, retention.other_challenge),
    ]
    results = []

    def confirm(path):
        try:
            results.append(post(path))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=confirm, args=(p,)) for p in paths * 2]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert sorted(results) == [200, 200, 410, 410]
    retention.refresh_from_db()
    assert retention.state == "confirmed"
    assert mailbox.app.events.filter(kind="address_retention_confirmed").count() == 1
    assert (
        PendingAction.objects.filter(
            idempotency_key=f"process_reply:{held.public_id}"
        ).count()
        == 1
    )
