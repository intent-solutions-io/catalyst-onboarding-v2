"""The TLS-only IMAP client (016 B2 and A4; owner decisions D-28, M6). Synthetic only.

Implicit TLS (`imaplib.IMAP4_SSL`) with a verifying context (certificate chain and hostname; the trust store
may be replaced by CATALYST_MAIL_CA_FILE for synthetic servers, never disabled). There is no plaintext path.
The host must pass `config.guards`, and the connected peer is checked before LOGIN, so no credential can
reach a server other than the allowed one. Collection uses EXAMINE (read-only) and BODY.PEEK, so the
mailbox is never modified; APPEND is used only to file copies of accepted sends into a different folder.
Nothing here logs addresses, content or credentials, and imaplib's debug output is never enabled.
"""

import imaplib
import re
import ssl
import time

from django.conf import settings

from .transport import _host_allowed, mailbox_pinned, peer_allowed, tls_context


def classify(exc: BaseException) -> "MailboxError":
    """One mapping for every network-level failure the collector meets (TLS, socket, protocol)."""
    if isinstance(exc, MailboxError):
        return exc
    if isinstance(exc, ssl.SSLError):
        return MailboxError("tls_refused")
    if isinstance(exc, imaplib.IMAP4.abort) or isinstance(exc, OSError):
        return MailboxError("unreachable")
    return MailboxError("protocol_error")


NETWORK_ERRORS = (OSError, ssl.SSLError, imaplib.IMAP4.error)


class MailboxError(Exception):
    """A failure with a reason code: `auth_failed`, `tls_refused`, `unreachable`, `peer_refused`,
    `protocol_error`, `not_configured` or `folder_missing`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


_UIDVALIDITY = re.compile(rb"UIDVALIDITY (\d+)")
_UIDNEXT = re.compile(rb"UIDNEXT (\d+)")
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
_DATE = re.compile(rb'INTERNALDATE ("[^"]*")')
_FETCHED_UID = re.compile(rb"\bUID (\d+)")
_RESPONSE_START = re.compile(rb"\s*\d+ \(")
# dy7.9.13: what the supplier of the Sent listing asks for, and nothing more: the internal date and the Message-ID and To
# header fields. BODY.PEEK never sets a flag and never returns a body.
LISTING_ITEMS = "(INTERNALDATE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID TO)])"
LISTING_BATCH = 500  # UIDs asked for in one FETCH (about 100 bytes of header fields each: a 20,000-mail folder is 40 commands)


def _uid_set(uids: list[int]) -> str:
    """An IMAP UID set for ascending, distinct UIDs: runs become `a:b`, so a batch of consecutive UIDs stays short."""
    runs: list[list[int]] = []
    for uid in uids:
        if runs and uid == runs[-1][1] + 1:
            runs[-1][1] = uid
        else:
            runs.append([uid, uid])
    return ",".join(str(a) if a == b else f"{a}:{b}" for a, b in runs)


class MailboxClient:
    def __init__(self, timeout: float):
        host = settings.CATALYST_MAIL_HOST
        if not host or not _host_allowed("imap"):
            raise MailboxError("not_configured")
        if not settings.CATALYST_MAIL_USER or not mailbox_pinned():
            raise MailboxError(
                "not_configured"
            )  # IMAP selection needs the one authenticated, pinned session
        try:
            self.imap = imaplib.IMAP4_SSL(
                host,
                settings.CATALYST_MAIL_IMAP_PORT,
                ssl_context=tls_context(),
                timeout=timeout,
            )
        except ssl.SSLError:
            raise MailboxError("tls_refused") from None
        except OSError, imaplib.IMAP4.error:
            raise MailboxError("unreachable") from None
        try:
            if not peer_allowed(self.imap.sock.getpeername()[0], "imap"):
                raise MailboxError("peer_refused")
            try:
                self.imap.login(
                    settings.CATALYST_MAIL_USER, settings.CATALYST_MAIL_PASSWORD
                )
            except imaplib.IMAP4.abort:
                raise MailboxError(
                    "unreachable"
                ) from None  # a dropped connection is not a refused login
            except imaplib.IMAP4.error:
                raise MailboxError("auth_failed") from None
        except MailboxError:
            self.close()
            raise
        except OSError, imaplib.IMAP4.abort:
            self.close()
            raise MailboxError("unreachable") from None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        try:
            self.imap.logout()
        except OSError, imaplib.IMAP4.error, AttributeError:
            try:
                self.imap.shutdown()
            except OSError, AttributeError:
                pass

    def _ok(self, result):
        typ, data = result
        if typ != "OK":
            raise MailboxError("protocol_error")
        return data

    def examine(self, folder: str) -> tuple[int, int]:
        """Read-only selection. Returns (UIDVALIDITY, UIDNEXT)."""
        typ, _ = self.imap.select(f'"{folder}"', readonly=True)
        if typ != "OK":
            raise MailboxError("folder_missing")
        validity = self.imap.untagged_responses.get("UIDVALIDITY", [None])[-1]
        uidnext = self.imap.untagged_responses.get("UIDNEXT", [None])[-1]
        if validity is None or uidnext is None:
            raise MailboxError("protocol_error")
        return int(validity), int(uidnext)

    def examine_counted(self, folder: str) -> tuple[int, int, int]:
        """dy7.9.13: `examine`, and the EXISTS count the server reported with it: (UIDVALIDITY, UIDNEXT, EXISTS). A server
        that reports none is a protocol error, never a folder assumed empty."""
        validity, uidnext = self.examine(folder)
        exists = self.imap.untagged_responses.get("EXISTS", [None])[-1]
        if (
            exists is None
            or not str(
                exists.decode() if isinstance(exists, bytes) else exists
            ).isdigit()
        ):
            raise MailboxError("protocol_error")
        return (
            validity,
            uidnext,
            int(exists.decode() if isinstance(exists, bytes) else exists),
        )

    def uids_after(self, last_uid: int) -> list[int]:
        """UIDs strictly greater than `last_uid`, ascending. The server's answer to `n:*` is re-filtered here,
        because a range ending in `*` can return the highest UID even when it is below n."""
        data = self._ok(self.imap.uid("SEARCH", "UID", f"{last_uid + 1}:*"))
        return sorted(
            u for u in (int(x) for x in (data[0] or b"").split()) if u > last_uid
        )

    def meta(self, uid: int) -> tuple[int, str]:
        data = self._ok(self.imap.uid("FETCH", str(uid), "(RFC822.SIZE INTERNALDATE)"))
        line = b" ".join(d if isinstance(d, bytes) else d[0] for d in data if d)
        size, date = _SIZE.search(line), _DATE.search(line)
        if size is None:
            raise MailboxError("protocol_error")
        return int(size.group(1)), (
            date.group(1).decode(errors="replace") if date else ""
        )

    def _literal(self, uid: int, item: str) -> bytes:
        data = self._ok(self.imap.uid("FETCH", str(uid), f"({item})"))
        for part in data:
            if isinstance(part, tuple) and len(part) == 2:
                return part[1]
        raise MailboxError("protocol_error")

    def fetch(self, uid: int) -> bytes:
        return self._literal(uid, "BODY.PEEK[]")

    def fetch_headers(self, uid: int) -> bytes:
        return self._literal(uid, "BODY.PEEK[HEADER]")

    def fetch_listing(self, uids: list[int]) -> dict[int, tuple[str, bytes]]:
        """dy7.9.13: for each UID, `(INTERNALDATE as the server wrote it, the Message-ID and To header fields)`, fetched in
        batches of UID sets with BODY.PEEK[HEADER.FIELDS (MESSAGE-ID TO)]. Never a body, never a flag change. A UID the
        server no longer has (expunged since the search) is absent from the answer."""
        found: dict[int, tuple[str, bytes]] = {}
        ordered = sorted(set(uids))
        for start in range(0, len(ordered), LISTING_BATCH):
            data = self._ok(
                self.imap.uid(
                    "FETCH",
                    _uid_set(ordered[start : start + LISTING_BATCH]),
                    LISTING_ITEMS,
                )
            )
            # One response per message: a (prefix, literal) pair then the rest of the line, or a line with no literal.
            responses: list[list] = []
            for part in data:
                if isinstance(part, tuple) and len(part) == 2:
                    responses.append([part[0], part[1]])
                elif isinstance(part, bytes) and part.strip(b" )"):
                    if _RESPONSE_START.match(part) or not responses:
                        responses.append([part, b""])
                    else:
                        responses[-1][0] += b" " + part
            for prefix, literal in responses:
                uid, date = _FETCHED_UID.search(prefix), _DATE.search(prefix)
                if uid is None or date is None:
                    if literal:
                        raise MailboxError("protocol_error")
                    continue  # an unsolicited update (flags and the like) that is no answer to this FETCH
                found[int(uid.group(1))] = (
                    date.group(1).decode(errors="replace"),
                    literal,
                )
        return found

    def search_message_id(self, folder: str, message_id: str) -> list[int]:
        self.examine(folder)
        data = self._ok(
            self.imap.uid("SEARCH", "HEADER", "Message-ID", f'"{message_id}"')
        )
        return [int(x) for x in (data[0] or b"").split()]

    def uids_since(self, date: str) -> list[int]:
        """UIDs of the messages whose internal date is on or after `date` (`dd-Mon-yyyy`), in the selected folder
        (RFC 9051 SINCE: a calendar day; the Sent reader, 9kg.49)."""
        data = self._ok(self.imap.uid("SEARCH", "SINCE", date))
        return sorted(int(x) for x in (data[0] or b"").split())

    def append(self, folder: str, data: bytes) -> None:
        self._ok(self.imap.append(f'"{folder}"', None, None, data))

    def select(self, folder: str) -> int:
        """Writable selection (asa: deleting an erased person's copies)."""
        typ, _ = self.imap.select(f'"{folder}"')
        if typ != "OK":
            raise MailboxError("folder_missing")

        validity = self.imap.untagged_responses.get("UIDVALIDITY", [None])[-1]
        if validity is None:
            raise MailboxError("protocol_error")
        return int(validity)

    def uids_between(self, first: int, last: int) -> list[int]:
        """An inclusive, bounded UID range; an empty interval needs no mailbox search."""
        if first > last:
            return []
        data = self._ok(self.imap.uid("SEARCH", "UID", f"{first}:{last}"))
        return sorted(
            {
                uid
                for token in (data[0] or b"").split()
                if first <= (uid := int(token)) <= last
            }
        )

    def contains_uid(self, uid: int) -> bool:
        return bool(self.uids_between(uid, uid))

    def require_scoped_expunge(self) -> None:
        capabilities = set(b" ".join(self._ok(self.imap.capability())).upper().split())
        if not capabilities.intersection({b"UIDPLUS", b"IMAP4REV2"}):
            raise MailboxError("scoped_expunge_unavailable")

    def delete_uids(self, uids: list[int]) -> None:
        """asa: flag exactly these UIDs \\Deleted in the selected folder and expunge exactly them (RFC 4315 UID
        EXPUNGE), so a message someone else flagged is never removed with them."""
        if not uids:
            return
        uid_set = ",".join(str(u) for u in sorted(uids))
        self._ok(self.imap.uid("STORE", uid_set, "+FLAGS.SILENT", "(\\Deleted)"))
        self._ok(self.imap.uid("EXPUNGE", uid_set))


class ReadOnlyMailbox:
    """9kg.49 (security review): the Sent reader's view of the client, read-only by construction: no `append`, no
    STORE, no writable SELECT. Commands available: EXAMINE, UID SEARCH, UID FETCH (sizes, dates, BODY.PEEK) and LOGOUT,
    after the client's own CAPABILITY and LOGIN. The Sent listing's supplier (dy7.9.13) has a narrower view of its own,
    `SentListingMailbox`."""

    def __init__(self, timeout: float):
        self._client = MailboxClient(timeout=timeout)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._client.close()

    def examine(self, folder: str):
        return self._client.examine(folder)

    def uids_after(self, last_uid: int):
        return self._client.uids_after(last_uid)

    def uids_since(self, date: str):
        return self._client.uids_since(date)

    def search_message_id(self, folder: str, message_id: str):
        return self._client.search_message_id(folder, message_id)

    def meta(self, uid: int):
        return self._client.meta(uid)

    def fetch(self, uid: int):
        return self._client.fetch(uid)


class SentListingMailbox:
    """dy7.9.13: the Sent-listing supplier's view of the client, narrower than `ReadOnlyMailbox`: only EXAMINE (with its
    EXISTS count), one UID SEARCH of every UID, and UID FETCH of the internal date and the Message-ID and To header fields
    (BODY.PEEK). No body fetch, no size or date search, no store, append or expunge, and no public attribute that reaches
    the client (it is name-mangled and slotted: a reader cannot ask it for anything but these three).

    Every network wait is bounded by one monotonic `deadline` (read from `clock`): before each command the socket's own
    timeout is set to the smaller of `io_timeout` and what is left, so a server that stalls cannot hold a pass past it,
    and a command that returns after it is refused as `deadline_exceeded`, never accepted late. The connection and login
    waits are bounded by `io_timeout` each (the unit's own timeout is the backstop for those)."""

    __slots__ = ("__client", "__io", "__deadline", "__clock", "__bound")

    def __init__(self, io_timeout: float, deadline: float, clock=time.monotonic):
        self.__io, self.__deadline, self.__clock, self.__bound = (
            io_timeout,
            deadline,
            clock,
            False,
        )
        self.__client = MailboxClient(timeout=io_timeout)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.__client.close()

    def __run(self, call, *args):
        remaining = self.__deadline - self.__clock()
        if remaining <= 0:
            raise MailboxError("deadline_exceeded")
        self.__bound = remaining < self.__io
        try:
            self.__client.imap.sock.settimeout(min(self.__io, remaining))
            result = call(*args)
        except OSError, imaplib.IMAP4.error:
            if self.__bound and self.__clock() >= self.__deadline - 0.05:
                raise MailboxError("deadline_exceeded") from None
            raise
        if self.__clock() > self.__deadline:
            raise MailboxError("deadline_exceeded")
        return result

    def examine(self, folder: str) -> tuple[int, int, int]:
        """(UIDVALIDITY, UIDNEXT, EXISTS) of the folder, selected read-only."""
        return self.__run(self.__client.examine_counted, folder)

    def search_all(self) -> list[int]:
        """Every UID of the selected folder, ascending."""
        return self.__run(self.__client.uids_after, 0)

    def fetch_listing(self, uids: list[int]) -> dict[int, tuple[str, bytes]]:
        """`{uid: (INTERNALDATE, header fields)}` for `uids`, one FETCH per batch of `LISTING_BATCH`."""
        found: dict[int, tuple[str, bytes]] = {}
        ordered = sorted(set(uids))
        for start in range(0, len(ordered), LISTING_BATCH):
            found.update(
                self.__run(
                    self.__client.fetch_listing, ordered[start : start + LISTING_BATCH]
                )
            )
        return found
