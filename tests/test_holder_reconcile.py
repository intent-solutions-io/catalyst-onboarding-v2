"""catalyst-v2-bbl.23.2: the TEMPORARY one-time reconciliation of existing mailbox holders
(`provisioning.reconcile`). Removed with the command after the initiative.

The command runs in process as the migration owner against the fake mail host and signing service; the worker and the
release run as the application role. Synthetic people and addresses only.
"""

import hashlib
import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.db.models.functions import Now

from applications import members
from applications.models import (
    Application,
    ApplicationEvent,
    ContactChallenge,
    Invitation,
    MemberAgreementOnFile,
    Stage,
    SubmissionVersion,
    VersionAdoption,
)
from assessments.models import QualificationDecision
from agreements import signing_mail
from correspondence import staff_actions
from correspondence.models import (
    InboundMessage,
    MessageTemplate,
    MessageTemplateVersion,
    StaffItem,
)
from correspondence.staff_items import open_item
from provisioning import holders, reconcile
from provisioning.models import AddressReservation
from tests.mxroute_fake import FakeMailHost
from tests.test_existing_holder import (  # noqa: F401  (fixture chain and helpers)
    DOMAIN,
    HOLDER,
    a,
    activate,
    admitted,
    approve,
    as_owner,
    c,
    clock,
    complete,
    d,
    ev,
    g,
    grant,
    h,
    k,
    mailbox,
    mode,
    nda,
    no_credential,
    of,
    only_reads,
    owner_command,
    p2,
    pv,
    release_one,
    run_worker,
    sign_and_settle,
    staff,
    stage,
    tls,
    verified_application,
)
from tests.test_agreement_custody import reads_now
from tests.test_countersign_release import COMPANY, PDF, company_templates
from tests.test_intake_notice import real_version
from tests.test_onboarding_sources import TENANT
from workflow import journal
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_nda import writer_tag

MAILBOX = f"{HOLDER}@{DOMAIN}"
CONTACT = "ada.private@example.test"
NAME = "Ada Example"
VERSION = "Version 1"


@pytest.fixture
def env(pv, request):  # noqa: F811
    """The provisioning estate in V2-records mode, with a recorder and a second named verifier."""
    for codename in ("pause_automation", "resume_automation"):
        grant(pv, pv.approver, codename)
    pv.verifier = grant(pv, pv.decider, "approve_provisioning")
    pv.recorder = pv.approver
    pv.request = request
    mailbox()
    return pv


def in_mode(env):
    """V2-records mode, as in production: it answers provider steps for the one signing tenant and writer."""
    env.settings = env.request.getfixturevalue("mode")
    env.settings.CATALYST_AGREEMENT_TENANT_SHA256 = TENANT
    env.settings.CATALYST_AGREEMENT_WRITER_SHA256 = writer_tag(TENANT)


def service_signing(env, settings):
    """The production distribution: the service sends its own signing link and the company countersigns."""
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "SIGNER"
    company_templates(env, "SIGNER")
    env.fake.download = (200, "application/pdf", PDF)
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    # Two version numbers: the helper names its approving account after the number.
    for version, key in enumerate(
        ("agreement_link_nda", "agreement_link_user_agreement"), start=2
    ):
        real_version(env.committed, key, version, "Hello $display_name, sign at $link.")


def both_sign(env, app, key):
    instance = of(app, key).get()
    env.fake.sign(instance.envelope_id, 0, complete=False)
    env.fake.sign(instance.envelope_id, 1)
    reads_now()
    run_worker()
    return instance


# --- helpers ------------------------------------------------------------------------------------------------------


def document(*people):
    return json.dumps({"people": list(people)})


def reconcile_step(env, step, raw, apply=True, user=None, digest=None):
    user = user or (env.verifier if step == "confirm" else env.recorder)
    args = ["--step", step, "--username", user.username]
    if apply:
        args += ["--apply", "--approval-ref", "owner-2026-test"]
    if step == "confirm" or digest:
        args += ["--input-sha256", digest or _sha(raw)]
    return owner_command("catalyst_holder_reconcile", *args, stdin=raw)


def _sha(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def outcomes(report):
    return [e.get("code", e["outcome"]) for e in report["entries"]]


def envelope(env, *addresses, signed=True):
    """A completed historical envelope at the signing service that V2 never made."""
    made = env.fake.add_envelope(
        template_ref=env.template.provider_template_ref,
        external_id=f"historic-{len(env.fake.envelopes)}",
        status="PENDING",
        recipients=[{"id": 7001 + i, "email": a} for i, a in enumerate(addresses)],
    )
    if signed:
        for index in range(len(addresses)):
            env.fake.sign(made["id"], index)
    return made["id"]


def person(env, *agreements, **changes):
    """A new-person entry: `agreements` are the keys on file, signed by the contact."""
    contact = changes.get("email", CONTACT)
    entry = {
        "display_name": NAME,
        "email": contact,
        "contact_evidence": "signed_envelope" if agreements else "company_mailbox",
        "mailbox_local_part": HOLDER,
        "mailbox_evidence_kind": "owner_determination",
        "mailbox_evidence_ref": "signed record 7",
        "nda_version": None,
        "nda_envelope_id": None,
        "user_agreement_version": None,
        "user_agreement_envelope_id": None,
        "verified_by": env.verifier.username,
        "erasure_checked": True,
        "checked_cases": [],
    }
    for key in agreements:
        entry[f"{key}_version"] = VERSION
        entry[f"{key}_envelope_id"] = envelope(env, contact)
    if not agreements:
        entry["email"] = changes.get("email", MAILBOX)
    return entry | changes


def existing(env, app, **changes):
    return {
        "application_ref": str(app.public_ref),
        "email": app.email,
        "mailbox_local_part": HOLDER,
        "mailbox_evidence_kind": "owner_determination",
        "mailbox_evidence_ref": "signed record 7",
        "verified_by": env.verifier.username,
        "erasure_checked": True,
    } | changes


def ran(env, step, raw, expected):
    report, failure = reconcile_step(env, step, raw)
    assert outcomes(report) == [expected], report
    accepted = expected in ("recorded", "confirmed", "started", "unchanged")
    assert bool(failure) is not accepted, report
    return report["entries"][0]


def through(env, raw, *steps):
    words = {"record": "recorded", "confirm": "confirmed", "start": "started"}
    for step in steps:
        ran(env, step, raw, words[step])


def case():
    return Application.objects.get(events__kind=reconcile.EVENT)


def rows():
    return {
        model.__name__: model.objects.count()
        for model in (
            Application,
            SubmissionVersion,
            ContactChallenge,
            VersionAdoption,
            ApplicationEvent,
            AutomationPause,
            AddressReservation,
            MemberAgreementOnFile,
            QualificationDecision,
            PendingAction,
            StaffItem,
        )
    } | {"journal": len(journal.read())}


def quiet(env):
    return len(env.server.messages), len(env.fake.emails), len(env.fake.envelopes)


# --- the dry run and the record -----------------------------------------------------------------------------------


def test_bbl25_30_reconcile_dry_run_writes_nothing(env):
    in_mode(env)
    raw = document(person(env, "user_agreement"))
    before, sent = rows(), quiet(env)
    report, failure = reconcile_step(env, "record", raw, apply=False)
    assert (failure, outcomes(report)) == ("", ["recorded"])
    assert report["dry_run"] is True and report["groups"] == {"ua_only": 1}
    assert report["input_sha256"] == _sha(raw)
    assert rows() == before and quiet(env) == sent
    only_reads()
    assert {r["method"] for r in env.fake.requests} <= {"GET"}


def test_bbl25_30_reconcile_record_is_paused_and_unadmitted(env):
    in_mode(env)
    env.settings.CATALYST_TWENTY_PROJECTION = True
    raw = document(person(env, "nda", "user_agreement"))
    sent = quiet(env)
    entry = ran(env, "record", raw, "recorded")
    assert entry["flags"] == ["paused_now"]
    app = case()
    assert app.stage == Stage.CONTACT_VERIFIED and app.contact_verified_at
    version = app.versions.get()
    assert (version.origin, version.version_number) == ("holder_record", 1)
    assert version.submitted_fields == {"name": NAME, "email": CONTACT}
    assert app.adoptions.get().via_challenge.email_at_issue == CONTACT
    assert not app.events.filter(kind="contact_verified").exists()
    data = app.events.get(kind=reconcile.EVENT).data
    assert data["verifier"] == f"user:{env.verifier.pk}"
    assert data["approval_ref"] == "owner-2026-test"
    assert "@" not in json.dumps(data) and HOLDER not in json.dumps(data)
    assert AutomationPause.objects.get().reason == reconcile.PAUSE_REASON
    assert holders.state(app).code == "existing_mailbox_needs_confirmation"
    assert not app.qualification_decisions.exists()
    assert not MemberAgreementOnFile.objects.exists()
    run_worker()
    projected = PendingAction.objects.get(kind="twenty_project")
    assert (projected.status, projected.last_error) == (
        "done",
        "holder_record_not_projected",
    )
    assert not PendingAction.objects.exclude(kind="twenty_project").filter(
        subject_id=app.public_ref
    )
    assert quiet(env) == sent
    only_reads()


def test_bbl25_30_reconcile_confirm_admits_and_credits(env):
    in_mode(env)
    raw = document(person(env, "user_agreement"))
    through(env, raw, "record", "confirm")
    app = case()
    assert app.stage == Stage.ADMITTED
    decision = app.qualification_decisions.get()
    assert (decision.outcome, decision.human_only_code, decision.run) == (
        "admit",
        "existing_holder",
        None,
    )
    assert decision.human_only_reason == reconcile.ADMISSION_REASON
    assert decision.actor_ref == f"user:{env.verifier.pk}"
    assert decision.policy_ref == "existing-holder:owner-2026-test"
    row = MemberAgreementOnFile.objects.get()
    assert row.covers == {"user_agreement": VERSION}
    assert row.recorded_by == f"holder reconciliation user {env.verifier.pk}"
    assert "provider read at reconciliation" in members.describe(app)
    assert holders.state(app).name == "verified"
    assert PendingAction.objects.get(kind="issue_nda").status == "held"
    assert AutomationPause.objects.exists()
    ran(env, "confirm", raw, "unchanged")


def test_bbl25_30_reconcile_rerun_is_unchanged_and_changed_is_refused(env):
    in_mode(env)
    entry = person(env, "user_agreement")
    raw = document(entry)
    ran(env, "confirm", raw, "not_recorded")
    through(env, raw, "record")
    ran(env, "start", raw, "not_confirmed")
    through(env, raw, "confirm", "start")
    before = rows()
    ran(env, "record", raw, "unchanged")
    ran(env, "confirm", raw, "unchanged")
    ran(env, "start", raw, "unchanged")
    assert rows() == before
    for change in (
        {"mailbox_evidence_ref": "signed record 8"},
        {"user_agreement_version": "Version 2"},
        {"display_name": "Grace Example"},
    ):
        other = document(entry | change)
        ran(env, "record", other, "changed_since_recorded")
    assert rows() == before
    Application.objects.filter(pk=case().pk).update(stage=Stage.CLOSED)
    for step in ("record", "confirm", "start"):
        ran(env, step, raw, "case_ended")


# --- refusals -----------------------------------------------------------------------------------------------------


def invite(address):
    with as_owner():
        Invitation.objects.create(
            email_key=address,
            issued_by="synthetic",
            expires_at=Now() + timedelta(days=1),
        )


def on_file_for_the_mailbox(env, entry):
    invite(MAILBOX)
    with as_owner():
        members.record(MAILBOX, {"nda": "Version 9"}, "owner probe")


def known_address(env, entry):
    Application.objects.create(
        email=CONTACT, email_key=CONTACT, display_name="Grace Example"
    )


def same_name(env, entry):
    Application.objects.create(
        email="grace@example.test",
        email_key="grace@example.test",
        display_name=NAME.upper(),
    )


def mail_waiting(env, entry):
    InboundMessage.objects.create(
        mailbox_ref="synthetic-mailbox",
        message_id_header="<waiting@example.test>",
        from_address=CONTACT,
        from_normalized=CONTACT,
        auto_markers={},
        size=10,
        original_sha256="a" * 64,
        derived_text="Synthetic text.",
        classification="human",
    )


def claimed_envelope(env, entry):
    other = verified_application("grace@example.test")
    ApplicationEvent.objects.create(
        application=other,
        kind="adopted_existing_member",
        actor_type="system",
        data={"ua_envelope_id": entry["user_agreement_envelope_id"]},
    )


def mailbox_gone(env, entry):
    FakeMailHost.mailboxes.clear()


REFUSALS = {
    "field_invalid": (None, {"erasure_checked": False}),
    "nda_only_needs_decision": (
        None,
        {"user_agreement_version": None, "user_agreement_envelope_id": None},
    ),
    "contact_evidence_failed": (None, {"contact_evidence": "company_mailbox"}),
    "envelope_not_proven": (None, {"user_agreement_envelope_id": "envelope_missing"}),
    "envelope_already_claimed": (claimed_envelope, {}),
    "address_already_known": (known_address, {}),
    "on_file_record_conflicts": (on_file_for_the_mailbox, {}),
    "name_matches_case": (same_name, {}),
    "unsettled_mail": (mail_waiting, {}),
    "existing_mailbox_absent": (mailbox_gone, {}),
}


@pytest.mark.parametrize("code", sorted(REFUSALS))
def test_bbl25_30_reconcile_refusals_write_nothing(env, code):
    in_mode(env)
    prepare, changes = REFUSALS[code]
    agreements = (
        ("nda", "user_agreement") if "nda_only" in code else ("user_agreement",)
    )
    entry = person(env, *agreements) | changes
    if prepare:
        prepare(env, entry)
    before = rows()
    report, failure = reconcile_step(env, "record", document(entry))
    assert outcomes(report) == [code], report
    assert failure == "refused (entries_refused): see the codes above"
    assert rows() == before
    only_reads()


def test_bbl25_30_reconcile_refuses_an_unsigned_envelope_and_an_invited_contact(env):
    in_mode(env)
    entry = person(env, "user_agreement")
    unsigned = entry | {
        "user_agreement_envelope_id": envelope(env, CONTACT, signed=False)
    }
    stranger = entry | {
        "user_agreement_envelope_id": envelope(env, "grace@example.test")
    }
    before = rows()
    for bad in (unsigned, stranger):
        ran_refused(env, bad, "envelope_not_proven")
    invite(CONTACT)
    ran_refused(env, entry, "address_already_known")
    assert rows() == before


def ran_refused(env, entry, code):
    report, failure = reconcile_step(env, "record", document(entry))
    assert failure and outcomes(report) == [code], report


def test_bbl25_30_reconcile_refuses_an_existing_case_it_cannot_prove(env):
    in_mode(env)
    app = verified_application(CONTACT)
    before = rows()
    ran_refused(
        env,
        existing(env, app, application_ref="00000000-0000-4000-8000-000000000000"),
        "case_not_found",
    )
    ran_refused(
        env,
        existing(env, app, email="grace@example.test"),
        "case_identity_mismatch",
    )
    assert rows() == before
    Application.objects.filter(pk=app.pk).update(stage=Stage.ACTIVE)
    ran_refused(env, existing(env, app), "core_refused_stage_not_eligible")
    Application.objects.filter(pk=app.pk).update(stage=Stage.CLOSED)
    ran_refused(env, existing(env, app), "case_ended")
    assert rows() == before


def test_bbl25_30_reconcile_file_and_actor_refusals(env, settings, monkeypatch):
    in_mode(env)
    entry = person(env, "user_agreement")
    raw = document(entry)
    before = rows()

    def whole(code, step="record", text=raw, **kwargs):
        report, failure = reconcile_step(env, step, text, **kwargs)
        assert report["code"] == code and failure == f"refused ({code})", report

    whole("input_invalid", text="{")
    whole("input_invalid", text=document(entry | {"extra": "value"}))
    whole("input_invalid", text='{"people": [], "people": []}')
    for twin in (
        {"email": CONTACT.upper()},
        {"mailbox_local_part": HOLDER},
        {"display_name": NAME.upper()},
    ):
        other = entry | {
            "email": "grace@example.test",
            "display_name": "Grace Example",
            "mailbox_local_part": "grace.holder",
            "user_agreement_envelope_id": "envelope_other",
        }
        whole("duplicate_in_file", text=document(entry, other | twin))
    whole("actor_not_permitted", user=env.op1)
    whole("actor_not_permitted", step="start", user=env.verifier)
    whole("input_changed", step="confirm", digest="0" * 64)
    report, failure = owner_command(
        "catalyst_holder_reconcile",
        "--step",
        "record",
        "--username",
        env.recorder.username,
        "--apply",
        stdin=raw,
    )
    assert report["code"] == "approval_ref_invalid"
    # The same person as recorder and verifier, and a verifier without the grants.
    ran_refused(env, entry | {"verified_by": env.recorder.username}, "field_invalid")
    ran_refused(env, entry | {"verified_by": env.op1.username}, "actor_not_permitted")
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "seven_sources"
    whole("records_mode_ended")
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    with monkeypatch.context() as patch:
        patch.setattr(journal, "configured", lambda: False)
        whole("journal_unavailable")
    with pytest.raises(CommandError, match="not_the_owner"):
        call_command(
            "catalyst_holder_reconcile",
            "--step",
            "record",
            "--username",
            env.recorder.username,
        )
    assert rows() == before


# --- to the active member -----------------------------------------------------------------------------------------


def test_bbl25_30_reconcile_both_on_file_reaches_active_with_no_envelope_or_mail(env):
    in_mode(env)
    raw = document(person(env, "nda", "user_agreement"))
    sent = quiet(env)
    through(env, raw, "record", "confirm")
    approve(env)
    entry = ran(env, "start", raw, "started")
    assert entry["flags"] == ["admission_held"]
    activate()
    run_worker()
    app = case()
    assert app.stage == Stage.AGREEMENTS_COMPLETE
    assert release_one(app) == "attached_existing_mailbox"
    assert stage(app) == Stage.ACTIVE and quiet(env) == sent
    assert not app.approved_messages.exists()
    no_credential(app)
    only_reads()


def test_bbl25_30_reconcile_nothing_signed_issues_both_then_attaches(env):
    in_mode(env)
    service_signing(env, env.settings)
    raw = document(person(env))
    through(env, raw, "record", "confirm", "start")
    activate()
    run_worker()
    app = case()
    assert app.email == MAILBOX
    for key in ("nda", "user_agreement"):
        instance = of(app, key).get()
        signers = env.fake.envelopes[instance.envelope_id]["recipients"]
        assert MAILBOX in {r["email"] for r in signers}
        # The service's own signing link for this agreement went to the mailbox, the contact on the case.
        assert app.events.filter(
            kind="agreement_link_sent", data__instance=str(instance.public_id)
        ).exists()
        assert mail.outbox[-1].to == [MAILBOX]
        both_sign(env, app, key)
    assert release_one(app) == "attached_existing_mailbox"
    no_credential(app)
    only_reads()


def test_bbl25_30_reconcile_user_agreement_only_issues_the_nda_only(env):
    in_mode(env)
    service_signing(env, env.settings)
    raw = document(person(env, "user_agreement"))
    through(env, raw, "record", "confirm", "start")
    activate()
    run_worker()
    app = case()
    assert of(app, "nda").exists() and not of(app, "user_agreement").exists()
    both_sign(env, app, "nda")
    assert not of(app, "user_agreement").exists()
    assert release_one(app) == "attached_existing_mailbox"
    no_credential(app)


def test_bbl25_30_reconcile_existing_case_records_the_mailbox_only(env, monkeypatch):
    app = complete(env, monkeypatch)
    in_mode(env)
    raw = document(existing(env, app))
    events = app.events.filter(kind=reconcile.EVENT)
    decisions = app.qualification_decisions.count()
    entry = ran(env, "record", raw, "recorded")
    assert entry["flags"] == ["paused_now"]
    through(env, raw, "confirm")
    assert app.qualification_decisions.count() == decisions and not events.exists()
    assert not MemberAgreementOnFile.objects.exists()
    open_item("identity_conflict", "synthetic", application=app)
    ran(env, "start", raw, "case_has_open_item")
    StaffItem.objects.filter(reason_code="identity_conflict").update(status="resolved")
    through(env, raw, "start")
    assert release_one(app) == "attached_existing_mailbox"


def test_bbl25_30_reconcile_start_refuses_someone_elses_pause(env, monkeypatch):
    app = complete(env, monkeypatch)
    in_mode(env)
    raw = document(existing(env, app))
    staff_actions.pause(app.pk, env.recorder, "Held for a synthetic question")
    entry = ran(env, "record", raw, "recorded")
    assert entry["flags"] == []
    through(env, raw, "confirm")
    ran(env, "start", raw, "paused_by_someone_else")
    assert AutomationPause.objects.exists()


def test_bbl25_30_reconcile_output_names_no_person(env, monkeypatch, caplog):
    in_mode(env)
    entry = person(env, "user_agreement")
    raw = document(entry)
    secrets = [NAME, CONTACT, HOLDER, entry["user_agreement_envelope_id"]]
    texts = []
    for step, apply in (("record", False), ("record", True), ("confirm", True)):
        report, failure = reconcile_step(env, step, raw, apply=apply)
        assert not failure
        texts.append(json.dumps(report))
    secrets.append(str(case().public_ref))

    def broken(*args, **kwargs):
        raise IntegrityError(f"Key (email)=({CONTACT}) already exists, {NAME}")

    monkeypatch.setattr(reconcile.staff_actions, "resume", broken)
    report, failure = reconcile_step(env, "start", raw)
    assert outcomes(report) == ["unexpected_IntegrityError"]
    texts += [json.dumps(report), failure, caplog.text]
    for text in texts:
        for value in secrets:
            assert value.lower() not in text.lower()
