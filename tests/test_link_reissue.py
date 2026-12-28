"""bbl.14.5: an unopened or lost one-time link opens a staff item, and a fresh link with a fresh password is re-sent by the
owner command `provisioning_link_reissue`, which Bob may run for the stale-link item only (owner decisions 2026-12-11).
Synthetic only: `.test` addresses, invented passwords and keys, the stubbed mail host and a scripted IMAP server on
loopback.

Every test runs the real worker round (tests/test_link_welcome.py's fixtures), the real expiry sweep, the real reissue and
the real reveal page through Django's test client; nothing is mocked in the code under test. The three recoveries the
delivery-history clause admits (an unopened expiry, a reveal whose response was lost, a series closed because its password
could not be opened) each run end to end and must set a different password and mint a different token.
"""

import json
from datetime import timedelta
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models.functions import Now
from django.test import Client
from django.urls import reverse

from applications.models import Application
from config import authority, system_health
from correspondence.models import StaffItem
from correspondence.staff_items import open_item, resolve_item
from provisioning import core, credentials, link_reissue, services
from provisioning.models import CredentialSetup, ProvisioningRequest
from provisioning.password_welcome import OUTAGE
from tests.test_link_welcome import (  # noqa: F401  (fixtures and helpers)
    LINK_URL,
    approved,
    due_now,
    link,
    link_template,
    otp,
    run_worker,
    sealed,
    the_series,
)
from tests.test_parity_mxroute import mx, password_template, setups  # noqa: F401
from tests.test_provisioning import (  # noqa: F401  (fixture chain)
    a,
    c,
    d,
    ev,
    g,
    h,
    k,
    p2,
    tls,
)
from workflow import standing_backfill
from workflow.models import AutomationPause, PendingAction

OWNER = (link_reissue.ACTOR, "system")
BOB = (authority.actor_ref("standing_backfill"), "agent")
REF = "owner-go-synthetic-0042"
OTHER_WRAPPING = (
    "12" * 31 + "ef"
)  # a valid key that is not the one a series was sealed under


def armed(env, monkeypatch):
    """A verified mailbox whose link welcome was sent: (application, request, token, password)."""
    link_template(env)
    app, request = approved(env, monkeypatch)
    run_worker()
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    return app, request, token, env.stub.passwords_seen[-1]


def newest(request):
    return CredentialSetup.objects.filter(request=request).order_by("-series").first()


def path_of(token):
    return f"/setup/{token}/"


def reveal_post(token):
    return Client().post(path_of(token), {"action": "reveal"})


def open_items(app):
    return StaffItem.objects.filter(
        application=app, reason_code=credentials.ITEM_SETUP, status="open"
    )


def expiry_job(row):
    """The ledger row that closes this link at its expiry."""
    return PendingAction.objects.get(
        kind=credentials.SWEEP,
        idempotency_key=f"setup_expire:{row.public_id}:0",  # gitleaks:allow (a synthetic action reference)
    )


def sweep_expiry(row):
    """Past its expiry on the database clock, then the real expiry job."""
    CredentialSetup.objects.filter(pk=row.pk).update(
        expires_at=Now() - timedelta(seconds=1)
    )
    due_now(expiry_job(row))
    run_worker()


def expired(env, monkeypatch):
    """A link nobody opened that the expiry job closed: (application, request, token, password)."""
    app, request, token, password = armed(env, monkeypatch)
    sweep_expiry(newest(request))
    assert newest(request).state == "expired"
    return app, request, token, password


def command(*args):
    out = StringIO()
    call_command("provisioning_link_reissue", *args, stdout=out)
    return json.loads(out.getvalue()), out.getvalue()


def reissued_series(env, request, old_token, old_password):
    """After a reissue the worker round ran: a new series, a new password and a new token."""
    run_worker()
    row = newest(request)
    assert row.state == "invited" and row.mode == "one_time_link"
    assert sealed(row) is not None
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    password = env.stub.passwords_seen[-1]
    assert token != old_token and password != old_password
    assert (
        env.stub.mailboxes[("team.example.test", "ada.example")]["current_password"]
        == password
    )
    return token, password


# --- the expiry: a staff item, never a silent stall ------------------------------------------------------------------


def test_bbl145_an_unopened_link_expires_opens_one_staff_item_and_leaves_no_password_behind(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    assert sealed(row) is not None
    assert not open_items(app).exists()
    sweep_expiry(row)
    assert expiry_job(row).status == "done"
    row = the_series(request)
    assert row.state == "expired" and row.revealed_at is None
    assert sealed(row) is None  # the database destroyed it with the state change
    assert open_items(app).count() == 1  # exactly one, and the sweep opened no series
    assert setups(request) == [("one_time_link", "expired")]
    assert not PendingAction.objects.filter(
        kind=credentials.OTP_WELCOME, status="queued"
    ).exists()
    request.refresh_from_db()
    assert request.status == "setup_pending"
    assert app.events.filter(kind="provisioning_setup_expired").count() == 1
    # the old link opens nothing, and nobody holds the old password
    assert Client().get(path_of(token)).status_code == 404
    assert reveal_post(token).status_code == 404
    assert Application.objects.get(pk=app.pk).stage == "provisioning"


def test_bbl145_an_expiry_on_a_request_that_moved_on_opens_no_item(link, monkeypatch):
    app, request, token, password = armed(link, monkeypatch)
    core.set_status(request, "stopped")  # a stop that settled before the expiry job ran
    sweep_expiry(newest(request))
    assert newest(request).state == "expired"
    assert not open_items(app).exists()
    assert setups(request) == [("one_time_link", "expired")]


def test_bbl145_after_an_unopened_expiry_staff_can_reissue_and_the_series_after_it_has_a_new_password_and_token(
    link, monkeypatch
):
    """The planned delivery-history clause: `_arm_link` records the welcome as sent when it arms, which used to make an
    expired, never-opened link look delivered and refuse every reissue (`onboarding_credential_already_delivered`)."""
    app, request, token, password = expired(link, monkeypatch)
    assert credentials.delivery_history_problem(app) == ""
    credentials.reissue(request.pk, link.op1, "The member asked for a new link")
    new_token, new_password = reissued_series(link, request, token, password)
    assert setups(request) == [
        ("one_time_link", "expired"),
        ("one_time_link", "invited"),
    ]
    assert not open_items(app).exists()
    assert Client().get(path_of(token)).status_code == 404  # the old link stays dead
    page = reveal_post(new_token)
    assert page.status_code == 200 and new_password in page.content.decode()
    assert password not in page.content.decode()
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"


# --- the owner command -----------------------------------------------------------------------------------------------


def test_bbl145_the_owner_command_reissues_an_unopened_link_dry_run_first_and_a_second_apply_does_nothing(
    link, monkeypatch
):
    app, request, token, password = expired(link, monkeypatch)
    mails = len(mail.outbox)
    report, text = command()
    assert report == {
        "applied": False,
        "waiting_at_the_item": 1,
        "stale_links": 1,
        "outcomes": {"would_reissue": 1},
    }
    assert setups(request) == [("one_time_link", "expired")]  # a dry run writes nothing
    assert open_items(app).count() == 1
    with pytest.raises(CommandError):
        command("--apply")  # the owner's go is named, or nothing is written
    with pytest.raises(CommandError):
        command("--apply", "--approval-ref", "not a plain label!")
    assert setups(request) == [("one_time_link", "expired")]

    report, text = command("--apply", "--approval-ref", REF)
    assert report["outcomes"] == {"reissued": 1}
    assert (
        "example.test" not in text and str(app.reference) not in text
    )  # counts and codes only
    assert len(mail.outbox) == mails  # the command mails nothing: the worker does
    item = StaffItem.objects.get(application=app, reason_code=credentials.ITEM_SETUP)
    assert (
        item.status == "resolved" and item.resolution.resolution_code == "link_reissued"
    )
    assert (
        item.resolution.resolved_by == link_reissue.ACTOR
        and item.resolution.note == REF
    )
    done = app.events.get(kind="provisioning_link_reissued")
    assert (done.actor_ref, done.actor_type) == OWNER
    assert done.data == {
        "request": str(request.public_id),
        "series": 0,
        "code": "expired_unopened",
        "approval_ref": REF,
    }
    opened = app.events.get(kind="provisioning_setup_opened", data__series=1)
    assert (opened.actor_ref, opened.actor_type) == OWNER
    assert opened.data["mode"] == "one_time_link"

    new_token, new_password = reissued_series(link, request, token, password)
    assert setups(request) == [
        ("one_time_link", "expired"),
        ("one_time_link", "invited"),
    ]
    # a second apply is a no-op: the item is resolved and a round is live
    report, _ = command("--apply", "--approval-ref", REF)
    assert report["outcomes"] == {} and report["stale_links"] == 0
    named, _ = command("--apply", "--approval-ref", REF, "--case", app.reference)
    assert (
        named["outcomes"]
        == {
            "no_stale_link": 1
        }  # the newest series is the live new link and named["case"] == app.reference
    )
    assert (
        len(setups(request)) == 2
        and app.events.filter(kind="provisioning_link_reissued").count() == 1
    )
    # the member opens the new link: the old one is dead, and the case activates
    assert reveal_post(token).status_code == 404
    page = reveal_post(new_token)
    assert new_password in page.content.decode()
    from workflow.onboarding_continuation import ACTIVATE, scope_extra

    scope = scope_extra(app, ACTIVATE, str(request.public_id))
    assert scope["credential"] == {"setup": str(newest(request).public_id), "series": 1}
    assert credentials.delivery_history_problem(app)
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"


def test_bbl145_a_dry_run_never_reports_a_case_that_apply_would_refuse_and_writes_nothing(
    link, runtime_agent, monkeypatch, settings
):
    app, request, token, password = expired(link, monkeypatch)
    events = app.events.count()
    # an earlier accepted credential event the clause still counts: apply would refuse on the delivery history
    core.record(
        app,
        "provisioning_setup_completed",
        {"request": str(request.public_id)},
        "applicant",
        actor_type="applicant",
    )
    refused = "onboarding_credential_already_delivered"
    assert link_reissue.reissue_link(request.pk, apply=False) == refused
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF) == refused
    )
    report, _ = command()
    assert report["outcomes"] == {refused: 1}  # the owner's census says the same
    bob_settings(settings, ())
    census = dict(standing_backfill.sweep(dry_run=True))
    assert census[f"provisioning_link_reissue:{refused}"] == 1
    assert "provisioning_link_reissue:would_reissue" not in census
    # nothing was written by any of them: no event, no series, the item still open
    assert app.events.count() == events + 1
    assert setups(request) == [("one_time_link", "expired")]
    assert open_items(app).count() == 1
    assert not app.events.filter(kind="provisioning_link_reissued").exists()


def test_bbl145_a_dry_run_leaves_a_series_that_cannot_be_opened_as_it_was(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    settings.CATALYST_CUSTODY_WRAPPING_KEY = OTHER_WRAPPING
    assert reveal_post(token).status_code == 404
    assert link_reissue.reissue_link(request.pk, apply=False) == "would_reissue"
    row = newest(request)
    assert (
        row.state == "invited" and sealed(row) is not None
    )  # the supersede was rolled back
    assert not app.events.filter(kind="provisioning_link_reissued").exists()
    assert not app.events.filter(kind="provisioning_setup_superseded").exists()
    assert open_items(app).count() == 1 and len(setups(request)) == 1


def test_bbl145_a_reissue_is_bounded_by_the_series_limit(link, monkeypatch, settings):
    app, request, token, password = expired(link, monkeypatch)
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = (
        1  # the one expired series spent the bound
    )
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "series_limit_reached"
    )
    assert setups(request) == [("one_time_link", "expired")]
    assert open_items(app).count() == 1
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 2
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "reissued"
    )


@pytest.mark.parametrize("mode", ["set_your_own", "one_time_password"])
def test_bbl145_a_mode_other_than_the_link_mode_is_refused_so_no_password_is_ever_emailed(
    link, monkeypatch, settings, mode
):
    app, request, token, password = expired(link, monkeypatch)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = mode
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "credential_mode_not_link"
    )
    assert setups(request) == [("one_time_link", "expired")]


def test_bbl145_a_terminal_paused_or_identity_held_case_is_refused(link, monkeypatch):
    app, request, token, password = expired(link, monkeypatch)
    held = open_item(
        "identity_conflict", f"synthetic:{app.public_ref}", application=app
    )
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "held_staff_item_open"
    )
    StaffItem.objects.filter(pk=held.pk).update(status="resolved")
    Application.objects.filter(pk=app.pk).update(stage="withdrawn")
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "held_application_stopped"
    )
    Application.objects.filter(pk=app.pk).update(stage="active")
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "not_in_provisioning"
    )
    Application.objects.filter(pk=app.pk).update(stage="provisioning")
    AutomationPause.objects.create(  # last: a pause is only lifted by staff with a recorded event
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="t",
    )
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "held_paused"
    )
    assert setups(request) == [("one_time_link", "expired")]
    assert not app.events.filter(
        kind="provisioning_link_reissued"
    ).exists()  # nothing was written


def test_bbl145_a_request_that_is_not_stale_or_not_known_is_refused(link, monkeypatch):
    app, request, token, password = armed(
        link, monkeypatch
    )  # a live link: nothing is stale
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "no_stale_link"
    )
    assert link_reissue.reissue_link(0, apply=False) == "not_found"
    assert link_reissue.reissue_link(request.pk, apply=True) == "approval_ref_required"
    with pytest.raises(ValueError):
        link_reissue.reissue_link(
            request.pk,
            apply=True,
            approval_ref=REF,
            actor_ref="user:ada",
            actor_type="staff",
        )
    with pytest.raises(CommandError):
        command("--case", "CAT-NONE-0000")
    assert setups(request) == [("one_time_link", "invited")]


# --- a lost reveal: the owner, on the member's request -------------------------------------------------------------


def reveal_whose_response_was_lost(env, monkeypatch):
    """The reveal committed and activation was queued, but the member never saw the password; the activation ran and is
    blocked, so the case is still in provisioning with the series completed."""
    app, request, token, password = armed(env, monkeypatch)
    assert password in reveal_post(token).content.decode()
    PendingAction.objects.filter(kind=credentials.ACTIVATE).update(status="done")
    assert (
        newest(request).state == "completed" and newest(request).revealed_at is not None
    )
    request.refresh_from_db()
    assert request.status == "setup_complete"
    return app, request, token, password


def test_bbl145_a_lost_reveal_is_reissued_only_by_the_owner_on_a_named_case_with_an_approval_ref(
    link, monkeypatch
):
    app, request, token, password = reveal_whose_response_was_lost(link, monkeypatch)
    assert (
        credentials.delivery_history_problem(app) != ""
    )  # without the owner's record the guard still holds
    # not by staff, and not by Bob, who never decides a member's request
    with pytest.raises(services.Refused):
        credentials.reissue(request.pk, link.op1, "The member says they never saw it")
    assert (
        link_reissue.reissue_link(
            request.pk, apply=False, actor_ref=BOB[0], actor_type=BOB[1]
        )
        == "lost_reveal_needs_owner"
    )
    assert (
        link_reissue.reissue_link(
            request.pk,
            apply=True,
            approval_ref=REF,
            actor_ref=BOB[0],
            actor_type=BOB[1],
        )
        == "lost_reveal_needs_owner"
    )
    # another owner command's registered pair is not this command's own: it never decides a member's request here
    assert (
        link_reissue.reissue_link(
            request.pk,
            apply=True,
            approval_ref=REF,
            actor_ref="owner_command:provisioning_setup_resume",
            actor_type="system",
        )
        == "lost_reveal_needs_owner"
    )
    assert not app.events.filter(kind="provisioning_link_reissued").exists()
    assert (
        standing_backfill.link_reissue_candidates() == []
    )  # no item, never a sweep candidate
    # the sweep form of the command does not find it either
    report, _ = command("--apply", "--approval-ref", REF)
    assert report["stale_links"] == 0

    dry, _ = command("--case", app.reference)
    assert dry["outcomes"] == {"would_reissue": 1} and dry["applied"] is False
    assert [s for _, s in setups(request)] == ["completed"]
    with pytest.raises(CommandError):
        command(
            "--apply", "--case", app.reference
        )  # the approval reference is required
    assert not app.events.filter(kind="provisioning_link_reissued").exists()

    applied, _ = command("--apply", "--approval-ref", REF, "--case", app.reference)
    assert applied["outcomes"] == {"reissued": 1}
    done = app.events.get(kind="provisioning_link_reissued")
    assert (done.actor_ref, done.actor_type) == OWNER
    assert done.data["code"] == "lost_reveal" and done.data["approval_ref"] == REF
    request.refresh_from_db()
    assert request.status == "setup_pending"

    new_token, new_password = reissued_series(link, request, token, password)
    assert setups(request) == [
        ("one_time_link", "completed"),
        ("one_time_link", "invited"),
    ]
    # the new link is revealed and the member activates: the activation queued by the second reveal needs its own key
    page = reveal_post(new_token)
    assert (
        new_password in page.content.decode() and password not in page.content.decode()
    )
    keys = sorted(
        PendingAction.objects.filter(kind=credentials.ACTIVATE).values_list(
            "idempotency_key", flat=True
        )
    )
    assert len(keys) == 2 and len(set(keys)) == 2
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"


def test_bbl145_a_held_activation_also_blocks_a_lost_reveal_reissue(link, monkeypatch):
    app, request, token, password = armed(link, monkeypatch)
    assert password in reveal_post(token).content.decode()
    activation = PendingAction.objects.get(kind=credentials.ACTIVATE)
    for status in ("held", "queued"):
        PendingAction.objects.filter(pk=activation.pk).update(status=status)
        for apply in (False, True):
            assert (
                link_reissue.reissue_link(request.pk, apply=apply, approval_ref=REF)
                == "activation_in_flight"
            ), status
    PendingAction.objects.filter(pk=activation.pk).update(status="done")
    assert (
        link_reissue.reissue_link(
            request.pk, apply=False, approval_ref=REF, require_item=False
        )
        == "would_reissue"
    )
    assert setups(request) == [("one_time_link", "completed")]
    assert not app.events.filter(kind="provisioning_link_reissued").exists()


def test_bbl145_an_activation_in_flight_and_an_active_member_are_refused_for_a_lost_reveal(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    assert password in reveal_post(token).content.decode()
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "activation_in_flight"
    )  # the queued activation would otherwise find the request moved
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "not_in_provisioning"
    )  # an active member's lost password is the separate reset flow
    assert setups(request) == [("one_time_link", "completed")]


# --- a series that cannot be opened ----------------------------------------------------------------------------------


def test_bbl145_a_series_closed_because_its_password_cannot_be_opened_is_superseded_and_reissued(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        OTHER_WRAPPING  # the host's key changed after the link went out
    )
    assert reveal_post(token).status_code == 404
    assert (
        app.events.get(kind="provisioning_password_reveal_failed").data["code"]
        == "reveal_decrypt_failed"
    )
    assert open_items(app).count() == 1 and newest(request).state == "invited"
    assert standing_backfill.link_reissue_candidates() == [request.pk]

    report, _ = command("--apply", "--approval-ref", REF)
    assert report["outcomes"] == {"reissued": 1}
    old = the_series_at(request, 0)
    assert old.state == "superseded" and sealed(old) is None
    superseded = app.events.get(kind="provisioning_setup_superseded")
    assert superseded.data["code"] == "reveal_decrypt_failed"
    assert (superseded.actor_ref, superseded.actor_type) == OWNER
    new_token, new_password = reissued_series(
        link, request, token, password
    )  # sealed under the key now in force
    assert setups(request) == [
        ("one_time_link", "superseded"),
        ("one_time_link", "invited"),
    ]
    assert new_password in reveal_post(new_token).content.decode()


def the_series_at(request, series):
    return CredentialSetup.objects.get(request=request, series=series)


def test_bbl145_a_custody_key_that_is_unavailable_is_not_reissued_until_it_is_restored(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    good = settings.CATALYST_CUSTODY_WRAPPING_KEY
    settings.CATALYST_CUSTODY_WRAPPING_KEY = ""
    assert reveal_post(token).status_code == 404
    assert (
        app.events.get(kind="provisioning_password_reveal_failed").data["code"]
        == "reveal_key_unavailable"
    )
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "reveal_key_unavailable"
    )
    assert standing_backfill.link_reissue_candidates() == []
    assert newest(request).state == "invited" and sealed(newest(request)) is not None
    settings.CATALYST_CUSTODY_WRAPPING_KEY = good
    assert (
        password in reveal_post(token).content.decode()
    )  # the link still works once the key is back


# --- nothing else is relaxed -----------------------------------------------------------------------------------------


def test_bbl145_the_delivery_history_clause_admits_only_the_three_recoveries(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    # a live link with its sealed password is still a delivered credential
    assert (
        credentials.delivery_history_problem(app)
        == "onboarding_credential_already_delivered"
    )
    assert credentials.reissuable_link_series(app) == {}
    assert password in reveal_post(token).content.decode()
    PendingAction.objects.filter(kind=credentials.ACTIVATE).update(status="done")
    request.refresh_from_db()
    key = (str(request.public_id), 0)
    facts = {"request": key[0], "series": 0, "code": "lost_reveal", "approval_ref": REF}
    # an event written by anyone but the owner command, or without an approval reference, exempts nothing
    for (ref, actor_type), data in (
        (BOB, facts),
        (
            ("owner_command:provisioning_setup_resume", "system"),
            facts,
        ),  # another command's pair
        (("user:1", "staff"), facts),
        (OWNER, {**facts, "approval_ref": ""}),
        (
            OWNER,
            {key_: value for key_, value in facts.items() if key_ != "approval_ref"},
        ),
        (OWNER, {**facts, "code": "expired_unopened"}),
    ):
        core.record(app, "provisioning_link_reissued", data, ref, actor_type=actor_type)
        assert credentials.delivery_history_problem(app) != ""
        assert credentials.reissuable_link_series(app) == {}
    core.record(app, "provisioning_link_reissued", facts, OWNER[0], actor_type=OWNER[1])
    assert set(credentials.reissuable_link_series(app)) == {key}
    assert credentials.delivery_history_problem(app) == ""


# --- Bob: the fifth standing backfill --------------------------------------------------------------------------------


def bob_settings(settings, names):
    standing_backfill.reset_memory()
    settings.CATALYST_STANDING_BACKFILL_COMMANDS = names
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()


def test_bbl145_bob_runs_it_only_when_enabled_for_the_stale_link_item_as_the_registered_actor(
    link, runtime_agent, monkeypatch, settings
):
    app, request, token, password = expired(link, monkeypatch)
    assert "provisioning_link_reissue" in standing_backfill.COMMANDS
    assert len(standing_backfill.COMMANDS) == 5
    # off by default: nothing runs, and the census says what would
    bob_settings(settings, ())
    assert dict(standing_backfill.sweep()) == {"disabled": 1}
    assert (
        dict(standing_backfill.sweep(dry_run=True))[
            "provisioning_link_reissue:would_reissue"
        ]
        == 1
    )
    assert standing_backfill.waiting()["provisioning_link_reissue"] == 1
    # naming another command enables that one alone
    bob_settings(settings, ("correspondence_retrust",))
    standing_backfill.sweep()
    assert setups(request) == [("one_time_link", "expired")]
    # a fresh-password link, once enabled, as Bob
    bob_settings(settings, ("provisioning_link_reissue",))
    assert dict(standing_backfill.sweep()) == {"provisioning_link_reissue:reissued": 1}
    done = app.events.get(kind="provisioning_link_reissued")
    assert (done.actor_ref, done.actor_type) == BOB
    assert done.data["approval_ref"] == standing_backfill.STANDING_APPROVAL
    assert done.data["code"] == "expired_unopened"
    opened = app.events.get(kind="provisioning_setup_opened", data__series=1)
    assert (opened.actor_ref, opened.actor_type) == BOB
    item = StaffItem.objects.get(application=app, reason_code=credentials.ITEM_SETUP)
    assert (
        item.status == "resolved"
        and item.resolution.resolved_by == standing_backfill.ACTOR
    )
    assert standing_backfill.ran_recently()["provisioning_link_reissue"] == 1
    new_token, new_password = reissued_series(link, request, token, password)
    # nothing twice
    bob_settings(settings, ("provisioning_link_reissue",))
    assert not any(
        key.startswith("provisioning_link_reissue:")
        for key in standing_backfill.sweep()
    )
    assert len(setups(request)) == 2
    assert new_password in reveal_post(new_token).content.decode()


def test_bbl145_bob_leaves_every_request_that_is_not_a_stale_link_item_alone(
    link, runtime_agent, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    bob_settings(settings, ("provisioning_link_reissue",))
    core.item(
        credentials.ITEM_SETUP, request
    )  # an item about something else: the link is live
    assert standing_backfill.link_reissue_candidates() == []
    assert standing_backfill.sweep() == {}
    sweep_expiry(newest(request))  # now it is stale and the item is open
    assert standing_backfill.link_reissue_candidates() == [request.pk]
    StaffItem.objects.filter(
        application=app, reason_code=credentials.ITEM_SETUP
    ).update(status="resolved")
    assert (
        standing_backfill.link_reissue_candidates() == []
    )  # no open item, no candidate
    assert dict(standing_backfill.sweep()) == {}
    assert setups(request) == [("one_time_link", "expired")]


def test_bbl145_bob_is_refused_outside_the_link_mode_and_by_the_deny_list(
    link, runtime_agent, monkeypatch, settings
):
    app, request, token, password = expired(link, monkeypatch)
    bob_settings(settings, ("provisioning_link_reissue",))
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "set_your_own"
    assert dict(standing_backfill.sweep()) == {
        "provisioning_link_reissue:credential_mode_not_link": 1
    }
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    standing_backfill.reset_memory()
    settings.CATALYST_AGENT_DISABLED_ACTIONS = (standing_backfill.ACTION,)
    assert dict(standing_backfill.sweep()) == {"denied": 1}
    assert setups(request) == [("one_time_link", "expired")]


# --- health ----------------------------------------------------------------------------------------------------------


def test_bbl145_health_counts_outstanding_links_and_alerts_on_an_unopened_expiry(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    health = system_health.provisioning_health()
    assert (
        health["links_outstanding"] == 1
        and health["oldest_outstanding_link_age_seconds"] >= 0
    )
    assert (
        health["links_expired_unopened"] == 0
        and health["links_expired_still_sealed"] == 0
    )
    assert not [name for name in health["anomalies"] if name.startswith("link_")]
    sweep_expiry(newest(request))
    health = system_health.provisioning_health()
    assert (health["links_outstanding"], health["links_expired_unopened"]) == (0, 1)
    assert "link_expired_unopened" in health["anomalies"]
    credentials.reissue(request.pk, link.op1, "The member asked for a new link")
    run_worker()
    health = system_health.provisioning_health()
    assert (health["links_outstanding"], health["links_expired_unopened"]) == (
        1,
        0,
    )  # the alert clears
    assert "link_expired_unopened" not in health["anomalies"]
    for text in json.dumps(health), json.dumps(system_health.link_health()):
        assert token not in text and "example.test" not in text


def test_bbl145_health_alarms_on_an_expired_link_that_is_still_sealed_and_on_an_unavailable_key(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    row = the_series(request)
    # past its expiry but inside the grace: the job may simply not have run yet
    CredentialSetup.objects.filter(pk=row.pk).update(
        expires_at=Now() - timedelta(seconds=30)
    )
    assert system_health.link_health()["links_expired_still_sealed"] == 0
    grace = settings.CATALYST_HEALTH_PENDING_AGE_SECONDS
    CredentialSetup.objects.filter(pk=row.pk).update(
        expires_at=Now() - timedelta(seconds=grace + 60)
    )
    alarm = system_health.link_health()
    assert (
        alarm["links_expired_still_sealed"] == 1
        and alarm["oldest_sealed_overdue_seconds"] >= 60
    )
    assert (
        "link_expired_still_sealed" in system_health.provisioning_health()["anomalies"]
    )
    # the job runs: the database destroys the ciphertext and the alarm clears
    due_now(expiry_job(row))
    run_worker()
    assert sealed(the_series(request)) is None
    assert system_health.link_health()["links_expired_still_sealed"] == 0
    assert (
        "link_expired_still_sealed"
        not in system_health.provisioning_health()["anomalies"]
    )


def test_bbl145_health_alarms_on_a_live_link_whose_custody_key_is_unavailable(
    link, monkeypatch, settings
):
    app, request, token, password = armed(link, monkeypatch)
    settings.CATALYST_CUSTODY_WRAPPING_KEY = ""
    assert reveal_post(token).status_code == 404
    health = system_health.provisioning_health()
    assert health["links_reveal_key_unavailable"] == 1
    assert "link_reveal_key_unavailable" in health["anomalies"]


def test_bbl145_the_partial_index_covers_only_sealed_rows(db):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'setup_sealed_expiry_idx'"
        )
        definition = cursor.fetchone()[0]
    assert (
        "(expires_at)" in definition and "reveal_ciphertext IS NOT NULL" in definition
    )


# --- the staff screen ------------------------------------------------------------------------------------------------


def test_bbl145_the_staff_screen_shows_sent_opened_and_viewed_and_never_the_link_or_the_password(
    link, monkeypatch
):
    app, request, token, password = armed(link, monkeypatch)
    staff_client = Client()
    staff_client.force_login(link.op1)
    address = reverse("provisioning_staff:provisioning", args=[app.public_ref])

    def page():
        response = staff_client.get(address)
        assert response.status_code == 200
        return response.content.decode()

    text = page()
    assert "link sent; not opened; password not viewed" in text
    Client().get(path_of(token))  # the member opens the page
    assert "link sent; link opened; password not viewed" in page()
    assert password in reveal_post(token).content.decode()
    text = page()
    assert "link sent; link opened; password viewed" in text
    for secret in (token, password, path_of(token), "/setup/"):
        assert secret not in text
    assert "Show my password" not in text


def test_bbl145_the_staff_screen_says_an_unopened_link_expired(link, monkeypatch):
    app, request, token, password = expired(link, monkeypatch)
    staff_client = Client()
    staff_client.force_login(link.op1)
    response = staff_client.get(
        reverse("provisioning_staff:provisioning", args=[app.public_ref])
    )
    text = response.content.decode()
    assert "link sent; password not viewed; the link expired" in text
    assert token not in text and password not in text
    assert "the password link needs staff: send a new one" in text


def test_bbl145_a_request_with_a_stop_requested_is_refused(link, monkeypatch):
    app, request, token, password = expired(link, monkeypatch)
    ProvisioningRequest.objects.filter(pk=request.pk).update(stop_requested_at=Now())
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "held_stop_requested"
    )
    assert setups(request) == [("one_time_link", "expired")]


# --- 9kg.118: a round cancelled only because no link welcome was approved reopens once one is ------------------------


def cancelled_for_no_template(env, monkeypatch):
    """The production finding: link mode, no approved link welcome, so the welcome round cancelled the series before any
    provider call and opened one staff item: (application, request)."""
    app, request = approved(env, monkeypatch)
    run_worker()
    assert setups(request) == [("one_time_link", "cancelled")]
    assert newest(request).set_attempts == 0
    assert open_items(app).count() == 1
    assert (
        app.events.filter(
            kind="provisioning_welcome_password_refused",
            data__reason="no_approved_link_welcome_template",
        ).count()
        == 1
    )
    return app, request


def test_9kg118_bob_reopens_a_round_cancelled_for_want_of_a_link_welcome_once_it_is_approved_and_only_once(
    link, runtime_agent, monkeypatch, settings
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    assert link_reissue.stale_kind(request) == "template_missing"
    assert standing_backfill.link_reissue_candidates() == [request.pk]
    assert standing_backfill.waiting()["provisioning_link_reissue"] == 1
    assert (
        link_reissue.TEMPLATE_NOT_APPROVED in standing_backfill.TRANSIENT
    )  # the held code is looked at again every sweep
    bob_settings(settings, ("provisioning_link_reissue",))
    before = app.events.count()
    # No approved link welcome: held, nothing written, and not remembered for the refusal backoff, so the same answer
    # comes on the next sweep without a reset in between.
    for _ in range(2):
        assert dict(standing_backfill.sweep()) == {
            "provisioning_link_reissue:link_template_not_approved": 1
        }
    assert (
        dict(standing_backfill.sweep(dry_run=True))[
            "provisioning_link_reissue:link_template_not_approved"
        ]
        == 1
    )
    assert setups(request) == [("one_time_link", "cancelled")]
    assert open_items(app).count() == 1 and app.events.count() == before
    password_template(
        link
    )  # an approved password welcome never stands in for the link welcome
    assert dict(standing_backfill.sweep()) == {
        "provisioning_link_reissue:link_template_not_approved": 1
    }
    assert setups(request) == [("one_time_link", "cancelled")]
    link_template(link)  # the owner approves the link welcome
    mails = len(mail.outbox)
    assert dict(standing_backfill.sweep()) == {"provisioning_link_reissue:reissued": 1}
    assert setups(request) == [
        ("one_time_link", "cancelled"),
        ("one_time_link", "invitation_pending"),
    ]
    done = app.events.get(kind="provisioning_link_reissued")
    assert (done.actor_ref, done.actor_type) == BOB
    assert done.data == {
        "request": str(request.public_id),
        "series": 0,
        "code": "template_missing",
        "approval_ref": standing_backfill.STANDING_APPROVAL,
    }
    opened = app.events.get(kind="provisioning_setup_opened", data__series=1)
    assert (opened.actor_ref, opened.actor_type) == BOB
    item = StaffItem.objects.get(application=app, reason_code=credentials.ITEM_SETUP)
    assert (
        item.status == "resolved"
        and item.resolution.resolution_code == "link_reissued"
        and item.resolution.resolved_by == standing_backfill.ACTOR
    )
    assert len(mail.outbox) == mails  # the sweep mails nothing: the worker round does
    # the worker round now runs as for any link: a new password, a new link, one welcome
    run_worker()
    assert setups(request) == [
        ("one_time_link", "cancelled"),
        ("one_time_link", "invited"),
    ]
    assert len(mail.outbox) == mails + 1
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    assert (
        link.stub.mailboxes[("team.example.test", "ada.example")]["current_password"]
        == link.stub.passwords_seen[-1]
    )
    assert link.stub.passwords_seen[-1] in reveal_post(token).content.decode()
    # nothing twice
    bob_settings(settings, ("provisioning_link_reissue",))
    assert not any(
        key.startswith("provisioning_link_reissue:")
        for key in standing_backfill.sweep()
    )
    assert len(setups(request)) == 2
    assert app.events.filter(kind="provisioning_link_reissued").count() == 1


def test_9kg118_the_owner_command_reports_it_held_then_dry_runs_then_reissues_and_a_second_apply_does_nothing(
    link, monkeypatch
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    held = {
        "applied": False,
        "waiting_at_the_item": 1,
        "stale_links": 1,
        "outcomes": {"link_template_not_approved": 1},
    }
    before = app.events.count()
    report, _ = command()
    assert report == held
    report, _ = command("--apply", "--approval-ref", REF)
    assert report == {**held, "applied": True}
    assert (
        setups(request) == [("one_time_link", "cancelled")]
        and app.events.count() == before
    )  # a held code writes nothing, even on --apply
    named, _ = command("--case", app.reference)
    assert named["outcomes"] == {"link_template_not_approved": 1}
    link_template(link)
    report, text = command()
    assert report["outcomes"] == {"would_reissue": 1}
    assert (
        setups(request) == [("one_time_link", "cancelled")]
        and app.events.count() == before
        and open_items(app).count() == 1
    )  # the dry run wrote nothing
    report, text = command("--apply", "--approval-ref", REF)
    assert report["outcomes"] == {"reissued": 1}
    assert "example.test" not in text and str(app.reference) not in text
    done = app.events.get(kind="provisioning_link_reissued")
    assert (done.actor_ref, done.actor_type) == OWNER
    assert done.data["code"] == "template_missing" and done.data["approval_ref"] == REF
    assert open_items(app).count() == 0
    run_worker()
    assert setups(request) == [
        ("one_time_link", "cancelled"),
        ("one_time_link", "invited"),
    ]
    report, _ = command("--apply", "--approval-ref", REF)
    assert report["outcomes"] == {} and report["stale_links"] == 0
    assert len(setups(request)) == 2


def test_9kg118_a_series_cancelled_for_any_other_reason_or_after_a_set_attempt_is_not_a_candidate(
    link, runtime_agent, monkeypatch, settings
):
    # another reason: an approved link welcome that cannot carry the link
    link_template(link, variables=("display_name", "mailbox_address"))
    app, request = approved(link, monkeypatch)
    run_worker()
    assert setups(request) == [("one_time_link", "cancelled")]
    assert app.events.filter(
        kind="provisioning_welcome_password_refused",
        data__reason="welcome_template_lacks_link",
    ).exists()
    assert link_reissue.stale_kind(request) == ""
    link_template(link)  # even with a good template, that reason is staff's
    assert link_reissue.candidate_ids([str(request.public_id)]) == []
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "no_stale_link"
    )
    bob_settings(settings, ("provisioning_link_reissue",))
    assert not any(
        key.startswith("provisioning_link_reissue:")
        for key in standing_backfill.sweep()
    )
    assert setups(request) == [("one_time_link", "cancelled")]


def test_9kg118_a_cancelled_series_that_reached_the_mail_host_is_not_a_candidate(
    link, monkeypatch
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    row = newest(request)
    link_template(link)
    assert link_reissue.stale_kind(request) == "template_missing"
    CredentialSetup.objects.filter(pk=row.pk).update(set_attempts=1)
    assert link_reissue.stale_kind(request) == ""  # a counted round is a delivery
    assert credentials.delivery_history_problem(app) == "onboarding_delivery_unresolved"
    CredentialSetup.objects.filter(pk=row.pk).update(
        set_attempts=0, set_started_at=Now()
    )
    assert link_reissue.stale_kind(request) == ""
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "no_stale_link"
    )
    assert setups(request) == [("one_time_link", "cancelled")]


def test_9kg118_the_delivery_history_clause_needs_no_exemption_for_a_series_that_never_left(
    link, monkeypatch
):
    """Why `reissuable_link_series` has no fourth clause: a series cancelled before any provider call has no token, no
    counted round and a state `delivery_history_problem` never counts, so it already lets the reissue through."""
    app, request = cancelled_for_no_template(link, monkeypatch)
    assert credentials.reissuable_link_series(app) == {}
    assert credentials.delivery_history_problem(app) == ""
    assert newest(request).token_sha256 == ""


def test_9kg118_the_holds_the_series_bound_and_the_delivery_history_still_apply(
    link, monkeypatch, settings
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    link_template(link)
    before = app.events.count()

    def refused(code):
        assert (
            link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF) == code
        )
        assert (
            setups(request) == [("one_time_link", "cancelled")]
            and app.events.count() == before
            and open_items(app).count() == 1
        )

    # 9kg.125: the cancelled series was never delivered and is not counted, so a bound of one no longer stops it; a bound
    # of zero does (the test only proves the bound can still fire here).
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 0
    refused("series_limit_reached")
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 3
    # a welcome already accepted for this case (any series) is a delivered credential: never replayed
    core.record(
        app,
        "provisioning_welcome_password_sent",
        {"request": str(request.public_id), "series": 7},
        "t",
    )
    before = app.events.count()
    refused("onboarding_credential_already_delivered")
    # an identity hold or an automation pause stops it first
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="t",
    )
    refused("held_paused")


# --- 9kg.118, the reviews' negative cases ------------------------------------------------------------------------------


def test_9kg118_a_new_round_cancelled_again_for_another_reason_is_not_reissued_again(
    link, runtime_agent, monkeypatch, settings
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    link_template(link)
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "reissued"
    )
    # before the worker runs the new round, the approved welcome becomes one that cannot carry the link
    link_template(link, variables=("display_name", "mailbox_address"))
    run_worker()
    assert setups(request) == [
        ("one_time_link", "cancelled"),
        ("one_time_link", "cancelled"),
    ]
    assert app.events.filter(
        kind="provisioning_welcome_password_refused",
        data__series=1,
        data__reason="welcome_template_lacks_link",
    ).exists()
    assert open_items(app).count() == 1  # the worker opened the staff item again
    # series 1 is not series 0's recovery: its own refusal is for another reason, so there is no loop
    assert link_reissue.stale_kind(request) == ""
    assert link_reissue.candidate_ids([str(request.public_id)]) == []
    link_template(link)
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "no_stale_link"
    )
    bob_settings(settings, ("provisioning_link_reissue",))
    assert not any(
        key.startswith("provisioning_link_reissue:")
        for key in standing_backfill.sweep()
    )
    assert len(setups(request)) == 2


def test_9kg118_another_requests_or_another_series_refusal_and_a_token_make_no_candidate(
    link, monkeypatch
):
    link_template(link, variables=("display_name", "mailbox_address"))
    app, request = approved(link, monkeypatch)
    run_worker()
    assert setups(request) == [
        ("one_time_link", "cancelled")
    ]  # cancelled for another reason
    link_template(link)
    row = newest(request)
    reason = "no_approved_link_welcome_template"
    mine = {"request": str(request.public_id), "series": row.series, "reason": reason}
    for facts in (
        {**mine, "request": "00000000-0000-0000-0000-000000000118"},  # another request
        {**mine, "series": row.series + 5},  # another series of this request
    ):
        core.record(app, "provisioning_welcome_password_refused", facts, "t")
        assert link_reissue.stale_kind(request) == ""
        assert link_reissue.candidate_ids([str(request.public_id)]) == []
    # control: the refusal that is this series' own makes it a candidate ...
    core.record(app, "provisioning_welcome_password_refused", mine, "t")
    assert link_reissue.stale_kind(request) == "template_missing"
    # ... unless the series carries a token: that round reached the sealing step
    CredentialSetup.objects.filter(pk=row.pk).update(token_sha256="ab" * 32)
    assert link_reissue.stale_kind(request) == ""
    assert link_reissue.candidate_ids([str(request.public_id)]) == []
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "no_stale_link"
    )
    assert len(setups(request)) == 1


def newer_template_missing_series(app, request):
    """A newest series (1) cancelled for want of a template, with its own refusal event: what series 0 left is older."""
    first = newest(request)
    second = CredentialSetup.objects.create(
        request=request, series=1, recipient=first.recipient, mode="one_time_link"
    )
    CredentialSetup.objects.filter(pk=second.pk).update(state="cancelled")
    core.record(
        app,
        "provisioning_welcome_password_refused",
        {
            "request": str(request.public_id),
            "series": 1,
            "reason": "no_approved_link_welcome_template",
        },
        "t",
    )
    return first, second


def test_9kg118_an_older_series_that_carries_a_token_still_blocks_a_newer_template_missing_one(
    link, monkeypatch
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    first, _ = newer_template_missing_series(app, request)
    CredentialSetup.objects.filter(pk=first.pk).update(token_sha256="cd" * 32)
    link_template(link)
    assert link_reissue.stale_kind(request) == "template_missing"
    for apply in (False, True):
        assert (
            link_reissue.reissue_link(request.pk, apply=apply, approval_ref=REF)
            == "onboarding_delivery_unresolved"
        )
    assert (
        len(setups(request)) == 2
        and not app.events.filter(kind="provisioning_link_reissued").exists()
    )


def test_9kg118_an_older_series_that_was_delivered_still_blocks_a_newer_template_missing_one(
    link, monkeypatch
):
    app, request, token, password = armed(
        link, monkeypatch
    )  # series 0: link mailed, token minted
    assert app.events.filter(
        kind="provisioning_welcome_password_sent", data__series=0
    ).exists()
    CredentialSetup.objects.filter(pk=newest(request).pk).update(state="superseded")
    core.set_status(request, "setup_pending")
    core.item(credentials.ITEM_SETUP, request)
    newer_template_missing_series(app, request)
    link_template(link)
    assert link_reissue.stale_kind(request) == "template_missing"
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "onboarding_credential_already_delivered"
    )
    assert (
        len(setups(request)) == 2
        and not app.events.filter(kind="provisioning_link_reissued").exists()
    )


def test_9kg118_a_request_not_awaiting_setup_and_an_active_member_are_refused(
    link, monkeypatch
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    link_template(link)
    core.set_status(request, "setup_complete")
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "not_awaiting_setup"
    )
    core.set_status(request, "setup_pending")
    Application.objects.filter(pk=app.pk).update(stage="active")
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "not_in_provisioning"
    )
    Application.objects.filter(pk=app.pk).update(stage="provisioning")
    assert setups(request) == [("one_time_link", "cancelled")]
    assert not app.events.filter(kind="provisioning_link_reissued").exists()
    # control: with the case back as it was, the same call reissues
    assert (
        link_reissue.reissue_link(request.pk, apply=True, approval_ref=REF)
        == "reissued"
    )


# --- 9kg.125: the automatic bound counts only the rounds that may have reached the member ---------------------------------


def add_round(app, request, series, *, mode, state, token="", events=()):
    """A synthetic earlier series with its own events: (kind, extra data) pairs recorded for this request and series."""
    row = CredentialSetup.objects.create(
        request=request, series=series, recipient=newest(request).recipient, mode=mode
    )
    CredentialSetup.objects.filter(pk=row.pk).update(
        state=state,
        token_sha256=token,
        set_attempts=1 if mode != "one_time_link" else 0,
    )
    for kind, extra in events:
        core.record(
            app,
            kind,
            {"request": str(request.public_id), "series": series, **extra},
            "t",
        )
    return row


def outage_events(code=OUTAGE):
    return [("provisioning_setup_superseded", {"code": code})]


def production_history(app, request, odd=None):
    """What production held: series 0 is the real round cancelled for want of a template; series 1 to 3 are one-time
    password rounds the login-host outage superseded (each with its own event, nothing sent); series 4 is a link round
    cancelled before any provider call for the missing template. `odd` replaces series 2 with a round the record does not
    prove undelivered."""
    for series in (1, 2, 3):
        kwargs = {"events": outage_events()}
        if series == 2 and odd == "no_event":
            kwargs = {"events": []}
        if series == 2 and odd == "sent":
            kwargs["events"] = outage_events() + [
                ("provisioning_welcome_password_sent", {})
            ]
        if series == 2 and odd in ("invited", "completed_event"):
            kind = {
                "invited": "provisioning_setup_invited",
                "completed_event": "provisioning_setup_completed",
            }[odd]
            kwargs["events"] = outage_events() + [(kind, {})]
        if series == 2 and odd == "token":
            kwargs["token"] = "ab" * 32
        if series == 2 and odd == "decrypt":
            kwargs["events"] = outage_events(credentials.DECRYPT_FAILED)
        if series == 2 and odd == "operator":
            kwargs["events"] = outage_events("operator_reissue_before_dispatch")
        if series == 2 and odd == "mixed":
            kwargs["events"] = outage_events() + outage_events("set_timed_out")
        if series == 2 and odd == "other_series":
            kwargs["events"] = [
                ("provisioning_setup_superseded", {"code": OUTAGE, "series": 9})
            ]  # an event of another series is not this series' own
        if series == 2 and odd == "cancelled":
            kwargs["state"] = "cancelled"
        state = kwargs.pop("state", "superseded")
        add_round(
            app,
            request,
            series,
            mode="one_time_password",
            state=state,
            **kwargs,
        )
    add_round(app, request, 4, mode="one_time_link", state="cancelled")
    core.record(
        app,
        "provisioning_welcome_password_refused",
        {
            "request": str(request.public_id),
            "series": 4,
            "reason": "no_approved_link_welcome_template",
        },
        "t",
    )
    assert link_reissue.stale_kind(request) == "template_missing"


def reissue_by_owner(request, *, apply=True):
    return link_reissue.reissue_link(request.pk, apply=apply, approval_ref=REF)


def test_9kg125_outage_rounds_and_a_template_cancellation_do_not_use_the_bound_for_the_owner_command(
    link, monkeypatch, settings
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    production_history(app, request)
    link_template(link)
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 3
    assert request.setups.count() == 5 and credentials.counted_series(request) == 0
    assert reissue_by_owner(request, apply=False) == "would_reissue"
    assert request.setups.count() == 5  # the dry run wrote nothing
    assert reissue_by_owner(request) == "reissued"
    assert request.setups.count() == 6
    assert (
        reissue_by_owner(request) == "no_stale_link"
    )  # the newest series is the new round now


def test_9kg125_outage_rounds_and_a_template_cancellation_do_not_use_the_bound_for_bob(
    link, runtime_agent, monkeypatch, settings
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    production_history(app, request)
    link_template(link)
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 3
    bob_settings(settings, ("provisioning_link_reissue",))
    assert dict(standing_backfill.sweep()) == {"provisioning_link_reissue:reissued": 1}
    assert request.setups.count() == 6
    done = app.events.get(kind="provisioning_link_reissued")
    assert (done.actor_ref, done.actor_type) == BOB and done.data["series"] == 4
    assert not any(
        key.startswith("provisioning_link_reissue:")
        for key in standing_backfill.sweep()
    )  # nothing twice


@pytest.mark.parametrize(
    "odd",
    [
        "no_event",
        "sent",
        "invited",
        "completed_event",
        "token",
        "decrypt",
        "operator",
        "mixed",
        "other_series",
        "cancelled",
    ],
)
def test_9kg125_a_round_the_record_does_not_prove_undelivered_counts(
    link, monkeypatch, settings, odd
):
    app, request = cancelled_for_no_template(link, monkeypatch)
    production_history(app, request, odd=odd)
    link_template(link)
    assert credentials.counted_series(request) == 1
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 1  # the counted total reaches the bound
    before = app.events.count()
    for apply in (False, True):
        assert reissue_by_owner(request, apply=apply) == "series_limit_reached"
    assert request.setups.count() == 5 and app.events.count() == before
    assert open_items(app).count() == 1
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = (
        2  # one counted round is within a bound of two
    )
    assert reissue_by_owner(request, apply=False) != "series_limit_reached"


def test_9kg125_the_same_history_with_every_round_proved_undelivered_passes_the_bound_of_one(
    link, monkeypatch, settings
):
    """The control for the test above: nothing but the odd round differs."""
    app, request = cancelled_for_no_template(link, monkeypatch)
    production_history(app, request)
    link_template(link)
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 1
    assert reissue_by_owner(request) == "reissued"


def test_9kg125_bob_stops_at_the_bound_once_delivered_rounds_reach_it(
    link, runtime_agent, monkeypatch, settings
):
    """Every round Bob opens that sends a welcome counts afterwards, so repeated reissues stop at the bound."""
    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 2
    bob_settings(settings, ("provisioning_link_reissue",))
    app, request, token, password = expired(link, monkeypatch)  # delivered round 1
    assert credentials.counted_series(request) == 1
    assert dict(standing_backfill.sweep()) == {"provisioning_link_reissue:reissued": 1}
    run_worker()  # a welcome goes out for round 2
    assert newest(request).state == "invited"
    sweep_expiry(newest(request))  # nobody opened it either
    assert credentials.counted_series(request) == 2
    assert request.setups.count() == 2 and open_items(app).count() == 1
    for _ in range(3):
        bob_settings(settings, ("provisioning_link_reissue",))
        assert dict(standing_backfill.sweep()) == {
            "provisioning_link_reissue:series_limit_reached": 1
        }
    assert reissue_by_owner(request) == "series_limit_reached"
    assert request.setups.count() == 2 and open_items(app).count() == 1


@pytest.mark.parametrize("staff_opened", [False, True])
def test_bbl145_activation_binds_only_the_proven_replacement(
    link, runtime_agent, monkeypatch, settings, staff_opened
):
    from workflow.onboarding_continuation import ACTIVATE, scope_extra

    app, request = cancelled_for_no_template(link, monkeypatch)
    link_template(link)
    bob_settings(settings, ("provisioning_link_reissue",))
    if staff_opened:
        credentials.reissue(request.pk, link.op1, "Template is now approved")
    else:
        assert dict(standing_backfill.sweep()) == {
            "provisioning_link_reissue:reissued": 1
        }
    run_worker()
    sweep_expiry(newest(request))
    assert dict(standing_backfill.sweep()) == {"provisioning_link_reissue:reissued": 1}
    run_worker()
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    ref = str(request.public_id)
    assert scope_extra(app, ACTIVATE, ref)["history"] is None
    assert reveal_post(token).status_code == 200
    assert scope_extra(app, ACTIVATE, ref)["credential"] == {
        "setup": str(newest(request).public_id),
        "series": 2,
    }
    from workflow.onboarding_continuation import WELCOME, _credential

    with pytest.raises(ValueError):
        _credential(request, WELCOME)
    from provisioning import credential_history as history

    rows = sorted(credentials._setup_rows(app), key=lambda row: row["series"])
    events = list(
        app.events.filter(
            kind__in=(*history.KINDS, "provisioning_password_revealed")
        ).values_list("kind", "data", "actor_type", "actor_ref")
    )
    current = newest(request)
    assert credentials._replacement_receipts(request, current, rows, events)
    for index, (kind, data, actor_type, actor) in enumerate(events):
        remaining = events[:index] + events[index + 1 :]
        assert not credentials._replacement_receipts(request, current, rows, remaining)
        for invalid in (
            (kind, {**data, "series": 99}, actor_type, actor),
            (kind, {**data, "request": "other"}, actor_type, actor),
        ):
            assert not credentials._replacement_receipts(
                request, current, rows, [*remaining, invalid]
            )
        if kind == history.REISSUED:
            for invalid in (
                (kind, data, actor_type, "unrecognized"),
                (
                    kind,
                    {**data, "approval_ref": "not valid"},
                    "system",
                    history.LINK_REISSUE_ACTOR,
                ),
            ):
                assert not credentials._replacement_receipts(
                    request, current, rows, [*remaining, invalid]
                )
    for overrides in (
        {"revealed": True},
        {"state": "superseded"},
        {"state": "invitation_uncertain"},
    ):
        changed = [rows[0], {**rows[1], **overrides}, rows[2]]
        assert not credentials._replacement_receipts(request, current, changed, events)
    if staff_opened:
        from django.db import transaction

        assert credentials._staff_reopened_link(request, 0)
        with transaction.atomic():
            core.record(
                app,
                "provisioning_setup_opened",
                {"request": ref, "series": 1, "mode": "one_time_link"},
                "user:42",
            )
            assert not credentials._staff_reopened_link(request, 0)
            transaction.set_rollback(True)
        with transaction.atomic():
            core.record(
                app,
                "provisioning_setup_opened",
                {"request": ref, "series": 9, "mode": "one_time_link"},
                "user:42",
            )
            core.record(
                app,
                "staff_item_resolved",
                {
                    "reason": credentials.ITEM_SETUP,
                    "resolution": "reissued",
                    "item": "other",
                },
                "user:42",
                actor_type="staff",
            )
            assert not credentials._staff_reopened_link(request, 8)
            transaction.set_rollback(True)
    # A second recorded delivery cannot be explained away by the replacement.
    core.record(
        app,
        "provisioning_welcome_password_sent",
        {"request": ref, "series": 2, "delivery": "link", "armed": True},
        "synthetic",
    )
    assert scope_extra(app, ACTIVATE, ref)["history"] is None


# --- bbl.25.32: activation after a staff reissue of an expired link -----------------------------------------------


def staff_history(env, monkeypatch, opening="staff"):
    """Two unopened expiries reissued by the supervised command, a third reissued from the screen, then opened by
    the member: (application, request). `opening` varies how the third round was opened."""
    app, request, token, password = expired(env, monkeypatch)
    for _ in range(2):
        report, _ = command("--apply", "--approval-ref", REF)
        assert report["outcomes"] == {"reissued": 1}
        token, password = reissued_series(env, request, token, password)
        sweep_expiry(newest(request))
    if opening == "item_closed_first":
        for item in open_items(app):
            # The same user and resolution as the screen's, in a transaction of its own.
            resolve_item(item, code="reissued", actor_ref=f"user:{env.op1.pk}")
    if opening == "not_a_staff_user":
        with transaction.atomic():
            _, locked = core.lock(request.application_id, request.pk)
            assert credentials.open_setup(locked, "system:synthetic")
            for item in open_items(app):
                resolve_item(item, code="reissued", actor_ref="system:synthetic")
    else:
        credentials.reissue(request.pk, env.op1, "The member asked for a new link")
    token, password = reissued_series(env, request, token, password)
    assert reveal_post(token).status_code == 200
    assert [r["series"] for r in credentials._setup_rows(app)] == [0, 1, 2, 3]
    return app, request


def proven(request):
    return credentials.proven_link_replacement(request, newest(request))


def test_bbl25_32_a_screen_reissue_of_an_expired_link_is_proven_and_activates(
    link, runtime_agent, monkeypatch, settings
):
    from workflow import onboarding_guard
    from workflow.onboarding_continuation import ACTIVATE, scope_extra

    app, request = staff_history(link, monkeypatch)
    # V2's records answer the history check from here, as in production.
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-03-31"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = REF
    monkeypatch.setattr(onboarding_guard, "_isolated_recipient", lambda aliases: False)
    assert app.events.filter(kind="provisioning_link_reissued").count() == 2
    assert proven(request)
    assert scope_extra(app, ACTIVATE, str(request.public_id))["credential"] == {
        "setup": str(newest(request).public_id),
        "series": 3,
    }
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"


@pytest.mark.parametrize("opening", ["item_closed_first", "not_a_staff_user"])
def test_bbl25_32_an_opening_without_the_staff_evidence_proves_nothing(
    link, runtime_agent, monkeypatch, opening
):
    app, request = staff_history(link, monkeypatch, opening)
    assert not proven(request)


@pytest.mark.parametrize(
    "tamper", ["second_opening", "other_recipient", "revealed", "unmatched_event"]
)
def test_bbl25_32_a_history_that_does_not_add_up_is_still_refused(
    link, runtime_agent, monkeypatch, tamper
):
    app, request = staff_history(link, monkeypatch)
    ref = str(request.public_id)
    assert proven(request)
    if tamper == "second_opening":
        core.record(
            app,
            "provisioning_setup_opened",
            {"request": ref, "series": 3, "mode": "one_time_link"},
            f"user:{link.op1.pk}",
        )
    elif tamper == "unmatched_event":
        core.record(
            app,
            "provisioning_setup_expired",
            {"request": ref, "series": 2},
            "synthetic",
        )
    else:
        real = credentials._setup_rows
        earlier = request.setups.in_bulk()
        if tamper == "revealed":
            monkeypatch.setattr(
                credentials,
                "_setup_rows",
                lambda application: [
                    {**row, "revealed": row["revealed"] or row["series"] == 2}
                    for row in real(application)
                ],
            )
        else:
            row = request.setups.get(series=2)
            row.recipient = "someone.else@example.test"
            earlier[row.pk] = row
            manager = type(request.setups)
            monkeypatch.setattr(manager, "in_bulk", lambda self, ids: earlier)
    assert not proven(request)


# --- bbl.25.35: activation after the login-host outage closed the first round ----------------------------------------


def login_check_fails(monkeypatch, failures=1, code="imap_unreachable"):
    """The next `failures` login checks cannot reach the mail host; the real check answers after that."""
    from provisioning import password_welcome
    from provisioning.adapter import AdapterError

    real = password_welcome.mxroute.login_check
    left = [failures]

    def unreachable_at_first(address, password):
        if left[0]:
            left[0] -= 1
            raise AdapterError(code, sent=False)
        return real(address, password)

    monkeypatch.setattr(password_welcome.mxroute, "login_check", unreachable_at_first)


def outage_then_opened(env, monkeypatch, failures=1, code="imap_unreachable"):
    """The login check could not reach the mail host `failures` times, so the welcome step closed each of those rounds
    (nothing sent, no link made) and opened the next one by itself; the member opened the link of the last round:
    (application, request)."""
    login_check_fails(monkeypatch, failures, code)
    link_template(env)
    app, request = approved(env, monkeypatch)
    run_worker()
    assert [(row["series"], row["state"]) for row in credentials._setup_rows(app)] == [
        (series, "superseded") for series in range(failures)
    ] + [(failures, "invited")]
    assert all(
        credentials._ended_only_by_login_outage(request, row)
        == (code == "imap_unreachable")
        for row in request.setups.filter(state="superseded")
    )
    assert len(LINK_URL.findall("".join(m.body for m in mail.outbox))) == 1
    assert (
        reveal_post(LINK_URL.search(mail.outbox[-1].body).group(1)).status_code == 200
    )
    return app, request


@pytest.mark.parametrize("failures", [1, 2])
def test_bbl25_35_a_round_closed_only_by_the_login_outage_is_proven_and_activates(
    link, runtime_agent, monkeypatch, settings, failures
):
    from workflow import onboarding_guard
    from workflow.onboarding_continuation import ACTIVATE, scope_extra

    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 3
    app, request = outage_then_opened(link, monkeypatch, failures)
    # V2's records answer the history check from here, as in production.
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-03-31"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = REF
    monkeypatch.setattr(onboarding_guard, "_isolated_recipient", lambda aliases: False)
    assert not app.events.filter(kind="provisioning_link_reissued").exists()
    assert proven(request)
    assert scope_extra(app, ACTIVATE, str(request.public_id))["credential"] == {
        "setup": str(newest(request).public_id),
        "series": failures,
    }
    run_worker()
    assert Application.objects.get(pk=app.pk).stage == "active"


@pytest.mark.parametrize(
    "tamper",
    [
        "sent",
        "invited",
        "token",
        "other_code",
        "mixed_codes",
        "second_event",
        "unmatched_event",
        "other_recipient",
    ],
)
def test_bbl25_35_a_closed_round_the_record_does_not_prove_undelivered_is_still_refused(
    link, runtime_agent, monkeypatch, settings, tamper
):
    from workflow.onboarding_continuation import ACTIVATE, scope_extra

    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 3
    if tamper == "other_code":
        # The mail host answered and refused the secure connection: not the outage, so the round is not proven closed.
        app, request = outage_then_opened(link, monkeypatch, code="imap_tls_refused")
        assert app.events.get(kind="provisioning_setup_superseded").data["code"] == (
            "login_check_imap_tls_refused"
        )
    else:
        app, request = outage_then_opened(link, monkeypatch)
        assert proven(request)
    ref = str(request.public_id)
    first = request.setups.get(series=0)
    if tamper in ("sent", "invited"):
        kind = {
            "sent": "provisioning_welcome_password_sent",
            "invited": "provisioning_setup_invited",
        }[tamper]
        core.record(
            app,
            kind,
            {"request": ref, "series": 0, "delivery": "link", "armed": True},
            "synthetic",
        )
    elif tamper == "token":
        CredentialSetup.objects.filter(pk=first.pk).update(token_sha256="ab" * 32)
    elif tamper == "other_code":
        pass
    elif tamper == "mixed_codes":
        core.record(
            app,
            "provisioning_setup_superseded",
            {"request": ref, "series": 0, "code": "login_check_failed"},
            "synthetic",
        )  # a code that also precedes any mail, so only "the outage alone" can refuse the round
    elif tamper == "second_event":
        core.record(
            app,
            "provisioning_setup_superseded",
            {"request": ref, "series": 0, "code": OUTAGE},
            "synthetic",
        )
    elif tamper == "unmatched_event":
        core.record(
            app,
            "provisioning_setup_expired",
            {"request": ref, "series": 0},
            "synthetic",
        )
    else:
        earlier = request.setups.in_bulk()
        first.recipient = "someone.else@example.test"
        earlier[first.pk] = first
        monkeypatch.setattr(type(request.setups), "in_bulk", lambda self, ids: earlier)
    assert not proven(request)
    assert scope_extra(app, ACTIVATE, ref)["history"] is None


@pytest.mark.parametrize("earlier", ["expired", "template"])
def test_bbl25_35_an_outage_round_after_an_expiry_or_a_template_cancellation_is_proven_too(
    link, runtime_agent, monkeypatch, settings, earlier
):
    """Accepted on purpose: the round before the opened one was closed only by the outage, and the round before that is
    one the receipts already account for (an unopened expiry reissued by command, or a cancellation for the missing
    template reissued by Bob). Each round is still matched exactly once."""
    from workflow.onboarding_continuation import ACTIVATE, scope_extra

    settings.CATALYST_SETUP_INVITE_MAX_SERIES = 4
    if earlier == "expired":
        app, request, token, password = expired(link, monkeypatch)
        login_check_fails(monkeypatch)
        report, _ = command("--apply", "--approval-ref", REF)
        assert report["outcomes"] == {"reissued": 1}
    else:
        app, request = cancelled_for_no_template(link, monkeypatch)
        link_template(link)
        bob_settings(settings, ("provisioning_link_reissue",))
        login_check_fails(monkeypatch)
        assert dict(standing_backfill.sweep()) == {
            "provisioning_link_reissue:reissued": 1
        }
    run_worker()
    assert [row["state"] for row in credentials._setup_rows(app)] == [
        "expired" if earlier == "expired" else "cancelled",
        "superseded",
        "invited",
    ]
    assert credentials._ended_only_by_login_outage(
        request, request.setups.get(series=1)
    )
    ref = str(request.public_id)
    assert scope_extra(app, ACTIVATE, ref)["history"] is None  # not opened yet
    assert (
        reveal_post(LINK_URL.search(mail.outbox[-1].body).group(1)).status_code == 200
    )
    assert proven(request)
    assert scope_extra(app, ACTIVATE, ref)["credential"] == {
        "setup": str(newest(request).public_id),
        "series": 2,
    }


def test_bbl25_35_a_round_cancelled_for_want_of_a_template_and_opened_next_is_still_not_proven(
    link, runtime_agent, monkeypatch, settings
):
    """Out of scope on purpose: only the expiry and the login-host outage may stand directly before the opened round."""
    app, request = cancelled_for_no_template(link, monkeypatch)
    link_template(link)
    bob_settings(settings, ("provisioning_link_reissue",))
    assert dict(standing_backfill.sweep()) == {"provisioning_link_reissue:reissued": 1}
    run_worker()
    assert (
        reveal_post(LINK_URL.search(mail.outbox[-1].body).group(1)).status_code == 200
    )
    assert [row["state"] for row in credentials._setup_rows(app)] == [
        "cancelled",
        "completed",
    ]
    assert not proven(request)
