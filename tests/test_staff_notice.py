"""Host notification receipts use synthetic mail only."""

from pathlib import Path
import importlib.util
import json
import os
from subprocess import CompletedProcess
from uuid import uuid4

import pytest

src = Path(__file__).resolve().parents[1] / "deploy" / "production" / "staff_notice.py"
spec = importlib.util.spec_from_file_location("staff_notice", src)
notice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notice)


@pytest.mark.parametrize(
    "result,expected",
    [
        ("accepted", "accepted"),
        ("filing_failed", "accepted_filing_pending"),
        ("timeout", "uncertain"),
    ],
)
def test_internal_notice_deduplicates_accepted_and_uncertain_effects(
    tmp_path, result, expected
):
    item = str(uuid4())
    root = tmp_path / "store"
    root.mkdir(mode=0o700)
    binding = "a" * 64
    packet = {"binding": binding, "expires": 11, "subject": "Review the pending reply"}
    for ext in ("txt", "html"):
        path = tmp_path / f"{item}.{ext}"
        path.write_text("Synthetic, reviewed dossier")
        path.chmod(0o600)
        packet[ext] = notice.digest(path.read_bytes())
    config = {
        "reviewer": "test-reviewer@intentsolutions.io",
        "packet_owner": os.geteuid(),
        "approved": {item: packet},
    }
    attempts = []

    def transport(recipient, subject, plain, html):
        attempts.append(1)
        # Simulate atomic operator rotation after the source check.
        for suffix in ("txt", "html"):
            (tmp_path / f"{item}.{suffix}").write_text("Replacement body")
        assert plain.read_text() == html.read_text() == "Synthetic, reviewed dossier"
        assert subject == packet["subject"] and recipient == config["reviewer"]
        if result == "timeout":
            raise TimeoutError
        body = f"✓ Email sent via SMTP!\nAccepted: {recipient}\nMessage ID: <id@synthetic.test>\n"
        if result == "accepted":
            body += "✓ Copy filed to Sent folder\n"
        return CompletedProcess([], 0, stdout=body)

    def run(observed):
        return notice.deliver(
            config, item, root, tmp_path, lambda *_: observed, transport, now=lambda: 10
        )

    with pytest.raises(FileNotFoundError):
        run(binding)
    approval = notice.digest(
        json.dumps(packet, sort_keys=True, separators=(",", ":")).encode()
    )
    notice.save(
        root / (item + ".json"),
        {
            "state": "ready",
            "prior_effect": "verified_absent",
            "reviewer": config["reviewer"],
            "item": item,
            "approval": approval,
        },
    )
    with pytest.raises(ValueError):
        notice.deliver(
            config, item, root, tmp_path, lambda *_: binding, transport, now=lambda: 12
        )
    with pytest.raises(ValueError):
        run("wrong binding")
    assert not attempts
    if result == "timeout":
        with pytest.raises(TimeoutError):
            run(binding)
    else:
        assert run(binding) == expected
    packet["subject"] += " modified"
    assert run(binding) == expected
    assert len(attempts) == 1


from tests.test_assessment import a, valid  # noqa: E402, F401
from tests.test_clarification import ANSWER, assessed_with, c, proposal  # noqa: E402, F401
from tests.test_evidence import ev  # noqa: E402, F401
from tests.test_inbound import collecting_mailbox, collect, reply, tls  # noqa: E402, F401
from tests.test_outbound import p2, run_worker  # noqa: E402, F401


def test_staff_notice_binds_live_open_item_and_current_reply(
    c, tls, settings, monkeypatch
):
    from correspondence import outbound, processing
    from correspondence.models import InboundMessage, Question, StaffItem
    from tests.test_clarification import read_again_now

    app, _ = assessed_with(c, monkeypatch, valid(proposed_questions=[proposal()]))
    q = Question.objects.get(application=app)
    frozen = outbound.approve_question(q.pk, c.author)
    run_worker()
    mailbox = "reviewer@example.test"
    owner = c.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE accounts_user SET email=%s WHERE id=%s", [mailbox, c.author.pk]
    )
    with collecting_mailbox(c, tls, settings):
        c.imap.deliver(reply(frozen, sender=app.email, body=ANSWER, auth=None))
        collect()
        read_again_now()
        received = InboundMessage.objects.get(application=app, approved_message=frozen)
        item = StaffItem.objects.get(
            application=app, reason_code="reply_needs_review", status="open"
        )
        assert len(notice.source_binding(str(item.public_id), mailbox)) == 64
        processing.confirm_question_outcome(received.pk, {q.pk: "satisfied"}, c.author)
        with pytest.raises((ValueError, StaffItem.DoesNotExist)):
            notice.source_binding(str(item.public_id), mailbox)


def test_internal_notice_route_requires_an_authentic_enabled_packet(tmp_path):
    import subprocess

    raw = tmp_path / "route.json"
    key = tmp_path / "signing.pem"
    pub = tmp_path / "operator.pub"
    sig = tmp_path / "route.sig"

    def openssl(*args):
        subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True)

    openssl(
        "genpkey",
        "-algorithm",
        "EC",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-out",
        key,
    )
    openssl("pkey", "-in", key, "-pubout", "-out", pub)

    def sign(enabled):
        raw.write_text(
            json.dumps({"enabled": enabled, "reviewer": "reviewer@synthetic.test"})
        )
        openssl("dgst", "-sha256", "-sign", key, "-out", sig, raw)
        for f in (raw, pub, sig):
            f.chmod(0o600)

    sign(True)
    assert notice.read_route(tmp_path, os.geteuid())["enabled"]
    raw.write_text('{"enabled":true,"reviewer":"another@synthetic.test"}')
    with pytest.raises(subprocess.CalledProcessError):
        notice.read_route(tmp_path, os.geteuid())
    sign(False)
    with pytest.raises(ValueError):
        notice.read_route(tmp_path, os.geteuid())
