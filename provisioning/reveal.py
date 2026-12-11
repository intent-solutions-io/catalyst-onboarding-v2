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

**Why a database or backup reader cannot open it.** The row key is derived from the unhashed token, and the database
holds only the token's SHA-256. The token travels in the emailed link and in nothing the database, the journal or a
backup copies, so a reader of the rows (or of every backup of them) holds the ciphertext and the hash and lacks the one
input the key needs. Someone who holds the link but not the wrapping key lacks the salt. The wrapping key is the
custody wrapping key (`CATALYST_CUSTODY_WRAPPING_KEY`): a secret file outside the database and outside every backup
set (`agreements.keystore`), and the HKDF label makes the key derived here a different key from any custody use of the
same secret. So opening needs both secrets that no single store holds: the token (the applicant's email) and the
wrapping key (the host's secret file).

**Why the associated data binds the row.** The AAD is the row's public id and its token hash. A ciphertext copied onto
another row, or kept after its row's token was replaced, fails authentication instead of opening, and so does a blob
whose version byte was changed.

**Limits, stated.** The password is plaintext in this process's memory while it is sealed or opened, as it already is
in the worker's round. The custody wrapping key may be rotated (`keystore.rotate`, 9kg.69) only while no link series is
outstanding, because rotation changes the salt and so strands every live ciphertext (the link then fails closed with
`reveal_decrypt_failed`, and staff reissue). The ciphertext lives only while the series is invited or presented: the
database nulls it on every other state (provisioning migration 0011).

Every failure is a `RevealError` carrying a reason code and never any secret material in its text.
"""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from agreements import keystore

VERSION = b"\x01"
NONCE = 12
TAG = 16
PURPOSE_INFO = b"catalyst/credential-reveal/v1"
ROW_INFO = b"row/v1"
SHA256_HEX = 64
MAX_PASSWORD_BYTES = 256

UNAVAILABLE = "reveal_key_unavailable"
INVALID = "reveal_blob_invalid"
FAILED = "reveal_decrypt_failed"


class RevealError(Exception):
    """A reason code: `reveal_key_unavailable` (no usable custody wrapping key, or an unusable token or row identity),
    `reveal_blob_invalid` (not a sealed value of this version), `reveal_decrypt_failed` (the value does not
    authenticate for this token, row and key). The message is the code and nothing else."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _purpose_key() -> bytes:
    try:
        wrapping = keystore.wrapping_key()
    except keystore.KeyStoreError:
        raise RevealError(UNAVAILABLE) from None
    return HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=PURPOSE_INFO
    ).derive(wrapping)


def _row_key(token: str, public_id) -> bytes:
    if not isinstance(token, str) or not token:
        raise RevealError(UNAVAILABLE)
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_purpose_key(),
        info=ROW_INFO + str(public_id).encode("ascii"),
    ).derive(token.encode("utf-8"))


def _aad(public_id, token_sha256: str) -> bytes:
    if (
        not isinstance(token_sha256, str)
        or len(token_sha256) != SHA256_HEX
        or not token_sha256.isascii()
    ):
        raise RevealError(UNAVAILABLE)
    return str(public_id).encode("ascii") + b"|" + token_sha256.encode("ascii")


def seal(password: str, *, token: str, public_id, token_sha256: str) -> bytes:
    """The stored value for `password`, openable only with this `token` (whose hash is `token_sha256`) on the row
    `public_id`, under this host's wrapping key."""
    if not isinstance(password, str) or not password:
        raise RevealError(INVALID)
    plain = password.encode("utf-8")
    if len(plain) > MAX_PASSWORD_BYTES:
        raise RevealError(INVALID)
    key = _row_key(token, public_id)
    aad = _aad(public_id, token_sha256)
    nonce = os.urandom(NONCE)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, plain, aad)


def open_sealed(blob: bytes, *, token: str, public_id, token_sha256: str) -> str:
    """The password sealed in `blob`. Raises RevealError, never returning a partial or unauthenticated value."""
    blob = bytes(blob) if isinstance(blob, (bytes, bytearray, memoryview)) else b""
    if len(blob) < 1 + NONCE + TAG or blob[:1] != VERSION:
        raise RevealError(INVALID)
    key = _row_key(token, public_id)
    aad = _aad(public_id, token_sha256)
    nonce, body = blob[1 : 1 + NONCE], blob[1 + NONCE :]
    try:
        return AESGCM(key).decrypt(nonce, body, aad).decode("utf-8")
    except InvalidTag, UnicodeDecodeError:
        raise RevealError(FAILED) from None
