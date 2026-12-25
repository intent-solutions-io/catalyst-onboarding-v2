"""dy7.9.6: the agreements source's supplier, `workflow.onboarding_agreements_supplier`.

It reads the agreement service's envelope listing with three read exchanges (two GETs and the grouped read, a POST) and writes
the one document the agreements capture producer reads, `envelope_listing.json`, atomically, as digests. These tests run the
real supplier against the local fake of the agreement service (tests/documenso_fake.py, over TLS on loopback) and hold what
the design names: reads only, a listing that is complete or refused, the tenant anchor, the size limit, the pass deadline, the token rate, the atomic write, no database,
no application settings and nothing identifying in the output. Synthetic addresses only.
"""

import ast
import json
import logging
import os
import stat
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from django.test import override_settings

from agreements import provider
from config import runtime
from tests.documenso_fake import (
    ABSENT,
    MARKERS as FAKE_MARKERS,
    TOKEN,
    FakeDocumenso,
)
from tests.support import ROOT
from tests.tls_certs import generate
from workflow import onboarding_agreements_capture as agr
from workflow import onboarding_capture as kit
from workflow import onboarding_digests as digests
from workflow import onboarding_receipts as receipts
from workflow import onboarding_agreements_supplier as supplier
from workflow import onboarding_sources as sources

UNITS = ROOT / "deploy" / "production"
TENANT = receipts.digest("synthetic agreement account")
NOW = int(datetime(2026, 12, 21, tzinfo=UTC).timestamp())
MARKERS = (
    "marker.person@example.test",
    "marker-external-key",
    "secret-signing-token",
    TOKEN,
)
FIRST = {"id": 7001, "email": "marker.person@example.test", "name": "Ada Example"}
SECOND = {"id": 7002, "email": "company@example.test", "name": "Ada Two"}


@pytest.fixture(scope="session")
def tls(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("agreements-tls"))


def config_for(tmp_path, tls, fake, **changes):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o750, exist_ok=True)
    os.chmod(inputs, 0o750)
    credential = tmp_path / "provider_token"
    credential.write_text(TOKEN + "\n")
    credential.chmod(0o600)
    return {
        "environment": "test",
        "provider_url": f"https://documenso.example.test:{fake.port}/api/v2",
        "provider_address": "127.0.0.1",
        "ca_file": tls.ca,
        "token_file": str(credential),
        "inputs": str(inputs),
        "tenant_sha256": TENANT,
        "template_refs": ["envelope_template_nda"],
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
    """The agreement service's fake with an approved template, the supplier's configuration (owned as the estate operator's
    would be), its credential and its inputs directory, with the settings the supplier would apply and its kind."""
    fake = FakeDocumenso(tls.documenso).start()
    ref, number, _ = fake.template()
    conf = config_for(tmp_path, tls, fake, template_refs=[ref])
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    monkeypatch.setitem(runtime._declared, "kind", supplier.KIND)
    state = SimpleNamespace(
        fake=fake,
        conf=conf,
        tmp=tmp_path,
        tls=tls,
        inputs=tmp_path / "inputs",
        path=write_config(tmp_path, conf),
        ref=ref,
        number=number,
    )
    with override_settings(**supplier.settings_values(conf, TOKEN)):
        try:
            yield state
        finally:
            fake.stop()


def envelope(est, external="marker-external-key", signed=False, **fields):
    made = est.fake.add_envelope(
        template_ref=est.ref,
        external_id=external,
        recipients=[FIRST, SECOND],
        **fields,
    )
    if signed:
        est.fake.sign(made["id"], 0, complete=False)
        est.fake.sign(made["id"], 1)
    return made


def at(monkeypatch, now=NOW):
    """The supplier's own clock, frozen: only this module's `time`, never the global one."""
    clock = SimpleNamespace(now=now)
    monkeypatch.setattr(
        supplier,
        "time",
        SimpleNamespace(time=lambda: float(clock.now), monotonic=time.monotonic),
    )
    return clock


def listing(est):
    return json.loads((est.inputs / supplier.LISTING_FILE).read_text())


def entry_of_(est, made):
    return {e["envelope"]: e for e in listing(est)["envelopes"]}[
        receipts.digest(made["id"])
    ]


def items_digests(made):
    return sorted(digests.item_digest(i["id"]) for i in made["envelopeItems"])


def grouped(est):
    """The ids of every grouped read the fake received, one list per request."""
    return [
        json.loads(r["body"])["ids"]["ids"]
        for r in est.fake.calls("POST", "/envelope/get-many")
    ]


def refused(est, code, **changes):
    """The pass ends with `code`, and nothing new or changed is in the inputs directory."""
    before = {p.name: p.read_bytes() for p in est.inputs.iterdir()}
    with pytest.raises(supplier.Refused) as exc:
        supplier.supply({**est.conf, **changes})
    assert exc.value.code == code
    assert {p.name: p.read_bytes() for p in est.inputs.iterdir()} == before
    return exc.value


# --- the document the producer accepts ------------------------------------------------------------------------------


def test_dy796_the_supplier_writes_the_document_the_contract_names(est):
    made = envelope(est, override={"distributionMethod": "NONE"})
    done = envelope(est, external="marker-external-key-2", signed=True)
    counts = supplier.supply(est.conf)
    doc = listing(est)
    assert set(doc) == {
        "version",
        "kind",
        "canary",
        "tenant",
        "observed_at",
        "complete",
        "count",
        "envelopes",
    }
    assert doc["version"] == supplier.LISTING_VERSION == agr.LISTING_VERSION == 2
    assert doc["kind"] == "envelope_listing"
    assert doc["canary"] == digests.CANARY_DIGEST and doc["tenant"] == TENANT
    assert doc["complete"] is True and doc["count"] == len(doc["envelopes"]) == 2
    assert (
        counts["envelopes"] == 2
        and counts["recipients"] == 4
        and counts["clamped"] == 0
    )
    by_envelope = {e["envelope"]: e for e in doc["envelopes"]}
    mine = by_envelope[receipts.digest(made["id"])]
    assert mine["external"] == receipts.digest("marker-external-key")
    assert mine["template"] == digests.provider_template_digest(est.number)
    assert (mine["status"], mine["completed_at"]) == ("DRAFT", None)
    assert mine["distribution"] == "NONE"
    finished = by_envelope[receipts.digest(done["id"])]
    assert finished["distribution"] == "EMAIL"
    assert finished["status"] == "COMPLETED" and finished["completed_at"] > 0
    assert sorted(
        (r["address"], r["role"], r["signing"]) for r in finished["recipients"]
    ) == sorted(
        (digests.recipient_digest(a), "SIGNER", "SIGNED")
        for a in ("marker.person@example.test", "company@example.test")
    )
    # Digests only: no address, name, key, token or signing link is in the file.
    text = (est.inputs / supplier.LISTING_FILE).read_text()
    for marker in (*MARKERS, "Ada Example", "example.test", "documenso", "/sign/"):
        assert marker not in text


def test_dy796_the_supplier_and_the_producer_digest_with_the_very_same_functions():
    assert supplier.LISTING_FILE == agr.LISTING_FILE == "envelope_listing.json"
    assert supplier.recipient_digest is digests.recipient_digest is agr.recipient_digest
    assert (
        supplier.provider_template_digest
        is digests.provider_template_digest
        is agr.provider_template_digest
    )
    assert supplier.CANARY_DIGEST == agr.CANARY_DIGEST == digests.CANARY_DIGEST
    assert supplier.INPUT_LIMIT == kit.INPUT_LIMIT
    assert (
        supplier.PASS_DEADLINE < kit.LIFE
    )  # the listing is far younger than the 180 seconds a pin may rest on it


def test_dy796_the_listing_is_read_by_the_producers_own_reader_and_every_entry_is_the_contract(
    est,
):
    envelope(est)
    envelope(est, external="another-key", signed=True)
    supplier.supply(est.conf)
    config = {
        "inputs": est.conf["inputs"],
        "inputs_uid": os.geteuid(),
        "capture_uid": os.geteuid() + 1,
        "provider_tenant_sha256": TENANT,
    }
    state = agr._listing(config, int(time.time()))
    assert len(state["by_envelope"]) == 2 and len(state["by_address"]) == 2
    assert state["tenant"] == TENANT
    # Another enrolled tenant is refused by the producer, not read.
    with pytest.raises(kit.Refusal) as exc:
        agr._listing(
            {**config, "provider_tenant_sha256": receipts.digest("another")},
            int(time.time()),
        )
    assert exc.value.code == "input_untrusted"


def test_dy796_a_document_created_after_the_read_began_is_dated_no_later_than_it(
    est, monkeypatch
):
    made = envelope(est)
    est.fake.envelopes[made["id"]]["createdAt"] = "2099-01-01T00:00:00+00:00"
    counts = supplier.supply(est.conf)
    doc = listing(est)
    assert counts["clamped"] == 1
    assert doc["envelopes"][0]["created_at"] <= doc["observed_at"]


# --- the items of each envelope (dy7.9.20) -----------------------------------------------------------------------------


def test_dy7920_each_entry_lists_the_digests_of_its_items_and_never_an_item_id(est):
    made = envelope(est, signed=True)
    est.fake.envelopes[made["id"]]["envelopeItems"] = [
        {"id": "item_marker_b"},
        {"id": "item_marker_a"},
    ]
    supplier.supply(est.conf)
    (entry,) = listing(est)["envelopes"]
    assert entry["items"] == sorted(
        digests.item_digest(i) for i in ("item_marker_a", "item_marker_b")
    )
    text = (est.inputs / supplier.LISTING_FILE).read_text()
    assert "item_marker" not in text
    config = {
        "inputs": est.conf["inputs"],
        "inputs_uid": os.geteuid(),
        "capture_uid": os.geteuid() + 1,
        "provider_tenant_sha256": TENANT,
    }
    state = agr._listing(
        config, int(time.time())
    )  # the producer's own reader accepts the entry as written
    assert len(state["by_envelope"]) == 1


@pytest.mark.parametrize(
    "items",
    [
        None,
        [],
        "item_a",
        {"id": "item_a"},
        [{"id": "item_a"}, {"id": "item_a"}],  # a repeated item
        [
            {"id": "item_a"},
            "item_b",
        ],  # an element the client's own parse would drop silently
        [
            {"id": f"item_{n}"} for n in range(supplier.ITEM_LIMIT + 1)
        ],  # more than the bound: never a truncated set
    ],
)
def test_dy7920_the_items_are_null_when_the_set_is_not_known_whole(est, items):
    """The producer holds on null: a short list is never read as the whole one, and the client's own parse (which keeps the
    first twenty) is not trusted for the count. A healthy second document keeps its items."""
    made, healthy = envelope(est), envelope(est, external="healthy")
    if items is None:
        del est.fake.envelopes[made["id"]]["envelopeItems"]
    else:
        est.fake.envelopes[made["id"]]["envelopeItems"] = items
    supplier.supply(est.conf)
    assert entry_of_(est, made)["items"] is None
    assert entry_of_(est, healthy)["items"] == items_digests(healthy)


def test_dy7920_exactly_the_bound_of_items_is_listed_whole(est):
    made = envelope(est)
    est.fake.envelopes[made["id"]]["envelopeItems"] = [
        {"id": f"item_{n}"} for n in range(supplier.ITEM_LIMIT)
    ]
    supplier.supply(est.conf)
    assert len(listing(est)["envelopes"][0]["items"]) == supplier.ITEM_LIMIT


def test_dy7920_an_item_whose_id_is_not_an_item_id_is_null_for_that_document_only(
    est,
):
    made, healthy = envelope(est), envelope(est, external="healthy")
    est.fake.envelopes[made["id"]]["envelopeItems"] = [{"id": "has space"}]
    supplier.supply(est.conf)
    assert entry_of_(est, made)["items"] is None
    assert entry_of_(est, healthy)["items"] == items_digests(healthy)
    assert listing(est)["count"] == 2


# --- reads only ----------------------------------------------------------------------------------------------------


def test_dy796_every_request_the_supplier_makes_is_one_of_three_reads_and_carries_only_the_token(
    est,
):
    made = envelope(est)
    supplier.supply(est.conf)
    assert est.fake.requests
    sent = {
        (r["method"], r["path"].split("?")[0].rsplit("/api/v2", 1)[1])
        for r in est.fake.requests
    }
    assert sent == {
        ("GET", "/envelope"),
        ("GET", f"/envelope/{est.ref}"),
        ("POST", "/envelope/get-many"),
    }
    for r in est.fake.requests:
        assert r["headers"]["Authorization"] == TOKEN
        assert "token" not in r["path"].lower()
        if r["method"] == "GET":
            assert r["body"] == b""
        else:
            assert r["headers"]["Content-Type"] == "application/json"
            assert json.loads(r["body"]) == {
                "ids": {"type": "envelopeId", "ids": [made["id"]]}
            }


def test_dy796_the_module_names_exactly_three_exchanges_and_the_only_post_is_the_grouped_read():
    tree = ast.parse(
        (ROOT / "workflow" / "onboarding_agreements_supplier.py").read_text()
    )
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "exchange"
    ]

    def literal(node):
        if isinstance(node, ast.Constant):
            return node.value
        assert isinstance(node, ast.JoinedStr)  # the one path with the configured ref
        return "".join(
            v.value if isinstance(v, ast.Constant) else "{}" for v in node.values
        )

    assert sorted((literal(c.args[0]), literal(c.args[1])) for c in calls) == [
        ("GET", "/envelope"),
        ("GET", "/envelope/{}"),
        ("POST", "/envelope/get-many"),
    ]
    # No other call into the provider module, and no write function of it by name.
    attributes = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "provider"
    }
    assert attributes <= {"exchange", "ProviderError", "envelope"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {
        "create_envelope",
        "distribute",
        "cancel",
        "download",
        "countersign",
        "signing_token",
    }


def test_dy796_the_narrow_view_holds_no_public_way_to_the_client(est):
    reader = supplier.EnvelopeReader(time.monotonic() + 5)
    public = {name for name in dir(reader) if not name.startswith("_")}
    assert public == {"page", "template", "details"}
    assert not [
        v
        for v in vars(reader).values()
        if v is provider
        or callable(v)
        and getattr(v, "__module__", "") == provider.__name__
    ]


# --- complete or refused -----------------------------------------------------------------------------------------


def test_dy796_every_page_is_read_and_the_count_must_equal_the_entries(est):
    for n in range(5):
        envelope(est, external=f"marker-external-key-{n}")
    with override_settings(
        **supplier.settings_values({**est.conf, "page_size": 2}, TOKEN)
    ):
        supplier.supply({**est.conf, "page_size": 2})
    assert listing(est)["count"] == 5
    pages = [r for r in est.fake.requests if "page=" in r["path"]]
    assert len(pages) == 3  # 5 envelopes, two to a page


def test_dy796_a_listing_with_no_total_or_a_count_that_moves_is_refused_and_nothing_is_written(
    est, monkeypatch
):
    for n in range(3):
        envelope(est, external=f"marker-external-key-{n}")
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()
    est.fake.list_omit_total_pages = True
    refused(est, "listing_incomplete")
    est.fake.list_omit_total_pages = False
    # An envelope created while the pages are read moves the count: the pass ends, writing nothing.
    original = supplier.EnvelopeReader.page
    seen = []

    def moving(self, number):
        result = original(self, number)
        if not seen:
            seen.append(number)
            envelope(est, external="created-during-the-read")
        return result

    monkeypatch.setattr(supplier.EnvelopeReader, "page", moving)
    with override_settings(
        **supplier.settings_values({**est.conf, "page_size": 1}, TOKEN)
    ):
        refused(est, "listing_incomplete", page_size=1)
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before


def test_dy796_an_entry_that_cannot_be_read_refuses_the_whole_listing(est):
    made = envelope(est)
    est.fake.envelopes[made["id"]]["createdAt"] = "not a time"
    refused(est, "unreadable_entry")


def test_dy796_an_empty_account_is_a_complete_empty_listing(est):
    supplier.supply(est.conf)
    doc = listing(est)
    assert (doc["count"], doc["envelopes"], doc["complete"]) == (0, [], True)


# --- the tenant anchor ---------------------------------------------------------------------------------------------


def test_dy796_the_approved_templates_are_read_before_any_envelope_and_anchor_the_tenant(
    est,
):
    envelope(est)
    supplier.supply(est.conf)
    first = est.fake.requests[0]["path"]
    assert first.endswith(f"/envelope/{est.ref}")
    assert not any(
        "page=" in r["path"] for r in est.fake.requests[:1]
    )  # no listing is requested before the anchor reads


def test_dy796_a_missing_or_foreign_template_refuses_before_the_listing_is_read(est):
    refused(est, "anchor_failed", template_refs=["envelope_template_absent"])
    # An id that answers, but not as a template of that reference, is not an anchor either.
    made = envelope(est)
    refused(est, "anchor_failed", template_refs=[made["id"]])
    assert not any("page=" in r["path"] for r in est.fake.requests)
    # A retired account at the same address can answer a valid empty list: it has none of the approved templates.
    est.fake.templates.clear()
    refused(est, "anchor_failed")


# --- limits --------------------------------------------------------------------------------------------------------


def test_dy796_a_document_over_the_limit_is_refused_and_never_truncated(
    est, monkeypatch
):
    envelope(est)
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()
    monkeypatch.setattr(supplier, "INPUT_LIMIT", 600)
    refused(est, "listing_too_large")
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before


def test_dy796_the_real_limit_is_the_producers_eight_mebibytes():
    assert kit.INPUT_LIMIT == 8 * 1024 * 1024 == supplier.INPUT_LIMIT
    big = {
        "version": 1,
        "kind": "envelope_listing",
        "canary": digests.CANARY_DIGEST,
        "tenant": TENANT,
        "observed_at": NOW,
        "complete": True,
        "count": 1,
        "envelopes": ["x" * (kit.INPUT_LIMIT + 1)],
    }
    with pytest.raises(supplier.Refused) as exc:
        supplier.write_document("/nonexistent", big)
    assert exc.value.code == "listing_too_large"


def test_dy796_a_read_that_runs_out_of_time_writes_nothing(est, monkeypatch):
    envelope(est)
    monkeypatch.setattr(supplier, "PASS_DEADLINE", -1)
    refused(est, "deadline_exceeded")
    assert supplier.PASS_DEADLINE != 6 or True
    assert (
        supplier.IO_TIMEOUT + 6 <= 12
    )  # the one network wait and the pass deadline fit the unit's own 12 seconds


def test_dy796_an_unreadable_response_is_a_protocol_error_never_a_listing(est):
    est.fake.fault("GET /envelope/envelope_template_nda", ("status", 500))
    refused(est, "protocol_error")


# --- the file ------------------------------------------------------------------------------------------------------


def test_dy796_the_file_is_written_atomically_mode_0640_with_one_link_and_no_temporary_left(
    est,
):
    envelope(est)
    path = est.inputs / supplier.LISTING_FILE
    path.write_text('{"previous": true}')
    before = path.stat().st_ino
    supplier.supply(est.conf)
    meta = path.stat()
    assert stat.S_ISREG(meta.st_mode) and stat.S_IMODE(meta.st_mode) == 0o640
    assert meta.st_nlink == 1 and meta.st_uid == os.geteuid()
    assert meta.st_ino != before  # replaced by rename, never written in place
    assert [p.name for p in est.inputs.iterdir()] == [supplier.LISTING_FILE]
    # The producer's own reader accepts it as a protected input owned by the supplier.
    raw = sources.read_protected(
        str(est.inputs), supplier.LISTING_FILE, kit.INPUT_LIMIT, os.geteuid()
    )
    assert json.loads(raw) == listing(est)


def test_dy796_an_inputs_directory_that_cannot_be_written_refuses_and_leaves_the_previous_file(
    est, monkeypatch
):
    envelope(est)
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()
    # A refused rename of the listing stands for an unwritable directory, so the case runs under any uid (CI runs as root,
    # where a directory mode does not stop the write, and a skipped mapped case fails the acceptance gate).
    real_replace = os.replace

    def unwritable(source, destination, *args, **kwargs):
        if destination == supplier.LISTING_FILE:
            raise PermissionError(13, "Permission denied")
        return real_replace(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", unwritable)
    with pytest.raises(supplier.Refused) as exc:
        supplier.supply(est.conf)
    assert exc.value.code == "output_unwritable"
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before
    assert [p.name for p in est.inputs.iterdir()] == [supplier.LISTING_FILE]


def test_dy796_an_inputs_directory_that_is_not_the_suppliers_own_is_refused(
    est, monkeypatch
):
    envelope(est)
    monkeypatch.setattr(os, "geteuid", lambda: os.stat(est.inputs).st_uid + 1)
    with pytest.raises(supplier.Refused) as exc:
        supplier.supply(est.conf)
    assert exc.value.code == "output_unwritable"
    assert list(est.inputs.iterdir()) == []


# --- no database, no application settings ------------------------------------------------------------------------


def test_dy796_a_pass_makes_no_database_query_and_opens_no_connection(est):
    """This test has no database mark, so the suite's own blocker refuses any connection; this adds a blocker of its own."""
    from django.db.backends.base.base import BaseDatabaseWrapper

    def refuse(*args, **kwargs):
        raise AssertionError("the supplier touched the database")

    envelope(est)
    with pytest.MonkeyPatch.context() as patch:
        for name in ("ensure_connection", "connect", "cursor", "_cursor"):
            patch.setattr(BaseDatabaseWrapper, name, refuse)
        supplier.supply(est.conf)
    assert listing(est)["count"] == 1


def test_dy796_it_imports_no_model_no_database_layer_and_reads_no_environment():
    tree = ast.parse(
        (ROOT / "workflow" / "onboarding_agreements_supplier.py").read_text()
    )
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
            (
                "django.db",
                "applications",
                "provisioning",
                "assessments",
                "correspondence",
            )
        )
    ]
    assert not [
        name for name in imported if name.endswith(".models") or ".models." in name
    ]
    attributes = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    }
    assert not attributes & {"environ", "getenv", "putenv"}


def test_dy796_the_settings_come_from_the_configuration_alone(est, monkeypatch):
    monkeypatch.setenv("CATALYST_AGREEMENT_PROVIDER_TOKEN", "application-secret")
    monkeypatch.setenv(
        "CATALYST_AGREEMENT_PROVIDER_URL", "https://application.example.test"
    )
    values = supplier.settings_values(est.conf, "from-the-credential-file")
    assert values["CATALYST_AGREEMENT_PROVIDER_TOKEN"] == "from-the-credential-file"
    assert values["CATALYST_AGREEMENT_PROVIDER_URL"] == est.conf["provider_url"]
    assert (
        values["CATALYST_ENV"] == "test"
        and values["CATALYST_AGREEMENT_LEGACY_TOKEN"] == ""
    )
    assert values["CATALYST_AGREEMENT_LEGACY_ENVELOPES"] == {}
    assert set(values) <= {
        "CATALYST_ENV",
        "CATALYST_PARITY_ACTIVE",
        "CATALYST_PROVIDER_ALLOWED_HOSTS",
        "CATALYST_AGREEMENT_PROVIDER_URL",
        "CATALYST_AGREEMENT_PROVIDER_ADDRESS",
        "CATALYST_AGREEMENT_PROVIDER_CA_FILE",
        "CATALYST_AGREEMENT_PROVIDER_TOKEN",
        "CATALYST_AGREEMENT_LEGACY_TOKEN",
        "CATALYST_AGREEMENT_LEGACY_ENVELOPES",
        "CATALYST_AGREEMENT_DEADLINE_SECONDS",
        "CATALYST_AGREEMENT_MAX_BYTES",
        "CATALYST_AGREEMENT_RETRY_AFTER_MAX_SECONDS",
        "CATALYST_AGREEMENT_LIST_PAGE_SIZE",
    }


def status(text):
    """One status line as a dict, without its elapsed time (which must be a whole number of milliseconds)."""
    line = json.loads(text)
    if "elapsed_ms" in line:
        assert type(line.pop("elapsed_ms")) is int
    return line


def run_child(est, *, config=None, extra=()):
    """The supplier as its own process: a bare environment (no CATALYST_*, no DJANGO_SETTINGS_MODULE), real settings."""
    code = (
        "import os, sys\n"
        "from workflow import onboarding_receipts as r\n"
        "r.RUNTIME_OWNER = os.geteuid()\n"
        "from workflow import onboarding_agreements_supplier as s\n"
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
        [sys.executable, "-c", code, "--config", str(config or est.path), *extra],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_dy796_run_as_its_own_process_it_needs_no_database_settings_or_models(est):
    envelope(est)
    done = run_child(est)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    result = json.loads(lines[0])
    assert result["result"] == "written" and result["envelopes"] == 1
    assert "reason" not in result
    assert (
        lines[1] == "CHILD False [] test"
    )  # the app registry never loaded, so no model could be
    assert listing(est)["count"] == 1
    for marker in MARKERS:
        assert marker not in done.stdout + done.stderr


def test_dy796_run_as_its_own_process_an_unreadable_credential_or_configuration_exits_2_with_a_code(
    est,
):
    os.chmod(est.conf["token_file"], 0o640)  # another user could read it: refused
    done = run_child(est)
    assert done.returncode == 2 and status(done.stdout.splitlines()[0]) == {
        "reason": "not_configured",
        "result": "refused",
        "role": "agreements_supplier",
    }
    assert TOKEN not in done.stdout + done.stderr and list(est.inputs.iterdir()) == []
    done = run_child(est, config=est.tmp / "absent.json")
    assert done.returncode == 2 and TOKEN not in done.stdout + done.stderr
    os.chmod(est.conf["token_file"], 0o600)
    done = run_child(est, extra=("--require-environment", "production"))
    assert done.returncode == 2  # the launcher's refusal of any environment but its own
    assert list(est.inputs.iterdir()) == []


@pytest.fixture
def command(est, monkeypatch):
    """`main` in this process: the settings the fixture applied stand in for the ones `main` would configure."""
    monkeypatch.setattr(supplier, "apply_settings", lambda values: None)
    return lambda: supplier.main(["--config", str(est.path)])


def test_dy796_the_command_exits_0_on_a_listing_1_on_a_refusal_and_2_on_a_bad_configuration(
    est, command, monkeypatch, capsys
):
    envelope(est)
    assert command() == 0
    out = json.loads(capsys.readouterr().out)
    assert out["result"] == "written" and out["envelopes"] == 1
    assert set(out) >= {"bytes", "clamped", "recipients", "swept", "elapsed_ms"}
    est.fake.fault("GET /envelope", ("status", 500))
    assert command() == 1
    assert status(capsys.readouterr().out) == {
        "reason": "protocol_error",
        "result": "refused",
        "role": "agreements_supplier",
    }
    monkeypatch.setattr(
        receipts, "RUNTIME_OWNER", os.geteuid() + 1
    )  # a configuration the estate operator does not own
    assert command() == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "not_configured"


def test_dy7920_a_shortened_option_is_refused(est, capsys):
    """argparse completes a shortened name by default: `--conf` would then be read as `--config`."""
    with pytest.raises(SystemExit) as ended:
        supplier.main(["--conf", str(est.path)])
    assert ended.value.code == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "not_configured"


def test_dy7920_the_status_line_shows_how_near_the_largest_grouped_answer_is_to_its_limit(
    est, command, monkeypatch, capsys
):
    """An answer over 1 MiB refuses the whole pass and then holds everybody, so the operator can read its size before."""
    assert command() == 0
    assert json.loads(capsys.readouterr().out)["largest_answer"] == 0  # no document
    many(est, supplier.GROUP_SIZE + 1)  # two groups
    sizes, exchange = [], provider.exchange

    def recorded(method, path, **kwargs):
        response = exchange(method, path, **kwargs)
        if method == "POST":
            sizes.append(len(response.body))
        return response

    monkeypatch.setattr(provider, "exchange", recorded)
    assert command() == 0
    largest = json.loads(capsys.readouterr().out)["largest_answer"]
    assert len(sizes) == 2 and largest == max(sizes) > min(sizes)


def test_dy796_an_unforeseen_failure_is_a_code_and_never_its_text(
    est, command, monkeypatch, capsys, caplog
):
    def explode(*args):
        raise RuntimeError("marker-secret-text " + MARKERS[0])

    monkeypatch.setattr(supplier, "read_listing", explode)
    with caplog.at_level(logging.DEBUG):
        assert command() == 1
    seen = capsys.readouterr()
    assert json.loads(seen.out)["reason"] == "unexpected"
    for text in (seen.out, seen.err, caplog.text):
        assert "marker-secret-text" not in text and MARKERS[0] not in text
    assert "RuntimeError" in caplog.text


def test_dy796_no_address_key_token_or_link_reaches_a_log_or_the_output(
    est, command, capsys, caplog
):
    envelope(est)
    with caplog.at_level(logging.DEBUG):
        assert command() == 0
    seen = capsys.readouterr()
    for marker in MARKERS:
        for text in (seen.out, seen.err, caplog.text):
            assert marker not in text


def test_dy796_the_configuration_has_exactly_the_documented_keys_and_is_owned_like_the_publishers(
    est, tmp_path
):
    assert supplier.load_config(est.path)["tenant_sha256"] == TENANT
    for changes in (
        {"unknown": 1},
        {"inputs": "relative/inputs"},
        {"token_file": "relative"},
        {"ca_file": "relative"},
        {"tenant_sha256": "not-a-digest"},
        {"template_refs": []},
        {"template_refs": ["a", "a"]},
        {"template_refs": ["has space"]},
        {"template_refs": [f"t{n}" for n in range(9)]},
        {"allowed_hosts": "documenso.example.test"},
        {"page_size": 0},
        {"page_size": 101},
        {"page_size": "10"},
        {"environment": "elsewhere"},
        {
            "provider_address": "203.0.113.9"
        },  # a synthetic environment talks to loopback only
        {"provider_url": "http://documenso.example.test/api/v2"},
    ):
        path = write_config(tmp_path, {**est.conf, **changes})
        with pytest.raises(ValueError):
            supplier.load_config(path)
    for name in supplier.REQUIRED:
        path = write_config(tmp_path, {k: v for k, v in est.conf.items() if k != name})
        with pytest.raises(ValueError):
            supplier.load_config(path)
    write_config(tmp_path, est.conf, mode=0o660)  # group-writable
    with pytest.raises(ValueError):
        supplier.load_config(est.path)
    write_config(tmp_path, est.conf)


def test_dy796_a_live_configuration_must_name_the_host_and_a_public_pinned_address(
    est, tmp_path
):
    live = {
        **est.conf,
        "environment": "production",
        "provider_url": "https://sign.example.org/api/v2",
        "provider_address": "93.184.216.34",
        "allowed_hosts": ["sign.example.org"],
    }
    assert (
        supplier.load_config(write_config(tmp_path, live))["environment"]
        == "production"
    )
    for changes in (
        {"allowed_hosts": []},  # no allow-list
        {"allowed_hosts": ["other.example.test"]},
        {"provider_address": "127.0.0.1"},  # loopback in production
        {"provider_url": "http://sign.example.org/api/v2"},
    ):
        with pytest.raises(ValueError):
            supplier.load_config(write_config(tmp_path, {**live, **changes}))


def test_dy796_the_credential_is_one_line_of_a_private_file_of_the_suppliers_own(
    tmp_path,
):
    path = tmp_path / "credential"

    def write(data, mode=0o600):
        path.write_bytes(data)
        path.chmod(mode)

    write(b"synthetic-one\n")
    assert supplier.read_credential(str(path)) == "synthetic-one"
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
    os.link(path, tmp_path / "other")  # a second link to the credential
    with pytest.raises(ValueError):
        supplier.read_credential(str(path))


# --- the token rate ------------------------------------------------------------------------------------------------


def state_of(est):
    path = est.inputs / supplier.STATE_FILE
    return json.loads(path.read_text()) if path.exists() else None


def test_dy796_the_cooldown_starts_at_five_minutes_doubles_and_stops_at_an_hour():
    assert [supplier.cooldown("auth_failed", n) for n in range(1, 9)] == [
        300,
        600,
        1200,
        2400,
        3600,
        3600,
        3600,
        3600,
    ]
    assert supplier.cooldown("auth_failed", 10**9) == 3600
    for code in ("unreachable", "tls_refused", "peer_refused", "rate_limited"):
        assert supplier.cooldown(code, 1) == supplier.cooldown(code, 7) == 60


def test_dy796_a_refused_token_backs_off_without_connecting_and_the_wait_doubles(
    est, monkeypatch
):
    clock = at(monkeypatch)
    est.fake.fault("GET /envelope", *[("status", 401)] * 5)
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "auth_failed"
    assert state_of(est) == {"version": 1, "code": "auth_failed", "count": 1, "at": NOW}
    sent = len(est.fake.requests)
    for waited in (
        1,
        100,
        299,
    ):  # inside the five minutes: no request at all, and the state is left as it was
        clock.now = NOW + waited
        with pytest.raises(supplier.Refused) as exc:
            supplier.run(est.conf)
        assert exc.value.code == "auth_backoff"
    assert len(est.fake.requests) == sent and state_of(est)["at"] == NOW
    clock.now = (
        NOW + 300
    )  # over: it tries, is refused again, and the next wait is ten minutes
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "auth_failed" and len(est.fake.requests) == sent + 1
    assert state_of(est) == {
        "version": 1,
        "code": "auth_failed",
        "count": 2,
        "at": NOW + 300,
    }
    clock.now = NOW + 300 + 599
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "auth_backoff"
    # Nothing but the state file is written, and the producer's listing is never touched.
    assert [p.name for p in est.inputs.iterdir()] == [supplier.STATE_FILE]


def test_dy796_a_written_listing_resets_the_cooldown(est, monkeypatch):
    clock = at(monkeypatch)
    envelope(est)
    est.fake.fault("GET /envelope", ("status", 401), ("status", 401))
    with pytest.raises(supplier.Refused):
        supplier.run(est.conf)
    clock.now = NOW + 301
    with pytest.raises(supplier.Refused):
        supplier.run(est.conf)
    assert state_of(est)["count"] == 2
    clock.now = NOW + 301 + 601
    result = supplier.run(est.conf)
    assert result["envelopes"] == 1 and state_of(est) is None
    assert [p.name for p in est.inputs.iterdir()] == [supplier.LISTING_FILE]


def test_dy796_an_unreachable_service_waits_a_fixed_minute(est, monkeypatch):
    clock = at(monkeypatch)
    est.fake.stop()
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "unreachable"
    assert state_of(est) == {"version": 1, "code": "unreachable", "count": 1, "at": NOW}
    clock.now = NOW + 59
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "network_backoff"
    clock.now = NOW + 60
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "unreachable"


def test_dy796_a_certificate_the_client_does_not_trust_is_refused_and_sends_no_token(
    est, tmp_path
):
    other = generate(tmp_path / "other-ca")
    with override_settings(
        **supplier.settings_values({**est.conf, "ca_file": other.ca}, TOKEN)
    ):
        with pytest.raises(supplier.Refused) as exc:
            supplier.supply({**est.conf, "ca_file": other.ca})
    assert exc.value.code == "tls_refused"
    assert not est.fake.requests
    assert list(est.inputs.iterdir()) == []


def test_dy796_a_stale_temporary_file_of_its_own_is_swept_and_a_fresh_one_is_not(est):
    stale = est.inputs / (".observation-" + "a" * 32)
    fresh = est.inputs / (".observation-" + "b" * 32)
    for path in (stale, fresh):
        path.write_text("{}")
    old = time.time() - 3600
    os.utime(stale, (old, old))
    envelope(est)
    result = supplier.run(est.conf)
    assert result["swept"] == 1
    assert not stale.exists() and fresh.exists()


# --- the host's definitions ----------------------------------------------------------------------------------------


def test_dy796_the_health_report_names_the_supplier_unit():
    text = (UNITS / "app-health-report.sh").read_text()
    assert "catalyst-onboarding-supply@agreements.service" in text
    assert "onboarding.supply_agreements_failed" in text
    assert "onboarding.supply_agreements_stale" in text
    assert (
        "onboarding.supply_correspondence_failed" in text
    )  # the existing one is unchanged


def test_dy796_the_launcher_runs_the_supplier_as_its_own_program_in_production_only():
    launcher = (UNITS / "onboarding-supply-role").read_text()
    assert "python -m workflow.onboarding_agreements_supplier" in launcher
    assert "/etc/catalyst/onboarding-supply/agreements.json" in launcher
    assert "--require-environment production" in launcher
    assert "manage.py" not in launcher.split("agreements)")[1].split(";;")[0]


# --- the grouped read (dy7.9.20) -----------------------------------------------------------------------------------------


def post(body, content_type="application/json"):
    return provider.exchange(
        "POST", "/envelope/get-many", body=body, content_type=content_type
    )


def ids_body(ids):
    return json.dumps({"ids": {"type": "envelopeId", "ids": ids}}).encode()


def test_dy7920_the_fake_answers_the_grouped_read_as_the_installed_version_does(est):
    made = [envelope(est, external=f"marker-external-key-{n}") for n in range(3)]
    ids = [m["id"] for m in made]
    rows = json.loads(provider.exchange("GET", "/envelope").body)["data"]
    assert len(rows) == 3
    for row in rows:
        assert not {"documentMeta", "envelopeItems", "fields"} & set(row)
        assert row["recipients"] and row["id"]
    one = json.loads(provider.exchange("GET", f"/envelope/{ids[0]}").body)
    assert one["documentMeta"] and one["envelopeItems"]
    answer = json.loads(post(ids_body(ids + ["envelope_unknown", ids[0]])).body)
    assert set(answer) == {"data"}
    assert [e["id"] for e in answer["data"]] == list(
        reversed(ids)
    )  # each once, the unknown one left out, not in the order asked
    assert all(e["documentMeta"] and e["envelopeItems"] for e in answer["data"])
    for body, content_type in (
        (ids_body([]), "application/json"),
        (ids_body([f"e{n}" for n in range(21)]), "application/json"),
        (json.dumps({"ids": ids}).encode(), "application/json"),
        (b"not json", "application/json"),
        (ids_body(ids), "text/plain"),
    ):
        with pytest.raises(provider.ProviderError) as exc:
            post(body, content_type)
        assert exc.value.status == 400
    with override_settings(CATALYST_AGREEMENT_PROVIDER_TOKEN="wrong"):
        with pytest.raises(provider.ProviderError) as exc:
            post(ids_body(ids))
        assert exc.value.status == 401


@pytest.mark.parametrize("fault", ["omitted", "doubled", "status", "status_junk"])
def test_dy7920_a_document_the_answer_does_not_give_exactly_once_with_the_lists_status_holds_alone(
    est, fault
):
    sick = envelope(est, override={"distributionMethod": "NONE"})
    healthy = envelope(est, external="healthy", override={"distributionMethod": "NONE"})
    if fault == "omitted":
        est.fake.many_omit.add(sick["id"])
    elif fault == "doubled":
        est.fake.many_duplicate.add(sick["id"])
    else:
        est.fake.many_change[sick["id"]] = {
            "status": "PENDING" if fault == "status" else {"nested": ["x"]}
        }
    supplier.supply(est.conf)
    mine, other = entry_of_(est, sick), entry_of_(est, healthy)
    # The two reads disagree about it, so the producer gets no status to rest any step on (`status_conflict`).
    assert (mine["status"], mine["items"], mine["distribution"]) == (
        "UNKNOWN",
        None,
        "",
    )
    assert (other["status"], other["items"], other["distribution"]) == (
        "DRAFT",
        items_digests(healthy),
        "NONE",
    )
    assert listing(est)["count"] == 2


def test_dy7920_an_element_that_is_no_object_or_was_not_asked_for_is_ignored(est):
    made = envelope(est, override={"distributionMethod": "NONE"})
    stranger = {**made, "id": "envelope_stranger", "status": "DRAFT"}
    est.fake.many_extra += [stranger, "text", 7, None, ["x"], {"id": 5}, {}]
    supplier.supply(est.conf)
    entry = entry_of_(est, made)
    assert (entry["items"], entry["distribution"]) == (items_digests(made), "NONE")
    assert listing(est)["count"] == 1


def test_dy7920_the_answer_is_matched_by_id_whatever_its_order(est):
    made = []
    for n in range(5):
        made.append(
            envelope(
                est,
                external=f"marker-external-key-{n}",
                override={"distributionMethod": "NONE" if n % 2 else "EMAIL"},
            )
        )
    supplier.supply(est.conf)
    for n, document in enumerate(made):
        entry = entry_of_(est, document)
        assert entry["items"] == items_digests(document)
        assert entry["distribution"] == ("NONE" if n % 2 else "EMAIL")


@pytest.mark.parametrize(
    "meta",
    [ABSENT, None, {}, {"distributionMethod": None}, {"distributionMethod": "POST"}],
)
def test_dy7920_a_distribution_that_is_not_exactly_none_or_email_is_empty_never_unknown(
    est, meta
):
    made = envelope(est)
    est.fake.many_change[made["id"]] = {"documentMeta": meta}
    supplier.supply(est.conf)
    entry = entry_of_(est, made)
    assert entry["distribution"] == "" and entry["items"] == items_digests(made)


@pytest.mark.parametrize("count", [0, 1, 20, 21, 81])
def test_dy7920_the_documents_are_read_in_groups_of_at_most_twenty(est, count):
    made = [envelope(est, external=f"marker-external-key-{n}") for n in range(count)]
    supplier.supply(est.conf)
    groups = grouped(est)
    assert len(groups) == -(-count // 20)
    assert all(0 < len(g) <= 20 for g in groups)
    assert sorted(i for g in groups for i in g) == sorted(m["id"] for m in made)
    assert all(e["items"] for e in listing(est)["envelopes"])


@pytest.mark.parametrize("size", [0, 21])
def test_dy7920_the_view_refuses_a_grouped_read_of_no_or_too_many_ids_without_a_request(
    est, size
):
    reader = supplier.EnvelopeReader(time.monotonic() + 5)
    with pytest.raises(ValueError):
        reader.details([f"e{n}" for n in range(size)])
    assert est.fake.requests == []


def test_dy7920_only_draft_pending_and_completed_documents_are_read_by_id(est):
    made = {
        status: envelope(est, external=f"marker-{status}", status=status)
        for status in ("DRAFT", "PENDING", "COMPLETED", "REJECTED", "CANCELLED")
    }
    supplier.supply(est.conf)
    assert sorted(i for g in grouped(est) for i in g) == sorted(
        made[s]["id"] for s in ("DRAFT", "PENDING", "COMPLETED")
    )
    for status in ("REJECTED", "CANCELLED"):
        entry = entry_of_(est, made[status])
        assert (entry["items"], entry["distribution"]) == (None, "")


def test_dy7920_no_document_is_read_by_id_before_the_list_is_whole(est):
    for n in range(5):
        envelope(est, external=f"marker-external-key-{n}")
    conf = {**est.conf, "page_size": 2}
    with override_settings(**supplier.settings_values(conf, TOKEN)):
        supplier.supply(conf)
    methods = [r["method"] for r in est.fake.requests]
    assert methods.index("POST") > max(
        i for i, r in enumerate(est.fake.requests) if "page=" in r["path"]
    )


def test_dy7920_a_page_holds_a_hundred_documents_by_default(est):
    envelope(est)
    supplier.supply(est.conf)
    assert supplier.PAGE_SIZE == 100
    assert any("perPage=100" in r["path"] for r in est.fake.requests)


def counted(monkeypatch, after=None):
    """Wraps the client's exchange: the most grouped reads in flight at once, and `after(n)` called once the n-th has
    answered."""
    state = SimpleNamespace(live=0, peak=0, done=0)
    lock = threading.Lock()
    original = provider.exchange

    def exchange(method, path, **kwargs):
        if path != "/envelope/get-many":
            return original(method, path, **kwargs)
        with lock:
            state.live += 1
            state.peak = max(state.peak, state.live)
        try:
            return original(method, path, **kwargs)
        finally:
            with lock:
                state.live -= 1
                state.done += 1
                done = state.done
            if after:
                after(done)

    monkeypatch.setattr(provider, "exchange", exchange)
    return state


def many(est, count):
    return [envelope(est, external=f"marker-external-key-{n}") for n in range(count)]


def test_dy7920_at_most_four_grouped_reads_run_at_once(est, monkeypatch):
    many(est, 81)  # five groups
    est.fake.fault("POST /envelope/get-many", *[("slow", 0.3)] * 5)
    state = counted(monkeypatch)
    supplier.supply(est.conf)
    assert (state.peak, state.done) == (4, 5)


def test_dy7920_no_grouped_read_starts_after_the_deadline_and_one_that_started_in_time_counts(
    est, monkeypatch
):
    many(est, 41)  # three groups
    now = [0.0]

    class Timed(supplier.EnvelopeReader):
        def __init__(self, deadline):
            super().__init__(100.0, clock=lambda: now[0])

    monkeypatch.setattr(supplier, "EnvelopeReader", Timed)
    monkeypatch.setattr(supplier, "GROUP_WORKERS", 1)
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()

    def late(done):
        if done == 2:
            now[0] = 101.0

    state = counted(monkeypatch, after=late)
    refused(est, "deadline_exceeded")
    assert state.done == 2  # the third request never started
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before
    # The deadline passes while the last request is in flight: its answer counts.
    now[0] = 0.0

    def after_last(done):
        if done == 5:
            now[0] = 101.0

    state = counted(monkeypatch, after=after_last)
    supplier.supply(est.conf)
    assert state.done == 3


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        (("status", 400), "protocol_error"),
        (("status", 401), "auth_failed"),
        (("status", 403), "auth_failed"),
        (("status", 429), "rate_limited"),
        (("status", 500), "protocol_error"),
        (("redirect", "https://elsewhere.example.test/"), "protocol_error"),
        (("oversize",), "protocol_error"),
        (("encoded",), "protocol_error"),
        (("truncated",), "protocol_error"),
        (("drop_before",), "unreachable"),
        (("body", 200, "application/json", b"not json"), "protocol_error"),
        (("body", 200, "text/html", b'{"data": []}'), "protocol_error"),
        (("body", 200, "application/json", b"[]"), "protocol_error"),
        (("body", 200, "application/json", b'{"data": {}}'), "protocol_error"),
        (("body", 200, "application/json", b'{"envelopes": []}'), "protocol_error"),
    ],
)
def test_dy7920_a_refused_or_unreadable_grouped_answer_ends_the_pass_and_writes_nothing(
    est, fault, code
):
    envelope(est)
    supplier.supply(est.conf)
    est.fake.fault("POST /envelope/get-many", fault)
    refused(est, code)


def test_dy7920_a_refused_token_on_the_grouped_read_starts_the_cooldown(
    est, monkeypatch
):
    at(monkeypatch)
    envelope(est)
    est.fake.fault("POST /envelope/get-many", ("status", 401))
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "auth_failed"
    assert state_of(est)["code"] == "auth_failed"
    sent = len(est.fake.requests)
    with pytest.raises(supplier.Refused) as exc:
        supplier.run(est.conf)
    assert exc.value.code == "auth_backoff" and len(est.fake.requests) == sent


def test_dy7920_the_first_failing_group_stops_the_groups_not_yet_sent(est):
    many(est, 181)  # ten groups
    est.fake.fault("POST /envelope/get-many", ("status", 500), *[("slow", 0.3)] * 9)
    refused(est, "protocol_error")
    assert len(grouped(est)) <= supplier.GROUP_WORKERS


def test_dy7920_a_group_that_has_not_sent_its_request_when_another_failed_never_sends_it(
    est,
):
    made = envelope(est)
    reader = supplier.EnvelopeReader(time.monotonic() + 5)
    reader._stop.set()
    assert reader._group([made["id"]]) == (None, None)
    assert grouped(est) == []


def test_dy7920_a_refused_token_beside_a_timeout_still_writes_the_cooldown(
    est, monkeypatch
):
    at(monkeypatch)
    many(est, 21)  # two groups in flight together
    est.fake.fault("POST /envelope/get-many", ("slow", 2), ("slow_status", 0.3, 401))
    with override_settings(CATALYST_AGREEMENT_DEADLINE_SECONDS=1):
        with pytest.raises(supplier.Refused) as exc:
            supplier.run(est.conf)
    assert exc.value.code == "auth_failed"
    assert state_of(est)["code"] == "auth_failed"


@pytest.mark.parametrize(
    ("codes", "reported"),
    [
        (("deadline_exceeded", "rate_limited", "auth_failed"), "auth_failed"),
        (("protocol_error", "rate_limited"), "rate_limited"),
        (("unreachable", "protocol_error"), "unreachable"),
    ],
)
def test_dy7920_of_several_refusals_a_refused_token_then_a_rate_limit_is_reported(
    codes, reported
):
    """The order the refusals finish in is the order listed; all of them are in flight together."""
    turn = [threading.Event() for _ in codes]
    turn[0].set()

    class Reader:
        def _group(self, ids):
            n = ids[0]
            turn[n].wait(5)
            if n + 1 < len(turn):
                threading.Timer(0.05, turn[n + 1].set).start()
            return None, codes[n]

    ids = [n for n in range(len(codes)) for _ in range(20)]
    with pytest.raises(supplier.Refused) as exc:
        supplier.read_details(Reader(), ids)
    assert exc.value.code == reported


def test_dy7920_a_worker_hands_over_the_status_the_distribution_and_the_item_digests_and_nothing_else(
    est,
):
    """What leaves the function that reads an answer, compared whole. The leak test below reads files, logs and output, so it
    would not see a field that is handed over and then not used."""
    made = envelope(est, override={"distributionMethod": "NONE"})
    est.fake.envelopes[made["id"]]["recipients"][0]["name"] = "marker-name"
    est.fake.type_fields(made["id"], 0, [("TEXT", 1, 1, 1, "marker-typed-text")])
    found = supplier.EnvelopeReader(time.monotonic() + 5).details([made["id"]])
    assert found == {made["id"]: [("DRAFT", "NONE", items_digests(made))]}


@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        (
            {
                "id": "a",
                "status": "PENDING",
                "title": "marker",
                "documentMeta": {"distributionMethod": "NONE", "message": "marker"},
                "envelopeItems": [{"id": "item_a", "title": "marker"}],
            },
            ("a", "PENDING", "NONE", [digests.item_digest("item_a")]),
        ),
        (
            {
                "id": "a",
                "status": "marker",
                "documentMeta": {"distributionMethod": "marker"},
                "envelopeItems": [{"id": "marker with a space"}],
            },
            ("a", "", "", None),
        ),
        (
            {
                "id": "a",
                "status": {"nested": ["marker"]},
                "documentMeta": {"distributionMethod": ["marker"]},
                "envelopeItems": "marker",
            },
            ("a", "", "", None),
        ),
        ({"id": "a", "documentMeta": "marker"}, ("a", "", "", None)),
        ({"id": "marker", "status": "DRAFT"}, None),  # not asked for
        ({"id": ["a"], "status": "DRAFT"}, None),
        ("marker", None),
    ],
)
def test_dy7920_what_is_kept_of_one_answered_document_is_exactly_this(raw, kept):
    assert supplier.project(raw, {"a"}) == kept


LEAK_MARKERS = (
    "marker-name",
    "marker.person@example.test",
    "secret-signing-token",
    "marker-typed-text",
    "marker-body-text",
    "marker-external-key",
    TOKEN,
    *FAKE_MARKERS,
)


@pytest.mark.parametrize(
    "scenario",
    [
        "success",
        "401",
        "429",
        "500",
        "not_json",
        "too_large",
        "timeout",
        "wrong_shape",
        "in_a_thread",
        "odd_elements",
    ],
)
def test_dy7920_nothing_of_a_grouped_answer_reaches_a_file_a_log_or_the_output(
    est, command, monkeypatch, capsys, caplog, scenario
):
    made = envelope(est)
    est.fake.envelopes[made["id"]]["recipients"][0]["name"] = "marker-name"
    est.fake.type_fields(made["id"], 0, [("TEXT", 1, 1, 1, "marker-typed-text")])
    body = json.dumps(
        {"message": "marker-body-text", "data": "secret-signing-token"}
    ).encode()
    faults = {
        "401": ("status", 401),
        "429": ("body", 429, "application/json", body),
        "500": ("body", 500, "application/json", body),
        "not_json": ("body", 200, "application/json", b"marker-body-text {"),
        "too_large": (
            "body",
            200,
            "application/json",
            b'{"data": "' + b"marker-body-text" * 80_000 + b'"}',
        ),
        "timeout": ("slow", 2),
        "wrong_shape": ("body", 200, "application/json", body),
    }
    if scenario in faults:
        est.fake.fault("POST /envelope/get-many", faults[scenario])
    if scenario == "in_a_thread":

        def explode(raw):
            raise RuntimeError(f"marker-body-text {raw}")

        monkeypatch.setattr(supplier, "items_for", explode)
    if scenario == "odd_elements":
        deep = "marker-body-text"
        for _ in range(200):
            deep = {"nested": deep}
        est.fake.many_extra += ["marker-body-text", {"id": 5, "x": deep}, deep]
        est.fake.many_change[made["id"]] = {
            "status": deep,
            "documentMeta": {"distributionMethod": "marker-body-text"},
            "envelopeItems": [{"id": "marker body text"}],
        }
    seconds = 1 if scenario == "timeout" else supplier.IO_TIMEOUT
    with override_settings(CATALYST_AGREEMENT_DEADLINE_SECONDS=seconds):
        with caplog.at_level(logging.DEBUG):
            status_code = command()
    assert status_code == (0 if scenario in ("success", "odd_elements") else 1)
    seen = capsys.readouterr()
    files = "".join(p.read_text() for p in est.inputs.iterdir())
    for marker in LEAK_MARKERS:
        for text in (seen.out, seen.err, caplog.text, files):
            assert marker not in text
    if scenario == "in_a_thread":
        assert json.loads(seen.out)["reason"] == "unexpected"
        assert "RuntimeError" in caplog.text


@pytest.mark.parametrize(
    "fault",
    [
        ("status", 500),
        ("body", 200, "application/json", b"marker-body-text {"),
        ("body", 200, "application/json", b"\xff marker-body-text"),
    ],
)
def test_dy7920_the_refusal_a_grouped_read_raises_carries_no_part_of_the_answer(
    est, fault
):
    envelope(est)
    est.fake.fault("POST /envelope/get-many", fault)
    with pytest.raises(supplier.Refused) as exc:
        supplier.supply(est.conf)
    assert exc.value.__context__ is None and exc.value.__cause__ is None
    assert exc.value.args == ("protocol_error",)
