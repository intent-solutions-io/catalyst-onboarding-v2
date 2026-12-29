"""dy7.9.20: independent proof that a completed agreement's stored document exists, for the agreements history capture.

The application records `custody_status = stored_verified` itself, so the producer
(`workflow.onboarding_agreements_capture`) takes nothing from it. A completed instrument of a gated type gets a custody row
only when its stored documents (the application's insert-only rows) match the items the provider lists on the completed
envelope, each has a custody record, and the sealed file each record names is in the custody supplier's listing
(`workflow.onboarding_custody_supplier`, which measures the files and holds no key) with the record's digest and size.

These tests drive the REAL chain: real sealing (`agreements.storage.write` under the real keystore), the real custody
supplier measuring the real sealed files, the real producer, the real `onboarding_sources.qualify`, the real publisher
and the real assembler, with the production configuration of the agreement types (the seeded gate is `signing_and_custody`
for both `nda` and `user_agreement`; no test here sets it to signing alone, and a signing-only run is never evidence for
this bead). Each of the owner's eighteen acceptance cases of Milestone 2 Part A names its tests below. Synthetic subjects
and bytes only.

Where another source also constrains an effect, the test says which one and proves the agreements source's own part by its
own publisher's receipt (`results["agreements"]["held"] == 0`), not by the assembled result alone.
"""

import fcntl
import json
import os
import re
import time
import uuid
from io import StringIO
from types import SimpleNamespace

import pytest
from django.db import IntegrityError, connection, transaction
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from psycopg import errors

from agreements import storage
from agreements.models import (
    AgreementInstance,
    AgreementType,
    CustodyEnvelope,
    ProviderObservation,
    StoredDocument,
)
from applications.models import Application
from tests.documenso_fake import TOKEN, FakeDocumenso
from tests.support import ROOT
from tests.test_agreement_custody import custody_keys
from tests.test_agreements_capture import (  # noqa: F401  (fixtures and helpers)
    CUSTODY_COLUMNS,
    DROP,
    TENANT,
    UNITS,
    _call,
    _command_conf,
    _now,
    ask,
    cap,
    clear_ask,
    committed,
    continuation,
    derive_ask,
    done,
    entry_of,
    held_ask,
    hand_history,
    held_for,
    instance_of,
    other_entry,
    publish,
    qualify,
    reasons,
    step,
)
from tests.test_onboarding_sources import publisher_estate  # noqa: F401
from tests.test_source_role import ROLES
from tests.tls_certs import generate
from workflow import onboarding_agreements_capture as agr
from workflow import onboarding_agreements_supplier as envelopes
from workflow import onboarding_capture as kit
from workflow import onboarding_custody_supplier as supplier
from workflow import onboarding_digests as digests
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources

PDF = b"%PDF-1.7 synthetic signed agreement bytes "
ITEM = "envelope_item_nda_1"
ITEM_TWO = "envelope_item_nda_2"
STAGES = ("withdrawn", "declined", "closed", "lapsed")


# --- the estate: real sealed files, real stored-document rows, the real custody supplier -------------------------------


@pytest.fixture
def vault(settings, tmp_path):
    """The custody storage directory and the real keystore, as the application seals into them."""
    settings.CATALYST_AGREEMENT_STORAGE_DIR = str(tmp_path / "custody")
    custody_keys(settings, tmp_path)
    (tmp_path / "custody").mkdir(mode=0o700, exist_ok=True)
    os.chmod(tmp_path / "custody", 0o700)
    return tmp_path / "custody"


def observation(cap, instance):
    found = ProviderObservation.objects.filter(instance=instance).first()
    return found or ProviderObservation.objects.create(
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


def seal(
    cap,
    instance,
    items=(ITEM,),
    *,
    envelope=None,
    application_id=None,
    record=None,
    sealed_record=True,
):
    """What custody does for each item of a completed envelope: seal the bytes through the real storage path (a new data key,
    AES-256-GCM, a file named by a new system key) and record the stored document and, unless `sealed_record` is False, its
    custody record. `record` may change the custody record's fields (a deliberately wrong digest or size). Returns the
    stored documents and the sealed descriptions."""
    documents, sealed = [], []
    for item in items:
        key, plain, envelope_record = storage.write(PDF + item.encode())
        document = StoredDocument.objects.create(
            instance=instance,
            application_id=application_id or cap.app.pk,
            envelope_id=envelope if envelope is not None else instance.envelope_id,
            item_id=item,
            storage_key=key,
            sha256=plain,
            size=len(PDF + item.encode()),
            observation=observation(cap, instance),
        )
        fields = envelope_record.fields()
        if sealed_record:
            CustodyEnvelope.objects.create(
                document=document, **(record(fields) if record else fields)
            )
        documents.append(document)
        sealed.append(envelope_record)
    return documents, sealed


def item_digests(*items):
    return sorted(digests.item_digest(i) for i in items)


def measure(cap, vault):
    """One pass of the real custody supplier over the real vault, as its own identity, into its own directory."""
    conf = {
        "environment": "test",
        "storage": str(vault),
        "inputs": str(cap.custody_inputs),
    }
    cap.estate.reader[0] = cap.custodian
    try:
        return supplier.supply(conf)
    finally:
        cap.estate.reader[0] = cap.estate.owner


def listed(cap):
    return json.loads((cap.custody_inputs / agr.CUSTODY_FILE).read_text())


def rewrite(cap, change):
    """The custody listing as the supplier wrote it, changed by `change` and put back as the supplier's own file."""
    doc = listed(cap)
    change(doc)
    doc = {k: v for k, v in doc.items() if v is not DROP}
    cap.estate.put(
        cap.custody_inputs, agr.CUSTODY_FILE, cap.estate.encode(doc), cap.custodian
    )


def proven_nda(cap, vault, items=(ITEM,), **kwargs):
    """A completed NDA under the production gate with its documents sealed, recorded and measured: the entry the provider
    lists for it carries the digests of exactly those items."""
    nda = instance_of(
        cap, signing="signing_complete_verified", custody="stored_verified"
    )
    seal(cap, nda, items, **kwargs)
    measure(cap, vault)
    return nda, done(nda, items=item_digests(*items))


def both(cap, vault):
    """Both agreements completed, each with sealed documents, the NDA first (the credentials' own order)."""
    now = int(time.time())
    nda = instance_of(
        cap, signing="signing_complete_verified", custody="stored_verified"
    )
    ua = instance_of(
        cap,
        "user_agreement",
        signing="signing_complete_verified",
        custody="stored_verified",
    )
    seal(cap, nda, (ITEM,))
    seal(cap, ua, ("envelope_item_ua_1",))
    measure(cap, vault)
    return (
        nda,
        ua,
        [
            done(nda, age=1000, completed=now - 900, items=item_digests(ITEM)),
            done(
                ua,
                age=500,
                completed=now - 100,
                items=item_digests("envelope_item_ua_1"),
            ),
        ],
    )


def advance(cap):
    return ask(cap, sources.ADVANCE, **continuation(cap, "user_agreement"))


def proven(streams, *kinds):
    """The custody rows the capture carries for exactly `kinds`, each the instrument's own row with the one proven state:
    what `qualify` compares with the request's own claim."""
    rows = [r for r in streams["instruments"] if r["kind"] in kinds]
    expected = [{**r, "state": "document_verified"} for r in rows]
    assert len(expected) == len(kinds)
    assert sorted(streams["custody"], key=json.dumps) == sorted(
        expected, key=json.dumps
    )
    return streams["custody"]


def held_by(cap, asked, entries, because):
    """A hold with its cause named, and no custody row in it."""
    streams = held_for(cap, asked, entries, because=because)
    assert streams["custody"] == []
    return streams


# --- the production configuration -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_case18_the_agreement_types_are_gated_for_signing_and_custody_as_in_production():
    """Case 18: every positive test below runs under the seeded gate, the production setting for both kinds: a signing-only
    run is never evidence, and no test in this module changes it."""
    gates = dict(AgreementType.objects.values_list("key", "gate"))
    assert gates["nda"] == gates["user_agreement"] == "signing_and_custody"


def test_dy7920_case18_this_module_never_changes_the_gate_and_the_agreements_types_hold_nothing_signing_only():
    text = (ROOT / "tests" / "test_agreements_custody_proof.py").read_text()
    code = re.sub(r'""".*?"""', "", text, flags=re.S)
    for banned in (
        "gate_" + "signing",
        "SET " + "gate",
        "skip" + "if",
        "pytest." + "skip",
    ):
        assert banned not in code, banned


# --- case 1, 2, 3: the legitimate progressions -----------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_case01_a_signed_nda_with_proven_custody_clears_the_advance_to_the_user_agreement_through_the_assembler(
    cap, vault
):
    """Case 1: the NDA is complete in the listing and its sealed document is proven; the advance to the User Agreement
    clears in `qualify`, the agreements publisher and the assembler. The other six sources' rows are the fixture's
    (`_streams`); the agreements source's part is its own receipt (`results["agreements"]["held"] == 0`)."""
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    assert (
        asked["history"][0]["custody"] == "document_verified"
    )  # the application's claim
    streams = clear_ask(cap, asked, [entry])
    proven(streams, "nda")
    assert streams["exceptions"] == []
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0
    assert receipts.verified(
        guard.read_receipt(asked["scope"]),
        asked["scope"],
        sources.ADVANCE,
        time.time(),
    )


@pytest.mark.django_db
def test_dy7920_case01_every_provider_step_of_the_user_agreement_clears_after_a_signed_nda_with_proven_custody(
    cap, vault
):
    """Case 1: the NDA's custody row is carried in each of the User Agreement's own steps (create, distribute, send the
    link). For the link the correspondence source also constrains (the frozen link); the agreements source's own capture is
    what is proven here, and its custody row is the NDA's."""
    nda, nda_entry = proven_nda(cap, vault)
    ua = instance_of(cap, "user_agreement", issue="create_pending", envelope=False)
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
        assert asked["provider"]["history"][0]["custody"] == "document_verified"
        entries = [nda_entry] + ([] if status is None else [entry_of(ua, status)])
        streams = clear_ask(cap, asked, entries)
        proven(streams, "nda")
        assert streams["exceptions"] == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "effect", [sources.RELEASE, sources.CREATE, sources.ACTIVATE, sources.WELCOME]
)
def test_dy7920_case02_a_completed_user_agreement_with_proven_custody_clears_each_provisioning_continuation(
    cap, vault, effect
):
    """Case 2: both agreements are complete and proven: the release, the mailbox creation, the activation and the welcome
    each clear in the agreements source. (Mailbox and correspondence are the other sources that constrain these; their
    rows are the fixture's. The agreements publisher's own receipt is proven below for the release.)"""
    nda, ua, entries = both(cap, vault)
    asked = ask(cap, effect, **continuation(cap))
    assert [i["custody"] for i in asked["history"]] == ["document_verified"] * 2
    streams = clear_ask(cap, asked, entries)
    proven(streams, "nda", "user_agreement")
    assert streams["exceptions"] == []


@pytest.mark.django_db
def test_dy7920_case02_the_release_after_both_agreements_is_published_by_the_agreements_source_and_assembled(
    cap, vault
):
    nda, ua, entries = both(cap, vault)
    asked = ask(cap, sources.RELEASE, **continuation(cap))
    clear_ask(cap, asked, entries)
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0


@pytest.mark.django_db
@pytest.mark.parametrize("effect", sorted(sources.CREDENTIALS))
def test_dy7920_case03_a_valid_completed_journey_satisfies_the_history_for_the_first_credentials(
    cap, vault, effect
):
    """Case 3: both instruments completed in order, every required signature, and a proven custody row for each (with its
    issue and completion times): the first credential's agreement history clears, in `qualify` and the agreements
    publisher. The mailbox source is the other that constrains a credential; its rows are the fixture's."""
    nda, ua, entries = both(cap, vault)
    asked = ask(
        cap,
        effect,
        provisioning=str(uuid.uuid4()),
        mailbox=receipts.digest("synthetic mailbox"),
    )
    streams = clear_ask(cap, asked, entries)
    assert len(streams["custody"]) == 2
    assert all(
        row["state"] == "document_verified"
        and 0 < row["issued_at"] <= row["completed_at"]
        for row in streams["custody"]
    )
    assert streams["exceptions"] == []
    results = publish(cap)
    assert results["agreements"]["held"] == 0 and results["assemble"]["held"] == 0


# --- case 4, 5, 6, 7, 8: no proof, incomplete proof, wrong proof ------------------------------------------------------


def unproven_nda(cap):
    return instance_of(
        cap, signing="signing_complete_verified", custody="stored_verified"
    )


@pytest.mark.django_db
def test_dy7920_case04_an_application_claiming_stored_verified_without_independent_evidence_cannot_progress(
    cap, vault
):
    """Case 4: the application's own column says stored and verified, and the request carries that claim, but nothing is
    stored, sealed or measured: `custody_unproven`, no custody row, and the publisher holds. The custody supplier being
    absent does not change it (no listing is needed to say nothing is proven)."""
    nda = unproven_nda(cap)
    asked = advance(cap)
    assert nda.custody_status == "stored_verified"
    assert asked["history"][0]["custody"] == "document_verified"
    streams = held_by(
        cap, asked, [done(nda, items=item_digests(ITEM))], ["custody_unproven"]
    )
    assert [r["instance"] for r in streams["exceptions"]] == [str(nda.public_id)]
    assert not (cap.custody_inputs / agr.CUSTODY_FILE).exists()
    results = publish(cap)
    assert results["agreements"]["held"] == 1 and results["assemble"]["held"] == 1


def fault_no_custody_record(cap, vault):
    nda = unproven_nda(cap)
    seal(cap, nda, sealed_record=False)
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_a_missing_item(cap, vault):
    """The provider lists two items; only one was stored."""
    nda = unproven_nda(cap)
    seal(cap, nda, (ITEM,))
    measure(cap, vault)
    return nda, item_digests(ITEM, ITEM_TWO)


def fault_an_extra_item(cap, vault):
    """Two documents are stored; the provider lists one item."""
    nda = unproven_nda(cap)
    seal(cap, nda, (ITEM, ITEM_TWO))
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_an_item_that_is_another(cap, vault):
    nda = unproven_nda(cap)
    seal(cap, nda, (ITEM,))
    measure(cap, vault)
    return nda, item_digests("envelope_item_of_another_envelope")


def fault_items_unknown(cap, vault):
    nda = unproven_nda(cap)
    seal(cap, nda)
    measure(cap, vault)
    return nda, None


def fault_wrong_envelope(cap, vault):
    nda = unproven_nda(cap)
    seal(cap, nda, envelope="env-of-another-envelope")
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_wrong_application(cap, vault):
    nda = unproven_nda(cap)
    seal(cap, nda, application_id=cap.app.pk + 100000)
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_wrong_instance(cap, vault):
    """The documents were recorded against another instance of the case: this one has none."""
    nda = unproven_nda(cap)
    other = instance_of(cap, "user_agreement", issue="create_pending", envelope=False)
    seal(cap, other, (ITEM,))
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_digest_recorded_wrong(cap, vault):
    nda = unproven_nda(cap)
    seal(
        cap,
        nda,
        record=lambda f: {**f, "cipher_sha256": receipts.digest("another file")},
    )
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_size_recorded_wrong(cap, vault):
    nda = unproven_nda(cap)
    seal(cap, nda, record=lambda f: {**f, "cipher_size": f["cipher_size"] + 1})
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_file_replaced(cap, vault):
    nda = unproven_nda(cap)
    (document,), _ = seal(cap, nda)
    (vault / document.storage_key).write_bytes(b"not what was sealed, same name")
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_file_truncated(cap, vault):
    nda = unproven_nda(cap)
    (document,), (sealed,) = seal(cap, nda)
    (vault / document.storage_key).write_bytes(
        (vault / document.storage_key).read_bytes()[:-1]
    )
    measure(cap, vault)
    return nda, item_digests(ITEM)


def fault_file_missing(cap, vault):
    nda = unproven_nda(cap)
    (document,), _ = seal(cap, nda)
    os.unlink(vault / document.storage_key)
    measure(cap, vault)
    return nda, item_digests(ITEM)


FAULTS = {
    "a stored document with no custody record": fault_no_custody_record,
    "an item the provider lists that was not stored": fault_a_missing_item,
    "a stored document the provider does not list": fault_an_extra_item,
    "a stored item that is another envelope's": fault_an_item_that_is_another,
    "items the supplier could not give whole": fault_items_unknown,
    "documents recorded for another envelope": fault_wrong_envelope,
    "documents recorded for another application": fault_wrong_application,
    "documents recorded for another instance": fault_wrong_instance,
    "a recorded digest that is not the file's": fault_digest_recorded_wrong,
    "a recorded size that is not the file's": fault_size_recorded_wrong,
    "a sealed file replaced after it was sealed": fault_file_replaced,
    "a sealed file truncated after it was sealed": fault_file_truncated,
    "a sealed file that is missing": fault_file_missing,
}


@pytest.mark.django_db
@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_dy7920_case05_to_08_missing_incomplete_or_wrong_custody_is_held_with_no_custody_row(
    cap, vault, fault
):
    """Cases 5, 6, 7 and 8: missing or incomplete custody, a document that is not this agreement's, associations of another
    case, instance, envelope or application, and a missing, extra, unknown or foreign item each end without a custody row, in
    a hold at `qualify` and the same hold at the publisher and the assembler. dy7.9.23: with nothing stored for the agreement
    it is `custody_unproven`, which an imported agreement stays for good and is no fault; what is stored and proves nothing is
    `custody_mismatch`, which nobody expects, so the publisher's run ends with an error."""
    nda, items = FAULTS[fault](cap, vault)
    asked = advance(cap)
    assert (
        asked["history"][0]["custody"] == "document_verified"
    )  # the claim is not the proof
    nothing_stored = fault == "documents recorded for another instance"
    because = "custody_unproven" if nothing_stored else "custody_mismatch"
    held_by(cap, asked, [done(nda, items=items)], [because])
    results = publish(cap)
    assert results["agreements"]["held"] == 1 and results["assemble"]["held"] == 1
    # That case has a User Agreement already, so it is not at this step either, and the case's own state is said first.
    code = "held_by_case" if nothing_stored else "held_custody_mismatch"
    assert results["agreements"]["reasons"] == {code: 1}
    assert results["agreements"]["faults"] == (0 if nothing_stored else 1)


@pytest.mark.django_db
def test_dy7920_items_the_supplier_could_not_give_whole_hold_only_their_own_agreement(
    cap, vault
):
    """Both agreements are complete, stored and measured, and only the User Agreement's item list is missing: the NDA keeps
    its proven row and the User Agreement alone is named. (The step still waits: any exception holds the person.)"""
    nda, ua, entries = both(cap, vault)
    entries[1] = {**entries[1], "items": None}
    asked = ask(cap, sources.RELEASE, **continuation(cap))
    streams = held_for(cap, asked, entries, because=["custody_mismatch"])
    proven(streams, "nda")
    assert [r["instance"] for r in streams["exceptions"]] == [str(ua.public_id)]


@pytest.mark.django_db
def test_dy7920_an_agreement_whose_two_reads_disagree_is_held_whatever_the_files_prove(
    cap, vault
):
    """The supplier writes `UNKNOWN` without items or distribution when the list and the grouped read disagree. The producer
    names the disagreement, gives no custody row, and clears the same agreement once both reads say `COMPLETED`."""
    nda = unproven_nda(cap)
    seal(cap, nda)
    measure(cap, vault)
    entry = done(nda, items=item_digests(ITEM))
    unread = {**entry, "status": "UNKNOWN", "items": None, "distribution": ""}
    held_by(cap, advance(cap), [unread], ["status_conflict"])
    streams = clear_ask(cap, advance(cap), [entry])
    assert len(streams["custody"]) == 1


@pytest.mark.django_db
def test_dy7920_case06_a_sealed_file_of_another_document_does_not_prove_this_one(
    cap, vault
):
    """Case 6: another document's sealed file is in the vault and in the listing, but its measurement is that file's, not
    the digest this document's record states, so it proves nothing for this one. A second record cannot claim a file already
    named: `storage_key` is unique, so one case's file cannot be the proof of two documents."""
    nda = unproven_nda(cap)
    other = instance_of(cap, "user_agreement", issue="create_pending", envelope=False)
    (mine,), _ = seal(cap, nda)
    (theirs,), (their_sealed,) = seal(cap, other, ("envelope_item_other",))
    (
        vault / mine.storage_key
    ).unlink()  # the file this record's digest was taken of is gone
    measure(cap, vault)
    assert (vault / theirs.storage_key).exists()
    held_by(
        cap,
        advance(cap),
        [done(nda, items=item_digests(ITEM))],
        ["custody_mismatch"],
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        CustodyEnvelope.objects.create(
            document=mine,
            storage_key=their_sealed.storage_key,
            scheme=their_sealed.scheme,
            key_ref=uuid.uuid4().hex,
            wrapping_key_id=their_sealed.wrapping_key_id,
            cipher_sha256=their_sealed.cipher_sha256,
            cipher_size=their_sealed.cipher_size,
        )


@pytest.mark.django_db
def test_dy7920_case07_an_entry_of_another_template_is_held_even_though_its_document_is_proven(
    cap, vault
):
    """Case 7: the custody proof is independent of the other bindings: a completed envelope the provider shows under another
    template is `wrong_template`, and no custody row hides it."""
    nda, entry = proven_nda(cap, vault)
    wrong = {**entry, "template": digests.provider_template_digest(999)}
    streams = held_ask(cap, advance(cap), [wrong])
    assert "wrong_template" in reasons(streams)
    # the proof stands; the hold is the template's
    assert not {"custody_unproven", "custody_mismatch"} & set(reasons(streams))


@pytest.mark.django_db
def test_dy7920_case07_a_completed_agreement_of_another_applicants_address_is_held(
    cap, vault
):
    """Case 7: the instrument's applicant slot is not one of this person's addresses: `recipient_mismatch`, whatever the
    custody says."""
    nda = instance_of(
        cap,
        signing="signing_complete_verified",
        custody="stored_verified",
        applicant="someone.else@example.test",
    )
    seal(cap, nda)
    measure(cap, vault)
    streams = held_ask(cap, advance(cap), [done(nda, items=item_digests(ITEM))])
    assert "recipient_mismatch" in reasons(streams)


@pytest.mark.django_db
def test_dy7920_case08_documents_recorded_by_the_application_for_a_different_item_set_are_held_both_ways(
    cap, vault
):
    """Case 8: a required item the provider lists that no stored document covers, and a stored document for an item the
    provider does not list, are each held; the exact set clears."""
    nda = unproven_nda(cap)
    seal(cap, nda, (ITEM, ITEM_TWO))
    measure(cap, vault)
    asked = advance(cap)
    held_by(cap, asked, [done(nda, items=item_digests(ITEM))], ["custody_mismatch"])
    held_by(
        cap,
        asked,
        [done(nda, items=item_digests(ITEM, ITEM_TWO, "envelope_item_3"))],
        ["custody_mismatch"],
    )
    streams = clear_ask(cap, asked, [done(nda, items=item_digests(ITEM, ITEM_TWO))])
    assert len(streams["custody"]) == 1


# --- case 5, 10: a custody row is never made for what is not a completed agreement ---------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("shown", ["REJECTED", "PENDING", "CANCELLED"])
def test_dy7920_case10_a_declined_pending_or_cancelled_agreement_cannot_become_successful_through_custody_evidence(
    cap, vault, shown
):
    """Case 10: sealed documents are stored and measured, but the provider shows the envelope declined, still pending or
    cancelled: no custody row, a hold, whatever the application says about its own custody."""
    nda = unproven_nda(cap)
    seal(cap, nda)
    measure(cap, vault)
    entry = done(nda, items=item_digests(ITEM))
    entry["status"] = shown
    if shown == "REJECTED":
        entry["recipients"][0]["signing"] = "REJECTED"
    if shown == "PENDING":
        entry["completed_at"] = None
        entry["recipients"][1]["signing"] = "NOT_SIGNED"
    streams = held_ask(cap, advance(cap), [entry])
    assert streams["custody"] == []
    assert streams["exceptions"]


@pytest.mark.django_db
@pytest.mark.parametrize("signing", ["declined", "expired", "partially_signed"])
def test_dy7920_case10_an_application_that_says_declined_or_unfinished_stays_held_whatever_the_files_prove(
    cap, vault, signing
):
    """Case 10: the application's own record says the agreement was declined, expired or not fully signed while the provider's
    listing shows it completed and every file is sealed and measured. Native history refuses such a case, so the request is the
    hand-made one a stale or hostile batch would carry: it is held (`status_conflict` or the refusal's own reason), never
    cleared by the files, and a custody row is never what clears it."""
    nda = instance_of(cap, signing=signing, custody="stored_verified")
    seal(cap, nda)
    measure(cap, vault)
    asked = ask(
        cap,
        sources.ADVANCE,
        **continuation(cap, "user_agreement", hand_history(cap)),
    )
    streams = held_ask(cap, asked, [done(nda, items=item_digests(ITEM))])
    assert reasons(streams)
    assert "custody_unproven" not in reasons(
        streams
    )  # the files are proven; the application's own record is what holds


@pytest.mark.django_db
def test_dy7920_case10_documents_of_an_envelope_the_provider_shows_pending_are_not_proof_of_completion(
    cap, vault
):
    """Case 10: the application completed and stored; the listing shows the envelope pending: `status_conflict`, no row."""
    nda = unproven_nda(cap)
    seal(cap, nda)
    measure(cap, vault)
    entry = entry_of(nda, "PENDING", (True, False), items=item_digests(ITEM))
    held_ask(cap, advance(cap), [entry])
    _, document = cap.captured(cap.last["scope"])
    assert document["streams"]["custody"] == []
    assert "status_conflict" in reasons(document["streams"])


# --- case 9: corrupt, conflicting, stale or invalid evidence is refused ---------------------------------------------------


def baseline(cap, vault):
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    assert cap.run()["captured"] == 1
    assert cap.pins()
    return asked, entry


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name, change, code",
    [
        ("not complete", lambda d: d.update(complete=False), "input_malformed"),
        ("complete missing", lambda d: d.pop("complete"), "input_malformed"),
        (
            "a count that is not the files",
            lambda d: d.update(count=9),
            "input_malformed",
        ),
        ("files not a list", lambda d: d.update(files="none"), "input_malformed"),
        ("an extra field", lambda d: d.update(extra=1), "input_malformed"),
        ("another version", lambda d: d.update(version=2), "input_malformed"),
        ("boolean version", lambda d: d.update(version=True), "input_malformed"),
        ("decimal version", lambda d: d.update(version=1.0), "input_malformed"),
        (
            "another kind",
            lambda d: d.update(kind="envelope_listing"),
            "input_malformed",
        ),
        (
            "a foreign canary",
            lambda d: d.update(canary=receipts.digest("another tool")),
            "input_malformed",
        ),
        (
            "a time that is not a time",
            lambda d: d.update(observed_at="now"),
            "input_malformed",
        ),
        (
            "a time in the future",
            lambda d: d.update(observed_at=int(time.time()) + 3600),
            "input_malformed",
        ),
        (
            "stale",
            lambda d: d.update(observed_at=int(time.time()) - 600),
            "input_stale",
        ),
        (
            "an entry that is not the contract",
            lambda d: d["files"][0].update(extra=1),
            "input_malformed",
        ),
        (
            "a key that is not a digest",
            lambda d: d["files"][0].update(key="not-a-digest.pdf"),
            "input_malformed",
        ),
        (
            "a size that is not a number",
            lambda d: d["files"][0].update(size="large"),
            "input_malformed",
        ),
        (
            "a negative size",
            lambda d: d["files"][0].update(size=-1),
            "input_malformed",
        ),
        (
            "a boolean size",
            lambda d: d["files"][0].update(size=True),
            "input_malformed",
        ),
        (
            "a file listed twice",
            lambda d: (d["files"].append(dict(d["files"][0])), d.update(count=2)),
            "input_malformed",
        ),
    ],
)
def test_dy7920_case09_a_stale_incomplete_foreign_or_malformed_custody_listing_is_refused_and_withdraws_the_pin(
    cap, vault, name, change, code
):
    """Case 9: the custody listing is checked as strictly as the envelope listing. Refused, the request has no pin, and the
    pin an earlier good pass left is withdrawn: nothing positive outlives the evidence that now fails."""
    asked, entry = baseline(cap, vault)
    rewrite(cap, change)
    cap.write_batch(asked)
    result = cap.run()
    assert (result["captured"], result["reasons"]) == (0, {code: 1}), name
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy7920_case09_a_custody_listing_with_a_repeated_field_is_malformed_and_one_that_is_missing_or_not_the_suppliers_is_refused(
    cap, vault
):
    asked, entry = baseline(cap, vault)
    path = cap.custody_inputs / agr.CUSTODY_FILE
    text = path.read_text()
    repeated = text.replace('"complete":true', '"complete":true,"complete":true')
    assert repeated != text
    cap.estate.put(
        cap.custody_inputs, agr.CUSTODY_FILE, repeated.encode(), cap.custodian
    )
    cap.write_batch(asked)
    assert cap.run()["reasons"] == {"input_malformed": 1}
    assert cap.pins() == []
    cap.estate.put(cap.custody_inputs, agr.CUSTODY_FILE, text.encode(), cap.custodian)
    cap.estate.mark(
        path, cap.uid
    )  # a file the producer itself wrote is not the supplier's
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    path.unlink()
    assert cap.run()["reasons"] == {"input_missing": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy7920_case09_a_listing_the_producer_cannot_trust_does_not_refuse_a_request_that_needs_no_proof(
    cap, vault
):
    """The custody supplier being down must not hold a person who has nothing stored: a fresh case still clears."""
    cap.write_batch()
    cap.write_listing()
    assert not (cap.custody_inputs / agr.CUSTODY_FILE).exists()
    assert cap.run()["captured"] == 1


@pytest.mark.django_db
def test_dy7920_case09_the_two_suppliers_the_producer_and_the_publisher_are_four_identities_and_four_directories(
    cap,
):
    for change in (
        {"custody_inputs_uid": cap.supplier},
        {"custody_inputs_uid": cap.uid},
        {"custody_inputs_uid": cap.config["publisher_uid"]},
        {"custody_inputs": cap.config["inputs"]},
        {"custody_inputs": cap.config["pins"]},
        {"custody_inputs": ""},
        {"custody_inputs_uid": 0},
        {"custody_max_age_seconds": agr.CUSTODY_MAX_AGE + 1},
    ):
        cap.write_batch()
        cap.write_listing()
        assert cap.run()["captured"] == 1 and cap.pins()
        with pytest.raises((ValueError, TypeError, KeyError)):
            cap.run_with(**change)
        assert cap.pins() == [], change
    config = dict(cap.config)
    for key in ("custody_inputs", "custody_inputs_uid"):
        gone = {k: v for k, v in config.items() if k != key}
        with pytest.raises((ValueError, TypeError, KeyError)):
            cap.estate.reader[0] = cap.uid
            try:
                kit.run(agr.DERIVER, gone)
            finally:
                cap.estate.reader[0] = cap.estate.owner


@pytest.mark.django_db
def test_dy7920_case09_a_tighter_custody_bound_can_only_shorten_it(cap, vault):
    asked, entry = baseline(cap, vault)
    rewrite(cap, lambda d: d.update(observed_at=int(time.time()) - 60))
    cap.write_batch(asked)
    assert cap.run()["captured"] == 1
    assert cap.run_with(custody_max_age_seconds=30)["reasons"] == {"input_stale": 1}


# --- case 11: not permanently stranded after a temporary failure resolves --------------------------------------------


@pytest.mark.django_db
def test_dy7920_case11_a_missing_sealed_file_holds_and_the_restored_file_clears_on_the_next_pass(
    cap, vault
):
    """Case 11: the file goes missing (a held case, with the reason), is restored, and the very next pass clears: nothing is
    remembered against the applicant."""
    nda = unproven_nda(cap)
    (document,), _ = seal(cap, nda)
    path = vault / document.storage_key
    original = path.read_bytes()
    entry = done(nda, items=item_digests(ITEM))
    asked = advance(cap)
    measure(cap, vault)
    clear_ask(cap, asked, [entry])
    path.unlink()
    measure(cap, vault)
    held_by(cap, asked, [entry], ["custody_mismatch"])
    assert cap.pins() != []  # a truthful capture the publisher holds; no positive pin
    path.write_bytes(original)
    path.chmod(0o600)  # as a restore brings it back; a file others may read is refused
    measure(cap, vault)
    streams = clear_ask(cap, asked, [entry])
    assert len(streams["custody"]) == 1


@pytest.mark.django_db
def test_dy7920_case11_a_custody_supplier_that_was_down_and_returns_releases_the_case(
    cap, vault
):
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    rewrite(cap, lambda d: d.update(observed_at=int(time.time()) - 600))
    assert cap.run()["reasons"] == {"input_stale": 1}
    measure(cap, vault)
    assert cap.run()["captured"] == 1
    pin, document = cap.captured(asked["scope"])
    qualify(cap, asked, document, pin)


# --- case 12, 13: idempotence and concurrency -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_case12_repeated_processing_is_idempotent_and_creates_no_second_capture_or_pin(
    cap, vault
):
    """Case 12: the same inputs at the same instant give the same capture and the same pin, byte for byte, however often
    the pass runs; one capture and one pin exist, and the vault is not touched."""
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    before = vault_state(vault)
    now = int(time.time())
    assert cap.run(now=now)["captured"] == 1
    first = (
        (cap.cfg["pins"] / (asked["scope"] + ".json")).read_bytes(),
        sorted(p.name for p in cap.cfg["captures"].iterdir()),
    )
    for _ in range(3):
        assert cap.run(now=now)["captured"] == 1
    again = (
        (cap.cfg["pins"] / (asked["scope"] + ".json")).read_bytes(),
        sorted(p.name for p in cap.cfg["captures"].iterdir()),
    )
    assert first == again and len(first[1]) == 1 and len(cap.pins()) == 1
    assert vault_state(vault) == before


@pytest.mark.django_db
def test_dy7920_case13_a_second_producer_is_refused_and_the_supplier_run_twice_leaves_one_file(
    cap, vault
):
    """Case 13: while one producer holds the pins directory a second one is `Busy` and withdraws and writes nothing; the
    custody supplier run again (and again) leaves exactly one listing, never a second or a partial one."""
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    assert cap.run()["captured"] == 1
    kept = cap.pins()
    captures = sorted(p.name for p in cap.cfg["captures"].iterdir())
    with receipts.open_directory(cap.config["pins"], uid=cap.uid) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(kit.Busy, match="another producer"):
            cap.run()
    assert cap.pins() == kept
    assert sorted(p.name for p in cap.cfg["captures"].iterdir()) == captures
    for _ in range(3):
        measure(cap, vault)
    assert sorted(p.name for p in cap.custody_inputs.iterdir()) == [agr.CUSTODY_FILE]


# --- case 14: withdrawal, pause and eligibility restrictions remain effective ---------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("stage", STAGES)
def test_dy7920_case14_a_withdrawn_or_ended_case_is_held_whatever_its_custody_proves(
    cap, vault, stage
):
    """Case 14: proven custody does not reopen a case that has ended: `ended_stage` holds it; the custody row is the truth
    and the hold is the stage's."""
    nda, entry = proven_nda(cap, vault)
    Application.objects.filter(pk=cap.app.pk).update(stage=stage)
    asked = advance(cap)
    streams = held_for(cap, asked, [entry], because=["ended_stage"])
    proven(streams, "nda")


@pytest.mark.django_db
def test_dy7920_case14_a_case_on_hold_is_refused_at_qualify_even_with_proven_custody(
    cap, vault
):
    """Case 14: the pause is carried on the request (`held`), which `qualify` enforces for every continuation."""
    nda, entry = proven_nda(cap, vault)
    asked = ask(
        cap, sources.ADVANCE, **{**continuation(cap, "user_agreement"), "held": True}
    )
    pin, document = derive_ask(cap, asked, [entry])
    proven(document["streams"], "nda")
    with pytest.raises(ValueError):
        qualify(cap, asked, document, pin)
    clear_ask(cap, {**asked, "held": False}, [entry])


@pytest.mark.django_db
def test_dy7920_case14_another_envelope_of_the_person_still_holds_a_case_whose_custody_is_proven(
    cap, vault
):
    """Case 14: proven custody of the case's own agreement does not clear an envelope of the person's address that none of
    the case's instances names (`foreign_envelope`): the other holds are independent of this one."""
    nda, entry = proven_nda(cap, vault)
    streams = held_for(
        cap,
        advance(cap),
        [entry, other_entry(cap.address)],
        because=["foreign_envelope"],
    )
    proven(streams, "nda")


# --- case 15, 16: no disclosure, no modification ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_case15_nothing_the_producer_or_the_supplier_writes_holds_a_document_a_key_or_a_storage_key(
    cap, vault, settings
):
    """Case 15: the capture, the pin, the listing and the pass's output carry digests only: no plaintext, no key reference,
    no wrapping key, no storage key, no item id and no address."""
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    result = cap.run()
    secrets_ = [
        PDF.decode(),
        settings.CATALYST_CUSTODY_WRAPPING_KEY,
        ITEM,
        cap.address,
        *(d.storage_key for d in StoredDocument.objects.all()),
        *(d.storage_key.removesuffix(".pdf") for d in StoredDocument.objects.all()),
        *(e.key_ref for e in CustodyEnvelope.objects.all()),
    ]
    produced = [
        json.dumps(result),
        (cap.custody_inputs / agr.CUSTODY_FILE).read_text(),
        (cap.cfg["pins"] / (asked["scope"] + ".json")).read_text(),
        *(p.read_text() for p in cap.cfg["captures"].iterdir()),
    ]
    for text in produced:
        for secret in secrets_:
            assert secret not in text
    assert result["captured"] == 1


@pytest.mark.django_db
def test_dy7920_case15_the_producers_refusals_name_a_code_never_a_value(cap, vault):
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    rewrite(cap, lambda d: d.update(complete=False))
    result = cap.run()
    text = json.dumps(result)
    assert result["reasons"] == {"input_malformed": 1}
    for value in (cap.address, ITEM, "pdf", str(vault)):
        assert value not in text


def vault_state(vault):
    return {
        p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode)
        for p in sorted(vault.iterdir())
    }


@pytest.mark.django_db
def test_dy7920_case16_the_verification_never_changes_a_sealed_document_or_the_vault(
    cap, vault
):
    """Case 16: after the supplier has measured it and the producer has proven it, every sealed file is byte for byte,
    mode for mode and time for time as it was sealed, no file was added or removed, and the stored rows are unchanged."""
    nda, entry = proven_nda(cap, vault, (ITEM, ITEM_TWO))
    # `proven_nda` has already measured once; start from here.
    before = vault_state(vault)
    rows = list(
        StoredDocument.objects.order_by("id").values_list("id", "sha256", "storage_key")
    )
    envelopes = list(
        CustodyEnvelope.objects.order_by("id").values_list(
            "id", "cipher_sha256", "cipher_size"
        )
    )
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    for _ in range(2):
        measure(cap, vault)
        assert cap.run()["captured"] == 1
    assert vault_state(vault) == before
    assert (
        list(
            StoredDocument.objects.order_by("id").values_list(
                "id", "sha256", "storage_key"
            )
        )
        == rows
    )
    assert (
        list(
            CustodyEnvelope.objects.order_by("id").values_list(
                "id", "cipher_sha256", "cipher_size"
            )
        )
        == envelopes
    )


# --- case 17: restoration or invalidation cannot leave a stale success ---------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_case17_a_file_deleted_after_a_pin_holds_on_the_next_pass_and_a_pin_never_outlives_the_listing(
    cap, vault
):
    """Case 17: a pin rests on the custody listing as well as the envelope listing, so it ends with the earlier; and once the
    file is gone the next measurement and pass withdraw it, whatever the pin's own life says."""
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    assert cap.run()["captured"] == 1
    pin, document = cap.captured(asked["scope"])
    custody_at = listed(cap)["observed_at"]
    assert pin["expires_at"] <= custody_at + agr.CUSTODY_MAX_AGE
    assert len(document["streams"]["custody"]) == 1
    # The custody listing is older than the envelope listing: the pin is bound by the older one.
    rewrite(cap, lambda d: d.update(observed_at=int(time.time()) - 150))
    assert cap.run()["captured"] == 1
    pin, _ = cap.captured(asked["scope"])
    assert pin["expires_at"] <= int(time.time()) - 150 + agr.CUSTODY_MAX_AGE
    (document,) = StoredDocument.objects.all()
    os.unlink(vault / document.storage_key)
    measure(cap, vault)
    cap.write_batch(asked)
    assert cap.run()["captured"] == 1  # a truthful capture ...
    pin, document = cap.captured(asked["scope"])
    assert document["streams"]["custody"] == []  # ... that no longer carries the row
    assert reasons(document["streams"]) == ["custody_mismatch"]
    with pytest.raises(ValueError):
        qualify(cap, asked, document, pin)


@pytest.mark.django_db
def test_dy7920_case17_a_restore_that_brings_back_files_without_their_rows_proves_nothing(
    cap, vault
):
    """Case 17: after a restore the volume may hold sealed files whose database rows are older or gone (the tables are
    append-only, so the loss is shown here by files that never had rows in this database). Files alone prove nothing: the
    instance has no stored document, so it is `custody_unproven`, with a fresh complete listing of those very files in hand."""
    nda = unproven_nda(cap)
    for item in (ITEM, ITEM_TWO):
        storage.write(PDF + item.encode())  # sealed files with no row of this case
    assert len(list(vault.iterdir())) == 2
    measure(cap, vault)
    assert listed(cap)["count"] == 2
    asked = advance(cap)
    held_by(
        cap,
        asked,
        [done(nda, items=item_digests(ITEM, ITEM_TWO))],
        ["custody_unproven"],
    )
    pin, document = cap.captured(asked["scope"])
    assert document["streams"]["custody"] == []


@pytest.mark.django_db
def test_dy7920_case17_a_listing_that_ages_out_withdraws_the_positive_without_a_new_measurement(
    cap, vault
):
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    assert cap.run()["captured"] == 1
    rewrite(cap, lambda d: d.update(observed_at=int(time.time()) - 181))
    assert cap.run()["reasons"] == {"input_stale": 1}
    assert cap.pins() == []


# --- imported and historical instruments ----------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_an_imported_or_adopted_instrument_with_no_stored_document_stays_held_even_when_the_vault_is_full(
    cap, vault
):
    """Every historical family is covered: an instrument the first generation imported or the application adopted has no
    `StoredDocument`, so it never gets a custody row. Files of other documents in the vault, and a fresh custody listing,
    change nothing: custody binds by instance and envelope, never by address or by the presence of a file."""
    nda = unproven_nda(cap)
    other = instance_of(
        cap,
        "user_agreement",
        signing="signing_complete_verified",
        custody="stored_verified",
    )
    seal(
        cap, other, ("envelope_item_other",)
    )  # a case with documents beside the one with none
    measure(cap, vault)
    entry = done(nda, items=item_digests(ITEM))
    streams = held_for(
        cap,
        ask(cap, sources.RELEASE, **continuation(cap)),
        [entry, done(other, items=item_digests("envelope_item_other"))],
        because=["custody_unproven"],
    )
    assert [r["instance"] for r in streams["exceptions"]] == [str(nda.public_id)]
    proven(
        streams, "user_agreement"
    )  # the instrument with documents is proven; the one with none is not


# --- the supplier chain, the grant and the output ----------------------------------------------------------------------------------


def test_dy7920_the_envelope_listing_and_the_custody_listing_digest_with_the_same_functions():
    from workflow import onboarding_agreements_supplier as envelope_supplier

    assert envelope_supplier.item_digest is digests.item_digest is agr.item_digest
    assert supplier.custody_key_digest is digests.custody_key_digest
    assert agr.custody_key_digest is digests.custody_key_digest
    assert supplier.CUSTODY_CANARY_DIGEST == agr.CUSTODY_CANARY_DIGEST
    assert supplier.LISTING_FILE == agr.CUSTODY_FILE == "custody_listing.json"
    assert supplier.INPUT_LIMIT == kit.INPUT_LIMIT
    assert storage.KEY.pattern == digests.CUSTODY_KEY.pattern


@pytest.mark.django_db
def test_dy7920_the_custody_tables_the_producer_reads_are_exactly_the_columns_migration_0018_grants(
    cap, vault
):
    """Every query of a pass that proves custody, traced: the two custody tables are read through exactly the columns the
    migration grants (and the key reference, the plaintext digest and the wrapping key are not among them)."""
    nda, entry = proven_nda(cap, vault)
    cap.write_batch(advance(cap))
    cap.write_listing([entry])
    with CaptureQueriesContext(connection) as queries:
        assert cap.run()["captured"] == 1
    referenced = set()
    for q in queries.captured_queries:
        referenced |= set(re.findall(r'"([a-z0-9_]+)"\."([a-z0-9_]+)"', q["sql"]))
    custody = {(t, c) for t, c in referenced if t in CUSTODY_COLUMNS}
    assert custody == {(t, c) for t, cols in CUSTODY_COLUMNS.items() for c in cols}
    assert not {
        c
        for t, c in custody
        if c in {"key_ref", "wrapping_key_id", "scheme", "sha256", "migrated"}
    }


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT sha256 FROM agreements_storeddocument",
        "SELECT size FROM agreements_storeddocument",
        "SELECT storage_key FROM agreements_storeddocument",
        "SELECT public_id FROM agreements_storeddocument",
        "SELECT observation_id FROM agreements_storeddocument",
        "SELECT stored_at FROM agreements_storeddocument",
        "SELECT version FROM agreements_storeddocument",
        "SELECT * FROM agreements_storeddocument",
        "SELECT key_ref FROM agreements_custodyenvelope",
        "SELECT wrapping_key_id FROM agreements_custodyenvelope",
        "SELECT scheme FROM agreements_custodyenvelope",
        "SELECT migrated FROM agreements_custodyenvelope",
        "SELECT sealed_at FROM agreements_custodyenvelope",
        "SELECT id FROM agreements_custodyenvelope",
        "SELECT * FROM agreements_custodyenvelope",
        "SELECT count(*) FROM agreements_documentaccess",
        "INSERT INTO agreements_custodyenvelope (document_id) VALUES (1)",
        "UPDATE agreements_storeddocument SET item_id = 'x'",
        "DELETE FROM agreements_custodyenvelope",
        "SELECT id FROM agreements_storeddocument FOR UPDATE",
    ],
)
def test_dy7920_the_capture_role_is_refused_every_custody_column_it_does_not_need_and_every_write(
    privileged_reset, statement
):
    conn = privileged_reset.connect("capture_agreements", autocommit=True)
    conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
    with pytest.raises((errors.InsufficientPrivilege, errors.UndefinedTable)):
        conn.execute(statement)


def test_dy7920_the_capture_role_reads_the_custody_columns_it_is_granted(
    privileged_reset,
):
    conn = privileged_reset.connect("capture_agreements", autocommit=True)
    for table, columns in CUSTODY_COLUMNS.items():
        conn.execute(f"SELECT {', '.join(columns)} FROM {table}").fetchall()
    assert set(CUSTODY_COLUMNS) == {
        "agreements_storeddocument",
        "agreements_custodyenvelope",
    }
    for forbidden in ("key_ref", "wrapping_key_id", "scheme", "sha256", "migrated"):
        assert forbidden not in {c for cols in CUSTODY_COLUMNS.values() for c in cols}


def test_dy7920_the_producer_proves_custody_as_its_own_read_only_login(
    committed, vault, settings, tmp_path
):
    """The real command under the real `capture_agreements` login, over rows that were really sealed and measured: every
    column the proof reads is granted (a denied read would make the request not derivable), and the pass proves custody."""
    cap = committed
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    out = StringIO()
    _call(cap, settings, _command_conf(cap, tmp_path), out)
    result = json.loads(out.getvalue())
    assert (result["captured"], result["refused"], result["reasons"]) == (1, 0, {})
    pin, document = cap.captured(asked["scope"])
    assert len(document["streams"]["custody"]) == 1
    qualify(cap, asked, document, pin)
    for clear_text in (cap.address, ITEM, PDF.decode(), "@"):
        assert clear_text not in out.getvalue()


def test_dy7920_the_migration_names_its_own_columns_and_the_role_is_unchanged_in_kind():
    import importlib

    migration = importlib.import_module(
        "workflow.migrations.0018_capture_agreements_custody_grants"
    )
    assert migration.ROLE_KEY == "capture_agreements"
    assert dict(migration.COLUMNS) == {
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


@pytest.mark.django_db
def test_dy7920_migration_0018_refuses_when_the_capture_role_is_missing(settings):
    import importlib

    migration = importlib.import_module(
        "workflow.migrations.0018_capture_agreements_custody_grants"
    )
    settings.CATALYST_DB_ROLES = {
        **ROLES,
        "capture_agreements": "catalyst_no_such_capture_role",
    }

    class Editor:  # the role check reads only the connection, before any grant is issued
        connection = connection

    with pytest.raises(RuntimeError, match="does not exist"):
        migration.forward(None, Editor)


# --- the deployed units and the owner's documents -------------------------------------------------------------------------------


def lines(path):
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


SUPPLY = UNITS / "catalyst-onboarding-supply@custody.service.d" / "supply-role.conf"


def test_dy7920_the_custody_unit_is_its_own_identity_with_one_capability_and_no_network_key_or_secret():
    unit = lines(SUPPLY)
    assert unit[0] == "[Service]"
    assert "User=catalyst-supply-custody" in unit
    assert "Group=catalyst-capture-agreements" in unit
    assert "CapabilityBoundingSet=CAP_DAC_READ_SEARCH" in unit
    assert "AmbientCapabilities=CAP_DAC_READ_SEARCH" in unit
    assert "PrivateNetwork=yes" in unit and "RestrictAddressFamilies=AF_UNIX" in unit
    assert not any(
        line.startswith(("LoadCredential", "SetCredential", "Environment=", "WantedBy"))
        for line in unit
    )
    syscalls = " ".join(line for line in unit if line.startswith("SystemCallFilter=~"))
    assert "open_by_handle_at" in syscalls and "name_to_handle_at" in syscalls
    # The view is empty by default: the root is an empty read-only file system (which the template's two protections would
    # silently cancel, so both are off), and exactly this list is bound back into it.
    assert "ProtectSystem=no" in unit and "ProtectHome=no" in unit
    assert "MountAPIVFS=yes" in unit
    assert [line for line in unit if line.startswith("TemporaryFileSystem=")] == [
        "TemporaryFileSystem=/:ro /dev/shm:ro /usr/local:ro /etc/catalyst/onboarding-supply:ro,mode=0750"
    ]
    assert "PrivateIPC=yes" in unit  # /dev/mqueue is the host's otherwise
    # /sys itself cannot be hidden, so the parts of it that only root may read are.
    assert [line for line in unit if line.startswith("InaccessiblePaths=")] == [
        "InaccessiblePaths=-/sys/kernel -/sys/fs -/sys/firmware"
    ]

    def bound(option):
        return [
            p
            for line in unit
            if line.startswith(option + "=")
            for p in line.split("=", 1)[1].split()
        ]

    assert bound("BindReadOnlyPaths") == [
        "/usr",
        "/bin",
        "/lib",
        "/lib64",
        "/usr/local/libexec/catalyst/onboarding-supply-role",
        "/opt/catalyst/python",
        "/opt/catalyst/onboarding-python",
        "/opt/catalyst/onboarding-source",
        "/etc/catalyst/onboarding-supply/custody.json",
        "/var/lib/docker/volumes/catalyst-production_catalyst-custody/_data",
    ]
    custody_inputs = "/srv/catalyst/onboarding-capture/agreements/custody_inputs"
    assert bound("BindPaths") == bound("ReadWritePaths") == [custody_inputs]
    assert not any(
        re.search(r"(?i)(password|secret|token|key)=[^\s%]*[A-Za-z0-9+/]{20,}", line)
        for line in unit
    )


SUPPLIERS = ("agreements", "correspondence", "custody")


@pytest.mark.parametrize("name", SUPPLIERS)
def test_dy7920_each_supplier_lists_its_own_group_and_the_shared_one_that_enters_the_configuration_directory(
    name,
):
    unit = lines(
        UNITS / f"catalyst-onboarding-supply@{name}.service.d" / "supply-role.conf"
    )
    assert [line for line in unit if line.startswith("SupplementaryGroups=")] == [
        f"SupplementaryGroups=catalyst-supply-{name} catalyst-onboarding-supply"
    ]


def test_dy7920_the_launcher_the_cycle_and_the_health_report_name_the_custody_supplier():
    launcher = (UNITS / "onboarding-supply-role").read_text()
    assert "workflow.onboarding_custody_supplier" in launcher
    assert "/etc/catalyst/onboarding-supply/custody.json" in launcher
    cycle = (UNITS / "onboarding-source-cycle").read_text()
    start = cycle.index("catalyst-onboarding-supply@custody.service &")
    discover = cycle.index("catalyst-onboarding-source@discover.service")
    produce = cycle.index("for producer in identity correspondence agreements")
    waited = cycle.index('wait "$custody_supplier"')
    assert start < discover < waited < produce
    assert "the custody supplier failed" in cycle
    assert "128 s of the 135 s" in cycle  # the budget the cycle states is unchanged
    health = (UNITS / "app-health-report.sh").read_text()
    assert "onboarding.supply_custody_failed" in health
    assert "onboarding.supply_custody_stale" in health
    assert "catalyst-onboarding-supply@custody.service" in health
    assert not list(UNITS.glob("catalyst-onboarding-supply*.timer"))


def test_dy7920_the_producers_unit_can_read_the_custody_listing_and_nothing_else_new():
    producer = lines(
        UNITS / "catalyst-onboarding-capture@agreements.service.d" / "capture-role.conf"
    )
    binds = [
        line
        for line in producer
        if line.startswith(("BindPaths=", "BindReadOnlyPaths=", "ReadWritePaths="))
    ]
    assert not any("docker" in line or "catalyst-custody" in line for line in binds)
    assert any(
        line.startswith("InaccessiblePaths=") and "/var/lib/docker" in line
        for line in producer
    )  # the volume stays out of reach of the producer, as before
    assert any(
        line.startswith("BindReadOnlyPaths=")
        and "/srv/catalyst/onboarding-capture/agreements/custody_inputs"
        in line.split("=", 1)[1].split()
        for line in producer
    )


# --- the whole chain: the real envelope supplier, the real custody supplier, the real producer ------------------------


@pytest.fixture(scope="module")
def chain_tls(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("custody-chain-tls"))


@pytest.fixture
def chain(cap, vault, chain_tls):
    """The fake agreement service holding this case's envelopes, and the real supplier's configuration for it."""
    fake = FakeDocumenso(chain_tls.documenso).start()
    for kind, version in cap.versions.items():
        fake.template(version.provider_template_ref, version.provider_template_number)
    conf = {
        "environment": "test",
        "provider_url": f"https://documenso.example.test:{fake.port}/api/v2",
        "provider_address": "127.0.0.1",
        "ca_file": chain_tls.ca,
        "token_file": "/not/read/by/supply",
        "inputs": str(cap.inputs),
        "tenant_sha256": TENANT,
        "template_refs": [v.provider_template_ref for v in cap.versions.values()],
    }

    def envelope(instance, **fields):
        """The envelope of `instance` as the service holds it; the instance then names it."""
        made = fake.add_envelope(
            template_ref=instance.template_version.provider_template_ref,
            external_id=instance.external_key,
            recipients=[
                {"id": n, "email": r.email, "signingOrder": r.signing_order}
                for n, r in enumerate(
                    instance.recipients.order_by("signing_order"), start=1
                )
            ],
            override={"distributionMethod": "NONE"},
            **fields,
        )
        AgreementInstance.objects.filter(pk=instance.pk).update(envelope_id=made["id"])
        instance.refresh_from_db()
        return made

    def supply():
        cap.estate.reader[0] = cap.supplier
        try:
            with override_settings(**envelopes.settings_values(conf, TOKEN)):
                envelopes.supply(conf)
        finally:
            cap.estate.reader[0] = cap.estate.owner

    try:
        yield SimpleNamespace(fake=fake, envelope=envelope, supply=supply)
    finally:
        fake.stop()


@pytest.mark.django_db
@pytest.mark.parametrize("fault", [None, "file_gone", "one_more_item"])
def test_dy7920_the_real_suppliers_and_producer_qualify_the_user_agreements_steps_after_a_completed_nda(
    cap, vault, chain, settings, fault
):
    """The NDA's items are the ones the service lists, its sealed file is the one the custody supplier measures, and the
    User Agreement's distribute and link steps then qualify. They hold when the sealed file is gone or the service lists one
    item more than was stored."""
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    nda = instance_of(
        cap,
        signing="signing_complete_verified",
        custody="stored_verified",
        envelope=False,
    )
    made = chain.envelope(nda)
    chain.fake.sign(made["id"], 0, complete=False)
    chain.fake.sign(made["id"], 1)
    _, (sealed,) = seal(cap, nda, tuple(i["id"] for i in made["envelopeItems"]))
    if fault == "file_gone":
        (vault / sealed.storage_key).unlink()
    elif fault == "one_more_item":
        made["envelopeItems"] = made["envelopeItems"] + [{"id": "item_unstored"}]
    measure(cap, vault)
    ua = instance_of(cap, "user_agreement", issue="distribute_pending", envelope=False)
    ua_made = chain.envelope(ua)
    for issue, effect, status in (
        ("distribute_pending", "distribute_agreement", "DRAFT"),
        ("issued", "send_signing_link", "PENDING"),
    ):
        AgreementInstance.objects.filter(pk=ua.pk).update(issue_status=issue)
        ua.refresh_from_db()
        ua_made["status"] = status
        chain.supply()
        asked = step(cap, ua, effect)
        cap.write_batch(asked)
        assert cap.run()["captured"] == 1
        pin, document = cap.captured(asked["scope"])
        if fault:
            with pytest.raises(ValueError):
                qualify(cap, asked, document, pin)
            assert reasons(document["streams"]) == ["custody_mismatch"]
            assert document["streams"]["custody"] == []
        else:
            qualify(cap, asked, document, pin)
            proven(document["streams"], "nda")
            assert document["streams"]["exceptions"] == []


# --- what still is not custody evidence -------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy7920_the_applications_own_custody_status_is_not_needed_for_the_proof(
    cap, vault
):
    nda = instance_of(
        cap, signing="signing_complete_verified", custody="stored_verified"
    )
    seal(cap, nda)
    measure(cap, vault)
    asked = advance(
        cap
    )  # the application's own history check reads its column; the producer must not
    AgreementInstance.objects.filter(pk=nda.pk).update(custody_status="pending")
    pin, document = derive_ask(cap, asked, [done(nda, items=item_digests(ITEM))])
    (row,) = document["streams"]["custody"]
    assert row["state"] == "document_verified"


@pytest.mark.django_db
def test_dy7920_a_completed_envelope_with_an_unsigned_slot_gets_no_custody_row(
    cap, vault
):
    nda, _ = proven_nda(cap, vault)
    entry = entry_of(
        nda,
        "COMPLETED",
        (True, False),
        completed=int(time.time()) - 50,
        items=item_digests(ITEM),
    )
    asked = advance(cap)
    _, document = derive_ask(cap, asked, [entry])
    assert document["streams"]["custody"] == []


@pytest.mark.django_db
def test_dy7920_more_stored_documents_than_the_bound_are_never_proven(cap, vault):
    """A listing never carries more items than the bound, so the two sets differ here as well: the producer's own bound is a
    second guard, which no listing can show alone."""
    items = tuple(f"envelope_item_{n}" for n in range(agr.MAX_DOCUMENTS + 1))
    nda = instance_of(
        cap, signing="signing_complete_verified", custody="stored_verified"
    )
    seal(cap, nda, items)
    measure(cap, vault)
    asked = advance(cap)
    _, document = derive_ask(
        cap, asked, [done(nda, items=item_digests(*items[: agr.MAX_DOCUMENTS]))]
    )
    assert document["streams"]["custody"] == []


@pytest.mark.django_db
def test_dy7920_the_pass_line_counts_the_completed_agreements_left_unproven_as_a_number_only(
    cap, vault
):
    nda, entry = proven_nda(cap, vault)
    asked = advance(cap)
    cap.write_batch(asked)
    cap.write_listing([entry])
    assert "counts" not in cap.run()
    (vault / listed_file(cap, vault)).unlink()
    measure(cap, vault)
    result = cap.run()
    assert result["counts"] == {"custody_mismatch": 1}
    text = json.dumps(result)
    assert str(nda.public_id) not in text and cap.address not in text


@pytest.mark.django_db
def test_dy7923_the_pass_line_counts_an_agreement_with_nothing_stored_apart_from_one_that_does_not_match(
    cap, vault
):
    """The operator reads this line before any publisher runs, so it names both: nothing stored is how an imported agreement
    stays, a stored document that proves nothing is a fault."""
    nda = unproven_nda(cap)
    cap.write_batch(advance(cap))
    cap.write_listing([done(nda, items=item_digests(ITEM))])
    assert cap.run()["counts"] == {"custody_unproven": 1}


def listed_file(cap, vault):
    (name,) = [p.name for p in vault.iterdir() if p.is_file()]
    return name
