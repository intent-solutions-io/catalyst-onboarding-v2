"""The agreements source's supplier: the agreement service's envelope listing, read-only (dy7.9.6).

`workflow.onboarding_agreements_capture` derives the agreements source's evidence from V2's own intent rows and one
supplier document, `envelope_listing.json` (its contract is that module's docstring: version, kind, the address canary,
`tenant`, `observed_at`, `complete`, `count` and envelopes of digests). Without a fresh document the producer refuses and
every request the agreements source holds stays held. This is that supplier:

    python -m workflow.onboarding_agreements_supplier --config /etc/catalyst/onboarding-supply/agreements.json

Its own identity. It runs as `catalyst-supply-agreements` (the producer's `inputs_uid`), a third identity beside the producer
(`catalyst-cust-agreements`) and the publisher (`catalyst-source-agreements`). It owns the producer's `inputs` directory and
the one file in it, and writes nothing else. The producer never holds a provider credential and never writes its own inputs;
the supplier holds a provider token of its own (never the worker's) and writes no pin, no capture and no receipt. It is a
program of its own, not a management command: it opens no database connection and imports no model, so the one credential it
holds is all it holds. It does not read the application's `CATALYST_*` settings or secrets; what it needs is in the
configuration file given as the one argument (a `root`-owned file, as the publishers' are):

    environment, provider_url, provider_address, ca_file, token_file, inputs, tenant_sha256, template_refs   required
    allowed_hosts, page_size   optional

`environment`, `provider_url`, `provider_address`, `ca_file` and `allowed_hosts` are the application's own
`CATALYST_ENV`, `CATALYST_AGREEMENT_PROVIDER_URL`, `CATALYST_AGREEMENT_PROVIDER_ADDRESS`,
`CATALYST_AGREEMENT_PROVIDER_CA_FILE` and `CATALYST_PROVIDER_ALLOWED_HOSTS`, and are judged by the same client
(`agreements.provider`): TLS verified against the configured trust store, connected at the pinned address and nowhere else,
no redirect followed, the response size and the whole exchange bounded; in the production environment the host must be listed
and the address must be a public one (`config.parity.endpoint_problems`). `tenant_sha256` is the digest of the agreement
account the owner enrolled (the application's `CATALYST_AGREEMENT_TENANT_SHA256`), and `template_refs` are the approved
templates' references in that account. `token_file` holds the token: one line of a regular file of the supplier's own with no
group or other access (a systemd credential).

GET only. It reaches the agreement service through `EnvelopeReader`, a view of the client with two operations, a page of the
envelope list and a read of one template, each a literal GET: no create, distribute, cancel, countersign, download or
signing-token read, and no public attribute that reaches the client. Whether the service can issue a token that reads and
cannot write is not known for the installed version (it has not been canaried), so the code, not the token, is what keeps this
to reads; a test holds that every exchange the module makes is a literal GET.

What it writes. The tenant anchor first: each approved template is read (a GET of the template's reference must answer a
template of that reference); only after every anchor reads does the listing claim the enrolled `tenant`, so a retired account
at the same address, which can return a perfectly valid empty list, cannot stand in for it. `observed_at` is the time taken
before the first request. Then every page of the list of documents is read, newest first. The listing is `complete` only when
the last page was reached, the count the service reported is the same on every page and the distinct envelopes collected equal
it; anything else is `listing_incomplete` and nothing is written (a previous file is left to age out, which makes the producer
refuse it as stale after 180 seconds; nothing is truncated, withdrawn or deleted). Each envelope is one entry of digests:
`envelope` (the digest of its id), `external` (of its external key), `template` (`provider_template_digest` of its template
number, or empty), `status`, `distribution`, `created_at` and `completed_at` (unix seconds; the latter null until completed)
and its recipients as `address` (`recipient_digest`, from `workflow.onboarding_digests`, the module the producer imports as
well, so the two cannot drift), `role`, `order`, `signing` and `expired`. No name, address, document, token or signing link is
ever in the file. A creation time after `observed_at` (a service clock ahead of ours) is lowered to it, counted as `clamped`.
The digests are pseudonymous, not anonymous (see `workflow.onboarding_sent_supplier`; keyed digests are bead dy7.21.1): the
file's mode and group are its protection.

What it refuses, writing nothing: any failure of the service (not configured, TLS refused, unreachable, peer refused, token
refused, rate limited, an answer it cannot read), a missing or foreign template anchor (`anchor_failed`), a list that is not
whole (`listing_incomplete`), a document over 8 MiB (`workflow.onboarding_capture.INPUT_LIMIT`, `listing_too_large`; never
truncated) and a read that is not whole in 6 seconds (`deadline_exceeded`: enforced before each request, with one more
network wait of 5 inside the unit's 12). It exits 0 after writing the file, 1 after a refusal and 2 when its configuration,
credential or arguments are unreadable (a bad `--config` value is never echoed). `--require-environment production`, which the
production launcher passes, refuses any other `environment`. It prints one JSON line of counts, a fixed code and `elapsed_ms`,
and logs the same: never an address, a template, an envelope or the token.

The token rate. After a refused token the next runs, inside a cool-down, end `auth_backoff` without connecting: 5 minutes,
doubling with each further refused token up to 1 hour, recorded as a time in one small file
(`agreements_supplier_backoff.json`) in the supplier's own directory. A service that cannot be reached or trusted, or that
limits the rate, waits a fixed minute (`network_backoff`). A written listing clears the cool-down. The same rules as the Sent
supplier's, kept in this module rather than shared because that module's tests pin its names. At each run it also removes its own
stale `.observation-*` temporary files (older than a minute, regular files of its own uid, in its own directory).

The file is written as the producer's `read_protected` requires: a temporary file in the same directory, flushed and fsynced,
mode 0640, in the directory's group, then `os.replace`d (`workflow.onboarding_receipts.replace_json`). One link.
"""

import argparse
import ipaddress
import json
import logging
import os
import re
import stat
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

from django.conf import settings

from agreements import provider
from config import guards, parity, runtime

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import INPUT_LIMIT
from .onboarding_digests import (
    CANARY_DIGEST,
    provider_template_digest,
    recipient_digest,
)

logger = logging.getLogger(__name__)

KIND = "supply_agreements"  # the process kind declared to config.runtime
LISTING_FILE = "envelope_listing.json"  # the producer's own name for it (a test holds the two equal)
IO_TIMEOUT = 5  # seconds for one exchange; the unit's own timeout is 12 and the whole read is bounded below
PASS_DEADLINE = 6  # seconds, monotonic, for the whole read: with one more exchange (IO_TIMEOUT) inside the unit's 12
CREDENTIAL_LIMIT = 4096
PAGE_SIZE = 50
PAGE_SIZE_LIMIT = 100
MAX_TEMPLATES = 8
RESPONSE_LIMIT = 1048576  # bytes of one response, the client's own default
# The token rate (as the Sent supplier's): a refused token is not tried again until a cool-down has passed, starting at
# AUTH_BASE seconds and doubling for each further refusal up to AUTH_CAP; a service that cannot be reached or trusted, or that
# limits the rate, waits FIXED_COOLDOWN. The state is one small file in the supplier's own directory.
STATE_FILE = "agreements_supplier_backoff.json"
AUTH_BASE = 300
AUTH_CAP = 3600
FIXED_COOLDOWN = 60
COOLDOWN_CODES = frozenset(
    {"unreachable", "tls_refused", "peer_refused", "rate_limited"}
)
SWEEP_AGE = 60  # seconds: a temporary file this old is one a killed run left behind (runs of one unit never overlap)
REQUIRED = frozenset(
    {
        "environment",
        "provider_url",
        "provider_address",
        "ca_file",
        "token_file",
        "inputs",
        "tenant_sha256",
        "template_refs",
    }
)
OPTIONAL = frozenset({"allowed_hosts", "page_size"})
# The closed set of reasons the supplier ends with.
REASONS = frozenset(
    {
        "not_configured",
        "auth_failed",
        "rate_limited",
        "tls_refused",
        "unreachable",
        "peer_refused",
        "protocol_error",
        "anchor_failed",
        "deadline_exceeded",
        "unreadable_entry",
        "listing_too_large",
        "listing_incomplete",
        "output_unwritable",
        "auth_backoff",
        "network_backoff",
        "unexpected",
    }
)
TEMPLATE_REF = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Refused(Exception):
    """The listing could not be made whole: nothing is written. `code` is one of `REASONS`."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code if code in REASONS else "protocol_error"


# --- configuration -------------------------------------------------------------------------------------------------


def load_config(path):
    """The validated configuration. Raises ValueError, OSError, KeyError or TypeError for any fault; never prints a value.

    The file must be owned by the estate operator with no group-write or other access, as the publishers' are
    (`workflow.onboarding_sources.read_config`)."""
    conf = sources.read_config(Path(path))
    sources.require(isinstance(conf, dict))
    sources.require(REQUIRED <= set(conf) <= REQUIRED | OPTIONAL)
    for name in (
        "environment",
        "provider_url",
        "provider_address",
        "ca_file",
        "token_file",
        "inputs",
    ):
        sources.require(isinstance(conf[name], str) and 0 < len(conf[name]) <= 1024)
    for name in ("token_file", "inputs", "ca_file"):
        sources.require(os.path.isabs(conf[name]))
    sources.require(conf["environment"] in guards.ALLOWED_ENVIRONMENTS)
    sources.require(sources.hex_digest(conf["tenant_sha256"]))
    refs = conf["template_refs"]
    sources.require(
        isinstance(refs, list)
        and 0 < len(refs) <= MAX_TEMPLATES
        and len(set(refs)) == len(refs)
        and all(isinstance(r, str) and TEMPLATE_REF.fullmatch(r) for r in refs)
    )
    hosts = conf.get("allowed_hosts", [])
    sources.require(isinstance(hosts, list) and all(isinstance(h, str) for h in hosts))
    size = conf.get("page_size", PAGE_SIZE)
    sources.require(type(size) is int and 0 < size <= PAGE_SIZE_LIMIT)
    named = SimpleNamespace(**settings_values(conf, token=""))
    if conf["environment"] in guards.LIVE_ENVIRONMENTS:
        # The application's own rules for a live endpoint: an explicitly allowed host, HTTPS, a public pinned address and an
        # absolute trust store.
        sources.require(
            not parity.endpoint_problems(
                named,
                "CATALYST_AGREEMENT_PROVIDER_URL",
                pinned="CATALYST_AGREEMENT_PROVIDER_ADDRESS",
                trust="CATALYST_AGREEMENT_PROVIDER_CA_FILE",
            )
        )
        sources.require(bool(named.CATALYST_AGREEMENT_PROVIDER_URL))
    else:
        # Synthetic environments talk to a local fake only: a loopback address, never a name that could resolve elsewhere.
        sources.require(
            ipaddress.ip_address(conf["provider_address"]).is_loopback
            and conf["provider_url"].startswith("https://")
        )
    return conf


def settings_values(conf, token):
    """The Django settings the client reads, from the configuration alone: never the application's own."""
    return {
        "CATALYST_ENV": conf["environment"],
        "CATALYST_PARITY_ACTIVE": conf["environment"] in guards.LIVE_ENVIRONMENTS,
        "CATALYST_PROVIDER_ALLOWED_HOSTS": list(conf.get("allowed_hosts", [])),
        "CATALYST_AGREEMENT_PROVIDER_URL": conf["provider_url"],
        "CATALYST_AGREEMENT_PROVIDER_ADDRESS": conf["provider_address"],
        "CATALYST_AGREEMENT_PROVIDER_CA_FILE": conf["ca_file"],
        "CATALYST_AGREEMENT_PROVIDER_TOKEN": token,
        "CATALYST_AGREEMENT_LEGACY_TOKEN": "",
        "CATALYST_AGREEMENT_LEGACY_ENVELOPES": {},
        "CATALYST_AGREEMENT_DEADLINE_SECONDS": IO_TIMEOUT,
        "CATALYST_AGREEMENT_MAX_BYTES": RESPONSE_LIMIT,
        "CATALYST_AGREEMENT_RETRY_AFTER_MAX_SECONDS": AUTH_CAP,
        "CATALYST_AGREEMENT_LIST_PAGE_SIZE": conf.get("page_size", PAGE_SIZE),
    }


def apply_settings(values):
    """Configure Django for this process from `settings_values`: no settings module, no apps, no database."""
    settings.configure(**values)


def read_credential(path):
    """The provider token: one line of a regular file of the supplier's own that no other user can read."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        meta = os.fstat(fd)
        sources.require(
            stat.S_ISREG(meta.st_mode)
            and meta.st_uid == os.geteuid()
            and not meta.st_mode & 0o077
            and meta.st_nlink == 1
            and 0 < meta.st_size <= CREDENTIAL_LIMIT
        )
        raw = os.read(fd, CREDENTIAL_LIMIT + 1)
    finally:
        os.close(fd)
    text = raw.decode("utf-8")
    if text.endswith("\n"):
        text = text[:-1]
    sources.require(bool(text) and not any(c in text for c in "\r\n\x00"))
    return text


# --- the service, read-only ------------------------------------------------------------------------------------------


def classify(exc):
    """The reason a failed exchange ends the pass with: a closed code, never the service's own text."""
    code = exc.code
    if exc.status in (401, 403):
        return "auth_failed"
    if exc.status == 429 or code == "rate_limited":
        return "rate_limited"
    if code == "tls_certificate_refused":
        return "tls_refused"
    if code == "peer_not_allowed":
        return "peer_refused"
    if code in ("connection_failed", "timeout"):
        return "unreachable"
    if code == "deadline_exceeded":
        return "deadline_exceeded"
    if code.startswith("provider_"):
        return "not_configured"
    return "protocol_error"


def _object(response):
    if response.content_type != "application/json":
        raise Refused("protocol_error")
    try:
        value = json.loads(response.body)
    except ValueError:
        raise Refused("protocol_error") from None
    if not isinstance(value, dict):
        raise Refused("protocol_error")
    return value


class EnvelopeReader:
    """A view of the agreement-service client with two operations, both GET: a page of the list of documents and the read of
    one template. Nothing it holds names a verb, a body or a path chosen by a caller, and it has no public attribute that
    reaches the client; `provider.exchange` is called only here, and only with the literal "GET"."""

    def __init__(self, deadline, clock=time.monotonic):
        self._deadline, self._clock = deadline, clock

    def _check(self):
        if self._clock() > self._deadline:
            raise Refused("deadline_exceeded")

    def page(self, number):
        """`(raw documents, count, total pages)` of one page of the list of documents, newest first."""
        self._check()
        query = {
            "type": "DOCUMENT",
            "orderByColumn": "createdAt",
            "orderByDirection": "desc",
            "page": number,
            "perPage": settings.CATALYST_AGREEMENT_LIST_PAGE_SIZE,
        }
        try:
            body = _object(provider.exchange("GET", "/envelope", query=query))
        except provider.ProviderError as exc:
            raise Refused(classify(exc)) from None
        data, count, pages = body.get("data"), body.get("count"), body.get("totalPages")
        if (
            not isinstance(data, list)
            or type(count) is not int
            or type(pages) is not int
            or count < 0
            or pages < 0
            or (data and pages < number)
        ):
            raise Refused("listing_incomplete")
        return data, count, pages

    def template(self, ref):
        """Reads the approved template `ref`: it must answer a template of that reference."""
        self._check()
        try:
            body = _object(provider.exchange("GET", f"/envelope/{quote(ref, safe='')}"))
        except provider.ProviderError as exc:
            if exc.status == 404:
                raise Refused("anchor_failed") from None
            raise Refused(classify(exc)) from None
        if body.get("id") != ref or body.get("type") != "TEMPLATE":
            raise Refused("anchor_failed")


# --- the listing -----------------------------------------------------------------------------------------------------


def _epoch(text):
    """Unix seconds of an ISO 8601 time, or None when it is not one."""
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return int(moment.timestamp())


def entry_for(raw, observed_at):
    """`(entry, clamped)` for one document of the list, from the client's own allowlist (tokens and signing links never
    reach it) plus the completion time. Raises Refused("unreadable_entry") for a document whose creation time cannot be read."""
    try:
        document = provider.envelope(raw)
    except provider.ProviderError:
        raise Refused("unreadable_entry") from None
    created = _epoch(document.created_at)
    if created is None or created < 1:
        raise Refused("unreadable_entry")
    clamped = created > observed_at
    completed = _epoch(raw.get("completedAt"))
    if completed is not None:
        completed = min(max(completed, 1), observed_at)
    template = (
        provider_template_digest(document.template_number)
        if document.template_number is not None and document.template_number >= 0
        else ""
    )
    return (
        {
            "envelope": receipts.digest(document.id),
            "external": receipts.digest(document.external_id),
            "template": template,
            "status": document.status,
            "distribution": document.distribution,
            "created_at": min(created, observed_at),
            "completed_at": completed,
            "recipients": sorted(
                (
                    {
                        "address": recipient_digest(r.email),
                        "role": r.role,
                        "order": r.signing_order,
                        "signing": r.signing_status,
                        "expired": r.expired,
                    }
                    for r in document.recipients
                ),
                key=receipts.digest,
            ),
        },
        clamped,
    )


def read_listing(conf, deadline=None):
    """`(entries, observed_at, clamped)` of every document in the account, through the supplier's narrow view, or Refused.

    The tenant anchors are read first. The listing claims to be complete, so it is complete or it is refused: the last
    page must be reached, the count the service reports must be the same on every page, and the distinct documents collected
    must equal it (a document created during the read shifts the pages and moves the count, or repeats one; either ends the
    pass with `listing_incomplete`, never in a document that is silently missing an envelope)."""
    deadline = deadline if deadline is not None else time.monotonic() + PASS_DEADLINE
    reader = EnvelopeReader(deadline)
    # The time just before the first request: a document created during the read is dated after it and lowered to it.
    observed_at = int(time.time())
    for ref in conf["template_refs"]:
        reader.template(ref)
    entries, clamped, count, number = {}, 0, None, 1
    while True:
        data, total, pages = reader.page(number)
        if count is None:
            count = total
        elif total != count:
            raise Refused("listing_incomplete")
        for raw in data:
            if not isinstance(raw, dict):
                raise Refused("unreadable_entry")
            entry, lowered = entry_for(raw, observed_at)
            if entry["envelope"] in entries:
                raise Refused("listing_incomplete")  # the pages moved under the read
            entries[entry["envelope"]] = entry
            clamped += lowered
        if number >= pages:
            break
        if not data:
            raise Refused("listing_incomplete")
        number += 1
    if len(entries) != count:
        raise Refused("listing_incomplete")
    return [entries[key] for key in sorted(entries)], observed_at, clamped


def build_document(entries, observed_at, tenant):
    return {
        "version": 1,
        "kind": "envelope_listing",
        "canary": CANARY_DIGEST,
        "tenant": tenant,
        "observed_at": observed_at,
        "complete": True,
        "count": len(entries),
        "envelopes": entries,
    }


def write_document(directory, document):
    """The listing as the producer reads it, atomically: refused, never truncated, when it is over the producer's limit."""
    size = len(json.dumps(document, separators=(",", ":"), sort_keys=True).encode())
    if size > INPUT_LIMIT:
        raise Refused("listing_too_large")
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            receipts.replace_json(fd, LISTING_FILE, document)
    except OSError, ValueError:
        raise Refused("output_unwritable") from None
    return size


def supply(conf):
    """One listing pass under the settings already applied (`settings_values`) and the kind already declared. Returns the
    counts of what was written; raises Refused, having written nothing."""
    deadline = time.monotonic() + PASS_DEADLINE  # the whole pass
    entries, observed_at, clamped = read_listing(conf, deadline)
    document = build_document(entries, observed_at, conf["tenant_sha256"])
    size = write_document(conf["inputs"], document)
    return {
        "envelopes": len(entries),
        "recipients": sum(len(e["recipients"]) for e in entries),
        "clamped": clamped,
        "bytes": size,
    }


# --- the token rate, and the supplier's own temporary files -------------------------------------------------------------


def cooldown(code, count):
    """Seconds to wait after the `count`th failure in a row with `code`: 5 minutes doubling to 1 hour for a refused token,
    a fixed minute for a service that cannot be reached or trusted or that limits the rate."""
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
        logger.warning("agreements supplier: backoff state not written")


def clear_state(directory):
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            os.unlink(STATE_FILE, dir_fd=fd)
    except OSError, ValueError:
        pass  # none to clear (or a directory the write will refuse anyway)


def sweep_temporaries(directory):
    """Removes the supplier's own `.observation-*` files left by a run that was killed between creating one and renaming
    it: regular files of its own uid, older than `SWEEP_AGE`, in its own directory and nowhere else. Returns the count."""
    swept = 0
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            for name in os.listdir(fd):
                if not receipts.TEMPORARY_NAME.fullmatch(name):
                    continue
                try:
                    meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if (
                        stat.S_ISREG(meta.st_mode)
                        and meta.st_uid == os.geteuid()
                        and time.time() - meta.st_mtime > SWEEP_AGE
                    ):
                        os.unlink(name, dir_fd=fd)
                        swept += 1
                except OSError:
                    continue
    except OSError, ValueError:
        return 0
    return swept


def run(conf):
    """`supply` under the token rate: a pass inside a cool-down ends `auth_backoff` or `network_backoff` without connecting
    (and without changing the state, so the doubling counts only real attempts); a refused token starts or doubles the
    cool-down; a failure to reach or trust the service, or a rate limit, sets the fixed one; a pass that gets as far as the
    token and then refuses for another reason clears it; a written listing clears it."""
    directory, now = conf["inputs"], int(time.time())
    state = read_state(directory)
    if state is not None:
        code, count, at = state
        if 0 <= now - at < cooldown(code, count):
            raise Refused(
                "auth_backoff" if code == "auth_failed" else "network_backoff"
            )
    swept = sweep_temporaries(directory)
    try:
        counts = supply(conf)
    except Refused as exc:
        if exc.code == "auth_failed":
            repeated = state is not None and state[0] == "auth_failed"
            write_state(directory, "auth_failed", state[1] + 1 if repeated else 1, now)
        elif exc.code in COOLDOWN_CODES:
            write_state(directory, exc.code, 1, now)
        elif exc.code != "not_configured" and state is not None:
            clear_state(directory)
        raise
    if state is not None:
        clear_state(directory)
    return {**counts, "swept": swept}


# --- the command ---------------------------------------------------------------------------------------------------


def _say(result, code=None, **counts):
    line = {"role": "agreements_supplier", "result": result, **counts}
    if code:
        line["reason"] = code
    print(json.dumps(line, sort_keys=True))


class _Parser(argparse.ArgumentParser):
    allow_abbrev = False

    def error(self, message):
        # argparse would echo the offending argument, which could be a path or a value: say a fixed thing instead.
        _say("refused", "not_configured")
        raise SystemExit(2)


def main(argv=None):
    started = time.monotonic()

    def elapsed():
        return {"elapsed_ms": int((time.monotonic() - started) * 1000)}

    parser = _Parser(description=__doc__.split("\n\n")[0])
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
        token = read_credential(conf["token_file"])
    except Exception as exc:
        # A fixed class name only: never a path, a value or a credential.
        logger.warning(
            "agreements supplier refused: configuration (%s)", type(exc).__name__
        )
        _say("refused", "not_configured", **elapsed())
        return 2
    try:
        apply_settings(settings_values(conf, token))
        runtime.declare_process(KIND)
        counts = run(conf)
    except Refused as exc:
        logger.warning("agreements supplier refused: %s", exc.code)
        _say("refused", exc.code, **elapsed())
        return 1
    except (
        Exception
    ) as exc:  # fail closed on anything unforeseen; the type only, never its text
        logger.warning(
            "agreements supplier refused: unexpected (%s)", type(exc).__name__
        )
        _say("refused", "unexpected", **elapsed())
        return 1
    logger.info(
        "envelope listing written: envelopes=%d recipients=%d clamped=%d swept=%d bytes=%d",
        counts["envelopes"],
        counts["recipients"],
        counts["clamped"],
        counts["swept"],
        counts["bytes"],
    )
    _say("written", **counts, **elapsed())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
