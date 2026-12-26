"""dy7.9.3: the custodian capture kit and the identity source's independent producer.

Until this change nothing outside the tests wrote an external source's pin or capture. `workflow.onboarding_capture`
is the one kit that does, for any dataset; `workflow.onboarding_identity_capture` is the identity deriver (the restored
first-generation archive's addresses, a projection of V2's challenges and address changes, and the provider's recipient
proof); `catalyst_onboarding_capture identity` is its entry point, run as its own SELECT-only database login. These
tests drive the real producer into the real publisher (`onboarding_sources.observe`/`run_role`) and the real guard
reader, with the publisher estate of tests/test_onboarding_sources.py, and use synthetic subjects only. A conflict is
captured truthfully and held; nothing here ever clears one.
"""

import ast
import hashlib
import importlib
import json
import os
import re
import time
import unicodedata
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone
from psycopg import errors

from applications.identity import email_key
from applications.models import Application, ContactChallenge
from config import guards, runtime
from correspondence.models import AddressChange
from tests.support import ROOT, manage_as_owner
from tests.test_db_roles import connect  # noqa: F401  (fixture)
from tests.test_firstgen_list import case, dump, intake, revision
from tests.test_firstgen_list import run as run_list
from tests.test_intake import post
from tests.test_mailhost_supplier import (
    KEY as HOST_KEY,
    FakeHost,
    box,
    connector,
    forward,
    material,  # noqa: F401  (fixture)
)
from tests.test_onboarding_sources import _streams, publisher_estate  # noqa: F401
from tests.test_sent_supplier import run_cycle
from tests.test_source_role import (
    GRANTED as SOURCE_GRANTED,
    GRANTS as SOURCE_GRANTS,
    LISTS,
    NOT_HELD,
    ROLES,
    as_source,
)
from workflow import onboarding_capture as kit
from workflow import onboarding_guard as guard
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_mailhost_supplier as mailhost
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_capture as command
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction

MIGRATION = importlib.import_module(
    "workflow.migrations.0012_capture_identity_role_grants"
)
RETIRED = receipts.digest("synthetic retirement receipt")
DANGLING = 2_000_000_000  # an id no row has: foreign keys are deferred, and these rows are never committed
UNITS = ROOT / "deploy" / "production"
# A frozen value: the producer's own query identity. It changes only when what the projection reads, or a rule that
# changes what a capture says, changes, and then this line is the review that says so.
QUERY_SHA256_FROZEN = "9813c1d87c0d595877fb0c9adbc4c779857aef0c2b7e259fe632281799872b6e"
# The canary every custodian document carries: the digest of one fixed synthetic address, normalized as the producer
# compares addresses (fullwidth capital, case, a sharp s and an IDN domain). Frozen here and in the module docstring.
CANARY_ADDRESS_FROZEN = "Ｃanary.Ünï+ß@Exämple.TEST"
CANARY_KEY_FROZEN = "canary.ünï+ss@xn--exmple-cua.test"
CANARY_DIGEST_FROZEN = (
    "056bbdd6740c022808d31f7cc23010b530eb220f39beded5e000ffa48096cac7"
)


DROP = object()  # a field a test leaves out of a document
FIRSTGEN_FILE = "firstgen_addresses.json"


def key_digest(address):
    return identity._address(address)


# --- the estate: one real submission, the real batch, the real inputs ----------------------------------------------


def build(estate, tmp_path, client):
    cfg = estate.configs["identity"]
    # The publisher and the producer agree on the dataset and on the producer's own query identity.
    cfg.update(dataset=identity.DATASET, query_sha256=identity.QUERY_SHA256)
    uid = cfg["capture_uid"]
    # The supplier of the inputs is a third identity: neither the producer nor the identity publisher.
    supplier = estate.owner + 5000
    inputs = estate.private(tmp_path / "identity-inputs", supplier)
    assert post(client).status_code == 302
    app = Application.objects.get()
    request = cycle._request(PendingAction.objects.get(kind=sources.VERIFY))
    # dy7.9.21: the first-generation list is root's file in root's directory (the estate operator here), outside `inputs`,
    # and the producer's configuration names its place and the SHA-256 of its bytes.
    pinned = estate.private(tmp_path / "firstgen-list", estate.owner)
    listing = pinned / FIRSTGEN_FILE
    config = {
        "firstgen_file": str(listing),
        "firstgen_sha256": "0" * 64,
        "capture_uid": uid,
        "inputs_uid": supplier,
        "publisher_uid": estate.uids["identity"],
        "pins": cfg["pins"],
        "captures": cfg["captures"],
        "inputs": inputs,
        "batch_directory": estate.queue,
        "dataset": identity.DATASET,
        "retirement_receipt": RETIRED,
    }
    cap = SimpleNamespace(
        estate=estate,
        app=app,
        address=app.email_key,
        mine=key_digest(app.email_key),
        request=request,
        config=config,
        uid=uid,
        supplier=supplier,
        inputs=inputs,
        cfg=cfg,
    )

    def put_list(data):
        """The list's bytes in its place, and the configuration's pin renewed to them."""
        estate.put(pinned, FIRSTGEN_FILE, data, estate.owner)
        config["firstgen_sha256"] = hashlib.sha256(data).hexdigest()

    def write_batch(*requests, issued=None, expires=None):
        now = int(time.time())
        issued = now if issued is None else issued
        batch = {
            "generation": receipts.digest(["generation", now, len(requests)]),
            "issued_at": issued,
            "expires_at": issued + 180 if expires is None else expires,
            "requests": list(requests or [request]),
        }
        estate.put(estate.queue, "batch.json", estate.encode(batch), estate.owner)
        return batch

    def write_inputs(firstgen=None, provider=None, now=None):
        now = int(time.time()) if now is None else now
        rows = [
            {
                "subject": receipts.digest("subject-unrelated"),
                "original": key_digest("unrelated-original@example.test"),
                "confirmed": "",
            }
        ]
        first = {
            "version": 1,
            "kind": "firstgen_addresses",
            "retirement_receipt": RETIRED,
            "canary": identity.CANARY_DIGEST,
            "observed_at": now - 30,
            "complete": True,
            "records": rows,
            **(firstgen or {}),
        }
        first = {k: v for k, v in first.items() if v is not DROP}
        first.setdefault("count", len(first["records"]))
        boxes = [key_digest("company-box@example.test")]
        forwards = [key_digest("company-forward@example.test")]
        proof = {
            "version": 1,
            "kind": "provider_proof",
            "canary": identity.CANARY_DIGEST,
            "observed_at": now - 10,
            "complete": True,
            "mailboxes": boxes,
            "forwarders": forwards,
            **(provider or {}),
        }
        proof = {k: v for k, v in proof.items() if v is not DROP}
        proof.setdefault(
            "counts",
            {
                "mailboxes": len(proof["mailboxes"]),
                "forwarders": len(proof["forwarders"]),
            },
        )
        put_list(estate.encode(first))
        estate.put(inputs, identity.PROVIDER_FILE, estate.encode(proof), supplier)

    def run(**kwargs):
        estate.reader[0] = uid
        try:
            return kit.run(identity.DERIVER, config, **kwargs)
        finally:
            estate.reader[0] = estate.owner

    def pins():
        return sorted(p.name for p in cfg["pins"].iterdir())

    def captured_streams(scope=None):
        pin = json.loads(
            (cfg["pins"] / ((scope or request["scope"]) + ".json")).read_bytes()
        )
        document = json.loads(
            (cfg["captures"] / (pin["capture_sha256"] + ".json")).read_bytes()
        )
        return pin, document

    def run_with(**changes):
        """A pass under a changed configuration (the kit's own check refuses it, or honours it)."""
        estate.reader[0] = uid
        try:
            return kit.run(identity.DERIVER, {**config, **changes})
        finally:
            estate.reader[0] = estate.owner

    cap.write_batch, cap.write_inputs, cap.run = write_batch, write_inputs, run
    cap.run_with = run_with
    cap.put_list, cap.listing = put_list, listing
    cap.pins, cap.captured = pins, captured_streams
    return cap


@pytest.fixture
def cap(publisher_estate, tmp_path, client, db):  # noqa: F811
    yield build(publisher_estate, tmp_path, client)
    # Some tests insert address changes whose parents do not exist (foreign keys are deferred): the transaction is
    # rolled back, never committed, so the end-of-test constraint check is skipped.
    transaction.set_rollback(True)


@pytest.fixture
def committed(publisher_estate, tmp_path, client, privileged_reset):  # noqa: F811
    return build(publisher_estate, tmp_path, client)


def leave_pins(cap, *scopes):
    """Pins an earlier pass (or a stale batch) left behind: the producer's own files, in its pins directory."""
    scopes = scopes or (cap.request["scope"], receipts.digest("a scope no batch names"))
    for scope in scopes:
        cap.estate.put(cap.cfg["pins"], scope + ".json", b"{}", cap.uid)
    return scopes


def publish(cap):
    """The other six sources, then the identity publisher and the assembler: the deployed cycle's order."""
    estate, request = cap.estate, cap.request
    now = int(time.time())
    for role in sources.STREAMS:
        if role != "identity":
            estate.capture(role, request, _streams(role, request), now)

    def native(r):
        return {
            "source": "django_history",
            "effect": r["effect"],
            "scope": r["scope"],
            "finding": receipts.required_findings(r["effect"])["django_history"],
            "observed_at": now,
            "expires_at": now + 180,
        }

    results = {}
    for role, uid in estate.uids.items():
        estate.reader[0] = uid
        results[role] = sources.run_role(role, estate.configs[role], native)
    estate.reader[0] = estate.owner
    results["assemble"] = sources.run_role("assemble", estate.assembler)
    return results


def conflicts_of(cap):
    _, document = cap.captured()
    return {row["kind"] for row in document["streams"]["conflicts"]}


# --- the round trip through the real publisher and the guard ------------------------------------------------------


@pytest.mark.django_db
def test_dy793_a_clear_capture_is_accepted_by_the_publisher_and_read_by_the_guard(cap):
    cap.write_batch()
    cap.write_inputs()
    result = cap.run()
    assert (result["requested"], result["captured"], result["refused"]) == (1, 1, 0)
    assert result["reasons"] == {} and result["query_sha256"] == identity.QUERY_SHA256
    pin, document = cap.captured()
    # The pin is exactly what observe checks, and the capture is named by its own digest.
    assert pin["scope"] == cap.request["scope"] and pin["source"] == "identity"
    assert pin["complete"] is True and pin["unknown_intervals"] == []
    assert pin["observed_at"] < pin["expires_at"] <= pin["observed_at"] + 180
    assert pin["counts"] == {
        "current": 1,
        "aliases": 0,
        "conflicts": 0,
        "revocations": 0,
    }
    assert document["source"] == "identity" and document["scope"] == pin["scope"]
    results = publish(cap)
    assert {role: r["held"] for role, r in results.items()} == dict.fromkeys(results, 0)
    observed = guard.read_receipt(cap.request["scope"])
    assert receipts.verified(
        observed, cap.request["scope"], sources.VERIFY, time.time()
    )


@pytest.mark.django_db
def test_dy793_a_legitimate_first_challenge_is_attested_before_verification(cap):
    """The first verification waits on this source before the applicant has verified anything: the state is the
    pending first challenge, nothing else claims the address, and the publisher qualifies it."""
    assert cap.app.contact_verified_at is None
    cap.write_batch()
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    _, document = cap.captured()
    (current,) = document["streams"]["current"]
    assert current["state"] == "pending_first_challenge"
    assert (
        current["case"] == cap.request["case"]
        and current["input"] == cap.request["input"]
    )
    assert not any(
        document["streams"][s] for s in ("aliases", "conflicts", "revocations")
    )
    sources.qualify("identity", cap.request, document)


@pytest.mark.django_db
def test_dy793_a_verified_case_is_a_confirmed_recipient_and_a_pending_request_for_it_is_held(
    cap,
):
    ContactChallenge.objects.filter(application=cap.app).update(used_at=timezone.now())
    Application.objects.filter(pk=cap.app.pk).update(contact_verified_at=timezone.now())
    later = {**cap.request, "effect": sources.QUESTION}
    cap.write_batch(later)
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    _, document = cap.captured()
    assert document["streams"]["current"][0]["state"] == "confirmed_recipient"
    sources.qualify("identity", later, document)
    # The same truthful capture refuses a first-verification request: the record says the case is already verified.
    with pytest.raises(ValueError):
        sources.qualify("identity", {**later, "effect": sources.VERIFY}, document)


@pytest.mark.django_db
def test_dy793_a_verified_case_without_its_own_answered_challenge_is_captured_unproven_and_held(
    cap,
):
    Application.objects.filter(pk=cap.app.pk).update(contact_verified_at=timezone.now())
    later = {**cap.request, "effect": sources.QUESTION}
    cap.write_batch(later)
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    _, document = cap.captured()
    assert document["streams"]["current"][0]["state"] == "unproven"
    assert "verification_unproven" in conflicts_of(cap)
    with pytest.raises(ValueError):
        sources.qualify("identity", later, document)


# --- a conflict is captured truthfully and held, never cleared -----------------------------------------------------


def other_application(cap, key, stage="withdrawn"):
    return Application.objects.create(
        email=key, email_key=key, display_name="Other Example", stage=stage
    )


def make_change(application, address, state="pending", slot=0, **fields):
    now = timezone.now()
    if state == "confirmed":
        fields.update(verified_confirmed_at=now, new_confirmed_at=now)
    return AddressChange.objects.create(
        application=application,
        held_message_id=DANGLING + slot,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address=address,
        state=state,
        expires_at=now,
        **fields,
    )


def shared_address(cap):
    other_application(cap, cap.address)


def competing_change(cap):
    other = other_application(cap, "other@example.test")
    make_change(other, cap.address, slot=1)


def own_pending_change(cap):
    make_change(cap.app, "new@example.test")


def own_refused_change(cap):
    make_change(cap.app, "new@example.test", state="conflict", conflict_reason="denied")


def own_confirmed_change(cap):
    make_change(
        cap.app, "new@example.test", state="confirmed", resolved_at=timezone.now()
    )


def firstgen_claim(cap):
    cap.write_inputs(
        firstgen={
            "records": [
                {
                    "subject": receipts.digest("subject-a"),
                    "original": cap.mine,
                    "confirmed": "",
                }
            ]
        }
    )


def firstgen_superseded(cap):
    cap.write_inputs(
        firstgen={
            "records": [
                {
                    "subject": receipts.digest("subject-b"),
                    "original": cap.mine,
                    "confirmed": key_digest("moved@example.test"),
                }
            ]
        }
    )


def provider_mailbox(cap):
    cap.write_inputs(provider={"mailboxes": [cap.mine]})


def provider_forwarder(cap):
    cap.write_inputs(provider={"forwarders": [cap.mine]})


CONFLICTS = {
    "shared_address": (shared_address, "conflicts", "shared_address"),
    "competing_change": (competing_change, "conflicts", "competing_change"),
    "v2_change_pending": (own_pending_change, "conflicts", "v2_change_pending"),
    "v2_change_refused": (own_refused_change, "conflicts", "v2_change_refused"),
    "v2_confirmed_change": (own_confirmed_change, "aliases", "v2_confirmed_change"),
    "v2_superseded_address": (
        own_confirmed_change,
        "revocations",
        "v2_superseded_address",
    ),
    "firstgen_prior_claim": (firstgen_claim, "conflicts", "firstgen_prior_claim"),
    "firstgen_confirmed": (firstgen_superseded, "aliases", "firstgen_confirmed"),
    "firstgen_superseded": (firstgen_superseded, "revocations", "firstgen_superseded"),
    "provider_mailbox": (provider_mailbox, "conflicts", "provider_mailbox"),
    "provider_forwarder": (provider_forwarder, "conflicts", "provider_forwarder"),
}


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(CONFLICTS))
def test_dy793_every_claim_is_captured_and_the_publisher_holds_it(cap, name):
    arrange, stream, kind = CONFLICTS[name]
    cap.write_batch()
    cap.write_inputs()  # a clean pair of inputs first; the arrangement may replace one of them
    arrange(cap)
    result = cap.run()
    # Captured and pinned truthfully: the producer neither refuses nor resolves it.
    assert (result["captured"], result["refused"]) == (1, 0)
    pin, document = cap.captured()
    assert kind in {row["kind"] for row in document["streams"][stream]}
    assert pin["counts"][stream] == len(document["streams"][stream]) >= 1
    # The publisher's own qualification holds it, whatever the effect.
    for effect in (sources.VERIFY, sources.QUESTION):
        with pytest.raises(sources.Held, match="^held_by_"):
            sources.qualify("identity", {**cap.request, "effect": effect}, document)
    # And through the real publisher and assembler: held, and no receipt for the obligation.
    results = publish(cap)
    assert results["identity"]["held"] == 1
    # dy7.9.23: the reason is the first stream that shows something, and a person who is known already is no fault.
    shown = [s for s in sources.ORDER["identity"] if document["streams"][s]]
    assert results["identity"]["reasons"] == {f"held_by_{shown[0]}": 1}
    assert results["assemble"]["reasons"] == {"held_by_source": 1}
    assert results["identity"]["faults"] == results["assemble"]["faults"] == 0
    assert guard.read_receipt(cap.request["scope"]) is None


@pytest.mark.django_db
def test_dy793_a_capture_carries_no_address_and_no_name_in_clear_only_the_case_reference_by_contract(
    cap,
):
    shared_address(cap)
    cap.write_batch()
    cap.write_inputs()
    cap.run()
    pin, _ = cap.captured()
    text = (cap.cfg["captures"] / (pin["capture_sha256"] + ".json")).read_text()
    text += (cap.cfg["pins"] / (cap.request["scope"] + ".json")).read_text()
    assert cap.address not in text and "Other Example" not in text and "Ada" not in text
    assert "@" not in text
    # The case reference is carried by contract: `qualify` binds the capture's record to the request's own case.
    assert cap.request["case"] in text
    assert str(cap.app.public_ref) == cap.request["case"]


# --- each refusal writes no pin ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy793_an_expired_batch_is_refused_whole_and_writes_nothing(cap):
    now = int(time.time())
    cap.write_inputs()
    leave_pins(cap)  # an earlier pass's positives
    cap.write_batch(issued=now - 400, expires=now - 100)
    with pytest.raises(ValueError):
        cap.run()
    assert cap.pins() == [] and list(cap.cfg["captures"].iterdir()) == []


@pytest.mark.django_db
def test_dy793_a_batch_that_is_not_one_is_refused(cap):
    cap.write_inputs()
    now = int(time.time())
    batch = {
        "generation": "not-a-digest",
        "issued_at": now,
        "expires_at": now + 180,
        "requests": [],
    }
    cap.estate.put(
        cap.estate.queue, "batch.json", cap.estate.encode(batch), cap.estate.owner
    )
    with pytest.raises(ValueError):
        cap.run()
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_an_identity_digest_that_is_not_the_requests_is_refused(cap):
    cap.write_inputs()
    cap.write_batch({**cap.request, "identities": receipts.digest(["someone else"])})
    result = cap.run()
    assert (result["captured"], result["refused"]) == (0, 1)
    assert result["reasons"] == {"identity_mismatch": 1}
    assert cap.pins() == [] and list(cap.cfg["captures"].iterdir()) == []


@pytest.mark.django_db
def test_dy793_a_request_outside_the_batch_is_refused(cap):
    cap.write_inputs()
    batch = cap.write_batch()
    stranger = {**cap.request, "scope": receipts.digest("not in the batch")}
    with (
        receipts.open_directory(cap.config["pins"], uid=cap.uid) as pins,
        receipts.open_directory(cap.config["captures"], uid=cap.uid) as captures,
        pytest.raises(kit.Refusal) as refused,
    ):
        kit.capture_one(
            identity.DERIVER,
            cap.config,
            batch,
            stranger,
            None,
            int(time.time()),
            pins=pins,
            captures=captures,
        )
    assert refused.value.code == "outside_batch"
    assert cap.pins() == [] and list(cap.cfg["captures"].iterdir()) == []


@pytest.mark.django_db
def test_dy793_a_case_the_database_does_not_know_is_refused(cap):
    import uuid

    cap.write_inputs()
    cap.write_batch({**cap.request, "case": str(uuid.uuid4())})
    assert cap.run()["reasons"] == {"subject_unknown": 1}
    cap.write_batch({**cap.request, "case": "not-a-reference"})
    assert cap.run()["reasons"] == {"subject_unknown": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_an_erased_subject_is_refused(cap):
    # The erasure tombstone key has no address: nothing about it is attested.
    erased = Application.objects.create(
        email="erased@example.test",
        email_key="erased:00000000-0000-4000-8000-000000000000",
        display_name="Erased Example",
        stage="withdrawn",
    )
    cap.write_inputs()
    cap.write_batch({**cap.request, "case": str(erased.public_ref)})
    assert cap.run()["reasons"] == {"subject_erased": 1}
    assert cap.pins() == []


def drop(name):
    return lambda cap: (cap.inputs / name).unlink()


def stale_provider(cap):
    cap.write_inputs(
        provider={"observed_at": int(time.time()) - identity.PROVIDER_MAX_AGE - 5}
    )


def put_raw(name, data):
    return lambda cap: cap.estate.put(cap.inputs, name, data, cap.supplier)


def put_raw_list(data):
    return lambda cap: cap.put_list(data)


INPUT_FAULTS = {
    "firstgen_missing": (lambda cap: cap.listing.unlink(), "input_missing"),
    "firstgen_empty": (
        lambda cap: cap.write_inputs(firstgen={"records": []}),
        "input_malformed",
    ),
    "firstgen_not_json": (
        put_raw_list(b"{not json"),
        "input_malformed",
    ),
    "firstgen_duplicate_field": (
        put_raw_list(b'{"version":1,"version":1}'),
        "input_malformed",
    ),
    "firstgen_incomplete": (
        lambda cap: cap.write_inputs(firstgen={"complete": False}),
        "input_malformed",
    ),
    "firstgen_count_differs": (
        lambda cap: cap.write_inputs(firstgen={"count": 7}),
        "input_malformed",
    ),
    "firstgen_bad_digest": (
        lambda cap: cap.write_inputs(
            firstgen={
                "records": [
                    {"subject": "s", "original": "o", "confirmed": ""},
                ]
            }
        ),
        "input_malformed",
    ),
    "firstgen_future_time": (
        lambda cap: cap.write_inputs(firstgen={"observed_at": int(time.time()) + 3600}),
        "input_malformed",
    ),
    "firstgen_other_archive": (
        lambda cap: cap.write_inputs(
            firstgen={"retirement_receipt": receipts.digest("other")}
        ),
        "input_malformed",
    ),
    "firstgen_extra_field": (
        lambda cap: cap.write_inputs(firstgen={"verdict": "clear"}),
        "input_malformed",
    ),
    "firstgen_canary_missing": (
        lambda cap: cap.write_inputs(firstgen={"canary": DROP}),
        "input_malformed",
    ),
    "firstgen_canary_wrong": (
        lambda cap: cap.write_inputs(firstgen={"canary": receipts.digest("other")}),
        "input_malformed",
    ),
    "firstgen_canary_digested_as_typed": (
        lambda cap: cap.write_inputs(
            firstgen={"canary": receipts.digest(CANARY_ADDRESS_FROZEN)}
        ),
        "input_malformed",
    ),
    "firstgen_canary_digested_without_nfkc": (
        lambda cap: cap.write_inputs(
            firstgen={"canary": receipts.digest(CANARY_ADDRESS_FROZEN.casefold())}
        ),
        "input_malformed",
    ),
    "provider_canary_missing": (
        lambda cap: cap.write_inputs(provider={"canary": DROP}),
        "input_malformed",
    ),
    "provider_canary_wrong": (
        lambda cap: cap.write_inputs(provider={"canary": receipts.digest("other")}),
        "input_malformed",
    ),
    "provider_canary_digested_as_typed": (
        lambda cap: cap.write_inputs(
            provider={"canary": receipts.digest(CANARY_ADDRESS_FROZEN)}
        ),
        "input_malformed",
    ),
    "provider_missing": (drop(identity.PROVIDER_FILE), "input_missing"),
    "provider_stale": (stale_provider, "input_stale"),
    "provider_not_json": (put_raw(identity.PROVIDER_FILE, b"[]["), "input_malformed"),
    "provider_incomplete": (
        lambda cap: cap.write_inputs(provider={"complete": False}),
        "input_malformed",
    ),
    "provider_counts_differ": (
        lambda cap: cap.write_inputs(
            provider={"counts": {"mailboxes": 9, "forwarders": 1}}
        ),
        "input_malformed",
    ),
    "provider_duplicate_entry": (
        lambda cap: cap.write_inputs(
            provider={
                "mailboxes": [key_digest("a@example.test")] * 2,
                "counts": {"mailboxes": 2, "forwarders": 1},
            }
        ),
        "input_malformed",
    ),
}


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(INPUT_FAULTS))
def test_dy793_a_missing_stale_or_malformed_input_refuses_every_request_and_writes_no_pin(
    cap, name
):
    fault, code = INPUT_FAULTS[name]
    cap.write_batch()
    cap.write_inputs()
    fault(cap)
    result = cap.run()
    assert (result["captured"], result["refused"]) == (0, 1)
    assert result["reasons"] == {code: 1}
    assert cap.pins() == [] and list(cap.cfg["captures"].iterdir()) == []


@pytest.mark.django_db
def test_dy793_an_input_the_supplier_does_not_own_is_refused(cap):
    """The inputs are the supplier's documents: a file another identity owns (the producer's own, the publisher's, the
    estate's), a link or a wide mode is not one."""
    cap.write_batch()
    cap.write_inputs()
    path = cap.inputs / identity.PROVIDER_FILE
    data = path.read_bytes()
    for other in (cap.uid, cap.estate.owner, cap.estate.uids["identity"]):
        cap.estate.put(cap.inputs, identity.PROVIDER_FILE, data, other)
        assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.write_inputs()
    path.chmod(0o660)  # group-writable
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.write_inputs()
    (cap.inputs / "elsewhere").write_bytes(data)
    path.unlink()
    path.symlink_to("elsewhere")
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_an_inputs_directory_the_producer_owns_is_refused(cap):
    """The producer cannot write its own inputs: a directory it owns is not the supplier's, whatever the files say."""
    cap.write_batch()
    cap.write_inputs()
    cap.estate.mark(cap.inputs, cap.uid)
    cap.estate.mark(cap.inputs / identity.PROVIDER_FILE, cap.uid)
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_a_refusal_withdraws_the_pin_an_earlier_pass_left(cap):
    cap.write_batch()
    cap.write_inputs()
    assert cap.run()["captured"] == 1 and cap.pins() == [cap.request["scope"] + ".json"]
    stale_provider(cap)  # the provider's proof has aged out since
    assert cap.run()["reasons"] == {"input_stale": 1}
    assert cap.pins() == []
    # And the publisher, which would have read the old pin, now finds none.
    cap.estate.reader[0] = cap.estate.uids["identity"]
    result = sources.run_role("identity", cap.estate.configs["identity"])
    cap.estate.reader[0] = cap.estate.owner
    assert result["reasons"] == {"held_no_pin": 1}


@pytest.mark.django_db
def test_dy793_a_capture_that_does_not_read_back_to_its_digest_is_never_pinned(
    cap, monkeypatch
):
    cap.write_batch()
    cap.write_inputs()
    real = receipts.replace_json

    def corrupt(directory, name, obj):
        if isinstance(obj, dict) and "streams" in obj:
            obj = {**obj, "streams": {**obj["streams"], "current": []}}
        real(directory, name, obj)

    monkeypatch.setattr(receipts, "replace_json", corrupt)
    assert cap.run()["reasons"] == {"capture_mismatch": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_an_unwritable_directory_is_counted_and_no_pin_is_written(
    cap, monkeypatch
):
    cap.write_batch()
    cap.write_inputs()

    def refuse(directory, name, obj):
        raise PermissionError("synthetic")

    monkeypatch.setattr(receipts, "replace_json", refuse)
    assert cap.run()["reasons"] == {"unwritable": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_a_pin_never_outlives_the_batch_or_the_providers_proof(cap):
    now = int(time.time())
    cap.write_inputs(now=now)  # the proof is 10 s old: it lives 170 s more
    cap.write_batch(issued=now - 150, expires=now + 30)
    assert cap.run()["captured"] == 1
    pin, _ = cap.captured()
    assert pin["expires_at"] == now + 30
    cap.write_batch()
    cap.write_inputs(provider={"observed_at": now - 150})
    assert cap.run()["captured"] == 1
    pin, _ = cap.captured()
    assert pin["expires_at"] == now - 150 + identity.PROVIDER_MAX_AGE
    # A bound longer than the publisher allows is never produced.
    assert pin["expires_at"] <= pin["observed_at"] + 900


@pytest.mark.django_db
def test_dy793_one_producer_runs_at_a_time(cap):
    import fcntl

    cap.write_batch()
    cap.write_inputs()
    (kept,) = leave_pins(cap, receipts.digest("another producer's pin"))
    with receipts.open_directory(cap.config["pins"], uid=cap.uid) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(kit.Busy, match="another producer"):
            cap.run()
    # That producer's pins are its own: a run that cannot take the lock withdraws nothing.
    assert cap.pins() == [kept + ".json"]


@pytest.mark.django_db
def test_dy793_the_pass_bounds_itself_and_refuses_the_requests_it_did_not_reach(cap):
    """A monotonic deadline for the whole pass: past it every remaining request is refused as `pass_deadline` with its
    pin withdrawn, and the command (non-zero on any refusal) ends the cycle's step as a failure."""
    second = {**cap.request, "scope": receipts.digest("a second scope")}
    cap.write_batch(cap.request, second)
    cap.write_inputs()
    leave_pins(cap, second["scope"])
    ticks = iter([0, 0, kit.PASS_DEADLINE + 1, kit.PASS_DEADLINE + 2])
    clock = lambda: next(ticks)  # noqa: E731
    cap.estate.reader[0] = cap.uid
    try:
        result = kit.run(identity.DERIVER, cap.config, clock=clock)
    finally:
        cap.estate.reader[0] = cap.estate.owner
    assert (result["captured"], result["refused"]) == (1, 1)
    assert result["reasons"] == {"pass_deadline": 1}
    assert cap.pins() == [
        cap.request["scope"] + ".json"
    ]  # the unreached request's old pin is gone


@pytest.mark.django_db
def test_dy793_a_pass_within_its_deadline_is_not_refused(cap):
    cap.write_batch()
    cap.write_inputs()
    ticks = iter(range(0, 1000))
    cap.estate.reader[0] = cap.uid
    try:
        result = kit.run(identity.DERIVER, cap.config, clock=lambda: next(ticks))
    finally:
        cap.estate.reader[0] = cap.estate.owner
    assert (result["captured"], result["refused"]) == (1, 0)


@pytest.mark.django_db
def test_dy793_the_producer_refuses_to_run_as_any_uid_but_its_own(cap):
    cap.write_batch()
    cap.write_inputs()
    cap.estate.reader[0] = cap.estate.owner
    with pytest.raises(ValueError):
        kit.run(identity.DERIVER, cap.config)
    cap.estate.reader[0] = 0
    with pytest.raises(ValueError):
        kit.run(identity.DERIVER, {**cap.config, "capture_uid": 0})
    assert cap.pins() == []


# --- the kit serves any dataset ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy793_a_second_dataset_plugs_into_the_kit_and_the_publisher_accepts_it(cap):
    """The correspondence source for a first verification has every stream empty. A deriver that says so needs no
    copy of the kit: its own `prepare` and `derive`, its dataset and its query identity."""

    class Correspondence:
        source = "correspondence"
        dataset = "toy-correspondence-1"
        query_sha256 = receipts.digest("toy correspondence query")

        def prepare(self, config, now):
            return None

        def derive(self, state, request, now):
            return kit.Derived(
                identities=request["identities"],
                streams={name: [] for name in sources.STREAMS["correspondence"]},
            )

    estate = cap.estate
    cfg = estate.configs["correspondence"]
    cfg.update(dataset=Correspondence.dataset, query_sha256=Correspondence.query_sha256)
    config = {
        "capture_uid": cfg["capture_uid"],
        "inputs_uid": cap.supplier,
        "publisher_uid": estate.uids["correspondence"],
        "pins": cfg["pins"],
        "captures": cfg["captures"],
        "inputs": estate.private(cap.inputs.parent / "toy-inputs", cap.supplier),
        "batch_directory": estate.queue,
        "dataset": Correspondence.dataset,
    }
    cap.write_batch()
    estate.reader[0] = cfg["capture_uid"]
    result = kit.run(Correspondence(), config)
    estate.reader[0] = estate.uids["correspondence"]
    assert result["captured"] == 1
    assert sources.run_role("correspondence", cfg)["held"] == 0
    estate.reader[0] = estate.owner
    scope = cap.request["scope"]

    # A deriver's own extras are carried: `capture_extra` into the capture, `pin_extra` into the pin, and the pin never
    # outlives `lives_until`.
    class Extras(Correspondence):
        def derive(self, state, request, now):
            return kit.Derived(
                identities=request["identities"],
                streams={name: [] for name in sources.STREAMS["correspondence"]},
                capture_extra={"tenant": receipts.digest("toy tenant")},
                pin_extra={"tenant": receipts.digest("toy tenant"), "marker": 1},
                lives_until=now + 60,
            )

    now = int(time.time())
    estate.reader[0] = cfg["capture_uid"]
    assert kit.run(Extras(), config, now=now)["captured"] == 1
    estate.reader[0] = estate.owner
    pin = json.loads((cfg["pins"] / (scope + ".json")).read_bytes())
    document = json.loads(
        (cfg["captures"] / (pin["capture_sha256"] + ".json")).read_bytes()
    )
    assert document["tenant"] == receipts.digest("toy tenant")
    assert pin["tenant"] == document["tenant"] and pin["marker"] == 1
    assert (
        pin["expires_at"] == now + 60
    )  # `lives_until`, shorter than the 180 s life and the batch's own bound

    # A deriver that returns a stream set the source does not define is refused, with no pin.
    class Wrong(Correspondence):
        def derive(self, state, request, now):
            return kit.Derived(identities=request["identities"], streams={"frozen": []})

    estate.reader[0] = cfg["capture_uid"]
    assert kit.run(Wrong(), config)["reasons"] == {"not_derivable": 1}
    estate.reader[0] = estate.owner
    assert not (cfg["pins"] / (scope + ".json")).exists()


def test_dy793_the_kit_and_the_identity_deriver_perform_no_provider_call_or_effect():
    """The producer reads inputs and a read-only projection and writes two files: no effect to register."""
    forbidden = {
        "effects",
        "journal",
        "ledger",
        "provider",
        "smtplib",
        "imaplib",
        "requests",
        "httpx",
        "socket",
        "subprocess",
    }
    for module in ("onboarding_capture", "onboarding_identity_capture"):
        tree = ast.parse((ROOT / "workflow" / f"{module}.py").read_text())
        imported = {
            part
            for node in ast.walk(tree)
            for part in (
                [a.name.split(".")[0] for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module.split(".")[0]] + [a.name for a in node.names]
                if isinstance(node, ast.ImportFrom) and node.module
                else [a.name for a in node.names]
                if isinstance(node, ast.ImportFrom)
                else []
            )
        }
        assert not imported & forbidden, (module, imported & forbidden)
    registry = (ROOT / "workflow" / "effects.py").read_text()
    assert (
        "onboarding_capture" not in registry
        and "catalyst_onboarding_capture" not in registry
    )


# --- the producer's own identity ----------------------------------------------------------------------------------


def test_dy793_the_query_identity_is_stable_and_is_not_the_django_sources():
    assert identity.QUERY_SHA256 == receipts.digest(
        {"dataset": identity.DATASET, "reads": identity.READS, "rules": identity.RULES}
    )
    assert identity.QUERY_SHA256 == QUERY_SHA256_FROZEN
    assert sources.hex_digest(identity.QUERY_SHA256)
    # The Django source has no query digest of its own; what it reads is the column grant it runs under.
    django_reads = receipts.digest(
        {t: c for t, c in sorted(SOURCE_GRANTS.COLUMNS.items())}
    )
    assert identity.QUERY_SHA256 != django_reads
    assert set(identity.READS) <= set(
        SOURCE_GRANTS.COLUMNS
    )  # the same tables, but never the same login
    assert (
        identity.READS == MIGRATION.COLUMNS
    )  # what the projection reads is exactly what the role is granted


def test_dy793_the_query_identity_follows_what_the_producer_reads():
    changed = {**identity.READS, "applications_application": ("id",)}
    assert (
        receipts.digest(
            {"dataset": identity.DATASET, "reads": changed, "rules": identity.RULES}
        )
        != identity.QUERY_SHA256
    )


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO applications_application (email) VALUES ('synthetic@example.test')",
        "UPDATE applications_application SET email_key = email_key",
        "DELETE FROM applications_contactchallenge",
        "UPDATE correspondence_addresschange SET state = state",
        "TRUNCATE applications_application",
        "SELECT id FROM applications_application FOR UPDATE",
        "SELECT display_name FROM applications_application",
        "SELECT email FROM applications_application",
        "SELECT stage FROM applications_application",
        "SELECT * FROM applications_application",
        "SELECT public_id FROM applications_contactchallenge",
        "SELECT expires_at FROM applications_contactchallenge",
        "SELECT held_message_id FROM correspondence_addresschange",
        "SELECT resolved_at FROM correspondence_addresschange",
        "SELECT status FROM workflow_pendingaction",
        "SELECT count(*) FROM workflow_pendingaction",
        "SELECT count(*) FROM applications_applicationevent",
        "SELECT count(*) FROM applications_submissionversion",
        "SELECT count(*) FROM firstgen_importedrecord",
        "SELECT count(*) FROM correspondence_inboundmessage",
        "SELECT count(*) FROM accounts_user",
        "SELECT count(*) FROM django_session",
        "SELECT nextval(pg_get_serial_sequence('applications_application', 'id'))",
    ],
)
def test_dy793_the_capture_role_reads_only_its_columns_and_writes_nothing(
    privileged_reset, statement
):
    conn = privileged_reset.connect("capture_identity", autocommit=True)
    # The login defaults to read-only transactions; lift that so the grants alone are shown.
    conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(statement)


def test_dy793_the_capture_role_reads_exactly_its_projection(privileged_reset):
    conn = privileged_reset.connect("capture_identity", autocommit=True)
    for table, columns in identity.READS.items():
        conn.execute(f"SELECT {', '.join(columns)} FROM {table}").fetchall()
    assert conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
    with pytest.raises(errors.ReadOnlySqlTransaction):
        conn.execute("DELETE FROM applications_contactchallenge WHERE false")


@pytest.mark.django_db
def test_dy793_the_capture_role_holds_select_on_exactly_the_migrations_columns():
    role = ROLES["capture_identity"]
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.relname, a.attname, has_column_privilege(%s, c.oid, a.attnum, 'SELECT'),"
            " has_column_privilege(%s, c.oid, a.attnum, 'INSERT') OR has_column_privilege(%s, c.oid, a.attnum, 'UPDATE')"
            " OR has_column_privilege(%s, c.oid, a.attnum, 'REFERENCES')"
            " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p')",
            [role] * 4,
        )
        rows = cursor.fetchall()
        cursor.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p') AND (has_table_privilege(%s, c.oid,"
            " 'SELECT') OR has_table_privilege(%s, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'))",
            [role] * 2,
        )
        whole_tables = cursor.fetchone()[0]
        cursor.execute(
            "SELECT count(*) FROM pg_sequences WHERE schemaname = 'public' AND"
            " (has_sequence_privilege(%s, schemaname || '.' || sequencename, 'USAGE')"
            "  OR has_sequence_privilege(%s, schemaname || '.' || sequencename, 'SELECT')"
            "  OR has_sequence_privilege(%s, schemaname || '.' || sequencename, 'UPDATE'))",
            [role] * 3,
        )
        sequences = cursor.fetchone()[0]
        cursor.execute(
            "SELECT rolsuper, rolinherit, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin"
            " FROM pg_roles WHERE rolname = %s",
            [role],
        )
        attributes = cursor.fetchone()
        cursor.execute(
            "SELECT pg_has_role(%s, %s, 'MEMBER'), pg_has_role(%s, %s, 'MEMBER'),"
            " (SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s),"
            " (SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid WHERE r.rolname = %s)",
            [role, ROLES["source"], ROLES["source"], role, role, role],
        )
        membership = cursor.fetchone()
    readable = {(table, column) for table, column, select, _ in rows if select}
    assert readable == {(t, c) for t, cols in MIGRATION.COLUMNS.items() for c in cols}
    assert not any(write for *_, write in rows)
    assert whole_tables == 0 and sequences == 0
    assert attributes == (False, False, False, False, False, False, True)
    assert membership == (False, False, 0, 0)
    # What it is granted is a strict subset of what the source role may read: never anything beyond it, and it holds
    # none of the source role's other columns.
    assert readable <= SOURCE_GRANTED
    for table, column in (
        ("applications_application", "display_name"),
        ("applications_application", "email"),
        ("applications_application", "stage"),
        ("applications_contactchallenge", "public_id"),
        ("correspondence_addresschange", "held_message_id"),
        ("workflow_pendingaction", "status"),
    ):
        assert (table, column) not in readable


def test_dy793_the_capture_role_cannot_act_as_the_source_role(privileged_reset):
    conn = privileged_reset.connect("capture_identity", autocommit=True)
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(f'SET ROLE "{ROLES["source"]}"')
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(f'SET ROLE "{ROLES["owner"]}"')
    source = privileged_reset.connect("source", autocommit=True)
    with pytest.raises(errors.InsufficientPrivilege):
        source.execute(f'SET ROLE "{ROLES["capture_identity"]}"')
    assert ROLES["capture_identity"] != ROLES["source"]


def test_dy793_each_producer_and_observer_is_bound_to_its_own_login_and_process_role(
    privileged_reset, settings, tmp_path
):
    missing = str(tmp_path / "never-read.json")
    # The capture producer refuses the source login, the application login and a missing process role.
    for other in ("source", "app", "fetcher"):
        with (
            as_source(settings, role_key=other, process_role="capture_identity"),
            pytest.raises(CommandError, match="not the identity capture role"),
        ):
            call_command("catalyst_onboarding_capture", "identity", "--config", missing)
    with (
        as_source(settings, role_key="capture_identity", process_role=""),
        pytest.raises(
            CommandError, match="only as CATALYST_PROCESS_ROLE=capture_identity"
        ),
    ):
        call_command("catalyst_onboarding_capture", "identity", "--config", missing)
    # The source role is not the capture producer's: a worker or the other command under it is refused as well.
    with (
        as_source(settings, role_key="capture_identity", process_role="source"),
        pytest.raises(CommandError, match="not the source role"),
    ):
        call_command("catalyst_onboarding_cycle", "django_history", "--config", missing)
    with (
        as_source(
            settings, role_key="capture_identity", process_role="capture_identity"
        ),
        pytest.raises(
            CommandError,
            match="worker may not run as CATALYST_PROCESS_ROLE=capture_identity",
        ),
    ):
        call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    for kind in ("web", "worker", "reconcile"):
        assert guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_identity"), kind
        ) == [
            f"the {kind} process may not run as CATALYST_PROCESS_ROLE=capture_identity"
        ]
    assert (
        "the source process may not run as CATALYST_PROCESS_ROLE=capture_identity"
        in guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_identity"), "source"
        )
    )
    assert (
        guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_identity"), "management"
        )
        == []
    )
    assert guards.process_role_problems(
        SimpleNamespace(CATALYST_PROCESS_ROLE="worker"), "capture_identity"
    ) == [
        "the identity capture producer runs only as CATALYST_PROCESS_ROLE=capture_identity"
    ]
    assert "capture_identity" in runtime.ENFORCED_KINDS


def test_dy793_the_capture_producer_holds_no_secret_it_does_not_need(settings):
    settings.CATALYST_PROCESS_ROLE = "capture_identity"
    for name, empty in NOT_HELD.items():
        setattr(settings, name, empty)
    assert guards.source_secret_problems(settings) == []
    for name, empty in NOT_HELD.items():
        setattr(
            settings, name, ["synthetic-held"] if name in LISTS else "synthetic-held"
        )
        assert guards.source_secret_problems(settings) == [
            f"{name} may not be given to the identity capture producer (dy7.9.3)"
        ]
        setattr(settings, name, empty)
    for name in sorted(NOT_HELD)[:2]:
        # Unconditionally, in start-up's own check as well, before the kind is declared.
        setattr(settings, name, "synthetic-held")
        assert any(
            f"{name} may not be given to the identity capture producer" in problem
            for problem in guards.all_problems(settings, {})
        )
        setattr(settings, name, "")
    settings.CATALYST_PROCESS_ROLE = "source"
    assert guards.source_secret_problems(settings) == []
    assert {"capture_identity"} <= set(guards.TWENTY_TOKEN_DENIED_ROLES)
    assert {"capture_identity"} <= set(guards.CUSTODY_KEY_DENIED_ROLES)
    settings.CATALYST_PROCESS_ROLE = "capture_identity"
    settings.CATALYST_CUSTODY_WRAPPING_KEY = "ab" * 32
    assert any(
        "may not be given to the capture_identity process" in p
        for p in guards.custody_key_problems(settings, "management")
    )


def test_dy793_provisioning_reads_back_the_capture_role_like_the_source_role(
    privileged_reset,
):
    import importlib.util

    import psycopg

    from tests.support import superuser_login

    spec = importlib.util.spec_from_file_location(
        "provision_db_roles", ROOT / "scripts" / "provision_db_roles.py"
    )
    provision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provision)
    assert provision.DEFAULT_NAMES["capture_identity"] == ROLES["capture_identity"]
    assert (
        {
            "source",
            "capture_identity",
            "capture_correspondence",
            "capture_agreements",
        }
        == set(provision.NOINHERIT)
        == set(provision.READ_ONLY)
    )
    user, password = superuser_login()
    names = list(ROLES.values())
    both = (
        ROLES["source"],
        ROLES["capture_identity"],
        ROLES["capture_correspondence"],
        ROLES["capture_agreements"],
    )
    with psycopg.connect(
        host=connection.settings_dict["HOST"],
        port=connection.settings_dict["PORT"],
        dbname=connection.settings_dict["NAME"],
        user=user,
        password=password,
        autocommit=True,
    ) as admin:
        assert provision.check(admin, names, ROLES["owner"], both, both) == []
        admin.execute(
            f'ALTER ROLE "{ROLES["capture_identity"]}" RESET default_transaction_read_only'
        )
        try:
            assert provision.check(admin, names, ROLES["owner"], both, both) == [
                f"role {ROLES['capture_identity']} does not default to read-only transactions"
            ]
        finally:
            admin.execute(
                f'ALTER ROLE "{ROLES["capture_identity"]}" SET default_transaction_read_only = on'
            )


def test_dy793_migration_0012_grants_exactly_its_columns_and_reverses_cleanly(connect):
    owner = connect("owner", autocommit=True)

    def readable():
        return {
            tuple(row)
            for row in owner.execute(
                "SELECT c.relname, a.attname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
                " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p')"
                " AND has_column_privilege(%s, c.oid, a.attnum, 'SELECT')",
                [ROLES["capture_identity"]],
            ).fetchall()
        }

    granted = {(t, c) for t, cols in MIGRATION.COLUMNS.items() for c in cols}
    assert readable() == granted
    try:
        manage_as_owner("migrate", "workflow", "0011", "--verbosity", "0")
        assert readable() == set()
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert readable() == granted


@pytest.mark.django_db
def test_dy793_migration_0012_refuses_when_the_capture_role_is_missing(settings):
    settings.CATALYST_DB_ROLES = {
        **ROLES,
        "capture_identity": "catalyst_no_such_capture_role",
    }

    class Editor:  # the role check reads only the connection, before any grant is issued
        connection = connection

    with pytest.raises(RuntimeError, match="does not exist"):
        MIGRATION.forward(None, Editor)


# --- the real command, as the real login --------------------------------------------------------------------------


def test_dy793_the_command_captures_for_the_batch_as_its_own_read_only_login(
    committed, settings, tmp_path
):
    """Every column the projection reads is granted: a denied read would make the request not derivable."""
    cap = committed
    estate = cap.estate
    cap.write_batch()
    cap.write_inputs()
    shared_address_committed = Application.objects.create(
        email=cap.address,
        email_key=cap.address,
        display_name="Other Example",
        stage="withdrawn",
    )
    assert shared_address_committed.pk
    conf_dir = estate.private(tmp_path / "capture-config", estate.owner)
    conf = {k: str(v) if hasattr(v, "is_dir") else v for k, v in cap.config.items()}
    estate.put(conf_dir, "identity-capture.json", estate.encode(conf), estate.owner)
    out = StringIO()
    estate.reader[0] = cap.uid
    try:
        with as_source(
            settings, role_key="capture_identity", process_role="capture_identity"
        ):
            call_command(
                "catalyst_onboarding_capture",
                "identity",
                "--config",
                str(conf_dir / "identity-capture.json"),
                stdout=out,
            )
            assert runtime.process_kind() == "capture_identity"
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_user")
                assert cursor.fetchone()[0] == ROLES["capture_identity"]
    finally:
        estate.reader[0] = estate.owner
    result = json.loads(out.getvalue())
    assert (result["captured"], result["refused"], result["reasons"]) == (1, 0, {})
    assert out.getvalue().count("@") == 0 and cap.address not in out.getvalue()
    # What it read under its own login includes the other case on the address: captured, and so held.
    _, document = cap.captured()
    assert "shared_address" in {row["kind"] for row in document["streams"]["conflicts"]}


def test_dy793_the_command_exits_non_zero_and_prints_codes_when_an_input_is_missing(
    committed, settings, tmp_path
):
    cap = committed
    estate = cap.estate
    cap.write_batch()
    cap.write_inputs()
    (cap.inputs / identity.PROVIDER_FILE).unlink()
    conf_dir = estate.private(tmp_path / "capture-config", estate.owner)
    conf = {k: str(v) if hasattr(v, "is_dir") else v for k, v in cap.config.items()}
    estate.put(conf_dir, "identity-capture.json", estate.encode(conf), estate.owner)
    out = StringIO()
    estate.reader[0] = cap.uid
    try:
        with (
            as_source(
                settings, role_key="capture_identity", process_role="capture_identity"
            ),
            pytest.raises(CommandError, match="refused"),
        ):
            call_command(
                "catalyst_onboarding_capture",
                "identity",
                "--config",
                str(conf_dir / "identity-capture.json"),
                stdout=out,
            )
    finally:
        estate.reader[0] = estate.owner
    assert json.loads(out.getvalue())["reasons"] == {"input_missing": 1}
    assert cap.pins() == []
    # A configuration that cannot be read is a hard error, not a hold, and names no path or value.
    with (
        as_source(
            settings, role_key="capture_identity", process_role="capture_identity"
        ),
        pytest.raises(CommandError, match="capture configuration or batch unavailable"),
    ):
        call_command(
            "catalyst_onboarding_capture",
            "identity",
            "--config",
            str(tmp_path / "absent" / "config.json"),
        )


# --- review fix-ups (B2): no pin survives a pass that could not run ----------------------------------------------------


@pytest.mark.django_db
def test_dy793_a_pass_that_completes_withdraws_the_pins_of_scopes_the_batch_no_longer_names(
    cap,
):
    cap.write_batch()
    cap.write_inputs()
    (stale,) = leave_pins(cap, receipts.digest("a scope no batch names"))
    assert cap.run()["captured"] == 1
    assert cap.pins() == [cap.request["scope"] + ".json"]
    assert stale + ".json" not in cap.pins()


@pytest.mark.django_db
def test_dy793_a_deriver_that_raises_while_preparing_withdraws_every_pin(
    cap, monkeypatch
):
    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)

    def prepare(self, config, now):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(identity.IdentityDeriver, "prepare", prepare)
    with pytest.raises(RuntimeError):
        cap.run()
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_a_database_that_cannot_be_reached_withdraws_every_pin(cap, monkeypatch):
    from django.db import InterfaceError, OperationalError

    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)

    def gone(self, state, request):
        raise InterfaceError("synthetic: connection already closed")

    monkeypatch.setattr(identity.IdentityDeriver, "_derive", gone)
    with pytest.raises(InterfaceError):  # it ends the pass, loudly
        cap.run()
    assert cap.pins() == []
    # A database error is the request's own refusal (not derivable) and withdraws that request's pin the same way.
    leave_pins(cap)

    def broken(self, state, request):
        raise OperationalError("synthetic")

    monkeypatch.setattr(identity.IdentityDeriver, "_derive", broken)
    assert cap.run()["reasons"] == {"not_derivable": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_a_configuration_fault_withdraws_every_pin(cap):
    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)
    with pytest.raises(ValueError):
        cap.run_with(dataset="another-dataset")
    assert cap.pins() == []


# --- review fix-ups (B3, B6): who may supply what, and what configuration may loosen -------------------------------


def _config_faults(cap):
    publisher = cap.estate.uids["identity"]
    return {
        "supplier_is_the_producer": {"inputs_uid": cap.uid},
        "supplier_is_the_publisher": {"inputs_uid": publisher},
        "publisher_is_the_producer": {"publisher_uid": cap.uid},
        "supplier_is_not_an_int": {"inputs_uid": True},
        "supplier_is_root": {"inputs_uid": 0},
        "supplier_is_a_string": {"inputs_uid": str(cap.supplier)},
        "inputs_is_the_pins_directory": {"inputs": cap.cfg["pins"]},
        "inputs_is_the_captures_directory": {"inputs": cap.cfg["captures"]},
        "captures_is_the_pins_directory": {"captures": cap.cfg["pins"]},
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name",
    [
        "supplier_is_the_producer",
        "supplier_is_the_publisher",
        "publisher_is_the_producer",
        "supplier_is_not_an_int",
        "supplier_is_root",
        "supplier_is_a_string",
        "inputs_is_the_pins_directory",
        "inputs_is_the_captures_directory",
        "captures_is_the_pins_directory",
    ],
)
def test_dy793_the_configuration_keeps_the_producer_the_publisher_and_the_supplier_apart(
    cap, name
):
    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)
    with pytest.raises(ValueError):
        cap.run_with(**_config_faults(cap)[name])
    assert cap.pins() == []


@pytest.mark.django_db
@pytest.mark.parametrize("missing", ["inputs_uid", "publisher_uid"])
def test_dy793_a_configuration_without_its_supplier_or_publisher_is_refused(
    cap, missing
):
    cap.write_batch()
    cap.write_inputs()
    config = {k: v for k, v in cap.config.items() if k != missing}
    cap.estate.reader[0] = cap.uid
    try:
        with pytest.raises(KeyError):
            kit.run(identity.DERIVER, config)
    finally:
        cap.estate.reader[0] = cap.estate.owner
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_directories_are_compared_as_they_resolve(cap, tmp_path):
    alias = tmp_path / "alias-of-the-pins"
    alias.symlink_to(cap.cfg["pins"])
    cap.write_batch()
    cap.write_inputs()
    with pytest.raises(ValueError):
        cap.run_with(inputs=alias)
    assert cap.pins() == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "override",
    [
        {"provider_max_age_seconds": 0},
        {"provider_max_age_seconds": False},
        {"provider_max_age_seconds": 60.5},
        {"provider_max_age_seconds": identity.PROVIDER_MAX_AGE + 1},
        {"provider_max_age_seconds": None},
    ],
)
def test_dy793_configuration_can_only_tighten_the_freshness_bounds(cap, override):
    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)
    with pytest.raises(ValueError):
        cap.run_with(
            **override
        )  # refused with the configuration, before an input is read
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy793_a_tightened_bound_is_honoured(cap):
    cap.write_batch()
    cap.write_inputs()  # the provider proof is 10 s old
    assert cap.run_with(provider_max_age_seconds=60)["captured"] == 1
    pin, _ = cap.captured()
    assert pin["expires_at"] <= pin["observed_at"] + 60
    assert cap.run_with(provider_max_age_seconds=5)["reasons"] == {"input_stale": 1}
    assert cap.pins() == []


# --- review fix-ups (B4): the custodians digest addresses the way the producer compares them -----------------------


def test_dy793_the_canary_and_its_digest_are_frozen():
    assert identity.CANARY_ADDRESS == CANARY_ADDRESS_FROZEN
    assert email_key(CANARY_ADDRESS_FROZEN) == CANARY_KEY_FROZEN
    assert identity.address_digest(CANARY_ADDRESS_FROZEN) == CANARY_DIGEST_FROZEN
    assert identity.CANARY_DIGEST == CANARY_DIGEST_FROZEN
    assert receipts.digest(CANARY_KEY_FROZEN) == CANARY_DIGEST_FROZEN
    # What a custodian that digests without the identity key's normalization gets: not the canary.
    for wrong in (
        CANARY_ADDRESS_FROZEN,
        CANARY_ADDRESS_FROZEN.casefold(),
        CANARY_ADDRESS_FROZEN.lower(),
        unicodedata.normalize("NFKC", CANARY_ADDRESS_FROZEN),
        CANARY_KEY_FROZEN.upper(),
    ):
        assert receipts.digest(wrong) != CANARY_DIGEST_FROZEN
    # The module's own documentation carries the very same vector.
    text = (ROOT / "workflow" / "onboarding_identity_capture.py").read_text()
    assert (
        CANARY_DIGEST_FROZEN in text
        and CANARY_KEY_FROZEN in text
        and CANARY_ADDRESS_FROZEN in text
    )


FORMS = [
    "ada.example@example.test",
    "Ada.Example@EXAMPLE.test",
    "  ada.example@example.test  ",
    "ＡＤＡ.example@example.test",  # fullwidth capitals
    "ada@bücher.example.test",
    "ADA@BÜCHER.EXAMPLE.TEST",
    "ada@bu\u0308cher.example.test",  # the same domain, decomposed
    "ada@xn--bcher-kva.example.test",
]


def test_dy793_every_form_of_an_address_has_the_digest_the_producer_compares():
    by_key = {}
    for form in FORMS:
        by_key.setdefault(email_key(form), set()).add(identity.address_digest(form))
    # Two addresses (the local part differs), one digest each, however they are typed.
    assert len(by_key) == 2
    assert all(len(digests) == 1 for digests in by_key.values())
    assert identity.address_digest(
        "ADA@BÜCHER.EXAMPLE.TEST"
    ) == identity.address_digest("ada@xn--bcher-kva.example.test")
    assert identity.address_digest(
        "Ada.Example@EXAMPLE.test"
    ) == identity.address_digest("ada.example@example.test")
    # Plus-addressing is not folded: a different identity, a different digest.
    assert identity.address_digest("ada+x@example.test") != identity.address_digest(
        "ada@example.test"
    )
    for bad in ("", "no-at-sign", "@example.test", "ada@"):
        with pytest.raises(ValueError):
            identity.address_digest(bad)


def test_dy793_email_key_is_idempotent_for_the_listed_forms_only():
    """This proves idempotence for the listed forms and the canary, and nothing more: `email_key` is not idempotent for
    every address, which is why the producer digests the stored key as it is and never `email_key(key)`."""
    for form in (*FORMS, CANARY_ADDRESS_FROZEN):
        key = email_key(form)
        assert email_key(key) == key
        assert identity._address(key) == identity.address_digest(form)


@pytest.mark.django_db
@pytest.mark.parametrize("typed", FORMS)
def test_dy793_the_case_digest_is_the_one_a_custodian_computes_from_the_typed_address(
    cap, typed
):
    """For each listed form the case's stored key is `email_key(typed)`, and the producer's digest of that stored key (as
    it is) equals `address_digest(typed)`: a first-generation record digested from the typed address matches, and the
    case is held (a false clear would be worse than a hold)."""
    app = Application.objects.create(
        email=typed.strip(),
        email_key=email_key(typed),
        display_name="Typed Example",
        stage="submitted",
    )
    assert receipts.digest(app.email_key) == identity.address_digest(typed)
    request = {
        **cap.request,
        "case": str(app.public_ref),
        "identities": receipts.digest(sorted({app.email_key})),
    }
    cap.write_batch(request)
    cap.write_inputs(
        firstgen={
            "records": [
                {
                    "subject": receipts.digest("subject-typed"),
                    "original": identity.address_digest(typed),
                    "confirmed": "",
                }
            ]
        }
    )
    assert cap.run()["captured"] == 1
    _, document = cap.captured()
    assert "firstgen_prior_claim" in {
        r["kind"] for r in document["streams"]["conflicts"]
    }
    with pytest.raises(sources.Held, match="^held_by_conflicts$"):
        sources.qualify("identity", request, document)


@pytest.mark.django_db
def test_dy793_a_first_generation_address_typed_in_another_case_is_still_the_same_claim(
    cap,
):
    cap.write_batch()
    # The case holds the normalized key; the archive typed the same address in capitals.
    cap.write_inputs(
        firstgen={
            "records": [
                {
                    "subject": receipts.digest("subject-forms"),
                    "original": identity.address_digest(cap.address.upper()),
                    "confirmed": "",
                }
            ]
        }
    )
    assert cap.run()["captured"] == 1
    assert "firstgen_prior_claim" in conflicts_of(cap)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "archived",
    [
        "ADA@BÜCHER.EXAMPLE.TEST",
        "ada@bu\u0308cher.example.test",
        "ada@xn--bcher-kva.example.test",
    ],
)
def test_dy793_an_idn_address_in_any_form_matches_the_archive_and_is_held(
    cap, archived
):
    idn = Application.objects.create(
        email="ada@bücher.example.test",
        email_key=email_key("ada@bücher.example.test"),
        display_name="Idn Example",
        stage="submitted",
    )
    request = {
        **cap.request,
        "case": str(idn.public_ref),
        "identities": receipts.digest(sorted({idn.email_key})),
    }
    cap.write_batch(request)
    cap.write_inputs(
        firstgen={
            "records": [
                {
                    "subject": receipts.digest("subject-idn"),
                    "original": identity.address_digest(archived),
                    "confirmed": "",
                }
            ]
        }
    )
    assert cap.run()["captured"] == 1
    _, document = cap.captured()
    assert "firstgen_prior_claim" in {
        r["kind"] for r in document["streams"]["conflicts"]
    }
    with pytest.raises(sources.Held, match="^held_by_conflicts$"):
        sources.qualify("identity", request, document)


# --- review fix-ups (B5): bounded housekeeping ----------------------------------------------------------------------


@pytest.mark.django_db
def test_dy793_housekeeping_removes_only_old_orphans_by_exact_name(cap):
    cap.write_batch()
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    pin, _ = cap.captured()
    live = pin["capture_sha256"] + ".json"
    pins, captures = cap.cfg["pins"], cap.cfg["captures"]
    now = time.time()
    day = 86400
    old, fresh = now - 2 * day, now - 600

    def place(directory, name, when):
        cap.estate.put(directory, name, b"{}", cap.uid)
        os.utime(directory / name, (when, when))
        return directory / name

    temp = ".observation-" + "a" * 32
    orphan_capture = receipts.digest("an orphan capture") + ".json"
    # An orphaned temporary file is not evidence (a day); a capture no pin names is (90 days, erasure/registry.py).
    gone = [
        place(pins, temp, old),
        place(captures, temp, old),
        place(captures, orphan_capture, now - 91 * day),
    ]
    kept = [
        place(captures, receipts.digest("unnamed, two days") + ".json", old),
        place(captures, receipts.digest("unnamed, 89 days") + ".json", now - 89 * day),
        place(pins, ".observation-" + "b" * 32, fresh),  # a producer may be writing it
        place(captures, receipts.digest("a recent capture") + ".json", fresh),
        place(captures, "notes.txt", old),  # not a name this producer ever writes
        place(captures, ".observation-" + "c" * 31, old),  # not the exact pattern
        place(pins, "not-a-pin.json", old),
    ]
    os.utime(captures / live, (old, old))  # an old capture that a live pin names stays
    kept.append(captures / live)
    link = captures / (receipts.digest("a link") + ".json")
    link.symlink_to("notes.txt")
    kept.append(link)
    assert cap.run()["captured"] == 1
    assert [path.exists() or path.is_symlink() for path in gone] == [False] * len(gone)
    assert all(path.exists() or path.is_symlink() for path in kept), [
        p.name for p in kept if not (p.exists() or p.is_symlink())
    ]


@pytest.mark.django_db
def test_dy793_housekeeping_judges_no_capture_when_a_pin_cannot_be_read(cap):
    cap.write_batch()
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    captures = cap.cfg["captures"]
    orphan = captures / (receipts.digest("an orphan capture") + ".json")
    cap.estate.put(captures, orphan.name, b"{}", cap.uid)
    os.utime(orphan, (time.time() - 91 * 86400,) * 2)
    scope_pin = cap.cfg["pins"] / (cap.request["scope"] + ".json")
    real = kit.receipts._read_file

    def unreadable(directory, name, limit, uid=None):
        if name == scope_pin.name:
            raise OSError("synthetic")
        return real(directory, name, limit, uid)

    import unittest.mock as mock

    with mock.patch.object(kit.receipts, "_read_file", unreadable):
        cap.run()
    assert (
        orphan.exists()
    )  # liveness could not be established: nothing is judged unnamed
    cap.run()
    assert not orphan.exists()


@pytest.mark.django_db
def test_dy793_housekeeping_works_through_a_full_directory_oldest_first(
    cap, monkeypatch
):
    """Not a fixed sorted prefix: with a removal bound smaller than the number of old entries, each pass removes the
    oldest ones, whatever their names sort like, so every entry is eventually reached."""
    cap.write_batch()
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    captures = cap.cfg["captures"]
    now = time.time()
    ages = {
        400: "f",
        300: "e",
        200: "b",
        100: "a",
    }  # the oldest have the names that sort last
    paths = {}
    for days, letter in ages.items():
        name = receipts.digest("orphan " + letter) + ".json"
        cap.estate.put(captures, name, b"{}", cap.uid)
        os.utime(captures / name, (now - (days + 90) * 86400,) * 2)
        paths[days] = captures / name
    monkeypatch.setattr(kit, "HOUSEKEEPING_BOUND", 2)
    cap.run()
    assert [paths[d].exists() for d in (400, 300, 200, 100)] == [
        False,
        False,
        True,
        True,
    ]
    cap.run()
    assert [paths[d].exists() for d in (400, 300, 200, 100)] == [False] * 4


# --- review fix-ups (C1, C4): what holds a case --------------------------------------------------------------------


def other_change(cap, state):
    other = other_application(cap, "other@example.test")
    extra = {"resolved_at": timezone.now()} if state != "pending" else {}
    if state == "conflict":
        extra["conflict_reason"] = "denied"
    make_change(other, cap.address, state=state, slot=1, **extra)


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["pending", "confirmed", "conflict"])
def test_dy793_another_cases_change_to_my_address_holds_my_case_in_every_state(
    cap, state
):
    """A `conflict` change is an open identity dispute for a person (an `identity_conflict` staff item), not a settled
    denial: it holds like the others until a decision is readable by the producer (a tracked follow-up)."""
    cap.write_batch()
    cap.write_inputs()
    other_change(cap, state)
    assert cap.run()["captured"] == 1
    assert "competing_change" in conflicts_of(cap)
    _, document = cap.captured()
    for effect in (sources.VERIFY, sources.QUESTION):
        with pytest.raises(sources.Held, match="^held_by_"):
            sources.qualify("identity", {**cap.request, "effect": effect}, document)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("state", "kind", "stream"),
    [
        ("pending", "v2_change_pending", "conflicts"),
        (
            "conflict",
            "v2_change_refused",
            "conflicts",
        ),  # fail closed: a clearing path is a follow-up
        ("confirmed", "v2_confirmed_change", "aliases"),
    ],
)
def test_dy793_a_cases_own_change_in_any_state_holds_that_case(
    cap, state, kind, stream
):
    cap.write_batch()
    cap.write_inputs()
    extra = {} if state == "pending" else {"resolved_at": timezone.now()}
    if state == "conflict":
        extra["conflict_reason"] = "denied"
    make_change(cap.app, "new@example.test", state=state, **extra)
    assert cap.run()["captured"] == 1
    _, document = cap.captured()
    assert kind in {r["kind"] for r in document["streams"][stream]}
    with pytest.raises(sources.Held, match="^held_by_"):
        sources.qualify("identity", cap.request, document)


def test_dy793_the_query_identity_changed_with_the_rule_it_changed():
    assert identity.RULES == 4
    for earlier in (1, 2, 3):
        assert (
            receipts.digest(
                {"dataset": identity.DATASET, "reads": identity.READS, "rules": earlier}
            )
            != identity.QUERY_SHA256
        )


@pytest.mark.django_db
def test_dy793_a_corrupt_key_is_not_an_erased_one(cap):
    """The guard's own tombstone label is `erased:`; a key with neither that prefix nor an address is a corrupt row, and is
    refused under its own code so an operator reads the difference."""
    corrupt = Application.objects.create(
        email="corrupt@example.test",
        email_key="no-at-sign-and-not-a-tombstone",
        display_name="Corrupt Example",
        stage="withdrawn",
    )
    cap.write_inputs()
    cap.write_batch({**cap.request, "case": str(corrupt.public_ref)})
    assert cap.run()["reasons"] == {"subject_key_invalid": 1}
    assert cap.pins() == []


# --- review fix-ups (C2): what the grant covers is what is read -----------------------------------------------------


@pytest.mark.django_db
def test_dy793_the_columns_the_producer_reads_are_exactly_the_columns_the_migration_grants(
    cap,
):
    from django.db import connection as db_connection
    from django.test.utils import CaptureQueriesContext

    ContactChallenge.objects.filter(application=cap.app).update(used_at=timezone.now())
    shared_address(cap)
    competing_change(cap)
    own_confirmed_change(cap)
    make_change(cap.app, "other-new@example.test", slot=3)
    cap.write_batch()
    cap.write_inputs()
    with CaptureQueriesContext(db_connection) as queries:
        assert cap.run()["captured"] == 1
    referenced = set()
    statements = [q["sql"] for q in queries.captured_queries]
    assert statements, "the producer issued no query"
    for sql in statements:
        assert sql.lstrip().upper().startswith("SELECT"), sql[:40]
        referenced |= set(re.findall(r'"([a-z_]+)"\."([a-z_]+)"', sql))
        # A subquery or a self-join would read through an unquoted alias (T3.column) the extraction cannot see.
        assert not re.search(r"\b[TU]\d+\.", sql), sql[:80]
    granted = {(t, c) for t, cols in MIGRATION.COLUMNS.items() for c in cols}
    assert referenced == granted
    # A column added to both hand-kept lists but read by no query fails here, and so does a read that is not granted.
    assert {(t, c) for t, cols in identity.READS.items() for c in cols} == referenced


# --- review fix-ups (C3): one snapshot for the whole pass -----------------------------------------------------------


def test_dy793_every_request_is_derived_from_one_repeatable_read_snapshot(
    committed, settings, tmp_path, privileged_reset, monkeypatch, client
):
    cap = committed
    estate = cap.estate
    assert post(client, email="second.case@example.test").status_code == 302
    second_action = PendingAction.objects.filter(kind=sources.VERIFY).order_by("id")[1]
    second = cycle._request(second_action)
    second_app = Application.objects.get(public_ref=second["case"])
    later = Application.objects.create(
        email="later@example.test",
        email_key="later@example.test",
        display_name="Later Example",
        stage="withdrawn",
    )
    cap.write_batch(cap.request, second)
    cap.write_inputs()
    seen = {}
    committed_once = []

    class Observing:
        source, dataset, query_sha256 = (
            identity.DERIVER.source,
            identity.DERIVER.dataset,
            identity.DERIVER.query_sha256,
        )

        def check_config(self, config):
            identity.DERIVER.check_config(config)

        def prepare(self, config, now):
            return identity.DERIVER.prepare(config, now)

        def derive(self, state, request, now):
            out = identity.DERIVER.derive(state, request, now)
            if not committed_once:
                committed_once.append(request["case"])
                with connection.cursor() as cursor:
                    for setting in (
                        "transaction_isolation",
                        "transaction_read_only",
                        "statement_timeout",
                        "lock_timeout",
                    ):
                        cursor.execute(f"SHOW {setting}")
                        seen[setting] = cursor.fetchone()[0]
                # A second connection commits a row that shares the second case's address, between the two derivations.
                other = privileged_reset.connect("owner", autocommit=True)
                other.execute(
                    "UPDATE applications_application SET email_key = %s WHERE id = %s",
                    [second_app.email_key, later.pk],
                )
            return out

    monkeypatch.setattr(command, "DERIVERS", {"identity": Observing()})
    conf_dir = estate.private(tmp_path / "capture-config", estate.owner)
    conf = {k: str(v) if hasattr(v, "is_dir") else v for k, v in cap.config.items()}
    estate.put(conf_dir, "identity-capture.json", estate.encode(conf), estate.owner)

    def run_pass():
        estate.reader[0] = cap.uid
        try:
            with as_source(
                settings, role_key="capture_identity", process_role="capture_identity"
            ):
                call_command(
                    "catalyst_onboarding_capture",
                    "identity",
                    "--config",
                    str(conf_dir / "identity-capture.json"),
                    stdout=StringIO(),
                )
        finally:
            estate.reader[0] = estate.owner

    run_pass()
    assert committed_once == [cap.request["case"]]
    assert seen == {
        "transaction_isolation": "repeatable read",
        "transaction_read_only": "on",
        "statement_timeout": "3s",
        "lock_timeout": "2s",
    }
    # The row committed between the two derivations is not in the second case's capture ...
    _, document = cap.captured(second["scope"])
    assert "shared_address" not in {r["kind"] for r in document["streams"]["conflicts"]}
    # ... though it is committed: the next pass (a new snapshot) sees it and holds the case.
    run_pass()
    _, document = cap.captured(second["scope"])
    assert "shared_address" in {r["kind"] for r in document["streams"]["conflicts"]}


# --- review fix-ups (B2, command level) -----------------------------------------------------------------------------


def _command_conf(cap, tmp_path):
    conf_dir = cap.estate.private(tmp_path / "capture-config", cap.estate.owner)
    conf = {k: str(v) if hasattr(v, "is_dir") else v for k, v in cap.config.items()}
    cap.estate.put(
        conf_dir, "identity-capture.json", cap.estate.encode(conf), cap.estate.owner
    )
    return str(conf_dir / "identity-capture.json")


def test_dy793_a_database_that_cannot_be_reached_ends_the_command_with_every_pin_withdrawn(
    committed, tmp_path, monkeypatch
):
    from django.db import InterfaceError

    cap = committed
    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)

    def unreachable(dataset):
        raise InterfaceError("synthetic")

    monkeypatch.setattr(command, "declare_capture", unreachable)
    with pytest.raises(CommandError, match="database unavailable"):
        call_command(
            "catalyst_onboarding_capture",
            "identity",
            "--config",
            _command_conf(cap, tmp_path),
        )
    assert cap.pins() == []


def test_dy793_a_run_that_cannot_happen_ends_the_command_with_every_pin_withdrawn_unless_another_producer_runs(
    committed, tmp_path, monkeypatch
):
    cap = committed
    cap.write_batch()
    cap.write_inputs()
    monkeypatch.setattr(command, "declare_capture", lambda dataset: None)
    conf = _command_conf(cap, tmp_path)
    leave_pins(cap)

    def failing(deriver, config, **kwargs):
        raise OSError("synthetic")

    real = command.capture.run
    monkeypatch.setattr(command.capture, "run", failing)
    with pytest.raises(CommandError, match="unavailable"):
        call_command("catalyst_onboarding_capture", "identity", "--config", conf)
    assert cap.pins() == []  # the command withdrew them though `run` itself never did
    kept = leave_pins(cap, receipts.digest("another producer's pin"))

    def busy(deriver, config, **kwargs):
        raise kit.Busy("another producer holds the capture directory")

    monkeypatch.setattr(command.capture, "run", busy)
    with pytest.raises(CommandError, match="another producer"):
        call_command("catalyst_onboarding_capture", "identity", "--config", conf)
    assert cap.pins() == [kept[0] + ".json"]
    monkeypatch.setattr(command.capture, "run", real)


# --- the deployed definition --------------------------------------------------------------------------------------


def _unit_lines(path):
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


CAPTURE_DROP_IN = (
    UNITS / "catalyst-onboarding-capture@identity.service.d" / "capture-role.conf"
)


def test_dy793_the_host_unit_runs_the_producer_as_the_custodian_with_its_own_login():
    lines = _unit_lines(CAPTURE_DROP_IN)
    assert lines[0] == "[Service]"
    assert "User=catalyst-cust-identity" in lines
    assert "Group=catalyst-capture-identity" in lines
    assert "Environment=CATALYST_PROCESS_ROLE=capture_identity" in lines
    assert f"Environment=CATALYST_DB_USER={ROLES['capture_identity']}" in lines
    credentials = sorted(
        line.split("=", 1)[1].split(":", 1)[0]
        for line in lines
        if line.startswith("LoadCredential=")
    )
    assert credentials == ["db_password", "secret_key"]
    assert (
        "LoadCredential=db_password:/etc/catalyst/onboarding-source/secrets/capture_identity_password"
        in lines
    )
    # Never the source login's password, and never a literal secret.
    assert not any("source_password" in line for line in lines)
    for line in lines[1:]:
        assert not re.search(
            r"(?i)(password|secret|token|key)=[^\s%]*[A-Za-z0-9+/]{20,}", line
        )
    # It writes exactly its own pins and captures, and reads the batch and its inputs only.
    write = {
        path
        for line in lines
        if line.startswith("ReadWritePaths=")
        for path in line.split("=", 1)[1].split()
    }
    assert write == {
        "/srv/catalyst/onboarding-capture/identity/pins",
        "/srv/catalyst/onboarding-capture/identity/captures",
    }
    readonly = {
        path
        for line in lines
        if line.startswith("BindReadOnlyPaths=")
        for path in line.split("=", 1)[1].split()
    }
    assert readonly == {
        "/srv/catalyst/onboarding-capture/identity/inputs",
        "/var/lib/catalyst/onboarding-history/batch",
    }
    # No other source's capture and no publisher's directory is visible.
    assert (
        "TemporaryFileSystem=/srv/catalyst/onboarding-capture:ro /var/lib/catalyst/onboarding-history:ro"
        in lines
    )
    for hardening in (
        "CapabilityBoundingSet=",
        "AmbientCapabilities=",
        "PrivateDevices=yes",
        "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        "SystemCallFilter=~@privileged @resources",
    ):
        assert hardening in lines
    assert not any(
        line.startswith(("WantedBy", "ExecStart", "Restart")) for line in lines
    )


def test_dy793_the_producer_is_a_different_unit_user_and_login_from_every_publisher():
    template = _unit_lines(UNITS / "catalyst-onboarding-capture@.service")
    assert "User=catalyst-cust-%i" in template and "Type=oneshot" in template
    assert (
        "ExecStart=/usr/local/libexec/catalyst/onboarding-capture-role %i" in template
    )
    launcher = (UNITS / "onboarding-capture-role").read_text()
    assert "catalyst_onboarding_capture identity" in launcher and "exit 2" in launcher
    assert os.access(UNITS / "onboarding-capture-role", os.X_OK)
    for role in sources.STREAMS:
        publisher = _unit_lines(
            UNITS / f"catalyst-onboarding-source@{role}.service.d" / "source-role.conf"
        )
        assert not any(line == "User=catalyst-cust-identity" for line in publisher)
    users = {
        line
        for role in ("identity",)
        for line in _unit_lines(
            UNITS / f"catalyst-onboarding-source@{role}.service.d" / "source-role.conf"
        )
        if line.startswith("User=")
    }
    assert users == {"User=catalyst-source-identity"}
    assert ROLES["capture_identity"] != ROLES["source"]


def test_dy793_the_cycle_starts_the_producer_after_discovery_and_before_the_publishers():
    script = (UNITS / "onboarding-source-cycle").read_text()
    discover = script.index("catalyst-onboarding-source@discover.service")
    produce = script.index("catalyst-onboarding-capture@")
    publishers = script.index("for role in")
    assert discover < produce < publishers
    # Both producers (dy7.9.7) start together and the cycle waits for each before any publisher runs. A refusal never
    # stops the cycle: the assembler still runs, and a producer's failure is the cycle's status.
    assert "for producer in identity correspondence" in script
    assert (
        'systemctl start "catalyst-onboarding-capture@${producer}.service" &' in script
    )
    assert 'wait "${pair#*:}" ||' in script and "status=1" in script
    assert script.index('wait "${pair#*:}"') < publishers
    assert "set -eu" in script


def script_text(name):
    return (UNITS / name).read_text()


def _timeout(name):
    text = (UNITS / name).read_text()
    return int(re.search(r"^TimeoutStartSec=(\d+)s$", text, re.M)[1])


def test_dy793_the_producers_timeouts_fit_inside_the_cycles_own():
    """Discovery, the producers (concurrent: the slowest counts once), one publisher per source and the assembler each get
    their own start timeout, and all of them together must fit the cycle's: 12 + 20 + 7 x 12 + 12 = 128 of 135 seconds.
    Run one after the other, three producers would not fit (168), which is why the cycle starts them together."""
    producer = _timeout("catalyst-onboarding-capture@.service")
    unit = _timeout("catalyst-onboarding-source@.service")
    cycle_total = _timeout("catalyst-onboarding-source-cycle.service")
    assert producer == 20
    publishers = len(
        re.search(r"^for role in (.+)$", script_text("onboarding-source-cycle"), re.M)[
            1
        ].split()
    )
    assert unit + producer + publishers * unit + unit <= cycle_total
    # The command's own waits fit inside the producer's: connecting, then any one statement or lock wait.
    waits = (
        command.CONNECT_TIMEOUT_SECONDS * 1000
        + command.STATEMENT_TIMEOUT_MS
        + command.LOCK_TIMEOUT_MS
    )
    assert 0 < waits < producer * 1000
    # The pass bounds itself in process, inside the unit's timeout, even with one more statement or lock wait in flight
    # and, separately, after the connection's own wait.
    assert 0 < kit.PASS_DEADLINE < producer
    assert (
        kit.PASS_DEADLINE * 1000
        + command.STATEMENT_TIMEOUT_MS
        + command.LOCK_TIMEOUT_MS
        < producer * 1000
    )
    assert kit.PASS_DEADLINE + command.CONNECT_TIMEOUT_SECONDS < producer


def test_dy793_the_cycle_says_a_producer_failure_does_not_stop_the_others_and_is_reported():
    script = (UNITS / "onboarding-source-cycle").read_text()
    assert "A producer failure does not stop the other units" in script
    assert "still reports failure" in script


# --- dy7.9.21: the pinned first-generation list --------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7921_a_pinned_list_is_accepted_however_old_it_is(cap):
    cap.write_batch()
    cap.write_inputs(firstgen={"observed_at": 1})
    assert cap.run()["captured"] == 1


@pytest.mark.django_db
def test_dy7921_one_changed_byte_of_the_list_is_untrusted_and_leaves_no_pin(cap):
    cap.write_batch()
    cap.write_inputs()
    assert cap.run()["captured"] == 1
    data = cap.listing.read_bytes()
    # The first is still the same document, only the bytes differ. The second cannot be parsed at all: it is refused for its
    # bytes, before anything reads them as a document.
    for changed in (data + b" ", b"{not json"):
        cap.estate.put(cap.listing.parent, cap.listing.name, changed, cap.estate.owner)
        result = cap.run()
        assert result["reasons"] == {"input_untrusted": 1}
        assert cap.pins() == []


@pytest.mark.django_db
def test_dy7921_a_list_that_is_not_roots_private_file_outside_the_inputs_is_refused(
    cap,
):
    cap.write_batch()
    cap.write_inputs()
    data = cap.listing.read_bytes()
    # In the supplier's inputs directory: the right bytes and pin, and still not root's directory.
    cap.estate.put(cap.inputs, FIRSTGEN_FILE, data, cap.estate.owner)
    elsewhere = str(cap.inputs / FIRSTGEN_FILE)
    assert cap.run_with(firstgen_file=elsewhere)["reasons"] == {"input_untrusted": 1}
    for other in (cap.supplier, cap.uid):
        cap.estate.put(cap.listing.parent, FIRSTGEN_FILE, data, other)
        assert cap.run()["reasons"] == {"input_untrusted": 1}
    for mode in (0o660, 0o644):
        cap.put_list(data)
        cap.listing.chmod(mode)
        assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.put_list(data)
    cap.listing.parent.chmod(0o755)
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.listing.parent.chmod(0o750)
    assert cap.run()["captured"] == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "setting,value",
    [
        ("firstgen_file", DROP),
        ("firstgen_file", "relative/firstgen_addresses.json"),
        ("firstgen_file", 7),
        ("firstgen_sha256", DROP),
        ("firstgen_sha256", ""),
        ("firstgen_sha256", "A" * 64),
        ("firstgen_sha256", "a" * 63),
    ],
)
def test_dy7921_a_missing_or_malformed_pin_setting_is_a_configuration_fault(
    cap, setting, value
):
    cap.write_batch()
    cap.write_inputs()
    leave_pins(cap)
    changed = {k: v for k, v in {**cap.config, setting: value}.items() if v is not DROP}
    cap.config.clear()
    cap.config.update(changed)
    with pytest.raises(ValueError):
        cap.run()
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy7921_a_list_dated_in_the_future_is_refused(cap):
    cap.write_batch()
    cap.write_inputs(firstgen={"observed_at": int(time.time()) + 3600})
    assert cap.run()["reasons"] == {"input_malformed": 1}
    assert cap.pins() == []


# --- dy7.9.21: the supplier's and the tool's output in the real producer, and the cycle --------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "where", ["mailbox_local", "mailbox_email", "forwarder_local", "forwarder_email"]
)
def test_dy7921_the_supplier_and_the_real_producer_hold_a_company_address_by_either_form(
    cap, material, monkeypatch, tmp_path, where
):
    local, _, domain = cap.address.partition("@")
    fake = FakeHost(material.good)
    try:
        other = "unrelated@other.example.test"
        if where == "mailbox_local":
            fake.boxes.append(box(local, other))
        elif where == "mailbox_email":
            fake.boxes.append(box("elsewhere", cap.address))
        elif where == "forwarder_local":
            fake.forwards.append(forward(local, other))
        else:
            fake.forwards.append(forward("elsewhere", cap.address))
        cap.write_batch()
        cap.write_inputs()
        conf = {
            "environment": "test",
            "api_url": f"https://127.0.0.1:{fake.server.server_port}",
            "server": "server.example.test",
            "account": "synthetic-account",
            "domain": domain,
            "inputs": str(cap.inputs),
            "known_mailboxes": ["service"],
            "min_mailboxes": 2,
            "min_forwarders": 1,
        }
        boxes, forwards = (
            f"/domains/{domain}/email-accounts",
            f"/domains/{domain}/forwarders",
        )
        for path, rows in ((boxes, fake.boxes), (forwards, fake.forwards)):
            fake.override[path] = (
                200,
                {},
                json.dumps({"success": True, "data": rows}).encode(),
            )
        cap.estate.reader[0] = cap.supplier
        try:
            mailhost.run(conf, HOST_KEY, connector(material.ca))
        finally:
            cap.estate.reader[0] = cap.estate.owner
        assert cap.run()["captured"] == 1
        kind = (
            "provider_mailbox" if where.startswith("mailbox") else "provider_forwarder"
        )
        assert kind in conflicts_of(cap)
    finally:
        fake.close()
    assert mailhost.PROOF_FILE == identity.PROVIDER_FILE


@pytest.mark.django_db
@pytest.mark.parametrize("held_by", ["intake", "revision"])
def test_dy7921_the_real_producer_accepts_the_list_and_holds_a_matching_applicant(
    cap, monkeypatch, capsys, held_by
):
    mine, other = cap.address.upper(), "somebody.else@example.test"
    first, later = (mine, mine) if held_by == "intake" else (other, mine)
    data = dump([case(1)], [intake(1, first)], [revision(1, 1, later)])
    code, out, _ = run_list(monkeypatch, capsys, data, expected=1)
    assert code == 0
    cap.write_batch()
    cap.write_inputs()
    cap.put_list(out.encode())
    assert cap.run()["captured"] == 1
    assert "firstgen_prior_claim" in conflicts_of(cap)


@pytest.mark.parametrize("fails", [False, True])
def test_dy7921_the_cycle_waits_for_the_supplier_before_the_producers(tmp_path, fails):
    unit = "catalyst-onboarding-supply@identity.service"
    done, calls = run_cycle(tmp_path, failing=unit if fails else None)
    first_producer = min(
        i
        for i, line in enumerate(calls)
        if line.startswith("begin catalyst-onboarding-capture@")
    )
    discover = "catalyst-onboarding-source@discover.service"
    assert calls.index(f"begin {unit}") < calls.index(f"end {discover}")
    assert calls.index(f"end {unit}") < first_producer
    assert calls[-1] == "end catalyst-onboarding-source@assemble.service"
    assert done.returncode == int(fails)
    assert ("the identity supplier failed" in done.stderr) is fails
