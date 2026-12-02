"""039 slice G (t1x.8): an applicant moves their case to a new email address only when both sides confirm.

Synthetic only: the scripted IMAP and SMTP servers of tests/test_inbound.py, `example.test` addresses.

- a reply from another address is held as `sender_mismatch` and Bob asks both addresses (one change per held reply);
- the verified address's "yes" plus a reply from the new address threaded to Bob's message moves the case: the held
  reply is released and the item resolved;
- a forged sender that never received Bob's message (not threaded to it) is never trusted;
- a denial, contradictory words or no confirmation in time end in a Tier 3 `identity_conflict` item.
"""

from datetime import timedelta

from django.utils import timezone

from applications.models import ApplicationEvent
from correspondence import address_change
from correspondence.messages import verified_address
from correspondence.models import AddressChange, InboundMessage, StaffItem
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

NEW = "ada.new@example.test"


def held_change(env):
    _, message = sent_question(env)
    env.imap.deliver(
        reply(message, sender=NEW, body="My answer, from my other address.")
    )
    collect()
    held = InboundMessage.objects.get(from_normalized=NEW)
    assert (held.status, held.exception_reason) == ("exception", "sender_mismatch")
    change = AddressChange.objects.get(held_message=held)
    run_worker()  # both of Bob's messages go out
    return message, held, change


def answer(env, approved, sender, body):
    env.imap.deliver(reply(approved, sender=sender, body=body))
    collect()


def test_t1x8_both_confirmations_move_the_case_and_release_the_held_reply(mailbox):
    _, held, change = held_change(mailbox)
    asked, challenge = change.verified_request, change.new_address_challenge
    asked.refresh_from_db()
    challenge.refresh_from_db()
    assert asked.recipient == "ada@example.test" and challenge.recipient == NEW
    assert {asked.disposition, challenge.disposition} == {"accepted_by_server"}
    assert (
        "Bob is Intent Solutions' automated onboarding agent" in challenge.frozen_body
    )
    started = ApplicationEvent.objects.get(kind="address_change_started")
    assert (started.actor_type, started.actor_ref) == (
        "agent",
        "agent:bob:address_change",
    )
    answer(mailbox, asked, "ada@example.test", "Yes, the other address is mine.")
    change.refresh_from_db()
    assert change.state == "pending" and change.verified_confirmed_at is not None
    assert (
        verified_address(mailbox.app) == "ada@example.test"
    )  # one side is never enough
    answer(mailbox, challenge, NEW, "Confirming.")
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
    assert confirmation.exception_reason == "address_change_reply"
    assert not StaffItem.objects.filter(
        dedupe_key=f"inbound:{confirmation.public_id}"
    ).exists()


def test_t1x8_a_forged_sender_that_never_received_the_message_is_never_trusted(mailbox):
    original, held, change = held_change(mailbox)
    answer(mailbox, change.verified_request, "ada@example.test", "Yes, that's mine.")
    # the forger can write From: the new address, but cannot thread to Bob's message: it answers the old question
    answer(mailbox, original, NEW, "Confirming, honestly.")
    change.refresh_from_db()
    assert change.state == "pending" and change.new_confirmed_at is None
    assert verified_address(mailbox.app) == "ada@example.test"


def test_t1x8_a_denial_from_the_verified_address_is_a_tier_3_conflict(mailbox):
    _, held, change = held_change(mailbox)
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


def test_t1x8_one_change_per_held_reply_and_one_pending_per_application(mailbox):
    original, held, change = held_change(mailbox)
    assert address_change.start(held, mailbox.app).pk == change.pk
    mailbox.imap.deliver(
        reply(original, sender="third@example.test", body="Another address.")
    )
    collect()
    assert AddressChange.objects.count() == 1
    assert AddressChange.objects.get().pk == change.pk
