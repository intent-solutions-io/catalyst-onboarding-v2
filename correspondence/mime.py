"""The bounded derivation pipeline (016 3.5; owner decision D-28, A-9). Pure functions, versioned.

Original MIME bytes are read into memory, digested and discarded; what is stored is a sanitized
**derivative** with its provenance (versions, truncation, omitted parts, redaction counts). Content-transfer
encodings and charsets are decoded before redaction, so an encoded confirmation link cannot slip past it.
HTML is reduced to text and never rendered; forwarded `message/rfc822` parts are reduced within the depth
cap; attachments are never opened (metadata only). No universal secret detection is promised.
"""

import hashlib
import html
import re
import unicodedata
from dataclasses import dataclass, field
from email import message_from_bytes
from email.policy import default as DEFAULT_POLICY
from email.utils import getaddresses
from html.parser import HTMLParser
from urllib.parse import unquote

from applications.links import CONFIRM_PATH, SETUP_PATH, WITHDRAW_PATH

# 2: one alternative of a multipart/alternative is kept, the plain text unless it is empty (9kg.120)
DERIVATION_VERSION = 2
# 2: P5 set-your-own-password links (5B.2); 3: withdrawal confirmation links (5B.3);
# 4: a plaintext welcome password quoted back in a reply (9kg.119)
# 5: a signing link or a signed-copy link quoted back in a reply (bbl.26)
REDACTION_VERSION = 5
MAX_DEPTH = 5
MAX_PARTS = 50
MAX_HEADERS = 200
MAX_DECODED_BYTES = 2_000_000
REDACTED = "[confirmation link removed]"
SIGNING_REDACTED = "[signing link removed]"
CREDENTIAL_REDACTED = "[credential removed]"
FILED_COPY_HEADER = "X-Catalyst-Filed-Copy"
# The confirmation path is CONFIRM_PATH and the P5 setup path SETUP_PATH, shared with config/redaction.py. A token may be wrapped across lines,
# including quoted continuations ("\n> "), so line breaks inside the token are part of the match.
_CONFIRM = re.compile(
    r"(?i)(?:"
    + "|".join(re.escape(p) for p in (CONFIRM_PATH, SETUP_PATH, WITHDRAW_PATH))
    + ")"
    + r"(?:[^\s\"'<>)\]]|\r?\n[> \t]*(?=[A-Za-z0-9_\-:.=%/]+[ \t]*(?:\r?\n|$)))+"
)
# bbl.26: the two paths of the signing host that carry a signer's own token: the signing page and the signed document.
# Both open that person's agreement without a session, for as long as the document exists. They are a kind of their own:
# their removal alone does not change what the staff clearance accepts (`reply_review.UNREMARKABLE`), so the line under a
# link has to stay as the person wrote it. A signer's token has 21 characters, so the pattern counts them. One line break
# may stand among them, and then the token has to end right after the last one: anything looser would let a short path in
# prose take the lines under it, a "Withdraw" included. What stands under a complete link is not touched. An HTML part
# can lose its line breaks and glue the next word to the link, so the rest of a link is the known path of the document
# and what follows a separator, never a bare word. Whatever is no token by this rule ends with its line.
_SIGNER_TOKEN_CHARS = 21
_SLASH = r"(?:/|%(?:25){0,9}2F)"  # still encoded when more than one mail gateway rewrote the link
_TOKEN_CHAR = r"[A-Za-z0-9_-]"
_LINK_CHAR = r"[^\s\"'<>)\]]"
_TOKEN_BREAK = r"[ \t\xa0]*(?:\r*\n[ \t\xa0>|]*){1,2}"  # quoted, after a trailing space (format=flowed), one blank line
_SIGNER_TOKEN = "|".join(
    [f"{_TOKEN_CHAR}{{{_SIGNER_TOKEN_CHARS}}}"]
    + [
        f"{_TOKEN_CHAR}{{{n}}}{_TOKEN_BREAK}{_TOKEN_CHAR}{{{_SIGNER_TOKEN_CHARS - n}}}(?!{_TOKEN_CHAR})"
        for n in range(_SIGNER_TOKEN_CHARS)
    ]
)
_LINK_REST = (  # the path of the signed document, then a query, a fragment or what a mail gateway appended
    rf"(?i:{_SLASH}envelopeItem{_SLASH}{_TOKEN_CHAR}+{_SLASH}download{_SLASH}signed)?(?:(?=[/?&#%]){_LINK_CHAR}+)?"
)
_SIGNING = re.compile(
    rf"(?i:{_SLASH}sign{_SLASH}|{_SLASH}api{_SLASH}files{_SLASH}token{_SLASH})"
    rf"(?:(?:{_SIGNER_TOKEN}){_LINK_REST}|{_LINK_CHAR}+)"
)
_MSGID = re.compile(r"<[^<>\s]+>")
# 9kg.119: a plaintext welcome password quoted back in a reply. Only the value is replaced; the label stays. The label
# is `initial|temporary [mailbox|email] password`, or a bare `Password` followed by a colon. The value is the single
# token after it: on the same line, glued to the label (a table cell leaves no separator), or after up to four line
# breaks with quote markers (the HTML part of the welcome puts the value alone on the next line), optionally inside
# markdown emphasis and behind one opening wrapper character (a quote, `<`, `(` or `[`). A no-break space counts as a
# space. A value is credential-shaped: 8 to 72 characters without white space, containing a letter and a digit (a bare
# label also needs a lower-case letter and an upper-case one, the classes `generate_password` guarantees), so prose
# such as "my password is not working" or "Change this password the first time you sign in" is never touched. Every
# repeat is bounded, so a long run of white space cannot make the match slow.
_SP = r"[ \t\xa0]"  # a space, a tab or a no-break space
_EMPH = r"[*_`]{0,4}"
_BREAKS = (
    r"(?:[ \t\xa0>]{0,20}\r?\n){0,4}[ \t\xa0>]{0,20}"  # up to four quoted line breaks
)
_WRAP = r"[\"'<(\[]?"  # one opening wrapper before the value
_TOKEN = r"[^\s*<>\"'`]"
_GAP = f"{_EMPH}{_SP}{{0,3}}:?{_SP}{{0,3}}{_EMPH}{_BREAKS}{_EMPH}{_WRAP}"
_VALUE = f"{_TOKEN}{{8,72}}(?!{_TOKEN})"


def _has(chars: str) -> str:
    return f"(?={_TOKEN}{{0,72}}{chars})"


_CREDENTIAL_LABELLED = re.compile(
    r"(?P<label>\b(?i:(?:initial|temporary)"
    + _SP
    + r"+(?:(?:mailbox|e-?mail)"
    + _SP
    + r"+)?password)"
    + _GAP
    + ")"
    + _has("[0-9]")
    + _has("[A-Za-z]")
    + _VALUE
)
_CREDENTIAL_BARE = re.compile(
    r"(?<![A-Za-z0-9])(?P<label>(?i:password)"
    + _EMPH
    + _SP
    + r"{0,3}:"
    + _SP
    + r"{0,3}"
    + _EMPH
    + _BREAKS
    + _EMPH
    + _WRAP
    + ")"
    + _has("[0-9]")
    + _has("[a-z]")
    + _has("[A-Z]")
    + _VALUE
)


@dataclass
class Derived:
    message_id: str = ""
    in_reply_to: list = field(default_factory=list)
    references: list = field(default_factory=list)
    from_addresses: list = field(default_factory=list)
    date_header: str = ""
    auto_markers: dict = field(default_factory=dict)
    is_bounce: bool = False
    embedded_message_ids: list = field(default_factory=list)
    filed_copy: str = ""
    authentication_results: list = field(default_factory=list)
    text: str = ""
    truncated: bool = False
    truncated_at_chars: int | None = None
    omitted_parts: list = field(default_factory=list)
    redactions: dict = field(default_factory=dict)
    attachments: list = field(default_factory=list)
    defects: int = 0
    dsn_status: str = ""  # the first per-recipient Status of a delivery-status report, for example 5.1.1
    dsn_final_recipient: str = ""
    # bgl.6: the decoded Subject, read only to find a first-generation `[CAT-...]` reference (association); never stored.
    subject: str = ""
    subject_complete: bool = False
    complete_plain_body: bool = False


class _Text(HTMLParser):
    """HTML to text: tags dropped, link targets kept as text so redaction sees them; nothing is rendered."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        for name, value in attrs:
            if name in ("href", "src") and value:
                self.out.append(f" <{value}> ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if tag in ("p", "br", "div", "li", "tr"):
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.out)


def redact_counts(text: str, *, normalize: bool = True) -> tuple[str, dict]:
    """Replace every confirmation-path URL (D-24) with a fixed marker: after decoding percent-encoding (also
    partial, such as %63onfirm) and HTML character references, and joining quoted-printable soft breaks, so
    encoded or wrapped forms are caught. The stored text is a derivative, so the normalized form is what is
    kept. Also replaces a plaintext welcome password quoted back in a reply (REDACTION_VERSION 4, 9kg.119): the
    value only, never the label; and a signing or signed-copy link (REDACTION_VERSION 5, bbl.26), as a kind of its own.
    Returns the text and the replacements by kind. `normalize=False` skips the
    decoding steps, for text that is already a decoded derivative: decoding it a second time would change text
    that holds no secret, and with it the digest that pins the stored text. Not a universal secret detector."""
    if normalize:
        text = re.sub(
            r"=\r?\n", "", text
        )  # a stray quoted-printable soft break left in decoded text
        text = html.unescape(unquote(text))
    text, links = _CONFIRM.subn(REDACTED, text)
    text, signing = _SIGNING.subn(SIGNING_REDACTED, text)
    text, labelled = _CREDENTIAL_LABELLED.subn(
        lambda match: match["label"] + CREDENTIAL_REDACTED, text
    )
    text, bare = _CREDENTIAL_BARE.subn(
        lambda match: match["label"] + CREDENTIAL_REDACTED, text
    )
    counts = {
        "confirmation_link": links,
        "signing_link": signing,
        "credential": labelled + bare,
    }
    return clean(text), {kind: n for kind, n in counts.items() if n}


_RESIDUAL = re.compile(
    r"(?i:pass(?:word|code))(?=[\s\S]{0,200}?(?<![A-Za-z0-9])(?=[A-Za-z0-9]*[0-9])(?=[A-Za-z0-9]*[a-z])"
    r"(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{12,72}(?![A-Za-z0-9]))"
)


def residual_suspect(text: str) -> bool:
    """9kg.119: text that, after the rules, still has a password or passcode label within about 200 characters
    before a mixed-case alphanumeric token of 12 to 72 characters. A pointer for the operator, never a rule."""
    return _RESIDUAL.search(text) is not None


def redact(text: str) -> tuple[str, int]:
    """The text with every secret replaced, and the number of confirmation links replaced (the count callers
    such as the outbound screen test). `redact_counts` gives every kind."""
    text, counts = redact_counts(text)
    return text, counts.get("confirmation_link", 0)


def clean(value: str) -> str:
    """PostgreSQL text and jsonb refuse NUL: escape it last, after every decoding step (a %00 decodes to NUL)."""
    return value.replace("\x00", "\\x00")


def redact_short(value: str) -> str:
    return redact(value)[0]


def sanitize_name(name: str) -> str:
    name = unicodedata.normalize("NFKC", name or "")
    return re.sub(r"[^\w.\- ]", "_", name)[:120]


def _decoded_text(part) -> str:
    try:
        content = part.get_content()
    except LookupError, UnicodeError, AssertionError, KeyError:
        payload = part.get_payload(decode=True) or b""
        content = payload[:MAX_DECODED_BYTES].decode("utf-8", errors="replace")
    if isinstance(content, bytes):
        content = content.decode("utf-8", errors="replace")
    return content[:MAX_DECODED_BYTES]


# 9kg.120: a plain part that only says "view this message in HTML" must not win over a long HTML body. The HTML text
# needs more than this many letters and digits, and the plain text fewer than one fifth of the HTML's, to be a stub.
STUB_HTML_MIN_ALNUM = 200
STUB_PLAIN_FRACTION = 5


def _body_types(part) -> set:
    """The content types of the text leaves of `part` that `_walk` would store as body text (an attachment is not
    body), including those of a forwarded message."""
    return {
        sub.get_content_type()
        for sub in part.walk()
        if not sub.is_multipart()
        and sub.get_content_type().startswith("text/")
        and sub.get_content_type() != "text/rfc822-headers"
        and (sub.get_content_disposition() or "").lower() != "attachment"
    }


def _alnum(chunks: list) -> int:
    return sum(ch.isalnum() for chunk in chunks for ch in chunk)


def _one_alternative(branches: list) -> list:
    """9kg.120 (DERIVATION_VERSION 2): the alternatives of a `multipart/alternative` carry one message, so the text
    of one is kept. A branch is plain when it holds `text/plain` and no `text/html`, HTML when it holds `text/html`,
    and otherwise other (`text/calendar`, `text/enriched`, ...). The plain branches' text is kept when it has
    content, unless it is a stub beside a long HTML body (see STUB_HTML_MIN_ALNUM); then the first HTML branch
    with text. With no plain content the first HTML branch with text; with neither, the other branches' text.
    Every branch was still walked, so attachments, omitted parts and bounce markers are recorded as before; only
    the second copy of the words is dropped (it would make every sentence occur twice)."""
    plain, html, other = [], [], []
    for sub, own in branches:
        types = _body_types(sub)
        if "text/html" in types:
            html.append(own)
        elif "text/plain" in types:
            plain.append(own)
        else:
            other.append(own)

    def has_content(chunks):
        return any(c.strip() for c in chunks)

    plain_pick = [c for own in plain for c in own]
    html_pick = next((own for own in html if has_content(own)), [])
    if has_content(plain_pick):
        if _alnum(html_pick) > STUB_HTML_MIN_ALNUM and _alnum(
            plain_pick
        ) * STUB_PLAIN_FRACTION < _alnum(html_pick):
            return html_pick
        return plain_pick
    if has_content(html_pick):
        return html_pick
    return [c for own in other for c in own]


def _walk(part, derived: Derived, chunks: list, depth: int, counter: list) -> None:
    counter[0] += 1
    if counter[0] > MAX_PARTS:
        if {"part": "remaining", "reason": "part_cap"} not in derived.omitted_parts:
            derived.omitted_parts.append({"part": "remaining", "reason": "part_cap"})
        return
    if depth > MAX_DEPTH:
        derived.omitted_parts.append({"part": "nested", "reason": "depth_cap"})
        return
    ctype = part.get_content_type()
    if ctype == "message/delivery-status":
        derived.is_bounce = True
        payload = part.get_payload()
        for block in payload if isinstance(payload, list) else []:
            status = str(block.get("Status", "")).strip()
            if status and not derived.dsn_status:
                derived.dsn_status = redact_short(status)[:16]
                recipient = (
                    str(block.get("Final-Recipient", "")).split(";", 1)[-1].strip()
                )
                derived.dsn_final_recipient = redact_short(recipient)[:320]
        return
    if (
        ctype == "message/rfc822"
    ):  # a forwarded or bounced original: its Message-ID, then its text, reduced
        payload = part.get_payload()
        inner = payload[0] if isinstance(payload, list) and payload else None
        if inner is not None:
            derived.embedded_message_ids += _MSGID.findall(
                str(inner.get("Message-ID", ""))
            )
            _walk(inner, derived, chunks, depth + 1, counter)
        return
    if part.is_multipart():
        if ctype == "multipart/alternative":
            branches: list = []
            try:
                for sub in part.get_payload():
                    own: list = []
                    branches.append(
                        (sub, own)
                    )  # before the walk: what a failing branch collected still counts
                    _walk(sub, derived, own, depth + 1, counter)
            finally:  # a broken later part must not lose the text already collected (as before this change)
                chunks.extend(_one_alternative(branches))
            return
        for sub in part.get_payload():
            _walk(sub, derived, chunks, depth + 1, counter)
        return
    if ctype == "text/rfc822-headers":
        headers = message_from_bytes(
            _decoded_text(part).encode(), policy=DEFAULT_POLICY
        )
        derived.embedded_message_ids += _MSGID.findall(
            str(headers.get("Message-ID", ""))
        )
        return
    disposition = (part.get_content_disposition() or "").lower()
    if disposition == "attachment" or not ctype.startswith("text/"):
        payload = part.get_payload(decode=True) or b""
        derived.attachments.append(
            {
                "name": sanitize_name(part.get_filename() or ""),
                "type": ctype,
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        )
        return
    text = _decoded_text(part)
    chunks.append(html_to_text(text) if ctype == "text/html" else text)


def derive(
    raw: bytes | None, *, max_text_chars: int, headers_only: bool = False
) -> Derived:
    derived = Derived()
    if raw is None:
        return derived
    message = message_from_bytes(raw, policy=DEFAULT_POLICY)
    derived.defects = len(message.defects)
    if len(message.keys()) > MAX_HEADERS:
        derived.omitted_parts.append({"part": "headers", "reason": "header_cap"})
    derived.message_id = clean(
        (_MSGID.findall(str(message.get("Message-ID", ""))) or [""])[0]
    )
    derived.in_reply_to = [
        clean(v)
        for v in _MSGID.findall(
            " ".join(str(v) for v in message.get_all("In-Reply-To", []))
        )
    ]
    derived.references = [
        clean(v)
        for v in _MSGID.findall(
            " ".join(str(v) for v in message.get_all("References", []))
        )
    ]
    derived.from_addresses = [
        clean(addr)
        for _, addr in getaddresses([str(v) for v in message.get_all("From", [])])
    ]
    senders = message.get_all("From", [])
    if len(senders) != 1 or getattr(senders[0], "defects", ()):
        derived.from_addresses = []
    derived.date_header = redact_short(str(message.get("Date", "")))[:200]
    subjects = message.get_all("Subject", [])
    subject = clean(str(subjects[0])) if subjects else ""
    derived.subject = subject[:998]
    derived.subject_complete = (
        len(subjects) <= 1 and len(subject) <= 998 and not headers_only
    )
    for name in (
        "Auto-Submitted",
        "Precedence",
        "X-Autoreply",
        "X-Autorespond",
        "List-Id",
        "List-Unsubscribe",
    ):
        if message.get(name) is not None:
            derived.auto_markers[name.lower()] = redact_short(str(message.get(name)))[
                :200
            ]
    if derived.defects:
        derived.omitted_parts.append(
            {"part": "message", "reason": "mime_defects", "count": derived.defects}
        )
    if (
        message.get_content_type() == "multipart/report"
        and "delivery-status" in str(message.get("Content-Type", "")).lower()
    ):
        derived.is_bounce = True
    derived.filed_copy = clean(str(message.get(FILED_COPY_HEADER, "")))[:200]
    derived.authentication_results = [
        clean(str(v)) for v in message.get_all("Authentication-Results", [])
    ][:51]
    if headers_only:
        derived.omitted_parts.append({"part": "body", "reason": "oversize"})
        return derived
    chunks: list = []
    try:
        _walk(message, derived, chunks, 0, [0])
    except IndexError, TypeError, ValueError, LookupError:
        derived.omitted_parts.append({"part": "body", "reason": "unparseable"})
    text, counts = redact_counts("\n".join(chunks))
    derived.redactions.update(counts)
    if len(text) > max_text_chars:
        text, derived.truncated, derived.truncated_at_chars = (
            text[:max_text_chars],
            True,
            max_text_chars,
        )
    derived.text = text
    if (
        message.get_content_type() == "text/plain"
        and not message.is_multipart()
        and not message.defects
    ):
        # Compare strict decoding of the full body with the stored derivative. MIME parts,
        # replacements, truncation and normalized-away content cannot establish this proof.
        payload = message.get_payload(decode=True)
        if payload is not None and len(payload) <= MAX_DECODED_BYTES:
            try:
                derived.complete_plain_body = (
                    payload.decode(message.get_content_charset() or "ascii") == text
                )
            except UnicodeError, LookupError:
                pass
    return derived


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()
