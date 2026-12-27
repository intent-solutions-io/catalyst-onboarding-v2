"""Purpose-bound discretionary distribution. No message is ever transmitted."""

import json
import time
from copy import deepcopy
from types import SimpleNamespace

import pytest
from django.utils import timezone

from applications import identity
from applications.models import Application, VersionAdoption
from correspondence import distribution as audience
from provisioning.models import (
    AddressReservation,
    ProvisioningRequest,
    ProvisioningEvidence,
)
from tests.test_data_model import challenge, version
from tests.test_onboarding_sources import publisher_estate  # noqa: F401
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_receipts import digest


def member(number, email=None):
    contact = email or f"person{number}@example.invalid"
    app = Application.objects.create(
        email=contact,
        email_key=contact,
        display_name="Same name",
        stage="active",
        contact_verified_at=timezone.now(),
    )
    VersionAdoption.objects.create(
        application=app,
        submission_version=version(app),
        via_challenge=challenge(app, used_at=timezone.now()),
    )
    box = AddressReservation.objects.create(
        application=app,
        local_part=f"person{number}",
        domain="company.invalid",
        basis="reviewed_exception",
        reviewed_by="synthetic",
    )
    request = ProvisioningRequest.objects.create(
        application=app,
        reservation=box,
        method="checklist",
        quota_mb=100,
        send_limit=5,
        prerequisite_digest=digest(number),
        approval_digest=digest([number, "approval"]),
        approved_by="synthetic",
        approved_at=timezone.now(),
        status="active",
    )
    ProvisioningEvidence.objects.create(
        request=request,
        kind="staff_confirmed",
        actor_ref="synthetic",
        facts={"decision": "ours"},
    )
    return app, box, request


def bind(data):
    for ref, item in data["reviews"].items():
        item["binding"] = audience.review_binding(data, ref)
    return data


@pytest.fixture
def group(privileged_reset):
    return audience_group([member(1), member(2)])


def audience_group(rows):
    cases = [str(app.public_ref) for app, _, _ in rows]
    reviews = {
        str(app.public_ref): dict(
            person=digest(["person", app.pk]),
            account=audience.address_digest(audience._box(box)),
            contact=audience.address_digest(app.email_key),
            ownership="exclusive",
            account_state="active",
            standing="current",
            permission="allowed",
            proof=digest(["proof", app.pk]),
        )
        for app, box, _ in rows
    }
    plan = dict(
        purpose="project-feedback",
        channel="company",
        cases=cases,
        message=digest("approved message"),
        expected=len(rows),
    )
    now = int(time.time())
    evidence = dict(
        plan=digest(plan),
        reviews=reviews,
        observed_at=now,
        expires_at=now + 240,
        complete=True,
        proof=digest("authoritative purpose-specific review"),
        routes=[],
        suppressed=[],
        counts=dict(reviews=len(rows), routes=0, suppressed=0),
    )
    bind(evidence)
    return SimpleNamespace(
        rows=rows, plan=plan, evidence=evidence, now=now, cases=cases
    )


def test_transport_checks_only_the_selected_channel(privileged_reset):
    g = audience_group([member(3, "o'neill@example.invalid"), member(4)])
    first, second = g.cases
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert not summary["hold"] and set(selected) == {first, second}
    assert selected[first]["destination"] == g.evidence["reviews"][first]["account"]
    # The same unselected address is still subject to suppression.
    suppressed = deepcopy(g.evidence)
    suppressed["suppressed"] = [g.evidence["reviews"][first]["contact"]]
    suppressed["counts"]["suppressed"] = 1
    summary, selected = audience.evaluate(g.plan, suppressed, g.now)
    assert summary["reasons"] == {"suppressed": 1} and first not in selected
    plan = dict(g.plan, channel="personal")
    g.evidence["plan"] = digest(plan)
    summary, selected = audience.evaluate(plan, bind(g.evidence), g.now)
    assert summary["hold"] and summary["reasons"] == {"unsupported_destination": 1}
    assert set(selected) == {second}


def test_verified_successor_requires_one_same_owner_chain(group):
    from provisioning import core

    g = group
    app, box, active = g.rows[0]
    old = ProvisioningRequest.objects.create(
        application=app,
        reservation=box,
        method="checklist",
        quota_mb=100,
        send_limit=5,
        prerequisite_digest=digest("previous"),
        approval_digest=digest("previous approval"),
        status="superseded",
    )
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert summary["reasons"] == {"ownership_unresolved": 1}
    assert summary["hold"] and g.cases[0] not in selected
    core.set_status(old, "superseded", superseded_by=active)
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert not summary["hold"]
    assert selected[g.cases[0]]["request"] == str(active.public_id)
    ProvisioningEvidence.objects.create(
        request=old,
        kind="staff_confirmed",
        actor_ref="synthetic",
        facts={"decision": "conflict"},
    )
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert summary["hold"] and summary["reasons"] == {"ownership_unresolved": 1}
    assert g.cases[0] not in selected


@pytest.mark.parametrize("earlier", [False, True])
def test_an_incoming_request_from_a_different_reservation_breaks_ownership(
    group, earlier
):
    from django.db import transaction
    from firstgen.mailboxes import current_request

    app, box, active = group.rows[0]
    other, foreign, _ = member(3)

    def predecessor(owner, reservation, successor):
        return ProvisioningRequest.objects.create(
            application=owner,
            reservation=reservation,
            method="checklist",
            quota_mb=100,
            send_limit=5,
            prerequisite_digest=digest("previous"),
            approval_digest=digest("previous approval"),
            status="superseded",
            superseded_by=successor,
        )

    first = predecessor(app, box, active) if earlier else active
    assert current_request(box) == active
    predecessor(other, foreign, first)
    with transaction.atomic():
        assert current_request(box, lock=True) is None
    summary, selected = audience.evaluate(group.plan, group.evidence, group.now)
    assert summary["hold"] and summary["reasons"] == {"ownership_unresolved": 1}
    assert set(selected) == {group.cases[1]}


def test_one_verified_recipient_per_person_exclusions_and_fail_closed(group):
    g = group
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert (
        not summary["hold"] and summary["eligible"] == summary["distinct_people"] == 2
    )
    assert {s["destination"] for s in selected.values()} == {
        r["account"] for r in g.evidence["reviews"].values()
    }
    assert "@" not in json.dumps(summary)
    first, second = g.cases

    def check(change, reason, held=True):
        data = deepcopy(g.evidence)
        plan = dict(g.plan, expected=1)
        data["plan"] = digest(plan)
        data["reviews"][first].update(change)
        bind(data)
        result, recipients = audience.evaluate(plan, data, g.now)
        assert (
            result["hold"] is held
            and first not in recipients
            and result["reasons"][reason]
        )
        return result

    check({"person": None}, "identity_unresolved")
    check({"ownership": "shared"}, "non_personal", False)
    check({"standing": "ended"}, "not_current", False)
    check({"ownership": "service"}, "non_personal", False)
    check({"contact": digest("wrong contact")}, "ownership_unresolved")
    check({"account": digest("other mailbox")}, "ownership_unresolved")
    check({"account_state": "suspended"}, "inactive_account", False)
    check({"account_state": "closed"}, "inactive_account", False)
    check({"account_state": "unknown"}, "ownership_unresolved")
    check({"permission": "denied"}, "no_permission", False)
    check({"permission": "unknown"}, "no_permission", False)
    result = check(
        {"person": g.evidence["reviews"][second]["person"]}, "duplicate_person"
    )
    assert (
        result["distinct_people"] == 1
        and result["eligible"] == 0
        and result["reasons"] == {"duplicate_person": 2}
    )
    for field in ("person", "account", "contact"):
        data = deepcopy(g.evidence)
        data["suppressed"] = [data["reviews"][first][field]]
        data["counts"]["suppressed"] = 1
        result, recipients = audience.evaluate(g.plan, data, g.now)
        assert (
            result["hold"]
            and result["reasons"] == {"suppressed": 1}
            and first not in recipients
        )


def test_forward_alias_cycle_shared_destination_and_stale_incomplete_evidence(
    group, monkeypatch
):
    g = group
    box = g.evidence["reviews"][g.cases[0]]["account"]
    external = digest("unverified external target")
    for routes in (
        [[box, external]],
        [[external, box]],
        [[box, external], [external, box]],
    ):
        data = dict(
            g.evidence,
            routes=routes,
            counts=dict(g.evidence["counts"], routes=len(routes)),
        )
        summary, selected = audience.evaluate(g.plan, data, g.now)
        assert (
            summary["hold"]
            and g.cases[0] not in selected
            and summary["reasons"] == {"routing_review": 1}
        )
    for change in (
        dict(complete=False),
        dict(reviews={}),
        dict(observed_at=g.now + 1),
        dict(expires_at=g.now),
        dict(expires_at=g.now + 301),
        dict(routes=[[box, external]]),
        dict(counts={}),
        dict(plan=digest("different plan")),
    ):
        with pytest.raises(ValueError):
            audience.evaluate(g.plan, dict(g.evidence, **change), g.now)
    moved = g.rows[0][0]
    Application.objects.create(
        email=moved.email,
        email_key=moved.email_key,
        display_name="Closed case",
        stage="closed",
    )
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert (
        summary["hold"]
        and summary["reasons"] == {"overlapping_claims": 1}
        and len(selected) == 1
    )
    # Exercise the same normalization without putting routable recipients in fixtures.
    assert identity.GOOGLE_MAIL_DOMAINS == ("gmail.com", "googlemail.com")
    monkeypatch.setattr(
        identity, "GOOGLE_MAIL_DOMAINS", ("webmail.invalid", "alias.invalid")
    )
    assert audience.delivery_key(
        "person.44+other@webmail.invalid"
    ) == audience.delivery_key("person44@alias.invalid")
    assert audience.address_digest(
        "person.44+other@webmail.invalid"
    ) != audience.address_digest("person44@webmail.invalid")


def test_protected_plan_dispatch_revalidates_and_consumes_once(
    group, publisher_estate, monkeypatch
):
    g = group
    e = publisher_estate
    root = e.private(e.queue.parent / "campaign")
    sender = e.owner + 64
    custodian = e.owner + 80
    e.reader[0] = sender
    monkeypatch.setattr(audience, "ROOT", root)
    monkeypatch.setattr(audience, "CLAIMS", e.private(root / "claims", sender))
    e.put(
        root,
        "config.json",
        e.encode(dict(evidence_uid=custodian, commissioned=True)),
        e.owner,
    )
    key = digest(g.plan)
    e.put(e.private(root / "plans"), key + ".json", e.encode(g.plan), e.owner)
    evidence = e.private(root / "evidence", custodian)
    e.put(evidence, key + ".json", e.encode(g.evidence), custodian)
    report = audience.run(key)
    assert not report["hold"]
    reviews = g.evidence["reviews"]
    first, second = g.cases
    request = dict(
        plan=key,
        message=g.plan["message"],
        destination=reviews[first]["account"],
        nonce=digest("unique nonce"),
    )
    with pytest.raises(FileNotFoundError):
        audience.run(key, request)
    approval = dict(
        audience=report["audience"],
        authority=digest("recorded approval"),
        approved_at=g.now,
        expires_at=g.now + 180,
    )
    e.put(e.private(root / "approvals"), key + ".json", e.encode(approval), e.owner)
    for change in (
        dict(message=digest("not reviewed")),
        dict(destination=reviews[first]["contact"]),
        dict(plan=digest("wrong purpose")),
        dict(extra=True),
    ):
        with pytest.raises(ValueError):
            audience.run(key, dict(request, **change))
    stale = dict(g.evidence, proof=digest("changed evidence, identical count"))
    e.put(evidence, key + ".json", e.encode(stale), custodian)
    with pytest.raises(ValueError):
        audience.run(key, request)
    e.put(evidence, key + ".json", e.encode(g.evidence), custodian)
    assert audience.run(key, request)["permit"] == request["nonce"]
    with pytest.raises(FileExistsError):
        audience.run(key, dict(request, nonce=digest("repeat")))
    # Membership loss anywhere in the approved audience must stop even the unchanged destination.
    Application.objects.filter(pk=g.rows[0][0].pk).update(stage="withdrawn")
    with pytest.raises(ValueError):
        audience.run(key, dict(request, destination=reviews[second]["account"]))
    assert audience.run(key)["reasons"] == {"not_current": 1}
    assert not PendingAction.objects.exists()


def test_personal_purpose_cannot_reuse_company_review_or_bypass_member_holds(group):
    g = group
    plan = dict(g.plan, channel="personal")
    with pytest.raises(ValueError):
        audience.evaluate(plan, g.evidence, g.now)
    evidence = dict(deepcopy(g.evidence), plan=digest(plan))
    with pytest.raises(ValueError):
        audience.evaluate(plan, evidence, g.now)
    bind(evidence)
    report, recipients = audience.evaluate(plan, evidence, g.now)
    assert (
        not report["hold"]
        and recipients[g.cases[0]]["destination"]
        == evidence["reviews"][g.cases[0]]["contact"]
    )
    app = g.rows[0][0]
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="protected",
        actor_ref="operator",
    )
    ProvisioningRequest.objects.filter(pk=g.rows[1][2].pk).update(
        stop_requested_at=timezone.now()
    )
    report, recipients = audience.evaluate(plan, evidence, g.now)
    assert (
        report["hold"]
        and not recipients
        and report["reasons"] == {"protected": 1, "ownership_unresolved": 1}
    )


def delegate_preview(monkeypatch, key, files):
    """Host UID must never decide which path the test exercises."""
    monkeypatch.setattr(
        audience, "_read", lambda directory, name, uid: files[directory]
    )
    for forbidden in (audience.receipts.RUNTIME_OWNER, files[""]["evidence_uid"]):
        monkeypatch.setattr(audience.os, "geteuid", lambda uid=forbidden: uid)
        with pytest.raises(ValueError):
            audience.run(key)
    monkeypatch.setattr(audience.os, "geteuid", lambda: 51322)


def test_gateway_rechecks_after_reservation_and_never_reuses_permission(
    group, monkeypatch
):
    g = group
    changed = dict(
        g.plan, purpose="unrelated", message=digest("another approved message")
    )
    with pytest.raises(ValueError):
        audience.evaluate(changed, dict(g.evidence, plan=digest(changed)), g.now)
    report, selected = audience.evaluate(g.plan, g.evidence, g.now)
    key = report["plan"]
    files = {
        "": dict(evidence_uid=51321, commissioned=True),
        "plans": g.plan,
        "evidence": g.evidence,
        "approvals": dict(
            audience=report["audience"],
            authority=digest("decision"),
            approved_at=g.now,
            expires_at=g.now + 180,
        ),
    }
    delegate_preview(monkeypatch, key, files)

    # Single-use claim happens outside the read-only snapshot. A simultaneous hold must win.
    def hold(*args):
        app = g.rows[1][0]
        AutomationPause.objects.create(
            subject_type="application",
            subject_id=app.public_ref,
            reason="withdrawal review",
            actor_ref="operator",
        )

    monkeypatch.setattr(audience, "_reserve", hold)
    with pytest.raises(ValueError):
        audience.run(
            key,
            dict(
                plan=key,
                message=g.plan["message"],
                nonce=digest("fresh"),
                destination=selected[g.cases[0]]["destination"],
            ),
        )
    assert AutomationPause.objects.filter(subject_id=g.rows[1][0].public_ref).exists()


@pytest.mark.parametrize(
    "objection",
    ["foreign", "suspended", "wrong_account", "stopped", "imported_suspended"],
)
def test_later_mailbox_or_agreement_objection_overrides_an_earlier_approval(
    group, objection
):
    from agreements.completion import STOPPED_EVENT
    from applications.models import ApplicationEvent

    g = group
    app, box, request = g.rows[0]
    if objection == "stopped":
        ApplicationEvent.objects.bulk_create(
            [
                ApplicationEvent(
                    application=app,
                    kind=STOPPED_EVENT,
                    actor_type="system",
                    actor_ref="synthetic",
                    data={},
                )
            ]
        )
    else:
        facts = dict(
            suspended=objection in ("suspended", "imported_suspended"),
            local_part="different" if objection == "wrong_account" else box.local_part,
            domain=box.domain,
        )
        if objection == "imported_suspended":
            facts.update(source="first_generation", decision="ours")
        ProvisioningEvidence.objects.create(
            request=request,
            actor_ref="synthetic",
            kind="staff_confirmed"
            if objection in ("foreign", "imported_suspended")
            else "adapter_read",
            facts={"decision": "conflict"} if objection == "foreign" else facts,
        )
    report, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert report["hold"] and g.cases[0] not in selected
    assert report["reasons"] == {
        ("protected" if objection == "stopped" else "ownership_unresolved"): 1
    }


def test_retained_alias_is_checked_in_both_directions_without_selecting_it(group):
    from django.db import transaction
    from tests.test_repeat_confirmation import retention

    g = group
    a, b = [x[0] for x in g.rows]
    at = timezone.now()
    # Use the existing rollback-only retention fixture. No real messages are needed.
    for address in (b.email_key, "retained@example.invalid"):
        with transaction.atomic():
            retention(
                application=a,
                other_address=address,
                state="confirmed",
                verified_confirmed_at=at,
                other_confirmed_at=at,
                resolved_at=at,
            )
            assert not a.address_changes.exists()
            result, selected = audience.evaluate(g.plan, g.evidence, g.now)
            if address == b.email_key:
                assert (
                    result["hold"]
                    and not selected
                    and result["reasons"] == {"overlapping_claims": 2}
                )
            else:
                assert not result["hold"]
                alternate = audience.delivery_key(address)
                assert all(x["destination"] != alternate for x in selected.values())
                for key, rows, reason in (
                    ("suppressed", [alternate], "suppressed"),
                    ("routes", [[alternate, digest("outside")]], "routing_review"),
                ):
                    evidence = deepcopy(g.evidence)
                    evidence[key] = rows
                    evidence["counts"][key] = 1
                    summary, allowed = audience.evaluate(g.plan, evidence, g.now)
                    assert summary["hold"] and summary["reasons"] == {reason: 1}
                    assert g.cases[0] not in allowed
            transaction.set_rollback(True)


def test_identity_dispute_always_holds_even_at_expected_count(group, monkeypatch):
    from correspondence.staff_items import open_item

    g = group
    g.plan["expected"] = 1
    g.evidence["plan"] = key = digest(g.plan)
    bind(g.evidence)
    open_item("identity_conflict", "synthetic:conflict", application=g.rows[0][0])
    data = {
        "": dict(evidence_uid=51321, commissioned=True),
        "plans": g.plan,
        "evidence": g.evidence,
    }
    delegate_preview(monkeypatch, key, data)
    result = audience.run(key)
    assert result["eligible"] == result["expected"] == 1 and result["hold"]
    assert result["reasons"] == {"identity_unresolved": 1}
    request = dict(
        plan=key,
        message=g.plan["message"],
        nonce=digest("nonce"),
        destination=g.evidence["reviews"][g.cases[1]]["account"],
    )
    with pytest.raises(ValueError):
        audience.run(key, request)


def test_a_new_membership_link_invalidates_the_same_size_approved_audience(
    group, monkeypatch
):
    from applications.models import ApplicationEvent

    g = group
    app = g.rows[0][0]
    # An unrelated intake address need not be acceptable to the transport.
    unrelated = "o'neill@example.invalid"
    Application.objects.create(
        email=unrelated, email_key=unrelated, display_name="Other", stage="closed"
    )
    summary, selected = audience.evaluate(g.plan, g.evidence, g.now)
    assert not summary["hold"]
    key = summary["plan"]
    data = {
        "": dict(evidence_uid=51321, commissioned=True),
        "plans": g.plan,
        "evidence": g.evidence,
        "approvals": dict(
            audience=summary["audience"],
            authority=digest("approval"),
            approved_at=g.now,
            expires_at=g.now + 120,
        ),
    }
    delegate_preview(monkeypatch, key, data)
    ApplicationEvent.objects.bulk_create(
        [
            ApplicationEvent(
                application=app,
                kind="adopted_existing_member",
                actor_type="system",
                actor_ref="synthetic",
                data={"scope_sha256": digest("new link"), "existing_case": True},
            )
        ]
    )
    new = audience.run(key)
    assert (
        not new["hold"]
        and new["eligible"] == 2
        and new["audience"] != summary["audience"]
    )
    request = dict(
        plan=key,
        message=g.plan["message"],
        destination=selected[g.cases[1]]["destination"],
        nonce=digest("nonce"),
    )
    with pytest.raises(ValueError):
        audience.run(key, request)
