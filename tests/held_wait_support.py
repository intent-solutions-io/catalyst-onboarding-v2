"""Shared helpers for the bbl.12 release tests, kept out of any test module so importing them adds no test module to
`scripts/select_tests.py`'s reach graph. Synthetic only."""

import threading
import time
from datetime import timedelta

from django.db import DatabaseError, connection, transaction
from django.db.models.functions import Now

from correspondence.models import StaffItem
from correspondence.staff_items import open_item
from workflow import ledger, release_held
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction

WAIT = ledger.SOURCE_WAIT_EXCEEDED


def publish(monkeypatch, *rows):
    """A current receipt for each row's own scope, through the guard's reader (the one seam a test has to the mount)."""
    stamp = int(time.time())
    published = {}
    for row in rows:
        request = cycle._request(row)
        published[request["scope"]] = {
            source: {
                "scope": request["scope"],
                "finding": finding,
                "receipt_sha256": receipts.digest(source),
                "observed_at": stamp,
                "expires_at": stamp + 180,
            }
            for source, finding in receipts.required_findings(request["effect"]).items()
        }
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    monkeypatch.setattr(guard, "read_receipt", lambda key: published.get(key))
    return published


def publishable(row) -> bool:
    """Whether a source can still attest the row: the request resolves and the native observer accepts it, exactly what
    the cycle's discovery and the sources do before a receipt exists."""
    from django.core.exceptions import ObjectDoesNotExist, ValidationError

    try:
        cycle.native(cycle._request(row))
    except ValueError, KeyError, TypeError, ObjectDoesNotExist, ValidationError:
        return False
    return True


def assert_wait_item_never_blocks_the_release(row, app, monkeypatch):
    """H1: Bob's own `agent_wait_exceeded` item is open while the row is held, and it must not stop the receipt that
    frees the row. Any other open item still does."""
    PendingAction.objects.filter(pk=row.pk).update(
        status="held",
        last_error=WAIT,
        source_waits=5,
        source_wait_since=Now() - timedelta(hours=80),
    )
    row.refresh_from_db()
    other = open_item(
        "synthetic_review", f"synthetic_review:{app.public_ref}", application=app
    )
    assert not publishable(row)  # a different open item still blocks
    blocked = release_held.release(
        row.pk, hold="wait_exceeded", by=release_held.BOB, apply=True, approval_ref="r1"
    )
    assert not blocked.released
    row.refresh_from_db()
    assert (row.status, row.last_error) == ("held", WAIT)
    StaffItem.objects.filter(pk=other.pk).update(status="resolved")
    open_item("agent_wait_exceeded", f"held_wait:{app.public_ref}", application=app)
    assert StaffItem.objects.filter(
        application=app, reason_code="agent_wait_exceeded", status="open"
    ).exists()
    assert publishable(row)  # the receipt can still be published
    publish(monkeypatch, row)
    freed = release_held.release(
        row.pk, hold="wait_exceeded", by=release_held.BOB, apply=True, approval_ref="r1"
    )
    assert freed.released, freed
    row.refresh_from_db()
    assert (row.status, row.last_error) == ("queued", "")


def held_elsewhere(model, pk, *, nowait=False):
    """Hold `model` row `pk` in another transaction until released; returns (release, thread). With `nowait` instead,
    returns whether the row is locked by someone else (a probe in its own connection)."""
    if nowait:
        result = []

        def probe():
            try:
                with transaction.atomic():
                    model.objects.select_for_update(nowait=True).get(pk=pk)
                result.append(False)
            except DatabaseError:
                result.append(True)
            finally:
                connection.close()

        thread = threading.Thread(target=probe)
        thread.start()
        thread.join(30)
        return result[0]
    held, release = threading.Event(), threading.Event()

    def holder():
        try:
            with transaction.atomic():
                model.objects.select_for_update().get(pk=pk)
                held.set()
                release.wait(30)
        finally:
            connection.close()

    thread = threading.Thread(target=holder)
    thread.start()
    assert held.wait(30)
    return release, thread
