"""The correspondence source's supplier: the service mailbox's Sent-folder listing, read-only (dy7.9.13).

`workflow.onboarding_correspondence_capture` derives the correspondence source's evidence from V2's own records and one
supplier document, `sent_listing.json` (its contract is that module's docstring: version, kind, both canaries,
`observed_at`, `complete`, `count` and entries of a message digest, a recipient digest and a date). Without a fresh
document the producer refuses and every request the correspondence source holds stays held. This is that supplier:

    python -m workflow.onboarding_sent_supplier --config /etc/catalyst/onboarding-supply/correspondence.json

Its own identity. It runs as `catalyst-supply-correspondence` (the producer's `inputs_uid`), a third identity beside the
producer (`catalyst-cust-correspondence`) and the publisher (`catalyst-source-correspondence`). It owns the producer's
`inputs` directory and the one file in it, and writes nothing else. The producer never holds a mailbox credential and
never writes its own inputs; the supplier holds the service mailbox's credential and writes no pin, no capture and no
receipt. It is a program of its own, not a management command: it opens no database connection and imports no model, so
the one credential it holds is all it holds. It does not read the application's `CATALYST_*` settings or secrets; its
host, mailbox login, credential file and directories are in the configuration file given as the one argument (a
`root`-owned file, as the publishers' are), and the Django settings the mail client reads are built from it:

    environment, host, user, password_file, folder, inputs   required (`folder` is the Sent folder's name)
    imap_port (default 993), allowed_hosts, user_sha256, denied_user_sha256, takeover, ca_file, test_host   optional

`environment`, `allowed_hosts`, `user_sha256`, `denied_user_sha256` and `takeover` are the application's own
`CATALYST_ENV`, `CATALYST_MAIL_ALLOWED_HOSTS`, `CATALYST_MAIL_USER_SHA256`, `CATALYST_MAIL_DENIED_USER_SHA256` and
`CATALYST_MAIL_TAKEOVER`, and are judged by the same rules (`config.guards.mail_allow_list_problems`): in the production
environment the host must be listed and the login must hash to the pin. The mailbox itself is reached by
`correspondence.imap.SentListingMailbox`, a narrow view over the application's own client, so the checks the application's
client applies hold here unchanged: implicit TLS with a verifying context (`ca_file` replaces the trust store for a synthetic server only, never disables verification), the
host judged by `config.guards.mail_host_allowed` for the declared kind (`supply_correspondence`, which may read the Sent
folder and send nothing) and the connected peer checked before the login. The password is read from `password_file`
(a systemd credential; which file is accepted is `workflow.onboarding_sources.read_credential`'s rule).

What it does. EXAMINE the Sent folder (read-only selection, keeping the EXISTS count), UID SEARCH all, UID FETCH of the
internal date and of the Message-ID and To header fields with BODY.PEEK in batches of 500, then UID SEARCH all again. It does
this through `correspondence.imap.SentListingMailbox`, a view of the client with only those three operations: no body fetch,
no store, no append, no expunge, and no public attribute that reaches the client. For each mail, one entry for each distinct
recipient of the To headers (a Cc or Bcc recipient is not listed; a mail whose To headers hold no text has no entry):
`message` is `message_digest` of the Message-ID header and `recipient` is `address_digest` of the address, both from
`workflow.onboarding_digests`, the module the producer imports as well, so the two cannot drift. The To headers are parsed as
written with `getaddresses(strict=False)` and no recipient is dropped: an element with no address, or a header with a
malformed part, is listed by a stable unkeyed digest of its text (`["unkeyed", <text>]`, the way the producer digests a
stored address it cannot key), and a malformed header is also listed by every address-looking token in it, so a mangled claim
to the case's own address still holds. An address with no identity key is digested the same unkeyed way. A mail with no
Message-ID, more than one, or one `message_key` cannot read is still listed, with `message` =
`receipts.digest(["unkeyed", "<UIDVALIDITY>:<UID>"])`, stable for that entry and matched by no record of ours, so it holds
as an unmatched Sent entry. A repeated (message, recipient) pair is one entry and the later date stands. `date` is the
server's internal date; `observed_at` is the time just before the first search, so a date after it (a server clock ahead of
ours) is lowered to `observed_at` (counted as `clamped`), never left to make the whole document malformed (the producer
refuses a date after `observed_at`).

The digests are pseudonymous, not anonymous: an unsalted SHA-256 of an address can be reversed by a dictionary of addresses.
Keyed digests are an owner decision (bead dy7.21.1); until it is made, the file's mode and group are its protection.

What it refuses, writing nothing (a previous file is left to age out, which makes the producer refuse it as stale after
180 seconds; nothing is truncated, and nothing is ever withdrawn or deleted):
- any failure of the mailbox: not configured, TLS refused, unreachable, peer refused, login refused, folder missing,
  protocol error;
- a listing that is not whole (`listing_incomplete`): the folder count, searches and per-batch answers must agree. Only proven
  arrivals allow one repeat, under the same login and deadline. An expunge, substitution or second change refuses;
- a document over 8 MiB (`workflow.onboarding_capture.INPUT_LIMIT`), `listing_too_large`;
- a read that is not whole in time (`deadline_exceeded`: 6 seconds in all, enforced before each command, as the socket's
  own timeout for each wait and while digesting, with one more connection wait of 5 inside the unit's 12), or a mail whose internal date it
  cannot read (`unreadable_entry`, naming the message's UID in the status line): a listing with a mail missing would claim
  to be complete.
It exits 0 after writing the file, 1 after a refusal and 2 when its configuration, credential or arguments are unreadable (a
bad `--config` value is never echoed). `--require-environment production`, which the production launcher passes, refuses any
other `environment`. It prints one JSON line of counts, a fixed code and `elapsed_ms`, and logs the same: never an address, a
Message-ID, a subject or a credential.

The login rate. After a refused login the next runs, inside a cool-down, end `auth_backoff` without connecting: 5 minutes,
doubling with each further refused login up to 1 hour, recorded as a time in one small file (`sent_supplier_backoff.json`)
in the supplier's own directory. A host that cannot be reached or trusted waits a fixed minute (`network_backoff`). A written
listing clears the cool-down. The provider's own limits are not known; this keeps a wrong or rotated credential from being
tried every cycle. At each run the supplier also removes its own stale `.observation-*` temporary files (older than a
minute, regular files of its own uid, in its own directory) that a killed run left behind.

The file is written as the producer's `read_protected` requires: a temporary file in the same directory, flushed and
fsynced, mode 0640, in the directory's group, then `os.replace`d (`workflow.onboarding_receipts.replace_json`, the writer of
every other protected document), so the producer reads the old file or the new one and never half of one. One link.
"""

import argparse
import json
import logging
import os
import re
import stat
import time
from datetime import UTC, datetime
from email import policy
from email.parser import Parser
from email.utils import getaddresses
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings

from config import guards, runtime
from correspondence.imap import (
    NETWORK_ERRORS,
    MailboxError,
    SentListingMailbox,
    classify,
)

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import INPUT_LIMIT
from .onboarding_digests import (
    CANARY_DIGEST,
    MESSAGE_CANARY_DIGEST,
    address_digest,
    message_digest,
)
from .onboarding_sources import read_credential

logger = logging.getLogger(__name__)

KIND = "supply_correspondence"  # the process kind declared to config.runtime and judged by config.guards.MAIL_KINDS
SENT_FILE = (
    "sent_listing.json"  # the producer's own name for it (a test holds the two equal)
)
IO_TIMEOUT = 5  # seconds for one network wait; the unit's own timeout is 12 and the whole read is bounded below
PASS_DEADLINE = 6  # seconds, monotonic, for the whole read: with one more network wait (IO_TIMEOUT) inside the unit's 12
# The login rate (dy7.9.13, acting CTO decision): after a refused login the supplier does not try again until a cool-down
# has passed, starting at AUTH_BASE seconds and doubling for each further refused login up to AUTH_CAP, so a wrong or
# rotated credential is not tried every cycle against the provider (whose own limits are not known). A failure to reach
# the host at all, or to trust it, waits FIXED_COOLDOWN. The state is one small file in the supplier's own directory.
STATE_FILE = "sent_supplier_backoff.json"
AUTH_BASE = 300
AUTH_CAP = 3600
FIXED_COOLDOWN = 60
COOLDOWN_CODES = frozenset({"unreachable", "tls_refused", "peer_refused"})
SWEEP_AGE = 60  # seconds: a temporary file this old is one a killed run left behind (runs of one unit never overlap)
REQUIRED = frozenset(
    {"environment", "host", "user", "password_file", "folder", "inputs"}
)
OPTIONAL = frozenset(
    {
        "imap_port",
        "allowed_hosts",
        "user_sha256",
        "denied_user_sha256",
        "takeover",
        "ca_file",
        "test_host",
    }
)
# The closed set of reasons the supplier ends with. MailboxClient's own codes are `MailboxError.code`.
REASONS = frozenset(
    {
        "not_configured",
        "tls_refused",
        "unreachable",
        "peer_refused",
        "auth_failed",
        "protocol_error",
        "folder_missing",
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
# The headers as written, parsed once: no policy decides what an address or an id is, and the compat32 parser is several
# times faster than the default policy's, which matters for a folder of tens of thousands of mails.
_RAW = Parser(policy=policy.compat32)
# One plain address, bare or with a plain display name: the only pair `getaddresses` can return for it is that address.
_PLAIN = r"[^\s<>,;:\"()\[\]\\@]+@[^\s<>,;:\"()\[\]\\@]+"
_SIMPLE = re.compile(
    rf"(?:[\w .'-]*?\s*<({_PLAIN})>|({_PLAIN}))", re.ASCII | re.IGNORECASE
)
_ADDRESS_LIKE = re.compile(r"[^\s<>,;:\"()\[\]\\]+@[^\s<>,;:\"()\[\]\\]+")


class Refused(Exception):
    """The listing could not be made whole: nothing is written. `code` is one of `REASONS`; `uid` (not sensitive) is the
    message a refusal is about, when there is one."""

    def __init__(self, code, uid=None):
        super().__init__(code)
        self.code = code if code in REASONS else "protocol_error"
        self.uid = uid if isinstance(uid, int) else None


# --- configuration -------------------------------------------------------------------------------------------------


def load_config(path):
    """The validated configuration. Raises ValueError, OSError, KeyError or TypeError for any fault; never prints a value.

    The file must be owned by the estate operator with no group-write or other access, as the publishers' are
    (`workflow.onboarding_sources.read_config`)."""
    conf = sources.read_config(Path(path))
    sources.require(isinstance(conf, dict))
    sources.require(REQUIRED <= set(conf) <= REQUIRED | OPTIONAL)
    for name in ("environment", "host", "user", "password_file", "folder", "inputs"):
        sources.require(isinstance(conf[name], str) and 0 < len(conf[name]) <= 1024)
    for name in ("user_sha256", "takeover", "ca_file", "test_host"):
        sources.require(isinstance(conf.get(name, ""), str))
    for name in ("allowed_hosts", "denied_user_sha256"):
        sources.require(
            isinstance(conf.get(name, []), list)
            and all(isinstance(item, str) for item in conf.get(name, []))
        )
    sources.require(type(conf.get("imap_port", 993)) is int)
    sources.require(0 < conf.get("imap_port", 993) < 65536)
    for name in ("password_file", "inputs"):
        sources.require(os.path.isabs(conf[name]))
    values = settings_values(conf, password="")
    # The application's own rules for these settings: an allow-listed host and a pinned login in a live environment,
    # digests that are digests, a denied login refused unless the swap value lifts the denial.
    named = SimpleNamespace(**values)
    sources.require(not guards.mail_allow_list_problems(named))
    # The host must be allowed for some kind before the credential is even read; the kind is judged again at use time.
    sources.require(
        guards.mail_host_allowed(
            named.CATALYST_ENV,
            named.CATALYST_MAIL_HOST,
            named.CATALYST_MAIL_TEST_HOST,
            named.CATALYST_MAIL_ALLOWED_HOSTS,
            guards.ANY_KIND,
            purpose="imap",
        )
    )
    sources.require(named.CATALYST_MAIL_TAKEOVER in ("", guards.MAIL_TAKEOVER_VALUE))
    return conf


def settings_values(conf, password):
    """The Django settings the mail client reads, from the configuration alone: never the application's own."""
    return {
        "CATALYST_ENV": conf["environment"],
        "CATALYST_MAIL_HOST": conf["host"],
        "CATALYST_MAIL_TEST_HOST": conf.get("test_host", ""),
        "CATALYST_MAIL_IMAP_PORT": conf.get("imap_port", 993),
        "CATALYST_MAIL_USER": conf["user"],
        "CATALYST_MAIL_PASSWORD": password,
        "CATALYST_MAIL_USER_SHA256": conf.get("user_sha256", ""),
        "CATALYST_MAIL_DENIED_USER_SHA256": list(conf.get("denied_user_sha256", [])),
        "CATALYST_MAIL_ALLOWED_HOSTS": list(conf.get("allowed_hosts", [])),
        "CATALYST_MAIL_CA_FILE": conf.get("ca_file", ""),
        "CATALYST_MAIL_TAKEOVER": conf.get("takeover", ""),
        "CATALYST_SEND_EVIDENCE_SOURCE": guards.SENT_FOLDER_SOURCE,
    }


def apply_settings(values):
    """Configure Django for this process from `settings_values`: no settings module, no apps, no database."""
    settings.configure(**values)


# --- the listing ---------------------------------------------------------------------------------------------------


_INTERNAL_DATE = re.compile(
    r'\s*"?\s*(\d{1,2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})\s*"?\s*'
)
_MONTHS = {
    name: number
    for number, name in enumerate(
        "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1
    )
}


def parse_internal_date(text):
    """An IMAP INTERNALDATE (`"13-Oct-2026 10:00:00 +0000"`) as unix seconds, or None when unreadable. The server's form is
    read directly (this runs once per mail); anything else is left to `strptime`, which is the reference for what it means."""
    try:
        found = _INTERNAL_DATE.fullmatch(text)
        if (
            found
            and found[2].lower() in _MONTHS
            and int(found[8]) < 24
            and int(found[9]) < 60
        ):
            day, month, year, hour, minute, second, sign, zone_h, zone_m = (
                found.groups()
            )
            moment = datetime(
                int(year),
                _MONTHS[month.lower()],
                int(day),
                int(hour),
                int(minute),
                int(second),
                tzinfo=UTC,
            )
            offset = (int(zone_h) * 3600 + int(zone_m) * 60) * (
                1 if sign == "+" else -1
            )
            return int(moment.timestamp()) - offset
        moment = datetime.strptime(
            text.strip().strip('"').strip(), "%d-%b-%Y %H:%M:%S %z"
        )
    except ValueError, AttributeError, TypeError, OverflowError:
        return None
    return int(moment.astimezone(UTC).timestamp())


def _unkeyed(validity, uid):
    return receipts.digest(["unkeyed", f"{validity}:{uid}"])


def _recipient(address):
    """The digest of one To address: `address_digest`, or, for text with no identity key, the digest the producer gives
    a stored address it cannot key (`workflow.onboarding_correspondence_capture._address`; a test holds the two equal)."""
    try:
        return address_digest(address)
    except ValueError, AttributeError:
        return receipts.digest(["unkeyed", str(address)])


def _text_digest(text):
    """The digest of text that is no address: the producer's own digest of a stored address it cannot key, as typed."""
    return receipts.digest(["unkeyed", str(text)])


def to_recipients(values):
    """The digests of every recipient the To header values claim, never fewer. The header is parsed as written (compat32)
    with `getaddresses(strict=False)`: on Python 3.14 the strict default returns one empty pair for a whole header that
    has a single malformed part (a missing comma, a semicolon), which would drop its valid recipients too, where
    `strict=False` keeps the valid ones and yields the broken part as an element with no address. A broken element is
    listed by a stable unkeyed digest of its text; a header that is malformed anywhere is also listed by the digest of its
    whole text and by every address-looking token in it (so `a@example.test b@example.test` still claims both). A header
    with no text claims nobody."""
    found = set()
    for value in values:
        text = " ".join(str(value).split())
        if not text:
            continue
        simple = _SIMPLE.fullmatch(text)
        if simple:
            found.add(_recipient(simple[1] or simple[2]))
            continue
        malformed = False
        for name, address in getaddresses([text], strict=False):
            if address:
                found.add(_recipient(address))
                malformed |= "@" not in address
            else:
                malformed = True
                if name:
                    found.add(_text_digest(name))
        if malformed:
            found.add(_text_digest(text))
            found |= {_recipient(token) for token in _ADDRESS_LIKE.findall(text)}
    return found


def mail_entries(raw, validity, uid):
    """`(message digest, [recipient digests], keyed)` of one mail's Message-ID and To header fields. No body is ever here."""
    try:
        headers = _RAW.parsestr(raw.decode("utf-8", errors="replace"), headersonly=True)
        # A malformed line or early separator can hide a later To in the payload.
        # Only the two requested fields and their continuations belong here.
        if (
            headers.defects
            or headers.get_payload()
            or headers.get_unixfrom()
            or any(name.lower() not in ("message-id", "to") for name in headers.keys())
        ):
            raise ValueError("invalid header fields")
        ids = headers.get_all("Message-ID", [])
        recipients = to_recipients(headers.get_all("To", []))
    except Exception:
        # Name only the unreadable message, never its text.
        raise Refused("unreadable_entry", uid) from None
    message, keyed = _unkeyed(validity, uid), False
    if len(ids) == 1:
        try:
            message, keyed = message_digest(str(ids[0])), True
        except ValueError, TypeError:
            pass
    return message, sorted(recipients), keyed


def build_document(fetched, validity, observed_at, deadline=None):
    """`(document, counts)` for the fetched mails: `{uid: (INTERNALDATE text, header fields)}`. Past `deadline` (monotonic)
    the pass is refused, not left to the unit's kill."""
    pairs = {}
    counts = {"mails": 0, "unkeyed": 0, "no_recipient": 0, "clamped": 0}
    for uid in sorted(fetched):
        if (
            deadline is not None
            and counts["mails"] % 256 == 0
            and time.monotonic() > deadline
        ):
            raise Refused("deadline_exceeded")
        date_text, raw = fetched[uid]
        date = parse_internal_date(date_text)
        if date is None or date < 1:
            raise Refused("unreadable_entry", uid)
        if date > observed_at:
            date, counts["clamped"] = observed_at, counts["clamped"] + 1
        message, recipients, keyed = mail_entries(raw, validity, uid)
        counts["mails"] += 1
        counts["unkeyed"] += not keyed
        counts["no_recipient"] += not recipients
        for recipient in recipients:
            pair = (message, recipient)
            if pair not in pairs or date > pairs[pair]:
                pairs[pair] = date
    entries = [
        {"message": message, "recipient": recipient, "date": date}
        for (message, recipient), date in sorted(pairs.items())
    ]
    document = {
        "version": 2,
        "kind": "sent_listing",
        "canary": CANARY_DIGEST,
        "message_canary": MESSAGE_CANARY_DIGEST,
        "observed_at": observed_at,
        "complete": True,
        "count": len(entries),
        "entries": entries,
    }
    return document, counts


def _counted_search(mailbox, uidnext, exists, required):
    """Require every previously observed message and the full population at EXAMINE."""
    found = mailbox.search_all()
    current = set(found)
    original = {uid for uid in current if uid < uidnext}
    if (
        len(current) != len(found)
        or len(original) != exists
        or not required <= original
    ):
        raise Refused("listing_incomplete")
    return current


def read_listing(folder, deadline=None):
    """Read a stable snapshot or refuse. UIDs need not be contiguous (RFC 9051 §2.3.1.1).

    At EXAMINE, every existing UID precedes UIDNEXT. Only additions at or above that boundary
    justify one rescan. It must account for everything already seen in the same UID namespace.
    """
    deadline = deadline if deadline is not None else time.monotonic() + PASS_DEADLINE
    try:
        with SentListingMailbox(
            io_timeout=IO_TIMEOUT,
            deadline=deadline,
            clock=lambda: time.monotonic(),
        ) as mailbox:
            validity, uidnext, exists = mailbox.examine(folder)
            observed_at = int(time.time())
            previous = set()
            for attempt in range(2):
                current = _counted_search(mailbox, uidnext, exists, previous)
                if len(current) == exists:
                    fetched = mailbox.fetch_listing(sorted(current))
                    if fetched.keys() != current:
                        raise Refused("listing_incomplete")
                    final = _counted_search(mailbox, uidnext, exists, current)
                    if final == current:
                        return fetched, validity, observed_at
                    current = final
                # Only growth since EXAMINE can reach here, before or after the fetch.
                if attempt:
                    break
                previous = current
                again, uidnext, exists = mailbox.examine(folder)
                if again != validity or exists != len(previous):
                    raise Refused("listing_incomplete")
    except Refused:
        raise
    except MailboxError as exc:
        raise Refused(exc.code) from None
    except NETWORK_ERRORS as exc:
        raise Refused(classify(exc).code) from None
    raise Refused("listing_incomplete")


def write_document(directory, document, *, deadline=None):
    """The listing as the producer reads it, atomically: refused, never truncated, when it is over the producer's limit."""
    size = len(json.dumps(document, separators=(",", ":"), sort_keys=True).encode())
    if deadline is not None and time.monotonic() >= deadline:
        raise Refused("deadline_exceeded")
    if size > INPUT_LIMIT:
        raise Refused("listing_too_large")
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            receipts.replace_json(fd, SENT_FILE, document)
    except OSError, ValueError:
        raise Refused("output_unwritable") from None
    return size


def supply(conf):
    """One listing pass under the settings already applied (`settings_values`) and the kind already declared. Returns the
    counts of what was written; raises Refused, having written nothing."""
    deadline = (
        time.monotonic() + PASS_DEADLINE
    )  # the whole pass: the read and the digesting both
    fetched, validity, observed_at = read_listing(conf["folder"], deadline)
    document, counts = build_document(fetched, validity, observed_at, deadline)
    size = write_document(conf["inputs"], document, deadline=deadline)
    return {**counts, "entries": document["count"], "bytes": size}


# --- the login rate, and the supplier's own temporary files -----------------------------------------------------------


def cooldown(code, count):
    """Seconds to wait after the `count`th failure in a row with `code`: 5 minutes doubling to 1 hour for a refused login,
    a fixed minute for a host that cannot be reached or trusted."""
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
        logger.warning("sent supplier: backoff state not written")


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
    """`supply` under the login rate: a pass inside a cool-down ends `auth_backoff` or `network_backoff` without connecting
    (and without changing the state, so the doubling counts only real attempts); a refused login starts or doubles the
    cool-down; a failure to reach or trust the host sets the fixed one; a pass that gets as far as the login and then
    refuses for another reason clears it; a written listing clears it."""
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
    line = {"role": "sent_supplier", "result": result, **counts}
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
        password = read_credential(conf["password_file"])
    except Exception as exc:
        # A fixed class name only: never a path, a value or a credential.
        logger.warning("sent supplier refused: configuration (%s)", type(exc).__name__)
        _say("refused", "not_configured", **elapsed())
        return 2
    try:
        apply_settings(settings_values(conf, password))
        runtime.declare_process(KIND)
        counts = run(conf)
    except Refused as exc:
        about = {} if exc.uid is None else {"uid": exc.uid}
        logger.warning("sent supplier refused: %s %s", exc.code, about or "")
        _say("refused", exc.code, **about, **elapsed())
        return 1
    except (
        Exception
    ) as exc:  # fail closed on anything unforeseen; the type only, never its text
        logger.warning("sent supplier refused: unexpected (%s)", type(exc).__name__)
        _say("refused", "unexpected", **elapsed())
        return 1
    logger.info(
        "sent listing written: entries=%d mails=%d unkeyed=%d no_recipient=%d clamped=%d swept=%d bytes=%d",
        counts["entries"],
        counts["mails"],
        counts["unkeyed"],
        counts["no_recipient"],
        counts["clamped"],
        counts["swept"],
        counts["bytes"],
    )
    _say("written", **counts, **elapsed())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
