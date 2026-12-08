"""The prepared instruction is an operations-owned private input for one native reply."""

import json
import os
from uuid import uuid4

import pytest

from assessments import owner_proposals, services
from tests.test_owner_execution import a, approved_case, c, d, ev, p2, tls  # noqa: F401


def test_only_the_matching_protected_proposal_can_be_loaded(tmp_path, monkeypatch):
    message, other = uuid4(), uuid4()
    monkeypatch.setattr(owner_proposals, "DIRECTORY", tmp_path)
    monkeypatch.setattr(owner_proposals, "CUSTODIAN_UID", os.getuid())
    path = tmp_path / f"{message}.json"
    proposal = {"message": str(message)}
    path.write_text(json.dumps(proposal))
    path.chmod(0o640)
    assert owner_proposals.load(message) == proposal
    with pytest.raises(services.Refused):
        owner_proposals.load(other)
    path.write_text(json.dumps({"message": str(other)}))
    with pytest.raises(services.Refused):
        owner_proposals.load(message)
    path.write_text('{"message":"wrong","message":"%s"}' % message)
    with pytest.raises(services.Refused):
        owner_proposals.load(message)
    path.write_text(json.dumps(proposal))
    path.chmod(0o660)
    with pytest.raises(services.Refused):
        owner_proposals.load(message)
    path.chmod(0o640)
    monkeypatch.setattr(owner_proposals, "CUSTODIAN_UID", os.getuid() + 1)
    with pytest.raises(services.Refused):
        owner_proposals.load(message)
    monkeypatch.setattr(owner_proposals, "CUSTODIAN_UID", os.getuid())
    moved = tmp_path / "substitution.json"
    path.rename(moved)
    path.symlink_to(moved)
    with pytest.raises(services.Refused):
        owner_proposals.load(message)


def test_single_mfa_confirmation_resumes_after_the_reviewer_signs_out(
    approved_case, settings
):
    from django.test import Client
    from django.urls import reverse
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from assessments import owner_execution
    from tests.test_outbound import run_worker
    from tests.test_staff_two_factor import PASSWORD, current_token, enrol
    from workflow.models import PendingAction

    message, reviewer, proposal = approved_case
    settings.CATALYST_STAFF_TWO_FACTOR = True
    endpoint = reverse(
        "correspondence_staff:approved_admission", args=[message.public_id]
    )
    browser = Client(enforce_csrf_checks=True)
    assert browser.login(username=reviewer.username, password=PASSWORD)
    assert browser.get(endpoint).status_code == 302
    enrol(reviewer.username)
    login = "/staff/login/"
    browser.get(login)
    device = TOTPDevice.objects.get(user=reviewer)
    credentials = {
        "username": reviewer.username,
        "password": PASSWORD,
        "otp_device": device.persistent_id,
        "otp_token": current_token(reviewer.username),
        "csrfmiddlewaretoken": browser.cookies["csrftoken"].value,
    }
    assert browser.post(login, credentials).status_code == 302
    page = browser.get(endpoint)
    assert page.status_code == 200
    token = page.context["token"]
    assert token and b"Record approved decision and request NDA" in page.content
    assert proposal["source_sha256"].encode() in page.content
    form = {"token": token, "csrfmiddlewaretoken": browser.cookies["csrftoken"].value}
    assert browser.post(endpoint, {"token": token}).status_code == 403
    assert browser.post(endpoint, {**form, "outcome": "decline"}).status_code == 400
    assert not PendingAction.objects.filter(kind=owner_execution.KIND).exists()
    assert browser.post(endpoint, form).status_code == 302
    assert browser.post(endpoint, form).status_code == 409
    browser.logout()
    run_worker()
    app = message.application
    assert (
        app.events.get(kind=owner_execution.CAPTURE).actor_ref == f"user:{reviewer.pk}"
    )
    assert (
        app.events.get(kind=owner_execution.CONSUME).actor_ref == owner_execution.ACTOR
    )
    assert (
        PendingAction.objects.filter(
            idempotency_key=f"issue_nda:{app.public_ref}"
        ).count()
        == 1
    )
