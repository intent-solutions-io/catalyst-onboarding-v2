"""9kg.77: production's Django mailer sends the three link mails through `correspondence.transport` (config.mail).

The contact confirmation, the password setup and the withdrawal link are sent by Django's mailer. In production its
backend is `config.mail.TransportEmailBackend`, so they leave through the one SMTP path with its host allow-list, its
pinned login, verified TLS and its process-kind rule, and every outcome but `accepted_by_server` raises so each sender
takes its failure path. The loopback scripted server stands in for the mail host (016 A3).
"""

import email
import email.utils

import pytest
from django.core.mail import EmailMessage, get_connection

from config import guards, mail
from tests.smtp_server import ScriptedSMTP
from tests.test_outbound import p2  # noqa: F401  (fixture chain: the loopback transport settings)


def message(connection, **overrides):
    fields = dict(
        subject="Confirm your address",
        body="Open https://catalyst-v2.example.test/confirm/synthetic/",
        from_email="onboarding@catalyst-v2.example.test",
        to=["ada@example.test"],
    )
    return EmailMessage(**{**fields, **overrides}, connection=connection)


def test_9kg_77_a_message_leaves_through_the_transport_with_crlf_and_one_recipient(p2):
    connection = get_connection(guards.TRANSPORT_EMAIL_BACKEND)
    assert message(connection).send(fail_silently=False) == 1
    [sent] = p2.server.messages
    assert (
        sent["rcpts"] == ["ada@example.test"]
        and "onboarding@catalyst-v2.example.test" in sent["from"]
    )
    assert b"\r\n" in sent["data"] and b"\n" not in sent["data"].replace(
        b"\r\n", b""
    )  # SMTP line ends only
    parsed = email.message_from_bytes(sent["data"])
    assert (
        parsed["Subject"] == "Confirm your address"
        and parsed["Message-ID"]
        and parsed["Date"]
    )


@pytest.mark.parametrize(
    ("script", "error"),
    [
        ({"rcpt": 550}, mail.MailRefused),
        ({"rcpt": 450}, mail.MailNotTaken),
        ({"greeting": 421}, mail.MailNotTaken),
        ({"data": 451}, mail.MailNotTaken),
        ({"greeting": 554}, mail.MailNotTaken),
        ({"end": "drop"}, mail.MailUncertain),
        ({"end": 554}, mail.MailRefused),
        ({"end": 451}, mail.MailRefused),
    ],
)
def test_9kg_77_anything_but_acceptance_raises_so_the_sender_takes_its_failure_path(
    p2, script, error
):
    p2.use(ScriptedSMTP(script))
    with pytest.raises(error) as raised:
        message(get_connection(guards.TRANSPORT_EMAIL_BACKEND)).send(
            fail_silently=False
        )
    assert "@" not in str(raised.value)  # an outcome and a phase, never an address
    # bbl.26: `MailNotTaken` only when the message was certainly not taken; `hard` when the channel needs a person.
    assert type(raised.value) is error and issubclass(error, mail.MailRefused)
    assert getattr(raised.value, "hard", False) is (script == {"greeting": 554})
    if error is mail.MailUncertain:
        assert str(raised.value).startswith("unknown:")


def test_9kg_77_one_recipient_only_and_nothing_sent_otherwise(p2):
    connection = get_connection(guards.TRANSPORT_EMAIL_BACKEND)
    for overrides in (
        {"to": ["a@example.test", "b@example.test"]},
        {"cc": ["c@example.test"]},
        {"bcc": ["d@example.test"]},
    ):
        with pytest.raises(mail.MailRefused, match="one_recipient_only"):
            message(connection, **overrides).send(fail_silently=False)
    # No recipient: Django returns 0 before any backend runs, and every sender treats a count other than 1 as a failure.
    assert message(connection, to=[]).send(fail_silently=False) == 0
    assert p2.server.messages == [] and p2.server.connections == 0


def test_9kg_77_no_mail_host_means_no_send(p2, settings):
    settings.CATALYST_MAIL_HOST = ""  # the dark deploy: no mail host configured
    with pytest.raises(mail.MailRefused, match="transport_blocked"):
        message(get_connection(guards.TRANSPORT_EMAIL_BACKEND)).send(
            fail_silently=False
        )
    assert p2.server.messages == []


def test_9kg_77_the_transport_backend_is_admitted_only_in_a_live_environment():
    for environment in ("test", "development", "staging"):
        assert guards.provider_problems(
            guards.TRANSPORT_EMAIL_BACKEND, {}, environment
        ), environment
    assert (
        guards.provider_problems(guards.TRANSPORT_EMAIL_BACKEND, {}, "production") == []
    )
    # Django's own SMTP backend never: it bypasses the allow-list, the pin and the peer check.
    assert guards.provider_problems(
        "django.core.mail.backends.smtp.EmailBackend", {}, "production"
    )


def test_9kg_77_one_message_per_call_and_no_cc_header(p2):
    connection = get_connection(guards.TRANSPORT_EMAIL_BACKEND)
    with pytest.raises(mail.MailRefused, match="one_message_per_call"):
        connection.send_messages([message(connection), message(connection)])
    with pytest.raises(mail.MailRefused, match="one_recipient_only"):
        message(connection, headers={"Cc": "c@example.test"}).send(fail_silently=False)
    with pytest.raises(
        Exception, match="newline|Header values"
    ):  # Django refuses a line break before any send
        message(connection, subject="Hi\r\nBcc: e@example.test").send(
            fail_silently=False
        )
    assert p2.server.messages == [] and p2.server.connections == 0


def test_9kg_77_the_envelope_recipient_is_the_one_to_address(p2):
    connection = get_connection(guards.TRANSPORT_EMAIL_BACKEND)
    assert (
        message(connection, to=['"Ada Example" <ada@example.test>']).send(
            fail_silently=False
        )
        == 1
    )
    [sent] = p2.server.messages
    assert sent["rcpts"] == ["ada@example.test"]
    assert (
        email.utils.parseaddr(email.message_from_bytes(sent["data"])["To"])[1]
        == "ada@example.test"
    )


@pytest.mark.parametrize("kind", ["management", "reconcile"])
def test_9kg_77_in_production_only_the_web_and_worker_kinds_send(
    p2, monkeypatch, settings, kind
):
    from config import runtime

    # A live environment, as the transport sees it at use time: an allow-listed host and the pinned v2 login.
    settings.CATALYST_ENV = "production"
    settings.CATALYST_MAIL_HOST, settings.CATALYST_MAIL_ALLOWED_HOSTS = (
        "localhost",
        ["localhost"],
    )
    settings.CATALYST_MAIL_USER = "v2-synthetic@example.test"
    settings.CATALYST_MAIL_USER_SHA256 = guards.user_digest(settings.CATALYST_MAIL_USER)
    monkeypatch.setitem(runtime._declared, "kind", kind)
    with pytest.raises(mail.MailRefused, match="transport_blocked:connect"):
        message(get_connection(guards.TRANSPORT_EMAIL_BACKEND)).send(
            fail_silently=False
        )
    assert p2.server.connections == 0  # refused before connecting


def test_9kg_77_in_production_an_unpinned_login_or_a_non_global_peer_is_refused(
    p2, monkeypatch, settings
):
    from config import runtime

    settings.CATALYST_ENV = "production"
    settings.CATALYST_MAIL_HOST, settings.CATALYST_MAIL_ALLOWED_HOSTS = (
        "localhost",
        ["localhost"],
    )
    settings.CATALYST_MAIL_USER = "v2-synthetic@example.test"
    settings.CATALYST_MAIL_USER_SHA256 = guards.user_digest("someone-else@example.test")
    monkeypatch.setitem(runtime._declared, "kind", "worker")
    with pytest.raises(mail.MailRefused, match="transport_blocked:connect"):
        message(get_connection(guards.TRANSPORT_EMAIL_BACKEND)).send(
            fail_silently=False
        )
    assert p2.server.connections == 0
    # Pinned, but the host resolves to loopback: the live peer check wants a global address and refuses before any
    # command that could carry a credential.
    settings.CATALYST_MAIL_USER_SHA256 = guards.user_digest(settings.CATALYST_MAIL_USER)
    with pytest.raises(mail.MailRefused, match="transport_blocked"):
        message(get_connection(guards.TRANSPORT_EMAIL_BACKEND)).send(
            fail_silently=False
        )
    assert p2.server.messages == [] and not any(
        c.startswith(("MAIL", "AUTH")) for c in p2.server.commands
    )
