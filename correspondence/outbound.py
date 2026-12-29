"""Outbound foundations (016 section 4 A; P2 task 2B.1; owner decisions D-27 to D-30). Synthetic only.

Services (one transaction each, the application locked first; 016 section 5):
- `approve_template_version`: the owner approves one template version (D-29).
- `approve_question`: an operator approves a question; one transaction freezes the `ApprovedMessage`
  (verified recipient, exact template version, rendered content and its digest, authorization), links the
  question and queues the send (A2). Approving twice does nothing more.

Handlers (registered in settings.CATALYST_ACTION_HANDLERS; ledger rules in workflow/ledger.py):
- `SendMessage` (`send_message`, non-redeliverable, automated). Three phases as in S1: a check
  transaction that re-verifies everything and writes the attempt row `sending`; the SMTP exchange with no
  lock held; a fenced result transaction. Each outcome class is recorded with `ledger.finish` directly,
  never `fail_or_retry` (016 A3). An earlier `sending` or `unknown` attempt of the current series means the
  outcome of a previous exchange is unknown, so the handler reconciles instead of sending (A5).
- A definitive refusal (dy7.9.15: `transport.definitive_refusal`, a channel fault that is not hard or a 4yz at RCPT or DATA)
  is refunded to the ledger and retried on the ladder `CATALYST_MAIL_REFUSAL_RETRY_SECONDS`, counted from the durable
  attempt rows of the series, after `_retry_stop` has rechecked the case; the last attempt ends in the existing single staff
  item. A 4yz after the end-of-data marker is not a refusal: it is `unknown` and reconciled, like a missing reply.
- `ReconcileSend` (`reconcile_send`, internal and idempotent, D-27): looks only for admissible evidence
  (A5). None is configured for real providers; without it the outcome stays unknown and goes to staff.

The decline notice (oc4.11) is frozen by `assessments.decline` and sent here like any other kind; it is the only
message the send check lets through to a terminal stage (`declined_notice`).

A worker rebuilds every message from its `ApprovedMessage` alone: never from the latest template version,
current answers or the application's current address.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Max, Q
from django.db.models.functions import Now
from django.utils import timezone
from django.utils.module_loading import import_string

from applications import members
from applications.reference import with_reference
from applications.models import TERMINAL_STAGES, Application, ApplicationEvent, Stage
from applications.stages import transition
from workflow import journal, ledger
from workflow.models import AutomationPause, PendingAction

from . import transport
from .models import (
    ApprovedMessage,
    ApprovedMessageQuestion,
    MessageTemplateVersion,
    OutboundMessage,
    Question,
    StaffItem,
)
from .common import (  # noqa: F401  (re-exported for callers)
    DECIDABLE,
    OPEN_WITHDRAWAL_STATES,
    Refused,
    actor_ref,
    require,
)
from .messages import (
    build_email,
    enqueue_file_copy,
    message_id,
    thread_headers,
    verified_address,
)  # noqa: F401
from .rendering import (
    TemplateRefused,
    canonical_digest,
    check_version,
    frozen_html,
    html_inputs,
    render,
)
from .questions import sent_text
from .scheduling import schedule_after_acceptance
from .staff_items import event, hard_bounce_open, open_item, resolve_item

logger = logging.getLogger(__name__)
Status = PendingAction.Status
Attempt = OutboundMessage.Status
Disposition = ApprovedMessage.Disposition

SEND = "send_message"
SEND_STAFF = "send_staff_message"  # a staff-authored message: not automated, so it runs while paused (M5)
SEND_KINDS = (SEND, SEND_STAFF)
RECONCILE = "reconcile_send"
QUESTION_TEMPLATE = "question_request"

# Staff-item reason codes opened by 2B.1 (016 F, reason-to-permission table: decide_uncertain_send).
SEND_OUTCOME_UNKNOWN = "send_outcome_unknown"
RETRIES_EXHAUSTED = "retries_exhausted"
TRANSPORT_BLOCKED = "smtp_transport_blocked"
REJECTED_PERMANENT = "send_rejected_permanent"
WITHDRAWAL_WAIT_EXCEEDED = "send_withdrawal_wait_exceeded"  # a retry waited on an open withdrawal past its bound
SEND_REFUSED = (
    "send_refused"  # a pre-send re-check failed (recipient changed, content refused)
)


def send_key(send_ref, series: int) -> str:
    return f"send:{send_ref}:{series}"


def reconcile_key(send_ref, series: int, n: int) -> str:
    """Bounded per attempt series (016 A5): a staff resend that ends unknown again gets its own checks."""
    return f"reconcile:{send_ref}:{series}:{n}"


def _lock_application(application_id) -> Application:
    return Application.objects.select_for_update(of=("self",)).get(pk=application_id)


def enqueue_send(message: ApprovedMessage, series: int) -> PendingAction:
    return PendingAction.objects.create(
        kind=SEND_STAFF if message.kind == ApprovedMessage.Kind.STAFF_MESSAGE else SEND,
        subject_type="application",
        subject_id=message.application.public_ref,
        input_ref=str(message.send_ref),
        idempotency_key=send_key(message.send_ref, series),
        max_attempts=settings.CATALYST_MAIL_SEND_ATTEMPTS,
    )


def enqueue_reconcile(message: ApprovedMessage, series: int, n: int) -> PendingAction:
    return PendingAction.objects.create(
        kind=RECONCILE,
        subject_type="application",
        subject_id=message.application.public_ref,
        input_ref=str(message.send_ref),
        idempotency_key=reconcile_key(message.send_ref, series, n),
        due_at=Now()
        + timedelta(seconds=settings.CATALYST_MAIL_RECONCILE_GRACE_SECONDS),
        max_attempts=settings.CATALYST_MAIL_SEND_ATTEMPTS,
    )


# --- services ---------------------------------------------------------------------------------------------


def approve_template_version(
    version_id: int, user, expected_digest: str | None = None
) -> MessageTemplateVersion:
    """A1 and D-29. A staff screen passes the digest of the version it showed, so the owner approves exactly
    what they read (2B.4)."""
    require(user, "approve_template_version")
    with transaction.atomic():
        version = (
            MessageTemplateVersion.objects.select_for_update(of=("self",))
            .select_related("template")
            .get(pk=version_id)
        )
        if expected_digest is not None and expected_digest != version.content_sha256:
            raise Refused("template_changed_since_shown")
        if version.status == MessageTemplateVersion.Status.APPROVED:
            return version
        if version.status != MessageTemplateVersion.Status.DRAFT:
            raise Refused("template_version_not_draft")
        check_version(version)
        MessageTemplateVersion.objects.filter(pk=version.pk).update(
            status=MessageTemplateVersion.Status.APPROVED,
            approved_by=actor_ref(user),
            approved_at=Now(),
        )
    version.refresh_from_db()
    return version


def current_template_version(key: str) -> MessageTemplateVersion | None:
    return (
        MessageTemplateVersion.objects.select_related("template")
        .filter(template__key=key, status=MessageTemplateVersion.Status.APPROVED)
        .order_by("-version")
        .first()
    )


def _freeze(
    application,
    kind,
    recipient,
    version,
    values,
    authorized_by,
    authority,
    supersedes=None,
    subject: str | None = None,
) -> ApprovedMessage:
    """`subject` replaces the template's static subject for a threaded reply (bgl.7: a reminder's `Re: <the question's
    subject>`); the digest covers what is frozen, so the send check still proves the wire message is the frozen one."""
    rendered_subject, body = render(version, values)
    if subject is None:
        subject = (
            with_reference(rendered_subject, application.reference)
            if version.subject_reference
            else rendered_subject
        )
    if version.secret_bearing:
        raise Refused(
            "secret_bearing_kind_not_in_this_task"
        )  # reproducible-inputs kinds arrive with their task
    return ApprovedMessage.objects.create(
        kind=kind,
        application=application,
        recipient=recipient,
        template_version=version,
        frozen_subject=subject,
        frozen_body=body,
        content_sha256=canonical_digest(subject, body),
        authorized_by=authorized_by,
        authority=authority,
        supersedes=supersedes,
        reproducible_inputs=html_inputs(version, values),
    )


def approve_question(question_id: int, user) -> ApprovedMessage:
    """016 A2 and J-06: an authorized operator approves a question, which freezes and queues its message."""
    require(user, "approve_question")
    question = Question.objects.get(pk=question_id)
    with transaction.atomic():
        application = _lock_application(question.application_id)
        question = Question.objects.select_for_update(of=("self",)).get(pk=question_id)
        existing = ApprovedMessageQuestion.objects.filter(
            question=question, purpose=ApprovedMessageQuestion.Purpose.INITIAL
        ).first()
        if (
            question.approval_state == Question.Approval.APPROVED
            and existing is not None
        ):
            return (
                existing.approved_message
            )  # approving twice does nothing more (TEST-P2-12)
        if question.status == Question.Status.WITHDRAWN:
            raise Refused("question_withdrawn")
        if application.stage in TERMINAL_STAGES:
            raise Refused("application_closed")
        if application.stage in (Stage.ADMITTED, Stage.ON_HOLD):
            raise Refused(
                "application_decided"
            )  # P3 3B.4: no clarification after a decision
        if StaffItem.objects.filter(
            question_id=question.pk,
            reason_code="restore_effect_unknown_send",
            status=StaffItem.Status.OPEN,
        ).exists():
            raise Refused(
                "sent_after_backup_pending_review"
            )  # 9kg.33: a copy of this question left after the backup
        recipient = verified_address(application)
        if recipient is None:
            raise Refused("contact_not_verified")
        version = current_template_version(QUESTION_TEMPLATE)
        if version is None:
            raise Refused("no_approved_template_version")
        try:
            message = _freeze(
                application,
                ApprovedMessage.Kind.QUESTION,
                recipient,
                version,
                {
                    "display_name": application.display_name,
                    "question_text": sent_text(question),
                },
                actor_ref(user),
                ApprovedMessage.Authority.STAFF,
            )
        except TemplateRefused as exc:
            raise Refused(str(exc)) from None
        Question.objects.filter(pk=question.pk).update(
            approval_state=Question.Approval.APPROVED,
            approved_by=actor_ref(user),
            approved_at=Now(),
            updated_at=Now(),
        )
        ApprovedMessageQuestion.objects.create(
            approved_message=message,
            question=question,
            purpose=ApprovedMessageQuestion.Purpose.INITIAL,
        )
        enqueue_send(message, 0)
        event(
            application,
            "question_approved",
            {"question": str(question.public_id), "send_ref": str(message.send_ref)},
            actor_type=ApplicationEvent.ActorType.STAFF,
            actor_ref=actor_ref(user),
        )
        journal.record(
            "question_approved",
            f"send:{message.send_ref}",
            {
                "question": str(question.public_id),
                "send_ref": str(message.send_ref),
                "content_sha256": message.content_sha256,
            },
        )
        if (
            application.stage == Stage.AWAITING_DECISION
        ):  # 018 step 5: a staff act opens the clarification round
            transition(
                application.pk,
                (Stage.AWAITING_DECISION,),
                Stage.AWAITING_ANSWERS,
                event_kind="clarification_started",
                data={"question": str(question.public_id)},
                actor_type=ApplicationEvent.ActorType.STAFF,
                actor_ref=actor_ref(user),
            )
    return message


def approve_questions_by_policy(
    application_id: int, question_ids: list, *, body: str, actor: str
) -> ApprovedMessage:
    """bgl.12 (assessments.routine): the routine-advance policy approves, in one frozen message, the questions it was
    allowed to send. Inside the caller's transaction with the application locked. The same preconditions as a staff
    approval; the body is the checked draft (its own template value), the authority is `system_policy`, and the stage
    opens the clarification round as a staff approval would. Nothing here reads model output: the caller has already
    passed the draft through the second check and the question screen."""
    application = Application.objects.select_for_update(of=("self",)).get(
        pk=application_id
    )
    questions = list(
        Question.objects.select_for_update(of=("self",))
        .filter(pk__in=question_ids, application=application)
        .order_by("id")
    )
    if len(questions) != len(question_ids) or not questions:
        raise Refused("question_not_found")
    if any(
        q.status == Question.Status.WITHDRAWN
        or q.approval_state == Question.Approval.APPROVED
        for q in questions
    ):
        raise Refused("question_not_approvable")
    if application.stage != Stage.AWAITING_DECISION:
        raise Refused("application_not_awaiting_decision")
    if StaffItem.objects.filter(
        question_id__in=[q.pk for q in questions],
        reason_code="restore_effect_unknown_send",
        status=StaffItem.Status.OPEN,
    ).exists():
        raise Refused("sent_after_backup_pending_review")
    recipient = verified_address(application)
    if recipient is None:
        raise Refused("contact_not_verified")
    version = current_template_version(QUESTION_TEMPLATE)
    if version is None:
        raise Refused("no_approved_template_version")
    try:
        message = _freeze(
            application,
            ApprovedMessage.Kind.QUESTION,
            recipient,
            version,
            {"display_name": application.display_name, "question_text": body},
            actor,
            ApprovedMessage.Authority.SYSTEM_POLICY,
        )
    except TemplateRefused as exc:
        raise Refused(str(exc)) from None
    Question.objects.filter(pk__in=[q.pk for q in questions]).update(
        approval_state=Question.Approval.APPROVED,
        approved_by=actor,
        approved_at=Now(),
        updated_at=Now(),
    )
    for question in questions:
        ApprovedMessageQuestion.objects.create(
            approved_message=message,
            question=question,
            purpose=ApprovedMessageQuestion.Purpose.INITIAL,
        )
        event(
            application,
            "question_approved",
            {
                "question": str(question.public_id),
                "send_ref": str(message.send_ref),
                "authority": ApprovedMessage.Authority.SYSTEM_POLICY,
            },
            actor_ref=actor,
        )
        journal.record(
            "question_approved",
            f"send:{message.send_ref}:{question.public_id}",
            {
                "question": str(question.public_id),
                "send_ref": str(message.send_ref),
                "content_sha256": message.content_sha256,
            },
        )
    enqueue_send(message, 0)
    transition(
        application.pk,
        (Stage.AWAITING_DECISION,),
        Stage.AWAITING_ANSWERS,
        event_kind="clarification_started",
        data={
            "questions": [str(q.public_id) for q in questions],
            "authority": ApprovedMessage.Authority.SYSTEM_POLICY,
        },
        actor_ref=actor,
    )
    return message


# --- building the wire message ----------------------------------------------------------------------------

# --- the send handler -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Proceed:
    attempt_id: int
    payload: bytes
    recipient: str
    kind: str = ""
    series: int = 0
    question: str = ""  # a reminder's question and position, so a restore can move the series past it
    n: int = 0


def _send_identity(claim, decision) -> dict:
    data = {"kind": decision.kind, "series": decision.series, "attempt": claim.attempt}
    if decision.question:
        data.update(question=decision.question, n=decision.n)
    return data


@dataclass(frozen=True)
class Stop:
    status: str
    reason: str  # a reason code only
    due_seconds: float | None = (
        None  # for a deferral (QUEUED): when to look again; default the poll interval
    )
    item: str = ""  # a staff item to open with a hold (one per message, deduplicated like the others)


@dataclass(frozen=True)
class Reconcile:
    attempt_ids: tuple


def declined_notice(message, application) -> bool:
    """oc4.11: the one exception to "nothing is sent to a closed application". `declined` is terminal, and the decline
    notice is the message that tells the applicant so: only that kind, and only to an application that is declined (a
    withdrawn or closed one gets nothing). Every other check of the send still applies."""
    return (
        message.kind == ApprovedMessage.Kind.DECLINE
        and application.stage == Stage.DECLINED
    )


def _parse_series(key: str, send_ref) -> int | None:
    prefix = f"send:{send_ref}:"
    if not key.startswith(prefix):
        return None
    try:
        return int(key[len(prefix) :])
    except ValueError:
        return None


def _retry_stop(message, application, series=0, *, stage=True):
    """A retry after a refusal is sent only while the case still wants the message (dy7.9.15). Every kind on the ladder
    is rechecked for an open withdrawal request (the capture's suppression rule, one set in `common`): the person asked to
    leave. A question is also rechecked for its stage: only while the case is still `awaiting_answers` is it owed. A moved
    stage is a final answer, so the send is cancelled and recorded. A withdrawal can clear by itself (the request expires,
    or the case is withdrawn and ends the send as closed), so the send waits in the queue, refunded, as a hard bounce
    does; but after `CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS` of waiting it is held with one staff item and never sent."""
    if (
        stage
        and message.kind == ApprovedMessage.Kind.QUESTION
        and application.stage != Stage.AWAITING_ANSWERS
    ):
        return Stop(Status.CANCELLED, "question_stage_moved")
    opened = list(
        application.withdrawals.filter(state__in=OPEN_WITHDRAWAL_STATES).values_list(
            "created_at", flat=True
        )
    )
    if not opened:
        return None
    # The wait began when the request opened or the last refusal was recorded, whichever is later: both are durable rows.
    since = max(
        [
            min(opened),
            *OutboundMessage.objects.filter(
                approved_message_id=message.pk, attempt_series=series
            ).values_list("created_at", flat=True),
        ]
    )
    if (
        timezone.now() - since
    ).total_seconds() > settings.CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS:
        return Stop(
            Status.HELD, "withdrawal_wait_exceeded", item=WITHDRAWAL_WAIT_EXCEEDED
        )
    return Stop(
        Status.QUEUED,
        "withdrawal_open",
        settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS,
    )


def _after_send(claim, result) -> None:
    """Test seam (TEST-P2-27): called after the SMTP exchange, before the result is recorded."""


class SendMessage:
    kind = SEND
    redeliverable = False  # D-27: reconcile before any further send
    automated = True

    # --- ledger interface ---------------------------------------------------------------------------------

    def lock_subject(self, claim) -> None:
        """Application, then the message's questions by id (016 section 5), before the fenced action update."""
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        if application is not None:
            list(
                Question.objects.select_for_update(of=("self",))
                .filter(message_links__approved_message__send_ref=claim.input_ref)
                .order_by("id")
            )

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if (
            kind == "action_attempts_exhausted"
        ):  # the poison rule finished this send uncertain (ledger rule 2)
            message = (
                ApprovedMessage.objects.select_related("application")
                .filter(send_ref=claim.input_ref)
                .first()
            )
            if message is not None:
                OutboundMessage.objects.filter(
                    approved_message=message, status=Attempt.SENDING
                ).update(status=Attempt.UNKNOWN)
                # 016 A7: the poison rule ends `unknown` with a staff item, whatever reconciliation later finds.
                open_item(
                    SEND_OUTCOME_UNKNOWN,
                    str(message.send_ref),
                    application=message.application,
                    approved_message=message,
                    pending_action_id=claim.id,
                )
                key = (
                    PendingAction.objects.filter(pk=claim.id)
                    .values_list("idempotency_key", flat=True)
                    .first()
                    or ""
                )
                _next_reconcile(message, _parse_series(key, message.send_ref) or 0)

    # --- one claim ----------------------------------------------------------------------------------------

    def run(self, claim) -> None:
        decision = self.check(claim)
        if decision is None:
            logger.warning(
                "action %s attempt %s: lease lost before sending; nothing sent",
                claim.id,
                claim.attempt,
            )
            return
        if isinstance(decision, Stop):
            self._stop(claim, decision)
            return
        if isinstance(decision, Reconcile):
            self._to_reconcile(claim, decision)
            return
        if connection.in_atomic_block:
            raise RuntimeError("refusing to send inside a transaction")
        journal.append(
            "send_begun", f"send:{claim.input_ref}", _send_identity(claim, decision)
        )  # before SMTP (9kg.33)
        result = transport.send(
            decision.payload, settings.DEFAULT_FROM_EMAIL, decision.recipient
        )
        try:
            _after_send(claim, result)
            recorded = self._record_result(claim, decision.attempt_id, result)
        except Exception as exc:
            # The exchange happened and its result could not be recorded. The attempt row stays `sending`,
            # so the next claim reconciles (016 A3, TEST-P2-27); it never sends again blindly.
            raise ledger.LeftForRecovery from exc
        if not recorded:
            logger.warning(
                "action %s attempt %s: exchange finished, but a newer claim owns the action",
                claim.id,
                claim.attempt,
            )

    def check(self, claim):
        refuse = lambda reason: Stop(Status.FAILED, reason)  # noqa: E731
        skip = lambda reason: Stop(Status.CANCELLED, reason)  # noqa: E731
        with transaction.atomic():
            if claim.subject_type != "application":
                return refuse("subject_is_not_an_application")
            application = (
                Application.objects.select_for_update(of=("self",))
                .filter(public_ref=claim.subject_id)
                .first()
            )
            if application is None:
                return refuse("subject_application_not_found")
            message = (
                ApprovedMessage.objects.select_related("template_version__template")
                .filter(send_ref=claim.input_ref, application=application)
                .first()
            )
            if message is None:
                return refuse("approved_message_not_found")
            questions = list(
                Question.objects.select_for_update(of=("self",))
                .filter(message_links__approved_message=message)
                .order_by("id")
            )
            ApprovedMessage.objects.select_for_update(of=("self",)).filter(
                pk=message.pk
            ).first()
            key = (
                PendingAction.objects.filter(
                    pk=claim.id, status=Status.RUNNING, lease_token=claim.lease_token
                )
                .values_list("idempotency_key", flat=True)
                .first()
            )
            if key is None:
                return None
            series = _parse_series(key, message.send_ref)
            if series is None:
                return refuse("idempotency_key_does_not_match_the_message")
            # An earlier exchange of this series whose outcome is not known to be a definitive refusal means the message may
            # have reached the provider: reconcile, never send again. `sending` and `unknown` always; and, while the message
            # is still active, any attempt `transport.refused_attempt` does not call a refusal (accepted or filed, a 4yz at
            # the end of data, the body or no recorded phase, a permanent rejection): rows this handler no longer writes but
            # an older image may have (dy7.9.15).
            pending = [
                pk
                for pk, status, phase, accepted, filing in OutboundMessage.objects.filter(
                    approved_message=message, attempt_series=series
                ).values_list(
                    "pk",
                    "status",
                    "protocol_phase_reached",
                    "server_accepted_at",
                    "filed_copy_state",
                )
                if status in (Attempt.SENDING, Attempt.UNKNOWN)
                or (
                    message.disposition == Disposition.ACTIVE
                    and not transport.refused_attempt(
                        status, phase, accepted=accepted is not None, filing=filing
                    )
                )
            ]
            if pending:
                return Reconcile(
                    tuple(pending)
                )  # an exchange already happened: reconciling sends nothing
            if (
                self.automated
                and AutomationPause.objects.filter(
                    subject_type="application", subject_id=application.public_ref
                ).exists()
            ):
                return Stop(
                    Status.QUEUED, "automation_paused"
                )  # a staff message is not automated (J-09)
            if (
                message.authorized_by.startswith("agent:")
                and AutomationPause.objects.filter(
                    subject_type="application", subject_id=application.public_ref
                ).exists()
            ):
                # 039: an agent's message (slice G's address-change pair) is automated: a pause holds it
                return Stop(Status.QUEUED, "automation_paused")
            from accounts.principals import delegated
            from . import address_change, knowledge
            from .models import AgentReply

            if message.kind == ApprovedMessage.Kind.AGENT_ANSWER and (
                not AgentReply.objects.filter(
                    approved_message=message,
                    application=application,
                    status=AgentReply.Status.ANSWERED,
                    message__trust_decision="trusted",
                    message__application=application,
                ).exists()
                or settings.CATALYST_AGENT_CORRESPONDENCE_ACTIVATION != 2
                or not delegated("answer_from_knowledge_base")
            ):
                return refuse("agent_correspondence_not_authorized")
            if (
                message.kind == ApprovedMessage.Kind.AGENT_ANSWER
                and message.reproducible_inputs.get("grounding")
                != knowledge.GROUNDING_VERSION
            ):
                return refuse("knowledge_answer_requires_review")
            if address_change.is_change_message(
                message
            ) and not address_change.dispatch_allowed(message, application):
                return refuse("address_challenge_not_authorized")
            if message.disposition != Disposition.ACTIVE:
                return skip("message_not_active")
            if application.stage in TERMINAL_STAGES and not declined_notice(
                message, application
            ):
                return skip("application_closed")
            if (
                message.kind == ApprovedMessage.Kind.DECLINE
                and members.on_file(application) is not None
            ):
                return skip(
                    "member_on_file"
                )  # 030 Q8: a member recorded on file after the freeze is never declined
            if any(q.status == Question.Status.WITHDRAWN for q in questions):
                return skip("question_withdrawn")
            retried = OutboundMessage.objects.filter(
                approved_message=message, attempt_series=series
            ).exists()
            if series > 0 or retried:
                # dy7.9.15: this claim retries after a refusal (an earlier exchange of the series that was neither
                # unknown nor in progress was settled above), or is the first claim of a series staff authorized again
                # (`decide_uncertain_send`, which has no attempt row yet and may be authorized while a withdrawal is
                # open). Eligibility is rechecked here, under the application lock.
                # The stage is the question's own condition for a retry of it; a series staff authorized again is their decision,
                # so only the withdrawal is rechecked before its first attempt.
                stop = _retry_stop(message, application, series, stage=retried)
                if stop is not None:
                    return stop
            if (
                message.kind == ApprovedMessage.Kind.QUESTION
                and message.supersedes_id is None
                and series == 0
                and questions
            ):
                # Publication precedes the worker's transaction. An intervening
                # answer can resolve a question without changing applicant stage.
                # Protect the frozen question set under the locks held above.
                if all(q.status == Question.Status.SATISFIED for q in questions):
                    return skip("question_satisfied")
                if (
                    any(
                        q.status != Question.Status.OPEN
                        or q.approval_state != Question.Approval.APPROVED
                        for q in questions
                    )
                    or message.question_links.filter(
                        question__reply_links__isnull=False
                    ).exists()
                ):
                    return Stop(Status.HELD, "initial_question_needs_review")
            if message.kind == ApprovedMessage.Kind.LAPSE_NOTE:
                from .lapse import closing_note_stop

                stop = closing_note_stop(application, message)
                if stop is not None:
                    return stop
            if message.kind == ApprovedMessage.Kind.REMINDER and questions:
                # A frozen reminder still waiting to be sent follows its question (2B.4 review): an answered
                # question cancels it, and a pending reply defers it until staff decide.
                if all(q.status == Question.Status.SATISFIED for q in questions):
                    return skip("question_satisfied")
                if any(q.status == Question.Status.REPLY_PENDING for q in questions):
                    return Stop(
                        Status.QUEUED,
                        "reply_pending",
                        settings.CATALYST_REMINDER_STALE_RETRY_SECONDS,
                    )
            if address_change.send_identity_held(message, application):
                return Stop(
                    Status.QUEUED,
                    "identity_held",
                    settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS,
                )
            if verified_address(application) != message.recipient:
                from .address_change import (
                    challenge_allows,
                )  # 039 slice G: the one message to a new address

                if not challenge_allows(message):
                    return refuse("recipient_changed")
            if hard_bounce_open(
                application
            ):  # every kind, staff messages and resends included (9kg.3)
                return Stop(
                    Status.QUEUED,
                    "hard_bounce_open",
                    settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS,
                )
            from workflow import onboarding_guard

            effect = message.kind
            if effect == ApprovedMessage.Kind.WELCOME:
                effect = "initial_welcome"
            elif address_change.is_change_message(message):
                effect = "identity_confirmation"
            problem = onboarding_guard.before_dispatch(
                application,
                effect,
                input_ref=message.send_ref,
                claim=claim,
                service_digest=message.content_sha256
                if message.authority == "staff"
                else "",
            )
            if problem:
                return Stop(Status.HELD, problem)
            subject, body = message.frozen_subject, message.frozen_body
            digest = canonical_digest(subject, body)
            if digest != message.content_sha256:
                return refuse("content_digest_mismatch")
            try:
                page = frozen_html(
                    message
                )  # bgl.11: multipart when the approved version has an HTML part
            except TemplateRefused as exc:
                return refuse(str(exc))
            from . import proofs

            if (
                address_change.is_change_message(message)
                or message.authorized_by == "policy:reply_confirmation"
            ):
                body = proofs.wire_body(message, body)
                if body is None:
                    return refuse("mail_proof_not_current")
            try:
                payload = build_email(
                    message, subject, body, thread_headers(message), html=page
                )  # bgl.7: in its thread
            except ValueError:
                return refuse("message_refused_by_header_policy")
            number = (
                OutboundMessage.objects.filter(approved_message=message).aggregate(
                    n=Max("attempt_number")
                )["n"]
                or 0
            ) + 1
            version = message.template_version
            attempt = OutboundMessage.objects.create(
                application=application,
                pending_action_id=claim.id,
                attempt_number=number,
                template_key=version.template.key if version else str(message.kind),
                template_version=str(version.version) if version else "",
                recipient=message.recipient,
                message_id=message_id(message.send_ref),
                status=Attempt.SENDING,
                approved_message=message,
                attempt_series=series,
                rendered_sha256=canonical_digest(subject, body),
            )
            question, n = "", 0
            if message.kind == ApprovedMessage.Kind.REMINDER and questions:
                from .scheduling import reminder_number

                question, n = (
                    str(questions[0].public_id),
                    reminder_number(message, questions[0]),
                )
            return Proceed(
                attempt.pk,
                payload,
                message.recipient,
                kind=str(message.kind),
                series=series,
                question=question,
                n=n,
            )

    # --- recording ----------------------------------------------------------------------------------------

    def _message(self, claim) -> ApprovedMessage:
        return ApprovedMessage.objects.select_related("application").get(
            send_ref=claim.input_ref
        )

    def _stop(self, claim, decision: Stop) -> None:
        if decision.status == Status.QUEUED:
            wait = (
                settings.CATALYST_WORKER_POLL_SECONDS
                if decision.due_seconds is None
                else decision.due_seconds
            )
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED,
                error=decision.reason,
                refund_attempt=True,
                due_in=timedelta(seconds=wait),
            )
            return

        def write():
            self.record(
                claim,
                "message_send_refused"
                if decision.status == Status.FAILED
                else "message_send_skipped",
                {"attempt": claim.attempt, "reason": decision.reason},
            )
            message = (
                ApprovedMessage.objects.select_related("application")
                .filter(send_ref=claim.input_ref)
                .first()
            )
            if decision.status == Status.FAILED and message is not None:
                open_item(
                    SEND_REFUSED,
                    f"{message.send_ref}:{decision.reason}",
                    application=message.application,
                    approved_message=message,
                    pending_action_id=claim.id,
                )
            elif decision.item and message is not None:
                open_item(
                    decision.item,
                    str(message.send_ref),
                    application=message.application,
                    approved_message=message,
                    pending_action_id=claim.id,
                )

        ledger.finish(
            claim, self, status=decision.status, error=decision.reason, write=write
        )

    def _to_reconcile(self, claim, decision: Reconcile) -> None:
        def write():
            # A legacy row that is not a refusal is an unknown outcome too, except an acceptance: that fact is kept as it is
            # (the reconcile reads it as an attempt to look for, and the message is still never sent again).
            OutboundMessage.objects.filter(pk__in=decision.attempt_ids).exclude(
                status__in=(Attempt.UNKNOWN, Attempt.ACCEPTED_BY_SERVER)
            ).update(status=Attempt.UNKNOWN)
            message = self._message(claim)
            event(
                message.application,
                "message_send_unknown",
                {"send_ref": str(message.send_ref), "attempt": claim.attempt},
                actor_ref=f"pending_action:{claim.id}",
            )
            series = (
                OutboundMessage.objects.filter(pk__in=decision.attempt_ids)
                .values_list("attempt_series", flat=True)
                .first()
            )
            _next_reconcile(message, series or 0)

        ledger.finish(
            claim,
            self,
            status=Status.UNCERTAIN,
            error="earlier_exchange_outcome_unknown",
            write=write,
        )

    def _record_result(
        self, claim, attempt_id: int, result: transport.SendResult
    ) -> bool:
        message = self._message(claim)
        data = {
            "send_ref": str(message.send_ref),
            "attempt": claim.attempt,
            "phase": result.phase,
            "code": result.code,
        }

        def attempt(status, **extra):
            OutboundMessage.objects.filter(pk=attempt_id).update(
                status=status,
                protocol_phase_reached=result.phase,
                smtp_reply_code=result.code,
                **extra,
            )

        def dispose(disposition):
            ApprovedMessage.objects.filter(
                pk=message.pk, disposition=Disposition.ACTIVE
            ).update(
                disposition=disposition,
                disposition_at=Now(),
                disposition_by=f"pending_action:{claim.id}",
            )

        def item(reason):
            open_item(
                reason,
                str(message.send_ref),
                application=message.application,
                approved_message=message,
                pending_action_id=claim.id,
            )

        if result.outcome == transport.ACCEPTED:

            def write():
                attempt(
                    Attempt.ACCEPTED_BY_SERVER, server_accepted_at=Now(), sent_at=Now()
                )
                dispose(Disposition.ACCEPTED_BY_SERVER)
                schedule_after_acceptance(
                    message
                )  # E1: the next reminder, in the acceptance transaction
                enqueue_file_copy(
                    message, attempt_id
                )  # a mailbox record for humans, never evidence (016 A4)
                event(
                    message.application,
                    "message_accepted_by_server",
                    data,
                    actor_ref=f"pending_action:{claim.id}",
                )

            return ledger.finish(claim, self, status=Status.DONE, write=write)

        if result.outcome == transport.REJECTED_PERMANENT:

            def write():
                attempt(Attempt.REJECTED_PERMANENT)
                dispose(Disposition.REJECTED_PERMANENT)
                item(REJECTED_PERMANENT)
                event(
                    message.application,
                    "message_rejected_permanent",
                    data,
                    actor_ref=f"pending_action:{claim.id}",
                )

            return ledger.finish(
                claim,
                self,
                status=Status.FAILED,
                error="rejected_permanent",
                write=write,
            )

        def uncertain_outcome(error):
            """The end-of-data marker was sent and no accepting reply was observed: reconcile, never resend."""

            def write():
                attempt(Attempt.UNKNOWN)
                event(
                    message.application,
                    "message_send_unknown",
                    data,
                    actor_ref=f"pending_action:{claim.id}",
                )
                _next_reconcile(
                    message, OutboundMessage.objects.get(pk=attempt_id).attempt_series
                )

            return ledger.finish(
                claim, self, status=Status.UNCERTAIN, error=error, write=write
            )

        if (
            result.outcome == transport.REJECTED_TEMPORARY
            and not transport.definitive_refusal(result.outcome, result.phase)
        ):
            # dy7.9.15: a 4yz after the end-of-data marker is not a refusal. The server may have queued the message
            # before it reported the fault, so the outcome is unknown and goes to the Sent-folder read; it is never
            # retried blind.
            return uncertain_outcome("rejected_temporary_at_end")

        if result.outcome in (
            transport.REJECTED_TEMPORARY,
            transport.TRANSPORT_BLOCKED,
        ):
            # The provider definitively did not accept the message (`transport.definitive_refusal`), or a hard block.
            # The ladder is counted from the durable attempt rows of this series, this attempt included; refusals are
            # refunded so the ledger's poison rule bounds only crashes (dy7.9.15).
            series = OutboundMessage.objects.get(pk=attempt_id).attempt_series
            ladder = refusal_ladder()
            used = _refusals(message, series, before=attempt_id) + 1
            exhausted = used > len(ladder)
            blocked = result.outcome == transport.TRANSPORT_BLOCKED
            if not exhausted and not (blocked and result.hard):
                return ledger.finish(
                    claim,
                    self,
                    status=Status.QUEUED,
                    error=result.outcome,
                    refund_attempt=True,
                    due_in=timedelta(seconds=ladder[used - 1]),
                    write=lambda: attempt(
                        Attempt.TRANSPORT_BLOCKED
                        if blocked
                        else Attempt.REJECTED_TEMPORARY
                    ),
                )
            if blocked:

                def write():
                    attempt(Attempt.TRANSPORT_BLOCKED)
                    dispose(Disposition.TRANSPORT_BLOCKED)
                    item(TRANSPORT_BLOCKED)
                    event(
                        message.application,
                        "message_transport_blocked",
                        data,
                        actor_ref=f"pending_action:{claim.id}",
                    )

                return ledger.finish(
                    claim,
                    self,
                    status=Status.HELD,
                    error="transport_blocked",
                    refund_attempt=True,
                    write=write,
                )

            def write():
                attempt(Attempt.REJECTED_TEMPORARY)
                dispose(Disposition.RETRIES_EXHAUSTED)
                item(RETRIES_EXHAUSTED)
                event(
                    message.application,
                    "message_retries_exhausted",
                    data,
                    actor_ref=f"pending_action:{claim.id}",
                )

            return ledger.finish(
                claim,
                self,
                status=Status.FAILED,
                error="retries_exhausted",
                write=write,
            )

        # unknown: the end-of-data marker was sent and no reply was observed
        return uncertain_outcome("outcome_unknown")


def earlier_exchange(application, message, action) -> bool:
    """dy7.9.15: whether an earlier send exchange of this message or action makes a first dispatch unsafe. The publishers of
    the question, the staff service reply and the welcome call this instead of asking whether any attempt exists: an
    attempt that `transport.refused_attempt` calls a definitive refusal (the provider did not accept it, nothing was filed)
    of a message that is still `active` is the retry's own history and passes; every other attempt (`sending`, `unknown`,
    accepted, a 4yz after the end-of-data marker, a hard block, filed, or any attempt of a message that is no longer
    active) is an earlier exchange."""
    rows = list(
        application.outbound_messages.filter(
            Q(approved_message=message) | Q(pending_action=action)
        ).values_list(
            "status",
            "protocol_phase_reached",
            "server_accepted_at",
            "filed_copy_state",
        )
    )
    if not rows:
        return False
    active = ApprovedMessage.objects.filter(
        pk=message.pk, disposition=Disposition.ACTIVE
    ).exists()
    return not active or any(
        not transport.refused_attempt(
            status, phase, accepted=accepted is not None, filing=filing
        )
        for status, phase, accepted, filing in rows
    )


def refusal_ladder() -> tuple:
    """The delay before each retry of one series after a definitive refusal (`CATALYST_MAIL_REFUSAL_RETRY_SECONDS`); one
    more attempt than delays is made in all."""
    return tuple(settings.CATALYST_MAIL_REFUSAL_RETRY_SECONDS)


def _refusals(message, series, before: int) -> int:
    """The refused attempts of the current series, before this attempt, from the durable rows (dy7.9.15). A staff
    resend is a new series and counts again."""
    return (
        OutboundMessage.objects.filter(
            approved_message=message,
            attempt_series=series,
            status__in=(Attempt.REJECTED_TEMPORARY, Attempt.TRANSPORT_BLOCKED),
        )
        .exclude(pk=before)
        .count()
    )


def _reconciles(message, series):
    return PendingAction.objects.filter(
        kind=RECONCILE,
        idempotency_key__startswith=f"reconcile:{message.send_ref}:{series}:",
    )


def _next_reconcile(message, series: int) -> None:
    enqueue_reconcile(message, series, _reconciles(message, series).count() + 1)


# --- reconciliation (016 A5) -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Evidence:
    """A record from an evidence source. Only origin "provider" can be admissible, and only from a source
    whose creation semantics a separately authorized provider check has verified (016 8.3)."""

    origin: str
    message_id: str
    recipient: str
    content_sha256: str
    filed_by_catalyst: bool = False  # the record carries X-Catalyst-Filed-Copy: never evidence, whatever its origin
    observed_at: object = (
        None  # the provider's internal date (aware datetime), when the source knows it
    )


def evidence_source():
    """The configured source: a class with `find(message_id)` (one message) and `within(since)` (every record
    observed since a moment, or all of them for None; the post-restore Sent read, 9kg.33)."""
    path = settings.CATALYST_SEND_EVIDENCE_SOURCE
    return import_string(path)() if path else None


def evidence_digests(message, attempts):
    from .proofs import request_for

    digests = set(attempts.values_list("rendered_sha256", flat=True)) - {""}
    if not request_for(message):
        digests.add(message.content_sha256)
    return digests


def admissible(record: Evidence, message: ApprovedMessage, digests: set) -> bool:
    return (
        record.origin == "provider"
        and not record.filed_by_catalyst
        and record.message_id == message_id(message.send_ref)
        and record.recipient == message.recipient
        and record.content_sha256 in digests
    )


def accept_by_evidence(
    message: ApprovedMessage,
    found: Evidence,
    actor_ref: str,
    send_statuses=(Status.UNCERTAIN,),
) -> bool:
    """Inside the caller's transaction: admissible evidence settles the logical message as `accepted_by_evidence`,
    finishes its send actions in `send_statuses`, schedules what follows acceptance (E1) and resolves the items
    that asked for a decision. Attempts stay `unknown`: evidence shows the message was accepted, not which
    attempt was. Returns False when the message was no longer active (nothing changed)."""
    if not ApprovedMessage.objects.filter(
        pk=message.pk, disposition=Disposition.ACTIVE
    ).update(
        disposition=Disposition.ACCEPTED_BY_EVIDENCE,
        disposition_at=Now(),
        disposition_by=actor_ref,
    ):
        return False
    PendingAction.objects.filter(
        kind__in=SEND_KINDS, input_ref=str(message.send_ref), status__in=send_statuses
    ).update(
        status=Status.DONE,
        last_error="accepted_by_evidence",
        lease_token=None,
        lease_expires_at=None,
        completed_at=Now(),
        updated_at=Now(),
    )
    schedule_after_acceptance(message)  # E1 also follows acceptance by evidence
    event(
        message.application,
        "message_accepted_by_evidence",
        {"send_ref": str(message.send_ref), "evidence_origin": found.origin},
        actor_ref=actor_ref,
    )
    for item in StaffItem.objects.filter(
        approved_message=message,
        status=StaffItem.Status.OPEN,
        reason_code__in=DECIDABLE,
    ):
        resolve_item(
            item,
            code="accepted_by_evidence",
            actor_ref=actor_ref,
            effects={"send_ref": str(message.send_ref)},
            actor_type=ApplicationEvent.ActorType.SYSTEM,
        )
    return True


class SendStaffMessage(SendMessage):
    """016 3.4: the send of a confirmed staff message. The same three phases and outcome classes as SendMessage,
    under its own kind so a pause never holds it (M5); it creates no reminder."""

    kind = SEND_STAFF
    automated = False


class ReconcileSend:
    kind = RECONCILE
    redeliverable = (
        True  # internal and idempotent: it reads evidence and sends nothing (D-27)
    )
    automated = False  # it sends nothing, so a pause never holds it: an unknown staff send stays reconcilable (2B.4)

    def lock_subject(self, claim) -> None:
        Application.objects.select_for_update(of=("self",)).filter(
            public_ref=claim.subject_id
        ).first()

    def record(self, claim, kind, data) -> None:
        event(
            Application.objects.filter(public_ref=claim.subject_id).first(),
            kind,
            data,
            actor_ref=f"pending_action:{claim.id}",
        )

    def run(self, claim) -> None:
        message = (
            ApprovedMessage.objects.select_related("application")
            .filter(send_ref=claim.input_ref)
            .first()
        )
        key = (
            PendingAction.objects.filter(pk=claim.id)
            .values_list("idempotency_key", flat=True)
            .first()
            or ""
        )
        parts = key.split(":")
        if len(parts) != 4 or not parts[2].isdigit():
            ledger.finish(
                claim, self, status=Status.FAILED, error="reconcile_key_malformed"
            )
            return
        if message is None or message.application.public_ref != claim.subject_id:
            ledger.finish(
                claim, self, status=Status.FAILED, error="approved_message_not_found"
            )
            return
        series = int(parts[2])
        unknown = OutboundMessage.objects.filter(
            approved_message=message,
            attempt_series=series,
            status__in=(Attempt.UNKNOWN, Attempt.ACCEPTED_BY_SERVER),
        )  # an acceptance of a still active message (a legacy row) is looked for like an unknown outcome
        if message.disposition != Disposition.ACTIVE or not unknown.exists():

            def no_unknown_attempt():
                # A send that ended uncertain without an unknown attempt (a defect before any exchange) is not
                # left silent: staff decide it (016 A7).
                if (
                    message.disposition == Disposition.ACTIVE
                    and PendingAction.objects.filter(
                        kind__in=SEND_KINDS,
                        input_ref=str(message.send_ref),
                        status=Status.UNCERTAIN,
                    ).exists()
                ):
                    open_item(
                        SEND_OUTCOME_UNKNOWN,
                        str(message.send_ref),
                        application=message.application,
                        approved_message=message,
                        pending_action_id=claim.id,
                    )

            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error="nothing_to_reconcile",
                write=no_unknown_attempt,
            )
            return
        digests = evidence_digests(message, unknown)
        source = evidence_source()
        unreadable = ""
        try:
            records = (
                list(source.find(message_id(message.send_ref))) if source else []
            )  # no lock is held here
        except Exception as exc:
            # 9kg.49: a source that cannot be read (the mailbox unreachable, TLS refused, the folder missing) is not
            # "no evidence": the outcome stays unknown, staff are told at once, and nothing is checked again blindly.
            unreadable = str(getattr(exc, "code", "") or type(exc).__name__.lower())[
                :64
            ]
            records = []
        found = next((r for r in records if admissible(r, message, digests)), None)
        n = _reconciles(message, series).count()
        data = {"send_ref": str(message.send_ref), "check": n, "copies": len(records)}

        def write():
            if found is not None:
                # The send's own action finished uncertain; its work is complete. Items opened earlier (the poison
                # rule opens one at once) no longer need a decision.
                accept_by_evidence(message, found, f"pending_action:{claim.id}")
            elif unreadable:
                event(
                    message.application,
                    "send_evidence_unreadable",
                    {**data, "code": unreadable},
                    actor_ref=f"pending_action:{claim.id}",
                )
                open_item(
                    SEND_OUTCOME_UNKNOWN,
                    str(message.send_ref),
                    application=message.application,
                    approved_message=message,
                    pending_action_id=claim.id,
                )
            elif n < settings.CATALYST_MAIL_RECONCILE_CHECKS:
                enqueue_reconcile(message, series, n + 1)
            else:
                # Absence is not proof of non-send (016 A5): the folder showed no admissible copy over the bounded
                # checks, which is recorded as a fact for staff; the message stays active, nothing is resent.
                event(
                    message.application,
                    "send_evidence_absent",
                    data,
                    actor_ref=f"pending_action:{claim.id}",
                )
                open_item(
                    SEND_OUTCOME_UNKNOWN,
                    str(message.send_ref),
                    application=message.application,
                    approved_message=message,
                    pending_action_id=claim.id,
                )

        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            error=f"evidence_unreadable:{unreadable}" if unreadable else "",
            write=write,
        )
