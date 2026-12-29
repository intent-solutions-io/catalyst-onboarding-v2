"""dy7.9.6: the agreements source's independent capture producer (slice 1; the custody proof is bead dy7.9.20, in tests/test_agreements_custody_proof.py).

`workflow.onboarding_agreements_capture` is the third deriver on the custodian kit (`workflow.onboarding_capture`): a
read-only projection of V2's own agreement intent rows plus the supplier's envelope listing, derived into exactly the
streams `onboarding_sources.qualify` requires of the `agreements` source for each effect. These tests drive the real
producer into the real `qualify`, the real publisher (`onboarding_sources.run_role`) and the real guard reader, with the
publisher estate of tests/test_onboarding_sources.py, and use synthetic subjects only. Provider state comes from the
listing alone; the application's own status columns are never a signature, and custody is emitted only on independent proof
(tests/test_agreements_custody_proof.py): the cases here complete instances that have no stored document, so every
obligation that needs one stays held. Each case of the owner's list of twenty is a test whose docstring
names it.
"""

import contextlib
import importlib
import json
import os
import re
import time
import uuid
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from psycopg import errors

from agreements.models import (
    ProviderObservation,
    AgreementInstance,
    AgreementRecipient,
    AgreementTemplateVersion,
    AgreementType,
    EnvelopeAttempt,
)
from agreements.services import template_digest
from applications.models import Application
from correspondence.models import AddressChange
from config import guards, runtime
from tests.support import ROOT, manage_as_owner
from tests.test_db_roles import connect  # noqa: F401  (fixture)
from tests.test_intake import post
from tests.test_source_role import LISTS, NOT_HELD, ROLES, as_source
from tests.test_onboarding_sources import _streams, publisher_estate  # noqa: F401
from workflow import onboarding_agreements_capture as agr
from workflow import onboarding_capture as kit
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_capture as command
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction
from workflow.onboarding_continuation import history as native_history
from workflow.onboarding_digests import (
    CANARY_DIGEST,
    provider_template_digest,
    recipient_digest,
)

MIGRATION = importlib.import_module(
    "workflow.migrations.0016_capture_agreements_role_grants"
)
GRANTED_COLUMNS = MIGRATION.COLUMNS
MIGRATION_18 = importlib.import_module(
    "workflow.migrations.0018_capture_agreements_custody_grants"
)
CUSTODY_COLUMNS = (
    MIGRATION_18.COLUMNS
)  # dy7.9.20: the same role's reads of where each stored document is sealed
ALL_COLUMNS = {**GRANTED_COLUMNS, **CUSTODY_COLUMNS}
UNITS = ROOT / "deploy" / "production"
# A frozen value: the producer's own query identity. It changes only when what the projection reads, or a rule that
# changes what a capture says, changes, and then this line is the review that says so.
QUERY_SHA256_FROZEN = "e9720f19d7cf44d057551591eb00111f06fbac8d85c429433220a4bb6ade67c1"
TENANT = receipts.digest("synthetic agreement account")
FENCE = receipts.digest("synthetic writer fence")
OTHER = receipts.digest("another account")
DROP = object()  # a field a test leaves out of a document
COMPANY = "company@example.test"


# --- the estate: one real submission, the real batch, the real supplier listing -----------------------------------


def approved_version(kind, number):
    """The approved template version of an agreement type, as the owner would leave it."""
    agreement_type = AgreementType.objects.get(key=kind)
    version = AgreementTemplateVersion.objects.create(
        agreement_type=agreement_type,
        version=1,
        provider_template_ref=f"template_{kind}",
        provider_template_number=number,
        recipient_slots={"SIGNER:1": 1, "SIGNER:2": 2},
        pdf_sha256=receipts.digest(["pdf", kind]),
    )
    AgreementTemplateVersion.objects.filter(pk=version.pk).update(
        status="approved", approved_by="user:synthetic", approved_at=_now()
    )
    version.refresh_from_db()
    return version


def _now():
    from django.utils import timezone

    return timezone.now()


def build(estate, tmp_path, client):
    """The producer's estate for one case: a fresh submission, its real batch request and the approved versions."""
    cfg = estate.configs["agreements"]
    versions = {"nda": approved_version("nda", 101)}
    versions["user_agreement"] = approved_version("user_agreement", 102)
    required = {kind: template_digest(v) for kind, v in versions.items()}
    cfg.update(
        dataset=agr.DATASET,
        query_sha256=agr.QUERY_SHA256,
        provider_tenant_sha256=TENANT,
        writer_fence_sha256=FENCE,
        required_versions=required,
    )
    uid = cfg["capture_uid"]
    # The supplier of the listing is a third identity: neither the producer nor the agreements publisher.
    supplier = estate.owner + 5000
    inputs = estate.private(tmp_path / "agreements-inputs", supplier)
    # The custody supplier is a fourth identity with a directory of its own (dy7.9.20).
    custodian = estate.owner + 6000
    custody_inputs = estate.private(tmp_path / "custody-inputs", custodian)
    assert post(client).status_code == 302
    app = Application.objects.get()
    request = cycle._request(PendingAction.objects.get(kind=sources.VERIFY))
    config = {
        "capture_uid": uid,
        "inputs_uid": supplier,
        "publisher_uid": estate.uids["agreements"],
        "pins": cfg["pins"],
        "captures": cfg["captures"],
        "inputs": inputs,
        "custody_inputs": custody_inputs,
        "custody_inputs_uid": custodian,
        "batch_directory": estate.queue,
        "dataset": agr.DATASET,
        "provider_tenant_sha256": TENANT,
        "writer_fence_sha256": FENCE,
        "single_writer_until": int(time.time()) + 3600,
        "required_versions": required,
    }
    cap = SimpleNamespace(
        estate=estate,
        app=app,
        address=app.email_key,
        request=request,
        config=config,
        uid=uid,
        supplier=supplier,
        inputs=inputs,
        custodian=custodian,
        custody_inputs=custody_inputs,
        cfg=cfg,
        versions=versions,
        required=required,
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

    def write_listing(entries=None, now=None, **overrides):
        now = int(time.time()) if now is None else now
        rows = (
            [other_entry("unrelated@example.test", now)] if entries is None else entries
        )
        doc = {
            "version": agr.LISTING_VERSION,
            "kind": "envelope_listing",
            "canary": CANARY_DIGEST,
            "tenant": TENANT,
            "observed_at": now - 10,
            "complete": True,
            "count": len(rows),
            "envelopes": rows,
            **overrides,
        }
        doc = {k: v for k, v in doc.items() if v is not DROP}
        estate.put(inputs, agr.LISTING_FILE, estate.encode(doc), supplier)

    def run(**kwargs):
        estate.reader[0] = uid
        try:
            return kit.run(agr.DERIVER, config, **kwargs)
        finally:
            estate.reader[0] = estate.owner

    def run_with(**changes):
        estate.reader[0] = uid
        try:
            return kit.run(agr.DERIVER, {**config, **changes})
        finally:
            estate.reader[0] = estate.owner

    def pins():
        return sorted(p.name for p in cfg["pins"].iterdir())

    def captured(scope=None):
        pin = json.loads(
            (cfg["pins"] / ((scope or request["scope"]) + ".json")).read_bytes()
        )
        document = json.loads(
            (cfg["captures"] / (pin["capture_sha256"] + ".json")).read_bytes()
        )
        return pin, document

    cap.write_batch, cap.write_listing, cap.run = write_batch, write_listing, run
    cap.run_with, cap.pins, cap.captured = run_with, pins, captured
    return cap


@pytest.fixture
def cap(publisher_estate, tmp_path, client, db):  # noqa: F811
    yield build(publisher_estate, tmp_path, client)
    # Some tests insert rows whose parents do not exist (foreign keys are deferred): the transaction is rolled back,
    # never committed, so the end-of-test constraint check is skipped.
    transaction.set_rollback(True)


@pytest.fixture
def committed(publisher_estate, tmp_path, client, privileged_reset):  # noqa: F811
    cap = build(publisher_estate, tmp_path, client)
    cap.reset = privileged_reset
    return cap


# --- what a case can hold, and what the listing shows ----------------------------------------------------------------


def instance_of(
    cap,
    kind="nda",
    *,
    issue="issued",
    signing="not_started",
    envelope=True,
    applicant=None,
    custody="not_due",
    version=None,
):
    """An agreement instance of the case with its two recipients, as native issuing leaves it, in the stated state."""
    instance = AgreementInstance.objects.create(
        application=cap.app,
        agreement_type=AgreementType.objects.get(key=kind),
        template_version=version or cap.versions[kind],
        external_key=f"ag_{uuid.uuid4().hex}",
    )  # a new instance starts held and uncreated; the state is set as the issuing services would leave it
    for who, order, email, name in (
        ("applicant", 1, applicant or cap.app.email, "Synthetic Signer"),
        ("staff", 2, COMPANY, "Synthetic Company"),
    ):
        AgreementRecipient.objects.create(
            instance=instance,
            role="SIGNER",
            signing_order=order,
            required=True,
            who=who,
            name=name,
            email=email,
        )
    AgreementInstance.objects.filter(pk=instance.pk).update(
        issue_status=issue,
        envelope_id=f"env-{uuid.uuid4().hex}" if envelope else "",
    )
    with transaction.atomic():
        if signing == "signing_complete_verified":
            # The database accepts a verified signing status only with a fresh read in the same transaction.
            ProviderObservation.objects.create(
                instance=instance,
                application=cap.app,
                source="read",
                event="",
                envelope_status="COMPLETED",
                recipients=[],
                identity_match=True,
                recipients_match=True,
                all_required_signed=True,
                content_sha256="z",
                observed_at=_now(),
            )
        AgreementInstance.objects.filter(pk=instance.pk).update(
            signing_status=signing, custody_status=custody
        )
    instance.refresh_from_db()
    return instance


def entry_of(
    instance,
    status="PENDING",
    signed=(False, False),
    *,
    completed=None,
    template=None,
    external=None,
    envelope=None,
    recipients=None,
    distribution="NONE",
    expired=False,
    age=100,
    items=None,
):
    """The supplier's listing entry for `instance`, as the provider would show it: digests only. `items` are the digests of
    the envelope's item ids (None: the supplier could not give the whole set)."""
    rows = list(instance.recipients.order_by("signing_order"))
    now = int(time.time())
    return {
        "envelope": envelope or receipts.digest(instance.envelope_id),
        "external": external or receipts.digest(instance.external_key),
        "template": template
        or provider_template_digest(instance.template_version.provider_template_number),
        "status": status,
        "distribution": distribution,
        "created_at": now - age,
        "completed_at": completed if completed is not None else None,
        "items": items,
        "recipients": recipients
        if recipients is not None
        else [
            {
                "address": recipient_digest(r.email),
                "role": r.role,
                "order": r.signing_order,
                "signing": "SIGNED" if flag else "NOT_SIGNED",
                "expired": expired,
            }
            for r, flag in zip(rows, signed)
        ],
    }


def other_entry(address, now=None, status="PENDING"):
    """An envelope of someone else in the same account: its digests are nobody's of this case."""
    now = int(time.time()) if now is None else now
    return {
        "envelope": receipts.digest(["other", address]),
        "external": receipts.digest(["other-external", address]),
        "template": provider_template_digest(101),
        "status": status,
        "distribution": "NONE",
        "created_at": now - 3600,
        "completed_at": None,
        "items": None,
        "recipients": [
            {
                "address": recipient_digest(address),
                "role": "SIGNER",
                "order": 1,
                "signing": "NOT_SIGNED",
                "expired": False,
            }
        ],
    }


def done(instance, completed=None, **changes):
    """A completed instance's entry: every required recipient signed."""
    return entry_of(
        instance,
        "COMPLETED",
        (True, True),
        completed=int(time.time()) - 50 if completed is None else completed,
        **changes,
    )


def complete(cap, kind="nda", *, custody="stored_verified", **kwargs):
    """A completed instance the application itself says is complete, with the provider's matching entry."""
    instance = instance_of(
        cap,
        kind,
        signing="signing_complete_verified",
        custody=custody,
        **kwargs,
    )
    return instance, done(instance)


def step(cap, instance, effect="create_agreement", **provider_changes):
    """A request for one provider step of `instance`, the `provider` binding built as the application builds it."""
    version = instance.template_version
    rows = list(
        instance.recipients.order_by("signing_order").values(
            "who", "role", "signing_order", "required", "email", "name"
        )
    )
    digest = template_digest(version)
    kind = instance.agreement_type.key
    provider = {
        "template": digest,
        "current_template": digest,
        "document": version.pdf_sha256,
        "blocked": False,
        "tenant": TENANT,
        "participants": receipts.digest(rows),
        "external": receipts.digest(instance.external_key),
        "signing_origin": receipts.digest("https://sign.example.test"),
        "cancelled": False,
        "distribution": "service",
        "signing": "not_started",
        "custody": "not_due",
        "issue": {
            "create_agreement": "create_pending",
            "distribute_agreement": "distribute_pending",
            "send_signing_link": "issued",
            sources.REMIND_SIGNING: "issued",
        }[effect],
        "envelope": ""
        if effect == "create_agreement"
        else receipts.digest(instance.envelope_id),
        "wording": {
            "status": "approved",
            "synthetic": False,
            "version": 1,
            "sha256": receipts.digest("notice"),
        },
        **provider_changes,
    }
    if kind != "nda":
        provider["kind"] = kind
        if "history" not in provider_changes:
            provider["history"] = native_history(instance.application, exclude=instance)
    return {
        **ask(cap, effect, input=str(instance.public_id)),
        "provider": provider,
    }


def ask(cap, effect, **extra):
    """A request for `effect` for the case: the real discovery request with another effect named."""
    asked = {**cap.request, "effect": effect, **extra}
    if effect in sources.CONTINUATION:
        asked.setdefault("held", False)
    return asked


def qualify(cap, asked, document, pin=None):
    pin = pin or cap.captured(asked["scope"])[0]
    sources.qualify(
        "agreements",
        asked,
        document,
        required_versions=cap.required,
        observed_at=pin["observed_at"],
        provider_tenant=TENANT,
    )


def derive_ask(cap, asked, entries=None):
    """One pass for the request `asked` (the listing rewritten when `entries` are given) and the pin and capture it made."""
    if asked["effect"] in sources.CONTINUATION:
        asked.setdefault("held", False)
    cap.write_batch(asked)
    if entries is not None or not (cap.inputs / agr.LISTING_FILE).exists():
        cap.write_listing(entries)
    result = cap.run()
    assert result["captured"] == 1, result["reasons"]
    cap.last = asked
    return cap.captured(asked["scope"])


def held_ask(cap, asked, entries=None):
    """The capture is made and pinned (truthfully) and `qualify` refuses it: the publisher holds. dy7.9.23: for an expected
    reason, unless what stops it is no person's own state: a reason in `sources.FAULT_EXCEPTIONS`, or an approved version
    or an account this producer is not configured for."""
    pin, document = derive_ask(cap, asked, entries)
    with pytest.raises(sources.Held) as refused:
        qualify(cap, asked, document, pin)
    named = {row["reason"] for row in document["streams"]["exceptions"]}
    elsewhere = asked.get("provider", {}).get("tenant", TENANT) != TENANT
    fault = bool(named & set(sources.FAULT_EXCEPTIONS)) or (
        refused.value.code == "held_bad_config"
        and (elsewhere or "wrong_template" in named)
    )
    assert refused.value.code in (sources.FAULTS if fault else sources.EXPECTED)
    return document["streams"]


def clear_ask(cap, asked, entries=None):
    pin, document = derive_ask(cap, asked, entries)
    qualify(cap, asked, document, pin)
    return document["streams"]


def held(cap, effect="send_verification", entries=None, **extra):
    return held_ask(cap, ask(cap, effect, **extra), entries)


def clear(cap, effect="send_verification", entries=None, **extra):
    return clear_ask(cap, ask(cap, effect, **extra), entries)


def reasons(streams):
    return sorted({row["reason"] for row in streams["exceptions"]})


def held_for(cap, asked, entries=None, because=()):
    """A hold with its cause named: the capture carries exactly these reasons (none when `because` is empty, so the hold
    is `qualify`'s own comparison of the streams, which the caller then asserts), never an unexplained refusal."""
    streams = held_ask(cap, asked, entries)
    assert reasons(streams) == sorted(because)
    return streams


def publish(cap):
    """The other six sources, then the agreements publisher and the assembler: the deployed cycle's order."""
    estate = cap.estate
    now = int(time.time())
    asked = cap.last
    for role in sources.STREAMS:
        if role != "agreements":
            estate.capture(role, asked, _streams(role, asked), now)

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


@contextlib.contextmanager
def gate_signing(cap, *kinds):
    """NOT the production configuration (production's gate is `signing_and_custody` for both kinds): the named types'
    gate (the NDA's by default) set to signing alone, so a test can show what `qualify` accepts once custody no longer
    holds. The type table is the migration owner's; the case's rows are committed, and the gate is restored."""
    owner = cap.reset.connect("owner", autocommit=True)
    kinds = kinds or ("nda",)
    owner.execute(
        "UPDATE agreements_agreementtype SET gate = 'signing' WHERE key = ANY(%s)",
        [list(kinds)],
    )
    try:
        yield
    finally:
        owner.execute(
            "UPDATE agreements_agreementtype SET gate = 'signing_and_custody' WHERE key = ANY(%s)",
            [list(kinds)],
        )


def both_complete(cap, custody="stored_verified"):
    now = int(time.time())
    nda = instance_of(cap, signing="signing_complete_verified", custody=custody)
    ua = instance_of(
        cap, "user_agreement", signing="signing_complete_verified", custody=custody
    )
    return (
        nda,
        ua,
        [
            done(nda, age=1000, completed=now - 900),
            done(ua, age=500, completed=now - 100),
        ],
    )


def with_custody(document):
    """The same capture with a custody row for each instrument: what a custodian that stored the documents would add."""
    streams = document["streams"]
    custody = [
        {**{k: v for k, v in row.items() if k != "state"}, "state": "document_verified"}
        for row in streams["instruments"]
    ]
    return {**document, "streams": {**streams, "custody": custody}}


# --- the round trip: the owner's twenty cases -------------------------------------------------------------------------

NON_AGREEMENT = [
    sources.VERIFY,
    sources.QUESTION,
    sources.REMINDER,
    sources.RECEIPT,
    sources.EVIDENCE,
    sources.ASSESS,
    sources.ROUTINE,
    sources.SERVICE_REPLY,
    *sorted(sources.COORDINATOR),
]


@pytest.mark.django_db
@pytest.mark.parametrize("effect", NON_AGREEMENT)
def test_dy796_case01_an_eligible_fresh_case_with_complete_evidence_clears_every_non_agreement_effect(
    cap, effect
):
    """Case 1 (a clear): a case with no instance, no historical record and nothing for its address in a complete, fresh
    listing is captured with every stream empty, and `qualify` accepts it for each effect that holds on nothing."""
    streams = clear(cap, effect)
    assert not any(streams.values())
    pin, document = cap.captured()
    assert document["tenant"] == TENANT and pin["tenant"] == TENANT
    assert pin["writer_fence_sha256"] == FENCE
    assert pin["single_writer_until"] == cap.config["single_writer_until"]
    assert pin["counts"] == dict.fromkeys(sources.STREAMS["agreements"], 0)


@pytest.mark.django_db
def test_dy796_case01_the_first_nda_is_clear_for_a_fresh_case_and_the_whole_chain_accepts_it(
    cap,
):
    """Case 1 (a clear), through the real publisher, the assembler and the guard's own reader."""
    streams = clear(cap, sources.NDA, template=cap.required["nda"])
    assert not any(streams.values())
    results = publish(cap)
    assert {role: r["held"] for role, r in results.items()} == dict.fromkeys(results, 0)
    observed = guard.read_receipt(cap.request["scope"])
    assert receipts.verified(observed, cap.request["scope"], sources.NDA, time.time())


@pytest.mark.django_db
def test_dy796_case19_a_clear_capture_is_accepted_by_the_existing_publisher_and_a_held_one_is_not(
    cap,
):
    """Case 19 (publisher contract): the producer's pin and capture are read by `onboarding_sources.observe` unchanged
    (the dataset, the query identity, the tenant, the fence), and a capture `qualify` refuses is published as a hold."""
    clear(cap, sources.VERIFY)
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0
    assert receipts.verified(
        guard.read_receipt(cap.request["scope"]),
        cap.request["scope"],
        sources.VERIFY,
        time.time(),
    )
    instance = instance_of(cap)
    held(cap, sources.VERIFY, [entry_of(instance)])
    results = publish(cap)
    assert results["agreements"]["held"] == 1 and results["assemble"]["held"] == 1


@pytest.mark.django_db
def test_dy796_case19_the_ndas_provider_step_passes_the_publishers_tenant_and_fence_checks(
    cap,
):
    """Case 19, the NDA's provider step: `observe` also requires the pin's tenant, writer fence and single-writer interval,
    which this producer carries from its own configuration; a publisher enrolled for another tenant or fence refuses."""
    instance = instance_of(cap, issue="create_pending", envelope=False)
    asked = step(cap, instance, "create_agreement")
    clear_ask(cap, asked)
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0
    assert receipts.verified(
        guard.read_receipt(asked["scope"]),
        asked["scope"],
        "create_agreement",
        time.time(),
    )
    for key, true in (
        ("provider_tenant_sha256", TENANT),
        ("writer_fence_sha256", FENCE),
    ):
        cap.cfg[key] = OTHER
        assert publish(cap)["agreements"]["held"] == 1, key
        cap.cfg[key] = true
    assert publish(cap)["agreements"]["held"] == 0


@pytest.mark.django_db
def test_dy796_case02_proven_absence_clears_while_other_peoples_envelopes_are_in_the_listing(
    cap,
):
    """Case 2 (a clear): the listing is complete and fresh and holds envelopes, none for this person's addresses, so
    absence is proven rather than assumed. The same listing with one envelope for the person's address is a hold."""
    others = [other_entry(f"other-{n}@example.test") for n in range(5)]
    streams = clear(cap, sources.VERIFY, others)
    assert not any(streams.values())
    clear(cap, sources.NDA, others, template=cap.required["nda"])
    mine = [*others, other_entry(cap.address)]
    streams = held(cap, sources.VERIFY, mine)
    assert reasons(streams) == ["foreign_envelope"]
    streams = held(cap, sources.NDA, mine, template=cap.required["nda"])
    assert reasons(streams) == ["foreign_envelope"]


@pytest.mark.django_db
def test_dy796_case02_an_address_the_case_asked_to_change_to_is_searched_too(cap):
    """Case 2: absence is proven for every address the case holds, an address change's included."""
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=2_000_000_000,
        verified_request_id=2_000_000_000,
        new_address_challenge_id=2_000_000_000,
        new_address="elsewhere@example.test",
        state="pending",
        expires_at=_now(),
    )
    streams = held(cap, sources.VERIFY, [other_entry("elsewhere@example.test")])
    assert reasons(streams) == ["foreign_envelope"]


@pytest.mark.django_db
def test_dy796_case03_an_existing_applicable_agreement_holds_a_repeat_request(cap):
    """Case 3 (a hold): the case already has an NDA, issued and shown pending by the listing. The first NDA is asked for
    again: the capture is not empty, so the publisher holds it, and so does every other effect that needs absence."""
    instance = instance_of(cap)
    entries = [entry_of(instance)]
    streams = held(cap, sources.NDA, entries, template=cap.required["nda"])
    assert (
        reasons(streams) == []
    )  # nothing is inconsistent: the agreement is simply there
    assert [r["kind"] for r in streams["instruments"]] == ["nda"]
    assert [r["status"] for r in streams["envelopes"]] == ["PENDING"]
    streams = held(cap, sources.VERIFY, entries)
    assert reasons(streams) == [] and [r["kind"] for r in streams["instruments"]] == [
        "nda"
    ]
    # A request to create the NDA again, for the instance that already has its envelope, is not a clear either: the
    # producer shows the envelope the provider already holds, where a create expects the provider to hold none.
    streams = held_for(cap, step(cap, instance, "create_agreement"), entries)
    assert [r["status"] for r in streams["envelopes"]] == ["PENDING"]


def member_on_file(cap):
    owner = cap.reset.connect("owner", autocommit=True)
    owner.execute(
        "INSERT INTO applications_memberagreementonfile"
        " (public_id, email_key, covers, completion_verified, recorded_by)"
        " VALUES (gen_random_uuid(), %s, '{\"nda\": \"v1\"}', true, 'owner:synthetic')",
        [cap.address],
    )


def imported(cap, table, *, v1_id="synthetic-1", attached=True):
    """An imported first-generation record, of the case (or, `attached=False`, of no case, as the importer keeps a row
    whose case it could not place; such a row keeps no personal column)."""
    cap.reset.connect("owner", autocommit=True).execute(
        "INSERT INTO firstgen_importedrecord"
        " (v1_table, v1_id, application_id, kind, message_id, target, data, run_ref)"
        " VALUES (%s, %s, %s, 'k', '', '', '{}'::jsonb, gen_random_uuid())",
        [table, v1_id, cap.app.pk if attached else None],
    )


def test_dy796_case03_a_member_on_file_for_the_persons_address_holds(committed):
    """Case 3 (a hold): a member-on-file record for the person's address is agreement history whose document this
    producer cannot see: `historical`, for an effect that otherwise needs nothing."""
    cap = committed
    assert not any(clear(cap, sources.VERIFY).values())
    member_on_file(cap)
    assert reasons(held(cap, sources.VERIFY)) == ["historical"]
    assert reasons(held(cap, sources.NDA, template=cap.required["nda"])) == [
        "historical"
    ]


def test_dy796_case03_an_imported_first_generation_agreement_holds_and_another_record_does_not(
    committed,
):
    """Case 3 (a hold): an imported first-generation agreement record of the case is `historical`; a record of another
    kind is not agreement history."""
    cap = committed
    imported(cap, "case_event")
    assert not any(clear(cap, sources.VERIFY).values())
    imported(cap, "agreement")
    assert reasons(held(cap, sources.VERIFY)) == ["historical"]


@pytest.mark.parametrize("custody", ["pending", "stored_verified"])
def test_dy796_case04_production_gate_holds_the_user_agreements_steps_after_a_signed_nda_for_custody_unproven(
    committed, custody
):
    """Case 4 under the production gate (`signing_and_custody` for both kinds, AAR 022:107): with the NDA signed and
    complete in the listing, every step of the User Agreement holds with `custody_unproven`, whatever the application's
    own custody column says (pending or stored and verified): no independent proof of a stored document exists until
    bead dy7.9.20, so an application assertion never decides it."""
    cap = committed
    nda, nda_entry = complete(cap, custody=custody)
    ua = instance_of(cap, "user_agreement", issue="create_pending", envelope=False)
    hand = hand_history(cap, exclude=ua) if custody == "pending" else None
    asked = step(cap, ua, "create_agreement", **({"history": hand} if hand else {}))
    assert asked["provider"]["history"][0]["custody"] == (
        "document_verified" if custody == "stored_verified" else ""
    )
    streams = held_for(cap, asked, [nda_entry], because=["custody_unproven"])
    assert streams["custody"] == []
    assert [r["instance"] for r in streams["exceptions"]] == [str(nda.public_id)]
    envelope = f"env-{uuid.uuid4().hex}"  # an envelope id is set once
    for issue, effect, status in (
        ("distribute_pending", "distribute_agreement", "DRAFT"),
        ("issued", "send_signing_link", "PENDING"),
    ):
        AgreementInstance.objects.filter(pk=ua.pk).update(
            issue_status=issue, envelope_id=envelope
        )
        ua.refresh_from_db()
        held_for(
            cap,
            step(cap, ua, effect, **({"history": hand} if hand else {})),
            [nda_entry, entry_of(ua, status)],
            because=["custody_unproven"],
        )


def test_dy796_case04_qualify_contract_under_a_signing_only_gate_not_production_config_the_user_agreements_steps_clear(
    committed,
):
    """Qualify contract under a signing-only gate (NOT the production configuration): where no stored document is owed,
    a signed NDA's complete listing entry lets the User Agreement's create, distribute and link steps clear, with the
    custody stream empty. This is what the producer will emit once the type's gate no longer needs a document, and it
    shows `custody_unproven` is the only thing holding the production case."""
    cap = committed
    nda, nda_entry = complete(cap, custody="not_due")
    ua = instance_of(cap, "user_agreement", issue="create_pending", envelope=False)
    with gate_signing(cap):
        envelope = f"env-{uuid.uuid4().hex}"  # an envelope id is set once
        for issue, effect, status in (
            ("create_pending", "create_agreement", None),
            ("distribute_pending", "distribute_agreement", "DRAFT"),
            ("issued", "send_signing_link", "PENDING"),
        ):
            AgreementInstance.objects.filter(pk=ua.pk).update(
                issue_status=issue,
                **({} if status is None else {"envelope_id": envelope}),
            )
            ua.refresh_from_db()
            asked = step(cap, ua, effect)
            assert asked["provider"]["history"][0]["custody"] == ""
            entries = [nda_entry] + ([] if status is None else [entry_of(ua, status)])
            streams = clear_ask(cap, asked, entries)
            assert streams["custody"] == [] and streams["exceptions"] == []
            assert {r["kind"] for r in streams["instruments"]} == {
                "nda",
                "user_agreement",
            }


@pytest.mark.django_db
def test_dy796_case05_an_incomplete_agreement_never_clears_a_continuation_or_the_first_credentials(
    cap,
):
    """Case 5 (a hold): the NDA is issued and partly signed (the provider agrees), so nothing that needs it complete clears."""
    nda = instance_of(cap, signing="partially_signed")
    entries = [entry_of(nda, "PENDING", (True, False))]
    # No completion time the provider gave: the credentials hold on that as well as on the incomplete signing.
    assert reasons(held(cap, "provision_invite", entries)) == ["status_conflict"]
    streams = held(cap, sources.ADVANCE, entries, **continuation(cap, "user_agreement"))
    assert [r["status"] for r in streams["envelopes"]] == ["PENDING"]
    assert streams["signatures"] == []
    asked = ask(cap, sources.RELEASE, **continuation(cap))
    assert (
        asked["history"][0]["status"] != "completed"
    )  # the release needs the case's agreements complete
    streams = held_for(cap, asked, entries)
    assert streams["signatures"] == [] and streams["custody"] == []


def hand_history(cap, exclude=None):
    """A history for a case whose completed agreement the application's own custody column does not call stored and
    verified. Native history refuses such a case under the default gate (`history_unresolved`), so no real request names
    it; this is the request a stale or hostile batch would carry, which the producer must hold on its own account."""
    return [
        {
            "kind": i.agreement_type.key,
            "instance": str(i.public_id),
            "version": template_digest(i.template_version),
            "envelope": receipts.digest(i.envelope_id),
            "status": "completed",
            "custody": "",
        }
        for i in AgreementInstance.objects.filter(application=cap.app)
        .select_related("agreement_type", "template_version")
        .order_by("pk")
        if exclude is None or i.pk != exclude.pk
    ]


def continuation(cap, advance=None, history=None):
    """What a continuation request carries beyond the case's own: the real history, the held flag and the template."""
    extra = {"history": history or native_history(cap.app), "held": False}
    if advance:
        extra.update(input=advance, template=cap.required[advance])
    return extra


@pytest.mark.django_db
@pytest.mark.parametrize(
    "kind", ["rejected", "recipient_rejected", "app_says_declined"]
)
def test_dy796_case06_a_declined_agreement_holds(cap, kind):
    """Case 6 (a hold): the provider shows the envelope or a recipient rejected, or the application recorded a decline:
    `declined`, whatever else the capture says."""
    instance = instance_of(
        cap, signing="declined" if kind == "app_says_declined" else "not_started"
    )
    entry = entry_of(instance)
    if kind == "rejected":
        entry["status"] = "REJECTED"
    if kind == "recipient_rejected":
        entry["recipients"][0]["signing"] = "REJECTED"
    streams = held(cap, sources.VERIFY, [entry])
    assert "declined" in reasons(streams)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "kind", ["expired", "cancelled", "listing_cancelled", "replaced"]
)
def test_dy796_case06_an_expired_cancelled_or_replaced_agreement_holds(cap, kind):
    """Case 6, the other ways an agreement stops being the live one: each is its own reason, never an absence."""
    instance = instance_of(cap)
    entry = entry_of(instance)
    now = _now()
    if kind == "expired":
        entry = entry_of(instance, expired=True)
    if kind == "cancelled":
        AgreementInstance.objects.filter(pk=instance.pk).update(cancel_requested_at=now)
    if kind == "listing_cancelled":
        entry["status"] = "CANCELLED"
    if kind == "replaced":
        AgreementInstance.objects.filter(pk=instance.pk).update(
            replaced_at=now, replacement_reason="integrity_replaced"
        )
    expected = {
        "expired": "expired",
        "cancelled": "cancelled",
        "listing_cancelled": "cancelled",
        "replaced": "replaced",
    }[kind]
    assert expected in reasons(held(cap, sources.VERIFY, [entry]))


def test_dy796_case07_qualify_contract_under_a_signing_only_gate_not_production_config_a_proven_applicant_signature_clears_the_countersign(
    committed,
):
    """Qualify contract under a signing-only gate (NOT the production configuration): the User Agreement shows the
    applicant signed and the company outstanding. The company's countersignature clears (the signature row says so from
    the listing); the release that needs the agreement complete is held, for that reason and no other; and an
    application that says the applicant signed while the listing does not leaves no such row."""
    cap = committed
    nda, nda_entry = complete(cap, custody="not_due")
    ua = instance_of(cap, "user_agreement", signing="partially_signed")
    pending = entry_of(ua, "PENDING", (True, False))
    with gate_signing(cap):
        asked = ask(
            cap, sources.COUNTERSIGN, input=str(ua.public_id), **continuation(cap)
        )
        streams = clear_ask(cap, asked, [nda_entry, pending])
        assert [
            r["state"] for r in streams["signatures"] if r["kind"] == "user_agreement"
        ] == ["applicant_verified_company_outstanding"]
        release = ask(cap, sources.RELEASE, **continuation(cap))
        assert {i["kind"]: i["status"] for i in release["history"]}[
            "user_agreement"
        ] != "completed"
        streams = held_for(cap, release, [nda_entry, pending])
        assert [r["kind"] for r in streams["signatures"]] == [
            "nda"
        ]  # the User Agreement is not signed by both
        # The listing shows nobody signed: the claim is a conflict, there is no signature row and the countersign holds.
        unsigned = entry_of(ua, "PENDING", (False, False))
        streams = held_for(
            cap, asked, [nda_entry, unsigned], because=["status_conflict"]
        )
        assert not [r for r in streams["signatures"] if r["kind"] == "user_agreement"]


def test_dy796_case07_production_gate_holds_the_countersign_and_the_release_for_custody_unproven(
    committed,
):
    """Case 7 under the production gate: the applicant's signature is proven and the company's countersignature would
    clear on signing alone, but the signed NDA the case already holds is `custody_unproven`, so the countersign and the
    release both hold, whatever the application's custody column says."""
    cap = committed
    nda, nda_entry = complete(cap, custody="stored_verified")
    ua = instance_of(cap, "user_agreement", signing="partially_signed")
    entries = [nda_entry, entry_of(ua, "PENDING", (True, False))]
    asked = ask(cap, sources.COUNTERSIGN, input=str(ua.public_id), **continuation(cap))
    streams = held_for(cap, asked, entries, because=["custody_unproven"])
    assert [
        r["state"] for r in streams["signatures"] if r["kind"] == "user_agreement"
    ] == ["applicant_verified_company_outstanding"]
    held_for(
        cap,
        ask(cap, sources.RELEASE, **continuation(cap)),
        entries,
        because=["custody_unproven"],
    )


def test_dy796_case07_a_company_signature_without_the_applicants_is_never_a_countersign_clear(
    committed,
):
    """Case 7: the company signed first and the applicant has not. Only the applicant's signature, with the company's
    outstanding, is the state the countersign rests on, so the countersign holds and no signature row is derived (here
    under the signing-only gate, so no custody hold hides the cause)."""
    cap = committed
    nda, nda_entry = complete(cap, custody="not_due")
    ua = instance_of(cap, "user_agreement", signing="partially_signed")
    company_first = entry_of(ua, "PENDING", (False, True))
    with gate_signing(cap):
        asked = ask(
            cap, sources.COUNTERSIGN, input=str(ua.public_id), **continuation(cap)
        )
        streams = held_for(cap, asked, [nda_entry, company_first])
        assert not [r for r in streams["signatures"] if r["kind"] == "user_agreement"]
        # The control: the same case with the applicant's signature clears.
        clear_ask(cap, asked, [nda_entry, entry_of(ua, "PENDING", (True, False))])


@pytest.mark.django_db
def test_dy796_case08_the_wrong_template_version_holds(cap):
    """Case 8 (a hold): a version that is not the approved one is `wrong_template`, whether the producer's own approved
    versions disagree with the instance's or the provider's envelope was made from another template."""
    instance = instance_of(cap, issue="create_pending", envelope=False)
    asked = step(cap, instance, "create_agreement")
    cap.write_batch(asked)
    cap.write_listing()
    wrong = {**cap.required, "nda": receipts.digest("a superseded version")}
    assert cap.run_with(required_versions=wrong)["captured"] == 1
    document = cap.captured(asked["scope"])[1]
    assert reasons(document["streams"]) == ["wrong_template"]
    # The provider's envelope was made from another template than the instance's approved version.
    AgreementInstance.objects.filter(pk=instance.pk).update(
        issue_status="distribute_pending", envelope_id=f"env-{uuid.uuid4().hex}"
    )
    instance.refresh_from_db()
    entry = entry_of(instance, "DRAFT", template=provider_template_digest(999))
    streams = held_ask(cap, step(cap, instance, "distribute_agreement"), [entry])
    assert "wrong_template" in reasons(streams)


@pytest.mark.django_db
def test_dy796_case09_a_recipient_or_signatory_that_is_not_the_instances_holds(cap):
    """Case 9 (a hold): the provider's recipients are not the instance's (an address, a role or an order differs), or the
    instance's applicant slot is not one of this person's addresses. Neither is the person's agreement."""
    instance = instance_of(cap)
    swapped = entry_of(instance)
    swapped["recipients"][0]["address"] = recipient_digest("someone.else@example.test")
    assert "recipient_mismatch" in reasons(held(cap, sources.VERIFY, [swapped]))
    reordered = entry_of(instance)
    reordered["recipients"][0]["order"] = 9
    assert "recipient_mismatch" in reasons(held(cap, sources.VERIFY, [reordered]))
    role = entry_of(instance)
    role["recipients"][1]["role"] = "VIEWER"
    assert "recipient_mismatch" in reasons(held(cap, sources.VERIFY, [role]))


@pytest.mark.django_db
def test_dy796_case09_an_instance_whose_applicant_slot_is_not_the_persons_address_holds(
    cap,
):
    """Case 9 (a hold): even a listing that matches the instance's recipients exactly is not the person's agreement when
    the instance's applicant slot names another address."""
    stranger = instance_of(cap, applicant="stranger@example.test")
    assert "recipient_mismatch" in reasons(
        held(cap, sources.VERIFY, [entry_of(stranger)])
    )


@pytest.mark.django_db
def test_dy796_case09_a_request_for_another_identity_is_refused_and_pins_nothing(cap):
    """Case 9: the request's identities digest must be the case's own; another person's is `identity_mismatch`."""
    asked = ask(cap, sources.VERIFY, identities=receipts.digest(["someone", "else"]))
    cap.write_batch(asked)
    cap.write_listing()
    result = cap.run()
    assert (result["captured"], result["reasons"]) == (0, {"identity_mismatch": 1})
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy796_case10_duplicate_envelopes_for_one_instance_hold(cap):
    """Case 10 (a hold): two envelopes under the instance's external key, or one envelope listed twice, are
    `duplicate_envelope`: which of them is the agreement cannot be said."""
    instance = instance_of(cap)
    first = entry_of(instance)
    again = entry_of(instance, envelope=receipts.digest("a second envelope"))
    streams = held(cap, sources.VERIFY, [first, again])
    assert "duplicate_envelope" in reasons(streams)
    streams = held(cap, sources.VERIFY, [first, dict(first)])
    assert "duplicate_envelope" in reasons(streams)


@pytest.mark.django_db
def test_dy796_case10_a_conflicting_envelope_for_the_person_or_a_foreign_one_under_the_key_holds(
    cap,
):
    """Case 10: an envelope for the person's address that no instance of the case names, and an envelope under the
    instance's own id but another external key, are `foreign_envelope`."""
    instance = instance_of(cap)
    streams = held(cap, sources.VERIFY, [entry_of(instance), other_entry(cap.address)])
    assert reasons(streams) == ["foreign_envelope"]
    foreign = entry_of(instance, external=receipts.digest("another external key"))
    assert "foreign_envelope" in reasons(held(cap, sources.VERIFY, [foreign]))


@pytest.mark.django_db
def test_dy796_case11_missing_custody_holds_a_completed_history_and_the_first_credentials(
    cap,
):
    """Case 11 (a hold): every completed agreement of the default gate owes a stored, verified document. This slice emits
    no custody row for an instance with no stored document (the proof is bead dy7.9.20) and holds each such instrument
    itself as `custody_unproven`, so the continuation and the credentials hold for that reason even with a custody row
    added by hand."""
    nda, ua, entries = both_complete(cap)
    asked = ask(cap, "provision_invite")
    streams = held_for(cap, asked, entries, because=["custody_unproven"])
    assert streams["custody"] == []
    assert len(streams["exceptions"]) == 2  # one for each completed instrument
    assert (
        len(streams["instruments"])
        == len(streams["envelopes"])
        == len(streams["signatures"])
        == 2
    )
    pin, document = cap.captured(asked["scope"])
    with pytest.raises(
        ValueError
    ):  # a custody row added by hand does not lift the hold
        qualify(cap, asked, with_custody(document), pin)
    asked = ask(cap, sources.RELEASE, **continuation(cap))
    streams = held_for(cap, asked, entries, because=["custody_unproven"])
    assert streams["custody"] == []
    pin, document = cap.captured(asked["scope"])
    with pytest.raises(ValueError):
        qualify(cap, asked, with_custody(document), pin)
    advance = ask(cap, sources.ADVANCE, **continuation(cap, "user_agreement"))
    # The advance needs the User Agreement not yet issued: the case has it (a second hold besides the custody one).
    assert "user_agreement" in {i["kind"] for i in advance["history"]}
    held_for(cap, advance, entries, because=["custody_unproven"])


@pytest.mark.parametrize("custody", ["pending", "stored_verified"])
def test_dy796_custody_unproven_holds_a_completed_nda_whatever_the_applications_custody_says_through_publish_and_assemble(
    committed, custody
):
    """The application's own custody column is an assertion, not proof: a completed NDA under the default gate, with the
    application's custody pending or stored and verified, holds the next step (advance to the User Agreement) with
    `custody_unproven`; the publisher records the hold and the assembler publishes none."""
    cap = committed
    nda, nda_entry = complete(cap, custody=custody)
    hand = hand_history(cap) if custody == "pending" else None
    asked = ask(cap, sources.ADVANCE, **continuation(cap, "user_agreement", hand))
    assert asked["history"][0]["custody"] == (
        "document_verified" if custody == "stored_verified" else ""
    )
    streams = held_for(cap, asked, [nda_entry], because=["custody_unproven"])
    assert streams["custody"] == []
    results = publish(cap)
    assert results["agreements"]["held"] == 1 and results["assemble"]["held"] == 1
    assert not receipts.verified(
        guard.read_receipt(asked["scope"]), asked["scope"], sources.ADVANCE, time.time()
    )
    if custody == "pending":
        # The control: where the type owes no stored document (and the request names no custody), the same capture is
        # accepted by the publisher and the assembler, so `custody_unproven` is what held it.
        with gate_signing(cap):
            clear_ask(cap, asked, [nda_entry])
            results = publish(cap)
            assert results["agreements"]["held"] == 0
            assert results["assemble"]["held"] == 0


@pytest.mark.django_db
def test_dy796_case11_no_effect_ever_carries_a_custody_row(cap):
    """Case 11: whatever the case holds, the custody stream is empty while no stored document backs a completed instance."""
    nda, ua, entries = both_complete(cap)
    for effect in ("provision_invite", "provision_welcome_password", sources.RELEASE):
        extra = continuation(cap) if effect in sources.CONTINUATION else {}
        _, document = derive_ask(cap, ask(cap, effect, **extra), entries)
        assert document["streams"]["custody"] == []


@pytest.mark.django_db
def test_dy796_case12_a_stale_listing_refuses_every_request_and_pins_nothing(cap):
    """Case 12 (a refusal): the listing's own observation time is older than 180 seconds: `input_stale`."""
    cap.write_batch()
    cap.write_listing(now=int(time.time()) - agr.LISTING_MAX_AGE - 30)
    result = cap.run()
    assert (result["captured"], result["reasons"]) == (0, {"input_stale": 1})
    assert cap.pins() == []
    cap.write_listing(now=int(time.time()) - agr.LISTING_MAX_AGE + 30)
    assert cap.run()["captured"] == 1
    # A tighter bound in the producer's own configuration can only shorten it.
    cap.write_listing(now=int(time.time()) - 60)
    assert cap.run_with(listing_max_age_seconds=30)["reasons"] == {"input_stale": 1}
    with pytest.raises(ValueError):
        cap.run_with(listing_max_age_seconds=agr.LISTING_MAX_AGE + 1)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "overrides",
    [
        {"complete": False},
        {"complete": DROP},
        {"count": 7},
        {"envelopes": "none"},
        {"version": 1},
        {"kind": "sent_listing"},
        {"observed_at": "yesterday"},
        {"tenant": "not a digest"},
        {"extra": 1},
    ],
)
def test_dy796_case13_an_incomplete_or_malformed_listing_refuses_every_request(
    cap, overrides
):
    """Case 13 (a refusal): a listing that is not complete, whose count is not its entries or whose shape is not the
    contract is `input_malformed`, never read as empty."""
    cap.write_batch()
    cap.write_listing(**overrides)
    result = cap.run()
    assert (result["captured"], result["reasons"]) == (0, {"input_malformed": 1})
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy796_case13_an_entry_that_is_not_the_contract_refuses_the_whole_listing(cap):
    instance = instance_of(cap)
    for change in (
        {"status": "SENT"},
        {"envelope": "not a digest"},
        {"created_at": int(time.time()) + 3600},
        {"completed_at": "later"},
        {"recipients": [{"address": "x"}]},
        {"distribution": "FAX"},
    ):
        cap.write_batch()
        cap.write_listing([{**entry_of(instance), **change}])
        assert cap.run()["reasons"] == {"input_malformed": 1}, change
    cap.write_batch()
    cap.write_listing([{**entry_of(instance), "extra": 1}])
    assert cap.run()["reasons"] == {"input_malformed": 1}


@pytest.mark.django_db
def test_dy796_case14_a_bad_canary_or_another_tenant_refuses(cap):
    """Case 14 (a refusal): the canary proves the supplier normalizes addresses as this producer does, and the tenant
    proves the listing is of the enrolled account; another account's listing (a perfectly valid empty one) proves nothing."""
    cap.write_batch()
    cap.write_listing(canary=receipts.digest("another normalization"))
    assert cap.run()["reasons"] == {"input_malformed": 1}
    cap.write_listing(tenant=OTHER)
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []
    cap.write_listing()
    assert cap.run()["captured"] == 1


@pytest.mark.django_db
def test_dy796_case14_a_listing_that_is_missing_or_not_the_suppliers_refuses(cap):
    cap.write_batch()
    assert cap.run()["reasons"] == {"input_missing": 1}
    cap.write_listing()
    cap.estate.mark(
        cap.inputs / agr.LISTING_FILE, cap.uid
    )  # written by the producer itself: untrusted
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy796_a_lapsed_writer_fence_refuses_the_pass_and_the_pin_never_outlives_it(
    cap,
):
    """The single-writer interval the owner enrolled: lapsed, the pass is refused; running, no pin outlives it."""
    cap.write_batch()
    cap.write_listing()
    result = cap.run_with(single_writer_until=int(time.time()) - 1)
    assert (result["captured"], result["reasons"]) == (0, {"input_stale": 1})
    until = int(time.time()) + 30
    assert cap.run_with(single_writer_until=until)["captured"] == 1
    pin = cap.captured()[0]
    assert pin["expires_at"] <= until == pin["single_writer_until"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change",
    [
        {"provider_tenant_sha256": "x"},
        {"writer_fence_sha256": None},
        {"single_writer_until": "soon"},
        {"single_writer_until": 0},
        {"required_versions": {}},
        {"required_versions": {"nda": "x"}},
        {"required_versions": None},
    ],
)
def test_dy796_a_configuration_that_is_not_the_contract_aborts_the_pass_and_withdraws_every_pin(
    cap, change
):
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["captured"] == 1 and cap.pins()
    with pytest.raises((ValueError, TypeError, KeyError)):
        cap.run_with(**change)
    assert cap.pins() == []


@pytest.mark.django_db
@pytest.mark.parametrize("stage", ["withdrawn", "declined", "closed", "lapsed"])
def test_dy796_case15_a_withdrawn_or_ended_case_holds_even_for_an_effect_that_needs_nothing(
    cap, stage
):
    """Case 15 (a hold): a case whose stage has ended is `ended_stage` for every effect, with or without agreements."""
    Application.objects.filter(pk=cap.app.pk).update(stage=stage)
    streams = held(cap, sources.VERIFY)
    assert reasons(streams) == ["ended_stage"]
    streams = held(cap, sources.NDA, template=cap.required["nda"])
    assert reasons(streams) == ["ended_stage"]
    Application.objects.filter(pk=cap.app.pk).update(stage="agreements")
    clear(cap, sources.VERIFY)


@pytest.mark.django_db
def test_dy796_case16_repeated_passes_are_idempotent_and_a_concurrent_one_is_refused(
    cap,
):
    """Case 16: the same inputs give the same capture (the same digest, so the same pin) however often the pass runs, and a
    second producer cannot take the pins directory while one is running; its pins are the first's own."""
    import fcntl

    instance = instance_of(cap, issue="create_pending", envelope=False)
    asked = step(cap, instance, "create_agreement")
    first = derive_ask(cap, asked)
    second = derive_ask(cap, asked)
    assert (
        first[1] == second[1]
        and first[0]["capture_sha256"] == second[0]["capture_sha256"]
    )
    assert {
        k: v for k, v in first[0].items() if k not in ("observed_at", "expires_at")
    } == {k: v for k, v in second[0].items() if k not in ("observed_at", "expires_at")}
    assert len(cap.pins()) == 1
    kept = cap.pins()
    with receipts.open_directory(cap.config["pins"], uid=cap.uid) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(kit.Busy, match="another producer"):
            cap.run()
    assert cap.pins() == kept  # a run that cannot take the lock withdraws nothing


@pytest.mark.django_db
def test_dy796_case17_a_failed_pass_leaves_no_pin_and_the_next_good_pass_publishes(cap):
    """Case 17: a pass that fails (a stale listing) withdraws the earlier pin, so nothing positive outlives the evidence;
    the next pass on a fresh listing pins again and the publisher accepts it."""
    clear(cap, sources.VERIFY)
    assert len(cap.pins()) == 1
    cap.write_listing(now=int(time.time()) - 600)
    cap.write_batch()
    assert cap.run()["reasons"] == {"input_stale": 1}
    assert cap.pins() == []
    clear(cap, sources.VERIFY, [])
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0


@pytest.mark.django_db
def test_dy796_case18_an_application_row_that_says_signed_while_the_listing_says_pending_holds(
    cap,
):
    """Case 18 (a hold, no false positive): the application's own columns say signed and verified; the provider's listing
    says pending, unsigned. The row is a conflict, no signature is derived from it, and nothing clears."""
    nda = instance_of(
        cap, signing="signing_complete_verified", custody="stored_verified"
    )
    pending = entry_of(nda, "PENDING", (False, False))
    asked = ask(cap, sources.ADVANCE, **continuation(cap, "user_agreement"))
    assert asked["history"][0]["status"] == "completed"
    streams = held_ask(cap, asked, [pending])
    assert reasons(streams) == ["status_conflict"]
    assert streams["signatures"] == []
    assert [r["status"] for r in streams["envelopes"]] == ["PENDING"]
    # No status the application states is taken from it: with the envelope absent from the listing, it is historical.
    streams = held(cap, sources.VERIFY, [])
    assert "historical" in reasons(streams)


@pytest.mark.django_db
def test_dy796_case18_a_listing_that_says_completed_while_the_application_has_not_seen_it_holds(
    cap,
):
    """Case 18, the other way: the provider shows the envelope completed while the application's row is still
    `not_started`. The application has not verified it, so the disagreement is a conflict, not a completion."""
    nda = instance_of(cap)
    streams = held(cap, sources.VERIFY, [done(nda)])
    assert reasons(streams) == ["custody_unproven", "status_conflict"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fault", ["", "signed", "expired", "cancelled", "foreign", "replaced", "missing"]
)
def test_dy7117_an_unsigned_current_envelope_is_required_for_both_reminder_steps(
    cap, fault
):
    instance = instance_of(cap)
    options = {
        "expired": {"expired": True},
        "signed": {"signed": (True, False)},
        "cancelled": {"status": "CANCELLED"},
        "foreign": {"external": receipts.digest("foreign")},
    }
    if fault == "replaced":
        AgreementInstance.objects.filter(pk=instance.pk).update(
            replaced_at=_now(), replacement_reason="integrity_replaced"
        )
    entries = (
        [] if fault == "missing" else [entry_of(instance, **options.get(fault, {}))]
    )
    for effect in (sources.REMIND_SIGNING, "send_signing_link"):
        request = step(cap, instance, effect, series=1)
        if fault:
            assert held_ask(cap, request, entries)["exceptions"]
        else:
            streams = clear_ask(cap, request, entries)
            assert streams["envelopes"][0]["all_slots_unsigned"] is True


@pytest.mark.django_db
def test_dy796_case20_the_ndas_create_distribute_and_link_steps_clear_for_a_fresh_case(
    cap,
):
    """Case 20 (a clear): a case with no history creates, distributes and sends the link for its first NDA: the provider
    shows nothing, then a DRAFT envelope with every slot unsigned and no email distribution, then the same PENDING."""
    instance = instance_of(cap, issue="create_pending", envelope=False)
    streams = clear_ask(cap, step(cap, instance, "create_agreement"))
    assert streams["envelopes"] == [] and len(streams["instruments"]) == 1
    AgreementInstance.objects.filter(pk=instance.pk).update(
        issue_status="distribute_pending", envelope_id=f"env-{uuid.uuid4().hex}"
    )
    instance.refresh_from_db()
    streams = clear_ask(
        cap, step(cap, instance, "distribute_agreement"), [entry_of(instance, "DRAFT")]
    )
    assert [
        (r["status"], r["distribution"], r["all_slots_unsigned"])
        for r in streams["envelopes"]
    ] == [("DRAFT", "NONE", True)]
    AgreementInstance.objects.filter(pk=instance.pk).update(issue_status="issued")
    instance.refresh_from_db()
    streams = clear_ask(
        cap, step(cap, instance, "send_signing_link"), [entry_of(instance, "PENDING")]
    )
    assert [
        (r["status"], r["distribution"], r["all_slots_unsigned"])
        for r in streams["envelopes"]
    ] == [("PENDING", "NONE", True)]
    assert streams["exceptions"] == [] and streams["custody"] == []
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change, because",
    [
        ({"distribution": "EMAIL"}, []),
        ({"signed": (True, False), "app": "not_started"}, ["status_conflict"]),
        ({"signed": (True, False), "app": "partially_signed"}, ["status_conflict"]),
        ({"template": "other"}, ["wrong_template"]),
        ({"status": "PENDING"}, ["status_conflict"]),
    ],
    ids=[
        "service_distribution_off",
        "listing_alone_shows_a_signature",
        "application_and_listing_show_a_signature",
        "another_template",
        "a_state_past_the_step",
    ],
)
def test_dy796_case20_a_step_clears_only_for_the_envelope_the_provider_shows_as_the_step_expects(
    cap, change, because
):
    """Case 20, the other side: the same step is held when the provider's envelope is not what the step needs (service
    distribution off, a slot already signed, another template, a state past the step's own). Each variant is attributed:
    the capture names the reason, or, for the distribution, shows the distribution the step does not accept."""
    instance = instance_of(
        cap, issue="distribute_pending", signing=change.get("app", "not_started")
    )
    kwargs = {}
    if "distribution" in change:
        kwargs["distribution"] = change["distribution"]
    if "template" in change:
        kwargs["template"] = provider_template_digest(555)
    entry = entry_of(
        instance,
        change.get("status", "DRAFT"),
        change.get("signed", (False, False)),
        **kwargs,
    )
    streams = held_for(
        cap, step(cap, instance, "distribute_agreement"), [entry], because
    )
    row = streams["envelopes"][0]
    assert (row["status"], row["distribution"], row["all_slots_unsigned"]) == (
        change.get("status", "DRAFT"),
        change.get("distribution", "NONE"),
        "signed" not in change,
    )
    # The control: the same instance with the envelope the step expects clears.
    AgreementInstance.objects.filter(pk=instance.pk).update(
        signing_status="not_started"
    )
    clear_ask(
        cap, step(cap, instance, "distribute_agreement"), [entry_of(instance, "DRAFT")]
    )


@pytest.mark.django_db
def test_dy796_a_binding_that_differs_from_the_records_holds_the_step(cap):
    """The producer derives the participants, document, template and external digests from its own reads: a request whose
    binding names others is a mismatch in `qualify`, never a clear."""
    instance = instance_of(cap, issue="create_pending", envelope=False)
    own = {  # where the producer's own capture carries what the request's binding must equal
        "participants": "participants",
        "document": "provider_pdf_sha256",
        "external": "external",
        "template": "version",
    }
    for field in ("participants", "document", "external", "template", "tenant"):
        changed = receipts.digest(["changed", field])
        asked = step(cap, instance, "create_agreement", **{field: changed})
        streams = held_for(
            cap, asked
        )  # the capture is truthful: it is the request that differs
        if field == "tenant":
            assert cap.captured(asked["scope"])[1]["tenant"] == TENANT != changed
        else:
            assert streams["instruments"][0][own[field]] != changed
            assert asked["provider"][field] == changed
    clear_ask(cap, step(cap, instance, "create_agreement"))


@pytest.mark.django_db
def test_dy796_an_envelope_nothing_recorded_holds_the_step(cap):
    """An envelope the listing shows under the key of an instance with no envelope id: an envelope may exist that nothing
    here recorded (December 6), so `unknown_outcome`, never "nothing was sent"."""
    instance = instance_of(cap, issue="create_pending", envelope=False)
    ghost = entry_of(instance, envelope=receipts.digest("an envelope nothing recorded"))
    streams = held_ask(cap, step(cap, instance, "create_agreement"), [ghost])
    assert "unknown_outcome" in reasons(streams)


@pytest.mark.django_db
@pytest.mark.parametrize("outcome", ["unknown", "sending"])
def test_dy796_an_attempt_left_uncertain_holds_the_step(cap, outcome):
    instance = instance_of(cap, issue="create_pending", envelope=False)
    asked = step(cap, instance, "create_agreement")
    clear_ask(cap, asked, [])
    EnvelopeAttempt.objects.create(
        instance=instance,
        step="create",
        external_key=instance.external_key,
        outcome=outcome,
    )
    assert reasons(held_ask(cap, asked, [])) == ["unknown_outcome"]


@pytest.mark.django_db
@pytest.mark.parametrize("issue", ["create_uncertain", "distribute_uncertain"])
def test_dy796_an_issue_status_left_uncertain_holds_the_step(cap, issue):
    instance = instance_of(cap, issue="create_pending", envelope=False)
    asked = step(cap, instance, "create_agreement")
    AgreementInstance.objects.filter(pk=instance.pk).update(issue_status=issue)
    assert "unknown_outcome" in reasons(held_ask(cap, asked, []))


@pytest.mark.django_db
@pytest.mark.parametrize(
    "issue", ["held", "created", "failed_needs_staff", "cancelled", "superseded"]
)
def test_dy796_an_instance_in_a_state_no_step_rests_on_holds(cap, issue):
    instance = instance_of(cap, issue=issue, envelope=issue != "held")
    streams = held(cap, sources.VERIFY, [entry_of(instance)] if issue != "held" else [])
    assert reasons(streams)


@pytest.mark.django_db
def test_dy796_an_envelope_the_listing_does_not_hold_is_historical_never_absence(cap):
    """An instance names an envelope this account's listing does not hold: it may be another account's (the adopted
    first-generation envelopes) and is `historical`, never read as nothing having been sent."""
    instance = instance_of(cap)
    assert reasons(
        held(cap, sources.VERIFY, [other_entry("someone@example.test")])
    ) == ["historical"]
    assert instance.envelope_id


@pytest.mark.django_db
def test_dy796_the_target_of_a_step_must_be_the_cases_own_instance(cap):
    """A request that names no instance, a malformed one or another case's is refused (`not_derivable`), never read."""
    instance = instance_of(cap, issue="create_pending", envelope=False)
    for value in ("not-a-uuid", str(uuid.uuid4()), ""):
        asked = {**step(cap, instance, "create_agreement"), "input": value}
        cap.write_batch(asked)
        cap.write_listing()
        result = cap.run()
        assert result["reasons"] == {"not_derivable": 1}, value
        assert cap.pins() == []


def test_dy796_an_unknown_erased_or_unkeyed_subject_is_refused(committed):
    cap = committed
    for change, code in (
        ({"case": str(uuid.uuid4())}, "subject_unknown"),
        ({"case": "not-a-uuid"}, "subject_unknown"),
    ):
        cap.write_batch({**cap.request, **change})
        cap.write_listing()
        assert cap.run()["reasons"] == {code: 1}
    owner = cap.reset.connect("owner", autocommit=True)
    for key, code in (
        ("erased:abc", "subject_erased"),
        ("nobody", "subject_key_invalid"),
    ):
        owner.execute(
            "UPDATE applications_application SET email_key = %s WHERE id = %s",
            [key, cap.app.pk],
        )
        cap.write_batch()
        cap.write_listing()
        assert cap.run()["reasons"] == {code: 1}, key


@pytest.mark.django_db
def test_dy796_a_database_error_refuses_the_request_only(cap, monkeypatch):
    """A statement that really fails inside one request's derivation refuses that request (`not_derivable`) and rolls back
    to its own savepoint: the next request of the same batch, in the same transaction, still captures."""
    real = agr.AgreementsDeriver._instances
    calls = []

    def failing_first(app_id):
        calls.append(app_id)
        if len(calls) == 1:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")  # a real failing statement
        return real(app_id)

    monkeypatch.setattr(
        agr.AgreementsDeriver, "_instances", staticmethod(failing_first)
    )
    second = {**cap.request, "scope": receipts.digest("a second request's scope")}
    cap.write_batch(cap.request, second)
    cap.write_listing()
    result = cap.run()
    assert (result["captured"], result["reasons"]) == (1, {"not_derivable": 1})
    assert len(calls) == 2
    assert cap.pins() == [second["scope"] + ".json"]


@pytest.mark.django_db
def test_dy796_the_producer_changes_no_agreement_or_application_record(cap):
    """It reads: no instance, recipient, attempt or application row differs after a pass."""
    instance = instance_of(cap)

    def state():
        return (
            list(AgreementInstance.objects.order_by("pk").values()),
            list(AgreementRecipient.objects.order_by("pk").values()),
            list(Application.objects.order_by("pk").values()),
        )

    before = state()
    held(cap, sources.VERIFY, [entry_of(instance)])
    assert state() == before


@pytest.mark.parametrize("table", agr.HISTORY_TABLES)
def test_dy796_an_imported_first_generation_record_in_any_agreement_history_table_holds_the_first_nda(
    committed, table
):
    """Every table the importer keeps agreement history in (`agreement`, `legacy_agreement_import`, `ua_details_capture`,
    `signing_history`) is a record this producer cannot see the document of: a row for the case holds `issue_nda`
    (`historical`), where the same case with no such row clears (the control, first)."""
    cap = committed
    assert not any(clear(cap, sources.NDA, template=cap.required["nda"]).values())
    imported(cap, table)
    streams = held(cap, sources.NDA, template=cap.required["nda"])
    assert reasons(streams) == ["historical"]


@pytest.mark.parametrize(
    "scenario, because",
    [
        ("another_persons_listed_envelope", []),
        ("this_persons_listed_envelope", ["foreign_envelope", "historical"]),
        ("an_envelope_the_listing_does_not_hold", ["unplaceable"]),
        ("an_unattached_row_of_another_table", ["unplaceable"]),
    ],
)
def test_dy796_an_imported_record_of_no_case_is_placed_by_its_envelope_in_the_listing_or_holds(
    committed, scenario, because
):
    """An imported agreement record of no case keeps no personal column, so the producer can place it only by its envelope:
    the listing shows that envelope with another person's address (not this person's: the first NDA clears), or with this
    person's (this person's: held), or does not hold it at all (it cannot be placed: held, never assumed absent); a row of
    any other history table names no envelope and holds."""
    cap = committed
    envelope = "envelope-of-no-case"
    entries = [other_entry("unrelated@example.test")]
    if scenario == "another_persons_listed_envelope":
        entries[0]["envelope"] = receipts.digest(envelope)
    if scenario == "this_persons_listed_envelope":
        entries = [{**other_entry(cap.address), "envelope": receipts.digest(envelope)}]
    table = (
        "signing_history"
        if scenario == "an_unattached_row_of_another_table"
        else "ua_details_capture"
    )
    imported(cap, table, v1_id=envelope, attached=False)
    asked = ask(cap, sources.NDA, template=cap.required["nda"])
    if because:
        held_for(cap, asked, entries, because)
    else:
        assert not any(clear_ask(cap, asked, entries).values())


def test_dy7923_a_record_nobody_can_place_is_a_fault_also_next_to_one_that_is_this_persons(
    committed,
):
    """The person's own first-generation record is an expected hold and stays one for good. A record the listing cannot
    place holds everybody, so the publisher says that instead, for this person too."""
    cap = committed
    mine = {**other_entry(cap.address), "envelope": receipts.digest("envelope-mine")}
    imported(cap, "ua_details_capture", v1_id="envelope-mine", attached=False)
    asked = ask(cap, sources.NDA, template=cap.required["nda"])
    held_for(cap, asked, [mine], ["foreign_envelope", "historical"])
    results = publish(cap)
    assert results["agreements"]["reasons"] == {"held_by_exceptions": 1}
    assert results["agreements"]["faults"] == 0
    imported(cap, "ua_details_capture", v1_id="envelope-lost", attached=False)
    held_for(cap, asked, [mine], ["foreign_envelope", "historical", "unplaceable"])
    results = publish(cap)
    assert results["agreements"]["reasons"] == {"held_unplaceable_history": 1}
    assert results["agreements"]["faults"] == 1


def test_dy796_the_pass_output_counts_the_unplaceable_unattached_records_and_no_identifier(
    committed,
):
    """A standing hold-all is a counted reason in the pass's own output: the number of imported records of no case that the
    listing cannot place, as a code and an integer. A record the listing places (another person's envelope) is not counted,
    and the output names no envelope, address or case."""
    cap = committed
    cap.write_batch(ask(cap, sources.VERIFY))
    cap.write_listing()
    assert "counts" not in cap.run()  # nothing to report
    other = {
        **other_entry("someone@example.test"),
        "envelope": receipts.digest("env-placed"),
    }
    imported(cap, "ua_details_capture", v1_id="env-placed", attached=False)
    cap.write_listing([other])
    assert "counts" not in cap.run()  # placed as another person's
    imported(cap, "ua_details_capture", v1_id="env-missing", attached=False)
    imported(cap, "signing_history", v1_id="history-1", attached=False)
    cap.write_listing([other])
    result = cap.run()
    assert result["counts"] == {"unplaceable_unattached_records": 2}
    assert result["captured"] == 1  # the capture is made and held, not refused
    assert reasons(cap.captured()[1]["streams"]) == ["unplaceable"]
    dump = json.dumps(result)
    assert not any(
        v in dump for v in ("env-", "history-1", cap.address, cap.request["case"])
    )


def test_dy796_more_unattached_history_records_than_the_bound_refuse_the_request(
    committed, monkeypatch
):
    """The unattached rows are read up to a bound and never sampled: more than it refuses (`not_derivable`) and pins
    nothing."""
    cap = committed
    for n in range(3):
        imported(cap, "ua_details_capture", v1_id=f"envelope-{n}", attached=False)
    entries = [
        {
            **other_entry(f"o{n}@example.test"),
            "envelope": receipts.digest(f"envelope-{n}"),
        }
        for n in range(3)
    ]
    cap.write_batch(ask(cap, sources.NDA, template=cap.required["nda"]))
    cap.write_listing(entries)
    assert cap.run()["captured"] == 1
    monkeypatch.setattr(agr, "MAX_UNATTACHED", 2)
    assert cap.run()["reasons"] == {"not_derivable": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy796_more_instances_than_the_bound_refuse_the_request(cap, monkeypatch):
    """A case with more agreement instances than the bound is refused (`not_derivable`), never read in part."""
    for _ in range(3):
        instance_of(
            cap, issue="cancelled"
        )  # not live, so the one-live-per-type rule allows each
    monkeypatch.setattr(agr, "MAX_INSTANCES", 3)
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["captured"] == 1
    monkeypatch.setattr(agr, "MAX_INSTANCES", 2)
    result = cap.run()
    assert (result["captured"], result["reasons"]) == (0, {"not_derivable": 1})
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy796_a_pin_never_outlives_the_listing_it_rests_on(cap):
    """The pin's expiry is no later than the listing's own observation time plus the maximum age: a listing already 150
    seconds old gives a pin that lives about 30 more, not the kit's 180."""
    observed = int(time.time()) - 150
    cap.write_batch()
    cap.write_listing(
        now=observed + 10
    )  # the document's observed_at is ten seconds before the time given
    assert cap.run()["captured"] == 1
    pin, _ = cap.captured()
    assert pin["expires_at"] <= observed + agr.LISTING_MAX_AGE
    assert pin["expires_at"] > int(time.time())
    # A tighter bound in the producer's own configuration only shortens it further.
    assert cap.run_with(listing_max_age_seconds=170)["captured"] == 1
    assert cap.captured()[0]["expires_at"] <= observed + 170


def test_dy796_the_first_credentials_hold_on_a_wrong_template_version_of_either_kind(
    committed,
):
    """The first credentials rest on both instruments' approved template versions: an approved version the instance was
    not made from is `wrong_template`, named for that instrument and no other, and the same case with the approved
    versions does not carry it (the signing-only gate, so custody holds nothing)."""
    cap = committed
    nda, ua, entries = both_complete(cap)
    asked = ask(cap, "provision_invite")
    cap.write_batch(asked)
    cap.write_listing(entries)
    with gate_signing(cap, "nda", "user_agreement"):
        assert cap.run()["captured"] == 1
        assert reasons(cap.captured(asked["scope"])[1]["streams"]) == []
        wrong = {**cap.required, "user_agreement": receipts.digest("a superseded one")}
        assert cap.run_with(required_versions=wrong)["captured"] == 1
        streams = cap.captured(asked["scope"])[1]["streams"]
        assert [(r["reason"], r["instance"]) for r in streams["exceptions"]] == [
            ("wrong_template", str(ua.public_id))
        ]


def test_dy796_the_first_credentials_hold_on_a_user_agreement_issued_before_the_nda_completed(
    committed,
):
    """Qualify contract under a signing-only gate (NOT the production configuration): both instruments complete, but the
    provider shows the User Agreement created before the NDA completed. The first credentials rest on the NDA first, so
    that listing holds even with custody rows added; the same case in the right order is accepted."""
    cap = committed
    now = int(time.time())
    nda = instance_of(cap, signing="signing_complete_verified", custody="not_due")
    ua = instance_of(
        cap, "user_agreement", signing="signing_complete_verified", custody="not_due"
    )
    asked = ask(cap, "provision_invite")
    with gate_signing(cap, "nda", "user_agreement"):
        late = [
            done(nda, age=1000, completed=now - 900),
            done(ua, age=950, completed=now - 100),
        ]
        streams = held_ask_with_custody(cap, asked, late)
        assert reasons(streams) == []
        ordered = [
            done(nda, age=1000, completed=now - 900),
            done(ua, age=500, completed=now - 100),
        ]
        pin, document = derive_ask(cap, asked, ordered)
        qualify(cap, asked, with_custody(document), pin)


def held_ask_with_custody(cap, asked, entries):
    """The capture is truthful (no reason), and even with a custody row added by hand `qualify` refuses it."""
    pin, document = derive_ask(cap, asked, entries)
    with pytest.raises(ValueError):
        qualify(cap, asked, with_custody(document), pin)
    return document["streams"]


# --- the query identity -----------------------------------------------------------------------------------------------


def test_dy796_the_query_identity_is_stable_and_is_not_another_producers():
    from workflow import onboarding_correspondence_capture as corr
    from workflow import onboarding_identity_capture as identity

    assert agr.QUERY_SHA256 == receipts.digest(
        {
            "dataset": agr.DATASET,
            "reads": agr.READS,
            "rules": agr.RULES,
            "expected": {f"{k[0]}/{k[1]}": list(v) for k, v in agr.EXPECTED.items()},
            "reasons": list(agr.REASONS),
            "ended": sorted(agr.ENDED_STAGES),
            "history_tables": list(agr.HISTORY_TABLES),
        }
    )
    assert agr.QUERY_SHA256 == QUERY_SHA256_FROZEN
    assert sources.hex_digest(agr.QUERY_SHA256)
    assert agr.QUERY_SHA256 not in (corr.QUERY_SHA256, identity.QUERY_SHA256)
    assert agr.DATASET not in (corr.DATASET, identity.DATASET)
    assert (
        agr.READS == ALL_COLUMNS
    )  # what the projection reads is exactly what the role is granted (0016 and 0018)


def test_dy796_the_query_identity_follows_what_the_producer_reads_and_how_it_holds():
    def digest(reads=None, rules=None, reasons=None, tables=None):
        return receipts.digest(
            {
                "dataset": agr.DATASET,
                "reads": reads or agr.READS,
                "rules": rules or agr.RULES,
                "expected": {
                    f"{k[0]}/{k[1]}": list(v) for k, v in agr.EXPECTED.items()
                },
                "reasons": reasons or list(agr.REASONS),
                "ended": sorted(agr.ENDED_STAGES),
                "history_tables": tables or list(agr.HISTORY_TABLES),
            }
        )

    assert digest() == agr.QUERY_SHA256
    assert (
        digest(reads={**agr.READS, "workflow_pendingaction": ("id",)})
        != agr.QUERY_SHA256
    )
    assert digest(rules=agr.RULES + 1) != agr.QUERY_SHA256
    assert digest(reasons=list(agr.REASONS)[:-1]) != agr.QUERY_SHA256
    assert digest(tables=list(agr.HISTORY_TABLES)[:-1]) != agr.QUERY_SHA256


def test_dy796_every_reason_a_hold_names_is_the_closed_list_the_design_names():
    assert set(agr.REASONS) == {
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
    }
    # dy7.9.23: the two that say nothing about the person are the publisher's faults, by the same names.
    assert set(sources.FAULT_EXCEPTIONS) == {"custody_mismatch", "unplaceable"}
    assert set(agr.STATUSES) | {"UNKNOWN"} >= {"DRAFT", "PENDING", "COMPLETED"}


# --- the capture role's grants -------------------------------------------------------------------------------------


def test_dy796_the_capture_role_reads_exactly_its_projection_and_writes_nothing(
    privileged_reset,
):
    conn = privileged_reset.connect("capture_agreements", autocommit=True)
    for table, columns in agr.READS.items():
        conn.execute(f"SELECT {', '.join(columns)} FROM {table}").fetchall()
    assert conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
    with pytest.raises(errors.ReadOnlySqlTransaction):
        conn.execute("DELETE FROM agreements_agreementinstance WHERE false")


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT id FROM agreements_agreementrecipient",
        "SELECT replacement_reason FROM agreements_agreementinstance",
        "SELECT custody_status FROM agreements_agreementinstance",
        "SELECT created_at FROM agreements_agreementinstance",
        "SELECT updated_at FROM agreements_agreementinstance",
        "SELECT status FROM agreements_agreementtemplateversion",
        "SELECT approved_by FROM agreements_agreementtemplateversion",
        "SELECT instance_id FROM agreements_providerobservation",
        "SELECT recipients FROM agreements_providerobservation",
        "SELECT content_sha256 FROM agreements_providerobservation",
        "SELECT external_key FROM agreements_envelopeattempt",
        "SELECT * FROM agreements_envelopeattempt",
        "SELECT display_name FROM applications_application",
        "SELECT email FROM applications_application",
        "SELECT covers FROM applications_memberagreementonfile",
        "SELECT public_id FROM applications_memberagreementonfile",
        "SELECT data FROM firstgen_importedrecord",
        "SELECT state FROM correspondence_addresschange",
        "SELECT status FROM workflow_pendingaction",
        "SELECT count(*) FROM accounts_user",
        "SELECT count(*) FROM agreements_custodyrecord",
        "INSERT INTO agreements_envelopeattempt (instance_id) VALUES (1)",
        "UPDATE agreements_agreementinstance SET issue_status = 'issued'",
        "DELETE FROM agreements_agreementinstance",
        "SELECT id FROM agreements_agreementinstance FOR UPDATE",
        "SELECT nextval(pg_get_serial_sequence('agreements_agreementinstance', 'id'))",
    ],
)
def test_dy796_the_capture_role_is_refused_everything_outside_its_columns(
    privileged_reset, statement
):
    conn = privileged_reset.connect("capture_agreements", autocommit=True)
    # The login defaults to read-only transactions; lift that so the grants alone are shown.
    conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
    with pytest.raises((errors.InsufficientPrivilege, errors.UndefinedTable)):
        conn.execute(statement)


@pytest.mark.django_db
def test_dy796_the_capture_role_holds_select_on_exactly_the_migrations_columns():
    role = ROLES["capture_agreements"]
    others = ("source", "capture_identity", "capture_correspondence")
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
            "SELECT"
            + ", ".join(" pg_has_role(%s, %s, 'MEMBER')" for _ in others)
            + ", (SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s),"
            " (SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid WHERE r.rolname = %s)",
            [x for other in others for x in (role, ROLES[other])] + [role, role],
        )
        membership = cursor.fetchone()
    readable = {(table, column) for table, column, select, _ in rows if select}
    assert readable == {(t, c) for t, cols in ALL_COLUMNS.items() for c in cols}
    assert not any(write for *_, write in rows)
    assert whole_tables == 0 and sequences == 0
    assert attributes == (False, False, False, False, False, False, True)
    assert membership == (False, False, False, 0, 0)
    # Never a name, an address as typed on the application, a provider's own key, a message, a document's bytes, a
    # custody record or the applicant's own words: identifiers, states, digests' inputs and what identifies the case.
    for table, column in (
        ("applications_application", "display_name"),
        ("applications_application", "email"),
        ("applications_memberagreementonfile", "covers"),
        ("applications_memberagreementonfile", "public_id"),
        ("firstgen_importedrecord", "data"),
        ("agreements_agreementinstance", "custody_status"),
        ("agreements_agreementtemplateversion", "status"),
        ("agreements_envelopeattempt", "external_key"),
        ("agreements_providerobservation", "recipients"),
        ("workflow_pendingaction", "status"),
    ):
        assert (table, column) not in readable


def test_dy796_the_capture_role_cannot_act_as_another_login(privileged_reset):
    conn = privileged_reset.connect("capture_agreements", autocommit=True)
    others = ("source", "capture_identity", "capture_correspondence", "owner", "app")
    for other in others:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f'SET ROLE "{ROLES[other]}"')
    for other in others[:3]:
        login = privileged_reset.connect(other, autocommit=True)
        with pytest.raises(errors.InsufficientPrivilege):
            login.execute(f'SET ROLE "{ROLES["capture_agreements"]}"')
    assert len({ROLES[k] for k in (*others[:3], "capture_agreements")}) == 4


@pytest.mark.django_db
def test_dy796_the_columns_the_producer_reads_are_exactly_the_columns_the_migration_grants(
    cap,
):
    """Every query of a pass that exercises each table, traced: no column read that is not granted, none granted that is
    not read, and no read through an alias the trace could not see."""
    from django.db import connection as db_connection
    from django.test.utils import CaptureQueriesContext

    instance = instance_of(cap, issue="create_pending", envelope=False)
    EnvelopeAttempt.objects.create(
        instance=instance,
        step="create",
        external_key=instance.external_key,
        outcome="not_sent",
    )
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=2_000_000_000,
        verified_request_id=2_000_000_000,
        new_address_challenge_id=2_000_000_000,
        new_address="elsewhere@example.test",
        state="pending",
        expires_at=_now(),
    )
    cap.write_batch(step(cap, instance, "create_agreement"))
    cap.write_listing()
    with CaptureQueriesContext(db_connection) as queries:
        assert cap.run()["captured"] == 1
    referenced = set()
    statements = [q["sql"] for q in queries.captured_queries]
    assert statements, "the producer issued no query"
    for sql in statements:
        if re.match(r"\s*(RELEASE )?SAVEPOINT\b", sql, re.I):
            continue  # each request's own savepoint, no table
        assert sql.lstrip().upper().startswith("SELECT"), sql[:40]
        referenced |= set(re.findall(r'"([a-z0-9_]+)"\."([a-z0-9_]+)"', sql))
        bare = re.sub(r"'(?:[^']|'')*'", "''", sql)
        # A subquery or a self-join reads through an unquoted alias (T3.column, U0.column) the extraction cannot see.
        assert not re.search(r"\b[A-Z]\d+\b", bare), sql[:80]
        # (a whole alias such as U0 or T3, not a column's own name such as v1_id, which the ORM aliases to itself)
        assert not re.search(r'\bAS\s+"?[A-Za-z]\d+"?(?![\w])', bare), sql[:80]
    # This case holds no stored document, so the two custody tables are not read here (the custody proof's own test
    # traces them: tests/test_agreements_custody_proof.py).
    granted = {(t, c) for t, cols in GRANTED_COLUMNS.items() for c in cols}
    assert referenced == granted, referenced ^ granted
    assert {(t, c) for t, cols in agr.READS.items() for c in cols} >= referenced


def test_dy796_provisioning_reads_back_the_capture_role_like_the_other_read_only_roles(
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
    assert provision.DEFAULT_NAMES["capture_agreements"] == ROLES["capture_agreements"]
    assert (
        {
            "source",
            "capture_identity",
            "capture_correspondence",
            "capture_agreements",
            "capture_flask_history",
            "capture_membership",
            "capture_mailbox",
        }
        == set(provision.NOINHERIT)
        == set(provision.READ_ONLY)
    )
    user, password = superuser_login()
    names = list(ROLES.values())
    every = tuple(ROLES[k] for k in provision.READ_ONLY)
    with psycopg.connect(
        host=connection.settings_dict["HOST"],
        port=connection.settings_dict["PORT"],
        dbname=connection.settings_dict["NAME"],
        user=user,
        password=password,
        autocommit=True,
    ) as admin:
        assert provision.check(admin, names, ROLES["owner"], every, every) == []
        name = ROLES["capture_agreements"]
        admin.execute(f'ALTER ROLE "{name}" RESET default_transaction_read_only')
        try:
            assert provision.check(admin, names, ROLES["owner"], every, every) == [
                f"role {name} does not default to read-only transactions"
            ]
        finally:
            admin.execute(f'ALTER ROLE "{name}" SET default_transaction_read_only = on')


def test_dy796_migration_0016_grants_exactly_its_columns_and_reverses_cleanly(connect):
    owner = connect("owner", autocommit=True)

    def readable():
        return {
            tuple(row)
            for row in owner.execute(
                "SELECT c.relname, a.attname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
                " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p')"
                " AND has_column_privilege(%s, c.oid, a.attnum, 'SELECT')",
                [ROLES["capture_agreements"]],
            ).fetchall()
        }

    granted = {(t, c) for t, cols in ALL_COLUMNS.items() for c in cols}
    own = {(t, c) for t, cols in GRANTED_COLUMNS.items() for c in cols}
    assert MIGRATION.ROLE_KEY == "capture_agreements"
    assert readable() == granted
    try:
        manage_as_owner("migrate", "workflow", "0017", "--verbosity", "0")
        assert readable() == own  # 0018's reverse took exactly its own columns
        assert owner.execute(
            "SELECT 1 FROM django_migrations WHERE app = 'workflow'"
            " AND name = '0017_address_retention_source_grant'"
        ).fetchone()  # and nothing else was reverted to get there
        manage_as_owner("migrate", "workflow", "0015", "--verbosity", "0")
        assert readable() == set()
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert readable() == granted


@pytest.mark.django_db
def test_dy796_migration_0016_refuses_when_the_capture_role_is_missing(settings):
    settings.CATALYST_DB_ROLES = {
        **ROLES,
        "capture_agreements": "catalyst_no_such_capture_role",
    }

    class Editor:  # the role check reads only the connection, before any grant is issued
        connection = connection

    with pytest.raises(RuntimeError, match="does not exist"):
        MIGRATION.forward(None, Editor)


# --- process role, login and secrets -------------------------------------------------------------------------------


def test_dy796_the_producer_is_bound_to_its_own_login_and_process_role(
    privileged_reset, settings, tmp_path
):
    missing = str(tmp_path / "never-read.json")
    for other in (
        "source",
        "app",
        "fetcher",
        "capture_identity",
        "capture_correspondence",
    ):
        with (
            as_source(settings, role_key=other, process_role="capture_agreements"),
            pytest.raises(CommandError, match="not the agreements capture role"),
        ):
            call_command(
                "catalyst_onboarding_capture", "agreements", "--config", missing
            )
    # Another producer's login is refused for this dataset, and this login for the others'.
    for dataset in ("identity", "correspondence"):
        with (
            as_source(
                settings,
                role_key="capture_agreements",
                process_role=f"capture_{dataset}",
            ),
            pytest.raises(CommandError, match=f"not the {dataset} capture role"),
        ):
            call_command("catalyst_onboarding_capture", dataset, "--config", missing)
    for role in ("", "capture_identity", "source", "worker"):
        with (
            as_source(settings, role_key="capture_agreements", process_role=role),
            pytest.raises(
                CommandError,
                match="only as CATALYST_PROCESS_ROLE=capture_agreements",
            ),
        ):
            call_command(
                "catalyst_onboarding_capture", "agreements", "--config", missing
            )
    with (
        as_source(
            settings,
            role_key="capture_agreements",
            process_role="capture_agreements",
        ),
        pytest.raises(
            CommandError,
            match="worker may not run as CATALYST_PROCESS_ROLE=capture_agreements",
        ),
    ):
        call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    for kind in (
        "web",
        "worker",
        "reconcile",
        "capture_identity",
        "supply_agreements",
        "supply_custody",
    ):
        problems = guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_agreements"), kind
        )
        assert (
            f"the {kind} process may not run as CATALYST_PROCESS_ROLE=capture_agreements"
            in problems
        ), kind
    assert (
        guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_agreements"), "management"
        )
        == []
    )
    assert guards.process_role_problems(
        SimpleNamespace(CATALYST_PROCESS_ROLE="worker"), "capture_agreements"
    ) == [
        "the agreements capture producer runs only as CATALYST_PROCESS_ROLE=capture_agreements"
    ]
    assert "capture_agreements" in runtime.ENFORCED_KINDS
    assert "capture_agreements" in runtime.CAPTURE_KINDS
    assert set(guards.CAPTURE_ROLES) == set(runtime.CAPTURE_KINDS)


def test_dy796_the_capture_producer_holds_no_secret_it_does_not_need(settings):
    settings.CATALYST_PROCESS_ROLE = "capture_agreements"
    for name, empty in NOT_HELD.items():
        setattr(settings, name, empty)
    assert guards.source_secret_problems(settings) == []
    for name, empty in NOT_HELD.items():
        setattr(
            settings, name, ["synthetic-held"] if name in LISTS else "synthetic-held"
        )
        assert guards.source_secret_problems(settings) == [
            f"{name} may not be given to the agreements capture producer (dy7.9.3)"
        ]
        setattr(settings, name, empty)
    assert "capture_agreements" in guards.TWENTY_TOKEN_DENIED_ROLES
    assert "capture_agreements" in guards.CUSTODY_KEY_DENIED_ROLES
    settings.CATALYST_CUSTODY_WRAPPING_KEY = "ab" * 32
    assert any(
        "may not be given to the capture_agreements process" in p
        for p in guards.custody_key_problems(settings, "management")
    )


def test_dy796_the_role_is_declared_wherever_the_other_capture_roles_are():
    sites = [
        "config/settings.py",
        "config/runtime.py",
        "config/release_readback.py",
        "scripts/provision_db_roles.py",
        "scripts/rollout_rehearsal.py",
        "scripts/render_staging_compose.py",
        "scripts/alert_drill.sh",
        "scripts/restore_drill.sh",
        "scripts/deploy_drill.sh",
        "scripts/staging_check.sh",
        "deploy/production/check-rollout",
        "deploy/production/compose.yaml",
        "deploy/staging/compose.yaml",
        "compose.yaml",
        ".github/workflows/ci.yml",
        ".github/workflows/targeted.yml",
    ]
    for site in sites:
        text = (ROOT / site).read_text().lower()
        assert "capture_correspondence" in text or "capture-correspondence" in text, (
            site
        )
        assert "capture_agreements" in text or "capture-agreements" in text, site
    rehearsal = (ROOT / "scripts" / "rollout_rehearsal.py").read_text()
    assert "database_capture_agreements_role_missing_before_the_fence" in rehearsal
    assert "capture_agreements_role_has_no_grants" in rehearsal
    check = (UNITS / "check-rollout").read_text()
    assert (
        '"capture_agreements": "capture_role_grants_differ", "capture_flask_history": "capture_role_grants_differ", "capture_membership": "capture_role_grants_differ", "capture_mailbox": "capture_role_grants_differ"'
        in check
    )


# --- the real command, as the real login -----------------------------------------------------------------------


def _command_conf(cap, tmp_path):
    conf_dir = cap.estate.private(tmp_path / "capture-config", cap.estate.owner)
    conf = {k: str(v) if hasattr(v, "is_dir") else v for k, v in cap.config.items()}
    cap.estate.put(
        conf_dir, "agreements-capture.json", cap.estate.encode(conf), cap.estate.owner
    )
    return str(conf_dir / "agreements-capture.json")


def _call(cap, settings, conf, out):
    cap.estate.reader[0] = cap.uid
    try:
        with as_source(
            settings,
            role_key="capture_agreements",
            process_role="capture_agreements",
        ):
            call_command(
                "catalyst_onboarding_capture",
                "agreements",
                "--config",
                conf,
                stdout=out,
            )
            assert runtime.process_kind() == "capture_agreements"
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_user")
                assert cursor.fetchone()[0] == ROLES["capture_agreements"]
    finally:
        cap.estate.reader[0] = cap.estate.owner


def test_dy796_the_command_captures_for_the_batch_as_its_own_read_only_login(
    committed, settings, tmp_path
):
    """Every column the projection reads is granted: a denied read would make the request not derivable."""
    cap = committed
    assert "agreements" in command.DERIVERS
    instance = instance_of(cap, issue="create_pending", envelope=False)
    request = step(cap, instance, "create_agreement")
    cap.write_batch(request)
    cap.write_listing()
    out = StringIO()
    _call(cap, settings, _command_conf(cap, tmp_path), out)
    result = json.loads(out.getvalue())
    assert (result["captured"], result["refused"], result["reasons"]) == (1, 0, {})
    assert result["query_sha256"] == agr.QUERY_SHA256
    for clear_text in (cap.address, instance.external_key, "Synthetic Signer", "@"):
        assert clear_text not in out.getvalue()
    _, document = cap.captured()
    sources.qualify(
        "agreements",
        request,
        document,
        required_versions=cap.required,
        provider_tenant=TENANT,
    )


def test_dy796_the_command_exits_non_zero_and_prints_codes_when_the_listing_is_missing(
    committed, settings, tmp_path
):
    cap = committed
    cap.write_batch()
    out = StringIO()
    with pytest.raises(CommandError, match="refused"):
        _call(cap, settings, _command_conf(cap, tmp_path), out)
    assert json.loads(out.getvalue())["reasons"] == {"input_missing": 1}
    assert cap.pins() == []


# --- the deployed units ----------------------------------------------------------------------------------------


def _unit_lines(path):
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


DROP_IN = (
    UNITS / "catalyst-onboarding-capture@agreements.service.d" / "capture-role.conf"
)


def test_dy796_the_host_unit_runs_the_producer_as_the_custodian_with_its_own_login():
    lines = _unit_lines(DROP_IN)
    assert lines[0] == "[Service]"
    assert "User=catalyst-cust-agreements" in lines
    assert "Group=catalyst-capture-agreements" in lines
    assert "Environment=CATALYST_PROCESS_ROLE=capture_agreements" in lines
    assert f"Environment=CATALYST_DB_USER={ROLES['capture_agreements']}" in lines
    credentials = sorted(
        line.split("=", 1)[1].split(":", 1)[0]
        for line in lines
        if line.startswith("LoadCredential=")
    )
    assert credentials == ["db_password", "secret_key"]
    assert (
        "LoadCredential=db_password:/etc/catalyst/onboarding-source/secrets/capture_agreements_password"
        in lines
    )
    # Never another login's password, and never a literal secret.
    assert not any(
        "source_password" in line
        or "capture_identity" in line
        or "capture_correspondence" in line
        for line in lines
    )
    for line in lines[1:]:
        assert not re.search(
            r"(?i)(password|secret|token|key)=[^\s%]*[A-Za-z0-9+/]{20,}", line
        )
    write = {
        path
        for line in lines
        if line.startswith("ReadWritePaths=")
        for path in line.split("=", 1)[1].split()
    }
    assert write == {
        "/srv/catalyst/onboarding-capture/agreements/pins",
        "/srv/catalyst/onboarding-capture/agreements/captures",
    }
    readonly = {
        path
        for line in lines
        if line.startswith("BindReadOnlyPaths=")
        for path in line.split("=", 1)[1].split()
    }
    assert readonly == {
        "/srv/catalyst/onboarding-capture/agreements/inputs",
        "/srv/catalyst/onboarding-capture/agreements/custody_inputs",
        "/var/lib/catalyst/onboarding-history/batch",
    }
    assert not any(
        line.startswith(("WantedBy", "ExecStart", "Restart")) for line in lines
    )


def test_dy796_the_producers_share_a_template_and_nothing_else():
    mine = _unit_lines(DROP_IN)
    for other_name in ("identity", "correspondence"):
        other = _unit_lines(
            UNITS
            / f"catalyst-onboarding-capture@{other_name}.service.d"
            / "capture-role.conf"
        )
        own = {line for line in mine if "agreements" in line}
        theirs = {line for line in other if other_name in line}
        assert own and theirs and not own & theirs
        assert not any("agreements" in line for line in other)
        assert not any(other_name in line for line in mine)
    launcher = (UNITS / "onboarding-capture-role").read_text()
    assert "catalyst_onboarding_capture agreements" in launcher
    assert "agreements-capture.json" in launcher
    assert os.access(UNITS / "onboarding-capture-role", os.X_OK)
    publisher = _unit_lines(
        UNITS / "catalyst-onboarding-source@agreements.service.d" / "source-role.conf"
    )
    assert "User=catalyst-source-agreements" in publisher
    assert "User=catalyst-cust-agreements" not in publisher
    assert any("catalyst-capture-agreements" in line for line in publisher)


def test_dy796_the_cycle_starts_the_producer_with_the_others_after_the_supplier_and_before_the_publishers():
    script = (UNITS / "onboarding-source-cycle").read_text()
    supply = script.index("catalyst-onboarding-supply@agreements.service &")
    discover = script.index("catalyst-onboarding-source@discover.service")
    produce = script.index("for producer in identity correspondence agreements")
    waited = script.index('wait "${pair#*:}" ||')
    publishers = script.index("for role in")
    assert supply < discover < produce < waited < publishers
    assert 'wait "$agreements_supplier" ||' in script
    assert script.index('wait "$agreements_supplier"') < produce
    assert "the agreements supplier failed" in script


def test_dy796_the_unit_files_of_the_supplier_are_the_hosts_not_a_second_scheduler():
    supplier = _unit_lines(
        UNITS / "catalyst-onboarding-supply@agreements.service.d" / "supply-role.conf"
    )
    assert "User=catalyst-supply-agreements" in supplier
    assert "Group=catalyst-capture-agreements" in supplier
    assert (
        "LoadCredential=provider_token:/etc/catalyst/onboarding-source/secrets/supply_agreements_password"
        in supplier
    )
    assert not any("db_password" in line or "DB_USER" in line for line in supplier)
    launcher = (UNITS / "onboarding-supply-role").read_text()
    assert "workflow.onboarding_agreements_supplier" in launcher
    assert "--require-environment production" in launcher
    assert os.access(UNITS / "onboarding-supply-role", os.X_OK)
    assert not list(UNITS.glob("catalyst-onboarding-supply*.timer"))


def test_dy796_the_readme_states_the_units_the_supplier_contract_and_the_owners_prerequisites():
    readme = " ".join((UNITS / "README.md").read_text().split())
    for phrase in (
        "catalyst-onboarding-capture@agreements.service",
        "catalyst-onboarding-supply@agreements.service",
        "catalyst_capture_agreements",
        "capture_agreements_password",
        "supply_agreements_password",
        "envelope_listing.json",
        "workflow migration 0016",
        "provider_tenant_sha256",
        "writer_fence_sha256",
        "single_writer_until",
        "required_versions",
        "agreements-projection-1",
        "catalyst-cust-agreements",
        "catalyst-supply-agreements",
    ):
        assert phrase in readme, phrase
