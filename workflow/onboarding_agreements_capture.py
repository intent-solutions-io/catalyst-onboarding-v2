"""The agreements source's deriver: envelopes the provider holds for a person, and nothing the application merely says (dy7.9.6).

The agreements source of the seven-source onboarding cycle attests, for one obligation, what agreement history the person
already has: which envelopes exist for them in the agreement service, in what state, and that nothing else there, in the
first-generation record or in the member-on-file record, makes the obligation a repeat. `workflow.onboarding_capture` is
the producer; this module is its deriver for the `agreements` dataset. It reads a read-only projection of V2's own intent
rows (`READS`; workflow migrations 0016 and 0018 grant its role exactly those columns) and two supplier documents, the
agreement service's envelope listing (`envelope_listing.json`, written by `workflow.onboarding_agreements_supplier`) and the
custody listing of the sealed files (`custody_listing.json`, written by `workflow.onboarding_custody_supplier`), and it
creates, distributes, cancels and marks nothing: its only writes are its own capture and pin.

Provider state comes from the listing only. The status an instance claims (`issue_status`, `signing_status`) is compared
with the listing and never taken from it: an instance that says issued, or signed, while the listing says otherwise is an
exception, never a signature. A fact the producer cannot establish from the listing is not asserted, so an obligation that
needs it stays held (the December 6 rule: a missing receipt or source never establishes absence).

The supplier document (version 2): `{version, kind: "envelope_listing", canary, tenant, observed_at, complete, count,
envelopes}`. `canary` is `CANARY_DIGEST` (the supplier normalizes addresses as this module does), `tenant` is the digest of
the agreement account the listing was read from and must equal the producer's own `provider_tenant_sha256`, `complete` is
true only when the supplier reached the last page and the count matched, and each envelope is `{envelope, external,
template, status, distribution, created_at, completed_at, items, recipients: [{address, role, order, signing, expired}]}`,
every identifier a digest. `items` is the sorted digests of the envelope's item ids, or null when the supplier cannot give the
whole set (the service lists none, more than the bound or a repeated one), and null holds. An input that is missing, untrusted, malformed, incomplete, for another tenant or older than 180
seconds refuses every request (`input_missing`, `input_untrusted`, `input_malformed`, `input_stale`); so does a lapsed
writer fence (`input_stale`), and a pin never outlives the listing, the fence or the batch.

The custody document (version 1, dy7.9.20): `{version, kind: "custody_listing", canary, observed_at, complete, count, files:
[{key, cipher_sha256, size}]}`: for every sealed file in the custody storage directory, the digest of its name (`key`), the
SHA-256 of its exact bytes and their size, measured by a separate identity that holds no database login, no key and no network
(`workflow.onboarding_custody_supplier`). `canary` is `CUSTODY_CANARY_DIGEST`. It lives in the supplier's own directory
(`custody_inputs`, owned by `custody_inputs_uid`, a fourth identity). It refuses like the envelope listing (`input_missing`,
`input_untrusted`, `input_malformed` for a repeated file, `input_stale` after 180 seconds), but only for a request that needs
it: a completed instance of a gated type with a stored document. A person who has nothing stored is not held by it.

The producer's own configuration carries what the publisher's does: `provider_tenant_sha256`, `writer_fence_sha256`,
`single_writer_until` (the end of the single-writer interval the owner enrolled; a lapsed fence refuses the pass) and
`required_versions` (the approved template digest of each agreement kind), and `custody_inputs`, `custody_inputs_uid` and
optionally `custody_max_age_seconds` (can only tighten 180). The pin carries `tenant`,
`writer_fence_sha256` and `single_writer_until`, and the capture carries `tenant`, as `onboarding_sources.observe` requires.

What `onboarding_sources.qualify` requires, and so what is derived, by effect:
- The NDA's provider steps (`create_agreement`, `distribute_agreement`, `send_signing_link`): the target instrument (the
  instance the request's `input` names, which must be the case's own) with the digests of its template, document,
  recipients and external key, the target's envelope (from the listing: DRAFT or PENDING, the distribution, whether every
  slot is unsigned), the case's other instances as history, no custody and no exception.
- A continuation (`advance_agreements`, `countersign_agreement`, `provision`, `provision_create`, `provision_activate`,
  `initial_welcome`): the case's own history. Completed history of a gated type needs a custody row, which is emitted only
  when the stored document is proven (below); otherwise the continuation stays held.
- First credentials (`provision_invite`, `provision_welcome_password`): both instruments with their issue and completion
  times, completed envelopes, every required signature and, for each, a proven custody row.
- Every other effect, and the first NDA (`issue_nda`): every stream empty. That is possible only when the complete, fresh
  listing proves no envelope exists for the person's addresses, the case has no instance and nothing is historical.

The exceptions stream is the universal hold: any row in it makes `qualify` refuse. Each row is `{case, reason, instance}`
with `reason` one of `REASONS`: `duplicate_envelope`, `status_conflict`, `unknown_outcome`, `declined`, `expired`,
`cancelled`, `replaced`, `recipient_mismatch`, `foreign_envelope`, `historical`, `ended_stage`, `wrong_template`,
`custody_unproven`, `custody_mismatch`, `unplaceable`. The last two are no person's own state, so the publisher reports
them as faults and not as an expected hold (dy7.9.23, `onboarding_sources.FAULT_EXCEPTIONS`). An envelope the case's
instance names that the listing does not hold is `historical` (it may belong to another account, which includes the
adopted first-generation envelopes); so is any member-on-file record or imported first-generation agreement record for the
person's addresses, in any of the first-generation tables the importer keeps agreement history in (`HISTORY_TABLES`). A
first-generation record of no case keeps no personal column, so it can be placed only by its envelope: it is the person's
when the listing shows that envelope with one of the person's addresses. One that cannot be placed (an envelope the
listing does not hold) is `unplaceable` and holds every person while such a row exists, as when the listing does not cover
the first-generation account. `custody_unproven` is an instrument the listing shows completed whose type's gate is not
signing alone (`signing_and_custody`, the production setting for both kinds) and that has no stored document yet, or never
will (imported, adopted); `custody_mismatch` is one whose stored documents do not prove it (below): a file lost or changed,
or records that contradict each other. The application's own custody column never decides either. An envelope in the
listing for one of the person's addresses that none of the case's instances names is `foreign_envelope`. Nothing is
resolved here: the producer captures a conflict truthfully and the publisher holds it.

Custody proof (dy7.9.20). A completed instrument of a gated type gets a custody row `{case, kind, instance, version,
envelope, state: "document_verified"}` (the credential form adds `issued_at` and `completed_at`) only when ALL hold, none
of them read from `custody_status` or `signing_status`: (1) it has stored documents (`StoredDocument`, bound by instance), each
of this case's application and of this instance's envelope; (2) the digests of their item ids are exactly the `items` the
provider lists on the completed envelope (not null, none missing, none extra); (3) each has a `CustodyEnvelope`; (4) the file
that record names (its own `storage_key`, which differs from the document's when migrated) is in the custody listing with
the record's `cipher_sha256` and size. An instance with no stored document (imported, adopted, or not yet stored) never gets one,
so it stays held. The request's own `custody` claim (`stored_verified`) is compared by `qualify` with this row, so a claim
without proof, or a proof the application does not claim, is a mismatch and holds. What is proven, and what is not: the sealed
object each provider-listed item has is unchanged since it was sealed (the seal authenticates its name, key reference and plaintext
digest) and was bound to an insert-only row. It is not proven that the plaintext is the provider's signed PDF (agreements.storage
states that limit), and anyone who can write both the database and the volume as the application could fabricate a matching row and
file for an envelope that really completed. A pin rests on the custody listing as well as the envelope listing: it ends with the
earlier, so a file that goes missing shows in the next pass and no pin outlives the listing it rests on.
"""

import logging
import os
import uuid
from types import SimpleNamespace

from django.core.exceptions import (
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import DatabaseError, transaction

from agreements.models import (
    AgreementInstance,
    AgreementRecipient,
    AgreementTemplateVersion,
    CustodyEnvelope,
    EnvelopeAttempt,
    StoredDocument,
)
from agreements.services import template_digest
from applications.identity import email_key
from applications.models import (
    TERMINAL_STAGES,
    Application,
    MemberAgreementOnFile,
)
from correspondence.models import AddressChange
from firstgen.models import ImportedRecord

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import Derived, Refusal, read_input, require_fresh
from .onboarding_digests import (
    CANARY_DIGEST,
    CUSTODY_CANARY_DIGEST,
    custody_key_digest,
    item_digest,
    provider_template_digest,
    recipient_digest,
)

logger = logging.getLogger(__name__)

DATASET = "agreements-projection-1"
LISTING_FILE = "envelope_listing.json"
LISTING_VERSION = 2  # 2 (dy7.9.20): each entry carries `items`; a version-1 document is refused as malformed
LISTING_MAX_AGE = 180
CUSTODY_FILE = "custody_listing.json"  # the custody supplier's own document, in its own directory (`custody_inputs`)
CUSTODY_MAX_AGE = 180  # a configured bound can only tighten it
MAX_DOCUMENTS = 20  # stored documents examined for one instance (the supplier lists at most this many items); more is unproven
MAX_INSTANCES = (
    50  # agreement instances examined for one case; more is refused, never truncated
)
# The one list of what the projection reads. The COLUMNS of workflow migrations 0016 and 0018 are the grant; a test holds them equal.
READS = {
    "agreements_agreementinstance": (
        "agreement_type_id",
        "application_id",
        "cancel_requested_at",
        "envelope_id",
        "external_key",
        "id",
        "issue_status",
        "public_id",
        "replaced_at",
        "signing_status",
        "template_version_id",
    ),
    "agreements_agreementrecipient": (
        "email",
        "instance_id",
        "name",
        "required",
        "role",
        "signing_order",
        "who",
    ),
    "agreements_agreementtemplateversion": (
        "agreement_type_id",
        "id",
        "pdf_sha256",
        "provider_template_number",
        "provider_template_ref",
        "recipient_slots",
        "version",
    ),
    "agreements_agreementtype": ("gate", "id", "key"),
    "agreements_envelopeattempt": ("instance_id", "outcome"),
    "applications_application": ("email_key", "id", "public_ref", "stage"),
    "applications_memberagreementonfile": ("email_key",),
    "correspondence_addresschange": ("application_id", "new_address"),
    "firstgen_importedrecord": ("application_id", "v1_id", "v1_table"),
    # dy7.9.20: which documents the application holds for an instance and where each is sealed, never what they say: not the
    # plaintext digest or size, the key reference, the wrapping key or the sealing scheme.
    "agreements_storeddocument": (
        "application_id",
        "envelope_id",
        "id",
        "instance_id",
        "item_id",
    ),
    "agreements_custodyenvelope": (
        "cipher_sha256",
        "cipher_size",
        "document_id",
        "storage_key",
    ),
}
# The vocabulary of the supplier's document (a test holds it equal to the supplier's own).
STATUSES = ("DRAFT", "PENDING", "COMPLETED", "REJECTED", "CANCELLED", "UNKNOWN")
ROLES = ("CC", "SIGNER", "VIEWER", "APPROVER", "ASSISTANT", "UNKNOWN")
SIGNING = ("NOT_SIGNED", "SIGNED", "REJECTED", "UNKNOWN")
DISTRIBUTION = ("NONE", "EMAIL", "")
REASONS = (
    "duplicate_envelope",
    "status_conflict",
    "unknown_outcome",
    "declined",
    "expired",
    "cancelled",
    "replaced",
    "recipient_mismatch",
    "foreign_envelope",
    "historical",
    "ended_stage",
    "wrong_template",
    "custody_unproven",
    "custody_mismatch",
    "unplaceable",
)
# The first-generation tables whose rows are agreement history: a row of any of them for the person is an agreement this
# producer cannot see the document of (the importer keeps `agreement`, `legacy_agreement_import`, `ua_details_capture` and
# `signing_history` as records; firstgen/importer.py, firstgen/signing_history.py).
HISTORY_TABLES = (
    "agreement",
    "legacy_agreement_import",
    "ua_details_capture",
    "signing_history",
)
PLACEABLE = "ua_details_capture"  # the one table whose unattached row names an envelope (its v1_id)
MAX_UNATTACHED = 5000  # more unattached rows than this are refused, never sampled
# The gate an agreement type needs no stored document under. Any other value, or none, is read as needing one.
SIGNING_ONLY = "signing"
# Stages that end a case. A lapsed case is reopened only by a reply or a signature, never by new work of this kind.
ENDED_STAGES = frozenset({*TERMINAL_STAGES, "lapsed"})
# What an instance may claim for what the listing shows: (issue_status, signing_status) -> (listing status, progress of the
# required signatures). Anything else an instance claims is `status_conflict`, never a state a step rests on.
EXPECTED = {
    ("distribute_pending", "not_started"): ("DRAFT", "none"),
    ("issued", "not_started"): ("PENDING", "none"),
    ("issued", "partially_signed"): ("PENDING", "some"),
    ("issued", "signing_complete_observed"): ("COMPLETED", "all"),
    ("issued", "signing_complete_verified"): ("COMPLETED", "all"),
}
CONFLICTING_ISSUE = ("held", "created", "failed_needs_staff")
UNCERTAIN_ISSUE = ("create_uncertain", "distribute_uncertain")
CANCELLED_ISSUE = ("cancel_pending", "cancel_uncertain", "cancelled")
UNCERTAIN_ATTEMPTS = ("sending", "unknown")
# Bumped whenever a rule below changes what a capture says, so a pin from before the change is never accepted after it.
RULES = 5
QUERY_SHA256 = receipts.digest(
    {
        "dataset": DATASET,
        "reads": READS,
        "rules": RULES,
        "expected": {f"{k[0]}/{k[1]}": list(v) for k, v in EXPECTED.items()},
        "reasons": list(REASONS),
        "ended": sorted(ENDED_STAGES),
        "history_tables": list(HISTORY_TABLES),
    }
)


def _limit(config, name, default):
    """A freshness bound: the default, or a configured one that can only tighten it."""
    value = config.get(name, default)
    sources.require(type(value) is int and 0 < value <= default)
    return value


def _address(value):
    return recipient_digest(value)


def _ordered(rows):
    """Deterministic and never collapsed: two identical records are two records."""
    return sorted(rows, key=receipts.digest)


def _listing(config, now):
    """The supplier's envelope listing, checked once: the entries indexed three ways, and the time its pin may rest on."""
    doc = read_input(config, LISTING_FILE)
    try:
        sources.require(
            isinstance(doc, dict)
            and set(doc)
            == {
                "version",
                "kind",
                "canary",
                "tenant",
                "observed_at",
                "complete",
                "count",
                "envelopes",
            }
            and type(doc["version"]) is int
            and doc["version"] == LISTING_VERSION
            and doc["kind"] == "envelope_listing"
            and doc["canary"] == CANARY_DIGEST
            and doc["complete"] is True
            and isinstance(doc["envelopes"], list)
            and type(doc["count"]) is int
            and doc["count"] == len(doc["envelopes"])
            and type(doc["observed_at"]) is int
            and sources.hex_digest(doc["tenant"])
        )
    except ValueError:
        raise Refusal("input_malformed") from None
    if doc["tenant"] != config["provider_tenant_sha256"]:
        raise Refusal(
            "input_untrusted"
        )  # a listing read from another account proves nothing about this one
    by_envelope, by_external, by_address = {}, {}, {}
    try:
        for entry in doc["envelopes"]:
            sources.require(
                isinstance(entry, dict)
                and set(entry)
                == {
                    "envelope",
                    "external",
                    "template",
                    "status",
                    "distribution",
                    "created_at",
                    "completed_at",
                    "items",
                    "recipients",
                }
                and sources.hex_digest(entry["envelope"])
                and entry["envelope"] not in by_envelope
                and sources.hex_digest(entry["external"])
                and (entry["template"] == "" or sources.hex_digest(entry["template"]))
                and entry["status"] in STATUSES
                and entry["distribution"] in DISTRIBUTION
                and type(entry["created_at"]) is int
                and 0 < entry["created_at"] <= doc["observed_at"]
                and (
                    entry["completed_at"] is None
                    or (
                        type(entry["completed_at"]) is int
                        and 0 < entry["completed_at"] <= doc["observed_at"]
                    )
                )
                and isinstance(entry["recipients"], list)
                and (
                    entry["items"] is None
                    or (
                        isinstance(entry["items"], list)
                        and 0 < len(entry["items"]) <= MAX_DOCUMENTS
                        and all(sources.hex_digest(i) for i in entry["items"])
                        and len(set(entry["items"])) == len(entry["items"])
                    )
                )
            )
            for recipient in entry["recipients"]:
                sources.require(
                    isinstance(recipient, dict)
                    and set(recipient)
                    == {"address", "role", "order", "signing", "expired"}
                    and sources.hex_digest(recipient["address"])
                    and recipient["role"] in ROLES
                    and (recipient["order"] is None or type(recipient["order"]) is int)
                    and recipient["signing"] in SIGNING
                    and type(recipient["expired"]) is bool
                )
            by_envelope[entry["envelope"]] = [entry]
            by_external.setdefault(entry["external"], []).append(entry)
            for address in {r["address"] for r in entry["recipients"]}:
                by_address.setdefault(address, []).append(entry)
    except ValueError:
        raise Refusal("input_malformed") from None
    max_age = _limit(config, "listing_max_age_seconds", LISTING_MAX_AGE)
    require_fresh(doc["observed_at"], now, max_age)
    return {
        "by_envelope": by_envelope,
        "by_external": by_external,
        "by_address": by_address,
        "until": doc["observed_at"] + max_age,
        "tenant": doc["tenant"],
    }


def _custody_listing(config, now):
    """The custody supplier's listing of every sealed file, checked once: `{digest of file name: (digest of its bytes, its
    size)}` and the time a pin resting on it may last. Its own directory and identity (`custody_inputs`,
    `custody_inputs_uid`), never the envelope listing's. Missing, untrusted, malformed (a repeated file included),
    incomplete, from a foreign tool (the canary) or older than the bound refuses; a custody row is never inferred."""
    doc = read_input(
        {
            **config,
            "inputs": config["custody_inputs"],
            "inputs_uid": config["custody_inputs_uid"],
        },
        CUSTODY_FILE,
    )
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
                "count",
                "files",
            }
            and type(doc["version"]) is int
            and doc["version"] == 1
            and doc["kind"] == "custody_listing"
            and doc["canary"] == CUSTODY_CANARY_DIGEST
            and doc["complete"] is True
            and isinstance(doc["files"], list)
            and type(doc["count"]) is int
            and doc["count"] == len(doc["files"])
            and type(doc["observed_at"]) is int
        )
        files = {}
        for item in doc["files"]:
            sources.require(
                isinstance(item, dict)
                and set(item) == {"key", "cipher_sha256", "size"}
                and sources.hex_digest(item["key"])
                and sources.hex_digest(item["cipher_sha256"])
                and type(item["size"]) is int
                and item["size"] >= 0
                and item["key"] not in files
            )
            files[item["key"]] = (item["cipher_sha256"], item["size"])
    except ValueError:
        raise Refusal("input_malformed") from None
    max_age = _limit(config, "custody_max_age_seconds", CUSTODY_MAX_AGE)
    require_fresh(doc["observed_at"], now, max_age)
    return {"files": files, "until": doc["observed_at"] + max_age}


def _entries(state, envelope, external):
    """Every listing entry the instance's envelope id or external key names, each once."""
    found = []
    for entry in (
        *(state["by_envelope"].get(envelope, ()) if envelope else ()),
        *state["by_external"].get(external, ()),
    ):
        if not any(entry is other for other in found):
            found.append(entry)
    return found


def _progress(entry, required):
    """`none`, `some` or `all` of the instance's required recipients have signed, by the listing."""
    signers = [r for r in entry["recipients"] if (r["address"], r["role"]) in required]
    signed = [r for r in signers if r["signing"] == "SIGNED"]
    if signers and len(signed) == len(signers):
        return "all"
    return (
        "some" if any(r["signing"] == "SIGNED" for r in entry["recipients"]) else "none"
    )


def _assess(instance, state, attempts):
    """The facts of one instance from what it claims and what the listing shows, with every reason it cannot be relied on.

    `instance` is the producer's own view of the instance. Nothing here takes a provider fact from the instance's own
    status columns: they are compared with the listing and a disagreement is a reason."""
    reasons = set()
    issue, signing = instance["issue_status"], instance["signing_status"]
    if instance["replaced_at"] or issue == "superseded":
        reasons.add("replaced")
    if (
        instance["cancel_requested_at"]
        or issue in CANCELLED_ISSUE
        or signing == "cancelled"
    ):
        reasons.add("cancelled")
    if issue in UNCERTAIN_ISSUE or any(o in UNCERTAIN_ATTEMPTS for o in attempts):
        reasons.add("unknown_outcome")
    if issue in CONFLICTING_ISSUE:
        reasons.add("status_conflict")
    if signing == "declined":
        reasons.add("declined")
    if signing == "expired":
        reasons.add("expired")
    envelope = (
        receipts.digest(instance["envelope_id"]) if instance["envelope_id"] else ""
    )
    external = receipts.digest(instance["external_key"])
    found = _entries(state, envelope, external)
    facts = {
        "entry": None,
        "progress": None,
        "unsigned": False,
        "custody": False,
        "envelope": envelope,
        "external": external,
        "found": found,
    }
    if len(found) > 1:
        reasons.add("duplicate_envelope")
    if not instance["envelope_id"]:
        if found:
            reasons.add(
                "unknown_outcome"
            )  # an envelope may exist that nothing here recorded
        elif issue != "create_pending":
            reasons.add(
                "status_conflict"
            )  # a step rests on a created envelope, or on the request to create one
        facts["reasons"] = reasons
        return facts
    if not found:
        reasons.add(
            "historical"
        )  # absent from this account's listing: another account's, or the first generation's
        facts["reasons"] = reasons
        return facts
    if len(found) > 1:
        facts["reasons"] = reasons
        return facts
    entry = found[0]
    facts["entry"] = entry
    if entry["envelope"] != envelope or entry["external"] != external:
        reasons.add("foreign_envelope")
    if entry["template"] != instance["template"]:
        reasons.add("wrong_template")
    claimed = sorted(
        (recipient_digest(r["email"]), r["role"], r["signing_order"])
        for r in instance["recipients"]
    )
    listed = sorted(
        (r["address"], r["role"], r["order"] if r["order"] is not None else -1)
        for r in entry["recipients"]
    )
    if claimed != listed:
        reasons.add("recipient_mismatch")
    required = {
        (recipient_digest(r["email"]), r["role"])
        for r in instance["recipients"]
        if r["required"]
    }
    if entry["status"] == "CANCELLED":
        reasons.add("cancelled")
    elif entry["status"] == "REJECTED" or any(
        r["signing"] == "REJECTED" for r in entry["recipients"]
    ):
        reasons.add("declined")
    elif entry["status"] == "UNKNOWN" or any(
        r["signing"] == "UNKNOWN" or r["role"] == "UNKNOWN" for r in entry["recipients"]
    ):
        reasons.add("status_conflict")
    if any(r["expired"] for r in entry["recipients"]):
        reasons.add("expired")
    progress = _progress(entry, required)
    facts["progress"] = progress
    facts["unsigned"] = all(r["signing"] == "NOT_SIGNED" for r in entry["recipients"])
    expected = EXPECTED.get((issue, signing))
    if expected is None:
        if not reasons:
            reasons.add("status_conflict")
    elif expected != (entry["status"], progress) or (
        expected[1] == "none" and not facts["unsigned"]
    ):
        # The application's own state disagrees with the provider's: a row that says signed while the listing says
        # pending is never a signature.
        if not reasons & {"cancelled", "declined", "expired"}:
            reasons.add("status_conflict")
    facts["reasons"] = reasons
    return facts


class AgreementsDeriver:
    source = "agreements"
    dataset = DATASET
    query_sha256 = QUERY_SHA256

    def check_config(self, config):
        """The writer fence, the tenant and the approved versions are checked with the rest of the configuration, before
        anything is read; a fault aborts the pass (every pin withdrawn) rather than refusing one request."""
        sources.require(sources.hex_digest(config.get("provider_tenant_sha256")))
        sources.require(sources.hex_digest(config.get("writer_fence_sha256")))
        sources.require(
            type(config.get("single_writer_until")) is int
            and config["single_writer_until"] > 0
        )
        required = config.get("required_versions")
        sources.require(
            isinstance(required, dict)
            and required
            and all(
                isinstance(kind, str) and sources.hex_digest(version)
                for kind, version in required.items()
            )
        )
        _limit(config, "listing_max_age_seconds", LISTING_MAX_AGE)
        # dy7.9.20: the custody supplier is a fourth identity with a directory of its own: it is neither the producer, the
        # envelope supplier nor the publisher, and its directory is none of the producer's own.
        uids = [
            config.get(k)
            for k in (
                "capture_uid",
                "inputs_uid",
                "publisher_uid",
                "custody_inputs_uid",
            )
        ]
        sources.require(all(type(u) is int and u > 0 for u in uids))
        sources.require(len(set(uids)) == 4)
        sources.require(config.get("custody_inputs") not in (None, ""))
        paths = [
            os.path.realpath(os.fspath(config[k]))
            for k in ("pins", "captures", "inputs", "custody_inputs")
        ]
        sources.require(len(set(paths)) == 4)
        _limit(config, "custody_max_age_seconds", CUSTODY_MAX_AGE)

    def prepare(self, config, now):
        if now >= config["single_writer_until"]:
            # The single-writer interval the owner enrolled has ended: nothing here can say who else may be writing.
            raise Refusal("input_stale")
        state = _listing(config, now)
        state["fence"] = config["writer_fence_sha256"]
        state["fence_until"] = config["single_writer_until"]
        state["until"] = min(state["until"], config["single_writer_until"])
        state["required"] = dict(config["required_versions"])
        # the completed instances this pass left without a custody row, by the reason
        state["unproven"] = {"custody_unproven": set(), "custody_mismatch": set()}
        try:
            state["custody"] = _custody_listing(config, now)
        except Refusal as exc:
            # Refused only for a request that needs the proof (a completed instance with stored documents): the supplier
            # of this one input being down must not hold a person who has nothing stored yet.
            state["custody"] = exc
        try:
            with transaction.atomic():
                state["unplaceable"] = self._unplaceable(state)
        except DatabaseError:
            state["unplaceable"] = (
                None  # the requests meet the same fault and refuse on their own
            )
        return state

    @staticmethod
    def report(state):
        """Counts for the pass's output, each a code and an integer, never an identifier: how many imported first-generation
        agreement records of no case the listing cannot place (while it is above zero every subject is held, a hold-all), and
        how many completed agreements of this pass's cases stayed `custody_unproven` or `custody_mismatch`."""
        counts = {
            "unplaceable_unattached_records": state.get("unplaceable"),
            **{why: len(ids) for why, ids in state.get("unproven", {}).items()},
        }
        return {name: count for name, count in counts.items() if count}

    @staticmethod
    def _unplaceable(state):
        """The unattached records no listed envelope places: a record of a table that names no envelope, and an
        `ua_details_capture` record whose envelope the listing does not hold. At least the bound when it is exceeded."""
        unplaced = ImportedRecord.objects.filter(
            application__isnull=True, v1_table__in=HISTORY_TABLES
        )
        count = unplaced.exclude(v1_table=PLACEABLE).count()
        envelopes = list(
            unplaced.filter(v1_table=PLACEABLE).values_list("v1_id", flat=True)[
                : MAX_UNATTACHED + 1
            ]
        )
        return count + sum(
            1
            for envelope in envelopes
            if not envelope or not state["by_envelope"].get(receipts.digest(envelope))
        )

    def derive(self, state, request, now):
        try:
            # A savepoint inside the pass's one REPEATABLE READ transaction: a statement that fails (a timeout, a lock)
            # rolls back to it, so the next request is derived on the same snapshot and only this one is refused.
            with transaction.atomic():
                return self._derive(state, request)
        except (
            DatabaseError,
            ObjectDoesNotExist,
            MultipleObjectsReturned,
            ValidationError,
        ) as exc:
            # A fixed class name only: never the case, the address or the query.
            logger.info("agreements capture refused: %s", type(exc).__name__)
            raise Refusal("not_derivable") from None

    def _derive(self, state, request):
        effect, case = request["effect"], request["case"]
        if effect not in sources.EFFECTS:
            raise Refusal("not_derivable")
        try:
            public_ref = uuid.UUID(case)
        except ValueError, AttributeError, TypeError:
            raise Refusal("subject_unknown") from None
        app = (
            Application.objects.filter(public_ref=public_ref)
            .values("id", "email_key", "stage")
            .first()
        )
        if app is None:
            raise Refusal("subject_unknown")
        key = app["email_key"]
        if key.startswith("erased:"):
            raise Refusal("subject_erased")
        if "@" not in key:
            raise Refusal("subject_key_invalid")
        identities = receipts.digest(sorted({key}))
        if identities != request["identities"]:
            raise Refusal("identity_mismatch")

        # The stored key as it is; an address change is digested as typed (the supplier's own rule). Every address the case
        # holds is searched, in the listing and in the records of an earlier agreement.
        keys = {key}
        digests = {receipts.digest(key)}
        for new_address in AddressChange.objects.filter(
            application_id=app["id"]
        ).values_list("new_address", flat=True):
            digests.add(_address(new_address))
            try:
                keys.add(email_key(new_address))
            except ValueError, AttributeError:
                pass  # an address with no key matches no record; its digest still searches the listing
        instances = self._instances(app["id"])
        facts = [self._facts(instance, state) for instance in instances]

        extra = {}  # reasons about the person or the case, not one instance
        if app["stage"] in ENDED_STAGES:
            extra["ended_stage"] = ""
        if (
            MemberAgreementOnFile.objects.filter(email_key__in=keys).exists()
            or ImportedRecord.objects.filter(
                v1_table__in=HISTORY_TABLES, application__email_key__in=keys
            ).exists()
        ):
            extra["historical"] = ""
        extra |= dict.fromkeys(self._unattached_history(state, digests), "")
        own = [id(entry) for f in facts for entry in f["found"]]
        for address in sorted(digests):
            if any(id(e) not in own for e in state["by_address"].get(address, ())):
                extra["foreign_envelope"] = ""

        target = None
        if effect in sources.NDA_STEPS:
            target = self._target(instances, request)
        until = state["until"]
        for instance, f in zip(instances, facts):
            self._versions(instance, f, effect, target, state)
            if (
                f["entry"] is not None
                and f["entry"]["status"] == "COMPLETED"
                and instance["gate"] != SIGNING_ONLY
            ):
                # A completed agreement whose type owes a stored, verified document holds unless the stored document is
                # proven independently (`_custody`), whatever the application's own custody column says.
                f["custody"], listed_until = self._custody(
                    instance, f, app["id"], state
                )
                if listed_until is not None:
                    until = min(
                        until, listed_until
                    )  # a pin never outlives the custody listing it rests on
                if not f["custody"]:
                    nothing_stored = listed_until is None
                    why = "custody_unproven" if nothing_stored else "custody_mismatch"
                    f["reasons"].add(why)
                    state["unproven"][why].add(instance["id"])
            applicants = {
                recipient_digest(r["email"])
                for r in instance["recipients"]
                if r["who"] == "applicant"
            }
            if not applicants & digests:
                # An agreement whose applicant slot is not one of this person's addresses is another person's.
                f["reasons"].add("recipient_mismatch")
        if effect in sources.CREDENTIALS:
            for f in facts:
                if f["entry"] is not None and f["entry"]["completed_at"] is None:
                    f["reasons"].add(
                        "status_conflict"
                    )  # a completion time the provider did not give is not invented

        exceptions = [
            {"case": case, "reason": reason, "instance": ref}
            for reason, ref in extra.items()
        ]
        for instance, f in zip(instances, facts):
            exceptions += [
                {"case": case, "reason": reason, "instance": instance["ref"]}
                for reason in f["reasons"]
            ]
        streams = self._rows(case, effect, request, instances, facts, target)
        streams["exceptions"] = _ordered(exceptions)
        return Derived(
            identities=identities,
            lives_until=until,
            capture_extra={"tenant": state["tenant"]},
            pin_extra={
                "tenant": state["tenant"],
                "writer_fence_sha256": state["fence"],
                "single_writer_until": state["fence_until"],
            },
            streams=streams,
        )

    @staticmethod
    def _custody(instance, f, app_id, state):
        """`(proven, until)` for one completed instance of a type whose gate needs a stored document (dy7.9.20).

        Proven only when every fact is independent of what the application says about custody: the instance has stored
        documents bound to this case, this instance and this envelope; the set of their items is exactly the set the provider
        lists on the completed envelope (no missing, extra or unknown item); each has a custody record; and the file each
        record names is in the custody supplier's listing with the same digest and size. `until` is when the custody listing
        this read rests on ends (None when it was not consulted: an instance with no stored document is never proven, and
        then no listing is needed to say so). The caller tells by it whether nothing is stored (`custody_unproven`) or what
        is stored proves nothing (`custody_mismatch`). A custody listing that is refused refuses the request only when it is
        needed."""
        entry = f["entry"]
        documents = list(
            StoredDocument.objects.filter(instance_id=instance["id"]).values(
                "id", "application_id", "envelope_id", "item_id"
            )[: MAX_DOCUMENTS + 1]
        )
        if not documents:
            return (
                False,
                None,
            )  # imported, adopted or not yet stored: nothing here to prove
        listing = state["custody"]
        if isinstance(listing, Refusal):
            raise listing
        until = listing["until"]
        if (
            len(documents) > MAX_DOCUMENTS
            or entry["items"] is None
            or f["progress"] != "all"
            or any(
                d["application_id"] != app_id
                or not instance["envelope_id"]
                or d["envelope_id"] != instance["envelope_id"]
                for d in documents
            )
        ):
            return False, until
        try:
            stored = {item_digest(d["item_id"]) for d in documents}
        except ValueError:
            return False, until
        if len(stored) != len(documents) or stored != set(entry["items"]):
            return False, until
        sealed = {
            row["document_id"]: row
            for row in CustodyEnvelope.objects.filter(
                document_id__in=[d["id"] for d in documents]
            ).values("document_id", "storage_key", "cipher_sha256", "cipher_size")
        }
        if set(sealed) != {d["id"] for d in documents}:
            return False, until
        for row in sealed.values():
            try:
                key = custody_key_digest(row["storage_key"])
            except ValueError:
                return False, until
            if listing["files"].get(key) != (row["cipher_sha256"], row["cipher_size"]):
                return False, until
        return True, until

    @staticmethod
    def _unattached_history(state, digests):
        """The reasons first-generation agreement records of no case give to hold this person. The importer keeps no
        personal column of such a row, so it can be placed only by its envelope: a `ua_details_capture` row whose envelope
        the listing holds is the person's when one of the person's addresses is a recipient of it (`historical`), and
        another's when none is. Any other row, or an envelope the listing does not hold, cannot be placed, so it holds
        everybody (`unplaceable`: a missing record never proves absence)."""
        unplaced = ImportedRecord.objects.filter(
            application__isnull=True, v1_table__in=HISTORY_TABLES
        )
        reasons = set()
        if unplaced.exclude(v1_table=PLACEABLE).exists():
            # a record of another table has no envelope this producer can place
            reasons.add("unplaceable")
        envelopes = list(
            unplaced.filter(v1_table=PLACEABLE).values_list("v1_id", flat=True)[
                : MAX_UNATTACHED + 1
            ]
        )
        if len(envelopes) > MAX_UNATTACHED:
            raise Refusal("not_derivable")
        for envelope in envelopes:
            listed = (
                state["by_envelope"].get(receipts.digest(envelope))
                if envelope
                else None
            )
            if not listed:
                reasons.add("unplaceable")
            elif any(
                r["address"] in digests for entry in listed for r in entry["recipients"]
            ):
                reasons.add("historical")
        return reasons

    @staticmethod
    def _instances(app_id):
        rows = list(
            AgreementInstance.objects.filter(application_id=app_id)
            .order_by("id")
            .values(
                "id",
                "public_id",
                "agreement_type__key",
                "template_version_id",
                "external_key",
                "envelope_id",
                "issue_status",
                "signing_status",
                "replaced_at",
                "cancel_requested_at",
                "agreement_type__gate",
            )[: MAX_INSTANCES + 1]
        )
        if len(rows) > MAX_INSTANCES:
            raise Refusal("not_derivable")
        versions = {
            v["id"]: v
            for v in AgreementTemplateVersion.objects.filter(
                id__in={r["template_version_id"] for r in rows}
            ).values(
                "id",
                "version",
                "provider_template_ref",
                "provider_template_number",
                "recipient_slots",
                "pdf_sha256",
                "agreement_type__key",
            )
        }
        instances = []
        for row in rows:
            version = versions[row["template_version_id"]]
            recipients = list(
                AgreementRecipient.objects.filter(instance_id=row["id"])
                .order_by("signing_order")
                .values("who", "role", "signing_order", "required", "email", "name")
            )
            instances.append(
                {
                    **row,
                    "ref": str(row["public_id"]),
                    "kind": row["agreement_type__key"],
                    "gate": row["agreement_type__gate"],
                    "recipients": recipients,
                    # The application's own digest of its approved version, by its own function: the two cannot drift.
                    "version": template_digest(
                        SimpleNamespace(
                            agreement_type=SimpleNamespace(
                                key=version["agreement_type__key"]
                            ),
                            version=version["version"],
                            provider_template_ref=version["provider_template_ref"],
                            provider_template_number=version[
                                "provider_template_number"
                            ],
                            recipient_slots=version["recipient_slots"],
                            pdf_sha256=version["pdf_sha256"],
                        )
                    ),
                    "template": provider_template_digest(
                        version["provider_template_number"]
                    ),
                    "pdf": version["pdf_sha256"],
                    "participants": receipts.digest(recipients),
                }
            )
        return instances

    @staticmethod
    def _facts(instance, state):
        attempts = list(
            EnvelopeAttempt.objects.filter(instance_id=instance["id"]).values_list(
                "outcome", flat=True
            )
        )
        return _assess(instance, state, attempts)

    @staticmethod
    def _target(instances, request):
        try:
            ref = str(uuid.UUID(str(request["input"])))
        except ValueError:
            raise Refusal("not_derivable") from None
        for instance in instances:
            if instance["ref"] == ref:
                return instance
        raise Refusal("not_derivable")  # not the case's own instance: never read

    @staticmethod
    def _versions(instance, f, effect, target, state):
        """A step of an agreement, and the first credentials, rest on the approved template version of each kind."""
        if effect in sources.CREDENTIALS or (
            effect in sources.NDA_STEPS and instance is target
        ):
            if state["required"].get(instance["kind"]) != instance["version"]:
                f["reasons"].add("wrong_template")

    @staticmethod
    def _base(case, instance, f):
        return {
            "case": case,
            "kind": instance["kind"],
            "instance": instance["ref"],
            "version": instance["version"],
            "envelope": f["envelope"],
        }

    def _history(self, case, instance, f, countersign):
        """The own-history rows of one instance, as `qualify` derives them from the case's own history."""
        base = self._base(case, instance, f)
        out = {"instruments": [base], "envelopes": [], "signatures": [], "custody": []}
        entry = f["entry"]
        if entry is None or entry["status"] not in ("DRAFT", "PENDING", "COMPLETED"):
            return out
        out["envelopes"].append({**base, "status": entry["status"]})
        if entry["status"] == "COMPLETED" and f["progress"] == "all":
            out["signatures"].append({**base, "state": "all_required_verified"})
            if f["custody"]:
                out["custody"].append({**base, "state": "document_verified"})
        elif (
            countersign is not None
            and instance["ref"] == countersign
            and entry["status"] == "PENDING"
            and self._applicant_only(instance, entry)
        ):
            out["signatures"].append(
                {**base, "state": "applicant_verified_company_outstanding"}
            )
        return out

    @staticmethod
    def _applicant_only(instance, entry):
        """The applicant has signed and the company has not, by the listing."""
        signed = {
            (r["address"], r["role"]): r["signing"] == "SIGNED"
            for r in entry["recipients"]
        }
        applicant = [
            signed.get((recipient_digest(r["email"]), r["role"]))
            for r in instance["recipients"]
            if r["who"] == "applicant"
        ]
        company = [
            signed.get((recipient_digest(r["email"]), r["role"]))
            for r in instance["recipients"]
            if r["who"] == "staff"
        ]
        return (
            bool(applicant)
            and all(s is True for s in applicant)
            and bool(company)
            and all(s is False for s in company)
        )

    def _rows(self, case, effect, request, instances, facts, target):
        streams = {"instruments": [], "envelopes": [], "signatures": [], "custody": []}
        countersign = request["input"] if effect == sources.COUNTERSIGN else None
        for instance, f in zip(instances, facts):
            if effect in sources.NDA_STEPS and instance is target:
                continue
            if effect in sources.CREDENTIALS:
                self._credential_rows(case, instance, f, streams)
                continue
            for name, rows in self._history(case, instance, f, countersign).items():
                streams[name] += rows
        if target is not None:
            f = facts[instances.index(target)]
            instrument = {
                "kind": target["kind"],
                "case": case,
                "instance": target["ref"],
                "version": target["version"],
                "provider_pdf_sha256": target["pdf"],
                "participants": target["participants"],
                "external": f["external"],
            }
            streams["instruments"].append(instrument)
            entry = f["entry"]
            if entry is not None:
                streams["envelopes"].append(
                    {
                        **instrument,
                        "envelope": f["envelope"],
                        "status": entry["status"],
                        "distribution": entry["distribution"],
                        "all_slots_unsigned": f["unsigned"],
                    }
                )
        return {name: _ordered(rows) for name, rows in streams.items()}

    def _credential_rows(self, case, instance, f, streams):
        entry = f["entry"]
        base = {
            "kind": instance["kind"],
            "version": instance["version"],
            "envelope": f["envelope"],
            "case": case,
        }
        if entry is None or entry["completed_at"] is None:
            return  # no time the provider gave is no time: the obligation's two instruments are then not shown, and held
        row = {
            **base,
            "issued_at": entry["created_at"],
            "completed_at": entry["completed_at"],
        }
        streams["instruments"].append(row)
        if entry["status"] == "COMPLETED":
            streams["envelopes"].append({**row, "state": "completed"})
            if f["progress"] == "all":
                streams["signatures"].append({**row, "state": "all_required_verified"})
                if f["custody"]:
                    streams["custody"].append({**row, "state": "document_verified"})


DERIVER = AgreementsDeriver()
