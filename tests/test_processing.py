"""P2 task 2B.3, reply processing and staff resolution (016 section 4 D and C4, F, 3.8; owner decisions D-27, D-28,
D-30, D-31): TEST-P2-02, 06, 08 to 10, 32 to 34, 43, 44, 53, 54, the 2B.3 services of 52, G2 and G6 for
questions, and staff attention reading open staff items (M9, 2B.3 part).

Synthetic only, against the scripted SMTP and IMAP servers of tests/test_inbound.py.
"""

import json
import threading
import uuid
from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.apps import apps
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.utils import timezone

from applications import staff as staff_view
from applications.models import Application, ApplicationEvent, VersionAdoption
from correspondence import processing, reply_review
from correspondence.health import reply_health
from correspondence.models import (
    InboundMessage,
    Question,
    QuestionReplyLink,
    StaffItem,
    StaffItemResolution,
)
from correspondence.outbound import Refused
from tests import support
from tests.test_inbound import collect, mailbox, reply, sent_question, tls  # noqa: F401  (fixtures and helpers)
from tests.test_outbound import p2, ready, run_worker, staff  # noqa: F401
from workflow.models import AutomationPause, PendingAction


def processed():
    run_worker()  # process_reply actions run in the worker; held interpret_reply actions never do


def delivered(env, **kwargs):
    question, message = sent_question(env)
    env.imap.deliver(reply(message, **kwargs))
    collect()
    processed()
    return question, message, InboundMessage.objects.order_by("-id").first()


def bounce(message, status="5.1.1", recipient="ada@example.test"):
    from correspondence.outbound import message_id

    return (
        b"From: MAILER-DAEMON@synthetic.example.test\r\nMessage-ID: <"
        + uuid.uuid4().hex.encode()
        + b"@synthetic.example.test>\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/report; report-type=delivery-status; boundary=r\r\n\r\n"
        b"--r\r\nContent-Type: text/plain\r\n\r\nDelivery report.\r\n"
        b"--r\r\nContent-Type: message/delivery-status\r\n\r\nReporting-MTA: dns; synthetic.example.test\r\n\r\n"
        b"Final-Recipient: rfc822; "
        + recipient.encode()
        + b"\r\nAction: failed\r\nStatus: "
        + status.encode()
        + b"\r\n\r\n"
        b"--r\r\nContent-Type: text/rfc822-headers\r\n\r\nMessage-ID: "
        + message_id(message.send_ref).encode()
        + b"\r\n\r\n--r--\r\n"
    )


def paused(env):
    return AutomationPause.objects.filter(
        subject_type="application", subject_id=env.app.public_ref
    ).exists()


# --- D1: automatic messages, loops, bounces -------------------------------------------------------------------


def test_p2_10_02_a_single_autoresponder_is_classified_never_answered_and_neither_suppresses_nor_pauses(
    mailbox,
):
    question, _, received = delivered(
        mailbox, headers=["Auto-Submitted: auto-replied"], body="I am away."
    )
    question.refresh_from_db()
    assert (received.classification, received.status) == (
        "automatic",
        "automated_reply",
    )
    assert question.status == "open" and QuestionReplyLink.objects.count() == 0
    assert (
        not paused(mailbox)
        and not StaffItem.objects.filter(reason_code="loop_threshold").exists()
    )
    assert len(mailbox.server.messages) == 1  # never answered


def test_p2_34_02_the_loop_threshold_pauses_automation_and_opens_a_staff_item(mailbox):
    _, message = sent_question(mailbox)
    for _ in range(3):
        mailbox.imap.deliver(
            reply(
                message,
                headers=["Auto-Submitted: auto-replied"],
                body=f"away {uuid.uuid4().hex}",
            )
        )
    collect()
    processed()
    assert paused(mailbox)
    assert (
        StaffItem.objects.filter(reason_code="loop_threshold", status="open").count()
        == 1
    )


@pytest.mark.parametrize(
    ("status", "recipient", "pauses"),
    [
        ("5.1.1", "ada@example.test", True),
        ("4.2.2", "ada@example.test", False),
        ("5.1.1", "someone-else@example.test", False),
    ],
    ids=["hard", "soft", "forged-recipient"],
)
def test_p2_33_only_a_hard_bounce_for_our_message_and_the_verified_recipient_pauses(
    mailbox, status, recipient, pauses
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(bounce(message, status, recipient))
    collect()
    processed()
    received = InboundMessage.objects.get()
    assert (received.classification, received.status) == ("bounce", "processed")
    assert paused(mailbox) is pauses
    assert StaffItem.objects.filter(reason_code="hard_bounce").exists() is pauses


# --- D2, D3, D4: a person's reply and staff decisions ----------------------------------------------------------


def test_p2_43_a_persons_reply_holds_interpretation_for_p3_and_asks_staff(mailbox):
    question, _, received = delivered(mailbox)
    [held] = PendingAction.objects.filter(kind="interpret_reply")
    received.refresh_from_db()
    pin = f"{received.derived_text_sha256[:16]}:{received.derivation_version}.{received.redaction_version}"
    assert (
        held.status == "held"
        and held.input_ref == f"{received.public_id}:{question.public_id}:{pin}"
    )
    processed()
    held.refresh_from_db()
    assert (
        held.status == "held"
    )  # never claimed: no handler, and held is never claimable
    assert received.status == "awaiting_processing"
    assert (
        StaffItem.objects.filter(
            reason_code="reply_needs_review", status="open"
        ).count()
        == 1
    )


def test_p2_43_correspondence_imports_no_model_client():
    for path in Path(support.ROOT, "correspondence").rglob("*.py"):
        text = path.read_text().lower()
        for banned in (
            "pydantic_ai",
            "import openai",
            "import anthropic",
            "minimax",
            "from openai",
            "from anthropic",
        ):
            assert banned not in text, (path.name, banned)


@pytest.mark.parametrize(
    ("outcome", "status"),
    [
        ("satisfied", "satisfied"),
        ("partial", "partially_answered"),
        ("not_addressed", "open"),
    ],
)
def test_p2_08_09_staff_confirm_each_outcome_and_a_reply_never_satisfies_by_itself(
    mailbox, outcome, status
):
    question, _, received = delivered(mailbox)
    question.refresh_from_db()
    assert question.status == "reply_pending"  # not satisfied by the reply alone
    processing.confirm_question_outcome(
        received.pk, {question.pk: outcome}, mailbox.operator, note="synthetic"
    )
    question.refresh_from_db()
    received.refresh_from_db()
    assert question.status == status and received.status == "processed"
    assert PendingAction.objects.get(kind="interpret_reply").status == "cancelled"
    [item] = StaffItem.objects.filter(reason_code="reply_needs_review")
    assert (
        item.status == "resolved"
        and StaffItemResolution.objects.get(item=item).resolution_code == "confirmed"
    )
    assert (
        Application.objects.get(pk=mailbox.app.pk).stage == mailbox.app.stage
    )  # P2 changes no stage (ADR-13)


def test_p2_32_staff_confirmation_and_process_reply_race_and_exactly_one_decides(
    mailbox,
):
    question, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message))
    collect()  # the worker also runs process_reply: interpretation is held and staff are asked
    received = InboundMessage.objects.get()
    results, barrier = [], threading.Barrier(2)

    def confirm():
        barrier.wait(10)
        try:
            processing.confirm_question_outcome(
                received.pk, {question.pk: "satisfied"}, mailbox.operator
            )
            results.append("confirmed")
        except Refused as exc:
            results.append(str(exc))

    threads = [mailbox.committed.thread(confirm) for _ in range(2)]
    for t in threads:
        t.join(30)
    assert sorted(results) == ["confirmed", "reply_already_decided"]
    # A process_reply that runs after the decision (re-queued here) finds the reply decided and does nothing.
    from django.db.models.functions import Now

    PendingAction.objects.filter(kind="process_reply").update(
        status="queued", due_at=Now(), attempts=0
    )
    processed()
    question.refresh_from_db()
    assert question.status == "satisfied"
    assert not PendingAction.objects.filter(
        kind="interpret_reply", status="held"
    ).exists()
    assert (
        StaffItem.objects.filter(
            reason_code="reply_needs_review", status="open"
        ).count()
        == 0
    )


def test_d4_a_reply_with_pending_questions_cannot_be_closed_without_outcomes(mailbox):
    _, _, received = delivered(mailbox)
    with pytest.raises(Refused, match="pending_questions_need_outcomes"):
        processing.close_reply_without_outcome(received.pk, mailbox.operator)


# --- C4 and F: exception resolution ----------------------------------------------------------------------------


def _without_slice_j(monkeypatch):
    from config import authority

    monkeypatch.setattr(authority, "LIVE", authority.LIVE - {"J"})


def test_p2_06_53_an_unmatched_message_is_resolved_without_ssh_and_leaves_a_record_without_an_application(
    mailbox, monkeypatch
):
    _without_slice_j(
        monkeypatch
    )  # proves the per-message staff path, the fallback when slice J is off
    _, message = sent_question(mailbox)
    applications_before = Application.objects.count()
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    collect()
    [item] = StaffItem.objects.filter(reason_code="unmatched")
    assert item.application_id is None
    processing.resolve_exception(
        item.pk, "dismiss", mailbox.operator, note="synthetic spam"
    )
    item.refresh_from_db()
    resolution = StaffItemResolution.objects.get(item=item)
    assert (
        item.status == "resolved"
        and resolution.resolution_code == "dismiss"
        and resolution.note == "synthetic spam"
    )
    assert InboundMessage.objects.get().status == "processed"
    assert Application.objects.count() == applications_before  # no dummy application
    conn = mailbox.committed.connect("app")
    from psycopg import errors

    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(
            "UPDATE correspondence_staffitemresolution SET resolution_code = 'x'"
        )
    conn.rollback()


def test_p2_54_associating_an_unverified_reply_needs_the_decision_maker_and_changes_no_identity(
    mailbox, settings
):
    settings.CATALYST_REPLY_TRUST = (
        "provider_dmarc"  # the table under which a reply without a result is held (037)
    )
    question, message = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(message, auth=None)
    )  # unverified: no effect until staff associate it
    collect()
    [item] = StaffItem.objects.filter(reason_code="reply_unverified")
    adoption_before = list(
        VersionAdoption.objects.values_list(
            "id", "via_challenge_id", "submission_version_id"
        )
    )
    app_before = (
        Application.objects.filter(pk=mailbox.app.pk)
        .values("email", "email_key", "stage", "contact_verified_at")
        .get()
    )
    with pytest.raises(PermissionDenied):
        processing.resolve_exception(item.pk, "associate", mailbox.operator)
    processing.resolve_exception(item.pk, "associate", mailbox.decider)
    question.refresh_from_db()
    assert (
        question.status == "reply_pending"
    )  # now it behaves as trusted, for this message only
    assert InboundMessage.objects.get().trust_decision == "staff_associated"
    assert (
        list(
            VersionAdoption.objects.values_list(
                "id", "via_challenge_id", "submission_version_id"
            )
        )
        == adoption_before
    )
    assert (
        Application.objects.filter(pk=mailbox.app.pk)
        .values("email", "email_key", "stage", "contact_verified_at")
        .get()
        == app_before
    )
    processed()
    assert (
        StaffItem.objects.filter(
            reason_code="reply_needs_review", status="open"
        ).count()
        == 1
    )


def test_c4_resolution_codes_are_an_allow_list_per_reason(mailbox):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, sender="someone-else@example.test"))
    collect()
    [item] = StaffItem.objects.filter(reason_code="sender_mismatch")
    with pytest.raises(Refused, match="not_allowed"):
        processing.resolve_exception(
            item.pk, "associate", mailbox.decider
        )  # a mismatched sender is never associated
    processing.resolve_exception(item.pk, "mark_spoof", mailbox.decider)
    assert StaffItemResolution.objects.get(item=item).resolution_code == "mark_spoof"


def associated_reply_without_questions(mailbox, monkeypatch):
    _without_slice_j(
        monkeypatch
    )  # the per-message staff path (slice J attaches this sender's mail by rule)
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    collect()
    [item] = StaffItem.objects.filter(reason_code="unmatched")
    processing.resolve_exception(
        item.pk, "associate", mailbox.decider, target_application_id=mailbox.app.pk
    )
    processed()
    received = InboundMessage.objects.get()
    assert (
        received.status == "awaiting_processing"
        and QuestionReplyLink.objects.count() == 0
    )
    return received


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("no_question_outcome", "unknown_historical_handling"),
        ("informational_no_response", "informational_no_response"),
    ],
)
def test_d4_an_associated_unmatched_reply_without_questions_is_closed_by_staff(
    mailbox, monkeypatch, reason, expected
):
    received = associated_reply_without_questions(mailbox, monkeypatch)
    processing.close_reply_without_outcome(received.pk, mailbox.operator, reason)
    received.refresh_from_db()
    assert received.status == "processed"
    evidence = reply_review.response_evidence(received)
    assert evidence["review"] == "review_resolved"
    assert evidence["response"] == expected
    assert (
        StaffItem.objects.filter(
            reason_code="reply_needs_review", status="open"
        ).count()
        == 0
    )


def test_staff_reply_accounting_requires_a_bound_accepted_response(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    from correspondence import staff_actions
    from tests.test_outbound import verified_application

    received = associated_reply_without_questions(mailbox, monkeypatch)

    def freeze(app):
        draft = staff_actions.preview_staff_message(
            app.pk,
            mailbox.operator,
            "Synthetic follow-up",
            "The requested synthetic answer.",
        )
        return staff_actions.confirm_staff_message(
            draft.pk, draft.content_sha256, mailbox.operator
        )

    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    other = verified_application("other@example.test")
    other_answer = freeze(other)
    answer = freeze(mailbox.app)

    # An established member can receive the independently reconciled service response.
    # The real dispatch guard uses the production profile; SMTP and IMAP stay local fakes.
    from django.test import override_settings
    from tests.support import on_file
    from workflow import onboarding_guard

    on_file(mailbox.app.email, "--user-agreement", "Synthetic prior membership")
    evaluate = onboarding_guard.problem

    def production_check(*args, **kwargs):
        with override_settings(CATALYST_ENV="production"):
            return evaluate(*args, **kwargs)

    monkeypatch.setattr(onboarding_guard, "problem", production_check)
    assert (
        production_check(mailbox.app, "staff_message", input_ref=answer.send_ref)
        == "onboarding_existing_member"
    )
    assert (
        production_check(
            mailbox.app,
            "staff_message",
            input_ref=answer.send_ref,
            service_digest="wrong-digest",
        )
        == "onboarding_existing_member"
    )

    def close_with(ref):
        processing.close_reply_without_outcome(
            received.pk, mailbox.operator, "staff_response_accepted", send_ref=ref
        )

    with pytest.raises(Refused, match="accepted_staff_response_required"):
        close_with(str(answer.send_ref))
    run_worker()
    for ref in ("malformed", str(other_answer.send_ref)):
        with pytest.raises(Refused, match="accepted_staff_response_required"):
            close_with(ref)
    # Even an accepted same-case message is not linked solely by chronology.
    assert (
        reply_review.response_evidence(received)["review"]
        == "staff_response_outstanding"
    )
    assert (
        reply_review.response_evidence(received)["response"]
        == "unknown_historical_handling"
    )
    close_with(str(answer.send_ref))
    received.refresh_from_db()
    evidence = reply_review.response_evidence(received)
    assert evidence["review"] == "review_resolved"
    assert evidence["response"] == "smtp_accepted_filed"
    assert not evidence["awaiting_flag_superseded"]
    # An older processing flag is explained without mutating it or sending again.
    InboundMessage.objects.filter(pk=received.pk).update(status="awaiting_processing")
    received.refresh_from_db()
    assert reply_review.response_evidence(received)["awaiting_flag_superseded"]
    assert InboundMessage.objects.get(pk=received.pk).status == "awaiting_processing"


def test_dy7915_a_queued_retry_after_a_channel_block_reads_as_a_temporary_failure_not_a_failure(
    mailbox, monkeypatch, settings
):
    """The response evidence of a reply whose staff answer was refused by the channel and is queued for retry: while the
    message is active it is `temporary_send_failure`; once the ladder is spent and the message is disposed it is
    `send_failed`."""
    from correspondence import staff_actions
    from correspondence.models import ApprovedMessage, StaffItem
    from correspondence.staff_items import resolve_item
    from tests.smtp_server import ScriptedSMTP
    from tests.test_outbound import no_blind_retry

    no_blind_retry(monkeypatch)
    settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS = (3600, 3600, 3600, 3600)
    received = associated_reply_without_questions(mailbox, monkeypatch)
    draft = staff_actions.preview_staff_message(
        mailbox.app.pk, mailbox.operator, "Synthetic follow-up", "A synthetic answer."
    )
    answer = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, mailbox.operator
    )
    mailbox.use(ScriptedSMTP({"greeting": [421, 220]}))
    run_worker()
    answer.refresh_from_db()
    assert (
        answer.disposition == "active" and mailbox.server.connections == 1
    )  # refused once, queued
    [item] = StaffItem.objects.filter(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{received.public_id}"
    )
    assert resolve_item(
        item,
        code="closed_without_outcome",
        actor_ref=f"user:{mailbox.operator.pk}",
        effects={"reason": "staff_response_accepted", "send_ref": str(answer.send_ref)},
    )
    assert (
        reply_review.response_evidence(received)["response"] == "temporary_send_failure"
    )
    ApprovedMessage.objects.filter(pk=answer.pk).update(disposition="transport_blocked")
    assert reply_review.response_evidence(received)["response"] == "send_failed"


def test_p2_52_each_2b3_service_needs_its_role(mailbox):
    question, _, received = delivered(mailbox)
    reader = staff(mailbox, "reader", "Read-only staff")
    superuser = staff(mailbox, "root", superuser=True)
    for user in (reader, superuser, mailbox.owner):
        with pytest.raises(PermissionDenied):
            processing.confirm_question_outcome(
                received.pk, {question.pk: "satisfied"}, user
            )
    processing.confirm_question_outcome(
        received.pk, {question.pk: "satisfied"}, mailbox.decider
    )


# --- 3.8, M9 (2B.3 part): staff attention reads open staff items ----------------------------------------------


def test_m9_staff_attention_reads_open_items_and_resolving_clears_it(mailbox):
    from django.test import Client
    from urllib.parse import urlencode

    from django.urls import reverse

    Client().post(
        reverse("applications:request_access"),
        urlencode(
            {
                "name": "Ada Example",
                "email": "ada@example.test",
                "reason": "A repeat after verification.",
                **support.INTAKE_ANSWERS,
            }
        ),
        content_type="application/x-www-form-urlencoded",
    )
    [item] = StaffItem.objects.filter(reason_code="repeat_after_verification")
    assert item.application_id == mailbox.app.pk and item.dedupe_key.startswith(
        "event:"
    )

    def flagged():
        return Application.objects.filter(
            staff_view.attention_q(), pk=mailbox.app.pk
        ).exists()

    assert flagged()
    assert "(version 2)" in staff_view.describe_attention(item)
    processing.resolve_exception(item.pk, "acknowledge", mailbox.decider)
    assert not flagged()


def test_m9_the_migration_opens_one_item_for_each_earlier_attention_event(mailbox):
    import importlib

    from applications.models import ApplicationEvent

    event = ApplicationEvent.objects.create(
        application=mailbox.app,
        kind="needs_staff_attention",
        actor_type="system",
        data={"reason": "repeat_after_verification", "version_number": 9},
    )
    migration = importlib.import_module(
        "correspondence.migrations.0008_reply_processing_groups_and_s1_items"
    )
    migration.open_items_for_s1_events(apps, None)
    migration.open_items_for_s1_events(apps, None)  # idempotent
    assert (
        StaffItem.objects.filter(dedupe_key=f"event:{event.pk}", status="open").count()
        == 1
    )


# --- quote stripping (TEST-P2-44) and health (G2, G6) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "stripped"),
    [
        (
            "My answer.\n\nOn Tue, 13 Oct 2026, Catalyst wrote:\n> the question\n",
            "My answer.",
        ),
        ("Line one\n> quoted\nLine two", "Line one\nLine two"),
        ("Answer\n-----Original Message-----\nold text", "Answer"),
        ("> only quoted", ""),
        (  # bbl.25.18: the last line of the answer begins like an attribution, and the real one follows at once
            "Hello,\nOn second thought, I would like to withdraw.\nOn 11/6/26 3:04 PM, Synthetic Team wrote:\n> q",
            "Hello,\nOn second thought, I would like to withdraw.",
        ),
    ],
)
def test_p2_44_quote_stripping_golden_cases(text, stripped):
    assert processing.QUOTE_STRIP_VERSION == 2
    assert processing.strip_quotes(text) == stripped


def test_g2_g6_reply_health(mailbox):
    question, _, received = delivered(mailbox)
    report = reply_health()
    assert report["awaiting_processing"] == 1 and report["anomalies"] == []
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE correspondence_questionreplylink SET state = 'applied'"
    )  # an inconsistency, seeded
    assert reply_health()["anomalies"] == ["reply_pending_without_link"]


# --- review fixes (QA, architecture, data and P3-interface reviews of PR #23) ----------------------------------


def test_a_reply_whose_processing_fails_finally_goes_to_staff_not_silence(
    mailbox, monkeypatch
):
    def defect(self, application, message):
        raise RuntimeError("simulated handler defect")

    monkeypatch.setattr(processing.ProcessReply, "_person", defect)
    question, _, received = delivered(mailbox)
    received.refresh_from_db()
    assert (received.status, received.exception_reason) == (
        "exception",
        "processing_error",
    )
    [item] = StaffItem.objects.filter(reason_code="processing_error", status="open")
    processing.resolve_exception(
        item.pk, "acknowledge", mailbox.operator
    )  # resolvable, not stuck
    item.refresh_from_db()
    assert item.status == "resolved"


def test_p2_32_staff_confirm_while_process_reply_holds_the_lock(mailbox, monkeypatch):
    import time

    question, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message))
    outcome = []

    def confirm_concurrently(locked_message):
        def confirm():
            try:
                processing.confirm_question_outcome(
                    locked_message.pk, {question.pk: "satisfied"}, mailbox.operator
                )
                outcome.append("confirmed")
            except Refused as exc:
                outcome.append(str(exc))

        mailbox.committed.thread(confirm)
        time.sleep(
            0.5
        )  # the thread now waits on the application lock process_reply holds

    monkeypatch.setattr(processing, "_before_decide", confirm_concurrently)
    collect()  # collection, then process_reply, whose seam starts the concurrent confirmation
    mailbox.committed.release()  # join the thread
    question.refresh_from_db()
    assert outcome == ["confirmed"] and question.status == "satisfied"
    assert not PendingAction.objects.filter(
        kind="interpret_reply", status="held"
    ).exists()
    assert (
        StaffItem.objects.filter(
            reason_code="reply_needs_review", status="open"
        ).count()
        == 0
    )


def test_d3_d4_staff_decide_only_a_persons_trusted_reply_and_need_every_outcome(
    mailbox,
):
    q1, m1 = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(m1, headers=["Auto-Submitted: auto-replied"], body="away")
    )
    mailbox.imap.deliver(reply(m1, body="a real answer"))
    collect()
    processed()
    automatic, person = InboundMessage.objects.order_by("id")
    with pytest.raises(Refused, match="only_a_trusted"):
        processing.close_reply_without_outcome(automatic.pk, mailbox.operator)
    with pytest.raises(Refused, match="no_outcomes"):
        processing.confirm_question_outcome(person.pk, {}, mailbox.operator)
    with pytest.raises(Refused, match="an_outcome_is_needed"):
        processing.confirm_question_outcome(
            person.pk, {q1.pk: "maybe"}, mailbox.operator
        )
    person.refresh_from_db()
    assert (
        person.status == "awaiting_processing"
    )  # the refused attempts were rolled back whole
    with pytest.raises(Refused, match="unknown_close_reason"):
        processing.close_reply_without_outcome(
            person.pk, mailbox.operator, reason="free text"
        )


def test_p2_34_loop_threshold_boundary_and_recount_after_staff_resolve(
    mailbox, settings
):
    _, message = sent_question(mailbox)
    for _ in range(2):
        mailbox.imap.deliver(
            reply(
                message,
                headers=["Auto-Submitted: auto-replied"],
                body=f"away {uuid.uuid4().hex}",
            )
        )
    collect()
    processed()
    assert not paused(mailbox)  # two is below the threshold of three
    mailbox.imap.deliver(
        reply(
            message,
            headers=["Auto-Submitted: auto-replied"],
            body=f"away {uuid.uuid4().hex}",
        )
    )
    collect()
    processed()
    assert paused(mailbox)
    [item] = StaffItem.objects.filter(reason_code="loop_threshold")
    processing.resolve_exception(item.pk, "acknowledge", mailbox.operator)
    support.resume_pauses(
        mailbox.app
    )  # staff resume (2B.4 service), in the guard's shape
    mailbox.imap.deliver(
        reply(
            message,
            headers=["Auto-Submitted: auto-replied"],
            body=f"away {uuid.uuid4().hex}",
        )
    )
    collect()
    processed()
    assert not paused(mailbox)  # the earlier three no longer count after the resolution


def test_p2_33_a_bounce_for_a_message_that_is_not_ours_is_unmatched_and_a_soft_bounce_is_recorded(
    mailbox,
):
    from applications.models import ApplicationEvent

    _, message = sent_question(mailbox)
    foreign = bounce(message).replace(str(message.send_ref.hex).encode(), b"f" * 32)
    mailbox.imap.deliver(foreign)
    mailbox.imap.deliver(bounce(message, "4.2.2"))
    collect()
    processed()
    unmatched, soft = InboundMessage.objects.order_by("id")
    assert (unmatched.status, unmatched.exception_reason) == ("exception", "unmatched")
    assert soft.status == "processed" and not paused(mailbox)
    assert (
        ApplicationEvent.objects.filter(
            kind="bounce_recorded", data__hard=False, data__counted=True
        ).count()
        == 1
    )


@pytest.mark.parametrize(
    ("reason_kwargs", "code", "role"),
    [
        ({"sender": "someone-else@example.test"}, "mark_spoof", "operator"),
        ({"auth": None}, "dismiss", "operator"),
        ({"auth": None}, "associate", "operator"),
    ],
)
def test_f_identity_resolutions_are_refused_to_operators(
    mailbox, settings, reason_kwargs, code, role
):
    settings.CATALYST_REPLY_TRUST = (
        "provider_dmarc"  # the table under which a reply without a result is held (037)
    )
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, **reason_kwargs))
    collect()
    item = (
        StaffItem.objects.filter(dedupe_key__startswith="inbound:")
        .exclude(reason_code="reply_needs_review")
        .get()
    )
    with pytest.raises(PermissionDenied):
        processing.resolve_exception(item.pk, code, getattr(mailbox, role))


def test_f_reply_and_send_items_are_not_resolvable_through_resolve_exception(mailbox):
    _, _, received = delivered(mailbox)
    [item] = StaffItem.objects.filter(reason_code="reply_needs_review")
    for code in ("acknowledge", "dismiss"):
        with pytest.raises(Refused, match="not_allowed"):
            processing.resolve_exception(item.pk, code, mailbox.decider)


def test_c4_staff_association_records_prior_values_and_an_event(mailbox, monkeypatch):
    from applications.models import ApplicationEvent

    _without_slice_j(
        monkeypatch
    )  # the per-message staff path (slice J attaches this sender's mail by rule)
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    collect()
    [item] = StaffItem.objects.filter(reason_code="unmatched")
    processing.resolve_exception(
        item.pk, "associate", mailbox.decider, target_application_id=mailbox.app.pk
    )
    effects = StaffItemResolution.objects.get(item=item).effects
    assert (
        effects["prior_status"] == "exception"
        and effects["prior_exception_reason"] == "unmatched"
    )
    assert (
        ApplicationEvent.objects.filter(
            application=mailbox.app, kind="inbound_associated_by_staff"
        ).count()
        == 1
    )


def test_g2_g6_every_reply_signal_reports_its_seeded_anomaly(mailbox, settings):
    question, _, received = delivered(mailbox)
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE correspondence_inboundmessage SET status = 'processed'"
    )  # the pending link now points nowhere
    report = reply_health()
    assert "pending_link_not_awaiting" in report["anomalies"]
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = 200
    _, message = sent_question(mailbox, text="Second?")
    mailbox.imap.deliver(reply(message, body="x" * 5000))
    collect()
    assert reply_health()["unestablished_identity"] == 1


def test_p2_43_no_network_outside_the_transports_and_no_interpret_handler():
    from django.conf import settings

    assert "interpret_reply" not in settings.CATALYST_ACTION_HANDLERS
    allowed = {"transport.py", "imap.py"}
    for path in Path(support.ROOT, "correspondence").rglob("*.py"):
        if path.name in allowed or "migrations" in path.parts:
            continue
        text = path.read_text()
        for banned in (
            "import socket",
            "import urllib.request",
            "import http.client",
            "import requests",
            "smtplib",
            "imaplib",
        ):
            assert banned not in text, (path.name, banned)


def test_adr01_applications_never_imports_correspondence():
    for path in Path(support.ROOT, "applications").rglob("*.py"):
        if (
            "migrations" in path.parts or path.name == "admin.py"
        ):  # the admin inline is a presentation seam (deferred)
            continue
        text = path.read_text()
        for banned in (
            "from correspondence",
            "import correspondence",
            'get_model("correspondence"',
        ):
            assert banned not in text, (path.name, banned)


# --- the typed P3 interface ------------------------------------------------------------------------------------


def _request(text, questions=("q1",), truncated=False, sent_body=""):
    return processing.InterpretRequest(
        message_id="m",
        text=text,
        text_sha256=processing.text_sha256(text),
        derivation_version=1,
        redaction_version=1,
        truncated=truncated,
        omitted_parts=(),
        attachments=(),
        questions=tuple(processing.QuestionRef(q, "Question?") for q in questions),
        quoted=tuple(processing.quoted_ranges(text)),
        sent_body=sent_body,
    )


def test_p3_interface_validation_rules():
    text = "My answer is yes.\n> Which project?\n"
    request = _request(text, sent_body="Which project?")
    good = processing.QuestionProposal("q1", "satisfied", (processing.Span(0, 17),))
    assert processing.validate_proposals(request, [good], request.text_sha256) == []
    assert "span_inside_quoted_text" in processing.validate_proposals(
        request,
        [processing.QuestionProposal("q1", "satisfied", (processing.Span(18, 34),))],
        request.text_sha256,
    )
    assert "outcome_without_evidence" in processing.validate_proposals(
        request, [processing.QuestionProposal("q1", "partial")], request.text_sha256
    )
    assert "questions_do_not_match" in processing.validate_proposals(
        request, [], request.text_sha256
    )
    assert "span_out_of_bounds" in processing.validate_proposals(
        request,
        [processing.QuestionProposal("q1", "satisfied", (processing.Span(0, 999),))],
        request.text_sha256,
    )
    truncated = _request(text, truncated=True)
    assert "not_addressed_on_truncated_text" in processing.validate_proposals(
        truncated,
        [processing.QuestionProposal("q1", "not_addressed")],
        truncated.text_sha256,
    )
    changed = processing.InterpretRequest(
        **{**request.__dict__, "text_sha256": "0" * 64}
    )
    assert "text_changed" in processing.validate_proposals(
        changed, [good], request.text_sha256
    )


def test_p3_eligibility_refuses_degraded_or_untrusted_text(mailbox):
    _, _, received = delivered(mailbox)
    received.refresh_from_db()
    assert processing.eligible(received)
    received.truncated = True
    assert not processing.eligible(received)


@pytest.mark.parametrize(
    ("text", "stripped"),
    [
        (
            "From: my side the answer is yes.\nThanks",
            "From: my side the answer is yes.\nThanks",
        ),
        (
            "Answer here.\nOn Tue, 13 Oct 2026 at 10:00, Catalyst Onboarding\n<onboarding@example.invalid> wrote:\n> q",
            "Answer here.",
        ),
    ],
)
def test_p2_44_quote_stripping_keeps_from_lines_and_catches_wrapped_attributions(
    text, stripped
):
    assert processing.strip_quotes(text) == stripped


def test_p3_validation_is_total_and_refuses_straddling_long_or_stale_spans():
    text = "Yes, project Alpha.\n> Which project?\n"
    request = _request(text)
    straddle = processing.QuestionProposal(
        "q1", "satisfied", (processing.Span(10, 25),)
    )
    assert "span_inside_quoted_text" in processing.validate_proposals(
        request, [straddle], request.text_sha256
    )
    assert processing.validate_proposals(
        request,
        [processing.QuestionProposal("q1", "satisfied", (processing.Span("0", 3),))],
        request.text_sha256,
    ) == ["malformed_result"]
    assert processing.validate_proposals(request, "nonsense", request.text_sha256) == [
        "malformed_result"
    ]
    assert "text_changed" in processing.validate_proposals(
        request,
        [processing.QuestionProposal("q1", "satisfied", (processing.Span(0, 4),))],
        "0" * 64,
    )
    noisy = processing.QuestionProposal(
        "q1", "satisfied", (processing.Span(0, 4),), note="ok\u202eevil"
    )
    assert "note_not_clean" in processing.validate_proposals(
        request, [noisy], request.text_sha256
    )
    long_text = "a" * 3000
    long_request = _request(long_text)
    assert "span_too_long" in processing.validate_proposals(
        long_request,
        [processing.QuestionProposal("q1", "satisfied", (processing.Span(0, 2500),))],
        long_request.text_sha256,
    )


def test_c4_association_refuses_a_closed_target_or_an_automatic_message(
    mailbox, monkeypatch
):
    from applications.models import Application

    _without_slice_j(
        monkeypatch
    )  # the per-message staff path (slice J attaches this sender's mail by rule)
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    collect()
    [item] = StaffItem.objects.filter(reason_code="unmatched")
    Application.objects.filter(pk=mailbox.app.pk).update(stage="closed")
    with pytest.raises(Refused, match="application_closed"):
        processing.resolve_exception(
            item.pk, "associate", mailbox.decider, target_application_id=mailbox.app.pk
        )
    InboundMessage.objects.filter(pk=InboundMessage.objects.get().pk).update(
        classification="automatic"
    )
    with pytest.raises(Refused, match="only_a_persons_message"):
        processing.resolve_exception(
            item.pk, "associate", mailbox.decider, target_application_id=mailbox.app.pk
        )


# --- 9kg.3: an unresolved hard bounce blocks every send; only a decision-maker reopens the address -------------


def test_9kg_3_an_open_hard_bounce_holds_every_send_and_refuses_staff_bypasses(mailbox):
    from correspondence import outbound, staff_actions

    mailbox.imap.deliver(bounce(sent_question(mailbox)[1]))
    collect()
    processed()
    [item] = StaffItem.objects.filter(reason_code="hard_bounce", status="open")
    sent = len(mailbox.server.messages)
    # A staff message (not automated, so the pause alone would not stop it) is refused before it is queued.
    draft = staff_actions.preview_staff_message(
        mailbox.app.pk, mailbox.operator, "Synthetic subject", "Synthetic body."
    )
    with pytest.raises(Refused, match="hard_bounce_open"):
        staff_actions.confirm_staff_message(
            draft.pk, draft.content_sha256, mailbox.operator
        )
    # A question approved meanwhile is frozen, but its send is held, refunded, and looks again later.
    question = Question.objects.create(
        application=mailbox.app, text="A second synthetic question?"
    )
    message = outbound.approve_question(question.pk, mailbox.operator)
    support.resume_pauses(
        mailbox.app
    )  # isolate the bounce rule from the pause (the service would refuse: cause open)
    run_worker()
    [held] = PendingAction.objects.filter(
        kind="send_message", input_ref=str(message.send_ref)
    )
    assert (held.status, held.last_error, held.attempts) == (
        "queued",
        "hard_bounce_open",
        0,
    )
    assert len(mailbox.server.messages) == sent
    # Recovery is an explicit, audited decision: never an acknowledgement, never an operator, always a reason.
    with pytest.raises(Refused, match="resolution_not_allowed"):
        processing.resolve_exception(item.pk, "acknowledge", mailbox.operator)
    with pytest.raises(PermissionDenied):
        processing.resolve_exception(
            item.pk,
            "address_usable_again",
            mailbox.operator,
            note="Applicant confirmed by phone",
        )
    with pytest.raises(Refused, match="reason_needed"):
        processing.resolve_exception(
            item.pk, "address_usable_again", mailbox.decider, note="ok"
        )
    processing.resolve_exception(
        item.pk,
        "address_usable_again",
        mailbox.decider,
        note="Applicant confirmed by phone",
    )
    resolution = StaffItemResolution.objects.get(item=item)
    assert (
        resolution.resolved_by == f"user:{mailbox.decider.pk}"
        and resolution.effects["released_sends"] == 1
    )
    run_worker()
    assert (
        len(mailbox.server.messages) == sent + 1
    )  # released at once, after every check ran again


def test_9kg_3_an_exchange_in_flight_still_reconciles_and_the_verification_send_is_held(
    mailbox, monkeypatch
):
    from datetime import timedelta
    from urllib.parse import urlencode

    from django.core import mail
    from django.db.models.functions import Now
    from django.test import Client

    from correspondence import outbound
    from tests.test_outbound import FORM, VALID, ask, attempts, no_blind_retry, sends

    no_blind_retry(monkeypatch)
    crashed = []

    def crash_once(claim, result):
        if not crashed:
            crashed.append(result.outcome)
            raise RuntimeError("synthetic: the worker stopped before recording")

    monkeypatch.setattr(outbound, "_after_send", crash_once)
    _, message = ask(mailbox)
    run_worker()
    [action] = sends(message)
    assert action.status == "running" and attempts(message) == [(1, 0, "sending")]
    # The bounce arrives while the exchange's outcome is unrecorded: reconciliation still runs first (it sends nothing).
    StaffItem.objects.create(
        application=mailbox.app,
        reason_code="hard_bounce",
        dedupe_key=f"inbound:{uuid.uuid4()}",
    )
    PendingAction.objects.filter(pk=action.pk).update(
        lease_expires_at=Now() - timedelta(seconds=1)
    )
    run_worker()
    action.refresh_from_db()
    assert action.status == "uncertain" and attempts(message) == [(1, 0, "unknown")]
    assert len(mailbox.server.messages) == 1
    # The S1 verification send is held as well, refunded, for an application with an open hard bounce.
    outbox = len(mail.outbox)
    assert (
        Client()
        .post(
            FORM,
            urlencode({**VALID, "email": "grace@example.test"}),
            content_type="application/x-www-form-urlencoded",
        )
        .status_code
        == 302
    )
    other = Application.objects.get(email_key="grace@example.test")
    StaffItem.objects.create(
        application=other,
        reason_code="hard_bounce",
        dedupe_key=f"inbound:{uuid.uuid4()}",
    )
    run_worker()
    [held] = PendingAction.objects.filter(
        kind="send_verification", subject_id=other.public_ref
    )
    assert (held.status, held.last_error, held.attempts) == (
        "queued",
        "hard bounce open",
        0,
    )
    assert len(mail.outbox) == outbox
    item = StaffItem.objects.get(application=other, reason_code="hard_bounce")
    processing.resolve_exception(
        item.pk,
        "address_usable_again",
        mailbox.decider,
        note="Address confirmed by phone",
    )
    assert StaffItemResolution.objects.get(item=item).effects["released_sends"] == 1
    run_worker()
    assert len(mail.outbox) == outbox + 1 and mail.outbox[-1].to == [
        "grace@example.test"
    ]


# --- 9kg.2: a system safety pause needs decision-maker review, a reason and its cause addressed ----------------


def test_9kg_2_a_system_pause_resumes_only_by_a_decision_maker_with_a_reason_after_its_cause(
    mailbox,
):
    from applications.models import ApplicationEvent
    from correspondence import staff_actions

    mailbox.imap.deliver(bounce(sent_question(mailbox)[1]))
    collect()
    processed()
    assert AutomationPause.objects.get(
        subject_id=mailbox.app.public_ref
    ).actor_ref.startswith("system")
    with pytest.raises(
        Refused, match="decision_maker_review_required"
    ):  # an operator may not clear it
        staff_actions.resume(mailbox.app.pk, mailbox.operator, "Looks fine to me now")
    with pytest.raises(Refused, match="reason_needed"):
        staff_actions.resume(mailbox.app.pk, mailbox.decider, "ok")
    with pytest.raises(
        Refused, match="pause_cause_open"
    ):  # resuming never clears the delivery block itself
        staff_actions.resume(
            mailbox.app.pk, mailbox.decider, "Applicant confirmed the address"
        )
    assert paused(mailbox)
    item = StaffItem.objects.get(reason_code="hard_bounce", status="open")
    processing.resolve_exception(
        item.pk,
        "address_usable_again",
        mailbox.decider,
        note="Applicant confirmed by phone",
    )
    staff_actions.resume(
        mailbox.app.pk, mailbox.decider, "Applicant confirmed the address"
    )
    assert not paused(mailbox)
    resumed = ApplicationEvent.objects.get(kind="automation_resumed")
    assert (
        resumed.data["system_pause"] is True
        and resumed.actor_ref == f"user:{mailbox.decider.pk}"
    )
    assert resumed.data["note"] == "Applicant confirmed the address"
    refusals = [
        e.data["code"]
        for e in ApplicationEvent.objects.filter(
            kind="automation_resume_refused"
        ).order_by("id")
    ]
    assert refusals == [
        "decision_maker_review_required",
        "reason_needed",
        "pause_cause_open",
    ]  # each refusal audited


def test_9kg_2_a_staff_pause_cannot_be_resumed_past_a_system_cause_that_arrived_later(
    mailbox,
):
    from correspondence import staff_actions
    from correspondence.staff_items import open_item

    staff_actions.pause(
        mailbox.app.pk, mailbox.operator, "Checking the applicant's details"
    )
    # Agreement reads run while paused (D-44): a decline found meanwhile opens its item, and its own pause is a no-op
    # because the staff pause row already exists.
    item = open_item(
        "agreement_declined", f"read:{uuid.uuid4()}", application=mailbox.app
    )
    with pytest.raises(Refused, match="pause_cause_open"):
        staff_actions.resume(mailbox.app.pk, mailbox.operator)
    assert paused(mailbox)
    with pytest.raises(
        PermissionDenied
    ):  # the agreement cause is settled by a decision-maker, with a reason
        processing.resolve_exception(
            item.pk,
            "agreement_decided",
            mailbox.operator,
            note="Reissued on the screen",
        )
    with pytest.raises(Refused, match="reason_needed"):
        processing.resolve_exception(
            item.pk, "agreement_decided", mailbox.decider, note="done"
        )
    processing.resolve_exception(
        item.pk,
        "agreement_decided",
        mailbox.decider,
        note="Reissued on the agreements screen",
    )
    staff_actions.resume(
        mailbox.app.pk, mailbox.operator
    )  # a staff pause stays an operator's to resume
    assert not paused(mailbox)


def test_9kg_2_every_system_pause_reason_is_a_resumable_cause_with_a_resolution():
    """A new system pause creator must add its reason to PAUSE_CAUSES and give its item a resolution, or an
    application would either skip the cause check or stay paused for good."""
    import re

    from correspondence import staff_actions

    root = Path(__file__).resolve().parent.parent
    reasons = set()
    for source in ("correspondence/processing.py", "agreements/completion.py"):
        reasons |= set(
            re.findall(
                r'_pause\(application, "([a-z_]+)"\)', (root / source).read_text()
            )
        )
    assert reasons and reasons == set(staff_actions.PAUSE_CAUSES)
    for reason in reasons:
        # Every cause has a resolution path (the resume itself still needs the decision-maker and a reason).
        assert (
            reason in processing.RESOLUTIONS or reason in processing.ACKNOWLEDGE_ONLY
        ), reason


def test_9kg_2_the_screen_offers_a_system_resume_only_to_a_decision_maker_with_a_required_reason(
    mailbox,
):
    from django.test import Client
    from django.urls import reverse

    mailbox.imap.deliver(bounce(sent_question(mailbox)[1]))
    collect()
    processed()
    url = reverse("correspondence_staff:application", args=[mailbox.app.public_ref])
    pages = {}
    for who in ("operator", "decider"):
        client = Client()
        client.force_login(getattr(mailbox, who))
        pages[who] = client.get(url).content.decode()
    assert (
        "needs decision-maker review" in pages["operator"]
        and "Resume automation" not in pages["operator"]
    )
    assert (
        "Resume automation" in pages["decider"] and 'minlength="10"' in pages["decider"]
    )


# === 9kg.100: the owner-run re-check of replies held under the earlier trust table (037) ===========================


def held_reply(env, settings, **kwargs):
    """A reply collected while only a provider pass trusted (the table before 037): held as reply_unverified. The rule
    in force afterwards is the default again."""
    settings.CATALYST_REPLY_TRUST = "provider_dmarc"
    question, message = sent_question(
        env, text=f"Which synthetic project is number {uuid.uuid4().hex[:8]}?"
    )
    env.imap.deliver(reply(message, **{"auth": None, **kwargs}))
    collect()
    settings.CATALYST_REPLY_TRUST = "sender_and_thread"
    return question, InboundMessage.objects.order_by("-id").first()


def retrust(*args):
    out = StringIO()
    call_command("correspondence_retrust", *args, stdout=out)
    return json.loads(out.getvalue())


def state(received):
    received.refresh_from_db()
    return received.status, received.exception_reason, received.trust_decision


def test_9kg100_a_dry_run_reports_what_would_be_released_and_changes_nothing(
    mailbox, settings
):
    question, received = held_reply(mailbox, settings)
    assert state(received) == ("exception", "reply_unverified", "unverified")
    events = ApplicationEvent.objects.count()
    assert retrust() == {
        "applied": False,
        "held": 1,
        "candidates": 1,
        "outcomes": {"would_release": 1},
        "still_held": 1,
    }
    question.refresh_from_db()
    assert (
        state(received) == ("exception", "reply_unverified", "unverified")
        and question.status == "open"
    )
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"
    assert not PendingAction.objects.filter(kind="process_reply").exists()
    assert (
        ApplicationEvent.objects.count() == events
        and not QuestionReplyLink.objects.exists()
    )


def test_9kg100_apply_needs_the_owners_reference_and_the_rule_in_force(
    mailbox, settings
):
    held_reply(mailbox, settings)
    with pytest.raises(CommandError, match="approval-ref"):
        retrust("--apply")
    with pytest.raises(CommandError, match="approval-ref"):
        retrust("--apply", "--approval-ref", "a note with spaces, not a reference")
    settings.CATALYST_REPLY_TRUST = "provider_dmarc"  # rolled back: nothing held would pass, so nothing is attempted
    with pytest.raises(CommandError, match="sender_and_thread"):
        retrust("--apply", "--approval-ref", "owner-go-synthetic")
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"


def test_9kg100_apply_releases_a_held_reply_through_the_collectors_own_step(
    mailbox, settings
):
    question, received = held_reply(mailbox, settings)
    report = retrust("--apply", "--approval-ref", "owner-go-synthetic")
    assert report == {
        "applied": True,
        "held": 1,
        "candidates": 1,
        "outcomes": {"released": 1},
        "still_held": 0,
    }
    question.refresh_from_db()
    received.refresh_from_db()
    assert (received.status, received.trust_decision, received.auth_evidence) == (
        "awaiting_processing",
        "trusted",
        "missing",
    )  # the missing provider stamp stays on the record
    assert (
        question.status == "reply_pending"
        and QuestionReplyLink.objects.get().state == "pending"
    )
    item = StaffItem.objects.get(reason_code="reply_unverified")
    resolution = item.resolution
    assert (item.status, resolution.resolution_code, resolution.resolved_by) == (
        "resolved",
        "retrusted_by_rule",
        processing.RETRUST_ACTOR,
    )
    assert (
        resolution.effects["prior_trust_decision"] == "unverified"
        and resolution.effects["rule"] == "sender_and_thread"
    )
    event = mailbox.app.events.get(kind="inbound_retrusted_by_rule")
    assert (event.actor_type, event.data["approval_ref"], event.data["reopened"]) == (
        "system",
        "owner-go-synthetic",
        False,
    )
    from correspondence import lapse

    assert lapse.heard_from_since(mailbox.app, event.occurred_at) is False
    assert (
        lapse.heard_from_since(mailbox.app, received.received_at) is True
    )  # heard from at its release, not before
    processed()  # the worker then treats it like any trusted reply: a person's reply for review
    assert state(received)[0] == "awaiting_processing"
    assert (
        StaffItem.objects.filter(
            reason_code="reply_needs_review", status="open"
        ).count()
        == 1
    )
    # a second run finds nothing: the reply is no longer held
    assert retrust("--apply", "--approval-ref", "owner-go-synthetic") == {
        "applied": True,
        "held": 0,
        "candidates": 0,
        "outcomes": {},
        "still_held": 0,
    }
    assert PendingAction.objects.filter(kind="process_reply").count() == 1
    # the resolution code is the system's own: no staff screen offers it and no permission grants it
    assert all(
        processing.RETRUSTED not in codes for codes in processing.RESOLUTIONS.values()
    )


def test_9kg100_a_lapsed_case_is_reopened_by_its_released_reply(mailbox, settings):
    question, received = held_reply(mailbox, settings)
    ApplicationEvent.objects.create(
        application=mailbox.app,
        kind="application_lapsed",
        actor_type="system",
        actor_ref="synthetic",
        data={"from": "awaiting_answers"},
    )
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_application SET stage = 'lapsed' WHERE id = %s",
        [mailbox.app.pk],
    )
    assert retrust("--apply", "--approval-ref", "owner-go-synthetic")["outcomes"] == {
        "released": 1
    }
    app = Application.objects.get(pk=mailbox.app.pk)
    assert app.stage == "awaiting_answers"
    reopened = app.events.get(kind="application_reopened")
    assert (reopened.actor_type, reopened.actor_ref) == (
        "applicant",
        f"inbound:{received.public_id}",
    )
    assert app.events.get(kind="inbound_retrusted_by_rule").data["reopened"] is True
    question.refresh_from_db()
    assert question.status == "reply_pending"


def test_9kg100_everything_that_does_not_pass_the_rule_stays_exactly_as_it_was(
    mailbox, settings
):
    owner = mailbox.committed.connect("owner", autocommit=True)
    _, mismatch = held_reply(
        mailbox, settings, sender="someone-else@example.test"
    )  # sender_mismatch
    _, failed = held_reply(mailbox, settings, auth="dmarc=fail")  # reply_auth_failed
    _, conflict = held_reply(
        mailbox, settings, auth="dmarc=pass; dmarc=fail"
    )  # contradictory: still unverified
    _, dismissed = held_reply(mailbox, settings)  # staff already decided it
    [item] = StaffItem.objects.filter(
        reason_code="reply_unverified", dedupe_key=f"inbound:{dismissed.public_id}"
    )
    processing.resolve_exception(item.pk, "dismiss", mailbox.decider)
    before = {m.pk: state(m) for m in (mismatch, failed, conflict, dismissed)}
    report = retrust("--apply", "--approval-ref", "owner-go-synthetic")
    assert report["outcomes"] == {"still_unverified": 1} and report["candidates"] == 1
    assert {m.pk: state(m) for m in (mismatch, failed, conflict, dismissed)} == before
    assert (
        not PendingAction.objects.filter(kind="process_reply").exists()
        and not QuestionReplyLink.objects.exists()
    )
    assert not ApplicationEvent.objects.filter(
        kind="inbound_retrusted_by_rule"
    ).exists()
    assert (
        report["held"] == 1 and report["still_held"] == 1
    )  # dismissed, mismatched and failed replies are not held
    # a closed application is never a candidate, whatever its reply looked like
    _, closed = held_reply(mailbox, settings)
    owner.execute(
        "UPDATE applications_application SET stage = 'closed' WHERE id = %s",
        [mailbox.app.pk],
    )
    assert retrust("--apply", "--approval-ref", "owner-go-synthetic")["candidates"] == 0
    assert state(closed) == ("exception", "reply_unverified", "unverified")


def test_9kg100_a_held_reply_to_a_first_generation_thread_is_released_only_on_its_message_id(
    mailbox, settings
):
    from tests import foreign_threads_fake as resolver

    resolver.reset()
    settings.CATALYST_FOREIGN_THREAD_RESOLVER = "tests.foreign_threads_fake"
    v1_id = "<v1-0123456789abcdef@mail.first-generation.example.test>"
    resolver.MESSAGE_IDS[v1_id] = mailbox.app.pk
    resolver.REFERENCES["CAT-AB12-CD34"] = mailbox.app.pk
    try:
        settings.CATALYST_REPLY_TRUST = "provider_dmarc"
        mailbox.imap.deliver(reply(None, in_reply_to=v1_id, auth=None))
        mailbox.imap.deliver(
            reply(
                None,
                in_reply_to="<unknown@elsewhere.example.test>",
                auth=None,
                subject="Re: [CAT-AB12-CD34] Your Catalyst request",
            )
        )
        collect()
        settings.CATALYST_REPLY_TRUST = "sender_and_thread"
        threaded, by_subject = InboundMessage.objects.order_by("id")
        assert (
            state(threaded)
            == state(by_subject)
            == ("exception", "reply_unverified", "unverified")
        )
        assert (threaded.approved_message_id, by_subject.approved_message_id) == (
            None,
            None,
        )
        report = retrust("--apply", "--approval-ref", "owner-go-synthetic")
        assert (
            report["outcomes"] == {"released": 1, "still_unverified": 1}
            and report["still_held"] == 1
        )
        assert state(threaded) == ("awaiting_processing", "reply_unverified", "trusted")
        assert state(by_subject) == (
            "exception",
            "reply_unverified",
            "unverified",
        )  # a subject is not a thread
        assert (
            not QuestionReplyLink.objects.exists()
        )  # a first-generation thread links no v2 question
        settings.CATALYST_FOREIGN_THREAD_RESOLVER = (
            ""  # without the resolver nothing can vouch for the thread
        )
        assert retrust("--apply", "--approval-ref", "owner-go-synthetic")[
            "outcomes"
        ] == {"still_unverified": 1}
    finally:
        resolver.reset()


def test_9kg100_a_reply_is_judged_against_the_address_verified_now(
    mailbox, settings, monkeypatch
):
    """The stored match was made at collection. If the verified address is another one today, the old match never
    carries over (the stored sender column itself is frozen, so the test moves the verified address instead)."""
    _, received = held_reply(mailbox, settings)
    monkeypatch.setattr(
        processing, "verified_address", lambda application: "moved@example.test"
    )
    assert retrust("--apply", "--approval-ref", "owner-go-synthetic")["outcomes"] == {
        "still_sender_mismatch": 1
    }
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"


def _reviewed_reply_without_question(env):
    """A person's reply that answers no open question: only its review item owns it (bbl.1)."""
    _, _, received = delivered(env)
    QuestionReplyLink.objects.filter(inbound_message=received).update(
        state="void_withdrawn"
    )
    PendingAction.objects.filter(kind="interpret_reply").update(status="cancelled")
    [item] = StaffItem.objects.filter(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{received.public_id}"
    )
    return received, item


# What a staff decision records when the person needs no response, and what Bob's resolution records when an
# agent answer is claimed. Only the first is response evidence on its own (reply_review.response_evidence_for).
INFORMATIONAL = {
    "code": "closed_without_outcome",
    "actor_ref": "user:synthetic",
    "effects": {"reason": "informational_no_response"},
}
ANSWERED_BY_AGENT = {
    "code": "answered_by_agent",
    "actor_ref": "agent:bob:correspondence",
}
# The only way that label reaches `resolve_item` now: the restore replay of a code the serving release journaled.
REPLAYED_ANSWERED_BY_AGENT = {
    "code": "answered_by_agent",
    "actor_ref": "catalyst_post_restore",
    "actor_type": "system",
}


def _command(*args):
    out = StringIO()
    call_command("settle_reviewed_replies", *args, stdout=out)
    return json.loads(out.getvalue())


def _pre_bbl1_resolution(item, **resolution):
    """The pre-bbl.1 state: the item resolved without settling the reply."""
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    StaffItemResolution.objects.create(
        item=item,
        resolution_code=resolution["code"],
        resolved_by=resolution["actor_ref"],
        effects=resolution.get("effects", {}),
    )


def test_bbl1_resolving_the_last_review_duty_settles_the_reply_with_response_evidence(
    mailbox,
):
    from correspondence.staff_items import resolve_item

    received, item = _reviewed_reply_without_question(mailbox)
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert resolve_item(item, **INFORMATIONAL)
    received.refresh_from_db()
    assert received.status == "processed" and received.processed_at is not None
    assert mailbox.app.events.filter(kind="reply_settled_after_review").count() == 1
    assert reply_health()["awaiting_processing"] == 0


def test_bbl1_an_answered_review_without_an_accepted_response_keeps_the_reply_waiting(
    mailbox,
):
    from correspondence.staff_items import resolve_item, settle_outcome

    received, item = _reviewed_reply_without_question(mailbox)
    assert resolve_item(item, **REPLAYED_ANSWERED_BY_AGENT)
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert settle_outcome(item) == "no_response_evidence"
    assert reply_review.response_evidence(received)["response"] == (
        "unknown_historical_handling"
    )
    assert reply_health()["awaiting_processing"] == 1  # still visible as actionable
    assert not mailbox.app.events.filter(kind="reply_settled_after_review").exists()


AGENT = {"actor_ref": "agent:bob:correspondence", "actor_type": "agent"}


def test_bbl5_an_agent_cannot_resolve_a_review_as_answered_without_a_send(mailbox):
    """The census defect: Bob labelled a review answered with no reply, approved message or send behind it. Every
    answered-claim an agent can make is refused at `resolve_item`, and the item and the reply stay as they were."""
    from correspondence.staff_items import resolve_item

    received, item = _reviewed_reply_without_question(mailbox)
    claims = (
        {"code": "answered_by_agent"},  # the label the serving release wrote
        {"code": "agent_answer_queued"},  # no send reference at all
        {"code": "agent_answer_queued", "effects": {"send_ref": "not-a-uuid"}},
        {
            "code": "agent_answer_queued",
            "effects": {"send_ref": str(uuid.uuid4())},
        },  # no such send
    )
    for claim in claims:
        with pytest.raises(Refused):
            resolve_item(item, **claim, **AGENT)
    with pytest.raises(Refused, match="accepted_send_required"):
        resolve_item(item, code="agent_answer_queued", **AGENT)
    # Bob's other lawful resolution names applied question outcomes; with no applied link it is refused too.
    with pytest.raises(Refused, match="applied_outcomes_required"):
        resolve_item(
            item,
            code="confirmed_by_policy",
            effects={"outcomes": {str(uuid.uuid4()): "answered"}},
            **AGENT,
        )
    with pytest.raises(Refused, match="agent_reply_resolution_not_allowed"):
        resolve_item(item, code="answered_by_agent", **AGENT)
    item.refresh_from_db()
    received.refresh_from_db()
    assert item.status == "open" and not StaffItemResolution.objects.exists()
    assert received.status == "awaiting_processing"
    assert not ApplicationEvent.objects.filter(kind="staff_item_resolved").exists()
    assert reply_health()["awaiting_processing"] == 1


def test_bbl21_the_agent_rules_follow_the_reference_not_the_callers_type(mailbox):
    """A call that says `staff` (the default) but carries Bob's reference, or a bare `bob`, is gated like the agent;
    only the exact `agent:bob:<policy>` reference with the agent type is a registered Bob. Nothing is written."""
    from config import authority
    from correspondence.staff_items import resolve_item

    received, item = _reviewed_reply_without_question(mailbox)
    pairs = (
        ("agent:bob:correspondence", "staff"),
        ("agent:bob:correspondence", "system"),
        ("Agent:Bob:correspondence", "staff"),
        (" agent:bob:correspondence", "staff"),
        (
            "\uff41gent:bob:correspondence",
            "staff",
        ),  # fullwidth letter, normalizes to `agent:`
        ("agent:ada", "staff"),
        ("agent:bob:", "agent"),
        ("agent:bob:a:b", "agent"),
        ("agent:bob:not_a_policy", "agent"),  # well formed, but no Bob policy
        ("agent:bob:Correspondence", "agent"),
        # invisible characters do not hide the prefix (bbl.21 security review)
        ("\u200bagent:bob:x", "staff"),  # zero-width space
        ("agent\u200b:bob:x", "staff"),
        ("ag\u00adent:bob:x", "staff"),  # soft hyphen
        ("\ufeffagent:bob:x", "staff"),  # byte order mark
        ("a\u200dgent:bob:x", "staff"),  # zero-width joiner
        ("agent\u2060:bob:x", "staff"),  # word joiner
        ("agent\u2028:bob:x", "staff"),  # line separator
        ("\u202eagent:bob:x", "staff"),  # right-to-left override
        ("b\u200bob", "staff"),
        ("bob", "staff"),
        ("Bob", "staff"),
        ("catalyst-bob", "staff"),
        ("user:synthetic", "agent"),
    )
    for ref, kind in pairs:
        assert authority.is_agent_actor(ref, kind), (ref, kind)
        assert not authority.is_registered_agent(ref, kind), (ref, kind)
        for code in (
            "answered_by_agent",
            "agent_answer_queued",
            "closed_without_outcome",
        ):
            with pytest.raises(Refused, match="agent_actor_not_registered"):
                resolve_item(item, code=code, actor_ref=ref, actor_type=kind)
        if not ref.startswith(
            "user:"
        ):  # a person's reference with the default type is not gated
            with pytest.raises(Refused, match="agent_actor_not_registered"):
                resolve_item(item, code="answered_by_agent", actor_ref=ref)
    item.refresh_from_db()
    received.refresh_from_db()
    assert item.status == "open" and not StaffItemResolution.objects.exists()
    assert received.status == "awaiting_processing"
    assert not ApplicationEvent.objects.filter(kind="staff_item_resolved").exists()
    # The registered pair passes this check and meets the send rule next; a person and the system never meet it.
    for policy in sorted(
        authority.BOB_POLICIES
    ):  # every policy that writes as Bob is accepted
        assert authority.is_registered_agent(authority.actor_ref(policy), "agent")
        assert not authority.is_registered_agent(authority.actor_ref(policy), "staff")
    for ref, kind in (
        ("user:12", "staff"),
        ("user:synthetic", "staff"),
        ("owner:catalyst_post_restore", "system"),
        ("catalyst_post_restore", "system"),
        ("policy:reply_interpretation:v1", "system"),
        ("synthetic-staff", "staff"),
        ("", "staff"),
    ):
        assert not authority.is_agent_actor(ref, kind), (ref, kind)


def test_bbl5_an_agent_never_records_a_persons_no_response_decision_as_its_own(mailbox):
    """`informational_no_response` is a person's decision. An agent cannot write it, and a row an agent did write is
    not response evidence, so the reply stays visible until a person decides."""
    from correspondence.staff_items import resolve_item, settle_outcome

    received, item = _reviewed_reply_without_question(mailbox)
    for agent_ref in ("agent:bob:correspondence", "agent:bob:item_resolver"):
        with pytest.raises(Refused, match="agent_reply_resolution_not_allowed"):
            resolve_item(
                item,
                code="closed_without_outcome",
                effects={"reason": "informational_no_response"},
                actor_ref=agent_ref,
                actor_type="agent",
            )
    # The type alone is enough: a person-looking reference with the agent type is held to the same rule.
    with pytest.raises(Refused):
        resolve_item(
            item,
            code="closed_without_outcome",
            effects={"reason": "informational_no_response"},
            actor_ref="user:synthetic",
            actor_type="agent",
        )
    item.refresh_from_db()
    assert item.status == "open"
    # A pre-existing agent-written row (written before this rule) settles nothing either.
    _pre_bbl1_resolution(
        item,
        code="closed_without_outcome",
        actor_ref="agent:bob:correspondence",
        effects={"reason": "informational_no_response"},
    )
    assert settle_outcome(item) == "no_response_evidence"
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert reply_review.response_evidence(received)["response"] == (
        "unknown_historical_handling"
    )


def test_bbl5_a_persons_no_response_decision_still_settles_the_reply(mailbox):
    """Unchanged: a staff close with `informational_no_response` is the decision, and it settles the reply as
    response evidence. The same resolution through the staff close path leaves a `user:` actor on the record."""
    received, item = _reviewed_reply_without_question(mailbox)
    processing.close_reply_without_outcome(
        received.pk,
        mailbox.operator,
        "informational_no_response",
        note="no reply needed",
    )
    item.refresh_from_db()
    received.refresh_from_db()
    assert item.status == "resolved" and received.status == "processed"
    assert item.resolution.resolved_by.startswith("user:")
    assert item.resolution.effects == {"reason": "informational_no_response"}
    facts = reply_review.response_evidence(received)
    assert facts["response"] == "informational_no_response"
    assert facts["review"] == "review_resolved"


def test_bbl5_the_restore_replay_and_other_actors_are_not_held_to_the_agent_rule(
    mailbox,
):
    """The rule binds an agent resolving a reply's review: a system replay of a journaled code and a staff
    resolution keep working, and an agent resolving another kind of item is untouched."""
    from correspondence.staff_items import open_item, resolve_item

    received, item = _reviewed_reply_without_question(mailbox)
    other = open_item(
        "agent_outside_authority",
        f"inbound:{received.public_id}",
        application=mailbox.app,
    )
    assert resolve_item(other, code="reviewed", **AGENT)
    assert resolve_item(
        item,
        code="answered_by_agent",
        actor_ref="catalyst_post_restore",
        actor_type="system",
    )


def test_bbl1_a_second_open_item_keeps_the_reply_waiting(mailbox):
    from correspondence.staff_items import open_item, resolve_item

    received, item = _reviewed_reply_without_question(mailbox)
    other = open_item(
        "agent_outside_authority", item.dedupe_key, application=mailbox.app
    )
    assert other.status == "open" and not _link_or_action_owns(received)
    assert resolve_item(item, **INFORMATIONAL)  # one of two: nothing is pending
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert resolve_item(other, code="reviewed", actor_ref="user:synthetic")
    # The review duty settles it, so the last item of another reason leaves it for the repair command.
    assert _command("--apply", "--approval-ref", "synthetic-1")["outcomes"] == {
        "settled": 1
    }
    received.refresh_from_db()
    assert received.status == "processed"


def _link_or_action_owns(message):
    from correspondence.staff_items import _owned_by_pending_work

    return QuestionReplyLink.objects.filter(
        inbound_message=message, state="pending"
    ).exists() or _owned_by_pending_work(message)


def test_bbl1_any_queued_running_or_held_action_for_the_reply_keeps_it_waiting(
    mailbox,
):
    from correspondence.staff_items import resolve_item, settle_outcome

    received, item = _reviewed_reply_without_question(mailbox)
    ref = str(received.public_id)
    shapes = {
        "process_reply": ref,
        "agent_reply": f"{ref}:{'a' * 64}",
        "interpret_message": f"{ref}:{'b' * 64}",
        "interpret_reply": f"{ref}:{uuid.uuid4()}:pin",
        "agent_reply_for_another_message": f"{uuid.uuid4()}:{'a' * 64}",
    }
    actions = {
        name: PendingAction.objects.create(
            kind=name.removesuffix("_for_another_message"),
            subject_type="application",
            subject_id=mailbox.app.public_ref,
            input_ref=input_ref,
            idempotency_key=f"bbl1-{name}",
            status="queued",
            lease_token=uuid.uuid4(),  # a running row must carry its lease
            lease_expires_at=timezone.now() + timedelta(hours=1),
        )
        for name, input_ref in shapes.items()
    }
    assert resolve_item(item, **INFORMATIONAL)  # owned, so it stays waiting
    foreign = actions.pop("agent_reply_for_another_message")
    for name, action in actions.items():
        for status in ("queued", "running", "held"):
            for other in actions.values():
                PendingAction.objects.filter(pk=other.pk).update(status="done")
            PendingAction.objects.filter(pk=action.pk).update(status=status)
            assert settle_outcome(item) == "still_owned", (name, status)
            received.refresh_from_db()
            assert received.status == "awaiting_processing"
    # Another message's queued action and the reply's own finished ones hold nothing.
    for status in ("done", "failed", "cancelled"):
        for other in actions.values():
            PendingAction.objects.filter(pk=other.pk).update(status=status)
        assert not _link_or_action_owns(received)
    assert PendingAction.objects.get(pk=foreign.pk).status == "queued"
    assert settle_outcome(item) == "settled"


def test_bbl1_an_accepted_bound_send_settles_the_reply_on_resolution(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    """The accepted-response branch of the evidence, not `informational_no_response`: a staff message bound to the
    resolution by its send ref and accepted by the server after the reply."""
    from correspondence import staff_actions
    from correspondence.staff_items import resolve_item

    received = associated_reply_without_questions(mailbox, monkeypatch)
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    draft = staff_actions.preview_staff_message(
        mailbox.app.pk,
        mailbox.operator,
        "Synthetic follow-up",
        "The requested synthetic answer.",
    )
    answer = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, mailbox.operator
    )
    run_worker()  # the send goes out against the local fake and is accepted by the server
    [item] = StaffItem.objects.filter(reason_code="reply_needs_review", status="open")
    assert resolve_item(
        item,
        code="closed_without_outcome",
        actor_ref="user:synthetic",
        effects={
            "reason": "staff_response_accepted",
            "send_ref": str(answer.send_ref),
        },
    )
    received.refresh_from_db()
    assert received.status == "processed" and received.processed_at is not None
    assert mailbox.app.events.filter(kind="reply_settled_after_review").count() == 1


def test_bbl1_a_pending_question_link_keeps_the_reply_waiting(mailbox):
    from correspondence.staff_items import resolve_item

    _, _, received = delivered(mailbox)
    [item] = StaffItem.objects.filter(reason_code="reply_needs_review")
    assert QuestionReplyLink.objects.filter(
        inbound_message=received, state="pending"
    ).exists()
    assert resolve_item(item, **INFORMATIONAL)
    received.refresh_from_db()
    assert received.status == "awaiting_processing"


def test_bbl1_a_dry_run_settles_nothing_and_counts_the_same_as_apply(mailbox):
    received, item = _reviewed_reply_without_question(mailbox)
    _pre_bbl1_resolution(item, **INFORMATIONAL)
    dry = _command()
    received.refresh_from_db()
    assert dry["mode"] == "dry_run" and dry["outcomes"] == {"settled": 1}
    assert received.status == "awaiting_processing"
    assert not mailbox.app.events.filter(kind="reply_settled_after_review").exists()
    with pytest.raises(CommandError):
        call_command("settle_reviewed_replies", "--apply")
    applied = _command("--apply", "--approval-ref", "synthetic-1")
    received.refresh_from_db()
    assert applied["awaiting_processing"] == dry["awaiting_processing"] == 1
    assert applied["outcomes"] == {"settled": 1}
    assert received.status == "processed"
    assert mailbox.app.events.filter(kind="reply_settled_after_review").count() == 1
    again = _command("--apply", "--approval-ref", "synthetic-1")
    assert again["awaiting_processing"] == 0 and again["outcomes"] == {}


def test_bbl1_the_repair_command_reports_replies_kept_for_lack_of_response_evidence(
    mailbox,
):
    received, item = _reviewed_reply_without_question(mailbox)
    _pre_bbl1_resolution(item, **ANSWERED_BY_AGENT)
    for args in ((), ("--apply", "--approval-ref", "synthetic-1")):
        report = _command(*args)
        assert report["awaiting_processing"] == 1
        assert report["outcomes"] == {"no_response_evidence": 1}
    received.refresh_from_db()
    assert received.status == "awaiting_processing"


def test_bbl1_a_restore_replay_resolves_through_resolve_item_and_settles_by_the_same_rule(
    mailbox,
):
    from types import SimpleNamespace

    from correspondence import restore

    received, item = _reviewed_reply_without_question(mailbox)
    entry = SimpleNamespace(
        kind="staff_item_resolved",
        key=f"item:{item.public_id}",
        data={"resolution": "answered_by_agent"},
        seq=1,
    )
    assert restore.replay([entry], None)["replayed"] == 1
    item.refresh_from_db()
    assert item.status == "resolved"
    # The journal carries a code, never a response: replay records none, so the reply stays visible.
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert restore.replay([entry], None)["reflected"] == 1


# --- bbl.22: a "passed to the owner" promise stays owned until a person records the action --------------------------


def _staff_answer(mailbox, app, text="Your request was passed to the owner."):
    """A frozen staff message for the case (not yet sent)."""
    from correspondence import staff_actions

    draft = staff_actions.preview_staff_message(
        app.pk, mailbox.operator, "Synthetic follow-up", text
    )
    return staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, mailbox.operator
    )


def _accepted_staff_answer(mailbox, settings):
    """A staff message to the case, sent and accepted by the local fake server: the bound response a close names."""
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    answer = _staff_answer(mailbox, mailbox.app)
    run_worker()
    return answer


def _owner_items(app):
    return StaffItem.objects.filter(
        application=app, reason_code="owner_action_promised"
    )


def _paused_legacy_reply(mailbox, monkeypatch):
    from correspondence import staff_actions
    from tests.test_coordinator import set_stage

    message = associated_reply_without_questions(mailbox, monkeypatch)
    item = mailbox.app.staff_items.get(reason_code="reply_needs_review")
    _pre_bbl1_resolution(item, **ANSWERED_BY_AGENT)
    set_stage(mailbox, mailbox.app, "agreements")
    pause = staff_actions.pause(
        mailbox.app.pk, mailbox.decider, "Synthetic protective review before signing"
    )
    message.refresh_from_db()
    return message, item, pause


@pytest.mark.parametrize(
    ("stage", "reason"),
    [("agreements", "staff_response_accepted"), ("active", "passed_to_owner")],
)
def test_paused_legacy_reply_reopens_for_a_separate_evidenced_staff_decision(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources, stage, reason
):
    from correspondence.models import OutboundMessage
    from tests.test_coordinator import set_stage
    from tests.test_staff_screens import client, url

    message, old, pause = _paused_legacy_reply(mailbox, monkeypatch)
    answer = _accepted_staff_answer(mailbox, settings)
    # The sent response predates activation in the member case.
    set_stage(mailbox, mailbox.app, stage)
    assert _command()["outcomes"] == {"no_response_evidence": 1}
    with pytest.raises(Refused, match="open_reply_review_required"):
        processing.close_reply_without_outcome(
            message.pk, mailbox.operator, reason, send_ref=str(answer.send_ref)
        )
    counts = (OutboundMessage.objects.count(), PendingAction.objects.count())
    page = url("reply", message.public_id)
    endpoint = url("review_intervention", message.public_id)
    viewer = client(mailbox.operator)
    shown = viewer.get(page)
    assert b"Reopen reply review" in shown.content
    assert b"Close without an outcome" not in shown.content
    form = {"operation": "reopen", "review_token": shown.context["reopen_token"]}
    assert client(mailbox.operator, csrf=True).post(endpoint, form).status_code == 403
    assert viewer.get(endpoint).status_code == 405
    assert not mailbox.app.staff_items.filter(status="open").exists()
    for _ in range(2):
        assert viewer.post(endpoint, form).status_code == 302
    message.refresh_from_db()
    assert message.status == "awaiting_processing"
    assert (
        reply_review.response_evidence(message)["response"]
        == "unknown_historical_handling"
    )
    current = mailbox.app.staff_items.get(
        status="open", reason_code="reply_needs_review"
    )
    assert current.dedupe_key == old.dedupe_key and current.pk != old.pk
    assert old.resolution.resolution_code == "answered_by_agent"
    [audit] = mailbox.app.events.filter(kind="reply_review_reopened")
    assert (
        audit.actor_type == "staff" and audit.actor_ref == f"user:{mailbox.operator.pk}"
    )
    assert audit.data["message"] == str(message.public_id)
    assert audit.data["previous"] == str(old.public_id)
    assert audit.data["item"] == str(current.public_id)
    assert not _owner_items(mailbox.app).exists()
    assert b"Close without an outcome" in viewer.get(page).content
    with pytest.raises(Refused, match="accepted_staff_response_required"):
        processing.close_reply_without_outcome(
            message.pk, mailbox.operator, reason, send_ref=str(uuid.uuid4())
        )
    processing.close_reply_without_outcome(
        message.pk, mailbox.operator, reason, send_ref=str(answer.send_ref)
    )
    message.refresh_from_db()
    mailbox.app.refresh_from_db()
    assert message.status == "processed"
    assert current.resolution.effects["send_ref"] == str(answer.send_ref)
    assert _owner_items(mailbox.app).count() == (reason == "passed_to_owner")
    assert AutomationPause.objects.get(pk=pause.pk).actor_ref == pause.actor_ref
    assert mailbox.app.stage == stage
    assert counts == (OutboundMessage.objects.count(), PendingAction.objects.count())


def test_paused_legacy_review_rechecks_user_message_pause_and_ownership(
    mailbox, monkeypatch
):
    from django.db import transaction
    from correspondence import staff_intervention as review
    from correspondence.roles import OPERATOR
    from correspondence.staff_items import open_item
    from tests.test_coordinator import set_stage
    from tests.test_staff_screens import client, url

    message, old, pause = _paused_legacy_reply(mailbox, monkeypatch)
    actor = mailbox.operator
    page = url("reply", message.public_id)
    endpoint = url("review_intervention", message.public_id)
    token = client(actor).get(page).context["reopen_token"]
    assert token
    other = staff(mailbox, "another-reviewer", OPERATOR)
    assert (
        client(mailbox.owner)
        .post(endpoint, {"operation": "reopen", "review_token": token})
        .status_code
        == 403
    )
    with pytest.raises(PermissionDenied):
        review.reopen_review(message.pk, mailbox.owner, token)
    with pytest.raises(Refused, match="review_changed"):
        review.reopen_review(message.pk, other, token)
    with pytest.raises(Refused, match="review_expired_or_invalid"):
        review.reopen_review(message.pk, actor, token + "x")
    with pytest.raises(Refused, match="review_expired_or_invalid"):
        review.record_review(message.pk, actor, token)

    # The application role cannot update immutable sender or authentication columns.
    for field, value in (
        ("from_normalized", "other@example.test"),
        ("from_normalized", ""),
        ("auth_evidence", "conflict"),
        ("trust_decision", "sender_mismatch"),
        ("identity_state", "unestablished"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(message, field, value)
            assert review.reopen_binding(message, actor) is None
    changes = InboundMessage.objects.filter(pk=message.pk)
    for mutate in (
        lambda: changes.update(derivation_version=message.derivation_version + 1),
        lambda: changes.update(derived_text="Changed without a matching digest"),
        lambda: changes.update(status="processed"),
        lambda: AutomationPause.objects.filter(pk=pause.pk).delete(),
        lambda: mailbox.app.withdrawals.create(
            recipient=mailbox.app.email_key, requested_by="user:synthetic"
        ),
        lambda: open_item("identity_conflict", "synthetic", application=mailbox.app),
        lambda: open_item(
            "reply_needs_review", old.dedupe_key, application=mailbox.app
        ),
        lambda: PendingAction.objects.filter(kind="process_reply").update(
            status="held"
        ),
    ):
        with transaction.atomic():
            mutate()
            with pytest.raises(Refused, match="review_changed"):
                review.reopen_review(message.pk, actor, token)
            transaction.set_rollback(True)
    set_stage(mailbox, mailbox.app, "withdrawn")
    with pytest.raises(Refused, match="review_changed"):
        review.reopen_review(message.pk, actor, token)
    set_stage(mailbox, mailbox.app, "agreements")
    assert review.reopen_binding(message, actor)
    support.place_restore_hold()  # The application role cannot place a system hold.
    with pytest.raises(Refused, match="review_changed"):
        review.reopen_review(message.pk, actor, token)
    assert not mailbox.app.events.filter(kind="reply_review_reopened").exists()
    assert not mailbox.app.staff_items.filter(status="open").exists()
    assert paused(mailbox)


def test_paused_trusted_reply_needs_the_exact_legacy_record_and_a_fresh_form(
    ready, monkeypatch
):
    import time
    from django.core import signing
    from correspondence import staff_actions, staff_intervention
    from correspondence.staff_items import open_item
    from tests.test_coordinator import set_stage, unowned_reply

    app = set_stage(ready, ready.app, "agreements")
    actor = ready.operator
    staff_actions.pause(app.pk, ready.decider, "Synthetic review")
    text = "Can I keep using my current tools?"
    for index, previous in enumerate(
        (
            REPLAYED_ANSWERED_BY_AGENT,
            INFORMATIONAL,
            {**ANSWERED_BY_AGENT, "effects": {"message": "prior evidence"}},
            ANSWERED_BY_AGENT,
        )
    ):
        message = unowned_reply(
            app,
            from_normalized=app.email_key,
            original_sha256=f"{index + 1:064x}",
            derived_text=text,
            derived_text_sha256=processing.text_sha256(text),
        )
        item = open_item(
            "reply_needs_review", f"inbound:{message.public_id}", application=app
        )
        _pre_bbl1_resolution(item, **previous)
        binding = staff_intervention.reopen_binding(message, actor)
        if previous is not ANSWERED_BY_AGENT:
            assert binding is None
    assert binding and binding["message"] == str(message.public_id)
    with monkeypatch.context() as patch:
        then = time.time() - 901
        patch.setattr(time, "time", lambda: then)
        stale = signing.dumps(binding, salt=staff_intervention.REOPEN_SALT)
    with pytest.raises(Refused, match="review_expired_or_invalid"):
        staff_intervention.reopen_review(message.pk, actor, stale)
    assert not app.staff_items.filter(status="open").exists()
    token = signing.dumps(binding, salt=staff_intervention.REOPEN_SALT)
    staff_intervention.reopen_review(message.pk, actor, token)
    assert app.staff_items.get(status="open").dedupe_key == item.dedupe_key
    assert paused(ready)


def test_paused_legacy_review_only_reopens_once_even_when_staff_race(
    mailbox, monkeypatch
):
    from correspondence import staff_intervention
    from tests.test_staff_screens import client, url

    message, old, _ = _paused_legacy_reply(mailbox, monkeypatch)
    actor = mailbox.operator
    token = client(actor).get(url("reply", message.public_id)).context["reopen_token"]
    assert token
    barrier = threading.Barrier(2)
    results = []

    def restore_review():
        barrier.wait(10)
        try:
            staff_intervention.reopen_review(message.pk, actor, token)
            results.append("opened")
        except Refused as exc:
            results.append(str(exc))

    for thread in [mailbox.committed.thread(restore_review) for _ in range(2)]:
        thread.join(30)
    assert sorted(results) == ["opened", "review_changed"]
    assert mailbox.app.events.filter(kind="reply_review_reopened").count() == 1
    current = mailbox.app.staff_items.get(status="open")
    assert current.dedupe_key == old.dedupe_key
    _pre_bbl1_resolution(current, **ANSWERED_BY_AGENT)
    assert staff_intervention.reopen_binding(message, actor) is None
    assert paused(mailbox)


def test_bbl22_passed_to_owner_needs_the_accepted_staff_send_and_changes_nothing_without_it(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    from tests.test_outbound import verified_application

    received = associated_reply_without_questions(mailbox, monkeypatch)
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    assert "passed_to_owner" in processing.CLOSE_REASONS
    other = verified_application("other@example.test")
    other_answer = _staff_answer(mailbox, other, "A synthetic note.")
    unsent = _staff_answer(mailbox, mailbox.app)  # frozen for this case, never accepted
    for ref in ("", "malformed", str(other_answer.send_ref), str(unsent.send_ref)):
        with pytest.raises(Refused, match="accepted_staff_response_required"):
            processing.close_reply_without_outcome(
                received.pk, mailbox.operator, "passed_to_owner", send_ref=ref
            )
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert not _owner_items(mailbox.app).exists()
    assert (
        StaffItem.objects.filter(
            application=mailbox.app, reason_code="reply_needs_review", status="open"
        ).count()
        == 1
    )
    # a reason that is not a staff response still refuses a send reference
    with pytest.raises(Refused, match="unexpected_response_reference"):
        processing.close_reply_without_outcome(
            received.pk,
            mailbox.operator,
            "informational_no_response",
            send_ref=str(unsent.send_ref),
        )


def test_bbl22_passed_to_owner_settles_the_reply_and_leaves_exactly_one_owned_item(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    from applications.staff import REASONS
    from correspondence import staff_views
    from correspondence.staff_items import (
        person_owed,
        reply_unowned,
        unowned_human_replies,
    )

    received = associated_reply_without_questions(mailbox, monkeypatch)
    answer = _accepted_staff_answer(mailbox, settings)
    processing.close_reply_without_outcome(
        received.pk, mailbox.operator, "passed_to_owner", send_ref=str(answer.send_ref)
    )
    received.refresh_from_db()
    assert received.status == "processed" and received.processed_at is not None
    [item] = _owner_items(mailbox.app)
    assert (item.status, item.dedupe_key) == (
        "open",
        f"owner_action:{received.public_id}",
    )
    assert (
        StaffItem.objects.filter(
            application=mailbox.app, reason_code="reply_needs_review", status="open"
        ).count()
        == 0
    )
    evidence = reply_review.response_evidence(received)
    assert evidence["review"] == "review_resolved"
    assert evidence["response"] == "smtp_accepted_filed"
    # the open item holds the case for a person (no automated reminders, no closure for silence)
    assert person_owed(mailbox.app) == ("reserved_item_open", f"item:{item.public_id}")
    # and it owns the reply even if the reply were to wait again
    InboundMessage.objects.filter(pk=received.pk).update(status="awaiting_processing")
    received.refresh_from_db()
    assert not reply_unowned(received)
    assert unowned_human_replies(mailbox.app) == []
    # a second close is refused and opens nothing new
    with pytest.raises(Refused):
        processing.close_reply_without_outcome(
            received.pk,
            mailbox.operator,
            "passed_to_owner",
            send_ref=str(answer.send_ref),
        )
    assert _owner_items(mailbox.app).count() == 1
    # the item says what it is on the staff screen and offers exactly one resolution, to a person who may resolve it
    assert "owner" in REASONS["owner_action_promised"]
    assert staff_views.resolutions_for(mailbox.decider, item) == [
        "owner_action_recorded"
    ]
    reader = staff(mailbox, "reader", "Read-only staff")
    assert staff_views.resolutions_for(reader, item) == []
    assert "owner_action_recorded" in processing.RESOLUTION_LABELS


def test_bbl22_a_review_resolved_as_passed_to_owner_settles_the_reply_only_with_its_bound_send(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    """`reply_review` reads the new reason as it reads `staff_response_accepted`: a person's resolution with the bound
    accepted send is response evidence, so `settle_outcome` settles on resolution."""
    from correspondence.staff_items import resolve_item

    received = associated_reply_without_questions(mailbox, monkeypatch)
    answer = _accepted_staff_answer(mailbox, settings)
    [item] = StaffItem.objects.filter(reason_code="reply_needs_review", status="open")
    assert resolve_item(
        item,
        code="closed_without_outcome",
        actor_ref="user:synthetic",
        effects={"reason": "passed_to_owner", "send_ref": str(answer.send_ref)},
    )
    received.refresh_from_db()
    assert received.status == "processed"
    assert mailbox.app.events.filter(kind="reply_settled_after_review").count() == 1


def test_bbl22_a_review_resolved_as_passed_to_owner_without_a_bound_send_keeps_the_reply_waiting(
    mailbox,
):
    from correspondence.staff_items import resolve_item

    received, item = _reviewed_reply_without_question(mailbox)
    assert resolve_item(
        item,
        code="closed_without_outcome",
        actor_ref="user:synthetic",
        effects={"reason": "passed_to_owner", "send_ref": str(uuid.uuid4())},
    )
    received.refresh_from_db()
    assert received.status == "awaiting_processing"


def test_bbl22_only_a_person_resolves_the_owner_action_item(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    from correspondence import item_resolver
    from correspondence.staff_items import (
        RESERVED_REASONS,
        person_owed,
        resolve_item,
    )

    received = associated_reply_without_questions(mailbox, monkeypatch)
    answer = _accepted_staff_answer(mailbox, settings)
    processing.close_reply_without_outcome(
        received.pk, mailbox.operator, "passed_to_owner", send_ref=str(answer.send_ref)
    )
    [item] = _owner_items(mailbox.app)
    assert "owner_action_promised" in RESERVED_REASONS
    # the moot-item resolver never reads it
    assert "owner_action_promised" in item_resolver.RESERVED
    assert "owner_action_promised" not in item_resolver.REASONS
    assert item_resolver.evaluate(item) == item_resolver.Result(
        False, item_resolver.RESERVED_KIND
    )
    # no agent spelling resolves it, and nothing is written
    for ref, kind in (
        ("agent:bob:item_resolver", "agent"),
        ("agent:bob:coordinator", "agent"),
        ("agent:bob:correspondence", "staff"),
        ("bob", "staff"),
        ("user:1", "agent"),
    ):
        with pytest.raises(Refused, match="owner_action_needs_a_person"):
            resolve_item(
                item, code="owner_action_recorded", actor_ref=ref, actor_type=kind
            )
    item.refresh_from_db()
    assert item.status == "open"
    assert not StaffItemResolution.objects.filter(item=item).exists()
    # an acknowledgement is not accepted for it, and a read-only account cannot record the action
    with pytest.raises(Refused, match="not_allowed"):
        processing.resolve_exception(item.pk, "acknowledge", mailbox.decider)
    with pytest.raises(PermissionDenied):
        processing.resolve_exception(
            item.pk,
            "owner_action_recorded",
            staff(mailbox, "reader", "Read-only staff"),
        )
    # a person records it: the item is resolved with the code and the case is no longer held for the owner
    processing.resolve_exception(
        item.pk, "owner_action_recorded", mailbox.decider, note="Done by the owner."
    )
    item.refresh_from_db()
    assert item.status == "resolved"
    assert (
        StaffItemResolution.objects.get(item=item).resolution_code
        == "owner_action_recorded"
    )
    assert person_owed(mailbox.app) == ("", "")


def test_bbl22_a_restore_replays_the_recorded_action_and_counts_a_lost_item_as_information(
    mailbox, monkeypatch, settings, reconciled_synthetic_sources
):
    from types import SimpleNamespace

    from correspondence import restore

    received = associated_reply_without_questions(mailbox, monkeypatch)
    answer = _accepted_staff_answer(mailbox, settings)
    processing.close_reply_without_outcome(
        received.pk, mailbox.operator, "passed_to_owner", send_ref=str(answer.send_ref)
    )
    [item] = _owner_items(mailbox.app)
    recorded = SimpleNamespace(
        kind="staff_item_resolved",
        key=f"item:{item.public_id}",
        data={"resolution": "owner_action_recorded"},
        seq=1,
    )
    assert restore.replay([recorded], None)["replayed"] == 1
    item.refresh_from_db()
    assert item.status == "resolved"
    assert restore.replay([recorded], None)["reflected"] == 1
    # an item opened after the backup is not in the restored tables: information, never an error
    missing = SimpleNamespace(
        kind="staff_item_resolved",
        key=f"item:{uuid.uuid4()}",
        data={"resolution": "owner_action_recorded"},
        seq=2,
    )
    assert restore.replay([missing], None)["target_missing"] == 1


def test_the_first_generation_waiting_reply_item_is_acknowledged_once(mailbox):
    """bbl.25.31: a first-generation item with no v2 action of its own is offered "acknowledge" to a decision-maker,
    refused without the permission, resolved once on record, and moves no ledger row."""
    from correspondence.staff_items import open_item
    from correspondence.staff_views import resolutions_for
    from tests.test_staff import make_user
    from workflow.models import PendingAction

    item = open_item(
        "legacy_questions_waiting_existing_reply",
        "synthetic-legacy-reply",
        application=mailbox.app,
    )
    assert resolutions_for(mailbox.decider, item) == ["acknowledge"]
    nobody = make_user(mailbox.committed, "no-permission", group=False)
    assert resolutions_for(nobody, item) == []
    with pytest.raises(PermissionDenied):
        processing.resolve_exception(item.pk, "acknowledge", nobody)
    with pytest.raises(Refused, match="resolution_not_allowed_for_this_reason"):
        processing.resolve_exception(item.pk, "dismiss", mailbox.decider)
    before = list(PendingAction.objects.order_by("pk").values())
    for short in ("", "  ok  "):
        with pytest.raises(Refused, match="reason_needed"):
            processing.resolve_exception(
                item.pk, "acknowledge", mailbox.decider, note=short
            )
    processing.resolve_exception(
        item.pk, "acknowledge", mailbox.decider, note="Reply settled by hand"
    )
    item.refresh_from_db()
    assert item.status == "resolved"
    assert item.resolution.resolution_code == "acknowledge"
    assert item.resolution.resolved_by == f"user:{mailbox.decider.pk}"
    assert item.resolution.note == "Reply settled by hand"
    assert list(PendingAction.objects.order_by("pk").values()) == before
    with pytest.raises(Refused, match="item_already_resolved"):
        processing.resolve_exception(item.pk, "acknowledge", mailbox.decider)
