"""Bob's standing run of five owner backfills (decision record 039 slice N; beads a28.9 and bbl.14.5).

The owner directive of 2026-12-10 ("as autonomous as possible in regards to bob") is generic. The allow-list
is the acting CTO's adoption of it under 039 section 10.2 row 3: the owner-run repair commands that already encode their
own predicates are run by Bob from the coordinator sweep, under a standing approval reference recorded in code, instead of
waiting for a person to type `--apply --approval-ref`. `COMMANDS` (`config.authority.STANDING_BACKFILL_COMMANDS`) is the
explicit allow-list: exactly `correspondence_retrust`, `settle_reviewed_replies`, `provisioning_setup_resume`,
`correspondence_offer_address_change` and, since bbl.14.5 (owner decision 2026-12-11), `provisioning_link_reissue`. Each runs through the same service function, with the same predicate and the same
dry run, that its owner command calls (the command and this module also share the candidate selection below, so the two
can never disagree about what is a candidate). It never calls a management command, and it never runs an `activate_*`
command, erasure, restore, roles and grants or anything in class 4: a test fails if the list gains a name.

What each step is (checked before it was allow-listed, recorded in 039):

- no model and no judgment: every predicate is a database read of stored columns;
- no class 4 effect (identity decision, legal, erasure, adverse notice, mail-hold clearance, template approval): each
  step moves one record along the path the collector or a worker policy already takes; the four that start work
  (`retrust`, `offer`, `resume`, `link_reissue`) refuse an identity hold or an automation pause and a terminal case
  themselves, and `settle` only marks a reply processed and sends nothing;
- no inline send and no provider call: the steps write rows and enqueue the existing ledger kinds (`process_reply`, the
  welcome round, the two address-confirmation messages), which the worker claims, re-guards at dispatch
  (`workflow.onboarding_guard`, `config.authority.system_permitted`) and journals as any other row; there is no second
  queue, kind or handler;
- idempotent and dry-run-first: a second run finds nothing (the message left its hold, the reply left
  `awaiting_processing`, a round is live, a change already exists).

Enablement and attribution:

- `CATALYST_STANDING_BACKFILL_COMMANDS` is a positive list of exact command names (default empty: nothing runs;
  `config.guards` refuses a name that is not allow-listed). `sweep` checks it before `principals.delegated`, so no value of
  the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` can enable a command, and with a command on the list the deny list still
  denies the action (`denied`);
- every write is attributed to `agent:bob:standing_backfill` (actor type agent) with the standing reference. The services
  accept an actor only through `config.authority.registered_actor`: the owner command's own pair or exactly
  `agent:bob:standing_backfill`, so a caller cannot write in a person's or another Bob policy's name.

Locks (the sweep runs in the coordinator's fenced finish, so it must never wait on a case another writer holds):

- each candidate is evaluated first in a savepoint that is rolled back, with the case row taken `skip_locked`: nothing is
  written, nothing stays locked, and a case another transaction holds is `lock_skipped` and waits for the next sweep. Only a
  candidate that is resolvable is run again, `skip_locked` again, in a savepoint that keeps its writes. Every service takes the
  application lock first (016 section 5), so holding it first makes the service's own locks on it immediate;
- `lock_timeout` is set to two seconds for the step as a backstop for the locks a service takes after the application (the
  questions and the message), and a timeout is `lock_unavailable`, not a failure of the sweep;
- candidate selection is its own savepoint; the dry run (the census) takes the same non-blocking path and keeps no lock.

Bounds (the owner commands are unchanged and have none of these):

- a cap on candidates examined and a cap on items applied per command per sweep (`MAX_EXAMINED`, `MAX_APPLIED`), the rest
  waiting for the next sweep (`examine_deferred`, `deferred_to_next_sweep`);
- a candidate refused for a stable reason is not examined again for `REFUSAL_BACKOFF` (`backed_off`), so a few rows that stay
  refused cannot starve the rest. The memory is process-local and only skips work: losing it costs one more examination;
- a held reply older than `CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS` (default 14 days) is not acted on by retrust or the
  offer (`older_than_window`): old history stays with staff. The offer also needs authenticated evidence (`pass`);
- a global fence: nothing runs while the custodian's `IMMEDIATE_HOLD` or the restore hold stands;
- `correspondence_retrust` runs only while `CATALYST_REPLY_TRUST` is `sender_and_thread` (the owner command refuses too);
- `provisioning_setup_resume` runs only while `CATALYST_PROVISIONING_CREDENTIAL_MODE` is `one_time_link` and is refused in
  every other mode (`credential_mode_under_review`, a code kept from when only the plaintext password was in question: the
  welcome round it opens must never email a password), and opens a round beyond `CATALYST_SETUP_INVITE_MAX_SERIES`, which
  the owner does once per run, at most once per request (`already_resumed_once`);
- `provisioning_link_reissue` runs only for a request waiting at an open `provisioning_setup_needs_staff` item whose newest
  series is a link that expired unopened, cannot be opened, or was cancelled before any provider call only because no
  link welcome template was approved (`link_reissue.candidate_ids`, bead 9kg.118), never for a lost reveal (that
  needs the member's request: `lost_reveal_needs_owner`), only in `one_time_link` mode (`credential_mode_not_link`), and
  never beyond `CATALYST_SETUP_INVITE_MAX_SERIES` series that may have reached the member (`series_limit_reached`;
  `credentials.counted_series`, bead 9kg.125: a round cancelled before any provider call for the missing template, or ended
  only by the login-host outage with nothing sent, is not counted). While the link welcome is
  still not approved the answer for that last kind is `link_template_not_approved`: held, nothing written, and (being
  `TRANSIENT`) not remembered, so the next sweep after the owner approves the template opens the round.

Each item is one savepoint, so a failure is counted as `check_failed:<type>` and the rest go on. Outputs carry command names,
outcome codes and counts only: never an address, a subject, a name or message text.
"""

from collections import Counter
from contextlib import contextmanager
from datetime import timedelta
from typing import Callable

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.db.models.functions import Now
from django.utils import timezone

from accounts import principals
from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from config import authority

ACTION = "run_standing_backfill"
ACTOR = authority.actor_ref("standing_backfill")
ACTOR_TYPE = ApplicationEvent.ActorType.AGENT
# Bob's standing approval reference, recorded in code. It cites the generic owner directive of 2026-12-10 and the acting
# CTO's adoption of the allow-list in 039 section 10.2 row 3 (extended by the owner decision of 2026-12-11 to
# `provisioning_link_reissue`), so it is the go for exactly the allow-listed commands and no others; no agent mints or
# varies it. It fits the 64-character label every owner command accepts.
STANDING_APPROVAL = "owner-directive-2026-12-10-039-10.2-row-3"
MAX_APPLIED = 25  # per command per sweep, so one finish transaction stays short; the rest wait for the next sweep
MAX_EXAMINED = 100  # per command per sweep: what is looked at, applied or not
LOCK_TIMEOUT = "2s"  # the backstop for a lock a service takes after the application
REFUSAL_BACKOFF = timedelta(hours=1)

RETRUST = "correspondence_retrust"
SETTLE = "settle_reviewed_replies"
RESUME = "provisioning_setup_resume"
OFFER = "correspondence_offer_address_change"
LINK_REISSUE = "provisioning_link_reissue"
COMMANDS = authority.STANDING_BACKFILL_COMMANDS
assert COMMANDS == (RETRUST, SETTLE, RESUME, OFFER, LINK_REISSUE)

# The one outcome of each command that means a write happened (the others are refusals or dry-run answers).
APPLIED = {
    RETRUST: "released",
    SETTLE: "settled",
    RESUME: "resumed",
    OFFER: "offered",
    LINK_REISSUE: "reissued",
}
# What each command answers, with `apply` false, for a candidate it would act on.
WOULD = {
    RETRUST: "would_release",
    SETTLE: "would_settle",
    RESUME: "would_resume",
    OFFER: "would_offer",
    LINK_REISSUE: "would_reissue",
}
# The event each applied step leaves on the case, so the digest can say what Bob ran.
EVENTS = {
    RETRUST: "inbound_retrusted_by_rule",
    SETTLE: "reply_settled_after_review",
    RESUME: "provisioning_setup_resumed",
    OFFER: "address_change_offered_backfill",
    LINK_REISSUE: "provisioning_link_reissued",
}

# why the sweep stopped before any command
DISABLED = "disabled"
DENIED = "denied"
IMMEDIATE_HOLD = "immediate_hold"
RESTORE_HOLD_ACTIVE = "restore_hold"
RULE_NOT_IN_FORCE = f"{RETRUST}:rule_not_in_force"
# Bob's own refusals, on top of what each service says
CHECK_FAILED = "check_failed"
ALREADY_RESUMED = "already_resumed_once"
OLDER_THAN_WINDOW = "older_than_window"
UNAUTHENTICATED = "unauthenticated_evidence"
CREDENTIAL_MODE = "credential_mode_under_review"
LOCK_SKIPPED = "lock_skipped"
LOCK_UNAVAILABLE = "lock_unavailable"
LINK_TEMPLATE_NOT_APPROVED = (
    "link_template_not_approved"  # `link_reissue.TEMPLATE_NOT_APPROVED` (9kg.118)
)
TRANSIENT = frozenset(
    {LOCK_SKIPPED, LOCK_UNAVAILABLE, LINK_TEMPLATE_NOT_APPROVED}
)  # never remembered: the next sweep may find the case free, or the link welcome approved

_refused: dict[
    tuple, object
] = {}  # (command, key) -> when the refusal stops counting; see REFUSAL_BACKOFF


def reset_memory() -> None:
    """Forget every remembered refusal (tests, and a changed rule)."""
    _refused.clear()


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


def link_reissue_candidates() -> list[int]:
    """The requests waiting at the `provisioning_setup_needs_staff` item whose newest series is a stale link (an unopened
    expiry, a series whose sealed password cannot be opened, or a round cancelled for want of an approved link welcome):
    ids only."""
    from provisioning import link_reissue

    return link_reissue.candidate_ids(resume_public_ids())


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


def _message_facts(pk: int) -> dict | None:
    from correspondence.models import InboundMessage

    return (
        InboundMessage.objects.filter(pk=pk)
        .values("application_id", "received_at", "auth_evidence")
        .first()
    )


def _too_old(received_at) -> bool:
    window = timedelta(seconds=settings.CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS)
    return received_at is not None and received_at < timezone.now() - window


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


def _who() -> dict:
    return {"actor_ref": ACTOR, "actor_type": ACTOR_TYPE}


def _retrust(pk, apply: bool) -> str:
    from correspondence import processing

    facts = _message_facts(pk)
    if facts is not None and _too_old(facts["received_at"]):
        return OLDER_THAN_WINDOW  # old history stays with staff
    return processing.retrust_held_reply(
        pk, apply=apply, approval_ref=STANDING_APPROVAL, **_who()
    )


def _settle(key, apply: bool) -> str:
    from correspondence import staff_items

    public_id, application_id = key
    outcome = staff_items.settle_waiting_reply(
        public_id,
        application_id,
        apply=apply,
        approval_ref=STANDING_APPROVAL,
        **_who(),
    )
    # The service answers `settled` in a dry run too (the owner command reports it so); the census says would_settle.
    return WOULD[SETTLE] if not apply and outcome == APPLIED[SETTLE] else outcome


def _resume(pk, apply: bool) -> str:
    from provisioning import password_welcome
    from provisioning.credentials import ONE_TIME_LINK

    if settings.CATALYST_PROVISIONING_CREDENTIAL_MODE != ONE_TIME_LINK:
        return CREDENTIAL_MODE  # only the link mode: no round Bob opens may email a password; the owner command is unchanged
    if _resumed_before(pk):
        return ALREADY_RESUMED
    return password_welcome.resume_after_outage(
        pk, apply=apply, approval_ref=STANDING_APPROVAL, **_who()
    )


def _link_reissue(pk, apply: bool) -> str:
    from provisioning import link_reissue

    return link_reissue.reissue_link(
        pk, apply=apply, approval_ref=STANDING_APPROVAL, require_item=True, **_who()
    )


def _offer(pk, apply: bool) -> str:
    from correspondence import address_change

    facts = _message_facts(pk)
    if facts is not None:
        if _too_old(facts["received_at"]):
            return OLDER_THAN_WINDOW
        if facts["auth_evidence"] != "pass":
            return UNAUTHENTICATED  # none, missing or unauthenticated evidence stays with staff
    return address_change.offer_for_held(
        pk, apply=apply, approval_ref=STANDING_APPROVAL, **_who()
    )


def _application_of(name: str, key) -> int | None:
    """The case a candidate belongs to, so it can be locked before the service runs."""
    if name == SETTLE:
        return key[1]
    if name in (RESUME, LINK_REISSUE):
        from provisioning.models import ProvisioningRequest

        return (
            ProvisioningRequest.objects.filter(pk=key)
            .values_list("application_id", flat=True)
            .first()
        )
    facts = _message_facts(key)
    return facts["application_id"] if facts else None


def _commands() -> dict[str, tuple[Callable, Callable]]:
    """For each command: how to list its candidates and the one step it runs for each (`apply` false answers `would_*`)."""
    return {
        RETRUST: (retrust_candidates, _retrust),
        SETTLE: (settle_waiting, _settle),
        RESUME: (lambda: resume_candidates(resume_public_ids()), _resume),
        OFFER: (offer_candidates, _offer),
        LINK_REISSUE: (link_reissue_candidates, _link_reissue),
    }


# --- locks --------------------------------------------------------------------------------------------------------------


class _Rollback(Exception):
    """Carries a dry run's outcome out of the savepoint that is then rolled back, releasing what it locked."""


def _lock_case(application_id: int):
    """The case row, `skip_locked`: None when another transaction holds it. Every service takes the application first
    (016 section 5), so after this its own lock on it is immediate."""
    return (
        Application.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(pk=application_id)
        .values_list("pk", flat=True)
        .first()
    )


def _guarded(name: str, key, apply: bool) -> str:
    """One step with the case locked without waiting; call it inside a savepoint."""
    application_id = _application_of(name, key)
    if application_id is not None and _lock_case(application_id) is None:
        return LOCK_SKIPPED
    return _commands()[name][1](key, apply)


def _evaluate(name: str, key) -> str:
    """The step's answer with `apply` false, in a savepoint that is always rolled back: nothing is written and nothing
    stays locked, so only a candidate that is resolvable is locked again to be applied."""
    try:
        with transaction.atomic():
            raise _Rollback(_guarded(name, key, False))
    except _Rollback as done:
        return done.args[0]


def _apply(name: str, key) -> str:
    with transaction.atomic():
        return _guarded(name, key, True)


@contextmanager
def _lock_timeout(timeout: str | None = None):
    """`lock_timeout` for this transaction only, then the earlier value (the finish that follows is not bound by it).
    `timeout` defaults to this module's `LOCK_TIMEOUT`; `workflow.release_held` passes its own (bead a28.16)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('lock_timeout')")
        previous = cursor.fetchone()[0]
        cursor.execute(
            "SELECT set_config('lock_timeout', %s, true)", [timeout or LOCK_TIMEOUT]
        )
    try:
        yield
    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('lock_timeout', %s, true)", [previous]
                )
        except DatabaseError:
            pass  # an aborted transaction drops the local setting with it


def _failure(exc: Exception) -> str:
    """A lock timeout is its own code; anything else is the exception type only (its text could carry an address)."""
    if getattr(exc.__cause__, "sqlstate", "") == "55P03":
        return LOCK_UNAVAILABLE
    return f"{CHECK_FAILED}:{type(exc).__name__}"


# --- the sweep ----------------------------------------------------------------------------------------------------------


def enabled_commands() -> tuple[str, ...]:
    """The commands named in `CATALYST_STANDING_BACKFILL_COMMANDS`, by exact name and in allow-list order. Any other name
    matches nothing."""
    named = set(getattr(settings, "CATALYST_STANDING_BACKFILL_COMMANDS", ()))
    return tuple(name for name in COMMANDS if name in named)


def state() -> str:
    """`disabled`, or `enabled: <commands>`, as the census and the digest print it."""
    names = enabled_commands()
    return f"enabled: {', '.join(names)}" if names else "disabled"


def _backed_off(name: str, key) -> bool:
    until = _refused.get((name, key))
    if until is None:
        return False
    if until > timezone.now():
        return True
    del _refused[(name, key)]
    return False


def _remember(name: str, key) -> None:
    now = timezone.now()
    for stale in [k for k, until in _refused.items() if until <= now]:
        del _refused[
            stale
        ]  # bounded: an entry past its backoff is dropped on the next insert
    _refused[(name, key)] = now + REFUSAL_BACKOFF


def _fence() -> str:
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


def sweep(*, dry_run: bool = False) -> Counter:
    """Bob's step in the reconcile sweep: run each enabled backfill for the candidates whose predicate holds.
    Returns counts keyed `<command>:<outcome>` (the service function's own code, for example
    `correspondence_retrust:released`, or one of Bob's: `older_than_window`, `unauthenticated_evidence`,
    `credential_mode_under_review`, `already_resumed_once`, `lock_skipped`, `lock_unavailable`, `backed_off`,
    `examine_deferred`, `deferred_to_next_sweep`, `check_failed:<type>`). `disabled` (and nothing else) while no command is
    named in `CATALYST_STANDING_BACKFILL_COMMANDS`, checked before anything else; `denied` (and nothing else) when the
    matrix, Bob's role or the deny list refuses; `immediate_hold` or `restore_hold` when a fence stands. `dry_run` writes
    nothing and keeps no lock, needs no enablement or delegation, covers all five commands and answers each with its own
    `would_*` outcome."""
    counts: Counter = Counter()
    if dry_run:
        names = COMMANDS
    else:
        names = enabled_commands()
        if not names:
            counts[DISABLED] += 1
            return counts
        if not principals.delegated(ACTION):
            counts[DENIED] += 1
            return counts
        if fence := _fence():
            counts[fence] += 1
            return counts
    from correspondence import association

    commands = _commands()
    with transaction.atomic(), _lock_timeout():
        for name in names:
            if name == RETRUST and (
                association.reply_trust_rule() != association.SENDER_AND_THREAD
            ):
                counts[RULE_NOT_IN_FORCE] += (
                    1  # the owner command refuses too: nothing held would pass
                )
                continue
            try:
                with transaction.atomic():  # a savepoint of its own
                    keys = commands[name][0]()
            except (
                Exception
            ) as exc:  # one unreadable selection never hides the other commands
                counts[f"{name}:{_failure(exc)}"] += 1
                continue
            examined = applied = 0
            for key in keys:
                if not dry_run:
                    if _backed_off(name, key):
                        counts[f"{name}:backed_off"] += 1
                        continue
                    if examined >= MAX_EXAMINED:
                        counts[f"{name}:examine_deferred"] += 1
                        continue
                examined += 1
                try:
                    outcome = _evaluate(name, key)
                    if not dry_run and outcome == WOULD[name]:
                        if applied >= MAX_APPLIED:
                            counts[f"{name}:deferred_to_next_sweep"] += 1
                            continue
                        outcome = _apply(name, key)
                        applied += outcome == APPLIED[name]
                except Exception as exc:  # the savepoint is already rolled back
                    outcome = _failure(exc)
                if (
                    not dry_run
                    and outcome not in TRANSIENT
                    and not outcome.startswith(CHECK_FAILED)
                    and outcome != APPLIED[name]
                ):
                    _remember(name, key)
                counts[f"{name}:{outcome}"] += 1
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
    counts[LINK_REISSUE] = len(link_reissue_candidates())
    return counts
