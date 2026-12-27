"""dy7.9.21: the identity source's supplier of the mail-host listing, and its host definitions.

The real supplier runs against a local fake of the mail host over TLS on loopback (the answers' shape: `username`, `email`,
`alias` without `@`, `destinations`). The chain into the real identity producer and the cycle run are in
tests/test_identity_capture.py, which has the producer's fixtures. Synthetic addresses only.
"""

import http.client
import json
import logging
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from config import runtime
from tests.support import ROOT
from tests.tls_certs import generate
from workflow import onboarding_custody_supplier as custody
from workflow import onboarding_digests as digests
from workflow import onboarding_mailhost_supplier as supplier
from workflow import onboarding_receipts as receipts

DOMAIN = "example.test"
KEY = "synthetic-mail-host-key-marker"
BOXES = f"/domains/{DOMAIN}/email-accounts"
FORWARDS = f"/domains/{DOMAIN}/forwarders"
UNITS = ROOT / "deploy" / "production"
DROP_IN = UNITS / "catalyst-onboarding-supply@identity.service.d" / "supply-role.conf"


def box(name, address=None, **extra):
    return {
        "username": name,
        "email": address or f"{name}@{DOMAIN}",
        "quota": 1,
        "suspended": False,
        **extra,
    }


def forward(alias, address=None):
    return {
        "alias": alias,
        "email": address or f"{alias}@{DOMAIN}",
        "destinations": ["elsewhere@example.test"],
    }


@pytest.fixture(scope="module")
def material(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("mailhost-tls"))


class FakeHost:
    def __init__(self, pair):
        self.boxes = [box("service"), box("second", suspended=True), box("third")]
        self.forwards = [forward("hello"), forward("team")]
        self.requests = []
        self.override = {}  # path -> (status, headers, bytes) or a callable(handler)
        self.closed = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self):
                fake.requests.append((self.command, self.path, dict(self.headers)))
                made = fake.override.get(self.path)
                if callable(made):
                    return made(self)
                if made is None:
                    rows = fake.boxes if self.path == BOXES else fake.forwards
                    made = (
                        200,
                        {},
                        json.dumps({"success": True, "data": rows}).encode(),
                    )
                status, headers, body = made
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            # Every verb is recorded, so a request that would change something is seen, not only refused.
            do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = answer

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass  # a client that gave up

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(pair.cert, pair.key)
        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.closed.set()
        self.server.shutdown()
        self.server.server_close()


def connector(ca, seen=None):
    def connect(host, port, timeout, context):
        if seen is not None:
            seen.append((context.verify_mode, context.check_hostname, timeout))
        return http.client.HTTPSConnection(
            host, port, timeout=timeout, context=ssl.create_default_context(cafile=ca)
        )

    return connect


@pytest.fixture
def est(tmp_path, monkeypatch, material):
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    fake = FakeHost(material.good)
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o750)
    etc = tmp_path / "etc"
    etc.mkdir(mode=0o750)
    key_file = etc / "key"
    key_file.write_text(KEY + "\n")
    key_file.chmod(0o400)
    conf = {
        "environment": "test",
        "api_url": f"https://127.0.0.1:{fake.server.server_port}",
        "server": "server.example.test",
        "account": "synthetic-account",
        "key_file": str(key_file),
        "domain": DOMAIN,
        "inputs": str(inputs),
        "known_mailboxes": ["service"],
        "min_mailboxes": 2,
        "min_forwarders": 1,
    }
    path = etc / "identity.json"

    def write(value, mode=0o640):
        path.write_text(json.dumps(value))
        path.chmod(mode)

    write(conf)
    yield SimpleNamespace(
        fake=fake,
        conf=conf,
        inputs=inputs,
        key_file=key_file,
        path=path,
        write=write,
        connect=connector(material.ca),
        ca=material.ca,
    )
    fake.close()


def proof(est):
    return json.loads((est.inputs / supplier.PROOF_FILE).read_bytes())


def go(est, **changes):
    return supplier.run({**est.conf, **changes}, KEY, est.connect)


def refused(est, code, **changes):
    """The pass ends with `code` and an earlier file is left exactly as it was."""
    earlier = est.inputs / supplier.PROOF_FILE
    earlier.write_text('{"previous": true}')
    with pytest.raises(supplier.Refused) as exc:
        go(est, **changes)
    assert exc.value.code == code
    assert earlier.read_text() == '{"previous": true}'


def forget_cooldown(est):
    (est.inputs / supplier.STATE_FILE).unlink(missing_ok=True)


def test_dy7921_a_whole_listing_is_written_as_digests_of_both_address_forms(est):
    est.fake.boxes[0]["email"] = "Other.Form@example.test"
    seen = []
    before = int(time.time())
    counts = supplier.run(est.conf, KEY, connector(est.ca, seen))
    assert (counts["mailboxes"], counts["forwarders"]) == (3, 2)
    document = proof(est)
    assert document["kind"] == "provider_proof" and document["complete"] is True
    assert document["canary"] == digests.CANARY_DIGEST
    assert before <= document["observed_at"] <= int(time.time())
    for address in (f"service@{DOMAIN}", "other.form@example.test"):
        assert digests.address_digest(address) in document["mailboxes"]
    assert digests.address_digest(f"second@{DOMAIN}") in document["mailboxes"]
    for name in ("mailboxes", "forwarders"):
        assert document[name] == sorted(set(document[name]))
        assert document["counts"][name] == len(document[name])
    assert "@" not in (est.inputs / supplier.PROOF_FILE).read_text()
    assert (est.inputs / supplier.PROOF_FILE).stat().st_mode & 0o777 == 0o640
    assert seen == [(ssl.CERT_REQUIRED, True, supplier.IO_TIMEOUT)] * 2
    # Exactly the two reads, with the three credential headers.
    assert [(m, p) for m, p, _ in est.fake.requests] == [
        ("GET", BOXES),
        ("GET", FORWARDS),
    ]
    for _, _, headers in est.fake.requests:
        assert headers["X-API-Key"] == KEY
        assert headers["X-Server"] == "server.example.test"
        assert headers["X-Username"] == "synthetic-account"


def test_dy7921_the_listing_is_dated_before_its_first_request(est, monkeypatch):
    clock = [1_800_000_000]
    monkeypatch.setattr(
        supplier,
        "time",
        SimpleNamespace(time=lambda: clock[0], monotonic=time.monotonic),
    )

    def later(rows):
        def made(handler):
            clock[0] += 100
            body = json.dumps({"success": True, "data": rows}).encode()
            handler.send_response(200)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        return made

    est.fake.override = {
        BOXES: later(est.fake.boxes),
        FORWARDS: later(est.fake.forwards),
    }
    go(est)
    assert (proof(est)["observed_at"], clock[0]) == (1_800_000_000, 1_800_000_200)


def test_dy7921_a_proxy_of_the_environment_is_not_used(est, monkeypatch):
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    # Through the command, so with the connection the program makes by itself.
    monkeypatch.setattr(
        supplier.ssl,
        "create_default_context",
        trusting(est.ca, ssl.create_default_context),
    )
    assert supplier.main(["--config", str(est.path)]) == 0
    assert proof(est)["counts"]["mailboxes"] >= 3


def test_dy7921_one_ordinary_deletion_and_an_extra_key_pass(est):
    est.fake.boxes[1]["a_new_key"] = {"anything": 1}
    go(est)
    del est.fake.boxes[2]
    assert go(est)["mailboxes"] == 2


def answer(data, success=True):
    return (200, {}, json.dumps({"success": success, "data": data}).encode())


def without(entry, key):
    return {k: v for k, v in entry.items() if k != key}


ANSWERS = {
    "unauthorized": (BOXES, (401, {}, b"{}"), "auth_failed"),
    "forbidden": (FORWARDS, (403, {}, b"{}"), "auth_failed"),
    "rate": (BOXES, (429, {}, b"{}"), "rate_limited"),
    "server_error": (BOXES, (500, {}, b"{}"), "protocol_error"),
    "not_json": (BOXES, (200, {}, b"<html>"), "protocol_error"),
    "repeated_field": (
        BOXES,
        (200, {}, b'{"success":true,"data":[],"data":[]}'),
        "protocol_error",
    ),
    "not_success": (BOXES, answer([], success="true"), "protocol_error"),
    "a_further_page": (
        BOXES,
        (200, {}, json.dumps({"success": True, "data": [], "next": 2}).encode()),
        "protocol_error",
    ),
    "data_not_a_list": (FORWARDS, answer({}), "protocol_error"),
    "entry_not_an_object": (BOXES, answer(["service"]), "unreadable_entry"),
    "no_username": (
        BOXES,
        answer([without(box("service"), "username")]),
        "unreadable_entry",
    ),
    "no_email": (BOXES, answer([without(box("service"), "email")]), "unreadable_entry"),
    "username_type": (BOXES, answer([box("service", username=7)]), "unreadable_entry"),
    "username_with_at": (
        BOXES,
        answer([box("a@b", "a@example.test")]),
        "unreadable_entry",
    ),
    "email_without_key": (
        BOXES,
        answer([box("service", "service")]),
        "unreadable_entry",
    ),
    "no_alias": (
        FORWARDS,
        answer([without(forward("hello"), "alias")]),
        "unreadable_entry",
    ),
    "no_destinations": (
        FORWARDS,
        answer([without(forward("hello"), "destinations")]),
        "unreadable_entry",
    ),
    "destinations_type": (
        FORWARDS,
        answer([{**forward("hello"), "destinations": "x"}]),
        "unreadable_entry",
    ),
    "destination_type": (
        FORWARDS,
        answer([{**forward("hello"), "destinations": [1]}]),
        "unreadable_entry",
    ),
    "repeated_username": (
        BOXES,
        answer([box("service"), box("Service")]),
        "listing_incomplete",
    ),
    "repeated_alias": (
        FORWARDS,
        answer([forward("hello"), forward("hello")]),
        "listing_incomplete",
    ),
    "too_few_mailboxes": (BOXES, answer([box("service")]), "below_floor"),
    "too_few_forwarders": (FORWARDS, answer([]), "below_floor"),
    "known_absent": (
        BOXES,
        answer([box("second"), box("third")]),
        "known_mailbox_missing",
    ),
    "oversize": (
        BOXES,
        (200, {}, b" " * (supplier.RESPONSE_LIMIT + 1)),
        "listing_too_large",
    ),
}


@pytest.mark.parametrize("name", sorted(ANSWERS))
def test_dy7921_a_failed_or_partial_read_writes_nothing_and_asks_at_most_twice(
    est, name
):
    path, made, code = ANSWERS[name]
    est.fake.override[path] = made
    refused(est, code)
    assert [m for m, _, _ in est.fake.requests] == ["GET"] * len(est.fake.requests)
    asked = [p for _, p, _ in est.fake.requests]
    assert asked == [BOXES, FORWARDS][: len(asked)] and asked


def test_dy7921_a_redirect_is_refused_and_not_followed(est):
    est.fake.override[BOXES] = (302, {"Location": "/domains/elsewhere"}, b"")
    refused(est, "protocol_error")
    assert [p for _, p, _ in est.fake.requests] == [BOXES]


def test_dy7921_an_answer_shorter_than_it_announced_is_refused(est):
    def short(handler):
        handler.send_response(200)
        handler.send_header("Content-Length", "500")
        handler.end_headers()
        handler.wfile.write(json.dumps({"success": True, "data": []}).encode())
        handler.close_connection = True

    est.fake.override[BOXES] = short
    refused(est, "protocol_error")


def test_dy7921_no_listener_and_an_untrusted_certificate_are_unreachable(est, tmp_path):
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
    refused(est, "unreachable", api_url=f"https://127.0.0.1:{port}")
    forget_cooldown(est)
    other = generate(tmp_path / "other-ca")
    est.connect = connector(other.ca)
    refused(est, "unreachable")
    assert est.fake.requests == []


def test_dy7921_a_directory_it_may_not_write_and_an_oversize_document_write_nothing(
    est, monkeypatch
):
    monkeypatch.setattr(supplier, "INPUT_LIMIT", 10)
    refused(est, "listing_too_large")
    monkeypatch.undo()
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    est.inputs.chmod(0o755)
    refused(est, "output_unwritable")


@pytest.mark.parametrize("part", ["headers", "body"])
def test_dy7921_an_answer_in_slow_drops_is_ended_by_the_supplier_itself(
    est, monkeypatch, capsys, part
):
    def drip(handler):
        try:
            handler.wfile.write(b"HTTP/1.1 200 OK\r\n")
            if part == "body":
                handler.wfile.write(b"Content-Length: 1000\r\n\r\n")
            for _ in range(600):  # a minute, unless the client or the test ends it
                handler.wfile.write(b"x")
                handler.wfile.flush()
                if est.fake.closed.wait(0.1):
                    return
        except OSError:
            return

    est.fake.override[BOXES] = drip
    monkeypatch.setattr(supplier, "PASS_DEADLINE", 0.5)
    monkeypatch.setattr(
        supplier.ssl,
        "create_default_context",
        trusting(est.ca, ssl.create_default_context),
    )
    (est.inputs / supplier.PROOF_FILE).write_text('{"previous": true}')
    started = time.monotonic()
    assert supplier.main(["--config", str(est.path)]) == 1
    assert time.monotonic() - started < 10  # the drip itself lasts a minute
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["reason"] == "deadline_exceeded" and "elapsed_ms" in line
    assert (est.inputs / supplier.PROOF_FILE).read_text() == '{"previous": true}'
    assert not (est.inputs / supplier.STATE_FILE).exists()


def trusting(ca, real):
    def context(*args, **kwargs):
        return real(cafile=ca)

    return context


def test_dy7921_a_deadline_already_passed_makes_no_connection(est, monkeypatch):
    monkeypatch.setattr(supplier, "PASS_DEADLINE", 0)
    refused(est, "deadline_exceeded")
    assert est.fake.requests == []


def test_dy7921_a_refused_key_backs_off_doubling_and_a_timeout_or_rate_limit_waits_a_minute(
    est, monkeypatch
):
    assert [supplier.cooldown("auth_failed", n) for n in (1, 2, 3, 5, 99)] == [
        300,
        600,
        1200,
        3600,
        3600,
    ]
    assert (
        supplier.cooldown("rate_limited", 9)
        == supplier.cooldown("unreachable", 9)
        == 60
    )
    clock = [1_900_000_000]
    monkeypatch.setattr(
        supplier,
        "time",
        SimpleNamespace(time=lambda: clock[0], monotonic=time.monotonic),
    )
    est.fake.override[BOXES] = (401, {}, b"{}")
    refused(est, "auth_failed")
    for wait in (300, 600):
        asked = len(est.fake.requests)
        clock[0] += wait - 1
        refused(est, "auth_backoff")
        assert len(est.fake.requests) == asked  # no connection while it cools down
        clock[0] += 1
        refused(est, "auth_failed")
    clock[0] += 1200
    del est.fake.override[BOXES]
    go(est)
    assert not (est.inputs / supplier.STATE_FILE).exists()
    est.fake.override[BOXES] = (429, {}, b"{}")
    refused(est, "rate_limited")
    for _ in range(2):  # fixed: no doubling
        asked = len(est.fake.requests)
        clock[0] += 59
        refused(est, "network_backoff")
        assert len(est.fake.requests) == asked
        clock[0] += 1
        refused(est, "rate_limited")

    def silent(*args, **kwargs):
        raise TimeoutError

    clock[0] += 60
    est.connect = silent
    refused(est, "unreachable")
    clock[0] += 59
    refused(est, "network_backoff")


def test_dy7921_a_stale_temporary_file_of_its_own_is_swept(est):
    stale = est.inputs / (".observation-" + "a" * 32)
    stale.write_text("{}")
    os.utime(stale, (time.time() - 3600,) * 2)
    assert go(est)["swept"] == 1 and not stale.exists()


def test_dy7921_the_configuration_has_exactly_its_keys_and_is_owned_like_the_publishers(
    est,
):
    assert supplier.load_config(est.path) == est.conf
    for changes in (
        {"unknown": 1},
        {"environment": "elsewhere"},
        {"api_url": "http://127.0.0.1"},
        {"api_url": "https://mail.example.org"},
        {"api_url": "https://127.0.0.1/path"},
        {"api_url": "https://user@127.0.0.1"},
        {"api_url": "https://127.0.0.1:port"},
        {"server": "a\r\nX-Other: 1"},
        {"account": "a\nb"},
        {"account": ""},
        {"domain": "Example.test"},
        {"domain": "example.test/.."},
        {"domain": "example"},
        {"key_file": "relative"},
        {"inputs": "relative"},
        {"known_mailboxes": []},
        {"known_mailboxes": ["a@example.test"]},
        {"known_mailboxes": [f"m{n}" for n in range(9)]},
        {"known_mailboxes": "service"},
        {"min_mailboxes": 0},
        {"min_forwarders": -1},
        {"min_forwarders": True},
        {"allowed_hosts": "host"},
    ):
        est.write({**est.conf, **changes})
        with pytest.raises((ValueError, TypeError)):
            supplier.load_config(est.path)
    for name in supplier.REQUIRED:
        est.write(without(est.conf, name))
        with pytest.raises(ValueError):
            supplier.load_config(est.path)
    est.write(est.conf, mode=0o660)
    with pytest.raises(ValueError):
        supplier.load_config(est.path)
    for url in ("https://mail.fake.test", "https://localhost:8443"):
        est.write({**est.conf, "api_url": url})
        assert supplier.load_config(est.path)["api_url"] == url


def test_dy7921_a_live_configuration_takes_only_the_company_domain_and_an_allowed_https_origin(
    est,
):
    live = {
        **est.conf,
        "environment": "production",
        "domain": "intentsolutions.io",
        "api_url": "https://api.mailhost.example.org",
        "allowed_hosts": ["api.mailhost.example.org"],
    }
    est.write(live)
    assert supplier.load_config(est.path)["environment"] == "production"
    for changes in (
        {"allowed_hosts": []},
        {"api_url": "http://api.mailhost.example.org"},
        {"api_url": "https://api.mailhost.example.org:8443"},
        {"api_url": "https://api.mailhost.example.org/v1"},
        {"api_url": "https://127.0.0.1"},
        {"api_url": "https://fake.test", "allowed_hosts": ["fake.test"]},
        {"domain": DOMAIN},
        {"domain": "mail.intentsolutions.io"},
        {"environment": "rehearsal"},
    ):
        est.write({**live, **changes})
        with pytest.raises(ValueError):
            supplier.load_config(est.path)


def test_dy7921_in_production_a_view_that_holds_a_hidden_path_refuses_before_anything(
    est, monkeypatch, tmp_path
):
    monkeypatch.setattr(custody, "HIDDEN_PATHS", (str(tmp_path),))
    refused(est, "view_too_wide", environment="production")
    assert est.fake.requests == []
    monkeypatch.setattr(custody, "HIDDEN_PATHS", (str(tmp_path / "absent"),))
    assert go(est, environment="production")["mailboxes"] == 3


def test_dy7921_the_credential_is_one_line_of_a_private_file_of_its_own(est):
    assert supplier.read_credential(est.key_file) == KEY
    for content, mode in (
        ("", 0o400),
        ("a\nb\n", 0o400),
        (KEY, 0o440),
        ("k" * 5000, 0o400),
    ):
        est.key_file.chmod(0o600)
        est.key_file.write_text(content)
        est.key_file.chmod(mode)
        with pytest.raises(ValueError):
            supplier.read_credential(est.key_file)


def test_dy7921_the_command_exits_0_1_and_2_and_prints_no_address_domain_url_or_key(
    est, monkeypatch, capsys, caplog
):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(
        supplier.ssl,
        "create_default_context",
        trusting(est.ca, ssl.create_default_context),
    )
    config = ["--config", str(est.path)]
    said = []

    def command(*argv):
        code = supplier.main(list(argv))
        out, err = capsys.readouterr()
        said.append(out + err)
        return code, json.loads(out.strip().splitlines()[-1])

    code, line = command(*config)
    assert (code, line["result"], line["mailboxes"]) == (0, "written", 3)
    assert command(*config, "--require-environment", "production")[0] == 2
    assert command("--config", "/nonexistent/marker-path")[0] == 2
    with pytest.raises(SystemExit) as exc:
        supplier.main(["--marker-argument"])
    assert exc.value.code == 2
    said.append("".join(capsys.readouterr()))
    est.fake.override[BOXES] = (200, {}, b"service@example.test " + KEY.encode())
    code, line = command(*config)
    assert (code, line["reason"]) == (1, "protocol_error")

    def broken(*args):
        raise RuntimeError(f"service@{DOMAIN} {KEY} {est.conf['api_url']}")

    del est.fake.override[BOXES]
    monkeypatch.setattr(supplier, "parse", broken)
    code, line = command(*config)
    assert (code, line["reason"]) == (1, "unexpected")
    everything = "".join(said) + caplog.text
    for marker in (KEY, DOMAIN, "127.0.0.1", "synthetic-account", "marker", "service@"):
        assert marker not in everything, marker


def test_dy7921_it_declares_its_own_kind_and_imports_no_model_or_database_layer():
    assert supplier.KIND == "supply_identity"
    assert supplier.KIND in runtime.SUPPLY_KINDS and supplier.KIND in runtime.KINDS
    assert supplier.KIND not in runtime.ENFORCED_KINDS
    script = (
        "import sys\n"
        "from workflow import onboarding_mailhost_supplier\n"
        "bad = [m for m in sys.modules if m.startswith(('django.db', 'django.conf', 'applications.models',"
        " 'provisioning'))]\n"
        "assert not bad, bad\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, timeout=60
    )
    assert done.returncode == 0, done.stderr


def test_dy7921_its_exchanges_are_two_literal_reads():
    source = (ROOT / "workflow" / "onboarding_mailhost_supplier.py").read_text()
    assert re.findall(r"\.request\(([^,]*),", source) == ['"GET"']
    assert not re.search(
        r"putrequest|urlopen|urllib\.request|http\.client\.HTTPConn", source
    )
    assert source.count("self._exchange(") == 1  # the one caller of the exchange
    assert source.count("self._read(") == 2
    assert re.findall(r'self\._read\(f"([^"]+)"\)', source) == [
        "/domains/{self._domain}/email-accounts",
        "/domains/{self._domain}/forwarders",
    ]
    assert [n for n in vars(supplier.MailHostReader) if not n.startswith("_")] == [
        "mailboxes",
        "forwarders",
    ]


# --- the host's definitions ----------------------------------------------------------------------------------------


def unit_lines(path):
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_dy7921_the_unit_is_its_own_identity_with_an_empty_view_and_one_credential():
    unit = unit_lines(DROP_IN)
    assert unit[0] == "[Service]"
    assert "User=catalyst-supply-identity" in unit
    assert "Group=catalyst-capture-identity" in unit
    assert [line for line in unit if line.startswith("SupplementaryGroups=")] == [
        "SupplementaryGroups=catalyst-supply-identity catalyst-onboarding-supply"
    ]
    assert [line for line in unit if line.startswith("LoadCredential=")] == [
        "LoadCredential=mail_host_key:/etc/catalyst/onboarding-source/secrets/supply_identity_password"
    ]
    assert "ProtectSystem=no" in unit and "ProtectHome=no" in unit
    assert "MountAPIVFS=yes" in unit
    assert [line for line in unit if line.startswith("TemporaryFileSystem=")] == [
        "TemporaryFileSystem=/:ro /dev/shm:ro /usr/local:ro"
    ]

    def bound(option):
        return [
            p
            for line in unit
            if line.startswith(option + "=")
            for p in line.split("=", 1)[1].split()
        ]

    assert bound("BindReadOnlyPaths") == [
        "/usr",
        "/bin",
        "/lib",
        "/lib64",
        "/usr/local/libexec/catalyst/onboarding-supply-role",
        "/opt/catalyst/python",
        "/opt/catalyst/onboarding-python",
        "/opt/catalyst/onboarding-source",
        "/etc/catalyst/onboarding-supply",
        "/etc/ssl/certs",
        "/etc/resolv.conf",
        "/etc/hosts",
        "/etc/nsswitch.conf",
        "-/run/systemd/resolve/stub-resolv.conf",
    ]
    inputs = "/srv/catalyst/onboarding-capture/identity/inputs"
    assert bound("BindPaths") == bound("ReadWritePaths") == [inputs]
    for hardening in (
        "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        "CapabilityBoundingSet=",
        "AmbientCapabilities=",
        "PrivateDevices=yes",
        "PrivateIPC=yes",
        "SystemCallFilter=~@privileged @resources",
        "InaccessiblePaths=-/sys/kernel -/sys/fs -/sys/firmware",
        "UnsetEnvironment=CATALYST_DB_PASSWORD CATALYST_MAIL_PASSWORD CATALYST_VERIFICATION_KEY"
        " CATALYST_SECRETS_DIR DJANGO_SETTINGS_MODULE",
    ):
        assert hardening in unit
    assert not any(line.startswith("Environment=") for line in unit)
    assert not any(
        line.startswith(("WantedBy", "ExecStart", "Restart")) for line in unit
    )


def test_dy7921_the_launcher_and_the_health_report_name_the_identity_supplier():
    launcher = (UNITS / "onboarding-supply-role").read_text()
    case = launcher.split("identity)")[1].split(";;")[0]
    assert "python -m workflow.onboarding_mailhost_supplier" in case
    assert "/etc/catalyst/onboarding-supply/identity.json" in case
    assert "--require-environment production" in case
    health = (UNITS / "app-health-report.sh").read_text()
    block = health[health.index("catalyst-onboarding-supply@identity.service") :]
    for needed in (
        "onboarding.supply_identity_failed",
        "onboarding.supply_identity_stale",
        "ExecMainExitTimestampMonotonic",
        "> 180",
    ):
        assert needed in block, needed
    assert (
        health.index("CATALYST_MONITOR_ONBOARDING_SOURCES")
        < health.index("catalyst-onboarding-supply@identity.service")
        < health.index("*) exit 2 ;;")
    )
    for script, shell in (
        ("app-health-report.sh", "bash"),
        ("onboarding-supply-role", "sh"),
    ):
        done = subprocess.run([shell, "-n", str(UNITS / script)], capture_output=True)
        assert done.returncode == 0, done.stderr


SYSTEMCTL = """#!/bin/sh
[ "$1" = is-active ] && exit 0
case "$2 $4" in
  "catalyst-onboarding-supply@identity.service LoadState") echo "$LOADED" ;;
  "catalyst-onboarding-supply@identity.service Result") echo "$RESULT" ;;
  "catalyst-onboarding-supply@identity.service "*) echo "$ENDED" ;;
  *" LoadState") echo loaded ;;
  *" Result") echo success ;;
  *) echo 999000000 ;;
esac
"""


@pytest.mark.parametrize(
    ("loaded", "result", "ended", "said"),
    [
        ("loaded", "success", "820000000", []),
        ("loaded", "success", "819000000", ["onboarding.supply_identity_stale"]),
        ("loaded", "success", "0", ["onboarding.supply_identity_stale"]),
        ("loaded", "exit-code", "999000000", ["onboarding.supply_identity_failed"]),
        ("not-found", "success", "999000000", ["onboarding.supply_identity_failed"]),
        ("loaded", "success", "", ["onboarding.supply_identity_failed"]),
    ],
)
def test_dy7921_the_health_report_names_a_supplier_that_failed_or_fell_behind(
    tmp_path, loaded, result, ended, said
):
    """The report's own lines about the sources, with a host that has been up for 1000 seconds."""
    text = (UNITS / "app-health-report.sh").read_text()
    start = text.index('case "${CATALYST_MONITOR_ONBOARDING_SOURCES:-0}" in')
    block = text[start : text.index("\nesac\n", start) + 6]
    (tmp_path / "uptime").write_text("1000.50 1.00\n")
    stub = tmp_path / "systemctl"
    stub.write_text(SYSTEMCTL)
    stub.chmod(0o755)
    script = (
        "set -euo pipefail\nextra=()\n"
        + block.replace("/proc/uptime", str(tmp_path / "uptime"))
        + "printf '%s\\n' \"${extra[@]}\"\n"
    )
    done = subprocess.run(
        ["bash", "-c", script],
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "CATALYST_MONITOR_ONBOARDING_SOURCES": "1",
            "LOADED": loaded,
            "RESULT": result,
            "ENDED": ended,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == said


def test_dy7921_the_suppliers_bounds_fit_the_units_slot():
    text = (UNITS / "catalyst-onboarding-supply@.service").read_text()
    slot = int(re.search(r"^TimeoutStartSec=(\d+)s$", text, re.M)[1])
    assert slot == 12
    assert supplier.PASS_DEADLINE + supplier.IO_TIMEOUT < slot


def test_dy795_mailbox_projection_preserves_uncertainty_and_forward_destinations():
    from workflow.onboarding_digests import address_digest

    boxes = [
        without(box("unknown"), "suspended"),
        box("paused", suspended=True),
        box("different", "other@example.test"),
    ]
    forwards = [
        {**forward("alias"), "destinations": ["target@example.test", "unusual"]}
    ]
    proof = supplier.build_document(
        supplier.parse(boxes, "username", DOMAIN)[1],
        supplier.parse(forwards, "alias", DOMAIN)[1],
        100,
    )
    doc = supplier.mailbox_document(DOMAIN, boxes, forwards, proof)
    assert set(doc["suspended"]) == {
        address_digest(f"{name}@{DOMAIN}") for name in ("paused", "unknown")
    }
    assert set(doc["disputed"]) == {
        address_digest(f"different@{DOMAIN}"),
        address_digest("other@example.test"),
    }
    assert doc["destinations"] == [address_digest("target@example.test")]
    assert doc["unusual"] == 1
    assert "@" not in json.dumps(doc)
