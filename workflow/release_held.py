"""Release a ledger row that is held, once the cause it was held for no longer stands (bbl.12).

One function, two callers: the owner's `release_wait_exceeded` command (dry run unless `--apply --approval-ref`) and
Bob's deterministic step in the coordinator sweep (`config.authority` action `release_held_wait`, owner decision
2026-12-10). It adds no queue, kind, handler or job: a release moves the one row that already owns the obligation from
`held` back to `queued`, and the worker claims it like any queued row, re-guards at dispatch and decides.

Two holds, each with its own selector and refusal codes, never mixed:

- `wait_exceeded`: held with `ledger.SOURCE_WAIT_EXCEEDED` after the source-evidence wait limit, or with
  `ledger.SOURCE_UNAVAILABLE` at its first look because no receipt source exists. Released only when the
  guard's read-only receipt lookup (`onboarding_guard.receipt_disposition`) now finds a current receipt for that row's
  own scope (the scope the cycle requests and the worker's guard asks about). A missing receipt never establishes
  absence and an aged-out one never authorizes: both are `receipt_still_absent`. While the owner's V2-records mode is in
  force (9kg.111.1) a V2-native case's eligible effect has no receipt to find: the guard's own mode answer is used
  instead (a wait is `receipt_still_absent` too, any other refusal `guard_refused`); an imported case keeps the receipt.
- `outside_authority`: held by the a28.5 services (`issue_nda`, `advance_agreements` issuing the User Agreement, `countersign_agreement`,
  `provision_welcome_password`) while `authority.system_permitted` refused. Released only when it passes again. The
  automatic mailbox release (`auto_release`) is queued for a recheck rather than held, so it needs no release.

A stopped case, an open identity hold and a live sibling (another queued, running or older releasable row for the same
obligation, as `enqueue_advance`, `countersign.enqueue` and the NDA's one-per-case key identify it) refuse as well. A hold
path that already gave the dispatch's attempt back (the first NDA, the password welcome) is not refunded a second time.

The release locks the application, then the row, re-reads every precondition under both locks and writes with a
compare-and-set on `held` plus the expected `last_error`. It never writes DONE or FAILED, never replays an effect and
never resolves a wait by deciding nothing was owed: it only makes the row claimable again. The audit is an
`ApplicationEvent` (`source_wait_released` or `authority_hold_released`) written in the same transaction, which also
resolves the case's `agent_wait_exceeded` item when no wait-exceeded row of the case remains. Codes and counts only.

Locks (bead a28.16). The two callers differ on purpose:

- the owner's command is interactive and owner-run, so it keeps the blocking `select_for_update` on the application and
  then the row (`_release_blocking`): it waits for a case another writer holds, and answers when it has the locks;
- Bob's step runs inside the coordinator sweep's fenced finish, where a wait would stall the whole sweep behind one
  contended case while it holds every application it already locked. So `_release_without_waiting` evaluates every
  precondition first with no lock (a refusal never locks anything), then takes the application and then the row with
  `skip_locked` (the order `ledger.finish` uses) and re-reads every precondition under them with the same
  compare-and-set. A case or row another transaction holds answers `lock_skipped`: transient, never a refusal, so it
  opens no item and escalates nothing, and it waits for the next sweep. A lock the write needs after those two (the case
  item) that does not come within the transaction's `lock_timeout` answers `lock_unavailable`, also transient.
  `assessments.coordinator.release_held_rows` (the step) sets that timeout (`step_lock_timeout`) and caps the rows it
  examines per sweep (`MAX_EXAMINED`).
"""

from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import (
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import OperationalError, transaction
from django.db.models import F, Q
from django.db.models.functions import Greatest, Now

from agreements.completion import stopped
from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from config import authority
from correspondence.models import StaffItem
from correspondence.staff_items import HELD_WAIT_REASON, identity_held, resolve_item

from . import ledger
from . import onboarding_guard as guard
from .models import AutomationPause, PendingAction
from .onboarding_sources import V2_RECORDS_ELIGIBLE, VERIFY
from .standing_backfill import _lock_timeout

Status = PendingAction.Status

ACTION = "release_held_wait"
WAIT_EXCEEDED = "wait_exceeded"
OUTSIDE_AUTHORITY = "outside_authority"
# The `last_error` values each hold covers. A wait-exceeded release also covers the row held at its first look because no
# receipt source exists (owner decision 2026-12-18): the same release, the same receipt rule.
HOLDS = {
    WAIT_EXCEEDED: ledger.SOURCE_WAIT_HELD,
    OUTSIDE_AUTHORITY: ("outside_authority",),
}
EVENTS = {
    WAIT_EXCEEDED: "source_wait_released",
    OUTSIDE_AUTHORITY: "authority_hold_released",
}
OWNER = "owner"
BOB = "bob"
OWNER_ACTOR = "owner_command:release_wait_exceeded"
BOB_ACTOR = authority.system_actor(ACTION)
# Bob's standing approval reference, recorded in code (owner decision 2026-12-10). It stands for the owner's go to the
# deterministic release below; it widens nothing the preconditions do not already allow.
STANDING_APPROVAL = "owner-decision-2026-12-10-bob-releases-held-rows"
# The case-level item: one per case while a wait-exceeded row is held. Bob owns the first (it is `technical` to the
# coordinator and stays out of the owner's list); the second is the owner's, opened only on escalation.
ITEM_REASON = HELD_WAIT_REASON
ITEM_KEY = "held_wait:"
ESCALATED_KEY = "held_wait_escalated:"
# The refusals a later sweep resolves by itself, so they never hand the case to the owner.
TRANSIENT = frozenset(
    {
        "receipt_still_absent",
        "changed",
        "not_held",
        "live_sibling",
        "lock_skipped",
        "lock_unavailable",
    }
)
# Bob's two outcomes for a case or row another writer holds (bead a28.16): neither is a refusal and neither is remembered.
LOCK_SKIPPED = "lock_skipped"
LOCK_UNAVAILABLE = "lock_unavailable"
LOCK_OUTCOMES = frozenset({LOCK_SKIPPED, LOCK_UNAVAILABLE})
LOCK_TIMEOUT = (
    "2s"  # the backstop for a lock Bob's write takes after the application and the row
)
MAX_EXAMINED = 200  # held rows Bob examines per sweep; the rest wait for the next one, which starts after the last case


@dataclass(frozen=True)
class Outcome:
    code: str
    reason: str = ""  # the guard's own code when it refused (`guard_refused`); never a value from the case

    @property
    def released(self) -> bool:
        return self.code == "released"


def held_rows(hold: str):
    """The held rows of one hold, application subjects only (a case-level item needs a case)."""
    return PendingAction.objects.filter(
        status=Status.HELD,
        last_error__in=HOLDS[hold],
        subject_type="application",
    )


def authority_kinds() -> dict:
    """The ledger kinds that hold as `outside_authority`, and the matrix action each consults."""
    runs = authority.SYSTEM_RUNS
    return {
        runs["issue_nda"].kind: "issue_nda",
        runs["issue_user_agreement"].kind: "issue_user_agreement",
        runs["countersign_agreement"].kind: "countersign_agreement",
        runs["deliver_one_time_password"].kind: "deliver_one_time_password",
    }


# The hold paths that already gave the dispatch's attempt back when they held the row. A release gives an attempt back
# only for the others (`advance_agreements` and `countersign_agreement` hold through a plain HELD finish), so a hold
# followed by a release leaves the attempt count where it was before the claim, never one lower.
REFUNDED_AT_HOLD = frozenset(
    {
        authority.SYSTEM_RUNS["issue_nda"].kind,
        authority.SYSTEM_RUNS["deliver_one_time_password"].kind,
    }
)


def _identity(row):
    """The filter that names one obligation of the case, as the code that enqueues the kind dedupes it: the agreement
    advance by case (`completion.enqueue_advance`), the countersign by its instance (`countersign.enqueue`), the first
    NDA by case (one per case), and any other kind by its own input."""
    base = {
        "kind": row.kind,
        "subject_type": "application",
        "subject_id": row.subject_id,
    }
    if row.kind == authority.SYSTEM_RUNS["countersign_agreement"].kind:
        return {"kind": row.kind, "input_ref": row.input_ref}
    if row.kind in (
        authority.SYSTEM_RUNS["issue_user_agreement"].kind,
        authority.SYSTEM_RUNS["issue_nda"].kind,
    ):
        return base
    return {**base, "input_ref": row.input_ref}


def _live_sibling(row) -> bool:
    """Another row for the same obligation that is queued, running or itself releasable and older: releasing this one
    could run the obligation twice. Of two held siblings the older answers first, so the pair never blocks each other."""
    siblings = PendingAction.objects.filter(**_identity(row)).exclude(pk=row.pk)
    if row.kind == "send_signing_link":
        # 9kg.78.9: a queued later copy waits for this link by itself (`agreements.signing_mail.link_wait`). Counted
        # here too, each would wait for the other without end.
        siblings = siblings.exclude(status=Status.QUEUED, pk__gt=row.pk)
    releasable = Q(
        status=Status.HELD,
        last_error__in=[e for v in HOLDS.values() for e in v],
        pk__lt=row.pk,
    )
    return siblings.filter(
        Q(status__in=(Status.QUEUED, Status.RUNNING)) | releasable
    ).exists()


def _authority_action(row, application) -> str:
    action = authority_kinds().get(row.kind, "")
    if action != "issue_user_agreement":
        return action
    # The advance issues whichever agreement is next; the matrix names the action by that agreement's type.
    from agreements.completion import next_step

    _, next_type, _ = next_step(application)
    return authority.issue_action(next_type.key) if next_type is not None else ""


def _scope_refusal(row, application) -> Outcome | None:
    """None when the guard's read-only lookup finds a current receipt for this row's own scope, or, while the owner's
    V2-records mode is in force, when the guard's own answer for a V2-native case's eligible effect now clears."""
    from correspondence import scheduling
    from workflow.management.commands import catalyst_onboarding_cycle as cycle

    # bbl.25.31: no receipt is ever published for a lapse (the cycle does not discover it), so where V2's records
    # answer for the case a held lapse is asked of the guard itself, as the worker asks it.
    if (
        row.kind == scheduling.LAPSE
        and guard.v2_records_in_force()
        and guard.records_answer(application)
    ):
        return _held_by(
            guard.mode_disposition(
                application, row.kind, input_ref=row.input_ref, claim=row
            )
        )
    if row.kind not in cycle.DUE_KINDS:
        return Outcome("scope_unresolved")
    try:
        request = cycle._request(row)
    except (
        ObjectDoesNotExist,
        MultipleObjectsReturned,
        ValidationError,
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
    ):
        return Outcome("scope_unresolved")  # fails closed, for this row alone
    if (
        guard.v2_records_in_force()
        and request["effect"] in V2_RECORDS_ELIGIBLE
        and guard.records_answer(application)
    ):
        # No receipt exists in this mode: the same question the worker's guard asks at dispatch, answered the same way.
        state = guard.mode_disposition(
            application,
            request["effect"],
            input_ref=request["input"],
            claim=row if request["action"] == row.pk else None,
        )
    else:
        state = guard.receipt_disposition(request["scope"], request["effect"])
        if (
            not state
            and request["effect"] == VERIFY
            and guard.verification_held(application)
        ):
            state = guard.HISTORY
    return _held_by(state)


def _held_by(state: str) -> Outcome | None:
    """The guard's answer as a release outcome: None releases."""
    if state == guard.HISTORY:
        return Outcome("receipt_still_absent")
    return Outcome("guard_refused", state) if state else None


def _refusal(application, row, hold: str) -> Outcome | None:
    if row.status != Status.HELD:
        return Outcome("not_held")
    if row.last_error not in HOLDS[hold]:
        return Outcome(
            "not_this_hold"
        )  # a wait release never frees an authority hold, nor the reverse
    if application.stage in TERMINAL_STAGES:
        return Outcome("terminal_stage")
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        return Outcome("paused")
    if stopped(application):
        return Outcome("paused")  # a stop holds until a decision-maker resumes it
    if identity_held(application):
        return Outcome("identity_held")
    if guard.hold_active():
        return Outcome("immediate_hold")
    if row.kind not in settings.CATALYST_ACTION_HANDLERS:
        return Outcome("no_handler")  # a kind without a handler is never claimed
    if _live_sibling(row):
        return Outcome("live_sibling")
    if hold == WAIT_EXCEEDED:
        return _scope_refusal(row, application)
    action = _authority_action(row, application)
    if not action:
        return Outcome("authority_unresolved")
    if not authority.system_permitted(action):
        return Outcome("still_outside_authority")
    return None


def _before_write(row) -> None:
    """Test seam: called under both locks after every precondition passed and before the write. No-op."""


def release(
    action_id: int, *, hold: str, by: str, apply: bool, approval_ref: str = ""
) -> Outcome:
    """Release one held row, or say why not. With `apply` false nothing is changed and a releasable row answers
    `would_release`. `by` is OWNER (the command) or BOB (the sweep): Bob also needs `release_held_wait` permitted.
    The owner's path waits for its locks; Bob's never does (see the module docstring)."""
    if hold not in HOLDS or by not in (OWNER, BOB):
        raise ValueError("unknown hold or releaser")
    if by == BOB and not authority.system_permitted(ACTION):
        return Outcome("release_not_permitted")
    if apply and not approval_ref:
        return Outcome("approval_ref_required")
    found = PendingAction.objects.filter(pk=action_id).first()
    if found is None:
        return Outcome("not_found")
    if found.subject_type != "application":
        return Outcome("subject_not_application")
    if by == BOB:
        return _release_without_waiting(found, hold, apply, approval_ref)
    return _release_blocking(found, hold, apply, approval_ref)


def _release_blocking(found, hold: str, apply: bool, approval_ref: str) -> Outcome:
    """The owner command's path: interactive and owner-run, so it takes its locks blocking and waits for a case another
    writer holds. Unchanged by bead a28.16: the skip behaviour is Bob's alone."""
    with transaction.atomic():
        # Lock order: the application, then the row (the order every handler's finish uses).
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=found.subject_id)
            .first()
        )
        if application is None:
            return Outcome("application_not_found")
        row = PendingAction.objects.select_for_update(of=("self",)).get(pk=found.pk)
        return _release_locked(application, row, hold, OWNER, apply, approval_ref)


def _release_without_waiting(
    found, hold: str, apply: bool, approval_ref: str
) -> Outcome:
    """Bob's path, inside the coordinator sweep's fenced finish: evaluate unlocked, lock without waiting, recheck."""
    application = Application.objects.filter(public_ref=found.subject_id).first()
    if application is None:
        return Outcome("application_not_found")
    row = PendingAction.objects.filter(pk=found.pk).first()
    if row is None:
        return Outcome("not_found")
    if refused := _refusal(application, row, hold):
        return refused  # nothing was locked
    if not apply:
        return Outcome("would_release")  # a dry run keeps no lock
    try:
        with transaction.atomic():
            # The same order, never waiting: the application, then the row. A case or row another writer holds is the
            # next sweep's, not a refusal.
            locked_application = (
                Application.objects.select_for_update(skip_locked=True, of=("self",))
                .filter(pk=application.pk)
                .first()
            )
            if locked_application is None:
                return Outcome(LOCK_SKIPPED)
            locked_row = (
                PendingAction.objects.select_for_update(skip_locked=True, of=("self",))
                .filter(pk=row.pk)
                .first()
            )
            if locked_row is None:
                return Outcome(LOCK_SKIPPED)
            return _release_locked(
                locked_application, locked_row, hold, BOB, apply, approval_ref
            )
    except OperationalError as exc:
        if getattr(exc.__cause__, "sqlstate", "") == "55P03":
            return Outcome(
                LOCK_UNAVAILABLE
            )  # the savepoint is rolled back: nothing was written
        raise


def _release_locked(
    application, row, hold: str, by: str, apply: bool, approval_ref: str
) -> Outcome:
    """Under both locks: re-read every precondition, then write with a compare-and-set. Shared by both callers."""
    if refused := _refusal(application, row, hold):
        return refused
    if not apply:
        return Outcome("would_release")
    _before_write(row)
    fields = {
        "status": Status.QUEUED,
        "due_at": Now(),
        "updated_at": Now(),
        "last_error": "",
        "source_waits": 0,  # a release backs off from the base again (dy7.10.1)
        "source_wait_since": None,
    }
    if hold == OUTSIDE_AUTHORITY and row.kind not in REFUNDED_AT_HOLD:
        # The hold did not spend a dispatch (the refusal is before any effect), so give back the attempt it
        # counted: repeated holds must not walk a row to the attempt bound, where the claim ends it unrun. A kind
        # whose hold already refunded it (REFUNDED_AT_HOLD) is not refunded twice.
        fields["attempts"] = Greatest(F("attempts") - 1, 0)
    if (
        PendingAction.objects.filter(
            pk=row.pk, status=Status.HELD, last_error=row.last_error
        ).update(**fields)
        != 1
    ):
        return Outcome("changed")  # compare-and-set: nothing was written
    bob = by == BOB
    actor_ref = BOB_ACTOR if bob else OWNER_ACTOR
    actor_type = (
        ApplicationEvent.ActorType.AGENT if bob else ApplicationEvent.ActorType.SYSTEM
    )
    ApplicationEvent.objects.create(
        application=application,
        kind=EVENTS[hold],
        actor_type=actor_type,
        actor_ref=actor_ref,
        data={
            "action": row.pk,
            "kind": row.kind,
            "hold": hold,
            "approval_ref": approval_ref,
            "matrix_version": authority.VERSION,
        },
    )
    if hold == WAIT_EXCEEDED:
        settle_items(
            application,
            code="wait_released",
            actor_ref=actor_ref,
            actor_type=actor_type,
            note=approval_ref,
        )
    return Outcome("released")


def step_lock_timeout():
    """Bob's step sets this for its transaction only (`standing_backfill._lock_timeout`, then the earlier value)."""
    return _lock_timeout(LOCK_TIMEOUT)


def settle_items(
    application, *, code: str, actor_ref: str, actor_type, note: str = ""
) -> int:
    """Resolve the case's `agent_wait_exceeded` items when no wait-exceeded row of the case is held. Inside the caller's
    transaction, so a release and its item close together. Returns how many it resolved."""
    if held_rows(WAIT_EXCEEDED).filter(subject_id=application.public_ref).exists():
        return 0
    return close_items(
        application, code=code, actor_ref=actor_ref, actor_type=actor_type, note=note
    )


def close_items(
    application, *, code: str, actor_ref: str, actor_type, note: str = ""
) -> int:
    """Resolve the case's open `agent_wait_exceeded` items whatever rows remain (a closed case owes nothing)."""
    ref = application.public_ref
    resolved = 0
    for item in StaffItem.objects.filter(
        application=application,
        reason_code=ITEM_REASON,
        status=StaffItem.Status.OPEN,
        dedupe_key__in=(f"{ITEM_KEY}{ref}", f"{ESCALATED_KEY}{ref}"),
    ):
        resolved += resolve_item(
            item, code=code, actor_ref=actor_ref, note=note, actor_type=actor_type
        )
    return resolved
