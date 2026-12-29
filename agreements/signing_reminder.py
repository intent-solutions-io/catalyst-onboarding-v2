"""The signing reminder (bead bgl.7; parity inventory 034 row 34 and section 1.2 step 14). Behind the agreements
activation like every agreement action: nothing here exists until an envelope has been issued.

One more copy of the signing link mail, `CATALYST_SIGNING_REMINDER_BUSINESS_DAYS` business days (workflow.business_days)
after the envelope was issued and still unsigned, at most `CATALYST_SIGNING_REMINDER_MAX` times (the first-generation
values: five days, once). bbl.25.10: correspondence.cadence says which agreements have the shorter times. `schedule` is called in the transaction that records the envelope as issued
(agreements.handlers.DistributeAgreement); the key `remind_signing:<instance>:<n>` makes it idempotent.

`RemindSigning` (`remind_signing`, automated, redeliverable: one fenced database transaction, no provider call) locks
the application, then the instance, and reminds only if the envelope is still issued and unsigned, the application
still waits in `agreements`, agreements are not stopped and automation is not paused, the applicant recipient is still
the verified address, no hard bounce is open and it is not quiet hours. bbl.18.5: while a person owes the applicant an
answer (a reply of theirs awaits processing, or a reserved staff item is open: staff_items.person_owes_applicant) the
reminder waits as it does for a pause (queued, attempt refunded, nothing sent), with one event per hold episode. 9kg.78.9: it
waits as well while an earlier link can still leave, and until the applicant has had that link for the whole period
(signing_mail.link_wait, which the repeated link and the closing note use too). The mail itself goes through
agreements.signing_mail, the seam bead bgl.8 fills: under distribution "service" it queues the link mail once more
(`send_signing_link`, series n); under "provider" it reports `NOT_AVAILABLE` and the reminder records that the
applicant was not reminded (`signing_reminder_withheld`, one `signing_reminder_unavailable` staff item) and schedules
nothing further. Handing off a copy may schedule the next reminder. Only the mail handler's fenced acceptance
of the final copy starts the normal closing clock (bbl.25.9).

bbl.25.13: the closing note promises that a reply is enough to carry on. When a reply opens a case again that was closed
over an unsigned agreement, `after_return` records the return and runs this reminder once more, due at once, under the
next unused number. It brings the link like every other one: not before somebody has settled the reply, and not in
quiet hours. The maximum counts from there again, so one more reminder and one more closing note
(`lapse:agreement:<instance>:<number>`) follow. Whoever came back to withdraw gets no link. After `RETURNS_MAX` returns a
person decides how it goes on.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now

from applications.models import TERMINAL_STAGES, Application, Stage
from correspondence import cadence, reminders, scheduling
from correspondence.staff_items import identity_held
from correspondence.messages import verified_address
from correspondence.models import OutboundMessage
from correspondence.staff_items import event, hard_bounce_open, open_item
from workflow import business_days, ledger, onboarding_guard
from workflow.models import AutomationPause, PendingAction

from . import signing_mail
from .models import AgreementInstance

Status = PendingAction.Status
Decision = reminders.Decision
REMIND_SIGNING = scheduling.REMIND_SIGNING
UNAVAILABLE_ITEM = "signing_reminder_unavailable"
REFUSED_ITEM = "signing_reminder_refused"
FAILED_ITEM = "signing_reminder_failed"
UNSIGNED = (
    "issued",
    "not_started",
)  # (issue_status, signing_status) of an envelope the applicant has not acted on


RETURNED = "signing_return_recorded"  # one event for each return after a closing note
RETURNS_MAX = 2  # for each agreement

MOVED_ISSUE = ("cancelled", "superseded")
MOVED_SIGNING = ("signing_complete_verified", "cancelled")


def agreement_moved(instance) -> bool:
    """Whether a signing reminder for this agreement is moot: it was replaced or cancelled, or signing is complete and
    verified by a fresh read. A signing that was only observed complete, or that expired or was declined, is not moot:
    those states have their own items and decisions. Read-only; the handler's own cancellation (`decide`) is unchanged."""
    return (
        instance.replaced_at is not None
        or instance.issue_status in MOVED_ISSUE
        or instance.signing_status in MOVED_SIGNING
    )


def remind_key(instance, n: int) -> str:
    return f"{REMIND_SIGNING}:{instance.public_id}:{n}"


def returns(instance):
    """The returns to this agreement, the newest first. Each names `n`, the number of the mail that answers it."""
    return instance.application.events.filter(
        kind=RETURNED, data__instance=str(instance.public_id)
    ).order_by("-id")


def last_number(instance) -> int:
    """The highest number a signing mail may have now: the configured maximum, counted from the newest return."""
    newest = returns(instance).first()
    return settings.CATALYST_SIGNING_REMINDER_MAX + (newest.data["n"] if newest else 0)


def lapse_key(instance) -> str:
    """A key is used once only (scheduling.create_action), so the closing after a return has its own."""
    key = f"{scheduling.LAPSE}:agreement:{instance.public_id}"
    newest = returns(instance).first()
    return f"{key}:{newest.data['n']}" if newest else key


def after_return(application, message) -> None:
    """Inside the transaction in which this trusted reply opened a lapsed case again, with the application locked. A case
    of the first generation gets no later link by itself (onboarding_nda.own_provider_action), so there a person is
    asked, as after the last return."""
    instance = (
        application.agreements.filter(
            issue_status=UNSIGNED[0],
            signing_status=UNSIGNED[1],
            replaced_at=None,
            cancel_requested_at=None,
        )
        .order_by("-pk")
        .first()
    )
    if application.stage != Stage.AGREEMENTS or instance is None:
        return
    ref = str(instance.public_id)
    rows = dict(
        PendingAction.objects.filter(
            kind=REMIND_SIGNING, input_ref__startswith=f"{ref}:"
        ).values_list("input_ref", "completed_at")
    )
    if None in rows.values():
        return  # a safeguard: a reminder that still has to run brings the link, and its own times go on
    n = 1 + max((int(row.partition(":")[2]) for row in rows), default=0)
    if returns(instance).count() >= RETURNS_MAX or not onboarding_guard.v2_native(
        application
    ):
        open_item(UNAVAILABLE_ITEM, f"{ref}:{n}", application=application)
        return
    event(
        application,
        RETURNED,
        {"instance": ref, "n": n, "message": str(message.public_id)},
        actor_ref=f"inbound:{message.public_id}",
    )
    scheduling.create_action(
        REMIND_SIGNING,
        remind_key(instance, n),
        application.public_ref,
        f"{ref}:{n}",
        business_days.db_now(),
    )


def _stops(application, returned) -> bool:
    """Whether the person came back to withdraw, in that reply or by a confirmation started since, also one that was
    never used."""
    from correspondence.lifecycle import withdrawal_intent
    from correspondence.processing import strip_quotes

    if application.withdrawals.filter(created_at__gte=returned.occurred_at).exists():
        return True
    reply = application.inbound_messages.filter(
        public_id=returned.data["message"]
    ).first()
    return reply is not None and withdrawal_intent(strip_quotes(reply.derived_text))


def waiting(application) -> bool:
    """Whether a signing mail of this case is due and only waits, for example for a reply that nobody has settled. The
    staff reply page says so, because settling the reply lets it go."""
    return (
        PendingAction.objects.filter(
            kind__in=(REMIND_SIGNING, signing_mail.KIND),
            subject_id=application.public_ref,
            status=Status.QUEUED,
        )
        .filter(Q(due_at__lte=Now()) | ~Q(last_error__in=("", "signing_link_recent")))
        .exists()
    )


def schedule(instance, n: int = 1) -> bool:
    """Inside the caller's transaction: reminder `n`, due this agreement's business days on (correspondence.cadence).
    False (nothing scheduled) when reminders are off or `n` is past the maximum."""
    days = cadence.signing_reminder_days(instance)
    if days <= 0 or n > last_number(instance):
        return False
    scheduling.create_action(
        REMIND_SIGNING,
        remind_key(instance, n),
        instance.application.public_ref,
        f"{instance.public_id}:{n}",
        business_days.after(business_days.db_now(), days),
    )
    return True


def schedule_lapse(instance, *, accepted_at=None) -> bool:
    """The sole no-link exception is a return stating withdrawal."""
    days = cadence.signing_closing_days(instance)
    if days <= 0:
        return False
    scheduling.create_action(
        scheduling.LAPSE,
        lapse_key(instance),
        instance.application.public_ref,
        f"agreement:{instance.public_id}",
        business_days.after(accepted_at or business_days.db_now(), days),
    )
    return True


def _one(rows):
    """Missing and conflicting evidence both fail closed."""
    found = list(rows[:2])
    return found[0] if len(found) == 1 else None


def _timer(instance, n):
    return _one(
        PendingAction.objects.filter(
            kind=REMIND_SIGNING,
            subject_type="application",
            subject_id=instance.application.public_ref,
            input_ref=f"{instance.public_id}:{n}",
            idempotency_key=remind_key(instance, n),
            completed_at__isnull=False,
        )
    )


def _receipt(application, action, kind, match):
    actor = f"pending_action:{action.pk}"
    recorded = _one(
        application.events.filter(Q(actor_ref=actor) | Q(**match), kind=kind)
    )
    if (
        recorded
        and recorded.actor_type == "system"
        and recorded.actor_ref == actor
        and isinstance(recorded.data, dict)
    ):
        return recorded.data
    return {}


def _later_copy(instance, number):
    """Lowering the configured maximum cannot erase a later handoff, even one that failed."""
    ref = str(instance.public_id)
    actions = PendingAction.objects.filter(
        Q(kind=REMIND_SIGNING, input_ref__startswith=f"{ref}:")
        | Q(kind=signing_mail.KIND, input_ref=ref)
    )
    for kind, key in actions.values_list("kind", "idempotency_key"):
        prefix, _, suffix = key.rpartition(":")
        if prefix != f"{kind}:{ref}" or not suffix.isdecimal() or int(suffix) > number:
            return True
    return instance.application.events.filter(
        Q(
            kind__in=("signing_reminder_queued", "signing_reminder_withheld"),
            data__n__gt=number,
        )
        | Q(kind="agreement_link_sent", data__series__gt=number),
        data__instance=ref,
    ).exists()


def _accepted_copy(instance, n, *, action_id=None):
    """Prove the final native handoff and acceptance, including for an already queued closing."""
    if n < 1 or _later_copy(instance, n):
        return None
    app, ref = instance.application, str(instance.public_id)
    timer = _timer(instance, n)
    key = signing_mail.action_key(instance, n)
    if not timer or timer.status != Status.DONE:
        return None
    queued = _receipt(
        app, timer, "signing_reminder_queued", {"data__instance": ref, "data__n": n}
    )
    if type(queued.get("n")) is not int or queued != {
        "instance": ref,
        "n": n,
        "send_ref": key,
    }:
        return None
    link = PendingAction.objects.filter(
        kind=signing_mail.KIND,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=ref,
        idempotency_key=key,
        status=Status.DONE,
        completed_at__isnull=False,
    ).first()
    if not link or (action_id is not None and link.pk != action_id):
        return None
    mail = _one(OutboundMessage.objects.filter(pending_action=link))
    success = _receipt(
        app, link, "agreement_link_sent", {"data__instance": ref, "data__series": n}
    )
    kind = instance.agreement_type.key
    digest = success.get("template_sha256")
    if (
        not mail
        or mail.application_id != app.pk
        or mail.status != OutboundMessage.Status.ACCEPTED
        or not mail.sent_at
        or not mail.message_id
        or mail.approved_message_id is not None
        or mail.recipient != verified_address(app)
        or mail.template_key != signing_mail.template_key(kind)
        or not isinstance(digest, str)
        or len(digest) != 64
        or mail.template_version != f"{success.get('template_version')}:{digest[:24]}"
        or success.get("instance") != ref
        or success.get("type") != kind
        or type(success.get("series")) is not int
        or success["series"] != n
        or type(success.get("attempt")) is not int
        or not (success["attempt"] == mail.attempt_number == link.attempts > 0)
    ):
        return None
    # A reply during delivery counts even if the receiving transaction committed
    # before the SMTP result could be recorded.
    return mail.sent_at, timer.completed_at


def after_acceptance(instance_id, series, claim):
    """Within the fenced finish, after recording both acceptance and the send event."""
    instance = AgreementInstance.objects.select_related(
        "application", "agreement_type"
    ).get(pk=instance_id)
    if (
        instance.application.stage != Stage.AGREEMENTS
        or (instance.issue_status, instance.signing_status) != UNSIGNED
        or instance.replaced_at
        or instance.cancel_requested_at
        or series != last_number(instance)
        or cadence.signing_closing_days(instance) <= 0
    ):
        return
    proof = _accepted_copy(instance, series, action_id=claim.id)
    if proof:
        schedule_lapse(instance, accepted_at=proof[0])
    elif _timer(instance, series):
        open_item(
            UNAVAILABLE_ITEM,
            f"{instance.public_id}:{series}",
            application=instance.application,
            pending_action_id=claim.id,
        )


def closing_evidence(instance, closing):
    """Return the closing anchor and the start of reply observation, or no proof."""
    if closing.subject_type != "application" or closing.idempotency_key != lapse_key(
        instance
    ):
        return None
    returned = returns(instance).first()
    if returned:
        number = returned.data["n"]
        timer = _timer(instance, number)
        if (
            returned.actor_type == "system"
            and returned.actor_ref == f"inbound:{returned.data.get('message')}"
            and timer
            and timer.status == Status.CANCELLED
            and timer.last_error == "withdrawal_stated"
            and not _later_copy(instance, number)
            and not PendingAction.objects.filter(
                idempotency_key=signing_mail.action_key(instance, number)
            ).exists()
        ):
            return timer.completed_at, timer.completed_at
    else:
        from firstgen.signing_cadence import transferred_closing

        anchor = transferred_closing(instance, closing.pk)
        if anchor and not _later_copy(instance, 0):
            return anchor, anchor
    return _accepted_copy(instance, last_number(instance))


def stopped(application) -> bool:
    from .completion import (
        stopped as agreements_stopped,
    )  # completion builds on handlers; imported here only

    return agreements_stopped(application)


class RemindSigning:
    kind = REMIND_SIGNING
    automated = True
    redeliverable = (
        True  # one fenced transaction: the seam writes rows, never a provider
    )

    def _instance_ref(self, claim) -> str:
        return claim.input_ref.split(":", 1)[0]

    def lock_subject(self, claim) -> None:
        """Application, then the instance (021 section 4)."""
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        if application is not None:
            AgreementInstance.objects.select_for_update(of=("self",)).filter(
                public_id=self._instance_ref(claim), application=application
            ).first()

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            open_item(
                FAILED_ITEM,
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

    def decide(self, claim) -> Decision:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        ref, _, n = claim.input_ref.partition(":")
        instance = (
            AgreementInstance.objects.select_related("application")
            .filter(public_id=ref, application=application)
            .first()
            if application
            else None
        )
        if application is None or instance is None:
            return Decision(Status.FAILED, "agreement_not_found")
        if not n.isdigit() or int(n) > last_number(instance):
            return Decision(Status.CANCELLED, "beyond_maximum")
        if application.stage in TERMINAL_STAGES:
            return Decision(Status.CANCELLED, "application_closed")
        if (
            instance.issue_status,
            instance.signing_status,
        ) != UNSIGNED or instance.replaced_at:
            return Decision(
                Status.CANCELLED, "agreement_moved"
            )  # signed, declined, cancelled or replaced: no reminder
        if application.stage != Stage.AGREEMENTS:
            return Decision(
                Status.CANCELLED, "stage_moved"
            )  # a lapsed application is the lapse's to reopen
        returned = returns(instance).filter(data__n=int(n)).first()
        if returned and _stops(application, returned):
            # No new link. The closing keeps its date, in case the withdrawal is never confirmed.
            return Decision(
                Status.CANCELLED,
                "withdrawal_stated",
                write=lambda: schedule_lapse(instance),
            )
        if (
            stopped(application)
            or AutomationPause.objects.filter(
                subject_type="application", subject_id=application.public_ref
            ).exists()
        ):
            return Decision(
                Status.QUEUED,
                "automation_paused",
                refund=True,
                due_in=timedelta(seconds=settings.CATALYST_WORKER_POLL_SECONDS),
            )
        owed = reminders.owed_hold(
            claim, application
        )  # bbl.18.5 (004 J-08): a person's answer comes first
        if owed is not None:
            return owed
        early = signing_mail.link_wait(
            claim,
            instance.public_id,
            cadence.signing_reminder_days(instance),
            before=int(n),
        )
        if early is not None:
            reason, delay = early
            return Decision(Status.QUEUED, reason, refund=True, due_in=delay)
        from .handlers import onboarding_problem

        reason = onboarding_problem(
            application,
            self.kind,
            instance.agreement_type.key,
            input_ref=str(instance.public_id),
            claim=claim,
            undispatched=True,
        )
        if reason:
            return Decision(Status.HELD, reason)
        now = reminders.db_now()
        quiet = reminders.quiet_until(now)
        if quiet is not None:
            return Decision(
                Status.QUEUED, "quiet_hours", due_in=quiet - now, refund=True
            )
        applicant = instance.recipients.filter(who="applicant").first()
        if applicant is None or applicant.email != verified_address(application):
            return Decision(
                Status.QUEUED,
                "recipient_not_verified_address",
                refund=True,
                due_in=timedelta(
                    seconds=settings.CATALYST_REMINDER_STALE_RETRY_SECONDS
                ),
                write=lambda: open_item(
                    REFUSED_ITEM,
                    claim.input_ref,
                    application=application,
                    pending_action_id=claim.id,
                ),
            )
        if identity_held(application):
            return Decision(
                Status.QUEUED,
                "identity_held",
                refund=True,
                due_in=timedelta(seconds=settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS),
            )
        if hard_bounce_open(application):
            return Decision(
                Status.QUEUED,
                "hard_bounce_open",
                refund=True,
                due_in=timedelta(seconds=settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS),
            )
        actor = f"pending_action:{claim.id}"
        number = int(n)

        def write():
            outcome = signing_mail.resend_link(
                instance, actor_ref=actor, series=number
            )  # bgl.8: series n of the link
            data = {"instance": str(instance.public_id), "n": number}
            if outcome == signing_mail.NOT_AVAILABLE:
                open_item(
                    UNAVAILABLE_ITEM,
                    claim.input_ref,
                    application=application,
                    pending_action_id=claim.id,
                )
                event(
                    application,
                    "signing_reminder_withheld",
                    {**data, "reason": outcome},
                    actor_ref=actor,
                )
                return
            event(
                application,
                "signing_reminder_queued",
                {**data, "send_ref": outcome},
                actor_ref=actor,
            )
            schedule(instance, number + 1)

        return Decision(Status.DONE, write=write)
