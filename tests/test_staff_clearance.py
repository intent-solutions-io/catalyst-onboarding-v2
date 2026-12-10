"""dy7.11.8 slice 1: a staff mailbox approval records its intent and clears through the worker.

A staff approval calls the onboarding guard with no claim, so no receipt can match it. With `staff_intent` a
missing receipt is tolerated at the request (every local refusal still refuses), the approval, its staff event and
the queued `provision_create` row commit together, and the worker re-guards at dispatch under its own claim and
waits for the receipt the cycle publishes for that exact scope. Synthetic only; the fake mail host and `.test`
addresses.
"""

import pytest

from applications.models import Application
from provisioning import core, services
from provisioning.models import ProvisioningAttempt, ProvisioningRequest
from tests.mxroute_fake import FakeMailHost
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    c,
    complete,
    d,
    ev,
    g,
    h,
    k,
    p2,
    pv,
    release,
    request_of,
    run_worker,
    tls,
)
from workflow.models import PendingAction

# --- dy7.11.8 slice 1: a staff approval clears through the worker under a scoped receipt ---------------------------


def _released_for_approval(pv, monkeypatch, *, receipts_required):
    """A released request awaiting the approver. With `receipts_required` the guard no longer treats the synthetic
    `.test` address as isolated, so (as in a real deployment) no receipt exists until the cycle publishes one.
    Earlier stages ran with the bypass; only the approval and the worker run without it."""
    from workflow import onboarding_guard as guard

    app = complete(pv, monkeypatch)
    assert release()["released"] == 1
    if receipts_required:
        monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    return app, request_of(app)


def _creates():
    return [c for c in FakeMailHost.calls if c[0] == "create"]


def test_dy7118_a_staff_approval_without_a_receipt_queues_and_the_worker_waits(
    pv, monkeypatch
):
    from workflow import onboarding_guard as guard

    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    # The guard alone would refuse the staff approval: no receipt can match a call with no claim.
    assert (
        guard.problem(app, core.CREATE, input_ref=str(request.public_id))
        == guard.HISTORY
    )
    before = list(FakeMailHost.calls)
    services.approve(request.pk, pv.approver, request.approval_digest)
    request.refresh_from_db()
    assert request.status == "approved"
    assert FakeMailHost.calls == before  # nothing was sent from the request
    action = PendingAction.objects.get(
        kind=core.CREATE, input_ref=str(request.public_id)
    )
    assert action.status == "queued"
    # The worker re-guards under its claim and waits: queued, attempt refunded, never done, never failed.
    run_worker()
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.attempts) == (
        "queued",
        guard.HISTORY,
        0,
    )
    assert _creates() == []
    assert not ProvisioningAttempt.objects.filter(step="create").exists()
    request.refresh_from_db()
    assert request.status == "approved"
    assert (
        PendingAction.objects.filter(
            kind=core.CREATE, input_ref=str(request.public_id)
        ).count()
        == 1
    )


def test_dy7118_a_double_submitted_staff_approval_is_one_row_and_one_effect(
    pv, monkeypatch
):
    app, request = _released_for_approval(pv, monkeypatch, receipts_required=False)
    services.approve(request.pk, pv.approver, request.approval_digest)
    with pytest.raises(services.Refused, match="not_awaiting_approval"):
        services.approve(request.pk, pv.approver, request.approval_digest)
    assert (
        PendingAction.objects.filter(
            kind=core.CREATE, input_ref=str(request.public_id)
        ).count()
        == 1
    )
    assert ProvisioningRequest.objects.get(pk=request.pk).status == "approved"
    run_worker()
    run_worker()
    assert len(_creates()) == 1
    assert ProvisioningAttempt.objects.filter(step="create").count() == 1


def _refuses_synchronously(pv, app, request, code):
    with pytest.raises(services.Refused) as caught:
        services.approve(request.pk, pv.approver, request.approval_digest)
    assert str(caught.value) == code
    request.refresh_from_db()
    assert request.status == "awaiting_approval" and request.approved_by == ""
    assert not PendingAction.objects.filter(kind=core.CREATE).exists()
    assert not app.events.filter(kind="provisioning_approved").exists()


def test_dy7118_the_operators_hold_and_an_ambiguous_identity_still_refuse_synchronously(
    pv, monkeypatch, tmp_path
):
    import os

    from workflow import onboarding_guard as guard

    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    # The operator's protected hold fences even a tolerated missing receipt.
    directory = tmp_path / "receipts"
    directory.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "DIRECTORY", directory)
    monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    (directory / "IMMEDIATE_HOLD").write_text("")
    _refuses_synchronously(pv, app, request, guard.INVALID)
    (directory / "IMMEDIATE_HOLD").unlink()
    # Another case holding the same identity.
    Application.objects.create(
        email=app.email,
        email_key=app.email_key,
        display_name="Synthetic Twin",
        stage="withdrawn",
    )
    _refuses_synchronously(pv, app, request, guard.AMBIGUOUS)


def test_dy7118_a_verified_existing_member_still_refuses_synchronously(pv, monkeypatch):
    from tests.support import on_file

    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    on_file(
        app.email,
        "--nda",
        "Verified first generation",
        "--user-agreement",
        "Verified first generation",
    )
    _refuses_synchronously(pv, app, request, "onboarding_existing_member")


def test_dy7118_the_approver_is_recorded_on_the_request_the_event_and_the_queued_row(
    pv, monkeypatch
):
    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    services.approve(request.pk, pv.approver, request.approval_digest)
    request.refresh_from_db()
    who = f"user:{pv.approver.pk}"
    assert request.approved_by == who and request.approved_at is not None
    event = app.events.get(kind="provisioning_approved")
    assert (event.actor_type, event.actor_ref) == ("staff", who)
    assert event.data["request"] == str(request.public_id)


def test_dy7118_the_approval_the_event_and_the_queued_row_commit_in_one_transaction(
    pv, monkeypatch
):
    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)

    def broken(*args, **kwargs):
        raise RuntimeError("synthetic: the ledger row could not be written")

    monkeypatch.setattr(core, "enqueue", broken)
    with pytest.raises(RuntimeError):
        services.approve(request.pk, pv.approver, request.approval_digest)
    request.refresh_from_db()
    assert request.status == "awaiting_approval" and request.approved_by == ""
    assert not app.events.filter(kind="provisioning_approved").exists()
    assert not PendingAction.objects.filter(kind=core.CREATE).exists()


def test_dy7118_the_discovery_scope_of_a_staff_approved_create_is_the_workers_guard_scope(
    pv, monkeypatch
):
    from workflow import onboarding_guard as guard
    from workflow import onboarding_receipts as receipts
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    services.approve(request.pk, pv.approver, request.approval_digest)
    action = PendingAction.objects.get(
        kind=core.CREATE, input_ref=str(request.public_id)
    )
    discovered = cycle._request(action)
    assert discovered["effect"] == core.CREATE and discovered["action"] == action.pk
    seen = []
    real = guard.independent_disposition

    def watch(scope, **kwargs):
        seen.append(scope)  # observe only: the real lookup still runs
        return real(scope, **kwargs)

    monkeypatch.setattr(guard, "independent_disposition", watch)
    run_worker()
    # The worker's guard asked about exactly the scope the cycle requests a receipt for.
    assert seen and receipts.digest(seen[0]) == discovered["scope"]
    assert seen[0]["action"] == action.pk
    # The staff request's own claim-less scope can never match it, which is why the worker decides.
    staff_scope = guard.obligation_scope(
        app,
        core.CREATE,
        input_ref=str(request.public_id),
        aliases={app.email_key},
        action_id=None,
    )
    assert receipts.digest(staff_scope) != discovered["scope"]
    assert _creates() == []


def test_dy7118_the_staff_screen_says_the_approval_was_accepted_and_awaits_history_clearance(
    pv, monkeypatch
):
    from django.test import Client
    from django.urls import reverse

    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    client = Client()
    client.force_login(type(pv.approver).objects.get(pk=pv.approver.pk))
    act = reverse("provisioning_staff:act", args=[app.public_ref])
    form = {
        "action": "approve",
        "request": str(request.public_id),
        "digest": request.approval_digest,
    }
    page = client.post(act, form, follow=True).content.decode()
    assert "approve: accepted" in page and "approve: refused" not in page
    run_worker()
    page = client.get(
        reverse("provisioning_staff:provisioning", args=[app.public_ref])
    ).content.decode()
    assert "independent history check clears" in page
    assert _creates() == []


def _staff_client(pv, app):
    from django.test import Client
    from django.urls import reverse

    client = Client()
    client.force_login(type(pv.approver).objects.get(pk=pv.approver.pk))
    return (
        client,
        reverse("provisioning_staff:act", args=[app.public_ref]),
        reverse("provisioning_staff:provisioning", args=[app.public_ref]),
    )


def test_dy7118_a_row_held_at_the_wait_limit_is_shown_as_held_for_an_authorized_release(
    pv, monkeypatch, settings
):
    from datetime import timedelta

    from django.db.models.functions import Now

    from workflow import ledger
    from workflow import onboarding_guard as guard

    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    client, act, screen = _staff_client(pv, app)
    form = {
        "action": "approve",
        "request": str(request.public_id),
        "digest": request.approval_digest,
    }
    assert client.post(act, form).status_code == 302
    action = PendingAction.objects.get(
        kind=core.CREATE, input_ref=str(request.public_id)
    )
    run_worker()  # the first wait stamps the start of the limit clock
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("queued", guard.HISTORY)
    page = client.get(screen).content.decode()
    assert "independent history check clears" in page  # still waiting, not held
    assert "did not clear within the wait limit" not in page
    # Age the wait past the limit (the stamp is the one column the test role may move) and make it due.
    limit = timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now() - limit - timedelta(seconds=1), due_at=Now()
    )
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert _creates() == []
    page = client.get(screen).content.decode()
    assert "did not clear within the wait limit" in page
    assert "held until an authorized release by the owner" in page
    assert "The system creates the mailbox" not in page
    assert "independent history check clears" not in page
    # The screen's owner is the person who releases it, never the system.
    assert "(owner: owner)" in page and "(owner: system)" not in page
    request.refresh_from_db()
    assert request.status == "approved"


def test_dy7118_a_create_held_for_any_other_reason_is_shown_as_held_for_the_owner_never_the_system(
    pv, monkeypatch
):
    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    client, act, screen = _staff_client(pv, app)
    form = {
        "action": "approve",
        "request": str(request.public_id),
        "digest": request.approval_digest,
    }
    assert client.post(act, form).status_code == 302
    action = PendingAction.objects.get(
        kind=core.CREATE, input_ref=str(request.public_id)
    )
    # The worker's own guard held the create after approval for a later finding (not the wait limit).
    PendingAction.objects.filter(pk=action.pk).update(
        status="held", last_error="onboarding_existing_member"
    )
    page = client.get(screen).content.decode()
    assert "held at creation by the onboarding check" in page
    assert "did not clear within the wait limit" not in page
    assert "The system creates the mailbox" not in page
    assert "(owner: owner)" in page and "(owner: system)" not in page
    assert _creates() == []


def test_dy7118_another_requests_row_never_changes_this_requests_screen(
    pv, monkeypatch
):
    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    client, act, screen = _staff_client(pv, app)
    form = {
        "action": "approve",
        "request": str(request.public_id),
        "digest": request.approval_digest,
    }
    assert client.post(act, form).status_code == 302
    own = PendingAction.objects.get(kind=core.CREATE, input_ref=str(request.public_id))
    # A held create for a different request on the same case must not be read as this request's state.
    PendingAction.objects.create(
        kind=core.CREATE,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="00000000-0000-0000-0000-000000000000",
        idempotency_key=f"{core.CREATE}:other:0",
        status="held",
        last_error="onboarding_existing_member",
    )
    PendingAction.objects.filter(pk=own.pk).update(last_error=guard_history())
    page = client.get(screen).content.decode()
    assert "independent history check clears" in page
    assert "held at creation by the onboarding check" not in page


def guard_history():
    from workflow import onboarding_guard

    return onboarding_guard.HISTORY


def test_dy7118_a_checklist_approval_without_a_receipt_refuses_and_says_why(
    pv, monkeypatch, settings
):
    from workflow import onboarding_guard as guard

    settings.CATALYST_PROVISIONING_METHOD = "checklist"
    app, request = _released_for_approval(pv, monkeypatch, receipts_required=True)
    assert request.method == "checklist"
    _refuses_synchronously(pv, app, request, guard.HISTORY)
    client, act, _screen = _staff_client(pv, app)
    response = client.post(
        act,
        {
            "action": "approve",
            "request": str(request.public_id),
            "digest": request.approval_digest,
        },
    )
    assert response.status_code == 409
    page = response.content.decode()
    assert "approve: refused (onboarding_history_unverified)" in page
    assert (
        "checklist approval needs the independent history check to clear first" in page
    )
    request.refresh_from_db()
    assert request.status == "awaiting_approval"
