"""The "send verification" handler (005 S1.2 Send, S1.4; D-20, D-24): queued intake work becomes one
verification invitation sent through the configured mail backend and one recorded outcome.

Order of work for one claim:
1. Eligibility check, one short transaction, locking the application then the challenge (intake's order):
   the claim still holds the lease; the subject is an application that exists; the input names a challenge
   of that application whose idempotency key matches the action; automation is not paused; the challenge
   is unused, not superseded and unexpired by the database clock; and the application is open with contact
   not yet verified. The recipient is the challenge's address at issue. The transaction then commits, so
   no row lock is held while sending.
2. Send through Django's mail backend (a local sink in every allowed environment; production is not one yet;
   config.guards). A backend error or a send count other than one is a failed attempt, never a success.
3. Result through `ledger.finish`: completion, the OutboundMessage for this attempt and the history event
   in one transaction fenced by the lease token.

Outcomes that send nothing: a superseded, used or expired challenge, or contact already verified, ends
`cancelled` (terminal, not retried) with an event. A missing or mismatched subject, input or key ends
`failed` (terminal, not retried), logged with a reason code and kept for staff. A pause found at the check
puts the action back in the queue without counting the attempt; the claim query skips it while paused.

Boundary, stated rather than hidden: the check is the last word before sending. A repeat submission,
pause or confirmation that commits after the check, or a lease lost while the message is in flight, cannot
recall it; a stale worker's result is then discarded by the fence, and the confirmation step (S1-T6)
independently rejects any challenge that is no longer valid. A committed reservation prevents another dispatch of the same
challenge after an interrupted exchange. Provider acceptance and recipient inbox delivery are distinct.

bgl.5: in "verification" receipt mode (applications.notices.receipt_mode) the mail is the receipt with the link
(`intake_receipt_confirm`, correspondence.receipt), recorded under that template key; every template version may ask
for the application's reference on its subject (`subject_reference`), appended here.

The expiry of the only link (9kg.66, 029 appendix B GAP 1): `verification_expiry_sweep`, a recurring action like the
session clean-up, opens one `verification_expired` staff item for each open, unverified application whose active
challenge has expired by the database clock, once per challenge; the staff resend resolves it. It changes nothing on
the S1 path: no extra action is queued by intake or by a send.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from email.utils import make_msgid
from importlib import import_module
from string import Template
from urllib.parse import urlsplit
from uuid import UUID

from django.conf import settings
from django.core.mail import EmailMessage, EmailMultiAlternatives  # noqa: F401 (EmailMessage: its send is the one tests patch)
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.db.models.functions import Now

from applications import notices
from applications.links import verification_link
from applications.models import (
    OPEN_STAGES,
    Application,
    ApplicationEvent,
    ContactChallenge,
)
from applications.services import SEND_VERIFICATION, send_verification_key
from config.mail import from_header, reply_to
from workflow import ledger
from workflow.models import AutomationPause, PendingAction

from . import intake_dispatch
from .models import OutboundMessage

logger = logging.getLogger(__name__)
Status = PendingAction.Status

# 9kg.66: the recurring sweep and the staff item it opens.
EXPIRY_SWEEP = "verification_expiry_sweep"
EXPIRY_SWEEP_SUBJECT = ("system", uuid.UUID("00000000-0000-0000-0000-00000000cccc"))
EXPIRED_ITEM = "verification_expired"
EXPIRY_SWEEP_BATCH = (
    200  # per pass, oldest expiry first; the rest wait for the next pass
)

# 9kg.80: the wording is the `verification_invitation` message template (migration 0020), approved by the owner on
# the template screen and rendered through applications.notices with the link as its one variable. A live environment
# sends only an approved, non-synthetic version; with none it returns the action to the queue under the reason code and
# looks again after WORDING_RECHECK_SECONDS (intake is withheld meanwhile, applications.views). The outbound row records
# the version and a digest prefix (`<version>:<24 hex>`, the column holds 32), the `verification_sent` event the full
# digest. Where a draft may be shown and the test reset removed the row, the seeded draft itself is used, marked.
TEMPLATE_KEY = notices.VERIFICATION
SEED = import_module("correspondence.migrations.0020_verification_template")
SUBJECT = SEED.SUBJECT
WORDING_RECHECK_SECONDS = 3600


def wording(link: str, display_name: str = "") -> notices.Wording:
    """The verification mail for this link, or `notices.Unavailable` with a reason code. The applicant's name is offered
    for a greeting (the display name or its first word, whichever the version declares; parity integration)."""
    try:
        return notices.wording(
            TEMPLATE_KEY, {"link": link, "display_name": display_name}
        )
    except notices.Unavailable as refused:
        if (
            str(refused) != f"{TEMPLATE_KEY}_missing"
        ):  # raised only where a draft may be shown
            raise
    return notices.Wording(
        TEMPLATE_KEY,
        1,
        SEED.digest(SEED.SUBJECT, SEED.BODY),
        SEED.SUBJECT,
        Template(SEED.BODY).substitute(link=link),
        approved=False,
    )


class SendCountMismatch(Exception):
    pass


def mail_for(application_id: int, link: str) -> notices.Wording:
    """bgl.5: the verification mail for this application and link: the receipt with the link (`intake_receipt_confirm`,
    correspondence.receipt) in "verification" receipt mode, else the `verification_invitation` mail."""
    if notices.verification_template() == notices.RECEIPT_CONFIRM:
        from . import receipt

        return receipt.wording(
            notices.RECEIPT_CONFIRM,
            {**receipt.values_for(application_id), "link": link},
        )
    name = (
        Application.objects.filter(pk=application_id)
        .values_list("display_name", flat=True)
        .first()
    )
    return wording(link, name or "")


@dataclass(frozen=True)
class Proceed:
    application_id: int
    recipient: str
    challenge_public_id: UUID
    reference: str = ""  # bgl.5: appended to the subject when the version asks for it


@dataclass(frozen=True)
class Stop:
    status: str
    reason: str  # a reason code: no address, token or database text
    due_seconds: float | None = None  # for a deferral (QUEUED): when to look again


def _after_send(claim) -> None:
    """Test seam (TEST-S1-07): called after the sink accepted the message, before the result is recorded."""


class SendVerification:
    kind = SEND_VERIFICATION
    redeliverable = False
    may_have_dispatched = staticmethod(intake_dispatch.may_have_dispatched)
    automated = True

    # --- ledger interface -------------------------------------------------------------------------------

    def lock_subject(self, claim) -> None:
        if claim.subject_type == "application":
            Application.objects.select_for_update(of=("self",)).filter(
                public_ref=claim.subject_id
            ).first()

    def record(self, claim, kind, data) -> None:
        """A history event on the subject application, if there is one. Never a token, link or address."""
        if claim.subject_type != "application":
            return
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        if application is not None:
            ApplicationEvent.objects.create(
                application=application,
                kind=kind,
                actor_type=ApplicationEvent.ActorType.SYSTEM,
                actor_ref=f"pending_action:{claim.id}",
                data=data,
            )

    def run(self, claim) -> None:
        if connection.in_atomic_block:
            raise RuntimeError("refusing to send inside a transaction")
        with transaction.atomic():
            decision = self.check(claim)
            if (
                decision is None
            ):  # the lease is already gone: another worker owns the action
                logger.warning(
                    "action %s attempt %s: lease lost before sending; nothing sent",
                    claim.id,
                    claim.attempt,
                )
                return
            if isinstance(decision, Stop):
                self._stop(claim, decision)
                return
            try:
                mail = mail_for(
                    decision.application_id,
                    verification_link(decision.challenge_public_id),
                )
            except notices.Unavailable as refused:  # 9kg.80: no approvable wording here; wait for the owner's approval
                self._stop(
                    claim, Stop(Status.QUEUED, str(refused), WORDING_RECHECK_SECONDS)
                )
                return
            message_id = make_msgid(
                idstring=f"a{claim.attempt}",
                domain=urlsplit(settings.CATALYST_PUBLIC_BASE_URL).hostname,
            )
            # bgl.11: multipart/alternative (text, then HTML) when the approved version has an HTML part; with no
            # alternative attached, EmailMultiAlternatives sends the same single text/plain part EmailMessage did.
            message = EmailMultiAlternatives(
                subject=mail.subject_for(decision.reference),
                body=mail.display,
                from_email=from_header(),  # bgl.6: the configured sender's name and Reply-To (config.mail)
                to=[decision.recipient],
                reply_to=reply_to(),
                headers={"Message-ID": message_id},
            )
            if mail.html:
                message.attach_alternative(mail.html, "text/html")
            outbound = dict(
                application_id=decision.application_id,
                pending_action_id=claim.id,
                attempt_number=claim.attempt,
                template_key=mail.key,
                template_version=f"{mail.version}:{mail.sha256[:24]}",
                recipient=decision.recipient,
                message_id=message_id,
            )
            ledger.fence(claim)
            attempt = OutboundMessage.objects.create(
                status=OutboundMessage.Status.SENDING, **outbound
            )
        try:
            sent = message.send(fail_silently=False)
            if sent != 1:
                raise SendCountMismatch(f"sent {sent}")
        except Exception as exc:
            error = type(exc).__name__
            logger.warning(
                "action %s attempt %s: send failed (%s)", claim.id, claim.attempt, error
            )

            # The Django backend has no reliable protocol phase for an exception or
            # an unexpected return count. The committed reservation stays accountable.
            ledger.finish(
                claim,
                self,
                status=Status.UNCERTAIN,
                error=intake_dispatch.UNCERTAIN,
                write=lambda: intake_dispatch.mark_uncertain(claim, self),
            )
            return
        _after_send(claim)

        def write_success():
            intake_dispatch.record_acceptance(attempt)
            sent_data = {
                "attempt": claim.attempt,
                "template_version": mail.version,
                "template_sha256": mail.sha256,
                "draft": mail.draft,
            }
            if mail.key != TEMPLATE_KEY:  # bgl.5: the receipt was the verification mail
                sent_data["template_key"] = mail.key
            self.record(claim, "verification_sent", sent_data)
            settle_replaced_resends(
                decision.application_id, decision.challenge_public_id, claim.id
            )

        try:
            recorded = ledger.finish(
                claim, self, status=Status.DONE, write=write_success
            )
        except Exception as exc:
            # The sink has the message; recording failed. Never report that as a failed send: leave the
            # action running for lease recovery, which observes the committed reservation.
            raise ledger.LeftForRecovery from exc
        if not recorded:
            logger.warning(
                "action %s attempt %s: sent, but a newer claim owns the action",
                claim.id,
                claim.attempt,
            )

    # --- the eligibility check ----------------------------------------------------------------------------

    def check(self, claim) -> Proceed | Stop | None:
        refuse = lambda reason: Stop(Status.FAILED, reason)  # noqa: E731
        skip = lambda reason: Stop(Status.CANCELLED, reason)  # noqa: E731
        with transaction.atomic():
            if claim.subject_type != "application":
                return refuse("subject is not an application")
            try:
                challenge_id = UUID(claim.input_ref)
            except ValueError:
                return refuse("input is not a challenge reference")
            application = (
                Application.objects.select_for_update(of=("self",))
                .filter(public_ref=claim.subject_id)
                .first()
            )
            if application is None:
                return refuse("subject application not found")
            challenge = (
                ContactChallenge.objects.select_for_update(of=("self",))
                .filter(public_id=challenge_id)
                .annotate(unexpired=Q(expires_at__gt=Now()))
                .first()
            )
            if challenge is None or challenge.application_id != application.pk:
                return refuse("challenge does not belong to the subject application")
            action = (
                PendingAction.objects.filter(
                    pk=claim.id, status=Status.RUNNING, lease_token=claim.lease_token
                )
                .values_list("idempotency_key", flat=True)
                .first()
            )
            if action is None:
                return None
            if action != send_verification_key(challenge.public_id):
                return refuse("idempotency key does not match the challenge")
            previous = intake_dispatch.previous_result(
                claim,
                application,
                challenge.email_at_issue,
                (TEMPLATE_KEY, notices.RECEIPT_CONFIRM),
                "verification_sent",
            )
            if previous is not None:
                return Stop(*previous)
            if AutomationPause.objects.filter(
                subject_type="application", subject_id=application.public_ref
            ).exists():
                return Stop(Status.QUEUED, "automation paused")
            if challenge.used_at is not None:
                return skip("challenge already used")
            if challenge.superseded_at is not None:
                return skip("challenge superseded")
            if not challenge.unexpired:
                return skip("challenge expired")
            if (
                application.contact_verified_at is not None
                or application.stage not in OPEN_STAGES
            ):
                return skip("contact already verified or application closed")
            from accounts.principals import delegated
            from .staff_actions import VERIFICATION_RESENT

            resends = application.events.filter(
                kind=VERIFICATION_RESENT, actor_type=ApplicationEvent.ActorType.AGENT
            )
            # Older agent receipts lack an action reference. A receipt before this
            # challenge was created cannot have authorized this send.
            agent_resend = resends.filter(
                data__pending_action_id=claim.id
            ).exists() or (
                resends.exclude(data__has_key="pending_action_id")
                .filter(occurred_at__gte=challenge.created_at)
                .exists()
            )
            if agent_resend and not delegated("resend_verification"):
                return skip("verification resend delegation unavailable")
            from .staff_items import hard_bounce_open

            if hard_bounce_open(
                application
            ):  # every send path, S1 verification included (9kg.3)
                return Stop(
                    Status.QUEUED,
                    "hard bounce open",
                    settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS,
                )
            from workflow import onboarding_guard

            problem = onboarding_guard.before_dispatch(
                application, self.kind, input_ref=claim.input_ref, claim=claim
            )
            if problem:
                return Stop(Status.HELD, problem)
            return Proceed(
                application.pk,
                challenge.email_at_issue,
                challenge.public_id,
                application.reference,
            )

    def _stop(self, claim, decision: Stop) -> None:
        if decision.status in (Status.DONE, Status.UNCERTAIN):
            reconcile = (
                (lambda: intake_dispatch.mark_uncertain(claim, self))
                if decision.status == Status.UNCERTAIN
                else None
            )
            ledger.finish(
                claim,
                self,
                status=decision.status,
                error=decision.reason,
                write=reconcile,
            )
            return
        if decision.status == Status.QUEUED:
            logger.info(
                "action %s: %s; returned to the queue", claim.id, decision.reason
            )
            due = (
                None
                if decision.due_seconds is None
                else timedelta(seconds=decision.due_seconds)
            )
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED,
                error=decision.reason,
                refund_attempt=True,
                due_in=due,
            )
            return
        event = (
            "verification_send_refused"
            if decision.status == Status.FAILED
            else "verification_send_skipped"
        )

        def record_stop():
            self.record(
                claim, event, {"attempt": claim.attempt, "reason": decision.reason}
            )
            if decision.reason == "verification resend delegation unavailable":
                from .staff_items import open_item

                if not ContactChallenge.objects.filter(
                    application__public_ref=claim.subject_id,
                    application__stage__in=OPEN_STAGES,
                    application__contact_verified_at__isnull=True,
                    public_id=claim.input_ref,
                    superseded_at__isnull=True,
                    used_at__isnull=True,
                    expires_at__gt=Now(),
                ).exists():
                    return
                open_item(
                    "agent_operational_blocker",
                    f"verification:{claim.input_ref}",
                    application=Application.objects.get(public_ref=claim.subject_id),
                    pending_action_id=claim.id,
                )

        if ledger.finish(
            claim,
            self,
            status=decision.status,
            error=decision.reason,
            write=record_stop,
        ):
            if decision.status == Status.FAILED:
                logger.warning(
                    "action %s refused: %s; nothing sent", claim.id, decision.reason
                )
            else:
                logger.info("action %s: %s; nothing sent", claim.id, decision.reason)


# --- 9kg.66: the expiry of the only link -------------------------------------------------------------------------


def settle_replaced_resends(application_id, delivered_challenge, delivered_action_id):
    """Close only superseded agent-send blockers once the replacement's delivery is recorded."""
    from django.db.models import CharField, Value
    from django.db.models.functions import Cast, Concat
    from .models import StaffItem
    from .staff_items import resolve_item

    if not ContactChallenge.objects.filter(
        application_id=application_id,
        public_id=delivered_challenge,
        superseded_at__isnull=True,
    ).exists():
        return
    previous = (
        ContactChallenge.objects.filter(
            application_id=application_id, superseded_at__isnull=False
        )
        .annotate(
            item_key=Concat(Value("verification:"), Cast("public_id", CharField()))
        )
        .values("item_key")
    )
    for item in StaffItem.objects.select_for_update().filter(
        application_id=application_id,
        status=StaffItem.Status.OPEN,
        reason_code="agent_operational_blocker",
        dedupe_key__in=previous,
    ):
        resolve_item(
            item,
            code=SUPERSEDED,
            actor_ref="system:verification_send",
            actor_type=ApplicationEvent.ActorType.SYSTEM,
            effects={
                "reason": item.reason_code,
                "replacement_action_id": delivered_action_id,
            },
        )


def expired_item_key(challenge_public_id) -> str:
    return f"challenge:{challenge_public_id}"


def _expired_active():
    """Active challenges (unused, not superseded) that have expired by the database clock, of open applications whose
    contact is unverified: the applicant holds no working link. There is at most one active challenge per application
    (issuance supersedes the previous one), so this is the application's last link."""
    return ContactChallenge.objects.filter(
        used_at__isnull=True,
        superseded_at__isnull=True,
        expires_at__lte=Now(),
        application__contact_verified_at__isnull=True,
        application__stage__in=OPEN_STAGES,
    )


SUPERSEDED = "verification_superseded"


def close_moot_items() -> int:
    """Review of PR #97: an open `verification_expired` item whose application has since been verified or has left the
    open stages has nothing left to do; it is resolved by the system (code `verification_superseded`), with the
    application locked. Returns the number resolved."""
    from .models import StaffItem
    from .staff_items import resolve_item

    moot = (
        StaffItem.objects.filter(
            Q(reason_code=EXPIRED_ITEM)
            | Q(
                reason_code="agent_operational_blocker",
                dedupe_key__startswith="verification:",
            ),
            status=StaffItem.Status.OPEN,
        )
        .filter(
            Q(application__contact_verified_at__isnull=False)
            | ~Q(application__stage__in=OPEN_STAGES)
        )
        .values_list("pk", "application_id")
    )
    closed = 0
    for item_id, application_id in list(moot):
        with transaction.atomic():
            application = Application.objects.select_for_update(of=("self",)).get(
                pk=application_id
            )
            item = StaffItem.objects.select_for_update(of=("self",)).get(pk=item_id)
            if item.status != StaffItem.Status.OPEN or (
                application.contact_verified_at is None
                and application.stage in OPEN_STAGES
            ):
                continue
            reason = (
                "contact_verified"
                if application.contact_verified_at is not None
                else "application_closed"
            )
            if resolve_item(
                item,
                code=SUPERSEDED,
                actor_ref=f"system:{EXPIRY_SWEEP}",
                effects={"reason": item.reason_code, "because": reason},
                actor_type=ApplicationEvent.ActorType.SYSTEM,
            ):
                closed += 1
    return closed


def open_expired_link_items(limit: int = EXPIRY_SWEEP_BATCH) -> int:
    """First close the items that became moot (`close_moot_items`); then open one `verification_expired` item per
    expired active challenge, re-checked with the application locked (the lock order of intake and confirmation). Once
    per challenge: an item for it, open or resolved, is never opened again, so a re-run, a redelivered sweep or an
    acknowledged item adds nothing. Returns the number opened."""
    from .models import StaffItem
    from .staff_items import open_item

    close_moot_items()

    seen = set(
        StaffItem.objects.filter(reason_code=EXPIRED_ITEM).values_list(
            "dedupe_key", flat=True
        )
    )
    candidates = [
        (c.application_id, c.public_id)
        for c in _expired_active().order_by("expires_at", "id")
        if expired_item_key(c.public_id) not in seen
    ][:limit]
    opened = 0
    for application_id, challenge_id in candidates:
        with transaction.atomic():
            application = (
                Application.objects.select_for_update(of=("self",))
                .filter(pk=application_id)
                .first()
            )
            key = expired_item_key(challenge_id)
            if (
                application is None
                or not _expired_active()
                .filter(public_id=challenge_id, application=application)
                .exists()
                or StaffItem.objects.filter(
                    reason_code=EXPIRED_ITEM, dedupe_key=key
                ).exists()
            ):
                continue  # confirmed, reissued or closed meanwhile, or another sweep opened it
            from .lifecycle import try_resend

            if try_resend(application) is not None:
                continue  # 039 slice E: the agent sent a new link; no item while a resend is left
            open_item(EXPIRED_ITEM, key, application=application)
            opened += 1
    return opened


def schedule_expiry_sweep(n: int | None = None, delay: float = 0.0) -> bool:
    """Queue the next sweep unless one is already queued or running; True when it queued one. Idempotent: the
    deployment runs it after migrate (`manage.py schedule_verification_sweep`), and each pass queues its successor."""
    active = PendingAction.objects.filter(
        kind=EXPIRY_SWEEP, status__in=(Status.QUEUED, Status.RUNNING)
    )
    if n is None and active.exists():
        return False
    n = (
        n
        if n is not None
        else PendingAction.objects.filter(kind=EXPIRY_SWEEP).count() + 1
    )
    try:
        with transaction.atomic():
            PendingAction.objects.create(
                kind=EXPIRY_SWEEP,
                subject_type=EXPIRY_SWEEP_SUBJECT[0],
                subject_id=EXPIRY_SWEEP_SUBJECT[1],
                input_ref="",
                idempotency_key=f"{EXPIRY_SWEEP}:{n}",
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


class SweepExpiredVerification:
    """9kg.66 (`verification_expiry_sweep`): every CATALYST_VERIFICATION_SWEEP_SECONDS, open the expired-link items and
    queue the next pass. It sends nothing; it opens staff items only, so it is not automation and an application's
    pause does not hold it (the item tells staff about a paused case too); the restore hold stops it like everything."""

    kind = EXPIRY_SWEEP
    redeliverable = (
        True  # internal and idempotent: a repeat finds the items it already opened
    )
    automated = False

    def lock_subject(self, claim) -> None:
        pass

    def record(self, claim, kind, data) -> None:
        """The chain survives a final failure: the next sweep is queued anyway."""
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            schedule_expiry_sweep(
                _sweep_number(claim) + 1, settings.CATALYST_VERIFICATION_SWEEP_SECONDS
            )

    def run(self, claim) -> None:
        from .address_change import (
            expire_due,
        )  # 039 slice G: unconfirmed address changes become Tier 3
        from . import address_retention

        expire_due()
        address_retention.expire_due()
        opened = open_expired_link_items()
        if opened:
            logger.info("verification expiry sweep: %s staff item(s) opened", opened)
        from .lifecycle import close_inactive, close_unverified

        closed = (
            close_unverified() + close_inactive()
        )  # 039 slice E; each gated on the authority matrix
        if closed:
            logger.info(
                "verification expiry sweep: %s application(s) closed administratively",
                closed,
            )
        n = _sweep_number(claim)
        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            write=lambda: schedule_expiry_sweep(
                n + 1, settings.CATALYST_VERIFICATION_SWEEP_SECONDS
            ),
        )
