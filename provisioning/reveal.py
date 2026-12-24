"""Sealing the one-time mailbox password for the reveal link (bbl.14.1; owner decision 2026-12-11).

In `one_time_link` mode the worker keeps its proven round: it generates the password, sets it at the mail host and proves
it with an IMAP login. The welcome then carries a link instead of the password. The password has to wait, between that
round and the applicant opening the link, somewhere the web process can read it. This module is that somewhere: the
worker seals the password into `CredentialSetup.reveal_ciphertext`, and the reveal page opens it once.

**Construction** (AES-256-GCM from the already-pinned `cryptography` package, the primitive `agreements.keystore` and
`provisioning.community` use; nothing bespoke):

    purpose_key = HKDF-SHA256(custody wrapping key, info = "catalyst/credential-reveal/v1")
    row_key     = HKDF-SHA256(unhashed link token, salt = purpose_key, info = "row/v1" || public_id)
    stored      = 0x01 || nonce(12) || AES-256-GCM(row_key, nonce, password, aad)
    aad         = public_id || "|" || token_sha256 (hex)

The caller passes the token and the row's `token_sha256`; this module computes the token's SHA-256 itself and refuses
(`reveal_token_mismatch`) unless it equals the caller's value (compared in constant time) and the token is at least as
long as `secrets.token_urlsafe(32)` produces, so a short or substituted token never reaches the key derivation and the
AAD can only ever name the hash of the token actually used.

**Why a database or backup reader cannot open it.** The row key is derived from the unhashed token, and the database
holds only the token's SHA-256. The token travels in the emailed link and is in nothing that our database, our effect
journal or our backups copy (the mail provider holds the email that carries it, which is outside this module's reach).
A reader of the rows, or of every backup of them, holds the ciphertext and the hash and lacks the one input the key
needs. Someone who holds the link but not the wrapping key lacks the salt. The wrapping key is the custody wrapping key
(`CATALYST_CUSTODY_WRAPPING_KEY`): a secret file outside the database and outside every backup set
(`agreements.keystore`), and the HKDF label makes the key derived here a different key from any custody use of the same
secret. So opening needs two secrets that no single store of ours holds: the token (the applicant's email) and the
wrapping key (the host's secret file).

**Why the associated data binds the row.** The AAD is the row's public id and its token hash. A ciphertext copied onto
another row, or kept after its row's token was replaced, fails authentication instead of opening, and so does a blob
whose version byte was changed. `tests/test_link_reveal_schema.py` pins a known-answer vector: any change to the key
derivation, labels or AAD that would strand a live link fails the build.

**Lifetime.** The database destroys the ciphertext on every state exit (provisioning migration 0011: reveal, supersede,
cancel, closure, restore review). Expiry is the exit that is not automatic: a series past `expires_at` keeps its
ciphertext until the `setup_expire` job moves it to `expired` (a health alarm for a late one comes with bbl.14.5). The
trigger is a guard against bugs and partial write primitives, not against a compromised application role.

**Limits, stated.** The password is plaintext in this process's memory while it is sealed or opened, as it already is
in the worker's round; the functions are `sensitive_variables` so a crash report does not carry it. The custody
wrapping key may be rotated (`keystore.rotate`, 9kg.69) only while no link series is outstanding, because rotation
changes the salt and so strands every live ciphertext: `catalyst_custody_keys --rotate` refuses while one is armed
unless `--supersede-link-series` is given, which supersedes them so staff reissue (the link then fails closed with
`reveal_decrypt_failed` otherwise).

Every failure is a `RevealError` carrying a reason code and never any secret material in its text.

**The member reset handover** (dy7.11.3; `seal_handover`, `open_handover`) is a second, weaker construction for a
different job: the web process has the password a member chose and only the worker may set it.

    key    = HKDF-SHA256(custody wrapping key, info = "catalyst/member-reset-handover/v1")
    stored = 0x01 || nonce(12) || AES-256-GCM(key, nonce, password, aad = public_id || "|" || attempt)

The limit, stated: unlike the reveal, a reader of the row who ALSO holds the wrapping key can open it, because the
worker has no token. It exists only while the row is `chosen` (the database requires that), normally a few seconds, and
a database or backup reader without the wrapping key cannot open it.
"""

import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.views.decorators.debug import sensitive_variables

from agreements import keystore

VERSION = b"\x01"
NONCE = 12
TAG = 16
PURPOSE_INFO = b"catalyst/credential-reveal/v1"
ROW_INFO = b"row/v1"
HANDOVER_INFO = b"catalyst/member-reset-handover/v1"
SHA256_HEX = 64
MAX_PASSWORD_BYTES = 256
MIN_TOKEN_CHARS = 43  # len(secrets.token_urlsafe(32)), what credentials mint

UNAVAILABLE = "reveal_key_unavailable"
INVALID = "reveal_blob_invalid"
FAILED = "reveal_decrypt_failed"
TOKEN = "reveal_token_mismatch"


class RevealError(Exception):
    """A reason code: `reveal_key_unavailable` (no usable custody wrapping key, or an unusable row identity),
    `reveal_blob_invalid` (not a sealed value of this version, or a password that cannot be sealed),
    `reveal_token_mismatch` (the token is too short, or does not hash to the row's `token_sha256`),
    `reveal_decrypt_failed` (the value does not authenticate for this token, row and key). The message is the code and
    nothing else."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _nonce() -> bytes:
    return os.urandom(NONCE)


@sensitive_variables()
def _purpose_key(info: bytes = PURPOSE_INFO) -> bytes:
    try:
        wrapping = keystore.wrapping_key()
    except keystore.KeyStoreError:
        raise RevealError(UNAVAILABLE) from None
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(
        wrapping
    )


@sensitive_variables()
def _checked_token(token, token_sha256) -> bytes:
    """The token's bytes, once it is long enough and hashes to the caller's `token_sha256`."""
    if (
        not isinstance(token, str)
        or len(token) < MIN_TOKEN_CHARS
        or not isinstance(token_sha256, str)
        or len(token_sha256) != SHA256_HEX
    ):
        raise RevealError(TOKEN)
    try:
        raw = token.encode("utf-8")
        given = token_sha256.encode("ascii")
    except UnicodeEncodeError:
        raise RevealError(TOKEN) from None
    if not hmac.compare_digest(hashlib.sha256(raw).hexdigest().encode("ascii"), given):
        raise RevealError(TOKEN)
    return raw


def _public_id(public_id) -> bytes:
    try:
        return str(public_id).encode("ascii")
    except UnicodeEncodeError:
        raise RevealError(UNAVAILABLE) from None


@sensitive_variables()
def _row_key(token: bytes, public_id: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_purpose_key(),
        info=ROW_INFO + public_id,
    ).derive(token)


def _aad(public_id: bytes, token_sha256: str) -> bytes:
    return public_id + b"|" + token_sha256.encode("ascii")


@sensitive_variables()
def seal(password: str, *, token: str, public_id, token_sha256: str) -> bytes:
    """The stored value for `password`, openable only with this `token` (whose hash is `token_sha256`) on the row
    `public_id`, under this host's wrapping key."""
    if not isinstance(password, str) or not password:
        raise RevealError(INVALID)
    try:
        plain = password.encode("utf-8")
    except UnicodeEncodeError:
        raise RevealError(INVALID) from None
    if len(plain) > MAX_PASSWORD_BYTES:
        raise RevealError(INVALID)
    raw = _checked_token(token, token_sha256)
    row = _public_id(public_id)
    key = _row_key(raw, row)
    nonce = _nonce()
    return VERSION + nonce + AESGCM(key).encrypt(nonce, plain, _aad(row, token_sha256))


@sensitive_variables()
def open_sealed(blob: bytes, *, token: str, public_id, token_sha256: str) -> str:
    """The password sealed in `blob`. Raises RevealError, never returning a partial or unauthenticated value."""
    blob = bytes(blob) if isinstance(blob, (bytes, bytearray, memoryview)) else b""
    if len(blob) < 1 + NONCE + TAG or blob[:1] != VERSION:
        raise RevealError(INVALID)
    raw = _checked_token(token, token_sha256)
    row = _public_id(public_id)
    key = _row_key(raw, row)
    nonce, body = blob[1 : 1 + NONCE], blob[1 + NONCE :]
    try:
        return AESGCM(key).decrypt(nonce, body, _aad(row, token_sha256)).decode("utf-8")
    except InvalidTag, UnicodeDecodeError:
        raise RevealError(FAILED) from None


def _handover_aad(public_id, attempt: int) -> bytes:
    return _public_id(public_id) + b"|" + str(int(attempt)).encode("ascii")


@sensitive_variables()
def seal_handover(password: str, *, public_id, attempt: int) -> bytes:
    """The stored value for the password a member chose in attempt `attempt` of reset `public_id`."""
    if not isinstance(password, str) or not password:
        raise RevealError(INVALID)
    try:
        plain = password.encode("utf-8")
    except UnicodeEncodeError:
        raise RevealError(INVALID) from None
    if len(plain) > MAX_PASSWORD_BYTES:
        raise RevealError(INVALID)
    aad = _handover_aad(public_id, attempt)
    nonce = _nonce()
    key = _purpose_key(HANDOVER_INFO)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, plain, aad)


@sensitive_variables()
def open_handover(blob: bytes, *, public_id, attempt: int) -> str:
    """The password sealed for this reset and attempt. Raises RevealError, never a partial value."""
    blob = bytes(blob) if isinstance(blob, (bytes, bytearray, memoryview)) else b""
    if len(blob) < 1 + NONCE + TAG or blob[:1] != VERSION:
        raise RevealError(INVALID)
    aad = _handover_aad(public_id, attempt)
    key = _purpose_key(HANDOVER_INFO)
    nonce, body = blob[1 : 1 + NONCE], blob[1 + NONCE :]
    try:
        return AESGCM(key).decrypt(nonce, body, aad).decode("utf-8")
    except InvalidTag, UnicodeDecodeError:
        raise RevealError(FAILED) from None
