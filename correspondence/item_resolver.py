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
- It never lowers a protection: `contact_verified_existing_workflow` is an identity-permission item, so its only rule
  resolves it on a terminal case (nothing is left to continue).

The write goes through `staff_items.resolve_item`: the immutable `StaffItemResolution`, the application event and the
journal entry, as actor `agent:bob:item_resolver` with actor type `agent`. The sweep runs inside the reconcile sweep's
fenced finish (`assessments.coordinator.ReconcileSweep`), so a stale lease leaves no trace. It is gated by the matrix
action `resolve_delegated_item` (`principals.delegated`: Bob's current account grant, the source ceiling and the deny-only
`CATALYST_AGENT_DISABLED_ACTIONS`). Each item is re-evaluated under the application and item locks, and `resolve_item`
compares and sets on open, so a retry or a concurrent resolver adds nothing.

Outputs carry reason codes and counts only: never an address, a subject or message text.
"""

import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Callable

from django.core.exceptions import ValidationError
from django.db import transaction

from accounts import principals
from applications.models import TERMINAL_STAGES, Application, ApplicationEvent, Stage
from config import authority

from .models import StaffItem
from .staff_items import PROTECTIVE_REASONS, IDENTITY_HOLDS, resolve_item

ACTION = "resolve_delegated_item"
ACTOR = authority.actor_ref("item_resolver")
MAX_RESOLUTIONS = 200  # per sweep, so one finish transaction stays short; the rest wait for the next sweep
INSTANCE = "agreement_instance"  # the key family of an item keyed `<agreement instance public id>[:n]`

# why_open codes that are not a rule's own
NO_CASE = "no_case"
NO_RULE = "no_rule_for_key_family"
RESERVED_KIND = "reserved_kind"
DENIED = "denied"
CHECK_FAILED = "check_failed"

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
        # never "moot" (an uncertain `agreement_link_send_failed` stays open)
        "agreement_integrity_hold",
        "agreement_link_send_failed",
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
    }
)


def _is_instance_ref(prefix: str) -> bool:
    try:
        uuid.UUID(prefix)
    except ValueError:
        return False
    return True


def key_family(item: StaffItem) -> str:
    """The family of an item's dedupe key: the part before the first colon, or `agreement_instance` when that part is a
    UUID (a signing-reminder item is keyed `<instance public id>:<n>`)."""
    prefix = (item.dedupe_key or "").split(":", 1)[0]
    return INSTANCE if _is_instance_ref(prefix) else prefix


def _ref(item: StaffItem) -> str:
    """The part of the key after the family prefix, or the instance id for an instance-keyed item."""
    head, _, rest = (item.dedupe_key or "").partition(":")
    return head if _is_instance_ref(head) else rest.split(":", 1)[0]


@dataclass(frozen=True)
class Rule:
    """One allow-listed predicate: `check(item, application)` is read-only and answers with a `Result`."""

    check: Callable[[StaffItem, Application], "Result"]


@dataclass(frozen=True)
class Result:
    resolve: bool
    code: str  # why the item is moot (the resolution is `moot_<code>`) when resolving, the why_open code otherwise


def _terminal(item, application) -> Result:
    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    return Result(False, "case_not_terminal")


DECLINED_HUMAN = "declined_human_reply"
AUTOMATED = (
    "automatic",
    "bounce",
    "own_copy",
)  # InboundMessage.classification values the header rule sets for non-human mail


def _closed_reply(item, application) -> Result:
    """`application_closed`: a reply arrived for a closed case. Moot while the case is still terminal, except on a
    declined case when the message is a person's (or cannot be read): an adverse decision is class 4 and the person may
    be appealing, so it stays open. Automatic mail (the existing header rule, `classification != "human"`) on a declined
    case, and any mail on a withdrawn or closed case, resolves."""
    from .models import InboundMessage

    result = _terminal(item, application)
    if not result.resolve or application.stage != Stage.DECLINED:
        return result
    try:
        message = InboundMessage.objects.filter(public_id=_ref(item)).first()
    except ValueError, ValidationError:
        message = None
    if message is None or message.classification not in AUTOMATED:
        return Result(
            False, DECLINED_HUMAN
        )  # a person's mail, an unclassified one or one that cannot be read
    return result


def _contact_verified_existing(item, application) -> Result:
    """Terminal cases only: on any other case the item says a person reviews the existing workflow, and it stays."""
    return _terminal(item, application)


def _address_quality(item, application) -> Result:
    """`agreement_address_quality`: moot on a terminal case, or once a staff-confirmed later version of the same
    agreement type's details has no address problem."""
    from agreements import address_quality
    from agreements.models import AgreementDetailsVersion, AgreementInstance

    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    instance = AgreementInstance.objects.filter(
        public_id=_ref(item), application=application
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


MOVED_SIGNING = (
    "signing_complete_observed",
    "signing_complete_verified",
    "declined",
    "expired",
    "cancelled",
)
MOVED_ISSUE = ("cancelled", "superseded")


def _signing_reminder(item, application) -> Result:
    """`signing_reminder_*`: the reminder's own handler cancels once the agreement is signed, declined, expired,
    cancelled or replaced, and the case is closed. The same facts make its item moot. An agreement in an uncertain state
    (a create, distribute or cancel whose outcome is unknown) is not moot."""
    from agreements.models import AgreementInstance

    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    instance = AgreementInstance.objects.filter(
        public_id=_ref(item), application=application
    ).first()
    if instance is None:
        return Result(False, "agreement_not_found")
    if (
        instance.replaced_at is not None
        or instance.issue_status in MOVED_ISSUE
        or instance.signing_status in MOVED_SIGNING
    ):
        return Result(True, "agreement_moved")
    return Result(False, "agreement_still_unsigned")


def _verification_blocker(item, application) -> Result:
    """`agent_operational_blocker` on a verification link the service could not resend: moot once the applicant's
    contact is verified or the case is terminal. A superseded or expired link alone is not enough (the replacement may
    be the one that failed)."""
    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    if application.contact_verified_at is not None:
        return Result(True, "contact_verified")
    return Result(False, "contact_unverified")


def _blocker_on_terminal_case(item, application) -> Result:
    """`agent_operational_blocker` keyed to a withdrawal exchange or a reply the agent could not answer: only a terminal
    case makes it moot (an unanswered person's mail, or a withdrawal link not delivered, is otherwise still owed)."""
    return _terminal(item, application)


def _coordinator_blocker(item, application) -> Result:
    """`agent_operational_blocker` the coordinator raised for an orphaned case: moot when the case is terminal or
    active (nothing the coordinator tracks is left to do)."""
    if application.stage in TERMINAL_STAGES:
        return Result(True, "case_terminal")
    if application.stage == Stage.ACTIVE:
        return Result(True, "case_active")
    return Result(False, "case_still_open")


ALLOWED = {
    ("application_closed", "inbound"): Rule(_closed_reply),
    ("contact_verified_existing_workflow", "event"): Rule(_contact_verified_existing),
    ("agreement_address_quality", "address"): Rule(_address_quality),
    ("signing_reminder_unavailable", INSTANCE): Rule(_signing_reminder),
    ("signing_reminder_refused", INSTANCE): Rule(_signing_reminder),
    ("signing_reminder_failed", INSTANCE): Rule(_signing_reminder),
    ("agent_operational_blocker", "verification"): Rule(_verification_blocker),
    ("agent_operational_blocker", "withdrawal"): Rule(_blocker_on_terminal_case),
    ("agent_operational_blocker", "inbound"): Rule(_blocker_on_terminal_case),
    ("agent_operational_blocker", "coordinator"): Rule(_coordinator_blocker),
}
REASONS = frozenset(reason for reason, _ in ALLOWED)
# The one allow-listed reason that needs an identity permission to resolve by hand (processing.RESOLUTIONS): terminal only.
TERMINAL_ONLY = frozenset({"contact_verified_existing_workflow"})


def evaluate(item: StaffItem) -> Result:
    """Whether one open item is moot now. Read-only. A kind outside the allow-list is never resolvable."""
    if item.reason_code in RESERVED:
        return Result(False, RESERVED_KIND)
    rule = ALLOWED.get((item.reason_code, key_family(item)))
    if rule is None:
        return Result(False, NO_RULE)
    application = item.application
    if application is None:
        return Result(False, NO_CASE)
    return rule.check(item, application)


def _candidates():
    return (
        StaffItem.objects.filter(
            status=StaffItem.Status.OPEN, reason_code__in=sorted(REASONS)
        )
        .exclude(reason_code__in=RESERVED)
        .select_related("application")
        .order_by("pk")
    )


def census() -> Counter:
    """The digest's read-only view: for every open item of an allow-listed reason, `<reason>:<why_open>` (it stays open
    and why) or `<reason>:resolvable` (the next sweep resolves it). Counts and codes only."""
    counts: Counter = Counter()
    for item in _candidates():
        try:
            result = evaluate(item)
        except Exception as exc:  # one unreadable item never hides the rest
            counts[f"{item.reason_code}:{CHECK_FAILED}:{type(exc).__name__}"] += 1
            continue
        counts[
            f"{item.reason_code}:{'resolvable' if result.resolve else result.code}"
        ] += 1
    return counts


def _resolve_one(pk: int) -> str:
    """Re-evaluate under the application and then the item lock (the order `processing.resolve_exception` takes), and
    resolve when still moot. Returns the outcome code."""
    item = StaffItem.objects.select_related("application").get(pk=pk)
    if item.application_id is not None:
        Application.objects.select_for_update(of=("self",)).get(pk=item.application_id)
    item = (
        StaffItem.objects.select_for_update(of=("self",))
        .select_related("application")
        .get(pk=pk)
    )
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


def sweep() -> Counter:
    """Bob's step in the reconcile sweep: resolve every allow-listed open item whose predicate holds, leave the rest open.
    Returns counts keyed `resolved:<reason>:<because>`, `<reason>:<why_open>` and `already_resolved`; `denied` (and
    nothing else) when the matrix or the deny switch refuses. A failure on one item is counted and the others go on."""
    counts: Counter = Counter()
    if not principals.delegated(ACTION):
        counts[DENIED] += 1
        return counts
    resolved = 0
    for item in list(_candidates()):
        if resolved >= MAX_RESOLUTIONS:
            counts["deferred_to_next_sweep"] += 1
            continue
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
        elif outcome == "already_resolved":
            counts[outcome] += 1
        else:
            counts[f"{item.reason_code}:{outcome}"] += 1
    return counts
