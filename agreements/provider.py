"""The hardened Documenso client (021 sections 5, 6 and 10; 4B.1). Synthetic only: the provider is the local fake.

Every exchange:

- goes to `CATALYST_AGREEMENT_PROVIDER_URL`'s host, connected at the pinned address and nowhere else; the connected
  peer is checked before TLS (a resolver can never redirect it);
- verifies TLS against the configured trust store (verification is never switched off);
- follows no redirect, caps the response size and bounds the whole exchange with one deadline;
- authenticates with the API key in `Authorization` (the installed version's documented scheme, 021 section 15),
  which never appears in an error, a log line or `repr`.

Errors carry whether the request may have reached the provider (`sent`). For a write that matters: before sending,
or on a 429 or a definite 4xx, the provider did not act; anything else after sending (a timeout, a reset, a 5xx, a
redirect, an unreadable 2xx) is an **unknown** outcome, reconciled and never retried blindly (021 section 5).

Responses are parsed into an allowlist (`Envelope`, `Recipient`). Signing tokens and signing links, which the
installed version returns from `envelope/use`, `envelope/distribute` and envelope reads, are dropped here and never
reach a record, a log or a screen (021 section 6, TEST-P4-24). Three readers are the exceptions, each for one purpose
and each kept out of records: `signing_token` (bgl.8) hands the applicant's token to the service-sent link mail
(`signing_mail`, under CATALYST_AGREEMENT_DISTRIBUTION "service"), `signed_copy` (bbl.26) hands the same person's
download path for the completed document to their copy mail (`signed_copy`), and `read_fields` (bgl.8) hands the typed
details of a completed envelope to the read-back (`details`).
"""

import http.client
import ipaddress
import json
import math
import re
import socket
import ssl
import threading
import time
import uuid
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import quote, urlencode, urlsplit

from django.conf import settings

USER_AGENT = "catalyst-onboarding/agreements"
ENVELOPE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
STATUSES = (
    "DRAFT",
    "PENDING",
    "COMPLETED",
    "REJECTED",
    "CANCELLED",
)  # anything else reads as UNKNOWN
SIGNING = ("NOT_SIGNED", "SIGNED", "REJECTED")
ROLES = ("CC", "SIGNER", "VIEWER", "APPROVER", "ASSISTANT")
# D-41: the provider's own email, per envelope (`emailSettings`, installed v2.20.0). Every setting keeps the
# provider's default except `documentDeleted`, which is suppressed, so a protective cancel never mails the applicant.
# The signing request and the completed copy (P4-D-14) stay on. Under `distributionMethod: NONE` the installed version
# mails no recipient whatever these say, so the service sends both itself (`signing_mail`, `signed_copy`). Sent whole on
# create and distribute, so a later call can never fall back to the all-true default. Whether the installation honours it is NOT VERIFIED until an authorized canary (D-41).
EMAIL_SETTINGS = MappingProxyType(
    {
        "recipientSigningRequest": True,
        "recipientRemoved": True,
        "recipientSigned": True,
        "documentPending": True,
        "documentCompleted": True,
        "documentDeleted": False,
        "ownerDocumentCompleted": True,
        "ownerRecipientExpired": True,
        "ownerDocumentCreated": True,
    }
)
CANCEL_REASON = "This agreement request was withdrawn."  # fixed and generic: never staff notes (D-41)
UNKNOWN_STATUSES = (408,)  # a timeout reply: the provider may still act


class ProviderError(Exception):
    """`code` is a reason code; `sent` says whether the request may have reached the provider."""

    def __init__(
        self,
        code: str,
        *,
        sent: bool,
        status: int | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(code)
        self.code, self.sent, self.status, self.retry_after = (
            code,
            sent,
            status,
            retry_after,
        )

    @property
    def unknown(self) -> bool:
        """For a write: the provider may have acted, so the outcome is unknown."""
        if not self.sent:
            return False
        if self.status is None or self.status in UNKNOWN_STATUSES:
            return True
        return not (
            400 <= self.status < 500
        )  # 3xx, 5xx: unknown; 4xx (429 included): the provider did not act

    def __repr__(self):
        return f"ProviderError({self.code!r}, sent={self.sent}, status={self.status})"


@dataclass(frozen=True)
class Recipient:
    email: str
    role: str
    signing_order: int | None
    signing_status: str
    expired: bool = False
    id: int | None = (
        None  # the provider's recipient id (not personal): what a typed field's `recipientId` names (bgl.8)
    )


@dataclass(frozen=True)
class TypedField:
    """One inserted TEXT or DROPDOWN field of an envelope with what the recipient typed or chose (bgl.8; 034 row 32).
    Personal data: returned only by `read_fields`, for the details read-back, and never logged or stored raw. Positions
    are the provider's page percentages; a chosen dropdown option arrives as the field's `customText`."""

    recipient_id: int | None
    kind: str  # "TEXT" or "DROPDOWN"
    page: int
    x: float
    y: float
    text: str

    def __repr__(self):  # never the text
        return f"TypedField({self.kind}, page={self.page}, x={self.x}, y={self.y})"


TYPED_KINDS = ("TEXT", "DROPDOWN")
MAX_FIELDS = 100
MAX_FIELD_TEXT = 500
TOKEN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
RETURN_PATH = "/signing/return/"  # agreements.views.signing_return (034 row 29); the provider redirects here after signing


def return_url() -> str:
    return f"{settings.CATALYST_PUBLIC_BASE_URL}{RETURN_PATH}"


def distribution() -> str:
    """bgl.8: `EMAIL` (the provider mails the signing request) or `NONE` (the service mails it: `signing_mail`)."""
    return "NONE" if settings.CATALYST_AGREEMENT_DISTRIBUTION == "service" else "EMAIL"


@dataclass(frozen=True)
class Envelope:
    id: str
    external_id: str
    status: str
    template_number: int | None
    type: str
    recipients: tuple
    created_at: str = ""
    items: tuple = ()  # the envelope's item ids (validated), for custody
    distribution: str = ""
    document_number: int | None = (
        None  # only the validated number used by recipient completion
    )


@dataclass(frozen=True)
class Response:
    status: int
    content_type: str
    body: bytes


def configured() -> bool:
    return bool(settings.CATALYST_AGREEMENT_PROVIDER_URL)


def legacy_binding(envelope_id: str) -> dict:
    """An exact operator-reviewed handover binding; never infer ownership from a 404.

    The production map is digest-bound and populated from the frozen source. The legacy
    writer must be stopped before the map is activated. Creates and reconciliation listings
    always use the distinct V2 account, even while adopted envelopes are being drained.
    """
    return getattr(settings, "CATALYST_AGREEMENT_LEGACY_ENVELOPES", {}).get(
        envelope_id, {}
    )


def legacy_owned(envelope_id: str, external_key: str) -> bool:
    binding = legacy_binding(envelope_id)
    return bool(binding and binding.get("external_key") == external_key)


def credential(envelope_id: str = "") -> str:
    if legacy_binding(envelope_id):
        token = getattr(settings, "CATALYST_AGREEMENT_LEGACY_TOKEN", "")
        if not token:
            raise ProviderError("legacy_credential_missing", sent=False)
        return token
    return settings.CATALYST_AGREEMENT_PROVIDER_TOKEN


def _target():
    url = settings.CATALYST_AGREEMENT_PROVIDER_URL
    if not url:
        raise ProviderError("provider_not_configured", sent=False)
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.query or parts.fragment:
        raise ProviderError("provider_url_invalid", sent=False)
    address = settings.CATALYST_AGREEMENT_PROVIDER_ADDRESS
    try:
        loopback = ipaddress.ip_address(address).is_loopback
    except ValueError:
        loopback = False
    from config import parity

    if parity.enabled(settings):
        if parity.endpoint_problems(
            settings,
            "CATALYST_AGREEMENT_PROVIDER_URL",
            pinned="CATALYST_AGREEMENT_PROVIDER_ADDRESS",
            trust="CATALYST_AGREEMENT_PROVIDER_CA_FILE",
        ):
            raise ProviderError("provider_target_not_approved", sent=False)
    elif not loopback:  # synthetic P4 talks to a local fake only
        raise ProviderError("provider_address_not_pinned", sent=False)
    if not settings.CATALYST_AGREEMENT_PROVIDER_CA_FILE:
        raise ProviderError(
            "provider_trust_store_missing", sent=False
        )  # never the system store, never SSL_CERT_* vars
    return parts.hostname, parts.port or 443, parts.path.rstrip("/"), address


def _tls_context():
    context = ssl.create_default_context(
        cafile=settings.CATALYST_AGREEMENT_PROVIDER_CA_FILE
    )
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def exchange(
    method: str,
    path: str,
    *,
    query: dict | None = None,
    body: bytes | None = None,
    content_type: str = "",
    recipient_route: bool = False,
    owner_envelope: str = "",
) -> Response:
    """One bounded HTTPS exchange. Raises ProviderError for anything but a 2xx or a 4xx response with a body.

    `recipient_route` (bgl.9, the countersignature): `path` is from the host's root, not under the API base, and the
    request carries no API key; it sends the instance's own `Origin` instead, the check the installed version applies
    to a token-authenticated mutation. The credential is the recipient token in the body."""
    token = credential(owner_envelope) if not recipient_route else ""
    host, port, base, address = _target()
    if recipient_route:
        base = ""
    deadline = time.monotonic() + settings.CATALYST_AGREEMENT_DEADLINE_SECONDS
    sent = False
    raw, response, watchdog, expired, live = None, None, None, threading.Event(), {}

    def remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise ProviderError("deadline_exceeded", sent=sent)
        return left

    def expire():
        expired.set()
        try:
            live["sock"].shutdown(socket.SHUT_RDWR)
        except OSError, KeyError:
            pass

    try:
        raw = socket.create_connection((address, port), timeout=min(10.0, remaining()))
        live["sock"] = raw
        watchdog = threading.Timer(remaining(), expire)
        watchdog.daemon = True
        watchdog.start()
        if raw.getpeername()[0] != address:
            raise ProviderError("peer_not_allowed", sent=False)
        tls = _tls_context().wrap_socket(
            raw, server_hostname=host, do_handshake_on_connect=False
        )
        raw = live["sock"] = tls
        tls.settimeout(remaining())
        tls.do_handshake()
        connection = http.client.HTTPSConnection(host, port, timeout=remaining())
        connection.sock = tls  # never reconnects or re-resolves
        target = f"{base}{path}" + (f"?{urlencode(query)}" if query else "")
        connection.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", host if port == 443 else f"{host}:{port}")
        connection.putheader("User-Agent", USER_AGENT)
        connection.putheader("Accept-Encoding", "identity")
        connection.putheader("Connection", "close")
        if recipient_route:
            connection.putheader(
                "Origin", f"https://{host}" + ("" if port == 443 else f":{port}")
            )
        else:
            connection.putheader("Authorization", token)
        if body is not None:
            connection.putheader("Content-Type", content_type)
            connection.putheader("Content-Length", str(len(body)))
        sent = True  # from here on, the provider may receive the request
        connection.endheaders(body)
        tls.settimeout(remaining())
        response = connection.getresponse()
        if expired.is_set():
            raise ProviderError("deadline_exceeded", sent=True)
        status = response.status
        if 300 <= status < 400:
            raise ProviderError(
                "redirect_refused", sent=True, status=status
            )  # never followed, on or off host
        if status == 429:
            raise ProviderError(
                "rate_limited",
                sent=True,
                status=429,
                retry_after=_retry_after(response),
            )
        if (
            response.getheader("Content-Encoding") or "identity"
        ).strip().lower() != "identity":
            raise ProviderError("content_encoding_refused", sent=True, status=status)
        cap, chunks, size = settings.CATALYST_AGREEMENT_MAX_BYTES, [], 0
        # A Content-Length read may finish the response and release its socket. In
        # particular, Connection: close leaves no socket on which to set another timeout.
        while not response.isclosed():
            tls.settimeout(remaining())
            chunk = response.read1(min(65536, cap + 1 - size))
            if expired.is_set():
                raise ProviderError("deadline_exceeded", sent=True, status=status)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > cap:
                raise ProviderError("response_too_large", sent=True, status=status)
        declared = response.getheader("Content-Length")
        if declared is not None and declared.isdigit() and int(declared) != size:
            raise ProviderError("response_truncated", sent=True, status=status)
        if not 200 <= status < 300:
            raise ProviderError(f"http_{status}", sent=True, status=status)
        content = (
            (response.getheader("Content-Type") or "").split(";")[0].strip().lower()
        )
        return Response(status, content, b"".join(chunks))
    except ProviderError:
        raise
    except ssl.SSLCertVerificationError:
        raise ProviderError("tls_certificate_refused", sent=sent) from None
    except TimeoutError, socket.timeout:
        raise ProviderError(
            "deadline_exceeded" if expired.is_set() else "timeout", sent=sent
        ) from None
    except (
        ssl.SSLError,
        ConnectionError,
        OSError,
        http.client.HTTPException,
        ValueError,
    ):
        raise ProviderError(
            "deadline_exceeded" if expired.is_set() else "connection_failed", sent=sent
        ) from None
    finally:
        if watchdog is not None:
            watchdog.cancel()
        for handle in (response, raw):
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass


def _retry_after(response) -> float | None:
    value = (response.getheader("Retry-After") or "").strip()
    try:
        seconds = float(value) if value else None
    except ValueError:
        return (
            None  # an HTTP-date is not honoured: the ledger's backoff applies instead
        )
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return None
    return min(seconds, float(settings.CATALYST_AGREEMENT_RETRY_AFTER_MAX_SECONDS))


def _json(response: Response):
    if response.content_type != "application/json":
        raise ProviderError("response_not_json", sent=True, status=response.status)
    try:
        return json.loads(response.body)
    except ValueError:
        raise ProviderError(
            "response_unreadable", sent=True, status=response.status
        ) from None


def _text(value, limit=320) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _enum(value, allowed) -> str:
    """A provider-controlled code reaches records only as one of the known values (4B.1 review)."""
    return value if value in allowed else "UNKNOWN"


def _envelope_id(value) -> str:
    if not isinstance(value, str) or not ENVELOPE_ID.fullmatch(value):
        raise ProviderError("response_unreadable", sent=True, status=200)
    return value


def _recipient(raw) -> Recipient:
    if not isinstance(raw, dict):
        raise ProviderError("response_unreadable", sent=True, status=200)
    order = raw.get("signingOrder")
    return Recipient(
        email=_text(raw.get("email")),
        role=_enum(raw.get("role"), ROLES),
        signing_order=order
        if isinstance(order, int) and not isinstance(order, bool)
        else None,
        signing_status=_enum(raw.get("signingStatus"), SIGNING),
        expired=bool(raw.get("expired")),
        id=_int(raw.get("id")),
    )


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def typed_fields(raw) -> tuple:
    """The inserted TEXT and DROPDOWN fields of an envelope read, with their values (bgl.8). Anything else in `fields`
    (signatures, initials, uninserted or oddly shaped entries) is dropped; the count and each text are capped."""
    fields = raw.get("fields", []) if isinstance(raw, dict) else []
    if not isinstance(fields, list):
        raise ProviderError("response_unreadable", sent=True, status=200)
    out = []
    for item in fields[:MAX_FIELDS]:
        if (
            not isinstance(item, dict)
            or item.get("type") not in TYPED_KINDS
            or item.get("inserted") is not True
        ):
            continue
        page, x, y = (
            _int(item.get("page")),
            _number(item.get("positionX")),
            _number(item.get("positionY")),
        )
        text = item.get("customText")
        if page is None or x is None or y is None or not isinstance(text, str):
            continue
        out.append(
            TypedField(
                recipient_id=_int(item.get("recipientId")),
                kind=item["type"],
                page=page,
                x=x,
                y=y,
                text=text[:MAX_FIELD_TEXT],
            )
        )
    return tuple(out)


def envelope(raw) -> Envelope:
    """The allowlist: everything else in a provider response (tokens, signing links, names, fields) is dropped."""
    if (
        not isinstance(raw, dict)
        or not isinstance(raw.get("id"), str)
        or not isinstance(raw.get("recipients", []), list)
    ):
        raise ProviderError("response_unreadable", sent=True, status=200)
    number = raw.get("templateId")
    secondary = DOCUMENT_NUMBER.fullmatch(_text(raw.get("secondaryId")))
    return Envelope(
        document_number=int(secondary.group(1)) if secondary else None,
        id=_envelope_id(raw["id"]),
        external_id=_text(raw.get("externalId"), 64),
        status=_enum(raw.get("status"), STATUSES),
        template_number=number
        if isinstance(number, int) and not isinstance(number, bool)
        else None,
        type=_enum(raw.get("type"), ("DOCUMENT", "TEMPLATE")),
        recipients=tuple(_recipient(r) for r in raw.get("recipients", [])),
        created_at=_text(raw.get("createdAt"), 40),
        distribution=_enum(
            raw["documentMeta"].get("distributionMethod"), ("NONE", "EMAIL")
        )
        if isinstance(raw.get("documentMeta"), dict)
        else "",
        items=tuple(
            _envelope_id(i.get("id"))
            for i in raw.get("envelopeItems", [])
            if isinstance(i, dict)
        )[:20]
        if isinstance(raw.get("envelopeItems", []), list)
        else (),
    )


def _multipart(payload: dict) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="payload"\r\n'
        f"Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n--{boundary}--\r\n"
    ).encode()
    return body, f"multipart/form-data; boundary={boundary}"


# --- operations (the installed v2.20.0 envelope API; 021 section 15) -------------------------------------------


def create_from_template(
    template_ref: str, external_key: str, recipients: list[dict]
) -> str:
    """`POST /envelope/use` as a draft (`distributeDocument: false`, P4-D-4). Returns the new envelope id only. The
    override carries the distribution method (bgl.8: `NONE` under the service mode, so the provider never mails) and
    the page the signer lands on afterwards (`redirectUrl`, 034 row 29)."""
    body, content_type = _multipart(
        {
            "envelopeId": template_ref,
            "externalId": external_key,
            "recipients": recipients,
            "distributeDocument": False,
            "override": {
                "emailSettings": dict(EMAIL_SETTINGS),
                "distributionMethod": distribution(),
                "redirectUrl": return_url(),
            },
        }
    )
    data = _json(
        exchange("POST", "/envelope/use", body=body, content_type=content_type)
    )
    if not isinstance(data, dict):
        raise ProviderError("response_unreadable", sent=True, status=200)
    return _envelope_id(data.get("id"))


def distribute(envelope_id: str) -> None:
    """`POST /envelope/distribute`: the draft becomes pending. With `EMAIL` Documenso emails the recipients; no subject
    or message is sent (021 section 10). With `NONE` (bgl.8) it mails nothing and the service sends the link."""
    body = json.dumps(
        {
            "envelopeId": envelope_id,
            "meta": {
                "distributionMethod": distribution(),
                "emailSettings": dict(EMAIL_SETTINGS),
            },
        }
    ).encode()
    _json(
        exchange(
            "POST",
            "/envelope/distribute",
            body=body,
            content_type="application/json",
            owner_envelope=envelope_id,
        )
    )


def read(envelope_id: str) -> Envelope:
    return envelope(
        _json(
            exchange(
                "GET",
                f"/envelope/{quote(envelope_id, safe='')}",
                owner_envelope=envelope_id,
            )
        )
    )


def read_fields(envelope_id: str) -> tuple:
    """The typed fields of an envelope (bgl.8; 034 row 32): a fresh `GET envelope/{id}` read for the details read-back
    alone. The envelope's own facts come from `read`; this returns personal data and is called only once a completed
    envelope is being verified (agreements.completion)."""
    return typed_fields(
        _json(
            exchange(
                "GET",
                f"/envelope/{quote(envelope_id, safe='')}",
                owner_envelope=envelope_id,
            )
        )
    )


def matches_nda_slots(observed: Envelope, expected) -> bool:
    template_number, slots = expected
    return (
        observed.type == "DOCUMENT"
        and observed.distribution == "NONE"
        and observed.template_number == template_number
        and all(type(r.signing_order) is int for r in observed.recipients)
        and tuple(
            sorted(
                (r.email.casefold(), r.role, r.signing_order)
                for r in observed.recipients
            )
        )
        == slots
    )


def _signer(raw, email: str) -> dict | None:
    """The one recipient with this address and the SIGNER role, token included, or None."""
    recipients = raw.get("recipients", []) if isinstance(raw, dict) else []
    if not isinstance(recipients, list):
        return None
    matches = [
        item
        for item in recipients
        if isinstance(item, dict)
        and item.get("role") == "SIGNER"
        and isinstance(item.get("email"), str)
        and item["email"].casefold() == email.casefold()
    ]
    return matches[0] if len(matches) == 1 else None


def signing_token(
    envelope_id: str, email: str, *, outstanding_for: str | None = None, first_nda=None
) -> str | None:
    """The signing token of the recipient with this address and the SIGNER role, from a fresh envelope read (bgl.8;
    034 row 27: the service-sent link). The one place a token crosses the allowlist: it goes straight into the mail
    body of `agreements.signing_mail`, in memory, and is never recorded or logged. None when that recipient is not
    on the envelope or the token is not a plain token."""
    raw = _json(
        exchange(
            "GET",
            f"/envelope/{quote(envelope_id, safe='')}",
            owner_envelope=envelope_id,
        )
    )
    signer = _signer(raw, email)
    if signer is None:
        return None
    if outstanding_for is not None:
        if (
            not outstanding_for
            or raw.get("id") != envelope_id
            or raw.get("externalId") != outstanding_for
        ):
            raise ProviderError("onboarding_signer_history_unresolved", sent=False)
        if raw.get("status") == "COMPLETED" or signer.get("signingStatus") == "SIGNED":
            raise ProviderError("onboarding_signer_already_signed", sent=False)
        if (
            raw.get("status") != "PENDING"
            or signer.get("signingStatus") != "NOT_SIGNED"
            or signer.get("expired")
        ):
            raise ProviderError("onboarding_signer_history_unresolved", sent=False)
    if first_nda is not None:
        observed = envelope(raw)
        if not matches_nda_slots(observed, first_nda) or any(
            r.expired or r.signing_status != "NOT_SIGNED" for r in observed.recipients
        ):
            raise ProviderError("onboarding_signer_history_unresolved", sent=False)
    token = signer.get("token")
    return token if isinstance(token, str) and TOKEN.fullmatch(token) else None


def signed_copy(envelope_id: str, email: str) -> tuple[Envelope, str | None]:
    """The facts of an envelope and, for the signer with this address, the path of the signed document on the signing
    host, from one fresh read (bbl.26). The path carries that signer's own token, which their signing link carried too:
    it goes straight into the mail body of `agreements.signed_copy`, in memory, and is never recorded or logged. None
    unless exactly one signer has this address, has signed, and the envelope holds exactly one document. The installed
    version serves the path without a session and answers 404 for any other token (021 section 15)."""
    raw = _json(
        exchange(
            "GET",
            f"/envelope/{quote(envelope_id, safe='')}",
            owner_envelope=envelope_id,
        )
    )
    env = envelope(raw)
    signer = _signer(raw, email) or {}
    token = signer.get("token")
    if (
        signer.get("signingStatus") != "SIGNED"
        or not isinstance(token, str)
        or not TOKEN.fullmatch(token)
        or len(env.items) != 1
    ):
        return env, None
    return (
        env,
        f"/api/files/token/{token}/envelopeItem/{env.items[0]}/download/signed",
    )


def find(template_number: int, page: int) -> tuple[list[Envelope], int]:
    """One page of documents created from a template, newest first (the bounded reconciliation listing: the installed
    version has no lookup by `externalId`, 021 section 15). Returns the page and the total page count."""
    query = {
        "type": "DOCUMENT",
        "templateId": template_number,
        "orderByColumn": "createdAt",
        "orderByDirection": "desc",
        "page": page,
        "perPage": settings.CATALYST_AGREEMENT_LIST_PAGE_SIZE,
    }
    data = _json(exchange("GET", "/envelope", query=query))
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ProviderError("response_unreadable", sent=True, status=200)
    pages = data.get("totalPages")
    if (
        not isinstance(pages, int)
        or isinstance(pages, bool)
        or pages < 0
        or (data["data"] and pages < page)
    ):
        raise ProviderError("response_unreadable", sent=True, status=200)
    return [envelope(e) for e in data["data"]], pages


def find_recent(page: int) -> list[Envelope]:
    """One page of the team's documents, newest first, from every template (9kg.76: the post-restore listing). The page
    count is not returned: a caller that must be complete stops only on a short page or on a date it can check."""
    query = {
        "type": "DOCUMENT",
        "orderByColumn": "createdAt",
        "orderByDirection": "desc",
        "page": page,
        "perPage": settings.CATALYST_AGREEMENT_LIST_PAGE_SIZE,
    }
    data = _json(exchange("GET", "/envelope", query=query))
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ProviderError("response_unreadable", sent=True, status=200)
    return [envelope(e) for e in data["data"]]


def cancel(envelope_id: str) -> None:
    body = json.dumps({"envelopeId": envelope_id, "reason": CANCEL_REASON}).encode()
    exchange(
        "POST",
        "/envelope/cancel",
        body=body,
        content_type="application/json",
        owner_envelope=envelope_id,
    )


def download(item_id: str, *, envelope_id: str = "") -> bytes:
    """The signed PDF of an envelope item (4B.3 stores it). Anything that is not a PDF is refused."""
    if legacy_binding(envelope_id) and item_id not in read(envelope_id).items:
        raise ProviderError("legacy_item_not_in_envelope", sent=False)
    response = exchange(
        "GET",
        f"/envelope/item/{quote(item_id, safe='')}/download",
        query={"version": "signed"},
        owner_envelope=envelope_id,
    )
    if not response.body.startswith(b"%PDF-"):
        raise ProviderError("download_not_pdf", sent=True, status=response.status)
    return response.body


# --- the company countersignature (bgl.9; 034 row 30; first-generation decision 12) ----------------------------------
# The installed version has no API-key route that signs as a recipient. The first generation signs through the routes
# the provider's own signing page uses, authenticated by the recipient's token: `envelope.field.sign` for each of the
# company recipient's signature fields, then `recipient.completeDocumentWithToken`. The provider then runs its own
# checks (pending envelope, signing order, required fields, expiry), writes its own audit log and seals the document.
# The request and response shapes below are the ones the first generation uses against its installed version; for v2
# they are NOT VERIFIED until an authorized canary, like every other provider shape here (021 section 15).
RECIPIENT_TOKEN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
DOCUMENT_NUMBER = re.compile(r"^document_([0-9]{1,12})$")
SIGN_FIELD = "/api/trpc/envelope.field.sign"
COMPLETE = "/api/trpc/recipient.completeDocumentWithToken"
UNSIGNED_COMPANY_FIELDS = (
    "SIGNATURE",
    "DATE",
)  # a DATE field is filled by the provider at completion


class CountersignRefused(Exception):
    """A condition for signing does not hold. Nothing was sent: `code` names the failed check."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def signer_pair(env: Envelope) -> tuple:
    """Canonical binding for the two recipient reads. A missing or ambiguous pair never matches."""
    pair = sorted(env.recipients, key=lambda r: r.signing_order or 0)
    if (
        len(pair) != 2
        or [r.signing_order for r in pair] != [1, 2]
        or pair[0].role != "SIGNER"
        or pair[1].role not in ("SIGNER", "APPROVER")
        or any(not r.email or r.id is None or r.id <= 0 for r in pair)
        or pair[0].id == pair[1].id
        or pair[0].email.lower() == pair[1].email.lower()
    ):
        return ()
    return tuple((r.email.lower(), r.role, r.id) for r in pair)


def _company_fields(raw, applicant_id, recipient_id):
    """Validate the entire inventory before the first write, including collisions with other recipients."""
    fields = raw.get("fields")
    if not isinstance(fields, list):
        raise CountersignRefused("company_fields_unexpected")
    ids = set()
    signatures = []
    for field in fields:
        if not isinstance(field, dict):
            raise CountersignRefused("company_fields_unexpected")
        field_id = _int(field.get("id"))
        owner = _int(field.get("recipientId"))
        if (
            not field_id
            or field_id < 0
            or field_id in ids
            or owner not in (applicant_id, recipient_id)
        ):
            raise CountersignRefused("company_fields_unexpected")
        ids.add(field_id)
        if owner != recipient_id:
            continue
        if (
            field.get("envelopeId", raw["id"]) != raw["id"]
            or not isinstance(field.get("inserted"), bool)
            or (
                not field["inserted"]
                and field.get("type") not in UNSIGNED_COMPANY_FIELDS
            )
        ):
            raise CountersignRefused("company_fields_unexpected")
        if field.get("type") == "SIGNATURE":
            signatures.append(field)
    if not signatures:
        raise CountersignRefused("company_signature_field_missing")
    return [field["id"] for field in signatures if not field["inserted"]]


def _recipient_reply(response):
    # Even a 200 can contain an error. Never continue a partial signature on an unreadable result.
    value = _json(response)
    for name in ("result", "data", "json"):
        if not isinstance(value, dict) or "error" in value:
            raise ProviderError("countersign_unexpected_response", sent=True)
        value = value.get(name)
    if not isinstance(value, dict) or "error" in value:
        raise ProviderError("countersign_unexpected_response", sent=True)
    return value


def countersign(
    expected: Envelope,
    email: str,
    role: str,
    signature: str,
    before_write=None,
) -> str:
    """Sign as the company recipient (`email`, `role`, order 2) and complete its part; returns the provider's status
    for the completion (`SIGNED`, or `ALREADY_SIGNED` when the recipient had completed meanwhile).

    A fresh `GET envelope/{id}` first, and nothing is sent unless it shows our envelope (`externalId` equal to
    the validated native or explicitly adopted key, same document, template and signer pair), PENDING, exactly two
    recipients in order with the applicant SIGNER signed, the company recipient not signed and not expired, nobody
    rejected, the company's own unsigned fields only signatures (and dates the provider fills), at least one signature
    field, and a plain token. Raises CountersignRefused for a failed condition (nothing sent) and ProviderError for an
    exchange that failed (its `sent` says whether a write may have reached the provider). The recipient token is used
    in memory for these two calls and never returned, recorded or logged."""
    envelope_id, external_key = expected.id, expected.external_id
    if not external_key.startswith("ag_") and not legacy_owned(
        envelope_id, external_key
    ):
        raise CountersignRefused("not_a_v2_envelope")
    raw = _json(
        exchange(
            "GET",
            f"/envelope/{quote(envelope_id, safe='')}",
            owner_envelope=envelope_id,
        )
    )
    if not isinstance(raw, dict) or raw.get("id") != envelope_id:
        raise CountersignRefused("identity_mismatch")
    if raw.get("externalId") != external_key:
        raise CountersignRefused("not_a_v2_envelope")
    if raw.get("status") not in ("PENDING", "COMPLETED"):
        raise CountersignRefused("envelope_not_pending")
    current = envelope(raw)
    if (
        current.type != "DOCUMENT"
        or current.type != expected.type
        or current.template_number != expected.template_number
    ):
        raise CountersignRefused("identity_mismatch")
    pair = signer_pair(current)
    if not pair or pair != signer_pair(expected):
        raise CountersignRefused("recipients_unexpected")
    recipients = raw["recipients"]
    applicant, company = sorted(recipients, key=lambda r: r["signingOrder"])
    if any(r.expired for r in current.recipients):
        raise CountersignRefused("recipient_expired")
    if (
        not isinstance(company.get("email"), str)
        or company["email"].casefold() != email.casefold()
        or company.get("role") != role
    ):
        raise CountersignRefused("company_recipient_unexpected")
    if any(r.get("signingStatus") == "REJECTED" for r in recipients):
        raise CountersignRefused("rejected")
    if applicant.get("signingStatus") != "SIGNED":
        raise CountersignRefused("applicant_not_signed")
    if (
        not current.document_number
        or current.document_number != expected.document_number
    ):
        raise CountersignRefused("document_number_mismatch")
    if company.get("signingStatus") == "SIGNED":
        return "ALREADY_SIGNED"
    if current.status != "PENDING":
        raise CountersignRefused("signatures_inconsistent")
    if company.get("signingStatus") != "NOT_SIGNED" or company.get("expired"):
        raise CountersignRefused("company_recipient_not_signable")
    token = company.get("token")
    if (
        not isinstance(token, str)
        or not RECIPIENT_TOKEN.fullmatch(token)
        or token == applicant.get("token")
    ):
        raise CountersignRefused("recipient_token_missing")
    for field_id in _company_fields(raw, applicant["id"], company["id"]):
        body = json.dumps(
            {
                "json": {
                    "token": token,
                    "fieldId": field_id,
                    "fieldValue": {"type": "SIGNATURE", "value": signature},
                }
            }
        ).encode()
        if before_write is not None:
            before_write()
        _recipient_reply(
            exchange(
                "POST",
                SIGN_FIELD,
                body=body,
                content_type="application/json",
                recipient_route=True,
            )
        )
    body = json.dumps(
        {"json": {"token": token, "documentId": current.document_number}}
    ).encode()
    if before_write is not None:
        before_write()
    result = _recipient_reply(
        exchange(
            "POST",
            COMPLETE,
            body=body,
            content_type="application/json",
            recipient_route=True,
        )
    )
    status = result.get("status")
    if status not in ("SIGNED", "ALREADY_SIGNED"):
        raise ProviderError(
            "countersign_unexpected_response", sent=True
        )  # unknown: the next attempt reads first
    return status


EVENTS = (
    "DOCUMENT_CREATED",
    "DOCUMENT_SENT",
    "DOCUMENT_OPENED",
    "DOCUMENT_SIGNED",
    "DOCUMENT_RECIPIENT_COMPLETED",
    "DOCUMENT_COMPLETED",
    "DOCUMENT_REJECTED",
    "DOCUMENT_CANCELLED",
    "DOCUMENT_REMINDER_SENT",
    "DOCUMENT_RECIPIENT_REJECTED",
)


@dataclass(frozen=True)
class Hint:
    """A webhook body, allowlisted (021 section 6). The installed version posts `{event, payload, createdAt,
    webhookEndpoint}`; `payload` is the document with its legacy numeric id, `externalId`, `status`, `templateId` and
    recipients, tokens included (021 section 15). Only these facts survive; a hint never verifies anything."""

    event: str
    external_id: str
    status: str
    template_number: int | None
    recipients: tuple


def hint(raw) -> Hint | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("payload"), dict):
        return None
    doc = raw["payload"]
    recipients = doc.get("recipients", [])
    if (
        not isinstance(recipients, list)
        or len(recipients) > 20
        or not all(isinstance(r, dict) for r in recipients)
    ):
        return None
    number = doc.get("templateId")
    return Hint(
        event=_enum(raw.get("event"), EVENTS),
        external_id=_text(doc.get("externalId"), 64),
        status=_enum(doc.get("status"), STATUSES),
        template_number=number
        if isinstance(number, int) and not isinstance(number, bool)
        else None,
        recipients=tuple(_recipient(r) for r in recipients),
    )
