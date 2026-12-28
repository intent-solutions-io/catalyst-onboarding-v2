"""P5 task 5B.3b: the applicant-centred provisioning staff screen (023 sections 7 and 9). TEST-P5-19, 20.
Synthetic only: the fake mail host and the locmem sink."""

import uuid

import pytest
from django.test import Client
from django.urls import reverse

from applications.models import Application
from provisioning import closure, holders, staff_views
from provisioning.models import (
    AccessRevocation,
    ProvisioningEvidence,
    ProvisioningRequest,
)
from tests.mxroute_fake import FakeMailHost
from tests.test_closure import active_member, cl  # noqa: F401  (fixture chain)
from tests.test_existing_holder import (
    DOMAIN,
    HOLDER,
    REASON,
    attached,
    closed_member,
    mailbox,
    only_reads,
    record,
    release_one,
    stage,
    states,
    verified,
)
from tests.test_outbound import staff
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    admitted,
    approved,
    c,
    complete,
    d,
    ev,
    g,
    grant,
    h,
    issued,
    k,
    nda,
    p2,
    pv,
    release,
    request_of,
    run_worker,
    sign_and_settle,
    tls,
)


def page(app):
    return reverse("provisioning_staff:provisioning", args=[app.public_ref])


def act(app):
    return reverse("provisioning_staff:act", args=[app.public_ref])


def client_for(user, strict=False):
    client = Client(enforce_csrf_checks=strict)
    client.force_login(user)
    return client


@pytest.fixture
def released(cl, monkeypatch):
    app = complete(cl, monkeypatch)
    assert release()["released"] == 1
    return app, request_of(app)


# --- who may open it ---------------------------------------------------------------------------------------------


def test_p5_19_only_holders_of_a_provisioning_permission_open_the_screen_and_a_superuser_is_refused(
    cl, released
):
    app, _ = released
    assert Client().get(page(app)).status_code == 302  # to the staff login
    for user in (
        staff(cl, "no-provisioning-permission"),
        staff(cl, "root-provisioning", superuser=True),
    ):
        assert client_for(user).get(page(app)).status_code == 403
    viewer = grant(cl, staff(cl, "provisioning-viewer"), "view_provisioningrequest")
    for user in (viewer, cl.op1, cl.approver, cl.closer):
        response = client_for(user).get(page(app))
        cache = response["Cache-Control"]
        assert (
            response.status_code == 200 and "no-cache" in cache and "no-store" in cache
        )


def test_the_dossier_link_and_the_provisioning_screen_use_the_same_permissions(
    cl, released
):
    from applications.admin import PROVISIONING_SCREEN_PERMISSIONS

    assert set(PROVISIONING_SCREEN_PERMISSIONS) == set(
        staff_views.SCREEN
    )  # the link never drifts from the gate
    app, _ = released
    dossier = reverse("admin:applications_application_change", args=[app.pk])
    reader = grant(
        cl,
        grant(cl, staff(cl, "dossier-reader"), "view_application"),
        "view_provisioningrequest",
    )
    assert page(app) in client_for(reader).get(dossier).content.decode()
    plain = grant(cl, staff(cl, "dossier-only"), "view_application")
    assert page(app) not in client_for(plain).get(dossier).content.decode()


def test_application_directory_shows_and_searches_reserved_company_email_only_for_authorized_staff(
    cl, released
):
    app, request = released
    address = request.reservation.address
    changelist = reverse("admin:applications_application_changelist")
    dossier = reverse("admin:applications_application_change", args=[app.pk])
    viewer = grant(
        cl,
        grant(cl, staff(cl, "directory-viewer"), "view_application"),
        "view_provisioningrequest",
    )
    plain = grant(cl, staff(cl, "directory-dossier-only"), "view_application")

    for url in (changelist, dossier):
        assert address in client_for(viewer).get(url).content.decode()
        assert address not in client_for(plain).get(url).content.decode()
    assert (
        app.display_name
        in client_for(viewer).get(changelist, {"q": address}).content.decode()
    )
    assert (
        app.display_name
        not in client_for(plain).get(changelist, {"q": address}).content.decode()
    )


def test_application_directory_omits_released_reservations(cl, released):
    app, request = released
    from django.utils import timezone

    request.reservation.released_at = timezone.now()
    request.reservation.released_by = "test"
    request.reservation.save(update_fields=["released_at", "released_by"])
    viewer = grant(
        cl,
        grant(cl, staff(cl, "directory-released"), "view_application"),
        "view_provisioningrequest",
    )
    dossier = reverse("admin:applications_application_change", args=[app.pk])
    body = client_for(viewer).get(dossier).content.decode()
    assert request.reservation.address not in body
    assert "Not reserved" in body


# --- TEST-P5-19: each phase shown separately, with the next action and its owner -----------------------------------


def test_p5_19_the_screen_shows_each_phase_the_next_action_and_its_owner(cl, released):
    app, _ = released
    body = client_for(cl.approver).get(page(app)).content.decode()
    assert (
        "Approval" in body
        and "awaiting the approver" in body
        and "(owner: approver)" in body
    )
    assert "ada.example@team.example.test" in body and "Approve exactly this" in body
    assert " checked" not in body  # nothing consequential is preselected
    operator_view = client_for(cl.op1).get(page(app)).content.decode()
    assert (
        "Approve exactly this" not in operator_view
    )  # each control only for its permission holder
    assert '<th scope="row">Approval</th><td>not approved</td>' in body
    for heading in (
        "Creation",
        "Verification",
        "Credential setup",
        "Activation",
        "Revocation",
    ):
        assert f"<h3>{heading}</h3>" in body  # one section per phase
    assert (
        "<p>Not verified." in body and "<p>No create yet.</p>" in body
    )  # each phase states its own fact


def test_p5_19_approving_through_the_screen_needs_csrf_and_the_digest_shown(
    cl, released
):
    app, request = released
    form = {
        "action": "approve",
        "request": str(request.public_id),
        "digest": request.approval_digest,
    }
    assert (
        client_for(cl.approver, strict=True).post(act(app), form).status_code == 403
    )  # no CSRF token
    stale = client_for(cl.approver).post(act(app), {**form, "digest": "0" * 64})
    assert stale.status_code == 409 and "changed_since_shown" in stale.content.decode()
    assert ProvisioningRequest.objects.get(pk=request.pk).status == "awaiting_approval"
    refused = client_for(cl.op1).post(act(app), form)  # an operator is not the approver
    assert refused.status_code == 409 and "not_permitted" in refused.content.decode()
    done = client_for(cl.approver).post(act(app), form)
    assert (
        done.status_code == 302
        and ProvisioningRequest.objects.get(pk=request.pk).status != "awaiting_approval"
    )


def test_p5_19_a_refusal_keeps_what_was_typed_and_an_unknown_action_is_not_found(
    cl, released
):
    app, request = released
    note = "Applicant <b>asked</b> to stop"
    response = client_for(cl.closer).post(
        act(app), {"action": "close", "outcome": "withdrawn", "note": "short"}
    )
    assert response.status_code == 409 and "reason_needed" in response.content.decode()
    response = client_for(cl.closer).post(
        act(app), {"action": "close", "outcome": "abandoned", "note": note}
    )
    text = response.content.decode()
    assert response.status_code == 409 and "unknown_outcome" in text
    assert (
        "Applicant &lt;b&gt;asked&lt;/b&gt; to stop" in text
        and "<b>asked</b>" not in text
    )  # kept, escaped
    assert (
        client_for(cl.closer)
        .post(act(app), {"action": "delete_everything"})
        .status_code
        == 404
    )
    assert Application.objects.get(pk=app.pk).stage == "provisioning"


def test_p5_19_closing_through_the_screen_shows_revocation_and_the_owner_accepts_an_exception(
    cl, monkeypatch
):
    app, request = active_member(cl, monkeypatch)
    closer = client_for(cl.closer)
    assert (
        closer.post(
            act(app),
            {
                "action": "close",
                "outcome": "closed",
                "note": "Programme ended for this applicant",
            },
        ).status_code
        == 302
    )
    run_worker()
    body = client_for(cl.approver).get(page(app)).content.decode()
    assert "Not complete." in body and "no documented mechanism: owner decision" in body
    assert "Close the application" not in body  # final: never closed twice
    sessions = AccessRevocation.objects.get(request=request, kind="sessions")
    rotation = AccessRevocation.objects.get(request=request, kind="password_rotation")
    owner = client_for(cl.approver)
    waive_rotation = owner.post(
        act(app),
        {
            "action": "accept_exception",
            "revocation": str(rotation.public_id),
            "note": "Trying to waive the rotation",
        },
    )
    assert (
        waive_rotation.status_code == 409
        and "not_exceptionable" in waive_rotation.content.decode()
    )
    assert (
        owner.post(
            act(app),
            {
                "action": "accept_exception",
                "revocation": str(sessions.public_id),
                "note": "No documented session revocation exists",
            },
        ).status_code
        == 302
    )
    assert AccessRevocation.objects.get(pk=sessions.pk).state == "exception"


# --- TEST-P5-20: managing access is not reading mail or documents --------------------------------------------------


def test_p5_20_provisioning_permissions_grant_no_mail_or_document_access(
    cl, monkeypatch
):
    from agreements.models import StoredDocument

    app, request = active_member(cl, monkeypatch)
    body = client_for(cl.op1).get(page(app)).content.decode()
    assert "shows no applicant mail and no signed documents" in body
    assert (
        "/staff/p4/documents/" not in body and "/agreements/" not in body
    )  # no document link
    assert (
        f"/staff/p2/applications/{app.public_ref}" not in body
    )  # no link into the applicant's mail
    for user in (cl.op1, cl.approver, cl.closer):
        assert not user.has_perm("agreements.retrieve_agreement_document")
        assert not any(
            user.has_perm(f"correspondence.{p}")
            for p in ("view_inboundmessage", "view_outboundmessage")
        )
        assert (
            client_for(user)
            .get(reverse("correspondence_staff:application", args=[app.public_ref]))
            .status_code
            == 403
        )
        document = StoredDocument.objects.filter(instance__application=app).first()
        assert (
            document is not None
        )  # the agreements were stored: the refusal below is real
        assert (
            client_for(user)
            .post(
                reverse("agreements_staff:retrieve", args=[document.public_id]),
                {"note": "Curious about the agreement"},
            )
            .status_code
            == 404
        )
    assert (
        FakeMailHost.passwords_seen
    )  # the applicant set one; it never reaches this screen
    assert not any(p in body for p in FakeMailHost.passwords_seen)
    setup = request.setups.get()
    assert (
        setup.token_sha256 not in body and setup.recipient not in body
    )  # no token hash, no external contact
    assert (
        "Staff queue" not in body and "/staff/p2/" not in body
    )  # no navigation into mail screens


# --- review regressions: the offers mirror the services ---------------------------------------------------------


class _Attempts:
    def __init__(self, conflict):
        self.conflict = conflict

    def filter(self, **kwargs):
        return self

    def exists(self):
        return self.conflict


def _stub(status, method="api", stop=False, released=False, conflict=False):
    from types import SimpleNamespace

    return SimpleNamespace(
        status=status,
        method=method,
        stop_requested_at="now" if stop else None,
        reservation=SimpleNamespace(
            released_at="then" if released else None, basis="naming_rule"
        ),
        attempts=_Attempts(conflict),
    )


@pytest.mark.parametrize(
    ("status", "method", "closed", "expected"),
    [
        ("awaiting_approval", "api", False, {"supersede"}),
        ("approved", "api", False, {"supersede"}),
        ("approved", "checklist", False, {"record_checklist", "supersede"}),
        ("created", "checklist", False, {"attest", "supersede"}),
        ("create_pending", "api", False, set()),
        ("create_uncertain", "api", False, set()),
        ("stopping", "api", False, set()),
        ("found_by_evidence", "api", False, {"confirm_found", "supersede"}),
        ("verified", "api", False, {"reissue", "supersede"}),
        (
            "verified",
            "checklist",
            False,
            {"supersede"},
        ),  # the credential is a separate contingency (P5-D-6)
        ("setup_pending", "api", False, {"reissue", "supersede"}),
        ("setup_complete", "api", False, {"retry_activation", "supersede"}),
        ("failed_needs_staff", "api", False, {"release_address", "supersede"}),
        ("conflict", "api", False, {"release_address", "supersede"}),
        ("active", "api", False, set()),
        ("superseded", "api", False, {"release_address"}),
        ("stopped", "api", True, {"release_address"}),
        ("recovered_after_stop", "api", True, {"release_address"}),
    ],
)
def test_review_the_offer_table_per_status_and_method_matches_the_service_guards_as_written(
    status, method, closed, expected
):
    assert staff_views._offered(_stub(status, method), set(), closed) == expected


def test_review_confirm_found_is_offered_exactly_when_the_service_accepts_it():
    from provisioning import core

    assert "confirm_found" in staff_views._offered(
        _stub("superseded"), {core.ITEM_LATE_MAILBOX}, False
    )
    assert "confirm_found" in staff_views._offered(
        _stub("stopped", stop=True, conflict=True), set(), True
    )
    assert "confirm_found" not in staff_views._offered(
        _stub("stopped", stop=True), set(), True
    )
    assert "confirm_found" not in staff_views._offered(_stub("conflict"), set(), False)
    assert "release_address" not in staff_views._offered(
        _stub("superseded", released=True), set(), False
    )


@pytest.mark.parametrize(
    ("status", "method", "owner"),
    [
        ("approved", "checklist", "operator"),
        ("created", "checklist", "operator"),
        ("approved", "api", "system"),
        ("created", "api", "system"),
        ("verified", "checklist", "operator"),
        ("failed_needs_staff", "api", "operator"),
        ("setup_pending", "api", "applicant"),
        ("awaiting_approval", "api", "approver"),
    ],
)
def test_review_the_next_action_names_the_right_owner_for_each_status_and_method(
    db, status, method, owner
):
    from types import SimpleNamespace

    # This table depends on the current stage and request fields, not a replay of intake, assessment,
    # two signing journeys and release. Keep the real pause lookup; the generated reference has no pause.
    # The permission, rendered-screen and consequential-action tests above retain the complete journey.
    app = Application(stage="provisioning")
    live = SimpleNamespace(status=status, method=method, public_id=uuid.uuid4())
    assert staff_views._next_action(app, [live], [])[1] == owner


def test_review_after_a_close_the_address_is_released_from_the_screen(cl, monkeypatch):
    app, request = approved(cl, monkeypatch)  # approved; the create has not run
    assert (
        client_for(cl.closer)
        .post(
            act(app),
            {
                "action": "close",
                "outcome": "withdrawn",
                "note": "Applicant asked by phone to withdraw",
            },
        )
        .status_code
        == 302
    )
    run_worker()
    request = ProvisioningRequest.objects.select_related("reservation").get(
        pk=request.pk
    )
    assert (
        request.status == "stopped" and request.reservation.released_at is None
    )  # the address is still held
    body = client_for(cl.op1).get(page(app)).content.decode()
    assert "Release the address" in body and "Supersede this request" not in body
    assert (
        "(owner: staff)" in body
    )  # an unreleased address is still something to settle
    assert (
        client_for(cl.op1)
        .post(
            act(app),
            {
                "action": "release_address",
                "request": str(request.public_id),
                "note": "Applicant withdrew; address no longer needed",
            },
        )
        .status_code
        == 302
    )
    assert (
        ProvisioningRequest.objects.get(pk=request.pk).reservation.released_at
        is not None
    )


def test_review_a_late_mailbox_on_a_superseded_request_is_decided_from_the_screen(
    cl, monkeypatch
):
    from provisioning import services

    app, request = approved(cl, monkeypatch)
    FakeMailHost.faults.append("create_unknown")
    run_worker()
    services.confirm_found_mailbox(
        request_of(app).pk, cl.op1, "conflict", "Not provably the one we requested"
    )
    services.supersede(request.pk, cl.op1, "A new address will be chosen")
    run_worker()  # the watch finds the mailbox
    body = client_for(cl.op1).get(page(app)).content.decode()
    assert (
        "a mailbox appeared late: confirm whether it is ours" in body
        and "Record the decision" in body
    )
    assert (
        client_for(cl.op1)
        .post(
            act(app),
            {
                "action": "confirm_found",
                "request": str(request.public_id),
                "decision": "conflict",
                "note": "Still not provably ours",
            },
        )
        .status_code
        == 302
    )


def test_review_a_checklist_request_shows_its_operator_steps(cl, monkeypatch, settings):
    settings.CATALYST_PROVISIONING_METHOD = "checklist"
    app, request = approved(cl, monkeypatch)
    body = client_for(cl.op1).get(page(app)).content.decode()
    assert (
        "Create it in the panel and record it (owner: operator)" in body
        and "I created it in the panel" in body
    )
    assert (
        "create the mailbox in the panel, then a different operator attests it" in body
    )  # the item, in words


def test_review_another_applications_records_are_never_acted_on(
    cl, monkeypatch, released
):
    app, request = released
    from tests.test_outbound import verified_application

    other = verified_application(email="bea.second@example.test")  # a second applicant
    for form in (
        {
            "action": "approve",
            "request": str(request.public_id),
            "digest": request.approval_digest,
        },
        {
            "action": "supersede",
            "request": str(request.public_id),
            "note": "Foreign request attempt",
        },
        {
            "action": "accept_exception",
            "revocation": str(request.public_id),
            "note": "Foreign attempt here",
        },
        {"action": "approve", "request": "not-a-uuid", "digest": "x"},
    ):
        response = client_for(cl.approver).post(act(other), form)
        assert (
            response.status_code == 409
            and "invalid_request" in response.content.decode()
        ), form
    assert ProvisioningRequest.objects.get(pk=request.pk).status == "awaiting_approval"


def test_review_every_refusal_is_logged_without_typed_values_and_the_gate_covers_posts(
    cl, released, caplog
):
    import logging

    app, request = released
    with caplog.at_level(logging.WARNING, logger="provisioning.staff_views"):
        client_for(cl.op1).post(
            act(app),
            {
                "action": "approve",
                "request": str(request.public_id),
                "digest": request.approval_digest,
                "note": "secret-ish typed text",
            },
        )
    [record] = [r for r in caplog.records if r.name == "provisioning.staff_views"]
    assert (
        f"user={cl.op1.pk}" in record.getMessage()
        and "code=not_permitted" in record.getMessage()
    )
    assert "secret-ish" not in caplog.text
    for user in (
        staff(cl, "poster-without-permission"),
        staff(cl, "root-poster", superuser=True),
    ):
        assert (
            client_for(user)
            .post(
                act(app),
                {
                    "action": "approve",
                    "request": str(request.public_id),
                    "digest": request.approval_digest,
                },
            )
            .status_code
            == 403
        )
    assert client_for(cl.approver).get(act(app)).status_code == 405
    assert ProvisioningRequest.objects.get(pk=request.pk).status == "awaiting_approval"


def test_review_a_refused_exception_keeps_its_note(cl, monkeypatch):
    app, request = active_member(cl, monkeypatch)
    client_for(cl.closer).post(
        act(app),
        {"action": "close", "outcome": "closed", "note": "Programme ended here"},
    )
    run_worker()
    sessions = AccessRevocation.objects.get(request=request, kind="sessions")
    refused = client_for(cl.approver).post(
        act(app),
        {
            "action": "accept_exception",
            "revocation": str(sessions.public_id),
            "note": "short",
        },
    )
    assert refused.status_code == 409 and "reason_needed" in refused.content.decode()
    assert 'value="short"' in refused.content.decode()


# --- bbl.25.30: a mailbox the person already held ---------------------------------------------------------------------

LEAVE = "leave the mailbox as it is"


def decide(app, request, decision):
    return {
        "action": "confirm_found",
        "request": str(request.public_id),
        "decision": decision,
        "note": REASON,
    }


@pytest.mark.parametrize("decision", ["ours", "conflict"])
def test_bbl25_30_the_screen_offers_the_decision_for_a_closed_members_existing_mailbox(
    pv, monkeypatch, decision
):
    FakeMailHost.forwarders[(DOMAIN, HOLDER)] = ("grace@example.test",)
    app, request = closed_member(pv, monkeypatch)
    client = client_for(pv.op1)
    body = client.get(page(app)).content.decode()
    assert "Record the decision" in body and LEAVE in body
    assert "Not ours: leave it untouched" not in body and " checked" not in body
    assert client.post(act(app), decide(app, request, decision)).status_code == 302
    run_worker()
    after = states(request)
    calls = {c[0] for c in FakeMailHost.calls}
    if decision == "ours":
        assert after["password_rotation"] == "applied_unverified"
        assert after["owned_forwarders"] == "verified"
        assert {"set_password", "delete_forwarder"} <= calls
    else:
        assert {after[k] for k in (*closure.MAILBOX_KINDS, *closure.DOMAIN_KINDS)} == {
            "not_applicable"
        }
        assert not calls & {"set_password", "delete_forwarder", "create"}
        assert (DOMAIN, HOLDER) in FakeMailHost.mailboxes
    assert (
        ProvisioningEvidence.objects.get(request=request, kind="staff_confirmed").facts[
            "decision"
        ]
        == decision
    )
    assert "Record the decision" not in client.get(page(app)).content.decode()


def test_bbl25_30_an_active_existing_mailbox_is_not_offered_for_decision(
    pv, monkeypatch
):
    app, request = attached(pv, monkeypatch)
    client = client_for(pv.op1)
    assert "Record the decision" not in client.get(page(app)).content.decode()
    for decision in ("ours", "conflict"):
        response = client.post(act(app), decide(app, request, decision))
        assert response.status_code == 409
        assert "not_found_by_evidence" in response.content.decode()
    request.refresh_from_db()
    assert request.status == "active" and stage(app) == "active"
    assert not request.evidence.filter(kind="staff_confirmed").exists()
    assert not AccessRevocation.objects.filter(request=request).exists()
    only_reads()
    # The same screen offers it once the closure has requested the stop.
    closer = grant(pv, staff(pv, "application-closer"), "close_application")
    closure.close_application(app.pk, closer, "closed", REASON)
    assert "Record the decision" in client.get(page(app)).content.decode()


def test_bbl25_30_the_screen_shows_the_existing_mailbox_item_and_the_latest_next_step(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    client = client_for(pv.approver)
    assert record(pv, app) == "existing_mailbox_absent"
    body = client.get(page(app)).content.decode()
    assert staff_views.ITEM_TEXT[holders.ITEM] in body
    assert holders.HOLD_TEXT["existing_mailbox_absent"] in body
    mailbox(suspended=True)
    assert record(pv, app) == "existing_mailbox_suspended"
    body = client.get(page(app)).content.decode()
    assert holders.HOLD_TEXT["existing_mailbox_suspended"] in body
    assert holders.HOLD_TEXT["existing_mailbox_absent"] not in body


def test_bbl25_30_the_next_action_says_the_case_keeps_its_existing_mailbox(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    client = client_for(pv.approver)
    assert (
        "keeps existing mailbox (owner: owner)"
        in client.get(page(app)).content.decode()
    )
    assert release_one(app) == "attached_existing_mailbox"
    assert (
        "keeps existing mailbox (owner: nobody)"
        in client.get(page(app)).content.decode()
    )
