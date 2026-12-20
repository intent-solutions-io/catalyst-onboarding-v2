"""dy7.9.13: the correspondence source's Sent-folder listing supplier, under its own read-only identity.

`workflow.onboarding_sent_supplier` lists the service mailbox's Sent folder read-only (`correspondence.imap.ReadOnlyMailbox`:
EXAMINE, UID SEARCH, UID FETCH of the internal date and the Message-ID and To header fields with BODY.PEEK) and writes the one
document, `sent_listing.json`, the correspondence capture producer reads. These tests drive the real supplier against the
scripted synthetic IMAP server of tests/imap_server.py (TLS, run-time certificates, loopback) and feed what it writes to the
real producer (`CorrespondenceDeriver`) and the real `qualify`. Every address, Message-ID, subject, body and credential is
synthetic. The supplier is also run as a child process with a bare environment, to show that it needs no database, no
application settings and no model.
"""

import ast
import json
import logging
import os
import stat
import subprocess
import sys
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from django.test import override_settings

from config import guards, runtime
from correspondence import imap as imap_module
from correspondence import transport
from correspondence.imap import MailboxClient, MailboxError, ReadOnlyMailbox
from tests.imap_server import ScriptedIMAP
from tests.support import ROOT
from tests.test_correspondence_capture import cap  # noqa: F401  (fixture)
from tests.test_correspondence_capture import clear, held
from tests.test_correspondence_capture import sent as v2_sent
from tests.test_effect_registry import IMAP_READS, IMAP_WRITES
from tests.test_onboarding_sources import publisher_estate  # noqa: F401  (fixture)
from tests.tls_certs import generate
from workflow import onboarding_capture as kit
from workflow import onboarding_correspondence_capture as corr
from workflow import onboarding_digests as digests
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sent_supplier as supplier
from workflow import onboarding_sources as sources

UNITS = ROOT / "deploy" / "production"
PASSWORD = "synthetic-imap-password"
USER = "service@example.test"
HOST = "mx.synthetic.example.test"
NOW = int(datetime(2026, 10, 14, tzinfo=UTC).timestamp())
OLDER = NOW - 3600
FROZEN_MESSAGE_CANARY = (
    "1045dc491ad73df88f965695eee3fa4882646ab6532a72da84376011db25048e"
)
ALLOWED = {"CAPABILITY", "LOGIN", "EXAMINE", "UID SEARCH", "UID FETCH", "LOGOUT"}
MARKERS = (
    "marker.person@example.test",
    "marker-id-7@example.test",
    "Marker subject line",
    "Marker body text",
    PASSWORD,
    USER,
)


# --- the estate: a synthetic mailbox, the supplier's own configuration, credential and inputs directory ----------------


@pytest.fixture(scope="session")
def tls(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("tls"))


def idate(epoch):
    """An IMAP INTERNALDATE for `epoch`, as a server writes it."""
    return (
        '"'
        + datetime.fromtimestamp(epoch, UTC).strftime("%d-%b-%Y %H:%M:%S +0000")
        + '"'
    )


def mail(
    to=None,
    *,
    message_id="<mail-1@example.test>",
    cc=None,
    bcc=None,
    subject="Marker subject line",
    body="Marker body text",
    extra=(),
):
    """One synthetic Sent mail; each header is present only when given."""
    lines = ["From: " + USER]
    for name, value in (
        ("To", to),
        ("Cc", cc),
        ("Bcc", bcc),
        ("Message-ID", message_id),
    ):
        if value is not None:
            lines.append(f"{name}: {value}")
    lines += [f"Subject: {subject}", *extra]
    return ("\r\n".join(lines) + "\r\n\r\n" + body + "\r\n").encode()


def put(est, data, epoch=OLDER):
    return est.imap.folders["Sent"].add(data, internaldate=idate(epoch))


def entry(message_id, address, date):
    return {
        "message": digests.message_digest(message_id),
        "recipient": digests.address_digest(address),
        "date": date,
    }


def unkeyed(est, uid):
    return receipts.digest(["unkeyed", f"{est.imap.folders['Sent'].uidvalidity}:{uid}"])


def at(monkeypatch, now=NOW):
    """The supplier's own clock, frozen: only this module's `time`, never the global one."""
    monkeypatch.setattr(
        supplier,
        "time",
        SimpleNamespace(time=lambda: float(now), monotonic=time.monotonic),
    )


def config_for(tmp_path, tls, imap, **changes):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o750, exist_ok=True)
    os.chmod(inputs, 0o750)
    credential = tmp_path / "imap_password"
    credential.write_text(PASSWORD + "\n")
    credential.chmod(0o600)
    return {
        "environment": "test",
        "host": "127.0.0.1",
        "imap_port": imap.port,
        "user": USER,
        "password_file": str(credential),
        "folder": "Sent",
        "inputs": str(inputs),
        "ca_file": tls.ca,
        **changes,
    }


def write_config(tmp_path, conf, mode=0o640):
    directory = tmp_path / "config"
    directory.mkdir(mode=0o750, exist_ok=True)
    os.chmod(directory, 0o750)
    path = directory / "supply.json"
    path.write_text(json.dumps(conf))
    path.chmod(mode)
    return path


@pytest.fixture
def est(tmp_path, tls, monkeypatch):
    """A mailbox with a Sent folder, the supplier's configuration file (owned as the estate operator's would be), its
    credential file and its inputs directory, with the settings the supplier would apply and the kind it would declare."""
    imap = ScriptedIMAP(tls=tls.good).start()
    conf = config_for(tmp_path, tls, imap)
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    monkeypatch.setitem(runtime._declared, "kind", supplier.KIND)
    values = supplier.settings_values(conf, PASSWORD)
    state = SimpleNamespace(
        imap=imap,
        conf=conf,
        tmp=tmp_path,
        tls=tls,
        inputs=tmp_path / "inputs",
        path=write_config(tmp_path, conf),
        values=values,
    )
    with override_settings(**values):
        try:
            yield state
        finally:
            imap.stop()


def listing(est):
    return json.loads((est.inputs / supplier.SENT_FILE).read_text())


def refused(est, code, **changes):
    """The pass ends with `code`, and nothing new or changed is in the inputs directory."""
    before = {p.name: p.read_bytes() for p in est.inputs.iterdir()}
    with pytest.raises(supplier.Refused) as exc:
        supplier.supply({**est.conf, **changes})
    assert exc.value.code == code
    assert {p.name: p.read_bytes() for p in est.inputs.iterdir()} == before
    return exc.value


# --- the document the producer accepts ----------------------------------------------------------------------------------


def test_dy7913_the_supplier_writes_the_document_the_contract_names(est, monkeypatch):
    at(monkeypatch)
    put(est, mail("a.person@example.test", message_id="<one@example.test>"))
    result = supplier.supply(est.conf)
    doc = listing(est)
    assert set(doc) == {
        "version",
        "kind",
        "canary",
        "message_canary",
        "observed_at",
        "complete",
        "count",
        "entries",
    }
    assert (doc["version"], doc["kind"], doc["complete"]) == (1, "sent_listing", True)
    assert doc["canary"] == identity.CANARY_DIGEST == digests.CANARY_DIGEST
    assert doc["message_canary"] == corr.MESSAGE_CANARY_DIGEST == FROZEN_MESSAGE_CANARY
    assert doc["observed_at"] == NOW and doc["count"] == len(doc["entries"]) == 1
    assert doc["entries"] == [
        entry("<one@example.test>", "a.person@example.test", OLDER)
    ]
    assert result["entries"] == 1 and result["mails"] == 1
    assert (
        "@" not in (est.inputs / supplier.SENT_FILE).read_text()
    )  # digests only, never an address or an id


def test_dy7913_the_two_sides_digest_with_the_very_same_functions():
    assert supplier.address_digest is identity.address_digest is corr.address_digest
    assert supplier.message_digest is corr.message_digest is digests.message_digest
    assert corr.message_key is digests.message_key
    assert supplier.CANARY_DIGEST is identity.CANARY_DIGEST
    assert supplier.MESSAGE_CANARY_DIGEST == corr.MESSAGE_CANARY_DIGEST
    assert supplier.SENT_FILE == corr.SENT_FILE == "sent_listing.json"
    assert supplier.INPUT_LIMIT == kit.INPUT_LIMIT == 8 * 1024 * 1024
    # An address with no identity key is digested the way the producer digests a stored one it cannot key.
    for value in (
        "not-an-address",
        "",
        "@",
        "x@",
        "plain@example.test",
        "Ｃanary.Ünï+ß@Exämple.TEST",
    ):
        assert supplier._recipient(value) == corr._address(value), value


def test_dy7913_the_supplier_listing_qualifies_when_no_entry_is_the_cases(cap, est):
    """A listing the producer accepts end to end: mail to other people leaves a fresh case clear."""
    at_real = int(time.time())
    put(
        est,
        mail("someone.else@example.test", message_id="<other@example.test>"),
        at_real - 100,
    )
    supplier.supply(est.conf)
    cap.estate.put(
        cap.inputs,
        corr.SENT_FILE,
        (est.inputs / supplier.SENT_FILE).read_bytes(),
        cap.supplier,
    )
    streams = clear(cap, sources.VERIFY)
    assert streams["sent"] == [] and streams["frozen"] == []


def test_dy7913_an_unmatched_sent_entry_to_the_case_holds_every_effect(cap, est):
    at_real = int(time.time())
    address = cap.app.email
    put(
        est,
        mail(f'"A Person" <{address.upper()}>', message_id="<outside-v2@example.test>"),
        at_real - 100,
    )
    supplier.supply(est.conf)
    cap.estate.put(
        cap.inputs,
        corr.SENT_FILE,
        (est.inputs / supplier.SENT_FILE).read_bytes(),
        cap.supplier,
    )
    for effect in (sources.VERIFY, sources.ASSESS):
        streams = held(cap, effect)
        assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"], effect


def test_dy7913_a_sent_mail_v2_recorded_is_matched_by_message_and_recipient(cap, est):
    at_real = int(time.time())
    address = cap.app.email
    v2_sent(cap, message_id="<v2-recorded@example.test>")
    put(est, mail(address, message_id="  <v2-recorded@example.test>  "), at_real - 100)
    supplier.supply(est.conf)
    cap.estate.put(
        cap.inputs,
        corr.SENT_FILE,
        (est.inputs / supplier.SENT_FILE).read_bytes(),
        cap.supplier,
    )
    streams = held(cap)
    # The attempt is found in the listing (an earlier equivalent send, so held), and nothing is unmatched.
    assert [r["kind"] for r in streams["sent"]] == ["verification"]


def test_dy7913_a_mail_with_no_usable_message_id_holds_as_an_unmatched_entry_for_the_case(
    cap, est
):
    at_real = int(time.time())
    put(est, mail(cap.app.email, message_id=None), at_real - 100)
    supplier.supply(est.conf)
    cap.estate.put(
        cap.inputs,
        corr.SENT_FILE,
        (est.inputs / supplier.SENT_FILE).read_bytes(),
        cap.supplier,
    )
    assert [r["kind"] for r in held(cap)["sent"]] == ["unmatched_sent"]


# --- what is listed -----------------------------------------------------------------------------------------------------


def test_dy7913_every_to_recipient_is_an_entry_and_only_to_recipients(est, monkeypatch):
    at(monkeypatch)
    put(
        est,
        mail(
            'first@example.test, "Second Person" <Second@Example.TEST>,\r\n third@example.test',
            message_id="<multi@example.test>",
            cc="copied@example.test",
            bcc="hidden@example.test",
        ),
    )
    supplier.supply(est.conf)
    doc = listing(est)
    wanted = [
        entry("<multi@example.test>", address, OLDER)
        for address in (
            "first@example.test",
            "second@example.test",
            "third@example.test",
        )
    ]
    assert (
        sorted(doc["entries"], key=str) == sorted(wanted, key=str) and doc["count"] == 3
    )
    recipients = {e["recipient"] for e in doc["entries"]}
    assert not recipients & {
        digests.address_digest("copied@example.test"),
        digests.address_digest("hidden@example.test"),
    }


def test_dy7913_a_cc_or_bcc_only_mail_has_no_entry_but_is_counted(est, monkeypatch):
    at(monkeypatch)
    put(est, mail(None, cc="copied@example.test", bcc="hidden@example.test"))
    put(est, mail("kept@example.test", message_id="<kept@example.test>"))
    result = supplier.supply(est.conf)
    assert [e["recipient"] for e in listing(est)["entries"]] == [
        digests.address_digest("kept@example.test")
    ]
    assert result["mails"] == 2 and result["no_recipient"] == 1


def test_dy7913_a_mail_without_a_readable_message_id_is_listed_unkeyed_and_stable(
    est, monkeypatch
):
    at(monkeypatch)
    none = put(est, mail("to@example.test", message_id=None))
    spaces = put(est, mail("to@example.test", message_id="not a message id"))
    twice = put(
        est,
        mail(
            "to@example.test",
            message_id="<one@example.test>",
            extra=("Message-ID: <two@example.test>",),
        ),
    )
    put(est, mail("to@example.test", message_id="<keyed@example.test>"))
    result = supplier.supply(est.conf)
    messages = {e["message"] for e in listing(est)["entries"]}
    assert messages == {
        unkeyed(est, none),
        unkeyed(est, spaces),
        unkeyed(est, twice),
        digests.message_digest("<keyed@example.test>"),
    }
    assert result["unkeyed"] == 3 and listing(est)["count"] == 4
    # Stable for the entry: another pass gives the very same digests.
    first = listing(est)
    supplier.supply(est.conf)
    assert listing(est) == first
    # And no record of ours can match one: the producer's own digest of a stored id differs for every unkeyed entry.
    assert not messages & {
        corr._message(v) for v in ("", "<keyed-other@example.test>", "not a message id")
    }


def test_dy7913_a_repeated_pair_is_one_entry_with_the_later_date(est, monkeypatch):
    at(monkeypatch)
    put(est, mail("same@example.test", message_id="<again@example.test>"), OLDER)
    put(
        est,
        mail(
            "SAME@example.test, same@example.test", message_id=" <again@example.test> "
        ),
        OLDER + 600,
    )
    put(est, mail("same@example.test", message_id="<again@example.test>"), OLDER + 60)
    supplier.supply(est.conf)
    assert listing(est)["entries"] == [
        entry("<again@example.test>", "same@example.test", OLDER + 600)
    ]
    # The same message to another address is another pair.
    put(est, mail("other@example.test", message_id="<again@example.test>"), OLDER)
    supplier.supply(est.conf)
    assert listing(est)["count"] == 2


def test_dy7913_the_date_is_the_internal_date_in_utc_and_never_after_observed_at(
    est, monkeypatch
):
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<zone@example.test>"), OLDER)
    est.imap.folders["Sent"].add(
        mail("b@example.test", message_id="<zone2@example.test>"),
        internaldate='" 5-Oct-2026 10:00:00 +0200"',
    )
    put(
        est, mail("c@example.test", message_id="<future@example.test>"), NOW + 7200
    )  # a clock ahead, or a mail during the read
    result = supplier.supply(est.conf)
    by = {e["recipient"]: e["date"] for e in listing(est)["entries"]}
    assert by[digests.address_digest("a@example.test")] == OLDER
    assert by[digests.address_digest("b@example.test")] == int(
        datetime(2026, 10, 5, 8, 0, tzinfo=UTC).timestamp()
    )
    assert (
        by[digests.address_digest("c@example.test")] == NOW and result["clamped"] == 1
    )
    assert all(
        0 < e["date"] <= listing(est)["observed_at"] for e in listing(est)["entries"]
    )


def test_dy7913_a_mail_whose_internal_date_cannot_be_read_refuses_the_whole_listing(
    est, monkeypatch
):
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<fine@example.test>"))
    est.imap.folders["Sent"].add(mail("b@example.test"), internaldate='"garbage"')
    refused(est, "unreadable_entry")


def test_dy7913_an_empty_sent_folder_is_a_complete_empty_listing(est, monkeypatch):
    at(monkeypatch)
    supplier.supply(est.conf)
    doc = listing(est)
    assert doc["entries"] == [] and doc["count"] == 0 and doc["complete"] is True


def test_dy7913_a_large_folder_is_read_in_batches_and_listed_whole(est, monkeypatch):
    at(monkeypatch)
    total = 250
    for number in range(total):
        put(
            est,
            mail(
                f"person{number}@example.test",
                message_id=f"<bulk-{number}@example.test>",
            ),
            OLDER + number,
        )
    result = supplier.supply(est.conf)
    doc = listing(est)
    assert doc["count"] == total == result["entries"] and result["mails"] == total
    assert {e["message"] for e in doc["entries"]} == {
        digests.message_digest(f"<bulk-{n}@example.test>") for n in range(total)
    }
    assert est.imap.commands.count("UID FETCH") == 3  # batches of 100


# --- read-only ---------------------------------------------------------------------------------------------------------


def test_dy7913_it_only_examines_searches_and_peeks_two_header_fields_and_never_a_body(
    est, monkeypatch
):
    at(monkeypatch)
    for number in range(3):
        put(
            est,
            mail(f"p{number}@example.test", message_id=f"<ro-{number}@example.test>"),
        )
    supplier.supply(est.conf)
    assert set(est.imap.commands) <= ALLOWED, est.imap.commands
    assert not set(est.imap.commands) & {
        "SELECT",
        "STORE",
        "UID STORE",
        "APPEND",
        "EXPUNGE",
        "UID EXPUNGE",
        "COPY",
        "UID COPY",
    }
    assert "EXAMINE" in est.imap.commands and est.imap.commands.count("LOGIN") == 1
    assert est.imap.fetches and all(
        items == imap_module.LISTING_ITEMS.upper() for _, items, _ in est.imap.fetches
    )
    sizes = {len(m[1]) for m in est.imap.folders["Sent"].messages}
    assert all(
        returned < min(sizes) for _, _, returned in est.imap.fetches
    )  # far less than any whole message
    assert (
        est.imap.folders["Sent"].deleted == set()
        and len(est.imap.folders["Sent"].messages) == 3
    )


def test_dy7913_the_view_it_uses_cannot_write_and_the_new_read_is_classified_as_a_read():
    for name in (
        "append",
        "select",
        "delete_uids",
        "require_scoped_expunge",
        "uids_between",
        "contains_uid",
    ):
        assert not hasattr(ReadOnlyMailbox, name), name
    assert hasattr(ReadOnlyMailbox, "fetch_listing")
    assert "fetch_listing" in IMAP_READS and "fetch_listing" not in IMAP_WRITES


# --- a failure writes nothing ------------------------------------------------------------------------------------------


def test_dy7913_a_refused_login_writes_nothing_and_leaves_the_previous_file(
    est, monkeypatch
):
    at(monkeypatch)
    (est.inputs / supplier.SENT_FILE).write_text('{"previous": true}')
    est.imap.login_reply = "NO"
    refused(est, "auth_failed")
    assert (est.inputs / supplier.SENT_FILE).read_text() == '{"previous": true}'


def test_dy7913_an_unreachable_mailbox_writes_nothing(est, monkeypatch):
    at(monkeypatch)
    est.imap.stop()
    refused(est, "unreachable")
    assert list(est.inputs.iterdir()) == []


def test_dy7913_a_missing_sent_folder_writes_nothing(est, monkeypatch):
    at(monkeypatch)
    refused(est, "folder_missing", folder="Nowhere")
    assert list(est.inputs.iterdir()) == []


def test_dy7913_a_certificate_the_client_does_not_trust_writes_nothing_and_sends_no_credential(
    est, monkeypatch, tls
):
    at(monkeypatch)
    wrong = ScriptedIMAP(tls=tls.untrusted).start()
    try:
        with override_settings(CATALYST_MAIL_IMAP_PORT=wrong.port):
            refused(est, "tls_refused")
        assert wrong.logins == 0
    finally:
        wrong.stop()
    assert list(est.inputs.iterdir()) == []


def test_dy7913_a_peer_the_client_refuses_gets_no_credential(est, monkeypatch):
    at(monkeypatch)
    monkeypatch.setattr(imap_module, "peer_allowed", lambda *args, **kwargs: False)
    refused(est, "peer_refused")
    assert est.imap.logins == 0 and "LOGIN" not in est.imap.commands


def test_dy7913_a_host_the_allow_list_does_not_admit_is_refused_before_any_connection(
    est, monkeypatch
):
    at(monkeypatch)
    with override_settings(
        CATALYST_ENV="production",
        CATALYST_MAIL_ALLOWED_HOSTS=["other.synthetic.example.test"],
    ):
        refused(est, "not_configured")
    assert est.imap.commands == [] and est.imap.logins == 0


def test_dy7913_a_login_that_is_not_the_pinned_one_is_refused_before_any_connection(
    est, monkeypatch
):
    at(monkeypatch)
    with override_settings(
        CATALYST_ENV="production",
        CATALYST_MAIL_HOST=HOST,
        CATALYST_MAIL_ALLOWED_HOSTS=[HOST],
        CATALYST_MAIL_USER_SHA256=guards.user_digest("someone.else@example.test"),
    ):
        refused(est, "not_configured")
    assert est.imap.commands == []


def test_dy7913_the_new_kind_may_read_the_sent_folder_and_never_send(monkeypatch):
    assert supplier.KIND in runtime.KINDS and supplier.KIND in runtime.SUPPLY_KINDS
    assert (
        supplier.KIND not in runtime.ENFORCED_KINDS
        and supplier.KIND not in guards.PROCESS_ROLES
    )
    assert (
        supplier.KIND in guards.MAIL_KINDS["imap"]
        and supplier.KIND not in guards.MAIL_KINDS["smtp"]
    )
    with override_settings(
        CATALYST_ENV="production",
        CATALYST_MAIL_HOST=HOST,
        CATALYST_MAIL_ALLOWED_HOSTS=[HOST],
    ):
        for kind, imap_ok, smtp_ok in (
            (supplier.KIND, True, False),
            ("reconcile", True, False),
            ("web", True, True),
            ("source", False, False),
            ("capture_correspondence", False, False),
            ("management", False, False),
        ):
            monkeypatch.setitem(runtime._declared, "kind", kind)
            assert transport._host_allowed("imap") is imap_ok, kind
            assert transport._host_allowed("smtp") is smtp_ok, kind
        monkeypatch.setitem(runtime._declared, "kind", "management")
        with pytest.raises(MailboxError) as exc:
            MailboxClient(1)
        assert exc.value.code == "not_configured"


def test_dy7913_a_listing_over_the_limit_is_refused_and_never_truncated(
    est, monkeypatch
):
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<one@example.test>"))
    put(est, mail("b@example.test", message_id="<two@example.test>"))
    size = supplier.supply(est.conf)["bytes"]
    assert (est.inputs / supplier.SENT_FILE).stat().st_size == size
    (est.inputs / supplier.SENT_FILE).write_text('{"previous": true}')
    monkeypatch.setattr(
        supplier, "INPUT_LIMIT", size - 1
    )  # one byte over: refused, the previous file left as it was
    refused(est, "listing_too_large")
    assert (est.inputs / supplier.SENT_FILE).read_text() == '{"previous": true}'
    monkeypatch.setattr(
        supplier, "INPUT_LIMIT", size
    )  # exactly the limit: the producer reads up to it, so it is written
    supplier.supply(est.conf)
    assert (
        listing(est)["count"] == 2
        and (est.inputs / supplier.SENT_FILE).stat().st_size == size
    )


def test_dy7913_a_document_over_eight_mebibytes_is_refused_by_the_real_limit(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o750)
    os.chmod(inputs, 0o750)
    row = {"message": "a" * 64, "recipient": "b" * 64, "date": 1}
    big = {
        "version": 1,
        "kind": "sent_listing",
        "canary": digests.CANARY_DIGEST,
        "message_canary": digests.MESSAGE_CANARY_DIGEST,
        "observed_at": NOW,
        "complete": True,
        "count": 60_000,
        "entries": [row] * 60_000,
    }
    assert (
        len(json.dumps(big, separators=(",", ":"), sort_keys=True).encode())
        > 8 * 1024 * 1024
    )
    with pytest.raises(supplier.Refused) as exc:
        supplier.write_document(str(inputs), big)
    assert exc.value.code == "listing_too_large" and list(inputs.iterdir()) == []
    small = {**big, "count": 1, "entries": [row]}
    assert supplier.write_document(str(inputs), small) < 8 * 1024 * 1024
    assert [p.name for p in inputs.iterdir()] == [supplier.SENT_FILE]


def test_dy7913_a_read_that_runs_out_of_time_writes_nothing(est, monkeypatch):
    ticks = iter([0.0] + [100.0] * 50)
    monkeypatch.setattr(
        supplier,
        "time",
        SimpleNamespace(time=lambda: float(NOW), monotonic=lambda: next(ticks)),
    )
    put(est, mail("a@example.test", message_id="<slow@example.test>"))
    refused(est, "deadline_exceeded")
    assert list(est.inputs.iterdir()) == []


@pytest.mark.skipif(
    os.geteuid() == 0, reason="a directory mode does not stop the superuser"
)
def test_dy7913_an_inputs_directory_that_cannot_be_written_refuses_and_leaves_no_temporary_file(
    est, monkeypatch
):
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<one@example.test>"))
    (est.inputs / supplier.SENT_FILE).write_text('{"previous": true}')
    os.chmod(est.inputs, 0o550)
    try:
        refused(est, "output_unwritable")
    finally:
        os.chmod(est.inputs, 0o750)
    assert [p.name for p in est.inputs.iterdir()] == [supplier.SENT_FILE]


# --- the file ----------------------------------------------------------------------------------------------------------


def test_dy7913_the_file_is_written_atomically_mode_0640_with_one_link_and_no_temporary_left(
    est, monkeypatch
):
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<one@example.test>"))
    path = est.inputs / supplier.SENT_FILE
    path.write_text('{"previous": true}')
    before = path.stat().st_ino
    supplier.supply(est.conf)
    meta = path.stat()
    assert stat.S_ISREG(meta.st_mode) and stat.S_IMODE(meta.st_mode) == 0o640
    assert meta.st_nlink == 1 and meta.st_uid == os.geteuid()
    assert meta.st_ino != before  # replaced by rename, never written in place
    assert [p.name for p in est.inputs.iterdir()] == [supplier.SENT_FILE]
    # The producer's own reader accepts it as a protected input owned by the supplier.
    raw = sources.read_protected(
        str(est.inputs), supplier.SENT_FILE, kit.INPUT_LIMIT, os.geteuid()
    )
    assert json.loads(raw) == listing(est)


# --- no database, no application settings ------------------------------------------------------------------------------


def test_dy7913_a_pass_makes_no_database_query_and_opens_no_connection(
    est, monkeypatch
):
    """This test has no database mark, so the suite's own blocker refuses any connection; this adds a blocker of its own."""
    from django.db.backends.base.base import BaseDatabaseWrapper

    def refuse(*args, **kwargs):
        raise AssertionError("the supplier touched the database")

    for name in ("ensure_connection", "connect", "cursor", "_cursor"):
        monkeypatch.setattr(BaseDatabaseWrapper, name, refuse)
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<one@example.test>"))
    supplier.supply(est.conf)
    assert listing(est)["count"] == 1


def test_dy7913_it_imports_no_model_no_database_layer_and_reads_no_environment():
    tree = ast.parse((ROOT / "workflow" / "onboarding_sent_supplier.py").read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported |= {(node.module or "") + "." + a.name for a in node.names} | {
                node.module or ""
            }
    assert not [
        name
        for name in imported
        if name.startswith(
            ("django.db", "applications", "agreements", "provisioning", "assessments")
        )
    ]
    assert not [
        name for name in imported if name.endswith(".models") or ".models." in name
    ]
    attributes = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    }
    assert not attributes & {"environ", "getenv", "putenv"}
    digests_tree = ast.parse((ROOT / "workflow" / "onboarding_digests.py").read_text())
    assert not [
        n
        for n in ast.walk(digests_tree)
        if isinstance(n, (ast.Import, ast.ImportFrom)) and "django" in ast.dump(n)
    ]


def test_dy7913_the_settings_come_from_the_configuration_alone(est, monkeypatch):
    monkeypatch.setenv("CATALYST_MAIL_PASSWORD", "application-secret")
    monkeypatch.setenv("CATALYST_MAIL_HOST", "application.example.test")
    values = supplier.settings_values(est.conf, "from-the-credential-file")
    assert values["CATALYST_MAIL_PASSWORD"] == "from-the-credential-file"
    assert (
        values["CATALYST_MAIL_HOST"] == "127.0.0.1" and values["CATALYST_ENV"] == "test"
    )
    assert set(values) <= {
        "CATALYST_ENV",
        "CATALYST_MAIL_HOST",
        "CATALYST_MAIL_TEST_HOST",
        "CATALYST_MAIL_IMAP_PORT",
        "CATALYST_MAIL_USER",
        "CATALYST_MAIL_PASSWORD",
        "CATALYST_MAIL_USER_SHA256",
        "CATALYST_MAIL_DENIED_USER_SHA256",
        "CATALYST_MAIL_ALLOWED_HOSTS",
        "CATALYST_MAIL_CA_FILE",
        "CATALYST_MAIL_TAKEOVER",
        "CATALYST_SEND_EVIDENCE_SOURCE",
    }


def run_child(est, *, config=None):
    """The supplier as its own process: a bare environment (no CATALYST_*, no DJANGO_SETTINGS_MODULE), real settings."""
    code = (
        "import os, sys\n"
        "from workflow import onboarding_receipts as r\n"
        "r.RUNTIME_OWNER = os.geteuid()\n"
        "from workflow import onboarding_sent_supplier as s\n"
        "status = s.main(sys.argv[1:])\n"
        "from django.apps import apps\n"
        "import django.conf\n"
        "models = sorted(m for m in sys.modules if m.endswith('.models') and m.split('.')[0] in "
        "{'applications', 'correspondence', 'workflow', 'agreements', 'provisioning', 'assessments', 'accounts'})\n"
        "env = django.conf.settings.CATALYST_ENV if django.conf.settings.configured else None\n"
        "print('CHILD', apps.ready, models, env)\n"
        "sys.exit(status)\n"
    )
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return subprocess.run(
        [sys.executable, "-c", code, "--config", str(config or est.path)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_dy7913_run_as_its_own_process_it_needs_no_database_settings_or_models(est):
    put(
        est,
        mail("a.person@example.test", message_id="<child@example.test>"),
        int(time.time()) - 60,
    )
    done = run_child(est)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    result = json.loads(lines[0])
    assert (
        result["result"] == "written"
        and result["entries"] == 1
        and "reason" not in result
    )
    assert (
        lines[1] == "CHILD False [] test"
    )  # the app registry never loaded, so no model could be
    assert listing(est)["entries"][0]["recipient"] == digests.address_digest(
        "a.person@example.test"
    )
    assert "@" not in done.stdout + done.stderr


def test_dy7913_run_as_its_own_process_an_unreadable_credential_or_configuration_exits_2_with_a_code(
    est,
):
    os.chmod(est.conf["password_file"], 0o640)  # another user could read it: refused
    done = run_child(est)
    assert done.returncode == 2 and json.loads(done.stdout.splitlines()[0]) == {
        "reason": "not_configured",
        "result": "refused",
        "role": "sent_supplier",
    }
    assert (
        PASSWORD not in done.stdout + done.stderr and list(est.inputs.iterdir()) == []
    )
    done = run_child(est, config=est.tmp / "absent.json")
    assert done.returncode == 2 and PASSWORD not in done.stdout + done.stderr


# --- the command, its codes and what it logs ---------------------------------------------------------------------------


@pytest.fixture
def command(est, monkeypatch):
    """`main` in this process: the settings the fixture applied stand in for the ones `main` would configure."""
    monkeypatch.setattr(supplier, "apply_settings", lambda values: None)
    return lambda: supplier.main(["--config", str(est.path)])


def test_dy7913_the_command_exits_0_on_a_listing_1_on_a_refusal_and_2_on_a_bad_configuration(
    est, command, monkeypatch, capsys
):
    at(monkeypatch)
    put(est, mail("a@example.test", message_id="<one@example.test>"))
    assert command() == 0
    out = json.loads(capsys.readouterr().out)
    assert (
        out["result"] == "written"
        and out["entries"] == 1
        and set(out) >= {"bytes", "clamped", "mails", "no_recipient", "unkeyed"}
    )
    est.imap.login_reply = "NO"
    assert command() == 1
    assert json.loads(capsys.readouterr().out) == {
        "reason": "auth_failed",
        "result": "refused",
        "role": "sent_supplier",
    }
    monkeypatch.setattr(
        receipts, "RUNTIME_OWNER", os.geteuid() + 1
    )  # a configuration the estate operator does not own
    assert command() == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "not_configured"


def test_dy7913_an_unforeseen_failure_is_a_code_and_never_its_text(
    est, command, monkeypatch, capsys, caplog
):
    def explode(folder):
        raise RuntimeError("marker-secret-text " + MARKERS[0])

    monkeypatch.setattr(supplier, "read_listing", explode)
    with caplog.at_level(logging.DEBUG):
        assert command() == 1
    seen = capsys.readouterr()
    assert json.loads(seen.out)["reason"] == "unexpected"
    for text in (seen.out, seen.err, caplog.text):
        assert "marker-secret-text" not in text and MARKERS[0] not in text
    assert "RuntimeError" in caplog.text


def test_dy7913_no_address_message_id_subject_body_or_credential_reaches_a_log_or_the_output(
    est, command, monkeypatch, capsys, caplog
):
    at(monkeypatch)
    put(est, mail(MARKERS[0], message_id="<" + MARKERS[1] + ">", cc="cc." + MARKERS[0]))
    est.imap.folders["Sent"].add(
        mail("garbled-to", message_id=None), internaldate='"not a date"'
    )
    seen = []
    with caplog.at_level(logging.DEBUG):
        assert (
            command() == 1
        )  # the unreadable date refuses it, which exercises the refusal path
        seen.append(capsys.readouterr())
        est.imap.folders["Sent"].messages.pop()
        assert command() == 0
        seen.append(capsys.readouterr())
        est.imap.login_reply = "NO"
        assert command() == 1
        seen.append(capsys.readouterr())
    text = caplog.text + "".join(s.out + s.err for s in seen)
    for marker in MARKERS:
        assert marker not in text, marker
    assert (
        "@" not in text
        and "sent listing written" in caplog.text
        and "sent supplier refused" in caplog.text
    )
    assert "@" not in (est.inputs / supplier.SENT_FILE).read_text()


# --- configuration and credential --------------------------------------------------------------------------------------


def test_dy7913_the_configuration_has_exactly_the_documented_keys_and_is_owned_like_the_publishers(
    est, tmp_path
):
    assert supplier.load_config(est.path)["host"] == "127.0.0.1"
    for changes in (
        {"unknown": 1},
        {"inputs": "relative/inputs"},
        {"password_file": "relative"},
        {"imap_port": "993"},
        {"imap_port": 0},
        {"allowed_hosts": "mx.example.test"},
        {"takeover": "yes"},
        {"environment": "elsewhere"},
    ):
        path = write_config(tmp_path, {**est.conf, **changes})
        with pytest.raises(ValueError):
            supplier.load_config(path)
    for name in ("host", "user", "password_file", "folder", "inputs", "environment"):
        path = write_config(tmp_path, {k: v for k, v in est.conf.items() if k != name})
        with pytest.raises(ValueError):
            supplier.load_config(path)
    write_config(tmp_path, est.conf, mode=0o660)  # group-writable
    with pytest.raises(ValueError):
        supplier.load_config(est.path)
    write_config(tmp_path, est.conf)


def test_dy7913_a_live_configuration_must_name_the_host_pin_the_login_and_deny_the_first_generation_mailbox(
    est, tmp_path
):
    legacy = guards.user_digest("legacy@example.test")
    live = {
        **est.conf,
        "environment": "production",
        "host": HOST,
        "allowed_hosts": [HOST],
        "user_sha256": guards.user_digest(USER),
        "denied_user_sha256": [legacy],
    }
    live.pop("ca_file")
    assert supplier.load_config(write_config(tmp_path, live))["host"] == HOST
    for changes in (
        {"allowed_hosts": []},
        {"allowed_hosts": ["other.synthetic.example.test"]},
        {"user_sha256": ""},
        {"user_sha256": guards.user_digest("someone.else@example.test")},
        {"denied_user_sha256": []},
        {"denied_user_sha256": [guards.user_digest(USER)]},
        {"user_sha256": "not-a-digest"},
    ):
        with pytest.raises(ValueError):
            supplier.load_config(write_config(tmp_path, {**live, **changes}))
    # Only the swap value lifts the denial of the first-generation mailbox, as for the application.
    swapped = {
        **live,
        "denied_user_sha256": [guards.user_digest(USER)],
        "takeover": guards.MAIL_TAKEOVER_VALUE,
    }
    assert (
        supplier.load_config(write_config(tmp_path, swapped))["takeover"]
        == guards.MAIL_TAKEOVER_VALUE
    )


def test_dy7913_the_credential_is_one_line_of_a_private_file_of_the_suppliers_own(
    tmp_path,
):
    path = tmp_path / "credential"

    def write(data, mode=0o600):
        path.write_bytes(data)
        path.chmod(mode)

    write(b"synthetic-one\n")
    assert supplier.read_credential(str(path)) == "synthetic-one"
    write(b"synthetic-two")
    assert supplier.read_credential(str(path)) == "synthetic-two"
    for data, mode in (
        (b"", 0o600),
        (b"\n", 0o600),
        (b"line-one\nline-two\n", 0o600),
        (b"has\x00nul", 0o600),
        (b"x" * 5000, 0o600),
        (b"synthetic-three\n", 0o640),  # readable by the group
        (b"synthetic-four\n", 0o604),  # readable by anyone
        (b"\xff\xfe", 0o600),
    ):
        write(data, mode)
        with pytest.raises(ValueError):
            supplier.read_credential(str(path))
    write(b"synthetic-five\n")
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(OSError):
        supplier.read_credential(str(link))
    with pytest.raises(OSError):
        supplier.read_credential(str(tmp_path / "absent"))
    other = tmp_path / "other"
    os.link(path, other)  # a second link to the credential
    with pytest.raises(ValueError):
        supplier.read_credential(str(path))


# --- the fetch parser, against the shapes real servers use -------------------------------------------------------------


class Scripted:
    """An `imaplib`-shaped object that returns the canned answer of one FETCH."""

    def __init__(self, answer, status="OK"):
        self.answer, self.status, self.asked = answer, status, []

    def uid(self, command, *args):
        self.asked.append((command, *args))
        return self.status, self.answer


def client_with(answer, status="OK"):
    client = object.__new__(MailboxClient)
    client.imap = Scripted(answer, status)
    return client


HEADERS = b"Message-ID: <p@example.test>\r\nTo: x@example.test\r\n\r\n"


def test_dy7913_the_fetch_parser_reads_the_date_before_or_after_the_literal_and_skips_unsolicited_lines():
    prefix = b'1 (UID 7 INTERNALDATE "13-Oct-2026 10:00:00 +0000" BODY[HEADER.FIELDS (MESSAGE-ID TO)] {58}'
    late = b"2 (BODY[HEADER.FIELDS (MESSAGE-ID TO)] {58}"
    answer = [
        (prefix, HEADERS),
        b")",
        (late, HEADERS),
        b' INTERNALDATE "14-Oct-2026 11:00:00 +0200" UID 9)',
        b"3 (UID 11 FLAGS (\\Seen))",  # an unsolicited flags update: not an answer to this FETCH
        b'4 (UID 12 INTERNALDATE "15-Oct-2026 12:00:00 +0000" BODY[HEADER.FIELDS (MESSAGE-ID TO)] "")',  # no literal
    ]
    found = client_with(answer).fetch_listing([12, 7, 9, 7])
    assert found == {
        7: ('"13-Oct-2026 10:00:00 +0000"', HEADERS),
        9: ('"14-Oct-2026 11:00:00 +0200"', HEADERS),
        12: ('"15-Oct-2026 12:00:00 +0000"', b""),
    }


def test_dy7913_the_fetch_asks_for_runs_of_uids_in_batches_and_for_nothing_but_the_listing_items():
    client = client_with([])
    assert client.fetch_listing(list(range(1, 251)) + [400, 402]) == {}
    asked = client.imap.asked
    assert [call[1] for call in asked] == ["1:100", "101:200", "201:250,400,402"]
    assert {call[0] for call in asked} == {"FETCH"} and {call[2] for call in asked} == {
        imap_module.LISTING_ITEMS
    }
    assert (
        "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID TO)]" in imap_module.LISTING_ITEMS
        and "BODY[" not in imap_module.LISTING_ITEMS.replace("BODY.PEEK[", "")
    )


def test_dy7913_a_fetch_the_server_refuses_or_garbles_is_a_protocol_error():
    with pytest.raises(MailboxError) as exc:
        client_with([], status="NO").fetch_listing([1])
    assert exc.value.code == "protocol_error"
    with pytest.raises(MailboxError) as exc:
        client_with(
            [(b"1 (BODY[HEADER.FIELDS (MESSAGE-ID TO)] {58}", HEADERS), b")"]
        ).fetch_listing([1])  # no UID, no date
    assert exc.value.code == "protocol_error"


# --- the deployed definition -------------------------------------------------------------------------------------------


def unit_lines(path):
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


DROP_IN = (
    UNITS / "catalyst-onboarding-supply@correspondence.service.d" / "supply-role.conf"
)


def timeout(name):
    import re

    return int(
        re.search(r"^TimeoutStartSec=(\d+)s$", (UNITS / name).read_text(), re.M)[1]
    )


def test_dy7913_the_unit_runs_the_supplier_as_its_own_user_with_one_credential_and_one_writable_directory():
    lines = unit_lines(DROP_IN)
    assert lines[0] == "[Service]"
    assert (
        "User=catalyst-supply-correspondence" in lines
        and "Group=catalyst-capture-correspondence" in lines
    )
    credentials = [line for line in lines if line.startswith("LoadCredential=")]
    assert credentials == [
        "LoadCredential=imap_password:/etc/catalyst/onboarding-source/secrets/supply_correspondence_password"
    ]
    for denied in ("secret_key", "db_password", "source_password", "capture_"):
        assert not any(denied in line for line in lines)
    assert not any(
        line.startswith(
            (
                "Environment=CATALYST_DB",
                "Environment=CATALYST_PROCESS_ROLE",
                "Environment=CATALYST_SECRETS_DIR",
            )
        )
        for line in lines
    )
    assert any(
        line.startswith("UnsetEnvironment=")
        and "CATALYST_MAIL_PASSWORD" in line
        and "DJANGO_SETTINGS_MODULE" in line
        for line in lines
    )
    writable = {
        path
        for line in lines
        if line.startswith("ReadWritePaths=")
        for path in line.split("=", 1)[1].split()
    }
    assert writable == {"/srv/catalyst/onboarding-capture/correspondence/inputs"}
    assert {
        path
        for line in lines
        if line.startswith("BindPaths=")
        for path in line.split("=", 1)[1].split()
    } == writable
    assert not any(
        line.startswith("BindReadOnlyPaths=") for line in lines
    )  # not even the batch is visible
    assert (
        "TemporaryFileSystem=/srv/catalyst/onboarding-capture:ro /var/lib/catalyst/onboarding-history:ro"
        in lines
    )
    for hardening in (
        "CapabilityBoundingSet=",
        "AmbientCapabilities=",
        "PrivateDevices=yes",
        "MemoryDenyWriteExecute=yes",
        "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        "SystemCallFilter=~@privileged @resources",
    ):
        assert hardening in lines
    assert not any(
        line.startswith(("WantedBy", "ExecStart", "Restart", "OnCalendar"))
        for line in lines
    )
    import re

    for line in lines[1:]:
        assert not re.search(
            r"(?i)(password|secret|token|key)=[^\s%]*[A-Za-z0-9+/]{20,}", line
        )


def test_dy7913_the_supplier_is_a_third_identity_beside_the_producer_and_the_publisher():
    template = unit_lines(UNITS / "catalyst-onboarding-supply@.service")
    assert "User=catalyst-supply-%i" in template and "Type=oneshot" in template
    assert "ExecStart=/usr/local/libexec/catalyst/onboarding-supply-role %i" in template
    launcher = (UNITS / "onboarding-supply-role").read_text()
    assert (
        "workflow.onboarding_sent_supplier" in launcher
        and "correspondence-supply.json" in launcher
        and "exit 2" in launcher
    )
    assert os.access(UNITS / "onboarding-supply-role", os.X_OK)
    mine = {
        line
        for line in unit_lines(DROP_IN) + template
        if line.startswith(("User=", "Group="))
    }
    producer = unit_lines(
        UNITS
        / "catalyst-onboarding-capture@correspondence.service.d"
        / "capture-role.conf"
    )
    publisher = unit_lines(
        UNITS
        / "catalyst-onboarding-source@correspondence.service.d"
        / "source-role.conf"
    )
    assert (
        "User=catalyst-cust-correspondence" in producer
        and "User=catalyst-source-correspondence" in publisher
    )
    for other in (producer, publisher):
        assert "User=catalyst-supply-correspondence" not in other
        assert not any(line.startswith("LoadCredential=imap") for line in other)
    # The producer's group is the one the supplier is a member of, so the producer reads what the supplier writes.
    assert (
        "Group=catalyst-capture-correspondence" in mine
        and "Group=catalyst-capture-correspondence" in producer
    )
    # The producer still holds no mailbox credential and is told so; it never writes its own inputs.
    assert any(
        line.startswith("UnsetEnvironment=") and "CATALYST_MAIL_PASSWORD" in line
        for line in producer
    )
    assert (
        "BindReadOnlyPaths=/srv/catalyst/onboarding-capture/correspondence/inputs /var/lib/catalyst/onboarding-history/batch"
        in producer
    )


def test_dy7913_the_supplier_runs_beside_discovery_so_the_cycles_budget_holds():
    import re

    unit, discovery_slot = (
        timeout("catalyst-onboarding-supply@.service"),
        timeout("catalyst-onboarding-source@.service"),
    )
    producer, cycle = (
        timeout("catalyst-onboarding-capture@.service"),
        timeout("catalyst-onboarding-source-cycle.service"),
    )
    publishers = len(
        re.search(
            r"^for role in (.+)$", (UNITS / "onboarding-source-cycle").read_text(), re.M
        )[1].split()
    )
    assert (
        unit <= discovery_slot
    )  # inside the 12 seconds discovery already has, because the two run together
    assert (
        max(unit, discovery_slot)
        + producer
        + publishers * discovery_slot
        + discovery_slot
        <= cycle
    )
    # Run after discovery instead, the cycle would not fit: the arithmetic the script's `&` exists for.
    assert (
        discovery_slot + unit + producer + publishers * discovery_slot + discovery_slot
        > cycle
    )
    # The command's own bounds fit the unit's: one network wait on top of the whole read, and the read itself.
    assert (
        0 < supplier.PASS_DEADLINE
        and supplier.PASS_DEADLINE + supplier.IO_TIMEOUT < unit
    )
    assert (
        supplier.PASS_DEADLINE < kit.LIFE
    )  # the listing is far younger than the 180 seconds a pin may rest on it
    assert not list(
        UNITS.glob("catalyst-onboarding-supply*.timer")
    )  # one scheduler: the cycle's, never a second


def run_cycle(tmp_path, *, failing=None):
    """The deployed cycle script, run for real with a `systemctl` that logs each unit's start and end in order."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    stub = bin_dir / "systemctl"
    stub.write_text(
        "#!/bin/sh\n"
        f'echo "begin $2" >> {calls}\n'
        'case "$2" in\n'
        "  *supply@*|*@discover.service) sleep 0.4 ;;\n"
        "esac\n"
        f'echo "end $2" >> {calls}\n'
        + (f'[ "$2" = "{failing}" ] && exit 1\n' if failing else "")
        + "exit 0\n"
    )
    stub.chmod(0o755)
    done = subprocess.run(
        ["/bin/sh", str(UNITS / "onboarding-source-cycle")],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done, calls.read_text().splitlines()


SUPPLY = "catalyst-onboarding-supply@correspondence.service"
DISCOVER = "catalyst-onboarding-source@discover.service"


def test_dy7913_the_cycle_refreshes_the_listing_beside_discovery_and_before_any_producer(
    tmp_path,
):
    done, calls = run_cycle(tmp_path)
    assert done.returncode == 0 and done.stderr == ""
    captures = [
        i
        for i, line in enumerate(calls)
        if line.startswith("begin catalyst-onboarding-capture@")
    ]
    assert len(captures) == 2
    # Started together (each began before the other ended), and both finished before the first producer began.
    assert calls.index(f"begin {SUPPLY}") < calls.index(f"end {DISCOVER}")
    assert calls.index(f"begin {DISCOVER}") < calls.index(f"end {SUPPLY}")
    assert max(calls.index(f"end {SUPPLY}"), calls.index(f"end {DISCOVER}")) < min(
        captures
    )
    assert calls[-1] == "end catalyst-onboarding-source@assemble.service"
    script = (UNITS / "onboarding-source-cycle").read_text()
    assert f"systemctl start {SUPPLY} &" in script and 'wait "$supplier" ||' in script
    assert script.index(SUPPLY) < script.index("catalyst-onboarding-capture@")


def test_dy7913_a_supplier_that_fails_is_named_and_stops_nothing_else_so_the_producer_refuses_and_holds(
    tmp_path,
):
    done, calls = run_cycle(tmp_path, failing=SUPPLY)
    assert done.returncode == 1
    assert (
        "the correspondence supplier failed" in done.stderr
        and "capture producer failed" not in done.stderr
    )
    for unit in (
        "catalyst-onboarding-capture@identity.service",
        "catalyst-onboarding-capture@correspondence.service",
        "catalyst-onboarding-source@correspondence.service",
        "catalyst-onboarding-source@assemble.service",
    ):
        assert f"end {unit}" in calls, unit
    assert calls[-1] == "end catalyst-onboarding-source@assemble.service"


def test_dy7913_a_discovery_that_fails_still_ends_the_cycle_at_once_as_before(tmp_path):
    done, calls = run_cycle(tmp_path, failing=DISCOVER)
    assert done.returncode != 0
    assert not [line for line in calls if "capture@" in line or "assemble" in line]


def test_dy7913_the_readme_and_the_runbook_state_the_supplier_its_identity_and_the_one_item_the_owner_supplies():
    readme = " ".join((UNITS / "README.md").read_text().split())
    runbook = " ".join(
        (
            ROOT
            / "000-docs"
            / "141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md"
        )
        .read_text()
        .split()
    )
    for text in (readme, runbook):
        for phrase in (
            "catalyst-onboarding-supply@correspondence.service",
            "catalyst-supply-correspondence",
            "workflow.onboarding_sent_supplier",
            "correspondence-supply.json",
            "supply_correspondence_password",
            "read-only credential for the service mailbox's Sent folder",
        ):
            assert phrase in text, phrase
    assert "no tool for it is shipped with this producer" not in readme
    assert "No supplier exists yet for any of the three inputs" not in runbook
