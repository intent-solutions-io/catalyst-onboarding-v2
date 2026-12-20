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
import importlib
import json
import os
import re
import time
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone
from psycopg import errors

from applications.models import Application, ContactChallenge
from config import guards, runtime
from correspondence.models import AddressChange
from tests.support import ROOT, manage_as_owner
from tests.test_db_roles import connect  # noqa: F401  (fixture)
from tests.test_intake import post
from tests.test_onboarding_sources import _streams, publisher_estate  # noqa: F401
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
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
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
QUERY_SHA256_FROZEN = "b79e2b307a5a2cd9e37506c123e575bb6f6b88939f32f844b34300c250c144bc"


def key_digest(address):
    return identity._address(address)


# --- the estate: one real submission, the real batch, the real inputs ----------------------------------------------


def build(estate, tmp_path, client):
    cfg = estate.configs["identity"]
    # The publisher and the producer agree on the dataset and on the producer's own query identity.
    cfg.update(dataset=identity.DATASET, query_sha256=identity.QUERY_SHA256)
    uid = cfg["capture_uid"]
    inputs = estate.private(tmp_path / "identity-inputs", uid)
    assert post(client).status_code == 302
    app = Application.objects.get()
    request = cycle._request(PendingAction.objects.get(kind=sources.VERIFY))
    config = {
        "capture_uid": uid,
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
        inputs=inputs,
        cfg=cfg,
    )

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
            "observed_at": now - 30,
            "complete": True,
            "records": rows,
            **(firstgen or {}),
        }
        first.setdefault("count", len(first["records"]))
        boxes = [key_digest("company-box@example.test")]
        forwards = [key_digest("company-forward@example.test")]
        proof = {
            "version": 1,
            "kind": "provider_proof",
            "observed_at": now - 10,
            "complete": True,
            "mailboxes": boxes,
            "forwarders": forwards,
            **(provider or {}),
        }
        proof.setdefault(
            "counts",
            {
                "mailboxes": len(proof["mailboxes"]),
                "forwarders": len(proof["forwarders"]),
            },
        )
        estate.put(inputs, identity.FIRSTGEN_FILE, estate.encode(first), uid)
        estate.put(inputs, identity.PROVIDER_FILE, estate.encode(proof), uid)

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

    cap.write_batch, cap.write_inputs, cap.run = write_batch, write_inputs, run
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
        with pytest.raises(ValueError):
            sources.qualify("identity", {**cap.request, "effect": effect}, document)
    # And through the real publisher and assembler: held, and no receipt for the obligation.
    results = publish(cap)
    assert results["identity"]["held"] == 1
    assert results["identity"]["reasons"] == {"held_capture_invalid": 1}
    assert results["assemble"]["reasons"] == {"held_no_source_file": 1}
    assert guard.read_receipt(cap.request["scope"]) is None


@pytest.mark.django_db
def test_dy793_a_capture_never_carries_an_address_a_name_or_a_case_reference_in_clear(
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


# --- each refusal writes no pin ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy793_an_expired_batch_is_refused_whole_and_writes_nothing(cap):
    now = int(time.time())
    cap.write_inputs()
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


def stale_firstgen(cap):
    cap.write_inputs(
        firstgen={"observed_at": int(time.time()) - identity.FIRSTGEN_MAX_AGE - 5}
    )


def stale_provider(cap):
    cap.write_inputs(
        provider={"observed_at": int(time.time()) - identity.PROVIDER_MAX_AGE - 5}
    )


def put_raw(name, data):
    return lambda cap: cap.estate.put(cap.inputs, name, data, cap.uid)


INPUT_FAULTS = {
    "firstgen_missing": (drop(identity.FIRSTGEN_FILE), "input_missing"),
    "firstgen_stale": (stale_firstgen, "input_stale"),
    "firstgen_not_json": (
        put_raw(identity.FIRSTGEN_FILE, b"{not json"),
        "input_malformed",
    ),
    "firstgen_duplicate_field": (
        put_raw(identity.FIRSTGEN_FILE, b'{"version":1,"version":1}'),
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
def test_dy793_an_input_the_producer_does_not_own_is_refused(cap):
    """The inputs are the custodians' documents: a file another identity owns, a link or a wide mode is not one."""
    cap.write_batch()
    cap.write_inputs()
    path = cap.inputs / identity.PROVIDER_FILE
    cap.estate.put(
        cap.inputs, identity.PROVIDER_FILE, path.read_bytes(), cap.estate.owner
    )
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.write_inputs()
    (cap.inputs / "elsewhere").write_bytes(path.read_bytes())
    (cap.inputs / identity.PROVIDER_FILE).unlink()
    (cap.inputs / identity.PROVIDER_FILE).symlink_to("elsewhere")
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
    with receipts.open_directory(cap.config["pins"], uid=cap.uid) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match="another producer"):
            cap.run()
    assert cap.pins() == []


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
        "pins": cfg["pins"],
        "captures": cfg["captures"],
        "inputs": estate.private(cap.inputs.parent / "toy-inputs", cfg["capture_uid"]),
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
    # A deriver that returns a stream set the source does not define is refused, with no pin.
    Correspondence.derive = lambda self, s, r, n: kit.Derived(
        identities=r["identities"], streams={"frozen": []}
    )
    estate.reader[0] = cfg["capture_uid"]
    assert kit.run(Correspondence(), config)["reasons"] == {"not_derivable": 1}
    estate.reader[0] = estate.owner
    assert not (cfg["pins"] / (cap.request["scope"] + ".json")).exists()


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
        {"source", "capture_identity"}
        == set(provision.NOINHERIT)
        == set(provision.READ_ONLY)
    )
    user, password = superuser_login()
    names = list(ROLES.values())
    both = (ROLES["source"], ROLES["capture_identity"])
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
    produce = script.index("catalyst-onboarding-capture@identity.service")
    publishers = script.index("for role in")
    assert discover < produce < publishers
    # A refusal never stops the cycle: the assembler still runs, and the producer's failure is the cycle's status.
    assert "catalyst-onboarding-capture@identity.service || status=1" in script
    assert "set -eu" in script
