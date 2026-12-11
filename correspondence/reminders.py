"""Reminder and escalation handlers (016 E2; J-08; P2 task 2B.4). Synthetic only.

Both are automated (a pause holds them) and redeliverable: their whole effect is one fenced database
transaction, so a lost lease rolls it back. Each claim locks the application, then the question, decides,
and records the result with `ledger.finish` in the same transaction:

- the question is `satisfied` or `withdrawn`, or the application is closed: `cancelled`;
- a reply is pending: `held` (E3 queues it again when the question reopens);
- a person owes the applicant an answer (bbl.18.5: a reply of theirs awaiting processing, or a reserved staff item is open):
  deferred like a pause (`owed_hold`), the attempt refunded, one event per hold episode;
- quiet hours or the minimum gap: deferred to an explicit time, the attempt refunded;
- the completed-collection watermark (4.1) is older than the reminder's due time and the collector's freshness window
  (`collection_stale`, bbl.17), so a reply may be sitting uncollected: deferred, counting toward a bound; at the bound a `collector_stale` staff item opens and the
  reminder keeps waiting;
- otherwise `remind` freezes the reminder's `ApprovedMessage` from the approved `question_reminder` template
  and queues its send (A2, A3), and `escalate_unanswered` opens a "no response" staff item.

The reminder goes in the thread of the question's first message (bgl.7; 034 row 20): its subject is `Re: ` plus that
message's frozen subject, and the send handler adds `In-Reply-To` and `References` from the frozen records
(correspondence.messages.thread_headers). The template's own subject is used only when the question has no initial
message to reply to. The cadence settings and their first-generation defaults are in config/settings.py.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Max, Min

from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from workflow import journal, ledger
from workflow.models import AutomationPause, PendingAction

from .lifecycle import collector_freshness
from .questions import sent_text
from .messages import reply_subject
from .models import (
    ApprovedMessage,
    ApprovedMessageQuestion,
    MailboxCursor,
    OutboundMessage,
    Question,
)
from .outbound import _freeze, current_template_version, enqueue_send, verified_address
from .rendering import TemplateRefused, render
from .scheduling import ESCALATE, REMIND
from .staff_items import event, open_item, person_owed

Status = PendingAction.Status
REMINDER_TEMPLATE = "question_reminder"


def db_now() -> datetime:
    with connection.cursor() as cursor:
        cursor.execute("SELECT now()")
        return cursor.fetchone()[0]


def quiet_until(now: datetime) -> datetime | None:
    """The end of the current quiet period (UTC hours; start == end means none), or None outside it."""
    start, end = (
        settings.CATALYST_REMINDER_QUIET_START_HOUR,
        settings.CATALYST_REMINDER_QUIET_END_HOUR,
    )
    if start == end:
        return None
    hour = now.hour
    inside = start <= hour < end if start < end else (hour >= start or hour < end)
    if not inside:
        return None
    until = now.replace(hour=end, minute=0, second=0, microsecond=0)
    return until if until > now else until + timedelta(days=1)


def collection_stale(due_at, now: datetime | None = None) -> bool:
    """4.1: whether a reply may be sitting uncollected. A cursor that never completed a pass (or is resyncing) makes the
    watermark stale (SQL MIN ignores NULLs). Otherwise the oldest completed-collection watermark must reach the earlier
    of the due time and the collector's own freshness window before `now` (the claim time):
    `lifecycle.collector_freshness()`, the window health and `collection_observed_through` already use.

    The watermark is the START of the last completed pass, so a healthy collector always trails the clock by up to one
    poll and a pass or two of worker lag. Comparing it with a due time that each deferral moves to now plus the retry
    made every claim stale (bbl.17); the window lets that lag pass and still catches a collector that is really behind."""
    now = db_now() if now is None else now
    cursors = MailboxCursor.objects.all()
    incomplete = cursors.filter(complete_through_at__isnull=True).exists()
    watermark = cursors.aggregate(w=Min("complete_through_at"))["w"]
    if incomplete or watermark is None:
        return True
    return watermark < min(due_at, now - collector_freshness())


def initial_subject(question) -> str | None:
    """The frozen subject of the question's first message, which a reminder replies to."""
    link = (
        ApprovedMessageQuestion.objects.filter(
            question=question, purpose=ApprovedMessageQuestion.Purpose.INITIAL
        )
        .select_related("approved_message")
        .first()
    )
    return link.approved_message.frozen_subject if link is not None else None


@dataclass(frozen=True)
class Decision:
    status: str
    reason: str = ""
    due_in: timedelta | None = None
    refund: bool = False
    write: object = None


HELD_FOR_PERSON = "automated_mail_held_for_person"


HOLD_REASONS = ("human_reply_pending", "reserved_item_open")


def was_held(claim) -> bool:
    """Whether this action's previous look ended in a hold: its row still carries a hold reason in `last_error`, which only
    a finish writes (a claim leaves it alone). Read before the finish of the look that is deciding now."""
    return PendingAction.objects.filter(
        pk=claim.id, last_error__in=HOLD_REASONS
    ).exists()


def record_hold(application, claim, *, continuing: bool) -> None:
    """Inside the finishing transaction: the `automated_mail_held_for_person` events of one action.

    `continuing` says the previous look of this action was also a hold (`was_held`, read before the finish). The event data
    carries the `cause` (`staff_items.person_owed`: the oldest waiting reply or reserved item) and `began`:

    - an unbroken hold whose cause is unchanged writes nothing on later looks;
    - an unbroken hold whose cause changes (a reply dealt with and a new one arrives, a reply and then an item) writes
      one event for the new cause with `began` false: it is the same wait, a new episode of it;
    - a hold that follows a look that was not a hold (a quiet-hours or other deferral in between) writes an event with
      `began` true, even for a cause seen before.

    The wait's age is therefore measured from the latest event with `began` true for the action: the start of the unbroken
    hold. A hold cannot end and later start again on a row that was sent or finished, because such a row is not queued."""
    reason, cause = person_owed(application)
    if not reason:
        return
    if (
        continuing
        and ApplicationEvent.objects.filter(
            application=application,
            kind=HELD_FOR_PERSON,
            data__pending_action=claim.id,
            data__cause=cause,
        ).exists()
    ):
        return
    event(
        application,
        HELD_FOR_PERSON,
        {
            "action": claim.kind,
            "pending_action": claim.id,
            "reason": reason,
            "cause": cause,
            "began": not continuing,
        },
        actor_ref=f"pending_action:{claim.id}",
    )


def owed_hold(claim, application) -> Decision | None:
    """bbl.18.5 (004 J-08, 016 section 5): while a person owes the applicant an answer (a trusted reply of theirs awaits
    processing, or a reserved staff item is open: `staff_items.person_owed`), an automated reminder, closing note or link
    resend waits. The deferral has the shape of an automation pause: the row stays queued, the attempt is refunded, nothing
    is sent, cancelled or marked done, and the same row looks again after `CATALYST_HARD_BOUNCE_RECHECK_SECONDS` (a person
    paces this wait, as for an open hard bounce, so an hourly look suffices and no work is burned in between). The reason
    is on the row; `record_hold` writes one event per cause of an unbroken hold (never one per look), and the event that
    began the hold is what the production-health age of a long wait reads. None when nobody owes the applicant anything."""
    reason, _ = person_owed(application)
    if not reason:
        return None
    continuing = was_held(claim)
    return Decision(
        Status.QUEUED,
        reason,
        refund=True,
        due_in=timedelta(seconds=settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS),
        write=lambda: record_hold(application, claim, continuing=continuing),
    )


class _QuestionAction:
    automated = True
    redeliverable = (
        True  # one fenced transaction: nothing external happens in this handler
    )

    def _question_ref(self, claim) -> str:
        return claim.input_ref.split(":", 1)[0]

    def lock_subject(self, claim) -> None:
        """Application, then the question (016 section 5)."""
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        if application is not None:
            Question.objects.select_for_update(of=("self",)).filter(
                public_id=self._question_ref(claim), application=application
            ).first()

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            # A reminder chain that ends by a defect never ends silently (2B.4 review M4).
            open_item(
                "reminder_failed",
                claim.input_ref,
                application=application,
                pending_action_id=claim.id,
            )

    def run(self, claim) -> None:
        with transaction.atomic():
            self.lock_subject(claim)
            decision = self.decide(claim)
            ledger.finish(
                claim,
                self,
                status=decision.status,
                error=decision.reason,
                write=decision.write,
                due_in=decision.due_in,
                refund_attempt=decision.refund,
            )

    def _common(
        self, claim, application, question, mail: bool = True
    ) -> Decision | None:
        """The checks every reminder and escalation makes first."""
        if application is None or question is None:
            return Decision(Status.FAILED, "question_not_found")
        if question.status == Question.Status.SATISFIED:
            return Decision(Status.CANCELLED, "question_satisfied")
        if question.status == Question.Status.WITHDRAWN:
            return Decision(Status.CANCELLED, "question_withdrawn")
        if application.stage in TERMINAL_STAGES:
            return Decision(Status.CANCELLED, "application_closed")
        if (
            question.status == Question.Status.REPLY_PENDING
            or question.reply_links.filter(state="pending").exists()
        ):
            return Decision(Status.HELD, "reply_pending", refund=True)
        if AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists():
            return Decision(
                Status.QUEUED,
                "automation_paused",
                refund=True,
                due_in=timedelta(seconds=settings.CATALYST_WORKER_POLL_SECONDS),
            )
        if mail:
            # bbl.18.5: only mail to the applicant waits for a person's answer. The staff escalation is internal: it
            # never waits on one.
            owed = owed_hold(claim, application)
            if owed is not None:
                return owed
        now = db_now()
        due_at = (
            PendingAction.objects.filter(pk=claim.id)
            .values_list("due_at", flat=True)
            .first()
        )
        if mail:  # quiet hours and the minimum gap govern mail to the applicant, not a staff escalation
            quiet = quiet_until(now)
            if quiet is not None:
                return Decision(
                    Status.QUEUED, "quiet_hours", due_in=quiet - now, refund=True
                )
            # The gap counts every automated message already frozen for this application, sent or still queued,
            # so reminders due together never leave in a burst (2B.4 review H1). The application lock orders them.
            frozen = ApprovedMessage.objects.filter(
                application=application,
                kind__in=(ApprovedMessage.Kind.QUESTION, ApprovedMessage.Kind.REMINDER),
                disposition__in=(
                    ApprovedMessage.Disposition.ACTIVE,
                    ApprovedMessage.Disposition.ACCEPTED_BY_SERVER,
                    ApprovedMessage.Disposition.ACCEPTED_BY_EVIDENCE,
                ),
            ).aggregate(last=Max("authorized_at"))["last"]
            accepted = OutboundMessage.objects.filter(
                application=application, server_accepted_at__isnull=False
            ).aggregate(last=Max("server_accepted_at"))["last"]
            last = max((t for t in (frozen, accepted) if t is not None), default=None)
            gap = timedelta(seconds=settings.CATALYST_REMINDER_MIN_GAP_SECONDS)
            if last is not None and now - last < gap:
                return Decision(
                    Status.QUEUED, "minimum_gap", due_in=last + gap - now, refund=True
                )
        if collection_stale(due_at, now):
            retry = timedelta(seconds=settings.CATALYST_REMINDER_STALE_RETRY_SECONDS)
            if not claim.final:
                return Decision(
                    Status.QUEUED, "watermark_stale", due_in=retry
                )  # counts toward the bound
            key = (
                PendingAction.objects.filter(pk=claim.id)
                .values_list("idempotency_key", flat=True)
                .first()
            )
            return Decision(
                Status.QUEUED,
                "watermark_stale",
                due_in=retry,
                refund=True,
                write=lambda: open_item(
                    "collector_stale",
                    key,
                    application=application,
                    question_id=question.pk,
                    pending_action_id=claim.id,
                ),
            )
        return None


class SendReminder(_QuestionAction):
    kind = REMIND

    def decide(self, claim) -> Decision:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        ref, _, n = claim.input_ref.partition(":")
        question = (
            Question.objects.filter(public_id=ref, application=application).first()
            if application
            else None
        )
        if not n.isdigit() or int(n) > settings.CATALYST_REMINDER_MAX:
            return Decision(Status.CANCELLED, "beyond_maximum")
        early = self._common(claim, application, question)
        if early is not None:
            return early
        # A configuration problem (no approved template, no verified address) waits for staff instead of ending
        # the chain: the reminder is deferred, refunded, and one item says why (2B.4 review M5).
        refused = lambda reason: Decision(  # noqa: E731
            Status.QUEUED,
            reason,
            refund=True,
            due_in=timedelta(seconds=settings.CATALYST_REMINDER_STALE_RETRY_SECONDS),
            write=lambda: open_item(
                "reminder_refused",
                f"remind:{question.public_id}:{n}",
                application=application,
                question_id=question.pk,
                pending_action_id=claim.id,
            ),
        )
        recipient = verified_address(application)
        version = current_template_version(REMINDER_TEMPLATE)
        if recipient is None:
            return refused("contact_not_verified")
        if version is None:
            return refused("no_approved_reminder_template")
        values = {
            "display_name": application.display_name,
            "question_text": sent_text(question),
        }
        try:
            render(version, values)
        except TemplateRefused:
            return refused("reminder_content_refused")
        if version.secret_bearing:
            return refused("secret_bearing_reminder_template")

        parent_subject = initial_subject(question)
        subject = (
            reply_subject(parent_subject) if parent_subject else None
        )  # bgl.7: a reply in the question's thread

        def write():
            message = _freeze(
                application,
                ApprovedMessage.Kind.REMINDER,
                recipient,
                version,
                values,
                f"pending_action:{claim.id}",
                ApprovedMessage.Authority.SYSTEM_POLICY,
                subject=subject,
            )
            ApprovedMessageQuestion.objects.create(
                approved_message=message,
                question=question,
                purpose=ApprovedMessageQuestion.Purpose.REMINDER,
            )
            enqueue_send(message, 0)
            event(
                application,
                "reminder_queued",
                {
                    "question": str(question.public_id),
                    "n": int(n),
                    "send_ref": str(message.send_ref),
                },
                actor_ref=f"pending_action:{claim.id}",
            )
            # 9kg.33: the reminder's identity at queue time; `send_begun` (outbound) marks when it left. The replay
            # moves the series position on the left entry, and the Sent-folder read attributes the copy by send_ref.
            journal.record(
                "reminder_queued",
                f"reminder:{question.public_id}:{int(n)}",
                {
                    "n": int(n),
                    "question": str(question.public_id),
                    "send_ref": str(message.send_ref),
                },
            )

        return Decision(Status.DONE, write=write)


class EscalateUnanswered(_QuestionAction):
    kind = ESCALATE

    def decide(self, claim) -> Decision:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        question = (
            Question.objects.filter(
                public_id=self._question_ref(claim), application=application
            ).first()
            if application
            else None
        )
        early = self._common(claim, application, question, mail=False)
        if early is not None:
            return early

        def write():
            open_item(
                "escalate_unanswered",
                f"question:{question.public_id}",
                application=application,
                question_id=question.pk,
                pending_action_id=claim.id,
            )
            event(
                application,
                "question_unanswered",
                {"question": str(question.public_id)},
                actor_type=ApplicationEvent.ActorType.SYSTEM,
                actor_ref=f"pending_action:{claim.id}",
            )

        return Decision(Status.DONE, write=write)
