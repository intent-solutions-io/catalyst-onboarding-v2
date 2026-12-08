"""One applicant, production business settings, isolated PostgreSQL and synthetic providers."""

from datetime import timedelta
from io import StringIO
import json
import time

import pytest

from django.core import mail
from django.core.management import call_command
from django.test import override_settings

from agreements import provider
from agreements.models import CountersignClaim
from workflow.models import PendingAction
from tests.mxroute_stub import StubbedMXrouteHost
from assessments import agent, live
from assessments.models import QualificationDecision
from tests.test_agreements import a, c, d, ev, g, p2, tls  # noqa: F401
from tests.test_agreement_completion import h  # noqa: F401
from tests.test_agreement_custody import k  # noqa: F401
from tests.test_onboarding_sources import publisher_estate  # noqa: F401
from tests.test_assessment import scripted
from tests.test_countersign_release import (
    COMPANY,
    SIGNATURE,
    applicant_signs,
    company_templates,
)
from tests.test_evidence import apply
from tests.test_intake_notice import real_version
from tests.test_invitation import ensure_notice_templates
from tests.test_verification_wording import approve_real
from tests.test_live_safety import record_approval
from tests.test_outbound import run_worker
from tests.test_parity_mxroute import mx, otp, password_template  # noqa: F401
from tests.test_production_admission import activate, reported


@pytest.mark.parametrize(
    "manual_company_signature",
    [False, True],
    ids=["unattended", "manual-countersignature"],
)
def test_native_intake_to_delivered_mailbox(
    otp, settings, monkeypatch, manual_company_signature, reconciled_synthetic_sources
):
    ensure_notice_templates()
    approve_real(otp.committed)
    real_version(
        otp.committed, "data_notice", 2, "Synthetic automated assessment notice."
    )
    password_template(otp)
    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "APPROVER"
    settings.CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE = SIGNATURE
    settings.CATALYST_AGREEMENT_COUNTERSIGN = "automatic"
    settings.CATALYST_RELEASE_MODE = "automatic"
    settings.CATALYST_AGREEMENT_READ_INTERVAL_SECONDS = 3
    settings.CATALYST_AGREEMENT_READ_MIN_INTERVAL_SECONDS = 0
    company_templates(otp)
    activate(settings)
    settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v6"
    settings.CATALYST_SELECTION_POLICY_PACKS = {"SP-PRACTICE-1": "assessment_v6"}
    settings.CATALYST_ASSESSMENT_LIVE_BASE_URL = "https://model.example.org/v1"
    settings.CATALYST_PROVIDER_ALLOWED_HOSTS = ["model.example.org"]
    settings.CATALYST_ASSESSMENT_API_KEY = "synthetic-never-sent"
    settings.CATALYST_MINIMAX_REQUESTS_PER_MINUTE = 10
    record_approval(otp.committed)
    result, _, source = reported()
    text = source.items["C1"].text
    seen = scripted(monkeypatch, result.model_dump())
    monkeypatch.setattr(live, "build", lambda *args, **kwargs: agent.TEST_MODEL)
    monkeypatch.setattr(agent._models, "ALLOW_MODEL_REQUESTS", False)

    # Select the repository's loopback-only transport inside the synthetic provider
    # exchange. Workflow handlers, authority, scheduling and custody run normally.
    exchange = provider.exchange

    def local_exchange(*args, **kwargs):
        with override_settings(CATALYST_ENV="test"):
            return exchange(*args, **kwargs)

    monkeypatch.setattr(provider, "exchange", local_exchange)
    monkeypatch.setattr(
        StubbedMXrouteHost,
        "_base",
        override_settings(CATALYST_ENV="test")(StubbedMXrouteHost._base),
    )
    app = apply(otp, contribution=text, reason=text)
    run_worker()
    app.refresh_from_db()
    assert seen["calls"] == 1
    assert (
        QualificationDecision.objects.get(application=app).reason_code
        == "routine_advance"
    )
    for kind in ("nda", "user_agreement"):
        instance = applicant_signs(otp, app, kind)
        if manual_company_signature and kind == "nda":
            otp.fake.sign(instance.envelope_id, 1)
        deadline = time.monotonic() + 45
        while instance.custody_status != "stored_verified":
            assert time.monotonic() < deadline, (
                kind,
                instance.signing_status,
                instance.custody_status,
            )
            time.sleep(0.25)
            run_worker()
            instance.refresh_from_db()
    run_worker()
    app.refresh_from_db()
    assert app.stage == "active", list(
        PendingAction.objects.values_list("kind", "status", "last_error")
    )
    kinds = set(app.events.values_list("kind", flat=True))
    assert {
        "submission_received",
        "verification_sent",
        "contact_verified",
        "evidence_collection_complete",
        "assessment_completed",
        "routine_policy_evaluated",
        "agreements_activated",
        "agreement_countersigned",
        "provisioning_released",
        "provisioning_verified",
        "provisioning_welcome_password_sent",
        "provisioning_activated",
    } <= kinds
    assert not app.events.filter(actor_type="staff").exists()
    assert not app.events.filter(actor_ref__startswith="owner_command").exists()
    assert CountersignClaim.objects.filter(
        instance__application=app, state="signed", last_code=""
    ).count() == (1 if manual_company_signature else 2)
    assert otp.imap.logins == 1
    welcomes = [message for message in mail.outbox if message.subject == "Your mailbox"]
    assert len(welcomes) == 1 and welcomes[0].to == [app.email]
    assert [method for method, _ in otp.stub.calls].count("POST") == 1
    day = app.created_at.date()
    out = StringIO()
    call_command(
        "catalyst_health",
        "--onboarding-window",
        str(day),
        str(day + timedelta(days=1)),
        stdout=out,
    )
    snapshot = json.loads(out.getvalue())
    assert snapshot["origins"] == {"native": 1}
    assert len(snapshot["stages"]) == 16
    assert sum(snapshot["stages"].values()) == snapshot["stages"]["active"] == 1
    assert (
        snapshot["native_core_completed"] == snapshot["confirmed_intake_profiles"] == 1
    )
    route = (
        "intervention_or_actor_unknown"
        if manual_company_signature
        else "routine_chain_operator_provenance_unknown"
    )
    assert snapshot["native_active_routes"] == {route: 1}
    assert snapshot["routine_chain_without_recorded_staff"] == int(
        not manual_company_signature
    )
    assert (
        snapshot["mailbox_create_timing_cases"]
        == snapshot["verification_send_timing_cases"]
        == 1
    )
    assert snapshot["exclusive_provider_wait_seconds"] is None
    assert snapshot["fully_unattended_count"] is None
    assert (
        snapshot["completion_duration_cases"] == snapshot["contact_duration_cases"] == 1
    )
    assert (
        snapshot["median_native_core_completion_seconds"]
        >= snapshot["median_native_intake_to_contact_seconds"]
    )
    assert str(app.public_ref) not in out.getvalue()
    assert app.email not in out.getvalue()
    # Another ordinary worker pass cannot create a second mailbox or deliver another credential.
    run_worker()
    assert [method for method, _ in otp.stub.calls].count("POST") == 1
    assert otp.imap.logins == 1
    assert (
        len([message for message in mail.outbox if message.subject == "Your mailbox"])
        == 1
    )
    assert app.events.filter(kind="provisioning_welcome_password_sent").count() == 1

    # A later inventory migration adds a mandatory agreement. Past activation alone
    # cannot satisfy the new inventory, even though the mailbox still exists.
    owner = otp.committed.connect("owner", autocommit=True)
    owner.execute(
        'INSERT INTO agreements_agreementtype (key, "order", required, gate) VALUES (%s, %s, true, %s)',
        ["extra_synthetic", 99, "signing_and_custody"],
    )
    try:
        out = StringIO()
        call_command(
            "catalyst_health",
            "--onboarding-window",
            str(day),
            str(day + timedelta(days=1)),
            stdout=out,
        )
        changed = json.loads(out.getvalue())
        assert changed["native_active_incomplete_evidence"] == 1
        assert (
            changed["native_core_completed"]
            == changed["completion_duration_cases"]
            == 0
        )
        assert changed["median_native_core_completion_seconds"] is None
    finally:
        owner.execute(
            "DELETE FROM agreements_agreementtype WHERE key = %s", ["extra_synthetic"]
        )


def test_independent_source_coverage_binds_the_first_credential_to_the_same_new_mailbox(
    tmp_path, monkeypatch, capsys
):
    import os
    import time
    from workflow import onboarding_guard, onboarding_receipts as receipts

    scope = {
        "effect": "provision_welcome_password",
        "input": "synthetic-new-mailbox-setup",
    }
    key = receipts.digest(scope)
    observed = int(time.time())
    for source, finding in receipts.required_findings(scope["effect"]).items():
        (tmp_path / source).mkdir(mode=0o700)
        (tmp_path / source / (key + ".json")).write_text(
            json.dumps(
                {
                    "scope": key,
                    "finding": finding,
                    "receipt_sha256": receipts.digest(["synthetic", source]),
                    "observed_at": observed,
                    "expires_at": observed + 60,
                }
            )
        )

    args = [
        "--scope",
        key,
        "--effect",
        scope["effect"],
        "--observations",
        str(tmp_path),
    ]
    receipts.main(args)
    ready = tmp_path / "ready"
    ready.mkdir(mode=0o700)
    bundle = ready / (key + ".json")
    bundle.write_text(capsys.readouterr().out)
    bundle.chmod(0o640)
    monkeypatch.setattr(onboarding_guard, "DIRECTORY", ready)
    monkeypatch.setattr(onboarding_guard, "TRUSTED_UID", os.getuid())
    assert onboarding_guard.independent_disposition(scope) == ""
    assert (
        onboarding_guard.independent_disposition({**scope, "input": "other-setup"})
        == onboarding_guard.HISTORY
    )
    data = json.loads(bundle.read_text())
    for field, value in [
        ("finding", "prior_account"),
        ("unnecessary_private_note", "synthetic"),
        ("scope", receipts.digest("other-subject")),
        ("observed_at", observed + 300),
        ("expires_at", observed - 1),
    ]:
        bundle.write_text(
            json.dumps({**data, "mailbox": {**data["mailbox"], field: value}})
        )
        assert (
            onboarding_guard.independent_disposition(scope) == onboarding_guard.INVALID
        )
    # The estate publisher provides one bounded regular export at each named source.
    # A missing export or a reference to another location cannot issue a clearance.
    membership = tmp_path / "membership" / (key + ".json")
    saved = tmp_path / "previous-export"
    membership.rename(saved)
    membership.symlink_to(saved)
    with pytest.raises(SystemExit) as refused:
        receipts.main(args)
    assert refused.value.code == 1
    assert capsys.readouterr().out == ""
    membership.unlink()
    with pytest.raises(SystemExit) as refused:
        receipts.main(args)
    assert refused.value.code == 1
    assert capsys.readouterr().out == ""


def test_erasure_reconciliation_evidence_is_specific_to_one_historical_adoption(
    tmp_path, monkeypatch
):
    import os
    from workflow import onboarding_guard, onboarding_receipts as receipts

    scope = {
        "effect": "historical_member_adoption",
        "input": receipts.digest("reviewed entry"),
    }
    key = receipts.digest(scope)
    observed = int(time.time())
    monkeypatch.setattr(onboarding_guard, "DIRECTORY", tmp_path)
    monkeypatch.setattr(onboarding_guard, "TRUSTED_UID", os.getuid())
    bundle = tmp_path / (key + ".json")
    assert onboarding_guard.independent_disposition(scope) == onboarding_guard.HISTORY
    facts = {
        source: {
            "scope": key,
            "finding": finding,
            "receipt_sha256": receipts.digest(["synthetic adoption evidence", source]),
            "observed_at": observed,
            "expires_at": observed + 60,
        }
        for source, finding in receipts.required_findings(
            "historical_member_adoption"
        ).items()
    }
    assert facts["django_history"]["finding"] == "prior_erased_adoption_excluded"
    assert facts["agreements"]["finding"] == "historical_instruments_unclaimed"
    assert facts["membership"]["finding"] == "existing_member_verified"
    bundle.write_text(json.dumps(facts))
    bundle.chmod(0o640)
    assert onboarding_guard.independent_disposition(scope) == ""
    assert (
        onboarding_guard.independent_disposition({**scope, "input": "different"})
        == onboarding_guard.HISTORY
    )
    for source in ("django_history", "membership", "agreements", "correspondence"):
        effects = {
            **facts,
            source: {
                **facts[source],
                "finding": receipts.required_findings("initial_welcome")[source],
            },
        }
        bundle.write_text(json.dumps(effects))
        assert (
            onboarding_guard.independent_disposition(scope) == onboarding_guard.INVALID
        )


def test_authenticated_publication_withdraws_invalid_or_substituted_sources(
    tmp_path, monkeypatch
):
    import fcntl
    import hashlib
    import os
    from workflow import onboarding_guard, onboarding_receipts as receipts

    now = int(time.time())
    effect = "provision_welcome_password"
    scope = {"effect": effect, "input": "synthetic-new-mailbox"}
    key = receipts.digest(scope)
    sources = tmp_path / "sources"
    ready = tmp_path / "ready"
    sources.mkdir(mode=0o700)
    ready.mkdir(mode=0o700)
    monkeypatch.setattr(onboarding_guard, "DIRECTORY", ready)
    monkeypatch.setattr(onboarding_guard, "TRUSTED_UID", os.geteuid())
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    uids = {}
    # The hosted runner is a single unprivileged UID. Model only the other
    # publishers' UID metadata; file operations/permissions are real.
    synthetic_owners = {}
    get_stat = os.fstat

    class TestOwner:
        def __init__(self, stat_result, uid):
            self.stat_result = stat_result
            self.st_uid = uid

        def __getattr__(self, attr):
            return getattr(self.stat_result, attr)

    def fstat(fd):
        actual = get_stat(fd)
        owner = synthetic_owners.get((actual.st_dev, actual.st_ino))
        return actual if owner is None else TestOwner(actual, owner)

    for index, (source, finding) in enumerate(
        receipts.required_findings(effect).items()
    ):
        directory = sources / source
        directory.mkdir(mode=0o700)
        (directory / "evidence").mkdir(mode=0o700)
        uid = uids[source] = os.geteuid() + index + 1
        fact = {
            "scope": key,
            "finding": finding,
            "observed_at": now,
            "expires_at": now + 60,
        }
        raw = json.dumps({"source": source, "effect": effect, **fact}).encode()
        ref = hashlib.sha256(raw).hexdigest()
        manifest = directory / "evidence" / (ref + ".json")
        manifest.write_bytes(raw)
        export = directory / (key + ".json")
        export.write_text(json.dumps({**fact, "receipt_sha256": ref}))
        for path in (manifest, export):
            path.chmod(0o640)
        for path in (directory, directory / "evidence", manifest, export):
            st = path.stat()
            synthetic_owners[(st.st_dev, st.st_ino)] = uid
    monkeypatch.setattr(receipts.os, "fstat", fstat)
    args = [
        "--scope",
        key,
        "--effect",
        effect,
        "--observations",
        str(sources),
        "--publish-to",
        str(ready),
        "--publisher-uids",
    ]
    owner_map = json.dumps(uids)
    receipts.main([*args, owner_map])
    dest = ready / (key + ".json")
    assert dest.stat().st_mode & 0o777 == 0o640
    assert onboarding_guard.independent_disposition(scope) == ""
    assert (
        onboarding_guard.independent_disposition({**scope, "input": "old-mailbox"})
        == onboarding_guard.HISTORY
    )

    def refuses(bindings=owner_map):
        with pytest.raises(SystemExit) as refused:
            receipts.main([*args, bindings])
        assert refused.value.code == 1
        assert (
            onboarding_guard.independent_disposition(scope) == onboarding_guard.HISTORY
        )

    for bindings in (
        {**uids, "mailbox": uids["agreements"]},
        {**uids, "mailbox": os.geteuid()},
        {**uids, "mailbox": max(uids.values()) + 1},
    ):
        refuses(json.dumps(bindings))
        receipts.main([*args, owner_map])
    with receipts.open_directory(directory) as locked:
        fcntl.flock(locked, fcntl.LOCK_EX)
        refuses()
    receipts.main([*args, owner_map])
    # A successful source withdrawal does not reach a cached compiled receipt
    # until the next composition. Its original expiration still applies.
    saved = export.read_bytes()
    export.unlink()
    assert onboarding_guard.independent_disposition(scope) == ""
    refuses()
    export.write_bytes(saved)
    export.chmod(0o640)
    st = export.stat()
    synthetic_owners[(st.st_dev, st.st_ino)] = uid
    receipts.main([*args, owner_map])
    export.write_bytes(b'{"finding":"contradictory",' + saved[1:])
    refuses()
    export.write_bytes(saved)
    receipts.main([*args, owner_map])
    original = manifest.read_bytes()
    manifest.write_bytes(original + b" ")
    refuses()
    manifest.write_bytes(original)
    receipts.main([*args, owner_map])
    alias = directory / "alias"
    alias.hardlink_to(export)
    refuses()
    alias.unlink()
    receipts.main([*args, owner_map])
    assert not receipts.verified(json.loads(dest.read_bytes()), key, effect, now + 60)
    monkeypatch.setattr(time, "time", lambda: now + 60)
    refuses()


def test_django_first_verification_source_requires_an_unfulfilled_native_intent(
    tmp_path, client, monkeypatch, privileged_reset
):
    import hashlib
    import os
    from django.core.management.base import CommandError
    from applications.models import Application
    from tests.test_intake import post
    from workflow import onboarding_guard, onboarding_receipts as receipts

    assert post(client).status_code == 302
    app = Application.objects.get()
    action = PendingAction.objects.get(kind="send_verification")
    scope = onboarding_guard.obligation_scope(
        app,
        action.kind,
        input_ref=action.input_ref,
        aliases={app.email_key},
        action_id=action.pk,
    )
    key = receipts.digest(scope)
    source = tmp_path / "django_history"
    source.mkdir(mode=0o700)
    (source / "evidence").mkdir(mode=0o700)
    args = [
        "catalyst_observe_first_verification",
        "--action-id",
        str(action.pk),
        "--scope",
        key,
        "--source-directory",
        str(source),
    ]
    call_command(*args)
    file = source / (key + ".json")
    native = json.loads(file.read_bytes())
    manifest = (source / "evidence" / (native["receipt_sha256"] + ".json")).read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == native["receipt_sha256"]
    assert (
        app.email.encode() not in manifest and app.display_name.encode() not in manifest
    )
    assert json.loads(manifest)["action"] == action.pk
    # Pass the author's real DB observation through the accepted runtime reader.
    # The six other authorities are synthetic; none of them is attested by this adapter.
    ready = tmp_path / "ready"
    ready.mkdir(mode=0o700)
    facts = {
        role: {
            **native,
            "finding": expected,
            "receipt_sha256": receipts.digest([key, role]),
        }
        for role, expected in receipts.required_findings(action.kind).items()
    }
    facts["django_history"] = native
    bundle = ready / (key + ".json")
    bundle.write_text(json.dumps(facts))
    bundle.chmod(0o640)
    monkeypatch.setattr(onboarding_guard, "DIRECTORY", ready)
    monkeypatch.setattr(onboarding_guard, "TRUSTED_UID", os.geteuid())
    with override_settings(CATALYST_ENV="production"):
        assert (
            onboarding_guard.before_dispatch(
                app, action.kind, input_ref=action.input_ref, claim=action
            )
            == ""
        )
    for state in ({"attempts": 1}, {"status": "uncertain"}):
        PendingAction.objects.filter(pk=action.pk).update(**state)
        with pytest.raises(CommandError):
            call_command(*args)
        assert not file.exists()
        PendingAction.objects.filter(pk=action.pk).update(attempts=0, status="queued")
        call_command(*args)
    # First-generation provenance is written only by the migration owner.
    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute(
        """INSERT INTO firstgen_importedrecord
        (v1_table, v1_id, kind, message_id, target, data, run_ref, application_id)
        VALUES ('case', 'fixture', 'synthetic', '', '', '{}', %s, %s)""",
        (app.public_ref, app.pk),
    )
    with pytest.raises(CommandError):
        call_command(*args)
    assert not file.exists() and (source / "evidence").is_dir()


def test_cycle_observes_only_initial_native_nda(otp, monkeypatch, settings):
    from tests.test_agreements import admitted, activate as activate_nda, approve, nda
    from workflow import ledger
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = "1" * 64
    from workflow.onboarding_nda import writer_tag

    settings.CATALYST_AGREEMENT_WRITER_SHA256 = writer_tag("1" * 64)
    app = admitted(otp, monkeypatch)
    approve(otp)
    activate_nda()
    handoff = PendingAction.objects.get(kind="issue_nda", subject_id=app.public_ref)
    req = cycle._request(handoff)
    assert req["input"] == handoff.input_ref
    assert cycle.native(req)["template"] == req["template"]
    with pytest.raises(ValueError):
        cycle.native({**req, "template": "0" * 64})
    assert ledger.run_one({handoff.kind: ledger.handlers()[handoff.kind]})
    assert nda(app).application_id == app.pk
    with pytest.raises(ValueError):
        cycle.native(req)

    instance = nda(app)
    for effect in ("create_agreement", "distribute_agreement"):
        action = PendingAction.objects.get(kind=effect, subject_id=app.public_ref)
        req = cycle._request(action)
        assert cycle.native(req)["provider"] == req["provider"]
        settings.CATALYST_AGREEMENT_TENANT_SHA256 = "2" * 64
        with pytest.raises(ValueError):
            cycle.native(req)
        settings.CATALYST_AGREEMENT_TENANT_SHA256 = "1" * 64
        assert ledger.run_one({effect: ledger.handlers()[effect]})
        assert PendingAction.objects.get(pk=action.pk).status == "done"
        with pytest.raises(ValueError):
            cycle.native(req)
    action = PendingAction.objects.get(
        kind="send_signing_link", subject_id=app.public_ref
    )
    req = cycle._request(action)
    # Draft/missing wording cannot publish a positive for real signing-link delivery.
    if (
        req["provider"]["wording"]["status"] != "approved"
        or req["provider"]["wording"]["synthetic"]
    ):
        with pytest.raises(ValueError):
            cycle.native(req)
    instance.refresh_from_db()
    assert instance.issue_status == "issued"
    assert instance.attempts.count() == 2
    with monkeypatch.context() as guarded:
        from workflow import onboarding_guard as guard
        from provisioning.models import WithdrawalConfirmation

        guarded.setattr(guard, "_isolated_recipient", lambda aliases: False)
        guarded.setattr(guard, "independent_disposition", lambda *args, **kwargs: "")

        def reason():
            return guard.problem(
                app, action.kind, input_ref=action.input_ref, claim=action
            )

        assert reason() == ""
        # Retain the old protected contract for other modes and signing reminders.
        settings.CATALYST_AGREEMENT_DISTRIBUTION = "provider"
        assert "provider" not in guard.obligation_scope(
            app,
            action.kind,
            input_ref=action.input_ref,
            aliases={app.email_key},
            action_id=action.pk,
        )
        settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
        original_token = settings.CATALYST_AGREEMENT_PROVIDER_TOKEN
        settings.CATALYST_AGREEMENT_PROVIDER_TOKEN = "synthetic-other-team-credential"
        assert reason() == guard.HISTORY
        settings.CATALYST_AGREEMENT_PROVIDER_TOKEN = original_token
        WithdrawalConfirmation.objects.create(
            application=app, recipient=app.email, requested_by="fixture"
        )
        assert reason() == guard.HISTORY
        assert cycle._request(action)["provider"]["blocked"]


@pytest.mark.parametrize("mode", ["one_time_password", "set_your_own"])
def test_cycle_observes_only_first_credential_for_its_verified_new_mailbox(
    otp, monkeypatch, settings, mode
):
    from tests.test_provisioning import approved
    from workflow import ledger
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = mode
    password_template(otp)
    app, provisioning = approved(otp, monkeypatch)
    registry = {
        k: v for k, v in ledger.handlers().items() if k not in cycle.sources.CREDENTIALS
    }
    for _ in range(30):
        if not ledger.run_one(registry):
            break
    action = PendingAction.objects.get(
        kind__in=cycle.sources.CREDENTIALS, subject_id=app.public_ref
    )
    expected = cycle._request(action)
    assert expected["input"] == str(provisioning.setups.get().public_id)
    assert (
        expected["input"] != action.input_ref
        and expected["provisioning"] == action.input_ref
    )
    assert cycle.native(expected)["mailbox"] == expected["mailbox"]
    with pytest.raises(ValueError):
        cycle.native({**expected, "mailbox": "0" * 64})
    assert ledger.run_one({action.kind: ledger.handlers()[action.kind]})
    with pytest.raises(ValueError):
        cycle.native(expected)


def test_original_nda_published_created_distributed_and_mailed_once(
    otp, settings, monkeypatch, publisher_estate
):
    import hashlib
    from tests.test_countersign_release import PDF
    from agreements import services, signing_mail
    from correspondence.models import (
        MessageTemplate,
        MessageTemplateVersion,
        OutboundMessage,
    )
    from tests.test_agreements import activate as activate_nda, admitted, nda
    from tests.test_onboarding_sources import TENANT, _streams
    from workflow import ledger, onboarding_guard as guard, onboarding_nda
    from workflow import onboarding_receipts as receipts, onboarding_sources as sources
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "SIGNER"
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = TENANT
    settings.CATALYST_AGREEMENT_WRITER_SHA256 = onboarding_nda.writer_tag(TENANT)
    company_templates(otp, "SIGNER")
    otp.fake.download = (200, "application/pdf", PDF)
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    real_version(
        otp.committed,
        "agreement_link_nda",
        2,
        "Hello $display_name, please sign at $link.",
    )
    app = admitted(otp, monkeypatch)
    activate_nda()
    # Exercise exactly the deployed history boundary while preserving the loopback-only transports.
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    estate = publisher_estate
    estate.configs["agreements"].update(
        provider_tenant_sha256=TENANT,
        writer_fence_sha256=receipts.digest("exclusive fake tenant"),
        required_versions={"nda": services.template_digest(otp.template)},
    )
    discovery = {"batch_directory": estate.queue, "limit": 25}
    steps = (
        "issue_nda",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
    )
    for kind in steps:
        estate.reader[0] = estate.owner
        assert cycle.discover(discovery)["requested"] == 1
        (request,) = sources.load_batch(discovery)["requests"]
        assert request["effect"] == kind
        app.refresh_from_db()
        action = PendingAction.objects.get(pk=request["action"])
        with pytest.raises(ledger.AwaitingSourceEvidence):
            guard.before_dispatch(app, kind, input_ref=action.input_ref, claim=action)
        for role in sources.STREAMS:
            rows = _streams(role, request)
            if role == "agreements" and kind in sources.NDA_STEPS:
                instance = nda(app)
                (instrument,) = rows["instruments"]
                instrument["provider_pdf_sha256"] = hashlib.sha256(
                    otp.fake.download[2]
                ).hexdigest()
                assert instrument["instance"] == str(instance.public_id)
                assert instrument["external"] == receipts.digest(instance.external_key)
                slots = list(
                    instance.recipients.order_by("signing_order").values(
                        "who", "role", "signing_order", "required", "email", "name"
                    )
                )
                assert instrument["participants"] == receipts.digest(slots)
                rows["envelopes"] = []
                for env in otp.fake.envelopes.values():
                    assert env["externalId"] == instance.external_key
                    assert env["templateId"] == otp.template.provider_template_number
                    assert [s["email"] for s in slots] == [
                        r["email"] for r in env["recipients"]
                    ]
                    rows["envelopes"].append(
                        {
                            **instrument,
                            "envelope": receipts.digest(env["id"]),
                            "status": env["status"],
                            "distribution": env["documentMeta"]["distributionMethod"],
                            "all_slots_unsigned": all(
                                r["signingStatus"] == "NOT_SIGNED"
                                for r in env["recipients"]
                            ),
                        }
                    )
            if role == "correspondence" and kind == "send_signing_link":
                instance = nda(app)
                (frozen,) = rows["frozen"]
                approved_wording = MessageTemplateVersion.objects.get(
                    template__key="agreement_link_nda", status="approved"
                )
                assert frozen["wording"] == approved_wording.content_sha256
                assert frozen["envelope"] == receipts.digest(instance.envelope_id)
                assert frozen["identities"] == receipts.digest([app.email_key])
                assert not OutboundMessage.objects.filter(
                    application=app, template_key="agreement_link_nda"
                ).exists()
            estate.capture(role, request, rows, int(time.time()))
        for role, uid in estate.uids.items():
            estate.reader[0] = uid
            assert (
                sources.run_role(role, estate.configs[role], cycle.native)["held"] == 0
            ), role
        estate.reader[0] = estate.owner
        assert sources.run_role("assemble", estate.assembler)["held"] == 0
        assert (
            guard.before_dispatch(app, kind, input_ref=action.input_ref, claim=action)
            == ""
        )
        assert ledger.run_one({kind: ledger.handlers()[kind]})
        action.refresh_from_db()
        assert (action.status, action.attempts) == ("done", 1), action.last_error
    assert cycle.discover(discovery)["requested"] == 0
    assert not ledger.run_one({kind: ledger.handlers()[kind] for kind in steps})
    assert len(otp.fake.calls("POST", "/envelope/use")) == 1
    assert len(otp.fake.calls("POST", "/envelope/distribute")) == 1
    instance = nda(app)
    assert otp.fake.envelopes[instance.envelope_id]["status"] == "PENDING"
    assert otp.fake.emails == []
    outbound = OutboundMessage.objects.get(
        application=app, template_key="agreement_link_nda"
    )
    assert outbound.status == "accepted" and outbound.recipient == app.email
    assert (
        sum(
            message.to == [app.email] and "/sign/" in message.body
            for message in mail.outbox
        )
        == 1
    )
