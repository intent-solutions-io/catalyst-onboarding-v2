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

bbl.18.5: a reply that awaits processing with no owner (no open item, no pending question link, no work of its own) is
`reply_unowned`, checked before queued work is read as ownership: Bob opens one `reply_needs_review` item for it
(`reown_reply`, record only, in `RECORD_ONLY`), and a second finding for the same reply escalates instead of looping.

bbl.22: the same reply check reaches active cases (not terminal), as its own step of the sweep (`reown_active_replies`): it
reopens a reply's review once and nothing else for such a case (no classification, no `agent_coordinated` event).

bbl.9: the coordinator's own `unowned_submitted` hand-off is closed by `resolve_own_items` (a step of the sweep, record
only) once the case would be owned without it, as the agent, with `case_owned_again`; no other item and no other
classification is touched. An expired verification link is already an applicant wait (`verification_expired`), so the
hand-off is not opened for it; a person owns it once the resend limit is used up (`verification_expired` staff item).

a28.6 (assessment-rerun slice): a case in `assessing` whose only open item is `assessment_failed`, with no run queued or
reserved and no live `run_assessment` row, and whose latest run ended `invalid_output_after_repair` (the model's answer
was still refused after its one repair: `technical_rerun`), is Bob's, not a person's: the existing
`requeue_missing_assessment` action runs `enqueue_assessment(application, "coordinator")` and settles the item as the
agent, like a staff rerun. At most `RERUN_LIMIT` coordinator runs per snapshot and `RERUN_CASE_LIMIT` coordinator reruns
per application (the per-application run budget is unlimited in production, and a changed snapshot resets the first
count). A pause never reaches the action: `classify` yields `paused` first and `coordinate` returns on it, since
`enqueue_assessment` itself has no pause check; a geographic hold is stopped inside `enqueue_assessment` (`ensure_hold`),
as are the request budget, a succeeded snapshot and a run in flight, and that refusal is the outcome. A provider failure
is not a cause: it has had its own 24-hour retry window (`workflow.provider_retry`) and its code does not say whether the
failure was an outage or a refused key, so it stays with staff, as do a refusal, a cap, an unapproved model use, an
unexpected model behaviour and a handler defect.

9kg.124: a case in `awaiting_decision` whose routine advance ("ask a question") ran out of attempts only because the owner's
recorded model-use approval for the clarification draft or its check was stale or missing, whose only open item is that
run's `routine_advance_failed`, and whose approvals now pass, is Bob's: `requeue_routine_advance` queues one further
`routine_advance` row for the same run (once per run: `routine_requeue_due`) and settles the item as the agent. The coordinator
itself makes no decision and calls no model: the row's own handler re-reads the case and applies the routine policy under the
authority it already has, before anything is drafted, sent or admitted. The dispatch guard's
discovery recomputes the same condition without the approval read (`approvals=False`): the source role cannot read the
owner's approval records, and the approval is not what the receipt attests.

Actions owned by sibling slices are reached through `CAPABILITIES`: a missing module is recorded as
`capability_not_deployed` and changes nothing, so this loop works before those slices ship and uses them once they do.
"""

import importlib
import logging
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Case, F, Q, Value, When
from django.db.models.functions import Now, TruncDate

from applications.models import (
    DONE_STAGES,
    TERMINAL_STAGES,
    Application,
    ApplicationEvent,
    Stage,
)
from accounts import principals
from config import authority
from correspondence import item_resolver
from correspondence.models import MailboxCursor, Question, StaffItem
from correspondence.staff_items import (
    HOLDS_A_STEP,
    INTERNAL_ONLY,
    REOWN_EVENT,
    blocking_items,
    event as staff_event,
    mail_without_a_case,
    open_item,
    resolve_item,
    technical_items,  # bbl.18.5: moved to staff_items so the reminder holds share it; still `coordinator.technical_items`
    unowned_human_replies,
)
from workflow import ledger, standing_backfill
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_sources import SIGNED_COPY

from . import approval

logger = logging.getLogger(__name__)
Status = PendingAction.Status

KIND = "coordinate_case"
SWEEP = "reconcile_sweep"
SWEEP_SUBJECT = ("system", "00000000-0000-0000-0000-000000000039")
POLICY_VERSION = 1
ACTOR = authority.actor_ref("coordinator")
EVENT = "agent_coordinated"
TIER3_PREFIX = "agent_"
HUMAN_DECISION = "awaiting_qualification_decision"
CHECK_FAILED = "check_failed"
TECHNICAL = "technical_recovery"
RERUN_LIMIT = 2  # a28.6: coordinator runs per snapshot, counting the first requeue; the third stays with staff
RERUN_CASE_LIMIT = 4  # a28.6: coordinator reruns per application, whatever the snapshot; the fifth stays with staff
RERUN_CAUSE = "invalid_output_after_repair"  # the one technical cause (a run's `invalid_output` ending)
ROUTINE_REQUEUE = (
    "requeue_routine_advance"  # 9kg.124: the coordinator action and its authority entry
)
ROUTINE_REQUEUE_CODE = "routine_requeue"  # its verdict
ROUTINE_REQUEUE_EVENT = (
    "routine_advance_requeued"  # the coordinator's own record of it, once per run
)
# The ledger reasons a routine row ends with when the draft or the check was refused for the owner's approval alone.
ROUTINE_APPROVAL_CAUSES = frozenset(
    f"self_caused:ModelUnavailable:{code}" for code in approval.APPROVAL_REFUSALS
)
RERUN_PREFIX = "assessment_rerun_"  # + the number of this rerun, so each rerun is its own verdict for the daily attempt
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
    ).exclude(kind__in=(KIND, "twenty_project", SIGNED_COPY))


def _authority_kinds() -> dict:
    from workflow import release_held

    return release_held.authority_kinds()


def _open_items(application, ignore_items=()):
    """The open items that count for the case: never an internal one (staff_items.INTERNAL_ONLY), and never one named in
    `ignore_items` (bbl.9: the case's own coordinator hand-off, when asking whether the case is owned without it)."""
    items = blocking_items(application)
    return items.exclude(pk__in=list(ignore_items)) if ignore_items else items


def classify(
    application,
    *,
    mail_down=None,
    inspect_import_history=True,
    record_only=True,
    ignore_items=(),
    approvals=True,
) -> Verdict:
    """Primary dispatch condition. Each mutation still enforces its domain prerequisites.

    `record_only=False` leaves out the actions that only write the case's own records (`RECORD_ONLY`: bbl.18.5's
    `reown_reply`). The source-evidence observers ask it that way: they scope a receipt for a discovered effect, a
    record-only action needs none, and they read under a role that cannot see correspondence.

    `ignore_items` (bbl.9) are item primary keys read as if they were not open: the question "would this case be owned
    without its own hand-off?" that `resolve_own_items` asks.

    `approvals=False` (9kg.124) leaves the owner's model-use approvals out of `routine_requeue_due`: the source-evidence
    observers run under a role that cannot read them, and scope a receipt for the obligation, not for the approval."""
    return next(
        _conditions(
            application,
            mail_down=mail_down,
            inspect_import_history=inspect_import_history,
            record_only=record_only,
            ignore_items=ignore_items,
            approvals=approvals,
        ),
        Verdict(f"unowned_{application.stage}", NONE),
    )


def explain(
    application, *, mail_down=None, inspect_import_history=True
) -> list[Verdict]:
    """The first condition is primary. Later conditions are concurrent work, never permission to act."""
    conditions = list(
        _conditions(
            application,
            mail_down=mail_down,
            inspect_import_history=inspect_import_history,
        )
    )
    if not conditions:
        conditions.append(Verdict(f"unowned_{application.stage}", NONE))
    internal = sorted(
        set(
            application.staff_items.filter(
                status=StaffItem.Status.OPEN, reason_code__in=INTERNAL_ONLY
            ).values_list("reason_code", flat=True)
        )
    )
    if internal:
        conditions.append(
            Verdict("internal_followup", TECHNICAL, detail={"items": internal})
        )
    withdrawal_states = set(
        application.withdrawals.filter(
            state__in=("pending", "sent", "uncertain", "expired")
        ).values_list(
            Case(
                When(state="sent", expires_at__lte=Now(), then=Value("expired")),
                default=F("state"),
            ),
            flat=True,
        )
    )
    for state in sorted(withdrawal_states):
        conditions.append(Verdict(f"withdrawal_confirmation_{state}", WAITING))
    for state in (Status.UNCERTAIN, Status.FAILED):
        kinds = sorted(
            set(
                PendingAction.objects.filter(
                    subject_type="application",
                    subject_id=application.public_ref,
                    status=state,
                ).values_list("kind", flat=True)
            )
        )
        if kinds:
            # A terminal action describes its own attempt. The domain may already have a later recovery receipt.
            conditions.append(
                Verdict(f"ledger_{state}", TECHNICAL, detail={"kinds": kinds})
            )
    return conditions


def _recovered_assessment(application):
    """Only this coordinator's own missing-assessment ticket and a subsequent run/job receipt qualify."""
    item = application.staff_items.filter(
        status="open",
        reason_code="agent_operational_blocker",
        dedupe_key=f"coordinator:{application.public_ref}",
    ).first()
    if (
        not item
        or not application.events.filter(
            kind="needs_staff_attention",
            actor_ref=ACTOR,
            data__item=str(item.public_id),
            data__facts__classification="assessment_missing",
        ).exists()
    ):
        return None
    receipt = (
        application.events.filter(
            kind="assessment_queued",
            occurred_at__gte=item.opened_at,
            data__has_key="pending_action_id",
        )
        .order_by("-pk")
        .first()
    )
    if not receipt:
        return None
    from uuid import UUID
    from .models import AssessmentRun

    job_id = receipt.data.get("pending_action_id")
    try:
        run_id = UUID(str(receipt.data.get("run")))
    except ValueError:
        return None
    if type(job_id) is not int or not 0 < job_id <= 2**63 - 1:
        return None
    job = PendingAction.objects.filter(
        pk=job_id,
        kind="run_assessment",
        subject_type="application",
        subject_id=application.public_ref,
        input_ref=str(run_id),
    ).first()
    if not job or job.status not in (Status.QUEUED, Status.RUNNING, Status.DONE):
        return None
    run_statuses = (
        [AssessmentRun.Status.SUCCEEDED]
        if job.status == Status.DONE
        else [AssessmentRun.Status.QUEUED, AssessmentRun.Status.RESERVED]
    )
    if not application.assessment_runs.filter(
        public_id=run_id, status__in=run_statuses
    ).exists():
        return None
    return item


def technical_rerun(application) -> int:
    """a28.6: the number (1 to `RERUN_LIMIT`) of the coordinator rerun this case is due, or 0 when none is. Due only when
    the case is `assessing` with no run queued or reserved and no live `run_assessment` row; the one open item that counts
    is `assessment_failed`, and it is the latest run's own; that run ended `invalid_output` with the code
    `RERUN_CAUSE` (only a final attempt ends `invalid_output`, and only a provider error ends `failed`, so `failed` is
    never a rerun cause); the coordinator has run fewer than `RERUN_LIMIT` runs for its snapshot; and it has requested
    fewer than `RERUN_CASE_LIMIT` reruns for the application (its own `assessment_rerun_requested` events). A provider
    failure, a refusal, a cap, an unapproved model use, `unexpected_model_behavior` and `handler_error` are not causes:
    they stay with staff. Reads only; the caller holds the application lock when it acts.

    The source-evidence observers ask this under the read-only `catalyst_source` role (the dispatch guard's discovery
    recomputes the verdict), which may read a run's id, public id and status but not its `error_code`, `trigger` or
    snapshot digest. So the cause is read from the run's own ledger row (`last_error` is the run's `error_code`, written in
    the same finish) and the bound from the `assessment_queued` events (`trigger` and a snapshot prefix), never from
    columns that role does not hold. A run whose queued event is missing is not due: absence never establishes a count."""
    from .models import AssessmentRun

    if application.stage != Stage.ASSESSING:
        return 0
    runs = AssessmentRun.objects.filter(application=application)
    ledger_rows = PendingAction.objects.filter(
        kind="run_assessment",
        subject_type="application",
        subject_id=application.public_ref,
    )
    if (
        runs.filter(
            status__in=(AssessmentRun.Status.QUEUED, AssessmentRun.Status.RESERVED)
        ).exists()
        or ledger_rows.filter(
            status__in=(Status.QUEUED, Status.RUNNING, Status.HELD)
        ).exists()
    ):
        return 0
    latest = runs.order_by("-id").values_list("public_id", "status").first()
    if latest is None or latest[1] != AssessmentRun.Status.INVALID_OUTPUT:
        return 0
    cause = (
        ledger_rows.filter(input_ref=str(latest[0]))
        .order_by("-id")
        .values_list("last_error", flat=True)
        .first()
    )
    if cause != RERUN_CAUSE:
        return 0
    items = list(_open_items(application).values_list("reason_code", "dedupe_key"))
    if not items or any(
        item != ("assessment_failed", f"run:{latest[0]}") for item in items
    ):
        return 0
    queued = (
        application.events.filter(kind="assessment_queued", data__run=str(latest[0]))
        .values_list("data", flat=True)
        .first()
    )
    snapshot = (queued or {}).get("snapshot")
    if not snapshot:
        return 0
    used = application.events.filter(
        kind="assessment_queued", data__trigger="coordinator", data__snapshot=snapshot
    ).count()
    asked = application.events.filter(
        kind="assessment_rerun_requested", actor_ref=ACTOR
    ).count()
    return used + 1 if used < RERUN_LIMIT and asked < RERUN_CASE_LIMIT else 0


def routine_approvals_pass() -> bool:
    """9kg.124: whether the owner's recorded approvals for BOTH clarification purposes (the draft and its check) match the
    terms this image computes now: `approval.require` for each, the check the pre-call makes. A pack the code refuses, a
    model setting that names no live model, or any refusal reads as not passing. For a live-named model it also needs what
    `agent.build_model` needs after the approval: the live activation (`live.activated`) and a complete live
    configuration (`live.configured() == ""`); otherwise the worker's call would still refuse and a requeue would only
    spend the run's one further row. A test model needs neither, as in `build_model`."""
    from . import live
    from .pack import PackRefused

    if approval.parse_model(settings.CATALYST_ASSESSMENT_MODEL) is not None and (
        not live.activated() or live.configured() != ""
    ):
        return False

    for purpose in ("clarification_draft", "clarification_check"):
        try:
            approval.require(approval.Use.current(purpose))
        except approval.NotApproved, PackRefused:
            return False
    return True


def routine_requeue_due(application, *, approvals=True) -> str:
    """9kg.124: the public id of the run whose routine advance this case is due to have queued once more, or "" when none
    is. Due only when ALL hold:

    - the case is a native one (`onboarding_guard.v2_native`: no first-generation record or imported case and no adoption of an
      existing member) in `awaiting_decision` with a verified contact, not paused, no decision recorded, and the
      routine advance acts (`CATALYST_ROUTINE_ADVANCE_ACTIVATION` at 2) with `requeue_routine_advance` not disabled
      (`CATALYST_AGENT_DISABLED_ACTIONS`); read from settings alone;
    - its latest run (of any status) is succeeded, and the one open item that counts is that run's
      `routine_advance_failed` (dedupe key `routine:<run>`);
    - the run's routine rows are all finished, none exists under the retry key (once per run: a missing record of it
      still reads as used) and the latest ended DONE with a `last_error` in `ROUTINE_APPROVAL_CAUSES`;
    - the run's own record agrees and holds nothing else: a `routine_hold_exhausted` event, every `routine_held` and
      exhausted event with an approval cause (a provider failure, a budget stop, a policy hold or a refusal in any
      attempt makes it a person's), no clarification sent or refused, no advance recorded, and no earlier
      `routine_advance_requeued` event for the run;
    - `approvals` (the default): both clarification approvals pass now (`routine_approvals_pass`). The dispatch guard's
      discovery recomputes this under the read-only source role, which cannot read approval records, and passes False:
      it attests the history of the obligation, not the owner's approval.

    Reads only what the source role may read (ledger row `last_error`, events, item keys, run id and status), as
    `technical_rerun` does. The caller holds the application lock when it acts."""
    from workflow import onboarding_guard

    from .models import AssessmentRun, QualificationDecision

    if (
        application.stage != Stage.AWAITING_DECISION
        or application.contact_verified_at is None
        or int(getattr(settings, "CATALYST_ROUTINE_ADVANCE_ACTIVATION", 0) or 0) < 2
        or ROUTINE_REQUEUE in getattr(settings, "CATALYST_AGENT_DISABLED_ACTIONS", ())
        or not onboarding_guard.v2_native(application)
    ):
        return ""
    if (
        AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists()
        or QualificationDecision.objects.filter(application=application).exists()
    ):
        return ""
    latest = (
        AssessmentRun.objects.filter(application=application)
        .order_by("-id")
        .values_list("public_id", "status")
        .first()
    )
    if latest is None or latest[1] != AssessmentRun.Status.SUCCEEDED:
        return ""
    run = str(latest[0])
    if list(_open_items(application).values_list("reason_code", "dedupe_key")) != [
        ("routine_advance_failed", f"routine:{run}")
    ]:
        return ""
    from . import routine

    rows = PendingAction.objects.filter(
        kind=routine.KIND,
        subject_type="application",
        subject_id=application.public_ref,
        input_ref=run,
    )
    if (
        rows.exclude(status__in=(Status.DONE, Status.FAILED, Status.CANCELLED)).exists()
        or PendingAction.objects.filter(
            idempotency_key=routine.requeue_key(run)
        ).exists()
    ):
        return ""
    last = rows.order_by("-id").values_list("status", "last_error").first()
    if last is None or last[0] != Status.DONE or last[1] not in ROUTINE_APPROVAL_CAUSES:
        return ""
    events = application.events.filter(data__run=run)
    if events.filter(
        kind__in=(
            ROUTINE_REQUEUE_EVENT,
            "routine_clarification_sent",
            "routine_clarification_refused",
            "routine_advanced",
            "routine_advance_refused",
            "routine_model_refused",
        )
    ).exists():
        return ""
    exhausted = list(
        events.filter(kind="routine_hold_exhausted").values_list(
            "data__reason", flat=True
        )
    )
    held = list(
        events.filter(kind="routine_held").values_list("data__reason", flat=True)
    )
    if not exhausted or any(
        reason not in ROUTINE_APPROVAL_CAUSES for reason in (*exhausted, *held)
    ):
        return ""
    if approvals and not routine_approvals_pass():
        return ""
    return run


def _conditions(
    application,
    *,
    mail_down,
    inspect_import_history,
    record_only=True,
    ignore_items=(),
    approvals=True,
):
    from .models import AssessmentRun

    stage = application.stage
    done = stage in DONE_STAGES
    if done:
        yield Verdict("done", WAITING)
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        yield Verdict("paused", WAITING)

    if stage == Stage.ON_HOLD:
        yield Verdict("on_hold", WAITING)
    rows = list(
        _open_items(application, ignore_items)
        .annotate(operational=technical_items())
        .values_list("reason_code", "operational")
        .distinct()
    )
    items = {code for code, _ in rows}
    technical = {code for code, operational in rows if operational}
    tier3 = sorted(
        {
            code
            for code, operational in rows
            if not operational and code.startswith(TIER3_PREFIX)
        }
    )
    from correspondence.staff_items import PROTECTIVE_REASONS

    protected = sorted(items & PROTECTIVE_REASONS)
    remaining = sorted(items - set(tier3) - set(protected) - technical)
    if tier3:
        yield Verdict(tier3[0], TIER3, detail={"items": tier3})
    if protected:
        yield Verdict(protected[0], STAFF, detail={"items": protected})

    if technical:
        if not done and _recovered_assessment(application):
            yield Verdict("assessment_recovery_recorded", NEXT, action="reconcile_case")
        yield Verdict(
            sorted(technical)[0], TECHNICAL, detail={"items": sorted(technical)}
        )
    jobs = PendingAction.objects.filter(
        subject_type="application", subject_id=application.public_ref
    )
    pending = sorted(set(_pending(application).values_list("kind", flat=True)))
    # Report the receipt disposition between attempts. The running coordinator must
    # re-evaluate under its own lease once the delayed action becomes eligible.
    holds, waits, denied = set(), set(), set()
    for kind, status, reason in (
        jobs.filter(
            Q(status=Status.HELD)
            | Q(kind=KIND, status=Status.QUEUED, last_error__startswith="onboarding_")
        )
        .values_list("kind", "status", "last_error")
        .distinct()
        .order_by("kind", "status", "last_error")
    ):
        if kind == KIND and reason.startswith("onboarding_"):
            yield Verdict(reason, TECHNICAL, detail={"kinds": [KIND]})
        elif status == Status.HELD and reason in ledger.SOURCE_WAIT_HELD:
            waits.add(
                kind
            )  # bbl.12: held at the history-wait limit; Bob owns the release
        elif (
            status == Status.HELD
            and reason == "outside_authority"
            and kind in _authority_kinds()
        ):
            denied.add(
                kind
            )  # bbl.12: held while the authority matrix refused; Bob releases it once it permits
        elif status == Status.HELD:
            holds.add(kind)
    held = sorted(holds)
    if stage == Stage.ASSESSING:
        runs = AssessmentRun.objects.filter(
            application=application,
            status__in=(AssessmentRun.Status.QUEUED, AssessmentRun.Status.RESERVED),
        )
        run_refs = {str(ref) for ref in runs.values_list("public_id", flat=True)}
        # A run is not an executor. A reserved provider call with no corresponding job needs reconciliation.
        if run_refs:
            inputs = set(
                jobs.filter(
                    kind="run_assessment",
                    status__in=(Status.QUEUED, Status.RUNNING, Status.HELD),
                ).values_list("input_ref", flat=True)
            )
            if run_refs - inputs:
                yield Verdict("assessment_action_missing", TECHNICAL)
    verification = None
    if not done and application.contact_verified_at is None:
        from applications.staff import active_challenge, verification_send

        challenge = active_challenge(application)
        if challenge:
            if challenge.expires_at <= _now():
                verification = Verdict("verification_expired", WAITING)
            else:
                send = verification_send(challenge)
                if send and send.status == Status.DONE:
                    from applications.confirmation import accepted_verification_sends

                    if (
                        accepted_verification_sends()
                        .filter(pk=send.pk, subject_id=application.public_ref)
                        .exists()
                    ):
                        verification = Verdict(
                            "waiting_on_applicant_verification", WAITING
                        )
                    else:
                        yield Verdict("verification_send_needs_recovery", TECHNICAL)
                elif send is None or send.status in (
                    Status.FAILED,
                    Status.CANCELLED,
                    Status.UNCERTAIN,
                ):
                    yield Verdict("verification_send_needs_recovery", TECHNICAL)
    if record_only and not done:
        # bbl.18.5: queued work for the case (a reminder, say) pins its agreement, never the applicant's reply, so it must
        # not stand in for an owner of that reply. A reply with no open item, no pending question link and no work of its
        # own is Bob's to hand to a person, before the queued rows below are read as ownership.
        orphans = unowned_human_replies(application)
        if orphans:
            yield Verdict(
                "reply_unowned",
                NEXT,
                action="reown_reply",
                detail={"replies": len(orphans)},
            )
    if pending:
        yield Verdict("work_queued", QUEUED, detail={"kinds": pending})
    if waits:
        yield Verdict(
            "ledger_wait_exceeded", TECHNICAL, detail={"kinds": sorted(waits)}
        )
    if denied:
        yield Verdict(
            "ledger_outside_authority", TECHNICAL, detail={"kinds": sorted(denied)}
        )
    if held:
        yield Verdict("held_for_activation", WAITING, detail={"kinds": held})
    if done:
        if remaining:
            yield Verdict(remaining[0], STAFF, detail={"items": remaining})
        return

    if stage == Stage.LAPSED:
        from correspondence.lifecycle import (
            collection_observed_through,
            with_lapse_evidence,
        )

        origin, accepted = (
            with_lapse_evidence(Application.objects.filter(pk=application.pk))
            .values_list("lapse_from", "lapse_note_accepted_at")
            .get()
        )
        if origin not in (Stage.AWAITING_ANSWERS, Stage.AGREEMENTS):
            yield Verdict("lapse_origin_unknown", TECHNICAL)
        elif accepted is None:
            yield Verdict("lapse_note_unconfirmed", TECHNICAL)
        elif origin == Stage.AWAITING_ANSWERS and collection_observed_through() is None:
            yield Verdict("collector_down", WAITING)
        else:
            yield Verdict("lapsed_waiting_on_applicant", WAITING)
    if verification and not items:
        yield verification
    if stage == Stage.AWAITING_ANSWERS:
        answers = set(
            Question.objects.filter(
                application=application, approval_state=Question.Approval.APPROVED
            ).values_list("status", flat=True)
        )
        applicant_owes = bool(
            answers & {Question.Status.OPEN, Question.Status.PARTIALLY_ANSWERED}
        )
        if applicant_owes and (collector_down() if mail_down is None else mail_down):
            yield Verdict("collector_down", WAITING)
        if Question.Status.REPLY_PENDING in answers:
            yield Verdict("reply_awaiting_review", WAITING)
        if applicant_owes:
            yield Verdict("waiting_on_applicant", WAITING)
    if stage in (Stage.ADMITTED, Stage.AGREEMENTS, Stage.LAPSED):
        from config.system_health import signature_waits

        for code in signature_waits(application):
            yield Verdict(code, WAITING)

    if stage == Stage.CONTACT_VERIFIED and items == {"claims_missing"}:
        yield Verdict("claims_missing", NEXT, action="proceed_without_claims")
        return
    if stage == Stage.ASSESSING and items == {"assessment_failed"} and not run_refs:
        rerun = technical_rerun(application)
        if rerun:
            yield Verdict(
                f"{RERUN_PREFIX}{rerun}",
                NEXT,
                action="requeue_missing_assessment",
                detail={"items": ["assessment_failed"], "rerun": rerun},
            )
    if (
        stage == Stage.AWAITING_DECISION
        and items == {"routine_advance_failed"}
        and routine_requeue_due(application, approvals=approvals)
    ):
        yield Verdict(
            ROUTINE_REQUEUE_CODE,
            NEXT,
            action=ROUTINE_REQUEUE,
            detail={"items": ["routine_advance_failed"]},
        )
    if remaining:
        yield Verdict(remaining[0], STAFF, detail={"items": remaining})
    if items and verification:
        yield verification
    if stage == Stage.ASSESSING and not run_refs:
        yield Verdict("assessment_missing", NEXT, action="requeue_missing_assessment")
    if stage == Stage.AWAITING_DECISION:
        if (
            hasattr(application, "first_generation")
            and application.contact_verified_at is not None
        ):
            if not inspect_import_history:
                yield Verdict(
                    "imported_review_or_decision", STAFF if items else WAITING
                )
                return
            stale = _legacy_stale(application)
            if stale:
                yield Verdict(stale, NEXT, action="reprepare_legacy_review")
                return
            if not AssessmentRun.objects.filter(
                application=application, status=AssessmentRun.Status.SUCCEEDED
            ).exists():
                yield Verdict(
                    "legacy_assessment_missing",
                    NEXT,
                    action="continue_imported_assessment",
                )
                return
        if application.contact_verified_at is not None:
            yield Verdict(HUMAN_DECISION, WAITING)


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
    from .runs import enqueue_assessment, settle_items

    rerun = technical_rerun(
        application
    )  # a28.6: read before the enqueue, which changes what it reads
    why = []
    run = enqueue_assessment(application, "coordinator", why=why)
    if run is None:
        return why[0] if why else "nothing_to_queue"
    if rerun:
        # The staff rerun's own steps (`services.rerun_assessment`), as the coordinator's agent: the failed item is
        # overtaken by the new run, and the rerun is on the case's record.
        settle_items(
            application, "rerun_requested", ACTOR, ApplicationEvent.ActorType.AGENT
        )
        ApplicationEvent.objects.create(
            application=application,
            kind="assessment_rerun_requested",
            actor_type=ApplicationEvent.ActorType.AGENT,
            actor_ref=ACTOR,
            data={"run": str(run.public_id), "rerun": rerun},
        )
    return "queued"


def _requeue_routine_advance(application) -> str:
    """9kg.124: queue the run's one further `routine_advance` row and settle the exhausted item as the agent. Re-reads the
    condition under the application lock (`routine_requeue_due`, approvals included). The coordinator itself makes no
    decision: the row's handler re-reads the case, its caps and its pause and applies the routine policy under the
    authority it already has before anything is drafted, sent or admitted."""
    from . import decisions, routine
    from .models import AssessmentRun

    run = routine_requeue_due(application)
    if not run:
        return "no_longer_due"
    # The handler's own test (`RoutineAdvance.precall`): a row for a run that is no longer the case's current one is
    # dropped as superseded, so the item is not settled, and the run's one further row not spent, for such a row. Read
    # here only: the source role cannot compute a decision state, so the discovery does not.
    state = decisions.decision_state(application)
    if (
        state["run"] is None
        or str(state["run"].public_id) != run
        or state["pack"] is None
    ):
        return "run_not_current"
    action, created = routine.requeue(
        AssessmentRun.objects.select_related("application").get(
            application=application, public_id=run
        )
    )
    if not created:
        return "already_requeued"
    for item in _open_items(application).filter(
        reason_code="routine_advance_failed", dedupe_key=f"routine:{run}"
    ):
        resolve_item(
            item,
            code="routine_requeued",
            actor_ref=ACTOR,
            actor_type=ApplicationEvent.ActorType.AGENT,
        )
    ApplicationEvent.objects.create(
        application=application,
        kind=ROUTINE_REQUEUE_EVENT,
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
        data={"run": run, "pending_action_id": action.pk},
    )
    return "queued"


def _proceed_without_claims(application) -> str:
    """9kg.105: resolve the `claims_missing` item and run evidence collection again, which now goes on with no evidence
    items (assessments.collection). The finished start action is queued once more under the application lock."""
    from applications.confirmation import START_EVIDENCE_COLLECTION

    with transaction.atomic():
        Application.objects.select_for_update(of=("self",)).get(pk=application.pk)
        from applications.confirmation import start_evidence_collection_key

        original = PendingAction.objects.filter(
            kind=START_EVIDENCE_COLLECTION,
            subject_type="application",
            subject_id=application.public_ref,
            status=Status.DONE,
            idempotency_key=start_evidence_collection_key(application.public_ref),
        ).first()
        if original is None:
            return "no_finished_start_action"
        recovery, created = PendingAction.objects.get_or_create(
            idempotency_key=f"claims_missing_recovery:{original.pk}",
            defaults={
                "kind": original.kind,
                "subject_type": original.subject_type,
                "subject_id": original.subject_id,
                "input_ref": original.input_ref,
                "max_attempts": original.max_attempts,
            },
        )
        if not created and recovery.status not in (Status.QUEUED, Status.RUNNING):
            return "recovery_already_attempted"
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


def _reown_reply(application) -> str:
    """bbl.18.5 (record only): open one `reply_needs_review` item for each reply of this case that awaits processing and
    nothing owns, and record `reply_review_reopened` for it. A reply already reopened once is not opened again: the case
    stays unowned, so the coordinator escalates it through its one existing path instead of looping. Sends nothing, calls
    no model."""
    opened = already = 0
    for message in unowned_human_replies(application):
        ref = str(message.public_id)
        if application.events.filter(kind=REOWN_EVENT, data__message=ref).exists():
            already += 1
            continue
        open_item("reply_needs_review", f"inbound:{ref}", application=application)
        staff_event(
            application,
            REOWN_EVENT,
            {"message": ref},
            actor_type=ApplicationEvent.ActorType.AGENT,
            actor_ref=ACTOR,
        )
        opened += 1
    if opened:
        return "reopened"
    return "already_reopened" if already else "nothing_to_reopen"


# bbl.22: the reply check for an active case. An active case is in `DONE_STAGES` (the sweep's `open_cases` leaves it out and
# `classify` reads it as `done`), so a reply of the member that awaited processing with no owner was never re-owned there
# (a staff-confirmed "passed to the owner" message closed every item and left the reply behind). This step reads that one
# condition for the cases that are active and not terminal, and nothing else: no other classification, no
# `agent_coordinated` event and no queued `coordinate_case`; it runs the same record-only `reown_reply` and records the same
# `reply_review_reopened` event. A reply reopened once is never reopened again (a second finding stays with the item's
# resolver, not a loop), so a second pass finds nothing to do and a sweep is idempotent.
MAX_ACTIVE_REOWN = 50  # cases per sweep that still have a reply to reopen; the rest wait for the next sweep


def _reown_active_case(pk: int) -> str:
    """One active case under its application lock (`skip_locked`: a case another writer holds waits for the next sweep),
    re-read under the lock: still active, not paused, then `_reown_reply`."""
    application = (
        Application.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(pk=pk)
        .first()
    )
    if application is None:
        return "lock_skipped"
    if application.stage in TERMINAL_STAGES or application.stage not in DONE_STAGES:
        return "not_active"
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        return "paused"  # a pause is a person's act; the sweep reopens nothing under it, as for an open case
    return _reown_reply(application)


def reown_active_replies() -> Counter:
    """Bob's step in the reconcile sweep for active cases (bbl.22): open one `reply_needs_review` item for each reply that
    awaits processing and nothing owns (`reply_unowned`), once per reply. Records only; sends nothing and calls no model.
    Gated like the open-case action (`reconcile_case` and `reown_reply`). Each case runs in its own savepoint. Counts by
    outcome code; never an identifier."""
    counts: Counter = Counter()
    if not (
        principals.delegated("reconcile_case") and principals.delegated("reown_reply")
    ):
        counts["denied"] += 1
        return counts
    from correspondence.models import InboundMessage

    candidates = []
    for pk in (
        Application.objects.filter(
            stage__in=[s for s in DONE_STAGES if s not in TERMINAL_STAGES],
            pk__in=InboundMessage.objects.filter(
                status=InboundMessage.Status.AWAITING_PROCESSING,
                classification="human",
                application__isnull=False,
            ).values("application_id"),
        )
        .order_by("pk")
        .values_list("pk", flat=True)
    ):
        application = Application.objects.get(pk=pk)
        if AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists():
            continue  # a paused case takes no slot of the cap; it is checked again under its lock, too
        fresh = [
            m
            for m in unowned_human_replies(application)
            if not application.events.filter(
                kind=REOWN_EVENT, data__message=str(m.public_id)
            ).exists()
        ]
        if fresh:
            candidates.append(pk)
        if len(candidates) >= MAX_ACTIVE_REOWN:
            break
    for pk in candidates:
        try:
            with (
                transaction.atomic()
            ):  # a savepoint: one bad case never aborts the sweep
                counts[_reown_active_case(pk)] += 1
        except Exception as exc:
            logger.error("active-case reply reown failed: %s", type(exc).__name__)
            counts[f"check_failed:{type(exc).__name__}"] += 1
    return counts


# Actions that only write the case's own records: no applicant mail, no provider call, so no onboarding-guard question
# (an action that dispatches an effect is in CAPABILITIES and is registered in workflow.onboarding_sources).
RECORD_ONLY = {"reown_reply": _reown_reply}

# action -> callable(application) -> outcome code. Each action's authority comes from config.authority.
CAPABILITIES = {
    "requeue_missing_assessment": _requeue_assessment,
    "proceed_without_claims": _proceed_without_claims,  # 9kg.105
    ROUTINE_REQUEUE: _requeue_routine_advance,  # 9kg.124
    "continue_imported_assessment": _continue_imported,  # slice D (#222)
    "reprepare_legacy_review": lambda application: (
        "capability_not_deployed"
    ),  # needs a reviewed note (slice D)
}
# The authority entry each coordinator action is checked against.
AUTHORITY_FOR = {
    "requeue_missing_assessment": "requeue_missing_assessment",
    "proceed_without_claims": "proceed_without_claims",
    ROUTINE_REQUEUE: ROUTINE_REQUEUE,
    "continue_imported_assessment": "routine_admit",
    "reprepare_legacy_review": "reprepare_legacy_review",
    "reown_reply": "reown_reply",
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
            "item": str(item.public_id),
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


# --- the coordinator's own hand-off, closed when the case is owned again (bbl.9) ---------------------------------------

# The reasons the coordinator has opened its own hand-off under (the first is the current one; `agent_outside_authority`
# is what the first release wrote for an unowned case, and such an item can still be open), always keyed
# `coordinator:<case>`. Only an item the coordinator itself recorded as `unowned_submitted` is ever resolved here: a
# person's item, another reason, another key and another classification are all left alone.
OWN_REASONS = ("agent_operational_blocker", "agent_outside_authority")
LEGACY_REASON = (
    "agent_outside_authority"  # the one reason whose event carries no `item` key
)
RESOLVABLE_CLASSIFICATIONS = frozenset({"unowned_submitted"})
OWNED_AGAIN = "case_owned_again"


def _escalated_classification(item) -> str:
    """The classification the coordinator recorded when it opened this item, or an empty string when it recorded none.
    An item opened since the A05 release is named by its event (`data.item`). The first release wrote no `item` key, and
    only for `agent_outside_authority`: such an event is attributed to the item only when it falls inside the item's own
    open interval (at or after `opened_at`, and before its resolution when it has one), so an earlier, resolved item's
    event is never read as a later item's."""
    resolution = getattr(item, "resolution", None)
    older = None
    for data, occurred_at in (
        ApplicationEvent.objects.filter(
            application_id=item.application_id,
            kind="needs_staff_attention",
            actor_ref=ACTOR,
            data__reason=item.reason_code,
        )
        .order_by("-pk")
        .values_list("data", "occurred_at")
    ):
        if data.get("item") == str(item.public_id):
            return str((data.get("facts") or {}).get("classification", ""))
        if (
            "item" not in data
            and older is None
            and item.reason_code == LEGACY_REASON
            and occurred_at >= item.opened_at
            and (resolution is None or occurred_at <= resolution.resolved_at)
        ):
            older = str((data.get("facts") or {}).get("classification", ""))
    return older or ""


def _lock_own_item(pk: int):
    """The item with its application locked first, both `skip_locked`: None when another writer holds either, and the
    next sweep takes it."""
    application_id = StaffItem.objects.values_list("application_id", flat=True).get(
        pk=pk
    )
    if (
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


def _resolve_own(pk: int) -> str:
    """Lock, re-evaluate under the locks and resolve when the case is owned without the item. Returns the outcome code."""
    item = _lock_own_item(pk)
    if item is None:
        return "lock_skipped"
    application = item.application
    if (
        item.status != StaffItem.Status.OPEN
        or item.reason_code not in OWN_REASONS
        or item.dedupe_key != f"coordinator:{application.public_ref}"
    ):
        return "not_own_item"
    recorded = _escalated_classification(item)
    if recorded not in RESOLVABLE_CLASSIFICATIONS:
        return "other_classification"
    if application.stage in DONE_STAGES:
        return "case_done"  # a finished case is item_resolver's (`_coordinator_blocker`), not an owner returning
    underlying = classify(application, ignore_items=[item.pk])
    if not underlying.owned:
        return "still_unowned"
    if underlying.code == "paused":
        return "paused"  # a pause is a person's act; the hand-off is not moot because of it
    resolved = resolve_item(
        item,
        code=OWNED_AGAIN,
        actor_ref=ACTOR,
        actor_type=ApplicationEvent.ActorType.AGENT,
        note="The case has an owner again; the decision this item asked for is no longer needed.",
        effects={
            "reason": item.reason_code,
            "was": recorded,
            "now": underlying.code,
            "kind": underlying.kind,
        },
    )
    return f"resolved:{underlying.code}" if resolved else "already_resolved"


def resolve_own_items() -> Counter:
    """Bob's step in the reconcile sweep: resolve the coordinator's own `unowned_submitted` hand-off once the case would
    be owned without it (for example an applicant wait on a verification link Bob has re-sent). Records only: it sends
    nothing and queues nothing. Gated by `reconcile_case` (the same delegation as the coordinator itself); each item is
    re-read under the application and item locks (`skip_locked`, so a held case waits for the next sweep), in its own
    savepoint, and a second pass finds nothing open. Counts by outcome code; never an identifier."""
    counts: Counter = Counter()
    if not principals.delegated("reconcile_case"):
        counts["denied"] += 1
        return counts
    for pk in list(
        StaffItem.objects.filter(
            status=StaffItem.Status.OPEN,
            reason_code__in=OWN_REASONS,
            dedupe_key__startswith="coordinator:",
            application__isnull=False,
        )
        .order_by("pk")
        .values_list("pk", flat=True)
    ):
        try:
            with (
                transaction.atomic()
            ):  # a savepoint: one bad item never aborts the sweep
                counts[_resolve_own(pk)] += 1
        except Exception as exc:
            logger.error(
                "coordinator own-item resolution failed: %s", type(exc).__name__
            )
            counts[f"check_failed:{type(exc).__name__}"] += 1
    return counts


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
        if (
            verdict.code != "assessment_recovery_recorded"
            and verdict.action not in RECORD_ONLY
        ):
            from workflow import onboarding_guard

            reason = onboarding_guard.before_dispatch(
                application, verdict.action, input_ref=claim.input_ref, claim=claim
            )
            if reason:
                return Verdict(reason, TECHNICAL)
        if verdict.code == "assessment_recovery_recorded":
            item = _recovered_assessment(application)
            if item:
                resolve_item(
                    item,
                    code="assessment_action_restored",
                    actor_ref=ACTOR,
                    actor_type=ApplicationEvent.ActorType.AGENT,
                )
            outcome = "reconciled"
        elif verdict.action == "continue_imported_assessment":
            outcome = _continue_imported(application, claim)
        elif verdict.action in RECORD_ONLY:
            outcome = RECORD_ONLY[verdict.action](application)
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


@transaction.atomic
def queue(application) -> bool:
    """Preserve existing queued, running and onboarding-held coordinator work."""
    Application.objects.select_for_update().only("pk").get(pk=application.pk)
    if PendingAction.objects.filter(
        Q(status__in=(Status.QUEUED, Status.RUNNING))
        | Q(status=Status.HELD, last_error__startswith="onboarding_"),
        kind=KIND,
        subject_id=application.public_ref,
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
            error = verdict.code if verdict.kind == TECHNICAL else ""
            ledger.finish(
                claim,
                self,
                status=Status.HELD if error.startswith("onboarding_") else Status.DONE,
                error=error,
            )


# --- Bob's release of held rows (bbl.12) -----------------------------------------------------------------------------------


def _escalate_held_wait(application, rows, why: str):
    """The owner's item for a case whose held row Bob could not release: opened once, with the facts a person needs."""
    from workflow import onboarding_guard
    from workflow import release_held as held

    key = f"{held.ESCALATED_KEY}{application.public_ref}"
    existing = StaffItem.objects.filter(
        reason_code=held.ITEM_REASON, dedupe_key=key, status=StaffItem.Status.OPEN
    ).exists()
    item = open_item(
        held.ITEM_REASON, key, application=application, pending_action_id=rows[0].pk
    )
    if existing:
        return item
    conditions = []
    if onboarding_guard.v2_records_in_force() and onboarding_guard.records_answer(
        application
    ):
        # Under the owner's V2-records mode a native case has no receipt to wait for: what holds it is a condition on
        # the case itself, and Bob releases the row when that condition clears. An item of ours that holds a step is no
        # owned condition, so it is named here too (bbl.25.1).
        conditions = onboarding_guard.owned_conditions(application) + sorted(
            set(
                application.staff_items.filter(
                    status=StaffItem.Status.OPEN, reason_code__in=HOLDS_A_STEP
                ).values_list("reason_code", flat=True)
            )
        )
        recommendation = (
            "This case is held by "
            + (
                ", ".join(conditions)
                if conditions
                else "an unresolved case-level scope"
            )
            + " (the temporary V2-records mode needs no receipt for a V2-native case). Resolve that; Bob releases "
            "the held row when it clears."
        )
    elif why == "history_source_unavailable":
        recommendation = (
            "No receipt source exists for this case's history check: publish the history receipt through the "
            "first-generation exporters, or decide the case. Bob releases the held row once a receipt exists."
        )
    else:
        recommendation = (
            "Check the independent history evidence for this case; release the held row with the "
            "owner command release_wait_exceeded once a receipt exists, or close the request."
        )
    ApplicationEvent.objects.create(
        application=application,
        kind="needs_staff_attention",
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
        data={
            "reason": held.ITEM_REASON,
            "item": str(item.public_id),
            "facts": {
                "stage": application.stage,
                "classification": "ledger_source_unavailable"
                if why == "history_source_unavailable"
                else "ledger_wait_exceeded",
                "kinds": sorted({row.kind for row in rows}),
                "refusal": why,
                **({"conditions": conditions} if conditions else {}),
            },
            "policy": f"039 matrix v{authority.VERSION}, release_held_wait",
            "attempts": [],
            "recommendation": recommendation,
            "decision_required": "A held row could not be released by the coordinator. Review the recorded condition.",
        },
    )
    return item


def _case_held(application, counts) -> int:
    """One case, inside a savepoint: release what the preconditions allow, then keep the case's item true to the rows.
    A row (or the case) another writer holds is skipped, not refused (a28.16): when any was, the case's item is left as it
    is until a later sweep finds it free, so a skip opens and escalates nothing. Returns how many rows it examined."""
    from workflow import release_held as held

    ref = application.public_ref
    bob = {"actor_ref": held.BOB_ACTOR, "actor_type": ApplicationEvent.ActorType.AGENT}
    refused = {}
    examined = 0
    skipped = False
    for hold, rows in (
        (
            held.WAIT_EXCEEDED,
            held.held_rows(held.WAIT_EXCEEDED).filter(subject_id=ref),
        ),
        (
            held.OUTSIDE_AUTHORITY,
            held.held_rows(held.OUTSIDE_AUTHORITY).filter(
                subject_id=ref, kind__in=list(held.authority_kinds())
            ),
        ),
    ):
        for row in list(rows.order_by("pk")):
            outcome = held.release(
                row.pk,
                hold=hold,
                by=held.BOB,
                apply=True,
                approval_ref=held.STANDING_APPROVAL,
            )
            examined += 1
            counts[f"{hold}:{outcome.code}"] += 1
            skipped = skipped or outcome.code in held.LOCK_OUTCOMES
            if hold == held.WAIT_EXCEEDED and not outcome.released:
                refused[row.pk] = outcome
    if skipped:
        # Transient: no item and no escalation; the next sweep takes the case.
        return examined
    if application.stage in TERMINAL_STAGES:
        held.close_items(application, code="case_terminal", **bob)
        return examined
    remaining = list(
        held.held_rows(held.WAIT_EXCEEDED).filter(subject_id=ref).order_by("pk")
    )
    if not remaining:
        held.settle_items(application, code="no_held_row", **bob)
        return examined
    open_item(
        held.ITEM_REASON,
        f"{held.ITEM_KEY}{ref}",
        application=application,
        pending_action_id=remaining[0].pk,
    )
    why = next(
        (
            f"{o.code}:{o.reason}" if o.reason else o.code
            for pk, o in sorted(refused.items())
            if o.code not in held.TRANSIENT
        ),
        "",
    )
    if (
        not why
        and held.held_rows(held.WAIT_EXCEEDED)
        .filter(
            pk__in=[row.pk for row in remaining],
            last_error=ledger.SOURCE_WAIT_EXCEEDED,
            updated_at__lte=Now()
            - timedelta(seconds=settings.CATALYST_HELD_WAIT_ESCALATE_SECONDS),
        )
        .exists()
    ):
        why = "held_past_limit"
    if not why and any(
        row.last_error == ledger.SOURCE_UNAVAILABLE for row in remaining
    ):
        # Owner decision 2026-12-18: nothing can publish the receipt this row needs, so the case is the owner's at
        # once; Bob still releases the row if a receipt later exists.
        why = "history_source_unavailable"
    if why:
        _escalate_held_wait(application, remaining, why)
    return examined


# Where the next sweep's step starts (the first case after the last one examined when the cap cut a pass short). Process
# local and only an ordering hint: losing it costs one pass that starts from the first case, and a pass that ends within
# the cap wraps round to every case, so it can neither skip a case for good nor make a release wrong.
_resume_after = 0


def release_held_rows() -> Counter:
    """Bob's deterministic step in the sweep: for each case with a row held at the history-wait limit (or held while the
    matrix refused), run the one release function as `agent:bob`, then open, escalate or close the case's item. No model
    decision, no new queue: a released row is claimed by the worker, which re-guards at dispatch. Returns counts by
    outcome code. A failure in one case is logged and the others go on.

    It runs in the sweep's fenced finish, so it never waits (a28.16): the release locks the case and the row with
    `skip_locked` and a held one is `lock_skipped` for the next sweep; the step runs under a transaction-local
    `lock_timeout` as the backstop for any lock after those (`lock_unavailable`); and it examines at most
    `release_held.MAX_EXAMINED` rows (`examine_deferred` counts the cases left), the next sweep resuming after the last
    case examined. The owner command `release_wait_exceeded` is not bound by any of this."""
    global _resume_after
    from workflow import release_held as held

    counts: Counter = Counter()
    refs = set(held.held_rows(held.WAIT_EXCEEDED).values_list("subject_id", flat=True))
    refs |= set(
        held.held_rows(held.OUTSIDE_AUTHORITY)
        .filter(kind__in=list(held.authority_kinds()))
        .values_list("subject_id", flat=True)
    )
    for key in StaffItem.objects.filter(
        reason_code=held.ITEM_REASON,
        status=StaffItem.Status.OPEN,
        application__isnull=False,
    ).values_list("application__public_ref", flat=True):
        refs.add(key)  # an item whose rows are gone is closed here
    cases = list(Application.objects.filter(public_ref__in=refs).order_by("pk"))
    after = [c for c in cases if c.pk > _resume_after]
    cases = after + [c for c in cases if c.pk <= _resume_after]
    examined = 0
    _resume_after = 0
    with held.step_lock_timeout():
        for position, application in enumerate(cases):
            if examined >= held.MAX_EXAMINED:
                counts["examine_deferred"] += len(cases) - position
                break
            _resume_after = application.pk
            try:
                with (
                    transaction.atomic()
                ):  # a savepoint: one bad case never aborts the sweep
                    examined += _case_held(application, counts)
            except Exception as exc:
                if getattr(exc.__cause__, "sqlstate", "") == "55P03":
                    # a lock the item bookkeeping needed: transient, the next sweep takes the case
                    counts[f"case:{held.LOCK_UNAVAILABLE}"] += 1
                    continue
                logger.error(
                    "held release: case %s failed: %s",
                    application.reference,
                    type(exc).__name__,
                )
                counts["check_failed"] += 1
        else:
            _resume_after = 0  # a whole pass: start from the first case again
    return counts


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
    if n is None:
        # Allocate before checking active work. Concurrent starters either see a live
        # action or contend for the same unique key; a successor may overlap its parent.
        n = PendingAction.objects.filter(kind=SWEEP).count() + 1
        if active.exists():
            return False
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
    # The sweep itself is not an automated send: it classifies and queues (each coordinate_case honours the case's pause
    # itself), releases held rows (bbl.12) and resolves moot staff items (a28.3), neither of which sends anything.
    automated = False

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

        def settle() -> None:
            # bbl.12: Bob's release of held rows is state this handler writes, so it runs in the fenced finish: a sweep
            # whose lease was lost leaves no release, event or item behind. One failure never fails the sweep.
            try:
                with transaction.atomic():  # a savepoint inside the finish transaction
                    freed = release_held_rows()
                logger.info(
                    "reconcile sweep: held rows %s", dict(sorted(freed.items()))
                )
            except Exception as exc:
                logger.error(
                    "reconcile sweep: held release failed: %s", type(exc).__name__
                )
            # a28.3 S1: Bob resolves the staff items that are moot (allow-listed kinds only), in the same fenced finish.
            try:
                with transaction.atomic():
                    moot = item_resolver.sweep()
                logger.info("reconcile sweep: items %s", dict(sorted(moot.items())))
            except Exception as exc:
                logger.error(
                    "reconcile sweep: item resolver failed: %s", type(exc).__name__
                )
            # bbl.9: Bob closes his own `unowned_submitted` hand-off once the case is owned again, in the same fenced finish.
            try:
                with transaction.atomic():
                    own = resolve_own_items()
                logger.info("reconcile sweep: own items %s", dict(sorted(own.items())))
            except Exception as exc:
                logger.error(
                    "reconcile sweep: own-item resolution failed: %s",
                    type(exc).__name__,
                )
            # bbl.22: Bob hands an active case's orphaned reply to a person once, in the same fenced finish (record only).
            try:
                with transaction.atomic():
                    active = reown_active_replies()
                logger.info(
                    "reconcile sweep: active replies %s", dict(sorted(active.items()))
                )
            except Exception as exc:
                logger.error(
                    "reconcile sweep: active reply reown failed: %s",
                    type(exc).__name__,
                )
            # a28.9: Bob runs the allow-listed owner backfills the acting CTO has named, under the standing reference (none
            # until then), in the same fenced finish, each item in its own savepoint and none waiting on a held case.
            try:
                with transaction.atomic():
                    ran = standing_backfill.sweep()
                logger.info(
                    "reconcile sweep: standing backfill %s", dict(sorted(ran.items()))
                )
            except Exception as exc:
                logger.error(
                    "reconcile sweep: standing backfill failed: %s", type(exc).__name__
                )
            schedule_sweep(n + 1, settings.CATALYST_RECONCILE_SECONDS)

        ledger.finish(claim, self, status=Status.DONE, write=settle)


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

    from correspondence.address_change import missing_proof_requests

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
        "address_change_missing_proof": sorted(
            change.application.reference for change in missing_proof_requests()
        ),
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
    lines.extend(_mail_without_a_case_lines())
    lines.extend(_resolver_lines())
    lines.extend(_standing_backfill_lines())
    lines.extend(_health_lines())
    return "\n".join(lines)


def _mail_without_a_case_lines() -> list[str]:
    """bbl.25.20: the mail from somebody else that belongs to no application and that nobody has looked at yet, every day,
    also when there is none: a letter never drops out of the report because no application was found for it. A count and a
    date only. A failure is printed as a defect: the digest always goes out."""
    try:
        with transaction.atomic():  # a savepoint: a failed check cannot poison the digest's read-only transaction
            letters, notices, machine = mail_without_a_case()
            oldest = letters.values_list("received_at", flat=True).first()
            count, own, automatic = letters.count(), notices.count(), machine.count()
        since = f", oldest since {oldest:%Y-%m-%d}" if oldest else ""
        return [
            f"Mail without an application, not looked at yet: {count}{since}"
            f" (besides {own} from our own address and {automatic} marked as automatic)"
        ]
    except Exception as exc:
        return [
            f"Mail without an application, check failed (defect): {type(exc).__name__}"
        ]


def _resolver_lines() -> list[str]:
    """a28.3 S1: what Bob resolved in the last day, by reason code, then the allow-listed staff items still open, with
    why each stays open (`<reason>:<why_open>`), or that the next sweep would resolve it (`resolvable`; while the resolver is
    disabled, nothing is resolved). Codes and counts only. A failure is printed as a defect: the digest always goes
    out."""
    try:
        with transaction.atomic():  # a savepoint: a failed check cannot poison the digest's read-only transaction
            done = item_resolver.resolved_recently()
            counts = item_resolver.census()
        lines = [f"Bob resolved (24 h): {sum(done.values())}"]
        lines.extend(f"  {name}  {n}" for name, n in sorted(done.items()))
        lines.append(
            f"Bob's moot-item resolver ({item_resolver.state()}), items still open: {sum(counts.values())}"
        )
        lines.extend(f"  {name}  {n}" for name, n in sorted(counts.items()))
        return lines
    except Exception as exc:
        return [f"Item resolver check failed (defect): {type(exc).__name__}"]


def _standing_backfill_lines() -> list[str]:
    """a28.9: which of Bob's standing backfills are enabled (the commands named, or none), what Bob ran in the last day per command, and how many candidates
    each command has now (a candidate is not yet a verdict: `catalyst_standing_backfill_census` gives those). Command names
    and counts only. A failure is printed as a defect: the digest always goes out."""
    try:
        with transaction.atomic():  # a savepoint: a failed check cannot poison the digest's read-only transaction
            ran = standing_backfill.ran_recently()
            waiting = standing_backfill.waiting()
        lines = [
            f"Bob's standing backfills ({standing_backfill.state()}), run (24 h): {sum(ran.values())}"
        ]
        lines.extend(
            f"  {name}  ran {ran.get(name, 0)}, candidates now {waiting.get(name, 0)}"
            for name in standing_backfill.COMMANDS
        )
        return lines
    except Exception as exc:
        return [f"Standing backfill check failed (defect): {type(exc).__name__}"]


def _health_lines() -> list[str]:
    """bbl.2: every still-active health anomaly, once a day, with an age where health reports one.

    The 15-minute health check reports only when its findings change, so an anomaly that stays active is
    announced once and then goes quiet. Repeating it here gives it a daily owner prompt until it clears. Names and
    ages only; health carries no identifiers. A failure anywhere here is printed as a defect: the digest always
    goes out."""
    from django.db import transaction

    from config import system_health

    try:
        with transaction.atomic():  # a savepoint: a failed check cannot poison the digest's read-only transaction
            report = system_health.report()
        names = sorted(
            {
                (part, name)
                for part, values in report.items()
                if isinstance(values, dict)
                for name in values.get("anomalies", ())
            }
        )
        lines = [f"Health still active: {len(names)}"]
        for part, name in names:
            values = report[part]
            detail = values.get(name) if isinstance(values.get(name), dict) else {}
            seconds = (
                detail.get("oldest_seconds")
                or values.get("ship_lag_seconds")
                or values.get("age_seconds")
            )
            age = f"  oldest {int(seconds) // 3600} h" if seconds else ""
            lines.append(
                f"  {part}.{name}{age}  (needs an owning bead until it clears)"
            )
        return lines
    except Exception as exc:
        return [f"Health check failed (defect): {type(exc).__name__}"]
