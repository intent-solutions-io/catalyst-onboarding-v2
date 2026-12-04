"""Bead asa: the worker deletes an erased person's mail copies (the mail_sent and mail_inbox erasure handoffs).

Synthetic mailbox only (tests.imap_server). The address is never stored: the action carries a keyed digest, and the
worker matches it against each message's address headers in the filed-sent and collected folders.
"""

import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.db.models.functions import Now

from config import guards
from correspondence import erasure_mail
from tests.test_inbound import mailbox, tls  # noqa: F401  (fixtures)
from tests.test_outbound import p2, ready, run_worker  # noqa: F401  (fixtures and helpers)
from workflow.models import PendingAction

TARGET = "Erased.Person@Example.test"
OTHER = "someone.else@example.test"


def mail(sender, recipient, marker):
    return (
        f"From: {sender}\r\nTo: {recipient}\r\nSubject: synthetic {marker}\r\n"
        f"Message-ID: <{marker}@synthetic.example.test>\r\n\r\nSynthetic body {marker}.\r\n"
    ).encode()


@pytest.fixture
def filled(mailbox, settings):
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    imap = mailbox.imap
    imap.deliver(mail(TARGET, "onboarding@example.invalid", "in-target"))
    imap.deliver(mail(OTHER, "onboarding@example.invalid", "in-other"))
    imap.deliver(
        mail("onboarding@example.invalid", f"Erased <{TARGET.lower()}>", "sent-target"),
        folder="Sent",
    )
    imap.deliver(mail("onboarding@example.invalid", OTHER, "sent-other"), folder="Sent")
    return mailbox


def markers(imap, folder):
    return sorted(
        data.split(b"Subject: synthetic ")[1].split(b"\r\n")[0].decode()
        for _, data, _ in imap.folders[folder].messages
    )


def run_pending():
    PendingAction.objects.filter(kind=erasure_mail.KIND, status="queued").update(
        due_at=Now()
    )
    run_worker()


def test_asa_the_worker_deletes_only_the_persons_copies_in_both_folders(filled):
    action = erasure_mail.queue("00000000-0000-0000-0000-0000000000a5", TARGET)
    assert (
        TARGET.lower() not in action.input_ref.lower()
        and action.input_ref.startswith(erasure_mail.PREFIX)
    )
    run_pending()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("done", "deleted_1_1")
    assert markers(filled.imap, "INBOX") == ["in-other"]
    assert markers(filled.imap, "Sent") == ["sent-other"]


def test_asa_a_rerun_is_idempotent_and_queueing_twice_makes_one_action(filled):
    subject = "00000000-0000-0000-0000-0000000000a6"
    first = erasure_mail.queue(subject, TARGET)
    assert erasure_mail.queue(subject, TARGET).pk == first.pk
    run_pending()
    PendingAction.objects.filter(pk=first.pk).update(status="queued", attempts=0)
    run_pending()
    first.refresh_from_db()
    assert (first.status, first.last_error) == ("done", "deleted_0_0")
    assert markers(filled.imap, "INBOX") == ["in-other"] and markers(
        filled.imap, "Sent"
    ) == ["sent-other"]


def test_asa_only_web_and_worker_may_open_the_mailbox_in_a_live_environment():
    hosts = ["mail.example.test"]
    assert guards.mail_host_allowed(
        "production", hosts[0], "", hosts, "worker", purpose="imap"
    )
    assert not guards.mail_host_allowed(
        "production", hosts[0], "", hosts, "management", purpose="imap"
    )


def test_asa_the_command_queues_only_for_an_erased_person_and_never_prints_the_address(
    filled, monkeypatch
):
    from config import runtime

    app = filled.app
    worker_kind = runtime._declared.get("kind")
    monkeypatch.setitem(runtime._declared, "kind", "management")  # the owner's command
    out, err = StringIO(), StringIO()
    with pytest.raises(SystemExit):
        call_command(
            "catalyst_erase_mail_copies",
            "--subject",
            str(app.public_ref),
            "--address",
            TARGET,
            stdout=out,
            stderr=err,
        )
    assert "not_erased" in err.getvalue()
    filled.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET email_key = %s WHERE id = %s",
        [f"erased:{app.public_ref}", app.pk],
    )  # test setup: the tombstone an erasure leaves
    out = StringIO()
    call_command(
        "catalyst_erase_mail_copies",
        "--subject",
        str(app.public_ref),
        "--address",
        TARGET,
        stdout=out,
    )
    assert (
        json.loads(out.getvalue())["status"] == "queued"
        and TARGET.lower() not in out.getvalue().lower()
    )
    monkeypatch.setitem(runtime._declared, "kind", worker_kind)  # the worker deletes
    run_pending()
    monkeypatch.setitem(runtime._declared, "kind", "management")
    out = StringIO()
    call_command(
        "catalyst_erase_mail_copies",
        "--subject",
        str(app.public_ref),
        "--status",
        stdout=out,
    )
    assert json.loads(out.getvalue())["state"] == "done"
    assert markers(filled.imap, "INBOX") == ["in-other"]
