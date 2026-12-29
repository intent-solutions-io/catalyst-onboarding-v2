"""Bead bgl.9 (034 rows 30 and 36; first-generation decisions 12 and 13, owner YES 2026-10-31): the automated company
countersignature with a single-writer claim, and the automatic release. Synthetic only: the local fake Documenso (its
recipient-token routes model the first generation's countersign calls) and the local fake mail host; `example.test`
addresses; no real provider.
"""

import hashlib
import json
import threading
import types
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from agreements import completion, countersign, provider, services
from agreements.models import (
    AgreementInstance,
    AgreementTemplateVersion,
    AgreementType,
    CountersignClaim,
)
from applications.models import Application, ApplicationEvent
from config import guards
from correspondence.models import StaffItem
from correspondence.staff_items import event, open_item, resolve_item
from provisioning import auto_release, closure
from provisioning import services as provisioning_services
from provisioning.models import ProvisioningRequest
from tests.documenso_fake import TOKEN
from tests.test_agreement_completion import reads_now
from tests.test_v2_records_mode import clock, mode  # noqa: F401
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    c,
    complete,
    d,
    ev,
    g,
    h,
    issued,
    k,
    of,
    p2,
    pv,
    run_worker,
    sign_and_settle,
    tls,
)
from workflow import journal, ledger, onboarding_guard
from workflow.models import PendingAction

COMPANY = "company.countersigner@example.test"
SIGNATURE = "Synthetic Company Signer"
PDF = b"%PDF-1.7 synthetic placeholder agreement"
SECRETS = ("secret-signing-token", "/sign/", TOKEN)


def company_templates(env, company_role="APPROVER"):
    """Template version 2 of each type with a company recipient slot at order 2, approved; the fake's
    templates know the slot's role."""
    for key, ref, number, slots in (
        (
            "nda",
            "envelope_template_nda_cs",
            111,
            {"SIGNER:1": 7001, f"{company_role}:2": 7011},
        ),
        (
            "user_agreement",
            "envelope_template_ua_cs",
            112,
            {"SIGNER:1": 7002, f"{company_role}:2": 7012},
        ),
    ):
        env.fake.templates[ref] = {
            "number": number,
            "slots": {slot: role.split(":")[0] for role, slot in slots.items()},
        }
        version = AgreementTemplateVersion.objects.create(
            agreement_type=AgreementType.objects.get(key=key),
            version=2,
            provider_template_ref=ref,
            provider_template_number=number,
            recipient_slots=slots,
            pdf_sha256=hashlib.sha256(PDF).hexdigest(),
        )
        version, _ = services.approve_template_version(
            version.pk, env.template_owner, services.template_digest(version)
        )
        if key == "nda":
            env.template = version
        else:
            env.ua = version


@pytest.fixture
def cs(pv, settings):
    """`pv` (agreements with custody, the fake mail host, the approver) plus the company recipient and the automated
    countersignature."""
    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "APPROVER"
    settings.CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE = SIGNATURE
    settings.CATALYST_AGREEMENT_COUNTERSIGN = "automatic"
    company_templates(pv)
    return pv


def applicant_signs(env, app, key="nda"):
    """The company's signature field exists on the envelope (the template places it); the applicant signs."""
    instance = of(app, key).get()
    env.fake.add_field(instance.envelope_id, 1)
    env.fake.sign(instance.envelope_id, 0)
    return instance


def trpc(env, name):
    return [r for r in env.fake.requests if r["path"] == f"/api/trpc/{name}"]


def countersign_actions():
    return PendingAction.objects.filter(kind=countersign.COUNTERSIGN)


def schedule() -> dict:
    out = StringIO()
    call_command("schedule_automation", stdout=out)
    return json.loads(out.getvalue())


def due_now(kind):
    PendingAction.objects.filter(kind=kind, status="queued").update(
        due_at=timezone.now()
    )


def journal_entries(kind="agreement_countersign"):
    return [(e.key, e.data.get("phase")) for e in journal.read() if e.kind == kind]


# --- the countersignature ----------------------------------------------------------------------------------------


def test_bgl9_the_company_countersigns_once_after_the_applicant_and_the_read_path_verifies(
    cs, monkeypatch, caplog
):
    app = issued(cs, monkeypatch)
    instance = of(app, "nda").get()
    assert [
        (r.who, r.role, r.signing_order, r.required)
        for r in instance.recipients.order_by("signing_order")
    ] == [
        ("applicant", "SIGNER", 1, True),
        ("staff", "APPROVER", 2, True),
    ]  # P4-D-3: the company at order 2
    assert [
        (r["role"], r["email"])
        for r in cs.fake.envelopes[instance.envelope_id]["recipients"]
    ][1] == ("APPROVER", COMPANY)
    applicant_signs(cs, app)
    reads_now()  # the read shows the applicant signed: the countersignature is queued and runs at once
    claim = CountersignClaim.objects.get()
    assert (claim.envelope_id, claim.state, claim.holder, claim.attempts) == (
        instance.envelope_id,
        "signed",
        "catalyst_v2",
        1,
    )
    env = cs.fake.envelopes[instance.envelope_id]
    assert env["status"] == "COMPLETED" and env["_countersigned"] == [COMPANY]
    assert [
        f["customText"]
        for f in env["fields"]
        if f["recipientId"] == env["recipients"][1]["id"]
    ] == [SIGNATURE]
    sign, done = (
        trpc(cs, "envelope.field.sign"),
        trpc(cs, "recipient.completeDocumentWithToken"),
    )
    assert len(sign) == len(done) == 1
    for request in (
        sign + done
    ):  # the recipient token is the credential: never the API key, always the Origin
        assert "Authorization" not in request["headers"] and request["headers"][
            "Origin"
        ].startswith("https://documenso.example.test:")
        assert TOKEN.encode() not in request["body"]
    key = f"countersign:{instance.public_id}"
    assert journal_entries() == [
        (key, "begun"),
        (key, "done"),
    ]  # journaled before the call, and once verified
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="agreement_countersigned"
        ).count()
        == 1
    )
    reads_now()  # the ordinary read path verifies the completed envelope, never the countersign module
    assert (
        AgreementInstance.objects.get(pk=instance.pk).signing_status
        == "signing_complete_verified"
    )
    history = json.dumps(
        list(ApplicationEvent.objects.values("data", "actor_ref"))
    ) + json.dumps(list(CountersignClaim.objects.values()), default=str)
    for secret in SECRETS:
        assert secret not in history and secret not in caplog.text


def test_a13_shared_signer_role_distinguishes_uniform_and_ambiguous_states(
    pv, settings, monkeypatch
):
    from config import system_health

    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "SIGNER"
    settings.CATALYST_AGREEMENT_COUNTERSIGN = "manual"
    company_templates(pv, company_role="SIGNER")
    app = issued(pv, monkeypatch)
    instance = of(app, "nda").get()
    assert list(
        instance.recipients.order_by("signing_order").values_list("role", flat=True)
    ) == ["SIGNER", "SIGNER"]
    reads_now()
    assert list(system_health.signature_waits(app)) == ["waiting_on_signature"]
    applicant_signs(pv, app)
    reads_now()
    assert list(system_health.signature_waits(app)) == ["agreement_read_needs_review"]


def test_new_membership_after_signature_field_keeps_recipient_completion_pending(
    cs, monkeypatch
):
    from tests.support import on_file

    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    exchange = provider.exchange

    def record_membership_after_field(method, path, **kwargs):
        response = exchange(method, path, **kwargs)
        if method == "POST" and path == provider.SIGN_FIELD:
            on_file(app.email_key, "--user-agreement", "Verified first generation")
        return response

    monkeypatch.setattr(provider, "exchange", record_membership_after_field)
    with transaction.atomic():
        countersign.enqueue(instance)
    run_worker()
    action = countersign_actions().get()
    assert (action.status, action.last_error) == (
        "queued",
        "onboarding_existing_member",
    )
    assert len(trpc(cs, "envelope.field.sign")) == 1
    assert not trpc(cs, "recipient.completeDocumentWithToken")
    assert cs.fake.envelopes[instance.envelope_id]["status"] == "PENDING"
    assert journal_entries() == [(f"countersign:{instance.public_id}", "begun")]
    assert not app.events.filter(kind="agreement_countersigned").exists()


def test_bgl9_a_countersignature_is_verified_by_a_fresh_read_not_by_the_call(
    cs, monkeypatch
):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    reads, real_read = [], provider.read
    monkeypatch.setattr(
        provider,
        "read",
        lambda envelope_id: reads.append(envelope_id) or real_read(envelope_id),
    )
    monkeypatch.setattr(
        provider, "countersign", lambda *args: "SIGNED"
    )  # claims success, signs nothing
    with transaction.atomic():
        countersign.enqueue(
            AgreementInstance.objects.select_related("application").get(pk=instance.pk)
        )
    run_worker()
    assert reads == [
        instance.envelope_id,
        instance.envelope_id,
    ]  # before the claim, and after the call
    claim = CountersignClaim.objects.get()
    assert (claim.state, claim.last_code) == ("failed", "not_signed_after_countersign")
    assert (
        countersign_actions().get().status == "queued"
    )  # retried later, never recorded as signed
    assert not ApplicationEvent.objects.filter(kind="agreement_countersigned").exists()
    assert cs.fake.envelopes[instance.envelope_id]["status"] == "PENDING"


def test_bgl9_two_workers_one_claim_one_signature(cs, monkeypatch):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    for n in (
        1,
        2,
    ):  # two actions for one envelope (a duplicate the coalescing would never make), two workers at once
        PendingAction.objects.create(
            kind=countersign.COUNTERSIGN,
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=str(instance.public_id),
            idempotency_key=f"countersign_agreement:x:{n}",
            max_attempts=4,
        )
    cs.fake.trpc_fault(
        "envelope.field.sign", ("slow", 1.0)
    )  # the first writer is still signing when the second arrives
    registry, start = (
        {countersign.COUNTERSIGN: countersign.CountersignAgreement()},
        threading.Barrier(2),
    )

    def work():
        start.wait(10)
        ledger.run_one(registry)

    threads = [cs.committed.thread(work) for _ in range(2)]
    for thread in threads:
        thread.join(30)
    assert (
        len(trpc(cs, "envelope.field.sign")) == 1
        and len(trpc(cs, "recipient.completeDocumentWithToken")) == 1
    )
    assert (
        CountersignClaim.objects.count() == 1
        and CountersignClaim.objects.get().state == "signed"
    )
    outcomes = sorted(countersign_actions().values_list("status", "last_error"))
    assert outcomes[0] == ("done", "") and outcomes[1][0] == "done"
    assert outcomes[1][1] in ("already_claimed", "claim_signed", "already_signed")
    assert cs.fake.envelopes[instance.envelope_id]["_countersigned"] == [COMPANY]


def test_bgl9_the_claim_is_unique_per_envelope_and_only_for_v2_keys(cs, monkeypatch):
    app = issued(cs, monkeypatch)
    instance = of(app, "nda").get()
    CountersignClaim.objects.create(
        instance=instance,
        envelope_id=instance.envelope_id,
        external_key=instance.external_key,
        holder="catalyst_v2",
    )
    with (
        pytest.raises(IntegrityError),
        transaction.atomic(),
    ):  # a second consumer cannot claim the same envelope
        CountersignClaim.objects.create(
            instance=instance,
            envelope_id=instance.envelope_id,
            external_key=instance.external_key,
            holder="another_writer",
        )
    with (
        pytest.raises(IntegrityError),
        transaction.atomic(),
    ):  # a first-generation key is never claimable
        CountersignClaim.objects.create(
            instance=instance,
            envelope_id="envelope_legacy",
            external_key="onb_case_1",
            holder="catalyst_v2",
        )
    assert CountersignClaim.objects.count() == 1


def test_bgl9_a_foreign_envelope_is_refused_and_never_touched(cs, monkeypatch):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    cs.fake.envelopes[instance.envelope_id]["externalId"] = (
        "onb_legacy_case_1"  # not an envelope v2 created
    )
    before = len(cs.fake.requests)
    with pytest.raises(
        provider.CountersignRefused, match="not_a_v2_envelope"
    ):  # refused before any request
        provider.countersign(
            provider.envelope(cs.fake.envelopes[instance.envelope_id]),
            COMPANY,
            "APPROVER",
            SIGNATURE,
        )
    assert len(cs.fake.requests) == before
    assert countersign.schedule_sweep()
    run_worker()  # the sweep queues it from the database; the countersign reads, sees a foreign key, signs nothing
    assert not trpc(cs, "envelope.field.sign") and not trpc(
        cs, "recipient.completeDocumentWithToken"
    )
    assert not CountersignClaim.objects.exists()
    item = StaffItem.objects.get(
        application=app, reason_code=countersign.REFUSED, status="open"
    )
    assert item.dedupe_key == f"countersign:{instance.public_id}:not_a_v2_envelope"
    due_now(countersign.SWEEP)
    run_worker()  # the next sweep leaves a refused agreement to staff: no second item, no second event
    assert StaffItem.objects.filter(reason_code=countersign.REFUSED).count() == 1
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="agreement_countersign_refused"
        ).count()
        == 1
    )


def test_bgl9_a_failure_is_retried_and_the_retry_signs_once(cs, monkeypatch, settings):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    cs.fake.trpc_fault("envelope.field.sign", ("status", 429))
    reads_now()
    claim = CountersignClaim.objects.get()
    assert (claim.state, claim.last_code) == (
        "failed",
        countersign.NO_WRITE,
    ) and claim.first_failure_at is not None
    action = countersign_actions().get()
    assert action.last_error == "rate_limited"
    assert action.status == "queued" and action.due_at > timezone.now() + timedelta(
        seconds=500
    )  # the retry interval
    assert not StaffItem.objects.filter(reason_code=countersign.HANDED_OFF).exists()
    due_now(countersign.COUNTERSIGN)
    run_worker()
    assert CountersignClaim.objects.get().state == "signed"
    assert (
        len(trpc(cs, "envelope.field.sign")) == 2
        and len(trpc(cs, "recipient.completeDocumentWithToken")) == 1
    )
    assert cs.fake.envelopes[instance.envelope_id]["_countersigned"] == [COMPANY]


def test_bgl9_after_thirty_minutes_of_failure_the_owner_countersigns_by_hand(
    cs, monkeypatch, settings
):
    settings.CATALYST_AGREEMENT_COUNTERSIGN_ATTEMPTS = (
        10  # the window, not the attempt count, ends it here
    )
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    cs.fake.trpc_fault("envelope.field.sign", ("status", 429), ("status", 429))
    reads_now()
    assert CountersignClaim.objects.get().state == "failed"
    CountersignClaim.objects.update(
        first_failure_at=timezone.now() - timedelta(minutes=31)
    )
    due_now(countersign.COUNTERSIGN)
    run_worker()
    claim = CountersignClaim.objects.get()
    assert (claim.state, claim.last_code) == ("handed_off", "rate_limited")
    assert countersign_actions().get().status == "failed"
    item = StaffItem.objects.get(
        application=app, reason_code=countersign.HANDED_OFF, status="open"
    )
    assert item.dedupe_key == f"countersign:{instance.public_id}"
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="agreement_countersign_handed_off"
        ).count()
        == 1
    )
    assert countersign.schedule_sweep()
    run_worker()  # automation leaves it to the owner: nothing more is queued for it
    assert countersign_actions().count() == 1
    cs.fake.sign(
        instance.envelope_id, 1
    )  # the owner countersigns by hand at the provider
    reads_now()
    assert (
        AgreementInstance.objects.get(pk=instance.pk).signing_status
        == "signing_complete_verified"
    )


def test_bgl9_a_paused_case_is_never_countersigned(cs, monkeypatch):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    completion._pause(Application.objects.get(pk=app.pk), "synthetic_pause")
    with transaction.atomic():
        countersign.enqueue(
            AgreementInstance.objects.select_related("application").get(pk=instance.pk)
        )
    run_worker()
    assert countersign_actions().get().status == "queued" and not trpc(
        cs, "envelope.field.sign"
    )


def test_bgl9_a_lapsed_case_is_never_countersigned_and_the_signature_that_reopens_it_resumes_it(
    cs, monkeypatch
):
    """bgl.9 x bgl.7 (parity integration): a lapsed application is not in `agreements`, so neither the sweep, nor a
    queued countersign, signs for the company; the applicant's signature reopens it on the next read and the
    countersignature follows at once."""
    from applications.models import Stage
    from applications.stages import transition
    from correspondence import lapse

    from config import system_health

    app = issued(cs, monkeypatch)
    instance = of(app, "nda").get()
    reads_now()
    waiting = system_health.issued_waits().filter(pk=instance.pk)
    observed = timezone.now()
    waiting_now = system_health._aged_agreements(waiting, observed)
    assert waiting_now["aged_by_condition"] == {"waiting_on_signature": 1}
    assert waiting_now["actionable_aged"] == 0
    # The old read remains historical evidence when its deadline and scheduled follow-up pass.
    after_deadline = observed + timedelta(days=5)
    stale = system_health._aged_agreements(waiting, after_deadline)
    assert stale["aged_by_condition"] == {"agreement_read_needed": 1}
    assert stale["actionable_aged"] == 1
    with (
        transaction.atomic()
    ):  # as correspondence.lapse does after ten quiet business days
        transition(
            app.pk,
            (Stage.AGREEMENTS,),
            Stage.LAPSED,
            event_kind=lapse.LAPSED_EVENT,
            data={"trigger": f"agreement:{instance.public_id}"},
            actor_ref="test",
        )
    lapsed = system_health._aged_agreements(waiting, timezone.now())
    assert lapsed == {
        "aged_by_condition": {"waiting_on_signature": 1},
        "lapsed_issued": 1,
        "actionable_aged": 1,
    }
    applicant_signs(cs, app)
    fresh = AgreementInstance.objects.select_related("application").get(pk=instance.pk)
    assert countersign.eligible(fresh) == "not_in_agreements"
    with transaction.atomic():
        assert countersign.enqueue(fresh) is None
    assert list(countersign.candidates()) == []  # the sweep finds nothing
    stale = PendingAction.objects.create(  # one queued before the lapse: it runs, signs nothing, and ends
        kind=countersign.COUNTERSIGN,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(instance.public_id),
        idempotency_key=f"{countersign.COUNTERSIGN}:{instance.public_id}:1",
        max_attempts=4,
    )
    run_worker()
    assert (
        PendingAction.objects.get(pk=stale.pk).status,
        PendingAction.objects.get(pk=stale.pk).last_error,
    ) == ("done", "not_in_agreements")
    assert not CountersignClaim.objects.exists() and not trpc(cs, "envelope.field.sign")
    reads_now()  # the read sees the applicant's signature: reopened to `agreements`, then countersigned
    [reopened] = ApplicationEvent.objects.filter(
        application=app, kind=lapse.REOPENED_EVENT
    )
    assert reopened.data["trigger"] == f"signature:{instance.public_id}"
    claim = CountersignClaim.objects.get()
    assert (
        claim.state == "signed"
        and len(trpc(cs, "recipient.completeDocumentWithToken")) == 1
    )
    assert cs.fake.envelopes[instance.envelope_id]["status"] == "COMPLETED"


def test_bgl9_both_modes_off_by_default_leave_todays_behaviour(
    pv, monkeypatch, settings
):
    import config.settings as defaults

    assert (
        defaults.CATALYST_AGREEMENT_COUNTERSIGN,
        defaults.CATALYST_RELEASE_MODE,
    ) == ("manual", "owner")
    assert (
        defaults.CATALYST_AGREEMENT_COMPANY_EMAIL == ""
        and defaults.CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE == ""
    )
    company_templates(
        pv
    )  # even with a company slot, no company recipient while its address is unset
    app = complete(pv, monkeypatch)
    for instance in AgreementInstance.objects.filter(application=app):
        assert list(instance.recipients.values_list("who", flat=True)) == ["applicant"]
    assert (
        not countersign_actions().exists()
        and not PendingAction.objects.filter(kind=auto_release.AUTO_RELEASE).exists()
    )
    assert (
        PendingAction.objects.get(kind="provision").status == "held"
    )  # the owner's activate_provisioning releases it
    assert schedule() == {
        "auto_release_queued": 0,
        "countersign_sweep": "off",
        "release_mode": "owner",
    }
    assert countersign.schedule_sweep()
    run_worker()  # a sweep left from an earlier switch ends its chain under "manual"
    assert PendingAction.objects.filter(kind=countersign.SWEEP).count() == 1
    assert not ProvisioningRequest.objects.exists()


def test_bgl9_under_manual_the_company_recipient_waits_for_the_owner(
    cs, monkeypatch, settings
):
    settings.CATALYST_AGREEMENT_COUNTERSIGN = "manual"
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    reads_now()
    assert (
        AgreementInstance.objects.get(pk=instance.pk).signing_status
        == "partially_signed"
    )
    assert not countersign_actions().exists() and not trpc(cs, "envelope.field.sign")


def test_bgl9_the_new_settings_are_guarded():
    def problems(**values):
        base = {
            "CATALYST_ENV": "test",
            "CATALYST_AGREEMENT_COUNTERSIGN": "manual",
            "CATALYST_RELEASE_MODE": "owner",
            "CATALYST_AGREEMENT_COMPANY_ROLE": "APPROVER",
            "CATALYST_AGREEMENT_COMPANY_EMAIL": "",
            "CATALYST_AGREEMENT_COMPANY_NAME": "",
            "CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE": "",
        }
        environ = values.pop("environ", {})
        return guards.automation_problems(
            types.SimpleNamespace(**{**base, **values}), environ
        )

    assert problems() == []
    assert (
        problems(
            CATALYST_AGREEMENT_COUNTERSIGN="automatic",
            CATALYST_AGREEMENT_COMPANY_EMAIL=COMPANY,
            CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE=SIGNATURE,
        )
        == []
    )
    for env in (
        "production",
        "development",
    ):  # provider identity only in test and staging
        found = problems(
            CATALYST_ENV=env,
            CATALYST_AGREEMENT_COMPANY_EMAIL=COMPANY,
            CATALYST_AGREEMENT_COMPANY_NAME="X",
            CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE=SIGNATURE,
        )
        assert (
            sum("allowed only in the test and staging environments" in p for p in found)
            == 3
        ), found
    assert any(
        ".test domain" in p
        for p in problems(
            CATALYST_ENV="staging", CATALYST_AGREEMENT_COMPANY_EMAIL="owner@example.com"
        )
    )
    assert any(
        "needs CATALYST_AGREEMENT_COMPANY_EMAIL" in p
        for p in problems(CATALYST_AGREEMENT_COUNTERSIGN="automatic")
    )
    assert any(
        "'manual' or 'automatic'" in p
        for p in problems(CATALYST_AGREEMENT_COUNTERSIGN="sometimes")
    )
    assert any(
        "'owner' or 'automatic'" in p for p in problems(CATALYST_RELEASE_MODE="always")
    )
    assert any(
        "'APPROVER' or 'SIGNER'" in p
        for p in problems(CATALYST_AGREEMENT_COMPANY_ROLE="CC")
    )
    for name in (
        "CATALYST_AGREEMENT_COUNTERSIGN",
        "CATALYST_RELEASE_MODE",
        "CATALYST_AGREEMENT_COMPANY_EMAIL",
    ):
        assert f"{name} may not be set from the environment" in problems(
            environ={name: "x"}
        )
    assert (
        guards.all_problems.__code__.co_names.count("automation_problems") == 1
    )  # wired into the start-up guards


# --- the automatic release ----------------------------------------------------------------------------------------


def handoff_of(app):
    return PendingAction.objects.get(kind="provision", subject_id=app.public_ref)


def test_bgl9_the_release_runs_once_without_a_person_and_queues_the_welcome(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)  # held under the owner mode
    settings.CATALYST_RELEASE_MODE = "automatic"
    assert schedule() == {
        "auto_release_queued": 1,
        "countersign_sweep": "off",
        "release_mode": "automatic",
    }
    assert schedule()["auto_release_queued"] == 0  # one per hand-off
    run_worker()
    request = ProvisioningRequest.objects.get(application=app)
    assert (
        request.approved_by == "auto-release"
        and request.reservation.basis == "naming_rule"
    )
    assert (
        request.status == "setup_pending"
    )  # created, verified, and the credential setup opened
    assert PendingAction.objects.filter(
        kind="provision_invite", subject_id=app.public_ref
    ).exists()  # the welcome step
    released = ApplicationEvent.objects.get(
        application=app, kind="provisioning_released"
    )
    assert (
        released.actor_ref == "auto-release"
        and released.data["approval_ref"] == auto_release.APPROVAL_REF
    )
    approved = ApplicationEvent.objects.get(
        application=app, kind="provisioning_approved"
    )
    assert approved.actor_ref == "auto-release" and approved.data["by"] == "automatic"
    assert handoff_of(app).status == "done"
    PendingAction.objects.filter(kind=auto_release.AUTO_RELEASE).update(
        status="queued", due_at=timezone.now()
    )
    run_worker()  # a repeated run releases nothing more
    assert ProvisioningRequest.objects.filter(application=app).count() == 1
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="provisioning_released"
        ).count()
        == 1
    )


@pytest.mark.parametrize("step", ["release", "approval"])
def test_9kg789_a_native_release_waiting_on_new_mail_backs_off_and_then_runs(
    pv, monkeypatch, settings, request, step
):
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    if step == "approval":
        assert (
            provisioning_services.release(
                handoff_of(app).pk,
                auto_release.ACTIVATION_VERSION,
                auto_release.APPROVAL_REF,
                actor=auto_release.ACTOR,
            )
            == "released"
        )
    message = _pending_message(app, "Thank you")
    type(message).objects.filter(pk=message.pk).update(status="received")
    request.getfixturevalue("mode")  # from here the guard answers on V2's records
    action = PendingAction.objects.get(kind=auto_release.AUTO_RELEASE)
    release = {auto_release.AUTO_RELEASE: ledger.handlers()[action.kind]}
    assert ledger.run_one(release)
    action.refresh_from_db()
    # The guard is asked about the hand-off or the request, never "auto_release": the wait backs off.
    assert (action.status, action.last_error, action.source_waits) == (
        "queued",
        onboarding_guard.HISTORY,
        1,
    )
    type(message).objects.filter(pk=message.pk).update(status="processed")
    due_now(auto_release.AUTO_RELEASE)
    assert ledger.run_one(release)
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )


def test_9kg789_a_native_release_stopped_only_by_an_internal_item_ends_held_at_the_limit(
    pv, monkeypatch, settings, request
):
    """No record clears such a wait by itself. The release's own refusal item is open from the first look on, and it only
    records the wait: counted as its cause, the row would be looked at for ever and never reach a person. bbl.25.1: the
    item is one of those that still hold a step (`HOLDS_A_STEP`)."""
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    open_item("twenty_ambiguous_match", "synthetic-internal", application=app)
    request.getfixturevalue("mode")
    action = PendingAction.objects.get(kind=auto_release.AUTO_RELEASE)
    release = {auto_release.AUTO_RELEASE: ledger.handlers()[action.kind]}
    for looks in (1, 2):
        assert ledger.run_one(release)
        action.refresh_from_db()
        assert (action.status, action.last_error, action.source_waits) == (
            "queued",
            onboarding_guard.HISTORY,
            looks,
        )
        assert StaffItem.objects.filter(
            application=app, reason_code=auto_release.ITEM, status="open"
        ).exists()
        due_now(auto_release.AUTO_RELEASE)
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=timezone.now()
        - timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    )
    assert ledger.run_one(release)
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert not ProvisioningRequest.objects.filter(application=app).exists()


def test_bgl9_the_hand_off_queues_the_release_itself(pv, monkeypatch, settings):
    settings.CATALYST_RELEASE_MODE = "automatic"
    app = issued(pv, monkeypatch)
    sign_and_settle(pv, app, "nda")
    sign_and_settle(pv, app, "user_agreement")
    assert Application.objects.get(pk=app.pk).stage == "provisioning"
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )


def _paused(app, monkeypatch):
    completion._pause(Application.objects.get(pk=app.pk), "synthetic_pause")


def _on_hold(app, monkeypatch):
    event(app, completion.STOPPED_EVENT, {"by": "test"})


def _closed(app, monkeypatch):
    with transaction.atomic():
        locked = Application.objects.select_for_update(of=("self",)).get(pk=app.pk)
        closure._commit_closure(
            locked,
            "closed",
            "Synthetic closure for the test",
            "test",
            ApplicationEvent.ActorType.SYSTEM,
        )


def _staff_item(app, monkeypatch):
    open_item("synthetic_review", f"synthetic:{app.public_ref}", application=app)


def _address(app, monkeypatch):
    monkeypatch.setattr(auto_release, "verified_address", lambda application: None)


def _details(app, monkeypatch):
    from django.conf import settings

    monkeypatch.setattr(
        settings,
        "CATALYST_AGREEMENT_REQUIRED_DETAILS",
        {"user_agreement": ["synthetic_field"]},
    )


@pytest.mark.parametrize(
    ("condition", "reason"),
    [
        (_paused, "paused"),
        (_on_hold, "on_hold"),
        (_closed, "closed"),
        (_staff_item, "staff_item_open"),
        (_address, "address_not_verified"),
        (_details, "details_needed"),
    ],
)
def test_bgl9_each_blocking_condition_refuses_once_with_one_staff_item(
    pv, monkeypatch, settings, condition, reason
):
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    assert schedule()["auto_release_queued"] == 1  # queued, not run yet
    condition(app, monkeypatch)
    run_worker()
    for _ in range(2):  # checked again later: still refused, still one record
        assert not ProvisioningRequest.objects.filter(application=app).exists()
        refusals = StaffItem.objects.filter(
            application=app, reason_code=auto_release.ITEM, status="open"
        )
        assert list(refusals.values_list("dedupe_key", flat=True)) == [
            f"auto_release:{app.public_ref}:{reason}"
        ]
        assert list(
            ApplicationEvent.objects.filter(
                application=app, kind="provisioning_auto_release_refused"
            ).values_list("data__reason", flat=True)
        ) == [reason]
        due_now(auto_release.AUTO_RELEASE)
        run_worker()
    action = PendingAction.objects.get(kind=auto_release.AUTO_RELEASE)
    assert action.status == (
        "done" if reason == "closed" else "queued"
    )  # a closed case is never checked again


def test_bgl9_a_resolved_condition_releases_on_the_next_check(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    blocker = open_item(
        "synthetic_review", f"synthetic:{app.public_ref}", application=app
    )
    run_worker()
    assert not ProvisioningRequest.objects.exists()
    resolve_item(blocker, code="done", actor_ref="test")
    due_now(auto_release.AUTO_RELEASE)
    run_worker()
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )
    assert not StaffItem.objects.filter(
        application=app, reason_code=auto_release.ITEM, status="open"
    ).exists()


def _sent_question(app, **fields):
    """A question as it stands after it was sent. A decision withdraws a question that was never sent, and it is refused
    while a sent one is open."""
    from correspondence.models import Question

    return Question.objects.create(
        application=app,
        text="Synthetic question?",
        approval_state="approved",
        approved_by="user:1",
        approved_at=timezone.now(),
        **fields,
    )


@pytest.mark.parametrize("path", ["late_answer", "admitted_on_a_part"])
def test_bbl25_16_the_note_of_an_unanswered_question_does_not_keep_the_mailbox_waiting(
    pv, monkeypatch, settings, runtime_agent, path
):
    """The person answered late, or was admitted on a part of the answer, and signed both agreements. The note of the
    unanswered question held the mailbox until a person closed it. Now Bob's sweep closes it, and the release runs."""
    from correspondence import item_resolver, processing
    from correspondence.inbound import refresh_question_status
    from correspondence.models import QuestionReplyLink
    from tests.test_agreements import grant

    settings.CATALYST_ITEM_RESOLVER_ENABLED = True
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    decided = app.qualification_decisions.get().created_at
    question = _sent_question(
        app,
        created_at=decided - timedelta(days=1),
        status="open" if path == "late_answer" else "partially_answered",
    )
    note = open_item(
        "escalate_unanswered",
        f"question:{question.public_id}",
        application=app,
        question_id=question.pk,
    )
    run_worker()
    assert auto_release.blocking_reason(app) == "staff_item_open"
    assert not ProvisioningRequest.objects.exists()
    if path == "late_answer":
        # In the application the answer is confirmed before the admission. The case here is complete already, and the
        # note's own rule looks only at the question, so the order makes no difference to it.
        message = _pending_message(app, "My synthetic answer.")
        QuestionReplyLink.objects.create(question=question, inbound_message=message)
        refresh_question_status(question)
        reviewer = grant(pv, pv.op1, "confirm_question_outcome")
        processing.confirm_question_outcome(
            message.pk, {question.pk: "satisfied"}, reviewer
        )
    note.refresh_from_db()
    assert note.status == "open"  # recording the answer alone changes nothing
    assert auto_release.blocking_reason(app) == "staff_item_open"
    assert item_resolver.evaluate(note).code == (
        "question_settled" if path == "late_answer" else "admitted_since"
    )
    item_resolver.sweep()
    note.refresh_from_db()
    assert note.status == "resolved" and auto_release.blocking_reason(app) == ""
    due_now(auto_release.AUTO_RELEASE)
    run_worker()
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )


def test_bbl25_16_a_hold_keeps_the_note_and_an_admission_makes_it_moot(pv, monkeypatch):
    from correspondence import item_resolver
    from tests.test_decision import decide, ready_app

    app = ready_app(pv, monkeypatch)
    asked = _sent_question(app, status="partially_answered")
    note = open_item(
        "escalate_unanswered", f"question:{asked.public_id}", application=app
    )
    decide(pv, app, "hold")
    assert item_resolver.evaluate(note).code == "question_still_unanswered"
    decide(pv, app, "admit")
    note.refresh_from_db()  # and its case
    assert item_resolver.evaluate(note) == item_resolver.Result(True, "admitted_since")
    # Nothing asks an admitted person a question today. If something ever does, the old admission is no answer to it.
    later = _sent_question(app, created_at=timezone.now() + timedelta(minutes=1))
    after = open_item(
        "escalate_unanswered", f"question:{later.public_id}", application=app
    )
    assert item_resolver.evaluate(after).code == "question_still_unanswered"


def test_bgl9_an_internal_item_never_holds_the_release(pv, monkeypatch, settings):
    """Owner rule (2026-12-04): a person who has done their part is not delayed because the CRM projection, a filed
    copy or the inbox collector needs attention."""
    from correspondence.staff_items import INTERNAL_ONLY, blocking_items
    from crm.projection import REVIEW_REASONS

    assert set(REVIEW_REASONS) <= INTERNAL_ONLY
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    for code in sorted(INTERNAL_ONLY):
        open_item(code, f"{code}:{app.public_ref}", application=app)
    assert not blocking_items(app).exists()
    run_worker()
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )
    assert not ApplicationEvent.objects.filter(
        application=app, kind="provisioning_auto_release_refused"
    ).exists()
    # the items stay on the staff screen: they are only not a reason to hold the case
    assert StaffItem.objects.filter(application=app, status="open").count() == len(
        INTERNAL_ONLY
    )


def _pending_message(app, body, *, unchanged=True, original_sha256=""):
    from correspondence.messages import verified_address
    from correspondence.models import InboundMessage
    from correspondence.inbound import queue_processing

    sender = verified_address(app)
    message = InboundMessage.objects.create(
        mailbox_ref="applicants",
        application=app,
        derived_text=body,
        derived_text_sha256=hashlib.sha256(body.encode()).hexdigest(),
        status="awaiting_processing",
        classification="human",
        trust_decision="trusted",
        from_matches_verified_address=True,
        from_normalized=sender.casefold(),
        auto_markers={"full_plain_reply": unchanged},
        original_sha256=original_sha256,
    )
    queue_processing(message, app)
    return message


def test_bgl9_proven_routine_reply_can_remain_open_at_release(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    message = _pending_message(app, "Thank you for the update!")
    run_worker()
    item = StaffItem.objects.get(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{message.public_id}"
    )
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    run_worker()
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )
    item.refresh_from_db()
    assert item.status == "open"


@pytest.mark.parametrize("removed", ["signing_link", "confirmation_link"])
def test_bbl26_a_removed_signing_link_alone_does_not_stop_the_staff_clearance(
    pv, monkeypatch, removed
):
    """A reply that quotes a signing link is stored without it. It holds the mailbox until a person has read it, and the
    clearance still accepts it, as it did while the link was stored. After any other removal it does not."""
    from correspondence import mime
    from correspondence.common import Refused
    from provisioning import mail_holds

    app = complete(pv, monkeypatch)
    path = "/sign/" if removed == "signing_link" else "/confirm/"
    raw = (
        "Content-Type: text/plain\r\n\r\nCan the study group share its reading list?\r\n\r\n"
        f"> Open https://sign.example.test{path}Zm9vYmFySIGNER123\r\n"
    ).encode()
    derived = mime.derive(raw, max_text_chars=10_000)
    assert derived.redactions == {removed: 1} and not derived.complete_plain_body
    source = hashlib.sha256(raw).hexdigest()
    message = _pending_message(
        app, derived.text, unchanged=False, original_sha256=source
    )
    type(message).objects.filter(pk=message.pk).update(redactions=derived.redactions)
    run_worker()
    item = StaffItem.objects.get(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{message.public_id}"
    )
    assert auto_release.blocking_reason(app) == "staff_item_open"
    proof = (item.public_id, message.derived_text_sha256, "program_logistics")
    clear = (app.public_ref, message.public_id, *proof, pv.decider)
    if removed == "signing_link":
        mail_holds.clear(*clear, version="1.1", source_hash=source)
    else:
        with pytest.raises(Refused, match="message_clearance_not_available"):
            mail_holds.clear(*clear, version="1.1", source_hash=source)
    held = "" if removed == "signing_link" else "staff_item_open"
    assert auto_release.blocking_reason(app) == held


def test_bgl9_message_clearance_is_scoped_and_attributed(
    pv, monkeypatch, settings, client
):
    from django.urls import reverse
    from provisioning import mail_holds
    from tests.test_agreements import grant
    from tests.test_outbound import staff
    from config.authority import AGENT_USERNAME

    app = complete(pv, monkeypatch)
    message = _pending_message(
        app, "Can the study group share its technical reading list?"
    )
    run_worker()
    item = StaffItem.objects.get(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{message.public_id}"
    )
    assert auto_release.blocking_reason(app) == "staff_item_open"
    form = {
        "item": str(item.public_id),
        "digest": message.derived_text_sha256,
        "justification": "technical_followup",
        "version": "1.1",
    }
    url = reverse("correspondence_staff:clear_mailbox_hold", args=[message.public_id])
    for user in (
        pv.op1,
        grant(pv, staff(pv, AGENT_USERNAME), "record_qualification_decision"),
    ):
        client.force_login(user)
        assert client.post(url, form).status_code == 403
    reviewer = grant(
        pv, staff(pv, "qualification-only"), "record_qualification_decision"
    )
    client.force_login(reviewer)
    decision_page = client.get(
        reverse("assessments_staff:decision", args=[app.public_ref])
    )
    assert (
        reverse("correspondence_staff:reply", args=[message.public_id])
        in decision_page.content.decode()
    )
    assert (
        client.get(
            reverse("correspondence_staff:reply", args=[message.public_id])
        ).status_code
        == 200
    )
    assert client.post(url, {**form, "version": "1.0"}).status_code == 302
    assert client.post(url, {**form, "digest": "0" * 64}).status_code == 302
    assert not app.events.filter(kind=mail_holds.CLEARANCE).exists()
    for _ in range(2):
        assert client.post(url, form).status_code == 302
    proof = app.events.get(kind=mail_holds.CLEARANCE)
    assert (
        proof.actor_type,
        proof.actor_ref,
        proof.data["message"],
        proof.data["justification"],
    ) == ("staff", f"user:{reviewer.pk}", str(message.public_id), "technical_followup")
    assert proof.occurred_at and proof.data["item"] == str(item.public_id)
    assert auto_release.blocking_reason(app) == ""
    item.refresh_from_db()
    assert item.status == "open"
    for code in (
        "agent_legal_interpretation",
        "agent_withdrawal",
        "identity_conflict",
        "security_concern",
        "agent_operational_blocker",
        "agent_outside_authority",
        "unmatched_known_applicant",
        "new_reason",
    ):
        hold = open_item(code, f"coordinator:{app.public_ref}", application=app)
        assert auto_release.blocking_reason(app) == "staff_item_open", code
        resolve_item(hold, code="reviewed", actor_ref="test")
    _pending_message(app, "Thanks", unchanged=False)
    assert auto_release.blocking_reason(app) == "staff_item_open"


def test_bgl9_legacy_mail_requires_original_review_and_withdrawal_stays_held(
    pv, monkeypatch
):
    from correspondence.common import Refused
    from provisioning import mail_holds
    from provisioning.models import WithdrawalConfirmation

    app = complete(pv, monkeypatch)
    digest = hashlib.sha256(b"synthetic original MIME").hexdigest()
    message = _pending_message(
        app, "Thank you", unchanged=False, original_sha256=digest
    )
    run_worker()
    item = StaffItem.objects.get(
        reason_code="reply_needs_review", dedupe_key=f"inbound:{message.public_id}"
    )
    args = (
        app.public_ref,
        message.public_id,
        item.public_id,
        message.derived_text_sha256,
        "program_logistics",
        pv.decider,
    )
    assert mail_holds.problem(app) == "staff_item_open"
    with pytest.raises(Refused):
        mail_holds.clear(*args, version="1.1", source_hash="")
    mail_holds.clear(*args, version="1.1", source_hash=digest)
    assert mail_holds.problem(app) == ""
    withdrawal_note = _pending_message(app, "I cannot proceed.")
    run_worker()
    pending = StaffItem.objects.get(
        reason_code="reply_needs_review",
        dedupe_key=f"inbound:{withdrawal_note.public_id}",
    )
    with pytest.raises(Refused):
        mail_holds.clear(
            app.public_ref,
            withdrawal_note.public_id,
            pending.public_id,
            withdrawal_note.derived_text_sha256,
            "program_logistics",
            pv.decider,
            version="1.1",
            source_hash="",
        )
    withdrawal = WithdrawalConfirmation.objects.create(
        application=app, recipient="ada@example.test", requested_by="test"
    )
    assert mail_holds.problem(app) == "withdrawal_pending"
    WithdrawalConfirmation.objects.filter(pk=withdrawal.pk).update(state="expired")
    assert mail_holds.problem(app) == "withdrawal_pending"


def test_bgl9_new_hold_during_provider_read_blocks_until_next_check(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    real = completion.fresh_read_problem

    def read_with_new_hold(application):
        result = real(application)
        open_item("identity_conflict", "synthetic-concurrent", application=application)
        return result

    with monkeypatch.context() as interleaving:
        interleaving.setattr(completion, "fresh_read_problem", read_with_new_hold)
        run_worker()
    assert not ProvisioningRequest.objects.filter(application=app).exists()
    resolve_item(
        StaffItem.objects.get(reason_code="identity_conflict"),
        code="reviewed",
        actor_ref="test",
    )
    due_now(auto_release.AUTO_RELEASE)
    run_worker()
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )


def test_bgl9_hold_during_absence_check_stays_provably_unsent(
    pv, monkeypatch, settings
):
    from tests.mxroute_fake import FakeMailHost
    from provisioning import core

    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    real_read = FakeMailHost.read

    def read_then_hold(host, domain, local):
        result = real_read(host, domain, local)
        open_item("identity_conflict", "case-review", application=app)
        return result

    with monkeypatch.context() as interleaving:
        interleaving.setattr(FakeMailHost, "read", read_then_hold)
        run_worker()
    request = ProvisioningRequest.objects.get(application=app)
    assert request.attempts.get(step="create").code == "create_not_sent_staff_item_open"
    assert not any(call[0] == "create" for call in FakeMailHost.calls)
    resolve_item(
        StaffItem.objects.get(reason_code="identity_conflict"),
        code="reviewed",
        actor_ref="test",
    )
    FakeMailHost.faults.append("create_appears_first")
    due_now(core.CREATE)
    run_worker()
    request.refresh_from_db()
    assert request.status == "conflict"
    assert [call[0] for call in FakeMailHost.calls].count("create") == 1


def test_bgl9_automatic_service_cannot_approve_an_unrelated_handoff(
    pv, monkeypatch, settings
):
    from provisioning import core

    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    other = PendingAction.objects.create(
        kind="synthetic_hold",
        subject_type="application",
        subject_id=app.public_ref,
        idempotency_key="synthetic-hold",
        status="held",
    )
    assert (
        provisioning_services.release(
            other.pk,
            auto_release.ACTIVATION_VERSION,
            auto_release.APPROVAL_REF,
            actor=auto_release.ACTOR,
        )
        == "not_initial_provisioning_handoff"
    )
    other.refresh_from_db()
    assert other.status == "held" and not ProvisioningRequest.objects.exists()
    action = PendingAction.objects.get(kind=core.HANDOFF)
    assert (
        provisioning_services.release(action.pk, 1, "synthetic-owner-release")
        == "released"
    )
    request = ProvisioningRequest.objects.get(application=app)
    assert (
        provisioning_services.approve_automatically(
            request.pk, auto_release.ACTOR, auto_release.APPROVAL_REF
        )
        == "not_released_automatically"
    )


def test_bgl9_approval_restart_checks_new_holds_even_for_a_named_approver(
    pv, monkeypatch, settings
):
    from provisioning import core

    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    action = PendingAction.objects.get(kind=core.HANDOFF)
    schedule()
    assert (
        provisioning_services.release(
            action.pk, 1, auto_release.APPROVAL_REF, actor=auto_release.ACTOR
        )
        == "released"
    )
    request = ProvisioningRequest.objects.get(application=app)
    open_item("agent_legal_interpretation", "case-legal", application=app)
    run_worker()
    request.refresh_from_db()
    assert request.status == "awaiting_approval"
    with pytest.raises(provisioning_services.Refused, match="staff_item_open"):
        provisioning_services.approve(request.pk, pv.approver, request.approval_digest)
    assert not PendingAction.objects.filter(kind=core.CREATE).exists()
    resolve_item(
        StaffItem.objects.get(reason_code="agent_legal_interpretation"),
        code="reviewed",
        actor_ref="test",
    )
    due_now(auto_release.AUTO_RELEASE)
    run_worker()
    request.refresh_from_db()
    assert request.approved_by == auto_release.ACTOR
    assert ProvisioningRequest.objects.filter(application=app).count() == 1


@pytest.mark.usefixtures("runtime_agent")
def test_bgl9_answer_limit_is_nonblocking_only_with_complete_routine_mail(
    pv, monkeypatch, settings
):
    from provisioning import mail_holds
    from tests.test_agent_correspondence import FEES, reading, script
    from correspondence.models import AgentReply

    app = complete(pv, monkeypatch)
    settings.CATALYST_ASSESSMENT_MODEL = "test"
    settings.CATALYST_ASSESSMENT_DAILY_REQUESTS = 1000
    settings.CATALYST_AGENT_CORRESPONDENCE_ACTIVATION = 2
    settings.CATALYST_AGENT_REPLIES_PER_APPLICATION_DAILY = 1
    script(monkeypatch, reading())
    routine = _pending_message(app, FEES)
    run_worker()
    assert AgentReply.objects.get(message=routine).status == "answered"
    raw_sha = hashlib.sha256(b"synthetic changed-subject original").hexdigest()
    first = _pending_message(app, FEES, unchanged=False, original_sha256=raw_sha)
    run_worker()
    assert AgentReply.objects.get(message=first).code == "outside_authority"
    assert mail_holds.problem(app) == "staff_item_open"
    first.refresh_from_db()
    assert first.status == "awaiting_processing"
    from correspondence.reply_review import clearable_items

    items = list(clearable_items(app, first))
    assert {item.reason_code for item in items} == {
        "reply_needs_review",
        "agent_outside_authority",
    }
    for item in items:
        mail_holds.clear(
            app.public_ref,
            first.public_id,
            item.public_id,
            first.derived_text_sha256,
            "program_logistics",
            pv.decider,
            version="1.1",
            source_hash=raw_sha,
        )
    second = _pending_message(app, FEES)
    run_worker()
    reply = AgentReply.objects.get(message=second)
    assert reply.provenance["mail_hold_cause"] == "answer_daily_cap"
    assert StaffItem.objects.get(pk=reply.staff_item_id).status == "open"
    from assessments.case_status import summary

    assert mail_holds.problem(app) == ""
    assert summary(app)["obligations"][-1]["code"] == "mail_hold_clear"
    open_item("agent_operational_blocker", "unknown", application=app)
    assert mail_holds.problem(app) == "staff_item_open"
    assert summary(app)["obligations"][-1]["code"] == "staff_item_open"


def test_bgl9_checklist_recovery_can_handle_only_its_own_item(
    pv, monkeypatch, settings
):
    from provisioning import core

    app = complete(pv, monkeypatch)
    settings.CATALYST_PROVISIONING_METHOD = "checklist"
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    run_worker()
    request = ProvisioningRequest.objects.get(application=app)
    assert request.approved_by == auto_release.ACTOR
    hold = open_item(core.ITEM_CHECKLIST, "another-request", application=app)
    with pytest.raises(provisioning_services.Refused, match="staff_item_open"):
        provisioning_services.record_checklist_creation(
            request.pk, pv.op1, "Synthetic panel confirmation"
        )
    resolve_item(hold, code="reviewed", actor_ref="test")
    provisioning_services.record_checklist_creation(
        request.pk, pv.op1, "Synthetic panel confirmation"
    )
    provisioning_services.attest_checklist_verification(
        request.pk, pv.op2, "Independently verified in panel"
    )
    request.refresh_from_db()
    assert request.status == "verified"


def test_bgl9_a_reviewed_address_exception_waits_for_the_named_approver(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    provisioning_services.reserve_exception(
        app.pk, "ada.preferred", pv.approver, "Preferred professional name, reviewed"
    )
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    run_worker()
    request = ProvisioningRequest.objects.get(application=app)
    assert (
        request.status == "awaiting_approval" and request.approved_by == ""
    )  # released, not approved by automation
    assert (
        StaffItem.objects.filter(
            application=app,
            reason_code=auto_release.ITEM,
            status="open",
            dedupe_key=f"auto_release:{app.public_ref}:address_needs_approver",
        ).count()
        == 1
    )


# --- both together ---------------------------------------------------------------------------------------------------


def test_bgl9_end_to_end_countersigned_agreements_release_without_a_person(
    cs, monkeypatch, settings
):
    settings.CATALYST_RELEASE_MODE = "automatic"
    app = issued(cs, monkeypatch)
    for key in ("nda", "user_agreement"):
        applicant_signs(cs, app, key)
        reads_now()  # countersigned
        reads_now()  # verified, stored, and the next step taken
    assert list(CountersignClaim.objects.values_list("state", flat=True)) == [
        "signed",
        "signed",
    ]
    app = Application.objects.get(pk=app.pk)
    assert app.stage == "provisioning"
    assert (
        ProvisioningRequest.objects.get(application=app).approved_by == "auto-release"
    )
    assert PendingAction.objects.filter(
        kind="provision_invite", subject_id=app.public_ref
    ).exists()
    assert not ApplicationEvent.objects.filter(
        application=app,
        actor_type="staff",
        kind__in=(
            "agreement_countersigned",
            "provisioning_released",
            "provisioning_approved",
        ),
    ).exists()  # no person acted


def test_company_role_follows_the_approved_template_across_an_nda_version_change(
    cs, settings, monkeypatch
):
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "SIGNER"
    app = issued(cs, monkeypatch)
    instance = of(app, "nda").get()
    assert instance.recipients.get(who="staff").role == "APPROVER"
    assert instance.recipients.filter(required=True).count() == 2


def test_bbl18_5_countersign_holds_on_identity_conflict(cs, monkeypatch):
    """An identity hold that opens after the first checks is a hold on this dispatch, never an end to the countersign:
    nothing is written at the provider, the same row looks again, and once the hold is resolved it signs once."""
    app = issued(cs, monkeypatch)
    real = provider.countersign
    opened = []

    def hold_opens_before_the_write(*args, **kwargs):
        if not opened:
            opened.append(
                open_item("identity_conflict", "synthetic-bbl18-5", application=app)
            )
        return real(*args, **kwargs)

    monkeypatch.setattr(provider, "countersign", hold_opens_before_the_write)
    instance = applicant_signs(cs, app)
    reads_now()
    action = countersign_actions().get()
    assert (action.status, action.last_error) == ("queued", "identity_held")
    assert not trpc(cs, "envelope.field.sign") and not trpc(
        cs, "recipient.completeDocumentWithToken"
    )
    assert not ApplicationEvent.objects.filter(
        application=app, kind="agreement_countersigned"
    ).exists()
    resolve_item(opened[0], code="reviewed", actor_ref="test")
    due_now(countersign.COUNTERSIGN)
    run_worker()
    assert countersign_actions().get().status == "done"
    assert cs.fake.envelopes[instance.envelope_id]["_countersigned"] == [COMPANY]
    assert len(trpc(cs, "recipient.completeDocumentWithToken")) == 1


def test_bbl18_5_a_held_countersign_makes_no_provider_read_and_no_journal_entry(
    cs, monkeypatch
):
    """The identity hold is checked before the first provider read and before the `begun` entry: a held case costs nothing
    each cycle, and the row waits and looks again."""
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    item = open_item("identity_conflict", "synthetic-bbl18-5-early", application=app)
    reads = []

    class Counting:
        def __getattr__(self, name):
            return getattr(provider, name)

        def read(self, *args, **kwargs):
            reads.append(args)
            return provider.read(*args, **kwargs)

    monkeypatch.setattr(countersign, "provider", Counting())
    with transaction.atomic():
        countersign.enqueue(
            AgreementInstance.objects.select_related("application").get(pk=instance.pk)
        )
    run_worker()
    action = countersign_actions().get()
    assert (action.status, action.last_error) == ("queued", "identity_held")
    assert reads == [] and journal_entries() == []
    assert not trpc(cs, "envelope.field.sign")
    resolve_item(item, code="reviewed", actor_ref="test")
    due_now(countersign.COUNTERSIGN)
    run_worker()
    assert countersign_actions().get().status == "done" and len(reads) >= 1
