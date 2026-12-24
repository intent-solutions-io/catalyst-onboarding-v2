"""bbl.26 (021 P4-D-14 under distribution "service"): each agreement both sides signed brings its signer one mail with a
link to the signed document. Synthetic only: the agreements run against the local fake Documenso, which mails nobody under
`distributionMethod: NONE` as the installed version does, and the copies go to the locmem sink."""

import http.client
import json
import logging
import re
import ssl
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, transaction
from django.db.models.functions import Now
from django.utils import timezone

from agreements import completion, provider, signed_copy
from agreements.models import AgreementInstance, ProviderObservation
from applications import notices
from applications.models import Application
from assessments import coordinator
from config import post_restore
from config.mail import MailNotTaken
from correspondence import processing
from correspondence.models import (
    AddressChange,
    AddressRetention,
    MessageTemplate,
    MessageTemplateVersion,
    OutboundMessage,
    StaffItem,
)
from correspondence.staff_items import (
    blocking_items,
    holding_items,
    open_item,
    resolve_item,
)
from tests import support
from tests.test_agreement_parity import (  # noqa: F401  (fixture chain and helpers)
    SIGNING_HOST,
    a,
    c,
    d,
    ev,
    g,
    h,
    issue_user_agreement,
    issued,
    link_version,
    nda,
    p2,
    reads_now,
    reset_gate,
    run_worker,
    s,
    signing_gate,
    tls,
    token_of,
    user_agreement,
)
from workflow import onboarding_guard
from workflow.models import AutomationPause, PendingAction

LINK = re.compile(
    re.escape(SIGNING_HOST)
    + r"(/api/files/token/([^/\s]+)/envelopeItem/([^/\s]+)/download/signed)"
)
KIND = signed_copy.KIND


class Crash(BaseException):
    """A process death: nothing in the worker catches it."""


@pytest.fixture
def sc(s):
    signed_copy.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    yield s
    reset_gate(s)


def copies():
    return [m for m in mail.outbox if LINK.search(m.body)]


def row(series=0) -> PendingAction:
    return PendingAction.objects.get(kind=KIND, idempotency_key__endswith=f":{series}")


def outcome(series=0):
    found = row(series)
    return found.status, found.last_error


def items():
    return StaffItem.objects.filter(reason_code=signed_copy.ITEM, status="open")


def not_sent(app) -> list:
    return [e.data["reason"] for e in app.events.filter(kind="signed_copy_not_sent")]


def signed(env, monkeypatch):
    """An NDA a read verified as complete, with its copy queued and not sent. Everything else that was queued is put off
    by a day, so a test runs the copy alone."""
    app = issued(env, monkeypatch)
    env.fake.sign(nda(app).envelope_id)
    later, real = timedelta(days=1), signed_copy.enqueue
    with monkeypatch.context() as patched:
        patched.setattr(
            signed_copy, "enqueue", lambda instance: real(instance, 0, later)
        )
        reads_now()
    PendingAction.objects.filter(status="queued").update(due_at=Now() + later)
    mail.outbox.clear()
    assert outcome() == ("queued", "")
    return Application.objects.get(pk=app.pk), nda(app)


def send():
    PendingAction.objects.filter(kind=KIND, status="queued").update(due_at=Now())
    run_worker()


def expire_lease():
    PendingAction.objects.filter(status="running").update(lease_expires_at=Now())


def close(app):
    Application.objects.filter(pk=app.pk).update(stage="closed")


def fetch(env, path):
    """What the signing host answers to the link itself: no session, no API key."""
    connection = http.client.HTTPSConnection(
        "127.0.0.1", env.fake.port, context=ssl._create_unverified_context(), timeout=10
    )
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


# --- the copy ---------------------------------------------------------------------------------------------------------


def test_bbl26_each_agreement_both_sides_signed_brings_its_signer_one_mail_with_the_document(
    sc, monkeypatch
):
    app, ua = issue_user_agreement(sc, monkeypatch)
    [first] = copies()
    sc.fake.sign(ua.envelope_id)
    reads_now()
    reads_now()  # a later read of a verified agreement queues nothing more
    assert sc.fake.emails == []  # the provider itself mailed nobody
    [_, second] = copies()
    for message, instance, subject in (
        (first, nda(app), signed_copy.SEED.NDA_SUBJECT),
        (second, user_agreement(app), signed_copy.SEED.USER_AGREEMENT_SUBJECT),
    ):
        assert message.subject == subject and message.to == ["ada@example.test"]
        assert not message.cc and not message.bcc
        assert message.extra_headers["Auto-Submitted"] == "auto-generated"
        assert "PLACEHOLDER WORDING" in message.body  # the draft, marked
        path, token, _item = LINK.search(message.body).groups()
        assert token == token_of(sc, instance.envelope_id)
        assert fetch(sc, path) == (200, sc.fake.download[2])
        assert fetch(sc, path.replace(token, "secret-signing-token-0-0"))[0] == 404
    rows = PendingAction.objects.filter(kind=KIND)
    assert [r.status for r in rows] == ["done", "done"]
    assert {r.idempotency_key for r in rows} == {
        f"send_signed_copy:{i.public_id}:0" for i in (nda(app), user_agreement(app))
    }
    sent = OutboundMessage.objects.filter(template_key__startswith="signed_copy_")
    assert [m.status for m in sent] == ["accepted", "accepted"]
    assert all(m.sent_at and m.approved_message is None for m in sent)
    assert [
        e.data["type"]
        for e in app.events.filter(kind="signed_copy_sent").order_by("id")
    ] == ["nda", "user_agreement"]
    assert not items()


def test_bbl26_the_copy_is_queued_after_everything_the_case_itself_needs(
    sc, monkeypatch
):
    app, instance = signed(sc, monkeypatch)
    own = PendingAction.objects.filter(
        subject_id=app.public_ref, kind__in=("store_agreement", "advance_agreements")
    )
    assert {a.kind for a in own} == {"store_agreement", "advance_agreements"}
    assert all(a.pk < row().pk for a in own)
    assert not coordinator._pending(app).filter(kind=KIND).exists()


def test_bbl26_an_envelope_the_provider_distributes_gets_no_second_copy(
    h, monkeypatch, settings
):
    app = issued(h, monkeypatch)
    h.fake.sign(nda(app).envelope_id)
    reads_now()
    assert nda(app).signing_status == "signing_complete_verified"
    assert [m["kind"] for m in h.fake.emails] == ["signing_request", "completed_copy"]
    assert not PendingAction.objects.filter(kind=KIND).exists()
    signed_copy.enqueue(nda(app))  # queued before a change of the mode
    send()
    assert outcome() == ("cancelled", "distribution_not_service")
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"  # and the other way round
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = SIGNING_HOST
    assert command("--apply", "--approval-ref", "x")["cases"] == [app.reference]
    send()
    assert outcome(1) == ("cancelled", signed_copy.PROVIDER_COPIES)
    assert command()["outcomes"] == {signed_copy.PROVIDER_COPIES: 1}  # never again
    assert not copies() and not items()


# --- the link stays in the mail -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("ending", ["sent", "provider_down", "smtp_error"])
def test_bbl26_the_link_and_its_key_live_in_the_mail_alone(
    sc, monkeypatch, caplog, ending
):
    caplog.set_level(logging.DEBUG)
    app, instance = signed(sc, monkeypatch)
    token = token_of(sc, instance.envelope_id)
    with monkeypatch.context() as patched:
        if ending == "provider_down":
            sc.fake.fault(f"GET /envelope/{instance.envelope_id}", ("status", 500))
        if ending == "smtp_error":

            def refuse(message, *args, **kwargs):
                assert token in message.body
                raise RuntimeError(message.body)

            patched.setattr(signed_copy.EmailMultiAlternatives, "send", refuse)
        send()
    assert len(copies()) == (ending == "sent")
    kept = [
        *PendingAction.objects.values_list(
            "idempotency_key", "input_ref", "last_error"
        ),
        *OutboundMessage.objects.values_list(
            "template_key", "template_version", "recipient", "message_id"
        ),
        *StaffItem.objects.values_list("reason_code", "dedupe_key"),
        *(json.dumps(e.data) for e in app.events.all()),
        *(r.getMessage() + str(r.exc_info) for r in caplog.records),
    ]
    assert token not in repr(kept) and "/api/files/token/" not in repr(kept)


@pytest.mark.django_db
def test_bbl26_nothing_is_read_or_sent_inside_a_transaction():
    with (
        transaction.atomic(),
        pytest.raises(RuntimeError, match="inside a transaction"),
    ):
        signed_copy.SendSignedCopy().run(SimpleNamespace(id=1))


# --- only what was verified ----------------------------------------------------------------------------------------------


CHANGES = {
    "another key": lambda env: env.update(externalId="ag_" + "0" * 32),
    "another template": lambda env: env.update(templateId=999),
    "no longer complete": lambda env: env.update(status="CANCELLED"),
    "a signer added": lambda env: env["recipients"].append(
        {**env["recipients"][0], "id": 1, "email": "bob@example.test"}
    ),
    "another signer": lambda env: env["recipients"][0].update(email="bob@example.test"),
    "a signature gone": lambda env: env["recipients"][0].update(
        signingStatus="NOT_SIGNED"
    ),
}


@pytest.mark.parametrize("change", [*CHANGES, "the envelope gone"])
def test_bbl26_an_envelope_that_is_not_what_was_verified_sends_nothing_and_is_read_again(
    sc, monkeypatch, change
):
    app, instance = signed(sc, monkeypatch)
    before = PendingAction.objects.filter(kind="read_agreement").count()
    with sc.fake._lock:
        if change in CHANGES:
            CHANGES[change](sc.fake.envelopes[instance.envelope_id])
        else:
            del sc.fake.envelopes[instance.envelope_id]
    send()
    assert row().status == "failed" and not copies()
    assert not_sent(app) == [row().last_error] and items().count() == 1
    assert PendingAction.objects.filter(kind="read_agreement").count() == before + 1


@pytest.mark.parametrize("change", ["two documents", "no key"])
def test_bbl26_an_envelope_without_one_clear_document_sends_nothing(
    sc, monkeypatch, change
):
    app, instance = signed(sc, monkeypatch)
    with sc.fake._lock:
        env = sc.fake.envelopes[instance.envelope_id]
        if change == "two documents":
            env["envelopeItems"].append({**env["envelopeItems"][0], "id": "item_x"})
        else:
            env["recipients"][0]["token"] = ""
    send()
    assert outcome() == ("failed", "signed_document_not_found")
    assert not copies() and items().count() == 1


def test_bbl26_a_signature_that_expired_after_it_was_given_still_gets_its_copy(
    sc, monkeypatch
):
    _app, instance = signed(sc, monkeypatch)
    sc.fake.expire(instance.envelope_id)
    send()
    assert outcome() == ("done", "") and len(copies()) == 1


def test_bbl26_the_provider_down_is_tried_again_later_and_then_a_person_is_told(
    sc, monkeypatch
):
    app, instance = signed(sc, monkeypatch)
    path = f"GET /envelope/{instance.envelope_id}"
    for attempt in (1, 2):
        sc.fake.fault(path, ("status", 500))
        send()
        waiting = row()
        assert (waiting.status, waiting.attempts) == ("queued", attempt)
        assert waiting.due_at > timezone.now() + timedelta(minutes=55)
    sc.fake.fault(path, ("status", 500))
    send()
    assert row().status == "failed" and items().count() == 1 and not copies()
    assert (
        signed_copy.ITEM in processing.ACKNOWLEDGE_ONLY
    )  # or a person closes the note
    assert command("--apply", "--approval-ref", "x")["cases"] == [app.reference]
    send()
    assert outcome(1) == ("done", "") and len(copies()) == 1
    assert not items()  # the copy that left settles the note
    assert StaffItem.objects.get(reason_code=signed_copy.ITEM).status == "resolved"


@pytest.mark.parametrize(("hard", "tries"), [(False, 2), (False, 3), (True, 1)])
def test_bbl26_a_mail_the_server_certainly_did_not_take_is_tried_again_later(
    sc, monkeypatch, hard, tries
):
    """A server that takes it after two tries, one that never does, and a mail host that needs a person first: that one
    is not tried again by itself. The command sends what never left."""
    app, _instance = signed(sc, monkeypatch)

    def refused(message, *args, **kwargs):
        raise MailNotTaken("transport_blocked:connect", hard=hard)

    over = hard or tries == 3
    with monkeypatch.context() as patched:
        patched.setattr(signed_copy.EmailMultiAlternatives, "send", refused)
        for attempt in range(1, tries + (not over)):
            send()
            waiting = row()
            assert (waiting.status, waiting.attempts) == ("queued", attempt)
            assert waiting.last_error == signed_copy.NOT_TAKEN
            assert waiting.due_at > timezone.now() + timedelta(minutes=55)
            assert not items() and command()["outcomes"] == {"waiting": 1}
        if over:
            send()
            assert outcome() == ("failed", signed_copy.NOT_TAKEN)
            assert items().count() == 1
            assert not_sent(app) == [signed_copy.NOT_TAKEN] and not copies()
            command("--apply", "--approval-ref", "x")
    send()
    assert outcome(int(over)) == ("done", "")
    assert len(copies()) == 1 and not items()
    found = OutboundMessage.objects.filter(pending_action__kind=KIND).order_by("id")
    assert [t.status for t in found] == ["failed"] * tries + ["accepted"]


def test_bbl26_the_refusing_mail_backend_loses_no_copy(sc, monkeypatch, settings):
    """The owner's hold of these mails ends the copy at once and tells a person; the command sends it afterwards."""
    app, _instance = signed(sc, monkeypatch)
    working = settings.EMAIL_BACKEND
    settings.EMAIL_BACKEND = "config.mail.RefusingEmailBackend"
    send()
    settings.EMAIL_BACKEND = working
    assert outcome() == ("failed", signed_copy.NOT_TAKEN) and row().attempts == 1
    assert not_sent(app) == [signed_copy.NOT_TAKEN]
    assert not copies() and items().count() == 1
    command("--apply", "--approval-ref", "x")
    send()
    assert outcome(1) == ("done", "") and len(copies()) == 1 and not items()


# --- waiting -------------------------------------------------------------------------------------------------------------


def hold(reason, app, instance, patched):
    """Put the case in the state behind `reason`; returns what ends it."""
    if reason == "integrity_hold_open":
        completion.open_integrity_hold(instance, "synthetic")
    elif reason in ("identity_held", "hard_bounce_open"):
        code = "identity_conflict" if reason == "identity_held" else "hard_bounce"
        open_item(code, f"synthetic:{code}", application=app)
    elif reason == "operator_hold":
        patched.setattr(onboarding_guard, "hold_active", lambda: True)
        return patched.undo
    else:
        patched.setattr(notices.guards, "draft_wording_allowed", lambda name: False)
        return patched.undo

    def settle():
        for item in StaffItem.objects.filter(application=app, status="open"):
            resolve_item(item, code="synthetic", actor_ref="t")

    return settle


@pytest.mark.parametrize(
    "reason",
    [
        "integrity_hold_open",
        "identity_held",
        "hard_bounce_open",
        "operator_hold",
        "signed_copy_nda_not_approved",
    ],
)
def test_bbl26_a_copy_that_has_to_wait_costs_no_attempt_and_leaves_once_afterwards(
    sc, monkeypatch, reason
):
    app, instance = signed(sc, monkeypatch)
    reads = len(sc.fake.calls("GET", f"/envelope/{instance.envelope_id}"))
    with monkeypatch.context() as patched:
        settle = hold(reason, app, instance, patched)
        send()
        waiting = row()
        assert (waiting.status, waiting.last_error) == ("queued", reason)
        assert waiting.attempts == 0
        assert waiting.due_at > timezone.now() + timedelta(minutes=55)
        assert not reason.startswith(
            "onboarding_"
        )  # those are read as a missing history
        assert len(sc.fake.calls("GET", f"/envelope/{instance.envelope_id}")) == reads
        settle()
    send()
    assert outcome() == ("done", "") and len(copies()) == 1 and not items()


def test_bbl26_a_pending_address_change_or_retention_holds_the_copy(sc, monkeypatch):
    app, instance = signed(sc, monkeypatch)
    with transaction.atomic():
        AddressChange.objects.create(
            application=app,
            held_message_id=987654,
            verified_request_id=987654,
            new_address_challenge_id=987654,
            new_address="ada.new@example.test",
            expires_at=Now() + timedelta(days=1),
        )
        assert signed_copy._wait(app, instance) == "address_changing"
        transaction.set_rollback(True)
    with transaction.atomic():
        AddressRetention.objects.create(
            application=app,
            approval_ref="synthetic",
            held_message_id=987654,
            held_messages=[],
            held_sha256="0" * 64,
            evidence={},
            verified_request_id=987654,
            other_challenge_id=987654,
            other_address="ada.new@example.test",
            expires_at=Now() + timedelta(days=1),
        )
        assert signed_copy._wait(app, instance) == "address_changing"
        transaction.set_rollback(True)
    assert signed_copy._wait(app, instance) == ""


def test_bbl26_a_pause_holds_the_copy_also_when_it_comes_during_the_read(
    sc, monkeypatch
):
    app, instance = signed(sc, monkeypatch)
    real = provider.signed_copy

    def pause():
        AutomationPause.objects.create(
            subject_type="application",
            subject_id=app.public_ref,
            reason="synthetic",
            actor_ref="t",
        )

    def paused_meanwhile(*args):
        pause()
        return real(*args)

    with monkeypatch.context() as patched:
        patched.setattr(provider, "signed_copy", paused_meanwhile)
        send()
    assert outcome() == ("queued", "automation_paused") and row().attempts == 0
    send()  # a paused case is not even claimed
    assert outcome() == ("queued", "automation_paused") and not copies()
    support.resume_pauses()
    send()
    assert outcome() == ("done", "") and len(copies()) == 1


def test_bbl26_an_address_changed_after_signing_gets_the_copy_and_the_old_one_never_does(
    sc, monkeypatch
):
    _app, instance = signed(sc, monkeypatch)
    real = provider.signed_copy

    def moved_meanwhile(*args):
        monkeypatch.setattr(
            signed_copy, "verified_address", lambda application: "ada.new@example.test"
        )
        return real(*args)

    with monkeypatch.context() as patched:
        patched.setattr(provider, "signed_copy", moved_meanwhile)
        send()
    assert outcome() == ("queued", "recipient_or_agreement_changed") and not copies()
    send()
    [message] = copies()
    assert message.to == ["ada.new@example.test"]
    assert LINK.search(message.body).group(2) == token_of(sc, instance.envelope_id)


def test_bbl26_an_approved_version_goes_out_with_the_link_in_its_text_and_its_html(
    sc, monkeypatch
):
    link_version(
        sc,
        "signed_copy_nda",
        "Hello $first_name,\nYour copy: $link\n",
        '<p>Hello $first_name, <a href="$link">your copy</a></p>\n',
        subject_reference=True,
        synthetic=False,
    )
    app, _instance = signed(sc, monkeypatch)
    with monkeypatch.context() as patched:  # as in production: no draft is ever sent
        patched.setattr(notices.guards, "draft_wording_allowed", lambda name: False)
        send()
    [message] = copies()
    link = LINK.search(message.body).group(0)
    assert message.subject == f"Synthetic signed_copy_nda [{app.reference}]"
    assert message.body == f"Hello Ada,\nYour copy: {link}\n"
    assert [tuple(part) for part in message.alternatives] == [
        (f'<p>Hello Ada, <a href="{link}">your copy</a></p>\n', "text/html")
    ]


@pytest.mark.parametrize("lacks", ["text", "html"])
def test_bbl26_a_version_that_never_places_the_link_is_not_sent(sc, monkeypatch, lacks):
    if lacks == "html":  # an approved version that did not come through the loader
        body, page = "Hello $first_name, open $link\n", "<p>Hello $first_name</p>\n"
        link_version(sc, "signed_copy_nda", body, page)
        with pytest.raises(notices.Unavailable, match="signed_copy_nda_lacks_link"):
            signed_copy.wording("nda", "Ada Example", signed_copy.TRIAL_LINK)
        return
    template = MessageTemplate.objects.get(key="signed_copy_nda")
    MessageTemplateVersion.objects.create(
        template=template,
        version=2,
        subject="Synthetic",
        body_text="Hello $first_name, here is your copy.\n",
        variables=["first_name", "link"],
        secret_bearing=True,
        content_sha256=signed_copy.SEED.digest(
            "Synthetic", "Hello $first_name, here is your copy.\n"
        ),
        synthetic=True,
    )
    with pytest.raises(notices.Unavailable, match="signed_copy_nda_lacks_link"):
        signed_copy.wording("nda", "Ada Example", signed_copy.TRIAL_LINK)


# --- never twice ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("ending", ["refused", "died", "died_last", "not_recorded"])
def test_bbl26_a_mail_that_may_have_left_is_never_sent_again(sc, monkeypatch, ending):
    app, instance = signed(sc, monkeypatch)
    died, last = ending.startswith("died"), ending == "died_last"
    if last:  # nothing runs the row again: the ledger itself ends it
        PendingAction.objects.filter(kind=KIND).update(max_attempts=1)
    with monkeypatch.context() as patched:
        if ending == "not_recorded":

            def fail(*args, **kwargs):
                raise DatabaseError("synthetic")

            patched.setattr(signed_copy.ledger, "finish", fail)
            send()
        else:

            def broken(message, *args, **kwargs):
                raise Crash if died else ConnectionResetError

            patched.setattr(signed_copy.EmailMultiAlternatives, "send", broken)
            if died:
                with pytest.raises(Crash):
                    send()
            else:
                send()
    if ending != "refused":  # the worker left the row running, with its reservation
        assert OutboundMessage.objects.get(pending_action=row()).status == "sending"
        expire_lease()
        run_worker()
    ended = (
        ("failed", "attempts exhausted") if last else ("done", signed_copy.UNCERTAIN)
    )
    assert outcome() == ended and items().count() == 1  # and nothing is left open
    assert OutboundMessage.objects.get(pending_action=row()).status == "unknown"
    assert command()["outcomes"] == {"outcome_unknown": 1}
    assert len(copies()) == (ending == "not_recorded")
    signed_copy.enqueue(instance, 1)
    send()
    assert outcome(1) == ("done", signed_copy.UNCERTAIN)
    assert len(copies()) == (ending == "not_recorded") and items().count() == 1
    assert app.events.filter(kind="signed_copy_uncertain").count() == 2 - last


def test_bbl26_a_copy_already_sent_is_not_repeated_by_a_later_series(sc, monkeypatch):
    _app, instance = signed(sc, monkeypatch)
    send()
    signed_copy.enqueue(instance, 1)
    assert signed_copy.enqueue(instance, 1) is None  # a series is queued once
    send()
    assert outcome(1) == ("done", "already_sent") and len(copies()) == 1
    assert not items()


def test_bbl26_the_mail_servers_yes_stands_over_an_earlier_doubt(sc, monkeypatch):
    """Two rows for one agreement at once: the second finds the first being sent and records a doubt; the first then
    records the mail server's answer, which settles both the attempt and the note."""
    _app, instance = signed(sc, monkeypatch)
    real = signed_copy.EmailMultiAlternatives.send

    def doubted(message, *args, **kwargs):
        signed_copy.enqueue(instance, 1)
        run_worker()
        assert outcome(1) == ("done", signed_copy.UNCERTAIN) and items().count() == 1
        return real(message, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(signed_copy.EmailMultiAlternatives, "send", doubted)
        send()
    assert outcome() == ("done", "") and len(copies()) == 1 and not items()
    assert OutboundMessage.objects.get(pending_action=row()).status == "accepted"


def test_bbl26_a_row_that_used_up_its_attempts_before_any_mail_tells_a_person(
    sc, monkeypatch
):
    app, _instance = signed(sc, monkeypatch)

    def die(*args):
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(provider, "signed_copy", die)
        for _ in range(3):
            with pytest.raises(Crash):
                send()
            expire_lease()
    run_worker()
    assert row().status == "failed" and items().count() == 1 and not copies()
    assert not OutboundMessage.objects.filter(pending_action=row()).exists()


# --- nothing waits for it ------------------------------------------------------------------------------------------------


def test_bbl26_a_copy_that_did_not_leave_holds_neither_the_next_agreement_nor_the_case(
    sc, monkeypatch
):
    app = issued(sc, monkeypatch)
    signing_gate(sc)
    sc.fake.sign(nda(app).envelope_id)
    with monkeypatch.context() as patched:
        patched.setattr(
            signed_copy.wording.__globals__["provider"],
            "signed_copy",
            lambda *args: (_ for _ in ()).throw(
                provider.ProviderError("http_404", sent=True, status=404)
            ),
        )
        reads_now()
    assert outcome() == ("failed", "http_404") and items().count() == 1
    app = Application.objects.get(pk=app.pk)
    for held_by in (blocking_items(app), holding_items(app)):
        assert not held_by.filter(reason_code=signed_copy.ITEM).exists()
    assert user_agreement(app).issue_status == "issued"


def test_bbl26_the_guard_clears_only_the_cases_own_completed_agreement(sc, monkeypatch):
    app = issued(sc, monkeypatch)
    instance = nda(app)

    def verdict(ref, application=app):
        with transaction.atomic():
            return onboarding_guard.problem(application, KIND, input_ref=str(ref))

    refused = onboarding_guard.COPY_NOT_COMPLETE
    assert verdict(instance.public_id) == refused  # issued, not yet signed
    sc.fake.sign(instance.envelope_id)
    reads_now()
    assert verdict(instance.public_id) == ""
    assert verdict(uuid4()) == verdict("not-a-reference") == verdict("") == refused
    other = Application.objects.create(
        display_name="Bob Example",
        email="bob@example.test",
        email_key="bob@example.test",
    )
    assert verdict(instance.public_id, other) == refused
    for change in (
        {"cancel_requested_at": Now()},
        {"replaced_at": Now(), "replacement_reason": "integrity_replaced"},
    ):
        with transaction.atomic():
            AgreementInstance.objects.filter(pk=instance.pk).update(**change)
            assert verdict(instance.public_id) == refused
            transaction.set_rollback(True)
    with monkeypatch.context() as patched:
        patched.setattr(onboarding_guard, "hold_active", lambda: True)
        assert verdict(instance.public_id) == onboarding_guard.INVALID
    completion.open_integrity_hold(instance, "synthetic")
    assert verdict(instance.public_id) == refused


def test_bbl26_an_ambiguous_person_gets_nothing_and_a_person_is_told(sc, monkeypatch):
    app, _instance = signed(sc, monkeypatch)
    Application.objects.create(
        display_name="Ada Example",
        email="ada@example.test",
        email_key=app.email_key,
        stage="closed",
    )
    send()
    assert outcome() == ("failed", onboarding_guard.AMBIGUOUS)
    assert not copies() and items().count() == 1


def test_bbl26_a_lapsed_case_that_signed_still_gets_its_copy(sc, monkeypatch):
    app, _instance = signed(sc, monkeypatch)
    Application.objects.filter(pk=app.pk).update(stage="lapsed")
    assert command()["outcomes"] == {"waiting": 1}
    send()
    assert outcome() == ("done", "") and len(copies()) == 1


def test_bbl26_a_closed_case_gets_no_copy_and_no_missing_wording_keeps_it_waiting(
    sc, monkeypatch
):
    app, _instance = signed(sc, monkeypatch)
    close(app)
    with monkeypatch.context() as patched:
        patched.setattr(notices.guards, "draft_wording_allowed", lambda name: False)
        send()
    assert outcome() == ("cancelled", "application_closed")
    assert not copies() and not items()


@pytest.mark.parametrize("live", ["queued", "running"])
def test_bbl26_the_restore_review_ends_a_live_copy_and_opens_no_item_for_it(
    sc, monkeypatch, live
):
    signed(sc, monkeypatch)
    if live == "running":

        def die(message, *args, **kwargs):
            raise Crash

        with monkeypatch.context() as patched:
            patched.setattr(signed_copy.EmailMultiAlternatives, "send", die)
            with pytest.raises(Crash):
                send()
    assert row().status == live
    report, opened = {}, []
    with transaction.atomic():
        post_restore.close_outstanding_links(report)
        post_restore.uncertain_outward(
            report, lambda reason, key, **fields: opened.append(key)
        )
    assert report["signed_copies_cancelled"] == 1
    assert outcome() == ("cancelled", "restore")
    # The command lists one that only waited (it may have left after the restore point), never one that was being sent.
    may_send = {"queued": "picked", "running": "outcome_unknown"}[live]
    assert command()["outcomes"] == {may_send: 1}
    assert not OutboundMessage.objects.filter(status="sending").exists()
    assert not [key for key in opened if KIND in key] and not items()


# --- the wording ---------------------------------------------------------------------------------------------------------


def test_bbl26_both_templates_are_seeded_as_secret_bearing_drafts(sc):
    for key in ("signed_copy_nda", "signed_copy_user_agreement"):
        version = MessageTemplateVersion.objects.select_related("template").get(
            template__key=key
        )
        assert version.secret_bearing and version.template.secret_bearing
        assert (version.status, version.synthetic) == ("draft", True)
        assert version.body_text.startswith("PLACEHOLDER WORDING, NOT YET APPROVED.")


# --- the owner's command -------------------------------------------------------------------------------------------------


def command(*args):
    out = StringIO()
    call_command("catalyst_send_signed_copies", *args, stdout=out)
    assert "@" not in out.getvalue() and "Ada" not in out.getvalue()
    return json.loads(out.getvalue())


@pytest.fixture
def earlier(sc, monkeypatch):
    """An NDA completed before the service sent copies: verified, and no copy was ever queued."""
    app = issued(sc, monkeypatch)
    sc.fake.sign(nda(app).envelope_id)
    with monkeypatch.context() as patched:
        patched.setattr(signed_copy, "after_completion", lambda instance: None)
        reads_now()
    mail.outbox.clear()
    assert not PendingAction.objects.filter(kind=KIND).exists()
    return SimpleNamespace(env=sc, app=Application.objects.get(pk=app.pk))


def test_bbl26_the_command_shows_first_and_queues_only_with_an_approval(earlier):
    app = earlier.app
    completion.enqueue_read(nda(app))
    reads_now()  # a later read of an agreement that was complete before queues no copy
    assert not PendingAction.objects.filter(kind=KIND).exists()
    report = command()
    assert report == {
        "applied": False,
        "outcomes": {"picked": 1},
        "picked_from_first_generation": 0,
        "active_without_agreement_here": 0,
        "cases": [app.reference],
    }
    assert not PendingAction.objects.filter(kind=KIND).exists()
    for refused in ("", None):
        with pytest.raises(CommandError, match="approval-ref"):
            command(
                "--apply", *(["--approval-ref", refused] if refused is not None else [])
            )
    report = command("--apply", "--approval-ref", "owner-synthetic")
    assert report["applied"] and report["cases"] == [app.reference]
    asked = app.events.get(kind="signed_copy_requested").data
    assert (asked["series"], asked["approval_ref"]) == (0, "owner-synthetic")
    assert command("--apply", "--approval-ref", "x")["outcomes"] == {"waiting": 1}
    send()
    assert len(copies()) == 1
    assert command("--apply", "--approval-ref", "x")["outcomes"] == {"already_sent": 1}
    assert PendingAction.objects.filter(kind=KIND).count() == 1


def test_bbl26_the_command_can_be_narrowed_and_says_why_it_leaves_one_out(
    earlier, monkeypatch, settings
):
    app = earlier.app
    today = timezone.now().date()
    assert command("--case", app.reference)["outcomes"] == {"picked": 1}
    assert command("--completed-since", str(today - timedelta(days=1)))["cases"]
    assert not command("--completed-since", str(today + timedelta(days=1)))["cases"]
    assert command("--limit", "1")["outcomes"] == {"picked": 1}
    for wrong, message in (
        (("--case", "CAT-NONE-NONE"), "no such case"),
        (("--completed-since", "December"), "YYYY-MM-DD"),
        (("--limit", "0"), "at least 1"),
    ):
        with pytest.raises(CommandError, match=message):
            command(*wrong)
    with monkeypatch.context() as patched:
        patched.setattr(notices.guards, "draft_wording_allowed", lambda name: False)
        assert command()["outcomes"] == {"signed_copy_nda_not_approved": 1}
    with monkeypatch.context() as patched:
        patched.setattr(
            signed_copy.EmailMultiAlternatives,
            "send",
            lambda *args, **kwargs: 0,  # the backend says it delivered nothing
        )
        command("--apply", "--approval-ref", "owner-synthetic")
        send()
    assert command()["outcomes"] == {"outcome_unknown": 1}
    close(app)
    assert command()["outcomes"] == {"application_closed": 1}
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "provider"
    with pytest.raises(CommandError, match="its own copies"):
        command()


def test_bbl26_the_command_keeps_to_the_case_and_the_number_it_was_given(earlier):
    app, first = earlier.app, nda(earlier.app)
    other = Application.objects.create(
        display_name="Bob Example",
        email="bob@example.test",
        email_key="bob@example.test",
        stage=app.stage,
    )
    second = AgreementInstance.objects.create(
        application=other,
        agreement_type=first.agreement_type,
        template_version=first.template_version,
        external_key="ag_" + "1" * 32,
    )
    theirs = AgreementInstance.objects.filter(pk=second.pk)
    theirs.update(envelope_id="envelope_synthetic_other", issue_status="issued")
    with transaction.atomic():  # the database accepts it as signed only with a read
        ProviderObservation.objects.create(
            instance=second,
            application=other,
            source="read",
            envelope_status="COMPLETED",
            identity_match=True,
            recipients_match=True,
            all_required_signed=True,
            content_sha256="1" * 64,
        )
        theirs.update(signing_status="signing_complete_verified")
    apply = ("--apply", "--approval-ref", "owner-synthetic")
    assert command()["cases"] == sorted([app.reference, other.reference])
    assert command("--case", other.reference)["cases"] == [other.reference]
    one_of_two = {"over_the_limit": 1, "picked": 1}
    assert command("--limit", "1")["outcomes"] == one_of_two
    assert command("--limit", "1", *apply)["outcomes"] == one_of_two
    queued = PendingAction.objects.filter(kind=KIND).order_by("id")
    assert [a.input_ref for a in queued] == [str(first.public_id)]
    # An agreement that would not be picked anyway is never counted as over the limit.
    assert command("--limit", "1")["outcomes"] == {"picked": 1, "waiting": 1}
    assert command("--case", other.reference, *apply)["outcomes"] == {"picked": 1}
    refs = [str(first.public_id), str(second.public_id)]
    assert [a.input_ref for a in queued.all()] == refs
