"""catalyst-v2-bbl.25.30: a person who already holds a company mailbox keeps it (provisioning.holders). The holder's
case attaches that mailbox instead of creating a second one, or holds with one staff item.

Real release, closure, guard and restore paths against the fake mail host. Synthetic people and addresses only; the
holder's mailbox is named apart from the naming rule's candidates unless a test is about that collision.
"""

import io
import json
import os
import sys
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone

from agreements import completion
from applications.models import Application, Stage
from config import post_restore, runtime, system_health
from correspondence.models import AddressChange, AddressRetention
from correspondence.staff_items import open_item, resolve_item
from provisioning import (
    auto_release,
    closure,
    core,
    holders,
    member_reset,
    restore,
    services,
    staff_views,
)
from provisioning.adapter import Mailbox
from provisioning.models import (
    AccessRevocation,
    AddressReservation,
    CredentialSetup,
    ProvisioningRequest,
)
from tests import support
from tests.mxroute_fake import FakeMailHost
from tests.test_agreement_custody import (  # noqa: F401  (fixture chain and helpers)
    a,
    activate,
    admitted,
    approve,
    c,
    d,
    ev,
    g,
    grant,
    h,
    issued,
    k,
    nda,
    of,
    p2,
    run_worker,
    sign_and_settle,
    tls,
)
from tests.test_countersign_release import schedule
from tests.test_outbound import staff, verified_application
from tests.test_provisioning import (  # noqa: F401
    complete,
    items,
    pv,
    release,
)
from tests.test_v2_records_mode import (  # noqa: F401
    DANGLING,
    clock,
    mode,
    seven_sources,
)
from workflow import journal, ledger, onboarding_guard
from workflow.models import PendingAction

DOMAIN = "team.example.test"
HOLDER = "ada.holder"
REASON = "Synthetic proof that this person holds the mailbox"
REF = "signed record 7"
HOSTCHECK = pytest.mark.parametrize("host_check", [True, False])


# --- helpers ------------------------------------------------------------------------------------------------------


def mailbox(local=HOLDER, suspended=False):
    FakeMailHost.mailboxes[(DOMAIN, local)] = Mailbox(
        local, DOMAIN, 1024, 100, suspended
    )


def second(env):
    from django.contrib.auth import get_user_model

    found = get_user_model().objects.filter(username="second-approver").first()
    return found or grant(env, staff(env, "second-approver"), "approve_provisioning")


def record(env, app, local=HOLDER, kind="signed_record_names_address", ref=REF):
    return holders.record_existing_mailbox(
        app.pk, env.approver, local, kind, ref, REASON
    )


def verified(env, app, local=HOLDER):
    """An attested record and its second named person."""
    mailbox(local)
    assert record(env, app, local) == "existing_mailbox_needs_confirmation"
    assert holders.confirm_existing_mailbox(app.pk, second(env), REASON) == "recorded"
    return holders.state(app)


def held_items(app):
    return items(app, holders.ITEM)


def handoff(app):
    return PendingAction.objects.filter(
        kind="provision", subject_id=app.public_ref, status="held"
    ).get()


def release_one(app, **kwargs):
    return services.release(handoff(app).pk, 1, "D-47", **kwargs)


def stage(app):
    return Application.objects.get(pk=app.pk).stage


def only_reads():
    assert {c[0] for c in FakeMailHost.calls} <= {"read", "list_forwarders"}


def no_credential(app):
    assert not CredentialSetup.objects.exists()
    assert not PendingAction.objects.filter(
        subject_id=app.public_ref,
        kind__in=(
            "provision_create",
            "provision_verify",
            "provision_invite",
            "provision_welcome_password",
            "provision_activate",
        ),
    ).exists()
    assert not app.approved_messages.filter(kind="welcome").exists()
    assert not FakeMailHost.passwords_seen


def attached(env, monkeypatch, local=HOLDER):
    app = complete(env, monkeypatch)
    verified(env, app, local)
    assert release_one(app) == "attached_existing_mailbox"
    return app, ProvisioningRequest.objects.select_related("reservation").get(
        application=app
    )


def refused(code, call, *args):
    with pytest.raises(services.Refused) as caught:
        call(*args)
    assert str(caught.value) == code


@contextmanager
def as_owner():
    """This process's database connection as the migration owner, as an owner-run command has it."""
    saved = {key: connection.settings_dict[key] for key in ("USER", "PASSWORD")}
    kind = runtime.process_kind()
    connection.close()
    runtime.declare_process("management")
    connection.settings_dict.update(
        USER=django_settings.CATALYST_DB_ROLES["owner"],
        PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
    )
    try:
        yield
    finally:
        connection.close()
        connection.settings_dict.update(saved)
        runtime.declare_process(kind)


def owner_command(name, *args, stdin=""):
    """(report or None, the refusal or "")."""
    out, failure = io.StringIO(), ""
    with as_owner(), pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "stdin", io.StringIO(stdin))
        try:
            call_command(name, *args, stdout=out)
        except CommandError as error:
            failure = str(error)
    text = out.getvalue()
    return (json.loads(text) if text else None), failure


# --- recording ----------------------------------------------------------------------------------------------------


def test_bbl25_30_recorded_before_the_nda_it_still_issues_and_attaches_the_mailbox(
    pv, monkeypatch
):
    app = admitted(pv, monkeypatch)
    verified(pv, app)
    approve(pv)
    activate()
    run_worker()
    assert of(app, "nda").exists()
    sign_and_settle(pv, app, "nda")
    sign_and_settle(pv, app, "user_agreement")
    assert release() == {
        "attached_existing_mailbox": 1,
        "dry_run": False,
        "released": 0,
    }
    request = ProvisioningRequest.objects.get(application=app)  # the only one
    assert (request.status, request.method) == ("active", "checklist")
    assert request.reservation.address == f"{HOLDER}@{DOMAIN}"
    assert request.approved_by == f"user:{pv.approver.pk}"
    assert list(request.evidence.values_list("kind", flat=True)) == ["adapter_read"]
    assert stage(app) == Stage.ACTIVE
    event = app.events.get(kind=holders.ATTACHED)
    assert event.data["recorded_by"] == f"user:{pv.approver.pk}"
    assert event.data["confirmed_by"] and event.data["released_by"] == "owner_command"
    for data in app.events.filter(
        kind__in=(*holders.MARKS, holders.ATTACHED)
    ).values_list("data", flat=True):
        assert HOLDER not in str(data) and "@" not in str(data)
    no_credential(app)
    only_reads()


@HOSTCHECK
def test_bbl25_30_the_automatic_release_attaches_and_a_rerun_changes_nothing(
    pv, monkeypatch, settings, host_check
):
    settings.CATALYST_PROVISIONING_NAMING_HOST_CHECK = host_check
    app = complete(pv, monkeypatch)
    verified(pv, app)
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    run_worker()
    action = PendingAction.objects.get(kind=auto_release.AUTO_RELEASE)
    assert (action.status, action.last_error) == ("done", "attached_existing_mailbox")
    PendingAction.objects.filter(pk=action.pk).update(
        status="queued", due_at=timezone.now()
    )
    run_worker()
    assert release() == {"dry_run": False, "released": 0}
    assert ProvisioningRequest.objects.get(application=app).status == "active"
    assert app.events.filter(kind=holders.ATTACHED).count() == 1
    assert stage(app) == Stage.ACTIVE and not held_items(app).exists()
    no_credential(app)
    only_reads()


def test_bbl25_30_a_dry_run_writes_nothing(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    before = app.events.count()
    assert release_one(app, dry_run=True) == "would_attach_existing_mailbox"
    mailbox(suspended=True)
    assert release_one(app, dry_run=True) == "existing_mailbox_unresolved"
    assert app.events.count() == before and holders.state(app).name == "verified"
    assert not ProvisioningRequest.objects.exists()


def test_bbl25_30_recording_needs_the_grant_and_a_typed_address_or_writes_nothing(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    mailbox()
    before = (app.events.count(), PendingAction.objects.count())
    for user in (pv.op1, staff(pv, "root-holder", superuser=True)):
        with pytest.raises(PermissionDenied):
            holders.record_existing_mailbox(
                app.pk, user, HOLDER, "owner_determination", REF, REASON
            )
    act = holders.record_existing_mailbox
    who = (app.pk, pv.approver)
    kind = "owner_determination"
    refused("local_part_invalid", act, *who, "", kind, REF, REASON)
    refused("local_part_invalid", act, *who, f"{HOLDER}@{DOMAIN}", kind, REF, REASON)
    refused("local_part_invalid", act, *who, "a..b", kind, REF, REASON)
    refused("unknown_evidence_kind", act, *who, HOLDER, "a_name", REF, REASON)
    refused(
        "evidence_ref_names_the_address",
        act,
        *who,
        HOLDER,
        kind,
        f"record of {HOLDER}",
        REASON,
    )
    refused("evidence_ref_names_the_address", act, *who, HOLDER, kind, "a@b", REASON)
    refused("evidence_ref_invalid", act, *who, HOLDER, kind, "", REASON)
    refused("reason_needed", act, *who, HOLDER, kind, REF, "x")
    settings.CATALYST_PROVISIONING_DOMAIN = ""
    refused("no_domain_configured", act, *who, HOLDER, kind, REF, REASON)
    settings.CATALYST_PROVISIONING_DOMAIN = DOMAIN
    monkeypatch.setattr(onboarding_guard, "v2_native", lambda application: False)
    refused("case_imported_or_adopted", act, *who, HOLDER, kind, REF, REASON)
    monkeypatch.undo()
    unverified = Application.objects.create(
        email="grace@example.test",
        email_key="grace@example.test",
        display_name="Grace Example",
    )
    refused(
        "contact_not_verified",
        act,
        unverified.pk,
        pv.approver,
        HOLDER,
        kind,
        REF,
        REASON,
    )
    Application.objects.filter(pk=unverified.pk).update(stage="closed")
    refused(
        "stage_not_eligible",
        act,
        unverified.pk,
        pv.approver,
        HOLDER,
        kind,
        REF,
        REASON,
    )
    assert (app.events.count(), PendingAction.objects.count()) == before
    assert not FakeMailHost.calls and holders.state(app).name == "unmarked"
    assert not AddressReservation.objects.exists() and not held_items(app).exists()


@pytest.mark.parametrize(
    "case",
    ["host_unreadable", "restore_hold", "reserved", "system", "absent", "suspended"],
)
def test_bbl25_30_what_the_host_or_the_address_rules_out_holds_the_case_with_one_item(
    pv, monkeypatch, settings, case
):
    app = complete(pv, monkeypatch)
    local, code = HOLDER, f"existing_mailbox_{case}"
    mailbox(suspended=case == "suspended")
    if case == "host_unreadable":
        FakeMailHost.faults[:] = ["read_500", "read_500"]
    elif case == "restore_hold":
        support.place_restore_hold()
    elif case == "reserved":
        local, code = "postmaster", "existing_mailbox_reserved_address"
    elif case == "system":
        local, code = "sender", "existing_mailbox_reserved_address"
        settings.DEFAULT_FROM_EMAIL = f"sender@{DOMAIN}"
    elif case == "absent":
        FakeMailHost.mailboxes.clear()
    assert record(pv, app, local) == code
    assert record(pv, app, local) == code  # a rerun keeps one item
    assert held_items(app).count() == 1
    assert holders.state(app).name == "held" and holders.state(app).code == code
    assert not AddressReservation.objects.exists()
    assert release_one(app) == "existing_mailbox_unresolved"
    assert not ProvisioningRequest.objects.exists()
    assert held_items(app).count() == 1
    only_reads()


@pytest.mark.parametrize(
    "case", ["other_contact", "other_reservation", "identity", "repeat"]
)
def test_bbl25_30_a_claim_or_an_unsettled_identity_holds_the_case(
    pv, monkeypatch, case
):
    app = complete(pv, monkeypatch)
    mailbox()
    code = "existing_mailbox_claimed_elsewhere"
    if case == "other_contact":
        other = verified_application(f"{HOLDER}@{DOMAIN}")
    elif case == "other_reservation":
        other = verified_application("grace@example.test")
        AddressReservation.objects.create(
            application=other,
            local_part=HOLDER,
            domain=DOMAIN,
            basis="naming_rule",
        )
    elif case == "identity":
        code = "existing_mailbox_identity_unsettled"
        open_item("identity_conflict", "synthetic", application=app)
    else:
        code = "existing_mailbox_identity_unsettled"
        support.repeat_submission(app)
    assert record(pv, app) == code
    assert held_items(app).count() == 1
    latest = holders.state(app).event
    if code.endswith("claimed_elsewhere"):
        assert latest.data["other"] == str(other.public_ref)
    assert not ProvisioningRequest.objects.exists()


def test_bbl25_30_an_unverified_strangers_contact_address_does_not_block_the_holder(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    Application.objects.create(
        email=f"{HOLDER}@{DOMAIN}",
        email_key=f"{HOLDER}@{DOMAIN}",
        display_name="Grace Example",
    )
    assert verified(pv, app).name == "verified"


def test_bbl25_30_an_unused_reviewed_exception_is_replaced_by_the_record(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    exception = services.reserve_exception(app.pk, "ada.reviewed", pv.approver, REASON)
    verified(pv, app)
    exception.refresh_from_db()
    assert exception.released_by == f"user:{pv.approver.pk}"
    refused(
        "existing_mailbox_case",
        services.reserve_exception,
        app.pk,
        "ada.other",
        pv.approver,
        REASON,
    )
    assert release_one(app) == "attached_existing_mailbox"


# --- evidence -----------------------------------------------------------------------------------------------------


def test_bbl25_30_an_attested_record_needs_a_different_named_person(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    mailbox()
    assert record(pv, app) == "existing_mailbox_needs_confirmation"
    assert holders.state(app).name == "held"
    assert release_one(app) == "existing_mailbox_unresolved"
    refused(
        "confirmer_must_differ_from_recorder",
        holders.confirm_existing_mailbox,
        app.pk,
        pv.approver,
        REASON,
    )
    with pytest.raises(PermissionDenied):
        holders.confirm_existing_mailbox(app.pk, pv.op1, REASON)
    assert not ProvisioningRequest.objects.exists()
    other = second(pv)
    assert holders.confirm_existing_mailbox(app.pk, other, REASON) == "recorded"
    assert not held_items(app).exists()
    refused(
        "nothing_to_confirm",
        holders.confirm_existing_mailbox,
        app.pk,
        other,
        REASON,
    )
    before = app.events.count()
    assert record(pv, app) == "unchanged" and app.events.count() == before


def test_bbl25_30_an_address_proved_on_the_case_is_checked_by_code(pv, monkeypatch):
    app = verified_application(f"{HOLDER}@{DOMAIN}")
    mailbox()
    mailbox("ada.elsewhere")
    refused(
        "address_not_proved_on_case",
        holders.record_existing_mailbox,
        app.pk,
        pv.approver,
        "ada.elsewhere",
        "address_proved_on_case",
        REF,
        REASON,
    )
    assert holders.state(app).name == "unmarked" and not held_items(app).exists()
    assert record(pv, app, kind="address_proved_on_case") == "recorded"
    assert holders.state(app).name == "verified"


def test_bbl25_30_clearing_needs_the_disposition_and_then_naming_applies_again(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    clear = holders.clear_existing_mailbox
    refused("unknown_disposition", clear, app.pk, pv.approver, "", REASON)
    with pytest.raises(PermissionDenied):
        clear(app.pk, pv.op1, holders.NOT_A_HOLDER, REASON)
    clear(app.pk, pv.approver, holders.NOT_A_HOLDER, REASON)
    assert holders.state(app).name == "unmarked"
    refused("not_marked", clear, app.pk, pv.approver, holders.NOT_A_HOLDER, REASON)
    assert release_one(app) == "released"
    assert (
        ProvisioningRequest.objects.get(application=app).reservation.basis
        == "naming_rule"
    )


def test_bbl25_30_recording_again_replaces_the_record_with_no_unmarked_moment(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    old = holders.state(app).reservation
    mailbox("ada.second")
    assert record(pv, app, "ada.second") == "existing_mailbox_needs_confirmation"
    old.refresh_from_db()
    assert old.released_at is not None
    assert not app.events.filter(kind=holders.CLEARED).exists()
    assert holders.state(app).reservation.local_part == "ada.second"


# --- names --------------------------------------------------------------------------------------------------------


@HOSTCHECK
def test_bbl25_30_a_held_case_never_reaches_naming(
    pv, monkeypatch, settings, host_check
):
    settings.CATALYST_PROVISIONING_NAMING_HOST_CHECK = host_check
    app = complete(pv, monkeypatch)
    assert record(pv, app) == "existing_mailbox_absent"
    FakeMailHost.calls.clear()
    assert release() == {
        "dry_run": False,
        "existing_mailbox_unresolved": 1,
        "released": 0,
    }
    assert not AddressReservation.objects.exists() and not FakeMailHost.calls


@HOSTCHECK
def test_bbl25_30_a_same_name_mailbox_never_attaches_an_unmarked_case(
    pv, monkeypatch, settings, host_check
):
    settings.CATALYST_PROVISIONING_NAMING_HOST_CHECK = host_check
    mailbox("ada.example")
    app = complete(pv, monkeypatch)
    assert release_one(app) == "released"
    request = ProvisioningRequest.objects.get(application=app)
    assert request.status == "awaiting_approval"
    assert request.reservation.local_part == (
        "ada.example2" if host_check else "ada.example"
    )  # off: the create conflicts later and is never adopted
    assert not app.events.filter(kind=holders.ATTACHED).exists()


@HOSTCHECK
def test_bbl25_30_a_newcomer_with_a_holders_name_gets_the_next_free_address(
    pv, monkeypatch, settings, host_check
):
    """The newcomer's own release, while another case is the verified holder of the address their name would give."""
    settings.CATALYST_PROVISIONING_NAMING_HOST_CHECK = host_check
    holder = verified_application("grace@example.test")
    verified(pv, holder, "ada.example")
    newcomer = complete(pv, monkeypatch)
    assert release_one(newcomer) == "released"
    request = ProvisioningRequest.objects.get(application=newcomer)
    assert request.status == "awaiting_approval"
    assert request.reservation.local_part == "ada.example2"
    assert holders.state(newcomer).name == "unmarked"
    assert not held_items(newcomer).exists()


# --- the guard ----------------------------------------------------------------------------------------------------


def ask(app, effect):
    return onboarding_guard.problem(app, effect, input_ref="")


def test_bbl25_30_an_agreement_on_file_does_not_block_a_verified_holder(
    pv, monkeypatch
):
    app = admitted(pv, monkeypatch)
    support.on_file(app.email, "--user-agreement", "Synthetic UA label")
    assert ask(app, "issue_nda") == "onboarding_existing_member"
    mailbox()
    assert record(pv, app) == "existing_mailbox_needs_confirmation"
    assert ask(app, "issue_nda") == "onboarding_existing_member"  # held is not verified
    assert holders.confirm_existing_mailbox(app.pk, second(pv), REASON) == "recorded"
    approve(pv)
    activate()
    run_worker()
    assert of(app, "nda").exists() and not of(app, "user_agreement").exists()
    sign_and_settle(pv, app, "nda")
    assert release_one(app) == "attached_existing_mailbox"
    no_credential(app)
    assert ask(app, "provision") == "onboarding_existing_member"  # active: suppressed


def test_bbl25_30_the_allowance_covers_the_listed_effects_only_in_the_mode(
    pv, monkeypatch, request
):
    app = admitted(pv, monkeypatch)
    support.on_file(app.email, "--user-agreement", "Synthetic UA label")
    verified(pv, app)
    settings = request.getfixturevalue("mode")
    for effect in sorted(onboarding_guard.HOLDER_CREDIT):
        assert ask(app, effect) != "onboarding_existing_member", effect
    for effect in ("routine_advance", "reminder", "question", "send_verification"):
        assert ask(app, effect) == "onboarding_existing_member", effect
    seven_sources(settings)  # the independent receipt still decides
    assert ask(app, "provision") == onboarding_guard.HISTORY
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    holders.clear_existing_mailbox(app.pk, pv.approver, holders.NOT_A_HOLDER, REASON)
    for effect in sorted(onboarding_guard.HOLDER_CREDIT):
        assert ask(app, effect) == "onboarding_existing_member", effect


def test_bbl25_30_an_nda_on_file_without_the_user_agreement_still_needs_a_decision(
    pv, monkeypatch
):
    app = admitted(pv, monkeypatch)
    support.on_file(app.email, "--nda", "Synthetic NDA label")
    verified(pv, app)
    approve(pv)
    activate()
    run_worker()
    assert items(app, completion.REFERENCE_BLOCKED).count() == 1
    assert not of(app, "user_agreement").exists() and stage(app) != Stage.ACTIVE
    assert not ProvisioningRequest.objects.exists()


# --- repeats, races and the database ------------------------------------------------------------------------------


def test_bbl25_30_two_concurrent_releases_attach_once(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    pk, outcomes = handoff(app).pk, []
    both = threading.Barrier(2, timeout=30)
    lock = core.lock

    def lock_together(*args):  # both have read the host before either takes the lock
        both.wait()
        return lock(*args)

    monkeypatch.setattr(core, "lock", lock_together)
    threads = [
        pv.committed.thread(lambda: outcomes.append(services.release(pk, 1, "D-47")))
        for _ in range(2)
    ]
    for thread in threads:
        thread.join(30)
    assert sorted(outcomes) == ["attached_existing_mailbox", "not_held"]
    assert ProvisioningRequest.objects.filter(application=app).count() == 1
    assert app.events.filter(kind=holders.ATTACHED).count() == 1


@HOSTCHECK
def test_bbl25_30_a_record_racing_the_release_never_yields_a_new_name(
    pv, monkeypatch, settings, host_check
):
    settings.CATALYST_PROVISIONING_NAMING_HOST_CHECK = host_check
    app = complete(pv, monkeypatch)
    real = services._propose

    def propose_then_record(application, domain):
        proposed = real(application, domain)
        verified(pv, application)
        return proposed

    monkeypatch.setattr(services, "_propose", propose_then_record)
    assert release_one(app) == "existing_mailbox_changed_meanwhile"
    assert not ProvisioningRequest.objects.exists()
    assert list(AddressReservation.objects.values_list("basis", flat=True)) == [
        "existing_holder"
    ]


def test_bbl25_30_a_mark_after_a_queued_create_blocks_it_and_supersede_then_works(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    assert release_one(app) == "released"
    request = ProvisioningRequest.objects.get(application=app)
    services.approve(request.pk, pv.approver, request.approval_digest)
    mailbox()
    assert record(pv, app) == "existing_mailbox_open_request"
    run_worker()
    request.refresh_from_db()
    assert request.status == "failed_needs_staff"
    assert core.database_problem(app, request) == "existing_mailbox_holder"
    assert not [c for c in FakeMailHost.calls if c[0] == "create"]
    services.supersede(request.pk, pv.op1, REASON)
    assert record(pv, app) == "existing_mailbox_needs_confirmation"
    assert holders.confirm_existing_mailbox(app.pk, second(pv), REASON) == "recorded"
    assert release_one(app) == "attached_existing_mailbox"


def test_bbl25_30_the_database_refuses_any_other_insert_for_a_marked_case(
    pv, monkeypatch
):
    """What an earlier image would try: it knows nothing of the mark."""
    app = complete(pv, monkeypatch)

    def naming():
        return AddressReservation.objects.create(
            application=app,
            local_part="ada.example",
            domain=DOMAIN,
            basis="naming_rule",
        )

    def request_on(reservation, **fields):
        fields.setdefault("method", "checklist")
        fields.setdefault("status", "active")
        return ProvisioningRequest.objects.create(
            application=app,
            reservation=reservation,
            quota_mb=1,
            send_limit=1,
            prerequisite_digest="a" * 64,
            approval_digest="b" * 64,
            approved_by="user:1",
            approved_at=timezone.now(),
            **fields,
        )

    def refuses(call):
        with pytest.raises(Exception, match="refused"), transaction.atomic():
            call()

    earlier = naming()  # reserved before the case was marked
    assert record(pv, app) == "existing_mailbox_absent"
    refuses(lambda: request_on(earlier))
    AddressReservation.objects.filter(pk=earlier.pk).update(
        released_at=timezone.now(), released_by="synthetic"
    )
    refuses(naming)
    verified(pv, app)
    refuses(naming)
    holder = holders.state(app).reservation
    refuses(lambda: request_on(holder, method="api"))
    refuses(lambda: request_on(holder, status="approved"))
    refuses(lambda: request_on(earlier))
    assert release_one(app) == "attached_existing_mailbox"
    refuses(lambda: request_on(holder, status="failed_needs_staff"))


def test_bbl25_30_the_database_refuses_to_approve_or_create_an_older_request_of_a_marked_case(
    pv, monkeypatch
):
    """What an earlier image would do with a request made before the mark: no insert, only its status moves."""
    app = complete(pv, monkeypatch)
    assert release_one(app) == "released"
    requests = ProvisioningRequest.objects.filter(application=app)

    def move(status):
        requests.filter(approved_by="").update(
            status=status, approved_by="user:1", approved_at=timezone.now()
        )
        requests.update(status=status)  # approval is written once

    def refuses(status):
        with (
            pytest.raises(Exception, match="keeps an existing mailbox"),
            transaction.atomic(),
        ):
            move(status)

    mailbox()
    assert record(pv, app) == "existing_mailbox_open_request"
    refuses("approved")
    refuses("create_pending")
    # An exchange already open when the case was marked may still settle, and nothing follows it.
    with transaction.atomic():
        move("create_uncertain")
        move("approved")
        refuses("create_pending")
        move("create_uncertain")
        refuses("create_pending")  # not even directly from a creating status
        transaction.set_rollback(True)
    assert requests.get().status == "awaiting_approval"


@pytest.mark.parametrize("change", ["contact", "repeat"])
def test_bbl25_30_an_identity_change_after_the_record_holds_the_attach(
    pv, monkeypatch, change
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    if change == "contact":
        Application.objects.filter(pk=app.pk).update(contact_verified_at=timezone.now())
    else:  # a repeated form, since confirmed as this same case
        support.confirm_repeats(app, support.repeat_submission(app))
    assert release_one(app) == "existing_mailbox_unresolved"
    assert holders.state(app).code == "existing_mailbox_identity_changed"
    assert not ProvisioningRequest.objects.exists() and held_items(app).count() == 1


def second_address(app, kind):
    """A confirmed address change or retention row; its parent ids are dangling, so it is never committed."""
    fields = {
        "application": app,
        "state": "confirmed",
        "verified_confirmed_at": timezone.now(),
        "expires_at": timezone.now(),
        "held_message_id": DANGLING,
        "verified_request_id": DANGLING,
    }
    if kind == "change":
        AddressChange.objects.create(
            new_address="ada.new@example.test",
            new_address_challenge_id=DANGLING,
            new_confirmed_at=timezone.now(),
            **fields,
        )
    else:
        AddressRetention.objects.create(
            other_address="ada.new@example.test",
            other_challenge_id=DANGLING,
            other_confirmed_at=timezone.now(),
            held_messages=[],
            held_sha256="0" * 64,
            evidence={},
            approval_ref="synthetic",
            **fields,
        )


@pytest.mark.parametrize("kind", ["change", "retention"])
def test_bbl25_30_a_confirmed_second_address_ends_the_allowance_and_holds_the_attach(
    pv, monkeypatch, kind
):
    app = admitted(pv, monkeypatch)
    support.on_file(app.email, "--user-agreement", "Synthetic UA label")
    verified(pv, app)
    assert ask(app, "issue_nda") != "onboarding_existing_member"
    with transaction.atomic():
        second_address(app, kind)
        assert ask(app, "issue_nda") == "onboarding_existing_member"
        application, _ = core.lock(app.pk)
        outcome = holders.attach_locked(application, None, "", "synthetic")
        assert outcome == "existing_mailbox_unresolved"
        assert holders.state(app).code == "existing_mailbox_identity_changed"
        assert not ProvisioningRequest.objects.exists()
        transaction.set_rollback(True)


def test_bbl25_30_a_claim_that_appears_after_the_record_holds_the_attach(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    other = verified_application(f"{HOLDER}@{DOMAIN}")
    assert release_one(app) == "existing_mailbox_unresolved"
    latest = holders.state(app)
    assert latest.code == "existing_mailbox_claimed_elsewhere"
    assert latest.event.data["other"] == str(other.public_ref)
    assert not ProvisioningRequest.objects.exists()


def test_bbl25_30_a_mailbox_suspended_at_release_holds_the_case(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    mailbox(suspended=True)
    assert release_one(app) == "existing_mailbox_unresolved"
    assert holders.state(app).code == "existing_mailbox_suspended"
    assert not ProvisioningRequest.objects.exists() and held_items(app).count() == 1


def test_bbl25_30_a_reason_never_carries_the_address(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    mailbox()
    before = app.events.count()
    texts = (f"Proof for {HOLDER.upper()} seen", "Proof sent from ada@example.test")
    for text in texts:
        refused(
            "reason_names_the_address",
            holders.record_existing_mailbox,
            app.pk,
            pv.approver,
            HOLDER,
            "owner_determination",
            REF,
            text,
        )
    assert app.events.count() == before
    assert record(pv, app) == "existing_mailbox_needs_confirmation"
    other = second(pv)
    for text in texts:
        refused(
            "reason_names_the_address",
            holders.confirm_existing_mailbox,
            app.pk,
            other,
            text,
        )
        refused(
            "reason_names_the_address",
            holders.clear_existing_mailbox,
            app.pk,
            pv.approver,
            holders.NOT_A_HOLDER,
            text,
        )
    assert holders.state(app).code == "existing_mailbox_needs_confirmation"


def test_bbl25_30_a_collision_with_the_cases_own_reservation_is_not_anothers_claim(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    assert release_one(app) == "released"
    request = ProvisioningRequest.objects.get(application=app)
    # A superseded request whose reservation stays held, because a mailbox may exist.
    ProvisioningRequest.objects.filter(pk=request.pk).update(status="superseded")
    local = AddressReservation.objects.get(application=app).local_part
    mailbox(local)
    assert record(pv, app, local) == "existing_mailbox_inconsistent"


def test_bbl25_30_a_restore_that_lost_a_detach_cannot_be_cleared(pv, monkeypatch):
    app, _ = attached(pv, monkeypatch)
    journaled(app, "detached")
    assert replay()["items"] == 1
    assert holders.state(app).name == "held"
    refused(
        "already_attached",
        holders.clear_existing_mailbox,
        app.pk,
        pv.approver,
        holders.NOT_A_HOLDER,
        REASON,
    )


def test_bbl25_30_a_mailbox_gone_at_release_holds_the_case(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    FakeMailHost.faults.append("read_500")
    assert release_one(app) == "host_read_server_error"
    assert holders.state(app).name == "verified"
    FakeMailHost.mailboxes.clear()
    assert release_one(app) == "existing_mailbox_unresolved"
    assert holders.state(app).code == "existing_mailbox_absent"
    assert not ProvisioningRequest.objects.exists()


def test_bbl25_30_the_automatic_release_reopens_an_item_closed_another_way(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    assert record(pv, app) == "existing_mailbox_absent"
    settings.CATALYST_RELEASE_MODE = "automatic"
    schedule()
    for _ in range(2):
        for item in held_items(app):
            resolve_item(item, code="reviewed", actor_ref="test")
        PendingAction.objects.filter(kind=auto_release.AUTO_RELEASE).update(
            due_at=timezone.now()
        )
        assert ledger.run_one(
            {auto_release.AUTO_RELEASE: ledger.handlers()[auto_release.AUTO_RELEASE]}
        )
        action = PendingAction.objects.get(kind=auto_release.AUTO_RELEASE)
        assert (action.status, action.last_error) == (
            "queued",
            "existing_mailbox_unresolved",
        )
        assert held_items(app).count() == 1
    assert not items(app, auto_release.ITEM).exists()
    PendingAction.objects.filter(pk=action.pk).update(status="held")
    verified(pv, app)
    action.refresh_from_db()
    assert action.status == "queued"  # the record requeued the waiting release
    run_worker()
    assert stage(app) == Stage.ACTIVE


# --- closure ------------------------------------------------------------------------------------------------------


def closed_member(pv, monkeypatch):
    app, request = attached(pv, monkeypatch)
    pv.closer = grant(pv, staff(pv, "application-closer"), "close_application")
    closure.close_application(
        app.pk, pv.closer, "closed", "Programme ended for this applicant"
    )
    run_worker()
    request.refresh_from_db()
    return app, request


def states(request):
    return dict(
        AccessRevocation.objects.filter(request=request).values_list("kind", "state")
    )


@pytest.mark.parametrize("decision", ["ours", "conflict"])
def test_bbl25_30_closing_an_attached_member_changes_nothing_until_a_person_decides(
    pv, monkeypatch, decision
):
    FakeMailHost.forwarders[(DOMAIN, HOLDER)] = ("grace@example.test",)
    app, request = closed_member(pv, monkeypatch)
    assert holders.state(app).name == "attached"
    before = states(request)
    assert "not_applicable" not in before.values()
    assert before["password_rotation"] == "requested"
    assert items(app, closure.ITEM_REVOCATION).count() == 1
    only_reads()
    refused(
        "revocation_incomplete",
        services.release_address,
        request.pk,
        pv.op1,
        REASON,
    )
    services.confirm_found_mailbox(request.pk, pv.op1, decision, REASON)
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
        services.release_address(request.pk, pv.op1, REASON)
    # A later restore does not flag the closed member's mailbox, which is still at the host.
    report = restore.read_mailboxes(post_restore.EffectOpener(None))
    assert report["items"] == 0


def test_bbl25_30_a_restore_flags_an_attached_mailbox_that_is_gone(pv, monkeypatch):
    app, request = attached(pv, monkeypatch)
    assert restore.read_mailboxes(post_restore.EffectOpener(None))["items"] == 0
    FakeMailHost.mailboxes.clear()
    assert restore.read_mailboxes(post_restore.EffectOpener(None))["items"] == 1


# --- after the attach ---------------------------------------------------------------------------------------------


def test_bbl25_30_an_attached_member_gets_no_reset_and_no_later_onboarding(
    pv, monkeypatch
):
    app, request = attached(pv, monkeypatch)
    app.refresh_from_db()
    assert member_reset.reset_problem(app, request) == "mailbox_not_proven"
    assert ask(app, "provision") == "onboarding_existing_member"
    refused(
        "already_attached",
        holders.clear_existing_mailbox,
        app.pk,
        pv.approver,
        holders.NOT_A_HOLDER,
        REASON,
    )
    refused("request_still_live", services.release_address, request.pk, pv.op1, REASON)
    refused(
        "not_found_by_evidence",
        services.confirm_found_mailbox,
        request.pk,
        pv.op1,
        "ours",
        REASON,
    )


def test_bbl25_30_a_wrong_attach_is_detached_and_the_real_holder_can_be_recorded(
    pv, monkeypatch
):
    app, request = attached(pv, monkeypatch)
    with pytest.raises(PermissionDenied):
        holders.detach_wrong_holder(request.pk, pv.op1, REASON)
    holders.detach_wrong_holder(request.pk, pv.approver, REASON)
    request.refresh_from_db()
    assert request.status == "superseded"
    assert request.reservation.released_at is not None
    assert stage(app) == Stage.AGREEMENTS_COMPLETE
    assert handoff(app).input_ref.startswith("returned:")
    assert holders.state(app).code == "existing_mailbox_wrong_holder"
    assert held_items(app).count() == 1
    assert request.evidence.filter(
        kind="staff_confirmed", facts__decision="conflict"
    ).exists()
    refused(
        "not_an_attached_mailbox",
        holders.detach_wrong_holder,
        request.pk,
        pv.approver,
        REASON,
    )
    real = verified_application("grace@example.test")
    assert record(pv, real) == "existing_mailbox_needs_confirmation"
    mailbox("ada.own")
    assert record(pv, app, "ada.own") == "existing_mailbox_needs_confirmation"
    assert holders.confirm_existing_mailbox(app.pk, second(pv), REASON) == "recorded"
    assert release_one(app) == "attached_existing_mailbox"
    only_reads()


# --- the journal and a restore ------------------------------------------------------------------------------------


def marks():
    return [
        (e.data["state"], e.data["phase"])
        for e in journal.read()
        if e.kind == "existing_mailbox_marked"
    ]


def test_bbl25_30_every_change_is_journaled_before_and_after_the_commit(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    holders.clear_existing_mailbox(app.pk, pv.approver, holders.NOT_A_HOLDER, REASON)
    mailbox()
    record(pv, app)
    holders.confirm_existing_mailbox(app.pk, second(pv), REASON)
    release_one(app)
    holders.detach_wrong_holder(
        ProvisioningRequest.objects.get(application=app).pk, pv.approver, REASON
    )
    assert [s for s, phase in marks() if phase == "done"] == [
        "held",
        "recorded",
        "cleared",
        "held",
        "recorded",
        "attached",
        "detached",
    ]
    assert [s for s, phase in marks() if phase == "prepare"] == [
        s for s, phase in marks() if phase == "done"
    ]


def journaled(app, state, reservation=""):
    journal.append(
        "existing_mailbox_marked",
        f"existing_mailbox:{app.public_ref}",
        {"state": state, "reservation": reservation, "phase": "done"},
    )


def replay():
    """The real routing of `config.post_restore`: every journal entry counts as after the backup point."""
    entries = journal.read()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(journal, "after_restore", lambda anchor: (entries, None, None))
        report = {}
        with transaction.atomic():
            post_restore.replay_journal(
                report,
                SimpleNamespace(
                    created_at=datetime.now(UTC) - timedelta(seconds=1), actor_ref=""
                ),
            )
    return report["effects"]["provisioning"]


@pytest.mark.parametrize("lost", ["clear", "replacement", "record", "hold", "detach"])
def test_bbl25_30_a_restore_that_lost_a_change_holds_the_case(pv, monkeypatch, lost):
    app = complete(pv, monkeypatch)
    if lost != "record":
        current = verified(pv, app)
    if lost == "clear":
        journaled(app, "cleared")
    elif lost == "replacement":
        journaled(app, "recorded", str(uuid.uuid4()))
    elif lost == "record":
        journaled(app, "recorded", str(uuid.uuid4()))
    elif lost == "hold":
        journaled(app, "held", str(current.reservation.public_id))
    else:
        journaled(app, "detached")
    assert replay()["items"] == 1
    assert holders.state(app).code == "existing_mailbox_changed_since_backup"
    assert held_items(app).count() == 1
    again = replay()
    assert again["items"] == 0 and held_items(app).count() == 1
    assert release_one(app) == "existing_mailbox_unresolved"
    assert not ProvisioningRequest.objects.exists()


def test_bbl25_30_a_restore_that_kept_the_record_attaches_again_with_no_write(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    current = verified(pv, app)
    assert replay() == {"replayed": 0, "reflected": 1, "items": 0, "target_missing": 0}
    journaled(
        app, "attached", str(current.reservation.public_id)
    )  # lost by the restore
    assert replay()["items"] == 0
    assert release_one(app) == "attached_existing_mailbox"
    only_reads()


# --- retention ----------------------------------------------------------------------------------------------------


def test_bbl25_30_an_attached_member_counts_as_activated_and_a_detached_one_does_not(
    pv, monkeypatch
):
    from tests.test_erasure_lookup import as_retention

    app, request = attached(pv, monkeypatch)

    def reviewed():
        done = as_retention("catalyst_retention_due", "--as-of", "2040-01-01")
        assert done.returncode == 0, done.stderr
        return str(app.public_ref) in done.stdout and "R3_assessment_review" in {
            r["rule"]
            for r in json.loads(done.stdout)["records"]
            if r["reference"] == str(app.public_ref)
        }

    assert reviewed()
    holders.detach_wrong_holder(request.pk, pv.approver, REASON)
    assert not reviewed()


# --- the permanent command ----------------------------------------------------------------------------------------


def command(env, action, app, user=None, apply=True, local=HOLDER):
    args = [action, "--case", str(app.public_ref), "--reason", REASON]
    args += ["--username", (user or env.approver).username]
    if apply:
        args += ["--apply", "--approval-ref", "owner-2026-test"]
    given = ""
    if action == "record":
        given = json.dumps(
            {
                "mailbox_local_part": local,
                "mailbox_evidence_kind": "owner_determination",
                "mailbox_evidence_ref": REF,
            }
        )
    report, failure = owner_command("catalyst_existing_mailbox", *args, stdin=given)
    assert local not in json.dumps(report) + failure
    assert str(app.public_ref) not in json.dumps(report) + failure
    return report.get("code") if failure else report["outcome"]


def test_bbl25_30_the_command_corrects_a_wrong_mailbox_and_closes_then_clears(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    other = second(pv)
    mailbox("ada.wrong")
    mailbox()

    def twice(action, outcome, **kwargs):
        def counts():
            actions = PendingAction.objects.count()
            return app.events.count(), actions, len(journal.read())

        before = counts()
        kwargs.setdefault("local", "ada.wrong")
        dry = command(pv, action, app, apply=False, **kwargs)
        assert dry == outcome
        assert counts() == before  # a dry run journals nothing either
        assert command(pv, action, app, **kwargs) == outcome
        after = app.events.count()
        assert command(pv, action, app, **kwargs) == "unchanged"
        assert app.events.count() == after

    twice("record", "existing_mailbox_needs_confirmation")
    assert command(pv, "confirm", app) == (
        "core_refused_confirmer_must_differ_from_recorder"
    )
    twice("confirm", "recorded", user=other)
    assert release_one(app) == "attached_existing_mailbox"
    twice("detach", "detached")
    twice("record", "existing_mailbox_needs_confirmation", local=HOLDER)
    twice("confirm", "recorded", user=other)
    assert release_one(app) == "attached_existing_mailbox"
    assert (
        ProvisioningRequest.objects.get(status="active").reservation.local_part
        == HOLDER
    )
    marks = app.events.filter(kind="existing_mailbox_command")
    assert {e.data["approval_ref"] for e in marks} == {"owner-2026-test"}
    # A case that should never have existed: closed, then cleared. Never cleared first.
    stray = verified_application("grace@example.test")
    mailbox("grace.holder")
    assert (
        command(pv, "record", stray, local="grace.holder")
        == "existing_mailbox_needs_confirmation"
    )
    closer = grant(pv, staff(pv, "application-closer"), "close_application")
    closure.close_application(
        stray.pk, closer, "closed", "Recorded against the wrong person"
    )
    run_worker()
    opened = ProvisioningRequest.objects.get(application=stray)
    services.confirm_found_mailbox(opened.pk, pv.op1, "conflict", REASON)
    run_worker()
    assert command(pv, "clear", stray) == "cleared"
    assert holders.state(stray).name == "unmarked"
    assert not AddressReservation.objects.filter(
        application=stray, released_at__isnull=True
    ).exists()
    no_credential(app)
    only_reads()


def test_bbl25_30_the_command_needs_the_owner_an_approval_and_a_known_case(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    before = app.events.count()
    with pytest.raises(CommandError, match="not_the_owner"):
        call_command(
            "catalyst_existing_mailbox",
            "clear",
            "--case",
            str(app.public_ref),
            "--username",
            pv.approver.username,
            "--reason",
            REASON,
        )
    args = ["clear", "--username", pv.approver.username, "--reason", REASON]
    report, _ = owner_command(
        "catalyst_existing_mailbox",
        *args,
        "--case",
        str(app.public_ref),
        "--apply",
    )
    assert report["code"] == "approval_ref_invalid"
    report, _ = owner_command(
        "catalyst_existing_mailbox", *args, "--case", "not-a-reference"
    )
    assert report["code"] == "case_not_found"
    assert command(pv, "record", app, user=pv.op1) == "actor_not_permitted"
    assert app.events.count() == before


# --- closed before the attach (bbl.31) ----------------------------------------------------------------------------


def close_case_of(env, app, outcome="closed"):
    closer = grant(env, staff(env, "unattached-closer"), "close_application")
    closure.close_application(app.pk, closer, outcome, "Programme ended")
    run_worker()


@pytest.mark.parametrize(
    "record_state, outcome, decision",
    [
        ("verified", "closed", "conflict"),
        ("verified", "withdrawn", "ours"),
        ("held", "closed", "conflict"),
        ("held", "closed", "ours"),
        ("claimed", "closed", "ours"),
    ],
)
def test_bbl25_30_closing_a_recorded_unattached_holder_opens_one_decision(
    pv, monkeypatch, record_state, outcome, decision
):
    app = complete(pv, monkeypatch)
    if record_state in ("verified", "claimed"):
        verified(pv, app)
        if record_state == "claimed":  # held afterwards, the reservation kept
            holders.hold(
                app.pk,
                holders.state(app).reservation.pk,
                holders.PREFIX + "claimed_elsewhere",
                "system:synthetic",
            )
            record_state = "held"
    else:  # recorded and waiting for its second person
        mailbox()
        assert record(pv, app) == "existing_mailbox_needs_confirmation"
    close_case_of(pv, app, outcome)
    request = ProvisioningRequest.objects.select_related("reservation").get(
        application=app
    )
    assert (request.status, request.method, request.approved_by) == (
        "stopped",
        "checklist",
        "",
    )
    assert request.stop_requested_at is not None
    assert holders.state(app).name == record_state  # nothing was attached
    before = states(request)
    assert before["password_rotation"] == "requested"
    assert items(app, closure.ITEM_REVOCATION).count() == 1
    assert staff_views._decidable(request, set())
    only_reads()
    refused(
        "revocation_incomplete", services.release_address, request.pk, pv.op1, REASON
    )
    # The closure path again adds nothing.
    with transaction.atomic():
        holders.stop_unattached_locked(core.lock(app.pk)[0], "system:test")
    assert ProvisioningRequest.objects.count() == 1
    assert states(request) == before
    shown = staff_views._context(SimpleNamespace(user=pv.op1), app)["rows"][0]
    assert shown["unverified_holder"] is (record_state == "held")
    if record_state == "held" and decision == "ours":
        # Nobody confirmed whose mailbox it is: no reset at the host, only "leave".
        refused(
            "mailbox_record_not_verified",
            services.confirm_found_mailbox,
            request.pk,
            pv.op1,
            decision,
            REASON,
        )
        assert states(request) == before
        only_reads()
        decision = "conflict"
    services.confirm_found_mailbox(request.pk, pv.op1, decision, REASON)
    run_worker()
    after = states(request)
    calls = {c[0] for c in FakeMailHost.calls}
    if decision == "ours":
        assert after["password_rotation"] == "applied_unverified"
        assert "set_password" in calls
    else:
        assert {after[k] for k in (*closure.MAILBOX_KINDS, *closure.DOMAIN_KINDS)} == {
            "not_applicable"
        }
        assert not calls & {"set_password", "delete_forwarder", "create"}
        services.release_address(request.pk, pv.op1, REASON)


def test_bbl25_30_a_closed_unattached_holder_clears_only_after_leaving_the_mailbox(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    close_case_of(pv, app)
    request = ProvisioningRequest.objects.get(application=app)
    clear = (app.pk, pv.approver, holders.NOT_A_HOLDER, REASON)
    refused("mailbox_decision_needed", holders.clear_existing_mailbox, *clear)
    services.confirm_found_mailbox(request.pk, pv.op1, "conflict", REASON)
    run_worker()
    holders.clear_existing_mailbox(*clear)
    assert holders.state(app).name == "unmarked"
    assert not AddressReservation.objects.filter(
        application=app, released_at__isnull=True
    ).exists()
    only_reads()


def test_bbl25_30_a_case_with_no_holder_record_closes_as_before(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    close_case_of(pv, app)
    assert stage(app) == "closed"
    assert not ProvisioningRequest.objects.exists()
    assert not AccessRevocation.objects.exists()
    assert not items(app, closure.ITEM_REVOCATION).exists()


def test_bbl25_30_the_database_takes_a_stopped_holder_request_only_for_an_ended_case(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    holder = holders.state(app).reservation

    def insert(**fields):
        ProvisioningRequest.objects.create(
            application=app,
            reservation=holder,
            method="checklist",
            quota_mb=1,
            send_limit=1,
            approval_digest="0" * 64,
            status="stopped",
            **{"stop_requested_at": timezone.now()} | fields,
        )

    for fields in ({}, {"approved_by": "user:1", "approved_at": timezone.now()}):
        with (
            pytest.raises(Exception, match="keeps an existing mailbox"),
            transaction.atomic(),
        ):
            insert(**fields)
    with transaction.atomic():
        Application.objects.filter(pk=app.pk).update(stage=Stage.ON_HOLD)
        with pytest.raises(Exception, match="keeps an existing mailbox"):
            with transaction.atomic():
                insert()
        transaction.set_rollback(True)


def test_bbl25_30_a_confirmation_never_rebinds_a_changed_identity(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    mailbox()
    assert record(pv, app) == "existing_mailbox_needs_confirmation"
    Application.objects.filter(pk=app.pk).update(contact_verified_at=timezone.now())
    confirm = holders.confirm_existing_mailbox
    assert confirm(app.pk, second(pv), REASON) == "existing_mailbox_identity_changed"
    assert holders.state(app).code == "existing_mailbox_identity_changed"
    assert record(pv, app) == "existing_mailbox_needs_confirmation"
    assert confirm(app.pk, second(pv), REASON) == "recorded"


def test_bbl25_30_a_hold_with_no_address_clears_with_an_ordinary_sentence(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    assert record(pv, app) == "existing_mailbox_absent"
    assert holders.state(app).reservation is None
    holders.clear_existing_mailbox(
        app.pk, pv.approver, holders.NOT_A_HOLDER, "Checked - not theirs!"
    )
    assert holders.state(app).name == "unmarked"


def test_bbl25_30_a_detach_reason_never_carries_the_mailbox_name(pv, monkeypatch):
    app, request = attached(pv, monkeypatch)
    refused(
        "reason_names_the_address",
        holders.detach_wrong_holder,
        request.pk,
        pv.approver,
        f"Not {HOLDER}",
    )
    assert stage(app) == Stage.ACTIVE


def test_bbl25_30_a_held_record_is_a_provisioning_problem_in_health(pv, monkeypatch):
    app = complete(pv, monkeypatch)
    before = system_health.provisioning_health()["problem_items"]
    assert record(pv, app) == "existing_mailbox_absent"
    health = system_health.provisioning_health()
    assert health["problem_items"] == before + 1
    assert "provisioning_problem" in health["anomalies"]


def test_bbl25_30_a_held_closed_attached_member_is_never_cleared(pv, monkeypatch):
    app, _ = closed_member(pv, monkeypatch)
    with transaction.atomic():
        holders.hold_locked(
            core.lock(app.pk)[0],
            holders.PREFIX + "changed_since_backup",
            "system:synthetic",
        )
    assert holders.state(app).name == "held"
    refused(
        "already_attached",
        holders.clear_existing_mailbox,
        app.pk,
        pv.approver,
        holders.NOT_A_HOLDER,
        REASON,
    )


def test_bbl25_30_the_database_keeps_each_condition_of_a_stopped_holder_request(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    verified(pv, app)
    holder = holders.state(app).reservation

    def insert(**fields):
        ProvisioningRequest.objects.create(
            application=app,
            reservation=holder,
            method="checklist",
            quota_mb=1,
            send_limit=1,
            approval_digest="0" * 64,
            status="stopped",
            **{"stop_requested_at": timezone.now()} | fields,
        )

    with transaction.atomic():
        Application.objects.filter(pk=app.pk).update(stage=Stage.CLOSED)
        for fields in (
            {"approved_by": "user:1", "approved_at": timezone.now()},
            {"stop_requested_at": None},
        ):
            with pytest.raises(Exception, match="keeps an existing mailbox"):
                with transaction.atomic():
                    insert(**fields)
        insert()  # the control, last: a second request would be refused for the first
        transaction.set_rollback(True)


def test_bbl25_30_closing_a_hold_with_no_reservation_leaves_the_item_open(
    pv, monkeypatch
):
    app = complete(pv, monkeypatch)
    mailbox()
    FakeMailHost.faults[:] = ["read_500", "read_500"]
    assert record(pv, app) == "existing_mailbox_host_unreadable"
    close_case_of(pv, app)
    assert stage(app) == "closed"
    assert not ProvisioningRequest.objects.exists()
    assert not AccessRevocation.objects.exists()
    assert items(app, holders.ITEM).count() == 1
