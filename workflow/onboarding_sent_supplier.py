"""The correspondence source's supplier: the service mailbox's Sent-folder listing, read-only (dy7.9.13).

`workflow.onboarding_correspondence_capture` derives the correspondence source's evidence from V2's own records and one
supplier document, `sent_listing.json` (its contract is that module's docstring: version, kind, both canaries,
`observed_at`, `complete`, `count` and entries of a message digest, a recipient digest and a date). Without a fresh
document the producer refuses and every request the correspondence source holds stays held. This is that supplier:

    python -m workflow.onboarding_sent_supplier --config /etc/catalyst/onboarding-source/correspondence-supply.json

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
`correspondence.imap.ReadOnlyMailbox`, so the checks the application's client applies hold here unchanged: implicit TLS
with a verifying context (`ca_file` replaces the trust store for a synthetic server only, never disables verification), the
host judged by `config.guards.mail_host_allowed` for the declared kind (`supply_correspondence`, which may read the Sent
folder and send nothing) and the connected peer checked before the login. The password is read from `password_file`
(a systemd credential, a regular file of the supplier's own with no group or other access).

What it does. EXAMINE the Sent folder (read-only selection), UID SEARCH all, then UID FETCH of the internal date and of the
Message-ID and To header fields with BODY.PEEK, in batches. It never fetches a body, never stores or flags a message, never
appends and never expunges. For each mail, one entry for each distinct address of the To header (a Cc or Bcc recipient is
not listed; a mail with no To address has no entry): `message` is `message_digest` of the Message-ID header and `recipient`
is `address_digest` of the address, both from `workflow.onboarding_digests`, the module the producer imports as well, so
the two cannot drift; an address with no identity key is digested the way the producer digests a stored one it cannot key
(`["unkeyed", <address>]`). A mail with no Message-ID, more than one, or one `message_key` cannot read is still listed, with
`message` = `receipts.digest(["unkeyed", "<UIDVALIDITY>:<UID>"])`, stable for that entry and matched by no record of
ours, so it holds as an unmatched Sent entry. A repeated (message, recipient) pair is one entry and the later date stands.
`date` is the server's internal date; `observed_at` is the time just before the search, so a date after it (a mail that
arrived during the read, or a server clock ahead of ours) is lowered to `observed_at` (counted), never left to make the
whole document malformed (the producer refuses a date after `observed_at`).

What it refuses, writing nothing (a previous file is left to age out, which makes the producer refuse it as stale after
180 seconds; nothing is truncated, and nothing is ever withdrawn or deleted):
- any failure of the mailbox: not configured, TLS refused, unreachable, peer refused, login refused, folder missing,
  protocol error;
- a document over 8 MiB (`workflow.onboarding_capture.INPUT_LIMIT`), `listing_too_large`;
- a read that is not whole in time (`deadline_exceeded`, 6 seconds of the unit's 12, with one more network wait of 5
  inside it), or a mail whose internal date it cannot read (`unreadable_entry`): a listing with a mail missing would
  claim to be complete.
It exits 0 after writing the file, 1 after a refusal and 2 when its configuration or credential is unreadable. It prints one
JSON line of counts and a fixed code, and logs the same: never an address, a Message-ID, a subject or a credential.

The file is written as the producer's `read_protected` requires: a temporary file in the same directory, flushed and
fsynced, mode 0640, in the directory's group, then `os.replace`d (`workflow.onboarding_receipts.replace_json`, the writer of
every other protected document), so the producer reads the old file or the new one and never half of one. One link.
"""

import argparse
import json
import logging
import os
import stat
import time
from datetime import UTC, datetime
from email import policy
from email.parser import BytesHeaderParser
from email.utils import getaddresses
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings

from config import guards, runtime
from correspondence.imap import NETWORK_ERRORS, MailboxError, ReadOnlyMailbox, classify

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import INPUT_LIMIT
from .onboarding_digests import (
    CANARY_DIGEST,
    MESSAGE_CANARY_DIGEST,
    address_digest,
    message_digest,
)

logger = logging.getLogger(__name__)

KIND = "supply_correspondence"  # the process kind declared to config.runtime and judged by config.guards.MAIL_KINDS
SENT_FILE = (
    "sent_listing.json"  # the producer's own name for it (a test holds the two equal)
)
IO_TIMEOUT = 5  # seconds for one network wait; the unit's own timeout is 12 and the whole read is bounded below
PASS_DEADLINE = 6  # seconds, monotonic, for the whole read: with one more network wait (IO_TIMEOUT) inside the unit's 12
FETCH_BATCH = 100
CREDENTIAL_LIMIT = 4096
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
        "output_unwritable",
        "unexpected",
    }
)
_PARSER = BytesHeaderParser(policy=policy.default)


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


def read_credential(path):
    """The mailbox password: one line of a regular file of the supplier's own that no other user can read."""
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


# --- the listing ---------------------------------------------------------------------------------------------------


def parse_internal_date(text):
    """An IMAP INTERNALDATE (`"13-Oct-2026 10:00:00 +0000"`) as unix seconds, or None when unreadable."""
    try:
        moment = datetime.strptime(
            text.strip().strip('"').strip(), "%d-%b-%Y %H:%M:%S %z"
        )
    except ValueError, AttributeError:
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


def mail_entries(raw, validity, uid):
    """`(message digest, [recipient digests], keyed)` of one mail's Message-ID and To header fields. No body is ever here."""
    try:
        parsed = _PARSER.parsebytes(raw)
        ids = parsed.get_all("Message-ID", [])
        recipients = getaddresses([str(h) for h in parsed.get_all("To", [])])
    except Exception:
        # The parser records a defect rather than raise, so this is not expected; a mail that cannot be read at all would be
        # a gap in a listing that claims to be whole, so it refuses the pass instead.
        raise Refused("unreadable_entry") from None
    message, keyed = _unkeyed(validity, uid), False
    if len(ids) == 1:
        try:
            message, keyed = message_digest(str(ids[0])), True
        except ValueError, TypeError:
            pass
    return (
        message,
        sorted({_recipient(address) for _, address in recipients if address}),
        keyed,
    )


def build_document(fetched, validity, observed_at):
    """`(document, counts)` for the fetched mails: `{uid: (INTERNALDATE text, header fields)}`."""
    pairs = {}
    counts = {"mails": 0, "unkeyed": 0, "no_recipient": 0, "clamped": 0}
    for uid in sorted(fetched):
        date_text, raw = fetched[uid]
        date = parse_internal_date(date_text)
        if date is None or date < 1:
            raise Refused("unreadable_entry")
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
        "version": 1,
        "kind": "sent_listing",
        "canary": CANARY_DIGEST,
        "message_canary": MESSAGE_CANARY_DIGEST,
        "observed_at": observed_at,
        "complete": True,
        "count": len(entries),
        "entries": entries,
    }
    return document, counts


def read_listing(folder):
    """`(fetched, validity, observed_at)` of the whole Sent folder, through the read-only mailbox view, or Refused."""
    deadline = time.monotonic() + PASS_DEADLINE
    try:
        with ReadOnlyMailbox(timeout=IO_TIMEOUT) as mailbox:
            validity, _ = mailbox.examine(folder)
            # The time just before the search: a mail that arrives during the read is dated after it and lowered to it.
            observed_at = int(time.time())
            uids = mailbox.uids_after(0)
            fetched = {}
            for start in range(0, len(uids), FETCH_BATCH):
                if time.monotonic() > deadline:
                    raise Refused("deadline_exceeded")
                fetched.update(mailbox.fetch_listing(uids[start : start + FETCH_BATCH]))
    except Refused:
        raise
    except MailboxError as exc:
        raise Refused(exc.code) from None
    except NETWORK_ERRORS as exc:
        raise Refused(classify(exc).code) from None
    return fetched, validity, observed_at


def write_document(directory, document):
    """The listing as the producer reads it, atomically: refused, never truncated, when it is over the producer's limit."""
    size = len(json.dumps(document, separators=(",", ":"), sort_keys=True).encode())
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
    fetched, validity, observed_at = read_listing(conf["folder"])
    document, counts = build_document(fetched, validity, observed_at)
    size = write_document(conf["inputs"], document)
    return {**counts, "entries": document["count"], "bytes": size}


# --- the command ---------------------------------------------------------------------------------------------------


def _say(result, code=None, **counts):
    line = {"role": "sent_supplier", "result": result, **counts}
    if code:
        line["reason"] = code
    print(json.dumps(line, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        conf = load_config(args.config)
        password = read_credential(conf["password_file"])
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        # A fixed class name only: never a path, a value or a credential.
        logger.warning("sent supplier refused: configuration (%s)", type(exc).__name__)
        _say("refused", "not_configured")
        return 2
    apply_settings(settings_values(conf, password))
    runtime.declare_process(KIND)
    try:
        counts = supply(conf)
    except Refused as exc:
        logger.warning("sent supplier refused: %s", exc.code)
        _say("refused", exc.code)
        return 1
    except (
        Exception
    ) as exc:  # fail closed on anything unforeseen; the type only, never its text
        logger.warning("sent supplier refused: unexpected (%s)", type(exc).__name__)
        _say("refused", "unexpected")
        return 1
    logger.info(
        "sent listing written: entries=%d mails=%d unkeyed=%d no_recipient=%d clamped=%d bytes=%d",
        counts["entries"],
        counts["mails"],
        counts["unkeyed"],
        counts["no_recipient"],
        counts["clamped"],
        counts["bytes"],
    )
    _say("written", **counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
