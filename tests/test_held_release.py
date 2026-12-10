"""bbl.12: a row held past the history-wait limit has a named owner, a case item and a deterministic release.

`release_wait_exceeded` (the owner's dry-run-first command) and Bob's step in the coordinator sweep run one function,
`workflow.release_held.release`. A wait-exceeded row is released only when the guard's read-only receipt lookup finds a
current receipt for that row's own scope; an `outside_authority` row only when `authority.system_permitted` passes again.
Neither ever writes DONE, and neither frees the other's hold. Synthetic only: `example.test` addresses and one fake
receipt the test publishes through the guard's own reader seam.
"""

import json
import os
import time
import uuid
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models.functions import Now

from applications.models import Application, ApplicationEvent
from assessments import coordinator
from config import authority, system_health
from correspondence.models import StaffItem
from correspondence.staff_items import blocking_items, open_item
from tests.test_outbound import p2, verified_application  # noqa: F401  (fixtures and helpers)
from tests.held_wait_support import held_elsewhere, publish
from workflow import ledger, release_held
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import AutomationPause, PendingAction

WAIT = ledger.SOURCE_WAIT_EXCEEDED
KIND = "send_verification"  # a discovered kind whose receipt scope needs nothing beyond the case itself


@pytest.fixture
def env(p2, runtime_agent):
    return p2


def case(email="ada@example.test"):
    return verified_application(email)


def held(app, *, kind=KIND, error=WAIT, input_ref=None, **fields):
    """A held row for the case, as the ledger leaves it after the limit (counters kept as the record)."""
    return PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=input_ref or f"synthetic-{uuid.uuid4()}",
        idempotency_key=f"bbl12:{uuid.uuid4()}",
        status="held",
        last_error=error,
        attempts=fields.pop("attempts", 0),
        source_waits=fields.pop("source_waits", 5),
        source_wait_since=Now() - timedelta(hours=80),
        **fields,
    )


def no_receipts(monkeypatch):
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    monkeypatch.setattr(guard, "read_receipt", lambda key: None)


def run(*args):
    out = StringIO()
    call_command("release_wait_exceeded", *args, stdout=out)
    return json.loads(out.getvalue())


def state(row):
    row.refresh_from_db()
    return (row.status, row.last_error)


# --- the owner's command ---------------------------------------------------------------------------------------------


def test_bbl12_a_dry_run_changes_nothing_and_a_second_apply_is_a_no_op(
    env, monkeypatch
):
    app = case()
    row = held(app)
    item = open_item(
        "agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app
    )
    publish(monkeypatch, row)
    events = ApplicationEvent.objects.filter(application=app).count()
    before = PendingAction.objects.filter(pk=row.pk).values().get()
    dry = run("--action-id", str(row.pk))
    assert dry == {
        "applied": False,
        "hold": "wait_exceeded",
        "selected": 1,
        "outcomes": {"would_release": 1},
    }
    assert PendingAction.objects.filter(pk=row.pk).values().get() == before
    assert ApplicationEvent.objects.filter(application=app).count() == events
    item.refresh_from_db()
    assert item.status == "open"
    applied = run("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl12-go")
    assert applied["outcomes"] == {"released": 1}
    assert state(row) == ("queued", "")
    again = run("--kind", KIND, "--apply", "--approval-ref", "bbl12-go")
    assert (
        again["selected"] == 0 and again["outcomes"] == {}
    )  # nothing is held: a no-op
    assert run("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl12-go")[
        "outcomes"
    ] == {"not_held": 1}
    assert state(row) == ("queued", "")


def test_bbl12_apply_needs_an_approval_reference_and_one_selector(env, monkeypatch):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    for args in (
        ("--action-id", str(row.pk), "--apply"),
        ("--action-id", str(row.pk), "--apply", "--approval-ref", "not a label!"),
        (),  # no selector: there is no all-kinds mode
        ("--action-id", str(row.pk), "--kind", KIND),
    ):
        with pytest.raises(CommandError):
            run(*args)
    assert state(row) == ("held", WAIT)
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()


def test_bbl12_the_receipt_absent_refusal_leaves_the_row_held(env, monkeypatch):
    app = case()
    row = held(app)
    no_receipts(monkeypatch)
    out = run("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl12-go")
    assert out["outcomes"] == {"receipt_still_absent": 1}
    assert state(row) == ("held", WAIT)
    assert row.source_waits == 5  # the record of the wait stays until a real release
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()
    # an expired receipt is the same absence: it never authorizes
    stamp = int(time.time()) - 3600
    scope = cycle._request(row)["scope"]
    old = {
        source: {
            "scope": scope,
            "finding": finding,
            "receipt_sha256": receipts.digest(source),
            "observed_at": stamp,
            "expires_at": stamp + 180,
        }
        for source, finding in receipts.required_findings(KIND).items()
    }
    monkeypatch.setattr(
        guard, "read_receipt", lambda key: old if key == scope else None
    )
    assert run("--action-id", str(row.pk), "--apply", "--approval-ref", "x1")[
        "outcomes"
    ] == {"receipt_still_absent": 1}
    assert state(row) == ("held", WAIT)


def test_bbl12_a_release_with_a_receipt_requeues_the_row_and_never_marks_it_done(
    env, monkeypatch
):
    app = case()
    row = held(app)
    item = open_item(
        "agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app
    )
    publish(monkeypatch, row)
    run("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl12-go")
    row.refresh_from_db()
    assert (row.status, row.last_error) == ("queued", "")
    assert (row.source_waits, row.source_wait_since) == (
        0,
        None,
    )  # backs off from the base again
    assert row.completed_at is None
    due = PendingAction.objects.filter(pk=row.pk, due_at__lte=Now()).exists()
    assert due  # claimable at once
    event = ApplicationEvent.objects.get(application=app, kind="source_wait_released")
    assert (event.actor_type, event.actor_ref) == (
        "system",
        "owner_command:release_wait_exceeded",
    )
    assert event.data["action"] == row.pk and event.data["approval_ref"] == "bbl12-go"
    assert "@" not in json.dumps(event.data)  # ids and codes only
    item.refresh_from_db()
    assert (
        item.status == "resolved"
    )  # in the same transaction, with no wait-exceeded row left
    assert item.resolution.resolution_code == "wait_released"
    # the worker re-guards at dispatch: the released row is claimable by the ledger like any queued row
    claim = ledger.claim_next(
        {KIND: type("H", (), {"kind": KIND, "automated": True})()}
    )
    assert claim is not None and claim.id == row.pk


def test_bbl12_the_item_stays_open_while_another_row_of_the_case_is_held(
    env, monkeypatch
):
    app = case()
    first, second = held(app), held(app)
    item = open_item(
        "agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app
    )
    publish(monkeypatch, first)
    run("--action-id", str(first.pk), "--apply", "--approval-ref", "bbl12-go")
    item.refresh_from_db()
    assert item.status == "open" and state(second) == ("held", WAIT)


@pytest.mark.parametrize("why", ["pause", "terminal", "no_handler", "immediate_hold"])
def test_bbl12_the_refusals_leave_the_row_held_even_with_a_receipt(
    env, monkeypatch, settings, tmp_path, why
):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    if why == "pause":
        AutomationPause.objects.create(
            subject_type="application",
            subject_id=app.public_ref,
            reason="t",
            actor_ref="t",
        )
    elif why == "terminal":
        env.committed.connect("owner", autocommit=True).execute(
            "UPDATE applications_application SET stage = 'withdrawn' WHERE id = %s",
            [app.pk],
        )
    elif why == "no_handler":
        settings.CATALYST_ACTION_HANDLERS = {
            k: v for k, v in settings.CATALYST_ACTION_HANDLERS.items() if k != KIND
        }
    else:
        directory = tmp_path / "receipts"
        directory.mkdir(mode=0o700)
        (directory / "IMMEDIATE_HOLD").write_text("")
        monkeypatch.setattr(guard, "DIRECTORY", directory)
        monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    expected = {
        "pause": "paused",
        "terminal": "terminal_stage",
        "no_handler": "no_handler",
        "immediate_hold": "immediate_hold",
    }[why]
    out = run("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl12-go")
    assert out["outcomes"] == {expected: 1}
    assert state(row) == ("held", WAIT)
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()


def test_bbl12_a_concurrent_change_makes_the_compare_and_set_fail_cleanly(
    env, monkeypatch
):
    app = case()
    row = held(app)
    item = open_item(
        "agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app
    )
    publish(monkeypatch, row)

    def raced(locked):
        # inside the release's transaction, after every check passed: the row moves on before the write
        PendingAction.objects.filter(pk=locked.pk).update(
            status="cancelled", last_error="x"
        )

    monkeypatch.setattr(release_held, "_before_write", raced)
    out = release_held.release(
        row.pk,
        hold="wait_exceeded",
        by=release_held.OWNER,
        apply=True,
        approval_ref="bbl12-go",
    )
    assert out.code == "changed" and not out.released
    assert state(row) == ("cancelled", "x")  # nothing of the release was written
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()
    item.refresh_from_db()
    assert item.status == "open"


def test_bbl12_a_row_that_moved_before_the_locks_is_not_held(env, monkeypatch):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    PendingAction.objects.filter(pk=row.pk).update(status="queued", last_error="")
    out = release_held.release(
        row.pk,
        hold="wait_exceeded",
        by=release_held.OWNER,
        apply=True,
        approval_ref="bbl12-go",
    )
    assert out.code == "not_held"
    assert state(row) == ("queued", "")


def test_bbl12_a_kind_without_a_receipt_scope_fails_closed(env, monkeypatch):
    app = case()
    row = held(
        app, kind="remind"
    )  # a kind the cycle never discovers: its scope cannot be derived here
    publish(monkeypatch)
    out = run("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl12-go")
    assert out["outcomes"] == {"scope_unresolved": 1}
    assert state(row) == ("held", WAIT)


# --- the two holds are never mixed -----------------------------------------------------------------------------------


def test_bbl12_an_outside_authority_row_is_released_only_when_the_matrix_permits(
    env, monkeypatch, settings
):
    app = case()
    row = held(app, kind="countersign_agreement", error="outside_authority", attempts=1)
    open_item("agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app)
    publish(monkeypatch)  # a receipt is not what frees this hold
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("countersign_agreement",)
    args = ("--hold", "outside_authority", "--action-id", str(row.pk))
    refused = run(*args, "--apply", "--approval-ref", "bbl12-go")
    assert refused["outcomes"] == {"still_outside_authority": 1}
    assert state(row) == ("held", "outside_authority")
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert run(*args)["outcomes"] == {"would_release": 1}  # a dry run first
    assert state(row) == ("held", "outside_authority")
    assert run(*args, "--apply", "--approval-ref", "bbl12-go")["outcomes"] == {
        "released": 1
    }
    row.refresh_from_db()
    assert (row.status, row.last_error, row.attempts) == (
        "queued",
        "",
        0,
    )  # the refused attempt is given back
    assert row.completed_at is None
    event = ApplicationEvent.objects.get(
        application=app, kind="authority_hold_released"
    )
    assert event.data["hold"] == "outside_authority"
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()
    # a hold on another cause's item is not this release's to close
    assert (
        StaffItem.objects.get(application=app, reason_code="agent_wait_exceeded").status
        == "open"
    )


def test_bbl12_a_wait_release_never_frees_an_authority_hold_or_the_reverse(
    env, monkeypatch
):
    app = case()
    waiting = held(app)
    denied = held(app, kind="countersign_agreement", error="outside_authority")
    publish(monkeypatch, waiting)
    wrong = release_held.release(
        denied.pk,
        hold="wait_exceeded",
        by=release_held.OWNER,
        apply=True,
        approval_ref="r1",
    )
    other = release_held.release(
        waiting.pk,
        hold="outside_authority",
        by=release_held.OWNER,
        apply=True,
        approval_ref="r1",
    )
    assert (wrong.code, other.code) == ("not_this_hold", "not_this_hold")
    assert state(waiting) == ("held", WAIT) and state(denied) == (
        "held",
        "outside_authority",
    )
    # a kind the matrix does not name for this hold has no authority action to check
    stray = held(app, kind=KIND, error="outside_authority")
    assert (
        release_held.release(
            stray.pk,
            hold="outside_authority",
            by=release_held.OWNER,
            apply=True,
            approval_ref="r1",
        ).code
        == "authority_unresolved"
    )
    assert state(stray) == ("held", "outside_authority")


def test_bbl12_the_advance_resolves_its_authority_action_by_the_next_agreement_type(
    env, monkeypatch, settings
):
    """`advance_agreements` issues whichever agreement is next, so the matrix action is named by that type."""
    from types import SimpleNamespace

    from agreements import completion

    app = case()
    row = held(app, kind="advance_agreements", error="outside_authority", attempts=1)

    def next_is(key):
        monkeypatch.setattr(
            completion,
            "next_step",
            lambda application: (
                None,
                None if key is None else SimpleNamespace(key=key),
                "",
            ),
        )

    for key, action in (
        ("user_agreement", "issue_user_agreement"),
        ("nda", "issue_nda"),
        ("other", ""),
        (None, ""),
    ):
        next_is(key)
        assert release_held._authority_action(row, app) == action
    next_is("user_agreement")
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("issue_user_agreement",)
    refused = release_held.release(
        row.pk,
        hold="outside_authority",
        by=release_held.OWNER,
        apply=True,
        approval_ref="r1",
    )
    assert refused.code == "still_outside_authority" and state(row) == (
        "held",
        "outside_authority",
    )
    next_is(
        "other"
    )  # a type the matrix does not name has no action: it stays with a person
    assert (
        release_held.release(
            row.pk,
            hold="outside_authority",
            by=release_held.OWNER,
            apply=True,
            approval_ref="r1",
        ).code
        == "authority_unresolved"
    )
    next_is(
        "nda"
    )  # a different next type is judged by its own action, not the denied one
    assert release_held.release(
        row.pk,
        hold="outside_authority",
        by=release_held.OWNER,
        apply=True,
        approval_ref="r1",
    ).released
    row.refresh_from_db()
    assert (row.status, row.last_error, row.attempts) == ("queued", "", 0)


def owner_release(row, hold="outside_authority"):
    return release_held.release(
        row.pk, hold=hold, by=release_held.OWNER, apply=True, approval_ref="r1"
    )


def test_bbl12_the_first_nda_is_released_when_the_matrix_permits_and_stays_held_when_it_does_not(
    env, settings
):
    """`issue_nda` holds as `outside_authority` (agreements/handlers.py), so it is a kind the release knows. Its hold
    path already gave the attempt back, so the release gives none back a second time."""
    assert "issue_nda" in release_held.authority_kinds().values()
    app = case()
    row = held(app, kind="issue_nda", error="outside_authority", attempts=1)
    assert release_held._authority_action(row, app) == "issue_nda"
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("issue_nda",)
    assert owner_release(row).code == "still_outside_authority"
    assert state(row) == ("held", "outside_authority")
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert owner_release(row).released
    row.refresh_from_db()
    assert (row.status, row.last_error, row.attempts) == ("queued", "", 1)


@pytest.mark.parametrize(
    "kind, expected",
    [
        ("issue_nda", 3),  # the hold path refunded: nothing more is given back
        ("provision_welcome_password", 3),  # likewise
        (
            "advance_agreements",
            2,
        ),  # a plain HELD finish: the release gives the attempt back
        ("countersign_agreement", 2),  # likewise
    ],
)
def test_bbl12_a_release_gives_back_an_attempt_only_where_the_hold_did_not(
    env, kind, expected
):
    app = case()
    row = held(app, kind=kind, error="outside_authority", attempts=3)
    assert owner_release(row).released
    row.refresh_from_db()
    assert row.attempts == expected


@pytest.mark.parametrize(
    "sibling", ["queued", "running", "older_held_wait", "older_held_authority"]
)
def test_bbl12_a_live_sibling_for_the_same_obligation_refuses_the_release(
    env, monkeypatch, sibling
):
    app = case()
    ref = f"synthetic-{uuid.uuid4()}"  # the one obligation both rows carry
    if sibling.startswith("older"):
        twin = held(
            app,
            error=WAIT if sibling.endswith("wait") else "outside_authority",
            input_ref=ref,
        )
    else:
        live = (
            {
                "lease_token": uuid.uuid4(),
                "lease_expires_at": Now() + timedelta(hours=1),
            }
            if sibling == "running"
            else {}
        )
        twin = PendingAction.objects.create(
            kind=KIND,
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=ref,
            idempotency_key=f"bbl12:{uuid.uuid4()}",
            status=sibling,
            **live,
        )
    row = held(app, input_ref=ref)
    publish(monkeypatch, row)
    outcome = release_held.release(
        row.pk,
        hold="wait_exceeded",
        by=release_held.OWNER,
        apply=True,
        approval_ref="r1",
    )
    assert outcome.code == "live_sibling" and state(row) == ("held", WAIT)
    assert (
        "live_sibling" in release_held.TRANSIENT
    )  # a sibling settles by itself: not an owner item
    # It is a refusal that can end: once the twin is no longer live the same row is released.
    PendingAction.objects.filter(pk=twin.pk).update(status="done")
    assert release_held.release(
        row.pk,
        hold="wait_exceeded",
        by=release_held.OWNER,
        apply=True,
        approval_ref="r1",
    ).released


def test_bbl12_another_obligation_or_a_younger_held_row_is_not_a_sibling(
    env, monkeypatch
):
    app = case()
    row = held(app)
    other = held(app)  # a different input: a different obligation
    queued = PendingAction.objects.create(
        kind=row.kind,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="another-input",
        idempotency_key=f"bbl12:{uuid.uuid4()}",
    )
    publish(monkeypatch, row)
    assert owner_release(row, "wait_exceeded").released
    assert state(queued) == ("queued", "") and state(other) == ("held", WAIT)
    # Two held rows of one obligation: the older answers first, and the younger is refused until it has settled.
    younger = held(app, input_ref=other.input_ref)
    publish(monkeypatch, other, younger)
    assert owner_release(younger, "wait_exceeded").code == "live_sibling"
    assert owner_release(other, "wait_exceeded").released
    assert (
        owner_release(younger, "wait_exceeded").code == "live_sibling"
    )  # the older is queued now


def test_bbl12_the_countersign_and_advance_identities_are_the_instance_and_the_case(
    env,
):
    app, other = case(), case("grace@example.test")
    sign = held(app, kind="countersign_agreement", error="outside_authority")
    same_instance_elsewhere = PendingAction.objects.create(
        kind="countersign_agreement",
        subject_type="application",
        subject_id=other.public_ref,
        input_ref=sign.input_ref,
        idempotency_key=f"bbl12:{uuid.uuid4()}",
    )
    assert release_held._live_sibling(
        sign
    )  # the instance is the identity, whichever case row carries it
    PendingAction.objects.filter(pk=same_instance_elsewhere.pk).update(status="done")
    assert not release_held._live_sibling(sign)
    advance = held(app, kind="advance_agreements", error="outside_authority")
    PendingAction.objects.create(
        kind="advance_agreements",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="resume:7",  # `enqueue_advance` dedupes by case, whatever authorization it carries
        idempotency_key=f"bbl12:{uuid.uuid4()}",
    )
    assert release_held._live_sibling(advance)


@pytest.mark.parametrize("why", ["stopped", "identity"])
def test_bbl12_a_stopped_case_or_an_open_identity_hold_refuses_the_release_even_with_a_receipt(
    env, monkeypatch, why
):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    if why == "stopped":
        ApplicationEvent.objects.create(
            application=app,
            kind="agreements_stopped",
            actor_type="system",
            actor_ref="synthetic",
        )
        code = "paused"
    else:
        open_item("identity_conflict", f"identity:{app.public_ref}", application=app)
        code = "identity_held"
    assert owner_release(row, "wait_exceeded").code == code
    assert state(row) == ("held", WAIT)
    if why == "stopped":
        ApplicationEvent.objects.create(
            application=app,
            kind="agreements_resumed",
            actor_type="system",
            actor_ref="synthetic",
        )
    else:
        StaffItem.objects.filter(
            application=app, reason_code="identity_conflict"
        ).update(status="resolved")
    assert owner_release(row, "wait_exceeded").released


# --- Bob's step in the coordinator sweep ----------------------------------------------------------------------------


def sweep():
    """The real sweep, claimed and run once (it releases first, then classifies every open case)."""
    handler = coordinator.ReconcileSweep()
    coordinator.schedule_sweep()  # a no-op while one is already queued (each run schedules the next)
    PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").update(
        due_at=Now()
    )
    claim = ledger.claim_next({coordinator.SWEEP: handler})
    assert claim is not None
    handler.run(claim)


def test_bbl12_bobs_sweep_releases_only_eligible_rows_as_agent_bob(env, monkeypatch):
    ready, no_receipt, paused = (
        case(),
        case("grace@example.test"),
        case("linus@example.test"),
    )
    freed = held(ready)
    waiting = held(no_receipt)
    stuck = held(paused)
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=paused.public_ref,
        reason="t",
        actor_ref="t",
    )
    publish(monkeypatch, freed, stuck)  # `waiting` has none
    sweep()
    assert state(freed) == ("queued", "")
    assert state(waiting) == ("held", WAIT) and state(stuck) == ("held", WAIT)
    event = ApplicationEvent.objects.get(application=ready, kind="source_wait_released")
    assert (event.actor_type, event.actor_ref) == ("agent", "agent:bob:held_release")
    assert event.data["approval_ref"] == release_held.STANDING_APPROVAL
    assert not ApplicationEvent.objects.filter(
        application__in=[no_receipt, paused], kind="source_wait_released"
    ).exists()
    freed.refresh_from_db()
    assert freed.completed_at is None
    # the same case needs no item: nothing of its stayed held
    assert not StaffItem.objects.filter(
        application=ready, reason_code="agent_wait_exceeded"
    ).exists()


def test_bbl12_a_sweep_that_lost_its_lease_leaves_no_release_item_or_event_behind(
    env, monkeypatch
):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    handler = coordinator.ReconcileSweep()
    coordinator.schedule_sweep()
    PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").update(
        due_at=Now()
    )
    claim = ledger.claim_next({coordinator.SWEEP: handler})
    PendingAction.objects.filter(pk=claim.id).update(
        lease_token=uuid.uuid4()
    )  # another worker's lease
    handler.run(
        claim
    )  # the finish fence fails, and the release step it carries rolls back whole
    assert state(row) == ("held", WAIT)
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()
    assert (
        PendingAction.objects.get(pk=claim.id).status == "running"
    )  # nothing finished it for the stale holder


def test_bbl12_the_deny_switch_stops_bob_and_hands_the_case_to_the_owner(
    env, monkeypatch, settings
):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("release_held_wait",)
    assert not authority.system_permitted("release_held_wait")
    sweep()
    assert state(row) == ("held", WAIT)  # a receipt exists and Bob is still denied
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()
    keys = set(
        StaffItem.objects.filter(
            application=app, reason_code="agent_wait_exceeded", status="open"
        ).values_list("dedupe_key", flat=True)
    )
    assert keys == {
        f"held_wait:{app.public_ref}",
        f"held_wait_escalated:{app.public_ref}",
    }
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    sweep()  # the switch is lifted: Bob releases, and both items close
    assert state(row) == ("queued", "")
    assert not StaffItem.objects.filter(
        application=app, reason_code="agent_wait_exceeded", status="open"
    ).exists()


def test_bbl12_one_item_per_case_owned_by_bob_and_closed_when_no_row_remains(
    env, monkeypatch
):
    app = case()
    first, second = held(app), held(app, kind="send_receipt")
    no_receipts(monkeypatch)
    sweep()
    sweep()
    items = StaffItem.objects.filter(
        application=app, reason_code="agent_wait_exceeded", status="open"
    )
    assert [i.dedupe_key for i in items] == [
        f"held_wait:{app.public_ref}"
    ]  # two rows, one item, once
    item = items.get()
    # Bob's: a technical item, not on the owner's list, and no reason to hold the case or a mail release
    assert (
        StaffItem.objects.filter(pk=item.pk)
        .filter(coordinator.technical_items())
        .exists()
    )
    assert not blocking_items(app).filter(pk=item.pk).exists()
    assert (
        "agent_wait_exceeded" not in coordinator.digest()
    )  # the digest lists only the owner's items
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.kind) == (
        "ledger_wait_exceeded",
        coordinator.TECHNICAL,
    )
    assert verdict.detail == {"kinds": ["send_receipt", KIND]}
    PendingAction.objects.filter(pk=first.pk).update(status="cancelled")
    sweep()
    assert StaffItem.objects.get(pk=item.pk).status == "open"  # one row still held
    PendingAction.objects.filter(pk=second.pk).update(status="cancelled")
    sweep()
    item.refresh_from_db()
    assert (
        item.status == "resolved" and item.resolution.resolution_code == "no_held_row"
    )
    assert item.resolution.resolved_by == "agent:bob:held_release"


def test_bbl12_the_owner_is_asked_only_after_the_limit_or_for_another_refusal(
    env, monkeypatch, settings
):
    app, other = (
        case(),
        case("grace@example.test"),
    )  # both before the guard stops treating `.test` as isolated
    row = held(app)
    no_receipts(monkeypatch)
    sweep()
    escalated = f"held_wait_escalated:{app.public_ref}"
    assert not StaffItem.objects.filter(
        dedupe_key=escalated
    ).exists()  # an absent receipt is not an escalation
    settings.CATALYST_HELD_WAIT_ESCALATE_SECONDS = 3600
    PendingAction.objects.filter(pk=row.pk).update(
        updated_at=Now() - timedelta(seconds=3601)
    )
    sweep()
    item = StaffItem.objects.get(dedupe_key=escalated, status="open")
    attention = ApplicationEvent.objects.get(
        application=app, kind="needs_staff_attention"
    )
    assert attention.data["item"] == str(item.public_id)
    assert attention.data["facts"]["refusal"] == "held_past_limit"
    sweep()
    assert (
        ApplicationEvent.objects.filter(
            application=app, kind="needs_staff_attention"
        ).count()
        == 1
    )
    # the owner's item is the one on the digest and is also exempt from holds
    assert "agent_wait_exceeded" in coordinator.digest()
    assert not blocking_items(app).filter(pk=item.pk).exists()
    # another refusal escalates at once
    held(other, kind="remind")  # no derivable receipt scope
    sweep()
    assert StaffItem.objects.filter(
        dedupe_key=f"held_wait_escalated:{other.public_ref}", status="open"
    ).exists()
    # and a release (here, a cancelled row) closes both of the first case's items
    PendingAction.objects.filter(pk=row.pk).update(status="cancelled")
    sweep()
    assert not StaffItem.objects.filter(
        application=app, reason_code="agent_wait_exceeded", status="open"
    ).exists()


def test_bbl12_a_closed_case_owes_nothing_and_its_item_closes(env, monkeypatch):
    app = case()
    held(app)
    no_receipts(monkeypatch)
    sweep()
    assert StaffItem.objects.filter(
        application=app, reason_code="agent_wait_exceeded", status="open"
    ).exists()
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = 'withdrawn' WHERE id = %s",
        [app.pk],
    )
    sweep()
    assert not StaffItem.objects.filter(
        application=app, reason_code="agent_wait_exceeded", status="open"
    ).exists()
    assert (
        StaffItem.objects.get(
            application=app, reason_code="agent_wait_exceeded"
        ).resolution.resolution_code
        == "case_terminal"
    )


def test_bbl12_bob_releases_an_outside_authority_row_only_when_the_matrix_permits(
    env, monkeypatch, settings
):
    app = case()
    row = held(app, kind="countersign_agreement", error="outside_authority", attempts=2)
    waiting = held(app)
    no_receipts(monkeypatch)
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("countersign_agreement",)
    verdict = coordinator.classify(app)
    assert (verdict.code, verdict.detail["kinds"]) == ("ledger_wait_exceeded", [KIND])
    verdicts = {v.code: v for v in coordinator.explain(app)}
    assert verdicts["ledger_outside_authority"].detail == {
        "kinds": ["countersign_agreement"]
    }
    # the rows that have a named owner are not also reported as waiting for an activation
    activation = verdicts["held_for_activation"].detail[
        "kinds"
    ]  # the case's own start-evidence hold
    assert KIND not in activation and "countersign_agreement" not in activation
    sweep()
    assert state(row) == ("held", "outside_authority")  # still refused: nothing moved
    assert state(waiting) == ("held", WAIT)  # and no receipt moved the wait row
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    sweep()
    row.refresh_from_db()
    assert (row.status, row.last_error, row.attempts) == ("queued", "", 1)
    assert state(waiting) == (
        "held",
        WAIT,
    )  # the wait row is untouched by an authority release
    event = ApplicationEvent.objects.get(
        application=app, kind="authority_hold_released"
    )
    assert (event.actor_type, event.actor_ref) == ("agent", "agent:bob:held_release")
    assert not ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()


# --- health ----------------------------------------------------------------------------------------------------------


def test_bbl12_health_reports_an_anomaly_only_for_a_held_row_with_no_open_item(
    env, settings
):
    app = case()
    row = held(app)
    fresh = system_health.queue_health()
    assert fresh["held_source_wait_exceeded"] == 1
    assert (
        fresh["held_wait_without_item"] == 0
    )  # the sweep has not had a chance to open it yet
    PendingAction.objects.filter(pk=row.pk).update(
        updated_at=Now()
        - timedelta(seconds=2 * settings.CATALYST_RECONCILE_SECONDS + 1)
    )
    bare = system_health.queue_health()
    assert bare["held_wait_without_item"] == 1
    assert bare["held_wait_without_item_by_kind"] == {KIND: 1}
    assert "held_wait_without_item" in bare["anomalies"]
    open_item("agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app)
    covered = system_health.queue_health()
    assert covered["held_wait_without_item"] == 0
    assert "held_wait_without_item" not in covered["anomalies"]
    assert covered["held_source_wait_exceeded"] == 1  # still counted by kind, as before


# --- locks: Bob's step never waits for a case another writer holds (a28.16) -----------------------------------------------


def bob_step():
    """Bob's step alone, in a transaction as the sweep's finish runs it; returns its outcome counts."""
    with transaction.atomic():
        return dict(coordinator.release_held_rows())


def old_enough_to_escalate(row, settings):
    """The row has been held past the owner's limit, so an unskipped refusal would hand the case to the owner."""
    settings.CATALYST_HELD_WAIT_ESCALATE_SECONDS = 3600
    PendingAction.objects.filter(pk=row.pk).update(
        updated_at=Now() - timedelta(seconds=3601)
    )


def owner_items(app):
    return StaffItem.objects.filter(application=app, reason_code="agent_wait_exceeded")


@pytest.mark.parametrize("locked", [Application, PendingAction])
def test_bbl12_a_row_whose_case_or_row_another_writer_holds_is_skipped_then_released_next_sweep(
    env, monkeypatch, settings, locked
):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    old_enough_to_escalate(row, settings)
    pk = app.pk if locked is Application else row.pk
    release, thread = held_elsewhere(locked, pk)
    try:
        counts = bob_step()  # must return, not wait for the holder
    finally:
        release.set()
        thread.join(30)
    assert counts == {"wait_exceeded:lock_skipped": 1}
    assert state(row) == ("held", WAIT)  # untouched: a skip writes nothing
    assert not ApplicationEvent.objects.filter(
        application=app, kind__in=["source_wait_released", "needs_staff_attention"]
    ).exists()
    # transient, not a refusal: no item (neither Bob's nor the owner's) and no escalation, though the row is past the limit
    assert not owner_items(app).exists()
    sweep()  # the next sweep finds the case free and releases the row
    assert state(row) == ("queued", "")
    assert ApplicationEvent.objects.filter(
        application=app, kind="source_wait_released"
    ).exists()
    assert not owner_items(app).filter(status="open").exists()


def test_bbl12_a_refusal_is_decided_before_any_lock_so_a_held_case_still_answers_it(
    env, monkeypatch
):
    app = case()
    row = held(app)
    no_receipts(monkeypatch)
    release, thread = held_elsewhere(Application, app.pk)
    try:
        outcome = release_held.release(
            row.pk,
            hold="wait_exceeded",
            by=release_held.BOB,
            apply=True,
            approval_ref="r1",
        )
        dry = release_held.release(
            row.pk,
            hold="wait_exceeded",
            by=release_held.BOB,
            apply=False,
        )
    finally:
        release.set()
        thread.join(30)
    assert outcome.code == dry.code == "receipt_still_absent"  # not `lock_skipped`
    assert state(row) == ("held", WAIT)


def test_bbl12_a_lock_after_the_row_that_times_out_is_transient_and_writes_nothing(
    env, monkeypatch, settings
):
    app = case()
    row = held(app)
    publish(monkeypatch, row)
    old_enough_to_escalate(row, settings)
    item = open_item(
        "agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app
    )
    monkeypatch.setattr(release_held, "LOCK_TIMEOUT", "300ms")
    release, thread = held_elsewhere(
        StaffItem, item.pk
    )  # what the release closes after the write
    try:
        counts = bob_step()
    finally:
        release.set()
        thread.join(30)
    assert counts == {"wait_exceeded:lock_unavailable": 1}
    assert state(row) == ("held", WAIT)  # the savepoint rolled the write back
    assert not ApplicationEvent.objects.filter(
        application=app, kind__in=["source_wait_released", "needs_staff_attention"]
    ).exists()
    item.refresh_from_db()
    assert item.status == "open"
    assert not StaffItem.objects.filter(
        dedupe_key=f"held_wait_escalated:{app.public_ref}"
    ).exists()
    assert bob_step() == {
        "wait_exceeded:released": 1
    }  # free again: the next sweep releases it
    assert state(row) == ("queued", "")


def test_bbl12_the_step_runs_under_a_local_lock_timeout_and_restores_it(env):
    def current():
        with connection.cursor() as cursor:
            cursor.execute("SHOW lock_timeout")
            return cursor.fetchone()[0]

    with transaction.atomic():
        before = current()
        with release_held.step_lock_timeout():
            assert current() == release_held.LOCK_TIMEOUT == "2s"
        assert current() == before


def test_bbl12_the_step_examines_a_bounded_number_of_rows_and_resumes_after_the_last(
    env, monkeypatch
):
    monkeypatch.setattr(release_held, "MAX_EXAMINED", 1)
    monkeypatch.setattr(coordinator, "_resume_after", 0)
    first, second = case(), case("grace@example.test")
    rows = [held(first), held(second)]
    publish(monkeypatch, *rows)
    one = bob_step()
    assert one == {"wait_exceeded:released": 1, "examine_deferred": 1}
    assert [state(r) for r in rows] == [("queued", ""), ("held", WAIT)]
    two = bob_step()  # resumes after the case it examined, so the second is not starved
    assert two == {"wait_exceeded:released": 1}
    assert [state(r) for r in rows] == [("queued", ""), ("queued", "")]


def test_bbl12_the_owner_command_still_waits_for_a_case_another_writer_holds(
    env, monkeypatch
):
    import threading

    app = case()
    row = held(app)
    publish(monkeypatch, row)
    release, thread = held_elsewhere(Application, app.pk)
    done, outcome = threading.Event(), []

    def owner():
        try:
            outcome.append(
                release_held.release(
                    row.pk,
                    hold="wait_exceeded",
                    by=release_held.OWNER,
                    apply=True,
                    approval_ref="bbl12-go",
                )
            )
        finally:
            done.set()
            connection.close()

    runner = threading.Thread(target=owner)
    runner.start()
    try:
        assert not done.wait(
            1
        )  # interactive and owner-run: it blocks, it does not skip
    finally:
        release.set()
        thread.join(30)
    assert done.wait(30)
    runner.join(30)
    assert outcome[0].released
    assert state(row) == ("queued", "")


# --- the matrix ------------------------------------------------------------------------------------------------------


def test_bbl12_the_release_is_a_tier_2_system_run_attributed_to_bob_and_deniable():
    assert authority.tier("release_held_wait") == authority.Tier.DELEGATED
    assert authority.ACTIONS["release_held_wait"][1] == "L" and "L" in authority.LIVE
    assert authority.system_permitted("release_held_wait")
    assert authority.system_actor("release_held_wait") == "agent:bob:held_release"
    assert release_held.BOB_ACTOR == "agent:bob:held_release"
    from accounts.principals import delegated

    assert not delegated(
        "release_held_wait"
    )  # no account grant authorizes a system policy
