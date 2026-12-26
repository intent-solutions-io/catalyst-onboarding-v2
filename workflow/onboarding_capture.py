"""The custodian capture kit: the producer side of one external source's capture and pin (dy7.9.3).

`workflow.onboarding_sources.observe` reads, for each request of the discovery batch, a pin and the capture it names
from two protected directories that a custodian owns. Until this module, nothing outside the tests wrote them. This is
the one place that does, for every dataset: a dataset supplies a *deriver* (what it reads and how it turns the reads
into the streams `onboarding_sources.qualify` requires for its source) and the kit does the rest the same way each
time, so the later producers (correspondence, mailbox, agreements, membership) plug a deriver in and copy nothing.

What the kit guarantees, whatever the deriver:
- The producer runs as the capture uid and nobody else (the publisher refuses a capture owned by anyone but the
  configured capture uid), and it never writes anywhere but its own `captures` and `pins` directories. It holds an
  exclusive lock on its `pins` directory, so one producer runs at a time.
- It works only from the discovery batch the cycle wrote: an expired, unreadable or malformed batch is refused whole
  (`onboarding_sources.load_batch`), and a request that is not in the batch is refused.
- Capture first, pin last. The capture is written atomically under the SHA-256 of its exact bytes and read back; only
  a capture that reads back to its own digest is pinned. The pin is written atomically and last, so a pin never names a
  capture that is not there.
- No pin on any refusal. A refusal (a missing, stale or malformed input, an identity digest that differs from the
  request's, an unreadable capture, an unwritable directory) writes no pin for that request and withdraws any pin an
  earlier run left for the same scope, so an earlier positive never outlives the evidence that now fails. The same holds
  for a failure that aborts the whole run (an expired batch, a configuration fault, a deriver that raises, a database
  that cannot be reached): every pin in the directory is withdrawn, best effort, before the run ends non-zero. A run that
  completes also withdraws the pins of scopes that are no longer in the batch. A run that cannot take the directory's
  lock withdraws nothing: another producer is running and its pins are its own. Nor can a failure that happens before
  the pass starts withdraw anything (an unreadable configuration, a role or start-up guard refusal before the
  configuration is read): those pins end by their own life, at most 180 seconds. Nothing is ever resolved here: a
  deriver that finds a conflict captures it truthfully and the publisher (`qualify`) holds it.
- A refusal is a fault, never a person's state (dy7.9.23): the deriver could not read, could not trust or could not
  match what it needs. What stops one person's step for good (a member already, a message to another of their
  addresses, a step this source does not attest) is a record in the capture, so the publisher can say why and its run
  ends well. A missing pin therefore always means that something is broken, and the health report names the source.
- The pass is bounded in-process (`PASS_DEADLINE`, a monotonic clock): once it has run that long every remaining request
  is refused (`pass_deadline`) and its pin withdrawn, so the unit's own kill is never the limit.
- The supplier of the inputs is another identity from the producer (`inputs_uid`): it can mislead a deriver but cannot
  write a pin, and the producer cannot write its own inputs.
- Housekeeping, bounded and oldest first: an orphaned temporary file older than a day is removed (it is not evidence);
  a capture no pin names is evidence and is kept for the registry's period, 90 days (`erasure/registry.py`, the
  `evidence` retention: superseded raw captures within 90 days of ceasing to be needed), and then removed.
- A pin's life never exceeds what `observe` enforces (900 seconds from `observed_at`; this kit uses 180, the
  Django-history observation's own), the batch's own expiry, or the life the deriver reports for its least durable
  input.
- Output is counts and fixed codes only: never an address, a case, a scope or a path.

A deriver is any object with `source`, `dataset` and `query_sha256` attributes and two methods:
`prepare(config, now)`, which reads and checks every input the dataset requires once per run (and raises `Refusal` when
one is absent, stale or malformed, which refuses every request), and `derive(state, request, now)`, which returns a
`Derived` for one request. The deriver reads no provider and sends nothing; this module performs no effect.
"""

import fcntl
import hashlib
import json
import os
import stat
import time

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources

LIFE = 180  # a pin's own life, seconds; `observe` allows up to 900 and this is the Django-history observation's life
CAPTURE_LIMIT = 262144  # the most `observe` reads of one capture
INPUT_LIMIT = 8 * 1024 * 1024
TEMPORARY_AGE = (
    24 * 3600
)  # an orphaned temporary file is not evidence: removed once a day old
# A capture no pin names is evidence relied on: erasure/registry.py (CATEGORY_RETENTION["evidence"]) says superseded raw
# captures go "within 90 days of ceasing to be needed", so one is kept at least 90 days from when it was written.
CAPTURE_AGE = 90 * 24 * 3600
HOUSEKEEPING_BOUND = 256  # entries removed per directory per run, oldest first
HOUSEKEEPING_SCAN = 50_000  # names examined per directory per run
PASS_DEADLINE = 14  # seconds, monotonic, for the whole pass: inside the unit's own 20-second start timeout
# The closed set of reasons a request may be refused with. Counts are reported by these names, never by value.
CODES = frozenset(
    {
        "outside_batch",
        "input_missing",
        "input_untrusted",
        "input_malformed",
        "input_stale",
        "subject_unknown",
        "subject_erased",
        "subject_key_invalid",
        "identity_mismatch",
        "not_derivable",
        "binding_mismatch",
        "wording_unapproved",
        "signing_origin_unconfigured",
        "signing_origin_invalid",
        "capture_too_large",
        "capture_mismatch",
        "unwritable",
        "pass_deadline",
    }
)


class Refusal(ValueError):
    """A request (or, from `prepare`, every request) the producer will not pin, for one of the closed CODES."""

    def __init__(self, code):
        if code not in CODES:
            raise ValueError("unknown refusal code")
        super().__init__(code)
        self.code = code


class Busy(ValueError):
    """Another producer holds the capture directory. Its pins are its own: nothing is withdrawn for this refusal."""


class Derived(dict):
    """One request's derivation: `identities` (the digest the pin binds; the kit requires it to equal the request's),
    `streams` (every stream name of the source, each a list), and optionally `capture_extra` and `pin_extra` (extra
    top-level fields a dataset's capture or pin carries, such as a provider tenant) and `lives_until` (an integer
    time the pin may not outlive)."""


def encode(value):
    """The one byte form of a capture and a pin: what `receipts.replace_json` writes, hashed before it is written."""
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def read_input(config, name, *, limit=INPUT_LIMIT):
    """One custodian-supplied input document, parsed, from the protected `inputs` directory.

    The file and its directory must be owned by the supplier (`inputs_uid`, never the producer) with no group-write or
    other bits and one link, as the publisher requires of a pin. Missing is `input_missing`; unreadable or untrusted (a
    link, another owner, a wide mode, too large) is `input_untrusted`; not JSON, or JSON with a repeated field, is
    `input_malformed`.
    """
    try:
        raw = sources.read_protected(
            config["inputs"], name, limit, config["inputs_uid"]
        )
    except FileNotFoundError:
        raise Refusal("input_missing") from None
    except OSError, ValueError:
        raise Refusal("input_untrusted") from None
    try:
        return sources._json(raw)
    except ValueError, RecursionError:
        raise Refusal("input_malformed") from None


def require_fresh(observed_at, now, max_age):
    """An input's own observation time must be an integer, not in the future and no older than `max_age`."""
    if type(observed_at) is not int or not 0 < observed_at <= now:
        raise Refusal("input_malformed")
    if now - observed_at > max_age:
        raise Refusal("input_stale")


def _check_config(deriver, config):
    sources.require(isinstance(config, dict))
    uid, publisher = config["capture_uid"], config["publisher_uid"]
    principals = [uid, publisher]
    paths = ["pins", "captures"]
    if deriver.source != "flask_history":
        principals.append(config["inputs_uid"])
        paths.append("inputs")
    # The publisher refuses an authority equal to its own uid; the producer is the opposite: it IS the capture uid.
    sources.require(all(type(u) is int and u > 0 for u in principals))
    sources.require(uid == os.geteuid())
    # The importer uses the database alone. Suppliers, where present, must be distinct.
    sources.require(len(set(principals)) == len(principals))
    sources.require(config["dataset"] == deriver.dataset)
    sources.require(sources.hex_digest(deriver.query_sha256))
    for key in (*paths, "batch_directory"):
        sources.require(config.get(key) not in (None, ""))
    # A distinct directory for each role, compared as they resolve: a capture and a pin never share one, and an input
    # is never writable here.
    paths = [os.path.realpath(os.fspath(config[k])) for k in paths]
    sources.require(len(set(paths)) == len(paths))
    check = getattr(deriver, "check_config", None)
    if check is not None:
        check(config)


def _pins_named(pins, keep=frozenset()):
    """The pin files in the directory (by their exact name pattern) whose scope is not in `keep`."""
    return [
        name
        for name in os.listdir(pins)
        if receipts.RECEIPT_NAME.fullmatch(name) and name[: -len(".json")] not in keep
    ]


def _withdraw_pins(pins, keep=frozenset()):
    """Remove every pin whose scope is not in `keep`. Best effort by design: a pin that cannot be removed still ends
    with its own life (at most `LIFE` seconds), and the refusal that asked for this is reported either way."""
    try:
        names = _pins_named(pins, keep)
    except OSError:
        return
    for name in names:
        try:
            os.unlink(name, dir_fd=pins)
        except OSError:
            pass
    try:
        os.fsync(pins)
    except OSError:
        pass


def withdraw_everything(config):
    """Withdraw every pin of a configured producer, whatever went wrong. Never raises: it runs while a failure is
    already being reported."""
    try:
        with receipts.open_directory(config["pins"], uid=config["capture_uid"]) as pins:
            _withdraw_pins(pins)
    except Exception:
        pass


def _withdraw(pins, scope):
    """Remove the pin an earlier run left for this scope."""
    try:
        os.unlink(scope + ".json", dir_fd=pins)
        os.fsync(pins)
    except OSError:
        pass


def _housekeeping(pins, captures, now, uid):
    """Remove, bounded and by exact name pattern only, what a crash or a refusal left behind. Orphaned temporary files go
    once a day old; a capture no pin names goes once `CAPTURE_AGE` old (it is evidence, see above). Candidates are
    examined oldest first, so a directory fuller than the bound is still worked through from its oldest entry. If any pin
    cannot be read, no capture is judged unnamed."""
    named = set()
    readable = True
    try:
        pin_names = sorted(_pins_named(pins))
        readable = len(pin_names) <= HOUSEKEEPING_SCAN
        for name in pin_names[:HOUSEKEEPING_SCAN]:
            try:
                pin = sources._json(receipts._read_file(pins, name, 8192, uid))
                named.add(pin["capture_sha256"])
            except OSError, ValueError, KeyError, TypeError, RecursionError:
                readable = False
    except OSError:
        readable = False
    for directory, pattern in ((pins, None), (captures, receipts.RECEIPT_NAME)):
        try:
            names = os.listdir(directory)[:HOUSEKEEPING_SCAN]
        except OSError:
            continue
        candidates = []
        for name in names:
            if receipts.TEMPORARY_NAME.fullmatch(name):
                age = TEMPORARY_AGE
            elif (
                pattern is not None
                and readable
                and pattern.fullmatch(name)
                and name[: -len(".json")] not in named
            ):
                age = CAPTURE_AGE
            else:
                continue
            try:
                meta = os.stat(name, dir_fd=directory, follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISREG(meta.st_mode) and now - meta.st_mtime > age:
                candidates.append((meta.st_mtime, name))
        for _, name in sorted(candidates)[:HOUSEKEEPING_BOUND]:
            try:
                os.unlink(name, dir_fd=directory)
            except OSError:
                pass


def capture_one(deriver, config, batch, request, state, now, *, pins, captures):
    """Capture, then pin, one request of `batch`. Raises `Refusal` (or OSError) having written no pin."""
    if request not in batch["requests"]:
        raise Refusal("outside_batch")
    source, scope = deriver.source, request["scope"]
    derived = deriver.derive(state, request, now)
    if derived["identities"] != request["identities"]:
        raise Refusal("identity_mismatch")
    streams = derived["streams"]
    names = sources.STREAMS[source]
    if not (
        isinstance(streams, dict)
        and set(streams) == names
        and all(isinstance(items, list) for items in streams.values())
    ):
        raise Refusal("not_derivable")
    capture = {
        **derived.get("capture_extra", {}),
        "scope": scope,
        "source": source,
        "dataset": deriver.dataset,
        "streams": streams,
    }
    raw = encode(capture)
    if len(raw) > CAPTURE_LIMIT:
        raise Refusal("capture_too_large")
    ref = hashlib.sha256(raw).hexdigest()
    expires = min(
        now + LIFE, batch["expires_at"], derived.get("lives_until", now + LIFE)
    )
    if not now < expires <= now + 900:
        raise Refusal("input_stale")
    # Capture first, and prove it is what the pin will name before anything is pinned.
    receipts.replace_json(captures, ref + ".json", capture)
    try:
        written = receipts._read_file(captures, ref + ".json", CAPTURE_LIMIT)
    except OSError, ValueError:
        raise Refusal("capture_mismatch") from None
    if hashlib.sha256(written).hexdigest() != ref:
        raise Refusal("capture_mismatch")
    pin = {
        **derived.get("pin_extra", {}),
        "source": source,
        "case": request["case"],
        "identities": request["identities"],
        "scope": scope,
        "dataset": deriver.dataset,
        "query_sha256": deriver.query_sha256,
        "effect": request["effect"],
        "observed_at": now,
        "expires_at": expires,
        "complete": True,
        "unknown_intervals": [],
        "capture_sha256": ref,
        "counts": {name: len(items) for name, items in streams.items()},
    }
    receipts.replace_json(pins, scope + ".json", pin)  # last


def run(deriver, config, *, now=None, clock=time.monotonic):
    """One producer pass over the current discovery batch. Returns counts and codes only; never a value.

    A failure that aborts the pass withdraws every pin (best effort) and is raised; a pass that cannot take the lock
    raises `Busy` and touches nothing."""
    try:
        return _run(deriver, config, now, clock)
    except Busy:
        raise
    except Exception:
        withdraw_everything(config)
        raise


def _run(deriver, config, now, clock):
    started = clock()
    _check_config(deriver, config)
    batch = sources.load_batch(config)
    now = int(time.time()) if now is None else now
    refused = {}
    captured = 0
    uid = config["capture_uid"]
    with (
        receipts.open_directory(config["pins"], uid=uid) as pins,
        receipts.open_directory(config["captures"], uid=uid) as captures,
    ):
        try:
            fcntl.flock(pins, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy("another producer holds the capture directory") from None
        # A pin for a scope the current batch does not name is not this pass's evidence.
        _withdraw_pins(pins, {request["scope"] for request in batch["requests"]})
        try:
            state, failure = deriver.prepare(config, now), None
        except Refusal as exc:
            state, failure = None, exc
        for request in batch["requests"]:
            try:
                if clock() - started > PASS_DEADLINE:
                    raise Refusal("pass_deadline")
                if failure is not None:
                    raise failure
                capture_one(
                    deriver,
                    config,
                    batch,
                    request,
                    state,
                    now,
                    pins=pins,
                    captures=captures,
                )
                captured += 1
            except (Refusal, OSError, ValueError, KeyError, TypeError) as exc:
                if isinstance(exc, Refusal):
                    code = exc.code
                elif isinstance(exc, OSError):
                    code = "unwritable"
                else:
                    code = "not_derivable"
                refused[code] = refused.get(code, 0) + 1
                _withdraw(pins, request["scope"])
        _housekeeping(pins, captures, now, uid)
    return {
        "role": "capture",
        "source": deriver.source,
        "dataset": deriver.dataset,
        "query_sha256": deriver.query_sha256,
        "generation": batch["generation"],
        "requested": len(batch["requests"]),
        "captured": captured,
        "refused": sum(refused.values()),
        "reasons": dict(sorted(refused.items())),
        # A deriver may report standing counts (a code and an integer, never an identifier), so an operator reads a
        # condition that holds many subjects as a counted reason, not a quiet hold.
        **(
            {"counts": counts}
            if state is not None
            and hasattr(deriver, "report")
            and (counts := deriver.report(state))
            else {}
        ),
    }
