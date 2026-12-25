"""9kg.105 and 9kg.106 (slice J of 039): a case with no claim fields goes on to assessment instead of parking, and
unmatched mail is filed by rule (attached to the one open applicant whose address sent it, otherwise one rolling digest
item). Synthetic data only."""

import json
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from applications.models import ApplicationEvent
from assessments import coordinator
from config import authority
from correspondence.health import reply_health
from correspondence.models import InboundMessage, StaffItem
from correspondence.processing import (
    digest_messages,
    resolve_exception,
    review_digest,
)
from tests.test_inbound import collect, mailbox, reply, sent_question, tls  # noqa: F401  (fixtures and helpers)
from tests.test_outbound import p2, ready, verified_application  # noqa: F401
from workflow.models import PendingAction

# --- 9kg.105 ------------------------------------------------------------------------------------------------------


def _strip_claims(env, app):
    """Synthetic setup: the adopted submission carries no `claims` (no link, credential or work text was given)."""
    version = app.adoptions.get().submission_version
    fields = dict(version.submitted_fields or {})
    fields.pop("claims", None)
    owner = env.committed.connect("owner", autocommit=True)
    owner.execute("ALTER TABLE applications_submissionversion DISABLE TRIGGER USER")
    try:
        owner.execute(
            "UPDATE applications_submissionversion SET submitted_fields = %s::jsonb WHERE id = %s",
            [json.dumps(fields), version.pk],
        )
    finally:
        owner.execute("ALTER TABLE applications_submissionversion ENABLE TRIGGER USER")


def _evidence_start(app):
    return PendingAction.objects.get(
        kind="start_evidence_collection", subject_id=app.public_ref
    )


def _run_start(app):
    from assessments.collection import StartEvidenceCollection
    from workflow import ledger

    PendingAction.objects.filter(pk=_evidence_start(app).pk).update(status="queued")
    handler = StartEvidenceCollection()
    claim = ledger.claim_next({handler.kind: handler})
    handler.run(claim)
    app.refresh_from_db()


@pytest.mark.usefixtures("runtime_agent")
def test_9kg105_a_case_with_no_claims_goes_on_to_assessment_instead_of_parking(p2):
    app = verified_application()
    _strip_claims(p2, app)
    _run_start(app)
    assert app.stage in ("assessing", "evidence")
    assert not StaffItem.objects.filter(
        application=app, reason_code="claims_missing", status="open"
    ).exists()
    started = ApplicationEvent.objects.get(
        application=app, kind="evidence_collection_started"
    )
    assert started.data["claims"] == "absent_proceeding" and started.data["items"] == 0


@pytest.mark.usefixtures("runtime_agent")
def test_9kg105_without_slice_j_a_case_with_no_claims_still_parks(p2, monkeypatch):
    monkeypatch.setattr(authority, "LIVE", authority.LIVE - {"J"})
    app = verified_application()
    _strip_claims(p2, app)
    _run_start(app)
    assert app.stage == "contact_verified"
    assert StaffItem.objects.filter(
        application=app, reason_code="claims_missing", status="open"
    ).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_9kg105_the_coordinator_moves_a_parked_case_on(p2, monkeypatch):
    monkeypatch.setattr(authority, "LIVE", authority.LIVE - {"J"})
    app = verified_application()
    _strip_claims(p2, app)
    _run_start(app)  # parked, as production cases were before slice J
    monkeypatch.setattr(authority, "LIVE", authority.LIVE | {"J"})
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind, verdict.action) == (
        "claims_missing",
        coordinator.NEXT,
        "proceed_without_claims",
    )
    assert coordinator.CAPABILITIES["proceed_without_claims"](app) == "queued"
    assert not StaffItem.objects.filter(
        application=app, reason_code="claims_missing", status="open"
    ).exists()
    original = PendingAction.objects.get(
        kind="start_evidence_collection", subject_id=app.public_ref, status="done"
    )
    recovery = PendingAction.objects.get(
        idempotency_key=f"claims_missing_recovery:{original.pk}"
    )
    assert original.completed_at and original.attempts > 0
    assert (recovery.status, recovery.input_ref) == ("queued", original.input_ref)
    from assessments.collection import StartEvidenceCollection
    from workflow import ledger

    handler = StartEvidenceCollection()
    assert ledger.run_one({handler.kind: handler})
    recovery.refresh_from_db()
    assert recovery.status == "done"
    assert (
        coordinator.CAPABILITIES["proceed_without_claims"](app)
        == "recovery_already_attempted"
    )
    assert (
        PendingAction.objects.filter(
            kind=handler.kind, subject_id=app.public_ref
        ).count()
        == 2
    )
    assert ApplicationEvent.objects.filter(
        application=app, kind="staff_item_resolved", actor_type="agent"
    ).exists()


# --- 9kg.106 ------------------------------------------------------------------------------------------------------


def _stranger(message, n):
    return reply(
        message,
        in_reply_to=False,
        sender=f"stranger{n}@unknown.example.test",
        message_id=f"<u{n}@unknown.example.test>",
    )


@pytest.mark.usefixtures("runtime_agent")
def test_9kg106_unthreaded_mail_from_an_open_applicant_is_attached_to_that_case(
    mailbox,
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    collect()
    inbound = InboundMessage.objects.get()
    assert (inbound.exception_reason, inbound.application_id) == (
        "unmatched_known_applicant",
        mailbox.app.pk,
    )
    items = StaffItem.objects.filter(
        application=mailbox.app, reason_code="unmatched_known_applicant", status="open"
    )
    assert items.count() == 1


@pytest.mark.usefixtures("runtime_agent")
def test_9kg106_mail_from_unknown_senders_opens_one_rolling_digest_item(mailbox):
    _, message = sent_question(mailbox)
    for n in range(3):
        mailbox.imap.deliver(_stranger(message, n))
    collect()
    held = InboundMessage.objects.filter(exception_reason="unmatched")
    assert held.count() == 3 and all(m.application_id is None for m in held)
    assert StaffItem.objects.filter(reason_code="unmatched", status="open").count() == 0
    assert (
        StaffItem.objects.filter(
            reason_code="unmatched_mail_digest", status="open"
        ).count()
        == 1
    )


@pytest.mark.usefixtures("runtime_agent")
def test_9kg106_the_rollup_refiles_existing_unmatched_items(mailbox, monkeypatch):
    monkeypatch.setattr(authority, "LIVE", authority.LIVE - {"J"})
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    mailbox.imap.deliver(_stranger(message, 9))
    collect()
    assert (
        StaffItem.objects.filter(reason_code="unmatched", status="open").count() == 2
    )  # one each, as before
    with pytest.raises(CommandError):
        call_command(
            "correspondence_unmatched_rollup", stdout=StringIO()
        )  # refused until slice J is live
    monkeypatch.setattr(authority, "LIVE", authority.LIVE | {"J"})
    dry = StringIO()
    call_command("correspondence_unmatched_rollup", stdout=dry)
    assert (
        "'attached_to_applicant': 1" in dry.getvalue()
        and "'rolled_into_digest': 1" in dry.getvalue()
    )
    assert (
        StaffItem.objects.filter(reason_code="unmatched", status="open").count() == 2
    )  # a dry run changes nothing
    call_command("correspondence_unmatched_rollup", "--apply", stdout=StringIO())
    assert StaffItem.objects.filter(reason_code="unmatched", status="open").count() == 0
    attached = StaffItem.objects.filter(
        reason_code="unmatched_known_applicant", application=mailbox.app, status="open"
    )
    assert attached.count() == 1
    assert (
        StaffItem.objects.filter(
            reason_code="unmatched_mail_digest", status="open"
        ).count()
        == 1
    )

    # Acknowledgment identifies exactly the examined message. Later arrivals and escalations remain visible.
    from correspondence.common import Refused

    item = StaffItem.objects.get(reason_code="unmatched_mail_digest", status="open")
    with pytest.raises(Refused):
        resolve_exception(item.pk, "acknowledge", mailbox.operator)
    pending = digest_messages().get()
    current = review_digest(item, [pending.public_id], "needs_review", mailbox.operator)
    assert not digest_messages().exists() and current.status == "open"
    assert StaffItem.objects.filter(
        reason_code="unmatched_review",
        dedupe_key=f"inbound:{pending.public_id}",
        status="open",
    ).exists()
    mailbox.imap.deliver(_stranger(message, 10))
    collect()
    assert digest_messages().count() == 1
    review_digest(
        current, [digest_messages().get().public_id], "examined", mailbox.operator
    )
    assert StaffItem.objects.filter(
        reason_code="unmatched_review", status="open"
    ).exists()


# --- bbl.25.20 ----------------------------------------------------------------------------------------------------


def _digest():
    out = StringIO()
    call_command("catalyst_owner_digest", stdout=out)
    return out.getvalue()


def _reported():
    """What the daily digest says about mail that belongs to no application."""
    [line] = [
        line
        for line in _digest().splitlines()
        if line.startswith("Mail without an application")
    ]
    return line.removeprefix("Mail without an application, ")


def _counts():
    report = reply_health()
    return (
        report["mail_without_a_case"],
        report["own_notices_without_a_case"],
        "mail_without_a_case" in report["anomalies"],
    )


class _Clock:
    """A clock that runs some hours ahead, for the health report only: the database lets nobody move an arrival time."""

    def __init__(self, hours, since=None):
        self.now = lambda: (since or timezone.now()) + timedelta(hours=hours)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl25_20_a_letter_that_belongs_to_no_application_is_reported_until_somebody_looked_at_it(
    mailbox, monkeypatch
):
    assert _counts() == (0, 0, False)
    assert _reported() == (
        "not looked at yet: 0 (besides 0 from our own address and 0 marked as automatic)"
    )
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(_stranger(message, 1))
    collect()
    assert _counts() == (1, 0, False)  # reported at once, an alarm after a day
    [letter] = digest_messages()
    assert _reported() == (
        f"not looked at yet: 1, oldest since {letter.received_at:%Y-%m-%d}"
        " (besides 0 from our own address and 0 marked as automatic)"
    )
    monkeypatch.setattr("correspondence.health.timezone", _Clock(25))
    report = reply_health()
    assert _counts() == (1, 0, True)
    assert report["oldest_mail_without_a_case_seconds"] >= 25 * 3600
    for text in (_digest(), json.dumps(report)):
        assert letter.from_address not in text and str(letter.public_id) not in text
    # Kept open for a person, it still counts; it leaves the report once that person settled it.
    review_digest(
        StaffItem.objects.get(reason_code="unmatched_mail_digest", status="open"),
        [letter.public_id],
        "needs_review",
        mailbox.operator,
    )
    assert _counts() == (1, 0, True)
    resolve_exception(
        StaffItem.objects.get(reason_code="unmatched_review").pk,
        "dismiss",
        mailbox.operator,
        note="synthetic",
    )
    assert _counts() == (0, 0, False)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl25_20_a_newer_letter_never_makes_the_oldest_look_younger(
    mailbox, monkeypatch
):
    _, message = sent_question(mailbox)
    for number in (1, 2):
        mailbox.imap.deliver(_stranger(message, number))
        collect()
    older, newer = digest_messages()
    assert older.received_at < newer.received_at
    # A day has passed for the older letter and not yet for the newer one.
    between = older.received_at + (newer.received_at - older.received_at) / 2
    monkeypatch.setattr("correspondence.health.timezone", _Clock(24, since=between))
    assert _counts() == (2, 0, True)
    assert reply_health()["oldest_mail_without_a_case_seconds"] >= 24 * 3600


@pytest.mark.usefixtures("runtime_agent")
def test_bbl25_20_two_different_letters_with_one_message_id_both_count(mailbox):
    _, message = sent_question(mailbox)
    for body in ("A first synthetic letter.", "A second synthetic letter."):
        mailbox.imap.deliver(
            reply(
                message,
                in_reply_to=False,
                sender="stranger1@unknown.example.test",
                message_id="one-id",
                body=body,
            )
        )
    collect()
    assert sorted(
        InboundMessage.objects.values_list("exception_reason", flat=True)
    ) == ["message_id_conflict", "unmatched"]
    assert _counts() == (2, 0, False)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl25_20_our_own_notices_are_counted_apart_and_listed_last(
    mailbox, settings, monkeypatch
):
    _, message = sent_question(mailbox)
    ours = settings.DEFAULT_FROM_EMAIL
    for sender in (ours, ours.upper()):  # a sender line may be written in any case
        mailbox.imap.deliver(reply(message, in_reply_to=False, sender=sender))
    collect()
    with monkeypatch.context() as later:
        later.setattr("correspondence.health.timezone", _Clock(48))
        assert _counts() == (0, 2, False)  # never an alarm, never out of sight
    assert _reported() == (
        "not looked at yet: 0 (besides 2 from our own address and 0 marked as automatic)"
    )
    mailbox.imap.deliver(_stranger(message, 2))
    collect()
    assert [m.own for m in digest_messages()] == [False, True, True]
    assert _counts() == (1, 2, False)
    item = StaffItem.objects.get(reason_code="unmatched_mail_digest", status="open")
    client = Client()
    client.force_login(type(mailbox.operator).objects.get(pk=mailbox.operator.pk))
    text = client.get(
        reverse("correspondence_staff:item", args=[item.public_id])
    ).content.decode()
    assert (
        "3 unexamined: 1 from somebody else (0 of them marked as automatic), listed first"
        in text
    )
    assert text.count("(from our own address)") == 2
    review_digest(item, [digest_messages()[0].public_id], "examined", mailbox.operator)
    assert _counts() == (0, 2, False)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl25_20_a_letter_too_large_to_read_counts_and_machine_mail_is_counted_apart(
    mailbox, settings
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(
            message,
            in_reply_to=False,
            sender="robot@unknown.example.test",
            headers=("Auto-Submitted: auto-replied",),
        )
    )
    collect()
    robot = InboundMessage.objects.get()
    assert (robot.classification, robot.exception_reason) == ("automatic", "unmatched")
    assert _counts() == (0, 0, False)
    assert reply_health()["machine_mail_without_a_case"] == 1  # apart, never dropped
    assert "and 1 marked as automatic)" in _reported()
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = 200
    mailbox.imap.deliver(_stranger(message, 3))
    collect()
    item = StaffItem.objects.get(reason_code="inbound_oversize", status="open")
    assert _counts() == (1, 0, False)
    resolve_exception(item.pk, "acknowledge", mailbox.operator)
    assert _counts() == (0, 0, False)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl25_20_a_failing_check_is_named_and_the_digest_still_goes_out(
    mailbox, monkeypatch
):
    def broken():
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1/0")  # a database error, which ends a transaction

    monkeypatch.setattr(coordinator, "mail_without_a_case", broken)
    assert _reported() == "check failed (defect): DataError"
    assert "Health still active" in _digest()
