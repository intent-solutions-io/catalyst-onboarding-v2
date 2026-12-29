"""One applicant, production business settings, isolated PostgreSQL and synthetic providers."""

from contextlib import contextmanager
from datetime import timedelta
from io import StringIO
import hashlib
import json
import time
import uuid

import pytest

from django.core import mail
from django.core.management import call_command
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from agreements import provider
from agreements.models import CountersignClaim
from workflow.models import PendingAction
from tests.mxroute_stub import StubbedMXrouteHost
from tests.support import confirm_repeats, repeat_submission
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
from correspondence import staff_actions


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
    repeat = repeat_submission(app)
    with pytest.raises(ValueError):
        cycle.native(cycle._request(action))
    confirm_repeats(app, repeat)
    expected = cycle._request(action)  # a request names the case's newest event
    assert cycle.native(expected)["mailbox"] == expected["mailbox"]
    assert ledger.run_one({action.kind: ledger.handlers()[action.kind]})
    with pytest.raises(ValueError):
        cycle.native(expected)


@pytest.mark.parametrize("signed_late", [False, True])
def test_original_nda_published_created_distributed_and_mailed_once(
    otp, settings, monkeypatch, publisher_estate, tmp_path, signed_late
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

    settings.CATALYST_SIGNING_REMINDER_MAX = 1
    settings.CATALYST_SIGNING_REMINDER_BUSINESS_DAYS = 5
    settings.CATALYST_REMINDER_QUIET_START_HOUR = 0
    settings.CATALYST_REMINDER_QUIET_END_HOUR = 0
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
    if signed_late:
        from tests.test_intake_notice import template_owner

        real_version(
            otp.committed,
            "agreement_link_user_agreement",
            2,
            "Hello $display_name, please sign the next agreement at $link.",
            owner=template_owner(otp.committed, "later-link-owner"),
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
        "remind_signing",
        "send_signing_link",
    )
    for kind in steps:
        if kind == "remind_signing":
            # Nothing before the timer is due. The original send is already accepted.
            assert cycle.discover(discovery)["requested"] == 0
            assert not ledger.run_one({kind: ledger.handlers()[kind]})
            assert (
                PendingAction.objects.filter(kind=kind, status="queued").update(
                    due_at=timezone.now()
                )
                == 1
            )
            # A restored timer may have the wrong due date. Neither the timer nor
            # its later copy may shorten the prior acceptance's business days.
            assert cycle.discover(discovery)["requested"] == 0
            prior = OutboundMessage.objects.filter(
                application=app, template_key="agreement_link_nda"
            )
            assert prior.update(sent_at=timezone.now() - timedelta(days=8)) == 1
        estate.reader[0] = estate.owner
        assert cycle.discover(discovery)["requested"] == 1
        (request,) = sources.load_batch(discovery)["requests"]
        assert request["effect"] == kind
        app.refresh_from_db()
        action = PendingAction.objects.get(pk=request["action"])
        with pytest.raises(ledger.AwaitingSourceEvidence):
            guard.before_dispatch(app, kind, input_ref=request["input"], claim=action)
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
            if role == "correspondence" and kind in sources.SIGNING_STEPS:
                # dy7.9.12: the correspondence source's own producer derives this link's evidence from the agreement
                # and notice records, with its own configuration of the signing origin, and is compared with the
                # binding the guard built; nothing is staged for this role.
                from tests.test_correspondence_capture import build, listing_entry

                instance = nda(app)
                directory = tmp_path / str(action.pk)
                directory.mkdir()
                producer = build(estate, directory, None, app=app, request=request)
                earlier = list(
                    OutboundMessage.objects.filter(
                        application=app, template_key="agreement_link_nda"
                    )
                )
                producer.write_listing(
                    [listing_entry(m.message_id, m.recipient) for m in earlier]
                )
                result = producer.run()
                assert (result["captured"], result["refused"]) == (1, 0), result
                (frozen,) = producer.captured()[1]["streams"]["frozen"]
                approved_wording = MessageTemplateVersion.objects.get(
                    template__key="agreement_link_nda", status="approved"
                )
                assert frozen["wording"] == approved_wording.content_sha256
                assert frozen["envelope"] == receipts.digest(instance.envelope_id)
                assert frozen["identities"] == receipts.digest([app.email_key])
                assert frozen["signing_origin"] == receipts.digest(
                    "https://sign.example.test"
                )
                series = 0 if action.idempotency_key.endswith(":0") else 1
                assert len(earlier) == frozen["series"] == series
                assert request["input"] == str(instance.public_id)
                continue
            estate.capture(role, request, rows, int(time.time()))
        for role, uid in estate.uids.items():
            estate.reader[0] = uid
            assert (
                sources.run_role(role, estate.configs[role], cycle.native)["held"] == 0
            ), role
        estate.reader[0] = estate.owner
        assert sources.run_role("assemble", estate.assembler)["held"] == 0
        assert (
            guard.before_dispatch(app, kind, input_ref=request["input"], claim=action)
            == ""
        )
        if request.get("provider", {}).get("series") == 1:
            # Intervene after publication, then roll each synthetic change back
            # before testing the original, still-current obligation.
            from agreements.models import AgreementInstance
            from workflow.models import AutomationPause

            def waiting():
                with pytest.raises(ledger.AwaitingSourceEvidence):
                    guard.before_dispatch(
                        app, kind, input_ref=request["input"], claim=action
                    )

            with transaction.atomic():
                assert prior.update(sent_at=timezone.now()) == 1
                waiting()
                with pytest.raises(ValueError):
                    cycle._request(action)
                transaction.set_rollback(True)
            with transaction.atomic():
                AutomationPause.objects.create(
                    subject_type="application",
                    subject_id=app.public_ref,
                    reason="synthetic hold",
                    actor_ref="system",
                )
                waiting()
                transaction.set_rollback(True)
            with transaction.atomic():
                AgreementInstance.objects.filter(pk=instance.pk).update(
                    cancel_requested_at=timezone.now()
                )
                waiting()
                transaction.set_rollback(True)
            with transaction.atomic():
                # The worker cannot edit a ledger key. A separately restored
                # noncanonical row must neither qualify nor reuse the receipt.
                other = PendingAction.objects.create(
                    kind=kind,
                    subject_type="application",
                    subject_id=app.public_ref,
                    input_ref=action.input_ref,
                    idempotency_key=f"{kind}:{instance.public_id}:01",
                )
                with pytest.raises(ValueError):
                    cycle._request(other)
                with pytest.raises(ledger.AwaitingSourceEvidence):
                    guard.before_dispatch(
                        app, kind, input_ref=request["input"], claim=other
                    )
                transaction.set_rollback(True)
            if signed_late and kind == "send_signing_link":
                # The provider can move before a local completion read. The real
                # send must cancel and never reserve SMTP when it has signed.
                claim = ledger.claim_next({kind: ledger.handlers()[kind]})
                assert claim.id == action.pk
                assert ledger.claim_next({kind: ledger.handlers()[kind]}) is None
                otp.fake.sign(instance.envelope_id, 0)
                ledger.handlers()[kind].run(claim)
                action.refresh_from_db()
                assert (action.status, action.last_error) == (
                    "cancelled",
                    "onboarding_signer_already_signed",
                )
                assert not OutboundMessage.objects.filter(
                    pending_action=action
                ).exists()
                assert len([m for m in mail.outbox if "/sign/" in m.body]) == 1
                _after_signed_late(otp, app, instance, estate, tmp_path)
                return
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
    first, copy = OutboundMessage.objects.filter(
        application=app, template_key="agreement_link_nda"
    ).order_by("pk")
    assert all(
        outbound.status == "accepted" and outbound.recipient == app.email
        for outbound in (first, copy)
    )
    assert first.message_id != copy.message_id
    assert list(
        app.events.filter(kind="agreement_link_sent")
        .order_by("pk")
        .values_list("data__series", flat=True)
    ) == [0, 1]
    # A replayed accepted row is neither discoverable nor a second SMTP dispatch.
    assert (
        PendingAction.objects.filter(pk=copy.pending_action_id).update(
            status="queued", due_at=timezone.now()
        )
        == 1
    )
    assert cycle.discover(discovery)["requested"] == 0
    assert ledger.run_one({kind: ledger.handlers()[kind]})
    copy.pending_action.refresh_from_db()
    assert copy.pending_action.status == "done"
    assert (
        sum(
            message.to == [app.email] and "/sign/" in message.body
            for message in mail.outbox
        )
        == 2
    )


def _after_signed_late(otp, app, instance, estate, tmp_path):
    """A pre-SMTP cancellation cannot strand the following User Agreement."""
    from correspondence.models import OutboundMessage
    from tests.test_correspondence_capture import build, listing_entry
    from workflow import ledger

    otp.fake.sign(instance.envelope_id, 1)
    discovery = _continuation_estate(estate, otp)
    for kind in (
        "read_agreement",
        "store_agreement",
        "advance_agreements",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
    ):
        if kind == "read_agreement":
            PendingAction.objects.filter(kind=kind, status="queued").update(
                due_at=timezone.now()
            )
        elif kind != "store_agreement":
            chosen, held = _publish(
                estate, discovery, select=lambda r: r["effect"] == kind
            )
            assert len(chosen) == 1 and not any(held.values()), (
                kind,
                held,
                list(
                    PendingAction.objects.exclude(status="done").values_list(
                        "kind", "status", "last_error"
                    )
                ),
            )
            if kind == "send_signing_link":
                # Re-derive the actual mail history, including the skipped NDA
                # copy, under the correspondence projection and republish.
                from workflow import onboarding_sources as sources
                from workflow.management.commands import (
                    catalyst_onboarding_cycle as cycle,
                )

                request = chosen[0]
                assert request["provider"]["kind"] == "user_agreement"
                producer = build(estate, tmp_path, None, app=app, request=request)
                prior = OutboundMessage.objects.get(
                    application=app, template_key="agreement_link_nda"
                )
                producer.write_listing(
                    [listing_entry(prior.message_id, prior.recipient)]
                )
                assert producer.run()["captured"] == 1
                estate.reader[0] = estate.uids["correspondence"]
                assert (
                    sources.run_role(
                        "correspondence", estate.configs["correspondence"], cycle.native
                    )["held"]
                    == 0
                )
                estate.reader[0] = estate.owner
                assert sources.run_role("assemble", estate.assembler)["held"] == 0
        assert ledger.run_one({kind: ledger.handlers()[kind]}), kind
    assert (
        OutboundMessage.objects.filter(
            application=app,
            template_key="agreement_link_user_agreement",
            status="accepted",
        ).count()
        == 1
    )


# --- dy7.9.20: the distribution method the real supplier reads is what the guard holds on --------------------------


def _supply(estate, conf, uid):
    """One pass of the real envelope supplier against the fake, as its own identity."""
    from tests.documenso_fake import TOKEN
    from workflow import onboarding_agreements_supplier as supplier

    estate.reader[0] = uid
    try:
        with override_settings(**supplier.settings_values(conf, TOKEN)):
            return supplier.supply(conf)
    finally:
        estate.reader[0] = estate.owner


@pytest.mark.parametrize(
    ("fault", "at"),
    [
        (None, ""),
        ("email", "distribute_agreement"),
        ("omitted", "distribute_agreement"),
        ("status", "distribute_agreement"),
        ("email", "send_signing_link"),
        ("omitted", "send_signing_link"),
        ("status", "send_signing_link"),
    ],
)
def test_dy7920_the_real_supplier_and_producer_carry_the_nda_distribution_to_the_guard(
    otp, settings, monkeypatch, publisher_estate, tmp_path, tls, fault, at
):
    """The agreements source's evidence for distributing the NDA and sending its link is the real supplier's listing of the
    fake, derived by the real producer; the other sources' rows are the fixture's. A proper case runs; a distribution of
    EMAIL, a document the grouped read leaves out or one with another status holds, and nothing is sent."""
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
    from workflow import onboarding_agreements_capture as agr, onboarding_capture as kit
    from workflow import onboarding_receipts as receipts, onboarding_sources as sources
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    # Production runs the service mode; the default is the provider's own.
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
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    estate = publisher_estate
    required = {"nda": services.template_digest(otp.template)}
    estate.configs["agreements"].update(
        provider_tenant_sha256=TENANT,
        writer_fence_sha256=receipts.digest("exclusive fake tenant"),
        required_versions=required,
    )
    # The producer's two suppliers are identities of their own, with directories of their own.
    supplier_uid, custodian_uid = estate.owner + 5000, estate.owner + 6000
    inputs = estate.private(tmp_path / "agreements-inputs", supplier_uid)
    custody_inputs = estate.private(tmp_path / "custody-inputs", custodian_uid)
    supply_conf = {
        "environment": "test",
        "provider_url": f"https://documenso.example.test:{otp.fake.port}/api/v2",
        "provider_address": "127.0.0.1",
        "ca_file": tls.ca,
        "token_file": "/not/read/by/supply",
        "inputs": str(inputs),
        "tenant_sha256": TENANT,
        "template_refs": [otp.template.provider_template_ref],
    }

    def produce(request):
        cfg = estate.configs["agreements"]
        cfg.update(dataset=agr.DATASET, query_sha256=agr.QUERY_SHA256)
        config = {
            "capture_uid": cfg["capture_uid"],
            "inputs_uid": supplier_uid,
            "publisher_uid": estate.uids["agreements"],
            "pins": cfg["pins"],
            "captures": cfg["captures"],
            "inputs": inputs,
            "custody_inputs": custody_inputs,
            "custody_inputs_uid": custodian_uid,
            "batch_directory": estate.queue,
            "dataset": agr.DATASET,
            "provider_tenant_sha256": TENANT,
            "writer_fence_sha256": cfg["writer_fence_sha256"],
            "single_writer_until": int(time.time()) + 3600,
            "required_versions": required,
        }
        _supply(estate, supply_conf, supplier_uid)
        estate.reader[0] = cfg["capture_uid"]
        try:
            result = kit.run(agr.DERIVER, config)
        finally:
            estate.reader[0] = estate.owner
        assert (result["captured"], result["refused"]) == (1, 0), result

    discovery = {"batch_directory": estate.queue, "limit": 25}
    for kind in (
        "issue_nda",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
    ):
        broken = kind == at
        estate.reader[0] = estate.owner
        assert cycle.discover(discovery)["requested"] == 1
        (request,) = sources.load_batch(discovery)["requests"]
        assert request["effect"] == kind
        app.refresh_from_db()
        action = PendingAction.objects.get(pk=request["action"])
        real = kind in ("distribute_agreement", "send_signing_link")
        if broken:
            envelope_id = nda(app).envelope_id
            if fault == "email":
                otp.fake.many_change[envelope_id] = {
                    "documentMeta": {"distributionMethod": "EMAIL"}
                }
            elif fault == "omitted":
                otp.fake.many_omit.add(envelope_id)
            else:
                otp.fake.many_change[envelope_id] = {
                    "status": "PENDING" if kind == "distribute_agreement" else "DRAFT"
                }
        for role in sources.STREAMS:
            if role == "agreements" and real:
                produce(request)
                continue
            rows = _streams(role, request)
            if role == "agreements" and kind in sources.NDA_STEPS:
                instance = nda(app)
                (instrument,) = rows["instruments"]
                instrument["provider_pdf_sha256"] = hashlib.sha256(PDF).hexdigest()
                slots = list(
                    instance.recipients.order_by("signing_order").values(
                        "who", "role", "signing_order", "required", "email", "name"
                    )
                )
                assert instrument["participants"] == receipts.digest(slots)
                rows["envelopes"] = [
                    {
                        **instrument,
                        "envelope": receipts.digest(env["id"]),
                        "status": env["status"],
                        "distribution": env["documentMeta"]["distributionMethod"],
                        "all_slots_unsigned": True,
                    }
                    for env in otp.fake.envelopes.values()
                ]
            if role == "correspondence" and kind == "send_signing_link":
                from tests.test_correspondence_capture import build

                producer = build(estate, tmp_path, None, app=app, request=request)
                producer.config["signing_base_url"] = "https://sign.example.test"
                producer.write_listing()
                assert producer.run()["captured"] == 1
                continue
            estate.capture(role, request, rows, int(time.time()))
        for role, uid in estate.uids.items():
            estate.reader[0] = uid
            sources.run_role(role, estate.configs[role], cycle.native)
        estate.reader[0] = estate.owner
        sources.run_role("assemble", estate.assembler)
        if broken:
            with pytest.raises(ledger.AwaitingSourceEvidence):
                guard.before_dispatch(
                    app, kind, input_ref=action.input_ref, claim=action
                )
            break
        assert (
            guard.before_dispatch(app, kind, input_ref=action.input_ref, claim=action)
            == ""
        )
        assert ledger.run_one({kind: ledger.handlers()[kind]})
        action.refresh_from_db()
        assert (action.status, action.attempts) == ("done", 1), action.last_error
    # Nothing beyond the last step that ran was sent: no distribution, and no message with the link.
    sent = OutboundMessage.objects.filter(
        application=app, template_key="agreement_link_nda"
    )
    distributed = len(otp.fake.calls("POST", "/envelope/distribute"))
    assert otp.fake.emails == []
    if at == "distribute_agreement":
        assert distributed == 0 and not sent.exists()
    elif at == "send_signing_link":
        assert distributed == 1 and not sent.exists()
    else:
        assert distributed == 1 and sent.get().status == "accepted"


# --- dy7.11.1: continuation evidence for a case already in progress -----------------------------------------------


def _continuation_estate(estate, otp=None):
    """The agreement custodian's enrolment, with the case's own instrument versions."""
    from tests.test_onboarding_sources import TENANT
    from workflow import onboarding_nda, onboarding_receipts as receipts

    estate.configs["agreements"].update(
        provider_tenant_sha256=TENANT,
        writer_fence_sha256=receipts.digest("exclusive fake tenant"),
        required_versions={
            kind: onboarding_nda.current_template(kind)
            for kind in ("nda", "user_agreement")
        },
    )
    return {"batch_directory": estate.queue, "limit": 128}


def _publish(estate, discovery, *, select, rows=None):
    """One protected cycle: discover, have each custodian capture what `rows` says it saw for
    every selected request, then qualify each source and assemble. Returns the requests."""
    from tests.test_onboarding_sources import _streams
    from workflow import onboarding_sources as sources
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    estate.reader[0] = estate.owner
    cycle.discover(discovery)
    batch = sources.load_batch(discovery)
    chosen = [r for r in batch["requests"] if select(r)]
    estate.put(
        estate.queue,
        "batch.json",
        estate.encode({**batch, "requests": chosen}),
        estate.owner,
    )
    now = int(time.time())
    for r in chosen:
        for role in sources.STREAMS:
            estate.capture(role, r, (rows or _streams)(role, r), now)
    held = {}
    if chosen:
        for role, uid in estate.uids.items():
            estate.reader[0] = uid
            held[role] = sources.run_role(role, estate.configs[role], cycle.native)[
                "held"
            ]
        estate.reader[0] = estate.owner
        held["assemble"] = sources.run_role("assemble", estate.assembler)["held"]
    return chosen, held


def test_continuation_receipt_clears_only_the_cases_own_history(
    otp, monkeypatch, settings, publisher_estate
):
    from applications.models import Application
    from correspondence.models import StaffItem
    from tests.test_onboarding_sources import _streams
    from tests.test_provisioning import approved
    from workflow import ledger, onboarding_continuation as continuation
    from workflow import onboarding_guard as guard
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    app, request = approved(otp, monkeypatch)
    app.refresh_from_db()
    action = PendingAction.objects.get(
        kind="provision_create", subject_id=app.public_ref
    )
    # A malformed row of another case fails closed alone: discovery still reaches this one.
    other = Application.objects.create(
        email="stray@example.test",
        email_key="stray@example.test",
        display_name="Synthetic Stray",
        stage="closed",
    )
    stray = PendingAction.objects.create(
        kind="provision_activate",
        subject_type="application",
        subject_id=other.public_ref,
        input_ref="synthetic-malformed",
        idempotency_key="synthetic-malformed-row",
    )
    obligation, malformed = continuation.obligation, []

    def obligation_or_malformed(row, case):
        if row.pk == stray.pk:
            malformed.append(row.pk)
            raise KeyError("request")
        return obligation(row, case)

    monkeypatch.setattr(continuation, "obligation", obligation_or_malformed)
    # The deployed boundary: no reserved-domain bypass for the synthetic recipient.
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    estate = publisher_estate
    discovery = _continuation_estate(estate)

    def dispatch():
        return guard.before_dispatch(
            app, action.kind, input_ref=action.input_ref, claim=action
        )

    def ours(r):
        return r["action"] == action.pk

    with pytest.raises(ledger.AwaitingSourceEvidence):
        dispatch()
    (r,), held = _publish(estate, discovery, select=ours)
    assert held == {role: 0 for role in held}, held
    assert r["effect"] == "provision_create" and r["input"] == str(request.public_id)
    assert r["provisioning"] == str(request.public_id)
    assert [(i["kind"], i["status"]) for i in r["history"]] == [
        ("nda", "completed"),
        ("user_agreement", "completed"),
    ]
    assert app.email not in json.dumps(r)
    assert dispatch() == ""

    # A custodian that also sees another case's account at the reserved mailbox withdraws it.
    def foreign_account(role, req):
        rows = _streams(role, req)
        if role == "mailbox":
            rows["accounts"] = [
                {
                    "case": "synthetic-other-case",
                    "request": "synthetic-other-request",
                    "mailbox": req["mailbox"],
                    "state": "owned",
                }
            ]
        return rows

    _, held = _publish(estate, discovery, select=ours, rows=foreign_account)
    assert held["mailbox"] == 1 and held["assemble"] == 1
    with pytest.raises(ledger.AwaitingSourceEvidence):
        dispatch()
    # So does an agreement custodian that attributes one of this case's instruments elsewhere.

    def foreign_instrument(role, req):
        rows = _streams(role, req)
        if role == "agreements":
            rows["instruments"][0] = {**rows["instruments"][0], "case": "other"}
        return rows

    _, held = _publish(estate, discovery, select=ours, rows=foreign_instrument)
    assert held["agreements"] == 1 and held["assemble"] == 1
    _, held = _publish(estate, discovery, select=ours)
    assert held["assemble"] == 0 and dispatch() == ""
    assert malformed and malformed[0] == stray.pk

    def reason():
        return guard.problem(app, action.kind, input_ref=action.input_ref, claim=action)

    # A hold arising after publication is bound into the scope, so the published receipt
    # no longer applies and the case's own source no longer attests it.
    assert reason() == ""
    StaffItem.objects.create(
        reason_code="synthetic_review",
        dedupe_key=f"synthetic_review:{app.public_ref}",
        application=app,
    )
    assert continuation.scope_extra(app, action.kind, action.input_ref)["held"]
    assert reason() == guard.HISTORY
    with pytest.raises(ledger.AwaitingSourceEvidence):
        dispatch()
    with pytest.raises(ValueError, match="case_held"):
        continuation._case(app)
    with pytest.raises(ValueError, match="held_by_case"):
        cycle.native(r)
    chosen, _ = _publish(estate, discovery, select=ours)
    assert chosen == []

    # Another member's agreement record for this address refuses locally despite the receipt,
    # and the native admission names that record.
    owner = otp.committed.connect("owner", autocommit=True)
    owner.execute(
        "INSERT INTO applications_memberagreementonfile (public_id, email_key, covers, completion_verified,"
        " recorded_by) VALUES (gen_random_uuid(), %s, %s, true, 'owner_command')",
        [app.email_key, json.dumps({"nda": "v1", "user_agreement": "v1"})],
    )
    assert dispatch() == "onboarding_existing_member"
    with pytest.raises(ValueError, match="existing_member"):
        continuation._case(app)


def test_continuation_admission_refuses_foreign_or_unclean_history(otp, monkeypatch):
    from django.utils import timezone
    from agreements.models import AgreementInstance
    from applications.models import Application
    from provisioning.models import WithdrawalConfirmation
    from tests.test_provisioning import approved
    from workflow import onboarding_continuation as continuation, onboarding_nda
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    app, _ = approved(otp, monkeypatch)
    app.refresh_from_db()
    action = PendingAction.objects.get(
        kind="provision_create", subject_id=app.public_ref
    )
    assert continuation._case(app)["decision"]
    assert cycle._request(action)["history"]

    # The first NDA's admission invariants, shared. Decisions are append-only, so each
    # variation is a freshly read decision changed in memory only.
    def decision():
        return QualificationDecision.objects.select_related("adopted_version").get(
            application=app, outcome="admit"
        )

    unattributed = decision()
    unattributed.actor_ref = ""
    foreign = decision()
    foreign.adopted_version.application_id = Application.objects.create(
        email="foreign@example.test",
        email_key="foreign@example.test",
        display_name="Synthetic Foreign",
        stage="closed",
    ).pk
    imported = decision()
    imported.adopted_version.origin = "import"
    for changed, code in (
        (unattributed, "decision_actor_missing"),
        (foreign, "decision_version_foreign"),
        (imported, "decision_version_foreign"),
    ):
        assert onboarding_nda.admission_problem(app, changed) == code
        with pytest.raises(ValueError, match=code):
            onboarding_nda.admitted_case(app, changed)
    assert onboarding_nda.admission_problem(app, decision()) == ""

    # Replaced, cancelled or declined own history is never continued automatically.
    # Those columns are set once by the database, so each is varied on a fresh read
    # here; a recorded cancel request is exercised against the database below.
    def ua():
        return AgreementInstance.objects.get(
            application=app, agreement_type__key="user_agreement"
        )

    for change in (
        {"replaced_at": timezone.now(), "replacement_reason": "synthetic"},
        {"cancel_requested_at": timezone.now()},
        {"signing_status": "declined"},
    ):
        instance = ua()
        assert continuation._status(instance) == "completed"
        for field, value in change.items():
            setattr(instance, field, value)
        with pytest.raises(ValueError, match="history_unresolved"):
            continuation._status(instance)

    # Each refusal below is checked first, so they accumulate.
    # An NDA not issued through this case's own guarded issue_nda handoff.
    PendingAction.objects.filter(kind="issue_nda", subject_id=app.public_ref).update(
        status="cancelled"
    )
    with pytest.raises(ValueError, match="nda_not_natively_issued"):
        continuation._case(app)
    # An open withdrawal holds the case and is bound into its scope.
    WithdrawalConfirmation.objects.create(
        application=app, recipient=app.email, requested_by="fixture"
    )
    assert continuation.scope_extra(app, action.kind, action.input_ref)["held"]
    with pytest.raises(ValueError, match="case_held"):
        continuation._case(app)
    with pytest.raises(ValueError):
        cycle._request(action)
    # A second application with the same identity, even a closed one.
    Application.objects.create(
        email=app.email,
        email_key=app.email_key,
        display_name="Synthetic Earlier",
        stage="closed",
    )
    with pytest.raises(ValueError, match="identity_shared"):
        continuation._case(app)
    # A cancel request recorded on its own agreement: the history binds nothing attestable.
    AgreementInstance.objects.filter(pk=ua().pk).update(
        cancel_requested_at=timezone.now()
    )
    with pytest.raises(ValueError, match="history_unresolved"):
        continuation.history(app)
    assert continuation.scope_extra(app, action.kind, action.input_ref) == {
        "history": None
    }
    with pytest.raises(ValueError):
        cycle._request(action)


def test_first_nda_provider_binding_carries_no_continuation_fields(
    otp, monkeypatch, settings
):
    from tests.test_agreements import admitted, activate as activate_nda, approve, nda
    from workflow import ledger, onboarding_continuation as continuation, onboarding_nda
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = "1" * 64
    settings.CATALYST_AGREEMENT_WRITER_SHA256 = onboarding_nda.writer_tag("1" * 64)
    app = admitted(otp, monkeypatch)
    approve(otp)
    activate_nda()
    handoff = PendingAction.objects.get(kind="issue_nda", subject_id=app.public_ref)
    assert ledger.run_one({handoff.kind: ledger.handlers()[handoff.kind]})
    instance = nda(app)
    action = PendingAction.objects.get(
        kind="create_agreement", subject_id=app.public_ref
    )
    binding = onboarding_nda.provider_binding(
        app, action.kind, str(instance.public_id), action.pk
    )
    assert binding is not None
    assert "kind" not in binding and "history" not in binding
    assert binding["template"] == onboarding_nda.current_template("nda")
    request = cycle._request(action)
    assert request["provider"] == binding and "history" not in request

    def refuse(*args):
        raise AssertionError("continuation admission used for the first NDA")

    # The first NDA keeps its own admission branch, never the continuation's.
    monkeypatch.setattr(continuation, "agreement_admission", refuse)
    assert cycle.native(request)["provider"] == binding
    # A history field smuggled into the first NDA's binding cannot widen it.
    with pytest.raises(ValueError):
        cycle.native({**request, "provider": {**binding, "history": []}})


def _nda_case(otp, monkeypatch, settings):
    from tests.test_agreements import admitted, activate as activate_nda, approve
    from workflow import onboarding_nda

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = "1" * 64
    settings.CATALYST_AGREEMENT_WRITER_SHA256 = onboarding_nda.writer_tag("1" * 64)
    app = admitted(otp, monkeypatch)
    approve(otp)
    activate_nda()
    return app, PendingAction.objects.get(kind="issue_nda", subject_id=app.public_ref)


def test_dy7923_settings_that_differ_or_are_missing_are_a_fault_and_never_the_cases_state(
    otp, monkeypatch, settings
):
    """Discovery and the history source are enrolled separately. A setting of the provider steps that is another one here,
    or missing in both, holds everybody at that step, so it is `held_bad_config`. What the case's own records say is
    `held_by_case`, as before."""
    from tests.test_agreements import admitted, activate as activate_nda
    from workflow import ledger, onboarding_nda
    from workflow import onboarding_sources as sources
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    def change(name, value):
        setattr(settings, f"CATALYST_AGREEMENT_{name}", value)

    tenant = "1" * 64
    ours = {
        "DISTRIBUTION": "service",
        "TENANT_SHA256": tenant,
        "WRITER_SHA256": onboarding_nda.writer_tag(tenant),
        "COMPANY_EMAIL": COMPANY,
        "COMPANY_NAME": "Synthetic Company",
        "SIGNING_BASE_URL": "https://signing.example.test",
    }
    for name, value in ours.items():
        change(name, value)
    app = admitted(otp, monkeypatch)
    company_templates(otp)
    activate_nda()

    def ran(kind):
        action = PendingAction.objects.get(kind=kind, subject_id=app.public_ref)
        assert ledger.run_one({kind: ledger.handlers()[kind]})
        return action

    def reason(request):
        with pytest.raises(sources.Held) as held:
            cycle.native(request)
        return held.value.code

    ran("issue_nda")
    for effect in ("create_agreement", "distribute_agreement"):
        action = PendingAction.objects.get(kind=effect, subject_id=app.public_ref)
        request = cycle._request(action)
        assert cycle.native(request)["provider"] == request["provider"]
        for name, others in {
            "DISTRIBUTION": ("other",),
            "TENANT_SHA256": ("2" * 64, ""),
            "WRITER_SHA256": ("2" * 64, ""),
            "COMPANY_EMAIL": ("another.company@example.test", ""),
            "COMPANY_NAME": ("Another Company",),
        }.items():
            for other in others:
                change(name, other)
                assert reason(request) == "held_bad_config", (effect, name, other)
                change(name, ours[name])
        for name in ("TENANT_SHA256", "WRITER_SHA256", "COMPANY_EMAIL"):
            change(name, "")  # missing for discovery and for the history source alike
            assert reason(cycle._request(action)) == "held_bad_config", name
            change(name, ours[name])
        assert cycle.native(request)["provider"] == request["provider"]
        ran(effect)
        assert reason(request) == "held_by_case"  # the step is done
    link = PendingAction.objects.get(
        kind="send_signing_link", subject_id=app.public_ref
    )
    request = cycle._request(link)
    change("SIGNING_BASE_URL", "https://elsewhere.example.test")
    assert reason(request) == "held_bad_config"


def test_dy7923_a_history_source_without_the_release_mode_is_a_fault_and_never_the_cases_state(
    otp, monkeypatch, settings
):
    """The application queues a mailbox release by itself only in the automatic mode. A history source that was enrolled
    without that mode would hold every release, as if none of the cases were at this step."""
    from tests.test_countersign_release import schedule
    from tests.test_provisioning import complete, release
    from workflow import ledger
    from workflow import onboarding_guard as guard
    from workflow import onboarding_sources as sources
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    app = complete(otp, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    assert schedule()["auto_release_queued"] == 1
    action = PendingAction.objects.get(kind="auto_release", subject_id=app.public_ref)
    request = cycle._request(action)
    assert request["effect"] == sources.RELEASE
    assert cycle.native(request)["finding"]

    def reason():
        with pytest.raises(sources.Held) as held:
            cycle.native(request)
        return held.value.code

    settings.CATALYST_RELEASE_MODE = "owner"  # what the code says when nobody sets it
    assert reason() == "held_bad_config"
    run_worker()  # Switched back on purpose: the application closes the queued release by itself, so the fault ends.
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("done", "release_mode_owner")
    settings.CATALYST_RELEASE_MODE = "automatic"
    assert reason() == "held_by_case"  # the step is done
    # One that was held after waiting too long stays and keeps the fault. A release by hand meets the same history
    # check (a synthetic address would skip it), and in this mode nobody publishes the receipt that it asks for.
    settings.CATALYST_RELEASE_MODE = "owner"
    PendingAction.objects.filter(pk=action.pk).update(
        status="held", last_error=ledger.SOURCE_WAIT_EXCEEDED
    )
    run_worker()
    assert reason() == "held_bad_config"
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    assert release() == {"dry_run": False, "released": 0, guard.HISTORY: 1}


def test_bbl12_bobs_wait_item_never_blocks_the_first_nda_receipt_or_its_release(
    otp, monkeypatch, settings
):
    from tests.held_wait_support import assert_wait_item_never_blocks_the_release

    app, handoff = _nda_case(otp, monkeypatch, settings)
    assert_wait_item_never_blocks_the_release(handoff, app, monkeypatch)


def test_bbl12_bobs_wait_item_never_blocks_an_nda_step_receipt_or_its_release(
    otp, monkeypatch, settings
):
    from tests.held_wait_support import assert_wait_item_never_blocks_the_release
    from workflow import ledger

    app, handoff = _nda_case(otp, monkeypatch, settings)
    assert ledger.run_one({handoff.kind: ledger.handlers()[handoff.kind]})
    step = PendingAction.objects.get(kind="create_agreement", subject_id=app.public_ref)
    assert_wait_item_never_blocks_the_release(step, app, monkeypatch)


def test_bbl12_bobs_wait_item_never_blocks_a_continuation_receipt_or_its_release(
    otp, monkeypatch
):
    from tests.held_wait_support import assert_wait_item_never_blocks_the_release
    from tests.test_provisioning import approved

    app, _ = approved(otp, monkeypatch)
    action = PendingAction.objects.get(
        kind="provision_create", subject_id=app.public_ref
    )
    assert_wait_item_never_blocks_the_release(action, app, monkeypatch)


@pytest.mark.parametrize("mode", ["one_time_password", "set_your_own"])
def test_in_progress_applicant_reaches_activation_one_published_receipt_at_a_time(
    otp, settings, monkeypatch, publisher_estate, mode
):
    from agreements import signing_mail
    from agreements.models import AgreementInstance
    from applications.models import Application
    from correspondence.models import (
        ApprovedMessage,
        MessageTemplate,
        MessageTemplateVersion,
        OutboundMessage,
        StaffItem,
    )
    from provisioning.models import CredentialSetup
    from tests.test_credentials import LINK, post as set_own_password, welcome_template
    from tests.test_onboarding_sources import TENANT
    from workflow import onboarding_guard as guard, onboarding_nda
    from workflow import onboarding_receipts as receipts, onboarding_sources as sources

    ensure_notice_templates()
    approve_real(otp.committed)
    real_version(
        otp.committed, "data_notice", 2, "Synthetic automated assessment notice."
    )
    password_template(otp)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = mode
    if mode == "set_your_own":
        welcome_template(otp)
    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "APPROVER"
    settings.CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE = SIGNATURE
    settings.CATALYST_AGREEMENT_COUNTERSIGN = "automatic"
    settings.CATALYST_RELEASE_MODE = "automatic"
    # A provider read between publication and dispatch changes the bound observation
    # (as it would in production); a slower poll lets each published step dispatch.
    settings.CATALYST_AGREEMENT_READ_INTERVAL_SECONDS = 10
    settings.CATALYST_AGREEMENT_READ_MIN_INTERVAL_SECONDS = 0
    settings.CATALYST_RELEASE_RECHECK_SECONDS = 1
    # dy7.10.1: the guard's source-evidence waits back off from the base, not the release recheck.
    settings.CATALYST_SOURCE_WAIT_BASE_SECONDS = 1
    settings.CATALYST_SOURCE_WAIT_CAP_SECONDS = 1
    # The service sends every signing link; the native tenant is enrolled.
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = TENANT
    settings.CATALYST_AGREEMENT_WRITER_SHA256 = onboarding_nda.writer_tag(TENANT)
    company_templates(otp)
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    from tests.test_intake_notice import template_owner

    link_owner = template_owner(otp.committed, "owner-signing-links")
    for kind in ("nda", "user_agreement"):
        real_version(
            otp.committed,
            f"agreement_link_{kind}",
            2,
            "Hello $display_name, please sign at $link.",
            owner=link_owner,
        )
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
    scripted(monkeypatch, result.model_dump())
    monkeypatch.setattr(live, "build", lambda *args, **kwargs: agent.TEST_MODEL)
    monkeypatch.setattr(agent._models, "ALLOW_MODEL_REQUESTS", False)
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

    # The deployed boundary for every effect: no reserved-domain bypass. First-time
    # effects have their own coverage and receive a synthetic seven-source receipt
    # here. Every continuation effect clears only through the cycle.
    #
    # STAND-IN: the set-your-own web redemption (`provision_set_password`) has no
    # discoverable intent, and the policy for its evidence is undecided (dy7.11.1).
    # Without a receipt it refuses (asserted below, before the stand-in is used);
    # the synthetic receipt here only stands in for that undecided policy so the
    # rest of the journey can be exercised. It is recorded and asserted by name.
    STAND_IN = "provision_set_password"
    stood_in = []
    estate = publisher_estate
    discovery = _continuation_estate(estate)
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    evaluate = guard.independent_disposition

    def continued(scope_or_request):
        provider_binding = scope_or_request.get("provider") or {}
        return (
            scope_or_request["effect"] in sources.CONTINUATION
            or "kind" in provider_binding
        )

    waited, cleared = set(), set()

    def disposition(scope, *, service_reply=False):
        label = scope["effect"] + (
            "/later" if "kind" in (scope.get("provider") or {}) else ""
        )
        if scope["effect"] == STAND_IN:
            stood_in.append(scope["effect"])
        if not continued(scope):
            key = receipts.digest(scope)
            now = int(time.time())
            effect = "service_correspondence" if service_reply else scope["effect"]
            estate.put(
                estate.ready,
                key + ".json",
                estate.encode(
                    {
                        role: {
                            "scope": key,
                            "finding": finding,
                            "observed_at": now,
                            "expires_at": now + 60,
                            "receipt_sha256": receipts.digest(["synthetic", role, key]),
                        }
                        for role, finding in receipts.required_findings(effect).items()
                    }
                ),
                estate.owner,
            )
        outcome = evaluate(scope, service_reply=service_reply)
        if continued(scope):
            (cleared if outcome == "" else waited).add(label)
        return outcome

    monkeypatch.setattr(guard, "independent_disposition", disposition)
    published = set()

    def drive(done, what):
        deadline = time.monotonic() + 120
        while not done():
            assert time.monotonic() < deadline, (
                what,
                list(
                    PendingAction.objects.exclude(status="done").values_list(
                        "kind", "status", "last_error", "attempts"
                    )
                ),
                sorted(waited),
                sorted(cleared),
                sorted(published),
                list(
                    StaffItem.objects.filter(status="open").values_list(
                        "reason_code", flat=True
                    )
                ),
                list(app.events.order_by("-pk").values_list("kind", flat=True)[:12]),
            )
            run_worker()
            chosen, held = _publish(estate, discovery, select=continued)
            published.update(
                r["effect"] + ("/later" if "kind" in r.get("provider", {}) else "")
                for r in chosen
            )
            time.sleep(0.5)

    app = apply(otp, contribution=text, reason=text)

    def issued(kind):
        return AgreementInstance.objects.filter(
            application=app,
            agreement_type__key=kind,
            issue_status="issued",
            application__outbound_messages__template_key=f"agreement_link_{kind}",
        ).exists()

    for kind in ("nda", "user_agreement"):
        drive(lambda: issued(kind), f"{kind} issued")
        instance = applicant_signs(otp, app, kind)
        drive(
            lambda: (
                AgreementInstance.objects.get(pk=instance.pk).custody_status
                == "stored_verified"
            ),
            f"{kind} custody",
        )
    if mode == "set_your_own":
        drive(
            lambda: any(
                LINK.search(m.body) for m in mail.outbox if m.to == [app.email]
            ),
            "invitation",
        )
        (path,) = {
            LINK.search(m.body).group(1)
            for m in mail.outbox
            if m.to == [app.email] and LINK.search(m.body)
        }
        setup = CredentialSetup.objects.get(request__application=app)
        assert setup.state in ("invited", "presented")
        # The redemption is still gated: with no receipt it refuses as unverified history.
        with monkeypatch.context() as gated:
            gated.setattr(guard, "independent_disposition", evaluate)
            assert (
                guard.problem(app, STAND_IN, input_ref=str(setup.public_id))
                == guard.HISTORY
            )
        assert not stood_in
        assert set_own_password(path).status_code == 200
        assert stood_in and set(stood_in) == {STAND_IN}
    drive(
        lambda: (
            Application.objects.get(pk=app.pk).stage == "active"
            # The link flow's welcome is attempted once its own receipt clears. This
            # fixture has no SMTP listener, so the attempt itself ends with the transport.
            and (mode == "one_time_password" or "initial_welcome" in cleared)
        ),
        "activation",
    )
    chain = {
        "countersign_agreement",
        "advance_agreements",
        "create_agreement/later",
        "distribute_agreement/later",
        "send_signing_link/later",
        "provision",
        "provision_create",
        "provision_activate",
    }
    if mode == "set_your_own":
        chain.add("initial_welcome")
    # Each step was discovered, waited without its receipt, then cleared with it.
    assert chain <= published, chain - published
    assert chain <= waited, chain - waited
    assert chain <= cleared, chain - cleared
    assert [method for method, _ in otp.stub.calls].count("POST") == 1
    assert (
        CountersignClaim.objects.filter(
            instance__application=app, state="signed"
        ).count()
        == 2
    )
    if mode == "one_time_password":
        assert not stood_in
    # Exactly once: each agreement's envelope, each signing mail, and the welcome.
    for kind in ("nda", "user_agreement"):
        instance = AgreementInstance.objects.get(
            application=app, agreement_type__key=kind
        )
        assert [env["externalId"] for env in otp.fake.envelopes.values()].count(
            instance.external_key
        ) == 1, kind
        assert (
            OutboundMessage.objects.filter(
                application=app, template_key=f"agreement_link_{kind}"
            ).count()
            == 1
        ), kind
    assert len(otp.fake.calls("POST", "/envelope/use")) == 2
    assert sum(m.to == [app.email] and "/sign/" in m.body for m in mail.outbox) == 2
    if mode == "one_time_password":
        assert app.events.filter(kind="provisioning_welcome_password_sent").count() == 1
        assert [m.to for m in mail.outbox if m.subject == "Your mailbox"] == [
            [app.email]
        ]
    else:
        welcome = ApprovedMessage.objects.get(
            application=app, kind=ApprovedMessage.Kind.WELCOME
        )
        assert (
            PendingAction.objects.filter(
                kind="send_message", input_ref=welcome.send_ref
            ).count()
            == 1
        )
        assert OutboundMessage.objects.filter(approved_message=welcome).count() <= 1


# --- dy7.11.2: the pre-agreement journey, discovered and attested like the first verification --------------------


class _Journey:
    """Discover one queued action, observe its native history, and prove each refusal is attributable: the
    observation is accepted, refused after one committed change, and accepted again once the change is undone."""

    def __init__(self, env, monkeypatch, action):
        from workflow.management.commands import catalyst_onboarding_cycle as cycle

        self.env, self.monkeypatch, self.cycle = env, monkeypatch, cycle
        self.action = action
        self.owner = env.committed.connect("owner", autocommit=True)
        self.request = cycle._request(action)
        self.app = self._app()

    def _app(self):
        from applications.models import Application

        return Application.objects.get(public_ref=self.action.subject_id)

    def accepted(self):
        assert self.cycle._request(self.action) == self.request
        manifest = self.cycle.native(self.request)
        assert manifest["scope"] == self.request["scope"]
        assert manifest["effect"] == self.request["effect"]
        assert manifest["action"] == self.action.pk
        assert self.app.email.encode() not in json.dumps(manifest).encode()
        return manifest

    def refused(self, request=None):
        # dy7.9.23: whatever the case's own records say against its step is an expected hold, never a fault.
        with pytest.raises(ValueError, match="^held_by_case$"):
            self.cycle.native(request or self.request)

    def refused_while(self, do, undo):
        self.accepted()
        do()
        self.refused()
        undo()
        self.accepted()

    def sql(self, statement, *args):
        self.owner.execute(statement, list(args))

    def guard_scope(self, effect, input_ref, service_digest=""):
        """The scope the dispatch guard itself builds for this action, captured at its receipt lookup."""
        from workflow import onboarding_guard as guard

        seen = {}

        def capture(scope, *, service_reply=False):
            seen["scope"], seen["service_reply"] = scope, service_reply
            return guard.HISTORY

        with self.monkeypatch.context() as patched:
            patched.setattr(guard, "_isolated_recipient", lambda aliases: False)
            patched.setattr(guard, "independent_disposition", capture)
            reason = guard.problem(
                self._app(),
                effect,
                input_ref=input_ref,
                claim=self.action,
                service_digest=service_digest,
            )
        assert reason == guard.HISTORY, reason
        return seen

    def common_refusals(self, *, paused=True):
        """Another case or identity, a conflicting application, a second action, a pause.

        A staff reply is a human act that a pause on the case does not hold (`paused=False`)."""
        from applications.models import Application
        from workflow import onboarding_receipts as receipts
        from workflow.models import AutomationPause

        for key in ("case", "identities", "scope", "input", "action", "effect"):
            self.refused({**self.request, key: receipts.digest(["substitute", key])})
        app = self.app
        twin = {}
        self.refused_while(
            lambda: twin.setdefault(
                "app",
                Application.objects.create(
                    email=app.email,
                    email_key=app.email_key,
                    display_name="Synthetic Twin",
                    stage="withdrawn",
                ),
            ),
            lambda: self.sql(
                "DELETE FROM applications_application WHERE id = %s", twin["app"].pk
            ),
        )
        second = {}
        self.refused_while(
            lambda: second.setdefault(
                "action",
                PendingAction.objects.create(
                    kind=self.action.kind,
                    subject_type="application",
                    subject_id=app.public_ref,
                    input_ref=self.action.input_ref,
                    idempotency_key=f"dy7112-second:{self.action.pk}",
                ),
            ),
            lambda: self.sql(
                "DELETE FROM workflow_pendingaction WHERE id = %s", second["action"].pk
            ),
        )
        if paused:
            self.refused_while(
                lambda: AutomationPause.objects.create(
                    subject_type="application",
                    subject_id=app.public_ref,
                    reason="synthetic",
                    actor_ref="synthetic",
                ),
                lambda: self.resume(app),
            )

    @staticmethod
    def resume(app):
        """A pause is cleared only with an audited staff resume in the same transaction (workflow 0005)."""
        from django.db import transaction
        from applications.models import ApplicationEvent
        from workflow.models import AutomationPause

        with transaction.atomic():
            ApplicationEvent.objects.create(
                application=app,
                kind="automation_resumed",
                actor_type="staff",
                actor_ref="synthetic-operator",
                data={"note": "synthetic resume after the refusal check"},
            )
            AutomationPause.objects.filter(
                subject_type="application", subject_id=app.public_ref
            ).delete()

    def stage_refusal(self, other):
        stage = self.app.stage
        self.refused_while(
            lambda: self.sql(
                "UPDATE applications_application SET stage = %s WHERE id = %s",
                other,
                self.app.pk,
            ),
            lambda: self.sql(
                "UPDATE applications_application SET stage = %s WHERE id = %s",
                stage,
                self.app.pk,
            ),
        )

    def identity_refusal(self):
        """The contact-verification state the effect does not expect."""
        verified = self.app.contact_verified_at
        self.refused_while(
            lambda: self.sql(
                "UPDATE applications_application SET contact_verified_at = %s WHERE id = %s",
                None if verified else self.app.created_at,
                self.app.pk,
            ),
            lambda: self.sql(
                "UPDATE applications_application SET contact_verified_at = %s WHERE id = %s",
                verified,
                self.app.pk,
            ),
        )


@pytest.fixture
def routine(c, settings):
    """tests.test_routine_advance's `r`: the assessment chain with the routine policy acting."""
    settings.CATALYST_ROUTINE_ADVANCE_ACTIVATION = 2
    settings.CATALYST_ROUTINE_DAILY_SENDS = 5
    settings.CATALYST_ROUTINE_RETRY_AFTER_SECONDS = 0
    settings.CATALYST_ROUTINE_RETRY_LIMIT = 1
    return c


def _journey_settings(settings):
    settings.CATALYST_INTAKE_RECEIPT = True
    settings.CATALYST_RECEIPT_IS_VERIFICATION = False


def test_dy7112_send_receipt_is_discovered_for_a_new_submission_only(
    p2, monkeypatch, settings
):
    from django.test import Client
    from urllib.parse import urlencode
    from tests.test_outbound import FORM, VALID

    _journey_settings(settings)
    assert (
        Client()
        .post(FORM, urlencode(VALID), content_type="application/x-www-form-urlencoded")
        .status_code
        == 302
    )
    action = PendingAction.objects.get(kind="send_receipt")
    j = _Journey(p2, monkeypatch, action)
    assert j.request["effect"] == "send_receipt"
    manifest = j.accepted()
    assert manifest["version"] == action.input_ref
    seen = j.guard_scope("send_receipt", action.input_ref)
    from workflow import onboarding_receipts as receipts

    assert receipts.digest(seen["scope"]) == j.request["scope"]
    j.common_refusals()
    j.identity_refusal()
    j.stage_refusal("contact_verified")
    # A prior receipt (its success event) refuses for good.
    from applications.models import ApplicationEvent

    ApplicationEvent.objects.create(
        application=j.app,
        kind="receipt_sent",
        actor_type="system",
        actor_ref="synthetic",
        data={},
    )
    j.refused()


def test_dy7112_evidence_collection_is_discovered_for_the_one_adopted_version(
    ev, monkeypatch
):
    from tests.test_evidence import activate as activate_collection
    from tests.test_evidence import url

    app = apply(ev, work_url_1=url(ev, "/w"), contribution="I wrote the parser.")
    activate_collection()  # the owner's release of held collection starts (D-34)
    action = PendingAction.objects.get(
        kind="start_evidence_collection", subject_id=app.public_ref
    )
    assert action.status == "queued"
    j = _Journey(ev, monkeypatch, action)
    assert j.accepted()["version"] == action.input_ref
    from workflow import onboarding_receipts as receipts

    seen = j.guard_scope("start_evidence_collection", action.input_ref)
    assert receipts.digest(seen["scope"]) == j.request["scope"]
    j.common_refusals()
    j.identity_refusal()
    j.stage_refusal("assessing")
    # A finished first action is not a second first action, and no other key is accepted.
    j.refused_while(
        lambda: j.sql(
            "UPDATE workflow_pendingaction SET idempotency_key = %s WHERE id = %s",
            "claims_missing_recovery:0",
            action.pk,
        ),
        lambda: j.sql(
            "UPDATE workflow_pendingaction SET idempotency_key = %s WHERE id = %s",
            action.idempotency_key,
            action.pk,
        ),
    )


def test_dy7112_run_assessment_is_discovered_for_the_cases_own_uninvoked_run(
    a, monkeypatch, settings
):
    from assessments.models import AssessmentInvocation
    from tests.test_assessment import queued, valid

    app, run, _ = queued(a, monkeypatch, settings, valid())
    action = PendingAction.objects.get(
        kind="run_assessment", input_ref=str(run.public_id)
    )
    j = _Journey(a, monkeypatch, action)
    assert j.accepted()["run"] == str(run.public_id)
    from workflow import onboarding_receipts as receipts

    seen = j.guard_scope("run_assessment", run.public_id)
    assert receipts.digest(seen["scope"]) == j.request["scope"]
    j.common_refusals()
    j.identity_refusal()
    j.stage_refusal("awaiting_decision")
    j.refused_while(
        lambda: j.sql(
            "UPDATE assessments_assessmentrun SET status = 'reserved' WHERE id = %s",
            run.pk,
        ),
        lambda: j.sql(
            "UPDATE assessments_assessmentrun SET status = 'queued' WHERE id = %s",
            run.pk,
        ),
    )
    # An invocation already recorded (the model may have been called) refuses for good.
    AssessmentInvocation.objects.create(
        run=run,
        application=app,
        snapshot_sha256=run.snapshot_sha256,
        attempt=1,
        reserved_requests=1,
        reserved_tokens=1,
    )
    j.refused()


def test_dy7112_routine_advance_is_discovered_for_the_current_succeeded_run(
    routine, monkeypatch, settings
):
    r = routine
    from tests.test_assessment import assessed
    from tests.test_routine_advance import routine_admit

    handlers = dict(settings.CATALYST_ACTION_HANDLERS)
    settings.CATALYST_ACTION_HANDLERS = {
        k: v for k, v in handlers.items() if k != "routine_advance"
    }
    app, run, _ = assessed(r, monkeypatch, routine_admit())
    settings.CATALYST_ACTION_HANDLERS = handlers
    assert app.stage == "awaiting_decision" and run.status == "succeeded"
    action = PendingAction.objects.get(
        kind="routine_advance", input_ref=str(run.public_id)
    )
    j = _Journey(r, monkeypatch, action)
    assert j.accepted()["run"] == str(run.public_id)
    from workflow import onboarding_receipts as receipts

    seen = j.guard_scope("routine_advance", run.public_id)
    assert receipts.digest(seen["scope"]) == j.request["scope"]
    j.common_refusals()
    j.identity_refusal()
    j.stage_refusal("assessing")


@pytest.mark.parametrize(
    "verdict", ["proceed_without_claims", "requeue_missing_assessment"]
)
def test_dy7112_coordinator_actions_are_discovered_from_the_recomputed_verdict(
    runtime_agent, p2, monkeypatch, verdict
):
    from assessments import coordinator
    from correspondence.staff_items import open_item
    from tests.test_coordinator import quiet, set_stage
    from tests.test_outbound import verified_application

    app = quiet(verified_application())
    if verdict == "proceed_without_claims":
        open_item("claims_missing", f"evidence:{app.public_ref}", application=app)
    else:
        set_stage(p2, app, "assessing")
    assert coordinator.classify(app).action == verdict
    assert coordinator.queue(app)
    action = PendingAction.objects.get(kind=coordinator.KIND, subject_id=app.public_ref)
    j = _Journey(p2, monkeypatch, action)
    assert j.request["effect"] == verdict and j.request["input"] == ""
    j.accepted()
    from workflow import onboarding_receipts as receipts

    seen = j.guard_scope(verdict, "")
    assert receipts.digest(seen["scope"]) == j.request["scope"]
    j.common_refusals()
    j.identity_refusal()
    # A stage that changes the verdict changes the effect: the request no longer matches.
    j.stage_refusal("awaiting_decision")
    # A held or reconciling action is not discovered at all.
    for effect in ("continue_imported_assessment", "reprepare_legacy_review"):
        j.refused({**j.request, "effect": effect})


def _service_reply(p2, monkeypatch):
    """A verified pre-NDA applicant with one human-approved, never-sent staff reply: its journey and the message."""
    from tests.test_outbound import OPERATOR, staff, verified_application

    app = verified_application()
    PendingAction.objects.filter(subject_id=app.public_ref).update(status="done")
    operator = staff(p2, "operator", OPERATOR)
    draft = staff_actions.preview_staff_message(
        app.pk, operator, "About your application", "A synthetic staff reply."
    )
    message = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, operator
    )
    action = PendingAction.objects.get(
        kind="send_staff_message", input_ref=str(message.send_ref)
    )
    return _Journey(p2, monkeypatch, action), message


def test_dy7112_a_service_reply_is_discovered_only_for_a_pre_nda_applicant(
    p2, monkeypatch
):
    from tests.support import on_file

    j, message = _service_reply(p2, monkeypatch)
    app = j.app
    assert j.request["effect"] == "service_correspondence"
    assert j.request["content"] == message.content_sha256
    assert j.accepted()["content"] == message.content_sha256
    from workflow import onboarding_receipts as receipts

    seen = j.guard_scope(
        "staff_message", message.send_ref, service_digest=message.content_sha256
    )
    assert seen["service_reply"] is True
    assert receipts.digest(seen["scope"]) == j.request["scope"]
    j.refused({**j.request, "content": receipts.digest("other content")})
    j.common_refusals(paused=False)
    j.identity_refusal()
    j.stage_refusal("agreements")
    j.refused_while(
        lambda: j.sql(
            "UPDATE correspondence_approvedmessage SET disposition = 'accepted_by_server' WHERE id = %s",
            message.pk,
        ),
        lambda: j.sql(
            "UPDATE correspondence_approvedmessage SET disposition = 'active' WHERE id = %s",
            message.pk,
        ),
    )
    # A member's service reply stays held: nothing is ever discovered for it.
    on_file(app.email, "--user-agreement", "Synthetic prior membership")
    j.refused()


def test_dy7112_exempt_effects_proceed_without_a_receipt_but_keep_identity_and_duplicate_checks(
    p2, monkeypatch, tmp_path
):
    """A withdrawal and an identity confirmation need no seven-source receipt in the production profile (a
    privacy right and the applicant's own address change). The guard still refuses an erased identity and a second
    application on the same identity, and the withdrawal's own duplicate suppression still holds."""
    import os

    from applications.models import Application
    from provisioning import closure
    from provisioning.models import WithdrawalConfirmation
    from tests.test_agreements import grant
    from tests.test_outbound import staff, verified_application
    from workflow import onboarding_guard as guard

    app = verified_application()
    PendingAction.objects.filter(subject_id=app.public_ref).update(status="done")
    empty = tmp_path / "no-receipts"
    empty.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "DIRECTORY", empty)
    monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    for effect in ("withdrawal_confirmation", "identity_confirmation"):
        assert guard.problem(app, effect, input_ref="synthetic") == ""
    # An onboarding effect in the same profile still waits for its receipt.
    assert guard.problem(app, "run_assessment", input_ref="synthetic") == guard.HISTORY

    closer = grant(p2, staff(p2, "application-closer"), "close_application")
    row = closure.request_withdrawal_link(
        app.pk, closer, "Applicant asked to withdraw by email"
    )
    before = len(mail.outbox)
    run_worker()
    row.refresh_from_db()
    assert row.state == "sent" and len(mail.outbox) == before + 1
    # A second action for the same confirmation and another worker pass send nothing more.
    PendingAction.objects.create(
        kind=closure.WITHDRAW_SEND,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(row.public_id),
        idempotency_key=f"dy7112-duplicate:{row.public_id}",
    )
    run_worker()
    assert len(mail.outbox) == before + 1
    assert WithdrawalConfirmation.objects.filter(application=app).count() == 1

    for effect in ("withdrawal_confirmation", "identity_confirmation"):
        erased = Application.objects.get(pk=app.pk)
        erased.email_key = "erased:" + "0" * 64
        assert (
            guard.problem(erased, effect, input_ref="synthetic")
            == "onboarding_identity_unverified"
        )
    Application.objects.create(
        email=app.email,
        email_key=app.email_key,
        display_name="Synthetic Twin",
        stage="withdrawn",
    )
    for effect in ("withdrawal_confirmation", "identity_confirmation"):
        assert (
            guard.problem(app, effect, input_ref="synthetic")
            == "onboarding_identity_ambiguous"
        )


# --- dy7.11.2 fix pass: what each first-time check refuses, retries, the pause, the holds ----------------------------

DANGLING = 2_000_000_000  # an id no row has: foreign keys are deferred, and these changes are never committed


@contextmanager
def _transient():
    """Changes made inside are rolled back on exit: nothing here is ever committed."""
    with transaction.atomic():
        yield
        transaction.set_rollback(True)


class _Evidence:
    """One queued journey action and its observer request, asked of `onboarding_journey` directly (no snapshot role
    and no committed estate), so each `require` can be shown to be the one that refuses."""

    def __init__(self, action):
        from workflow.management.commands import catalyst_onboarding_cycle as cycle

        self.pk = action.pk
        self.request = cycle._request(action)

    def give(self, **attrs):
        """The evidence for the case as stored, or as it would read with `attrs` (the application role may not
        edit an application's identity columns)."""
        from applications.models import Application
        from workflow import onboarding_journey as journey

        action = PendingAction.objects.get(pk=self.pk)
        app = Application.objects.get(public_ref=action.subject_id)
        for name, value in attrs.items():
            setattr(app, name, value)
        return journey.evidence(action, app, self.request)

    def refused_by(self, name, change):
        """Given; refused once `change` is made inside a rolled-back transaction; given again after it."""
        assert self.give(), name
        with _transient():
            change()
            with pytest.raises(ValueError):
                self.give()
        assert self.give(), name

    def due(self):
        from workflow.management.commands import catalyst_onboarding_cycle as cycle

        return (
            cycle._due(timezone.now() + timedelta(seconds=5))
            .filter(pk=self.pk)
            .exists()
        )


def _receipt_estate(settings):
    """A new submission whose intake receipt is queued and unsent."""
    from django.test import Client
    from urllib.parse import urlencode
    from tests.test_outbound import FORM, VALID

    _journey_settings(settings)
    assert (
        Client()
        .post(FORM, urlencode(VALID), content_type="application/x-www-form-urlencoded")
        .status_code
        == 302
    )
    return PendingAction.objects.get(kind="send_receipt")


def test_dy7112_each_first_time_check_refuses_the_history_it_guards_against(
    p2, settings
):
    from agreements.models import (
        AgreementInstance,
        AgreementTemplateVersion,
        AgreementType,
    )
    from applications.models import Application, ApplicationEvent
    from correspondence.models import AddressChange
    from correspondence.staff_items import open_item
    from provisioning.models import AddressReservation, ProvisioningRequest
    from workflow.models import AutomationPause

    action = _receipt_estate(settings)
    app = Application.objects.get(public_ref=action.subject_id)
    evidence = _Evidence(action)

    def event(kind):
        return lambda: ApplicationEvent.objects.create(
            application=app,
            kind=kind,
            actor_type="system",
            actor_ref="synthetic",
            data={},
        )

    def address_change(**fields):
        return lambda: AddressChange.objects.create(
            held_message_id=DANGLING,
            verified_request_id=DANGLING,
            new_address_challenge_id=DANGLING,
            expires_at=timezone.now(),
            **fields,
        )

    def pause(subject_type, subject_id):
        return lambda: AutomationPause.objects.create(
            subject_type=subject_type,
            subject_id=subject_id,
            reason="synthetic",
            actor_ref="synthetic",
        )

    def agreement():
        template = AgreementTemplateVersion.objects.create(
            agreement_type=AgreementType.objects.get(key="nda"),
            version=999,
            provider_template_ref="synthetic-template",
            provider_template_number=1,
            recipient_slots={"SIGNER:1": 1},
            pdf_sha256="0" * 64,
        )
        AgreementTemplateVersion.objects.filter(pk=template.pk).update(
            status="approved", approved_by="user:synthetic", approved_at=timezone.now()
        )
        AgreementInstance.objects.create(
            application=app,
            agreement_type=template.agreement_type,
            template_version=template,
            external_key="synthetic",
            issue_status="create_pending",
        )

    def provisioning_request():
        reservation = AddressReservation.objects.create(
            application=app,
            local_part="synthetic.applicant",
            domain="example.test",
            basis="naming_rule",
        )
        ProvisioningRequest.objects.create(
            application=app,
            reservation=reservation,
            method="api",
            quota_mb=1,
            send_limit=1,
            prerequisite_digest="0" * 64,
        )

    cases = {
        "a repeat submission": event("repeat_submission"),
        "an adopted existing member": event("adopted_existing_member"),
        "an address change of this case": address_change(
            application=app, new_address="elsewhere@example.test"
        ),
        "an address change to this address": address_change(
            application_id=DANGLING, new_address=app.email_key
        ),
        "an agreement": agreement,
        "a provisioning request": provisioning_request,
        "an open hard bounce": lambda: open_item(
            "hard_bounce", "synthetic", application=app
        ),
        "a pause on the case": pause("application", app.public_ref),
    }
    for name, change in cases.items():
        evidence.refused_by(name, change)
    assert evidence.give()
    with _transient():
        confirm_repeats(app, repeat_submission(app))
        assert evidence.give()  # a person said that repeat is this same case
        repeat_submission(app)
        with pytest.raises(ValueError):
            evidence.give()  # a later one was not part of it
    for name, key in (
        ("an erased key", "erased:" + "0" * 64),
        ("a key that is not the address", "someone.else@example.test"),
    ):
        with pytest.raises(ValueError):
            evidence.give(email_key=key)


RESTORE_HOLD_ROW = (
    "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref, created_at)"
    " VALUES ('system', '00000000-0000-0000-0000-00000000aaaa', 'synthetic restore hold', 'synthetic', now())"
)


@pytest.mark.parametrize(
    "history", ["first_generation_record", "member_agreement", "restore_hold"]
)
def test_dy7112_a_history_only_the_owner_can_record_refuses(p2, settings, history):
    from applications.models import Application
    from tests.support import on_file

    action = _receipt_estate(settings)
    app = Application.objects.get(public_ref=action.subject_id)
    evidence = _Evidence(action)
    assert evidence.give()
    owner = p2.committed.connect("owner", autocommit=True)
    if history == "member_agreement":
        on_file(app.email, "--user-agreement", "Synthetic prior membership")
    elif history == "restore_hold":
        owner.execute(
            RESTORE_HOLD_ROW
        )  # placed only by the restore, or by hand by the owner
    else:
        owner.execute(
            """INSERT INTO firstgen_importedrecord
            (v1_table, v1_id, kind, message_id, target, data, run_ref, application_id)
            VALUES ('case', 'fixture', 'synthetic', '', '', '{}', %s, %s)""",
            (app.public_ref, app.pk),
        )
    with pytest.raises(ValueError):
        evidence.give()


def _decision(app, run):
    from assessments.models import QualificationDecision

    return lambda: QualificationDecision.objects.create(
        application=app,
        adopted_version_id=run.adopted_version_id,
        run=run,
        outcome="hold",
        basis="model_assisted",
        reason_code="synthetic",
        snapshot_sha256=run.snapshot_sha256,
        actor_ref="synthetic",
    )


def _another_run(run, status):
    from assessments.models import AssessmentRun

    def make():
        clone = AssessmentRun.objects.get(pk=run.pk)
        clone.pk = clone.id = None
        clone.public_id = uuid.uuid4()
        clone.status = status
        clone.save(force_insert=True)

    return make


def test_dy7112_the_assessment_checks_refuse_a_decision_another_queued_run_and_another_version(
    a, monkeypatch, settings
):
    from tests.test_assessment import queued, valid

    app, run, _ = queued(a, monkeypatch, settings, valid())
    action = PendingAction.objects.get(
        kind="run_assessment", input_ref=str(run.public_id)
    )
    evidence = _Evidence(action)
    evidence.refused_by("an existing decision", _decision(app, run))
    # PostgreSQL allows one run in flight per case, so only the owner can let a second one exist: the check is the
    # second line of defence behind that index, and is shown to hold with the index out of the way.
    owner = a.committed.connect("owner", autocommit=True)
    (indexdef,) = owner.execute(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'assessment_run_one_in_flight'"
    ).fetchone()
    owner.execute("DROP INDEX assessment_run_one_in_flight")
    try:
        evidence.refused_by("another queued run", _another_run(run, "queued"))
    finally:
        # Restored as the migration (assessments 0004) wrote it. Executing the `indexdef` read back above would
        # re-parse its deparsed predicate into an equivalent but differently cast expression, and the shared test
        # database would keep a catalog entry no fresh database has (tests/test_release_rollback.py compares them).
        owner.execute(
            "CREATE UNIQUE INDEX assessment_run_one_in_flight ON assessments_assessmentrun (application_id)"
            " WHERE status IN ('queued', 'reserved')"
        )
    assert (
        owner.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'assessment_run_one_in_flight'"
        ).fetchone()[0]
        == indexdef
    ), "the index was not restored exactly"
    # A run on a version other than the one the applicant adopted (the owner is the only role that may edit a run).
    other = owner.execute(
        "INSERT INTO applications_submissionversion (application_id, public_id, version_number, origin, submitted_fields)"
        " VALUES (%s, gen_random_uuid(), 99, 'form', '{}') RETURNING id",
        [app.pk],
    ).fetchone()[0]
    assert evidence.give()
    owner.execute(
        "UPDATE assessments_assessmentrun SET adopted_version_id = %s WHERE id = %s",
        [other, run.pk],
    )
    with pytest.raises(ValueError):
        evidence.give()
    owner.execute(
        "UPDATE assessments_assessmentrun SET adopted_version_id = %s WHERE id = %s",
        [run.adopted_version_id, run.pk],
    )
    assert evidence.give()


def test_dy7112_the_routine_checks_refuse_a_decision_and_a_run_that_is_not_the_latest(
    routine, monkeypatch, settings
):
    from tests.test_assessment import assessed
    from tests.test_routine_advance import routine_admit

    handlers = dict(settings.CATALYST_ACTION_HANDLERS)
    settings.CATALYST_ACTION_HANDLERS = {
        k: v for k, v in handlers.items() if k != "routine_advance"
    }
    app, run, _ = assessed(routine, monkeypatch, routine_admit())
    settings.CATALYST_ACTION_HANDLERS = handlers
    action = PendingAction.objects.get(
        kind="routine_advance", input_ref=str(run.public_id)
    )
    evidence = _Evidence(action)
    evidence.refused_by("an existing decision", _decision(app, run))
    evidence.refused_by("a newer run", _another_run(run, "failed"))


def test_dy7112_a_requeued_internal_action_is_rediscovered_and_attested_while_attempts_remain(
    a, monkeypatch, settings
):
    from assessments.models import AssessmentInvocation
    from tests.test_assessment import queued, valid

    app, run, _ = queued(a, monkeypatch, settings, valid())
    action = PendingAction.objects.get(
        kind="run_assessment", input_ref=str(run.public_id)
    )
    evidence = _Evidence(action)
    actions = PendingAction.objects.filter(pk=action.pk)
    assert evidence.due() and evidence.give()
    # A rate-limited attempt is returned to the queue with its reason: still the one obligation.
    actions.update(last_error="provider_rate_limited")
    assert evidence.due() and evidence.give()
    # A retry after a rejected answer or a dead worker: attempts spent, the run requeued or left reserved with the
    # invocation its own attempt recorded.
    actions.update(attempts=1)
    AssessmentInvocation.objects.create(
        run=run,
        application=app,
        snapshot_sha256=run.snapshot_sha256,
        attempt=1,
        reserved_requests=1,
        reserved_tokens=1,
    )
    assert evidence.due() and evidence.give()
    type(run).objects.filter(pk=run.pk).update(status="reserved")
    assert evidence.due() and evidence.give()
    # More invocations than attempts is history this action did not make.
    AssessmentInvocation.objects.create(
        run=run,
        application=app,
        snapshot_sha256=run.snapshot_sha256,
        attempt=2,
        reserved_requests=1,
        reserved_tokens=1,
    )
    with pytest.raises(ValueError):
        evidence.give()
    # A first attempt still refuses for good once an invocation exists, and so does a spent action.
    actions.update(attempts=0)
    with pytest.raises(ValueError):
        evidence.give()
    actions.update(attempts=action.max_attempts)
    assert not evidence.due()
    with pytest.raises(ValueError):
        evidence.give()


def test_dy7112_a_requeued_send_is_rediscovered_only_while_no_send_was_recorded_for_it(
    p2, settings
):
    from applications.models import Application
    from correspondence.models import OutboundMessage

    action = _receipt_estate(settings)
    app = Application.objects.get(public_ref=action.subject_id)
    evidence = _Evidence(action)
    PendingAction.objects.filter(pk=action.pk).update(attempts=1)
    assert evidence.due() and evidence.give()
    with _transient():
        OutboundMessage.objects.create(
            application=app,
            pending_action_id=action.pk,
            attempt_number=1,
            template_key="receipt",
            template_version="1",
            recipient=app.email,
            message_id="<synthetic@example.test>",
            status="sending",
            attempt_series=0,
            rendered_sha256="0" * 64,
        )
        # The outbound row is the exactly-once fence: nothing past it is rediscovered or attested.
        assert not evidence.due()
        with pytest.raises(ValueError):
            evidence.give()
    assert evidence.due() and evidence.give()


def test_dy7112_a_paused_staff_reply_qualifies_and_the_restore_hold_still_refuses_it(
    p2, monkeypatch
):
    from correspondence.models import OutboundMessage
    from workflow.models import AutomationPause

    j, message = _service_reply(p2, monkeypatch)
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=j.app.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )
    # A staff send is not automated (correspondence.outbound): the takeover path runs while paused.
    assert j.accepted()["content"] == message.content_sha256
    evidence = _Evidence(j.action)
    PendingAction.objects.filter(pk=j.action.pk).update(attempts=1)
    assert evidence.due() and evidence.give()
    with _transient():
        OutboundMessage.objects.create(
            application=j.app,
            pending_action_id=j.action.pk,
            attempt_number=1,
            template_key="staff_message",
            template_version="",
            recipient=j.app.email,
            message_id="<synthetic@example.test>",
            status="sending",
            approved_message=message,
            attempt_series=0,
            rendered_sha256="0" * 64,
        )
        assert not evidence.due()
        with pytest.raises(ValueError):
            evidence.give()
    j.owner.execute(RESTORE_HOLD_ROW)
    with pytest.raises(ValueError):
        evidence.give()
    j.refused()


@pytest.mark.parametrize(
    ("status", "phase", "accepted", "filed", "passes"),
    [
        ("rejected_temporary", "rcpt", False, "none", True),
        ("rejected_temporary", "data", False, "none", True),
        ("transport_blocked", "greeting", False, "none", True),
        ("rejected_temporary", "end", False, "none", False),
        ("rejected_permanent", "rcpt", False, "none", False),
        ("unknown", "end", False, "none", False),
        ("sending", "", False, "none", False),
        ("accepted_by_server", "end", True, "none", False),
        ("rejected_temporary", "rcpt", False, "failed", False),
    ],
)
def test_dy7915_a_staff_reply_retry_qualifies_after_a_refusal_and_never_after_another_attempt(
    p2, monkeypatch, status, phase, accepted, filed, passes
):
    """dy7.9.15: a definitive refusal is the retry's own history; every other earlier exchange still refuses."""
    from django.db.models.functions import Now

    from correspondence.models import OutboundMessage

    j, message = _service_reply(p2, monkeypatch)
    evidence = _Evidence(j.action)
    assert evidence.give()["content"] == message.content_sha256
    with _transient():
        OutboundMessage.objects.create(
            application=j.app,
            pending_action_id=j.action.pk,
            attempt_number=1,
            template_key="staff_message",
            template_version="",
            recipient=j.app.email,
            message_id="<synthetic-refusal@example.test>",
            status=status,
            approved_message=message,
            attempt_series=0,
            protocol_phase_reached=phase,
            filed_copy_state=filed,
            rendered_sha256="0" * 64,
            server_accepted_at=Now() if accepted else None,
        )
        if passes:
            assert evidence.give()["content"] == message.content_sha256
        else:
            with pytest.raises(ValueError):
                evidence.give()
    assert evidence.give()  # rolled back: the unsent reply qualifies again


def test_dy7915_a_refusal_of_a_message_no_longer_active_is_an_earlier_exchange(
    p2, monkeypatch
):
    """The history check treats a refusal as the retry's own only while its message is still active."""
    from django.db.models.functions import Now  # noqa: F401

    from correspondence import outbound
    from correspondence.models import ApprovedMessage, OutboundMessage

    j, message = _service_reply(p2, monkeypatch)
    row = dict(
        application=j.app,
        pending_action_id=j.action.pk,
        attempt_number=1,
        template_key="staff_message",
        template_version="",
        recipient=j.app.email,
        message_id="<synthetic-exhausted@example.test>",
        status="rejected_temporary",
        approved_message=message,
        attempt_series=0,
        protocol_phase_reached="rcpt",
        rendered_sha256="0" * 64,
    )
    with _transient():
        OutboundMessage.objects.create(**row)
        assert outbound.earlier_exchange(j.app, message, j.action) is False
        ApprovedMessage.objects.filter(pk=message.pk).update(
            disposition="retries_exhausted"
        )
        assert outbound.earlier_exchange(j.app, message, j.action) is True


def test_dy7112_a_receipt_still_owed_after_the_challenge_is_answered_qualifies(
    p2, monkeypatch, settings
):
    from applications.models import ApplicationEvent

    action = _receipt_estate(settings)
    j = _Journey(p2, monkeypatch, action)
    assert j.request["stage"] == "submitted"
    j.accepted()
    answered = j.app.created_at
    j.sql(
        "UPDATE applications_application SET stage = 'contact_verified', contact_verified_at = %s WHERE id = %s",
        answered,
        j.app.pk,
    )
    # The case is now at the later stage, so the request names it and the scope binds it.
    j.request = j.cycle._request(action)
    assert j.request["stage"] == "contact_verified"
    j.accepted()
    # The existing no-prior-receipt checks still apply at the later stage.
    ApplicationEvent.objects.create(
        application=j.app,
        kind="receipt_sent",
        actor_type="system",
        actor_ref="synthetic",
        data={},
    )
    j.refused()


def test_dy7112_the_immediate_hold_blocks_an_exempt_effect(p2, monkeypatch, tmp_path):
    import os

    from applications.models import Application
    from tests.test_outbound import verified_application
    from workflow import onboarding_guard as guard

    app = verified_application()
    directory = tmp_path / "receipts"
    directory.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "DIRECTORY", directory)
    monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    exempt = ("withdrawal_confirmation", "identity_confirmation")
    for effect in exempt:
        assert guard.problem(app, effect, input_ref="synthetic") == ""
    hold = directory / "IMMEDIATE_HOLD"
    hold.write_text("")
    for effect in exempt:
        assert guard.problem(app, effect, input_ref="synthetic") == guard.INVALID
    # The ambiguity check still comes first.
    Application.objects.create(
        email=app.email,
        email_key=app.email_key,
        display_name="Synthetic Twin",
        stage="withdrawn",
    )
    assert (
        guard.problem(app, "withdrawal_confirmation", input_ref="synthetic")
        == guard.AMBIGUOUS
    )
    # A directory that cannot be trusted cannot say there is no hold; one that does not exist holds nothing.
    hold.unlink()
    directory.chmod(0o777)
    assert guard.hold_active()
    monkeypatch.setattr(guard, "DIRECTORY", tmp_path / "absent")
    assert not guard.hold_active()


def test_dy7112_a_withdrawal_held_for_an_ambiguous_identity_opens_a_staff_item(
    p2, monkeypatch
):
    from applications.models import Application
    from correspondence.models import StaffItem
    from provisioning import closure
    from tests.test_agreements import grant
    from tests.test_outbound import staff, verified_application
    from workflow import onboarding_guard as guard

    app = verified_application()
    PendingAction.objects.filter(subject_id=app.public_ref).update(status="done")
    closer = grant(p2, staff(p2, "application-closer"), "close_application")
    row = closure.request_withdrawal_link(
        app.pk, closer, "Applicant asked to withdraw by email"
    )
    Application.objects.create(
        email=app.email,
        email_key=app.email_key,
        display_name="Synthetic Twin",
        stage="withdrawn",
    )
    before = len(mail.outbox)
    run_worker()
    run_worker()
    action = PendingAction.objects.get(
        kind=closure.WITHDRAW_SEND, subject_id=app.public_ref
    )
    assert (action.status, action.last_error) == ("held", guard.AMBIGUOUS)
    item = StaffItem.objects.get(
        application=app, reason_code="agent_operational_blocker"
    )
    assert item.status == "open" and item.pending_action_id == action.pk
    assert StaffItem.objects.filter(application=app).count() == 1
    row.refresh_from_db()
    assert row.state == "pending" and len(mail.outbox) == before


@pytest.mark.parametrize("history", ["member_agreement", "first_generation_mailbox"])
def test_dy7112_a_staff_message_to_a_member_resolves_to_the_held_member_effect(
    p2, monkeypatch, history
):
    from tests.support import on_file
    from workflow import onboarding_guard as guard
    from workflow import onboarding_sources as sources

    j, message = _service_reply(p2, monkeypatch)
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    ask = dict(
        input_ref=message.send_ref,
        claim=j.action,
        service_digest=message.content_sha256,
    )
    # A pre-NDA applicant's reply waits for its receipt.
    assert guard.problem(j._app(), "staff_message", **ask) == guard.HISTORY
    if history == "member_agreement":
        on_file(j.app.email, "--user-agreement", "Synthetic prior membership")
    else:
        j.owner.execute(
            """INSERT INTO firstgen_importedrecord
            (v1_table, v1_id, kind, message_id, target, data, run_ref, application_id)
            VALUES ('mailbox_account', 'fixture', 'synthetic', '', '', '{}', %s, %s)""",
            (j.app.public_ref, j.app.pk),
        )
    held = guard.problem(j._app(), "staff_message", **ask)
    # A named suppression, not a wait for source evidence: the dispatch path returns it, it never raises a wait.
    assert held == guard.MEMBER_SERVICE_HELD and sources.MEMBER_SERVICE_REPLY in held
    assert (
        guard.before_dispatch(j._app(), "staff_message", **ask)
        == guard.MEMBER_SERVICE_HELD
    )
    assert sources.category(sources.MEMBER_SERVICE_REPLY) == "held"


def test_dy7112_the_observer_attests_a_retried_assessment_with_its_own_earlier_attempt(
    a, monkeypatch, settings
):
    from assessments.models import AssessmentInvocation, AssessmentRun
    from tests.test_assessment import queued, valid

    app, run, _ = queued(a, monkeypatch, settings, valid())
    action = PendingAction.objects.get(
        kind="run_assessment", input_ref=str(run.public_id)
    )
    # A dead worker: its attempt was counted, its invocation is still started and its run left reserved.
    PendingAction.objects.filter(pk=action.pk).update(attempts=1)
    AssessmentInvocation.objects.create(
        run=run,
        application=app,
        snapshot_sha256=run.snapshot_sha256,
        attempt=1,
        reserved_requests=1,
        reserved_tokens=1,
    )
    AssessmentRun.objects.filter(pk=run.pk).update(status="reserved")
    j = _Journey(a, monkeypatch, PendingAction.objects.get(pk=action.pk))
    assert j.accepted()["run"] == str(run.public_id)
    j.common_refusals()
    j.identity_refusal()


def test_dy7112_the_observer_attests_a_requeued_receipt_only_until_a_send_is_recorded(
    p2, monkeypatch, settings
):
    from correspondence.models import OutboundMessage

    action = _receipt_estate(settings)
    PendingAction.objects.filter(pk=action.pk).update(attempts=1)
    j = _Journey(p2, monkeypatch, PendingAction.objects.get(pk=action.pk))
    assert j.accepted()["version"] == action.input_ref
    OutboundMessage.objects.create(
        application=j.app,
        pending_action_id=action.pk,
        attempt_number=1,
        template_key="receipt",
        template_version="1",
        recipient=j.app.email,
        message_id="<synthetic@example.test>",
        status="sending",
        attempt_series=0,
        rendered_sha256="0" * 64,
    )
    j.refused()
