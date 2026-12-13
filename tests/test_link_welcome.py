"""bbl.14.3: the worker round for a `one_time_link` series. The round is the proven one (a generated password set at the
mail host and proved by an IMAP login), but the welcome carries a one-time link and the password is sealed for the
reveal page. Synthetic only: `.test` addresses, invented passwords and keys, the stubbed mail host and a scripted IMAP
server on loopback.

Nothing here selects the mode in a running process: the start-up guard and `credentials.open_setup` still refuse it until
the reveal page exists (bbl.14.4). The `link` fixture lifts only the opener's refusal, by naming the link mode as the
worker mode the opener accepts, so that the real opener, the real worker round and the real result write run together.
"""

import hashlib
import json
import logging
import re
from datetime import timedelta

import pytest
from django.core import mail
from django.db.models.functions import Now

from agreements import keystore
from applications.models import Application
from correspondence import outbound
from correspondence.models import (
    ApprovedMessage,
    MessageTemplate,
    MessageTemplateVersion,
    StaffItem,
)
from correspondence.rendering import canonical_digest, version_digest
from correspondence.roles import TEMPLATE_OWNER
from provisioning import core, credentials, password_welcome, reveal
from provisioning.models import CredentialSetup, ProvisioningRequest
from tests.test_outbound import staff
from tests.test_parity_mxroute import (  # noqa: F401  (fixtures and helpers)
    DOMAIN,
    KEY_VALUE,
    approved,
    due_now,
    mx,
    nowhere_in_the_database,
    otp,
    password_template,
    setups,
    welcome_action,
)
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    c,
    d,
    ev,
    g,
    h,
    k,
    p2,
    run_worker,
    tls,
)
from tests.test_source_role import source_grants  # noqa: F401  (fixture)
from workflow import journal
from workflow.models import PendingAction

WRAPPING = "ab" * 31 + "cd"  # 64 lower-case hex, synthetic
DEFAULT = ("display_name", "mailbox_address", "link")
LINK_URL = re.compile(r"http://catalyst\.example\.test/setup/([A-Za-z0-9_-]{43})/")


def link_template(env, variables=DEFAULT, body=None, html="", approve=True):
    """A synthetic, approved version of the secret-bearing link welcome (the wording is the owner's, not this file's)."""
    template, _ = MessageTemplate.objects.get_or_create(
        key=password_welcome.LINK_TEMPLATE,
        defaults={"purpose": "synthetic", "secret_bearing": True},
    )
    if body is None:
        body = "Hello $display_name,\n\n" + "".join(
            f"{name}: ${name}\n" for name in variables if name != "display_name"
        )
    subject = "Your mailbox link"
    version = MessageTemplateVersion.objects.create(
        template=template,
        version=template.versions.count() + 1,
        subject=subject,
        body_text=body,
        body_html=html,
        variables=list(variables),
        secret_bearing=True,
        content_sha256=version_digest(subject, body, html)
        if html
        else canonical_digest(subject, body),
    )
    if approve:
        outbound.approve_template_version(
            version.pk, staff(env, f"link-owner-{version.version}", TEMPLATE_OWNER)
        )
    return version


@pytest.fixture
def link(otp, settings, monkeypatch):
    """`otp` with the custody wrapping key and the opener lifted to accept the link mode (see the module docstring)."""
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        settings.CATALYST_CUSTODY_WRAPPING_KEY or WRAPPING
    )  # the agreements' custody already needs one
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    monkeypatch.setattr(credentials, "ONE_TIME_PASSWORD", "one_time_link")
    return otp


def host_calls(env):
    return [m for m, _ in env.stub.calls]


def the_series(request):
    return CredentialSetup.objects.get(request=request)


def sealed(row):
    value = (
        CredentialSetup.objects.filter(pk=row.pk)
        .values_list("reveal_ciphertext", flat=True)
        .get()
    )
    return None if value is None else bytes(value)


def refused_without_a_provider_call(env, app, request, reason):
    assert setups(request) == [("one_time_link", "cancelled")]
    assert the_series(request).set_attempts == 0  # no round was counted
    assert "PATCH" not in host_calls(env) and env.imap.logins == 0
    assert (
        app.events.filter(
            kind="provisioning_welcome_password_refused", data__reason=reason
        ).count()
        == 1
    )
    assert (
        StaffItem.objects.filter(
            application=app, reason_code=credentials.ITEM_SETUP, status="open"
        ).count()
        == 1
    )
    assert sealed(the_series(request)) is None
    assert Application.objects.get(pk=app.pk).stage == "provisioning"


# --- the round --------------------------------------------------------------------------------------------------


def test_bbl143_the_link_round_sets_checks_by_imap_then_mails_a_link_not_the_password(
    link, monkeypatch, caplog
):
    caplog.set_level(logging.DEBUG)
    link_template(link)
    app, request = approved(link, monkeypatch)
    before = len(mail.outbox)
    run_worker()
    assert host_calls(link) == ["GET", "POST", "GET", "PATCH"]
    assert link.imap.logins == 1
    password = link.stub.passwords_seen[-1]
    assert link.stub.mailboxes[(DOMAIN, "ada.example")]["current_password"] == password
    assert len(mail.outbox) == before + 1
    welcome = mail.outbox[-1]
    assert (
        welcome.to == ["ada@example.test"] and not welcome.cc and not welcome.bcc
    )  # the verified personal address only
    found = LINK_URL.findall(welcome.body)
    assert len(found) == 1
    token = found[0]
    assert password not in welcome.body and password not in welcome.subject
    assert f"mailbox_address: ada.example@{DOMAIN}" in welcome.body

    row = the_series(request)
    assert setups(request) == [("one_time_link", "invited")]
    assert row.token_sha256 == hashlib.sha256(token.encode()).hexdigest()
    assert (
        reveal.open_sealed(
            sealed(row),
            token=token,
            public_id=row.public_id,
            token_sha256=row.token_sha256,
        )
        == password
    )  # the sealed password opens with the emailed token and nothing else
    lifetime = timedelta(seconds=86400)
    assert CredentialSetup.objects.filter(
        pk=row.pk,
        expires_at__gt=Now() + lifetime - timedelta(seconds=300),
        expires_at__lte=Now() + lifetime,
    ).exists()
    expire = PendingAction.objects.get(
        kind=credentials.SWEEP,
        idempotency_key=f"setup_expire:{row.public_id}:0",  # gitleaks:allow (a synthetic action reference)
    )
    assert expire.status == "queued"
    assert PendingAction.objects.filter(
        pk=expire.pk, due_at__gt=Now() + lifetime - timedelta(seconds=300)
    ).exists()
    sent = app.events.get(kind="provisioning_welcome_password_sent")
    assert sent.data == {
        "request": str(request.public_id),
        "series": 0,
        "delivery": "link",
        "armed": True,
    }
    request.refresh_from_db()
    assert (
        request.status == "setup_pending"
        and Application.objects.get(pk=app.pk).stage == "provisioning"
    )  # the member becomes active when the link is opened, not on send
    assert not ApprovedMessage.objects.filter(kind="welcome").exists()
    assert (
        PendingAction.objects.filter(kind=credentials.INVITE).count() == 0
    )  # no set-your-own link either
    action = welcome_action()
    assert (action.status, action.last_error) == ("done", "")

    for secret in (password, token, welcome.body):
        assert secret not in caplog.text
    assert KEY_VALUE not in caplog.text
    for secret in (password, token):
        nowhere_in_the_database(secret)
        assert secret not in json.dumps(
            [entry.data for entry in journal.read()], default=str
        )
        for event in app.events.all():
            assert secret not in json.dumps(event.data, default=str)
        for queued in PendingAction.objects.all():
            assert secret not in json.dumps(
                [queued.idempotency_key, queued.last_error, queued.input_ref]
            )


def test_bbl143_an_html_link_welcome_places_the_link_in_the_href_and_never_the_password(
    link, monkeypatch
):
    link_template(
        link,
        html='<p>Hello $display_name, <a href="$link">open your mailbox details</a></p>',
    )
    app, request = approved(link, monkeypatch)
    run_worker()
    password = link.stub.passwords_seen[-1]
    welcome = mail.outbox[-1]
    (page, kind) = welcome.alternatives[0]
    assert kind == "text/html"
    token = LINK_URL.search(welcome.body).group(1)
    assert f'href="http://catalyst.example.test/setup/{token}/"' in page
    assert password not in page and password not in welcome.body
    assert setups(request) == [("one_time_link", "invited")]


def test_bbl143_each_new_round_sets_a_new_password_and_mints_a_new_token(
    link, monkeypatch, settings
):
    """A second link series (the owner's reissue arrives in bbl.14.5) never reuses the first one's password or token."""
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 2
    link_template(link)
    link.imap.login_reply = "NO"
    app, request = approved(link, monkeypatch)
    run_worker()
    assert setups(request) == [("one_time_link", "superseded")] * 2
    first, second = link.stub.passwords_seen[-2:]
    assert first != second and link.imap.logins == 2
    assert not mail.outbox or all("/setup/" not in m.body for m in mail.outbox)


# --- the refusals before any provider call ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("make", "reason"),
    [
        (lambda env: None, "no_approved_link_welcome_template"),
        (
            lambda env: password_template(env),
            "no_approved_link_welcome_template",
        ),  # an approved password welcome never stands in for the link welcome
        (
            lambda env: link_template(
                env, variables=("display_name", "mailbox_address")
            ),
            "welcome_template_lacks_link",
        ),
        (
            lambda env: link_template(
                env, variables=("display_name", "link", "password")
            ),
            "welcome_template_declares_password",
        ),
        (
            lambda env: link_template(
                env,
                body="Hello $display_name, see $mailbox_address",
            ),
            "welcome_template_link_unused",
        ),
    ],
)
def test_bbl143_a_link_template_that_cannot_carry_the_link_cancels_the_series_before_any_provider_call(
    link, monkeypatch, make, reason
):
    make(link)
    app, request = approved(link, monkeypatch)
    before = len(mail.outbox)
    run_worker()
    refused_without_a_provider_call(link, app, request, reason)
    assert len(mail.outbox) == before


def test_bbl143_a_link_that_is_not_https_outside_test_and_development_burns_nothing(
    link, monkeypatch, settings
):
    link_template(link)
    app, request = approved(link, monkeypatch)
    settings.CATALYST_PUBLIC_BASE_URL = "ftp://catalyst.example.test"
    before = len(mail.outbox)
    run_worker()
    refused_without_a_provider_call(link, app, request, "link_scheme_refused")
    assert len(mail.outbox) == before


def lose_the_key(monkeypatch):
    """The custody wrapping key becomes unreadable after the worker started (its start-up guard already passed)."""

    def unreadable():
        raise keystore.KeyStoreError("wrapping_key_missing")

    monkeypatch.setattr(keystore, "wrapping_key", unreadable)


def test_bbl143_an_unavailable_custody_key_cancels_before_the_password_is_set(
    link, monkeypatch
):
    link_template(link)
    app, request = approved(link, monkeypatch)
    lose_the_key(monkeypatch)
    before = len(mail.outbox)
    run_worker()
    refused_without_a_provider_call(link, app, request, "link_reveal_key_unavailable")
    assert len(mail.outbox) == before


def test_bbl143_a_key_lost_after_the_check_still_refuses_before_the_host_is_touched(
    link, monkeypatch, settings
):
    """The check transaction's preparation is a convenience; the exchange prepares again before `set_password`, so a key
    that vanishes in between strands no mailbox whose password nobody can see."""
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 1
    link_template(link)
    monkeypatch.setattr(
        password_welcome.SendPasswordWelcome,
        "_link_preflight",
        staticmethod(lambda *args: ""),
    )
    app, request = approved(link, monkeypatch)
    lose_the_key(monkeypatch)
    before = len(mail.outbox)
    run_worker()
    assert "PATCH" not in host_calls(link) and link.imap.logins == 0
    assert len(mail.outbox) == before
    assert setups(request) == [("one_time_link", "superseded")]
    assert app.events.filter(
        kind="provisioning_setup_superseded", data__code="link_reveal_key_unavailable"
    ).exists()
    assert sealed(the_series(request)) is None
    assert StaffItem.objects.filter(
        application=app, reason_code=credentials.ITEM_SETUP, status="open"
    ).exists()


# --- rounds that end before the link is armed -------------------------------------------------------------------


@pytest.mark.parametrize("fault", ["login_refused", "send_uncertain"])
def test_bbl143_a_failed_proof_or_an_uncertain_send_arms_nothing_and_never_replays(
    link, monkeypatch, settings, fault
):
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 1
    link_template(link)
    if fault == "login_refused":
        link.imap.login_reply = "NO"
    else:

        class Unanswered(password_welcome.EmailMultiAlternatives):
            def send(self, fail_silently=False):
                raise ConnectionError("synthetic: the sink did not answer")

        monkeypatch.setattr(password_welcome, "EmailMultiAlternatives", Unanswered)
    app, request = approved(link, monkeypatch)
    before = len(mail.outbox)
    run_worker()
    row = the_series(request)
    assert setups(request) == [("one_time_link", "superseded")]
    assert row.token_sha256 == "" and sealed(row) is None and row.expires_at is None
    assert (
        host_calls(link).count("PATCH") == 1
    )  # one password, set once, never replayed
    assert len(mail.outbox) == before
    assert not PendingAction.objects.filter(
        idempotency_key__startswith="setup_expire:"
    ).exists()
    assert StaffItem.objects.filter(
        application=app, reason_code=credentials.ITEM_SETUP, status="open"
    ).exists()
    assert not app.events.filter(kind="provisioning_welcome_password_sent").exists()


@pytest.mark.parametrize(
    "stop", ["stop_requested", "status_moved_on", "case_left_provisioning"]
)
def test_bbl143_a_stop_that_lands_before_the_result_cancels_the_series_and_stores_no_ciphertext(
    link, monkeypatch, stop
):
    link_template(link)
    app, request = approved(link, monkeypatch)

    class StoppedWhileSending(password_welcome.EmailMultiAlternatives):
        def send(self, fail_silently=False):
            if stop == "case_left_provisioning":
                Application.objects.filter(pk=app.pk).update(stage="withdrawn")
            else:
                changes = (
                    {"stop_requested_at": Now()}
                    if stop == "stop_requested"
                    else {"status": "stopped"}
                )
                ProvisioningRequest.objects.filter(application=app).update(**changes)
            return super().send(fail_silently)

    monkeypatch.setattr(password_welcome, "EmailMultiAlternatives", StoppedWhileSending)
    before = len(mail.outbox)
    run_worker()
    row = the_series(request)
    assert setups(request) == [("one_time_link", "cancelled")]
    assert row.token_sha256 == "" and sealed(row) is None and row.expires_at is None
    assert (
        len(mail.outbox) == before + 1
    )  # the welcome had gone; it is recorded, never replayed
    sent = app.events.get(kind="provisioning_welcome_password_sent")
    assert sent.data["armed"] is False and sent.data["delivery"] == "link"
    assert not PendingAction.objects.filter(
        idempotency_key__startswith="setup_expire:"
    ).exists()
    assert (welcome_action().status, welcome_action().last_error) == ("done", "")
    # A deliberate stop has its own handling; any other way the case moved on leaves staff an item, because the
    # mailbox's password is set and nobody holds it.
    items = StaffItem.objects.filter(
        application=app, reason_code=credentials.ITEM_SETUP, status="open"
    )
    assert items.count() == (0 if stop == "stop_requested" else 1)
    expected_stage = "withdrawn" if stop == "case_left_provisioning" else "provisioning"
    assert Application.objects.get(pk=app.pk).stage == expected_stage


# --- modes ------------------------------------------------------------------------------------------------------


def test_bbl143_a_link_series_finishes_as_a_link_series_after_the_setting_changes(
    link, monkeypatch, settings
):
    """The mode is fixed on the row: switching the setting back mid-flight leaves the open link series a link series, and
    a series the setting opens afterwards is that setting's mode."""
    link_template(link)
    password_template(link)
    enqueue = core.enqueue
    monkeypatch.setattr(
        core,
        "enqueue",
        lambda kind, request, key, **kw: enqueue(
            kind,
            request,
            key,
            **(
                {**kw, "due_in": timedelta(days=1)}
                if kind == credentials.OTP_WELCOME
                else kw
            ),
        ),
    )
    app, request = approved(link, monkeypatch)
    run_worker()
    monkeypatch.setattr(core, "enqueue", enqueue)
    assert setups(request) == [("one_time_link", "invitation_pending")]
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_password"
    monkeypatch.setattr(
        credentials, "ONE_TIME_PASSWORD", "one_time_password"
    )  # the shipped opener again
    due_now(welcome_action())
    run_worker()
    assert setups(request) == [("one_time_link", "invited")]
    welcome = mail.outbox[-1]
    assert (
        LINK_URL.search(welcome.body)
        and link.stub.passwords_seen[-1] not in welcome.body
    )


def test_bbl143_a_set_your_own_series_never_takes_the_worker_welcome(
    link, monkeypatch, settings
):
    link_template(link)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "set_your_own"
    monkeypatch.setattr(
        credentials, "ONE_TIME_PASSWORD", "one_time_password"
    )  # the shipped opener
    from tests.test_credentials import welcome_template

    welcome_template(link)
    app, request = approved(link, monkeypatch)
    run_worker()
    row = the_series(request)
    assert (row.mode, row.state) == ("set_your_own", "invited")
    calls = len(link.stub.calls)
    core.enqueue(credentials.OTP_WELCOME, request, f"otp_welcome:{row.public_id}:9")
    run_worker()
    action = PendingAction.objects.get(
        kind=credentials.OTP_WELCOME,
        idempotency_key=f"otp_welcome:{row.public_id}:9",  # gitleaks:allow (a synthetic action reference)
    )
    assert (action.status, action.last_error) == ("done", "nothing_to_send")
    assert len(link.stub.calls) == calls


# --- the rest of the pipeline sees a link series ----------------------------------------------------------------


def reveal_and_activate(env, app, request):
    """What the reveal page (bbl.14.4) will do, written the way its trigger allows: the series completes, the request is
    ready, and activation is queued."""
    row = the_series(request)
    CredentialSetup.objects.filter(pk=row.pk).update(
        state="completed", completed_at=Now(), revealed_at=Now()
    )
    core.set_status(request, "setup_complete")
    core.enqueue(credentials.ACTIVATE, request, f"activate:{request.public_id}")
    run_worker()


def test_bbl143_activating_an_opened_link_series_sends_no_second_welcome(
    link, monkeypatch
):
    from config import onboarding_outcomes

    link_template(link)
    app, request = approved(link, monkeypatch)
    run_worker()
    before = len(mail.outbox)
    reveal_and_activate(link, app, request)
    app.refresh_from_db()
    request.refresh_from_db()
    assert app.stage == "active" and request.status == "active"
    assert (
        app.events.get(kind="provisioning_activated").data["welcome"]
        == "sent_with_link"
    )
    assert not ApprovedMessage.objects.filter(kind="welcome").exists()
    assert len(mail.outbox) == before
    assert (
        sealed(the_series(request)) is None
    )  # the database destroyed it on completion
    found, finished = onboarding_outcomes._mailbox(app, app.events)
    assert (
        found.pk == request.pk and finished is not None
    )  # the outcome reader counts the link welcome


def test_bbl143_the_cycle_attests_a_first_link_credential_like_the_other_worker_mode(
    link, monkeypatch, settings
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_cycle_observes_only_first_credential_for_its_verified_new_mailbox(
        link, monkeypatch, settings, "one_time_link"
    )
    assert CredentialSetup.objects.get().mode == "one_time_link"


def test_bbl143_the_source_role_observes_a_first_link_credential_without_the_sealed_column(
    link, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_cycle_observes_only_first_credential_for_its_verified_new_mailbox(
        link, monkeypatch, settings, "one_time_link"
    )
    assert source_grants.denied == []
    assert "provision_welcome_password" in source_grants.effects


def test_bbl143_the_sealed_password_is_not_kept_on_the_setup_object_after_the_result_write(
    link, monkeypatch
):
    link_template(link)
    app, request = approved(link, monkeypatch)
    seen = []
    real = password_welcome.SendPasswordWelcome._result

    def watching(self, claim, setup, code):
        seen.append((setup, hasattr(setup, "link_carry")))
        return real(self, claim, setup, code)

    monkeypatch.setattr(password_welcome.SendPasswordWelcome, "_result", watching)
    run_worker()
    assert setups(request) == [("one_time_link", "invited")]
    ((setup, carried),) = seen
    assert carried is True and not hasattr(setup, "link_carry")
