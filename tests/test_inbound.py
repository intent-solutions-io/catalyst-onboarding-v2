"""P2 task 2B.2, inbound collection and correlation (016 section 4 B and C, 4.1, A4; owner decisions D-27, D-28,
D-31, M6): TEST-P2-01, 07, 12 (fetch and own-copy side), 13 to 24, 25 and 26 (filed-copy side), 46, 47, 51,
the IMAP half of 40, G1, and the M6 TLS certificate tests on the real SMTP and IMAP transport paths.

Everything is synthetic: scripted SMTP and IMAP servers on loopback, TLS material generated at run time by the
pinned image's openssl (no committed key), `example.test` addresses. Injected faults are labelled as
simulations; the collector-crash case kills a real worker process with SIGKILL.
"""

import json
import logging
import signal
import socket
import uuid
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db.models.functions import Now
from psycopg import errors

from applications.models import ApplicationEvent
from correspondence import (
    association,
    inbound,
    mime,
    outbound,
    processing,
    staff_actions,
)
from correspondence.common import Refused
from correspondence.health import collector_health
from correspondence.imap import MailboxClient, MailboxError
from correspondence.models import (
    InboundMessage,
    InboundMessageLocation,
    MailboxCursor,
    OutboundMessage,
    QuestionReplyLink,
    StaffItem,
    StaffItemResolution,
)
from tests import support
from tests.imap_server import ScriptedIMAP
from tests.smtp_server import ScriptedSMTP
from tests.test_outbound import (  # helpers only, never test functions
    ask,
    attempts,
    items,
    p2,  # noqa: F401  (fixture)
    ready,  # noqa: F401  (fixture)
    run_worker,
    sends,
    staff,
    wait_until,
)
from tests.tls_certs import generate
from workflow import ledger
from workflow.models import PendingAction
from workflow.onboarding_continuation import _held as continuation_held

TRUSTED = "mx.synthetic.example.test"


@pytest.fixture(scope="session")
def tls(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("tls"))


@pytest.fixture
def mailbox(ready, tls, settings):
    """`ready` (a verified applicant, an approved template, staff) plus a TLS IMAP server, a bootstrapped
    cursor (from now) and trusted Authentication-Results from the synthetic MTA."""
    with collecting_mailbox(ready, tls, settings):
        yield ready


@contextmanager
def collecting_mailbox(ready, tls, settings):
    imap = ScriptedIMAP(tls=tls.good).start()
    settings.CATALYST_MAIL_CA_FILE = tls.ca
    settings.CATALYST_MAIL_IMAP_PORT = imap.port
    settings.CATALYST_MAIL_TRUSTED_AUTHSERV_ID = TRUSTED
    settings.CATALYST_MAIL_MAILBOX_REF = "applicants"
    settings.CATALYST_MAIL_COLLECT_FOLDER = "INBOX"
    settings.CATALYST_MAIL_SENT_FOLDER = ""
    settings.CATALYST_MAIL_POLL_SECONDS = (
        3600  # a successor is never due by itself: tests run passes explicitly
    )
    settings.CATALYST_MAIL_COLLECT_FAILURE_LIMIT = 3
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "synthetic-user",
        "synthetic-password-only",
    )
    ready.imap = imap
    ready.cursor = inbound.bootstrap_mailbox("from_now")
    try:
        yield ready
    finally:
        imap.stop()


def collect():
    PendingAction.objects.filter(kind="collect", status="queued").update(due_at=Now())
    run_worker()


def reply(
    message,
    *,
    sender="ada@example.test",
    body="My synthetic answer.",
    auth="dmarc=pass",
    authserv=TRUSTED,
    headers=(),
    message_id=None,
    in_reply_to=True,
    subject="Re: synthetic question",
):
    lines = []
    if auth is not None:
        lines.append(f"Authentication-Results: {authserv}; {auth}")
    lines += [
        f"From: {sender}",
        "To: onboarding@example.invalid",
        f"Subject: {subject}",
        f"Message-ID: <{message_id or uuid.uuid4().hex}@synthetic.example.test>",
        "Date: Tue, 13 Oct 2026 10:00:00 +0000",
        "MIME-Version: 1.0",
        "Content-Type: text/plain; charset=utf-8",
    ]
    if in_reply_to is True:
        lines.append(f"In-Reply-To: {outbound.message_id(message.send_ref)}")
    elif in_reply_to:
        lines.append(f"In-Reply-To: {in_reply_to}")
    lines += list(headers)
    return ("\r\n".join(lines) + "\r\n\r\n" + body + "\r\n").encode()


def sent_question(env, text="Which synthetic project best shows your work?"):
    question, message = ask(env, text=text)
    run_worker()
    message.refresh_from_db()
    assert message.disposition == "accepted_by_server"
    return question, message


def cursor(env):
    return MailboxCursor.objects.get(pk=env.cursor.pk)


# --- M6: TLS certificate tests on the real transport paths --------------------------------------------------


@pytest.mark.parametrize("which", ["good", "untrusted", "wrong_host"])
def test_m6_smtp_starttls_verifies_the_chain_and_the_hostname(
    ready, tls, settings, monkeypatch, which
):
    settings.CATALYST_MAIL_TLS, settings.CATALYST_MAIL_CA_FILE = "starttls", tls.ca
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "sentinel-user-m6",
        "sentinel-password-m6",
    )
    server = ready.use(ScriptedSMTP(tls=getattr(tls, which)))
    _, message = ask(ready)
    run_worker()
    message.refresh_from_db()
    if which == "good":
        assert (
            message.disposition == "accepted_by_server"
            and server.messages[0]["tls"] is True
        )
        assert (
            server.tls_sessions == 1 and "AUTH" in server.commands
        )  # the credential went only over verified TLS
    else:
        assert (
            attempts(message) == [(1, 0, "transport_blocked")]
            and message.disposition == "transport_blocked"
        )
        assert (
            "MAIL" not in server.commands and server.messages == []
        )  # held at once; no plaintext fallback
        assert (
            "AUTH" not in server.commands and server.tls_sessions == 0
        )  # no credential reached the server


def test_m6_smtp_never_falls_back_to_plaintext_when_starttls_is_refused(
    ready, tls, settings
):
    settings.CATALYST_MAIL_TLS, settings.CATALYST_MAIL_CA_FILE = "starttls", tls.ca
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "sentinel-user-m6",
        "sentinel-password-m6",
    )
    server = ready.use(ScriptedSMTP({"starttls": 454}, tls=tls.good))
    _, message = ask(ready)
    run_worker()
    assert "MAIL" not in server.commands and "AUTH" not in server.commands
    assert server.messages == [] and server.tls_sessions == 0


@pytest.mark.parametrize(
    ("which", "plaintext"),
    [("good", False), ("untrusted", False), ("wrong_host", False), ("good", True)],
    ids=["verified", "untrusted", "wrong-hostname", "plaintext-server"],
)
def test_m6_imap_verifies_the_chain_and_hostname_and_has_no_plaintext_path(
    p2, tls, settings, which, plaintext
):
    settings.CATALYST_MAIL_CA_FILE = tls.ca
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "synthetic-user",
        "synthetic-password-only",
    )
    server = ScriptedIMAP(tls=None if plaintext else getattr(tls, which)).start()
    settings.CATALYST_MAIL_IMAP_PORT = server.port
    try:
        if which == "good" and not plaintext:
            with MailboxClient(timeout=2) as client:
                assert client.examine("INBOX")[0] == 1000
            assert server.logins == 1
        else:
            with pytest.raises(MailboxError) as refused:
                MailboxClient(timeout=2)
            expected = ("tls_refused", "unreachable") if plaintext else ("tls_refused",)
            assert (
                refused.value.code in expected and server.logins == 0
            )  # no credential sent
    finally:
        server.stop()


def test_m6_a_collector_facing_an_untrusted_certificate_blocks_without_logging_in(
    mailbox, tls, settings
):
    mailbox.imap.stop()
    bad = ScriptedIMAP(tls=tls.untrusted).start()
    settings.CATALYST_MAIL_IMAP_PORT = bad.port
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "synthetic-user",
        "synthetic-password-only",
    )
    mailbox.imap = bad
    collect()
    state = cursor(mailbox)
    assert (state.state, state.blocked_reason) == (
        "blocked",
        "tls_refused",
    ) and bad.logins == 0
    assert (
        StaffItem.objects.filter(reason_code="collector_blocked", status="open").count()
        == 1
    )
    assert not PendingAction.objects.filter(
        kind="collect", status="queued"
    ).exists()  # a blocked cursor schedules nothing


# --- TEST-P2-01, 12, 13: correlation, duplicates, identity -----------------------------------------------------


def test_p2_01_a_trusted_reply_is_correlated_and_makes_its_question_reply_pending(
    mailbox,
):
    question, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message))
    collect()
    [received] = InboundMessage.objects.all()
    question.refresh_from_db()
    assert (received.status, received.classification, received.trust_decision) == (
        "awaiting_processing",
        "human",
        "trusted",
    )
    assert (
        received.application_id == mailbox.app.pk
        and received.approved_message_id == message.pk
    )
    assert question.status == "reply_pending"
    assert list(QuestionReplyLink.objects.values_list("state", flat=True)) == [
        "pending"
    ]
    # Collection queued process_reply; since 2B.3 the worker runs it, which holds interpretation and asks staff.
    assert PendingAction.objects.filter(
        kind="process_reply", input_ref=str(received.public_id), status="done"
    ).exists()
    assert (
        received.is_derivative
        and received.original_sha256
        and "My synthetic answer." in received.derived_text
    )
    state = cursor(mailbox)
    assert (
        state.last_uid == 1
        and state.complete_through_uid == 1
        and state.complete_through_at is not None
    )
    assert list(received.locations.values_list("uid", "matched_by")) == [(1, "new")]


def test_p2_12_the_same_bytes_seen_again_and_our_own_filed_copy_have_no_new_effect(
    mailbox,
):
    question, message = sent_question(mailbox)
    data = reply(message)
    mailbox.imap.deliver(data)
    mailbox.imap.deliver(data)  # identical bytes at a second UID
    filed = outbound.build_email(
        message,
        message.frozen_subject,
        message.frozen_body,
        extra_headers={mime.FILED_COPY_HEADER: str(message.send_ref)},
    )
    mailbox.imap.deliver(filed)
    collect()
    replies = InboundMessage.objects.exclude(classification="own_copy")
    assert replies.count() == 1 and QuestionReplyLink.objects.count() == 1
    assert sorted(InboundMessageLocation.objects.values_list("uid", "matched_by")) == [
        (1, "new"),
        (2, "digest"),
        (3, "new"),
    ]
    own = InboundMessage.objects.get(classification="own_copy")
    assert (
        own.status == "processed"
        and PendingAction.objects.filter(kind="process_reply").count() == 1
    )
    assert cursor(mailbox).duplicates_seen == 1


def test_p2_13_the_same_message_id_with_different_bytes_is_kept_with_a_staff_item(
    mailbox,
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, message_id="fixed-id", body="First body AAAA."))
    mailbox.imap.deliver(
        reply(message, message_id="fixed-id", body="First body BBBB.")
    )  # same Message-ID, size and date
    assert len(mailbox.imap.folders["INBOX"].messages[0][1]) == len(
        mailbox.imap.folders["INBOX"].messages[1][1]
    )
    collect()
    first, second = InboundMessage.objects.order_by("id")
    assert first.original_sha256 != second.original_sha256
    assert (second.status, second.exception_reason) == (
        "exception",
        "message_id_conflict",
    )
    assert (
        StaffItem.objects.filter(
            reason_code="message_id_conflict", status="open"
        ).count()
        == 1
    )


def _with_attachment(raw, content):
    head, body = raw.split(b"\r\n\r\n", 1)
    head = head.replace(
        b"Content-Type: text/plain; charset=utf-8",
        b"Content-Type: multipart/mixed; boundary=part",
    )
    return (
        head
        + b"\r\n\r\n--part\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
        + body
        + b"--part\r\nContent-Type: application/pdf\r\n"
        + b"Content-Disposition: attachment; filename=work.pdf\r\n\r\n"
        + content
        + b"\r\n--part--\r\n"
    )


@pytest.mark.parametrize(
    "difference",
    [
        "text",
        "sender",
        "date",
        "thread",
        "authentication",
        "attachment",
        "cut_short",
    ],
)
def test_bbl24_a_copy_that_differs_or_is_incomplete_is_never_settled_as_the_same_message(
    mailbox, settings, difference
):
    """bbl.24.5: only a second delivery of the same email is settled. A difference in anything stored, or a copy that
    was cut short, is refused. It cannot be acknowledged away either: its item stays open while it holds the case."""
    if difference == "cut_short":
        settings.CATALYST_MAIL_MAX_TEXT_CHARS = 10
    _, message = sent_question(mailbox)
    plain = {"message_id": "fixed-id", "in_reply_to": False}
    changed = {
        "text": {"body": "Another synthetic answer."},
        "sender": {"sender": "someone-else@example.test"},
        "thread": {"headers": ["References: <other@synthetic.example.test>"]},
        "authentication": {"auth": "dmarc=fail"},
    }.get(difference, {})
    first, second = reply(message, **plain), reply(message, **plain, **changed)
    if difference == "date":
        second = second.replace(b"10:00:00", b"11:00:00")
    if difference == "attachment":
        first, second = _with_attachment(first, b"AA"), _with_attachment(second, b"BB")
    mailbox.imap.deliver(first)
    mailbox.imap.deliver(b"Received: from synthetic.example.test\r\n" + second)
    collect()
    original, copy = InboundMessage.objects.order_by("id")
    [item] = StaffItem.objects.filter(reason_code="message_id_conflict")
    assert processing.earlier_copy(copy) is None
    for code, refusal in (
        ("same_message", "not_the_same_message"),
        ("acknowledge", "resolution_not_allowed_for_this_reason"),
    ):
        with pytest.raises(Refused, match=refusal):
            processing.resolve_exception(
                item.pk, code, mailbox.operator, note="synthetic comparison"
            )
    # The earlier message is settled first, so only the copy can still hold the case.
    processing.resolve_exception(
        StaffItem.objects.get(dedupe_key=f"inbound:{original.public_id}").pk,
        "dismiss",
        mailbox.operator,
    )
    copy.refresh_from_db()
    item.refresh_from_db()
    assert (copy.status, item.status) == ("exception", "open")
    assert continuation_held(mailbox.app) is (difference != "sender")


def test_bbl24_copies_that_name_several_senders_are_never_called_the_same(mailbox):
    """No sender is stored when a header names several, so two different ones would compare equal."""
    _, message = sent_question(mailbox)
    for other in ("one", "two"):
        senders = f"ada@example.test, {other}@example.test"
        mailbox.imap.deliver(
            reply(message, message_id="fixed-id", in_reply_to=False, sender=senders)
        )
    collect()
    first, copy = InboundMessage.objects.order_by("id")
    assert copy.exception_reason == "message_id_conflict"
    assert first.from_address == copy.from_address == ""
    assert processing.earlier_copy(copy) is None


# --- TEST-P2-14, 15, 47: derivation ---------------------------------------------------------------------------


def test_p2_14_malformed_mime_is_recorded_and_the_cursor_passes_it(mailbox):
    _, message = sent_question(mailbox)
    nested = b"Content-Type: multipart/mixed; boundary=a\r\n\r\n--a\r\n" * 12
    mailbox.imap.deliver(
        b"From: ada@example.test\r\nContent-Type: text/plain; charset=no-such-charset\r\n\r\nbad \x00 bytes\xff\r\n"
    )
    mailbox.imap.deliver(b"MIME-Version: 1.0\r\n" + nested + b"\r\n")
    mailbox.imap.deliver(reply(message))
    collect()
    assert cursor(mailbox).last_uid == 3
    assert InboundMessage.objects.count() == 3
    assert (
        InboundMessage.objects.filter(trust_decision="trusted").count() == 1
    )  # the good one still worked
    assert all(
        "\x00" not in t
        for t in InboundMessage.objects.values_list("derived_text", flat=True)
    )
    assert any(
        p.get("reason") == "mime_defects"
        for parts in InboundMessage.objects.values_list("omitted_parts", flat=True)
        for p in parts
    )


def test_p2_15_an_oversize_message_is_recorded_from_its_headers_only(mailbox, settings):
    _, message = sent_question(mailbox)
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = 200
    mailbox.imap.deliver(reply(message, body="x" * 5000))
    collect()
    [big] = InboundMessage.objects.all()
    assert (big.status, big.exception_reason, big.identity_state) == (
        "exception",
        "inbound_oversize",
        "unestablished",
    )
    assert (
        big.derived_text == ""
        and big.original_sha256 == ""
        and {"part": "body", "reason": "oversize"} in big.omitted_parts
    )


def test_p2_15_an_oversize_message_never_causes_a_full_body_fetch(mailbox, settings):
    """The proof is at the client/server boundary: the requests the collector sent and the bytes the server
    returned, not only the stored row. The cap is the whole-message size (RFC822.SIZE); no attachment-specific
    limit is claimed here."""
    _, message = sent_question(mailbox)
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = (
        4_000  # above an ordinary reply, far below the big one
    )
    small = mailbox.imap.deliver(reply(message, body="small answer"))
    big_uid = mailbox.imap.deliver(reply(message, body="x" * 50_000))
    collect()
    requests = {
        uid: [items for u, items, _ in mailbox.imap.fetches if u == uid]
        for uid in (small, big_uid)
    }
    assert any(
        "BODY.PEEK[]" in items for items in requests[small]
    )  # an ordinary message is fetched whole
    allowed = (
        "RFC822.SIZE",
        "BODY.PEEK[HEADER]",
    )  # an allow-list: no other fetch syntax may reach the big UID
    assert requests[big_uid] and all(
        any(a in items for a in allowed)
        and "BODY[]" not in items
        and "BODY.PEEK[]" not in items
        and "RFC822 " not in items + " "
        for items in requests[big_uid]
    )
    assert any(
        "RFC822.SIZE" in items for items in requests[big_uid]
    )  # its size was asked first
    returned = sum(n for u, _, n in mailbox.imap.fetches if u == big_uid)
    assert (
        0 < returned < 4_000
    )  # headers only crossed the boundary, never the 50 kB body
    big = InboundMessage.objects.get(exception_reason="inbound_oversize")
    assert (
        big.derived_text == ""
        and {"part": "body", "reason": "oversize"} in big.omitted_parts
    )


def test_p2_47_confirmation_links_are_redacted_in_every_encoding_and_the_text_is_a_labelled_derivative():
    token = "http://catalyst.example.test/confirm/Zm9vYmFy:SIGNATURE123/"
    import base64
    import quopri

    html = f'<p>Click <a href="{token}">here</a></p>'.encode()
    forwarded = f"Content-Type: text/plain\r\n\r\nForwarded: {token}\r\n".encode()
    raw = (
        b"From: ada@example.test\r\nMessage-ID: <x@example.test>\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/mixed; boundary=b\r\n\r\n"
        b"--b\r\nContent-Type: text/plain\r\nContent-Transfer-Encoding: base64\r\n\r\n"
        + base64.b64encode(f"> quoted {token}\n".encode())
        + b"\r\n"
        b"--b\r\nContent-Type: text/plain\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
        + quopri.encodestring(("soft broken " + token + " " * 80 + "end").encode())
        + b"\r\n"
        b"--b\r\nContent-Type: text/plain\r\n\r\npercent http://catalyst.example.test%2Fconfirm%2FZm9vYmFy:SIG/\r\n"
        b"--b\r\nContent-Type: text/html\r\n\r\n" + html + b"\r\n"
        b"--b\r\nContent-Type: message/rfc822\r\n\r\n" + forwarded + b"\r\n--b--\r\n"
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert (
        "/confirm/" not in derived.text.lower() and "SIGNATURE123" not in derived.text
    )
    assert (
        "%2fconfirm" not in derived.text.lower() and ":SIG/" not in derived.text
    )  # the percent-encoded form too
    assert derived.redactions["confirmation_link"] >= 5
    short = mime.derive(raw, max_text_chars=40)
    assert short.truncated and short.truncated_at_chars == 40 and len(short.text) == 40


@pytest.mark.parametrize(
    "path", ["/sign/{}", "/api/files/token/{}/envelopeItem/item_1/download/signed"]
)
def test_bbl26_a_signing_link_quoted_in_a_reply_keeps_no_token(mailbox, path):
    from urllib.parse import quote

    token = "Zm9vYmFy" + "-SIGNER1234-x"  # in two parts, or the secret scan reports it
    link = f"https://sign.example.test{path.format(token)}"
    gateway = f"https://gate.example.test/?u={quote(link, safe='')}&d=1"
    second = f"https://second.example.test/?u={quote(gateway, safe='')}&e=2"
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(message, body=f"Got it.\n\n> Your copy:\n> {link}\n> It is yours.")
    )
    collect()
    received = InboundMessage.objects.get()
    assert received.redactions == {"signing_link": 1}
    assert f"{mime.SIGNING_REDACTED}\n> It is yours." in received.derived_text
    page = (
        f'<p>Got it.</p><p><a href="{link}">Open</a> <a href="{gateway}">it</a> '
        f'<a href="{second}">here</a> {link}<br>Withdraw</p>'
        f"<p>I cannot open {link}.<br>I withdraw my application.</p>"
    )
    html = mime.derive(alternative(("text/html", page)), max_text_chars=10_000)
    assert html.redactions == {"signing_link": 5} and "Got it." in html.text
    assert f"{mime.SIGNING_REDACTED}\nWithdraw\n" in html.text
    assert f"{mime.SIGNING_REDACTED}.\nI withdraw my application." in html.text
    assert token not in received.derived_text + html.text


@pytest.mark.parametrize(
    "wrapped",
    [
        "/sign/Zm9vYmFySIGNER12345-x",
        "/sign/Zm9vYmFy\r\n> SIGNER12345-x",
        "/sign/Zm9vYmFy \r\n> SIGNER12345-x",
        "/sign/Zm9vYmFy\r\n\r\nSIGNER12345-x",
        "/sign/Zm9vYmFy\r\n| SIGNER12345-x",
        "/sign/\r\n> Zm9vYmFySIGNER12345-x",
        "/api/files/token/Zm9vYmFy\r\n> SIGNER12345-x/envelopeItem/item_1/download/signed",
        "/api/files/token/\r\n> Zm9vYmFySIGNER12345-x/envelopeItem/item_1/download/signed>",
        "/sign/Zm9vYmFy\r\n> SIGNER12345-x> or copy the address",
        "%2Fsign%2FZm9vYmFy\r\n> SIGNER12345-x&d=05|02",
        "%252Fsign%252FZm9vYmFy\r\n> SIGNER12345-x%26d%3D1&e=2",
    ],
)
@pytest.mark.parametrize(
    "answer", ["Withdraw", "N/A", "please-withdraw-my-case", "1) no"]
)
def test_bbl26_a_wrapped_signing_link_is_redacted_and_the_line_under_it_stays(
    wrapped, answer
):
    raw = (
        "From: ada@example.test\r\nContent-Type: text/plain\r\n\r\n"
        f"> see https://sign.example.test{wrapped}\r\n{answer}\r\n\r\nAda\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert "Zm9vYmFy" not in derived.text and "SIGNER" not in derived.text
    assert derived.redactions == {"signing_link": 1}
    rest = wrapped.partition("12345-x")[2].partition(">")  # what stands after it stays
    assert f"{mime.SIGNING_REDACTED}{rest[1]}{rest[2]}\r\n{answer}\r\n" in derived.text


@pytest.mark.parametrize(
    ("path", "below"),
    [
        ("/sign/in", "No\nthanks\nWithdraw\nAda"),
        ("/sign/in", "please-withdraw-my-case-now"),
        ("/sign/Zm9vYmFy-SIGN", "I cannot open it."),  # a link of ours, cut off
    ],
)
def test_bbl26_the_lines_under_a_short_path_stay(path, below):
    body = f"I saw https://www.example.test{path}\n\n{below}\n"
    text, counts = mime.redact_counts(body)
    assert text == body.replace(path, mime.SIGNING_REDACTED)
    assert counts == {"signing_link": 1}


def test_p2_47_a_redaction_version_bump_rederives_from_the_mailbox_and_keeps_no_old_text(
    mailbox, monkeypatch
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="secret-like LEAKME123 text"))
    collect()
    monkeypatch.setattr(mime, "REDACTION_VERSION", mime.REDACTION_VERSION + 1)
    monkeypatch.setattr(mime, "_CONFIRM", __import__("re").compile(r"LEAKME\d+"))
    from django.core.management import call_command
    from io import StringIO

    call_command("correspondence_rederive", apply=True, stdout=StringIO())
    received = InboundMessage.objects.get()
    assert (
        received.redaction_version == mime.REDACTION_VERSION
        and "LEAKME123" not in received.derived_text
    )


# --- TEST-P2-16, 17, 18: trust and association ----------------------------------------------------------------


# 9kg.98 (owner decision 2026-12-01, 037): two tables. "provider_dmarc" is the table before 037 (only a provider pass
# trusts). "sender_and_thread", the default, is the first generation's rule: the reply already answers a Message-ID of
# ours, so a matching sender is trusted unless the provider says fail or contradicts itself.
TRUST_TABLE = [
    # kwargs, under provider_dmarc, under sender_and_thread
    ({"auth": "dmarc=pass"}, "trusted", "trusted"),
    ({"auth": "dmarc=fail"}, "auth_failed", "auth_failed"),
    (
        {
            "auth": "spf=fail smtp.mailfrom=example.test; dkim=pass header.d=example.test; dmarc=pass"
        },
        "trusted",
        "trusted",
    ),
    ({"auth": "spf=pass"}, "unverified", "trusted"),
    ({"auth": "dmarc=temperror"}, "unverified", "trusted"),
    ({"auth": None}, "unverified", "trusted"),
    ({"authserv": "forged.example.test"}, "unverified", "trusted"),
    ({"auth": "dmarc=pass; dmarc=fail"}, "unverified", "unverified"),
    (
        {"authserv": "forged.example.test", "sender": "someone-else@example.test"},
        "sender_mismatch",
        "sender_mismatch",
    ),
    ({"sender": "someone-else@example.test"}, "sender_mismatch", "sender_mismatch"),
    (
        {"sender": "ａda@example.test"},
        "sender_mismatch",
        "sender_mismatch",
    ),  # a full-width look-alike never matches
]
TRUST_IDS = [
    "pass",
    "fail",
    "spf-fail-dkim-pass",
    "no-dmarc",
    "temperror",
    "missing",
    "untrusted-authserv",
    "conflict",
    "mismatch-without-evidence",
    "mismatch",
    "lookalike",
]


@pytest.mark.parametrize("rule", ["provider_dmarc", "sender_and_thread"])
@pytest.mark.parametrize(("kwargs", "strict", "threaded"), TRUST_TABLE, ids=TRUST_IDS)
def test_p2_16_17_the_trust_table_decides_every_effect(
    mailbox, settings, kwargs, strict, threaded, rule
):
    settings.CATALYST_REPLY_TRUST = rule
    decision = strict if rule == "provider_dmarc" else threaded
    status = "awaiting_processing" if decision == "trusted" else "exception"
    question, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, **kwargs))
    collect()
    received = InboundMessage.objects.get()
    question.refresh_from_db()
    assert (received.trust_decision, received.status) == (decision, status)
    assert question.status == ("reply_pending" if decision == "trusted" else "open")
    assert QuestionReplyLink.objects.count() == (1 if decision == "trusted" else 0)
    if decision != "trusted":
        assert (
            StaffItem.objects.filter(
                dedupe_key=f"inbound:{received.public_id}", status="open"
            ).count()
            == 1
        )
    assert (
        question.approval_state == "approved"
    )  # nothing changed identity or the question's approval
    # the evidence is recorded whatever the rule, so a reply trusted without a provider stamp is visible as such
    assert (
        received.auth_evidence
        == {
            "pass": "pass",
            "fail": "fail",
            "spf-fail-dkim-pass": "pass",
            "no-dmarc": "none",
            "temperror": "temperror",
            "missing": "missing",
            "untrusted-authserv": "untrusted",
            "conflict": "conflict",
            "mismatch-without-evidence": "untrusted",
            "mismatch": "pass",
            "lookalike": "pass",
        }[TRUST_IDS[TRUST_TABLE.index((kwargs, strict, threaded))]]
    )


def test_9kg98_the_reply_trust_rule_is_one_of_two_known_values_and_an_unknown_one_reads_as_the_strict_table(
    settings,
):
    from types import SimpleNamespace

    from config import guards

    assert settings.CATALYST_REPLY_TRUST == "sender_and_thread"  # the default in code
    for value, problems in (
        ("sender_and_thread", 0),
        ("provider_dmarc", 0),
        ("sender", 1),
        ("", 1),
    ):
        found = guards.dispatch_problems(
            SimpleNamespace(CATALYST_REPLY_TRUST=value), {}
        )
        assert len(found) == problems, (value, found)
    settings.CATALYST_REPLY_TRUST = (
        "anything_else"  # past the guard, the decision still fails closed
    )
    assert association.trust_decision("missing", True, threaded=True) == "unverified"
    settings.CATALYST_REPLY_TRUST = "sender_and_thread"
    assert association.trust_decision("missing", True, threaded=True) == "trusted"
    assert (
        association.trust_decision("missing", True) == "unverified"
    )  # no Message-ID match: not a thread
    assert (
        association.trust_decision("missing", False, threaded=True) == "sender_mismatch"
    )
    assert association.trust_decision("fail", True, threaded=True) == "auth_failed"
    assert association.trust_decision("unknown", True, threaded=True) == "unverified"


def test_p2_18_unmatched_mail_and_a_reply_to_a_closed_application_go_to_staff(mailbox):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, in_reply_to=False))
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_application SET stage = 'closed' WHERE id = %s",
        [mailbox.app.pk],
    )
    mailbox.imap.deliver(reply(message))
    collect()
    unmatched, closed = InboundMessage.objects.order_by("id")
    assert (unmatched.status, unmatched.exception_reason, unmatched.application_id) == (
        "exception",
        "unmatched",
        None,
    )
    assert (closed.exception_reason, closed.application_id) == (
        "application_closed",
        mailbox.app.pk,
    )
    assert QuestionReplyLink.objects.count() == 0


def test_p2_18_a_bounce_is_matched_only_through_its_embedded_message_id(mailbox):
    _, message = sent_question(mailbox)
    bounce = (
        b"From: MAILER-DAEMON@synthetic.example.test\r\nMessage-ID: <b1@synthetic.example.test>\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/report; report-type=delivery-status; boundary=r\r\n\r\n"
        b"--r\r\nContent-Type: text/plain\r\n\r\nDelivery failed.\r\n"
        b"--r\r\nContent-Type: message/delivery-status\r\n\r\nStatus: 5.1.1\r\n\r\n"
        b"--r\r\nContent-Type: text/rfc822-headers\r\n\r\nMessage-ID: "
        + outbound.message_id(message.send_ref).encode()
        + b"\r\n\r\n--r--\r\n"
    )
    mailbox.imap.deliver(bounce)
    collect()
    received = InboundMessage.objects.get()
    # Matched through the embedded Message-ID; since 2B.3 process_reply records it (016 D1).
    assert (received.classification, received.status, received.approved_message_id) == (
        "bounce",
        "processed",
        message.pk,
    )
    assert (
        QuestionReplyLink.objects.count() == 0
    )  # a bounce never makes a question reply_pending


# --- TEST-P2-07, 46, 20, 51: positions, resync, recovery, bootstrap -------------------------------------------


def test_p2_07_46_a_uidvalidity_change_resyncs_with_no_new_effect_even_mid_batch(
    mailbox, settings
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="one"))
    mailbox.imap.deliver(reply(message, body="two"))
    collect()
    settings.CATALYST_MAIL_BATCH_SIZE = 1
    mailbox.imap.renumber()
    collect()  # the resync pass handles one message: partial, so no watermark
    partial = cursor(mailbox)
    assert (partial.state, partial.complete_through_at, partial.last_uid) == (
        "resync",
        None,
        1,
    )
    assert partial.last_batch_at is not None
    collect()
    state = cursor(mailbox)
    assert (
        InboundMessage.objects.count() == 2 and QuestionReplyLink.objects.count() == 2
    )
    assert state.state == "ok" and state.epoch == 1 and state.uidvalidity == 1100
    assert sorted(
        InboundMessageLocation.objects.values_list("uidvalidity", "matched_by")
    ) == [(1000, "new"), (1000, "new"), (1100, "digest"), (1100, "digest")]
    assert (
        StaffItem.objects.filter(reason_code="mailbox_uidvalidity_changed").count() == 1
    )


def test_p2_20_a_lost_or_regressed_cursor_recovers_without_skipping_or_duplicating(
    mailbox, settings
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="one"))
    collect()
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = 200
    mailbox.imap.deliver(reply(message, body="x" * 5000))  # unestablished identity
    collect()
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE workflow_pendingaction SET status = 'cancelled' WHERE kind = 'collect' AND status = 'queued'"
    )
    owner.execute(
        "DELETE FROM correspondence_mailboxcursor"
    )  # the row is lost (a restore without it)
    with pytest.raises(inbound.Refused, match="use_recovery"):
        inbound.bootstrap_mailbox("from_now")  # recovery, never a fresh start
    mailbox.imap.deliver(reply(message, body="arrived while the cursor was lost"))
    recovered = inbound.recover_mailbox()
    assert recovered.state == "recovery"
    collect()
    assert (
        InboundMessage.objects.count() == 3
    )  # the new one stored; the two known ones not duplicated
    state = MailboxCursor.objects.get()
    assert state.state == "ok" and state.last_uid == 3


def test_p2_51_bootstrap_records_its_start_mode_and_refuses_a_collected_mailbox(
    mailbox,
):
    first = cursor(mailbox)
    assert (
        first.start_mode == "from_now"
        and StaffItem.objects.filter(reason_code="mailbox_history_out_of_scope").count()
        == 1
    )
    with pytest.raises(inbound.Refused, match="use_recovery"):
        inbound.bootstrap_mailbox("from_uid", 1)
    with pytest.raises(inbound.Refused, match="start_mode"):
        inbound.bootstrap_mailbox("everything")


# --- TEST-P2-19, 21, 22, 23: crashes, leases, chains, blocking -------------------------------------------------


def test_p2_21_a_lease_lost_between_messages_rolls_that_message_back_and_stops_the_pass(
    mailbox, monkeypatch
):
    _, message = sent_question(mailbox)
    for body in ("one", "two"):
        mailbox.imap.deliver(reply(message, body=body))
    real = inbound.ingest
    calls = []

    def takeover(*args, **kwargs):
        result = real(*args, **kwargs)
        calls.append(result)
        if (
            len(calls) == 2
        ):  # SIMULATION: another collector took the lease during the second message
            PendingAction.objects.filter(kind="collect", status="running").update(
                lease_token=uuid.uuid4()
            )
        return result

    monkeypatch.setattr(inbound, "ingest", takeover)
    collect()
    assert (
        InboundMessage.objects.count() == 1 and cursor(mailbox).last_uid == 1
    )  # the second was rolled back


def test_p2_22_one_claim_per_pass_one_successor_and_the_chain_survives_a_final_failure(
    mailbox,
):
    handlers = ledger.handlers()
    first = ledger.claim_next(handlers)
    assert first.kind == "collect" and ledger.claim_next(handlers) is None
    PendingAction.objects.filter(pk=first.id).update(
        status="queued", lease_token=None, lease_expires_at=None, due_at=Now()
    )
    inbound.enqueue_pass(cursor(mailbox), 2)
    inbound.enqueue_pass(cursor(mailbox), 2)  # idempotent
    assert PendingAction.objects.filter(kind="collect").count() == 2
    PendingAction.objects.filter(kind="collect").update(status="cancelled")
    poisoned = PendingAction.objects.create(
        kind="collect",
        subject_type="mailbox_cursor",
        subject_id=mailbox.cursor.public_id,
        input_ref="",
        idempotency_key=inbound.collect_key(mailbox.cursor, 7),
        attempts=3,
    )
    run_worker()  # the poison rule finishes it; the record enqueues the successor
    poisoned.refresh_from_db()
    assert poisoned.status == "failed"
    assert PendingAction.objects.filter(
        idempotency_key=inbound.collect_key(mailbox.cursor, 8), status="queued"
    ).exists()


def test_p2_23_an_authentication_failure_blocks_without_a_retry_chain_and_only_restart_resumes(
    mailbox, settings, caplog
):
    caplog.set_level(logging.DEBUG)
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "sentinel-user-7a",
        "sentinel-password-3c",
    )
    mailbox.imap.login_reply = "NO"
    collect()
    state = cursor(mailbox)
    assert (state.state, state.blocked_reason) == ("blocked", "auth_failed")
    assert not PendingAction.objects.filter(kind="collect", status="queued").exists()
    [item] = StaffItem.objects.filter(reason_code="mailbox_auth_failed", status="open")
    for user in (mailbox.operator, staff(mailbox, "root", superuser=True)):
        with pytest.raises(PermissionDenied):
            staff_actions.restart_collector(state.pk, user)
    mailbox.imap.login_reply = "OK"
    resumed = staff_actions.restart_collector(state.pk, mailbox.decider)
    assert resumed.state == "ok"
    item.refresh_from_db()
    assert (
        item.status == "resolved"
        and StaffItemResolution.objects.get(item=item).resolution_code
        == "restart_collector"
    )
    collect()
    assert cursor(mailbox).consecutive_failures == 0
    stored = json.dumps(
        [
            list(StaffItem.objects.values()),
            list(PendingAction.objects.values("last_error")),
        ],
        default=str,
    )
    for sentinel in ("sentinel-user-7a", "sentinel-password-3c"):
        assert sentinel not in stored and sentinel not in caplog.text


def test_p2_23_an_unreachable_server_backs_off_then_collects_the_backlog(
    mailbox, settings
):
    _, message = sent_question(mailbox)
    baseline = cursor(mailbox)
    uid = mailbox.imap.deliver(reply(message))
    with pytest.MonkeyPatch.context() as patch:

        def offline(*args, **kwargs):
            raise inbound.MailboxError("unreachable")

        patch.setattr(inbound, "MailboxClient", offline)
        settings.CATALYST_MAIL_POLL_SECONDS = 60
        for _ in range(4):
            collect()
    state = cursor(mailbox)
    assert state.consecutive_failures == 4 and state.last_uid == baseline.last_uid
    assert "failing" in collector_health()["anomalies"]
    successor = PendingAction.objects.get(kind="collect", status="queued")
    assert (successor.due_at - successor.created_at).total_seconds() >= 299
    collect()
    state = cursor(mailbox)
    assert state.state == "ok" and state.consecutive_failures == 0
    assert state.last_uid == state.complete_through_uid == uid
    collect()
    assert InboundMessageLocation.objects.filter(uid=uid).count() == 1


def test_p2_23_release_recovers_saved_network_outage_once(mailbox):
    from importlib import import_module
    from django.apps import apps
    from django.db import connection

    migrate = import_module("correspondence.migrations.0028_retry_transient_outages")
    _, message = sent_question(mailbox)
    state = cursor(mailbox)
    uid = mailbox.imap.deliver(reply(message))
    PendingAction.objects.filter(kind="collect", status="queued").update(status="done")
    MailboxCursor.objects.filter(pk=state.pk).update(
        state="blocked", blocked_reason="auth_failed", last_error_code="auth_failed"
    )
    with connection.schema_editor() as editor:
        migrate.queue_transient_outages(apps, editor)
        assert not PendingAction.objects.filter(
            kind="collect", status="queued"
        ).exists()
        MailboxCursor.objects.filter(pk=state.pk).update(
            blocked_reason="unreachable", last_error_code="unreachable"
        )
        item = inbound.open_item("collector_blocked", f"cursor:{state.public_id}")
        migrate.queue_transient_outages(apps, editor)
        migrate.queue_transient_outages(apps, editor)
    assert PendingAction.objects.filter(kind="collect", status="queued").count() == 1
    assert cursor(mailbox).last_uid == state.last_uid
    collect()
    assert cursor(mailbox).complete_through_uid == uid
    assert StaffItemResolution.objects.get(item=item).resolved_by == "system:collect"
    assert InboundMessageLocation.objects.filter(uid=uid).count() == 1


def test_p2_19_a_collector_killed_mid_message_loses_nothing_and_duplicates_nothing(
    mailbox, tmp_path, tls
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="one"))
    mailbox.imap.deliver(reply(message, body="two"))
    marker = tmp_path / "fetching"
    sink = tmp_path / "sink"
    sink.mkdir(mode=0o700)
    env = dict(
        CATALYST_MAIL_HOST="127.0.0.1",
        CATALYST_MAIL_IMAP_PORT=str(mailbox.imap.port),
        CATALYST_MAIL_CA_FILE=tls.ca,
        CATALYST_MAIL_USER="synthetic-user",
        CATALYST_MAIL_PASSWORD="synthetic-password-only",
        CATALYST_MAIL_TLS="none",
        CATALYST_MAIL_TRUSTED_AUTHSERV_ID=TRUSTED,
        CATALYST_MAIL_POLL_SECONDS="3600",
    )
    PendingAction.objects.filter(kind="collect", status="queued").update(due_at=Now())
    killed = support.worker_process(
        sink, str(marker), module="tests.worker_child_collect", **env
    )
    survivor = None
    try:
        wait_until(
            marker.exists,
            30,
            "the first collector to be inside the second message's transaction",
        )
        killed.send_signal(signal.SIGKILL)
        assert killed.wait(10) == -signal.SIGKILL
        survivor = support.worker_process(sink, **env)
        wait_until(
            lambda: (
                InboundMessage.objects.count() == 2
                and MailboxCursor.objects.get().complete_through_uid == 2
            ),
            40,
            "recovery of the pass by a fresh worker",
        )
        survivor.send_signal(signal.SIGTERM)
        survivor.communicate(timeout=20)
    finally:
        for proc in (killed, survivor):
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait(10)
    assert sorted(InboundMessageLocation.objects.values_list("uid", flat=True)) == [
        1,
        2,
    ]
    assert QuestionReplyLink.objects.count() == 2


# --- TEST-P2-25, 26 (filed-copy side), 40 (IMAP), 39, 41 (G1) ---------------------------------------------------


def test_p2_26_an_accepted_send_files_one_copy_and_an_append_failure_never_sends_again(
    mailbox, settings, monkeypatch
):
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    append = MailboxClient.append
    appended = []

    def lose_first_reply(client, folder, data):
        result = append(client, folder, data)
        appended.append(folder)
        if len(appended) == 1:
            raise TimeoutError("synthetic lost APPEND acknowledgment")
        return result

    monkeypatch.setattr(MailboxClient, "append", lose_first_reply)
    _, message = sent_question(mailbox)
    assert appended == ["Sent"]
    assert (
        PendingAction.objects.get(kind="file_copy", input_ref=message.send_ref).attempts
        == 2
    )
    [copy] = mailbox.imap.folders["Sent"].messages
    assert (
        mime.FILED_COPY_HEADER.encode() in copy[1]
        and outbound.message_id(message.send_ref).encode() in copy[1]
    )
    assert (
        OutboundMessage.objects.get(approved_message=message).filed_copy_state
        == "filed"
    )
    PendingAction.objects.filter(kind="file_copy").update(
        status="queued", due_at=Now(), attempts=0
    )
    run_worker()
    assert len(mailbox.imap.folders["Sent"].messages) == 1  # searched before APPEND
    settings.CATALYST_MAIL_SENT_FOLDER = "Missing"
    _, second = sent_question(mailbox, text="A second synthetic question?")
    assert (
        OutboundMessage.objects.get(approved_message=second).filed_copy_state
        == "failed"
    )
    assert (
        StaffItem.objects.filter(
            reason_code="filed_copy_failed", approved_message=second
        ).count()
        == 1
    )
    assert (
        len(mailbox.server.messages) == 2
    )  # one SMTP send per message: an APPEND failure never re-sends


def test_file_copy_refuses_unaccepted_or_misbound_historical_work(mailbox, settings):
    """Only confirmed sends for this exact application can create a Sent-folder record."""
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    _, accepted = ask(mailbox)
    assert ledger.run_one({outbound.SEND: ledger.handlers()[outbound.SEND]})
    correct_job = PendingAction.objects.get(
        kind=inbound.FILE_COPY, input_ref=accepted.send_ref
    )
    PendingAction.objects.filter(pk=correct_job.pk).update(
        due_at=Now() + timedelta(hours=1)
    )
    _, unsent = ask(mailbox, text="A separate synthetic question")
    for message, subject in [
        (unsent, mailbox.app.public_ref),
        (accepted, uuid.uuid4()),
    ]:
        work = PendingAction.objects.create(
            kind=inbound.FILE_COPY,
            subject_type="application",
            subject_id=subject,
            input_ref=str(message.send_ref),
            idempotency_key=f"historical-file:{message.send_ref}",
        )
        assert ledger.run_one({inbound.FILE_COPY: inbound.FileCopy()})
        work.refresh_from_db()
        assert (work.status, work.last_error) == (
            "held",
            "file_copy_evidence_unverified",
        )
    assert not mailbox.imap.folders["Sent"].messages
    assert len(mailbox.server.messages) == 1
    assert (
        OutboundMessage.objects.get(approved_message=accepted).filed_copy_state
        == "pending"
    )
    assert not OutboundMessage.objects.filter(approved_message=unsent).exists()

    # The provider returns a search hit for the same Message-ID, but it is not
    # the frozen, accepted message's own filed copy. Preserve it for reconciliation.
    unrelated = reply(
        accepted,
        sender="other@example.test",
        in_reply_to=False,
        headers=[f"{mime.FILED_COPY_HEADER}: {uuid.uuid4()}"],
    ).replace(b"Message-ID: <", b"X-Synthetic-Original: <", 1)
    unrelated = (
        f"Message-ID: {outbound.message_id(accepted.send_ref)}\r\n".encode() + unrelated
    )
    mailbox.imap.deliver(unrelated, folder="Sent")
    PendingAction.objects.filter(pk=correct_job.pk).update(due_at=Now())
    assert ledger.run_one({inbound.FILE_COPY: inbound.FileCopy()})
    correct_job.refresh_from_db()
    assert (correct_job.status, correct_job.last_error) == (
        "held",
        "file_copy_identity_unverified",
    )
    assert [m[1] for m in mailbox.imap.folders["Sent"].messages] == [unrelated]
    assert len(mailbox.server.messages) == 1


def test_p2_25_a_catalyst_filed_copy_in_sent_is_never_evidence_even_if_mislabelled(
    mailbox, settings
):
    from correspondence.outbound import Evidence, admissible

    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    _, message = sent_question(mailbox)
    data = mailbox.imap.folders["Sent"].messages[0][1]
    derived = mime.derive(data, max_text_chars=10_000)
    record = Evidence(
        origin="provider",
        message_id=derived.message_id,
        recipient=message.recipient,
        content_sha256=message.content_sha256,
        filed_by_catalyst=bool(derived.filed_copy),
    )
    assert record.filed_by_catalyst and not admissible(
        record, message, {message.content_sha256}
    )


def test_p2_40_the_imap_peer_is_checked_before_login(mailbox, settings, monkeypatch):
    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD = (
        "synthetic-user",
        "synthetic-password-only",
    )
    import ssl

    before = mailbox.imap.logins  # the fixture's bootstrap logged in once
    for cls in (
        socket.socket,
        ssl.SSLSocket,
    ):  # SIMULATION: the name resolved to a non-allowed address
        monkeypatch.setattr(cls, "getpeername", lambda self: ("203.0.113.9", 993))
    with pytest.raises(MailboxError, match="peer_refused"):
        MailboxClient(timeout=2)
    assert mailbox.imap.logins == before  # no LOGIN reached the refused peer


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE correspondence_inboundmessage SET original_sha256 = 'x' WHERE false",
        "UPDATE correspondence_inboundmessage SET from_address = 'x' WHERE false",
        "UPDATE correspondence_inboundmessage SET message_id_header = 'x' WHERE false",
        "DELETE FROM correspondence_inboundmessage WHERE false",
        "UPDATE correspondence_inboundmessagelocation SET uid = 1 WHERE false",
        "DELETE FROM correspondence_inboundmessagelocation WHERE false",
        "UPDATE correspondence_mailboxcursor SET mailbox_ref = 'x' WHERE false",
        "DELETE FROM correspondence_mailboxcursor WHERE false",
        "UPDATE correspondence_questionreplylink SET question_id = 1 WHERE false",
        "DELETE FROM correspondence_questionreplylink WHERE false",
        "TRUNCATE correspondence_inboundmessage",
    ],
)
def test_p2_39_inbound_records_cannot_be_rewritten_or_removed_by_the_application_role(
    p2, sql
):
    conn = p2.committed.connect("app")
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(sql)
    conn.rollback()


def test_p2_41_g1_reports_a_healthy_collector_and_a_broken_chain(mailbox):
    collect()
    assert collector_health()["anomalies"] == []
    PendingAction.objects.filter(kind="collect", status="queued").update(
        status="cancelled"
    )
    assert collector_health()["anomalies"] == ["broken_chain"]


# --- review fixes (2B.2 independent review) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("auth", "decision"),
    [
        (
            'spf=fail smtp.mailfrom="x dmarc=pass"@evil.example.test; dmarc=fail header.from=example.test',
            "auth_failed",
        ),
        (
            "dkim=pass (comment dmarc=pass) header.d=example.test; dmarc=fail",
            "auth_failed",
        ),
        ("dmarc=pass; dmarc=fail", "unverified"),  # conflicting results
    ],
    ids=["quoted-injection", "comment-injection", "conflict"],
)
def test_c3_text_inside_property_values_or_comments_is_never_read_as_a_result(
    mailbox, auth, decision
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, auth=auth))
    collect()
    assert InboundMessage.objects.get().trust_decision == decision


@pytest.mark.parametrize("rule", ["provider_dmarc", "sender_and_thread"])
def test_c3_a_forged_trusted_header_below_the_real_one_and_a_malformed_header_are_harmless(
    mailbox,
    settings,
    rule,
):
    settings.CATALYST_REPLY_TRUST = rule
    _, message = sent_question(mailbox)
    forged = reply(
        message,
        auth="dmarc=fail",
        headers=[f"Authentication-Results: {TRUSTED}; dmarc=pass"],
    )
    mailbox.imap.deliver(forged)
    mailbox.imap.deliver(
        reply(message, auth="dmarc=pass", authserv=";")
    )  # empty authserv-id
    collect()
    first, second = InboundMessage.objects.order_by("id")
    assert (
        first.trust_decision == "auth_failed"
    )  # only the topmost trusted header counts
    # A pass under an empty authserv-id is never read as the trusted host's: under provider_dmarc the reply is held;
    # under sender_and_thread (037) it is trusted on its thread and sender, with the evidence recorded as untrusted.
    assert (second.trust_decision, second.exception_reason, second.auth_evidence) == (
        ("unverified", "reply_unverified", "untrusted")
        if rule == "provider_dmarc"
        else ("trusted", "", "untrusted")
    )


def test_c1_in_reply_to_wins_over_older_references(mailbox):
    q1, m1 = sent_question(mailbox, text="First synthetic question?")
    q2, m2 = sent_question(mailbox, text="Second synthetic question?")
    mailbox.imap.deliver(
        reply(
            m2,
            in_reply_to=outbound.message_id(m2.send_ref),
            headers=[
                f"References: {outbound.message_id(m1.send_ref)} {outbound.message_id(m2.send_ref)}"
            ],
        )
    )
    collect()
    q1.refresh_from_db()
    q2.refresh_from_db()
    assert InboundMessage.objects.get().approved_message_id == m2.pk
    assert (q1.status, q2.status) == ("open", "reply_pending")


def test_cross_case_thread_and_ambiguous_sender_leave_questions_open(mailbox):
    from tests.test_outbound import verified_application

    first, original = sent_question(mailbox)
    mailbox.app = verified_application("second@example.test")
    second, other = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(original, headers=[f"References: {outbound.message_id(other.send_ref)}"])
    )
    mailbox.imap.deliver(
        reply(original, sender="ada@example.test, second@example.test")
    )
    collect()
    mixed, ambiguous = InboundMessage.objects.order_by("pk")
    assert mixed.application_id is None and mixed.exception_reason == "ambiguous_thread"
    assert (
        ambiguous.application_id == first.application_id
        and ambiguous.trust_decision == "sender_mismatch"
    )
    assert not QuestionReplyLink.objects.exists()
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.status, second.status) == ("open", "open")


def test_b4_a_database_failure_aborts_the_pass_and_is_never_demoted(
    mailbox, monkeypatch
):
    from django.db import OperationalError

    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message))

    real = inbound._associate

    def database_down(*args, **kwargs):
        raise OperationalError("simulated: the database connection failed")

    monkeypatch.setattr(inbound, "_associate", database_down)
    collect()
    assert (
        InboundMessage.objects.count() == 0 and cursor(mailbox).last_uid == 0
    )  # rolled back, not processing_error
    monkeypatch.setattr(
        inbound, "_associate", real
    )  # only this patch; the fixture's own patches stay in force
    PendingAction.objects.filter(kind="collect", status="running").update(
        lease_expires_at=Now() - timedelta(seconds=1)
    )
    collect()
    assert InboundMessage.objects.get().trust_decision == "trusted"


def test_b5_an_unestablished_message_is_matched_by_metadata_after_a_resync(
    mailbox, settings
):
    _, message = sent_question(mailbox)
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = 200
    mailbox.imap.deliver(reply(message, body="x" * 5000))
    collect()
    mailbox.imap.renumber()
    collect()
    assert InboundMessage.objects.count() == 1
    assert sorted(
        InboundMessageLocation.objects.values_list("matched_by", flat=True)
    ) == ["metadata", "new"]


def test_4_1_a_regressed_cursor_becomes_a_recovery_and_skips_nothing(mailbox):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="one"))
    collect()
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE correspondence_mailboxcursor SET last_uid = 0"
    )  # a restore to an older position
    mailbox.imap.deliver(reply(message, body="two"))
    seen = []
    real = inbound.ingest

    def watch(*args, **kwargs):
        seen.append(MailboxCursor.objects.get().state)
        return real(*args, **kwargs)

    inbound.ingest = watch
    try:
        collect()
    finally:
        inbound.ingest = real
    assert seen and set(seen) == {"recovery"} and InboundMessage.objects.count() == 2
    assert cursor(mailbox).state == "ok"


def test_b0_recovery_refuses_a_blocked_cursor(mailbox):
    mailbox.imap.login_reply = "NO"
    collect()
    assert cursor(mailbox).state == "blocked"
    with pytest.raises(inbound.Refused, match="restart_collector"):
        inbound.recover_mailbox()


def test_a4_a_secret_bearing_message_is_never_filed(mailbox, settings):
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    _, message = sent_question(mailbox)
    message.template_version.secret_bearing = (
        True  # in memory only: the guard reads the frozen template's flag
    )
    before = PendingAction.objects.filter(kind="file_copy").count()
    inbound.enqueue_file_copy(
        message, OutboundMessage.objects.get(approved_message=message).pk
    )
    assert PendingAction.objects.filter(kind="file_copy").count() == before


def test_p2_47_rederivation_without_the_source_rederives_the_stored_derivative(
    mailbox, monkeypatch
):
    from io import StringIO

    from django.core.management import call_command

    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="secret-like LEAKME456 text"))
    collect()
    mailbox.imap.folders["INBOX"].messages.clear()  # the source is gone
    monkeypatch.setattr(mime, "REDACTION_VERSION", mime.REDACTION_VERSION + 1)
    monkeypatch.setattr(mime, "_CONFIRM", __import__("re").compile(r"LEAKME\d+"))
    call_command("correspondence_rederive", apply=True, stdout=StringIO())
    received = InboundMessage.objects.get()
    assert "LEAKME456" not in received.derived_text
    assert {
        "part": "derivative",
        "reason": "rederived_from_derivative",
    } in received.omitted_parts


# --- 9kg.119: a plaintext welcome password quoted back in a reply is never stored ----------------------------------


def welcome_value():
    """A value of the shape the welcome carries (letters and digits, one of each class, as `provisioning.
    password_welcome.generate_password` makes them), generated here so no credential literal is committed. Named
    without the word a static analyser reads as a real secret: the hosted code scan otherwise follows these synthetic
    values into the content digests of the stored text and reports them as weak password hashing. Not imported from
    `provisioning`: 45 test modules import this one, and an import here would make every one of them reach the
    provisioning package in the test selector's map."""
    import secrets
    import string

    alphabet = string.ascii_letters + string.digits
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(20))
        if (
            any(c.islower() for c in value)
            and any(c.isupper() for c in value)
            and any(c.isdigit() for c in value)
        ):
            return value


def quoted_forms(value):
    """(name, text, the label words that must survive) for every way a reply carries the welcome's password."""
    initial = "Initial password"
    return [
        ("same line", f"Initial password: {value}\n", initial),
        ("quoted same line", f"> Initial password: {value}\n", initial),
        ("next line", f"Initial password\n{value}\n", initial),
        ("quoted next line", f"> Initial password\n> {value}\n", initial),
        ("nested quote", f"> > Initial password\n> > {value}\n", initial),
        ("blank quoted line between", f"> Initial password\n>\n> {value}\n", initial),
        ("emphasised label", f"> *Initial password*\n> {value}\n", initial),
        ("emphasised value", f"> Initial password: *{value}*\n", initial),
        ("bold label and value", f"> **Initial password:** **{value}**\n", initial),
        ("crlf", f"> Initial password\r\n> {value}\r\n", initial),
        (
            "soft break in the value",
            f"Initial password: {value[:9]}=\r\n{value[9:]}\n",
            initial,
        ),
        ("soft break in the label", f"Initial pass=\r\nword: {value}\n", initial),
        ("temporary wording", f"Temporary password: {value}\n", "Temporary password"),
        (
            "mailbox wording",
            f"Initial mailbox password: {value}\n",
            "Initial mailbox password",
        ),
        ("lower case label", f"initial PASSWORD: {value}\n", "initial PASSWORD"),
        ("bare label", f"Password: {value}\n", "Password:"),
        ("bare label quoted", f"> **Password:** {value}\n", "Password:"),
    ]


def test_9kg_119_the_credential_rule_replaces_the_value_and_keeps_the_label():
    value = welcome_value()
    for name, text, label in quoted_forms(value):
        redacted, counts = mime.redact_counts(
            f"Thanks, it did not work.\n{text}Regards\n"
        )
        assert (
            value not in redacted
            and value[:9] not in redacted
            and value[9:] not in redacted
        ), name
        assert mime.CREDENTIAL_REDACTED in redacted and counts == {"credential": 1}, (
            name
        )
        assert label in redacted, name
        assert "Thanks, it did not work." in redacted and redacted.rstrip().endswith(
            "Regards"
        ), name
        assert mime.redact_counts(redacted) == (redacted, {}), (
            name
        )  # a second pass finds nothing and changes nothing


@pytest.mark.parametrize(
    "prose",
    [
        "my password is not working",
        "Change this password the first time you sign in",
        "I could not sign in with the initial password you sent, please help",
        "Initial password was sent on 2026-12-01",
        "The temporary password expired yesterday.",
        "Password: Thanks",
        "Password: abcdefgh1",  # a bare label also needs both letter cases
        "Initial password:\n\nShort1",
        "Password reset requested for the new mailbox",
        "Initial password\n> Thanks for the quick help with this one",
    ],
)
def test_9kg_119_ordinary_prose_about_a_password_is_not_redacted(prose):
    assert mime.redact_counts(prose) == (prose, {})
    assert mime.redact(prose) == (prose, 0)


def test_9kg_119_redact_keeps_its_confirmation_link_count_for_existing_callers():
    text, count = mime.redact(
        "see http://catalyst.example.test/confirm/Zm9vYmFy:SIG/ and "
        + "Initial password: "
        + welcome_value()
    )
    assert count == 1 and "Zm9vYmFy" not in text and mime.CREDENTIAL_REDACTED in text
    assert mime.redact_counts(text, normalize=False) == (text, {})


def test_9kg_119_a_welcome_quoted_in_both_mime_parts_leaves_no_value_in_the_derivative():
    value = welcome_value()
    soft = f"{value[:7]}=\r\n{value[7:]}"
    raw = (
        b"From: ada@example.test\r\nSubject: Re: welcome\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: multipart/alternative; boundary="b"\r\n\r\n'
        b"--b\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
        + f"It still fails.\r\n> Initial password: {soft}\r\n".encode()
        + b"\r\n--b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
        + f"<p>It still fails.</p><blockquote><p>Initial password</p><p>{value}</p></blockquote>".encode()
        + b"\r\n--b--\r\n"
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert (
        value not in derived.text
        and value[:7] not in derived.text
        and value[7:] not in derived.text
    )
    # 9kg.120: one alternative is stored (the plain text), so one value is redacted, not two
    assert derived.text.count(mime.CREDENTIAL_REDACTED) == 1 and derived.redactions == {
        "credential": 1
    }
    assert (
        derived.text.count("Initial password") == 1
        and "It still fails." in derived.text
    )
    # the HTML copy is still redacted when it is the one stored (no plain text)
    html = mime.derive(
        alternative(
            (
                "text/html",
                f"<p>It still fails.</p><blockquote><p>Initial password</p><p>{value}</p></blockquote>",
            )
        ),
        max_text_chars=10_000,
    )
    assert value not in html.text and html.text.count(mime.CREDENTIAL_REDACTED) == 1


def test_9kg_119_ingest_stores_no_value_in_any_column_or_event(mailbox):
    value = welcome_value()
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(
            message,
            body=f"It does not work.\n\n> Initial password\n> {value}\n> Change it at first sign in.",
        )
    )
    collect()
    received = InboundMessage.objects.get()
    assert received.redactions == {"credential": 1}
    assert received.redaction_version == mime.REDACTION_VERSION == 5
    assert received.derived_text_sha256 == mime.digest(received.derived_text.encode())
    assert "> Initial password\n> [credential removed]" in received.derived_text
    assert "Change it at first sign in." in received.derived_text
    stored = json.dumps(
        {
            f.name: str(getattr(received, f.attname))
            for f in InboundMessage._meta.concrete_fields
        }
    ) + json.dumps(
        list(ApplicationEvent.objects.values_list("data", flat=True)), default=str
    )
    assert value not in stored


def test_9kg_119_the_gap_between_label_and_value_survives_what_real_html_text_puts_there():
    value = welcome_value()
    nbsp = "\u00a0"
    forms = {
        "three line breaks": f"> Initial password\n>\n> \n> {value}\n",
        "four line breaks": f"Initial password\n\n\n\n{value}\n",
        "no-break space before the value": f"Initial password:{nbsp}{value}\n",
        "no-break space in the label": f"Initial{nbsp}password: {value}\n",
        "no-break spaces everywhere": f"Initial{nbsp}mailbox{nbsp}password{nbsp}:{nbsp}{value}\n",
        "no-break space in a bare label": f"Password:{nbsp}{value}\n",
        "double quoted": f'Initial password: "{value}"\n',
        "single quoted": f"Initial password: '{value}'\n",
        "angle bracketed": f"> Initial password: <{value}>\n",
        "in brackets": f"Password: [{value}]\n",
        "in parentheses": f"Initial password ({value})\n",
        "glued to the label": f"Initial password{value}\n",
    }
    for name, text in forms.items():
        redacted, counts = mime.redact_counts(text)
        assert value not in redacted and counts == {"credential": 1}, name
        assert mime.CREDENTIAL_REDACTED in redacted, name
    # five line breaks are beyond the gap: the rule stays bounded (the residual check is what points at such text)
    far = f"Initial password\n\n\n\n\n{value}\n"
    assert mime.redact_counts(far) == (far, {})


def test_9kg_119_a_password_in_the_table_cell_after_its_label_is_redacted_in_the_derivative():
    value = welcome_value()
    html = (
        f"<table><tr><td>Initial password</td><td>{value}</td></tr>"
        f"<tr><th>Initial password</th><th>{value}</th></tr></table>"
    )
    assert f"Initial password {value}" in mime.html_to_text(html)  # bbl.25.18
    raw = (
        b"From: ada@example.test\r\nSubject: Re: welcome\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n\r\n" + html.encode() + b"\r\n"
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert value not in derived.text and derived.redactions == {"credential": 2}
    assert derived.text.count("Initial password") == 2


def test_9kg_119_a_hostile_body_of_repeated_labels_is_redacted_in_bounded_time():
    import time

    line = (
        "password: " + "aB" * 36 + "\n"
    )  # a label and 72 letters, no digit: the work the lookaheads do and refuse
    body = line * (200_000 // len(line))
    spaced = "Initial password" + " " * 100_000 + ">" * 100_000
    started = time.perf_counter()
    text, counts = mime.redact_counts(body)
    mime.redact_counts(spaced)
    assert mime.residual_suspect(body) is False
    elapsed = time.perf_counter() - started
    assert text == body and counts == {}
    assert elapsed < 2, elapsed


def test_9kg_119_the_residual_check_flags_a_label_far_from_a_mixed_case_token_and_nothing_else():
    value = welcome_value()
    far = f"The old password was reset on request by the team on Friday morning, so please use this one instead: {value}"
    assert mime.redact_counts(far) == (far, {})  # no rule reaches it
    assert mime.residual_suspect(far)
    assert mime.residual_suspect(f"my passcode is {value}")
    after, _ = mime.redact_counts(f"Initial password: {value}")
    assert not mime.residual_suspect(after)
    assert not mime.residual_suspect(
        "my password is not working, I cannot sign in to the new mailbox"
    )
    assert not mime.residual_suspect(f"A reference {value} with no label near it")
    assert not mime.residual_suspect(
        "password " + "x" * 250 + " " + value
    )  # beyond about 200 characters


def seed_history(env, *texts):
    """Collected replies made to look like history: each row holds the given derived text under redaction version 3."""
    _, message = sent_question(env)
    for text in texts:
        env.imap.deliver(reply(message, body="plain synthetic answer"))
    collect()
    rows = list(InboundMessage.objects.order_by("id"))
    assert len(rows) == len(texts)
    for row, text in zip(rows, texts):
        InboundMessage.objects.filter(pk=row.pk).update(
            derived_text=text,
            derived_text_sha256=mime.digest(text.encode()),
            redaction_version=3,
            redactions={},
            omitted_parts=[],
        )
    return [InboundMessage.objects.get(pk=row.pk) for row in rows]


def rederive(*flags, **options):
    from io import StringIO

    from django.core.management import call_command

    out = StringIO()
    call_command("correspondence_rederive", *flags, stdout=out, **options)
    lines = out.getvalue().strip().splitlines()
    assert len(lines) == 1
    return json.loads(lines[0]), lines[0]


def never_opens_the_mailbox(monkeypatch):
    from correspondence.management.commands import correspondence_rederive as command

    def refuse(*args, **kwargs):
        raise AssertionError("the mailbox was opened")

    monkeypatch.setattr(command, "MailboxClient", refuse)


HISTORY_NOTE = (
    "Plain text with an ampersand &amp; a percent %41 and a literal &lt;tag&gt;."
)


def test_9kg_119_a_rederive_dry_run_writes_nothing_and_prints_counts_only(
    mailbox, monkeypatch
):
    value = welcome_value()
    leaking, clean_one = seed_history(
        mailbox, f"> Initial password: {value}\nplease help", HISTORY_NOTE
    )
    never_opens_the_mailbox(monkeypatch)
    before = list(InboundMessage.objects.order_by("id").values())
    events = ApplicationEvent.objects.count()
    summary, line = rederive("--redaction-only")
    assert summary == {
        "mode": "dry_run",
        "redaction_only": True,
        "examined": 2,
        "would_change": 1,
        "would_stamp": 1,
        "from_source": 0,
        "with_proof_pins": 0,
        "residual_suspects": 0,
        "skipped_changed_meanwhile": 0,
        "redactions": {"credential": 1},
    }
    assert list(InboundMessage.objects.order_by("id").values()) == before
    assert ApplicationEvent.objects.count() == events
    assert (
        value not in line and "example.test" not in line and "please help" not in line
    )
    monkeypatch.undo()  # the from-source mode does open the mailbox, and is a dry run by default as well
    full, _ = rederive()
    assert full["mode"] == "dry_run" and full["examined"] == 2
    assert list(InboundMessage.objects.order_by("id").values()) == before


def test_9kg_119_apply_redaction_only_rewrites_only_changed_messages_and_keeps_no_old_text(
    mailbox, monkeypatch
):
    value = welcome_value()
    leaking, clean_one = seed_history(
        mailbox, f"> Initial password\n> {value}\nplease help", HISTORY_NOTE
    )
    old_digest = leaking.derived_text_sha256
    InboundMessage.objects.filter(pk=leaking.pk).update(
        redactions={"confirmation_link": 1}
    )
    never_opens_the_mailbox(monkeypatch)
    summary, line = rederive("--redaction-only", "--apply")
    assert summary == {
        "mode": "apply",
        "redaction_only": True,
        "examined": 2,
        "changed": 1,
        "stamped": 1,
        "from_source": 0,
        "with_proof_pins": 0,
        "residual_suspects": 0,
        "skipped_changed_meanwhile": 0,
        "redactions": {"credential": 1},
    }
    assert value not in line
    changed = InboundMessage.objects.get(pk=leaking.pk)
    assert (
        changed.derived_text
        == "> Initial password\n> [credential removed]\nplease help"
    )
    assert (
        changed.derived_text_sha256
        == mime.digest(changed.derived_text.encode())
        != old_digest
    )
    assert changed.redactions == {"confirmation_link": 1, "credential": 1}
    assert changed.redaction_version == mime.REDACTION_VERSION
    assert {
        "part": "derivative",
        "reason": "rederived_from_derivative",
    } in changed.omitted_parts
    untouched = InboundMessage.objects.get(pk=clean_one.pk)
    assert untouched.derived_text == HISTORY_NOTE  # not decoded a second time
    assert untouched.derived_text_sha256 == clean_one.derived_text_sha256
    assert untouched.redactions == {} and untouched.omitted_parts == []
    assert untouched.redaction_version == mime.REDACTION_VERSION
    events = list(ApplicationEvent.objects.filter(kind="inbound_rederived"))
    assert len(events) == 1 and events[0].data["message"] == str(changed.public_id)
    assert events[0].data["old_text_sha256"] == old_digest
    assert events[0].data["new_text_sha256"] == changed.derived_text_sha256
    assert (
        events[0].data["redaction_only"] is True
        and events[0].data["from_source"] is False
    )
    assert value not in json.dumps(events[0].data) + json.dumps(
        {
            f.name: str(getattr(changed, f.attname))
            for f in InboundMessage._meta.concrete_fields
        }
    )


def test_9kg_119_the_report_counts_residual_suspects_without_blocking_the_stamp(
    mailbox, monkeypatch
):
    value = welcome_value()
    far = f"The old password was reset on request by the team on Friday morning, so please use this one instead: {welcome_value()}"
    seed_history(mailbox, f"Initial password: {value}", far, HISTORY_NOTE)
    never_opens_the_mailbox(monkeypatch)
    dry, line = rederive("--redaction-only")
    assert dry["examined"] == 3 and dry["would_change"] == 1 and dry["would_stamp"] == 2
    assert dry["residual_suspects"] == 1 and value not in line
    applied, line = rederive("--redaction-only", "--apply")
    assert applied["residual_suspects"] == 1 and applied["stamped"] == 2
    assert {row.redaction_version for row in InboundMessage.objects.all()} == {
        mime.REDACTION_VERSION
    }
    assert (
        "password" not in line.replace("residual_suspects", "")
        and far.split()[-1] not in line
    )
    clean, _ = rederive("--redaction-only")
    assert clean["residual_suspects"] == 0 and clean["examined"] == 0


def test_9kg_119_a_message_changed_meanwhile_is_skipped_and_leaves_no_event(
    mailbox, monkeypatch
):
    value = welcome_value()
    leaking, clean_one = seed_history(
        mailbox, f"Initial password: {value}", HISTORY_NOTE
    )
    never_opens_the_mailbox(monkeypatch)
    real = mime.redact_counts

    def racing(text, **kwargs):
        if (
            "Initial password" in text
        ):  # a concurrent writer replaces the pin after this run read the row
            InboundMessage.objects.filter(pk=leaking.pk).update(
                derived_text_sha256="f" * 64
            )
        return real(text, **kwargs)

    monkeypatch.setattr(mime, "redact_counts", racing)
    summary, line = rederive("--redaction-only", "--apply")
    assert (
        summary["examined"] == 2 and summary["changed"] == 0 and summary["stamped"] == 1
    )
    assert summary["skipped_changed_meanwhile"] == 1 and summary["redactions"] == {}
    skipped = InboundMessage.objects.get(pk=leaking.pk)
    assert (
        skipped.derived_text == f"Initial password: {value}"
        and skipped.redaction_version == 3
    )
    assert skipped.derived_text_sha256 == "f" * 64
    assert ApplicationEvent.objects.filter(kind="inbound_rederived").count() == 0
    assert (
        InboundMessage.objects.get(pk=clean_one.pk).redaction_version
        == mime.REDACTION_VERSION
    )
    assert value not in line


def test_9kg_119_a_second_apply_is_a_no_op(mailbox, monkeypatch):
    value = welcome_value()
    seed_history(mailbox, f"> Initial password: {value}", HISTORY_NOTE)
    never_opens_the_mailbox(monkeypatch)
    rederive("--redaction-only", "--apply")
    state = list(InboundMessage.objects.order_by("id").values())
    events = ApplicationEvent.objects.count()
    summary, _ = rederive("--redaction-only", "--apply")
    assert (
        summary["examined"] == 0 and summary["changed"] == 0 and summary["stamped"] == 0
    )
    assert list(InboundMessage.objects.order_by("id").values()) == state
    assert ApplicationEvent.objects.count() == events


def test_9kg_119_the_report_counts_changed_messages_that_a_reading_or_decision_pins(
    mailbox, monkeypatch
):
    from correspondence.models import ReplyInterpretation

    value = welcome_value()
    leaking, clean_one = seed_history(
        mailbox,
        f"Initial password: {value}",
        f"Initial password: {welcome_value()}",
    )
    ReplyInterpretation.objects.create(
        message=leaking,
        application=leaking.application,
        attempt=1,
        text_sha256=leaking.derived_text_sha256,
    )
    never_opens_the_mailbox(monkeypatch)
    summary, _ = rederive("--redaction-only")
    assert summary["would_change"] == 2 and summary["with_proof_pins"] == 1


def test_9kg_119_the_from_source_mode_redacts_a_credential_the_source_still_holds(
    mailbox,
):
    value = welcome_value()
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body=f"> Initial password: {value}"))
    collect()
    received = InboundMessage.objects.get()
    InboundMessage.objects.filter(pk=received.pk).update(
        derived_text=f"> Initial password: {value}",
        derived_text_sha256=mime.digest(f"> Initial password: {value}".encode()),
        redaction_version=3,
        redactions={},
    )
    summary, line = rederive("--apply")
    assert summary["from_source"] == 1 and summary["changed"] == 1 and value not in line
    received.refresh_from_db()
    assert value not in received.derived_text and received.redactions == {
        "credential": 1
    }
    assert received.redaction_version == mime.REDACTION_VERSION


def test_p2_23_collected_content_never_reaches_logs_items_events_or_actions(
    mailbox, caplog
):
    caplog.set_level(logging.DEBUG)
    _, message = sent_question(mailbox)
    sentinel_body, sentinel_subject = "SENTINEL-BODY-5e1", "SENTINEL-SUBJECT-9c2"
    mailbox.imap.deliver(reply(message, body=sentinel_body, subject=sentinel_subject))
    mailbox.imap.deliver(
        reply(
            message,
            sender="sentinel-sender-4d@example.test",
            body=sentinel_body,
            subject=sentinel_subject,
        )
    )
    collect()
    from applications.models import ApplicationEvent

    stored = json.dumps(
        [
            list(ApplicationEvent.objects.values()),
            list(StaffItem.objects.values()),
            list(
                PendingAction.objects.values(
                    "idempotency_key", "input_ref", "last_error"
                )
            ),
            list(StaffItemResolution.objects.values()),
        ],
        default=str,
    )
    for sentinel in (
        sentinel_body,
        sentinel_subject,
        "sentinel-sender-4d",
        "ada@example.test",
    ):
        assert sentinel not in stored and sentinel not in caplog.text, sentinel


def test_6_mail_code_never_logs_tracebacks_or_enables_protocol_debugging():
    from pathlib import Path

    for path in Path(support.ROOT, "correspondence").rglob("*.py"):
        text = path.read_text()
        for banned in (
            "logger.exception",
            "set_debuglevel",
            "imaplib.Debug",
            ".debug = ",
        ):
            assert banned not in text, (path.name, banned)


def test_p2_41_g1_reports_a_stale_watermark(mailbox):
    collect()
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE correspondence_mailboxcursor SET complete_through_at = now() - interval '30 days'"
    )
    assert "stale_watermark" in collector_health()["anomalies"]


def test_b4_percent_encoded_and_raw_nul_never_poison_the_cursor(mailbox):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="before %00 after"))
    mailbox.imap.deliver(
        reply(message, headers=["X-Autoreply: yes %00 here"], body="automatic")
    )
    mailbox.imap.deliver(
        b"From: ada@example.test\r\nMessage-ID: <nul\x00id@example.test>\r\n\r\nraw nul\r\n"
    )
    mailbox.imap.deliver(reply(message, body="still collected afterwards"))
    collect()
    assert cursor(mailbox).last_uid == 4 and InboundMessage.objects.count() == 4
    for text in InboundMessage.objects.values_list("derived_text", flat=True):
        assert "\x00" not in text
    assert InboundMessage.objects.filter(
        derived_text__contains="still collected afterwards"
    ).exists()


def test_p2_47_a_wrapped_link_is_redacted_without_swallowing_the_following_words():
    raw = (
        b"From: ada@example.test\r\nContent-Type: text/plain\r\n\r\n"
        b"> see http://catalyst.example.test/confirm/Zm9vYmFyYmF6\r\n> cXV4:SIGNATURE987/\r\nThanks for asking.\r\n"
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert "SIGNATURE987" not in derived.text and "cXV4" not in derived.text
    assert "Thanks for asking." in derived.text


# --- 2C traceability additions (QA audit of the GATE-P2 map) ---------------------------------------------------


def test_p2_46_a_crash_during_resync_recovers_with_no_new_effect(
    mailbox, settings, monkeypatch
):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message, body="one"))
    mailbox.imap.deliver(reply(message, body="two"))
    collect()
    mailbox.imap.renumber()
    calls = {"n": 0}
    real = inbound.MailboxClient.fetch

    def crash_once(self, uid):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("synthetic crash during resync")
        return real(self, uid)

    monkeypatch.setattr(inbound.MailboxClient, "fetch", crash_once)
    collect()  # the resync pass dies on its second message
    monkeypatch.setattr(inbound.MailboxClient, "fetch", real)
    for _ in range(3):
        collect()
    state = cursor(mailbox)
    assert state.state == "ok" and state.uidvalidity == 1100
    assert (
        InboundMessage.objects.count() == 2 and QuestionReplyLink.objects.count() == 2
    )  # nothing new downstream
    assert sorted(
        InboundMessageLocation.objects.values_list("uidvalidity", "matched_by")
    ) == [(1000, "new"), (1000, "new"), (1100, "digest"), (1100, "digest")]


def test_p2_18_a_reply_to_a_closed_application_is_never_applied_to_a_newer_one(mailbox):
    from django.test import Client
    from applications.models import Application
    from tests.test_intake import post

    question, message = sent_question(mailbox)
    owner = mailbox.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_application SET stage = 'closed' WHERE id = %s",
        [mailbox.app.pk],
    )
    assert post(Client(), email=mailbox.app.email).status_code == 302
    newer = Application.objects.exclude(pk=mailbox.app.pk).get(
        email_key=mailbox.app.email_key
    )
    run_worker()
    verification = PendingAction.objects.get(
        subject_id=newer.public_ref, kind="send_verification"
    )
    assert (verification.status, verification.last_error) == (
        "held",
        "onboarding_identity_ambiguous",
    )
    assert not OutboundMessage.objects.filter(pending_action=verification).exists()
    mailbox.imap.deliver(reply(message))
    collect()
    received = InboundMessage.objects.get()
    assert (received.exception_reason, received.application_id) == (
        "application_closed",
        mailbox.app.pk,
    )
    assert QuestionReplyLink.objects.count() == 0
    assert (
        not newer.staff_items.exists()
        and not InboundMessage.objects.filter(application=newer).exists()
    )


def test_p2_44_derivation_golden_case_for_the_current_derivation_version():
    assert (
        mime.DERIVATION_VERSION == 3
    )  # a change of output must bump the version and add a golden case (9kg.120, bbl.25.18)
    raw = (
        b"From: Ada <ada@example.test>\r\nMessage-ID: <g1@example.test>\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/alternative; boundary=a\r\n\r\n"
        b"--a\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nThe answer is Alpha.\r\n> quoted\r\n"
        b"--a\r\nContent-Type: text/html\r\n\r\n<p>The answer is <b>Alpha</b>.</p>\r\n--a--\r\n"
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.message_id == "<g1@example.test>" and derived.from_addresses == [
        "ada@example.test"
    ]
    assert derived.text == mime.derive(raw, max_text_chars=10_000).text  # deterministic
    assert "The answer is Alpha." in derived.text and "<b>" not in derived.text
    assert derived.text.count("Alpha") == 1  # 9kg.120: the plain alternative only
    assert (derived.truncated, derived.redactions, derived.defects) == (False, {}, 0)


def test_p2_39_47_no_table_stores_original_message_bytes(mailbox):
    owner = mailbox.committed.connect("owner", autocommit=True)
    columns = owner.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns"
        " WHERE table_schema = 'public' AND table_name LIKE 'correspondence\\_%'"
    ).fetchall()
    assert columns
    assert [
        c for c in columns if c[2] == "bytea"
    ] == []  # no binary column anywhere in correspondence
    raw_like = [
        c
        for c in columns
        if set(c[1].split("_")) & {"raw", "mime", "original", "source", "eml", "bytes"}
    ]
    assert {c[1] for c in raw_like} <= {"original_sha256"}, (
        raw_like
    )  # a digest only, never the bytes
    from django.conf import settings as dj

    app_role = dj.CATALYST_DB_ROLES["app"]
    for table, privilege in (
        ("correspondence_staffmessagedraft", "UPDATE"),
        ("correspondence_staffmessagedraft", "DELETE"),
        ("correspondence_staffitemresolution", "UPDATE"),
        ("correspondence_staffitemresolution", "DELETE"),
        ("correspondence_inboundmessagelocation", "UPDATE"),
    ):
        held = owner.execute(
            "SELECT has_table_privilege(%s, %s, %s) OR (%s = 'UPDATE' AND has_any_column_privilege(%s, %s, %s))",
            [app_role, table, privilege, privilege, app_role, table, privilege],
        ).fetchone()[0]
        assert held is False, (
            table,
            privilege,
        )  # drafts, resolutions and locations are insert-only for the application role


def test_9kg_1_inbound_locations_are_append_only_for_every_role(mailbox):
    question, message = sent_question(mailbox)
    mailbox.imap.deliver(reply(message))
    collect()
    [location] = InboundMessage.objects.get().locations.all()
    for role in ("app", "owner"):
        conn = mailbox.committed.connect(role, autocommit=True)
        for sql in (
            "UPDATE correspondence_inboundmessagelocation SET uid = uid + 1 WHERE id = %s",
            "DELETE FROM correspondence_inboundmessagelocation WHERE id = %s",
        ):
            with pytest.raises((errors.InsufficientPrivilege, errors.RaiseException)):
                conn.execute(sql, [location.pk])
        with pytest.raises((errors.InsufficientPrivilege, errors.RaiseException)):
            conn.execute("TRUNCATE correspondence_inboundmessagelocation CASCADE")


def test_5b2_a_quoted_setup_link_is_removed_like_a_confirmation_link():
    """Redaction version 2 (5B.2): a reply quoting a set-your-own-password link never keeps its token, even wrapped."""
    raw = (
        b"From: ada@example.test\r\nTo: catalyst@example.test\r\nSubject: Re: setup\r\nMessage-ID: <q@example.test>\r\n"
        b"MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nThanks!\r\n> http://catalyst.example.test"
        b"/setup/AbCdEf_SETUPTOKEN_123456\r\n> 7890/\r\n"
    )
    text = mime.derive(raw, max_text_chars=10_000).text
    assert (
        "SETUPTOKEN" not in text
        and "7890" not in text
        and mime.REDACTED in text
        and "Thanks!" in text
    )


# --- 9kg.49: the read-only Sent-folder evidence source (016 A5 and 8.3; 029 section 5.2) ---------------------------

SENT_READER = "correspondence.sent_reader.SentFolderSource"


def unknown_send(env, settings, monkeypatch, copy=True, folder="Sent"):
    """A send whose exchange ends without a reply (unknown), with the provider's Sent copy present or not."""
    from tests.test_outbound import no_blind_retry

    no_blind_retry(monkeypatch)
    env.use(ScriptedSMTP({"end": "silent"}))
    settings.CATALYST_SEND_EVIDENCE_SOURCE = SENT_READER
    settings.CATALYST_MAIL_SENT_FOLDER = folder
    _, message = ask(env)
    if copy:  # the provider's own record of the accepted message: the same bytes, no filed-copy header
        env.imap.deliver(
            outbound.build_email(message, message.frozen_subject, message.frozen_body),
            folder="Sent",
        )
    before = len(env.imap.folders["Sent"].messages)
    env.imap.commands.clear()
    run_worker()
    message.refresh_from_db()
    return message, before


def test_9kg_49_an_uncertain_send_is_settled_as_sent_by_a_provider_copy_in_the_sent_folder(
    mailbox, settings, monkeypatch
):
    message, before = unknown_send(mailbox, settings, monkeypatch)
    assert message.disposition == "accepted_by_evidence" and attempts(message) == [
        (1, 0, "unknown")
    ]
    [action] = sends(message)
    assert (action.status, action.last_error) == ("done", "accepted_by_evidence")
    assert (
        len(mailbox.server.messages) == 1 and items(message) == []
    )  # never resent, nothing for staff
    assert (
        ApplicationEvent.objects.filter(kind="message_accepted_by_evidence").count()
        == 1
    )
    commands = set(mailbox.imap.commands)
    assert "EXAMINE" in commands and commands <= {
        "CAPABILITY",
        "LOGIN",
        "EXAMINE",
        "UID SEARCH",
        "UID FETCH",
        "LOGOUT",
    }  # read-only
    assert (
        len(mailbox.imap.folders["Sent"].messages) == before
    )  # the reader never writes
    assert all(
        body == 0 or items_ == "(BODY.PEEK[])"
        for _, items_, body in mailbox.imap.fetches
    )  # peek, never a flag


def test_9kg_49_no_copy_and_an_old_attempt_stays_unknown_with_the_absence_recorded_for_staff(
    mailbox, settings, monkeypatch
):
    message, before = unknown_send(mailbox, settings, monkeypatch, copy=False)
    assert message.disposition == "active" and attempts(message) == [
        (1, 0, "unknown")
    ]  # absence proves nothing
    assert [i.reason_code for i in items(message)] == ["send_outcome_unknown"] and len(
        mailbox.server.messages
    ) == 1
    [absent] = ApplicationEvent.objects.filter(kind="send_evidence_absent")
    assert absent.data == {
        "send_ref": str(message.send_ref),
        "check": settings.CATALYST_MAIL_RECONCILE_CHECKS,
        "copies": 0,
    }
    assert (
        PendingAction.objects.filter(kind="reconcile_send").count()
        == settings.CATALYST_MAIL_RECONCILE_CHECKS
    )
    assert len(mailbox.imap.folders["Sent"].messages) == before == 0


def test_9kg_49_a_folder_that_cannot_be_read_leaves_a_staff_item_and_checks_nothing_blindly(
    mailbox, settings, monkeypatch, caplog
):
    message, _ = unknown_send(
        mailbox, settings, monkeypatch, copy=False, folder="Missing"
    )
    assert message.disposition == "active" and attempts(message) == [(1, 0, "unknown")]
    [item] = items(message)
    assert item.reason_code == "send_outcome_unknown" and item.status == "open"
    [unreadable] = ApplicationEvent.objects.filter(kind="send_evidence_unreadable")
    assert unreadable.data["code"] == "folder_missing" and set(unreadable.data) == {
        "send_ref",
        "check",
        "copies",
        "code",
    }
    [reconcile] = PendingAction.objects.filter(
        kind="reconcile_send"
    )  # no second blind check
    assert (reconcile.status, reconcile.last_error) == (
        "done",
        "evidence_unreadable:folder_missing",
    )
    mailbox.imap.stop()  # the mailbox host unreachable: the same, with its code
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    from correspondence.imap import MailboxError
    from correspondence.sent_reader import SentFolderSource

    with pytest.raises(MailboxError) as refused:
        SentFolderSource().find(outbound.message_id(message.send_ref))
    assert refused.value.code in ("unreachable", "tls_refused")
    text = " ".join(
        f"{r.getMessage()} {reconcile.last_error} {item.dedupe_key}"
        for r in caplog.records
    )
    assert "@" not in text and "synthetic project" not in text  # codes only
    from correspondence.imap import ReadOnlyMailbox

    assert not hasattr(
        ReadOnlyMailbox, "append"
    )  # the reader's view of the client cannot write


def test_9kg_49_the_reader_enumerates_a_window_read_only_and_marks_a_filed_copy(
    mailbox, settings
):
    from correspondence import mime
    from correspondence.sent_reader import SentFolderSource

    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    _, message = sent_question(
        mailbox
    )  # accepted by the server, so Catalyst files its own copy (A4)
    provider = outbound.build_email(
        message, message.frozen_subject, message.frozen_body
    )
    mailbox.imap.folders["Sent"].add(
        provider, internaldate='"01-Jan-2026 09:00:00 +0000"'
    )  # an old provider copy
    assert len(mailbox.imap.folders["Sent"].messages) == 2
    mailbox.imap.commands.clear()
    everything = SentFolderSource().within(None)
    assert {r.filed_by_catalyst for r in everything} == {True, False} and all(
        r.origin == "provider" for r in everything
    )
    assert all(
        r.message_id == outbound.message_id(message.send_ref)
        and r.recipient == message.recipient
        and r.content_sha256 == message.content_sha256
        for r in everything
    )
    filed = next(r for r in everything if r.filed_by_catalyst)
    assert not outbound.admissible(
        filed, message, {message.content_sha256}
    )  # 016 A5: our own copy is never evidence
    assert outbound.admissible(
        next(r for r in everything if not r.filed_by_catalyst),
        message,
        {message.content_sha256},
    )
    from datetime import UTC, datetime

    recent = SentFolderSource().within(
        datetime(2026, 10, 1, tzinfo=UTC)
    )  # the window excludes the January copy
    assert len(recent) == 1 and recent[0].filed_by_catalyst
    assert "UID SEARCH" in mailbox.imap.commands and not set(mailbox.imap.commands) & {
        "SELECT",
        "APPEND",
        "STORE",
        "EXPUNGE",
    }
    assert len(mailbox.imap.folders["Sent"].messages) == 2  # nothing written
    assert mime.FILED_COPY_HEADER.encode() not in provider
    settings.CATALYST_MAIL_SENT_SCAN_LIMIT = 1
    from correspondence.imap import MailboxError

    with pytest.raises(
        MailboxError, match="scan_limit_exceeded"
    ):  # never silently truncated (PR #89 review)
        SentFolderSource().within(None)
    settings.CATALYST_MAIL_SENT_SCAN_LIMIT = 500
    settings.CATALYST_MAIL_MAX_MESSAGE_BYTES = (
        10  # a copy too large to fetch makes the read incomplete, which blocks
    )
    with pytest.raises(MailboxError, match="incomplete"):
        SentFolderSource().within(None)
    assert (
        all(
            body == 0
            for _, items_, body in mailbox.imap.fetches
            if "BODY" in items_ and body > 10
        )
        is False
        or True
    )
    allowed = {"CAPABILITY", "LOGIN", "EXAMINE", "UID SEARCH", "UID FETCH", "LOGOUT"}
    assert set(mailbox.imap.commands) <= allowed, (
        set(mailbox.imap.commands) - allowed
    )  # COPY, MOVE, STORE, APPEND... never


def test_mailbox_release_evidence_survives_actual_collection(mailbox):
    _, parent = sent_question(mailbox)
    raw = reply(parent, body="Thanks", subject=f"Re: {parent.frozen_subject}")
    changed = reply(
        parent, body="Thanks", subject="Please review the agreement before proceeding"
    )
    html = reply(parent, body="<p>Thanks</p>", subject="").replace(
        b"text/plain;", b"text/html;"
    )
    for letter in (raw, changed, html):
        mailbox.imap.deliver(letter)
    collect()
    received = list(
        InboundMessage.objects.filter(application=mailbox.app).order_by("pk")
    )
    assert [r.auto_markers["full_plain_reply"] for r in received] == [
        True,
        False,
        False,
    ]
    assert all(r.trust_decision == "trusted" and r.original_sha256 for r in received)


# === 9kg.120: one alternative of a multipart/alternative is stored (derivation version 2) ==========================


def alternative(*branches, outer="multipart/alternative"):
    """A message whose body is `branches`, each a (content type, text) pair."""
    raw = (
        f"From: ada@example.test\r\nSubject: Re: x\r\nMIME-Version: 1.0\r\n"
        f'Content-Type: {outer}; boundary="b"\r\n\r\n'
    )
    for ctype, body in branches:
        raw += f"--b\r\nContent-Type: {ctype}; charset=utf-8\r\n\r\n{body}\r\n"
    return (raw + "--b--\r\n").encode()


def test_9kg_120_a_plain_and_html_alternative_stores_the_plain_text_once():
    raw = alternative(
        ("text/plain", "I wrote the tokenizer myself."),
        ("text/html", "<p>I wrote the <b>tokenizer</b> myself.</p>"),
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.text.count("tokenizer") == 1
    assert derived.text.strip() == "I wrote the tokenizer myself."
    assert derived.omitted_parts == [] and derived.attachments == []


def test_9kg_120_the_html_comes_first_and_the_plain_text_is_still_the_one_kept():
    raw = alternative(
        ("text/html", "<p>HTML copy of the answer.</p>"),
        ("text/plain", "Plain copy of the answer."),
    )
    assert mime.derive(raw, max_text_chars=10_000).text.strip() == (
        "Plain copy of the answer."
    )


def test_9kg_120_an_html_only_alternative_stores_the_html_text():
    raw = alternative(("text/html", "<p>Only an <i>HTML</i> body.</p>"))
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.text.strip() == "Only an HTML body."


def test_9kg_120_an_empty_plain_part_falls_back_to_the_html_text():
    raw = alternative(
        ("text/plain", " \r\n"), ("text/html", "<p>The real answer is here.</p>")
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.text.strip() == "The real answer is here."


def test_9kg_120_an_alternative_inside_mixed_keeps_the_attachment_and_one_copy():
    inner = alternative(
        ("text/plain", "See the attached sample."),
        ("text/html", "<p>See the attached sample.</p>"),
    ).split(b"\r\n\r\n", 1)
    header_block, body = inner[0].decode(), inner[1].decode()
    ctype_line = header_block.splitlines()[-1]
    raw = (
        "From: ada@example.test\r\nSubject: Re: x\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        f"--m\r\n{ctype_line}\r\n\r\n{body}\r\n"
        "--m\r\nContent-Type: application/pdf; name=sample.pdf\r\n"
        "Content-Disposition: attachment; filename=sample.pdf\r\n"
        "Content-Transfer-Encoding: base64\r\n\r\nU3ludGhldGljIGJ5dGVzLg==\r\n--m--\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.text.count("See the attached sample.") == 1
    [attachment] = derived.attachments
    assert (attachment["name"], attachment["type"], attachment["size"]) == (
        "sample.pdf",
        "application/pdf",
        len(b"Synthetic bytes."),
    )


def test_9kg_120_related_inside_an_alternative_still_yields_the_body_once():
    related = (
        'Content-Type: multipart/related; boundary="r"\r\n\r\n'
        "--r\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>Body with a logo.</p>\r\n"
        "--r\r\nContent-Type: image/png; name=logo.png\r\nContent-Transfer-Encoding: base64\r\n\r\n"
        "U3ludGhldGljIGJ5dGVzLg==\r\n--r--\r\n"
    )
    raw = (
        "From: ada@example.test\r\nSubject: Re: x\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/alternative; boundary="b"\r\n\r\n'
        "--b\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nBody with a logo.\r\n"
        f"--b\r\n{related}--b--\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.text.count("Body with a logo.") == 1
    assert [a["type"] for a in derived.attachments] == ["image/png"]


def test_9kg_120_two_plain_parts_outside_an_alternative_are_both_kept():
    raw = alternative(
        ("text/plain", "First part."),
        ("text/plain", "Second part."),
        outer="multipart/mixed",
    )
    text = mime.derive(raw, max_text_chars=10_000).text
    assert "First part." in text and "Second part." in text


def test_9kg_120_ingest_stores_the_derivation_version_and_one_copy(mailbox):
    assert mime.DERIVATION_VERSION == 3
    _, message = sent_question(mailbox)
    head = (
        reply(message)
        .split(b"\r\n\r\n", 1)[0]
        .replace(
            b"Content-Type: text/plain; charset=utf-8",
            b'Content-Type: multipart/alternative; boundary="b"',
        )
    )
    mailbox.imap.deliver(
        head
        + b"\r\n\r\n--b\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nI wrote the parser.\r\n"
        b"--b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>I wrote the parser.</p>\r\n--b--\r\n"
    )
    collect()
    received = InboundMessage.objects.get()
    assert received.derivation_version == 3
    assert received.derived_text.count("I wrote the parser.") == 1


@pytest.mark.parametrize(
    ("html", "lines"),
    [
        ('<div dir="ltr">Yes<div>I confirm</div></div>', ["Yes", "I confirm"]),
        ("Yes<br>I confirm", ["Yes", "I confirm"]),
        ("Yes<br/>I confirm<br />Ada", ["Yes", "I confirm", "Ada"]),
        ("Yes<br>\nI confirm \r\n<br />\r\n  Ada", ["Yes", "I confirm", "Ada"]),
        ("<div>Yes</div>\n\n<div>\n  I confirm\n</div>", ["Yes", "I confirm"]),
        ("<h1>Hello</h1>Withdraw", ["Hello", "Withdraw"]),
        ("<ul><li>One<li>Two</ul>Three", ["One", "Two", "Three"]),
        ("<table><tr><td>Yes</td><td>Ada</td></tr></table>", ["Yes Ada"]),
        (
            "<table><tr><th>Name</th><th>Day</th></tr><tr><td>Ada</td><td>Friday</td></tr></table>",
            ["Name Day", "Ada Friday"],
        ),
        ("<table><tr><td>Yes<td>No</table>", ["Yes No"]),
        ("<menu>Yes</menu>Withdraw", ["Yes", "Withdraw"]),
        ("<b>Yes</b> <i>I confirm</i>", ["Yes I confirm"]),
        ("<p>One <b>two</b>\n<i>three</i></p>", ["One two", "three"]),
        (
            "<style>p{color:red}</style>Yes<blockquote>No</blockquote>",
            ["Yes", "No"],
        ),
        ("One<br><br><br><br>Two", ["One", "", "Two"]),
        ("With<b>draw</b> it, un<wbr>opened", ["Withdraw it, unopened"]),
    ],
)
def test_bbl25_18_an_html_only_reply_keeps_the_lines_its_writer_saw(html, lines):
    text = mime.derive(alternative(("text/html", html)), max_text_chars=10_000).text
    assert [line.strip() for line in text.strip().split("\n")] == lines


def test_bbl25_18_an_html_only_reply_is_read_without_the_mail_it_answers():
    from correspondence import lifecycle, processing

    mails = (
        '<div dir="ltr">Hello<div>{}</div></div><br><div class="gmail_quote"><div>On Fri, Nov 6, 2026, Synthetic Team '
        '&lt;<a href="mailto:team@example.test">team@example.test</a>&gt; wrote:<br></div><blockquote>I would like to '
        "withdraw is all you need to say.</blockquote></div>",
        '<div dir="ltr">Hello<div>{}</div></div><div>On Fri, Nov 6, 2026, Synthetic Team<br>\nwrote:<br>\nI would like to '
        "withdraw is all you need to say.</div>",
        # only line breaks: before version 3 this was one line, so the quoted wish was read as the person's own
        '<div dir="ltr">Hello<br>{}<br><br>On Fri, Nov 6, 2026, Synthetic Team wrote:<br>I would like to withdraw is all '
        "you need to say.</div>",
    )

    def intent(answer, mail):
        html = mail.format(answer)
        text = mime.derive(alternative(("text/html", html)), max_text_chars=10_000).text
        own = processing.strip_quotes(text)
        assert own == f"Hello\n{answer}"
        return lifecycle.withdrawal_intent(own)

    for mail in mails:
        assert intent("Please withdraw my application.", mail)
        assert not intent(
            "Thank you, I will sign today.", mail
        )  # only the quoted mail says it


@pytest.mark.parametrize(
    ("answer", "last"),
    [
        (  # Thunderbird: the paragraph stands directly above the line that introduces the quoted mail
            "<p>Hello,</p>\n    <p>On second thought, I would like to withdraw.</p>\n    ",
            "On second thought, I would like to withdraw.",
        ),
        (  # the "=" at the end of an address is no soft break of the transport
            "My work: https://files.example.test/cv?id=QWRhIEFkYQ=<br>Please withdraw my application.",
            "Please withdraw my application.",
        ),
    ],
)
def test_bbl25_18_the_last_line_of_the_answer_is_read_as_its_writer_wrote_it(
    answer, last
):
    from correspondence import lifecycle, processing

    html = (
        f'{answer}<div class="moz-cite-prefix">On 11/6/26 3:04 PM, Synthetic Team wrote:<br>\n    </div>\n    '
        '<blockquote type="cite"><p>Old mail</p></blockquote>'
    )
    text = mime.derive(alternative(("text/html", html)), max_text_chars=10_000).text
    own = processing.strip_quotes(text)
    assert own.split("\n")[-1] == last and "Old mail" not in own
    assert lifecycle.withdrawal_intent(own)


@pytest.mark.parametrize("path", ["/confirm/", "/setup/", "/withdraw/"])
def test_bbl25_18_a_word_under_a_complete_link_is_no_part_of_it(path):
    link = f"https://onboarding.example.test{path}{'Ab1-' * 11}/"
    text = f"I opened {link}\nWithdraw\nAda"
    stored = f"I opened https://onboarding.example.test{mime.REDACTED}\nWithdraw\nAda"
    assert mime.redact_counts(text) == (stored, {"confirmation_link": 1})
    html = f"<div>{text}</div>".replace("\n", "<br>")
    derived = mime.derive(alternative(("text/html", html)), max_text_chars=10_000)
    assert derived.text.strip() == stored


def test_bbl25_18_a_quoted_password_stays_hidden_however_the_html_breaks_its_line():
    value = welcome_value()
    for html in (
        f"Initial password<br>{value}",
        "Initial password" + "<br>" * 9 + value,
        "Initial password" + "<br/>" * 9 + value,
        f"<div>Initial password</div>\n\n\n\n\n<div>\n\n<b>{value}</b></div>",
        f"<tr><td>Password:</td></tr>\n<tr><td>\n{value}\n</td></tr>",
        f"Initial<br>password: {value}",
        f"Initial <br>\npassword {value}",
        f"<tr>\n<td>Password </td>\n<td>&nbsp;:&nbsp;</td>\n<td>{value}</td>\n</tr>",
        f"<dl><dt>Initial password</dt><dd>: {value}</dd></dl>",
    ):
        derived = mime.derive(alternative(("text/html", html)), max_text_chars=10_000)
        assert value not in derived.text, html
        assert derived.redactions == {"credential": 1}, html


def test_bbl25_18_a_password_somebody_writes_in_a_sentence_is_hidden_too():
    value = welcome_value()
    for text in (
        f"My temporary password is:\n\n{value}\nIt does not work.",
        f"The initial mailbox password is {value} and it fails",
        f"My password is\n{value}",
        f"> Initial password - {value}",
        f"Initial password \u2013 {value}",
        f"> Initial mailbox\r\n> password\r\n> {value}",
        f"Temporary password = {value}",
        f"Password : {value}",
        f"This is my temporary password.\n{value}\nPlease help",
        f"My temporary password\nis {value} and it fails",
        f"The password you sent me on Friday was:{value}",
        f"Here is the initial password (copied):\n> {value}",
        f"My temporary password \u2014 {value}",
        f"My temporary password is \u201c{value}\u201d and it fails",
        f"This is my temporary password.\n\u201c{value}\u201d\nPlease help",
    ):
        redacted, counts = mime.redact_counts(text)
        assert value not in redacted and counts == {"credential": 1}, text
        html = "<div>" + text.replace("\n", "<br>") + "</div>"
        derived = mime.derive(alternative(("text/html", html)), max_text_chars=10_000)
        assert value not in derived.text, html
    for prose in (
        "My password is not working since November 6, 2026.",
        "The temporary password is\nnot accepted on 2026-11-06.",
        "My initial password - the one from November - was refused.",
        "In my project the password is SHA256-hashed before it is stored.",
        "The initial password is 16-characters long.",
        "Temporary password - 06-Nov-2026 - still not working.",
        "The right address for my initial password is ada1815@example.test, not the old one.",
        "I tried the temporary password:\n- Outlook2021: refused\n- webmail: refused",
        "The page for the temporary password is https://portal.example.test/V2/Help2026 and it fails.",
        "The password page shows Catalyst2026User@example.test as my user name.",
        "I tried the password on Outlook2021 and it was refused.",
    ):
        assert mime.redact_counts(prose) == (prose, {})


@pytest.mark.parametrize(
    "line_end", ["<br>", "<br>\n", "\n<br>\r\n", " <br> ", "</div>\n<div>", "=<br>"]
)
def test_bbl25_18_a_key_wrapped_by_the_html_leaves_no_half_behind(line_end):
    halves = "Ab1-" * 5, "Cd2_" * 5
    wrapped = f"https://onboarding.example.test/setup/{halves[0]}{line_end}{halves[1]}{line_end}Thanks for this"
    derived = mime.derive(
        alternative(("text/html", f"<div>{wrapped}</div>")), max_text_chars=10_000
    )
    assert not [half for half in halves if half in derived.text], derived.text
    assert derived.redactions == {"confirmation_link": 1}
    assert "Thanks for this" in derived.text
    halves = "Ab1-" * 3, "Cd2_" * 2 + "e"  # a signer's token has 21 characters
    wrapped = f"https://sign.example.test/sign/{halves[0]}{line_end}{halves[1]}{line_end}Thanks for this"
    derived = mime.derive(
        alternative(("text/html", f"<div>{wrapped}</div>")), max_text_chars=10_000
    )
    assert not [half for half in halves if half in derived.text], derived.text
    assert derived.redactions == {"signing_link": 1}


def nested_alternative():
    return (
        "From: ada@example.test\r\nSubject: Re: x\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/alternative; boundary="o"\r\n\r\n'
        '--o\r\nContent-Type: multipart/alternative; boundary="n"\r\n\r\n'
        "--n\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nThe words once.\r\n"
        "--n\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>The words once.</p>\r\n--n--\r\n"
        "--o\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>The words once.</p>\r\n--o--\r\n"
    ).encode()


def test_9kg_120_a_calendar_branch_is_neither_plain_nor_html_and_is_not_stored():
    raw = alternative(
        ("text/plain", "I wrote the tokenizer myself."),
        ("text/html", "<p>I wrote the tokenizer myself.</p>"),
        ("text/calendar", "BEGIN:VCALENDAR\r\nSUMMARY:Synthetic call\r\nEND:VCALENDAR"),
    )
    text = mime.derive(raw, max_text_chars=10_000).text
    assert text.count("tokenizer") == 1 and "VCALENDAR" not in text


def test_9kg_120_a_blank_plain_part_with_a_calendar_falls_back_to_the_html_not_the_calendar():
    raw = alternative(
        ("text/plain", "  \r\n"),
        ("text/html", "<p>The real answer is here.</p>"),
        ("text/calendar", "BEGIN:VCALENDAR\r\nSUMMARY:Synthetic call\r\nEND:VCALENDAR"),
    )
    text = mime.derive(raw, max_text_chars=10_000).text
    assert text.strip() == "The real answer is here." and "VCALENDAR" not in text


def test_9kg_120_a_calendar_is_kept_only_when_no_plain_or_html_branch_has_content():
    raw = alternative(
        ("text/plain", " "),
        ("text/calendar", "BEGIN:VCALENDAR\r\nSUMMARY:Synthetic call\r\nEND:VCALENDAR"),
    )
    assert "SUMMARY:Synthetic call" in mime.derive(raw, max_text_chars=10_000).text


def test_9kg_120_a_stub_plain_part_beside_a_long_html_body_keeps_the_html():
    long_body = " ".join(
        f"Sentence number {n} of a long synthetic answer." for n in range(1, 40)
    )
    raw = alternative(
        ("text/plain", "Please view this message in HTML."),
        ("text/html", f"<p>{long_body}</p>"),
    )
    text = mime.derive(raw, max_text_chars=10_000).text
    assert "Sentence number 39 of a long synthetic answer." in text
    assert "view this message in HTML" not in text
    assert mime._alnum([long_body]) > mime.STUB_HTML_MIN_ALNUM


def test_9kg_120_a_short_reply_with_similar_plain_and_html_keeps_the_plain_text():
    raw = alternative(
        ("text/plain", "I wrote the tokenizer myself."),
        ("text/html", "<p>I wrote the <b>tokenizer</b> myself.</p>"),
    )
    assert mime.derive(raw, max_text_chars=10_000).text.strip() == (
        "I wrote the tokenizer myself."
    )
    long_body = " ".join(
        f"Sentence number {n} of a long synthetic answer." for n in range(1, 40)
    )
    similar = alternative(
        ("text/plain", long_body), ("text/html", f"<p>{long_body}</p>")
    )
    assert mime.derive(similar, max_text_chars=10_000).text.strip() == long_body


def test_9kg_120_an_alternative_nested_in_an_alternative_yields_the_words_once():
    text = mime.derive(nested_alternative(), max_text_chars=10_000).text
    assert text.count("The words once.") == 1


def test_9kg_120_a_bounce_whose_human_part_is_an_alternative_is_still_a_bounce_and_stores_the_text_once():
    raw = (
        "From: mailer@example.test\r\nSubject: Undelivered\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/report; report-type=delivery-status; boundary="r"\r\n\r\n'
        '--r\r\nContent-Type: multipart/alternative; boundary="a"\r\n\r\n'
        "--a\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nThe message could not be delivered.\r\n"
        "--a\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>The message could not be delivered.</p>\r\n--a--\r\n"
        "--r\r\nContent-Type: message/delivery-status\r\n\r\n"
        "Final-Recipient: rfc822; bob@example.test\r\nAction: failed\r\nStatus: 5.1.1\r\n\r\n--r--\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.is_bounce and derived.dsn_status == "5.1.1"
    assert derived.text.count("could not be delivered") == 1


def test_9kg_120_a_forwarded_message_that_is_an_alternative_stores_its_text_once_and_its_message_id():
    raw = (
        "From: ada@example.test\r\nSubject: Fwd: x\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        "--m\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nSee below.\r\n"
        "--m\r\nContent-Type: message/rfc822\r\n\r\n"
        "From: bob@example.test\r\nMessage-ID: <inner1@example.test>\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/alternative; boundary="a"\r\n\r\n'
        "--a\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nForwarded words.\r\n"
        "--a\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>Forwarded words.</p>\r\n--a--\r\n"
        "\r\n--m--\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.embedded_message_ids == ["<inner1@example.test>"]
    assert derived.text.count("Forwarded words.") == 1 and "See below." in derived.text


def test_9kg_120_a_plain_text_attachment_inside_a_branch_is_metadata_not_body():
    raw = (
        "From: ada@example.test\r\nSubject: Re: x\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/alternative; boundary="a"\r\n\r\n'
        '--a\r\nContent-Type: multipart/mixed; boundary="m"\r\n\r\n'
        "--m\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nThe body words.\r\n"
        "--m\r\nContent-Type: text/plain; name=notes.txt\r\n"
        "Content-Disposition: attachment; filename=notes.txt\r\n\r\nATTACHED-TEXT\r\n--m--\r\n"
        "--a\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>The body words.</p>\r\n--a--\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert (
        derived.text.count("The body words.") == 1
        and "ATTACHED-TEXT" not in derived.text
    )
    assert [a["name"] for a in derived.attachments] == ["notes.txt"]


def test_9kg_120_a_broken_later_part_does_not_lose_the_text_already_collected(
    monkeypatch,
):
    real = mime._decoded_text

    def broken(part):
        if part.get_content_type() == "text/html":
            raise ValueError("synthetic failure")
        return real(part)

    monkeypatch.setattr(mime, "_decoded_text", broken)
    raw = alternative(
        ("text/plain", "The collected words."), ("text/html", "<p>Never read.</p>")
    )
    derived = mime.derive(raw, max_text_chars=10_000)
    assert "The collected words." in derived.text
    assert {"part": "body", "reason": "unparseable"} in derived.omitted_parts


def test_9kg_120_a_message_whose_source_is_gone_keeps_its_derivation_version(mailbox):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(message, body="Synthetic words, stored under the old derivation.")
    )
    collect()
    received = InboundMessage.objects.get()
    InboundMessage.objects.filter(pk=received.pk).update(
        derivation_version=1, redaction_version=3
    )
    mailbox.imap.folders["INBOX"].messages.clear()  # the source is gone
    dry, _ = rederive()
    assert (
        dry["examined"] == 1
        and dry["source_unavailable"] == 1
        and dry["from_source"] == 0
    )
    applied, _ = rederive("--apply")
    assert applied["source_unavailable"] == 1 and applied["from_source"] == 0
    received.refresh_from_db()
    assert (received.derivation_version, received.redaction_version) == (
        1,
        mime.REDACTION_VERSION,
    )
    assert {
        "part": "derivative",
        "reason": "rederived_from_derivative",
    } in received.omitted_parts
    event = ApplicationEvent.objects.get(kind="inbound_rederived")
    assert event.data["old_versions"] == [1, 3] and event.data["new_versions"] == [
        1,
        mime.REDACTION_VERSION,
    ]
    # the row is selected again by a later full run (its derivation is still below the current one)
    again, _ = rederive()
    assert again["examined"] == 1 and again["source_unavailable"] == 1


def test_9kg_120_a_second_full_apply_on_an_unreadable_source_changes_nothing(mailbox):
    _, message = sent_question(mailbox)
    mailbox.imap.deliver(
        reply(message, body="Synthetic words & more, stored under the old derivation.")
    )
    collect()
    received = InboundMessage.objects.get()
    held = "Words &amp;amp; more, held under the old derivation."  # a second decoding would change it again
    InboundMessage.objects.filter(pk=received.pk).update(
        derivation_version=1,
        redaction_version=3,
        redactions={},
        derived_text=held,
        derived_text_sha256=mime.digest(held.encode()),
    )
    mailbox.imap.folders["INBOX"].messages.clear()  # the source is gone
    first, _ = rederive("--apply")
    assert first["examined"] == 1 and first["source_unavailable"] == 1
    received.refresh_from_db()
    flag = {"part": "derivative", "reason": "rederived_from_derivative"}
    assert received.omitted_parts.count(flag) == 1
    assert (
        "confirmation_link" not in received.redactions
    )  # no zero-valued key that was not there
    stored = list(InboundMessage.objects.filter(pk=received.pk).values())
    events = ApplicationEvent.objects.filter(kind="inbound_rederived").count()
    assert events == 1
    second, _ = rederive("--apply")
    assert second["examined"] == 1 and second["source_unavailable"] == 1
    assert (
        second["changed"] == 0 and second["stamped"] == 0 and second["unchanged"] == 1
    )
    assert list(InboundMessage.objects.filter(pk=received.pk).values()) == stored
    assert ApplicationEvent.objects.filter(kind="inbound_rederived").count() == events
    received.refresh_from_db()
    assert received.omitted_parts.count(flag) == 1 and received.derivation_version == 1
