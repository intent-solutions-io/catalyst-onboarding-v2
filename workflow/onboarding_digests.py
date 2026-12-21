"""The digests a supplier's document carries, defined once for both sides (dy7.9.13).

The identity and correspondence capture producers read documents that suppliers write (`workflow.onboarding_identity_capture`,
`workflow.onboarding_correspondence_capture`). Each document is digests, never an address or a Message-ID, so the
producer and the supplier must digest a value in exactly the same way, or a Sent entry would never match the record it
is about. These functions are that one way: the producers import them from here (and still expose them under their own
names), and so does the Sent-folder supplier (`workflow.onboarding_sent_supplier`), so the two sides cannot drift.

This module is pure. It imports no model, no database layer and no provider, so the supplier, which holds a mailbox
credential and no database login, loads none of them either.

- `address_digest(address)`: the digest of an address's identity key (`applications.identity.email_key`: NFKC, case
  folding, IDNA), never the address. Raises ValueError for anything that is not an address. `CANARY_DIGEST` is the digest of
  `CANARY_ADDRESS`, one fixed synthetic address (a fullwidth capital, mixed case, a sharp s, an IDN domain), which proves a
  supplier's tool normalizes as the producer does.
- `message_key(value)` and `message_digest(value)`: the key of one Message-ID header value (surrounding whitespace and
  one pair of angle brackets removed, the case kept) and the digest of that key. `MESSAGE_CANARY_DIGEST` is the digest of
  the key of `CANARY_MESSAGE_ID`.
- `provider_template_digest(number)` and `recipient_digest(address)` (dy7.9.6): the digest of the numeric template id an
  agreement-service envelope was created from, and the digest of one recipient's address (`address_digest`, or a stable
  unkeyed digest of text that has no identity key). The agreements supplier lists them and the agreements producer compares
  them with its own rows, so the two cannot drift.
"""

import re

from applications.identity import email_key

from . import onboarding_receipts as receipts

CANARY_ADDRESS = "Ｃanary.Ünï+ß@Exämple.TEST"


def address_digest(address):
    """The digest of one address as this producer compares it: the identity key's, never the address. Pure; raises
    ValueError for anything that is not an address. A custodian's files must carry exactly this."""
    return receipts.digest(email_key(address))


CANARY_DIGEST = address_digest(CANARY_ADDRESS)

CANARY_MESSAGE_ID = "  <Canary.Msg+1.Id@Example.TEST>  "


def message_key(value):
    """The key of one Message-ID header value: surrounding whitespace and one pair of angle brackets removed, the case
    kept (a Message-ID is compared exactly). Raises ValueError for anything that is not one. A key contains no bracket and
    no whitespace, so this is idempotent; it is still applied once, to the header."""
    if not isinstance(value, str):
        raise ValueError("not a message id")
    text = value.strip()
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1]
    if not re.fullmatch(r"[\x21-\x3b\x3d\x3f-\x7e]{1,998}", text):
        raise ValueError("not a message id")
    return text


def message_digest(value):
    """The digest a supplier's file carries for a Message-ID header: the digest of its key, never the id."""
    return receipts.digest(message_key(value))


MESSAGE_CANARY_DIGEST = message_digest(CANARY_MESSAGE_ID)


def provider_template_digest(number):
    """The digest the envelope listing carries for the template an envelope was created from. `number` is the provider's
    numeric template id (an int, never a bool); anything else raises ValueError."""
    if type(number) is not int or number < 0:
        raise ValueError("not a template number")
    return receipts.digest(["provider_template", number])


def recipient_digest(address):
    """The digest an envelope listing carries for one recipient: `address_digest`, or, for text with no identity key, the
    stable unkeyed digest of that text as given (never dropped, so a mangled recipient can only hold)."""
    try:
        return address_digest(address)
    except ValueError, AttributeError, TypeError:
        return receipts.digest(["unkeyed", str(address)])
