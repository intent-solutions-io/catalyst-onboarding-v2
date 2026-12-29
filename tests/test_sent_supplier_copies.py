"""Synthetic Sent copies of actual setup, credential and withdrawal messages (dy7.9.14).

Only the two public header fields the IMAP reader asks for reach the supplier. Never copy
a message body or a link to a supplier input. This exercises matching, not provider policy.
"""

import os
import time

from django.core import mail

from tests.test_closure import cl  # noqa: F401 (fixture)
from tests.test_credentials import invited
from tests.test_link_welcome import (  # noqa: F401 (fixture chain)
    approved,
    link,
    link_template,
    mx,
    otp,
)
from tests.test_provisioning import (  # noqa: F401 (fixture chain)
    a,
    c,
    complete,
    d,
    ev,
    g,
    h,
    k,
    p2,
    pv,
    run_worker,
    tls,
)
from tests.test_sent_supplier import idate
from tests.test_source_role import as_source
from provisioning import closure
from workflow import onboarding_correspondence_capture as capture
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sent_supplier as supplier
from workflow import onboarding_sources as sources
from workflow.management.commands.catalyst_onboarding_capture import declare_capture


def check_copies(app, settings, tmp_path):
    """The Sent stream for a subsequent activation check, regardless of other eligibility holds."""
    message = mail.outbox[-1]
    assert message.to == [app.email]
    sent_id = message.extra_headers["Message-ID"]
    now = int(time.time())
    directory = tmp_path / "sent-inputs"
    directory.mkdir(mode=0o700)
    config = {"inputs": directory, "inputs_uid": os.geteuid()}
    request = {
        "case": str(app.public_ref),
        "effect": sources.ACTIVATE,
        "identities": receipts.digest([app.email_key]),
    }

    def observed(identifier=None, recipient=app.email):
        fetched = {}
        if identifier:
            fields = f"Message-ID: {identifier}\r\nTo: {recipient}\r\n\r\n".encode()
            fetched[1] = (idate(now), fields)
        document, counts = supplier.build_document(fetched, 7, now)
        assert counts["unkeyed"] == 0 and document["count"] == len(fetched)
        supplier.write_document(directory, document)
        state = capture.DERIVER.prepare(config, now)
        return capture.DERIVER.derive(state, request, now)["streams"]["sent"]

    role = "capture_correspondence"
    with as_source(settings, role_key=role, process_role=role):
        declare_capture("correspondence")
        assert observed() == []
        assert observed(sent_id, "unrelated@example.test") == []
        for identifier in (sent_id, "<rewritten@example.test>"):
            # These transports do not persist a matching attempt. Recipient alone can never clear a copy.
            [unplaced] = observed(identifier)
            assert unplaced["kind"] == "unmatched_sent"
            assert unplaced["message"] == capture.message_digest(identifier)


def test_dy7914_setup_invitation_copies(pv, monkeypatch, settings, tmp_path):
    app, _, _ = invited(pv, monkeypatch)
    check_copies(app, settings, tmp_path)


def test_dy7914_withdrawal_link_copies(cl, monkeypatch, settings, tmp_path):
    app = complete(cl, monkeypatch)
    closure.request_withdrawal_link(app.pk, cl.closer, "Synthetic withdrawal request")
    run_worker()
    check_copies(app, settings, tmp_path)


def test_dy7914_credential_link_copies(link, monkeypatch, settings, tmp_path):
    link_template(link)
    app, _ = approved(link, monkeypatch)
    run_worker()
    check_copies(app, settings, tmp_path)
