"""bbl.14.4: the one-time reveal page of a `one_time_link` series. A GET only shows one button and decrypts nothing; the
POST shows the worker-set mailbox password once, completes the series and queues the member's activation. Synthetic
only: `.test` addresses, invented passwords and keys, the stubbed mail host and a scripted IMAP server on loopback.

Every test runs the real worker round first (tests/test_link_welcome.py's fixtures: a generated password set at the
stubbed host and proved by an IMAP login, the link welcome mailed to the verified address, the password sealed under the
link's own token) and then drives the real page through Django's test client. Nothing is mocked in the code under test.
"""

import json
import logging
import re
import uuid
from datetime import timedelta

import pytest
from django.core import mail
from django.db.models.functions import Now
from django.test import Client

from applications.models import Application, ApplicationEvent
from config import guards, redaction
from correspondence.models import StaffItem
from provisioning import closure, core, credentials, reveal
from provisioning.models import CredentialSetup
from tests import support
from tests.test_confirmation import hold_application, in_thread
from tests.test_intake import wait_for_waiters
from tests.test_link_welcome import (  # noqa: F401  (fixtures and helpers)
    LINK_URL,
    approved,
    due_now,
    link,
    link_template,
    nowhere_in_the_database,
    otp,
    run_worker,
    sealed,
    the_series,
)
from tests.test_parity_mxroute import mx, setups  # noqa: F401
from tests.test_provisioning import (  # noqa: F401  (fixture chain)
    a,
    c,
    d,
    ev,
    g,
    h,
    k,
    p2,
    tls,
)
from workflow import journal, onboarding_guard
from workflow import onboarding_sources as sources
from workflow.models import PendingAction

CHOSEN = "Synthetic-choice-0042"  # gitleaks:allow (synthetic; never a real credential)

OTHER_WRAPPING = (
    "12" * 31 + "ef"
)  # a valid key that is not the one the series was sealed under
CLOSED = "This link cannot be used"


def armed(env, monkeypatch):
    """A verified mailbox whose link welcome was sent: (application, request, token, password)."""
    link_template(env)
    app, request = approved(env, monkeypatch)
    run_worker()
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    return app, request, token, env.stub.passwords_seen[-1]


def path_of(token):
    return f"/setup/{token}/"


def reveal_post(token, client=None):
    return (client or Client()).post(path_of(token), {"action": "reveal"})


def stranger():
    """What a link that opens nothing looks like: the page for a token no series has ever held."""
    return Client().get(path_of("A" * 43))


def assert_uniform_refusal(response):
    assert response.status_code == 404
    assert (
        response.content == stranger().content
    )  # indistinguishable from an unknown token
    assert CLOSED.encode() in response.content


def untouched(app, request, row, ciphertext):
    """Nothing about the series, the request or the case moved."""
    assert the_series(request).state in ("invited", "presented")
    assert sealed(row) == ciphertext
    request.refresh_from_db()
    assert request.status == "setup_pending"
    assert Application.objects.get(pk=app.pk).stage == "provisioning"
    assert not PendingAction.objects.filter(kind=credentials.ACTIVATE).exists()
    assert not app.events.filter(kind="provisioning_password_revealed").exists()
    assert the_series(request).revealed_at is None


# --- the page --------------------------------------------------------------------------------------------------------


def test_bbl144_repeated_gets_show_one_button_and_consume_nothing(link, monkeypatch):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    assert ciphertext is not None
    first = Client().get(path_of(token))
    for _ in range(2):  # a mail scanner's prefetch, a preview and the member's own load
        assert Client().get(path_of(token)).status_code == 200
    assert first.status_code == 200
    body = first.content.decode()
    assert "Show my password" in body and 'name="csrfmiddlewaretoken"' in body
    assert 'name="action" value="reveal"' in body and 'type="password"' not in body
    assert password not in body and token not in body
    assert first["Referrer-Policy"] == "same-origin"
    assert "no-store" in first["Cache-Control"] and "private" in first["Cache-Control"]
    assert the_series(request).state == "presented"  # the one change a GET makes
    untouched(app, request, row, ciphertext)


def test_bbl144_the_post_shows_the_password_once_completes_the_series_and_queues_activation(
    link, monkeypatch, settings
):
    settings.CATALYST_PROVISIONING_WEBMAIL_URL = "https://webmail.example.test/"
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    assert not PendingAction.objects.filter(kind=credentials.ACTIVATE).exists()
    Client().get(path_of(token))  # the member opens the link first
    mails = len(mail.outbox)

    page = reveal_post(token)

    assert page.status_code == 200 and password in page.content.decode()
    assert page.content.decode().count(password) == 1
    assert "no-store" in page["Cache-Control"] and "private" in page["Cache-Control"]
    assert page["Referrer-Policy"] == "same-origin"
    assert (
        'href="https://webmail.example.test/" rel="noreferrer"' in page.content.decode()
    )
    row = the_series(request)
    assert (row.state, row.mode) == ("completed", "one_time_link")
    assert row.revealed_at is not None and row.completed_at is not None
    assert (
        sealed(row) is None
    )  # the database destroyed the ciphertext in the same statement
    request.refresh_from_db()
    assert request.status == "setup_complete"
    activation = PendingAction.objects.get(kind=credentials.ACTIVATE)
    assert (
        activation.idempotency_key == f"activate:{request.public_id}"
    )  # gitleaks:allow (a synthetic action reference)
    assert (
        Application.objects.get(pk=app.pk).stage == "provisioning"
    )  # activation is the worker's, later
    event = app.events.get(kind="provisioning_password_revealed")
    assert event.data == {"request": str(request.public_id), "series": 0}
    assert event.actor_ref == "applicant"
    assert len(mail.outbox) == mails  # the page sends nothing

    # No second view: every later request is the one uniform refusal, and nothing more is queued.
    assert_uniform_refusal(reveal_post(token))
    assert_uniform_refusal(Client().get(path_of(token)))
    assert PendingAction.objects.filter(kind=credentials.ACTIVATE).count() == 1
    assert app.events.filter(kind="provisioning_password_revealed").count() == 1

    # Activation happens when the worker runs it, with its own checks, and sends no second welcome.
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"
    assert (
        app.events.get(kind="provisioning_activated").data["welcome"]
        == "sent_with_link"
    )
    assert len(mail.outbox) == mails


def test_bbl144_without_a_configured_webmail_address_the_page_has_no_link(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    page = reveal_post(token).content.decode()
    assert (
        password in page
        and "<a href" not in page.split("<main", 1)[1].split("</main>")[0]
    )


def test_bbl144_a_post_without_the_csrf_token_reveals_nothing(link, monkeypatch):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    client = Client(enforce_csrf_checks=True)
    assert client.post(path_of(token), {"action": "reveal"}).status_code == 403
    untouched(app, request, row, ciphertext)
    page = client.get(path_of(token))
    csrf = re.search(
        r'name="csrfmiddlewaretoken" value="([^"]+)"', page.content.decode()
    ).group(1)
    shown = client.post(
        path_of(token), {"action": "reveal", "csrfmiddlewaretoken": csrf}
    )
    assert shown.status_code == 200 and password in shown.content.decode()


def test_bbl144_two_posts_that_both_passed_the_lookup_give_exactly_one_reveal(
    link, monkeypatch
):
    """The second request looked the link up before the first committed; it re-checks under the lock and is refused."""
    app, request, token, password = armed(link, monkeypatch)
    stale = credentials.live_setup(token, link=True)
    assert stale is not None
    assert credentials.reveal_password(token) == password
    lookups = iter([stale])
    monkeypatch.setattr(
        credentials, "live_setup", lambda t, link=False: next(lookups, None)
    )
    with pytest.raises(credentials.SetupRefused):
        credentials.reveal_password(
            token
        )  # reaches the lock with the stale row, then finds it completed
    assert PendingAction.objects.filter(kind=credentials.ACTIVATE).count() == 1
    assert app.events.filter(kind="provisioning_password_revealed").count() == 1


def test_bbl144_two_real_connections_racing_one_reveal_give_exactly_one_password(
    link, monkeypatch, privileged_reset
):
    """Two requests, each on its own database connection and committing for real, both queue behind the application
    lock (held by a third session so that both have passed the unlocked lookup); released, they run through the locked
    transaction one after the other. Exactly one shows the password; the other is the uniform refusal."""
    app, request, token, password = armed(link, monkeypatch)
    holder, monitor = hold_application(privileged_reset, app)
    results = []
    threads = [
        privileged_reset.thread(in_thread(results, lambda: reveal_post(token)))
        for _ in range(2)
    ]
    wait_for_waiters(monitor, expected=2)
    assert results == []  # neither got past the lock
    holder.commit()
    for thread in threads:
        thread.join(timeout=30)
    assert len(results) == 2 and not any(isinstance(r, BaseException) for r in results)
    assert sorted(status for status, _, _ in results) == [200, 404]
    shown = [body for status, body, _ in results if status == 200]
    refused = [body for status, body, _ in results if status == 404]
    assert len(shown) == 1 and password in shown[0]
    assert password not in refused[0] and CLOSED in refused[0]
    row = the_series(request)
    assert row.state == "completed" and row.revealed_at is not None
    assert sealed(row) is None
    assert PendingAction.objects.filter(kind=credentials.ACTIVATE).count() == 1
    assert app.events.filter(kind="provisioning_password_revealed").count() == 1


# --- nobody but the member can read it ---------------------------------------------------------------------------------


def test_bbl144_a_database_reader_cannot_open_the_sealed_password(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    blob = sealed(row)
    kwargs = dict(public_id=row.public_id, token_sha256=row.token_sha256)
    guess = "G" * 43
    # Rows only: the hash is not the token, and a guess neither matches the hash nor opens anything.
    for attempt in (row.token_sha256, guess, "", None):
        with pytest.raises(reveal.RevealError) as caught:
            reveal.open_sealed(blob, token=attempt, **kwargs)
        assert caught.value.code == "reveal_token_mismatch"
    # A self-consistent guess (its own hash) is a different key and does not authenticate.
    forged = dict(public_id=row.public_id, token_sha256=credentials.token_hash(guess))
    with pytest.raises(reveal.RevealError) as caught:
        reveal.open_sealed(blob, token=guess, **forged)
    assert caught.value.code == "reveal_decrypt_failed"
    # The token without the host's wrapping key (a database and its mailbox, but not the secret file).
    settings.CATALYST_CUSTODY_WRAPPING_KEY = OTHER_WRAPPING
    with pytest.raises(reveal.RevealError) as caught:
        reveal.open_sealed(blob, token=token, **kwargs)
    assert caught.value.code == "reveal_decrypt_failed"
    assert password.encode() not in blob


def test_bbl144_a_ciphertext_moved_to_another_row_or_token_does_not_open(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    blob = sealed(row)
    other_id = uuid.uuid4()  # another series' row
    with pytest.raises(reveal.RevealError) as caught:
        reveal.open_sealed(
            blob, token=token, public_id=other_id, token_sha256=row.token_sha256
        )
    assert caught.value.code == "reveal_decrypt_failed"
    other_token = "H" * 43  # another series' token and hash, this row's ciphertext
    with pytest.raises(reveal.RevealError) as caught:
        reveal.open_sealed(
            blob,
            token=other_token,
            public_id=row.public_id,
            token_sha256=credentials.token_hash(other_token),
        )
    assert caught.value.code == "reveal_decrypt_failed"
    assert (
        reveal.open_sealed(
            blob, token=token, public_id=row.public_id, token_sha256=row.token_sha256
        )
        == password
    )


def test_bbl144_a_password_that_cannot_be_opened_does_not_consume_the_link_and_opens_one_staff_item(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    good_key = settings.CATALYST_CUSTODY_WRAPPING_KEY
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        OTHER_WRAPPING  # the host's key changed after the link went out
    )
    for _ in range(2):
        assert_uniform_refusal(reveal_post(token))
    untouched(app, request, row, ciphertext)
    items = StaffItem.objects.filter(
        application=app, reason_code=credentials.ITEM_SETUP, status="open"
    )
    assert items.count() == 1
    failures = app.events.filter(kind="provisioning_password_reveal_failed")
    assert [e.data for e in failures] == [
        {
            "request": str(request.public_id),
            "series": 0,
            "code": "reveal_decrypt_failed",
        }
    ]  # once per series and code, never a value
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        good_key  # not consumed: it works once the key is right
    )
    assert password in reveal_post(token).content.decode()


def test_bbl144_a_live_series_with_no_ciphertext_is_refused_without_consuming_it(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    CredentialSetup.objects.filter(pk=row.pk).update(
        reveal_ciphertext=None
    )  # cleared in place, still invited
    assert_uniform_refusal(reveal_post(token))
    assert the_series(request).state == "invited"
    assert (
        app.events.get(kind="provisioning_password_reveal_failed").data["code"]
        == "reveal_blob_invalid"
    )
    assert not PendingAction.objects.filter(kind=credentials.ACTIVATE).exists()


def test_bbl144_no_password_or_token_reaches_a_log_event_ledger_row_journal_database_or_email(
    link, monkeypatch, caplog
):
    caplog.set_level(logging.DEBUG)
    app, request, token, password = armed(link, monkeypatch)
    Client().get(path_of(token))
    assert password in reveal_post(token).content.decode()
    assert_uniform_refusal(
        reveal_post(token)
    )  # the 404 is logged by Django with the path
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"
    for secret in (password, token):
        assert secret not in caplog.text
        nowhere_in_the_database(secret)
        assert secret not in json.dumps(
            [entry.data for entry in journal.read()], default=str
        )
        for event in ApplicationEvent.objects.filter(application=app):
            assert secret not in json.dumps(
                [event.data, event.actor_ref, event.kind], default=str
            )
        for queued in PendingAction.objects.all():
            assert secret not in json.dumps(
                [queued.idempotency_key, queued.last_error, queued.input_ref]
            )
        for message in mail.outbox:
            assert password not in message.body and password not in message.subject
    assert (
        path_of(token) not in caplog.text
    )  # django.request names the path; the filter redacted its token


# --- the refusals ----------------------------------------------------------------------------------------------------


def test_bbl144_an_unknown_wrong_or_malformed_token_gets_the_uniform_page(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    for wrong in (
        "B" * 43,
        token[:-1] + ("A" if token[-1] != "A" else "B"),
        token + "x",
        "x" * 101,
        "0",
    ):
        assert_uniform_refusal(Client().get(path_of(wrong)))
        assert_uniform_refusal(reveal_post(wrong))
    assert (
        Client().post(path_of(token), {}).status_code == 404
    )  # neither a reveal nor a password: refused too
    untouched(app, request, row, ciphertext)


def expire(row):
    CredentialSetup.objects.filter(pk=row.pk).update(
        expires_at=Now() - timedelta(seconds=1)
    )


def test_bbl144_an_expired_link_is_refused_and_the_expiry_job_destroys_the_ciphertext(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    expire(row)
    assert_uniform_refusal(Client().get(path_of(token)))
    assert_uniform_refusal(
        reveal_post(token)
    )  # the database clock decides; the page needs no job to have run
    assert not PendingAction.objects.filter(kind=credentials.ACTIVATE).exists()
    expiry = PendingAction.objects.get(
        kind=credentials.SWEEP,
        idempotency_key=f"setup_expire:{row.public_id}:0",  # gitleaks:allow (a synthetic action reference)
    )
    due_now(expiry)
    run_worker()
    assert the_series(request).state == "expired"
    assert sealed(row) is None
    assert_uniform_refusal(reveal_post(token))


def test_bbl144_a_superseded_link_is_refused_and_its_ciphertext_is_gone(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    CredentialSetup.objects.filter(pk=row.pk).update(
        state="superseded", updated_at=Now()
    )
    assert sealed(row) is None
    assert_uniform_refusal(Client().get(path_of(token)))
    assert_uniform_refusal(reveal_post(token))


def test_bbl144_closing_the_application_cancels_the_link_and_destroys_the_ciphertext(
    link, monkeypatch
):
    from django.db import transaction

    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    with transaction.atomic():
        locked = Application.objects.select_for_update().get(pk=app.pk)
        closure._commit_closure(
            locked,
            "closed",
            "synthetic closure",
            "synthetic",
            ApplicationEvent.ActorType.STAFF,
        )
    assert the_series(request).state == "cancelled" and sealed(row) is None
    assert_uniform_refusal(reveal_post(token))
    assert not PendingAction.objects.filter(kind=credentials.ACTIVATE).exists()
    assert not app.events.filter(kind="provisioning_password_revealed").exists()


@pytest.mark.parametrize("opened", [False, True])
def test_bbl144_the_post_restore_review_supersedes_a_link_series_and_destroys_the_ciphertext(
    link, monkeypatch, opened
):
    from django.db import transaction

    from config import post_restore

    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    if opened:
        Client().get(path_of(token))
        assert the_series(request).state == "presented"
    report = {}
    with transaction.atomic():
        post_restore.close_outstanding_links(report)
    assert report["password_links_closed"] == 1
    assert the_series(request).state == "superseded" and sealed(row) is None
    assert (
        StaffItem.objects.filter(
            application=app, reason_code=credentials.ITEM_SETUP, status="open"
        ).count()
        == 1
    )  # the member is not left waiting unseen
    assert_uniform_refusal(reveal_post(token))
    assert_uniform_refusal(Client().get(path_of(token)))


def test_bbl144_the_reveal_is_refused_while_the_restore_hold_stands_and_works_once_it_is_lifted(
    link, monkeypatch
):
    import os

    import psycopg
    from django.conf import settings as django_settings
    from django.db import connection

    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    hold = (
        support.place_restore_hold()
    )  # placed as the owner, committed: lifted again below whatever happens
    try:
        assert_uniform_refusal(reveal_post(token))
        untouched(app, request, row, ciphertext)
    finally:
        with psycopg.connect(
            host=connection.settings_dict["HOST"],
            port=connection.settings_dict["PORT"],
            dbname=connection.settings_dict["NAME"],
            user=django_settings.CATALYST_DB_ROLES["owner"],
            password=os.environ["CATALYST_DB_OWNER_PASSWORD"],
            autocommit=True,
        ) as owner:
            owner.execute("DELETE FROM workflow_automationpause WHERE id = %s", [hold])
    assert password in reveal_post(token).content.decode()  # refused, not consumed


def test_bbl144_the_operators_immediate_hold_refuses_the_reveal_without_consuming_it(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    with monkeypatch.context() as held:
        held.setattr(onboarding_guard, "hold_active", lambda: True)
        assert_uniform_refusal(reveal_post(token))
    untouched(app, request, row, ciphertext)
    assert password in reveal_post(token).content.decode()


def test_bbl144_a_case_with_existing_member_history_is_refused_by_the_guard(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    effect = sources.REVEAL
    assert onboarding_guard.problem(app, effect, input_ref=str(row.public_id)) == ""
    ApplicationEvent.objects.create(
        application=app,
        kind="adopted_existing_member",
        actor_type="system",
        actor_ref="synthetic",
        data={},
    )
    assert (
        onboarding_guard.problem(app, effect, input_ref=str(row.public_id))
        == "onboarding_existing_member"
    )
    assert_uniform_refusal(reveal_post(token))
    untouched(app, request, row, ciphertext)


# --- the effect registry ----------------------------------------------------------------------------------------------


def test_bbl144_the_reveal_is_an_exempt_effect_that_still_needs_its_own_welcome_sent(
    link, monkeypatch
):
    assert sources.REVEAL == credentials.REVEAL_EFFECT == "provision_reveal_password"
    assert sources.category(sources.REVEAL) == "exempt"
    assert (
        sources.REVEAL not in sources.EFFECTS
    )  # never discovered: nothing requests a receipt for it
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ref = str(row.public_id)
    assert onboarding_guard.problem(app, sources.REVEAL, input_ref=ref) == ""
    for wrong in (str(uuid.uuid4()), "not-a-uuid", "", str(request.public_id)):
        assert (
            onboarding_guard.problem(app, sources.REVEAL, input_ref=wrong)
            == onboarding_guard.REVEAL_UNSENT
        )
    other = Application.objects.create(
        email="other-reveal@example.test",
        email_key="other-reveal@example.test",
        display_name="Other",
    )
    assert (
        onboarding_guard.problem(other, sources.REVEAL, input_ref=ref)
        == onboarding_guard.REVEAL_UNSENT
    )  # not that case's series
    with pytest.raises(ValueError):
        onboarding_guard.problem(
            app, sources.REVEAL, input_ref=ref, staff_intent=True
        )  # exempt, never discovered
    with pytest.MonkeyPatch.context() as held:
        held.setattr(onboarding_guard, "hold_active", lambda: True)
        assert (
            onboarding_guard.problem(app, sources.REVEAL, input_ref=ref)
            == onboarding_guard.INVALID
        )
    assert (
        onboarding_guard.problem(None, sources.REVEAL, input_ref=ref)
        == "onboarding_identity_unverified"
    )


# --- the set-your-own paths refuse a link series ---------------------------------------------------------------------


def test_bbl144_the_set_your_own_paths_refuse_a_link_series(link, monkeypatch):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    ciphertext = sealed(row)
    calls = len(link.stub.calls)
    assert (
        credentials.live_setup(token) is None
    )  # the set-your-own lookup never returns a link series
    assert credentials.live_setup(token, link=True) is not None
    assert_uniform_refusal(
        Client().post(
            path_of(token),
            {"password": CHOSEN, "confirm": CHOSEN},
        )
    )
    with pytest.raises(credentials.SetupRefused):
        credentials.set_password(token, CHOSEN)
    # Even handed the row directly (a lookup that failed to filter), the redemption itself refuses it.
    monkeypatch.setattr(
        credentials, "live_setup", lambda t, link=False: the_series(request)
    )
    with pytest.raises(credentials.SetupRefused):
        credentials.set_password(token, CHOSEN)
    assert len(link.stub.calls) == calls  # no password was set at the host
    assert the_series(request).state == "invited"
    assert sealed(row) == ciphertext


def test_bbl144_the_invitation_handler_refuses_a_link_series(link, monkeypatch):
    """The invitation handler would mint a set-your-own token for a link series; it sends nothing and tells staff."""
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    mails = len(mail.outbox)
    core.enqueue(credentials.INVITE, request, f"setup_invite:{row.public_id}:9")
    run_worker()
    action = PendingAction.objects.get(
        kind=credentials.INVITE,
        idempotency_key=f"setup_invite:{row.public_id}:9",  # gitleaks:allow (a synthetic action reference)
    )
    assert (action.status, action.last_error) == ("done", "link_series_not_invitable")
    assert len(mail.outbox) == mails
    after = the_series(request)
    assert (after.state, after.token_sha256) == ("invited", row.token_sha256)
    assert (
        StaffItem.objects.filter(
            application=app, reason_code=credentials.ITEM_SETUP, status="open"
        ).count()
        == 1
    )


def test_bbl144_opening_a_series_in_link_mode_goes_to_the_worker_round_with_the_link_welcome(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    assert row.mode == "one_time_link"
    kinds = set(
        PendingAction.objects.filter(input_ref=str(request.public_id)).values_list(
            "kind", flat=True
        )
    )
    assert credentials.OTP_WELCOME in kinds and credentials.INVITE not in kinds
    assert (
        LINK_URL.search(mail.outbox[-1].body) and password not in mail.outbox[-1].body
    )


# --- the start-up guard, the settings and the redaction ----------------------------------------------------------------


@pytest.mark.parametrize(
    "value,ok",
    [
        ("", True),
        ("https://webmail.example.test/", True),
        ("https://webmail.example.test:8443/login", True),
        ("http://webmail.example.test/", False),
        ("https://user:pw@webmail.example.test/", False),
        ("https://webmail.example.test/?next=x", False),
        ("https://webmail.example.test/#top", False),
        ("https:///nohost", False),
        ("https://webmail.example.test:notaport/", False),
        ("https://web mail.example.test/", False),
        ("javascript:alert(1)", False),
    ],
)
def test_bbl144_the_webmail_address_is_an_https_url_without_credentials_query_or_fragment(
    value, ok
):
    from types import SimpleNamespace

    found = guards.webmail_url_problems(
        SimpleNamespace(CATALYST_PROVISIONING_WEBMAIL_URL=value)
    )
    assert (found == []) is ok, found


def test_bbl144_the_link_mode_is_selectable_and_the_webmail_check_is_wired_into_the_guard(
    settings,
):
    assert "one_time_link" in guards.CREDENTIAL_MODES
    settings.CATALYST_PROVISIONING_WEBMAIL_URL = "http://webmail.example.test/"
    assert any("WEBMAIL_URL" in p for p in guards.provisioning_problems(settings, {}))
    settings.CATALYST_PROVISIONING_WEBMAIL_URL = ""
    assert not any(
        "WEBMAIL_URL" in p for p in guards.provisioning_problems(settings, {})
    )


@pytest.mark.django_db
def test_bbl144_the_reveal_path_is_redacted_in_logs_and_the_proxy_log_and_private_in_responses():
    token = "T" * 43
    assert (
        redaction.TOKEN_IN_PATH.sub(
            lambda m: m.group(1) + "[redacted]", f"Not Found: /setup/{token}/"
        )
        == "Not Found: /setup/[redacted]/"
    )
    import importlib.util

    from tests.support import ROOT

    spec = importlib.util.spec_from_file_location(
        "render_caddyfile", ROOT / "scripts" / "render_caddyfile.py"
    )
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    pattern = re.compile(renderer.redaction_pattern().replace("(?i)", ""), re.I)
    for variant in (f"/setup/{token}/", f"//SETUP/{token}/", f"/%73etup/{token}/"):
        assert (
            pattern.sub(lambda m: "/REDACTED/", variant, count=1).find(token) == -1
        ), variant
    assert "/setup/" in redaction.PRIVATE_PATHS
    response = Client().get(
        path_of(token)
    )  # even a refusal is private, with the same-origin referrer
    assert (
        "no-store" in response["Cache-Control"]
        and response["Referrer-Policy"] == "same-origin"
    )
