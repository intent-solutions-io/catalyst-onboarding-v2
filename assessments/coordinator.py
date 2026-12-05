"""Bob's coordinator loop (decision record 039, slice H).

Three pieces, all deterministic (no model call here):

- `classify(application)` observes one open case and says what holds it: a next action Bob may take now, work already
  queued, a waiting condition (the applicant, a signature, a provider outage), an open staff hand-off, or nothing at all.
  Every open case should land in one of the first five; "nothing" is the defect the reconciler exists to catch.
- `coordinate_case` (ledger action, one per application) re-classifies under the application lock, takes the action only
  when `config.authority.permitted` allows it, verifies the result by classifying again, and records an application event
  with actor type `agent`. When nothing permitted applies to an orphaned case, it opens one Tier 3 staff item and records
  the facts, the policy, what was tried, a recommendation and the decision required. Automation pauses and a daily cap
  bind it like every automated path.
- `reconcile_sweep` (ledger action, every CATALYST_RECONCILE_SECONDS) classifies every open case and queues
  `coordinate_case` for those with a next action or nothing; `catalyst_reconcile --dry-run` prints the same table.

Actions owned by sibling slices are reached through `CAPABILITIES`: a missing module is recorded as
`capability_not_deployed` and changes nothing, so this loop works before those slices ship and uses them once they do.
"""

import importlib
import logging
from dataclasses import asdict, dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.db.models.functions import Now, TruncDate

from applications.models import TERMINAL_STAGES, Application, ApplicationEvent, Stage
from accounts import principals
from config import authority
from correspondence.models import MailboxCursor, Question, StaffItem
from correspondence.staff_items import blocking_items, open_item
from workflow import ledger
from workflow.models import AutomationPause, PendingAction

logger = logging.getLogger(__name__)
Status = PendingAction.Status

KIND = "coordinate_case"
SWEEP = "reconcile_sweep"
SWEEP_SUBJECT = ("system", "00000000-0000-0000-0000-000000000039")
POLICY_VERSION = 1
ACTOR = authority.actor_ref("coordinator")
EVENT = "agent_coordinated"
DONE_STAGES = (*TERMINAL_STAGES, Stage.ACTIVE)
TIER3_PREFIX = "agent_"
HUMAN_DECISION = "awaiting_qualification_decision"
CHECK_FAILED = "check_failed"
TECHNICAL = "technical_recovery"
# Verdict kinds: the first five mean the case has an owner; "none" means it has none.
NEXT, QUEUED, WAITING, STAFF, TIER3, NONE = (
    "next_action",
    "work_queued",
    "waiting",
    "staff_item",
    "tier3",
    "none",
)


@dataclass
class Verdict:
    code: str
    kind: str
    action: str = ""
    detail: dict = field(default_factory=dict)

    @property
    def owned(self) -> bool:
        return self.kind != NONE


def collector_down() -> bool:
    return (
        MailboxCursor.objects.filter(state=MailboxCursor.State.BLOCKED).exists()
        or MailboxCursor.objects.filter(consecutive_failures__gte=3).exists()
    )


def _pending(application):
    return PendingAction.objects.filter(
        subject_type="application",
        subject_id=application.public_ref,
        status__in=(Status.QUEUED, Status.RUNNING),
    ).exclude(kind__in=(KIND, "twenty_project"))


def _open_items(application):
    """The open items that count for the case: never an internal one (staff_items.INTERNAL_ONLY)."""
    return blocking_items(application)


def classify(
    application, *, mail_down: bool | None = None, inspect_import_history: bool = True
) -> Verdict:
    """What holds this case, by fixed rules in a fixed order. Read-only."""
    from config.system_health import awaiting_signature

    from .models import AssessmentRun

    stage = application.stage
    if stage in DONE_STAGES:
        return Verdict("done", WAITING)
    mail_down = collector_down() if mail_down is None else mail_down
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        return Verdict("paused", WAITING)
    items = list(_open_items(application).values_list("reason_code", flat=True))
    delegations = _open_items(application).filter(reason_code__startswith=TIER3_PREFIX)
    tier3 = sorted(
        delegations.exclude(technical_items()).values_list("reason_code", flat=True)
    )
    if tier3:
        return Verdict(tier3[0], TIER3, detail={"items": tier3})
    protected = sorted(
        set(items).intersection({"identity_conflict", "sanctions_concern"})
    )
    if protected:
        return Verdict(protected[0], STAFF, detail={"items": protected})
    technical = delegations.filter(technical_items()).order_by("reason_code").first()
    if technical:
        return Verdict(technical.reason_code, TECHNICAL)
    pending = sorted(set(_pending(application).values_list("kind", flat=True)))
    if pending:
        return Verdict("work_queued", QUEUED, detail={"kinds": pending})
    held = sorted(
        set(
            PendingAction.objects.filter(
                subject_type="application",
                subject_id=application.public_ref,
                status=Status.HELD,
            ).values_list("kind", flat=True)
        )
    )
    if held:  # held for an owner activation or release: a recorded waiting condition, not a stall
        return Verdict("held_for_activation", WAITING, detail={"kinds": held})
    if stage == Stage.LAPSED:
        return Verdict("lapsed_waiting_on_applicant", WAITING)
    if stage == Stage.ON_HOLD:
        return Verdict("on_hold", WAITING)
    if application.contact_verified_at is None:
        # Any stage (an imported case too): a live verification link means the applicant holds the next step.
        from applications.staff import active_challenge

        challenge = active_challenge(application)
        if challenge is not None and challenge.expires_at > _now() and not items:
            # An open staff item still shows (it is classified below): the wait never hides it (PR #230 review).
            return Verdict("waiting_on_applicant_verification", WAITING)
    if stage == Stage.AWAITING_ANSWERS:
        open_q = Question.objects.filter(
            application=application,
            approval_state=Question.Approval.APPROVED,
            status__in=(Question.Status.OPEN, Question.Status.REPLY_PENDING),
        )
        if open_q.filter(status=Question.Status.REPLY_PENDING).exists() and mail_down:
            return Verdict("collector_down", WAITING)
        if open_q.exists():
            return Verdict(
                "collector_down" if mail_down else "waiting_on_applicant", WAITING
            )
    if stage in (Stage.AGREEMENTS, Stage.ADMITTED) and awaiting_signature(application):
        return Verdict("waiting_on_signature", WAITING)
    if stage in (Stage.AGREEMENTS_COMPLETE, Stage.PROVISIONING) and mail_down:
        return Verdict("provider_outage", WAITING)
    if (
        stage == Stage.ASSESSING
        and not AssessmentRun.objects.filter(
            application=application,
            status__in=(AssessmentRun.Status.QUEUED, AssessmentRun.Status.RESERVED),
        ).exists()
    ):
        return Verdict("assessment_missing", NEXT, action="requeue_missing_assessment")
    if (
        stage == Stage.AWAITING_DECISION
        and hasattr(application, "first_generation")
        and application.contact_verified_at
        is not None  # a review needs verified contact (firstgen.review.prepare)
    ):
        if not inspect_import_history:
            # Aggregate reports do not need the personal history used to verify a legacy snapshot.
            return Verdict("imported_review_or_decision", STAFF if items else WAITING)
        stale = _legacy_stale(application)
        if stale:
            return Verdict(stale, NEXT, action="reprepare_legacy_review")
        if not AssessmentRun.objects.filter(
            application=application, status=AssessmentRun.Status.SUCCEEDED
        ).exists():
            return Verdict(
                "legacy_assessment_missing", NEXT, action="continue_imported_assessment"
            )
    if stage == Stage.CONTACT_VERIFIED and items and set(items) == {"claims_missing"}:
        # 9kg.105: parked only because the submission had no claim fields; it now goes on with no evidence items.
        return Verdict("claims_missing", NEXT, action="proceed_without_claims")
    if items:
        return Verdict(sorted(items)[0], STAFF, detail={"items": sorted(items)})
    if stage == Stage.AWAITING_DECISION:
        # A native case the routine policy left for a person (needs_human): owned by the decision queue.
        return Verdict(HUMAN_DECISION, WAITING)
    return Verdict(f"unowned_{stage}", NONE)


def _now():
    from django.utils import timezone

    return timezone.now()


def _legacy_stale(application) -> str:
    try:
        review = importlib.import_module("firstgen.review")
    except (
        ImportError
    ):  # pragma: no cover - firstgen is installed everywhere it is used
        return ""
    reason = getattr(review, "stale_reason", None)  # slice D (#222)
    if reason is not None:
        return reason(application)
    return (
        "legacy_review_stale" if review.assessment_context(application) is False else ""
    )


# --- actions ----------------------------------------------------------------------------------------------------------


def _requeue_assessment(application) -> str:
    from .runs import enqueue_assessment

    why = []
    run = enqueue_assessment(application, "coordinator", why=why)
    return "queued" if run is not None else (why[0] if why else "nothing_to_queue")


def _proceed_without_claims(application) -> str:
    """9kg.105: resolve the `claims_missing` item and run evidence collection again, which now goes on with no evidence
    items (assessments.collection). The finished start action is queued once more under the application lock."""
    from applications.confirmation import START_EVIDENCE_COLLECTION
    from correspondence.staff_items import resolve_item

    with transaction.atomic():
        Application.objects.select_for_update(of=("self",)).get(pk=application.pk)
        requeued = PendingAction.objects.filter(
            kind=START_EVIDENCE_COLLECTION,
            subject_type="application",
            subject_id=application.public_ref,
            status=Status.DONE,
        ).update(status=Status.QUEUED, attempts=0, due_at=Now(), last_error="")
        if not requeued:
            return "no_finished_start_action"
        for item in _open_items(application).filter(reason_code="claims_missing"):
            resolve_item(
                item,
                code="proceeding_without_claims",
                actor_ref=authority.actor_ref("coordinator"),
                note="No claim fields: evidence collection runs again with no items; the routine policy asks for a"
                " work example.",
                actor_type=ApplicationEvent.ActorType.AGENT,
            )
    return "queued"


def _continue_imported(application, claim=None):
    from firstgen import review

    if claim is None:
        return "coordinator_claim_required"
    try:
        review.continue_from_coordinator(application.pk, claim)
    except review.Refused as exc:
        return str(exc)
    return "queued"


# action -> callable(application) -> outcome code. Each action's authority comes from config.authority.
CAPABILITIES = {
    "requeue_missing_assessment": _requeue_assessment,
    "proceed_without_claims": _proceed_without_claims,  # 9kg.105
    "continue_imported_assessment": _continue_imported,  # slice D (#222)
    "reprepare_legacy_review": lambda application: (
        "capability_not_deployed"
    ),  # needs a reviewed note (slice D)
}
# The authority entry each coordinator action is checked against.
AUTHORITY_FOR = {
    "requeue_missing_assessment": "requeue_missing_assessment",
    "proceed_without_claims": "proceed_without_claims",
    "continue_imported_assessment": "routine_admit",
    "reprepare_legacy_review": "reprepare_legacy_review",
}


def coordinated_today() -> int:
    return (
        ApplicationEvent.objects.filter(kind=EVENT, actor_ref=ACTOR)
        .annotate(day=TruncDate("occurred_at"))
        .filter(day=TruncDate(Now()))
        .count()
    )


def record(application, verdict, *, action="", outcome="", after=None, attempts=0):
    ApplicationEvent.objects.create(
        application=application,
        kind=EVENT,
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
        data={
            "classification": verdict.code,
            "kind": verdict.kind,
            "action": action,
            "outcome": outcome,
            "after": after.code if after else "",
            "attempts": attempts,
            "policy_version": POLICY_VERSION,
            "matrix_version": authority.VERSION,
        },
    )


def attempted_today(application, verdict) -> bool:
    """Whether the coordinator already tried this action for this verdict today: one attempt per verdict per day."""
    return (
        ApplicationEvent.objects.filter(
            application=application,
            kind=EVENT,
            actor_ref=ACTOR,
            data__classification=verdict.code,
            data__action=verdict.action,
        )
        .annotate(day=TruncDate("occurred_at"))
        .filter(day=TruncDate(Now()))
        .exists()
    )


def technical_items():
    return Q(reason_code="agent_operational_blocker") | Q(
        reason_code="agent_outside_authority", dedupe_key__startswith="coordinator:"
    )


def escalate(application, verdict, *, tried: list, recommendation: str):
    """One Tier 3 item per case and code, with the facts a person needs to decide."""
    code = "operational_blocker"
    reason = f"{TIER3_PREFIX}{code}"
    existing = StaffItem.objects.filter(
        application=application, reason_code=reason, status=StaffItem.Status.OPEN
    ).first()
    if existing:
        return existing
    item = open_item(
        reason, f"coordinator:{application.public_ref}", application=application
    )
    ApplicationEvent.objects.create(
        application=application,
        kind="needs_staff_attention",
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
        data={
            "reason": reason,
            "facts": {
                "stage": application.stage,
                "classification": verdict.code,
                **verdict.detail,
                **({"refusal": tried[-1].get("outcome", "")} if tried else {}),
            },
            "policy": f"039 matrix v{authority.VERSION}",
            "attempts": tried,
            "recommendation": recommendation,
            "decision_required": "Technical recovery is required. Review the recorded condition and queued work.",
        },
    )
    return item


@transaction.atomic
def coordinate(application, *, claim=None) -> Verdict:
    """Inside the caller's transaction with the application locked."""
    application = Application.objects.select_for_update().get(pk=application.pk)
    ledger.fence_subject(
        claim, kind=KIND, subject_type="application", subject_id=application.public_ref
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('catalyst.coordinator.daily'))"
        )
    if coordinated_today() >= settings.CATALYST_COORDINATOR_DAILY_CAP:
        return Verdict("daily_cap_reached", TECHNICAL)
    verdict = classify(application)
    if not principals.delegated("reconcile_case"):
        return Verdict("reconcile_case_unavailable", TECHNICAL)
    if verdict.kind == WAITING and verdict.code == "paused":
        return verdict
    if verdict.kind == NEXT:
        permission = AUTHORITY_FOR.get(verdict.action, verdict.action)
        if not principals.delegated(permission):
            record(application, verdict, action=verdict.action, outcome="not_permitted")
            escalate(
                application,
                verdict,
                tried=[{"action": verdict.action, "outcome": "not_permitted"}],
                recommendation=f"Verify the configured grant and implementation for '{verdict.action}'.",
            )
            return classify(application)
        if attempted_today(application, verdict):
            return verdict  # nothing changed since today's attempt: no new event, no second try
        if verdict.action == "continue_imported_assessment":
            outcome = _continue_imported(application, claim)
        else:
            outcome = CAPABILITIES[verdict.action](application)
        application.refresh_from_db()
        after = classify(application)
        record(
            application,
            verdict,
            action=verdict.action,
            outcome=outcome,
            after=after,
            attempts=1,
        )
        stuck = after.kind == NEXT and after.code == verdict.code
        if outcome != "queued" and (stuck or not after.owned):
            # A refusal (or a permitted capability that is not deployed) that leaves the case where it was would be
            # retried every sweep forever; hand it to a person once instead.
            escalate(
                application,
                verdict,
                tried=[
                    {"action": verdict.action, "outcome": outcome, "refusal": outcome}
                ],
                recommendation=f"The step '{verdict.action}' was refused ({outcome}); correct that condition "
                "and verify recovery.",
            )
            application.refresh_from_db()
            return classify(application)
        return after
    if verdict.kind == NONE:
        record(application, verdict, outcome="escalated")
        escalate(
            application,
            verdict,
            tried=[],
            recommendation=f"Investigate missing workflow ownership in {application.stage} with nothing pending.",
        )
    return verdict


def queue(application) -> bool:
    """Queue one coordinate_case for this case unless one is already queued or running."""
    if PendingAction.objects.filter(
        kind=KIND,
        subject_id=application.public_ref,
        status__in=(Status.QUEUED, Status.RUNNING),
    ).exists():
        return False
    n = (
        PendingAction.objects.filter(
            kind=KIND, subject_id=application.public_ref
        ).count()
        + 1
    )
    try:
        with transaction.atomic():
            PendingAction.objects.create(
                kind=KIND,
                subject_type="application",
                subject_id=application.public_ref,
                input_ref="",
                idempotency_key=f"{KIND}:{application.public_ref}:{n}",
            )
    except IntegrityError:
        return False
    return True


class CoordinateCase:
    kind = KIND
    redeliverable = (
        True  # idempotent: a repeat re-classifies and finds the work already done
    )
    automated = True  # the ledger skips a paused application

    def lock_subject(self, claim) -> None:
        Application.objects.select_for_update().filter(
            public_ref=claim.subject_id
        ).first()

    def record(self, claim, kind, data) -> None:
        pass

    def run(self, claim) -> None:
        with transaction.atomic():
            application = Application.objects.select_for_update().get(
                public_ref=claim.subject_id
            )
            verdict = coordinate(application, claim=claim)
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error=verdict.code if verdict.kind == TECHNICAL else "",
            )


# --- the sweep ----------------------------------------------------------------------------------------------------------


def open_cases():
    return Application.objects.exclude(stage__in=DONE_STAGES).order_by("pk")


def reconcile(*, dry_run: bool) -> list:
    """Classify every open case; queue coordinate_case for a next action or an unowned case unless `dry_run`."""
    mail_down = collector_down()
    rows = []
    for application in open_cases():
        queued = False
        try:
            with (
                transaction.atomic()
            ):  # a savepoint: one bad case never aborts the sweep
                verdict = classify(application, mail_down=mail_down)
                if verdict.kind in (NEXT, NONE):
                    if not principals.delegated("reconcile_case"):
                        verdict = Verdict(
                            "reconcile_case_unavailable",
                            TECHNICAL,
                            detail={"classification": verdict.code},
                        )
                    elif not dry_run:
                        queued = queue(application)
        except Exception as exc:  # recorded per case and the sweep continues
            logger.error(
                "reconcile: case %s failed: %s",
                application.reference,
                type(exc).__name__,
            )
            verdict = Verdict(
                CHECK_FAILED, CHECK_FAILED, detail={"error": type(exc).__name__}
            )
        rows.append(
            {
                "reference": application.reference,
                "stage": application.stage,
                **asdict(verdict),
                "queued": queued,
            }
        )
    return rows


def schedule_sweep(n: int | None = None, delay: float = 0.0) -> bool:
    active = PendingAction.objects.filter(
        kind=SWEEP, status__in=(Status.QUEUED, Status.RUNNING)
    )
    if n is None and active.exists():
        return False
    n = n if n is not None else PendingAction.objects.filter(kind=SWEEP).count() + 1
    try:
        with transaction.atomic():
            PendingAction.objects.create(
                kind=SWEEP,
                subject_type=SWEEP_SUBJECT[0],
                subject_id=SWEEP_SUBJECT[1],
                input_ref="",
                idempotency_key=f"{SWEEP}:{n}",
                due_at=Now() + timedelta(seconds=delay),
            )
    except IntegrityError:
        return False
    return True


def _sweep_number(claim) -> int:
    key = (
        PendingAction.objects.filter(pk=claim.id)
        .values_list("idempotency_key", flat=True)
        .first()
        or ""
    )
    try:
        return int(key.rsplit(":", 1)[1])
    except IndexError, ValueError:
        return 0


class ReconcileSweep:
    kind = SWEEP
    redeliverable = True
    automated = False  # it only classifies and queues; each coordinate_case honours the case's pause itself

    def lock_subject(self, claim) -> None:
        pass

    def record(self, claim, kind, data) -> None:
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            schedule_sweep(
                _sweep_number(claim) + 1, settings.CATALYST_RECONCILE_SECONDS
            )

    def run(self, claim) -> None:
        rows = reconcile(dry_run=False)
        n = _sweep_number(claim)
        logger.info(
            "reconcile sweep: %s open case(s), %s queued",
            len(rows),
            sum(r["queued"] for r in rows),
        )
        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            write=lambda: schedule_sweep(n + 1, settings.CATALYST_RECONCILE_SECONDS),
        )


# --- completeness -------------------------------------------------------------------------------------------------------


def completeness() -> dict:
    """Record gaps the reconciler reports (counts and references only):

    - `unfiled_without_item`: a message the server accepted whose filed copy failed, with no `filed_copy_failed` item;
    - `reply_without_outcome`: a human reply processed on a case with no reading, no question link and no exception
      reason, so nothing records why it needed none.
    """
    from correspondence.models import (
        InboundMessage,
        OutboundMessage,
        QuestionReplyLink,
        ReplyInterpretation,
    )

    flagged = StaffItem.objects.filter(reason_code="filed_copy_failed").values(
        "approved_message_id"
    )
    unfiled = (
        OutboundMessage.objects.filter(
            status=OutboundMessage.Status.ACCEPTED_BY_SERVER, filed_copy_state="failed"
        )
        .exclude(approved_message_id__in=flagged)
        .select_related("application")
    )
    linked = QuestionReplyLink.objects.values("inbound_message_id")
    read = ReplyInterpretation.objects.values("message_id")
    silent = (
        InboundMessage.objects.filter(
            application__isnull=False,
            classification="human",
            status=InboundMessage.Status.PROCESSED,
            exception_reason="",
        )
        .exclude(pk__in=linked)
        .exclude(pk__in=read)
        .select_related("application")
    )
    return {
        "unfiled_without_item": sorted(
            {m.application.reference for m in unfiled if m.application}
        ),
        "reply_without_outcome": sorted({m.application.reference for m in silent}),
    }


# --- the owner digest ---------------------------------------------------------------------------------------------------


def digest() -> str:
    """Counts by stage and classification, then Tier 3 items only. No names, addresses or message text."""
    from collections import Counter

    rows = reconcile(dry_run=True)
    stages = Counter(r["stage"] for r in rows)
    kinds = Counter(r["kind"] for r in rows)
    tier3 = list(
        StaffItem.objects.filter(
            status=StaffItem.Status.OPEN, reason_code__startswith=TIER3_PREFIX
        )
        .exclude(technical_items())
        .select_related("application")
        .order_by("opened_at")
    )
    lines = [f"Catalyst daily digest: {len(rows)} open case(s)"]
    lines.append(
        "By stage: " + ", ".join(f"{k} {v}" for k, v in sorted(stages.items()))
    )
    lines.append("By state: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    unowned = [r["reference"] for r in rows if r["kind"] == NONE]
    if unowned:
        lines.append("Unowned (defect): " + ", ".join(unowned))
    failed = [r["reference"] for r in rows if r["kind"] == CHECK_FAILED]
    if failed:
        lines.append("Check failed (defect): " + ", ".join(failed))
    technical = [r["reference"] for r in rows if r["kind"] == TECHNICAL]
    if technical:
        lines.append("Technical recovery: " + ", ".join(technical))
    decisions = [r["reference"] for r in rows if r["code"] == HUMAN_DECISION]
    lines.append(f"Awaiting your qualification decision: {len(decisions)}")
    if decisions:
        lines.append("  " + ", ".join(decisions))
    gaps = completeness()
    for name, refs in gaps.items():
        if refs:
            lines.append(f"Record gap {name}: " + ", ".join(refs))
    lines.append(f"Needs you (Tier 3): {len(tier3)}")
    for item in tier3:
        ref = item.application.reference if item.application else "-"
        lines.append(f"  {ref}  {item.reason_code}  since {item.opened_at:%Y-%m-%d}")
    return "\n".join(lines)
