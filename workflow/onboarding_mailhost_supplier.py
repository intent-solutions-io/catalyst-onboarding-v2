"""The identity source's supplier: the mail host's list of company mailboxes and forwarders, read-only (dy7.9.21).

`workflow.onboarding_identity_capture` needs `provider_proof.json`, at most 180 seconds old: the digest of every company
mailbox and forwarder address (its contract is that module's docstring). Without a fresh one the producer refuses and every
request the identity source holds stays held. This is the program that writes it, in every cycle:

    python -m workflow.onboarding_mailhost_supplier --config /etc/catalyst/onboarding-supply/identity.json

Its own identity. It runs as `catalyst-supply-identity` (the producer's `inputs_uid`), a third identity beside the producer
(`catalyst-cust-identity`) and the publisher (`catalyst-source-identity`). It owns the producer's `inputs` directory and
writes nothing outside it. It is a program of its own, not a management command: it opens no database connection, imports no
model and reads no Django setting or application secret. What it needs is in the configuration file given as the one
argument (a `root`-owned file, as the publishers' are):

    environment, api_url, server, account, key_file, domain, inputs      required
    known_mailboxes (1 to 8 local parts that must be listed)             required
    min_mailboxes, min_forwarders (positive integers)                    required
    allowed_hosts                                                        optional

`api_url`, `server`, `account` and `domain` are the application's own `CATALYST_PROVISIONING_API_URL`, `_SERVER`, `_ACCOUNT`
and `CATALYST_PROVISIONING_DOMAIN`. In a live environment `api_url` is judged by the application's rule for a live endpoint
(HTTPS origin on an explicitly allowed host) and `domain` must be the company's, as it must for the application, so a list
of another domain is never taken for it; elsewhere only a loopback or `.test` host is accepted.

Two reads, and nothing else. `MailHostReader` has two operations, `GET /domains/{domain}/email-accounts` and
`GET /domains/{domain}/forwarders`, each asked once; no caller chooses a verb or a path, no redirect is followed and no
proxy of the environment is used. It is deliberately not `provisioning.mxroute`, whose transport accepts any method, has no
size limit and sits beside the write operations. The mail host has no key that only reads, so this code, not the key, is what
keeps the supplier to reads; a test holds that the module's exchanges are these two.

A partial read is never written. The host gives no total and no next page: its answers are exactly `success` and `data`, and
the entries have the form `parse` expects (read from the host itself on December 25, 2026, keys and types only). So a short
list shows only by the floors and the known mailboxes: each list must have at least its configured number of entries, and every
known mailbox must be there. A cut above the floor that keeps the known mailboxes passes. Any other key beside `success` and
`data` is refused, because it could announce a further page. One bad entry refuses the whole pass (a missing key, a wrong type,
an `@` in a local part, an address with no identity key), and so does a repeated local part (`listing_incomplete`). Extra keys
of an entry are ignored; a suspended mailbox is listed. Catch-all addresses and other domains are not listed.

What it writes: `provider_proof.json`, both address forms of every entry (`<local part>@<domain>` and the host's own `email`)
as `address_digest`, unique and sorted, never an address. `observed_at` is taken before the first request. The digests are
pseudonymous, not anonymous: the file's mode and group are its protection. It is written atomically as the producer's
`read_protected` requires (`workflow.onboarding_receipts.replace_json`).

Bounds. A response over 1 MiB is refused (`listing_too_large`). The pass is bounded at 6 seconds: the deadline is checked
before each request and between the pieces of an answer, and each exchange runs in a thread that is waited for no longer
than the deadline, because the client's own 5-second timeout applies to one socket operation and not to a whole exchange. So
a slow answer ends `deadline_exceeded` with its status line, before the unit's 12 seconds kill it.

The view. In the production environment it refuses (`view_too_wide`), reading and writing nothing, when a path the unit's
mount view does not hold exists for it: the custody supplier's check and list (`workflow.onboarding_custody_supplier`).

It exits 0 after writing the file, 1 after a refusal and 2 when its configuration, credential or arguments are unreadable.
`--require-environment production`, which the production launcher passes, refuses any other `environment`. It prints one
JSON line of counts, a fixed code and `elapsed_ms`: never an address, a domain, a URL or the key.

The key rate. After a refused key (401 or 403) the next runs inside a cool-down end `auth_backoff` without connecting: 5
minutes, doubling with each further refusal up to 1 hour, recorded in `mailhost_supplier_backoff.json` in the supplier's own
directory. A host that cannot be reached or trusted, or that limits the rate, waits a fixed minute (`network_backoff`). A
written listing clears the cool-down. The cool-down helpers are copies of the agreements supplier's, which keeps them per module;
importing that module would load the Django settings.
"""

import argparse
import http.client
import ipaddress
import json
import logging
import os
import re
import ssl
import stat
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from config import guards, parity, runtime

from . import onboarding_custody_supplier as custody
from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import INPUT_LIMIT
from .onboarding_digests import CANARY_DIGEST, address_digest

logger = logging.getLogger(__name__)

KIND = "supply_identity"  # the process kind declared to config.runtime
PROOF_FILE = (
    "provider_proof.json"  # the producer's own name for it (a test holds the two equal)
)
MAILBOX_FILE = "mailbox_proof.json"
IO_TIMEOUT = 5  # seconds for one socket operation
PASS_DEADLINE = (
    6  # seconds, monotonic, for the whole read: with IO_TIMEOUT inside the unit's 12
)
RESPONSE_LIMIT = 1048576  # bytes of one response
PIECE = 65536
STATE_FILE = "mailhost_supplier_backoff.json"
AUTH_BASE = 300
AUTH_CAP = 3600
FIXED_COOLDOWN = 60
COOLDOWN_CODES = frozenset({"unreachable", "rate_limited"})
MAX_KNOWN = 8
REQUIRED = frozenset(
    {
        "environment",
        "api_url",
        "server",
        "account",
        "key_file",
        "domain",
        "inputs",
        "known_mailboxes",
        "min_mailboxes",
        "min_forwarders",
    }
)
OPTIONAL = frozenset({"allowed_hosts"})
DOMAIN = re.compile(
    r"(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]"
)
LOCAL_PART = re.compile(r"[a-z0-9._+-]{1,64}")
# The closed set of reasons the supplier ends with.
REASONS = frozenset(
    {
        "not_configured",
        "view_too_wide",
        "auth_failed",
        "rate_limited",
        "unreachable",
        "protocol_error",
        "unreadable_entry",
        "listing_incomplete",
        "below_floor",
        "known_mailbox_missing",
        "listing_too_large",
        "deadline_exceeded",
        "output_unwritable",
        "auth_backoff",
        "network_backoff",
        "unexpected",
    }
)


class Refused(Exception):
    """The listing could not be made whole: nothing is written. `code` is one of `REASONS`."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code if code in REASONS else "unexpected"


# --- configuration -------------------------------------------------------------------------------------------------


def _header_value(value):
    return (
        isinstance(value, str)
        and 0 < len(value) <= sources.CREDENTIAL_LIMIT
        and value.isascii()
        and value.isprintable()
    )


def load_config(path):
    """The validated configuration. Raises ValueError, OSError, KeyError or TypeError for any fault; never prints a value.

    The file must be owned by the estate operator with no group-write or other access, as the publishers' are
    (`workflow.onboarding_sources.read_config`)."""
    conf = sources.read_config(Path(path))
    sources.require(isinstance(conf, dict))
    sources.require(REQUIRED <= set(conf) <= REQUIRED | OPTIONAL)
    for name in (
        "environment",
        "api_url",
        "server",
        "account",
        "key_file",
        "domain",
        "inputs",
    ):
        sources.require(isinstance(conf[name], str) and 0 < len(conf[name]) <= 1024)
    for name in ("key_file", "inputs"):
        sources.require(os.path.isabs(conf[name]))
    for name in ("server", "account"):
        sources.require(_header_value(conf[name]))  # no CR or LF reaches a header
    sources.require(conf["environment"] in guards.ALLOWED_ENVIRONMENTS)
    sources.require(DOMAIN.fullmatch(conf["domain"]))
    known = conf["known_mailboxes"]
    sources.require(
        isinstance(known, list)
        and 0 < len(known) <= MAX_KNOWN
        and all(isinstance(k, str) and LOCAL_PART.fullmatch(k) for k in known)
        and len(set(known)) == len(known)
    )
    for name in ("min_mailboxes", "min_forwarders"):
        sources.require(type(conf[name]) is int and conf[name] > 0)
    hosts = conf.get("allowed_hosts", [])
    sources.require(isinstance(hosts, list) and all(isinstance(h, str) for h in hosts))
    if conf["environment"] in guards.LIVE_ENVIRONMENTS:
        # The application's own rules: the company's domain and no other, and an explicitly allowed HTTPS origin.
        sources.require(conf["domain"] in guards.PRODUCTION_DOMAINS)
        named = SimpleNamespace(
            CATALYST_PROVIDER_ALLOWED_HOSTS=hosts,
            CATALYST_PROVISIONING_API_URL=conf["api_url"],
        )
        sources.require(
            not parity.endpoint_problems(
                named, "CATALYST_PROVISIONING_API_URL", origin=True
            )
        )
    else:
        # Synthetic environments talk to a local fake only.
        parts = urlsplit(conf["api_url"])
        host = parts.hostname or ""
        sources.require(
            parts.scheme == "https"
            and (host.endswith(".test") or host == "localhost" or _loopback(host))
            and parts.port != 0  # reading it refuses a port that is no number
            and not parts.username
            and not parts.password
            and not parts.query
            and not parts.fragment
            and parts.path in ("", "/")
        )
    return conf


def _loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def read_credential(path):
    """The mail host's API key, read as every supplier reads its key, and fit for a header."""
    key = sources.read_credential(path)
    sources.require(_header_value(key))
    return key


# --- the mail host, read-only ----------------------------------------------------------------------------------------


class MailHostReader:
    """Two reads of one domain, and no other operation. `connect` makes the HTTPS connection (a test gives one that
    trusts its own fake); the context it is given verifies the certificate and the host name."""

    def __init__(self, conf, key, deadline, connect=None):
        parts = urlsplit(conf["api_url"])
        self._host, self._port = parts.hostname, parts.port or 443
        self._domain = conf["domain"]
        self._headers = {
            "X-Server": conf["server"],
            "X-Username": conf["account"],
            "X-API-Key": key,
            "Accept": "application/json",
            "Connection": "close",
        }
        self._deadline = deadline
        self._connect = connect or http.client.HTTPSConnection

    def mailboxes(self):
        return self._read(f"/domains/{self._domain}/email-accounts")

    def forwarders(self):
        return self._read(f"/domains/{self._domain}/forwarders")

    def _check_time(self):
        if time.monotonic() >= self._deadline:
            raise Refused("deadline_exceeded")

    def _read(self, path):
        """The `data` list of one answer, or Refused."""
        self._check_time()
        outcome = {}

        def exchange():
            try:
                outcome["body"] = self._exchange(path)
            except BaseException as exc:  # carried to the caller's thread
                outcome["error"] = exc

        worker = threading.Thread(target=exchange, daemon=True)
        worker.start()
        worker.join(max(0, self._deadline - time.monotonic()))
        if worker.is_alive():
            raise Refused("deadline_exceeded")  # the process ends; nothing waits for it
        if "error" in outcome:
            raise outcome["error"]
        try:
            answer = sources._json(outcome["body"])
        except ValueError, RecursionError:
            raise Refused("protocol_error") from None
        if not (
            isinstance(answer, dict)
            and set(answer) == {"success", "data"}  # another key could announce more
            and answer["success"] is True
            and isinstance(answer["data"], list)
        ):
            raise Refused("protocol_error")
        return answer["data"]

    def _exchange(self, path):
        connection = None
        try:
            connection = self._connect(
                self._host,
                self._port,
                timeout=IO_TIMEOUT,
                context=ssl.create_default_context(),
            )
            connection.request("GET", path, headers=self._headers)
            response = connection.getresponse()
            if response.status in (401, 403):
                raise Refused("auth_failed")
            if response.status == 429:
                raise Refused("rate_limited")
            if response.status != 200:  # a redirect too: it is never followed
                raise Refused("protocol_error")
            body = bytearray()
            while True:
                self._check_time()
                piece = response.read1(PIECE)
                if not piece:
                    break
                body += piece
                if len(body) > RESPONSE_LIMIT:
                    raise Refused("listing_too_large")
            if response.length:  # the answer ended before the length it announced
                raise Refused("protocol_error")
            return bytes(body)
        except OSError:  # a refused connection, an untrusted certificate, a timeout
            raise Refused("unreachable") from None
        except http.client.HTTPException:
            raise Refused("protocol_error") from None
        finally:
            if connection is not None:
                connection.close()


# --- the listing -----------------------------------------------------------------------------------------------------


def parse(data, part, domain):
    """`(local parts, digests)` of one list, or Refused: `part` is the key that holds the local part (`username` of a
    mailbox, `alias` of a forwarder). One bad entry refuses the whole list."""
    names, digests = set(), set()
    for entry in data:
        if not isinstance(entry, dict):
            raise Refused("unreadable_entry")
        name, address = entry.get(part), entry.get("email")
        if not (isinstance(name, str) and isinstance(address, str)) or "@" in name:
            raise Refused("unreadable_entry")
        if part == "alias":
            targets = entry.get("destinations")
            if not isinstance(targets, list) or not all(
                isinstance(t, str) for t in targets
            ):
                raise Refused("unreadable_entry")
        try:
            forms = {address_digest(f"{name}@{domain}"), address_digest(address)}
        except ValueError:
            raise Refused("unreadable_entry") from None
        if name.casefold() in names:
            raise Refused("listing_incomplete")  # a repeated entry: another is missing
        names.add(name.casefold())
        digests |= forms
    return names, sorted(digests)


def build_document(mailboxes, forwarders, observed_at):
    return {
        "version": 1,
        "kind": "provider_proof",
        "canary": CANARY_DIGEST,
        "observed_at": observed_at,
        "complete": True,
        "counts": {"mailboxes": len(mailboxes), "forwarders": len(forwarders)},
        "mailboxes": mailboxes,
        "forwarders": forwarders,
    }


def mailbox_document(domain, listed, forwards, proof):
    """Bind the richer projection to the exact identity listing from these two reads."""
    suspended, disputed, destinations = set(), set(), set()
    unusual = 0
    for entry in listed:
        local = address_digest(f"{entry['username']}@{domain}")
        address = address_digest(entry["email"])
        if local != address:
            disputed.update((local, address))
        if entry.get("suspended") is not False:
            suspended.update((local, address))
    for entry in forwards:
        for target in entry["destinations"]:
            try:
                destinations.add(address_digest(target))
            except ValueError:
                unusual += 1
    return {
        "version": 1,
        "domain": receipts.digest(domain.lower()),
        "listing": receipts.digest(proof),
        "suspended": sorted(suspended),
        "disputed": sorted(disputed),
        "destinations": sorted(destinations),
        "unusual": unusual,
    }


def write_document(directory, document, name=PROOF_FILE):
    """The listing as the producer reads it, atomically: refused, never truncated, when it is over the producer's limit."""
    size = len(json.dumps(document, separators=(",", ":"), sort_keys=True).encode())
    if size > INPUT_LIMIT:
        raise Refused("listing_too_large")
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            receipts.replace_json(fd, name, document)
    except OSError, ValueError:
        raise Refused("output_unwritable") from None
    return size


def check_view(conf):
    """dy7.9.20's check and path list: in production, refuses when the process sees what the unit's view does not hold."""
    try:
        custody.check_view(conf)
    except custody.Refused:
        raise Refused("view_too_wide") from None


def supply(conf, key, connect=None):
    """One pass: two reads, every check, then the listing. Returns the counts of what was written; raises Refused,
    having written nothing."""
    check_view(conf)
    deadline = time.monotonic() + PASS_DEADLINE  # the whole read
    reader = MailHostReader(conf, key, deadline, connect)
    observed_at = int(time.time())  # before the first request
    listed = reader.mailboxes()
    boxes, box_digests = parse(listed, "username", conf["domain"])
    forwards = reader.forwarders()
    _, forward_digests = parse(forwards, "alias", conf["domain"])
    if len(listed) < conf["min_mailboxes"] or len(forwards) < conf["min_forwarders"]:
        raise Refused("below_floor")
    if not {name.casefold() for name in conf["known_mailboxes"]} <= boxes:
        raise Refused("known_mailbox_missing")
    document = build_document(box_digests, forward_digests, observed_at)
    size = write_document(conf["inputs"], document)
    extra = mailbox_document(conf["domain"], listed, forwards, document)
    write_document(conf["inputs"], extra, MAILBOX_FILE)
    return {"mailboxes": len(listed), "forwarders": len(forwards), "bytes": size}


# --- the key rate ----------------------------------------------------------------------------------------------------


def cooldown(code, count):
    """Seconds to wait after the `count`th failure in a row with `code`: 5 minutes doubling to 1 hour for a refused key,
    a fixed minute for a host that cannot be reached or trusted or that limits the rate."""
    if code == "auth_failed":
        return min(AUTH_BASE * 2 ** (min(count, 16) - 1), AUTH_CAP)
    return FIXED_COOLDOWN


def read_state(directory):
    """`(code, count, at)` of the last cooled-down failure, or None: no file, or one that is not exactly what this wrote."""
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            descriptor = os.open(
                STATE_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
            )
            try:
                meta = os.fstat(descriptor)
                if (
                    not stat.S_ISREG(meta.st_mode)
                    or meta.st_uid != os.geteuid()
                    or meta.st_size > 1024
                ):
                    return None
                state = json.loads(os.read(descriptor, 1025))
            finally:
                os.close(descriptor)
    except OSError, ValueError:
        return None
    if (
        not isinstance(state, dict)
        or set(state) != {"version", "code", "count", "at"}
        or state["version"] != 1
        or state["code"] not in COOLDOWN_CODES | {"auth_failed"}
        or type(state["count"]) is not int
        or not 0 < state["count"] <= 1_000_000
        or type(state["at"]) is not int
    ):
        return None
    return state["code"], state["count"], state["at"]


def write_state(directory, code, count, now):
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            receipts.replace_json(
                fd,
                STATE_FILE,
                {"version": 1, "code": code, "count": count, "at": now},
            )
    except OSError, ValueError:
        logger.warning("mail-host supplier: backoff state not written")


def clear_state(directory):
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            os.unlink(STATE_FILE, dir_fd=fd)
    except OSError, ValueError:
        pass  # none to clear (or a directory the write will refuse anyway)


def run(conf, key, connect=None):
    """`supply` under the key rate: a pass inside a cool-down ends `auth_backoff` or `network_backoff` without connecting
    (and without changing the state, so the doubling counts only real attempts)."""
    check_view(conf)  # before anything in the inputs directory is touched
    directory, now = conf["inputs"], int(time.time())
    state = read_state(directory)
    if state is not None:
        code, count, at = state
        if 0 <= now - at < cooldown(code, count):
            raise Refused(
                "auth_backoff" if code == "auth_failed" else "network_backoff"
            )
    swept = custody.sweep_temporaries(directory)
    try:
        counts = supply(conf, key, connect)
    except Refused as exc:
        if exc.code == "auth_failed":
            repeated = state is not None and state[0] == "auth_failed"
            write_state(directory, "auth_failed", state[1] + 1 if repeated else 1, now)
        elif exc.code in COOLDOWN_CODES:
            write_state(directory, exc.code, 1, now)
        elif state is not None:
            clear_state(directory)
        raise
    if state is not None:
        clear_state(directory)
    return {**counts, "swept": swept}


# --- the command ---------------------------------------------------------------------------------------------------


def _say(result, code=None, **counts):
    line = {"role": "mailhost_supplier", "result": result, **counts}
    if code:
        line["reason"] = code
    print(json.dumps(line, sort_keys=True))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse would echo the offending argument, which could be a path or a value: say a fixed thing instead.
        _say("refused", "not_configured")
        raise SystemExit(2)


def main(argv=None):
    started = time.monotonic()

    def elapsed():
        return {"elapsed_ms": int((time.monotonic() - started) * 1000)}

    parser = _Parser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--require-environment",
        default=None,
        help="refuse a configuration whose `environment` is another (the production launcher passes `production`)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        conf = load_config(args.config)
        sources.require(
            args.require_environment is None
            or conf["environment"] == args.require_environment
        )
        key = read_credential(conf["key_file"])
    except Exception as exc:
        # A fixed class name only: never a path, a value or a credential.
        logger.warning(
            "mail-host supplier refused: configuration (%s)", type(exc).__name__
        )
        _say("refused", "not_configured", **elapsed())
        return 2
    try:
        runtime.declare_process(KIND)
        counts = run(conf, key)
    except Refused as exc:
        logger.warning("mail-host supplier refused: %s", exc.code)
        _say("refused", exc.code, **elapsed())
        return 1
    except (
        Exception
    ) as exc:  # fail closed on anything unforeseen; the type only, never its text
        logger.warning(
            "mail-host supplier refused: unexpected (%s)", type(exc).__name__
        )
        _say("refused", "unexpected", **elapsed())
        return 1
    logger.info(
        "mail-host listing written: mailboxes=%d forwarders=%d swept=%d bytes=%d",
        counts["mailboxes"],
        counts["forwarders"],
        counts["swept"],
        counts["bytes"],
    )
    _say("written", **counts, **elapsed())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
