"""dy7.11.3 (023 section 18): an active member's own reset of a lost mailbox password. Synthetic only: the member is
made by the real journey to activation against the fake mail host, the reset mail goes to the locmem sink, and the IMAP
login check answers from what the fake mail host would accept.
"""

import hashlib
import html
import json
import logging
import re
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urljoin
from uuid import uuid4

import pytest
from django.conf import settings
from django.core import mail
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import DateTimeField, ExpressionWrapper, Value
from django.db.models.functions import Now
from django.test import Client
from django.utils import timezone
from psycopg import Error as PsycopgError

from agreements import completion, keystore
from applications.models import Application
from config import authority, post_restore, system_health, throttle
from correspondence import address_change, processing
from correspondence.models import (
    AddressChange,
    AddressRetention,
    InboundMessage,
    StaffItem,
)
from correspondence.staff_items import blocking_items, open_item
from firstgen.mailboxes import RECONCILED, signed_address
from firstgen.models import ImportedRecord
from provisioning import adapter, closure, member_reset, reveal, views
from provisioning.models import (
    AccessRevocation,
    CredentialSetup,
    MemberReset,
    ProvisioningEvidence,
    ProvisioningRequest,
    WithdrawalConfirmation,
)
from tests import support
from tests.mxroute_fake import FakeMailHost
from tests.test_credentials import invited
from tests.test_credentials import post as set_first_password
from tests.test_outbound import staff
from tests.test_post_restore import place_hold as place_restore_hold
from tests.test_post_restore import post_restore as run_review
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    activate,
    admitted,
    approve,
    approved,
    c,
    d,
    ev,
    g,
    grant,
    h,
    issued,
    k,
    nda,
    of,
    p2,
    pv,
    run_worker,
    sign_and_settle,
    tls,
)
from workflow import onboarding_guard
from workflow.models import AutomationPause, PendingAction

NEW = (
    "Synthetic-reset-choice-7731"  # gitleaks:allow (synthetic; never a real credential)
)
OTHER = "Synthetic-other-choice-5520"  # gitleaks:allow (synthetic)
ADDRESS = "ada.example@team.example.test"
BOX = ("team.example.test", "ada.example")
PAGE = "/setup/new-password/"
LINK = re.compile(r"http://catalyst\.example\.test(/setup/[^/\s]+/)")
CLOSED = "This link cannot be used"
DONE = "Your password is changed"
UNCONFIRMED = "We couldn't confirm the change"
UNCHANGED = "Your password wasn't changed"


@pytest.fixture
def member(pv, monkeypatch):
    """An active member with a mailbox of ours and a verified private address, made by the real journey."""
    app, request, path = invited(pv, monkeypatch)
    assert set_first_password(path).status_code == 200
    run_worker()
    app = Application.objects.get(pk=app.pk)
    request = ProvisioningRequest.objects.select_related("reservation").get(
        pk=request.pk
    )
    assert (app.stage, request.status) == ("active", "active")
    monkeypatch.setattr(
        member_reset.mxroute,
        "login_check",
        lambda address, password: FakeMailHost.current_passwords.get(BOX) == password,
    )
    FakeMailHost.calls.clear()
    mail.outbox.clear()
    return SimpleNamespace(env=pv, app=app, request=request)


def ask(address=ADDRESS):
    return Client().post(PAGE, {"address": address})


def link(member):
    """Ask, let the worker send, and return the mailed link's path."""
    assert ask().status_code == 303
    run_worker()
    return LINK.search(mail.outbox[-1].body).group(1)


def choose(path, password=NEW, confirm=None):
    return Client().post(
        path,
        {
            "action": "reset",
            "password": password,
            "confirm": password if confirm is None else confirm,
        },
    )


def page(path):
    response = Client().get(path)
    return response.status_code, html.unescape(response.content.decode())


def latest() -> MemberReset:
    return MemberReset.objects.order_by("-pk").first()


def host_calls(name="set_password"):
    return [c for c in FakeMailHost.calls if c[0] == name]


def items():
    return StaffItem.objects.filter(reason_code=member_reset.ITEM, status="open")


def events(kind):
    return Application.objects.get().events.filter(kind=kind)


def nowhere(*values):
    """No column of any table holds any of these, as text or as bytes."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        tables = []
        for (name,) in cursor.fetchall():
            cursor.execute(
                "SELECT has_table_privilege(%s, 'SELECT')", [f'public."{name}"']
            )
            if cursor.fetchone()[0]:
                tables.append(name)
        assert "provisioning_memberreset" in tables
        for table in tables:
            for value in values:
                cursor.execute(
                    f'SELECT count(*) FROM "{table}" r WHERE strpos(row_to_json(r)::text, %s) > 0'
                    " OR strpos(row_to_json(r)::text, %s) > 0",
                    [value, value.encode().hex()],
                )
                assert cursor.fetchone()[0] == 0, table


class Crash(BaseException):
    """A process death: nothing in the worker catches it."""


def crash_during_change(monkeypatch, before=lambda: None):
    """Choose, then let the worker die inside the mail host's password change."""

    def die(self, domain, local_part, password):
        self.calls.append(("set_password", domain, local_part))
        before()
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(FakeMailHost, "set_password", die)
        with pytest.raises(Crash):
            run_worker()


def expire_lease():
    PendingAction.objects.filter(status="running").update(lease_expires_at=Now())


def close(member):
    closer = grant(
        member.env, staff(member.env, "application-closer"), "close_application"
    )
    closure.close_application(
        member.app.pk, closer, "closed", "Programme ended for this member"
    )


def pause(member):
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=member.app.public_ref,
        reason="synthetic",
        actor_ref="t",
    )


def break_case(member, change):
    if change == "address_change":
        WithdrawalConfirmation.objects.create(
            application=member.app, recipient="ada@example.test", requested_by="t"
        )
    elif change == "closure":
        close(member)
    elif change == "stop":
        ProvisioningRequest.objects.filter(pk=member.request.pk).update(
            stop_requested_at=Now()
        )
    elif change == "pause":
        pause(member)
    else:
        open_item(change, f"synthetic:{change}", application=member.app)


# --- the request page ----------------------------------------------------------------------------------------------


def test_dy7_11_3_the_answer_is_the_same_for_everybody_and_keeps_no_typed_address(
    member, caplog, monkeypatch
):
    caplog.set_level(logging.DEBUG)
    answers = [ask("ADA.Example@Team.Example.Test")]
    answers.append(ask("stranger.typed@team.example.test"))
    pause(member)
    answers.append(ask())
    Application.objects.filter(pk=member.app.pk).update(contact_verified_at=None)
    answers.append(ask())
    close(member)
    answers.append(ask())

    def broken(*args, **kwargs):
        raise RuntimeError(f"synthetic failure for {ADDRESS}")

    Application.objects.filter(pk=member.app.pk).update(stage="active")
    ProvisioningRequest.objects.filter(pk=member.request.pk).update(status="active")
    monkeypatch.setattr(member_reset.core, "lock", broken)
    answers.append(ask())
    shapes = {
        (
            r.status_code,
            r.content,
            # `Expires` is the time of the answer (never_cache), the same for no two answers
            tuple(sorted((k, v) for k, v in r.headers.items() if k != "Expires")),
            str(r.cookies),
        )
        for r in answers
    }
    assert len(shapes) == 1, shapes
    assert answers[0]["Location"] == "sent/"
    assert answers[0].status_code == 303 and "no-store" in answers[0]["Cache-Control"]
    sent = Client().get(PAGE + "sent/")
    assert "Check your private email" in sent.content.decode()
    nowhere("stranger.typed", "ADA.Example@Team")
    kept = [
        event.data
        for event in Application.objects.get().events.filter(
            kind__startswith="member_reset_"
        )
    ]
    kept += list(StaffItem.objects.values())
    assert kept and ADDRESS not in str(kept).lower()
    logged = caplog.text.lower()
    assert "stranger.typed" not in logged and ADDRESS not in logged
    assert "member reset request raised RuntimeError" in caplog.text


def test_dy7_11_3_only_a_company_address_is_taken_and_the_form_says_so(member):
    form = Client().get(PAGE)
    text = form.content.decode()
    assert form.status_code == 200 and "It ends in @team.example.test." in text
    for wrong in ("ada.example@elsewhere.example.test", "ada.example", ""):
        refused = ask(wrong)
        assert refused.status_code == 400
        assert (
            "Enter your company mailbox address. It ends in @team.example.test."
            in refused.content.decode()
        )
        assert wrong == "" or wrong not in refused.content.decode()
    assert not MemberReset.objects.exists()


def test_dy7_11_3_a_burst_is_refused_before_any_lookup_and_a_store_that_is_down_refuses(
    member, settings, monkeypatch
):
    settings.CATALYST_THROTTLE_INTAKE_PER_CLIENT = 100
    settings.CATALYST_THROTTLE_INTAKE_PER_ADDRESS = 2
    looked = []
    monkeypatch.setattr(member_reset, "request_reset", looked.append)
    statuses = [ask().status_code for _ in range(3)]
    assert statuses == [303, 303, 429] and len(looked) == 2

    def down(*args):
        raise throttle.Unavailable("OperationalError")

    monkeypatch.setattr(throttle, "admit", down)
    assert ask("other@team.example.test").status_code == 503 and len(looked) == 2
    assert Client().get(PAGE).status_code == 200  # a read is still served


# --- the link ------------------------------------------------------------------------------------------------------


def test_dy7_11_3_the_link_goes_to_the_private_address_and_only_its_hash_is_stored(
    member,
):
    path = link(member)
    (message,) = mail.outbox
    assert message.to == ["ada@example.test"] and not message.cc and not message.bcc
    assert message.subject == "Choose a new password for your company mailbox"
    assert message.body.startswith(
        "Hi Ada,\n\nSomeone asked for a new password for your company mailbox, "
        f"{ADDRESS}.\n"
    )
    token = path.split("/")[2]
    row = latest()
    assert row.state == "sent" and row.recipient == "ada@example.test"
    assert row.token_sha256 == member_reset.credentials.token_hash(token)
    assert row.expires_at is not None and not items()
    nowhere(token)
    assert events("member_reset_link_sent").count() == 1


def test_dy7_11_3_one_live_link_a_wait_before_another_and_three_a_day(
    member, monkeypatch, settings
):
    first = link(member)
    ask()
    run_worker()
    assert MemberReset.objects.count() == 1 and len(mail.outbox) == 1  # within 15 min
    monkeypatch.setattr(member_reset, "REASK_AFTER", timedelta(0))
    ask()
    assert page(first)[0] == 200  # not closed before the newer mail was accepted
    working = settings.EMAIL_BACKEND
    settings.EMAIL_BACKEND = "config.mail.RefusingEmailBackend"
    run_worker()
    settings.EMAIL_BACKEND = working
    assert latest().state == "send_unknown" and items().count() == 1
    assert page(first)[0] == 200  # the send failed: the only good link still works
    second = link(member)  # replaces the send_unknown row; accepted
    assert page(first)[0] == 404 and page(second)[0] == 200
    assert [r.state for r in MemberReset.objects.order_by("pk")] == [
        "superseded",
        "superseded",
        "sent",
    ]
    sent = len(mail.outbox)
    ask()
    ask()
    run_worker()
    assert MemberReset.objects.count() == 3 and len(mail.outbox) == sent
    refused = events("member_reset_refused").filter(data__reason="too_many")
    assert refused.count() == 1 and page(second)[0] == 200


def test_dy7_11_3_opening_the_link_changes_nothing(member):
    path = link(member)
    before = MemberReset.objects.values().get()
    for _ in range(4):
        status, text = page(path)
        assert status == 200 and "Choose a new password" in text
        assert f"This is for {ADDRESS}. Your current password works" in text
        assert 'autocomplete="username"' in text
    assert MemberReset.objects.values().get() == before
    assert not FakeMailHost.calls


def test_dy7_11_3_the_member_chooses_and_the_host_gets_exactly_that_once(member):
    path = link(member)
    setups = CredentialSetup.objects.count()
    welcomes = len(member.env.server.messages)
    actions = set(PendingAction.objects.values_list("pk", "kind"))
    response = choose(path)
    assert response.status_code == 303
    here = f"https://catalyst.example.test{path}"
    assert urljoin(here, response["Location"]) == here
    status, text = page(path)
    assert status == 200 and "Changing your password" in text
    assert 'http-equiv="refresh" content="3"' in text
    run_worker()
    run_worker()
    assert host_calls() == [("set_password", *BOX)]
    assert FakeMailHost.current_passwords[BOX] == NEW
    assert (latest().state, latest().code, latest().attempts) == ("done", "", 1)
    status, text = page(path)
    assert status == 200 and DONE in text and ADDRESS in text and NEW not in text
    assert Application.objects.get().stage == "active"
    assert CredentialSetup.objects.count() == setups
    new = set(PendingAction.objects.values_list("pk", "kind")) - actions
    assert [kind for _, kind in new] == ["member_reset_set"]
    assert len(mail.outbox) == 1 and len(member.env.server.messages) == welcomes
    assert events("member_reset_completed").count() == 1 and not items()


def test_dy7_11_3_the_redirect_after_a_choice_stays_on_this_site(member):
    """The page after a choice is this link's own page. A request that claims `//elsewhere.example` as its path prefix
    would be sent to that site if the redirect used the request's own path."""
    path = link(member)
    response = Client(SCRIPT_NAME="//elsewhere.example").post(
        path, {"action": "reset", "password": NEW, "confirm": NEW}
    )
    assert response.status_code == 303 and response["Location"] == "./"


def test_dy7_11_3_no_answer_carries_the_key_of_the_link_in_a_header(member):
    """The web server logs the headers of every answer (026, "Logs (M6)"), and a link can be tried again after the mail
    host refused a password. So its key stands in no header, whatever the page answers."""
    path = link(member)
    key = path.strip("/").split("/")[-1]
    assert len(key) > 20
    answers = [
        Client().get(path),
        choose(path, "short", "short"),  # refused by the form
        choose(path),  # accepted
        choose(path),  # already chosen
        Client().get(path),  # waiting
    ]
    assert [a.status_code for a in answers] == [200, 400, 303, 409, 200]
    run_worker()
    answers += [Client().get(path), Client().get("/setup/new-password/sent/")]
    for answer in answers:
        assert not [name for name, value in answer.items() if key in value]


@pytest.mark.parametrize("webmail", ["", "https://webmail.example.test/"])
def test_dy7_11_3_the_last_page_links_to_webmail_only_when_it_is_configured(
    member, settings, webmail
):
    settings.CATALYST_PROVISIONING_WEBMAIL_URL = webmail
    path = link(member)
    choose(path)
    run_worker()
    status, text = page(path)
    assert status == 200 and DONE in text
    shown = 'href="https://webmail.example.test/" rel="noreferrer">Open webmail' in text
    assert shown is bool(webmail)


def test_dy7_11_3_the_password_is_stored_only_sealed_and_only_while_chosen(
    member, caplog
):
    caplog.set_level(logging.DEBUG)
    path = link(member)
    choose(path)
    row = latest()
    sealed = bytes(
        MemberReset.objects.filter(pk=row.pk).values_list("sealed", flat=True).get()
    )
    assert row.state == "chosen" and NEW.encode() not in sealed
    nowhere(NEW)
    assert reveal.open_handover(sealed, public_id=row.public_id, attempt=1) == NEW
    for wrong in ({"attempt": 2}, {"public_id": member.request.public_id}):
        with pytest.raises(reveal.RevealError):
            reveal.open_handover(
                sealed, **{"public_id": row.public_id, "attempt": 1, **wrong}
            )
    rows = MemberReset.objects.filter(pk=row.pk)
    with pytest.raises(IntegrityError), transaction.atomic():
        rows.update(state="done")  # sealed outside `chosen`
    run_worker()
    assert rows.values_list("sealed", flat=True).get() is None
    nowhere(NEW)
    assert NEW not in caplog.text
    with pytest.raises(IntegrityError), transaction.atomic():
        rows.update(sealed=sealed)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(state="sent")  # a settled reset is final
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(recipient="elsewhere@example.test")


def test_dy7_11_3_used_expired_superseded_and_unknown_links_never_reach_the_host(
    member, monkeypatch
):
    monkeypatch.setattr(member_reset, "REASK_AFTER", timedelta(0))
    superseded = link(member)
    used = link(member)
    assert choose(used).status_code == 303
    run_worker()
    FakeMailHost.calls.clear()
    again = choose(used, OTHER)
    assert again.status_code == 409
    MemberReset.objects.filter(state="done").update(expires_at=Now())
    expired = link(member)
    MemberReset.objects.filter(state="sent").update(expires_at=Now())
    unknown = "/setup/" + "n" * 43 + "/"
    closed = set()
    for path in (superseded, used, expired, unknown):
        for response in (Client().get(path), choose(path, OTHER)):
            assert response.status_code == 404
            closed.add(response.content)
    (body,) = closed
    text = html.unescape(body.decode())
    assert CLOSED in text and "lost your mailbox password" in text
    assert f'href="{PAGE}"' in text
    run_worker()
    assert not FakeMailHost.calls and FakeMailHost.current_passwords[BOX] == NEW


CHANGES = (
    "address_change",
    "closure",
    "stop",
    "pause",
    "identity_conflict",
    "hard_bounce",
)


@pytest.mark.parametrize("change", CHANGES)
def test_dy7_11_3_a_link_does_nothing_once_the_case_has_moved_on(member, change):
    path = link(member)
    break_case(member, change)
    FakeMailHost.calls.clear()
    for response in (Client().get(path), choose(path)):
        assert response.status_code == 404
    run_worker()
    if change == "closure":  # revocation rotates to a password nobody knows
        assert FakeMailHost.current_passwords[BOX] != NEW
    else:
        assert not host_calls()
    assert latest().state == ("superseded" if change == "closure" else "sent")


@pytest.mark.parametrize("change", CHANGES)
def test_dy7_11_3_a_case_that_moved_on_after_the_choice_is_not_changed(member, change):
    path = link(member)
    assert choose(path).status_code == 303
    break_case(member, change)
    FakeMailHost.calls.clear()
    run_worker()
    assert FakeMailHost.current_passwords[BOX] != NEW
    assert change == "closure" or not host_calls()
    row = latest()
    assert row.state == ("superseded" if change == "closure" else "failed")
    assert MemberReset.objects.filter(sealed__isnull=False).count() == 0


def test_dy7_11_3_a_pending_address_change_is_an_address_that_is_changing(member):
    with transaction.atomic():
        AddressChange.objects.create(
            application=member.app,
            held_message_id=987654,
            verified_request_id=987654,
            new_address_challenge_id=987654,
            new_address="ada.new@example.test",
            expires_at=Now() + timedelta(days=1),
        )
        assert (
            member_reset.reset_problem(member.app, member.request) == "address_changing"
        )
        transaction.set_rollback(True)
    assert member_reset.reset_problem(member.app, member.request) == ""


# --- what the mail host answers ------------------------------------------------------------------------------------


def test_dy7_11_3_a_refused_choice_keeps_the_link_and_the_tries_are_bounded(member):
    path = link(member)
    for attempt in (1, 2, 3):
        FakeMailHost.faults.append("set_rejected")
        assert choose(path).status_code == 303
        run_worker()
        row = latest()
        assert row.attempts == attempt
        if attempt < 3:
            assert (row.state, row.code) == ("sent", "rejected")
            status, text = page(path)
            assert status == 200
            assert "The mail server didn't accept that password." in text
    assert (row.state, row.code) == ("failed", "attempts_used")
    status, text = page(path)
    assert status == 200 and UNCHANGED in text and "Nothing has changed." in text
    assert choose(path).status_code == 404
    assert len(host_calls()) == 3 and items().count() == 1
    nowhere(NEW)


def test_dy7_11_3_an_unreachable_host_changes_nothing_and_the_same_link_works(
    member, monkeypatch
):
    path = link(member)
    FakeMailHost.faults.append("read_500")
    choose(path)
    run_worker()
    assert (latest().state, latest().code) == ("sent", "host_unavailable")
    assert not host_calls()
    assert "The mail server didn't answer. Nothing has changed." in page(path)[1]
    nowhere(NEW)

    def unsent(self, domain, local_part, password):
        raise adapter.AdapterError("connect_failed", sent=False)

    with monkeypatch.context() as patched:
        patched.setattr(FakeMailHost, "set_password", unsent)
        choose(path)
        run_worker()
    assert (latest().state, latest().code) == ("sent", "host_unavailable")
    choose(path)
    run_worker()
    assert latest().state == "done" and FakeMailHost.current_passwords[BOX] == NEW


@pytest.mark.parametrize(
    ("answer", "code"),
    [("unknown", "unknown_outcome"), ("login_refused", "login_refused")],
)
def test_dy7_11_3_an_unknown_outcome_is_never_repeated(
    member, monkeypatch, answer, code
):
    path = link(member)
    if answer == "unknown":
        FakeMailHost.faults.append("set_unknown")
    else:
        monkeypatch.setattr(member_reset.mxroute, "login_check", lambda *a: False)
    choose(path)
    run_worker()
    run_worker()
    assert (latest().state, latest().code) == ("set_unknown", code)
    assert len(host_calls()) == 1 and items().count() == 1
    status, text = page(path)
    assert status == 200 and UNCONFIRMED in text and "ask for a new link" in text
    nowhere(NEW)


def test_dy7_11_3_a_login_that_cannot_be_checked_is_done_on_the_hosts_acceptance(
    member, monkeypatch
):
    def unreachable(*args):
        raise adapter.AdapterError("imap_unreachable", sent=False)

    path = link(member)
    monkeypatch.setattr(member_reset.mxroute, "login_check", unreachable)
    choose(path)
    run_worker()
    assert (latest().state, latest().code) == ("done", "login_not_checked")


@pytest.mark.parametrize("gone", ["absent", "suspended"])
def test_dy7_11_3_an_absent_or_suspended_mailbox_is_never_set_and_says_so(member, gone):
    path = link(member)
    if gone == "absent":
        del FakeMailHost.mailboxes[BOX]
    else:
        box = FakeMailHost.mailboxes[BOX]
        FakeMailHost.mailboxes[BOX] = adapter.Mailbox(
            box.local_part, box.domain, box.quota_mb, box.send_limit, True
        )
    choose(path)
    run_worker()
    assert (latest().state, latest().code) == ("failed", f"mailbox_{gone}")
    assert not host_calls() and items().count() == 1
    assert UNCHANGED in page(path)[1]


def test_dy7_11_3_a_crash_after_the_change_began_makes_no_second_call(
    member, monkeypatch
):
    path = link(member)
    choose(path)
    crash_during_change(monkeypatch)
    row = latest()
    assert row.state == "setting"
    assert MemberReset.objects.filter(sealed__isnull=False).count() == 0
    nowhere(NEW)
    assert "Changing your password" in page(path)[1]
    FakeMailHost.calls.clear()
    expire_lease()
    run_worker()
    assert (latest().state, latest().code) == ("set_unknown", "interrupted")
    assert not FakeMailHost.calls and items().count() == 1
    nowhere(NEW)


# --- closure, revocation and restore -------------------------------------------------------------------------------


def test_dy7_11_3_revocation_waits_for_a_change_on_the_wire_and_never_for_ever(
    member, monkeypatch
):
    path = link(member)
    choose(path)
    crash_during_change(monkeypatch)
    close(member)
    assert latest().state == "setting"  # closing leaves it alone
    FakeMailHost.calls.clear()
    revoke = PendingAction.objects.filter(kind="provision_revoke").order_by("pk")
    run_worker()
    first = revoke.first()
    assert (first.status, first.last_error) == ("queued", "member_reset_setting")
    assert not host_calls()  # no rotation under the change
    MemberReset.objects.update(set_started_at=Now() - timedelta(hours=1))
    revoke.filter(pk=first.pk).update(due_at=Now())
    run_worker()
    assert latest().state == "set_unknown"
    assert len(host_calls()) == 1  # the rotation
    assert FakeMailHost.current_passwords[BOX] != NEW
    expire_lease()
    run_worker()
    assert latest().state == "set_unknown" and len(host_calls()) == 1


def test_dy7_11_3_no_late_result_brings_a_link_back_on_a_closed_case(
    member, monkeypatch
):
    path = link(member)
    choose(path)

    def closes_then_refuses(self, domain, local_part, password):
        close(member)
        raise adapter.AdapterError("VALIDATION_ERROR", sent=True, status=400)

    monkeypatch.setattr(FakeMailHost, "set_password", closes_then_refuses)
    run_worker()
    assert latest().state == "superseded"
    assert page(path)[0] == 404


def test_dy7_11_3_after_a_restore_no_link_works_and_no_change_is_repeated(
    member, monkeypatch
):
    monkeypatch.setattr(member_reset, "REASK_AFTER", timedelta(0))
    on_the_wire = link(member)
    choose(on_the_wire)
    crash_during_change(monkeypatch)
    report = {}
    with transaction.atomic():
        post_restore.close_outstanding_links(report)
    assert report["member_reset_sets_now_unknown"] == 1
    sent = link(member)
    with transaction.atomic():
        post_restore.close_outstanding_links(report)
    assert report["member_resets_closed"] == 1 and page(sent)[0] == 404
    chosen = link(member)
    choose(chosen)
    with transaction.atomic():
        post_restore.close_outstanding_links(report)
    assert report["member_resets_closed"] == 1
    FakeMailHost.calls.clear()
    expire_lease()
    run_worker()
    assert not FakeMailHost.calls
    assert not MemberReset.objects.filter(sealed__isnull=False).exists()
    assert [r.state for r in MemberReset.objects.order_by("pk")] == [
        "set_unknown",
        "superseded",
        "superseded",
    ]
    assert not items()


# --- who may not ---------------------------------------------------------------------------------------------------


def test_dy7_11_3_an_applicant_still_in_onboarding_gets_no_link(pv, monkeypatch):
    app, _request = approved(pv, monkeypatch)
    mail.outbox.clear()
    assert ask().status_code == 303
    run_worker()
    assert not MemberReset.objects.exists() and not items()
    assert not [m for m in mail.outbox if "company mailbox" in m.subject]
    with transaction.atomic():
        assert (
            onboarding_guard.problem(app, member_reset.EFFECT)
            == onboarding_guard.RESET_NOT_MEMBER
        )


@pytest.mark.parametrize("why", ["mailbox_not_proven", "no_private_address"])
def test_dy7_11_3_a_member_who_cannot_use_it_gets_no_link_and_one_item(member, why):
    with transaction.atomic():
        assert onboarding_guard.problem(member.app, member_reset.EFFECT) == ""
    if why == "mailbox_not_proven":
        ProvisioningEvidence.objects.create(
            request=member.request,
            kind=ProvisioningEvidence.Kind.STAFF_CONFIRMED,
            actor_ref="user:1",
            note="synthetic decision that the mailbox is not ours",
            facts={"decision": "conflict"},
        )
    else:  # an imported member: no verified private address on record
        Application.objects.filter(pk=member.app.pk).update(contact_verified_at=None)
    ask()
    ask()
    run_worker()
    assert not MemberReset.objects.exists() and not mail.outbox
    assert items().count() == 1
    assert events("member_reset_refused").filter(data__reason=why).count() == 1
    assert not blocking_items(member.app).filter(reason_code=member_reset.ITEM)
    assert member_reset.ITEM in processing.ACKNOWLEDGE_ONLY


def test_dy7_11_3_switched_off_it_sends_nothing_and_a_completed_reset_settles_the_item(
    member, settings
):
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("reset_member_password",)
    ask()
    run_worker()
    assert not mail.outbox and items().count() == 1
    assert events("member_reset_refused").filter(data__reason="outside_authority")
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    choose(link(member))  # an open item never stops the next reset
    run_worker()
    assert latest().state == "done" and not items()


def test_dy7_11_3_the_guard_refusing_ends_the_reset_with_its_own_code(
    member, monkeypatch
):
    ask()
    monkeypatch.setattr(onboarding_guard, "hold_active", lambda: True)
    run_worker()
    assert (latest().state, latest().code) == ("failed", "guard_refused")
    assert not mail.outbox and items().count() == 1


# --- no live row outlives its action -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "left", "expected", "ledger_status", "told"),
    [
        ("member_reset_send", "pending", "failed", "failed", "member_reset_not_set"),
        ("member_reset_set", "chosen", "failed", "failed", "member_reset_not_set"),
        (
            "member_reset_set",
            "setting",
            "set_unknown",
            "uncertain",
            "member_reset_unconfirmed",
        ),
    ],
)
def test_dy7_11_3_an_action_that_used_up_its_attempts_leaves_no_live_row(
    member, monkeypatch, kind, left, expected, ledger_status, told
):
    if left == "pending":
        ask()
    else:
        choose(link(member))
    if left == "setting":
        crash_during_change(monkeypatch)
    action = PendingAction.objects.filter(kind=kind)
    action.update(
        attempts=3, status="running", lease_token=uuid4(), lease_expires_at=Now()
    )
    FakeMailHost.calls.clear()
    sent = len(mail.outbox)
    run_worker()
    assert latest().state == expected and latest().code == "attempts_used_up"
    assert not MemberReset.objects.filter(sealed__isnull=False).exists()
    assert not FakeMailHost.calls and len(mail.outbox) == sent
    assert items().count() == 1
    # `uncertain` keeps erasure refused, so it is kept for a change that may have left
    assert action.get().status == ledger_status
    assert events(told).filter(data__reason="attempts_used_up").count() == 1


def test_dy7_11_3_a_request_or_choice_the_worker_reached_too_late_is_not_acted_on(
    member, monkeypatch
):
    with monkeypatch.context() as patched:
        patched.setattr(member_reset, "STALE_REQUEST", timedelta(0))
        ask()
        run_worker()
    assert (latest().state, latest().code) == ("superseded", "stale_request")
    assert not mail.outbox
    monkeypatch.setattr(member_reset, "REASK_AFTER", timedelta(0))
    path = link(member)
    choose(path)
    monkeypatch.setattr(member_reset, "STALE_CHOICE", timedelta(0))
    run_worker()
    assert (latest().state, latest().code) == ("failed", "stale_choice")
    assert not host_calls() and UNCHANGED in page(path)[1]


# --- the link page -------------------------------------------------------------------------------------------------


def test_dy7_11_3_a_second_post_changes_nothing_and_says_so(member):
    path = link(member)
    choose(path)
    for password in (OTHER, "short"):
        response = choose(path, password)
        text = html.unescape(response.content.decode())
        assert response.status_code == 409
        assert "A new password was already chosen" in text and "Show the status" in text
    run_worker()
    assert FakeMailHost.current_passwords[BOX] == NEW and len(host_calls()) == 1
    assert choose(path, OTHER).status_code == 409 and latest().state == "done"


@pytest.mark.parametrize(
    ("password", "confirm", "message"),
    [
        (NEW, OTHER, "The two passwords don't match."),
        ("Ab1-x", None, "Use at least 12 characters."),
        ("Ab1-" * 19, None, "Use at most 72 characters"),
        ("has a space in it 9", None, "Use at most 72 characters"),
        ("Synthetic-é-choice-1", None, "Use at most 72 characters"),
        ("x-ADA.Example-2026", None, "Don't use your mailbox name"),
        ("123456789012345", None, "too easy to guess"),
        ("qwertyuiop123", None, "too easy to guess"),
    ],
)
def test_dy7_11_3_a_choice_the_rules_refuse_changes_nothing(
    member, password, confirm, message
):
    path = link(member)
    response = choose(path, password, confirm)
    text = html.unescape(response.content.decode())
    assert response.status_code == 400 and message in text and password not in text
    assert latest().state == "sent" and latest().attempts == 0


def test_dy7_11_3_without_the_custody_key_nothing_changes(member, monkeypatch):
    path = link(member)

    def unavailable():
        raise keystore.KeyStoreError("wrapping_key_missing")

    monkeypatch.setattr(reveal.keystore, "wrapping_key", unavailable)
    response = choose(path)
    text = html.unescape(response.content.decode())
    assert response.status_code == 503
    assert "We can't change your password right now. Nothing has changed." in text
    assert choose(path).status_code == 503 and items().count() == 1
    assert latest().state == "sent" and latest().attempts == 0


def test_dy7_11_3_three_refused_choices_and_two_scanners_stay_inside_the_limits(
    member, settings
):
    path = link(member)
    settings.CATALYST_THROTTLE_LINK_PER_TOKEN = 10
    settings.CATALYST_THROTTLE_LINK_PER_CLIENT = 30
    statuses = [
        Client().get(path).status_code for _ in range(3)
    ]  # two scanners, one member
    for _ in range(3):
        FakeMailHost.faults.append("set_rejected")
        statuses.append(choose(path).status_code)
        # every look the refresh steps allow while the choice waits
        statuses += [Client().get(path).status_code for _ in range(5)]
        run_worker()
        statuses.append(Client().get(path).status_code)
    assert 429 not in statuses and latest().code == "attempts_used"
    # the existing links keep their limit per token
    unknown = "/setup/" + "u" * 43 + "/"
    settings.CATALYST_THROTTLE_LINK_PER_CLIENT = 1000
    assert [Client().get(unknown).status_code for _ in range(11)] == [404] * 10 + [429]


def test_dy7_11_3_the_waiting_page_looks_less_often_and_then_stops(member):
    path = link(member)
    choose(path)
    for age, expected in ((0, "3"), (5, "6"), (20, "12"), (60, None)):
        MemberReset.objects.update(chosen_at=Now() - timedelta(seconds=age))
        text = page(path)[1]
        if expected:
            assert f'http-equiv="refresh" content="{expected}"' in text
            assert "This usually takes a few seconds." in text
        else:
            assert "http-equiv" not in text and "taking longer than usual" in text
            assert "open the link from our email again" in text
            assert "try to sign in with your new password" in text


def test_dy7_11_3_a_reset_link_and_a_first_credential_link_never_cross(
    member, monkeypatch
):
    path = link(member)
    first = Client().post(path, {"password": NEW, "confirm": NEW})
    assert first.status_code == 404 and latest().state == "sent"
    assert Client().post(path, {"action": "reveal"}).status_code == 404
    token = path.split("/")[2]
    assert member_reset.credentials.live_setup(token) is None
    assert member_reset.credentials.live_setup(token, link=True) is None
    assert choose("/setup/" + "f" * 43 + "/").status_code == 404


# --- the review findings -------------------------------------------------------------------------------------------


def later(monkeypatch, **delta):
    """Move the clock of `member_reset` alone."""
    monkeypatch.setattr(
        member_reset,
        "Now",
        lambda: ExpressionWrapper(
            Now() + Value(timedelta(**delta)), output_field=DateTimeField()
        ),
    )


@pytest.mark.parametrize("who", ["member", "stranger", "failure"])
def test_dy7_11_3_every_company_address_is_answered_no_sooner_than_the_floor(
    member, monkeypatch, who
):
    slept, clock = [], iter([100.0, 100.25])
    monkeypatch.setattr(
        views,
        "time",
        SimpleNamespace(monotonic=lambda: next(clock), sleep=slept.append),
        raising=False,
    )
    if who == "failure":

        def broken(address):
            raise RuntimeError("synthetic")

        monkeypatch.setattr(member_reset, "request_reset", broken)
    address = "stranger.typed@team.example.test" if who == "stranger" else ADDRESS
    assert ask(address).status_code == 303
    assert slept == [views.RESET_ANSWER_SECONDS - 0.25]
    assert views.RESET_ANSWER_SECONDS >= 1.0


def test_dy7_11_3_a_look_alike_letter_is_not_a_company_address(member, monkeypatch):
    looked = []
    monkeypatch.setattr(member_reset, "request_reset", looked.append)
    # dotless i, long s and the Kelvin sign, which `lower()` or the database's folding turn into ASCII letters
    for letter in ("\u0131", "\u017f", "\u212a"):
        address = f"ada.example{letter}@team.example.test"
        assert member_reset.company_address(address) == ""
        assert ask(address).status_code == 400
    assert not looked


def test_dy7_11_3_a_burst_of_different_addresses_from_one_client_is_refused(
    member, settings, monkeypatch
):
    settings.CATALYST_THROTTLE_INTAKE_PER_CLIENT = 2
    settings.CATALYST_THROTTLE_INTAKE_PER_ADDRESS = 100
    looked = []
    monkeypatch.setattr(member_reset, "request_reset", looked.append)
    statuses = [ask(f"guess{n}@team.example.test").status_code for n in range(3)]
    assert statuses == [303, 303, 429] and len(looked) == 2


def test_dy7_11_3_a_flood_from_many_clients_meets_one_ceiling_for_the_page(
    member, settings, monkeypatch, caplog
):
    """Each answer holds a web process for a second: many clients together close this page, not the whole site, and the
    log says so at a level that production writes."""
    settings.CATALYST_THROTTLE_LINK_PER_CLIENT = 2
    looked = []
    monkeypatch.setattr(member_reset, "request_reset", looked.append)

    def ask_from(client, address):
        return (
            Client(REMOTE_ADDR=f"203.0.113.{client}")
            .post(PAGE, {"address": address})
            .status_code
        )

    assert ask_from(1, "someone@elsewhere.example.test") == 400  # never counted
    statuses = [ask_from(n, f"guess{n}@team.example.test") for n in range(2, 5)]
    assert statuses == [303, 303, 429] and len(looked) == 2
    warned = [
        r.getMessage()
        for r in caplog.records
        if (r.name, r.levelname) == ("provisioning.views", "WARNING")
    ]
    assert warned == ["member reset: closed for everybody, page limit reached"]


def test_dy7_11_3_a_refusal_a_stranger_can_cause_alerts_only_once_it_has_waited(
    member, settings
):
    pause(member)
    ask()
    assert items().count() == 1
    report = system_health.provisioning_health()
    assert report["problem_items"] == 0
    assert "provisioning_problem" not in report["anomalies"]
    settings.CATALYST_HEALTH_PENDING_AGE_SECONDS = 0
    assert system_health.provisioning_health()["routine_items_overdue"] == 1


@pytest.mark.parametrize("outcome", ["expired", "rejected", "done"])
def test_dy7_11_3_a_choice_made_in_time_is_answered_after_the_link_ran_out(
    member, monkeypatch, outcome
):
    path = link(member)
    assert choose(path).status_code == 303

    def run_out():
        MemberReset.objects.update(expires_at=Now())

    if outcome == "expired":  # before the worker gets there
        run_out()
        assert "Changing your password" in page(path)[1]
        assert choose(path, OTHER).status_code == 409
    else:  # while the mail host is answering
        real = FakeMailHost.set_password

        def slow(self, domain, local_part, password):
            run_out()
            if outcome == "rejected":
                raise adapter.AdapterError("VALIDATION_ERROR", sent=True, status=400)
            return real(self, domain, local_part, password)

        monkeypatch.setattr(FakeMailHost, "set_password", slow)
    run_worker()
    status, text = page(path)
    assert status == 200 and (DONE if outcome == "done" else UNCHANGED) in text
    # for a short while only
    MemberReset.objects.update(
        expires_at=Now() - timedelta(hours=3), updated_at=Now() - timedelta(hours=2)
    )
    assert page(path)[0] == 404


def test_dy7_11_3_a_choice_that_outlived_its_link_is_told_so_after_a_new_request(
    member,
):
    path = link(member)
    choose(path)
    MemberReset.objects.update(expires_at=Now())
    ask()
    assert MemberReset.objects.order_by("pk").first().code == "expired"
    status, text = page(path)
    assert status == 200 and UNCHANGED in text


def test_dy7_11_3_a_second_request_while_the_first_mail_is_being_sent_keeps_it(
    member, monkeypatch
):
    real, during = member_reset.EmailMessage.send, []

    def send(message, *args, **kwargs):
        during.append(ask().status_code)
        return real(message, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(member_reset.EmailMessage, "send", send)
        path = link(member)
    run_worker()
    assert during == [303] and len(mail.outbox) == 1
    assert [r.state for r in MemberReset.objects.all()] == ["sent"]
    assert page(path)[0] == 200


def test_dy7_11_3_a_send_whose_worker_died_is_replaced(member, monkeypatch):
    def die(message, *args, **kwargs):
        raise Crash

    ask()
    with monkeypatch.context() as patched:
        patched.setattr(member_reset.EmailMessage, "send", die)
        with pytest.raises(Crash):
            run_worker()
    expire_lease()
    ask()
    assert [r.state for r in MemberReset.objects.order_by("pk")] == [
        "superseded",
        "pending",
    ]


@pytest.mark.parametrize("live", ["pending", "send_unknown"])
def test_dy7_11_3_a_restore_ends_a_reset_that_was_not_sent(member, monkeypatch, live):
    ask()
    if live == "send_unknown":

        def die(message, *args, **kwargs):
            raise Crash

        with monkeypatch.context() as patched:
            patched.setattr(member_reset.EmailMessage, "send", die)
            with pytest.raises(Crash):
                run_worker()
        expire_lease()
    assert latest().state == live
    report = {}
    with transaction.atomic():
        post_restore.close_outstanding_links(report)
    assert report["member_resets_closed"] == 1
    run_worker()
    assert latest().state == "superseded" and not mail.outbox and not items()


def test_dy7_11_3_the_restore_review_leaves_no_owner_item_for_a_reset(
    member, monkeypatch
):
    path = link(member)
    choose(path)
    crash_during_change(monkeypatch)  # one action running
    place_restore_hold()
    result, report = run_review()
    assert result.returncode == 0, result.stderr
    assert report["member_reset_actions_cancelled"] == 1
    assert report["outward_actions_made_uncertain"] == 0
    action = PendingAction.objects.get(kind="member_reset_set")
    assert (action.status, action.last_error) == ("cancelled", "restore")
    assert not StaffItem.objects.filter(dedupe_key__startswith="action:member_reset")
    assert latest().state == "set_unknown"


def test_dy7_11_3_closing_a_paused_case_cancels_the_send_it_was_holding(member):
    ask()
    pause(member)
    close(member)
    action = PendingAction.objects.get(kind="member_reset_send")
    assert (action.status, action.last_error) == ("cancelled", "application_closed")
    assert latest().state == "superseded"


@pytest.mark.parametrize(
    ("change", "code"), [("pause", "paused"), ("closure", "not_active")]
)
def test_dy7_11_3_a_case_that_moved_on_during_the_mailbox_read_is_not_changed(
    member, monkeypatch, change, code
):
    path = link(member)
    choose(path)
    real, done = FakeMailHost.read, []

    def slow_read(self, domain, local_part):
        mailbox = real(self, domain, local_part)
        if not done:
            done.append(True)
            break_case(member, change)
        return mailbox

    FakeMailHost.calls.clear()
    with monkeypatch.context() as patched:
        patched.setattr(FakeMailHost, "read", slow_read)
        run_worker()
    assert FakeMailHost.current_passwords[BOX] != NEW
    assert change == "closure" or not host_calls()
    assert (latest().state, latest().code) == ("failed", code)
    assert items().count() == (1 if change == "pause" else 0)


def test_dy7_11_3_a_result_that_arrives_after_the_reset_was_settled_writes_nothing(
    member, monkeypatch
):
    """The host answers only after revocation has given up waiting and recorded the change as unknown."""
    path = link(member)
    choose(path)
    real, gave_up = FakeMailHost.set_password, []

    def slow(self, domain, local_part, password):
        if not gave_up:
            gave_up.append(True)
            close(member)
            MemberReset.objects.update(set_started_at=Now() - timedelta(hours=1))
            run_worker()  # revocation: the reset times out, then the mailbox is rotated
        return real(self, domain, local_part, password)

    monkeypatch.setattr(FakeMailHost, "set_password", slow)
    run_worker()
    assert (latest().state, latest().code) == ("set_unknown", "timed_out")
    assert not events("member_reset_completed") and items().count() == 1
    # the late result was discarded by the service, not bounced off the database's final-state rule
    assert PendingAction.objects.get(kind="member_reset_set").status == "done"


def move_address(member, new="ada.new@example.test"):
    """A confirmed two-sided address change: the case's verified address is now `new`."""
    with transaction.atomic():
        verified, challenge = (
            address_change._freeze(member.app, to, "Synthetic", "Synthetic")
            for to in ("ada@example.test", new)
        )
        held = InboundMessage.objects.create(
            mailbox_ref="synthetic-mailbox",
            from_address=new,
            from_normalized=new,
            size=1,
            original_sha256=uuid4().hex * 2,
            application=member.app,
        )
        AddressChange.objects.create(
            application=member.app,
            held_message=held,
            verified_request=verified,
            new_address_challenge=challenge,
            new_address=new,
            state="confirmed",
            verified_confirmed_at=Now(),
            new_confirmed_at=Now(),
            resolved_at=Now(),
            expires_at=Now() + timedelta(days=1),
        )
        PendingAction.objects.filter(status="queued", kind__startswith="send_").update(
            status="cancelled", completed_at=Now()
        )
    assert member_reset.verified_address(member.app) == new


def test_dy7_11_3_a_link_in_the_old_inbox_does_nothing_after_the_address_moved(member):
    path = link(member)
    move_address(member)
    assert page(path)[0] == 404 and choose(path).status_code == 404
    run_worker()
    assert not FakeMailHost.calls and latest().state == "sent"


def test_dy7_11_3_an_address_moved_after_the_choice_stops_the_change(member):
    path = link(member)
    choose(path)
    move_address(member)
    run_worker()
    assert (latest().state, latest().code) == ("failed", "recipient_changed")
    assert not FakeMailHost.calls


def test_dy7_11_3_an_address_moved_before_the_send_stops_the_mail(member):
    ask()
    move_address(member)
    run_worker()
    assert (latest().state, latest().code) == ("failed", "recipient_changed")
    assert not [m for m in mail.outbox if m.subject == member_reset.SUBJECT]


@pytest.mark.parametrize("stage", ["provisioning", "agreements"])
def test_dy7_11_3_a_case_not_yet_active_gets_nothing_though_its_mailbox_is(
    member, stage
):
    path = link(member)
    Application.objects.filter(pk=member.app.pk).update(stage=stage)
    app = Application.objects.get(pk=member.app.pk)
    mail.outbox.clear()
    with transaction.atomic():
        assert member_reset.reset_problem(app, member.request) == "not_active"
        assert (
            onboarding_guard.problem(app, member_reset.EFFECT)
            == onboarding_guard.RESET_NOT_MEMBER
        )
    assert page(path)[0] == 404 and choose(path).status_code == 404
    MemberReset.objects.filter(state="sent").update(state="superseded")
    assert ask().status_code == 303
    run_worker()
    assert MemberReset.objects.count() == 1 and not mail.outbox and not items()
    assert not FakeMailHost.calls


def test_dy7_11_3_every_refusal_reason_fires(member, monkeypatch):
    app, request = member.app, member.request

    def fresh():
        return (
            Application.objects.get(pk=app.pk),
            ProvisioningRequest.objects.select_related("reservation").get(
                pk=request.pk
            ),
        )

    def fake_message():  # deferred keys, never committed: each case is rolled back
        return dict(held_message_id=987654, verified_request_id=987654)

    def event(kind, data):
        app.events.create(kind=kind, actor_type="system", actor_ref="t", data=data)

    requests = ProvisioningRequest.objects.filter(pk=request.pk)
    cases = {
        "stage": (
            "not_active",
            lambda: Application.objects.filter(pk=app.pk).update(stage="provisioning"),
        ),
        "request_status": (
            "no_active_mailbox",
            lambda: requests.update(status="stopped"),
        ),
        "stop_requested": (
            "application_stopped",
            lambda: requests.update(stop_requested_at=Now()),
        ),
        "stopped_event": (
            "application_stopped",
            lambda: event(completion.STOPPED_EVENT, {}),
        ),
        "revocation": (
            "application_stopped",
            lambda: AccessRevocation.objects.create(request=request, kind="sessions"),
        ),
        "pause": ("paused", lambda: pause(member)),
        "identity": (
            "identity_held",
            lambda: open_item("identity_conflict", "synthetic:i", application=app),
        ),
        "retention": (
            "address_changing",
            lambda: AddressRetention.objects.create(
                application=app,
                approval_ref="synthetic",
                held_messages=[],
                held_sha256="0" * 64,
                evidence={},
                other_challenge_id=987654,
                other_address="ada.new@example.test",
                expires_at=Now() + timedelta(days=1),
                **fake_message(),
            ),
        ),
        "withdrawal": (
            "address_changing",
            lambda: WithdrawalConfirmation.objects.create(
                application=app, recipient="ada@example.test", requested_by="t"
            ),
        ),
        "unverified": (
            "no_private_address",
            lambda: Application.objects.filter(pk=app.pk).update(
                contact_verified_at=None
            ),
        ),
        "company_address": (
            "no_private_address",
            lambda: AddressChange.objects.create(
                application=app,
                new_address_challenge_id=987654,
                new_address="ada.other@team.example.test",
                state="confirmed",
                verified_confirmed_at=Now(),
                new_confirmed_at=Now(),
                resolved_at=Now(),
                expires_at=Now() + timedelta(days=1),
                **fake_message(),
            ),
        ),
        "bounce": (
            "hard_bounce_open",
            lambda: open_item("hard_bounce", "synthetic:b", application=app),
        ),
        "foreign": (
            "mailbox_not_proven",
            lambda: ProvisioningEvidence.objects.create(
                request=request,
                kind=ProvisioningEvidence.Kind.STAFF_CONFIRMED,
                actor_ref="user:1",
                note="synthetic",
                facts={"decision": "conflict"},
            ),
        ),
        "settled_absent": (
            "mailbox_not_proven",
            lambda: event(
                RECONCILED,
                {"request": str(request.public_id), "decision": "absent"},
            ),
        ),
    }
    with transaction.atomic():
        assert member_reset.reset_problem(*fresh()) == ""
    for name, (expected, apply) in cases.items():
        with transaction.atomic():
            apply()
            assert member_reset.reset_problem(*fresh()) == expected, name
            transaction.set_rollback(True)
    with (
        transaction.atomic()
    ):  # handed to a successor: a request cannot supersede itself, so it is not saved
        application, moved = fresh()
        successor = ProvisioningRequest(pk=987654, public_id=uuid4())
        moved.superseded_by = successor
        event(
            RECONCILED,
            {"request": str(request.public_id), "successor": str(successor.public_id)},
        )
        assert member_reset.reset_problem(application, moved) == "mailbox_not_proven"
        transaction.set_rollback(True)
    with monkeypatch.context() as patched:  # no record can take a proof away
        patched.setattr(closure, "proven_ours", lambda request: False)
        assert member_reset.reset_problem(*fresh()) == "mailbox_not_proven"
    with monkeypatch.context() as patched:
        patched.setattr(authority, "system_permitted", lambda action: False)
        assert member_reset.reset_problem(*fresh()) == "outside_authority"
    assert member_reset.reset_problem(*fresh()) == ""
    support.place_restore_hold()
    assert member_reset.reset_problem(*fresh()) == "paused"


def test_dy7_11_3_the_link_lasts_a_day_and_another_is_sent_only_after_15_minutes(
    member, monkeypatch
):
    link(member)
    left = latest().expires_at - timezone.now()
    assert timedelta(hours=23, minutes=59) < left <= timedelta(hours=24, minutes=1)
    later(monkeypatch, minutes=14)
    ask()
    assert MemberReset.objects.count() == 1
    later(monkeypatch, minutes=16)
    ask()
    assert MemberReset.objects.count() == 2


@pytest.mark.parametrize(("minutes", "state"), [(59, "sent"), (61, "superseded")])
def test_dy7_11_3_a_request_is_good_for_one_hour(member, monkeypatch, minutes, state):
    ask()
    later(monkeypatch, minutes=minutes)
    run_worker()
    assert latest().state == state and len(mail.outbox) == (state == "sent")


@pytest.mark.parametrize(("minutes", "state"), [(14, "done"), (16, "failed")])
def test_dy7_11_3_a_choice_is_good_for_15_minutes(member, minutes, state):
    choose(link(member))
    MemberReset.objects.update(chosen_at=Now() - timedelta(minutes=minutes))
    run_worker()
    assert latest().state == state and len(host_calls()) == (state == "done")


def test_dy7_11_3_the_action_is_bobs_delegated_system_run():
    assert authority.tier("reset_member_password") == authority.Tier.DELEGATED
    assert (
        authority.ACTIONS["reset_member_password"][1] == "O" and "O" in authority.LIVE
    )
    assert authority.system_actor("reset_member_password") == "agent:bob:member_reset"
    run = authority.SYSTEM_RUNS["reset_member_password"]
    assert run.kind == member_reset.SEND
    assert settings.CATALYST_ACTION_HANDLERS[run.kind]


# --- bbl.25.25: a member of the first generation who was never asked to confirm a private address --------------------

ENVELOPE = "synthetic-envelope-ua"


def fingerprint(address):
    return hashlib.sha256(address.encode()).hexdigest()


def imported_record(member, table, v1_id, data, attached=True):
    """A row as the owner-run import writes it. The application's own login may not (the test below)."""
    member.env.committed.connect("owner", autocommit=True).execute(
        "INSERT INTO firstgen_importedrecord (v1_table, v1_id, kind, message_id, target, data, run_ref, application_id)"
        " VALUES (%s, %s, %s, '', '', %s, %s, %s)",
        [
            table,
            v1_id,
            table,
            json.dumps(data),
            str(uuid4()),
            member.app.pk if attached else None,
        ],
    )


def on_file(member, address):
    """Another address on the case. Only the owner's login can do that; the application's cannot (the last test)."""
    member.env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET email = %s WHERE id = %s",
        [address, member.app.pk],
    )
    return Application.objects.get(pk=member.app.pk)


def signed_in_the_first_generation(member, address="ada@example.test", **changes):
    """No confirmed address, and the records of a User Agreement that `address` signed. `changes` breaks one of them."""
    Application.objects.filter(pk=member.app.pk).update(contact_verified_at=None)
    agreement = {
        "document_type": "user_agreement",
        "status": "archived",
        "provider_ref": ENVELOPE,
    }
    imported_record(member, "agreement", "ua", agreement | changes.get("agreement", {}))
    imported_record(
        member,
        "ua_details_capture",
        changes.get("envelope", ENVELOPE),
        {
            "outcome": "service_details",
            "signer_email_sha256": changes.get("digest", fingerprint(address)),
        },
        attached=changes.get("attached", True),
    )


def test_bbl_25_25_a_first_generation_member_gets_the_link_where_the_agreement_was_signed(
    member,
):
    signed_in_the_first_generation(member)
    path = link(member)
    assert mail.outbox[-1].to == ["ada@example.test"] == [latest().recipient]
    assert events("member_reset_requested").get().data["address"] == "signed_agreement"
    assert page(path)[0] == 200 and choose(path).status_code == 303
    run_worker()
    assert latest().state == "done" and host_calls() == [("set_password", *BOX)]
    assert FakeMailHost.current_passwords[BOX] == NEW
    # It proves where one link may go and nothing else: no other mail may use it, and the case is as it was.
    app = Application.objects.get(pk=member.app.pk)
    assert app.contact_verified_at is None and app.stage == "active"
    assert member_reset.verified_address(app) is None
    assert not items() and not events("contact_verified").filter(
        occurred_at__gt=latest().created_at
    )


def test_bbl_25_25_a_confirmed_address_is_used_and_said_to_be_one(member):
    imported_record(
        member,
        "agreement",
        "ua",
        {
            "document_type": "user_agreement",
            "status": "archived",
            "provider_ref": ENVELOPE,
        },
    )
    imported_record(
        member,
        "ua_details_capture",
        ENVELOPE,
        {"signer_email_sha256": fingerprint("ada@example.test")},
    )
    # The confirmed contact alone replaces the proof, before any change of address.
    assert signed_address(Application.objects.get(pk=member.app.pk)) == ""
    move_address(member)  # confirmed here, later than the signature
    app = Application.objects.get(pk=member.app.pk)
    assert signed_address(app) == "" and link(member)
    assert latest().recipient == "ada.new@example.test"
    assert events("member_reset_requested").get().data["address"] == "confirmed"
    # And so does the confirmed change alone: the address on file is still the one that signed.
    Application.objects.filter(pk=member.app.pk).update(contact_verified_at=None)
    app = Application.objects.get(pk=member.app.pk)
    assert app.email == "ada@example.test" and signed_address(app) == ""


@pytest.mark.parametrize(
    "changes",
    [
        {"digest": fingerprint("somebody.else@example.test")},
        {"digest": None},
        {"envelope": "another-envelope"},
        {"attached": False},
        {"agreement": {"status": "sent"}},
        {"agreement": {"document_type": "nda"}},
        {"agreement": {"provider_ref": None}},
    ],
    ids=[
        "another-signer",
        "no-signer-recorded",
        "another-envelope",
        "a-capture-of-no-case",
        "not-completed",
        "only-the-nda",
        "no-envelope-recorded",
    ],
)
def test_bbl_25_25_without_the_whole_proof_there_is_no_link_and_one_item(
    member, changes
):
    signed_in_the_first_generation(member, **changes)
    ask()
    run_worker()
    assert signed_address(Application.objects.get(pk=member.app.pk)) == ""
    assert not MemberReset.objects.exists() and not mail.outbox
    assert events("member_reset_refused").get().data["reason"] == "no_private_address"
    assert items().count() == 1


def test_bbl_25_25_the_address_counts_as_typed_or_in_lower_case_and_never_in_the_company_domain(
    member,
):
    signed_in_the_first_generation(member)
    assert signed_address(on_file(member, "Ada@Example.test")) == "Ada@Example.test"
    assert signed_address(on_file(member, "ada.example@example.test")) == ""
    typed, company = "Ada.Other@Example.test", "ada.other@team.example.test"
    for envelope, signer in (("second", typed), ("third", company)):
        imported_record(
            member,
            "agreement",
            f"ua-{envelope}",
            {
                "document_type": "user_agreement",
                "status": "completed",
                "provider_ref": envelope,
            },
        )
        imported_record(
            member,
            "ua_details_capture",
            envelope,
            {"signer_email_sha256": fingerprint(signer)},
        )
    # The signing service kept this one as it was typed.
    assert signed_address(on_file(member, typed)) == typed
    app = on_file(member, company)
    assert signed_address(app) == company
    with transaction.atomic():
        assert member_reset.reset_problem(app, member.request) == "no_private_address"


def test_bbl_25_25_the_link_ends_when_the_address_on_file_is_no_longer_the_signers(
    member,
):
    signed_in_the_first_generation(member)
    path = link(member)
    on_file(member, "ada.new@example.test")
    assert page(path)[0] == 404 and choose(path).status_code == 404
    run_worker()
    assert not FakeMailHost.calls and latest().state == "sent"


def test_bbl_25_25_the_application_can_write_neither_the_proof_nor_the_address(member):
    """The proof rests on records that only the owner's import writes and that nobody can change, and on the address on
    file, which no login of the application can change."""
    row = dict(
        v1_table="ua_details_capture",
        v1_id=ENVELOPE,
        kind="ua_details_capture",
        application=member.app,
        data={"signer_email_sha256": fingerprint("intruder@example.test")},
        run_ref=uuid4(),
    )
    with pytest.raises(DatabaseError), transaction.atomic():
        ImportedRecord.objects.create(**row)
    signed_in_the_first_generation(member)
    with pytest.raises(DatabaseError), transaction.atomic():
        ImportedRecord.objects.filter(v1_id=ENVELOPE).update(data=row["data"])
    with pytest.raises(DatabaseError), transaction.atomic():
        Application.objects.filter(pk=member.app.pk).update(
            email="intruder@example.test"
        )
    owner = member.env.committed.connect("owner", autocommit=True)
    with pytest.raises(PsycopgError):
        owner.execute(
            "UPDATE firstgen_importedrecord SET data = %s WHERE v1_id = %s",
            [json.dumps(row["data"]), ENVELOPE],
        )
