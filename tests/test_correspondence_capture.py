"""dy7.9.7: the correspondence source's independent capture producer.

`workflow.onboarding_correspondence_capture` is the second deriver on the custodian kit (`workflow.onboarding_capture`):
a read-only projection of V2's own correspondence records plus the supplier's Sent-folder listing, derived into exactly
the streams `onboarding_sources.qualify` requires of the `correspondence` source for each effect. These tests drive the
real producer into the real publisher (`onboarding_sources.observe`/`run_role`) and the real guard reader, with the
publisher estate of tests/test_onboarding_sources.py, and use synthetic subjects only. Every uncertain, filed, sent or
accepted record is captured truthfully and held; nothing here ever clears one, resends one or marks one.
"""

import ast
import importlib
import itertools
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
    AgreementInstance,
    AgreementRecipient,
    AgreementTemplateVersion,
    AgreementType,
    ProviderObservation,
)
from applications.models import Application, ApplicationEvent
from config import guards, runtime
from correspondence.models import (
    AddressChange,
    ApprovedMessage,
    ApprovedMessageQuestion,
    InboundMessage,
    MessageTemplate,
    MessageTemplateVersion,
    OutboundMessage,
    Question,
)
from provisioning import credential_history, credentials
from provisioning import reveal
from provisioning.models import (
    AddressReservation,
    CredentialSetup,
    ProvisioningRequest,
    WithdrawalConfirmation,
)
from tests.support import ROOT, manage_as_owner
from tests.test_db_roles import connect  # noqa: F401  (fixture)
from tests.test_intake import post
from tests.test_onboarding_sources import _streams, publisher_estate  # noqa: F401
from tests.test_source_role import (
    LISTS,
    NOT_HELD,
    ROLES,
    as_source,
)
from workflow import onboarding_capture as kit
from workflow import onboarding_correspondence_capture as corr
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_capture as command
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction
from workflow.onboarding_identity_capture import CANARY_DIGEST, address_digest

MIGRATION = importlib.import_module(
    "workflow.migrations.0013_capture_correspondence_role_grants"
)
MIGRATION_SIGNING = importlib.import_module(
    "workflow.migrations.0014_capture_correspondence_signing_link_grants"
)
MIGRATION_PHASE = importlib.import_module(
    "workflow.migrations.0015_attempt_refusal_reads_grants"
)


MIGRATION_LATER = importlib.import_module("workflow.migrations.0021_later_link_grants")


def _merged(*grants):
    """Per-table union of the migrations' column grants (0015 adds a column to a table 0013 already granted)."""
    merged = {}
    for columns in grants:
        for table, names in columns.items():
            merged[table] = (
                tuple(sorted({*merged[table], *names})) if table in merged else names
            )
    return merged


# What the role may read: 0013's grants, the signing-link derivation's (0014) the attempt phase (0015) and later links (0021).
GRANTED_COLUMNS = _merged(
    MIGRATION.COLUMNS,
    MIGRATION_SIGNING.COLUMNS,
    MIGRATION_PHASE.COLUMNS,
    MIGRATION_LATER.COLUMNS,
)
DANGLING = 2_000_000_000  # an id no row has: foreign keys are deferred, and these rows are never committed
UNITS = ROOT / "deploy" / "production"
# A frozen value: the producer's own query identity. It changes only when what the projection reads, or a rule that
# changes what a capture says (including the table of what each effect holds on), changes, and then this line is the
# review that says so.
QUERY_SHA256_FROZEN = "8c107a5df445e67e6914b04bdef7346cc2e227c3bf52f9cc161eeeb108175616"
# The message canary every supplier document carries: the digest of the key of one fixed Message-ID.
CANARY_MESSAGE_ID_FROZEN = "  <Canary.Msg+1.Id@Example.TEST>  "
CANARY_MESSAGE_KEY_FROZEN = "Canary.Msg+1.Id@Example.TEST"
MESSAGE_CANARY_FROZEN = (
    "1045dc491ad73df88f965695eee3fa4882646ab6532a72da84376011db25048e"
)

SIGNING_URL = "https://sign.example.test"  # the producer's own configuration of the signing origin
LINK_NOTICE = "agreement_link_nda"
DRAFTS = itertools.count(1)  # a draft reference no row has, one for each staff message
DROP = object()  # a field a test leaves out of a document
NOW_MESSAGE = "<sent-1@example.test>"


def key_digest(address):
    return address_digest(address)


# --- the estate: one real submission, the real batch, the real supplier listing -----------------------------------


def build(estate, tmp_path, client, *, app=None, request=None):
    """The producer's estate for one case: a fresh submission by default, or the caller's own case and request."""
    cfg = estate.configs["correspondence"]
    cfg.update(dataset=corr.DATASET, query_sha256=corr.QUERY_SHA256)
    uid = cfg["capture_uid"]
    # The supplier of the listing is a third identity: neither the producer nor the correspondence publisher.
    supplier = estate.owner + 5000
    inputs = estate.private(tmp_path / "correspondence-inputs", supplier)
    if app is None:
        assert post(client).status_code == 302
        app = Application.objects.get()
        request = cycle._request(PendingAction.objects.get(kind=sources.VERIFY))
    config = {
        "capture_uid": uid,
        "inputs_uid": supplier,
        "publisher_uid": estate.uids["correspondence"],
        "pins": cfg["pins"],
        "captures": cfg["captures"],
        "inputs": inputs,
        "batch_directory": estate.queue,
        "dataset": corr.DATASET,
        "signing_base_url": SIGNING_URL,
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

    def write_listing(entries=None, now=None, **overrides):
        now = int(time.time()) if now is None else now
        rows = (
            [
                {
                    "message": corr.message_digest("<unrelated-1@example.test>"),
                    "recipient": key_digest("unrelated-recipient@example.test"),
                    "date": now - 3600,
                }
            ]
            if entries is None
            else entries
        )
        doc = {
            "version": 2,
            "kind": "sent_listing",
            "canary": CANARY_DIGEST,
            "message_canary": corr.MESSAGE_CANARY_DIGEST,
            "observed_at": now - 10,
            "complete": True,
            "count": len(rows),
            "entries": rows,
            **overrides,
        }
        doc = {k: v for k, v in doc.items() if v is not DROP}
        estate.put(inputs, corr.SENT_FILE, estate.encode(doc), supplier)

    def run(**kwargs):
        estate.reader[0] = uid
        try:
            return kit.run(corr.DERIVER, config, **kwargs)
        finally:
            estate.reader[0] = estate.owner

    def run_with(**changes):
        estate.reader[0] = uid
        try:
            return kit.run(corr.DERIVER, {**config, **changes})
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

    def derive(effect=None, **extra):
        """One pass for the case under `effect`, and the capture it pinned."""
        asked = {**request, **({"effect": effect} if effect else {}), **extra}
        if asked["effect"] in sources.CONTINUATION:
            asked.setdefault(
                "held", False
            )  # a held case is never attested; the capture is what is under test
        if asked["effect"] in (
            sources.QUESTION,
            sources.SERVICE_REPLY,
            sources.WELCOME,
        ):
            asked.setdefault("content", receipts.digest("a content the request names"))
        write_batch(asked)
        if not (inputs / corr.SENT_FILE).exists():
            write_listing()
        result = run()
        assert result["captured"] == 1, result["reasons"]
        return captured()[1]["streams"], asked

    cap.write_batch, cap.write_listing, cap.run = write_batch, write_listing, run
    cap.run_with, cap.pins, cap.captured, cap.derive = run_with, pins, captured, derive
    return cap


@pytest.fixture
def cap(publisher_estate, tmp_path, client, db):  # noqa: F811
    yield build(publisher_estate, tmp_path, client)
    # Some tests insert rows whose parents do not exist (foreign keys are deferred): the transaction is rolled back,
    # never committed, so the end-of-test constraint check is skipped.
    transaction.set_rollback(True)


@pytest.fixture
def committed(publisher_estate, tmp_path, client, privileged_reset):  # noqa: F811
    return build(publisher_estate, tmp_path, client)


# --- records a case can hold --------------------------------------------------------------------------------------


def pending(kind):
    return PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=uuid.uuid4(),
        idempotency_key=f"{kind}:{uuid.uuid4()}",
    )


def approved(cap, kind, *, authority=None, disposition="active", recipient=None):
    authority = authority or ("staff" if kind == "staff_message" else "system_policy")
    return ApprovedMessage.objects.create(
        kind=kind,
        application=cap.app,
        recipient=recipient or cap.app.email,
        template_version_id=None if kind == "staff_message" else DANGLING,
        frozen_subject="Synthetic subject",
        frozen_body="Synthetic body",
        content_sha256=receipts.digest(["content", kind, uuid.uuid4().hex]),
        authorized_by="pending_action:1",
        authority=authority,
        disposition=disposition,
        staff_draft_id=(DANGLING + next(DRAFTS)) if kind == "staff_message" else None,
    )


def question_for(
    cap,
    message,
    *,
    purpose="initial",
    approval="approved",
    status="open",
    number=1,
    owner=None,
):
    question = Question.objects.create(
        application=owner or cap.app,
        text=f"Synthetic question {uuid.uuid4().hex}?",
        origin="staff",
        approval_state=approval,
        approved_by="user:0" if approval == "approved" else "",
        approved_at=None if approval != "approved" else _now(),
        status=status,
        round=number,
    )
    ApprovedMessageQuestion.objects.create(
        approved_message=message, question=question, purpose=purpose
    )
    return question


def _now():
    from django.utils import timezone

    return timezone.now()


def sent(
    cap,
    action="send_verification",
    *,
    message_id=NOW_MESSAGE,
    status="accepted_by_server",
    owner=None,
    recipient=None,
    filed="none",
    message=None,
    accepted=True,
    phase="",
    number=1,
    ledger=None,
    template="synthetic",
):
    return OutboundMessage.objects.create(
        application=owner or cap.app,
        pending_action=ledger or pending(action),
        attempt_number=number,
        template_key=template,
        template_version="1",
        recipient=recipient or cap.app.email,
        message_id=message_id,
        status=status,
        approved_message=message,
        attempt_series=0,
        filed_copy_state=filed,
        rendered_sha256="0" * 64,
        server_accepted_at=_now() if accepted else None,
        protocol_phase_reached=phase,
    )


def credential(cap, *, state="completed", series=0, events=1, kind=None):
    """A mailbox request, its credential series and the delivery events the guard reads (never a secret)."""
    n = uuid.uuid4().hex[:10]
    reservation = AddressReservation.objects.create(
        application=cap.app,
        local_part=f"cred.{n}",
        domain="example.test",
        basis="naming_rule",
    )
    request = ProvisioningRequest.objects.create(
        application=cap.app,
        reservation=reservation,
        method="api",
        quota_mb=1,
        send_limit=1,
        prerequisite_digest="0" * 64,
    )
    setup = CredentialSetup.objects.create(
        request=request,
        series=series,
        recipient=cap.app.email,
        mode="one_time_password",
        state=state,
    )
    for _ in range(events):
        ApplicationEvent.objects.create(
            application=cap.app,
            kind=kind or "provisioning_welcome_password_sent",
            actor_type="system",
            actor_ref="synthetic",
            data={"request": str(request.public_id), "series": series},
        )
    return setup


def link_wording(*, status="approved", synthetic=False, notice=LINK_NOTICE):
    """A version of the NDA signing-link notice above the seeded draft, as the owner would leave it (or a placeholder)."""
    template, _ = MessageTemplate.objects.get_or_create(
        key=notice, defaults={"purpose": "Synthetic", "secret_bearing": True}
    )
    top = (
        template.versions.order_by("-version").values_list("version", flat=True).first()
        or 0
    )
    version = MessageTemplateVersion.objects.create(
        template=template,
        version=top + 1,
        subject="Synthetic subject",
        body_text="Synthetic $display_name, sign at $link.",
        variables=["display_name", "link"],
        secret_bearing=True,
        content_sha256=receipts.digest(["wording", uuid.uuid4().hex]),
        synthetic=synthetic,
    )
    # A version is inserted as a draft and then approved (and later retired) by an update, as the owner's screen does.
    if status != "draft":
        MessageTemplateVersion.objects.filter(pk=version.pk).update(
            status="approved", approved_by="owner:synthetic", approved_at=_now()
        )
    if status == "retired":
        MessageTemplateVersion.objects.filter(pk=version.pk).update(status="retired")
    version.refresh_from_db()
    return version


def agreement(
    cap, kind="nda", *, envelope=None, applicant=None, owner=None, first="applicant"
):
    """An issued agreement instance of the case (or `owner`) with its two recipients, as native issuing leaves it."""
    agreement_type, _ = AgreementType.objects.get_or_create(
        key=kind, defaults={"order": 1 if kind == "nda" else 2}
    )
    template = AgreementTemplateVersion.objects.filter(
        agreement_type=agreement_type, status="approved"
    ).first()
    if template is None:
        template = AgreementTemplateVersion.objects.create(
            agreement_type=agreement_type,
            version=91,
            provider_template_ref="synthetic-template",
            provider_template_number=91,
            recipient_slots={"SIGNER:1": 1, "SIGNER:2": 2},
            pdf_sha256="0" * 64,
        )
        AgreementTemplateVersion.objects.filter(pk=template.pk).update(
            status="approved", approved_by="user:synthetic", approved_at=_now()
        )
    if owner is None:
        # An NDA's link is sent in the agreements stage.
        Application.objects.filter(pk=cap.app.pk).update(stage="agreements")
    instance = AgreementInstance.objects.create(
        application=owner or cap.app,
        agreement_type=agreement_type,
        template_version=template,
        external_key=f"ag_{uuid.uuid4().hex}",
    )  # a new instance starts held and uncreated; the state is set as the issuing services would leave it
    for who, order, email, name in (
        (first, 1, applicant or cap.app.email, "Synthetic Signer"),
        ("staff", 2, "company@example.test", "Synthetic Company"),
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
        issue_status="issued",
        envelope_id=f"env-{uuid.uuid4().hex}" if envelope is None else envelope,
    )
    instance.refresh_from_db()
    return instance


def signing_binding(instance, wording=None, *, origin=SIGNING_URL, **changes):
    """The `provider` binding `onboarding_nda.provider_binding` puts on the request, for the fields this source reads."""
    wording = (
        wording
        or MessageTemplateVersion.objects.filter(
            template__key=LINK_NOTICE, status="approved"
        )
        .order_by("-version")
        .first()
    )
    rows = list(
        instance.recipients.order_by("signing_order").values(
            "who", "role", "signing_order", "required", "email", "name"
        )
    )
    return {
        "envelope": receipts.digest(instance.envelope_id),
        "participants": receipts.digest(rows),
        "signing_origin": receipts.digest(origin.rstrip("/")),
        "wording": {
            "status": "approved",
            "synthetic": False,
            "version": wording.version,
            "sha256": wording.content_sha256,
        },
        **changes,
    }


def link_extra(instance, **changes):
    """What a request for the first signing link of `instance` carries beyond the case's own: its input and binding."""
    return {
        "input": str(instance.public_id),
        "provider": signing_binding(instance, **changes),
        "stage": "agreements",  # the stage the discovery cycle saw the case in
    }


def ready(cap, **kwargs):
    """The owner's approved real wording and an issued NDA of the case: what a first signing link is derived from."""
    wording = link_wording()
    return agreement(cap, **kwargs), wording


def listing_entry(message_id, address, age=100):
    return {
        "message": corr.message_digest(message_id),
        "recipient": key_digest(address),
        "date": int(time.time()) - age,
    }


def ask(cap, effect, **extra):
    asked = {**cap.request, "effect": effect, **extra}
    if effect in sources.CONTINUATION:
        asked.setdefault("held", False)
    if effect == sources.REMINDER:
        asked.setdefault("clarification", receipts.digest("expected prior rounds"))
    if effect in (
        sources.QUESTION,
        sources.REMINDER,
        sources.SERVICE_REPLY,
        sources.WELCOME,
    ):
        asked.setdefault("content", receipts.digest("a content the request names"))
    return asked


def held(cap, effect="send_verification", **extra):
    """The capture is made and pinned (truthfully) and `qualify` refuses it: the publisher holds, always for an expected
    reason (dy7.9.23): this producer refuses what it cannot read, and records what stops the person."""
    streams, asked = cap.derive(effect, **extra)
    document = cap.captured()[1]
    with pytest.raises(sources.Held) as refused:
        sources.qualify("correspondence", asked, document)
    assert refused.value.code in sources.EXPECTED
    return streams


def clear(cap, effect, **extra):
    streams, asked = cap.derive(effect, **extra)
    sources.qualify("correspondence", asked, cap.captured()[1])
    return streams


def publish(cap):
    """The other six sources, then the correspondence publisher and the assembler: the deployed cycle's order."""
    estate, request = cap.estate, cap.request
    now = int(time.time())
    for role in sources.STREAMS:
        if role != "correspondence":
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


# --- the round trip through the real publisher and the guard ------------------------------------------------------


@pytest.mark.django_db
def test_dy797_a_clear_capture_is_accepted_by_the_publisher_and_read_by_the_guard(cap):
    cap.write_batch()
    cap.write_listing()
    result = cap.run()
    assert (result["requested"], result["captured"], result["refused"]) == (1, 1, 0)
    assert result["reasons"] == {} and result["query_sha256"] == corr.QUERY_SHA256
    pin, document = cap.captured()
    assert pin["scope"] == cap.request["scope"] and pin["source"] == "correspondence"
    assert pin["complete"] is True and pin["unknown_intervals"] == []
    assert pin["observed_at"] < pin["expires_at"] <= pin["observed_at"] + 180
    assert document["source"] == "correspondence"
    assert set(document["streams"]) == set(sources.STREAMS["correspondence"])
    assert not any(document["streams"].values())
    assert pin["counts"] == dict.fromkeys(sources.STREAMS["correspondence"], 0)
    results = publish(cap)
    assert {role: r["held"] for role, r in results.items()} == dict.fromkeys(results, 0)
    observed = guard.read_receipt(cap.request["scope"])
    assert receipts.verified(
        observed, cap.request["scope"], sources.VERIFY, time.time()
    )


@pytest.mark.django_db
def test_dy797_a_held_capture_is_published_as_a_hold_and_the_guard_gets_no_receipt(cap):
    sent(cap)  # an earlier accepted verification to the same address
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["captured"] == 1
    results = publish(cap)
    assert results["correspondence"]["held"] == 1
    assert results["assemble"]["held"] == 1
    assert guard.read_receipt(cap.request["scope"]) is None or not receipts.verified(
        guard.read_receipt(cap.request["scope"]),
        cap.request["scope"],
        sources.VERIFY,
        time.time(),
    )


def test_dy797_the_table_names_every_effect_the_source_qualifies():
    # dy7.9.12: the signing link is derived now, so no discovered effect is refused as underivable by name.
    assert set(corr.PASSED) == sources.EFFECTS
    assert not hasattr(corr, "NOT_DERIVED")
    assert corr.PASSED["send_signing_link"] == corr.AFTER_QUESTION
    assert corr.SIGNING in corr.PASSED["send_signing_link"]
    # No effect holds on the purpose that is an ordinary predecessor of its own journey stage.
    assert corr.VERIFICATION not in corr.PASSED[sources.RECEIPT]
    assert corr.VERIFICATION not in corr.PASSED[sources.QUESTION]
    assert corr.SIGNING not in corr.PASSED[sources.ADVANCE]
    assert corr.SIGNING not in corr.PASSED["create_agreement"]
    assert corr.QUESTION in corr.PASSED[sources.QUESTION]
    assert corr.CREDENTIAL in corr.PASSED[sources.VERIFY]
    # The receipt is sent before the verification link by design: it is ordinary history of a verification.
    assert corr.RECEIPT not in corr.PASSED[sources.VERIFY]
    assert corr.VERIFICATION in corr.PASSED[sources.VERIFY]


@pytest.mark.django_db
@pytest.mark.parametrize("effect", sorted(corr.PASSED))
def test_dy797_a_case_with_no_history_is_clear_for_every_effect_with_no_frozen_message(
    cap, effect
):
    """The effects whose contract is "every stream empty" are captured empty and qualify; the ones that bind a frozen
    message or a delivered credential are refused for want of it, never cleared."""
    extra = {
        "credential": {"setup": "synthetic-setup", "series": 0},
        "content": receipts.digest("synthetic-content"),
        "held": False,
    }
    if effect in sources.SIGNING_STEPS:
        # A signer cannot be identified without the instrument and its recipients.
        refused_link(cap, ask(cap, effect, **extra), "not_derivable")
        return
    needs_something = {
        sources.QUESTION,
        sources.REMINDER,
        sources.SERVICE_REPLY,
        sources.ACTIVATE,
        sources.WELCOME,
    }
    cap.write_batch(ask(cap, effect, **extra))
    cap.write_listing()
    assert cap.run()["captured"] == 1
    document = cap.captured()[1]
    assert not any(document["streams"].values())
    if effect in needs_something:
        with pytest.raises(ValueError):
            sources.qualify("correspondence", ask(cap, effect, **extra), document)
    else:
        sources.qualify("correspondence", ask(cap, effect, **extra), document)


# --- the NDA signing link (dy7.9.12) -------------------------------------------------------------------------------


def frozen_link(cap, instance, wording):
    return {
        "case": cap.request["case"],
        "input": str(instance.public_id),
        "envelope": receipts.digest(instance.envelope_id),
        "identities": cap.request["identities"],
        "participants": signing_binding(instance, wording)["participants"],
        "wording": wording.content_sha256,
        "signing_origin": receipts.digest(SIGNING_URL),
        "series": 0,
    }


def refused_link(cap, request, code, listing=True):
    cap.write_batch(request)
    if listing:
        cap.write_listing()
    result = cap.run()
    assert (result["captured"], result["refused"]) == (0, 1), result
    assert result["reasons"] == {code: 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy7912_an_ndas_first_signing_link_is_derived_from_the_records_and_qualifies(
    cap,
):
    instance, wording = ready(cap)
    streams = clear(cap, "send_signing_link", **link_extra(instance))
    assert streams["frozen"] == [frozen_link(cap, instance, wording)]
    assert not any(rows for name, rows in streams.items() if name != "frozen")
    # Digests only: nothing a person could read reaches the capture.
    raw = json.dumps(cap.captured()[1])
    for clear_text in (
        cap.app.email,
        "Synthetic Signer",
        "company@example.test",
        instance.envelope_id,
        SIGNING_URL,
    ):
        assert clear_text not in raw


@pytest.mark.django_db
def test_dy7912_a_signing_origin_with_a_trailing_slash_digests_as_the_binding_does(cap):
    instance, wording = ready(cap)
    cap.config["signing_base_url"] = SIGNING_URL + "/"
    streams = clear(cap, "send_signing_link", **link_extra(instance))
    assert streams["frozen"] == [frozen_link(cap, instance, wording)]


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["missing", "draft", "synthetic", "retired"])
def test_dy7912_wording_that_is_not_approved_real_and_current_is_refused(cap, kind):
    instance = agreement(cap)
    if kind == "draft":
        link_wording(status="draft", synthetic=False)
    elif kind == "synthetic":
        link_wording(synthetic=True)
    elif kind == "retired":
        link_wording(status="retired")
    # The request's binding says approved either way: the refusal is the producer's own reading of the notice.
    claimed = SimpleNamespace(version=9, content_sha256=receipts.digest("claimed"))
    binding = signing_binding(instance, claimed)
    refused_link(
        cap,
        ask(cap, "send_signing_link", input=str(instance.public_id), provider=binding),
        "wording_unapproved",
    )


@pytest.mark.django_db
def test_dy7912_wording_newer_than_the_one_the_request_names_is_a_mismatch_never_a_clear(
    cap,
):
    instance, first = ready(cap)
    extra = link_extra(instance)
    link_wording()  # the owner approved newer wording after the request was built
    refused_link(cap, ask(cap, "send_signing_link", **extra), "binding_mismatch")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field", ["envelope", "participants", "signing_origin", "wording"]
)
def test_dy7912_a_binding_that_differs_from_the_records_is_refused(cap, field):
    instance, _ = ready(cap)
    extra = link_extra(instance)
    other = receipts.digest(["another", field])
    if field == "wording":
        extra["provider"]["wording"]["sha256"] = other
    else:
        extra["provider"][field] = other
    refused_link(cap, ask(cap, "send_signing_link", **extra), "binding_mismatch")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "claim", [{"status": "draft"}, {"synthetic": True}, {"status": "missing"}]
)
def test_dy7912_a_request_whose_wording_is_not_approved_is_refused_even_if_the_records_are(
    cap, claim
):
    instance, _ = ready(cap)
    extra = link_extra(instance)
    extra["provider"]["wording"].update(claim)
    refused_link(cap, ask(cap, "send_signing_link", **extra), "binding_mismatch")


@pytest.mark.django_db
@pytest.mark.parametrize("provider", [DROP, None, "text", {}])
def test_dy7912_a_request_without_a_binding_is_refused(cap, provider):
    instance, _ = ready(cap)
    asked = ask(cap, "send_signing_link", input=str(instance.public_id))
    if provider is not DROP:
        asked["provider"] = provider
    refused_link(cap, asked, "binding_mismatch")


@pytest.mark.django_db
def test_dy7912_without_the_producers_own_signing_origin_the_link_is_refused_and_nothing_else(
    cap,
):
    instance, _ = ready(cap)
    del cap.config["signing_base_url"]
    cap.write_batch(
        ask(cap, "send_signing_link", **link_extra(instance)),
        {
            **ask(cap, "send_receipt"),
            "scope": receipts.digest(["scope", "another request"]),
            "action": cap.request["action"] + 1,
        },
    )
    cap.write_listing()
    result = cap.run()
    # The receipt is derived (a pass commissioned before the key existed keeps serving every other obligation).
    assert (result["captured"], result["refused"]) == (1, 1)
    assert result["reasons"] == {"signing_origin_unconfigured": 1}


@pytest.mark.django_db
def test_dy7912_a_different_signing_origin_in_the_configuration_is_a_mismatch(cap):
    instance, _ = ready(cap)
    cap.config["signing_base_url"] = "https://elsewhere.example.test"
    refused_link(
        cap,
        ask(cap, "send_signing_link", **link_extra(instance)),
        "binding_mismatch",
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "http://sign.example.test",
        "https://sign.example.test/path",
        "https://sign.example.test?x=1",
        "https://user@sign.example.test",
        "https://sign.example.test:99999999",
        "sign.example.test",
        None,
        5,
        ["https://sign.example.test"],
    ],
)
def test_dy7912_a_malformed_signing_origin_refuses_only_the_link_and_never_the_pass(
    cap, value, caplog
):
    instance, _ = ready(cap)
    cap.config["signing_base_url"] = value
    cap.write_batch(
        ask(cap, "send_signing_link", **link_extra(instance)),
        {
            **ask(cap, "send_receipt"),
            "scope": receipts.digest(["scope", "another request"]),
            "action": cap.request["action"] + 1,
        },
    )
    cap.write_listing()
    with caplog.at_level("INFO"):
        result = cap.run()
    # The pass still serves every other obligation: a mistyped origin must never hold an applicant's other step.
    assert (result["captured"], result["refused"]) == (1, 1)
    assert result["reasons"] == {"signing_origin_invalid": 1}
    assert not [
        r
        for r in caplog.records
        if "sign.example" in r.getMessage() or "user@" in r.getMessage()
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("earlier", ["signing_link", "credential", "welcome"])
def test_dy7912_a_link_credential_or_welcome_already_sent_holds_the_link(cap, earlier):
    instance, _ = ready(cap)
    if earlier == "signing_link":
        sent(cap, "send_signing_link", message_id="<link-1@example.test>")
    elif earlier == "credential":
        credential(cap)
    else:
        sent(
            cap,
            "send_message",
            message=approved(cap, "welcome"),
            message_id="<welcome-1@example.test>",
        )
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert streams["frozen"], (
        "the record is derived and truthfully reported; the guard holds"
    )
    assert streams["outbound"] or streams["smtp"]


@pytest.mark.django_db
def test_dy7912_a_link_the_mailbox_sent_that_v2_cannot_place_holds_the_link(cap):
    instance, _ = ready(cap)
    cap.write_listing([listing_entry("<unplaced-1@example.test>", cap.address)])
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"]


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["sending", "unknown", "transport_blocked"])
def test_dy7912_a_link_attempt_left_uncertain_holds_the_link(cap, state):
    instance, _ = ready(cap)
    sent(cap, "send_signing_link", status=state, accepted=False)
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [r["kind"] for r in streams["uncertain"]] == ["signing_link"]


@pytest.mark.django_db
def test_dy7912_a_response_the_applicant_is_owed_holds_the_link(cap):
    instance, _ = ready(cap)
    InboundMessage.objects.create(
        mailbox_ref="synthetic-mailbox",
        original_sha256="3" * 64,
        application=cap.app,
        classification="human",
        status="received",
        trust_decision="trusted",
    )
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [r["kind"] for r in streams["suppression"]] == ["reply_awaiting"]


@pytest.mark.django_db
def test_dy7912_a_withdrawn_case_holds_the_link(cap):
    instance, _ = ready(cap)
    Application.objects.filter(pk=cap.app.pk).update(stage="withdrawn")
    streams = held(cap, "send_signing_link", **link_extra(instance))
    # Withdrawn is also not the stage a link is sent in, so the stage is recorded beside the withdrawal.
    assert sorted(r["kind"] for r in streams["suppression"]) == ["stage", "withdrawn"]


def later_link(cap, *, attempt="accepted", prior_template=LINK_NOTICE):
    from agreements.signing_mail import enqueue_signing_link
    from workflow.onboarding_continuation import history

    nda, _ = ready(cap)
    action = enqueue_signing_link(nda)
    PendingAction.objects.filter(pk=action.pk).update(status="done")
    delivery = sent(
        cap,
        ledger=action,
        template=prior_template,
        status=attempt,
        accepted=attempt == "accepted",
    )
    if attempt == "accepted":
        OutboundMessage.objects.filter(pk=delivery.pk).update(sent_at=_now())
    ApplicationEvent.objects.create(
        application=cap.app,
        kind="agreement_link_sent",
        actor_type="system",
        actor_ref=f"pending_action:{action.pk}",
        data={"instance": str(nda.public_id), "type": "nda", "series": 0, "attempt": 1},
    )
    with transaction.atomic():
        ProviderObservation.objects.create(
            instance=nda,
            application=cap.app,
            source="read",
            envelope_status="COMPLETED",
            identity_match=True,
            recipients_match=True,
            all_required_signed=True,
            content_sha256=receipts.digest("completed"),
        )
        AgreementInstance.objects.filter(pk=nda.pk).update(
            signing_status="signing_complete_verified", custody_status="stored_verified"
        )
    later = agreement(cap, "user_agreement")
    wording = link_wording(notice="agreement_link_user_agreement")
    previous = history(cap.app, exclude=later)
    return (
        later,
        wording,
        link_extra(later, wording=wording, kind="user_agreement", history=previous),
    )


def signing_round(cap, ref, series, *, message_id, attempt=1, fault="", kind="nda"):
    """Independent system events and accepted attempts. An SMTP retry does not change the series."""

    def event(actor, name, **data):
        ApplicationEvent.objects.create(
            application=cap.app,
            kind=name,
            actor_type="system",
            actor_ref=f"pending_action:{actor.pk}",
            data={"instance": ref, **data},
        )

    if series and fault != "no_timer":
        timer = PendingAction.objects.create(
            kind="remind_signing",
            subject_type="application",
            subject_id=cap.app.public_ref,
            input_ref=f"{ref}:{series}",
            idempotency_key=f"remind_signing:{ref}:{series}",
            status="done",
        )
        event(
            timer,
            "signing_reminder_queued",
            n=series,
            send_ref=f"send_signing_link:{ref}:{0 if fault == 'wrong_timer' else series}",
        )
    action = PendingAction.objects.create(
        kind="send_signing_link",
        subject_type="application",
        subject_id=cap.app.public_ref,
        input_ref=ref,
        idempotency_key=f"send_signing_link:{ref}:{series}",
        status="done",
    )
    if fault != "no_event":
        event(
            action,
            "agreement_link_sent",
            type=kind,
            series=True if fault == "boolean" else series,
            attempt=attempt + (fault == "wrong_attempt"),
        )
    if fault == "duplicate":
        event(
            pending("send_signing_link"),
            "agreement_link_sent",
            type=kind,
            series=series,
            attempt=attempt,
        )
    if fault != "no_attempt":
        sent(
            cap,
            ledger=action,
            template="agreement_link_" + kind,
            message_id=message_id,
            number=attempt,
            status="unknown" if fault == "uncertain" else "accepted",
            accepted=fault != "uncertain",
            recipient="stranger@example.test"
            if fault == "wrong_recipient"
            else cap.address,
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fault",
    [
        "",
        "boolean",
        "duplicate",
        "no_event",
        "no_attempt",
        "wrong_attempt",
        "uncertain",
        "wrong_recipient",
        "wrong_timer",
        "no_timer",
        "same_message",
        "unmatched_sent",
    ],
)
def test_dy7117_each_signing_round_needs_its_own_accepted_attempt_and_timer(cap, fault):
    instance, _ = ready(cap)
    ref = str(instance.public_id)
    signing_round(cap, ref, 0, message_id=NOW_MESSAGE)
    second = NOW_MESSAGE if fault == "same_message" else "<reminder-1@example.test>"
    signing_round(cap, ref, 1, message_id=second, attempt=2, fault=fault)
    entries = [
        listing_entry(key, cap.address) for key in dict.fromkeys((NOW_MESSAGE, second))
    ]
    extra = link_extra(instance, series=2)
    if fault == "unmatched_sent":
        cap.write_listing(
            [*entries, listing_entry("<unplaced@example.test>", cap.address)]
        )
        assert held(cap, sources.REMIND_SIGNING, **extra)["sent"]
    elif fault:
        refused_link(cap, ask(cap, sources.REMIND_SIGNING, **extra), "not_derivable")
    else:
        cap.write_listing(entries)
        streams = clear(cap, sources.REMIND_SIGNING, **extra)
        assert streams["frozen"][0]["series"] == 2
        assert not any(rows for name, rows in streams.items() if name != "frozen")


@pytest.mark.django_db
def test_dy7117_a_verified_nda_with_a_reminder_does_not_block_the_user_agreement(cap):
    later, wording, extra = later_link(cap)
    ref = extra["provider"]["history"][0]["instance"]
    signing_round(cap, ref, 1, message_id="<reminder-1@example.test>", attempt=2)
    cap.write_listing(
        [
            listing_entry(key, cap.address)
            for key in (NOW_MESSAGE, "<reminder-1@example.test>")
        ]
    )
    assert clear(cap, "send_signing_link", **extra)["frozen"] == [
        frozen_link(cap, later, wording)
    ]
    signing_round(
        cap,
        str(later.public_id),
        0,
        message_id="<user-agreement@example.test>",
        kind="user_agreement",
    )
    extra["provider"]["series"] = 1
    streams = clear(cap, sources.REMIND_SIGNING, **extra)
    assert streams["frozen"] == [{**frozen_link(cap, later, wording), "series": 1}]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fault", ["", "timer", "actor", "reason", "attempt", "delivery", "receipt", "event"]
)
def test_dy7117_only_a_proven_unused_reminder_can_follow_a_completed_nda(cap, fault):
    from workflow.onboarding_nda import _signing_history

    later, _, extra = later_link(cap)
    history = extra["provider"]["history"]
    ref = history[0]["instance"]
    key = f"send_signing_link:{ref}:1"
    reason = "onboarding_signer_already_signed"
    if fault != "timer":
        timer = PendingAction.objects.create(
            kind="remind_signing",
            subject_type="application",
            subject_id=cap.app.public_ref,
            input_ref=f"{ref}:1",
            idempotency_key=f"remind_signing:{ref}:1",
            status="done",
        )
        ApplicationEvent.objects.create(
            application=cap.app,
            kind="signing_reminder_queued",
            actor_type="system",
            actor_ref=f"pending_action:{timer.pk}",
            data={"instance": ref, "n": 1, "send_ref": key},
        )
    action = PendingAction.objects.create(
        kind="send_signing_link",
        subject_type="application",
        subject_id=cap.app.public_ref,
        input_ref=ref,
        idempotency_key=key,
        status="cancelled",
        attempts=1,
        last_error=reason,
        completed_at=None if fault == "receipt" else _now(),
    )
    if fault != "event":
        ApplicationEvent.objects.create(
            application=cap.app,
            kind="agreement_link_send_skipped",
            actor_type="system",
            actor_ref=f"pending_action:{action.pk + (fault == 'actor')}",
            data={
                "instance": ref,
                "attempt": 1 + (fault == "attempt"),
                "reason": "unresolved" if fault == "reason" else reason,
            },
        )
    if fault == "delivery":
        sent(
            cap,
            ledger=action,
            message_id="<unexpected@example.test>",
            template=LINK_NOTICE,
        )
    cap.write_listing([listing_entry(NOW_MESSAGE, cap.address)])
    if not fault:
        assert _signing_history(cap.app, later, "send_signing_link", 0, history)
        assert clear(cap, "send_signing_link", **extra)["frozen"]
        return
    with pytest.raises(ValueError):
        _signing_history(cap.app, later, "send_signing_link", 0, history)
    if fault in ("timer", "reason", "delivery", "event"):
        refused_link(cap, ask(cap, "send_signing_link", **extra), "not_derivable")


@pytest.mark.django_db
@pytest.mark.parametrize("fault", ["", "missing", "actor", "future", "boolean"])
def test_dy7117_an_immediate_return_must_match_the_round_and_inbound_record(
    cap, monkeypatch, fault
):
    from datetime import timedelta

    from agreements.signing_reminder import RETURNED
    from workflow import business_days
    from workflow.onboarding_nda import _due_round

    instance, _ = ready(cap)
    message = str(uuid.uuid4() if fault == "missing" else inbound(cap).public_id)
    returned = ApplicationEvent.objects.create(
        application=cap.app,
        kind=RETURNED,
        actor_type="system",
        actor_ref="other" if fault == "actor" else f"inbound:{message}",
        data={
            "instance": str(instance.public_id),
            "n": True if fault == "boolean" else 1,
            "message": message,
        },
    )
    now = _now() + timedelta(seconds=5)
    monkeypatch.setattr(business_days, "db_now", lambda: now)
    sent_at = (
        now + timedelta(seconds=1) if fault == "future" else now - timedelta(minutes=1)
    )
    if fault:
        with pytest.raises(ValueError):
            _due_round(instance, 1, sent_at)
    else:
        assert _due_round(instance, 1, sent_at) == ("return", returned.pk)


@pytest.mark.django_db
def test_dy7917_later_link_follows_verified_nda(cap, settings):
    from agreements.signing_mail import enqueue_signing_link
    from workflow.onboarding_nda import provider_binding

    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = SIGNING_URL
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    later, wording, extra = later_link(cap)
    advance = PendingAction.objects.create(
        kind=sources.ADVANCE,
        subject_type="application",
        subject_id=cap.app.public_ref,
        status="done",
        idempotency_key=f"advance:{later.public_id}",
    )
    ApplicationEvent.objects.create(
        application=cap.app,
        kind="agreement_instance_created",
        actor_type="system",
        actor_ref=f"pending_action:{advance.pk}",
        data={"instance": str(later.public_id)},
    )
    action = enqueue_signing_link(later)
    assert enqueue_signing_link(later) is None
    extra["provider"] = provider_binding(
        cap.app, action.kind, action.input_ref, action.pk
    )
    assert extra["provider"] is not None
    cap.write_listing([listing_entry(NOW_MESSAGE, cap.address)])
    streams = clear(cap, action.kind, **extra)
    assert streams["frozen"] == [frozen_link(cap, later, wording)]
    assert not any(rows for name, rows in streams.items() if name != "frozen")
    assert cap.address not in json.dumps(cap.captured()[1])
    sent(
        cap,
        ledger=action,
        template="agreement_link_user_agreement",
        message_id="<link-2@example.test>",
    )
    assert held(cap, action.kind, **extra)["outbound"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "problem",
    [
        "absent",
        "instance",
        "envelope",
        "status",
        "custody",
        "integrity",
        "unmatched_success",
        "wrong_notice",
        "unknown",
        "withdrawal",
    ],
)
def test_dy7917_later_link_holds_on_incomplete_or_conflicting_evidence(cap, problem):
    from correspondence.models import StaffItem

    later, _, extra = later_link(
        cap,
        attempt="unknown" if problem == "unknown" else "accepted",
        prior_template="agreement_link_user_agreement"
        if problem == "wrong_notice"
        else LINK_NOTICE,
    )
    history = extra["provider"]["history"]
    if problem == "unmatched_success":
        ApplicationEvent.objects.create(
            application=cap.app,
            kind="agreement_link_sent",
            actor_type="system",
            actor_ref="pending_action:999999",
            data={
                "instance": str(later.public_id),
                "type": "user_agreement",
                "attempt": 1,
            },
        )
    if problem in ("unmatched_success", "wrong_notice", "unknown"):
        refused_link(cap, ask(cap, "send_signing_link", **extra), "not_derivable")
        return
    if problem == "absent":
        history.clear()
    elif problem == "integrity":
        StaffItem.objects.create(
            application=cap.app,
            reason_code="agreement_integrity_hold",
            dedupe_key="integrity:synthetic",
            status="open",
        )
    elif problem == "withdrawal":
        Application.objects.filter(pk=cap.app.pk).update(stage="withdrawn")
    else:
        history[0][problem] = "wrong"
    streams = held(cap, "send_signing_link", **extra)
    assert streams["suppression"]


@pytest.mark.django_db
def test_dy7917_a_claim_cannot_replace_the_cases_execution_evidence(cap):
    from django.db.utils import ProgrammingError

    agreement(cap)
    with pytest.raises(ProgrammingError, match="D-15"), transaction.atomic():
        agreement(cap, "user_agreement")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "how", ["no_instance", "another_case", "no_envelope", "unparsable"]
)
def test_dy7912_an_instance_that_is_not_the_cases_own_issued_nda_is_not_derivable(
    cap, how
):
    link_wording()
    instance = agreement(cap, envelope="" if how == "no_envelope" else None)
    extra = link_extra(instance)
    if how == "no_instance":
        extra["input"] = str(uuid.uuid4())
    elif how == "unparsable":
        extra["input"] = "not-an-instance"
    elif how == "another_case":
        stranger = Application.objects.create(
            email="stranger@example.test",
            email_key="stranger@example.test",
            display_name="Synthetic Stranger",
        )
        other = agreement(cap, owner=stranger, applicant="stranger@example.test")
        extra = link_extra(other)
    refused_link(cap, ask(cap, "send_signing_link", **extra), "not_derivable")


@pytest.mark.django_db
def test_dy7912_an_applicant_slot_that_is_not_the_cases_address_is_refused(cap):
    link_wording()
    instance = agreement(cap, applicant="someone-else@example.test")
    refused_link(
        cap,
        ask(cap, "send_signing_link", **link_extra(instance)),
        "identity_mismatch",
    )


@pytest.mark.django_db
def test_dy7923_what_is_for_another_address_of_the_same_person_is_a_record_and_no_refusal(
    cap,
):
    """An address the case asked to change to is the person's own, and not the one this step is attested for. Nothing is
    frozen for it, and the capture says why, so the hold is expected. A stranger's address is refused (the test above for a
    link, and `test_dy797_a_message_frozen_for_another_address_is_refused_not_attested`)."""
    elsewhere = "new.address@example.test"
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="New.Address@Example.test",
        state="pending",
        expires_at=_now(),
    )
    link_wording()
    link = link_extra(agreement(cap, applicant=elsewhere))
    message = approved(cap, "question", recipient=elsewhere)
    question_for(cap, message)
    question = {"input": str(message.send_ref), "content": message.content_sha256}
    for effect, extra, state in (
        ("send_signing_link", link, "signer"),
        (sources.QUESTION, question, "message"),
    ):
        streams = held(cap, effect, **extra)
        assert streams["frozen"] == []
        assert streams["suppression"] == [
            {"case": cap.request["case"], "kind": "other_address", "state": state}
        ]


@pytest.mark.django_db
def test_dy7912_an_instance_with_no_applicant_slot_is_not_derivable(cap):
    link_wording()
    instance = agreement(cap, first="staff")
    refused_link(
        cap, ask(cap, "send_signing_link", **link_extra(instance)), "not_derivable"
    )


@pytest.mark.django_db
def test_dy7912_an_erased_subject_is_refused_for_the_link_too(cap):
    instance, _ = ready(cap)
    extra = link_extra(instance)
    erased = Application.objects.create(
        email="erased-link@example.test",
        email_key="erased:00000000-0000-4000-8000-000000000001",
        display_name="Erased Example",
        stage="withdrawn",
    )
    refused_link(
        cap,
        {**ask(cap, "send_signing_link", **extra), "case": str(erased.public_ref)},
        "subject_erased",
    )


# --- the stage, the series and the earlier mail a link must hold on (dy7.9.12 review) ---------------------------------


@pytest.mark.django_db
def test_dy7912_the_agreements_stage_with_the_stage_the_request_saw_is_the_only_one_that_qualifies(
    cap,
):
    instance, _ = ready(cap)
    streams = clear(cap, "send_signing_link", **link_extra(instance))
    assert streams["suppression"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("stage", ["lapsed", "declined", "closed", "active"])
def test_dy7912_a_case_that_should_never_be_sent_a_link_is_held_with_its_stage_recorded(
    cap, stage
):
    instance, _ = ready(cap)
    extra = link_extra(instance)
    Application.objects.filter(pk=cap.app.pk).update(stage=stage)
    # No earlier mail at all: the stage alone holds it, and the capture says which stage.
    for request_stage in ("agreements", stage):
        streams = held(cap, "send_signing_link", **{**extra, "stage": request_stage})
        assert streams["suppression"] == [
            {"case": cap.request["case"], "kind": "stage", "state": stage}
        ]
        assert not any(
            rows
            for name, rows in streams.items()
            if name not in ("frozen", "suppression")
        )


@pytest.mark.django_db
def test_dy7912_a_case_that_moved_since_the_request_was_built_is_held(cap):
    instance, _ = ready(cap)
    extra = {**link_extra(instance), "stage": "admitted"}
    streams = held(cap, "send_signing_link", **extra)
    assert streams["suppression"] == [
        {"case": cap.request["case"], "kind": "stage", "state": "agreements"}
    ]
    # A request that carries no stage at all is no evidence of the stage either.
    streams = held(cap, "send_signing_link", **{**link_extra(instance), "stage": None})
    assert [r["kind"] for r in streams["suppression"]] == ["stage"]


@pytest.mark.django_db
def test_dy7912_only_the_signing_link_is_gated_by_the_stage(cap):
    Application.objects.filter(pk=cap.app.pk).update(stage="closed")
    streams = cap.derive(sources.RECEIPT)[0]
    assert not any(r["kind"] == "stage" for r in streams["suppression"])


@pytest.mark.django_db
def test_dy7912_a_copy_without_an_initial_send_or_timer_has_no_binding(cap, settings):
    """A numbered key alone has no issuing trail or matching native history."""
    from workflow import onboarding_nda

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    instance, _ = ready(cap)
    ref = str(instance.public_id)
    reminder = PendingAction.objects.create(
        kind="send_signing_link",
        subject_type="application",
        subject_id=cap.app.public_ref,
        input_ref=ref,
        idempotency_key=f"send_signing_link:{ref}:1",
    )
    assert not onboarding_nda.first_provider_action(
        instance, "send_signing_link", reminder.pk
    )
    assert (
        onboarding_nda.provider_binding(cap.app, "send_signing_link", ref, reminder.pk)
        is None
    )
    asked = ask(cap, "send_signing_link", input=ref, stage="agreements")
    refused_link(cap, asked, "binding_mismatch")


@pytest.mark.django_db
@pytest.mark.parametrize("sent_on", ["replaced", "live"])
def test_dy7912_a_reissued_nda_is_held_when_a_link_went_out_on_the_earlier_instance(
    cap, sent_on
):
    """A reissue after expiry: the link already sent for the case holds the new instance's first link."""
    link_wording()
    first = agreement(cap)
    sent(cap, "send_signing_link", message_id="<link-expired@example.test>")
    if sent_on == "replaced":
        AgreementInstance.objects.filter(pk=first.pk).update(
            replaced_at=_now(), replacement_reason="integrity_replaced"
        )
        second = agreement(cap)
    else:
        second = first
    streams = held(cap, "send_signing_link", **link_extra(second))
    assert [r["kind"] for r in streams["outbound"]] == ["signing_link"]
    assert streams["frozen"]


@pytest.mark.django_db
@pytest.mark.parametrize("filing", ["pending", "filed", "failed"])
def test_dy7912_a_filed_copy_state_of_an_earlier_link_is_a_record_and_holds(
    cap, filing
):
    instance, _ = ready(cap)
    sent(cap, "send_signing_link", filed=filing, message_id="<link-filed@example.test>")
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [r["state"] for r in streams["filing"]] == [filing]


@pytest.mark.django_db
def test_dy7912_an_earlier_link_that_evidence_settled_is_an_acceptance_and_holds(cap):
    instance, _ = ready(cap)
    message = approved(cap, "question", disposition="accepted_by_evidence")
    sent(
        cap,
        "send_signing_link",
        message=message,
        status="unknown",
        accepted=False,
        message_id="<link-evidence@example.test>",
    )
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [r["kind"] for r in streams["smtp"]] == ["signing_link"]
    assert streams["uncertain"] == []
    assert [r["status"] for r in streams["outbound"]] == ["unknown"]


@pytest.mark.django_db
def test_dy7912_a_link_sent_to_the_same_address_from_another_case_holds(cap):
    instance, _ = ready(cap)
    other = Application.objects.create(
        email="another-case@example.test",
        email_key="another-case@example.test",
        display_name="Other Example",
    )
    sent(
        cap,
        "send_signing_link",
        owner=other,
        recipient=cap.app.email.upper(),
        message_id="<link-other-case@example.test>",
    )
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [(r["kind"], r["own"]) for r in streams["outbound"]] == [
        ("signing_link", False)
    ]


@pytest.mark.django_db
def test_dy7912_a_link_sent_to_an_address_the_case_asked_to_change_to_holds(cap):
    instance, _ = ready(cap)
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="New.Address@Example.test",
        state="pending",
        expires_at=_now(),
    )
    other = Application.objects.create(
        email="elsewhere-case@example.test",
        email_key="elsewhere-case@example.test",
        display_name="Other Example",
    )
    sent(
        cap,
        "send_signing_link",
        owner=other,
        recipient="new.address@example.test",
        message_id="<link-new-address@example.test>",
    )
    cap.write_listing(
        [listing_entry("<outside-link@example.test>", "new.address@example.test")]
    )
    streams = held(cap, "send_signing_link", **link_extra(instance))
    assert [r["kind"] for r in streams["outbound"]] == ["signing_link"]
    assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"]


@pytest.mark.django_db
def test_dy7912_the_derivation_reads_only_and_a_database_error_refuses_the_request(
    cap, monkeypatch
):
    from django.db import DatabaseError

    instance, _ = ready(cap)

    def boom(*args, **kwargs):
        raise DatabaseError("synthetic")

    monkeypatch.setattr(corr.CorrespondenceDeriver, "_signing_link", boom)
    refused_link(
        cap, ask(cap, "send_signing_link", **link_extra(instance)), "not_derivable"
    )


@pytest.mark.django_db
def test_dy7912_the_producer_changes_no_agreement_or_notice_record(cap):
    instance, _ = ready(cap)

    def snapshot():
        return (
            list(AgreementInstance.objects.order_by("pk").values()),
            list(AgreementRecipient.objects.order_by("pk").values()),
            list(MessageTemplateVersion.objects.order_by("pk").values()),
        )

    before = snapshot()
    assert clear(cap, "send_signing_link", **link_extra(instance))["frozen"]
    assert snapshot() == before


@pytest.mark.django_db
def test_dy7912_the_signing_link_qualifies_only_for_the_binding_it_was_derived_for(cap):
    instance, wording = ready(cap)
    streams, asked = cap.derive("send_signing_link", **link_extra(instance))
    document = cap.captured()[1]
    sources.qualify("correspondence", asked, document)
    # The same capture is no evidence for another instance, another envelope or another case's identity.
    for change in (
        {"input": str(uuid.uuid4())},
        {"identities": receipts.digest(["another@example.test"])},
        {"case": str(uuid.uuid4())},
        {"provider": {**asked["provider"], "envelope": receipts.digest("another")}},
        {"provider": {**asked["provider"], "signing_origin": receipts.digest("x")}},
    ):
        with pytest.raises(ValueError):
            sources.qualify("correspondence", {**asked, **change}, document)


# --- the frozen message --------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy797_a_frozen_question_is_bound_by_its_stored_digest_and_qualifies(cap):
    message = approved(cap, "question")
    question_for(cap, message)
    request = ask(
        cap,
        sources.QUESTION,
        input=str(message.send_ref),
        content=message.content_sha256,
    )
    streams = clear(
        cap, sources.QUESTION, **{k: request[k] for k in ("input", "content")}
    )
    assert streams["frozen"] == [
        {
            "case": cap.request["case"],
            "input": str(message.send_ref),
            "content": message.content_sha256,
            "kind": "question",
        }
    ]
    assert not any(rows for name, rows in streams.items() if name != "frozen")


@pytest.mark.django_db
def test_dy797_the_stored_digest_binds_the_frozen_message_never_the_requests_own(cap):
    message = approved(cap, "question")
    question_for(cap, message)
    streams, asked = cap.derive(
        sources.QUESTION,
        input=str(message.send_ref),
        content=receipts.digest("a content the request claims"),
    )
    assert streams["frozen"][0]["content"] == message.content_sha256
    with pytest.raises(ValueError):
        sources.qualify("correspondence", asked, cap.captured()[1])


@pytest.mark.django_db
def test_dy797_a_frozen_staff_reply_and_welcome_qualify_only_when_they_are_what_the_effect_needs(
    cap,
):
    reply = approved(cap, "staff_message")
    streams = clear(
        cap,
        sources.SERVICE_REPLY,
        input=str(reply.send_ref),
        content=reply.content_sha256,
    )
    assert streams["frozen"][0]["kind"] == "staff_message"
    # A reply a person did not approve (not staff authority) is not frozen as one.
    agent = approved(cap, "staff_message", authority="agent")
    streams = held(
        cap,
        sources.SERVICE_REPLY,
        input=str(agent.send_ref),
        content=agent.content_sha256,
    )
    assert streams["frozen"] == []
    # A welcome is the system's: a staff-authority message of that kind is not.
    welcome = approved(cap, "welcome", authority="staff")
    streams = held(
        cap,
        sources.WELCOME,
        input=str(welcome.send_ref),
        content=welcome.content_sha256,
        credential={"setup": "s", "series": 0},
    )
    assert streams["frozen"] == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "not_active",
        "wrong_kind",
        "unknown_reference",
        "not_a_reference",
        "revision_purpose",
        "second_round",
        "question_not_approved",
        "question_answered",
        "another_cases_question",
        "no_question",
    ],
)
def test_dy797_a_frozen_question_that_is_not_the_one_awaiting_dispatch_is_not_frozen(
    cap, fault
):
    other = Application.objects.create(
        email="other-case@example.test",
        email_key="other-case@example.test",
        display_name="Other Example",
    )
    message = approved(cap, "question")
    ref = str(message.send_ref)
    if fault == "missing":
        ref = str(uuid.uuid4())
        question_for(cap, message)
    elif fault == "not_active":
        question_for(cap, message)
        ApprovedMessage.objects.filter(pk=message.pk).update(disposition="superseded")
    elif fault == "wrong_kind":
        message = approved(cap, "reminder")
        ref = str(message.send_ref)
        question_for(cap, message)
    elif fault == "unknown_reference":
        ref = str(uuid.uuid4())
    elif fault == "not_a_reference":
        ref = "not-a-reference"
    elif fault == "revision_purpose":
        question_for(cap, message, purpose="revision")
    elif fault == "second_round":
        question_for(cap, message, number=2)
    elif fault == "question_not_approved":
        question_for(cap, message, approval="proposed")
    elif fault == "question_answered":
        question_for(cap, message, status="satisfied")
    elif fault == "another_cases_question":
        question_for(cap, message, owner=other)
    streams = held(cap, sources.QUESTION, input=ref, content=message.content_sha256)
    assert streams["frozen"] == []


@pytest.mark.django_db
def test_dy797_a_message_frozen_for_another_address_is_refused_not_attested(cap):
    message = approved(cap, "question", recipient="someone-else@example.test")
    question_for(cap, message)
    cap.write_batch(
        ask(cap, sources.QUESTION, input=str(message.send_ref), content="0" * 64)
    )
    cap.write_listing()
    result = cap.run()
    assert result["reasons"] == {"identity_mismatch": 1} and cap.pins() == []


# --- what the case already holds ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy797_an_earlier_accepted_verification_is_every_stream_that_describes_it_and_is_held(
    cap,
):
    attempt = sent(cap, filed="failed")
    streams = held(cap)
    row = {
        "case": cap.request["case"],
        "kind": "verification",
        "message": corr.message_digest(attempt.message_id),
        "own": True,
    }
    assert streams["outbound"] == [{**row, "status": "accepted_by_server"}]
    assert streams["smtp"] == [row]
    # A failed filing is a record and a record holds: it never authorizes a resend.
    assert streams["filing"] == [{**row, "state": "failed"}]
    assert streams["sent"] == [] and streams["uncertain"] == []
    assert streams["frozen"] == [] and streams["suppression"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["sending", "unknown", "transport_blocked"])
def test_dy797_a_send_left_uncertain_is_captured_as_uncertain_and_held(cap, status):
    sent(cap, status=status, accepted=False)
    streams = held(cap)
    assert [r["status"] for r in streams["uncertain"]] == [status]
    assert (
        streams["smtp"] == []
    )  # nothing says the server accepted it; nothing says it did not either


@pytest.mark.django_db
@pytest.mark.parametrize(
    "status", ["rendered", "failed", "rejected_temporary", "rejected_permanent"]
)
def test_dy797_a_send_that_did_not_reach_the_server_is_still_a_record_and_held(
    cap, status
):
    # dy7.9.15: only a definitive refusal of the very message a request names is the retry's own history (see the
    # tests below). This attempt belongs to no frozen message, so even a `rejected_temporary` stays a record and holds.
    sent(cap, status=status, accepted=False, phase="rcpt")
    streams = held(cap)
    assert [r["status"] for r in streams["outbound"]] == [status]
    assert streams["smtp"] == [] and streams["uncertain"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["sending", "unknown", "accepted"])
def test_bbl26_a_copy_of_a_signed_agreement_is_no_earlier_send_of_any_step(cap, status):
    sent(cap, sources.SIGNED_COPY, status=status, accepted=status == "accepted")
    streams = clear(cap, "send_verification")
    assert not any(streams[name] for name in ("outbound", "smtp", "uncertain", "sent"))


# --- dy7.9.15: a definitive refusal of the frozen message is the retry's own history -------------------------------------

KINDS = {
    "question": sources.QUESTION,
    "staff_message": sources.SERVICE_REPLY,
    "welcome": sources.WELCOME,
}


def frozen_for(cap, kind):
    """A live frozen message of `kind` for the case, the effect that binds it and the request fields that name it."""
    message = approved(cap, kind)
    if kind == "question":
        question_for(cap, message)
    return (
        message,
        KINDS[kind],
        {"input": str(message.send_ref), "content": message.content_sha256},
    )


def refusal(cap, message, *, status="rejected_temporary", phase="rcpt", **kw):
    kw.setdefault("message_id", f"<refused-{uuid.uuid4().hex[:8]}@example.test>")
    kw.setdefault(
        "number", OutboundMessage.objects.filter(approved_message=message).count() + 1
    )
    return sent(
        cap,
        "send_staff_message" if message.kind == "staff_message" else "send_message",
        message=message,
        status=status,
        accepted=False,
        phase=phase,
        **kw,
    )


@pytest.mark.django_db
@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize(
    ("status", "phases"),
    [
        ("rejected_temporary", ("rcpt", "data")),
        ("transport_blocked", ("connect", "greeting", "ehlo", "mail")),
    ],
)
def test_dy7915_refused_attempts_of_the_frozen_message_are_not_an_earlier_send(
    cap, kind, status, phases
):
    message, effect, named = frozen_for(cap, kind)
    for phase in phases:
        refusal(cap, message, status=status, phase=phase)
    if kind == "welcome":
        # A welcome also asks for the case's one delivered credential, which this test does not build: read the streams.
        streams, _ = cap.derive(effect, credential={"setup": "s", "series": 0}, **named)
    else:
        streams = clear(cap, effect, **named)
    assert streams["outbound"] == [] and streams["uncertain"] == []
    assert streams["smtp"] == [] and streams["filing"] == [] and streams["sent"] == []
    assert [r["kind"] for r in streams["frozen"]] == [kind]


@pytest.mark.django_db
def test_dy7915_a_refusal_that_a_sent_entry_matches_still_holds_as_sent(cap):
    message, effect, named = frozen_for(cap, "question")
    refused = refusal(cap, message, message_id="<matched-1@example.test>")
    cap.write_listing([listing_entry(refused.message_id, cap.app.email)])
    streams = held(cap, effect, **named)
    assert [r["kind"] for r in streams["sent"]] == ["question"]
    # The attempt is still left out of the two streams a retry owns: the Sent match alone is the hold.
    assert streams["outbound"] == [] and streams["uncertain"] == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("status", "phase", "accepted", "filed", "disposition", "stream"),
    [
        # a 4yz after the end-of-data marker is reconciled, never retried: a record, held
        ("rejected_temporary", "end", False, "none", "active", "outbound"),
        ("rejected_temporary", "", False, "none", "active", "outbound"),
        ("rejected_permanent", "rcpt", False, "none", "active", "outbound"),
        ("unknown", "end", False, "none", "active", "uncertain"),
        ("sending", "", False, "none", "active", "uncertain"),
        ("accepted_by_server", "end", True, "none", "active", "outbound"),
        # accepted or filed despite the refusal status: never the retry's own history
        ("rejected_temporary", "rcpt", True, "none", "active", "outbound"),
        ("rejected_temporary", "rcpt", False, "pending", "active", "outbound"),
        ("rejected_temporary", "rcpt", False, "failed", "active", "outbound"),
        ("transport_blocked", "connect", False, "filed", "active", "uncertain"),
        # a message whose retries ran out (or that a hard block held) is no longer being retried: it holds
        ("rejected_temporary", "rcpt", False, "none", "retries_exhausted", "outbound"),
        (
            "transport_blocked",
            "connect",
            False,
            "none",
            "transport_blocked",
            "uncertain",
        ),
    ],
)
def test_dy7915_every_other_attempt_of_the_frozen_message_still_holds(
    cap, status, phase, accepted, filed, disposition, stream
):
    message = approved(cap, "question")
    question_for(cap, message)
    sent(
        cap,
        "send_message",
        message=message,
        status=status,
        accepted=accepted,
        phase=phase,
        filed=filed,
        message_id="<other-1@example.test>",
    )
    ApprovedMessage.objects.filter(pk=message.pk).update(disposition=disposition)
    streams = held(
        cap,
        sources.QUESTION,
        input=str(message.send_ref),
        content=message.content_sha256,
    )
    assert [r["status"] for r in streams[stream]] == [status]


@pytest.mark.django_db
def test_dy7915_a_refusal_of_another_message_of_the_case_still_holds(cap):
    message, effect, named = frozen_for(cap, "question")
    other = approved(cap, "question")
    refusal(
        cap, other
    )  # the case's other question is an equivalent send, not the retry's own
    streams = held(cap, effect, **named)
    assert [r["status"] for r in streams["outbound"]] == ["rejected_temporary"]


@pytest.mark.django_db
def test_dy7915_a_refusal_next_to_an_unknown_attempt_holds_on_the_unknown_one(cap):
    message, effect, named = frozen_for(cap, "question")
    refusal(cap, message)
    sent(
        cap,
        "send_message",
        message=message,
        status="unknown",
        accepted=False,
        phase="end",
        message_id="<unknown-1@example.test>",
        number=2,
    )
    streams = held(cap, effect, **named)
    assert [r["status"] for r in streams["uncertain"]] == ["unknown"]
    assert [r["status"] for r in streams["outbound"]] == ["unknown"]


@pytest.mark.django_db
def test_dy7915_the_rules_and_the_query_identity_moved_with_the_refusal_rule():
    assert corr.RULES == 13  # dy7.11.4 binds the exact question and prior rounds
    assert (
        "protocol_phase_reached" in corr.READS["correspondence_outboundmessage"]
    )  # granted by workflow 0015
    assert (
        "smtp_reply_code" not in corr.READS["correspondence_outboundmessage"]
    )  # the role still cannot read the reply code
    # The send handler's recheck and the capture's suppression rule name the same withdrawal states, and the three
    # publishers ask the one shared history check, so none of the four can drift from the others.
    from correspondence import outbound

    assert corr.OPEN_WITHDRAWAL == outbound.OPEN_WITHDRAWAL_STATES
    for module in ("question", "journey", "continuation"):
        source = (ROOT / "workflow" / f"onboarding_{module}.py").read_text()
        assert "earlier_exchange(" in source, module


@pytest.mark.django_db
def test_dy797_a_message_in_the_sent_listing_is_captured_even_without_an_acceptance(
    cap,
):
    sent(cap, status="unknown", accepted=False, message_id="<Mixed.Case@Example.TEST>")
    cap.write_listing([listing_entry(" <Mixed.Case@Example.TEST> ", cap.app.email)])
    streams = held(cap)
    assert len(streams["sent"]) == 1 and streams["sent"][0]["kind"] == "verification"
    assert streams["smtp"] == []


@pytest.mark.django_db
def test_dy797_a_sent_entry_v2_cannot_place_holds_every_effect_for_that_address(cap):
    cap.write_listing([listing_entry("<outside-v2@example.test>", cap.app.email)])
    for effect in (sources.VERIFY, sources.ASSESS, sources.ADVANCE):
        streams = held(cap, effect)
        assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"]


@pytest.mark.django_db
def test_dy797_a_repeated_sent_entry_is_one_pair_not_a_refusal(cap):
    entry = listing_entry("<outside-twice@example.test>", cap.app.email)
    cap.write_listing([entry, dict(entry), {**entry, "date": entry["date"] - 5}])
    streams = held(cap)
    assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"]
    assert streams["sent"][0]["date"] == entry["date"]


@pytest.mark.django_db
def test_dy797_a_sent_mail_with_no_usable_message_id_is_listed_and_holds_as_unmatched(
    cap,
):
    """The supplier lists every Sent mail; one with no Message-ID gets an `unkeyed` digest and no record can match it."""
    unkeyed = {
        "message": receipts.digest(["unkeyed", "supplier-entry-7"]),
        "recipient": key_digest(cap.app.email),
        "date": int(time.time()) - 100,
    }
    cap.write_listing([unkeyed])
    streams = held(cap, sources.ASSESS)
    assert [(r["kind"], r["message"]) for r in streams["sent"]] == [
        ("unmatched_sent", unkeyed["message"])
    ]


@pytest.mark.django_db
def test_dy797_an_attempt_with_a_blank_message_id_never_accounts_for_a_supplier_entry_that_has_none(
    cap,
):
    """The unkeyed fallback digest of a blank stored id must not match a supplier entry digested the same way."""
    sent(cap, message_id="")
    blank = {
        "message": receipts.digest(["unkeyed", ""]),
        "recipient": key_digest(cap.app.email),
        "date": int(time.time()) - 100,
    }
    cap.write_listing([blank])
    streams = held(cap)
    assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"]
    assert [r["kind"] for r in streams["outbound"]] == ["verification"]


@pytest.mark.django_db
def test_dy797_a_sent_entry_is_accounted_for_by_message_and_recipient_not_by_the_message_alone(
    cap,
):
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="New.Address@Example.test",
        state="pending",
        expires_at=_now(),
    )
    sent(cap, message_id="<both-1@example.test>")
    cap.write_listing(
        [
            listing_entry("<both-1@example.test>", cap.app.email),
            listing_entry("<both-1@example.test>", "new.address@example.test"),
        ]
    )
    streams = held(cap)
    assert sorted(r["kind"] for r in streams["sent"]) == [
        "unmatched_sent",
        "verification",
    ]


@pytest.mark.django_db
def test_dy797_a_sent_entry_to_an_address_the_case_asked_to_change_to_is_the_same_persons_history(
    cap,
):
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="New.Address@Example.test",
        state="pending",
        expires_at=_now(),
    )
    cap.write_listing(
        [listing_entry("<outside-v2@example.test>", "new.address@example.test")]
    )
    streams = held(cap)
    assert [r["kind"] for r in streams["sent"]] == ["unmatched_sent"]


@pytest.mark.django_db
def test_dy797_a_send_to_the_address_from_another_case_is_found_and_another_persons_is_not(
    cap,
):
    other = Application.objects.create(
        email="not-the-same@example.test",
        email_key="not-the-same@example.test",
        display_name="Other Example",
    )
    # The other case asked to change to this person's address: that is how its mail reaches them.
    AddressChange.objects.create(
        application=other,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address=cap.app.email.upper(),
        state="pending",
        expires_at=_now(),
    )
    stranger = Application.objects.create(
        email="stranger@example.test",
        email_key="stranger@example.test",
        display_name="Stranger Example",
    )
    sent(
        cap,
        owner=other,
        recipient=cap.app.email.upper(),
        message_id="<other-1@example.test>",
    )
    sent(
        cap,
        owner=stranger,
        recipient="stranger@example.test",
        message_id="<other-2@example.test>",
    )
    streams = held(cap)
    assert [r["own"] for r in streams["outbound"]] == [False]
    assert streams["outbound"][0]["message"] == corr.message_digest(
        "<other-1@example.test>"
    )


@pytest.mark.django_db
def test_dy797_mail_this_module_cannot_place_is_uncertain_for_every_effect(cap):
    sent(
        cap, action="send_message"
    )  # no approved message: not a purpose this module knows
    for effect in (sources.VERIFY, sources.SERVICE_REPLY, sources.ASSESS):
        streams = held(cap, effect)
        assert [r["kind"] for r in streams["uncertain"]] == ["unclassified"]


@pytest.mark.django_db
def test_dy797_a_closing_notice_to_the_case_holds_every_effect(cap):
    notice = approved(cap, "decline")
    sent(
        cap,
        action="send_message",
        message=notice,
        message_id="<decline-1@example.test>",
    )
    for effect in (sources.ASSESS, sources.VERIFY, sources.ADVANCE):
        assert [r["kind"] for r in held(cap, effect)["outbound"]] == ["ending"]


@pytest.mark.django_db
def test_dy797_another_cases_closing_notice_is_the_guards_prior_participation_not_a_hold_here(
    cap,
):
    other = Application.objects.create(
        email=cap.app.email,
        email_key=cap.app.email_key,
        display_name="Other Example",
        stage="declined",  # an earlier, closed case of the same person (one open case holds a key)
    )
    notice = ApprovedMessage.objects.create(
        kind="decline",
        application=other,
        recipient=cap.app.email,
        template_version_id=DANGLING,
        content_sha256="1" * 64,
        authorized_by="pending_action:2",
        authority="system_policy",
    )
    sent(
        cap,
        action="send_message",
        message=notice,
        owner=other,
        recipient=cap.app.email,
        message_id="<decline-2@example.test>",
    )
    assert clear(cap, sources.ASSESS)["outbound"] == []


@pytest.mark.django_db
def test_dy797_another_case_with_a_different_key_and_no_address_change_that_wrote_to_the_address_holds(
    cap,
):
    """Found by the recipient alone: the other case holds neither this person's key nor an address change to it, and the
    Sent listing cannot catch the send (it is accounted under the other case's own record)."""
    other = Application.objects.create(
        email="unrelated-key@example.test",
        email_key="unrelated-key@example.test",
        display_name="Other Example",
    )
    sent(
        cap,
        owner=other,
        recipient=cap.app.email.upper(),
        message_id="<recipient-only-1@example.test>",
    )
    cap.write_listing([listing_entry("<recipient-only-1@example.test>", cap.app.email)])
    streams = held(cap)
    assert [(r["kind"], r["own"]) for r in streams["outbound"]] == [
        ("verification", False)
    ]
    assert streams["uncertain"] == [] and streams["sent"][0]["own"] is False


@pytest.mark.django_db
def test_dy797_a_lapse_note_holds_only_while_the_case_is_lapsed_and_a_decline_never_clears(
    cap,
):
    """A reply or a signature reopens a lapsed case by design (`correspondence.lapse`, `agreements.completion`), so the
    notice is no equivalent of the work that follows; a decline is permanent."""
    lapse = approved(cap, "lapse_note")
    sent(
        cap,
        action="send_message",
        message=lapse,
        message_id="<lapse-1@example.test>",
    )
    assert clear(cap, sources.ASSESS)["outbound"] == []  # reopened (or never lapsed)
    Application.objects.filter(pk=cap.app.pk).update(stage="lapsed")
    for effect in (sources.ASSESS, sources.VERIFY, sources.ADVANCE):
        assert [r["kind"] for r in held(cap, effect)["outbound"]] == ["lapse_note"]
    # `close_inactive` moves a lapsed case to closed: a closed case is not reopened and must not read clear.
    for stage in ("closed", "declined", "withdrawn"):
        Application.objects.filter(pk=cap.app.pk).update(stage=stage)
        found = [r["kind"] for r in held(cap, sources.ASSESS)["outbound"]]
        assert found == ["lapse_note"]
    Application.objects.filter(pk=cap.app.pk).update(stage="evidence")  # a reply
    assert clear(cap, sources.ASSESS)["outbound"] == []
    sent(
        cap,
        action="send_message",
        message=approved(cap, "decline"),
        message_id="<decline-9@example.test>",
    )
    for stage, kinds in (
        ("evidence", ["ending"]),
        ("lapsed", ["ending", "lapse_note"]),
        ("declined", ["ending", "lapse_note"]),
    ):
        Application.objects.filter(pk=cap.app.pk).update(stage=stage)
        found = sorted(r["kind"] for r in held(cap, sources.ASSESS)["outbound"])
        assert found == kinds


@pytest.mark.django_db
def test_dy797_an_unknown_attempt_of_a_message_evidence_settled_is_an_acceptance_not_an_uncertainty(
    cap,
):
    """`correspondence.outbound.accept_by_evidence` leaves the attempts `unknown` and settles the message."""
    message = approved(cap, "question", disposition="accepted_by_evidence")
    sent(
        cap,
        action="send_message",
        message=message,
        status="unknown",
        accepted=False,
        message_id="<evidence-1@example.test>",
    )
    streams = held(cap, sources.VERIFY)
    assert [r["kind"] for r in streams["smtp"]] == ["question"]
    assert streams["uncertain"] == []
    assert [r["status"] for r in streams["outbound"]] == ["unknown"]


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["sending", "transport_blocked"])
def test_dy797_only_an_unknown_attempt_is_settled_by_evidence_other_statuses_stay_uncertain(
    cap, status
):
    message = approved(cap, "question", disposition="accepted_by_evidence")
    sent(
        cap,
        action="send_message",
        message=message,
        status=status,
        accepted=False,
        message_id="<evidence-2@example.test>",
    )
    streams = held(cap, sources.VERIFY)
    assert [r["status"] for r in streams["uncertain"]] == [status]
    assert streams["smtp"] == []


@pytest.mark.django_db
def test_dy797_an_ordinary_predecessor_is_history_not_a_hold(cap):
    """The case was sent its verification and its receipt before a question; that is the journey, not a duplicate."""
    sent(cap, "send_verification", message_id="<v-1@example.test>")
    receipt = sent(cap, "send_receipt", message_id="<r-1@example.test>")
    assert receipt
    message = approved(cap, "question")
    question_for(cap, message)
    streams = clear(
        cap,
        sources.QUESTION,
        input=str(message.send_ref),
        content=message.content_sha256,
    )
    assert streams["outbound"] == []
    # ... but each is itself a hold for its own effect; a receipt is not one for the verification (it is sent first).
    assert [r["kind"] for r in held(cap, sources.RECEIPT)["outbound"]] == ["receipt"]
    assert [r["kind"] for r in held(cap, sources.VERIFY)["outbound"]] == [
        "verification"
    ]


@pytest.mark.django_db
def test_dy797_a_receipt_alone_is_not_a_hold_for_the_verification(cap):
    sent(cap, "send_receipt", message_id="<r-only@example.test>")
    assert clear(cap, sources.VERIFY)["outbound"] == []


@pytest.mark.django_db
def test_dy797_an_earlier_question_holds_the_question_and_the_same_content_holds_a_reply(
    cap,
):
    message = approved(cap, "question")
    question_for(cap, message)
    sent(
        cap,
        "send_message",
        message=message,
        message_id="<q-1@example.test>",
    )
    streams = held(
        cap,
        sources.QUESTION,
        input=str(message.send_ref),
        content=message.content_sha256,
    )
    assert [r["kind"] for r in streams["outbound"]] == ["question"]
    reply = approved(cap, "staff_message")
    streams = clear(
        cap,
        sources.SERVICE_REPLY,
        input=str(reply.send_ref),
        content=reply.content_sha256,
    )
    assert streams["outbound"] == []
    sent(
        cap,
        "send_staff_message",
        message=reply,
        message_id="<s-1@example.test>",
    )
    streams = held(
        cap,
        sources.SERVICE_REPLY,
        input=str(reply.send_ref),
        content=reply.content_sha256,
    )
    assert [r["kind"] for r in streams["outbound"]] == ["staff_message"]


# --- credentials ----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("effect", [sources.ACTIVATE, sources.WELCOME])
def test_dy797_the_one_delivered_credential_qualifies_the_activation_and_the_welcome(
    cap, effect
):
    setup = credential(cap)
    extra = {"credential": {"setup": str(setup.public_id), "series": 0}}
    if effect == sources.WELCOME:
        message = approved(cap, "welcome")
        extra.update(input=str(message.send_ref), content=message.content_sha256)
    streams = clear(cap, effect, **extra)
    row = {
        "case": cap.request["case"],
        "setup": str(setup.public_id),
        "series": 0,
        "kind": "credential",
    }
    assert streams["outbound"] == [row] and streams["smtp"] == [row]
    assert (
        streams["sent"] == [] and streams["filing"] == [] and streams["uncertain"] == []
    )


@pytest.mark.django_db
@pytest.mark.parametrize("effect", [sources.ACTIVATE, sources.WELCOME])
def test_dy797_two_credential_deliveries_stay_two_records_and_hold(cap, effect):
    setup = credential(cap, events=2)
    extra = {"credential": {"setup": str(setup.public_id), "series": 0}}
    if effect == sources.WELCOME:
        message = approved(cap, "welcome")
        extra.update(input=str(message.send_ref), content=message.content_sha256)
    streams = held(cap, effect, **extra)
    assert len(streams["outbound"]) == 2


@pytest.mark.django_db
def test_dy797_a_second_series_for_the_same_request_is_a_second_delivery(cap):
    first = credential(cap)
    ApplicationEvent.objects.create(
        application=cap.app,
        kind="provisioning_welcome_password_sent",
        actor_type="system",
        actor_ref="synthetic",
        data={"request": str(first.request.public_id), "series": 1},
    )
    streams = held(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(first.public_id), "series": 0},
    )
    # The second series has no setup row of its own here: a delivery that cannot be tied to its setup is still one.
    assert sorted((r["series"], r["setup"] != "") for r in streams["outbound"]) == [
        (0, True),
        (1, False),
    ]


@pytest.mark.django_db
def test_dy797_an_invitation_event_is_a_delivery(cap):
    setup = credential(cap, kind="provisioning_setup_invited")
    streams = clear(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(setup.public_id), "series": 0},
    )
    assert len(streams["outbound"]) == 1


@pytest.mark.django_db
def test_dy797_a_completion_alone_is_not_a_delivery_and_a_series_nothing_accounts_for_is_held(
    cap,
):
    setup = credential(cap, events=0)
    ApplicationEvent.objects.create(
        application=cap.app,
        kind="provisioning_setup_completed",
        actor_type="system",
        actor_ref="synthetic",
        data={"request": str(setup.request.public_id)},  # the real shape: no series
    )
    streams = held(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(setup.public_id), "series": 0},
    )
    assert streams["outbound"] == []
    # The series is complete with no delivery event of its own: a delivery nothing recorded, held as uncertain.
    # ... and the series-less completion event, which no delivery of its request explains, is a record of its own.
    assert sorted(r["state"] for r in streams["uncertain"]) == [
        "completed",
        "completion_without_delivery",
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "state",
    ["invitation_sending", "invitation_uncertain", "set_pending", "set_uncertain"],
)
def test_dy797_a_credential_series_that_may_have_reached_the_member_is_uncertain(
    cap, state
):
    setup = credential(cap, state=state)
    streams = held(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(setup.public_id), "series": 0},
    )
    assert [r["state"] for r in streams["uncertain"]] == [state]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "effect", [sources.VERIFY, sources.QUESTION, sources.ADVANCE, sources.SERVICE_REPLY]
)
def test_dy797_a_delivered_credential_holds_every_earlier_stage_effect(cap, effect):
    credential(cap)
    streams = held(cap, effect)
    assert [r["kind"] for r in streams["outbound"]] == ["credential"]


@pytest.mark.django_db
def test_dy797_a_credential_with_an_event_that_names_no_setup_is_still_a_delivery(cap):
    ApplicationEvent.objects.create(
        application=cap.app,
        kind="provisioning_welcome_password_sent",
        actor_type="system",
        actor_ref="synthetic",
        data={"request": "not-a-request", "series": "x"},
    )
    streams = held(cap, sources.ADVANCE)
    assert streams["outbound"] == [
        {"case": cap.request["case"], "setup": "", "series": -1, "kind": "credential"}
    ]


@pytest.mark.django_db
def test_dy797_an_earlier_welcome_holds_the_activation_and_the_welcome(cap):
    setup = credential(cap)
    welcome = approved(cap, "welcome")
    sent(cap, "send_message", message=welcome, message_id="<w-1@example.test>")
    extra = {"credential": {"setup": str(setup.public_id), "series": 0}}
    streams = held(cap, sources.ACTIVATE, **extra)
    assert sorted(r["kind"] for r in streams["outbound"]) == ["credential", "welcome"]
    again = approved(cap, "welcome")
    streams = held(
        cap,
        sources.WELCOME,
        input=str(again.send_ref),
        content=again.content_sha256,
        **extra,
    )
    assert "welcome" in [r["kind"] for r in streams["outbound"]]


# --- credential history: the producer classifies like the delivery guard -------------------------------------------

SENT_EVENT = "provisioning_welcome_password_sent"
INVITED_EVENT = "provisioning_setup_invited"
SUPERSEDED_EVENT = "provisioning_setup_superseded"
SAFE_SUPERSEDE_CODES = (
    "login_check_imap_unreachable",
    "login_check_other",
    "password_set_rejected_weak",
    "delivery_hold_before_password",
    "delivery_hold_after_password",
    "operator_reissue_before_dispatch",
)
# What `_supersede_and_reopen` records when a series cannot be trusted any more (`send_uncertain`, `set_uncertain`,
# `set_timed_out`) and an arbitrary unknown one: none is known to precede SMTP.
UNSAFE_SUPERSEDE_CODES = ("send_uncertain", "set_uncertain", "set_timed_out", "unheard")


def S(
    state,
    *,
    series=0,
    mode="one_time_password",
    attempts=0,
    token=False,
    revealed=False,
    events=(),
):
    """One credential series of a history, with the events it has: (kind, extra data[, actor_ref])."""
    return {
        "state": state,
        "series": series,
        "mode": mode,
        "attempts": attempts,
        "token": token,
        "revealed": revealed,
        "events": events,
    }


def build_history(cap, specs, loose=()):
    """One mailbox request with the given series, each with its events, and `loose` events no series explains."""
    n = uuid.uuid4().hex[:10]
    reservation = AddressReservation.objects.create(
        application=cap.app,
        local_part=f"hist.{n}",
        domain="example.test",
        basis="naming_rule",
    )
    request = ProvisioningRequest.objects.create(
        application=cap.app,
        reservation=reservation,
        method="api",
        quota_mb=1,
        send_limit=1,
        prerequisite_digest="0" * 64,
    )
    setups = []
    for spec in specs:
        token = receipts.digest(["token", uuid.uuid4().hex]) if spec["token"] else ""
        setup = CredentialSetup.objects.create(
            request=request,
            series=spec["series"],
            recipient=cap.app.email,
            mode=spec["mode"],
            state=spec["state"],
            token_sha256=token,
            expires_at=_now() if token else None,
            set_attempts=spec["attempts"],
            revealed_at=_now() if spec["revealed"] else None,
        )
        setups.append(setup)
        for kind, extra, *actor in spec["events"]:
            ApplicationEvent.objects.create(
                application=cap.app,
                kind=kind,
                actor_type="system",
                actor_ref=actor[0] if actor else "synthetic",
                data={
                    key: value
                    for key, value in {
                        "request": str(request.public_id),
                        "series": spec["series"],
                        **extra,
                    }.items()
                    if value is not DROP
                },
            )
    for kind, data in loose:
        ApplicationEvent.objects.create(
            application=cap.app,
            kind=kind,
            actor_type="system",
            actor_ref="synthetic",
            data=data,
        )
    return setups


def superseded(code, **kwargs):
    return S("superseded", events=[(SUPERSEDED_EVENT, {"code": code})], **kwargs)


def link(state, *, events=(), **kwargs):
    kwargs.setdefault("token", state in ("invited", "presented", "completed"))
    return S(state, mode="one_time_link", events=events, **kwargs)


OWNER_REISSUE = (
    "provisioning_link_reissued",
    {"code": "lost_reveal", "approval_ref": "approval-1"},
    credential_history.LINK_REISSUE_ACTOR,
)
# name -> (series, events no series explains, whether the delivery guard sees nothing owed, so is clean).
HISTORIES = {
    "no_series": ([], [], True),
    "delivered_and_completed": (
        [S("completed", events=[(SENT_EVENT, {})])],
        [],
        False,
    ),
    "invitation_delivered_and_completed": (
        [S("completed", events=[(INVITED_EVENT, {})])],
        [],
        False,
    ),
    **{
        f"superseded_with_{code}": ([superseded(code)], [], True)
        for code in SAFE_SUPERSEDE_CODES
    },
    **{
        f"superseded_with_{code}": ([superseded(code)], [], False)
        for code in UNSAFE_SUPERSEDE_CODES
    },
    "superseded_with_no_event": ([S("superseded")], [], False),
    "superseded_with_a_safe_and_an_unsafe_event": (
        [
            S(
                "superseded",
                events=[
                    (SUPERSEDED_EVENT, {"code": "delivery_hold_before_password"}),
                    (SUPERSEDED_EVENT, {"code": "send_uncertain"}),
                ],
            )
        ],
        [],
        False,
    ),
    "superseded_with_no_readable_code": (
        [S("superseded", events=[(SUPERSEDED_EVENT, {"code": 7})])],
        [],
        False,
    ),
    "superseded_event_that_is_not_a_document": (
        [],
        [(SUPERSEDED_EVENT, ["not", "a", "document"])],
        False,
    ),
    "unsafe_supersede_event_naming_no_series": (
        [],
        [(SUPERSEDED_EVENT, {"request": "elsewhere", "series": 4, "code": "unheard"})],
        False,
    ),
    "safe_supersede_event_naming_no_series": (
        [],
        [
            (
                SUPERSEDED_EVENT,
                {
                    "request": "elsewhere",
                    "series": 4,
                    "code": "delivery_hold_before_password",
                },
            )
        ],
        True,
    ),
    "supersede_event_with_a_boolean_series": (
        [],
        [(SUPERSEDED_EVENT, {"request": "elsewhere", "series": True, "code": "x"})],
        False,
    ),
    "cancelled_after_a_set_attempt": ([S("cancelled", attempts=1)], [], False),
    "cancelled_with_a_token": ([S("cancelled", token=True)], [], False),
    "cancelled_before_any_attempt": ([S("cancelled")], [], True),
    "cancelled_for_the_missing_template": (
        [
            link(
                "cancelled",
                events=[
                    (
                        "provisioning_welcome_password_refused",
                        {"reason": "no_approved_link_welcome_template"},
                    )
                ],
            )
        ],
        [],
        True,
    ),
    "cancelled_for_the_missing_template_after_an_attempt": (
        [
            link(
                "cancelled",
                attempts=1,
                events=[
                    (
                        "provisioning_welcome_password_refused",
                        {"reason": "no_approved_link_welcome_template"},
                    )
                ],
            )
        ],
        [],
        False,
    ),
    "expired_unopened_link_with_its_event": (
        [
            link(
                "expired",
                events=[(SENT_EVENT, {}), ("provisioning_setup_expired", {})],
            )
        ],
        [],
        True,
    ),
    "expired_unopened_link_without_its_event": (
        [link("expired", events=[(SENT_EVENT, {})])],
        [],
        False,
    ),
    "expired_invitation_that_is_not_a_link": (
        [
            S(
                "expired",
                events=[(INVITED_EVENT, {}), ("provisioning_setup_expired", {})],
            )
        ],
        [],
        False,
    ),
    "lost_reveal_after_the_owner_command": (
        [link("completed", revealed=True, events=[(SENT_EVENT, {}), OWNER_REISSUE])],
        [],
        True,
    ),
    "lost_reveal_with_no_owner_record": (
        [link("completed", revealed=True, events=[(SENT_EVENT, {})])],
        [],
        False,
    ),
    "lost_reveal_recorded_by_anyone_else": (
        [
            link(
                "completed",
                revealed=True,
                events=[
                    (SENT_EVENT, {}),
                    (OWNER_REISSUE[0], OWNER_REISSUE[1], "someone_else"),
                ],
            )
        ],
        [],
        False,
    ),
    "unopenable_sealed_password_closed_by_the_owner_command": (
        [
            link(
                "superseded",
                events=[
                    (SENT_EVENT, {}),
                    (SUPERSEDED_EVENT, {"code": "reveal_decrypt_failed"}),
                    (
                        "provisioning_password_reveal_failed",
                        {"code": "reveal_decrypt_failed"},
                    ),
                ],
            )
        ],
        [],
        True,
    ),
    "unopenable_sealed_password_without_its_failure_event": (
        [
            link(
                "superseded",
                events=[
                    (SENT_EVENT, {}),
                    (SUPERSEDED_EVENT, {"code": "reveal_decrypt_failed"}),
                ],
            )
        ],
        [],
        False,
    ),
    **{
        f"series_left_{state}": ([S(state)], [], False)
        for state in credential_history.UNRESOLVED_STATES
    },
    "series_that_held_a_token_and_failed": (
        [S("invitation_failed", token=True)],
        [],
        False,
    ),
    # The real set-your-own completion names its request and no series (`provisioning.credentials`).
    "invited_and_completed_with_a_series_less_completion": (
        [
            S(
                "completed",
                events=[
                    (INVITED_EVENT, {}),
                    ("provisioning_setup_completed", {"series": DROP}),
                ],
            )
        ],
        [],
        False,
    ),
    "series_less_completion_with_no_delivery_of_its_request": (
        [S("cancelled", events=[("provisioning_setup_completed", {"series": DROP})])],
        [],
        False,
    ),
    "completion_event_no_series_explains": (
        [],
        [("provisioning_setup_completed", {"request": "elsewhere"})],
        False,
    ),
    "delivery_event_no_series_explains": (
        [],
        [(SENT_EVENT, {"request": "elsewhere", "series": 0})],
        False,
    ),
    "a_second_series_after_a_safe_supersede": (
        [
            superseded("login_check_imap_unreachable"),
            S("completed", series=1, events=[(SENT_EVENT, {})]),
        ],
        [],
        False,
    ),
}


def credential_records(streams):
    return streams["outbound"] != [] or streams["uncertain"] != []


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(HISTORIES))
def test_dy797_the_producer_and_the_delivery_guard_agree_over_a_table_of_histories(
    cap, name
):
    """The delivery guard and the capture read one classification (`provisioning.credential_history`): a case the guard
    sees nothing owed on is clean in the capture, and any other case has a credential record in it."""
    series, loose, clean = HISTORIES[name]
    build_history(cap, series, loose)
    application = Application.objects.get(pk=cap.app.pk)
    assert (credentials.delivery_history_problem(application) == "") is clean
    streams = cap.derive(sources.ADVANCE)[0]
    assert credential_records(streams) is not clean


def test_dy797_the_history_classification_names_what_the_provisioning_modules_name():
    """The pure module holds the names its two readers share; none may drift from the module that writes the events."""
    assert set(credential_history.DECRYPT_FAILURES) == {
        reveal.INVALID,
        reveal.FAILED,
        reveal.TOKEN,
    }
    assert credentials.DECRYPT_FAILURES == credential_history.DECRYPT_FAILURES
    assert credentials.REISSUED == credential_history.REISSUED
    assert credentials.LINK_REISSUE_ACTOR == credential_history.LINK_REISSUE_ACTOR
    assert credentials.LOST_REVEAL == credential_history.LOST_REVEAL
    assert credentials.DECRYPT_FAILED == credential_history.DECRYPT_FAILED
    assert credentials.REVEAL_FAILED == credential_history.REVEAL_FAILED
    assert (
        credential_history.BEFORE_SMTP_CODES
    )  # the codes `password_welcome` and the owner command write
    assert credential_history.SYSTEM_ACTOR == "system"


@pytest.mark.django_db
@pytest.mark.parametrize("code", SAFE_SUPERSEDE_CODES + UNSAFE_SUPERSEDE_CODES)
def test_dy797_a_series_superseded_out_of_uncertainty_reads_clean_only_for_a_code_known_to_precede_smtp(
    cap, code
):
    """`_supersede_and_reopen` moves `invitation_uncertain` or `set_uncertain` straight to `superseded` with a supersede
    event and no delivery event: the earlier credential may have reached the member, and the activation and the welcome
    must not read clean for the second series' one delivery."""
    first, second = build_history(
        cap,
        [
            superseded(code),
            S("completed", series=1, events=[(SENT_EVENT, {})]),
        ],
    )
    extra = {"credential": {"setup": str(second.public_id), "series": 1}}
    if code in SAFE_SUPERSEDE_CODES:
        streams = clear(cap, sources.ACTIVATE, **extra)
        assert streams["uncertain"] == []
    else:
        streams = held(cap, sources.ACTIVATE, **extra)
        assert streams["uncertain"] == [
            {
                "case": cap.request["case"],
                "kind": "credential",
                "setup": str(first.public_id),
                "series": 0,
                "state": "superseded",
            }
        ]
        welcome = approved(cap, "welcome")
        held(
            cap,
            sources.WELCOME,
            input=str(welcome.send_ref),
            content=welcome.content_sha256,
            **extra,
        )


@pytest.mark.django_db
def test_dy797_a_series_less_completion_is_explained_by_a_delivery_of_its_request(cap):
    """The real completion event carries `request` and no `series`: with the request's invitation delivered it is one
    delivery, and the activation qualifies; with none it is a completion nothing explains."""
    (setup,) = build_history(
        cap,
        [
            S(
                "completed",
                events=[
                    (INVITED_EVENT, {}),
                    ("provisioning_setup_completed", {"series": DROP}),
                ],
            )
        ],
    )
    streams = clear(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(setup.public_id), "series": 0},
    )
    assert len(streams["outbound"]) == 1 and streams["uncertain"] == []


@pytest.mark.django_db
def test_dy797_a_series_less_completion_nothing_delivered_is_completion_without_delivery(
    cap,
):
    build_history(cap, [], [("provisioning_setup_completed", {"request": "elsewhere"})])
    streams = held(cap, sources.ADVANCE)
    assert [r["state"] for r in streams["uncertain"]] == ["completion_without_delivery"]


@pytest.mark.django_db
def test_dy797_a_cancelled_series_with_a_set_attempt_holds_the_activation(cap):
    first, second = build_history(
        cap,
        [
            S("cancelled", attempts=2),
            S("completed", series=1, events=[(SENT_EVENT, {})]),
        ],
    )
    streams = held(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(second.public_id), "series": 1},
    )
    assert [(r["series"], r["state"]) for r in streams["uncertain"]] == [
        (0, "cancelled")
    ]


@pytest.mark.django_db
def test_dy797_a_link_series_the_guard_lets_a_reissue_follow_does_not_strand_the_next_delivery(
    cap,
):
    """An unopened expiry is the app's own recoverable series: its sent event and row do not count, so the reissue's one
    delivery qualifies the activation, as `open_setup` lets the reissue open."""
    first, second = build_history(
        cap,
        [
            link(
                "expired",
                events=[(SENT_EVENT, {}), ("provisioning_setup_expired", {})],
            ),
            link("completed", series=1, events=[(SENT_EVENT, {})]),
        ],
    )
    streams = clear(
        cap,
        sources.ACTIVATE,
        credential={"setup": str(second.public_id), "series": 1},
    )
    assert [r["series"] for r in streams["outbound"]] == [1]
    assert streams["uncertain"] == []


@pytest.mark.django_db
def test_dy797_an_unplaceable_supersede_event_is_one_credential_record(cap):
    build_history(
        cap, [], [(SUPERSEDED_EVENT, {"request": "x", "series": 0, "code": "y"})]
    )
    streams = held(cap, sources.ADVANCE)
    assert [r["state"] for r in streams["uncertain"]] == ["supersede_unplaceable"]


@pytest.mark.django_db
def test_dy797_the_producer_reads_a_token_only_as_present_or_absent(cap):
    """The hash of a link token reaches the producer as a yes or a no, never as a value."""
    build_history(cap, [S("cancelled", token=True)])
    streams = held(cap, sources.ADVANCE)
    assert [r["state"] for r in streams["uncertain"]] == ["cancelled"]
    assert "token" not in json.dumps(cap.captured()[1])


# --- suppression ---------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_dy797_a_withdrawn_case_is_suppressed(cap):
    Application.objects.filter(pk=cap.app.pk).update(stage="withdrawn")
    streams = held(cap)
    assert streams["suppression"] == [
        {"case": cap.request["case"], "kind": "withdrawn", "state": "stage"}
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["pending", "sent", "used", "uncertain"])
def test_dy797_an_open_withdrawal_request_is_suppression(cap, state):
    WithdrawalConfirmation.objects.create(
        application=cap.app,
        recipient=cap.app.email,
        requested_by="fixture",
        state=state,
    )
    assert [r["kind"] for r in held(cap)["suppression"]] == ["withdrawal_request"]


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["expired", "superseded"])
def test_dy797_an_ended_withdrawal_request_is_not(cap, state):
    WithdrawalConfirmation.objects.create(
        application=cap.app,
        recipient=cap.app.email,
        requested_by="fixture",
        state=state,
    )
    assert clear(cap, sources.VERIFY)["suppression"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["reply_pending", "partially_answered"])
def test_dy797_a_response_outstanding_on_a_question_is_captured_as_suppression(
    cap, status
):
    message = approved(cap, "question")
    question_for(cap, message, status=status)
    streams = held(cap)
    assert streams["suppression"] == [
        {
            "case": cap.request["case"],
            "kind": "question_response_outstanding",
            "state": status,
        }
    ]


def inbound(cap, **fields):
    application = fields.pop("application", cap.app)
    return InboundMessage.objects.create(
        mailbox_ref="synthetic-mailbox",
        original_sha256=uuid.uuid4().hex * 2,
        application=application,
        classification=fields.pop("classification", "human"),
        status=fields.pop("status", "awaiting_processing"),
        trust_decision=fields.pop("trust_decision", ""),
        **fields,
    )


@pytest.mark.django_db
def test_dy797_mail_from_the_person_nobody_has_dealt_with_is_outstanding_like_the_guards_own_rule(
    cap,
):
    """The rule is `onboarding_nda.protected` and `onboarding_continuation._held`: the case's own, a reply to its approved
    message or anything from one of its addresses; received, awaiting processing or an exception; excluding only our own
    copies and automatic mail. Trust is not required."""
    inbound(cap, classification="automatic")
    inbound(cap, classification="own_copy", status="received")
    inbound(cap, status="processed")
    inbound(cap, status="automated_reply")
    other = Application.objects.create(
        email="elsewhere@example.test",
        email_key="elsewhere@example.test",
        display_name="Elsewhere Example",
    )
    inbound(cap, application=other, from_normalized="stranger@example.test")
    assert clear(cap, sources.VERIFY)["suppression"] == []
    inbound(
        cap
    )  # untrusted, unclassified trust: still a message a person has to look at
    assert [r["kind"] for r in held(cap)["suppression"]] == ["reply_awaiting"]


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["received", "awaiting_processing", "exception"])
def test_dy797_an_unmatched_message_from_the_applicants_address_is_outstanding(
    cap, status
):
    """`unmatched_known_applicant`: held as an exception with no application, known only by its sender."""
    inbound(
        cap,
        application=None,
        status=status,
        classification="human",
        from_normalized=cap.app.email_key,
    )
    assert held(cap)["suppression"] == [
        {"case": cap.request["case"], "kind": "reply_awaiting", "state": status}
    ]


@pytest.mark.django_db
def test_dy797_a_reply_filed_against_an_older_closed_case_does_not_hold_the_reapplicants_new_case(
    cap,
):
    """Matched by sender, a reply is this case's only when it is unattached or filed against this case: one filed as
    `application_closed` against an older case of the same address belongs to that case."""
    older = Application.objects.create(
        email=cap.app.email,
        email_key=cap.app.email_key,
        display_name="Older Example",
        stage="closed",
    )
    inbound(
        cap,
        application=older,
        status="exception",
        from_normalized=cap.app.email_key,
    )
    assert clear(cap, sources.VERIFY)["suppression"] == []
    inbound(
        cap,
        application=None,
        status="exception",
        from_normalized=cap.app.email_key,
    )
    assert [r["kind"] for r in held(cap)["suppression"]] == ["reply_awaiting"]
    inbound(cap, status="received", from_normalized=cap.app.email_key)
    assert len(held(cap)["suppression"]) == 2


@pytest.mark.django_db
def test_dy797_a_message_from_an_address_the_case_asked_to_change_to_is_outstanding(
    cap,
):
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="New.Address@Example.test",
        state="pending",
        expires_at=_now(),
    )
    inbound(
        cap,
        application=None,
        status="exception",
        from_normalized="new.address@example.test",
    )
    assert [r["kind"] for r in held(cap)["suppression"]] == ["reply_awaiting"]


@pytest.mark.django_db
def test_dy797_a_reply_to_the_cases_approved_message_is_outstanding(cap):
    message = approved(cap, "question")
    inbound(cap, application=None, approved_message=message)
    assert [r["kind"] for r in held(cap)["suppression"]] == ["reply_awaiting"]


@pytest.mark.django_db
def test_dy797_a_staff_reply_is_not_held_by_the_message_it_answers_but_by_a_withdrawal(
    cap,
):
    """`workflow.onboarding_journey`: the service reply's suppression is withdrawal only."""
    inbound(cap, trust_decision="trusted")
    question_for(cap, approved(cap, "question"), status="reply_pending")
    streams = cap.derive(sources.SERVICE_REPLY)[0]
    assert streams["suppression"] == []
    for effect in (sources.ASSESS, sources.VERIFY):
        kinds = sorted(r["kind"] for r in held(cap, effect)["suppression"])
        assert kinds == ["question_response_outstanding", "reply_awaiting"]
    Application.objects.filter(pk=cap.app.pk).update(stage="withdrawn")
    streams = cap.derive(sources.SERVICE_REPLY)[0]
    assert [r["kind"] for r in streams["suppression"]] == ["withdrawn"]


@pytest.mark.django_db
def test_dy797_an_erased_subject_is_refused_not_attested(cap):
    erased = Application.objects.create(
        email="erased@example.test",
        email_key="erased:00000000-0000-4000-8000-000000000000",
        display_name="Erased Example",
        stage="withdrawn",
    )
    cap.write_listing()
    cap.write_batch({**cap.request, "case": str(erased.public_ref)})
    assert cap.run()["reasons"] == {"subject_erased": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_a_corrupt_key_a_stranger_and_an_unmatched_identity_are_refused(cap):
    corrupt = Application.objects.create(
        email="corrupt@example.test",
        email_key="no-at-sign",
        display_name="Corrupt Example",
    )
    cap.write_listing()
    cap.write_batch({**cap.request, "case": str(corrupt.public_ref)})
    assert cap.run()["reasons"] == {"subject_key_invalid": 1}
    cap.write_batch({**cap.request, "case": str(uuid.uuid4())})
    assert cap.run()["reasons"] == {"subject_unknown": 1}
    cap.write_batch({**cap.request, "case": "not-a-reference"})
    assert cap.run()["reasons"] == {"subject_unknown": 1}
    cap.write_batch({**cap.request, "identities": receipts.digest(["other"])})
    assert cap.run()["reasons"] == {"identity_mismatch": 1}
    assert cap.pins() == []


# --- the producer sends nothing and changes nothing -------------------------------------------------------------------


@pytest.mark.django_db
def test_dy797_a_pass_creates_no_row_queues_nothing_and_resends_nothing(cap):
    sent(cap, filed="failed", status="unknown", accepted=False)
    credential(cap, state="set_uncertain")
    WithdrawalConfirmation.objects.create(
        application=cap.app, recipient=cap.app.email, requested_by="fixture"
    )

    def snapshot():
        return (
            PendingAction.objects.count(),
            list(PendingAction.objects.order_by("id").values_list("id", "status")),
            list(
                OutboundMessage.objects.order_by("id").values_list(
                    "id", "status", "filed_copy_state"
                )
            ),
            ApplicationEvent.objects.count(),
            list(Application.objects.order_by("id").values_list("id", "stage")),
        )

    before = snapshot()
    for effect in sorted(corr.PASSED):
        cap.write_batch(
            ask(cap, effect, credential={"setup": "s", "series": 0}, content="0" * 64)
        )
        cap.write_listing()
        cap.run()
    assert snapshot() == before


def test_dy797_the_deriver_performs_no_provider_call_or_effect():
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
        "outbound",
        "sent_reader",
        "imap",
        "credentials",
        "password_welcome",
    }
    tree = ast.parse(
        (ROOT / "workflow" / "onboarding_correspondence_capture.py").read_text()
    )
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
            imported |= {part for a in node.names for part in a.name.split(".")}
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imported |= set(node.module.split("."))
            imported |= {a.name for a in node.names}
    assert not imported & forbidden, imported & forbidden
    # It never writes through the ORM or a cursor, and never calls a model's save, create, update or delete.
    called = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert not called & {
        "save",
        "create",
        "update",
        "delete",
        "bulk_create",
        "bulk_update",
        "get_or_create",
        "update_or_create",
        "execute",
        "cursor",
        "enqueue",
    }, called
    registry = (ROOT / "workflow" / "effects.py").read_text()
    assert "onboarding_correspondence_capture" not in registry
    # The classification it shares with the delivery guard is pure: no import at all, so no model, ledger or provider.
    pure = ast.parse((ROOT / "provisioning" / "credential_history.py").read_text())
    assert not [
        node
        for node in ast.walk(pure)
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]


# --- the supplier's Sent listing -----------------------------------------------------------------------------------


def drop(name):
    return lambda cap: (cap.inputs / name).unlink()


def put_raw(data):
    return lambda cap: cap.estate.put(cap.inputs, corr.SENT_FILE, data, cap.supplier)


def stale(cap):
    cap.write_listing(observed_at=int(time.time()) - corr.SENT_MAX_AGE - 5)


good = {"message": "a" * 64, "recipient": "b" * 64, "date": 1}
LISTING_FAULTS = {
    "missing": (drop(corr.SENT_FILE), "input_missing"),
    "stale": (stale, "input_stale"),
    "not_json": (put_raw(b"{not json"), "input_malformed"),
    "duplicate_field": (put_raw(b'{"version":1,"version":1}'), "input_malformed"),
    "incomplete": (lambda cap: cap.write_listing(complete=False), "input_malformed"),
    "complete_as_text": (
        lambda cap: cap.write_listing(complete="true"),
        "input_malformed",
    ),
    "count_differs": (lambda cap: cap.write_listing(count=7), "input_malformed"),
    "count_as_bool": (
        lambda cap: cap.write_listing(entries=[], count=False),
        "input_malformed",
    ),
    "future_observation": (
        lambda cap: cap.write_listing(observed_at=int(time.time()) + 3600),
        "input_malformed",
    ),
    "observed_as_text": (
        lambda cap: cap.write_listing(observed_at="now"),
        "input_malformed",
    ),
    "extra_field": (lambda cap: cap.write_listing(verdict="clear"), "input_malformed"),
    "missing_field": (lambda cap: cap.write_listing(count=DROP), "input_malformed"),
    "wrong_kind": (
        lambda cap: cap.write_listing(kind="provider_proof"),
        "input_malformed",
    ),
    "wrong_version": (lambda cap: cap.write_listing(version=3), "input_malformed"),
    "version_boolean": (lambda cap: cap.write_listing(version=True), "input_malformed"),
    "version_float": (lambda cap: cap.write_listing(version=2.0), "input_malformed"),
    "entries_not_a_list": (
        lambda cap: cap.write_listing(entries={}, count=0),
        "input_malformed",
    ),
    "bad_digest": (
        lambda cap: cap.write_listing([{**good, "message": "not a digest"}]),
        "input_malformed",
    ),
    "uppercase_digest": (
        lambda cap: cap.write_listing([{**good, "message": "A" * 64}]),
        "input_malformed",
    ),
    "entry_extra_field": (
        lambda cap: cap.write_listing([{**good, "subject": "x"}]),
        "input_malformed",
    ),
    "entry_missing_field": (
        lambda cap: cap.write_listing([{k: v for k, v in good.items() if k != "date"}]),
        "input_malformed",
    ),
    "date_not_an_integer": (
        lambda cap: cap.write_listing([{**good, "date": "yesterday"}]),
        "input_malformed",
    ),
    "date_zero": (
        lambda cap: cap.write_listing([{**good, "date": 0}]),
        "input_malformed",
    ),
    "date_after_the_observation": (
        lambda cap: cap.write_listing([{**good, "date": int(time.time()) + 3600}]),
        "input_malformed",
    ),
    "address_canary_missing": (
        lambda cap: cap.write_listing(canary=DROP),
        "input_malformed",
    ),
    "address_canary_wrong": (
        lambda cap: cap.write_listing(canary=receipts.digest("other")),
        "input_malformed",
    ),
    "address_canary_digested_as_typed": (
        lambda cap: cap.write_listing(
            canary=receipts.digest("Ｃanary.Ünï+ß@Exämple.TEST")
        ),
        "input_malformed",
    ),
    "message_canary_missing": (
        lambda cap: cap.write_listing(message_canary=DROP),
        "input_malformed",
    ),
    "message_canary_wrong": (
        lambda cap: cap.write_listing(message_canary=receipts.digest("other")),
        "input_malformed",
    ),
    "message_canary_digested_with_brackets": (
        lambda cap: cap.write_listing(
            message_canary=receipts.digest(CANARY_MESSAGE_ID_FROZEN.strip())
        ),
        "input_malformed",
    ),
    "message_canary_digested_raw": (
        lambda cap: cap.write_listing(
            message_canary=receipts.digest(CANARY_MESSAGE_ID_FROZEN)
        ),
        "input_malformed",
    ),
    "message_canary_casefolded": (
        lambda cap: cap.write_listing(
            message_canary=receipts.digest(CANARY_MESSAGE_KEY_FROZEN.casefold())
        ),
        "input_malformed",
    ),
    "message_canary_is_the_address_canary": (
        lambda cap: cap.write_listing(message_canary=CANARY_DIGEST),
        "input_malformed",
    ),
}


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(LISTING_FAULTS))
def test_dy797_a_missing_stale_or_malformed_listing_refuses_every_request_and_writes_no_pin(
    cap, name
):
    fault, code = LISTING_FAULTS[name]
    cap.write_batch()
    cap.write_listing()
    fault(cap)
    result = cap.run()
    assert (result["captured"], result["refused"]) == (0, 1)
    assert result["reasons"] == {code: 1}
    assert cap.pins() == [] and list(cap.cfg["captures"].iterdir()) == []


@pytest.mark.django_db
def test_dy797_a_listing_the_supplier_does_not_own_is_refused(cap):
    cap.write_batch()
    cap.write_listing()
    path = cap.inputs / corr.SENT_FILE
    data = path.read_bytes()
    for other in (cap.uid, cap.estate.owner, cap.estate.uids["correspondence"]):
        cap.estate.put(cap.inputs, corr.SENT_FILE, data, other)
        assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.write_listing()
    path.chmod(0o660)  # group-writable
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    cap.write_listing()
    (cap.inputs / "elsewhere").write_bytes(data)
    path.unlink()
    path.symlink_to("elsewhere")
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_an_inputs_directory_the_producer_owns_is_refused(cap):
    cap.write_batch()
    cap.write_listing()
    cap.estate.mark(cap.inputs, cap.uid)
    cap.estate.mark(cap.inputs / corr.SENT_FILE, cap.uid)
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_an_oversized_listing_is_refused(cap):
    cap.write_batch()
    cap.write_listing()
    cap.estate.put(
        cap.inputs,
        corr.SENT_FILE,
        b'{"entries":[' + b"0," * (kit.INPUT_LIMIT) + b"0]}",
        cap.supplier,
    )
    assert cap.run()["reasons"] == {"input_untrusted": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy7918_an_uncounted_listing_withdraws_the_pin_until_a_new_complete_read(cap):
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["captured"] == 1
    cap.write_listing(version=1)
    assert cap.run()["reasons"] == {"input_malformed": 1}
    assert cap.pins() == []
    cap.write_listing()
    assert cap.run()["captured"] == 1
    assert cap.pins() == [cap.request["scope"] + ".json"]


@pytest.mark.django_db
def test_dy797_a_refusal_withdraws_the_pin_an_earlier_pass_left(cap):
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["captured"] == 1 and cap.pins() == [cap.request["scope"] + ".json"]
    stale(cap)  # the listing has aged out since
    assert cap.run()["reasons"] == {"input_stale": 1}
    assert cap.pins() == []
    # And the publisher, which would have read the old pin, now finds none.
    cap.estate.reader[0] = cap.estate.uids["correspondence"]
    result = sources.run_role("correspondence", cap.estate.configs["correspondence"])
    cap.estate.reader[0] = cap.estate.owner
    assert result["reasons"] == {"held_no_pin": 1}


@pytest.mark.django_db
def test_dy797_a_request_refused_for_its_own_case_leaves_no_pin_while_others_are_captured(
    cap,
):
    cap.write_listing()
    other = {**cap.request, "case": str(uuid.uuid4()), "scope": receipts.digest("x")}
    cap.write_batch(cap.request, other)
    result = cap.run()
    assert (result["captured"], result["refused"]) == (1, 1)
    assert cap.pins() == [cap.request["scope"] + ".json"]
    # The same scope asked again for an identity the case does not have: refused, and the earlier pin goes with it.
    cap.write_batch({**cap.request, "identities": receipts.digest(["another"])})
    assert cap.run()["reasons"] == {"identity_mismatch": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_a_statement_that_really_fails_refuses_only_its_own_request(
    cap, monkeypatch
):
    """Each request is derived in a savepoint of the pass's one transaction: a statement past its timeout refuses that
    request (no pin, an earlier one withdrawn) and the next is still derived on the same connection."""
    other = Application.objects.create(
        email="second@example.test",
        email_key="second@example.test",
        display_name="Second Example",
    )
    second = {
        **cap.request,
        "case": str(other.public_ref),
        "scope": receipts.digest(["scope", "second"]),
        "identities": receipts.digest(["second@example.test"]),
    }
    cap.write_batch(cap.request, second)
    cap.write_listing()
    assert cap.run()["captured"] == 2
    assert len(cap.pins()) == 2
    original = corr.CorrespondenceDeriver._attempts

    def slow(self, app_id, *args, **kwargs):
        if app_id == cap.app.id:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = 100")
                cursor.execute("SELECT pg_sleep(5)")
        return original(self, app_id, *args, **kwargs)

    monkeypatch.setattr(corr.CorrespondenceDeriver, "_attempts", slow)
    result = cap.run()
    assert (result["captured"], result["refused"]) == (1, 1)
    assert result["reasons"] == {"not_derivable": 1}
    assert cap.pins() == [second["scope"] + ".json"]
    # The connection is still usable and the timeout did not outlive the failed request's savepoint.
    assert Application.objects.filter(pk=cap.app.pk).exists()
    with connection.cursor() as cursor:
        cursor.execute("SHOW statement_timeout")
        assert cursor.fetchone()[0] != "100ms"


@pytest.mark.django_db
def test_dy797_a_database_error_while_deriving_refuses_the_request_and_pins_nothing(
    cap, monkeypatch
):
    from django.db import DatabaseError

    def boom(*args, **kwargs):
        raise DatabaseError("synthetic")

    monkeypatch.setattr(corr.CorrespondenceDeriver, "_attempts", boom)
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["reasons"] == {"not_derivable": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_more_attempts_than_the_bound_are_refused_never_truncated(
    cap, monkeypatch
):
    monkeypatch.setattr(corr, "MAX_ROWS", 2)
    for index in range(3):
        sent(cap, message_id=f"<many-{index}@example.test>")
    cap.write_batch()
    cap.write_listing()
    assert cap.run()["reasons"] == {"capture_too_large": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_a_pin_never_outlives_the_listing_it_rests_on(cap):
    cap.write_batch()
    cap.write_listing(
        now=int(time.time()) - 150
    )  # observed 160 s ago of a 180 s allowance
    assert cap.run()["captured"] == 1
    pin, _ = cap.captured()
    # 20 s of the listing's 180 s allowance are left, and the pin ends with them rather than living its own 180 s.
    assert pin["expires_at"] - pin["observed_at"] <= 21


@pytest.mark.django_db
@pytest.mark.parametrize(
    "override",
    [
        {"sent_max_age_seconds": 0},
        {"sent_max_age_seconds": -5},
        {"sent_max_age_seconds": True},
        {"sent_max_age_seconds": 3600.0},
        {"sent_max_age_seconds": "3600"},
        {"sent_max_age_seconds": corr.SENT_MAX_AGE + 1},
        {"sent_max_age_seconds": None},
    ],
)
def test_dy797_configuration_can_only_tighten_the_freshness_bound(cap, override):
    cap.write_batch()
    cap.write_listing()
    cap.estate.put(cap.cfg["pins"], cap.request["scope"] + ".json", b"{}", cap.uid)
    with pytest.raises(ValueError):
        cap.run_with(**override)
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_a_tightened_bound_is_honoured(cap):
    cap.write_batch()
    cap.write_listing()  # observed 10 s ago
    assert cap.run_with(sent_max_age_seconds=60)["captured"] == 1
    pin, _ = cap.captured()
    assert pin["expires_at"] <= pin["observed_at"] + 60
    assert cap.run_with(sent_max_age_seconds=5)["reasons"] == {"input_stale": 1}
    assert cap.pins() == []


@pytest.mark.django_db
def test_dy797_the_configuration_keeps_the_producer_the_publisher_and_the_supplier_apart(
    cap,
):
    cap.write_batch()
    cap.write_listing()
    for changes in (
        {"inputs_uid": cap.uid},
        {"publisher_uid": cap.uid},
        {"inputs_uid": cap.config["publisher_uid"]},
        {"dataset": "identity-projection-1"},
    ):
        cap.estate.put(cap.cfg["pins"], cap.request["scope"] + ".json", b"{}", cap.uid)
        with pytest.raises(ValueError):
            cap.run_with(**changes)
        assert cap.pins() == []


# --- message identity, frozen ----------------------------------------------------------------------------------------


def test_dy797_the_message_id_key_and_its_canary_are_frozen():
    assert corr.CANARY_MESSAGE_ID == CANARY_MESSAGE_ID_FROZEN
    assert corr.message_key(CANARY_MESSAGE_ID_FROZEN) == CANARY_MESSAGE_KEY_FROZEN
    assert corr.MESSAGE_CANARY_DIGEST == MESSAGE_CANARY_FROZEN
    assert MESSAGE_CANARY_FROZEN == receipts.digest(CANARY_MESSAGE_KEY_FROZEN)
    assert MESSAGE_CANARY_FROZEN != CANARY_DIGEST


def test_dy797_a_message_id_is_keyed_once_by_one_rule():
    assert corr.message_key("<a@example.test>") == "a@example.test"
    assert corr.message_key("  <a@example.test>\r\n") == "a@example.test"
    assert corr.message_key("a@example.test") == "a@example.test"
    # The case is kept: a Message-ID is compared exactly.
    assert corr.message_key("<A@Example.Test>") != corr.message_key("<a@example.test>")
    # Only one pair of brackets is removed; a bracket left inside is not a message id. A key is stable under the rule.
    for key in ("a@example.test", "Canary.Msg+1.Id@Example.TEST"):
        assert corr.message_key(key) == key
    for bad in (
        "",
        "   ",
        "<>",
        "<<a@example.test>>",
        "a b@example.test",
        "a\x00@example.test",
        "<a@b>c",
        None,
        7,
        "ä@example.test",
    ):
        with pytest.raises(ValueError):
            corr.message_key(bad)
    with pytest.raises(ValueError):
        corr.message_key("<" + "a" * 1000 + ">")
    assert corr.message_digest("<a@example.test>") == receipts.digest("a@example.test")


def test_dy797_a_stored_id_that_is_not_a_message_id_is_digested_as_stored_never_dropped():
    assert corr._message("<a@example.test>") == corr.message_digest("<a@example.test>")
    assert corr._message("") == receipts.digest(["unkeyed", ""])
    assert corr._message("two words") == receipts.digest(["unkeyed", "two words"])
    assert corr._message("two words") != corr.message_digest("<two@words>")


@pytest.mark.django_db
def test_dy797_a_stored_id_the_supplier_keyed_the_same_way_is_found_in_every_header_form(
    cap,
):
    sent(cap, message_id="<Stored.Id@Example.TEST>", status="unknown", accepted=False)
    for header in (
        "<Stored.Id@Example.TEST>",
        "Stored.Id@Example.TEST",
        " <Stored.Id@Example.TEST> ",
    ):
        cap.write_listing([listing_entry(header, cap.app.email)])
        streams = held(cap)
        assert [r["kind"] for r in streams["sent"]] == ["verification"], header
    # A header of another case is another message: the entry is unplaceable, and held for that reason.
    cap.write_listing([listing_entry("<stored.id@example.test>", cap.app.email)])
    assert [r["kind"] for r in held(cap)["sent"]] == ["unmatched_sent"]


@pytest.mark.django_db
def test_dy797_a_capture_carries_no_address_no_message_id_and_no_text_only_the_case_reference(
    cap,
):
    sent(cap, message_id="<Secret.Id@Example.TEST>", filed="filed")
    cap.write_listing([listing_entry("<Secret.Id@Example.TEST>", cap.app.email)])
    cap.write_batch()
    assert cap.run()["captured"] == 1
    pin, document = cap.captured()
    text = json.dumps([pin, document])
    for value in (
        cap.app.email,
        cap.app.email_key,
        "Secret.Id",
        "example.test",
        "Synthetic",
        cap.app.display_name,
    ):
        assert value not in text, value
    assert not re.search(r"@", text)


# --- the producer's own identity ----------------------------------------------------------------------------------


def test_dy797_the_query_identity_is_stable_and_is_not_the_identity_producers():
    from workflow import onboarding_identity_capture as identity

    assert corr.QUERY_SHA256 == receipts.digest(
        {
            "dataset": corr.DATASET,
            "reads": corr.READS,
            "rules": corr.RULES,
            "passed": {e: sorted(p) for e, p in corr.PASSED.items()},
        }
    )
    assert corr.QUERY_SHA256 == QUERY_SHA256_FROZEN
    assert sources.hex_digest(corr.QUERY_SHA256)
    assert corr.QUERY_SHA256 != identity.QUERY_SHA256
    assert corr.DATASET != identity.DATASET
    assert (
        corr.READS == GRANTED_COLUMNS
    )  # what the projection reads is exactly what the role is granted


def test_dy797_the_query_identity_follows_what_the_producer_reads_and_what_it_holds_on():
    def digest(reads=None, rules=None, passed=None):
        return receipts.digest(
            {
                "dataset": corr.DATASET,
                "reads": reads or corr.READS,
                "rules": rules or corr.RULES,
                "passed": passed or {e: sorted(p) for e, p in corr.PASSED.items()},
            }
        )

    assert digest() == corr.QUERY_SHA256
    assert (
        digest(reads={**corr.READS, "workflow_pendingaction": ("id",)})
        != corr.QUERY_SHA256
    )
    assert digest(rules=corr.RULES + 1) != corr.QUERY_SHA256
    narrower = {e: sorted(p) for e, p in corr.PASSED.items()}
    narrower[sources.VERIFY] = narrower[sources.VERIFY][:-1]
    assert digest(passed=narrower) != corr.QUERY_SHA256


# --- the role ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT frozen_body FROM correspondence_approvedmessage",
        "SELECT frozen_subject FROM correspondence_approvedmessage",
        "SELECT authorized_by FROM correspondence_approvedmessage",
        "SELECT reproducible_inputs FROM correspondence_approvedmessage",
        "SELECT derived_text FROM correspondence_inboundmessage",
        "SELECT from_address FROM correspondence_inboundmessage",
        "SELECT message_id_header FROM correspondence_inboundmessage",
        "SELECT attachments FROM correspondence_inboundmessage",
        "SELECT text FROM correspondence_question",
        "SELECT public_id FROM correspondence_question",
        "SELECT held_message_id FROM correspondence_addresschange",
        "SELECT state FROM correspondence_addresschange",
        "SELECT sent_at FROM correspondence_outboundmessage",
        "SELECT smtp_reply_code FROM correspondence_outboundmessage",
        "SELECT reveal_ciphertext FROM provisioning_credentialsetup",
        "SELECT recipient FROM provisioning_credentialsetup",
        "SELECT set_started_at FROM provisioning_credentialsetup",
        "SELECT expires_at FROM provisioning_credentialsetup",
        "SELECT trust_decision FROM correspondence_inboundmessage",
        "SELECT from_address FROM correspondence_inboundmessage",
        "SELECT token_sha256 FROM provisioning_withdrawalconfirmation",
        "SELECT recipient FROM provisioning_withdrawalconfirmation",
        "SELECT display_name FROM applications_application",
        "SELECT email FROM applications_application",
        "SELECT contact_verified_at FROM applications_application",
        "SELECT occurred_at FROM applications_applicationevent",
        "SELECT status FROM workflow_pendingaction",
        "INSERT INTO correspondence_outboundmessage (application_id) VALUES (1)",
        "UPDATE correspondence_outboundmessage SET status = 'accepted'",
        "UPDATE applications_application SET stage = 'withdrawn'",
        "DELETE FROM correspondence_outboundmessage",
        "SELECT id FROM applications_application FOR UPDATE",
        "SELECT * FROM correspondence_outboundmessage",
        "SELECT count(*) FROM accounts_user",
        "SELECT count(*) FROM django_session",
        "SELECT dedupe_key FROM correspondence_staffitem",
        "SELECT nextval(pg_get_serial_sequence('correspondence_outboundmessage', 'id'))",
    ],
)
def test_dy797_the_capture_role_reads_only_its_columns_and_writes_nothing(
    privileged_reset, statement
):
    conn = privileged_reset.connect("capture_correspondence", autocommit=True)
    # The login defaults to read-only transactions; lift that so the grants alone are shown.
    conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(statement)


def test_dy797_the_capture_role_reads_exactly_its_projection(privileged_reset):
    conn = privileged_reset.connect("capture_correspondence", autocommit=True)
    for table, columns in corr.READS.items():
        projection = ", ".join(connection.ops.quote_name(column) for column in columns)
        conn.execute(f"SELECT {projection} FROM {table}").fetchall()
    assert conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
    with pytest.raises(errors.ReadOnlySqlTransaction):
        conn.execute("DELETE FROM correspondence_outboundmessage WHERE false")


@pytest.mark.django_db
def test_dy797_the_capture_role_holds_select_on_exactly_the_migrations_columns():
    role = ROLES["capture_correspondence"]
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
            " pg_has_role(%s, %s, 'MEMBER'),"
            " (SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s),"
            " (SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid WHERE r.rolname = %s)",
            [
                role,
                ROLES["source"],
                role,
                ROLES["capture_identity"],
                ROLES["capture_identity"],
                role,
                role,
                role,
            ],
        )
        membership = cursor.fetchone()
    readable = {(table, column) for table, column, select, _ in rows if select}
    assert readable == {(t, c) for t, cols in GRANTED_COLUMNS.items() for c in cols}
    assert not any(write for *_, write in rows)
    assert whole_tables == 0 and sequences == 0
    assert attributes == (False, False, False, False, False, False, True)
    assert membership == (False, False, False, 0, 0)
    # Never a message body, a name, an address as typed on the application, a token, a sealed secret or the
    # applicant's own words: identifiers, states, kinds, stored digests and what identifies an earlier send.
    for table, column in (
        ("correspondence_approvedmessage", "frozen_body"),
        ("correspondence_approvedmessage", "frozen_subject"),
        ("correspondence_approvedmessage", "authorized_by"),
        ("correspondence_inboundmessage", "derived_text"),
        ("correspondence_inboundmessage", "from_address"),
        ("correspondence_question", "text"),
        ("provisioning_credentialsetup", "reveal_ciphertext"),
        ("provisioning_credentialsetup", "recipient"),
        ("provisioning_withdrawalconfirmation", "token_sha256"),
        ("applications_application", "display_name"),
        ("applications_application", "email"),
        ("workflow_pendingaction", "status"),
        # dy7.9.12: the signing-link derivation reads digests' inputs, never the wording or the provider's own key.
        ("correspondence_messagetemplateversion", "body_text"),
        ("correspondence_messagetemplateversion", "body_html"),
        ("correspondence_messagetemplateversion", "subject"),
        ("correspondence_messagetemplateversion", "approved_by"),
        ("agreements_agreementinstance", "external_key"),
        ("correspondence_staffitem", "dedupe_key"),
        ("agreements_agreementtemplateversion", "pdf_sha256"),
    ):
        assert (table, column) not in readable


def test_dy797_the_capture_role_cannot_act_as_another_login(privileged_reset):
    conn = privileged_reset.connect("capture_correspondence", autocommit=True)
    for other in ("source", "capture_identity", "owner", "app"):
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f'SET ROLE "{ROLES[other]}"')
    for other in ("source", "capture_identity"):
        login = privileged_reset.connect(other, autocommit=True)
        with pytest.raises(errors.InsufficientPrivilege):
            login.execute(f'SET ROLE "{ROLES["capture_correspondence"]}"')
    assert (
        len(
            {ROLES[k] for k in ("source", "capture_identity", "capture_correspondence")}
        )
        == 3
    )


@pytest.mark.django_db
def test_dy797_the_columns_the_producer_reads_are_exactly_the_columns_the_migration_grants(
    cap,
):
    """Every query of a pass that exercises each table, traced: no column read that is not granted, none granted that is
    not read, and no read through an alias the trace could not see."""
    from django.db import connection as db_connection
    from django.test.utils import CaptureQueriesContext

    message = approved(cap, "question")
    question_for(cap, message)
    sent(cap, message=message, status="sending", accepted=False)
    credential(cap)
    WithdrawalConfirmation.objects.create(
        application=cap.app, recipient=cap.app.email, requested_by="fixture"
    )
    InboundMessage.objects.create(
        mailbox_ref="synthetic-mailbox",
        original_sha256="2" * 64,
        application=cap.app,
        classification="human",
        status="received",
        trust_decision="trusted",
    )
    AddressChange.objects.create(
        application=cap.app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="elsewhere@example.test",
        state="pending",
        expires_at=_now(),
    )
    _, _, extra = later_link(cap)
    cap.write_batch(
        ask(
            cap,
            sources.QUESTION,
            input=str(message.send_ref),
            content=message.content_sha256,
        ),
        {
            **ask(cap, "send_signing_link", **extra),
            "scope": receipts.digest(["scope", "the signing link"]),
            "action": cap.request["action"] + 1,
        },
    )
    cap.write_listing()
    with CaptureQueriesContext(db_connection) as queries:
        assert cap.run()["captured"] == 2
    referenced = set()
    statements = [q["sql"] for q in queries.captured_queries]
    assert statements, "the producer issued no query"
    for sql in statements:
        if re.match(r"\s*(RELEASE )?SAVEPOINT\b", sql, re.I):
            continue  # each request's own savepoint, no table
        assert sql.lstrip().upper().startswith("SELECT"), sql[:40]
        referenced |= set(re.findall(r'"([a-z0-9_]+)"\."([a-z0-9_]+)"', sql))
        if '"token_sha256"' in sql:
            # A link token's hash is read only as present or absent, inside one CASE; it is never a selected column.
            assert (
                sql.count('"token_sha256"') == 1
                and 'CASE WHEN NOT ("provisioning_credentialsetup"."token_sha256" = '
                in sql
            ), sql[:120]
        bare = re.sub(r"'(?:[^']|'')*'", "''", sql)
        # A subquery or a self-join reads through an unquoted alias (T3.column, U0.column) the extraction cannot see.
        assert not re.search(r"\b[A-Z]\d+\b", bare), sql[:80]
        assert not re.search(r'\bAS\s+"?[A-Za-z]\d+', bare), sql[:80]
    granted = {(t, c) for t, cols in GRANTED_COLUMNS.items() for c in cols}
    assert referenced == granted, referenced ^ granted
    assert {(t, c) for t, cols in corr.READS.items() for c in cols} == referenced


@pytest.mark.django_db
def test_dy797_every_table_and_column_the_producer_names_is_selected_not_assumed(cap):
    """The trace above only proves what ran. This one proves every effect's derivation (frozen or not) ran under the
    columns the migration grants, by reading each effect once."""
    from django.db import connection as db_connection
    from django.test.utils import CaptureQueriesContext

    cap.write_listing()
    referenced = set()
    for effect in sorted(corr.PASSED):
        cap.write_batch(
            ask(cap, effect, credential={"setup": "s", "series": 0}, content="0" * 64)
        )
        with CaptureQueriesContext(db_connection) as queries:
            cap.run()
        for q in queries.captured_queries:
            referenced |= set(re.findall(r'"([a-z0-9_]+)"\."([a-z0-9_]+)"', q["sql"]))
    granted = {(t, c) for t, cols in GRANTED_COLUMNS.items() for c in cols}
    assert referenced <= granted, referenced - granted


def test_dy797_provisioning_reads_back_the_capture_role_like_the_other_read_only_roles(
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
    assert (
        provision.DEFAULT_NAMES["capture_correspondence"]
        == ROLES["capture_correspondence"]
    )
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
        name = ROLES["capture_correspondence"]
        admin.execute(f'ALTER ROLE "{name}" RESET default_transaction_read_only')
        try:
            assert provision.check(admin, names, ROLES["owner"], every, every) == [
                f"role {name} does not default to read-only transactions"
            ]
        finally:
            admin.execute(f'ALTER ROLE "{name}" SET default_transaction_read_only = on')


def test_dy797_migrations_0013_to_0015_grant_exactly_their_columns_and_reverse_cleanly(
    connect,
):
    owner = connect("owner", autocommit=True)

    def readable():
        return {
            tuple(row)
            for row in owner.execute(
                "SELECT c.relname, a.attname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
                " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p')"
                " AND has_column_privilege(%s, c.oid, a.attnum, 'SELECT')",
                [ROLES["capture_correspondence"]],
            ).fetchall()
        }

    granted = {(t, c) for t, cols in GRANTED_COLUMNS.items() for c in cols}
    first = {(t, c) for t, cols in MIGRATION.COLUMNS.items() for c in cols}
    second = first | {
        (t, c) for t, cols in MIGRATION_SIGNING.COLUMNS.items() for c in cols
    }
    assert not set(MIGRATION.COLUMNS) & set(MIGRATION_SIGNING.COLUMNS)
    # 0015 adds one column to a table 0013 granted, and nothing 0013 or 0014 granted.
    assert (
        MIGRATION_PHASE.COLUMNS
        == {"correspondence_outboundmessage": ("protocol_phase_reached",)}
    )  # the reply code is not among them: a test above holds that the role cannot read it
    assert (
        not {(t, c) for t, cols in MIGRATION_PHASE.COLUMNS.items() for c in cols}
        & second
    )
    assert readable() == granted
    try:
        manage_as_owner("migrate", "workflow", "0020", "--verbosity", "0")
        assert readable() == granted - {
            (t, c) for t, cols in MIGRATION_LATER.COLUMNS.items() for c in cols
        }
        # 0015 reverses to exactly 0014's grants, 0014 to 0013's (the signing-link reads only), and 0013 to nothing.
        manage_as_owner("migrate", "workflow", "0014", "--verbosity", "0")
        assert readable() == second
        manage_as_owner("migrate", "workflow", "0013", "--verbosity", "0")
        assert readable() == first
        manage_as_owner("migrate", "workflow", "0012", "--verbosity", "0")
        assert readable() == set()
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert readable() == granted


@pytest.mark.django_db
def test_dy797_migrations_0013_to_0015_refuse_when_the_capture_role_is_missing(
    settings,
):
    settings.CATALYST_DB_ROLES = {
        **ROLES,
        "capture_correspondence": "catalyst_no_such_capture_role",
    }

    class Editor:  # the role check reads only the connection, before any grant is issued
        connection = connection

    with pytest.raises(RuntimeError, match="does not exist"):
        MIGRATION.forward(None, Editor)
    with pytest.raises(RuntimeError, match="does not exist"):
        MIGRATION_SIGNING.forward(None, Editor)
    with pytest.raises(RuntimeError, match="does not exist"):
        MIGRATION_PHASE.forward(None, Editor)
    with pytest.raises(RuntimeError, match="does not exist"):
        MIGRATION_LATER.forward(None, Editor)


# --- process role, login and secrets ---------------------------------------------------------------------------------


def test_dy797_each_producer_is_bound_to_its_own_login_and_process_role(
    privileged_reset, settings, tmp_path
):
    missing = str(tmp_path / "never-read.json")
    for other in ("source", "app", "fetcher", "capture_identity"):
        with (
            as_source(settings, role_key=other, process_role="capture_correspondence"),
            pytest.raises(CommandError, match="not the correspondence capture role"),
        ):
            call_command(
                "catalyst_onboarding_capture", "correspondence", "--config", missing
            )
    # The identity producer's login is refused for this dataset, and this login for the identity dataset.
    with (
        as_source(
            settings, role_key="capture_correspondence", process_role="capture_identity"
        ),
        pytest.raises(CommandError, match="not the identity capture role"),
    ):
        call_command("catalyst_onboarding_capture", "identity", "--config", missing)
    with (
        as_source(settings, role_key="capture_correspondence", process_role=""),
        pytest.raises(
            CommandError, match="only as CATALYST_PROCESS_ROLE=capture_correspondence"
        ),
    ):
        call_command(
            "catalyst_onboarding_capture", "correspondence", "--config", missing
        )
    with (
        as_source(
            settings,
            role_key="capture_correspondence",
            process_role="capture_identity",
        ),
        pytest.raises(
            CommandError, match="only as CATALYST_PROCESS_ROLE=capture_correspondence"
        ),
    ):
        call_command(
            "catalyst_onboarding_capture", "correspondence", "--config", missing
        )
    with (
        as_source(settings, role_key="capture_correspondence", process_role="source"),
        pytest.raises(CommandError, match="not the source role"),
    ):
        call_command("catalyst_onboarding_cycle", "django_history", "--config", missing)
    with (
        as_source(
            settings,
            role_key="capture_correspondence",
            process_role="capture_correspondence",
        ),
        pytest.raises(
            CommandError,
            match="worker may not run as CATALYST_PROCESS_ROLE=capture_correspondence",
        ),
    ):
        call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    for kind in ("web", "worker", "reconcile", "capture_identity"):
        assert guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_correspondence"), kind
        ) == [
            f"the {kind} process may not run as CATALYST_PROCESS_ROLE=capture_correspondence"
        ] + (
            [
                "the identity capture producer runs only as CATALYST_PROCESS_ROLE=capture_identity"
            ]
            if kind == "capture_identity"
            else []
        )
    assert (
        guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="capture_correspondence"),
            "management",
        )
        == []
    )
    assert guards.process_role_problems(
        SimpleNamespace(CATALYST_PROCESS_ROLE="worker"), "capture_correspondence"
    ) == [
        "the correspondence capture producer runs only as CATALYST_PROCESS_ROLE=capture_correspondence"
    ]
    assert "capture_correspondence" in runtime.ENFORCED_KINDS
    assert "capture_correspondence" in runtime.CAPTURE_KINDS
    assert set(guards.CAPTURE_ROLES) == set(runtime.CAPTURE_KINDS)


def test_dy797_the_capture_producer_holds_no_secret_it_does_not_need(settings):
    settings.CATALYST_PROCESS_ROLE = "capture_correspondence"
    for name, empty in NOT_HELD.items():
        setattr(settings, name, empty)
    assert guards.source_secret_problems(settings) == []
    for name, empty in NOT_HELD.items():
        setattr(
            settings, name, ["synthetic-held"] if name in LISTS else "synthetic-held"
        )
        assert guards.source_secret_problems(settings) == [
            f"{name} may not be given to the correspondence capture producer (dy7.9.3)"
        ]
        setattr(settings, name, empty)
    for name in sorted(NOT_HELD)[:2]:
        setattr(settings, name, "synthetic-held")
        assert any(
            f"{name} may not be given to the correspondence capture producer" in problem
            for problem in guards.all_problems(settings, {})
        )
        setattr(settings, name, "")
    assert "capture_correspondence" in guards.TWENTY_TOKEN_DENIED_ROLES
    assert "capture_correspondence" in guards.CUSTODY_KEY_DENIED_ROLES
    settings.CATALYST_PROCESS_ROLE = "capture_correspondence"
    settings.CATALYST_CUSTODY_WRAPPING_KEY = "ab" * 32
    assert any(
        "may not be given to the capture_correspondence process" in p
        for p in guards.custody_key_problems(settings, "management")
    )


def test_dy797_the_role_is_declared_wherever_the_identity_role_is():
    """A role the settings declare that a check or a drill forgot is a role nobody read back: every declaration site
    names both capture roles."""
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
        assert "capture_identity" in text or "capture-identity" in text, site
        assert "capture_correspondence" in text or "capture-correspondence" in text, (
            site
        )
    rehearsal = (ROOT / "scripts" / "rollout_rehearsal.py").read_text()
    assert "database_capture_correspondence_role_missing_before_the_fence" in rehearsal
    assert "capture_correspondence_role_has_no_grants" in rehearsal
    check = (UNITS / "check-rollout").read_text()
    assert '"capture_correspondence": "capture_role_grants_differ"' in check


# --- the real command, as the real login ---------------------------------------------------------------------------


def _command_conf(cap, tmp_path):
    conf_dir = cap.estate.private(tmp_path / "capture-config", cap.estate.owner)
    conf = {k: str(v) if hasattr(v, "is_dir") else v for k, v in cap.config.items()}
    cap.estate.put(
        conf_dir,
        "correspondence-capture.json",
        cap.estate.encode(conf),
        cap.estate.owner,
    )
    return str(conf_dir / "correspondence-capture.json")


def _call(cap, settings, conf, out):
    cap.estate.reader[0] = cap.uid
    try:
        with as_source(
            settings,
            role_key="capture_correspondence",
            process_role="capture_correspondence",
        ):
            call_command(
                "catalyst_onboarding_capture",
                "correspondence",
                "--config",
                conf,
                stdout=out,
            )
            assert runtime.process_kind() == "capture_correspondence"
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_user")
                assert cursor.fetchone()[0] == ROLES["capture_correspondence"]
    finally:
        cap.estate.reader[0] = cap.estate.owner


def test_dy797_the_command_captures_for_the_batch_as_its_own_read_only_login(
    committed, settings, tmp_path
):
    """Every column the projection reads is granted: a denied read would make the request not derivable."""
    cap = committed
    assert "correspondence" in command.DERIVERS
    attempt = OutboundMessage.objects.create(
        application=cap.app,
        pending_action=pending("send_verification"),
        attempt_number=1,
        template_key="synthetic",
        template_version="1",
        recipient=cap.app.email,
        message_id="<committed-1@example.test>",
        status="accepted_by_server",
        attempt_series=0,
        filed_copy_state="failed",
        rendered_sha256="0" * 64,
        server_accepted_at=_now(),
    )
    assert attempt.pk
    cap.write_batch()
    cap.write_listing([listing_entry("<committed-1@example.test>", cap.app.email)])
    out = StringIO()
    _call(cap, settings, _command_conf(cap, tmp_path), out)
    result = json.loads(out.getvalue())
    assert (result["captured"], result["refused"], result["reasons"]) == (1, 0, {})
    assert out.getvalue().count("@") == 0 and cap.address not in out.getvalue()
    _, document = cap.captured()
    streams = document["streams"]
    assert [r["kind"] for r in streams["outbound"]] == ["verification"]
    assert len(streams["sent"]) == 1 and [r["state"] for r in streams["filing"]] == [
        "failed"
    ]


@pytest.mark.parametrize("round_", ["initial", "later", "reminder"])
def test_dy7912_the_command_derives_the_signing_link_as_its_own_read_only_login(
    committed, settings, tmp_path, round_
):
    """The agreement and notice columns the derivation reads are granted to the login: a denied read would refuse the
    request as not derivable."""
    cap = committed
    effect = "send_signing_link"
    if round_ == "later":
        instance, _, extra = later_link(cap)
    else:
        instance, _ = ready(cap)
        extra = link_extra(instance)
        if round_ == "reminder":
            effect = sources.REMIND_SIGNING
            signing_round(cap, str(instance.public_id), 0, message_id=NOW_MESSAGE)
            extra["provider"]["series"] = 1
    request = ask(cap, effect, **extra)
    cap.write_batch(request)
    cap.write_listing()
    out = StringIO()
    _call(cap, settings, _command_conf(cap, tmp_path), out)
    result = json.loads(out.getvalue())
    assert (result["captured"], result["refused"], result["reasons"]) == (1, 0, {})
    for clear_text in (cap.address, instance.envelope_id, "Synthetic Signer", "@"):
        assert clear_text not in out.getvalue()
    sources.qualify("correspondence", request, cap.captured()[1])


def test_dy797_the_command_exits_non_zero_and_prints_codes_when_the_listing_is_missing(
    committed, settings, tmp_path
):
    cap = committed
    cap.write_batch()
    cap.write_listing()
    (cap.inputs / corr.SENT_FILE).unlink()
    out = StringIO()
    with pytest.raises(CommandError, match="refused"):
        _call(cap, settings, _command_conf(cap, tmp_path), out)
    assert json.loads(out.getvalue())["reasons"] == {"input_missing": 1}
    assert cap.pins() == []


def test_dy797_every_request_is_derived_from_one_repeatable_read_snapshot(
    committed, settings, tmp_path, privileged_reset, monkeypatch, client
):
    cap = committed
    assert post(client, email="second.case@example.test").status_code == 302
    second_action = PendingAction.objects.filter(kind=sources.VERIFY).order_by("id")[1]
    second = cycle._request(second_action)
    cap.write_batch(cap.request, second)
    cap.write_listing()
    seen, committed_once = {}, []

    class Observing:
        source, dataset, query_sha256 = (
            corr.DERIVER.source,
            corr.DERIVER.dataset,
            corr.DERIVER.query_sha256,
        )

        def check_config(self, config):
            corr.DERIVER.check_config(config)

        def prepare(self, config, now):
            return corr.DERIVER.prepare(config, now)

        def derive(self, state, request, now):
            out = corr.DERIVER.derive(state, request, now)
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
                # A second connection commits a withdrawal of the second case between the two derivations.
                other = privileged_reset.connect("owner", autocommit=True)
                other.execute(
                    "UPDATE applications_application SET stage = 'withdrawn' WHERE public_ref = %s",
                    [second["case"]],
                )
            return out

    monkeypatch.setattr(command, "DERIVERS", {"correspondence": Observing()})
    conf = _command_conf(cap, tmp_path)
    _call(cap, settings, conf, StringIO())
    assert committed_once == [cap.request["case"]]
    assert seen == {
        "transaction_isolation": "repeatable read",
        "transaction_read_only": "on",
        "statement_timeout": "3s",
        "lock_timeout": "2s",
    }
    # The withdrawal committed between the two derivations is not in the second case's capture ...
    _, document = cap.captured(second["scope"])
    assert document["streams"]["suppression"] == []
    # ... though it is committed: the next pass (a new snapshot) sees it and holds the case.
    cap.write_batch(cap.request, second)
    _call(cap, settings, conf, StringIO())
    _, document = cap.captured(second["scope"])
    assert [r["kind"] for r in document["streams"]["suppression"]] == ["withdrawn"]


# --- the deployed units ---------------------------------------------------------------------------------------------


def _unit_lines(path):
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


DROP_IN = (
    UNITS / "catalyst-onboarding-capture@correspondence.service.d" / "capture-role.conf"
)


def test_dy797_the_host_unit_runs_the_producer_as_the_custodian_with_its_own_login():
    lines = _unit_lines(DROP_IN)
    assert lines[0] == "[Service]"
    assert "User=catalyst-cust-correspondence" in lines
    assert "Group=catalyst-capture-correspondence" in lines
    assert "Environment=CATALYST_PROCESS_ROLE=capture_correspondence" in lines
    assert f"Environment=CATALYST_DB_USER={ROLES['capture_correspondence']}" in lines
    credentials = sorted(
        line.split("=", 1)[1].split(":", 1)[0]
        for line in lines
        if line.startswith("LoadCredential=")
    )
    assert credentials == ["db_password", "secret_key"]
    assert (
        "LoadCredential=db_password:/etc/catalyst/onboarding-source/secrets/capture_correspondence_password"
        in lines
    )
    # Never another login's password, and never a literal secret.
    assert not any(
        "source_password" in line or "capture_identity" in line for line in lines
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
        "/srv/catalyst/onboarding-capture/correspondence/pins",
        "/srv/catalyst/onboarding-capture/correspondence/captures",
    }
    readonly = {
        path
        for line in lines
        if line.startswith("BindReadOnlyPaths=")
        for path in line.split("=", 1)[1].split()
    }
    assert readonly == {
        "/srv/catalyst/onboarding-capture/correspondence/inputs",
        "/var/lib/catalyst/onboarding-history/batch",
    }
    assert (
        "TemporaryFileSystem=/srv/catalyst/onboarding-capture:ro /var/lib/catalyst/onboarding-history:ro"
        in lines
    )
    # No mailbox secret: the producer reads the supplier's listing and never opens a mail connection.
    assert (
        "UnsetEnvironment=CATALYST_DB_PASSWORD CATALYST_MAIL_PASSWORD CATALYST_VERIFICATION_KEY"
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


def test_dy797_the_two_producers_share_a_template_and_nothing_else():
    other = _unit_lines(
        UNITS / "catalyst-onboarding-capture@identity.service.d" / "capture-role.conf"
    )
    mine = _unit_lines(DROP_IN)
    own = {line for line in mine if "correspondence" in line}
    theirs = {line for line in other if "identity" in line}
    assert own and theirs and not own & theirs
    assert not any("correspondence" in line for line in other)
    assert not any(re.search(r"\bidentity\b", line) for line in mine)
    launcher = (UNITS / "onboarding-capture-role").read_text()
    assert "catalyst_onboarding_capture correspondence" in launcher
    assert "catalyst_onboarding_capture identity" in launcher and "exit 2" in launcher
    assert "correspondence-capture.json" in launcher
    assert os.access(UNITS / "onboarding-capture-role", os.X_OK)
    for role in sources.STREAMS:
        publisher = _unit_lines(
            UNITS / f"catalyst-onboarding-source@{role}.service.d" / "source-role.conf"
        )
        assert "User=catalyst-cust-correspondence" not in publisher
    publisher = _unit_lines(
        UNITS
        / "catalyst-onboarding-source@correspondence.service.d"
        / "source-role.conf"
    )
    assert "User=catalyst-source-correspondence" in publisher
    assert any("catalyst-capture-correspondence" in line for line in publisher)


def test_dy797_the_cycle_starts_both_producers_together_after_discovery_and_before_the_publishers():
    script = (UNITS / "onboarding-source-cycle").read_text()
    discover = script.index("catalyst-onboarding-source@discover.service")
    produce = script.index("for producer in identity correspondence")
    waited = script.index('wait "${pair#*:}" ||')
    publishers = script.index("for role in")
    assert discover < produce < waited < publishers
    assert (
        'systemctl start "catalyst-onboarding-capture@${producer}.service" &' in script
    )
    assert 'pids="$pids ${producer}:$!"' in script
    # A refusal never stops the cycle: the assembler still runs, and either producer's failure is the cycle's status.
    assert "set -eu" in script and 'wait "${pair#*:}" ||' in script
    assert "A producer failure does not stop the other units" in script
    assert "still reports failure" in script
    assert "catalyst-onboarding-source@assemble.service || status=1" in script


def _timeout(name):
    text = (UNITS / name).read_text()
    return int(re.search(r"^TimeoutStartSec=(\d+)s$", text, re.M)[1])


def test_dy797_two_producers_fit_the_cycles_own_timeout_only_because_they_run_together():
    producer = _timeout("catalyst-onboarding-capture@.service")
    unit = _timeout("catalyst-onboarding-source@.service")
    cycle_total = _timeout("catalyst-onboarding-source-cycle.service")
    producers = 6
    # Concurrent: the slower producer counts once, 12 + 20 + 7 x 12 + 12 = 128 of 135 seconds.
    # One publisher for each name in the script's own `for role in` list (the six capture-backed sources and django_history).
    publishers = len(
        re.search(
            r"^for role in (.+)$",
            (UNITS / "onboarding-source-cycle").read_text(),
            re.M,
        )[1].split()
    )
    assert publishers == len(sources.STREAMS) + 1
    assert unit + producer + publishers * unit + unit <= cycle_total
    assert unit + producer + publishers * unit + unit == 128
    # One after the other they would take 228 seconds and not fit: the arithmetic the script's loop exists for.
    assert unit + producers * producer + publishers * unit + unit == 228
    assert unit + producers * producer + publishers * unit + unit > cycle_total
    template = (UNITS / "catalyst-onboarding-capture@.service").read_text()
    assert "concurrently" in template and "228" in template


def run_cycle(tmp_path, failing):
    """The deployed cycle script, run for real with a `systemctl` that logs each unit's start and end in order."""
    import subprocess

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    stub = bin_dir / "systemctl"
    stub.write_text(
        "#!/bin/sh\n"
        f'echo "begin $2" >> {calls}\n'
        'case "$2" in\n'
        "  *capture@identity.service) sleep 0.3 ;;\n"
        "  *capture@correspondence.service) sleep 0.6 ;;\n"
        "  *capture@agreements.service) sleep 0.8 ;;\n"
        "esac\n"
        f'echo "end $2" >> {calls}\n'
        + (
            f'[ "$2" = "catalyst-onboarding-capture@{failing}.service" ] && exit 1\n'
            if failing
            else ""
        )
        + "exit 0\n"
    )
    stub.chmod(0o755)
    done = subprocess.run(
        ["/bin/sh", str(UNITS / "onboarding-source-cycle")],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done, calls.read_text().splitlines()


@pytest.mark.parametrize("failing", ["identity", "correspondence", "agreements", None])
def test_dy797_the_cycle_waits_for_both_producers_before_any_publisher_and_names_a_failing_one(
    tmp_path, failing
):
    done, calls = run_cycle(tmp_path, failing)
    publishers = [
        i
        for i, line in enumerate(calls)
        if line.startswith("begin catalyst-onboarding-source@")
        and "@discover" not in line
        and "@assemble" not in line
    ]
    assert len(publishers) == len(
        re.search(
            r"^for role in (.+)$", (UNITS / "onboarding-source-cycle").read_text(), re.M
        )[1].split()
    )
    started = {
        c: calls.index(f"begin catalyst-onboarding-capture@{c}.service")
        for c in ("identity", "correspondence", "agreements")
    }
    ended = {
        c: calls.index(f"end catalyst-onboarding-capture@{c}.service")
        for c in ("identity", "correspondence", "agreements")
    }
    # Discovery is the first unit of the cycle; the Sent-listing supplier (dy7.9.13) is started beside it, so which of the two
    # logs first is not ordered (tests/test_sent_supplier.py pins the supplier's own place).
    assert [c for c in calls if "catalyst-onboarding-supply@" not in c][0] == (
        "begin catalyst-onboarding-source@discover.service"
    )
    assert max(started.values()) < min(
        ended.values()
    )  # started together, not one after the other
    assert max(ended.values()) < min(
        publishers
    )  # both ended before the first publisher started
    # The assembler still ran, last, whether or not a producer failed.
    assert calls[-1] == "end catalyst-onboarding-source@assemble.service"
    if failing is None:
        assert done.returncode == 0 and done.stderr == ""
    else:
        assert done.returncode == 1
        assert f"the {failing} capture producer failed" in done.stderr
        for other in {"identity", "correspondence", "agreements"} - {failing}:
            assert f"the {other} capture producer failed" not in done.stderr


def test_dy797_every_denial_list_in_the_guards_refuses_every_capture_role():
    capture = set(guards.CAPTURE_ROLES)
    assert (
        capture
        == set(runtime.CAPTURE_KINDS)
        == {
            "capture_identity",
            "capture_correspondence",
            "capture_agreements",
            "capture_flask_history",
            "capture_membership",
            "capture_mailbox",
        }
    )
    for denied in (
        guards.TWENTY_TOKEN_DENIED_ROLES,
        guards.CUSTODY_KEY_DENIED_ROLES,
        guards.PROCESS_ROLES,
    ):
        assert capture <= set(denied)


def test_dy797_the_readme_states_the_unit_the_supplier_contract_and_the_signing_origin_key():
    readme = " ".join((UNITS / "README.md").read_text().split())
    for phrase in (
        "catalyst-onboarding-capture@correspondence.service",
        "catalyst_capture_correspondence",
        "capture_correspondence_password",
        "sent_listing.json",
        "workflow migrations 0013, 0014, 0015 and 0021",
        "signing_base_url",
        "signing_origin_unconfigured",
        "sent_max_age_seconds",
        "correspondence-projection-1",
        "catalyst-cust-correspondence",
    ):
        assert phrase in readme, phrase
