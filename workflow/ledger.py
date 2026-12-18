"""Pending-action ledger mechanics (ADR-03, D-16; 005 S1.4 rules 1-8). Subject-generic: this module
imports no domain app; each action kind's handler (settings.CATALYST_ACTION_HANDLERS, a fixed mapping in
code) supplies the domain side.

1. Claim: one short transaction selects one due row with SKIP LOCKED (queued and due, or running with an
   expired lease, both by the database clock), skips automated kinds whose subject is paused, sets a new
   lease token and expiry and counts the attempt, and commits. Kinds without a handler are never claimed,
   so unknown work is neither executed nor retried in a loop; it stays queued and visible.
2. Poison: a claimable row whose attempts already reached the maximum (a worker died on every attempt) is
   claimed without counting another attempt and finished as failed (redeliverable kinds) or uncertain
   (all others) without running the handler, with a history event.
3. The handler runs outside any transaction and never calls a sink or provider while holding row locks.
   A database outage propagates to the worker loop, which reconnects; the claim is then recovered by lease
   expiry. Nothing renews the lease while a handler runs (the worker's liveness file, 6B.4, is separate and only
   reports that the process is alive): a handler that outlives its lease can be reclaimed while still running
   (and, on the final attempt, finished by the poison rule); the fence then discards its result.
4. Result: `finish` is one fenced transaction. It first locks the subject through the handler (domain
   rows before the action row, the order intake and confirmation use), then updates the action only where
   it is still running under the same lease token, then writes the handler's outbound record and history.
   If the fence matches no row the whole transaction rolls back: a stale worker leaves no completion, no
   outbound record and no history event.

P2 additions (016 A-7, owner decision D-28):
- `finish(..., due_in=...)` schedules a returned (`queued`) action at the database clock plus `due_in`, so a
  deferral (a refunded attempt, a channel fault) never loops hot. This is A-7's `due_at` argument,
  expressed as an offset because application clocks are never trusted.
- `finish(status=held)` is non-terminal: it sets no `completed_at`.
- `fence(claim)` checks that the claim still holds its lease and extends it, inside the caller's
  transaction, without finishing the action; a lost lease raises `LeaseLost` so the caller rolls back.

Owner decision 2026-12-18 (the 72-hour wait is no longer the gate to an exception): a wait carries a cause. A required
receipt with no receipt source at all is held at its first look as `SOURCE_UNAVAILABLE`; a wait on an owned case-level
condition never takes the limit; any other wait backs off to `CATALYST_SOURCE_WAIT_LIMIT_SECONDS` (six hours by default).
Both holds are released by the one function in `workflow/release_held.py`, and Bob's sweep opens the owned exception.

dy7.10.1 addition: `source_wait` is the one place an action that has not dispatched waits for source evidence it
was not given. It backs off in the same row, counts the waits (`source_waits`, `source_wait_since`), records the first
wait and the limit, and past the limit holds the row. It adds no kind, handler or queue. Every other outcome of `finish`
resets the counters (when the claim saw any), and so does every release of a held row back to queued (owner activation, the reminder release), so a
released or recovered row backs off from the base again and a later, unrelated wait gets a fresh limit clock. The
ledger never requeues a row held as `SOURCE_WAIT_EXCEEDED`: only an explicit owner or authorized release does
(`workflow/release_held.py`, bbl.12: the owner's `release_wait_exceeded` command and Bob's step in the coordinator sweep run
the same function, which requeues only when a current receipt exists, and never writes DONE).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import InterfaceError, OperationalError, transaction
from django.db.models import DurationField, Exists, ExpressionWrapper, F, OuterRef, Q
from django.db.models.functions import Coalesce, Now
from django.utils.module_loading import import_string

from .models import AutomationPause, PendingAction

logger = logging.getLogger(__name__)
Status = PendingAction.Status

# The reason a row that waited for source evidence past CATALYST_SOURCE_WAIT_LIMIT_SECONDS is held with (dy7.10.1).
SOURCE_WAIT_EXCEEDED = "onboarding_history_wait_exceeded"
# The reason a row is held with at its first look when its receipt is required and the receipt source does not exist at
# all (no directory mounted), so no passage of time can make one appear (owner decision 2026-12-18).
SOURCE_UNAVAILABLE = "onboarding_history_source_unavailable"
# Both are held waits for source evidence: only an explicit owner or authorized release (workflow/release_held.py) moves them.
SOURCE_WAIT_HELD = (SOURCE_WAIT_EXCEEDED, SOURCE_UNAVAILABLE)
# Why a wait waits (owner decision 2026-12-18): a CONDITION is an owned case-level record that clears by itself (pause,
# hold, open item, restore hold) and never takes the limit; UNAVAILABLE is a required receipt with no source to publish
# one and is held at once; TRANSIENT is the rest, backed off to the limit.
CONDITION = "condition"
UNAVAILABLE = "unavailable"
TRANSIENT = "transient"


@dataclass(frozen=True)
class Claim:
    id: int
    kind: str
    subject_type: str
    subject_id: uuid.UUID
    input_ref: str
    lease_token: uuid.UUID
    attempt: int  # the attempt this claim is; equals the row's attempts after the claim
    max_attempts: int
    exhausted: bool = (
        False  # claimed under the poison rule: finish it, never run the handler
    )
    # The row carried source-wait counters when it was claimed (dy7.10.1). They are written only by `source_wait`, in
    # the fenced finish of the lease holder, so while the lease is held this snapshot is authoritative; `finish` resets
    # the counters only when it is true, so a restricted role whose rows never wait needs no grant on those columns.
    has_source_waits: bool = False

    @property
    def final(self) -> bool:
        return self.attempt >= self.max_attempts


class LeaseLost(Exception):
    """The action is no longer running under this claim's lease token."""


class SubjectPaused(Exception):
    """A new external request was withheld after the subject was paused mid-attempt."""


class AwaitingSourceEvidence(Exception):
    """This attempt has not dispatched and is waiting for an independently supplied receipt."""

    def __init__(self, reason="", cause=None):
        super().__init__(reason)
        self.cause = cause or TRANSIENT


class LeftForRecovery(Exception):
    """Raised by a handler whose external effect may have happened but whose result could not be recorded.
    The action stays `running`; lease expiry hands it to the next claim (D-20 for redeliverable kinds)."""


def handlers() -> dict:
    registry = {}
    for kind, path in settings.CATALYST_ACTION_HANDLERS.items():
        handler = import_string(path)()
        if handler.kind != kind:
            raise ValueError(
                f"handler {path} declares kind {handler.kind!r}, registered as {kind!r}"
            )
        registry[kind] = handler
    return registry


def _after_claim_select(action_id: int) -> None:
    """Test seam (TEST-S1-19): called inside the claim transaction while the row is locked. No-op."""


def claim_next(registry=None) -> Claim | None:
    registry = registry if registry is not None else handlers()
    if not registry:
        return None
    automated = [kind for kind, h in registry.items() if h.automated]
    from config.backup import RESTORE_HOLD

    # After a restore nothing runs until catalyst_post_restore lifts the hold (026 section 6); checked inside the
    # claim query, so it is atomic with the claim (PR #67 review).
    held = AutomationPause.objects.filter(
        subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
    )
    paused = AutomationPause.objects.filter(
        subject_type=OuterRef("subject_type"), subject_id=OuterRef("subject_id")
    )
    lease = timedelta(seconds=settings.CATALYST_WORKER_LEASE_SECONDS)
    with transaction.atomic():
        row = (
            PendingAction.objects.select_for_update(skip_locked=True, of=("self",))
            .annotate(paused=Exists(paused))
            .filter(kind__in=list(registry))
            .filter(~Exists(held))
            .filter(
                Q(status=Status.QUEUED, due_at__lte=Now())
                | Q(status=Status.RUNNING, lease_expires_at__lte=Now())
            )
            .exclude(Q(paused=True) & Q(kind__in=automated))
            .order_by("due_at", "id")
            .first()
        )
        if row is None:
            return None
        _after_claim_select(row.pk)
        exhausted = row.attempts >= row.max_attempts
        token = uuid.uuid4()
        PendingAction.objects.filter(pk=row.pk).update(
            status=Status.RUNNING,
            lease_token=token,
            lease_expires_at=Now() + lease,
            updated_at=Now(),
            attempts=F("attempts") if exhausted else F("attempts") + 1,
        )
    return Claim(
        id=row.pk,
        kind=row.kind,
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        input_ref=row.input_ref,
        lease_token=token,
        attempt=row.attempts if exhausted else row.attempts + 1,
        max_attempts=row.max_attempts,
        exhausted=exhausted,
        has_source_waits=row.source_waits > 0 or row.source_wait_since is not None,
    )


def retry_delay(attempt: int) -> timedelta:
    """Bounded backoff: the base delay doubled per attempt, at most eight times the base."""
    return timedelta(
        seconds=settings.CATALYST_WORKER_RETRY_SECONDS * min(2 ** (attempt - 1), 8)
    )


def finish(
    claim: Claim,
    handler,
    *,
    status,
    error: str = "",
    write=None,
    refund_attempt: bool = False,
    due_in: timedelta | None = None,
    keep_source_waits: bool = False,
) -> bool:
    """Record a result under the lease fence (module docstring, rule 4). `status` queued means retry after
    the backoff, or after `due_in` when given; `held` is non-terminal. `error` must already be sanitized (a
    reason code or exception class name, never data). Returns False, having changed nothing, if the lease
    was lost. Any outcome but a source wait (`keep_source_waits`, set only by `source_wait`) resets the row's
    source-wait counters, so the next wait of a row that moved on starts from the base with a fresh limit clock. The
    reset is part of the fenced update only when the claim saw counters (`Claim.has_source_waits`): PostgreSQL checks
    the column UPDATE privilege for every column named in SET, and the fetcher role, which finishes its own rows, has
    no grant on these two columns by design (9kg.24)."""
    fields = {
        "status": status,
        "lease_token": None,
        "lease_expires_at": None,
        "last_error": error,
        "updated_at": Now(),
    }
    if claim.has_source_waits and not keep_source_waits:
        fields["source_waits"] = 0
        fields["source_wait_since"] = None
    if status == Status.QUEUED:
        if due_in is not None:
            delay = due_in
        else:
            delay = timedelta(0) if refund_attempt else retry_delay(claim.attempt)
        fields["due_at"] = Now() + delay
    elif status != Status.HELD:
        fields["completed_at"] = Now()
    if refund_attempt:  # the attempt did not count: a pause found at the check, or a channel fault (016 A3)
        fields["attempts"] = F("attempts") - 1
    try:
        with transaction.atomic():
            handler.lock_subject(claim)
            fenced = PendingAction.objects.filter(
                pk=claim.id, status=Status.RUNNING, lease_token=claim.lease_token
            )
            if fenced.update(**fields) != 1:
                raise LeaseLost
            if write is not None:
                write()
    except LeaseLost:
        logger.warning(
            "action %s (%s) attempt %s: lease lost; result discarded",
            claim.id,
            claim.kind,
            claim.attempt,
        )
        return False
    return True


def fence(claim: Claim, beat: bool = True) -> None:
    """Inside the caller's transaction: confirm the claim still holds its lease and extend it (016 A-7).
    Raises LeaseLost when another claim owns the action, so the caller's transaction rolls back. `beat=False` (the
    lease keeper's renewals, oc4.9) leaves the worker-alive file alone: a background renewal says nothing about whether
    the worker's own thread is making progress."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("fence() must run inside the transaction it protects")
    lease = timedelta(seconds=settings.CATALYST_WORKER_LEASE_SECONDS)
    fenced = PendingAction.objects.filter(
        pk=claim.id, status=Status.RUNNING, lease_token=claim.lease_token
    )
    if fenced.update(lease_expires_at=Now() + lease, updated_at=Now()) != 1:
        raise LeaseLost
    if beat:
        from workflow import heartbeat

        heartbeat.beat(
            settings.CATALYST_WORKER_HEARTBEAT_FILE
        )  # a long action that renews its lease is alive (6B.4)


def fence_subject(claim, *, kind, subject_type, subject_id):
    """Require a currently held lease for this registered action and exact business subject."""
    if (
        claim is None
        or not PendingAction.objects.filter(
            pk=claim.id,
            kind=kind,
            subject_type=subject_type,
            subject_id=subject_id,
            status=Status.RUNNING,
            lease_token=claim.lease_token,
        ).exists()
    ):
        raise LeaseLost
    fence(claim)


def _failure_status(claim, handler):
    if handler.redeliverable:
        return Status.FAILED
    # Some non-redeliverable handlers reserve every dispatch durably before network
    # I/O. A claim lost before that boundary can exhaust without any external effect.
    reserved = getattr(handler, "may_have_dispatched", None)
    if reserved is not None and not reserved(claim):
        return Status.FAILED
    return Status.UNCERTAIN


def fail_or_retry(claim: Claim, handler, error: str, write=None) -> bool:
    status = _failure_status(claim, handler) if claim.final else Status.QUEUED
    return finish(claim, handler, status=status, error=error, write=write)


def source_wait_delay(waits: int) -> timedelta:
    """The wait before the next look after `waits` earlier waits: the base doubled per wait, never past the cap."""
    exponent = min(
        waits, 32
    )  # the cap is reached long before; this only keeps the integer small
    return timedelta(
        seconds=min(
            settings.CATALYST_SOURCE_WAIT_BASE_SECONDS * 2**exponent,
            settings.CATALYST_SOURCE_WAIT_CAP_SECONDS,
        )
    )


def source_wait(
    claim: Claim, handler, *, reason: str, write=None, cause: str = TRANSIENT
) -> bool:
    """An attempt that has not dispatched waits for independently supplied source evidence (dy7.10.1).

    The attempt is given back and the row is queued again after `source_wait_delay`, so the wait neither spends the
    attempt bound nor loops hot. The first wait stamps `source_wait_since` and records `source_wait_started`. Once the
    database clock is `CATALYST_SOURCE_WAIT_LIMIT_SECONDS` past that stamp, the row is finished HELD as
    `SOURCE_WAIT_EXCEEDED` and `source_wait_limit_reached` is recorded: never FAILED (a redeliverable kind would be
    redelivered) and never DONE (that would claim a prior-onboarding check that never happened). A held row is never
    queued again by the ledger; an owner or an agent releases it. `reason` is the sanitized code the wait carries;
    `write(code)` runs in the same fenced transaction after the counters, given the code the row now carries (`reason`,
    or `SOURCE_WAIT_EXCEEDED`). `cause` (owner decision 2026-12-18) says why it waits: `UNAVAILABLE` holds the row at its
    first look as `SOURCE_UNAVAILABLE` (nothing can publish the receipt it needs, so looking again is no work at all) and
    `CONDITION` never takes the limit (an owned record clears it); only `TRANSIENT` runs to the limit. Returns False,
    having changed nothing, if the lease was lost."""
    row = (
        PendingAction.objects.filter(
            pk=claim.id, status=Status.RUNNING, lease_token=claim.lease_token
        )
        .annotate(
            waited=ExpressionWrapper(
                Now() - F("source_wait_since"), output_field=DurationField()
            )
        )
        .values("source_waits", "source_wait_since", "waited")
        .first()
    )
    if row is None:
        logger.warning(
            "action %s (%s) attempt %s: lease lost; source wait discarded",
            claim.id,
            claim.kind,
            claim.attempt,
        )
        return False
    waits = row["source_waits"]
    waited = row["waited"]
    limit = timedelta(seconds=settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS)
    unavailable = cause == UNAVAILABLE
    if unavailable or (
        cause != CONDITION and row["source_wait_since"] is not None and waited >= limit
    ):
        held_as = SOURCE_UNAVAILABLE if unavailable else SOURCE_WAIT_EXCEEDED

        def exceeded():
            handler.record(
                claim,
                "source_wait_source_unavailable"
                if unavailable
                else "source_wait_limit_reached",
                {"reason": reason, "waits": waits, "kind": claim.kind},
            )
            if write is not None:
                write(held_as)

        return finish(
            claim,
            handler,
            status=Status.HELD,
            error=held_as,
            refund_attempt=True,  # nothing was dispatched: a later release finds the attempts it had
            keep_source_waits=True,  # the count and the start stay as the record until a release resets them
            write=exceeded,
        )

    def waiting():
        PendingAction.objects.filter(pk=claim.id).update(
            source_waits=F("source_waits") + 1,
            source_wait_since=Coalesce(F("source_wait_since"), Now()),
        )
        if waits == 0:
            handler.record(
                claim, "source_wait_started", {"reason": reason, "kind": claim.kind}
            )
        if write is not None:
            write(reason)

    return finish(
        claim,
        handler,
        status=Status.QUEUED,
        error=reason,
        refund_attempt=True,
        due_in=source_wait_delay(waits),
        keep_source_waits=True,
        write=waiting,
    )


def run_one(registry=None) -> bool:
    """Claim and process at most one action. Returns False when nothing was claimable."""
    registry = registry if registry is not None else handlers()
    claim = claim_next(registry)
    if claim is None:
        return False
    handler = registry[claim.kind]
    if claim.exhausted:
        status = _failure_status(claim, handler)
        logger.warning(
            "action %s (%s): attempts exhausted at %s; not run again",
            claim.id,
            claim.kind,
            claim.attempt,
        )
        finish(
            claim,
            handler,
            status=status,
            error="attempts exhausted",
            write=lambda: handler.record(
                claim, "action_attempts_exhausted", {"attempts": claim.attempt}
            ),
        )
        return True
    try:
        handler.run(claim)
    except OperationalError, InterfaceError:
        raise  # the database is unavailable: the loop reconnects, and lease expiry recovers the claim
    except AwaitingSourceEvidence as waiting:
        source_wait(claim, handler, reason=str(waiting), cause=waiting.cause)
    except SubjectPaused:
        # The interrupted attempt may already have consumed provider capacity. Preserve
        # its number and reservations. The normal claim filter waits for authorized resume.
        def interrupted():
            handler.record(
                claim, "action_paused_during_attempt", {"attempt": claim.attempt}
            )
            if claim.final:
                PendingAction.objects.filter(pk=claim.id).update(
                    max_attempts=F("max_attempts") + 1
                )

        finish(
            claim,
            handler,
            status=Status.QUEUED,
            error="automation_paused",
            write=interrupted,
        )
    except LeftForRecovery as exc:
        logger.warning(
            "action %s (%s) attempt %s: result not recorded (%s); left for lease recovery",
            claim.id,
            claim.kind,
            claim.attempt,
            type(exc.__cause__).__name__,
        )
    except Exception as exc:  # a handler defect: sanitized, bounded by the attempt count, never swallowed silently
        error = type(exc).__name__
        logger.error(
            "action %s (%s) attempt %s raised %s",
            claim.id,
            claim.kind,
            claim.attempt,
            error,
        )
        fail_or_retry(
            claim,
            handler,
            f"handler raised {error}",
            write=lambda: handler.record(
                claim,
                "action_failed",
                {"attempt": claim.attempt, "error": error, "final": claim.final},
            ),
        )
    return True
