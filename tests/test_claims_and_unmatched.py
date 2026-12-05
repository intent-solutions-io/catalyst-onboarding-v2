"""9kg.105 and 9kg.106 (slice J of 039): a case with no claim fields goes on to assessment instead of parking, and
unmatched mail is filed by rule (attached to the one open applicant whose address sent it, otherwise one rolling digest
item). Synthetic data only."""

import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from applications.models import ApplicationEvent
from assessments import coordinator
from config import authority
from correspondence.models import InboundMessage, StaffItem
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
    from correspondence.processing import digest_messages, review_digest
    from correspondence.common import Refused
    from correspondence.processing import resolve_exception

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
