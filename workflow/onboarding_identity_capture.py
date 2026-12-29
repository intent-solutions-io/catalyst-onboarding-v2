"""The identity source's deriver: addresses and competing claims, and nothing about an obligation (dy7.9.3).

The source reads V2 challenges and aliases and recipient proof from the provider (mailbox and forwarder existence for company addresses). Independence comes from a
separate producer (`workflow.onboarding_capture`): its own capture uid, its own read-only database login
(`capture_identity`, never `catalyst_source`), its own `query_sha256` and its own capture. It attests addresses and
competing claims only, never obligation state, which stays with django_history. A shared address, a competing claim
or an alias is captured truthfully and routes to review; this module never resolves one.

What `onboarding_sources.qualify` requires of the identity capture, and so what is derived here for a request:
- `current`: exactly one record `{case, identities, state, input}`. `state` is `pending_first_challenge` for a case whose
  contact has not been verified (the first verification, and an intake receipt sent before the challenge is answered)
  and `confirmed_recipient` for a case whose challenge was answered at its own address. A case that is verified without
  a matching answered challenge, or has an answered challenge to another address, is `unproven`, which no request is
  ever discovered at, so it is held. A legitimate first challenge needs nothing else: a fresh submission with no other
  claim to its address is attested before it is verified.
- `aliases`, `conflicts` and `revocations`: every address this subject also holds, every other claim to this address and
  every address that has been superseded. `qualify` accepts none, so any one of them holds the obligation for review.

Inputs (with the listing absent, untrusted or malformed, or a stale provider proof, the producer
refuses and writes no pin):

- `provider_proof.json` lives in `config["inputs"]`, owned by the supplier (`config["inputs_uid"]`,
  `workflow.onboarding_mailhost_supplier`), a third identity beside the producer and the publisher: the supplier can
  mislead this deriver but cannot write a pin, and the producer cannot write its own inputs (`config["publisher_uid"]`
  is checked for distinctness only).

An address is always its digest, `address_digest(address)`, which is
`receipts.digest(applications.identity.email_key(address))` (the SHA-256 of the JSON string of the identity key), never
the address. So that a custodian proves it digests addresses the way this producer compares them (NFKC, case folding,
IDNA, as `email_key` does), each document carries a `canary`: the digest of one fixed synthetic address,

    CANARY_ADDRESS = "Ｃanary.Ünï+ß@Exämple.TEST"   (a fullwidth capital, mixed case, a sharp s, an IDN domain)
    key            = "canary.ünï+ss@xn--exmple-cua.test"
    CANARY_DIGEST  = 056bbdd6740c022808d31f7cc23010b530eb220f39beded5e000ffa48096cac7

which the producer recomputes. A document whose canary differs was digested another way, and is refused (`input_malformed`).
The canary proves the writer's tool digests addresses as this producer does; it does not prove each record.

`provider_proof.json` (the provider custodian's complete listing of the company mailboxes and forwarders as of
`observed_at`, at most `PROVIDER_MAX_AGE` seconds old; a pin never outlives it):
    {"version": 1, "kind": "provider_proof", "canary": <CANARY_DIGEST>, "observed_at": <unix seconds>, "complete": true,
     "counts": {"mailboxes": <n>, "forwarders": <n>}, "mailboxes": [<64 hex>...], "forwarders": [<64 hex>...]}

The V2 projection reads exactly the columns in `READS` (workflow migration 0012 grants the producer's role exactly
those): the case's key, public reference and verification time; the application and address of each answered challenge;
the address and state of each address change; and the public references of other applications on the same key. It reads
no name, no address as typed, no stage and no submitted value, and it writes nothing.

Another case's address change to this case's address is a competing claim in every state (`pending`, `confirmed` and
`conflict`), and a case's own change holds that case in every state. A `conflict` change is not a settled denial: it
opens an `identity_conflict` staff item (`correspondence.address_change.conflict`) whose decision is whether the other
address belongs to the applicant, an identity dispute reserved for a person. It therefore holds until a person's
decision on that dispute is readable by this producer. That is a tracked follow-up: the producer does not read staff
items, so nothing here clears a `conflict` row. (`RULES` 3.) Historical cases come from the completed import. (`RULES` 5.)

Configuration may only tighten the provider proof's freshness bound: `provider_max_age_seconds` must be an integer above
zero and no larger than the default.
"""

import logging
import uuid

from django.core.exceptions import (
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import DatabaseError

from applications.models import Application, ContactChallenge
from correspondence.models import AddressChange

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import (
    Derived,
    Refusal,
    read_input,
    require_fresh,
)
from .onboarding_digests import (  # noqa: F401  (CANARY_ADDRESS is part of the module's contract)
    CANARY_ADDRESS,
    CANARY_DIGEST,
    address_digest,
    claim_digest,
)

logger = logging.getLogger(__name__)

DATASET = "identity-projection-1"
PROVIDER_FILE = "provider_proof.json"
PROVIDER_MAX_AGE = 180
# The one list of what the projection reads. Workflow migration 0012's COLUMNS is the grant, and a test holds the two equal.
READS = {
    "applications_application": (
        "contact_verified_at",
        "email_key",
        "id",
        "public_ref",
    ),
    "applications_contactchallenge": ("application_id", "email_at_issue", "used_at"),
    "correspondence_addresschange": ("application_id", "new_address", "state"),
}
# Bumped whenever a rule below changes what a capture says, so a pin from before the change is never accepted after it.
RULES = 6
QUERY_SHA256 = receipts.digest({"dataset": DATASET, "reads": READS, "rules": RULES})
PENDING, CONFIRMED, UNPROVEN = (
    "pending_first_challenge",
    "confirmed_recipient",
    "unproven",
)
# The kinds a record carries: a closed set, so a reader can count by name.
CONFLICT_KINDS = {
    "verification_unproven",
    "challenge_other_address",
    "v2_change_pending",
    "v2_change_refused",
    "shared_address",
    "competing_change",
    "provider_mailbox",
    "provider_forwarder",
}
ALIAS_KINDS = {"v2_confirmed_change"}
REVOCATION_KINDS = {"v2_superseded_address"}


# `address_digest(address)` (the digest of the identity key, never the address), `CANARY_ADDRESS` and `CANARY_DIGEST` are
# defined once in `workflow.onboarding_digests`, shared with the supplier (dy7.9.13) so the two sides cannot drift.


_address = claim_digest  # an address without an identity key is digested as typed, never dropped


def _hex_list(value, *, unique=True):
    sources.require(
        isinstance(value, list) and all(sources.hex_digest(v) for v in value)
    )
    sources.require(not unique or len(set(value)) == len(value))
    return value


def _provider(config, now):
    return validate_listing(read_input(config, PROVIDER_FILE), config, now)


def validate_listing(doc, config, now):
    try:
        sources.require(
            isinstance(doc, dict)
            and set(doc)
            == {
                "version",
                "kind",
                "canary",
                "observed_at",
                "complete",
                "counts",
                "mailboxes",
                "forwarders",
            }
            and type(doc["version"]) is int
            and doc["version"] == 1
            and doc["kind"] == "provider_proof"
            and doc["canary"] == CANARY_DIGEST
            and doc["complete"] is True
            and isinstance(doc["counts"], dict)
            and set(doc["counts"]) == {"mailboxes", "forwarders"}
            and all(type(count) is int for count in doc["counts"].values())
        )
        mailboxes = _hex_list(doc["mailboxes"])
        forwarders = _hex_list(doc["forwarders"])
        sources.require(
            doc["counts"]
            == {"mailboxes": len(mailboxes), "forwarders": len(forwarders)}
        )
    except ValueError:
        raise Refusal("input_malformed") from None
    max_age = _limit(config, "provider_max_age_seconds", PROVIDER_MAX_AGE)
    require_fresh(doc["observed_at"], now, max_age)
    return set(mailboxes), set(forwarders), doc["observed_at"] + max_age


def _limit(config, name, default):
    """A freshness bound: the default, or a configured one that can only tighten it."""
    value = config.get(name, default)
    sources.require(type(value) is int and 0 < value <= default)
    return value


def _record(case, kind, address="", ref=""):
    return {"case": case, "kind": kind, "address": address, "ref": ref}


def _ordered(records):
    unique = {receipts.digest(record): record for record in records}
    return [unique[name] for name in sorted(unique)]


class IdentityDeriver:
    source = "identity"
    dataset = DATASET
    query_sha256 = QUERY_SHA256

    def check_config(self, config):
        """Reject obsolete configuration."""
        sources.require(
            not {"firstgen_file", "firstgen_sha256", "retirement_receipt"}
            & config.keys()
        )
        _limit(config, "provider_max_age_seconds", PROVIDER_MAX_AGE)

    def prepare(self, config, now):
        """Check the provider listing once for the whole pass."""
        mailboxes, forwarders, provider_until = _provider(config, now)
        return {
            "mailboxes": mailboxes,
            "forwarders": forwarders,
            "until": provider_until,
        }

    def derive(self, state, request, now):
        try:
            return self._derive(state, request)
        except (
            DatabaseError,
            ObjectDoesNotExist,
            MultipleObjectsReturned,
            ValidationError,
        ) as exc:
            # A fixed class name only: never the case, the address or the query.
            logger.info("identity capture refused: %s", type(exc).__name__)
            raise Refusal("not_derivable") from None

    def _derive(self, state, request):
        case = request["case"]
        try:
            public_ref = uuid.UUID(case)
        except ValueError, AttributeError, TypeError:
            raise Refusal("subject_unknown") from None
        app = (
            Application.objects.filter(public_ref=public_ref)
            .values("id", "email_key", "contact_verified_at")
            .first()
        )
        if app is None:
            raise Refusal("subject_unknown")
        key = app["email_key"]
        if key.startswith("erased:"):
            raise Refusal(
                "subject_erased"
            )  # an erased subject's tombstone key (erasure.catalog)
        if "@" not in key:
            raise Refusal(
                "subject_key_invalid"
            )  # neither an address key nor a tombstone: a corrupt row
        # The stored key as it is: a custodian digests `email_key(typed)`, which is this very key. Digesting
        # `email_key(key)` again would differ wherever `email_key` is not idempotent, miss a provider match and
        # read clear, a false clear, which is worse than a hold.
        mine = receipts.digest(key)
        # The very digest the guard binds into the scope: the sorted alias set of the case's one intake key.
        identities = receipts.digest(sorted({key}))
        if identities != request["identities"]:
            raise Refusal("identity_mismatch")

        aliases, conflicts, revocations = [], [], []
        answered = [
            _address(address)
            for address, used_at in ContactChallenge.objects.filter(
                application_id=app["id"]
            ).values_list("email_at_issue", "used_at")
            if used_at is not None
        ]
        verified = app["contact_verified_at"] is not None
        if not verified and not answered:
            status = PENDING
        elif verified and mine in answered:
            status = CONFIRMED
        else:
            status = UNPROVEN
            conflicts.append(_record(case, "verification_unproven", mine))
        conflicts += [
            _record(case, "challenge_other_address", other)
            for other in answered
            if other != mine
        ]

        for new_address, change in AddressChange.objects.filter(
            application_id=app["id"]
        ).values_list("new_address", "state"):
            moved = _address(new_address)
            if change == AddressChange.State.CONFIRMED:
                aliases.append(_record(case, "v2_confirmed_change", moved))
                revocations.append(_record(case, "v2_superseded_address", mine))
            elif change == AddressChange.State.PENDING:
                conflicts.append(_record(case, "v2_change_pending", moved))
            else:
                conflicts.append(_record(case, "v2_change_refused", moved))
        for other in (
            Application.objects.filter(email_key=key)
            .exclude(id=app["id"])
            .values_list("public_ref", flat=True)
        ):
            conflicts.append(
                _record(case, "shared_address", mine, receipts.digest(str(other)))
            )
        # Another case's change to this address holds this case in every state: a `conflict` row is an open identity
        # dispute for a person (see the module docstring), never a settled denial.
        for other in (
            AddressChange.objects.filter(new_address__iexact=key)
            .exclude(application_id=app["id"])
            .values_list("application_id", flat=True)
        ):
            conflicts.append(
                _record(case, "competing_change", mine, receipts.digest(str(other)))
            )

        if mine in state["mailboxes"]:
            conflicts.append(_record(case, "provider_mailbox", mine))
        if mine in state["forwarders"]:
            conflicts.append(_record(case, "provider_forwarder", mine))

        return Derived(
            identities=identities,
            lives_until=state["until"],
            streams={
                "current": [
                    {
                        "case": case,
                        "identities": identities,
                        "state": status,
                        "input": request["input"],
                    }
                ],
                "aliases": _ordered(aliases),
                "conflicts": _ordered(conflicts),
                "revocations": _ordered(revocations),
            },
        )


DERIVER = IdentityDeriver()
