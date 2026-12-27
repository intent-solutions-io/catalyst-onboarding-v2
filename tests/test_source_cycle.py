"""dy7.10.2: the scheduled cycle publishes, ages out and withdraws independent receipts, and the original row resumes.

One serial cycle (discover, seven sources, assemble) is the only publisher. A row that finds no current receipt waits
in the one ledger (`ledger.source_wait`, dy7.10.1) and is the same row, with the same obligation scope, when the next
cycle publishes: nothing is recreated, nothing refreshes recursively, and a dispatched or held row is never
discovered again. An expired positive is an absence of current evidence (it waits), a malformed or forged receipt or an
operator hold stays invalid (it holds), and a crash that leaves an expired batch or a temporary file is cleaned up by
the next assembly. Discovery runs as the SELECT-only source login. Every subject is synthetic, and the tests commit
(`privileged_reset`) because the claim, the lease and the fenced finish only mean something across real transactions.
"""

import json
import logging
import re
import shutil
import sys
import threading
import time
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.models.functions import Now

from applications.models import Application
from config import runtime
from tests.support import ROOT
from tests.test_intake import post
from tests.test_onboarding_sources import _streams, publisher_estate  # noqa: F401
from tests.test_source_role import ROLES, as_mailbox, as_source
from tests.test_verification_wording import approve_real
from workflow import ledger
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction

HISTORY = guard.HISTORY
ADDRESS = "cycle-applicant@example.test"
STALE_AGE = 1000  # seconds: past the 900 s ceiling on any observation's life


# --- the estate: one real submission, the real guard, the real roles -----------------------------------------------


@pytest.fixture
def estate(privileged_reset, monkeypatch, settings, tmp_path, publisher_estate):  # noqa: F811
    """A committed first submission whose verification waits on the same independent receipts a deployment uses."""
    monkeypatch.setitem(runtime._declared, "kind", runtime.process_kind())
    approve_real(privileged_reset)
    # Exercise the deployed history boundary, not the hermetic-recipient shortcut.
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    from django.test import Client

    assert post(Client(), email=ADDRESS).status_code == 302
    action = PendingAction.objects.get(kind=sources.VERIFY)
    conf_dir = tmp_path / "discover-config"
    conf_dir.mkdir(mode=0o700)
    publisher_estate.put(
        conf_dir,
        "discover.json",
        publisher_estate.encode(
            {"batch_directory": str(publisher_estate.queue), "limit": 25}
        ),
        publisher_estate.owner,
    )
    mail.outbox.clear()
    return SimpleNamespace(
        publisher=publisher_estate,
        action=action,
        worker={action.kind: ledger.handlers()[action.kind]},
        settings=settings,
        config=conf_dir / "discover.json",
        discovery={"batch_directory": publisher_estate.queue, "limit": 25},
        ready=publisher_estate.ready,
    )


def discover(estate, **role):
    """The real command, as the source login: its declared kind, its connection check and its batch file."""
    estate.publisher.reader[0] = estate.publisher.owner
    out = StringIO()
    with as_source(estate.settings, **role):
        call_command(
            "catalyst_onboarding_cycle",
            "discover",
            "--config",
            str(estate.config),
            stdout=out,
        )
        assert runtime.process_kind() == "source"
    return json.loads(out.getvalue())


def batch_requests(estate):
    return sources.load_batch(estate.discovery)["requests"]


def publish(estate, request):
    """Capture, observe and assemble the one request, as the deployed cycle's units do in order."""
    p = estate.publisher
    for role in sources.STREAMS:
        p.capture(role, request, _streams(role, request), int(time.time()))
    for role, uid in p.uids.items():
        p.reader[0] = uid
        assert sources.run_role(role, p.configs[role], cycle.native)["held"] == 0, role
    p.reader[0] = p.owner
    return sources.run_role("assemble", p.assembler)


def receipt_path(estate, scope):
    return estate.ready / (scope + ".json")


def current(estate, action):
    return PendingAction.objects.get(pk=action.pk)


def scope_of(action):
    """The obligation scope the guard and the discovery both bind, recomputed from the row as it stands."""
    return cycle._request(PendingAction.objects.get(pk=action.pk))["scope"]


def guard_scope(action):
    app = Application.objects.get(public_ref=action.subject_id)
    return guard.obligation_scope(
        app,
        action.kind,
        input_ref=action.input_ref,
        aliases={app.email_key},
        action_id=action.pk,
    )


def due_in(action, seconds):
    PendingAction.objects.filter(pk=action.pk).update(
        due_at=Now() + timedelta(seconds=seconds)
    )


def expired_receipt(scope, effect=sources.VERIFY, age=STALE_AGE, **override):
    """A well-formed positive in every source whose lives ended `age` seconds ago."""
    now = int(time.time())
    data = {
        source: {
            "scope": scope,
            "finding": finding,
            "observed_at": now - age - 180,
            "expires_at": now - age,
            "receipt_sha256": receipts.digest(["synthetic", source, scope]),
        }
        for source, finding in receipts.required_findings(effect).items()
    }
    data.update(override)
    return data


# --- the whole cycle, once ----------------------------------------------------------------------------------------


def test_dy7102_one_cycle_resumes_the_original_row_and_dispatches_exactly_once(
    estate, tmp_path
):
    from workflow import onboarding_capture as capture
    from workflow import onboarding_mailhost_supplier as supplier
    from workflow.onboarding_mailbox_capture import Mailbox

    action = estate.action
    scope = scope_of(action)
    key = action.idempotency_key
    # No receipt yet: the row waits in the one ledger. It is not held, failed, sent or recreated.
    assert ledger.run_one(estate.worker)
    waiting = current(estate, action)
    assert (waiting.status, waiting.last_error) == ("queued", HISTORY)
    assert (waiting.attempts, waiting.source_waits) == (0, 1)
    assert mail.outbox == []
    # A wait changes nothing the obligation is bound to: the scope digest is the one it had.
    assert scope_of(waiting) == scope
    # Its first backoff is ten minutes. Discovery looks ahead only 90 s, so a row not yet due is left alone.
    assert not receipt_path(estate, scope).exists()
    assert discover(estate)["requested"] == 0
    due_in(action, 60)
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    assert request["action"] == action.pk and request["scope"] == scope
    p = estate.publisher
    now = int(time.time())
    for role in sources.STREAMS:
        if role != "mailbox":
            p.capture(role, request, _streams(role, request), now)
    producer = Mailbox()
    config = p.configs["mailbox"]
    inputs_uid = config["capture_uid"] + 100
    inputs = p.private(tmp_path / "mailbox-input", inputs_uid)
    config.update(
        dataset=producer.dataset,
        query_sha256=producer.query_sha256,
        domain_sha256=receipts.digest("company.test"),
        inputs=inputs,
        inputs_uid=inputs_uid,
        publisher_uid=p.uids["mailbox"],
    )
    proof = supplier.build_document([], [], now)
    extra = supplier.mailbox_document("company.test", [], [], proof)
    p.put(inputs, supplier.PROOF_FILE, p.encode(proof), inputs_uid)
    p.put(inputs, supplier.MAILBOX_FILE, p.encode(extra), inputs_uid)
    p.reader[0] = config["capture_uid"]
    with as_mailbox(estate.settings):
        assert capture.run(producer, config, now=now)["captured"] == 1
        pin = config["pins"] / (scope + ".json")
        assert pin.exists()
        p.put(
            inputs,
            supplier.MAILBOX_FILE,
            p.encode({**extra, "listing": "wrong"}),
            inputs_uid,
        )
        assert capture.run(producer, config, now=now)["reasons"] == {
            "input_malformed": 1
        }
        assert not pin.exists()
        p.put(inputs, supplier.MAILBOX_FILE, p.encode(extra), inputs_uid)
        assert capture.run(producer, config, now=now)["captured"] == 1
    for role, uid in p.uids.items():
        p.reader[0] = uid
        assert sources.run_role(role, p.configs[role], cycle.native)["held"] == 0, role
    p.reader[0] = p.owner
    assert sources.run_role("assemble", p.assembler)["held"] == 0
    assert receipts.verified(
        json.loads(receipt_path(estate, scope).read_bytes()),
        scope,
        sources.VERIFY,
        time.time(),
    )
    due_in(action, 0)
    assert ledger.run_one(estate.worker)
    done = current(estate, action)
    assert (done.status, done.attempts, done.idempotency_key) == ("done", 1, key)
    assert (
        done.source_waits == 0 and done.source_wait_since is None
    )  # a release resets the wait
    assert [message.to for message in mail.outbox] == [[ADDRESS]]  # exactly one
    assert PendingAction.objects.filter(kind=sources.VERIFY).count() == 1
    assert not ledger.run_one(estate.worker) and len(mail.outbox) == 1
    # The row has left the cycle: the next discovery does not offer it, and the old receipt does not revive it.
    assert discover(estate)["requested"] == 0
    assert batch_requests(estate) == []


def test_dy7102_a_held_row_is_never_discovered(estate):
    action = estate.action
    PendingAction.objects.filter(pk=action.pk).update(
        status="held", last_error=guard.INVALID, due_at=Now()
    )
    assert discover(estate)["requested"] == 0
    assert batch_requests(estate) == []
    assert not ledger.run_one(estate.worker)


def test_bbl12_a_held_wait_exceeded_row_is_discovered_published_and_released_by_bobs_sweep_in_one_cycle(
    estate,
):
    """The release is inert unless a receipt can be published for a held row's own scope: discovery offers it, the
    sources attest it, and Bob's step in the sweep then finds the receipt and requeues the same row. Discovery itself
    never requeues anything."""
    from applications.models import ApplicationEvent
    from assessments import coordinator

    action = estate.action
    assert ledger.run_one(estate.worker)  # the first wait, as the worker leaves it
    scope = scope_of(action)
    PendingAction.objects.filter(pk=action.pk).update(
        status="held",
        last_error=ledger.SOURCE_WAIT_EXCEEDED,
        source_wait_since=Now() - timedelta(hours=80),
        due_at=Now()
        + timedelta(hours=1),  # not due: a held row is offered whatever its due time
    )
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    assert request["action"] == action.pk and request["scope"] == scope
    assert publish(estate, request)["held"] == 0
    row = current(estate, action)
    assert (row.status, row.last_error) == (
        "held",
        ledger.SOURCE_WAIT_EXCEEDED,
    )  # publishing released nothing
    assert guard.independent_disposition(guard_scope(action)) == ""
    handler = coordinator.ReconcileSweep()
    coordinator.schedule_sweep()
    PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").update(
        due_at=Now()
    )
    claim = ledger.claim_next({coordinator.SWEEP: handler})
    handler.run(claim)
    row = current(estate, action)
    assert (row.status, row.last_error, row.source_waits) == ("queued", "", 0)
    assert row.completed_at is None
    event = ApplicationEvent.objects.get(kind="source_wait_released")
    assert (event.actor_type, event.actor_ref) == ("agent", "agent:bob:held_release")
    assert event.data["action"] == action.pk
    assert (
        PendingAction.objects.filter(kind=sources.VERIFY).count() == 1
    )  # the same row, nothing recreated


@pytest.mark.parametrize(
    "error", ["onboarding_existing_member", guard.INVALID, "outside_authority"]
)
def test_bbl12_only_a_wait_exceeded_hold_is_discovered(estate, error):
    PendingAction.objects.filter(pk=estate.action.pk).update(
        status="held", last_error=error
    )
    assert discover(estate)["requested"] == 0
    assert batch_requests(estate) == []


def test_dy7102_waiting_repeatedly_never_changes_the_scope_or_the_row(estate):
    action = estate.action
    scope = scope_of(action)
    events = Application.objects.get().events.count()
    for waits in (1, 2, 3):
        due_in(action, 0)
        assert ledger.run_one(estate.worker)
        row = current(estate, action)
        assert (row.status, row.attempts, row.source_waits) == ("queued", 0, waits)
        assert scope_of(row) == scope
    assert PendingAction.objects.count() == 1 and mail.outbox == []
    # The only history a wait adds is its one recorded start, and that is not an input to the scope.
    assert Application.objects.get().events.count() == events + 1


# --- expiry, malformed receipts and withdrawal ---------------------------------------------------------------------


def test_dy7102_an_expired_receipt_waits_and_the_same_row_resumes_on_a_fresh_one(
    estate,
):
    action = estate.action
    scope = scope_of(action)
    p = estate.publisher
    p.put(
        estate.ready,
        scope + ".json",
        p.encode(expired_receipt(scope)),
        p.owner,
    )
    assert guard.independent_disposition(guard_scope(action)) == HISTORY
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    # Waits; never held, never sent on the strength of the expired positive.
    assert (row.status, row.last_error, row.attempts) == ("queued", HISTORY, 0)
    assert row.source_waits == 1 and mail.outbox == []
    due_in(action, 60)
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    assert request["action"] == action.pk and request["scope"] == scope
    assert publish(estate, request)["held"] == 0
    due_in(action, 0)
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    assert (row.pk, row.status, row.attempts) == (action.pk, "done", 1)
    assert len(mail.outbox) == 1


def test_dy7102_a_malformed_receipt_holds_and_never_waits(estate):
    action = estate.action
    scope = scope_of(action)
    p = estate.publisher
    p.put(estate.ready, scope + ".json", b"{not json", p.owner)
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    assert (row.status, row.last_error) == ("held", guard.INVALID)
    assert row.source_waits == 0 and mail.outbox == []


@pytest.mark.parametrize(
    "tamper",
    [
        lambda s, d: {**d, "identity": d["identity"] | {"scope": "0" * 64}},
        lambda s, d: {**d, "mailbox": d["mailbox"] | {"finding": "history_found"}},
        lambda s, d: {**d, "agreements": d["agreements"] | {"extra": 1}},
        lambda s, d: {k: v for k, v in d.items() if k != "membership"},
        lambda s, d: {**d, "identity": d["identity"] | {"observed_at": "soon"}},
        lambda s, d: {**d, "identity": d["identity"] | {"receipt_sha256": "zz"}},
    ],
    ids=["scope", "finding", "field", "missing-source", "type", "reference"],
)
def test_dy7102_a_forged_receipt_holds_even_when_its_dates_are_stale(estate, tamper):
    """Expired AND forged is forged: the date never turns an invalid receipt into an ordinary wait."""
    action = estate.action
    scope = scope_of(action)
    p = estate.publisher
    p.put(
        estate.ready,
        scope + ".json",
        p.encode(tamper(scope, expired_receipt(scope))),
        p.owner,
    )
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    assert (row.status, row.last_error) == ("held", guard.INVALID)
    assert mail.outbox == []


def test_dy7102_an_immediate_hold_holds_even_a_fresh_receipt(estate):
    action = estate.action
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    assert publish(estate, request)["held"] == 0
    (estate.ready / "IMMEDIATE_HOLD").touch()
    due_in(action, 0)
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    assert (row.status, row.last_error) == ("held", guard.INVALID)
    assert mail.outbox == []


def test_dy7102_losing_one_source_withdraws_the_published_receipt(estate):
    action = estate.action
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    assert publish(estate, request)["held"] == 0
    scope = request["scope"]
    assert receipt_path(estate, scope).exists()
    # The identity custodian's next pin says its capture is incomplete: its export is withdrawn and so is the receipt.
    p = estate.publisher
    cfg = p.configs["identity"]
    pin_file = cfg["pins"] / (scope + ".json")
    pin = json.loads(pin_file.read_bytes())
    p.put(
        cfg["pins"],
        pin_file.name,
        p.encode({**pin, "complete": False}),
        cfg["capture_uid"],
    )
    p.reader[0] = p.uids["identity"]
    assert sources.run_role("identity", cfg, cycle.native)["held"] == 1
    p.reader[0] = p.owner
    assert sources.run_role("assemble", p.assembler)["held"] == 1
    assert not receipt_path(estate, scope).exists()
    assert guard.read_receipt(scope) is None
    # The row therefore waits; it is never released on the receipt that was withdrawn.
    due_in(action, 0)
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    assert (row.status, row.last_error) == ("queued", HISTORY)
    assert mail.outbox == []


# --- the stale sweep ----------------------------------------------------------------------------------------------


def _fresh(scope):
    now = int(time.time())
    return {
        source: {
            "scope": scope,
            "finding": finding,
            "observed_at": now,
            "expires_at": now + 180,
            "receipt_sha256": receipts.digest(["synthetic", source, scope]),
        }
        for source, finding in receipts.required_findings(sources.VERIFY).items()
    }


def test_dy7102_the_sweep_removes_expired_receipts_and_orphaned_temporaries_only(
    estate,
):
    p = estate.publisher
    old, fresh, odd = (receipts.digest(n) for n in ("old", "fresh", "odd"))
    temp = ".observation-" + "a" * 32
    p.put(estate.ready, old + ".json", p.encode(expired_receipt(old)), p.owner)
    p.put(estate.ready, fresh + ".json", p.encode(_fresh(fresh)), p.owner)
    p.put(
        estate.ready, odd + ".json", b"{not json", p.owner
    )  # unreadable: not ours to judge
    p.put(estate.ready, temp, b"partial", p.owner)
    p.put(estate.ready, "IMMEDIATE_HOLD", b"", p.owner)
    p.put(estate.ready, "notes.txt", b"unrelated", p.owner)
    assert receipts.withdraw_stale(estate.ready, time.time()) == 2
    left = sorted(path.name for path in estate.ready.iterdir())
    assert left == sorted(
        [fresh + ".json", odd + ".json", "IMMEDIATE_HOLD", "notes.txt"]
    )
    assert receipts.withdraw_stale(estate.ready, time.time()) == 0  # idempotent
    # A receipt is stale by the clock it is judged on: the same fresh file expires a quarter hour on.
    assert receipts.withdraw_stale(estate.ready, time.time() + STALE_AGE) == 1
    assert fresh + ".json" not in {path.name for path in estate.ready.iterdir()}


def test_dy7102_the_sweep_never_follows_a_link_or_trusts_a_foreign_directory(estate):
    p = estate.publisher
    elsewhere = estate.ready.parent / "elsewhere.json"
    elsewhere.write_bytes(p.encode(expired_receipt(receipts.digest("link"))))
    link = estate.ready / (receipts.digest("link") + ".json")
    link.symlink_to(elsewhere)
    assert (
        receipts.withdraw_stale(estate.ready, time.time()) == 0
    )  # O_NOFOLLOW: skipped
    assert link.is_symlink() and elsewhere.exists()
    p.reader[0] = p.owner + 1  # a process that is not the runtime's trusted owner
    with pytest.raises(ValueError):
        receipts.withdraw_stale(estate.ready, time.time())
    p.reader[0] = p.owner


def test_dy7102_a_foreign_owned_entry_is_left_in_place_and_counted_never_deleted(
    estate,
):
    p = estate.publisher
    foreign, own = receipts.digest("foreign"), receipts.digest("own")
    foreign_temp = ".observation-" + "c" * 32
    own_temp = ".observation-" + "d" * 32
    p.put(
        estate.ready, foreign + ".json", p.encode(expired_receipt(foreign)), p.owner + 1
    )
    p.put(estate.ready, foreign_temp, b"partial", p.owner + 1)
    p.put(estate.ready, own + ".json", p.encode(expired_receipt(own)), p.owner)
    p.put(estate.ready, own_temp, b"partial", p.owner)
    counts = receipts.sweep(estate.ready, time.time())
    assert counts == {"expired": 1, "temporary": 1, "untrusted": 2, "unreadable": 0}
    # Only what the runtime's trusted owner owns was removed. This is the guard's own refusal of a foreign file.
    assert {path.name for path in estate.ready.iterdir()} == {
        foreign + ".json",
        foreign_temp,
    }
    assert receipts.withdraw_stale(estate.ready, time.time()) == 0
    # A file the trusted owner owns but that others can write is untrusted too, and is equally left alone.
    writable = receipts.digest("writable")
    p.put(
        estate.ready, writable + ".json", p.encode(expired_receipt(writable)), p.owner
    )
    (estate.ready / (writable + ".json")).chmod(0o666)
    assert receipts.sweep(estate.ready, time.time())["untrusted"] == 3
    assert (estate.ready / (writable + ".json")).exists()


def test_dy7102_the_sweep_shares_the_publication_lock_and_never_deletes_a_fresh_receipt(
    estate,
):
    """A producer mid-publication holds the directory's exclusive lock. The sweep, started while an expired receipt
    is still on disk, blocks on that very lock; the producer replaces the receipt with a fresh one and releases it;
    the sweep then looks at the fresh receipt and leaves it."""
    p = estate.publisher
    scope = receipts.digest("contended")
    name = scope + ".json"
    stale = p.encode(expired_receipt(scope))
    p.put(estate.ready, name, stale, p.owner)
    fresh = _fresh(scope)
    outcome = {}

    def sweeper():
        try:
            outcome["counts"] = receipts.sweep(estate.ready, time.time())
        except BaseException as exc:  # reported on the test's thread below
            outcome["error"] = exc

    thread = threading.Thread(target=sweeper)
    with receipts.publication(estate.ready, scope) as fd:
        thread.start()
        thread.join(
            timeout=0.5
        )  # a sweep that ignored the lock would have finished and deleted the file
        assert thread.is_alive() and outcome == {}
        assert (estate.ready / name).read_bytes() == stale  # nothing has touched it yet
        receipts.replace_json(fd, name, fresh)
    thread.join(timeout=30)
    assert not thread.is_alive() and "error" not in outcome
    assert outcome["counts"] == {
        "expired": 0,
        "temporary": 0,
        "untrusted": 0,
        "unreadable": 0,
    }
    assert json.loads((estate.ready / name).read_bytes()) == fresh


def test_dy7102_assemble_cleans_up_after_a_crash_even_when_the_batch_expired(
    estate, monkeypatch
):
    """SIGKILL left an expired batch, an expired receipt and a half-written temporary file. The next assembly
    sweeps them before it fails to load the batch, and it keeps a receipt that is still current."""
    p = estate.publisher
    old, fresh = receipts.digest("crashed"), receipts.digest("current")
    temp = ".observation-" + "b" * 32
    now = int(time.time())
    p.put(estate.ready, old + ".json", p.encode(expired_receipt(old)), p.owner)
    p.put(estate.ready, fresh + ".json", p.encode(_fresh(fresh)), p.owner)
    p.put(estate.ready, temp, b"partial", p.owner)
    p.put(
        p.queue,
        "batch.json",
        p.encode(
            {
                "generation": receipts.digest("crashed-cycle"),
                "issued_at": now - STALE_AGE,
                "expires_at": now - STALE_AGE + 180,
                "cursor": 0,
                "high_water": 0,
                "requests": [],
            }
        ),
        p.owner,
    )
    p.reader[0] = p.owner
    with pytest.raises(ValueError):  # the batch is expired: nothing can be assembled
        sources.run_role("assemble", p.assembler)
    left = {path.name for path in estate.ready.iterdir()}
    assert left == {fresh + ".json"}
    # The command path the unit runs: the same refusal, and the same cleanup first.
    p.put(estate.ready, temp, b"partial", p.owner)
    config = estate.config.parent / "assemble.json"
    p.put(
        estate.config.parent,
        "assemble.json",
        p.encode(
            {k: str(v) for k, v in p.assembler.items() if k != "publisher_uids"}
            | {"publisher_uids": p.uids}
        ),
        p.owner,
    )
    monkeypatch.setattr(
        sys, "argv", ["onboarding_sources", "assemble", "--config", str(config)]
    )
    with pytest.raises(SystemExit) as refused:
        sources.main()
    assert refused.value.code == 2
    assert temp not in {path.name for path in estate.ready.iterdir()}


# --- the assessment itself ----------------------------------------------------------------------------------------


def test_dy7102_assess_tells_ok_expired_and_invalid_apart_and_verified_wraps_it():
    scope = receipts.digest("assess")
    now = int(time.time())
    fresh = {
        s: {**f, "observed_at": now - 10, "expires_at": now + 170}
        for s, f in expired_receipt(scope).items()
    }
    assert receipts.assess(fresh, scope, sources.VERIFY, now) == receipts.OK
    assert receipts.assess(fresh, scope, sources.VERIFY, now + 170) == receipts.EXPIRED
    assert (
        receipts.assess(fresh, scope, sources.VERIFY, now + 10**6) == receipts.EXPIRED
    )
    # One source aged out and the rest are current: not a positive, and a wait, never a release.
    mixed = {**fresh, "mailbox": {**fresh["mailbox"], "expires_at": now - 1}}
    assert receipts.assess(mixed, scope, sources.VERIFY, now) == receipts.EXPIRED
    assert not receipts.verified(mixed, scope, sources.VERIFY, now)
    # Not yet valid (observed in the future) and an over-long life are forgeries, not expiry.
    future = {**fresh, "mailbox": {**fresh["mailbox"], "observed_at": now + 5}}
    assert receipts.assess(future, scope, sources.VERIFY, now) == receipts.INVALID
    long_lived = {**fresh, "mailbox": {**fresh["mailbox"], "expires_at": now + 5000}}
    assert receipts.assess(long_lived, scope, sources.VERIFY, now) == receipts.INVALID
    assert (
        receipts.assess(long_lived, scope, sources.VERIFY, now + 10**6)
        == receipts.INVALID
    )
    for bad in (None, [], "x", {}, {**fresh, "extra": fresh["mailbox"]}):
        assert receipts.assess(bad, scope, sources.VERIFY, now) == receipts.INVALID
    # The wrong effect or scope contradicts the receipt, whatever the clock says.
    assert receipts.assess(fresh, scope, "provision_invite", now) == receipts.INVALID
    assert receipts.assess(fresh, "0" * 64, sources.VERIFY, now) == receipts.INVALID
    assert receipts.verified(fresh, scope, sources.VERIFY, now)


def test_dy7102_the_guard_turns_only_an_expired_positive_into_a_wait(
    estate, monkeypatch
):
    action = estate.action
    scope = guard_scope(action)
    key = receipts.digest(scope)
    expired = expired_receipt(key)
    monkeypatch.setattr(guard, "read_receipt", lambda k: expired)
    assert guard.independent_disposition(scope) == HISTORY
    with pytest.raises(ledger.AwaitingSourceEvidence):
        guard.undispatched_disposition(guard.independent_disposition(scope))
    for forged in (guard.INVALID, "not a receipt", {}, {**expired, "extra": 1}):
        monkeypatch.setattr(guard, "read_receipt", lambda k, forged=forged: forged)
        assert guard.independent_disposition(scope) == guard.INVALID
    monkeypatch.setattr(guard, "read_receipt", lambda k: None)
    assert guard.independent_disposition(scope) == HISTORY


# --- least privilege ----------------------------------------------------------------------------------------------


def test_dy7102_discover_runs_as_the_select_only_source_login(estate):
    """The command declares the source kind and connects as exactly the source role. Its queries (the due scan with its
    twin-exclusion subquery, the whole-row ORM read of the ledger including migration 0011's wait columns, the case,
    and the count of what the pass deferred) all work under that role's grants; a missing grant would raise here."""
    action = estate.action
    PendingAction.objects.filter(pk=action.pk).update(
        last_error=HISTORY, source_waits=2, due_at=Now() + timedelta(seconds=30)
    )
    result = discover(estate)
    assert result["requested"] == 1 and result["refused"] == {}
    (request,) = batch_requests(estate)
    assert request["action"] == action.pk
    # It is never the application login, and never any process role but the source's.
    missing = str(estate.config)
    for other in ("app", "fetcher", "backup", "retention"):
        with (
            as_source(estate.settings, role_key=other),
            pytest.raises(CommandError, match="not the source role"),
        ):
            call_command("catalyst_onboarding_cycle", "discover", "--config", missing)
    with (
        as_source(estate.settings, process_role=""),
        pytest.raises(CommandError, match="only as CATALYST_PROCESS_ROLE=source"),
    ):
        call_command("catalyst_onboarding_cycle", "discover", "--config", missing)
    # Nothing it did changed the row.
    row = current(estate, action)
    assert (row.status, row.last_error, row.source_waits) == ("queued", HISTORY, 2)
    assert ROLES["source"] != ROLES["app"]


def test_dy7102_the_assemble_summary_counts_expired_receipts_apart_from_held_requests(
    estate,
):
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    old = receipts.digest("aged-out")
    p = estate.publisher
    p.put(estate.ready, old + ".json", p.encode(expired_receipt(old)), p.owner)
    summary = publish(estate, request)
    assert summary["held"] == 0
    assert summary["swept"] == {
        "expired": 1,
        "temporary": 0,
        "untrusted": 0,
        "unreadable": 0,
    }
    # Nothing in it names a case, an address or a scope.
    assert ADDRESS not in json.dumps(summary) and request["scope"] not in json.dumps(
        summary
    )
    # A source lost: the request is held, and no receipt expired.
    (estate.ready / (request["scope"] + ".json")).unlink()
    (p.configs["identity"]["source_directory"] / (request["scope"] + ".json")).unlink()
    p.reader[0] = p.owner
    lost = sources.run_role("assemble", p.assembler)
    assert lost["held"] == 1 and lost["swept"]["expired"] == 0


def test_dy7102_discover_as_the_source_login_also_offers_a_non_verify_row_kind(estate):
    app = Application.objects.get()
    receipt = PendingAction.objects.create(
        kind=sources.RECEIPT,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="00000000-0000-4000-8000-000000000001",
        idempotency_key=f"synthetic-receipt:{app.public_ref}",
    )
    result = discover(estate)
    assert result["examined"] == 2 and result["requested"] == 2
    assert result["refused"] == {}
    by_effect = {r["effect"]: r for r in batch_requests(estate)}
    assert set(by_effect) == {sources.VERIFY, sources.RECEIPT}
    assert by_effect[sources.RECEIPT]["action"] == receipt.pk
    assert by_effect[sources.RECEIPT]["scope"] == scope_of(receipt)
    assert by_effect[sources.RECEIPT]["stage"] == app.stage
    # Reading it changed nothing.
    row = current(estate, receipt)
    assert (row.status, row.attempts, row.last_error) == ("queued", 0, "")


@pytest.mark.parametrize(
    ("statement", "code"),
    [
        ("SELECT count(*) FROM accounts_user", "insufficient_privilege"),
        ("SELECT count(*) FROM no_such_table_dy7102", "ProgrammingError"),
    ],
)
def test_dy7102_a_discover_database_failure_reports_its_cause_code_and_fails_closed(
    estate, monkeypatch, caplog, statement, code
):
    assert discover(estate)["requested"] == 1
    batch = estate.publisher.queue / "batch.json"
    before = batch.read_bytes()

    def failing(now):
        with connection.cursor() as cursor:
            cursor.execute(statement)

    monkeypatch.setattr(cycle, "_due", failing)
    with (
        caplog.at_level(logging.WARNING, logger=cycle.logger.name),
        pytest.raises(CommandError, match="source configuration or batch unavailable"),
    ):
        discover(estate)
    messages = [r.getMessage() for r in caplog.records if r.name == cycle.logger.name]
    assert messages == [f"source role discover refused: {code}"]
    assert ADDRESS not in caplog.text and statement not in caplog.text
    # Fail closed: the previous batch is exactly as it was, and no row moved.
    assert batch.read_bytes() == before
    row = current(estate, estate.action)
    assert (row.status, row.attempts, row.last_error) == ("queued", 0, "")


# --- the deployed definition --------------------------------------------------------------------------------------

UNITS = ROOT / "deploy" / "production"
DROP_IN = "source-role.conf"
ALLOWED = {
    "Environment",
    "LoadCredential",
    "UnsetEnvironment",
    "PrivateTmp",
    "ReadWritePaths",  # dy7.21: the one place the role writes, which ProtectSystem=strict would otherwise refuse
}


def _settings(role):
    path = UNITS / f"catalyst-onboarding-source@{role}.service.d" / DROP_IN
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_dy7102_the_discover_drop_in_defines_the_source_login_and_only_that():
    lines = _settings("discover")
    assert lines[0] == "[Service]"
    assert "Environment=CATALYST_PROCESS_ROLE=source" in lines
    assert f"Environment=CATALYST_DB_USER={ROLES['source']}" in lines
    assert "Environment=CATALYST_SECRETS_DIR=%d" in lines
    credentials = sorted(
        line.split("=", 1)[1].split(":", 1)[0]
        for line in lines
        if line.startswith("LoadCredential=")
    )
    assert credentials == [
        "db_password",
        "secret_key",
    ]  # its own login and the Django key
    assert (
        "LoadCredential=db_password:/etc/catalyst/onboarding-source/secrets/source_password"
        in lines
    )
    assert (
        "UnsetEnvironment=CATALYST_DB_PASSWORD CATALYST_MAIL_PASSWORD CATALYST_VERIFICATION_KEY"
        in lines
    )
    assert "PrivateTmp=yes" in lines
    # A definition only: no unit table, no install section, no command, no identity or sandbox change.
    sections = [line for line in lines if line.startswith("[")]
    assert sections == ["[Service]"]
    assert {line.split("=", 1)[0] for line in lines[1:]} <= ALLOWED
    # A line that could carry a secret value is a credential path or a variable name, never a literal secret.
    for line in lines[1:]:
        assert not re.search(
            r"(?i)(password|secret|token|key)=[^\s%]*[A-Za-z0-9+/]{20,}", line
        )


def test_dy7102_discover_and_django_history_run_as_the_same_least_privileged_login():
    # Same login, credentials and sandbox. Only the one directory each writes differs (dy7.21), and django_history, which
    # is not root, reaches its own through a view (dy7.9.23).
    view = ("TemporaryFileSystem=", "BindReadOnlyPaths=", "BindPaths=")
    discover, history = (
        [line for line in _settings(role) if not line.startswith("ReadWritePaths=")]
        for role in ("discover", "django_history")
    )
    assert discover == [line for line in history if not line.startswith(view)]
    assert len(history) == len(discover) + len(view)
    readme = (UNITS / "README.md").read_text()
    assert "catalyst-onboarding-source@discover.service.d/source-role.conf" in readme
    row = next(
        line for line in readme.splitlines() if line.startswith("| `discover.json`")
    )
    assert "SELECT-only" in row and "CATALYST_PROCESS_ROLE=source" in row
    assert "dedicated read-only PostgreSQL role" not in readme


def test_dy7102_the_cycle_runs_one_serial_oneshot_and_installs_nothing():
    cycle_script = (UNITS / "onboarding-source-cycle").read_text()
    starts = re.findall(
        r'systemctl start "?(catalyst-onboarding-source@\S+?)"?(?:\s|$)', cycle_script
    )
    assert starts[0] == "catalyst-onboarding-source@discover.service"
    assert starts[-1] == "catalyst-onboarding-source@assemble.service"
    assert (
        "assemble" in cycle_script.rsplit("done", 1)[1]
    )  # always, even after a refused source
    assert "enable" not in cycle_script and "timer" not in cycle_script
    timers = sorted(
        path.name for path in UNITS.glob("catalyst-onboarding-source*.timer")
    )
    assert timers == [
        "catalyst-onboarding-source-cycle.timer"
    ]  # one scheduler, no per-source timers
    assert "WantedBy" not in "".join(
        path.read_text()
        for path in UNITS.glob("catalyst-onboarding-source@*.service.d/*")
    )


# --- dy7.21: every onboarding-history role has its own least-privilege unit definition ----------------------------

TEMPLATE = UNITS / "catalyst-onboarding-source@.service"
ROOT_ROLES = {
    "discover",
    "assemble",
}  # README: "Use `User=root` for discover and assemble"
DATABASE_ROLES = {
    "discover",
    "django_history",
}  # README: "Give only discover and django_history database settings"
CAPTURE_ROOT = "/srv/catalyst/onboarding-capture"
HISTORY_ROOT = "/var/lib/catalyst/onboarding-history"
BATCH = f"{HISTORY_ROOT}/batch"
SOURCES = f"{HISTORY_ROOT}/sources"
PUBLICATION = f"{HISTORY_ROOT}/publication"
SECRETS = "/etc/catalyst/onboarding-source/secrets"
# Host secrets and configuration that no onboarding role reads; each is hidden (a leading "-" skips a missing path).
HOST_HIDDEN = [
    "-/etc/intentsolutions",
    "-/etc/ssh",
    "-/etc/ssl/private",
    "-/etc/letsencrypt",
    "-/etc/sudoers",
    "-/etc/sudoers.d",
    "-/etc/shadow",
    "-/etc/gshadow",
    "-/root",
    "-/var/lib/docker",
    "-/var/lib/catalyst-v2-offhost",
]
# Every hardening directive each of the seven new drop-ins must state exactly (a missing or changed one fails).
HARDENING = {
    "PrivateNetwork": ["yes"],
    "RestrictAddressFamilies": ["AF_UNIX"],
    "AmbientCapabilities": [""],
    "PrivateDevices": ["yes"],
    "ProtectKernelTunables": ["yes"],
    "ProtectKernelModules": ["yes"],
    "ProtectKernelLogs": ["yes"],
    "ProtectControlGroups": ["yes"],
    "ProtectClock": ["yes"],
    "ProtectHostname": ["yes"],
    "ProtectProc": ["invisible"],
    "ProcSubset": ["pid"],
    "LockPersonality": ["yes"],
    "MemoryDenyWriteExecute": ["yes"],
    "RestrictRealtime": ["yes"],
    "RestrictSUIDSGID": ["yes"],
    "RestrictNamespaces": ["yes"],
    "RemoveIPC": ["yes"],
    "SystemCallArchitectures": ["native"],
    "SystemCallFilter": ["@system-service", "~@privileged @resources"],
}
# Anything that could bring a secret or a host environment into a role that needs none.
FORBIDDEN = (
    "LoadCredential",
    "LoadCredentialEncrypted",
    "ImportCredential",
    "SetCredential",
    "SetCredentialEncrypted",
    "EnvironmentFile",
    "PassEnvironment",
    "UnsetEnvironment",
)
NEW_ROLES = sorted(set(receipts.SOURCES) - DATABASE_ROLES) + ["assemble"]


def _code_roles():
    """Every role the code runs, from the registry the publishers use plus the two roles that are not sources."""
    return set(receipts.SOURCES) | ROOT_ROLES


def _entries(path):
    """The unit file as a list of (key, value) pairs; comments and blanks dropped, repeated keys kept."""
    pairs = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "[")):
            key, _, value = line.partition("=")
            pairs.append((key, value))
    return pairs


def _values(pairs, key):
    return [value for k, value in pairs if k == key]


def _words(pairs, key):
    return [word for value in _values(pairs, key) for word in value.split()]


def _drop_in_path(role):
    return UNITS / f"catalyst-onboarding-source@{role}.service.d" / DROP_IN


def _own_write(role):
    """The one path a role writes: what its code replaces or stores, from onboarding_sources.py and the cycle command."""
    return {
        "assemble": PUBLICATION,
        "discover": BATCH,  # catalyst_onboarding_cycle.discover replaces batch.json in the batch directory
    }.get(role, f"{SOURCES}/{role}")


def _effective_user(role, pairs):
    users = _values(pairs, "User")
    assert len(users) <= 1, role
    if users:
        return users[0]
    if role in ROOT_ROLES:
        return "root"  # discover: the enrollment drop-in supplies User=root (README)
    template = [v for k, v in _entries(TEMPLATE) if k == "User"]
    assert template == ["catalyst-source-%i"]
    return template[0].replace("%i", role)


def _clashes(users):
    """Roles that share a user, other than the documented root roles."""
    seen = {}
    for role, user in sorted(users.items()):
        if role not in ROOT_ROLES:
            seen.setdefault(user, []).append(role)
    return {user: roles for user, roles in seen.items() if len(roles) > 1}


def _problems(role, pairs):
    """Every way one role's drop-in exceeds its own paths, identity or network; empty when it is least-privilege."""
    problems = []
    own = _own_write(role)
    binds = _words(pairs, "BindPaths")
    if _words(pairs, "ReadWritePaths") != [own]:
        problems.append("write")
    # Discover is root and writes the batch directory as it is; every other role writes through its bind.
    if (binds != [own]) if role != "discover" else _values(pairs, "BindPaths"):
        problems.append("write")
    if role == "django_history":
        # dy7.9.23: its user cannot pass through the source root (root:root 0750), so without this view it holds everybody.
        if _words(pairs, "TemporaryFileSystem") != [f"{HISTORY_ROOT}:ro"]:
            problems.append("hide")
        if _words(pairs, "BindReadOnlyPaths") != [BATCH]:
            problems.append("read")
    if role in DATABASE_ROLES:
        # Defined earlier (dy7.9.2, dy7.10.2): they connect as the source login and write one directory.
        return problems
    for key, expected in HARDENING.items():
        if _values(pairs, key) != expected:
            problems.append("hardening " + key)
    present = {k for k, _ in pairs}
    problems += ["forbidden " + key for key in FORBIDDEN if key in present]
    if any(v.startswith("CATALYST_") for v in _values(pairs, "Environment")):
        problems.append("secret")
    if _values(pairs, "User") != [
        "root" if role == "assemble" else f"catalyst-source-{role}"
    ]:
        problems.append("user")
    if _values(pairs, "Group") != [
        "root" if role == "assemble" else f"catalyst-source-{role}"
    ]:
        problems.append("group")
    hidden = [SECRETS] + ([CAPTURE_ROOT] if role == "assemble" else []) + HOST_HIDDEN
    if _words(pairs, "InaccessiblePaths") != hidden:
        problems.append("inaccessible")
    read_only = _words(pairs, "BindReadOnlyPaths")
    if role == "assemble":
        own_reads = {SOURCES, BATCH}
        groups = set()
        capabilities = ["CAP_DAC_READ_SEARCH"]
    else:
        own_reads = {
            f"{CAPTURE_ROOT}/{role}/pins",
            f"{CAPTURE_ROOT}/{role}/captures",
            BATCH,
        }
        groups = {
            "catalyst-onboarding-config",
            "catalyst-onboarding-batch",
            f"catalyst-capture-{role}",
        }
        capabilities = []
    if set(read_only) != own_reads or len(read_only) != len(own_reads):
        problems.append("read")
    if role != "assemble":
        if _words(pairs, "TemporaryFileSystem") != [
            f"{CAPTURE_ROOT}:ro",
            f"{HISTORY_ROOT}:ro",
        ]:
            problems.append("hide")
    if set(_words(pairs, "SupplementaryGroups")) != groups or (
        role == "assemble" and _values(pairs, "SupplementaryGroups")
    ):
        problems.append("groups")
    if _values(pairs, "CapabilityBoundingSet") != [" ".join(capabilities)]:
        problems.append("capabilities")
    for key in ("NoNewPrivileges", "PrivateTmp", "ProtectSystem", "ProtectHome"):
        if _values(pairs, key):
            problems.append(
                "weakens " + key
            )  # the template's sandbox is inherited, never restated or relaxed
    return problems


def test_dy721_every_onboarding_history_role_in_the_code_has_exactly_one_drop_in():
    roles = _code_roles()
    assert len(roles) == 9
    # The role names are the code's: the launcher's case arms, the cycle's order and the health report agree with it.
    launcher = (UNITS / "onboarding-source-role").read_text()
    arms = {
        role
        for arm in re.findall(r"^\s+([a-z_|]+)\)", launcher, re.M)
        for role in arm.split("|")
    }
    assert arms == roles
    cycle_script = (UNITS / "onboarding-source-cycle").read_text()
    in_loop = set(re.search(r"for role in ([a-z_ ]+)\n", cycle_script)[1].split())
    assert in_loop == set(
        receipts.SOURCES
    )  # discover first and assemble last, outside the loop
    health = (UNITS / "app-health-report.sh").read_text()
    health_roles = set(re.search(r"for role in ([a-z_ ]+); do", health)[1].split())
    assert health_roles == roles
    # One drop-in file per role directory, and no directory for a role the code does not run.
    directories = {
        path.name.removeprefix("catalyst-onboarding-source@").removesuffix(".service.d")
        for path in UNITS.glob("catalyst-onboarding-source@*.service.d")
    }
    assert directories == roles
    for role in roles:
        files = [path.name for path in _drop_in_path(role).parent.iterdir()]
        assert files == [DROP_IN], role


def test_dy721_every_drop_in_runs_as_a_distinct_user_except_the_documented_root_roles():
    readme = (UNITS / "README.md").read_text()
    assert "Use `User=root` for discover and assemble" in readme
    users = {
        role: _effective_user(role, _entries(_drop_in_path(role)))
        for role in sorted(_code_roles())
    }
    assert {role for role, user in users.items() if user == "root"} == ROOT_ROLES
    others = {role: user for role, user in users.items() if role not in ROOT_ROLES}
    assert len(others) == 7 and _clashes(users) == {}
    for role, user in others.items():
        assert user == f"catalyst-source-{role}"
    # The assembler's root identity is explicit, because it is the one place a reader would otherwise assume a default.
    assert _values(_entries(_drop_in_path("assemble")), "User") == ["root"]


def test_dy721_no_drop_in_grants_write_outside_its_own_publication_path():
    for role in sorted(_code_roles()):
        pairs = _entries(_drop_in_path(role))
        own = _own_write(role)
        assert _words(pairs, "ReadWritePaths") == [own], role
        if role == "discover":
            # The template's ProtectSystem=strict leaves no other write, and root needs no view of its own to reach the batch.
            assert not _values(pairs, "BindPaths"), role
        else:
            assert _words(pairs, "BindPaths") == [own], role
        # Nothing makes a read path writable and no other directive widens the filesystem view.
        assert own not in _words(pairs, "BindReadOnlyPaths"), role
        assert own not in _words(pairs, "InaccessiblePaths")
    # Discover writes the batch directory and no source directory; django_history its own and not the batch.
    assert _own_write("discover") == BATCH and _own_write("django_history") != BATCH


def test_dy721_no_drop_in_has_network_unless_documented():
    for role in sorted(_code_roles() - DATABASE_ROLES):
        pairs = _entries(_drop_in_path(role))
        assert _values(pairs, "PrivateNetwork") == ["yes"], role
        assert _values(pairs, "RestrictAddressFamilies") == ["AF_UNIX"], role
    # The documented exceptions connect to the database as the source login, and nothing else does.
    readme = " ".join((UNITS / "README.md").read_text().split())
    assert "Give only discover and django_history database settings" in readme
    for role in sorted(DATABASE_ROLES):
        assert (
            f"Environment=CATALYST_DB_USER={ROLES['source']}"
            in _drop_in_path(role).read_text()
        )
    for role in sorted(_code_roles() - DATABASE_ROLES):
        assert "CATALYST_DB" not in _drop_in_path(role).read_text(), role


def test_dy721_each_drop_in_holds_only_its_own_access_and_no_secret():
    for role in NEW_ROLES:
        pairs = _entries(_drop_in_path(role))
        assert _problems(role, pairs) == [], role
        # It reads files from custodians and carries no credential, database login or provider secret.
        keys = {key for key, _ in pairs}
        assert keys.isdisjoint(FORBIDDEN), role
    # The template's sandbox, inherited by every role, is what the drop-ins must not restate or relax.
    template = dict(_entries(TEMPLATE))
    assert (
        template["NoNewPrivileges"] == "yes" and template["ProtectSystem"] == "strict"
    )
    assert template["PrivateTmp"] == "yes" and template["ProtectHome"] == "yes"
    assert "WantedBy" not in "".join(
        _drop_in_path(role).read_text() for role in _code_roles()
    )


def test_dy721_the_checks_can_fire_on_a_drop_in_that_exceeds_its_role():
    # Deleting or changing any hardening directive, from any of the seven roles, is a violation.
    for role in NEW_ROLES:
        good = _entries(_drop_in_path(role))
        assert _problems(role, good) == []
        for key in [
            *HARDENING,
            "Group",
            "User",
            "InaccessiblePaths",
            "CapabilityBoundingSet",
            "BindReadOnlyPaths",
            "ReadWritePaths",
            "BindPaths",
            *(
                []
                if role == "assemble"
                else ["TemporaryFileSystem", "SupplementaryGroups"]
            ),
        ]:
            gone = [(k, v) for k, v in good if k != key]
            assert _problems(role, gone), (role, key)
        for key in HARDENING:
            if key == "SystemCallFilter":
                one = [
                    p
                    for p in good
                    if p != ("SystemCallFilter", "~@privileged @resources")
                ]
                assert _problems(role, one), (role, key)
            assert _problems(role, [*good, (key, "no")]), (role, key)
        for key in FORBIDDEN:
            assert _problems(role, [*good, (key, "x")]), (role, key)

    role = "identity"
    good = _entries(_drop_in_path(role))

    def replaced(key, value):
        return [(k, v) for k, v in good if k != key] + [(key, value)]

    # Another source's directory, the publication directory, or a second writable path.
    assert "write" in _problems(
        role, replaced("ReadWritePaths", f"{SOURCES}/membership")
    )
    assert "write" in _problems(role, [*good, ("ReadWritePaths", PUBLICATION)])
    assert "write" in _problems(role, replaced("BindPaths", PUBLICATION))
    # A network or a wider socket family.
    assert "hardening PrivateNetwork" in _problems(
        role, replaced("PrivateNetwork", "no")
    )
    assert "hardening RestrictAddressFamilies" in _problems(
        role, replaced("RestrictAddressFamilies", "AF_INET")
    )
    # A secret, a database login, or another source's capture.
    assert "forbidden LoadCredential" in _problems(
        role, [*good, ("LoadCredential", "db_password:" + SECRETS + "/source_password")]
    )
    assert "secret" in _problems(
        role, [*good, ("Environment", f"CATALYST_DB_USER={ROLES['source']}")]
    )
    assert "read" in _problems(
        role, [*good, ("BindReadOnlyPaths", f"{CAPTURE_ROOT}/membership/pins")]
    )
    assert "hide" in _problems(
        role, [(k, v) for k, v in good if k != "TemporaryFileSystem"]
    )
    assert "inaccessible" in _problems(role, replaced("InaccessiblePaths", SECRETS))
    # Extra groups, capabilities or a relaxed template sandbox.
    assert "groups" in _problems(
        role, replaced("SupplementaryGroups", "catalyst-capture-membership")
    )
    assert "capabilities" in _problems(
        role, replaced("CapabilityBoundingSet", "CAP_CHOWN")
    )
    assert "weakens ProtectSystem" in _problems(
        role, [*good, ("ProtectSystem", "full")]
    )
    # The assembler's single capability, and a user another role already holds.
    assembler = _entries(_drop_in_path("assemble"))
    assert "capabilities" in _problems(
        "assemble",
        [(k, v) for k, v in assembler if k != "CapabilityBoundingSet"]
        + [("CapabilityBoundingSet", "CAP_DAC_OVERRIDE")],
    )
    users = {r: _effective_user(r, _entries(_drop_in_path(r))) for r in _code_roles()}
    shared = {**users, "membership": users["identity"]}
    assert _clashes(shared) == {"catalyst-source-identity": ["identity", "membership"]}
    assert _effective_user(role, replaced("User", "root")) == "root"
    # The two database roles are held to their one writable path as well.
    for db_role in DATABASE_ROLES:
        db = _entries(_drop_in_path(db_role))
        assert _problems(db_role, db) == []
        assert _problems(db_role, [(k, v) for k, v in db if k != "ReadWritePaths"]) == [
            "write"
        ]
        assert _problems(db_role, [*db, ("ReadWritePaths", PUBLICATION)]) == ["write"]
    history = _entries(_drop_in_path("django_history"))
    for key, problem in (
        ("BindPaths", "write"),
        ("TemporaryFileSystem", "hide"),
        ("BindReadOnlyPaths", "read"),
    ):
        assert _problems("django_history", [p for p in history if p[0] != key]) == [
            problem
        ]


def test_dy7923_the_service_manager_remembers_every_run_the_health_report_asks_about():
    """systemd forgets a unit that ended well unless another unit names it, and the report calls a source without a last run
    stale. So the unit of the whole run names each unit it starts; the timer names that one."""
    cycle_unit = _entries(UNITS / "catalyst-onboarding-source-cycle.service")
    named = {word for word in _words(cycle_unit, "After") if "onboarding" in word}
    script = (UNITS / "onboarding-source-cycle").read_text()
    script = "\n".join(
        line for line in script.splitlines() if not line.lstrip().startswith("#")
    )
    started = set(
        re.findall(r"systemctl start (catalyst-onboarding-[a-z@_]+)\.service", script)
    )
    for name, words, body in re.findall(
        r"for (\w+) in ([^\n]+)\ndo\n(.*?)\ndone", script, re.S
    ):
        for unit in re.findall(
            r'systemctl start "(catalyst-onboarding-[a-z]+@)\$\{(\w+)\}\.service"', body
        ):
            assert unit[1] == name
            started |= {unit[0] + word for word in words.split()}
    assert len(started) == 19 and named == {f"{unit}.service" for unit in started}
    assert ("Unit", "catalyst-onboarding-source-cycle.service") in _entries(
        UNITS / "catalyst-onboarding-source-cycle.timer"
    )
    # Every unit the report asks about is among them, and nothing here would start a unit or tie one to another's failure.
    report = (UNITS / "app-health-report.sh").read_text()
    roles = re.search(r"for role in ([a-z_ ]+); do", report)[1].split()
    asked = {f"catalyst-onboarding-source@{role}.service" for role in roles}
    asked |= set(
        re.findall(r"unit=(catalyst-onboarding-supply@[a-z]+\.service)", report)
    )
    assert len(asked) == 13 and asked < named
    assert not {key for key, _ in cycle_unit} & {
        "Wants",
        "Requires",
        "BindsTo",
        "PartOf",
        "Upholds",
    }


def test_dy721_a_cycle_that_publishes_nothing_says_why_by_code_and_count(estate):
    """A silent no-publish is visible: `held` is counted per closed reason, never per value, path or scope."""
    p = estate.publisher
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    for role in sources.STREAMS:
        p.capture(role, request, _streams(role, request), int(time.time()))
    cfg = p.configs["identity"]
    p.reader[0] = p.uids["identity"]
    pin = cfg["pins"] / (request["scope"] + ".json")
    saved = json.loads(pin.read_bytes())

    def held():
        result = sources.run_role("identity", cfg, cycle.native)
        assert (result["requested"], result["held"]) == (1, 1)
        # Codes and counts only: nothing about the case, the scope or the path.
        assert request["scope"] not in json.dumps(result) and str(pin) not in str(
            result
        )
        return result["reasons"]

    pin.unlink()  # the custodian has supplied no pin
    assert held() == {"held_no_pin": 1}
    p.put(
        cfg["pins"],
        pin.name,
        p.encode({**saved, "complete": False}),
        cfg["capture_uid"],
    )  # a pin that says the capture is incomplete
    assert held() == {"held_pin_invalid": 1}
    p.put(
        cfg["pins"],
        pin.name,
        p.encode({**saved, "dataset": "another-dataset"}),
        cfg["capture_uid"],
    )
    assert held() == {"held_pin_invalid": 1}
    # The healthy case reports no reason at all, and a count is never mistaken for one.
    p.put(cfg["pins"], pin.name, p.encode(saved), cfg["capture_uid"])
    ok = sources.run_role("identity", cfg, cycle.native)
    assert (ok["held"], ok["reasons"]) == (0, {})
    # The source's own directory is gone: not a missing pin.
    shutil.rmtree(cfg["source_directory"])
    assert held() == {"held_unreadable_root": 1}
    # The assembler, reading the seven directories, names a missing source file apart from an unreadable root.
    p.reader[0] = p.owner
    assembled = sources.run_role("assemble", p.assembler)
    assert assembled["held"] == 1 and assembled["reasons"] == {"held_no_source_file": 1}


@pytest.mark.parametrize(
    "exc, stage, code",
    [
        (OSError(), "root", "held_unreadable_root"),
        (FileNotFoundError(), "root", "held_unreadable_root"),
        (KeyError("capture_uid"), "config", "held_bad_config"),
        (FileNotFoundError(), "pin", "held_no_pin"),
        (ValueError("unqualified source evidence"), "pin", "held_pin_invalid"),
        (FileNotFoundError(), "capture", "held_no_capture"),
        (ValueError("unqualified source evidence"), "capture", "held_capture_invalid"),
        (ValueError("unqualified source evidence"), "native", "held_native_refused"),
        (OSError(), "store", "held_unwritable"),
        (FileNotFoundError(), "assemble", "held_no_source_file"),
        (PermissionError(), "assemble", "held_unreadable_root"),
        (
            ValueError("untrusted publication permissions"),
            "assemble",
            "held_unreadable_root",
        ),
        (
            ValueError("invalid source observations"),
            "assemble",
            "held_invalid_observations",
        ),
    ],
)
def test_dy721_every_hold_stage_maps_to_one_closed_code(exc, stage, code):
    assert sources.hold_code(exc, stage) == code
