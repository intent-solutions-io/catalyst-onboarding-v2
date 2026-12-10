"""Bob's standing run of the four owner backfills (decision record 039 slice N; bead a28.9).

Owner directive of 2026-12-10 ("as autonomous as possible in regards to bob") and 039 section 10.2 row 3: the owner-run
repair commands that already encode their own predicates are run by Bob from the coordinator sweep, under a standing
approval reference recorded in code, instead of waiting for a person to type `--apply --approval-ref`. `COMMANDS` is the
explicit allow-list: exactly `correspondence_retrust`, `settle_reviewed_replies`, `provisioning_setup_resume` and
`correspondence_offer_address_change`. Each runs through the same service function, with the same predicate and the same
dry run, that its owner command calls (the command and this module also share the candidate selection below, so the two
can never disagree about what is a candidate). It never calls a management command, and it never runs an `activate_*`
command, erasure, restore, roles and grants or anything in class 4: a test fails if the list gains a name.

What each step is (checked before it was allow-listed, recorded in 039):

- no model and no judgment: every predicate is a database read of stored columns;
- no class 4 effect (identity decision, legal, erasure, adverse notice, mail-hold clearance, template approval): each
  step moves one record along the path the collector or a worker policy already takes; the three that start work
  (`retrust`, `offer`, `resume`) refuse an identity hold or an automation pause and a terminal case themselves, and the
  fourth (`settle`) only marks a reply processed and sends nothing;
- no inline send and no provider call: the steps write rows and enqueue the existing ledger kinds (`process_reply`, the
  one-time-password welcome, the two address-confirmation messages), which the worker claims, re-guards at dispatch
  (`workflow.onboarding_guard`, `config.authority.system_permitted`) and journals as any other row; there is no second
  queue, kind or handler;
- idempotent and dry-run-first: a second run finds nothing (the message left its hold, the reply left
  `awaiting_processing`, a round is live, a change already exists).

Bob's limits on top of each owner command (the owner command itself is unchanged):

- the switch: `CATALYST_STANDING_BACKFILL_ENABLED` is a positive, fail-closed switch (default off; only the exact value
  "true" enables it; `config.guards` refuses a value that is not "true" or "false"). `sweep` checks it before
  `principals.delegated`, so no value of the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` can enable it, and with it on
  the list still denies the action (`denied`);
- a cap per command per sweep (`MAX_APPLIED`): the rest wait for the next sweep (`deferred_to_next_sweep`);
- a global fence: nothing runs while the custodian's `IMMEDIATE_HOLD` or the restore hold stands;
- `correspondence_retrust` runs only while `CATALYST_REPLY_TRUST` is `sender_and_thread` (the owner command refuses
  otherwise);
- `provisioning_setup_resume` opens a round beyond `CATALYST_SETUP_INVITE_MAX_SERIES`, which the owner does once per run.
  Bob does it at most once per request (`already_resumed_once`): a second outage stop is a person's.

Each item is one savepoint, so a failure is counted as `check_failed:<type>` and the rest go on. The sweep runs in the
coordinator's fenced finish (`assessments.coordinator.ReconcileSweep`), so a sweep that lost its lease leaves no trace.
Every write is attributed to `agent:bob:standing_backfill` (actor type `agent`) with the standing reference.

Outputs carry command names, outcome codes and counts only: never an address, a subject, a name or message text.
"""

from collections import Counter
from datetime import timedelta
from typing import Callable

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Now

from accounts import principals
from applications.models import TERMINAL_STAGES, ApplicationEvent
from config import authority

ACTION = "run_standing_backfill"
ACTOR = authority.actor_ref("standing_backfill")
ACTOR_TYPE = ApplicationEvent.ActorType.AGENT
# Bob's standing approval reference, recorded in code. It cites the owner directive of 2026-12-10 and 039 section 10.2
# row 3, so it is the owner's go to exactly these four commands; no agent mints or varies it. It fits the 64-character
# label every owner command accepts.
STANDING_APPROVAL = "owner-directive-2026-12-10-039-10.2-row-3"
MAX_APPLIED = 25  # per command per sweep, so one finish transaction stays short; the rest wait for the next sweep

RETRUST = "correspondence_retrust"
SETTLE = "settle_reviewed_replies"
RESUME = "provisioning_setup_resume"
OFFER = "correspondence_offer_address_change"

# The one outcome of each command that means a write happened (the others are refusals or dry-run answers).
APPLIED = {
    RETRUST: "released",
    SETTLE: "settled",
    RESUME: "resumed",
    OFFER: "offered",
}
# The event each applied step leaves on the case, so the digest can say what Bob ran.
EVENTS = {
    RETRUST: "inbound_retrusted_by_rule",
    SETTLE: "reply_settled_after_review",
    RESUME: "provisioning_setup_resumed",
    OFFER: "address_change_offered_backfill",
}
COMMANDS = tuple(APPLIED)

# why the sweep stopped before any command
DISABLED = "disabled"
DENIED = "denied"
IMMEDIATE_HOLD = "immediate_hold"
RESTORE_HOLD_ACTIVE = "restore_hold"
RULE_NOT_IN_FORCE = f"{RETRUST}:rule_not_in_force"
CHECK_FAILED = "check_failed"
ALREADY_RESUMED = "already_resumed_once"


# --- the candidate selection, shared with the owner commands ------------------------------------------------------------


def retrust_held():
    """Replies held as `reply_unverified` (the base set the owner command reports as `held`)."""
    from correspondence.models import InboundMessage

    return InboundMessage.objects.filter(
        status=InboundMessage.Status.EXCEPTION, exception_reason="reply_unverified"
    )


def retrust_candidates() -> list[int]:
    """A person's reply, from the applicant's verified address, on an open application."""
    return list(
        retrust_held()
        .filter(
            application__isnull=False,
            classification="human",
            from_matches_verified_address=True,
        )
        .exclude(application__stage__in=TERMINAL_STAGES)
        .values_list("pk", flat=True)
        .order_by("pk")
    )


def settle_waiting() -> list[tuple]:
    """Ids only: the derived text of a reply is never loaded here."""
    from correspondence.models import InboundMessage

    return list(
        InboundMessage.objects.filter(status=InboundMessage.Status.AWAITING_PROCESSING)
        .order_by("pk")
        .values_list("public_id", "application_id")
    )


def resume_public_ids() -> list[str]:
    """The public ids of the requests whose `provisioning_setup_needs_staff` item is open."""
    from correspondence.models import StaffItem
    from provisioning.credentials import ITEM_SETUP

    keys = StaffItem.objects.filter(
        reason_code=ITEM_SETUP, status=StaffItem.Status.OPEN
    ).values_list("dedupe_key", flat=True)
    return [key.split(":", 1)[1] for key in keys if key.startswith("provisioning:")]


def resume_candidates(public_ids: list[str]) -> list[int]:
    from provisioning.models import ProvisioningRequest

    return list(
        ProvisioningRequest.objects.filter(public_id__in=public_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def offer_candidates() -> list[int]:
    """Replies held as `sender_mismatch` on a case."""
    from correspondence.models import InboundMessage

    return list(
        InboundMessage.objects.filter(
            status=InboundMessage.Status.EXCEPTION,
            exception_reason="sender_mismatch",
            application__isnull=False,
        )
        .values_list("pk", flat=True)
        .order_by("pk")
    )


# --- Bob's steps ---------------------------------------------------------------------------------------------------------


def _resumed_before(request_pk: int) -> bool:
    """True when this request was already resumed once, by the owner or by Bob (the event names the request)."""
    from provisioning.models import ProvisioningRequest

    found = (
        ProvisioningRequest.objects.filter(pk=request_pk)
        .values("application_id", "public_id")
        .first()
    )
    return (
        found is not None
        and ApplicationEvent.objects.filter(
            application_id=found["application_id"],
            kind=EVENTS[RESUME],
            data__request=str(found["public_id"]),
        ).exists()
    )


def _steps(dry_run: bool) -> dict[str, tuple[Callable, Callable]]:
    """For each command: how to list its candidates and the one step it runs for each. A dry run asks each service
    function with `apply` false, which answers `would_*` without a write."""
    from correspondence import address_change, processing, staff_items
    from provisioning import password_welcome

    who = {"actor_ref": ACTOR, "actor_type": ACTOR_TYPE}
    apply = not dry_run

    def retrust(pk):
        return processing.retrust_held_reply(
            pk, apply=apply, approval_ref=STANDING_APPROVAL, **who
        )

    def settle(key):
        public_id, application_id = key
        outcome = staff_items.settle_waiting_reply(
            public_id,
            application_id,
            apply=apply,
            approval_ref=STANDING_APPROVAL,
            **who,
        )
        # The service answers `settled` in a dry run too (the owner command reports it so); the census says would_settle.
        return "would_settle" if dry_run and outcome == APPLIED[SETTLE] else outcome

    def resume(pk):
        if _resumed_before(pk):
            return ALREADY_RESUMED
        return password_welcome.resume_after_outage(
            pk, apply=apply, approval_ref=STANDING_APPROVAL, **who
        )

    def offer(pk):
        return address_change.offer_for_held(
            pk, apply=apply, approval_ref=STANDING_APPROVAL, **who
        )

    return {
        RETRUST: (retrust_candidates, retrust),
        SETTLE: (settle_waiting, settle),
        RESUME: (lambda: resume_candidates(resume_public_ids()), resume),
        OFFER: (offer_candidates, offer),
    }


def _refusal_before_any_command() -> str:
    """A fence that stops every command: the custodian's immediate hold or the restore hold."""
    from config.backup import RESTORE_HOLD
    from workflow import onboarding_guard
    from workflow.models import AutomationPause

    if onboarding_guard.hold_active():
        return IMMEDIATE_HOLD
    if AutomationPause.objects.filter(
        subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
    ).exists():
        return RESTORE_HOLD_ACTIVE
    return ""


def enabled() -> bool:
    """The positive switch `CATALYST_STANDING_BACKFILL_ENABLED`: only an explicit True enables the step."""
    return getattr(settings, "CATALYST_STANDING_BACKFILL_ENABLED", False) is True


def state() -> str:
    """`enabled` or `disabled`, as the census and the digest print it."""
    return "enabled" if enabled() else "disabled"


def sweep(*, dry_run: bool = False) -> Counter:
    """Bob's step in the reconcile sweep: run each allow-listed backfill for the candidates whose predicate holds.
    Returns counts keyed `<command>:<outcome>` (the service function's own code, for example
    `correspondence_retrust:released`), plus `<command>:deferred_to_next_sweep` past the cap and
    `<command>:check_failed:<type>` for an item that raised. `disabled` (and nothing else) while
    `CATALYST_STANDING_BACKFILL_ENABLED` is off, checked before anything else; `denied` (and nothing else) when the
    matrix, Bob's role or the deny list refuses; `immediate_hold` or `restore_hold` when a fence stands. `dry_run` writes
    nothing, needs no switch or delegation, and answers each command with its own `would_*` outcome."""
    counts: Counter = Counter()
    if not dry_run:
        if not enabled():
            counts[DISABLED] += 1
            return counts
        if not principals.delegated(ACTION):
            counts[DENIED] += 1
            return counts
        if fence := _refusal_before_any_command():
            counts[fence] += 1
            return counts
    from correspondence import association

    for name, (candidates, step) in _steps(dry_run).items():
        if name == RETRUST and (
            association.reply_trust_rule() != association.SENDER_AND_THREAD
        ):
            counts[RULE_NOT_IN_FORCE] += (
                1  # the owner command refuses too: nothing held would pass
            )
            continue
        try:
            keys = candidates()
        except (
            Exception
        ) as exc:  # one unreadable selection never hides the other commands
            counts[f"{name}:{CHECK_FAILED}:{type(exc).__name__}"] += 1
            continue
        applied = 0
        for key in keys:
            if not dry_run and applied >= MAX_APPLIED:
                counts[f"{name}:deferred_to_next_sweep"] += 1
                continue
            try:
                with (
                    transaction.atomic()
                ):  # a savepoint: one bad item never aborts the sweep
                    outcome = step(key)
            except (
                Exception
            ) as exc:  # the exception text could carry an address: the type only
                counts[f"{name}:{CHECK_FAILED}:{type(exc).__name__}"] += 1
                continue
            counts[f"{name}:{outcome}"] += 1
            if outcome == APPLIED[name]:
                applied += 1
    return counts


# --- the digest ----------------------------------------------------------------------------------------------------------


def ran_recently(hours: int = 24) -> Counter:
    """The digest's "Bob ran" figures: what this step applied in the last `hours`, by command (one event per applied
    item, written by the service function with Bob's actor)."""
    by_event = {event: name for name, event in EVENTS.items()}
    counts: Counter = Counter()
    for kind in ApplicationEvent.objects.filter(
        actor_ref=ACTOR,
        kind__in=list(by_event),
        occurred_at__gte=Now() - timedelta(hours=hours),
    ).values_list("kind", flat=True):
        counts[by_event[kind]] += 1
    return counts


def waiting() -> Counter:
    """The digest's read-only view: how many candidates each command has now (a candidate is not yet a verdict; the
    census command gives the verdicts). No lock is taken."""
    counts: Counter = Counter()
    counts[RETRUST] = len(retrust_candidates())
    counts[SETTLE] = len(settle_waiting())
    counts[RESUME] = len(resume_candidates(resume_public_ids()))
    counts[OFFER] = len(offer_candidates())
    return counts
