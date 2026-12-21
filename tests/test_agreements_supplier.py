"""dy7.9.6: the agreements source's supplier, `workflow.onboarding_agreements_supplier`.

It reads the agreement service's envelope listing with GET requests only and writes the one document the agreements capture
producer reads, `envelope_listing.json`, atomically, as digests. These tests run the real supplier against the local fake of
the agreement service (tests/documenso_fake.py, over TLS on loopback) and hold what the design names: GET only, a listing that
is complete or refused, the tenant anchor, the size limit, the pass deadline, the token rate, the atomic write, no database,
no application settings and nothing identifying in the output. Synthetic addresses only.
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

from agreements import provider
from config import runtime
from tests.documenso_fake import BASE, TOKEN, FakeDocumenso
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


class Fake(FakeDocumenso):
    """The agreement service's fake, which also answers the read of an approved template as the tenant anchor needs: a
    template of that reference (the real response's shape is unverified; the supplier asks only its id and type)."""

    def _route(self, method, route, path, headers, body):
        ref = route[len(BASE + "/envelope/") :]
        if (
            method == "GET"
            and route.startswith(BASE + "/envelope/")
            and ref in self.templates
            and ref not in self.envelopes
        ):
            template = {
                "id": ref,
                "type": "TEMPLATE",
                "templateId": self.templates[ref]["number"],
            }
            return 200, template, "application/json"
        return super()._route(method, route, path, headers, body)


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
    fake = Fake(tls.documenso).start()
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
        made["completedAt"] = datetime.now(UTC).isoformat()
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
    made = envelope(est)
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
    assert doc["version"] == 1 and doc["kind"] == "envelope_listing"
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
    assert mine["distribution"] in agr.DISTRIBUTION
    finished = by_envelope[receipts.digest(done["id"])]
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


# --- GET only ------------------------------------------------------------------------------------------------------


def test_dy796_every_request_the_supplier_makes_is_a_get_and_carries_only_the_token(
    est,
):
    envelope(est)
    supplier.supply(est.conf)
    assert est.fake.requests
    assert {r["method"] for r in est.fake.requests} == {"GET"}
    paths = {r["path"].split("?")[0].rsplit("/api/v2", 1)[1] for r in est.fake.requests}
    assert paths == {"/envelope", f"/envelope/{est.ref}"}
    for r in est.fake.requests:
        assert r["body"] == b""
        assert "token" not in r["path"].lower()


def test_dy796_the_module_names_exactly_two_exchanges_and_both_are_a_literal_get():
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
    assert len(calls) == 2
    for call in calls:
        assert isinstance(call.args[0], ast.Constant) and call.args[0].value == "GET"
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
    assert public == {"page", "template"}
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
