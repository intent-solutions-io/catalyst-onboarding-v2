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
    otp, settings, monkeypatch, manual_company_signature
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
    settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v5"
    settings.CATALYST_SELECTION_POLICY_PACKS = {"SP-PRACTICE-1": "assessment_v5"}
    settings.CATALYST_ASSESSMENT_LIVE_BASE_URL = "https://model.example.org/v1"
    settings.CATALYST_PROVIDER_ALLOWED_HOSTS = ["model.example.org"]
    settings.CATALYST_ASSESSMENT_API_KEY = "synthetic-never-sent"
    settings.CATALYST_MINIMAX_REQUESTS_PER_MINUTE = 10
    record_approval(otp.committed)
    result, _, _ = reported()
    text = result.criteria[0].citations[0].quote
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
