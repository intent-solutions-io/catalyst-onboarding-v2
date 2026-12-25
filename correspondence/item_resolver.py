"""Bob's delegated resolver for moot staff items (decision record 039 slice M; bead a28.3 slice S1).

Owner direction of 2026-12-10, "as autonomous as possible in regards to bob": a staff item whose underlying condition
has cleared, or whose case is terminal, is not a duty for a person. `ALLOWED` is the explicit allow-list:
`{(reason_code, key_family): Rule}`. A `Rule` is a pure database predicate. It reads the case and the item's own subject,
decides the same way every time and imports no model (an AI one) and no provider. It answers `Result(True, <because>)` when the
item is moot (resolve it) or `Result(False, <why_open>)` (leave it open, and say why).

What this module never does:

- It sends nothing, resends nothing and resumes no pause: a resolution is a record that nothing is left to do. A
  condition that still holds, or that it cannot read, leaves the item open (`why_open`); a missing receipt or row never
  establishes that nothing is owed.
- It touches no item kind outside `ALLOWED`. `RESERVED` lists what the allow-list must never contain (identity, sender
  trust, sanctions, hard bounces, agreement integrity, the decision and agreement screens, `repeat_after_*`,
  `newer_unverified_version`, `loop_threshold`, an uncertain `agreement_link_send_failed`, the unmatched mail kinds and
  `agent_withdrawal`); a test fails if one enters `ALLOWED`, and `evaluate` refuses one even if it did.
- It matches the exact key shape a producer writes (`SHAPES`): `withdrawal:<id>:onboarding_identity_ambiguous` is an
  identity item and no rule reads it. A person's mail on a terminal case (closed, withdrawn or declined: an appeal, an
  erasure request, a return after an inactivity closure) is never resolved; only automatic mail is.
- It never lowers a protection: `contact_verified_existing_workflow` is an identity-permission item, so its only rule
  resolves it on a terminal case (nothing is left to continue).

The write goes through `staff_items.resolve_item`: the immutable `StaffItemResolution`, the application event and the
journal entry, as actor `agent:bob:item_resolver` with actor type `agent`. The sweep runs inside the reconcile sweep's
fenced finish (`assessments.coordinator.ReconcileSweep`), so a stale lease leaves no trace. It is gated by the matrix
action `resolve_delegated_item` (`principals.delegated`: Bob's current account grant, the source ceiling and the deny-only
`CATALYST_AGENT_DISABLED_ACTIONS`). Each item is re-evaluated under the application and item locks, and `resolve_item`
compares and sets on open, so a retry or a concurrent resolver adds nothing. Every candidate is first evaluated without
locks (as `census` does); only a resolvable one is locked, with `skip_locked`, so the sweep never waits on a case another
writer holds and a skipped item waits for the next sweep.

Activation: `CATALYST_ITEM_RESOLVER_ENABLED` is a positive, fail-closed switch (default off; only the exact value "true"
turns it on). `sweep` checks it before `principals.delegated`, so no value of the deny-only list can enable the
resolver, and with it on the list still denies. The census (`sweep(dry_run=True)`, the `catalyst_item_resolver_census`
command and the daily digest) shows the state and what it would resolve; setting the switch is a class 2 enablement the
acting CTO performs after reviewing it.

Outputs carry reason codes and counts only: never an address, a subject or message text.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Now

from accounts import principals
from applications.models import (
    DONE_STAGES,
    TERMINAL_STAGES,
    Application,
    ApplicationEvent,
    Stage,
)
from config import authority

from .models import (
    AUTOMATED_CLASSIFICATIONS,
    InboundMessage,
    Question,
    StaffItem,
    StaffItemResolution,
)
from .staff_items import IDENTITY_HOLDS, PROTECTIVE_REASONS, resolve_item

ACTION = "resolve_delegated_item"
ACTOR = authority.actor_ref("item_resolver")
MAX_RESOLUTIONS = 200  # per sweep, so one finish transaction stays short; the rest wait for the next sweep
INSTANCE = "agreement_instance"  # the key family of an item keyed `<agreement instance public id>:<n>`

# why_open codes that are not a rule's own
NO_CASE = "no_case"
NO_RULE = "no_rule_for_key_family"
KEY_SHAPE = "key_shape_refused"
RESERVED_KIND = "reserved_kind"
DENIED = "denied"
DISABLED = "disabled"
CHECK_FAILED = "check_failed"
LOCK_SKIPPED = "lock_skipped"
HUMAN_REPLY = "human_reply_on_terminal_case"
DECLINED_HUMAN = "declined_human_reply"

# What `ALLOWED` must never contain. Each family has its own reason to stay with a person:
RESERVED = frozenset(
    {
        # identity, sender trust, sanctions and delivery disputes (staff_items.PROTECTIVE_REASONS, IDENTITY_HOLDS)
        *PROTECTIVE_REASONS,
        *IDENTITY_HOLDS,
        "ambiguous_thread",
        "address_change_reply",
        "agent_legal_interpretation",
        "agent_outside_authority",
        # agreements: the integrity hold and the declined-notice items are a person's; a send that may have gone out is
        # never "moot" (an uncertain `agreement_link_send_failed` or `signed_copy_send_failed` stays open)
        "agreement_integrity_hold",
        "agreement_link_send_failed",
        "signed_copy_send_failed",
        "decline_not_notified",
        "decline_notice_member_on_file",
        # repeat applications and unverified newer versions keep their identity protection (decision 2026-12-10, item 2)
        "repeat_after_verification",
        "repeat_after_decline",
        "newer_unverified_version",
        # the pause stands until a person lifts it
        "loop_threshold",
        # later slices of a28.3
        "unmatched",
        "unmatched_review",
        "unmatched_known_applicant",
        "unmatched_mail_digest",
        "agent_withdrawal",
        # bbl.22: the applicant was told a step was passed to the owner; the step happens outside Catalyst, so only a
        # person can record it as done
        "owner_action_promised",
    }
)

_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
# The exact dedupe-key shape each family's producer writes; the first group is the subject reference. A key with any
# further segment (`withdrawal:<id>:onboarding_identity_ambiguous`) is a different item and matches no rule.
SHAPES = {
    "inbound": re.compile(rf"inbound:({_UUID})"),
    "event": re.compile(r"event:([0-9]+)"),
    "address": re.compile(rf"address:({_UUID})"),
    "withdrawal": re.compile(rf"withdrawal:({_UUID})"),
    "coordinator": re.compile(rf"coordinator:({_UUID})"),
    INSTANCE: re.compile(rf"({_UUID}):[0-9]+"),
    # bbl.17: the keys a stale-collector item takes from its reminder row (`scheduling.remind_key`, `escalate_key`,
    # `lapse_key`); the group is the public id of the question, or since bbl.25.1 of the agreement that stayed unsigned.
    "remind": re.compile(rf"remind:({_UUID}):[0-9]+"),
    "escalate_unanswered": re.compile(rf"escalate_unanswered:({_UUID})"),
    # The closing after a return ends with the number of the mail that answered it (bbl.25.13).
    "lapse": re.compile(rf"lapse:(?:question|agreement):({_UUID})(?::[0-9]+)?"),
    # bbl.25.16: the unanswered note (`reminders.EscalateUnanswered`); the group is the question's public id.
    "question": re.compile(rf"question:({_UUID})"),
}


def key_family(item: StaffItem) -> str:
    """The family of an item's dedupe key: the part before the first colon, or `agreement_instance` when that part is a
    UUID (a signing-reminder item is keyed `<instance public id>:<n>`)."""
    prefix = (item.dedupe_key or "").split(":", 1)[0]
    return INSTANCE if re.fullmatch(_UUID, prefix) else prefix


def key_ref(item: StaffItem) -> str | None:
    """The subject reference when the whole key has exactly the family's shape, else None."""
    shape = SHAPES.get(key_family(item))
    found = shape.fullmatch(item.dedupe_key or "") if shape else None
    return found.group(1) if found else None


@dataclass(frozen=True)
class Result:
    resolve: bool
    code: str  # why the item is moot (the resolution is `moot_<code>`) when resolving, the why_open code otherwise


@dataclass(frozen=True)
class Rule:
    """One allow-listed predicate: `check(item, application, ref)` is read-only and answers with a `Result`."""

    check: Callable[[StaffItem, Application, str], Result]


def _terminal(item, application, ref) -> Result:
    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    return Result(False, "case_not_terminal")


def _automatic_mail_on_terminal_case(item, application, ref) -> Result:
    """`application_closed` and the `inbound` operational blocker: moot on a terminal case, and only when the message is
    known to be automatic mail (`AUTOMATED_CLASSIFICATIONS`). A person's message, an unclassified one or one that cannot
    be found stays open on every terminal stage: a declined person may be appealing (adverse decisions are class 4), a
    withdrawn one may be asking for erasure or changing their mind, a closed one may be coming back."""
    result = _terminal(item, application, ref)
    if not result.resolve:
        return result
    message = InboundMessage.objects.filter(public_id=ref).first()
    if message is None or message.classification not in AUTOMATED_CLASSIFICATIONS:
        return Result(
            False,
            DECLINED_HUMAN if application.stage == Stage.DECLINED else HUMAN_REPLY,
        )
    return result


def _address_quality(item, application, ref) -> Result:
    """`agreement_address_quality`: moot on a terminal case, or once a staff-confirmed later version of the same
    agreement type's details has no address problem."""
    from agreements import address_quality
    from agreements.models import AgreementDetailsVersion, AgreementInstance

    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    instance = AgreementInstance.objects.filter(
        public_id=ref, application=application
    ).first()
    if instance is None:
        return Result(False, "agreement_not_found")
    envelope = AgreementDetailsVersion.objects.filter(
        instance=instance, source=AgreementDetailsVersion.Source.ENVELOPE
    ).first()
    if envelope is None:
        return Result(False, "details_version_missing")
    later = AgreementDetailsVersion.objects.filter(
        application=application,
        agreement_type=instance.agreement_type,
        source=AgreementDetailsVersion.Source.STAFF,
        status=AgreementDetailsVersion.Status.CONFIRMED,
        version__gt=envelope.version,
    ).order_by("-version")
    for version in later[:1]:
        if not address_quality.problems(version.values):
            return Result(True, "details_corrected")
        return Result(False, "later_details_still_flagged")
    return Result(False, "no_corrected_details")


def _signing_reminder(item, application, ref) -> Result:
    """`signing_reminder_*`: moot on a terminal case, or once the agreement moved on in a way that is verified
    (`signing_reminder.agreement_moved`: replaced, cancelled, or signing complete and verified by a fresh read). An
    observed-only completion, an expiry, a decline or an uncertain issue state stays open for its own items."""
    from agreements import signing_reminder
    from agreements.models import AgreementInstance

    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    instance = AgreementInstance.objects.filter(
        public_id=ref, application=application
    ).first()
    if instance is None:
        return Result(False, "agreement_not_found")
    if signing_reminder.agreement_moved(instance):
        return Result(True, "agreement_moved")
    return Result(False, "agreement_still_unsigned")


def _withdrawal_blocker(item, application, ref) -> Result:
    """`agent_operational_blocker` for a withdrawal link the service could not send (key `withdrawal:<id>` exactly): moot
    only on a terminal case. The ambiguous-identity variant has a longer key and matches no rule."""
    return _terminal(item, application, ref)


def _coordinator_blocker(item, application, ref) -> Result:
    """`agent_operational_blocker` the coordinator raised for an orphaned case: moot when the case is terminal or an
    active member (nothing the coordinator tracks is left to do)."""
    if application.stage not in DONE_STAGES:
        return Result(False, "case_still_open")
    return Result(
        True, "case_terminal" if application.stage in TERMINAL_STAGES else "case_active"
    )


def _collector_stale(item, application, ref) -> Result:
    """`collector_stale` on a reminder, escalation or lapse row (bbl.17; the lapse of an unsigned agreement since
    bbl.25.1): the item said a reply might be sitting uncollected. It is moot once the collector is observed healthy now
    (`lifecycle.collection_observed_through`: every cursor complete, no blocked or resyncing cursor, the oldest watermark
    inside the freshness window) and the keyed action, which the item's key names, exists for this case and has not
    failed. A failed or uncertain action keeps its own items; a missing row never establishes that nothing is owed. Records
    only: the action stays queued and sends on its own."""
    from workflow.models import PendingAction

    from .lifecycle import collection_observed_through

    if collection_observed_through() is None:
        return Result(False, "collector_still_behind")
    action = PendingAction.objects.filter(
        idempotency_key=item.dedupe_key, subject_id=application.public_ref
    ).first()
    if action is None:
        return Result(False, "action_not_found")
    if action.status in (PendingAction.Status.FAILED, PendingAction.Status.UNCERTAIN):
        return Result(False, f"action_{action.status}")
    return Result(True, "collector_healthy")


def _unanswered_question(item, application, ref) -> Result:
    """`escalate_unanswered` (bbl.25.16): the note says that a question stayed unanswered after its last reminder. Nothing
    else closes it when the answer comes later, and an open one holds the mailbox release and any further question. It is
    moot once an answer to that question is recorded: the question is settled, or it was answered in part after the note
    was opened (what is still missing is a new question, not silence). It is moot as well once the person was admitted after
    the question was asked, and once the case is finished or active: nobody needs that answer any more. A hold is no such
    decision. A part that was answered before the note, a reply that waits for its reading, one that did not address the
    question and a question of another case leave it open."""
    if application.stage in DONE_STAGES:
        return Result(
            True,
            "case_terminal" if application.stage in TERMINAL_STAGES else "case_active",
        )
    question = Question.objects.filter(public_id=ref, application=application).first()
    if question is None:
        return Result(False, "question_not_found")
    if question.status == Question.Status.REPLY_PENDING:
        return Result(False, "reply_awaiting_review")
    if question.status in (Question.Status.SATISFIED, Question.Status.WITHDRAWN):
        return Result(True, "question_settled")
    if question.reply_links.filter(
        state="applied", outcome="partial", updated_at__gte=item.opened_at
    ).exists():
        return Result(True, "question_answered_in_part")
    if application.qualification_decisions.filter(
        outcome="admit", created_at__gt=question.created_at
    ).exists():
        return Result(True, "admitted_since")
    return Result(False, "question_still_unanswered")


# The verification blocker is not here: `verification.close_moot_items` already resolves it.
ALLOWED = {
    ("application_closed", "inbound"): Rule(_automatic_mail_on_terminal_case),
    ("contact_verified_existing_workflow", "event"): Rule(_terminal),
    ("agreement_address_quality", "address"): Rule(_address_quality),
    ("signing_reminder_unavailable", INSTANCE): Rule(_signing_reminder),
    ("signing_reminder_refused", INSTANCE): Rule(_signing_reminder),
    ("signing_reminder_failed", INSTANCE): Rule(_signing_reminder),
    ("agent_operational_blocker", "withdrawal"): Rule(_withdrawal_blocker),
    ("agent_operational_blocker", "inbound"): Rule(_automatic_mail_on_terminal_case),
    ("agent_operational_blocker", "coordinator"): Rule(_coordinator_blocker),
    ("collector_stale", "remind"): Rule(_collector_stale),
    ("collector_stale", "escalate_unanswered"): Rule(_collector_stale),
    ("collector_stale", "lapse"): Rule(_collector_stale),
    ("escalate_unanswered", "question"): Rule(_unanswered_question),
}
REASONS = frozenset(reason for reason, _ in ALLOWED)
# The one allow-listed reason that needs an identity permission to resolve by hand (processing.RESOLUTIONS): terminal only.
TERMINAL_ONLY = frozenset({"contact_verified_existing_workflow"})


def evaluate(item: StaffItem) -> Result:
    """Whether one open item is moot now. Read-only. A kind outside the allow-list, or a key that is not exactly the
    producer's shape, is never resolvable."""
    if item.reason_code in RESERVED:
        return Result(False, RESERVED_KIND)
    rule = ALLOWED.get((item.reason_code, key_family(item)))
    if rule is None:
        return Result(False, NO_RULE)
    ref = key_ref(item)
    if ref is None:
        return Result(False, KEY_SHAPE)
    application = item.application
    if application is None:
        return Result(False, NO_CASE)
    return rule.check(item, application, ref)


def _candidates():
    return (
        StaffItem.objects.filter(
            status=StaffItem.Status.OPEN, reason_code__in=sorted(REASONS)
        )
        .exclude(reason_code__in=RESERVED)
        .select_related("application")
        .order_by("pk")
    )


def _survey():
    """Every open allow-listed item with its read-only verdict (a failure becomes a `check_failed` code), no locks."""
    for item in _candidates():
        try:
            yield item, evaluate(item)
        except Exception as exc:  # one unreadable item never hides the rest
            yield (
                item,
                Result(False, f"{CHECK_FAILED}:{type(exc).__name__}"),
            )


def census() -> Counter:
    """The digest's read-only view: for every open item of an allow-listed reason, `<reason>:<why_open>` (it stays open
    and why) or `<reason>:resolvable` (the next sweep resolves it). Counts and codes only."""
    counts: Counter = Counter()
    for item, result in _survey():
        counts[
            f"{item.reason_code}:{'resolvable' if result.resolve else result.code}"
        ] += 1
    return counts


def resolved_recently(hours: int = 24) -> Counter:
    """The digest's "Bob resolved" figures: this resolver's resolutions of the last `hours`, by reason code."""
    counts: Counter = Counter()
    for reason in StaffItemResolution.objects.filter(
        resolved_by=ACTOR, resolved_at__gte=Now() - timedelta(hours=hours)
    ).values_list("item__reason_code", flat=True):
        counts[reason] += 1
    return counts


def _lock(pk: int):
    """The item with its application locked first (the order `processing.resolve_exception` takes), both with
    `skip_locked`: None when either is held by another writer, which waits for the next sweep."""
    application_id = StaffItem.objects.values_list("application_id", flat=True).get(
        pk=pk
    )
    if application_id is not None and (
        Application.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(pk=application_id)
        .values_list("pk", flat=True)
        .first()
        is None
    ):
        return None
    return (
        StaffItem.objects.select_for_update(skip_locked=True, of=("self",))
        .select_related("application")
        .filter(pk=pk)
        .first()
    )


def _resolve_one(pk: int) -> str:
    """Lock, re-evaluate under the locks and resolve when still moot. Returns the outcome code."""
    item = _lock(pk)
    if item is None:
        return LOCK_SKIPPED
    if item.status != StaffItem.Status.OPEN:
        return "already_resolved"
    result = evaluate(item)
    if not result.resolve:
        return result.code
    resolved = resolve_item(
        item,
        code=f"moot_{result.code}",
        actor_ref=ACTOR,
        actor_type=ApplicationEvent.ActorType.AGENT,
        effects={
            "reason": item.reason_code,
            "rule": f"{item.reason_code}:{key_family(item)}",
            "because": result.code,
            "action": ACTION,
        },
    )
    return f"resolved:{result.code}" if resolved else "already_resolved"


def enabled() -> bool:
    """The positive switch `CATALYST_ITEM_RESOLVER_ENABLED`: only an explicit True enables the resolver."""
    return getattr(settings, "CATALYST_ITEM_RESOLVER_ENABLED", False) is True


def state() -> str:
    """`enabled` or `disabled`, as the census and the digest print it."""
    return "enabled" if enabled() else "disabled"


def sweep(*, dry_run: bool = False) -> Counter:
    """Bob's step in the reconcile sweep: resolve every allow-listed open item whose predicate holds, leave the rest open.
    Returns counts keyed `resolved:<reason>:<because>`, `<reason>:<why_open>`, `already_resolved` and `lock_skipped`;
    `disabled` (and nothing else) while `CATALYST_ITEM_RESOLVER_ENABLED` is off, checked before anything else;
    `denied` (and nothing else) when the matrix, Bob's role or the deny list refuses. Each candidate is evaluated
    unlocked first; only a resolvable one is locked and rechecked. `dry_run` writes nothing, needs no delegation and
    counts `would_resolve:<reason>:<because>` instead. A failure on one item is counted and the others go on."""
    counts: Counter = Counter()
    if not dry_run and not enabled():
        counts[DISABLED] += 1
        return counts
    if not dry_run and not principals.delegated(ACTION):
        counts[DENIED] += 1
        return counts
    resolved = 0
    for item, verdict in _survey():
        if not verdict.resolve:
            counts[f"{item.reason_code}:{verdict.code}"] += 1
        elif dry_run:
            counts[f"would_resolve:{item.reason_code}:{verdict.code}"] += 1
        elif resolved >= MAX_RESOLUTIONS:
            counts["deferred_to_next_sweep"] += 1
        else:
            try:
                with (
                    transaction.atomic()
                ):  # a savepoint: one bad item never aborts the sweep
                    outcome = _resolve_one(item.pk)
            except Exception as exc:
                counts[f"{item.reason_code}:{CHECK_FAILED}:{type(exc).__name__}"] += 1
                continue
            if outcome.startswith("resolved:"):
                resolved += 1
                counts[f"resolved:{item.reason_code}:{outcome.split(':', 1)[1]}"] += 1
            elif outcome in ("already_resolved", LOCK_SKIPPED):
                counts[outcome] += 1
            else:
                counts[f"{item.reason_code}:{outcome}"] += 1
    return counts
