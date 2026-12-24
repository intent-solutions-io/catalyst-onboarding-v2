"""The signer's own copy of a completed agreement (bbl.26; 021 P4-D-14 under distribution "service").

With `distributionMethod: NONE` the provider mails no recipient, the completed copy included, and our redirect takes the
signer away from the page where the provider offers the download. So the service sends the copy itself:
`completion.apply_read` queues one `send_signed_copy` for each agreement it verifies as complete, and this handler mails
the signer a link to the signed PDF on the signing host, from the approved template `signed_copy_<type>` (correspondence
migration 0034; D-29).

The link holds the signer's own token, read from the provider at send time (`provider.signed_copy`). It is the
credential their signing link already carried, so it gives nobody access they did not have. The mail is built and sent in
memory: no record, event, staff item or log line of ours carries the token or the link (021 section 6). The signing host
receives it in the address the person opens, as it does with the signing link.

The rules, checked under the case's and the agreement's lock before the provider read and again with the reservation:

- the mail goes to the case's verified address; the token is the envelope's own signer's, so a person who changed their
  address after signing still gets the copy, at the new address;
- it is sent once per agreement: a reservation is committed before SMTP, and an earlier one of any series ends the action,
  sent or unknown. An unknown outcome is never repeated; it opens one staff item, and so does a refusal for good. Only a
  mail that was never offered, or that the server refused for now (`config.mail.MailNotTaken`), closes its reservation.
  It is tried again an hour later, or by the command when the attempts are used up or a person has to act first (a
  refused certificate or sign-in, or the refusing mail backend);
- it waits, with the attempt refunded, for a pause, an integrity hold, a pending address change, an identity hold, an open
  hard bounce, the operator's hold and wording that is not approved;
- it goes out only for an envelope that a fresh read shows complete, ours and signed by exactly our recipients. Any
  difference sends nothing and queues the ordinary read, which owns the integrity hold. A missing envelope ends the same
  way; that read reports it as the provider unavailable, never as an integrity hold.

Nothing waits for the copy. Its item is internal (`staff_items.INTERNAL_ONLY`), a queued copy is no pending work of the case
(`assessments.coordinator`) or of an imported one's handover (`firstgen.review`), and the capture reads it as ordinary
correspondence. Series 0 follows the completion; a later series is queued only by `catalyst_send_signed_copies`, for a copy
that never left or an agreement signed before this.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta
from email.utils import make_msgid
from importlib import import_module
from string import Template
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, connection, transaction
from django.db.models.functions import Now
from django.views.decorators.debug import sensitive_variables

from applications import notices
from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from config.mail import MailNotTaken, from_header, reply_to
from correspondence.messages import only_duplicate_key, verified_address
from correspondence.models import (
    AddressChange,
    AddressRetention,
    OutboundMessage,
    StaffItem,
)
from correspondence.rendering import first_name
from correspondence.staff_items import SIGNED_COPY_ITEM as ITEM
from correspondence.staff_items import (
    event,
    hard_bounce_open,
    identity_held,
    open_item,
    resolve_item,
)
from workflow import ledger, onboarding_guard
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_sources import SIGNED_COPY as KIND

from . import completion, provider, signing_mail
from .models import AgreementInstance

logger = logging.getLogger(__name__)
Status = PendingAction.Status
Sent = OutboundMessage.Status

TEMPLATE_PREFIX = "signed_copy_"
VARIABLES = ("display_name", "first_name", "link")  # what the sender offers a version
UNCERTAIN = "send_uncertain"
NOT_TAKEN = "mail_not_taken"
PROVIDER_COPIES = "provider_distributes"  # the provider mails its own copy
TRIAL_LINK = "https://link.invalid/"
SEED = import_module("correspondence.migrations.0034_signed_copy_templates")


def enqueue(
    instance, series: int = 0, due_in: timedelta | None = None
) -> PendingAction | None:
    """Queue one copy for `instance`. A repeat of the same series is a no-op (the key is unique)."""
    due = {} if due_in is None else {"due_at": Now() + due_in}
    try:
        with transaction.atomic():
            return PendingAction.objects.create(
                kind=KIND,
                subject_type="application",
                subject_id=instance.application.public_ref,
                input_ref=str(instance.public_id),
                idempotency_key=f"{KIND}:{instance.public_id}:{series}",
                max_attempts=settings.CATALYST_MAIL_SEND_ATTEMPTS,
                **due,
            )
    except IntegrityError as exc:
        only_duplicate_key(exc)
        return None


def native(instance) -> bool:
    """This service created the envelope (`handlers.new_key`); an adopted one keeps the first generation's key."""
    return instance.external_key.startswith("ag_")


def signed_here(instance) -> bool:
    """The completion is new: our own envelope, or an adopted one that an earlier read of ours still saw open. One that
    was complete when it was adopted was signed long ago; only the owner-run command sends its copy."""
    return native(instance) or (
        instance.observations.filter(source="read")
        .exclude(envelope_status="COMPLETED")
        .exists()
    )


def after_completion(instance) -> None:
    """Inside the transaction that verified the completion, after everything the case itself needs was queued. Under
    distribution "service" only: the provider mails its own copy otherwise."""
    if signing_mail.available() and signed_here(instance):
        enqueue(instance)


def verified(instance) -> bool:
    """The agreement is complete by a verified read, and still the one in force."""
    return bool(
        instance.issue_status == "issued"
        and instance.signing_status == "signing_complete_verified"
        and instance.envelope_id
        and instance.replaced_at is None
        and instance.cancel_requested_at is None
    )


def reservations(**match):
    """The sends that left or may have left. A `failed` one is over: the mail server certainly did not take it."""
    return OutboundMessage.objects.filter(pending_action__kind=KIND, **match).exclude(
        status=Sent.FAILED
    )


def wording(type_key: str, display_name: str, link: str) -> notices.Wording:
    """The mail for this type, or `notices.Unavailable` with a reason code. Where a draft may be shown and the test
    reset removed the row, the seeded draft itself is used, marked (as `signing_mail.wording` does). A version that
    declares the link and never places it is unavailable too: the mail goes out once, so it must carry the document."""
    key = f"{TEMPLATE_PREFIX}{type_key}"
    try:
        mail = notices.wording(key, {"display_name": display_name, "link": link})
    except notices.Unavailable as refused:
        if str(refused) != f"{key}_missing" or key not in SEED.TEMPLATES:
            raise
        subject, body, _ = SEED.TEMPLATES[key]
        text = Template(body).substitute(first_name=first_name(display_name), link=link)
        mail = notices.Wording(
            key, 1, SEED.digest(subject, body), subject, text, approved=False
        )
    if link not in mail.text or (mail.html and link not in mail.html):
        raise notices.Unavailable(f"{key}_lacks_link")
    return mail


@dataclass(frozen=True)
class Proceed:
    application_id: int
    instance_id: int
    envelope_id: str
    signer: str  # the address on the envelope: it finds the token
    recipient: str  # the verified address: it receives the mail
    display_name: str
    type_key: str
    reference: str


@dataclass(frozen=True)
class Stop:
    status: str
    reason: str  # a reason code only
    due_seconds: float = 0
    refund: bool = True  # a wait; False for a read or a send that did not succeed
    reread: bool = False  # the envelope is not what was verified: queue the read that owns that question
    not_taken: int | None = None  # the reservation of a mail the server refused


def _wait(application, instance) -> str:
    """Why the copy waits for now, or "". Each clears by itself or by a person's decision about the case."""
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        return "automation_paused"
    if completion.integrity_hold_open(instance):
        return "integrity_hold_open"
    if any(
        model.objects.filter(application=application, state="pending").exists()
        for model in (AddressChange, AddressRetention)
    ):
        return "address_changing"
    if identity_held(application):
        return "identity_held"
    if hard_bounce_open(application):
        return "hard_bounce_open"
    return ""


class SendSignedCopy:
    kind = KIND
    redeliverable = True  # a resumed handler checks its durable reservation first
    automated = True

    def lock_subject(self, claim) -> None:
        self._lock(claim)

    def _lock(self, claim):
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        instance = (
            AgreementInstance.objects.select_for_update(of=("self",))
            .select_related("agreement_type")
            .filter(public_id=claim.input_ref, application=application)
            .first()
            if application is not None
            else None
        )
        return application, instance

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            self._needs_staff(claim, application)

    def _needs_staff(self, claim, application) -> None:
        """One item per agreement. A reservation this action left behind becomes unknown: nothing will send it."""
        OutboundMessage.objects.filter(
            pending_action__kind=KIND,
            pending_action__input_ref=claim.input_ref,
            status=Sent.SENDING,
        ).update(status=Sent.UNKNOWN)
        if application is not None:
            open_item(
                ITEM,
                f"copy:{claim.input_ref}",
                application=application,
                pending_action_id=claim.id,
            )

    @sensitive_variables("path", "mail", "message")
    def run(self, claim) -> None:
        if connection.in_atomic_block:
            raise RuntimeError(
                "refusing to read the provider or send inside a transaction"
            )
        decision = self.check(claim)
        if not isinstance(decision, Proceed):
            self._stop(claim, decision)
            return
        path = self._read(claim, decision)
        if isinstance(path, Stop):
            self._stop(claim, path)
            return
        # The provider read took place outside the lock: the same checks again, then the wording and the reservation, in
        # one transaction.
        with transaction.atomic():
            current = self.check(claim)
            if isinstance(current, Proceed) and current != decision:
                current = Stop(
                    Status.QUEUED,
                    "recipient_or_agreement_changed",
                    settings.CATALYST_RELEASE_RECHECK_SECONDS,
                )
            if not isinstance(current, Proceed):
                self._stop(claim, current)
                return
            host = settings.CATALYST_AGREEMENT_SIGNING_BASE_URL.rstrip("/")
            mail = wording(decision.type_key, decision.display_name, f"{host}{path}")
            message_id = make_msgid(
                idstring=f"c{claim.attempt}",
                domain=urlsplit(settings.CATALYST_PUBLIC_BASE_URL).hostname,
            )
            message = EmailMultiAlternatives(
                subject=mail.subject_for(decision.reference),
                body=mail.display,
                to=[decision.recipient],
                from_email=from_header(),
                reply_to=reply_to(),
                headers={"Message-ID": message_id, "Auto-Submitted": "auto-generated"},
            )
            if mail.html:
                message.attach_alternative(mail.html, "text/html")
            attempt = OutboundMessage.objects.create(
                status=Sent.SENDING,
                application_id=decision.application_id,
                pending_action_id=claim.id,
                attempt_number=claim.attempt,
                template_key=mail.key,
                template_version=f"{mail.version}:{mail.sha256[:24]}",
                recipient=decision.recipient,
                message_id=message_id,
            )
        # After any other exception the mail may have left, so its outcome is unknown.
        unsent = Stop(Status.DONE, UNCERTAIN)
        try:
            sent = message.send(fail_silently=False) == 1
        except Exception as exc:
            logger.warning(
                "action %s attempt %s: signed copy send failed (%s)",
                claim.id,
                claim.attempt,
                type(exc).__name__,
            )
            sent = False
            if isinstance(exc, MailNotTaken):
                unsent = Stop(
                    Status.FAILED if claim.final or exc.hard else Status.QUEUED,
                    NOT_TAKEN,
                    settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS,
                    refund=False,
                    not_taken=attempt.pk,
                )
        if not sent:
            self._stop(claim, unsent)
            return

        def accepted():
            OutboundMessage.objects.filter(pk=attempt.pk).update(
                status=Sent.ACCEPTED, sent_at=Now()
            )
            self.record(
                claim,
                "signed_copy_sent",
                {
                    "instance": str(claim.input_ref),
                    "type": decision.type_key,
                    "attempt": claim.attempt,
                    "template_version": mail.version,
                    "template_sha256": mail.sha256,
                    "draft": mail.draft,
                },
            )
            for item in StaffItem.objects.filter(
                reason_code=ITEM,
                dedupe_key=f"copy:{claim.input_ref}",
                status=StaffItem.Status.OPEN,
            ):
                resolve_item(
                    item,
                    code="signed_copy_sent",
                    actor_ref=f"pending_action:{claim.id}",
                    actor_type=ApplicationEvent.ActorType.SYSTEM,
                )

        try:
            ledger.finish(claim, self, status=Status.DONE, write=accepted)
        except Exception as exc:
            raise ledger.LeftForRecovery from exc  # sent, not recorded: the reservation prevents a second mail

    @sensitive_variables("path")
    def _read(self, claim, decision) -> str | Stop:
        """The path of the signed document, when the envelope is still what the completion read verified."""
        try:
            env, path = provider.signed_copy(decision.envelope_id, decision.signer)
        except provider.ProviderError as exc:
            if exc.status == 404 or claim.final:
                return Stop(Status.FAILED, exc.code, reread=exc.status == 404)
            wait = settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS
            return Stop(Status.QUEUED, exc.code, wait, refund=False)
        instance = AgreementInstance.objects.select_related("template_version").get(
            pk=decision.instance_id
        )
        facts = completion.facts(
            instance,
            env.status,
            env.recipients,
            identity=completion.read_identity(instance, env),
        )
        if not (
            env.status == "COMPLETED"
            and facts["identity_match"]
            and facts["all_required_signed"]
        ):
            return Stop(Status.FAILED, "envelope_changed", reread=True)
        if env.distribution == "EMAIL":
            return Stop(Status.CANCELLED, PROVIDER_COPIES)
        return path or Stop(Status.FAILED, "signed_document_not_found")

    def check(self, claim) -> Proceed | Stop | None:
        """None when the lease is gone."""
        wait = settings.CATALYST_HARD_BOUNCE_RECHECK_SECONDS
        with transaction.atomic():
            application, instance = self._lock(claim)
            try:
                ledger.fence(claim)
            except ledger.LeaseLost:
                return None
            if instance is None:
                return Stop(Status.FAILED, "agreement_not_found")
            earlier = reservations(pending_action__input_ref=claim.input_ref)
            if earlier.filter(status__in=(Sent.SENDING, Sent.UNKNOWN)).exists():
                return Stop(Status.DONE, UNCERTAIN)
            if earlier.exists():
                return Stop(Status.DONE, "already_sent")
            if not signing_mail.available():
                return Stop(Status.CANCELLED, "distribution_not_service")
            if application.stage in TERMINAL_STAGES:
                return Stop(Status.CANCELLED, "application_closed")
            if not verified(instance):
                return Stop(Status.CANCELLED, "agreement_not_verified")
            if reason := _wait(application, instance):
                return Stop(Status.QUEUED, reason, wait)
            recipient = verified_address(application)
            signer = instance.recipients.filter(who="applicant").first()
            if not recipient or signer is None:
                return Stop(Status.FAILED, "recipient_unknown")
            type_key = instance.agreement_type.key
            try:  # before any provider read, so unapproved wording costs the provider nothing
                wording(type_key, application.display_name, TRIAL_LINK)
            except notices.Unavailable as refused:
                return Stop(
                    Status.QUEUED,
                    str(refused)[:64],
                    signing_mail.WORDING_RECHECK_SECONDS,
                )
            reason = onboarding_guard.before_dispatch(
                application, KIND, input_ref=claim.input_ref, claim=claim
            )
            if reason == onboarding_guard.INVALID:  # the operator's immediate hold
                return Stop(Status.QUEUED, "operator_hold", wait)
            if reason:
                return Stop(Status.FAILED, reason)
            return Proceed(
                application.pk,
                instance.pk,
                instance.envelope_id,
                signer.email,
                recipient,
                application.display_name,
                type_key,
                application.reference,
            )

    def _stop(self, claim, stop: Stop | None) -> None:
        if stop is None:
            logger.warning("action %s: lease lost; nothing sent", claim.id)
            return

        def close_reservation():
            if stop.not_taken is not None:
                OutboundMessage.objects.filter(pk=stop.not_taken).update(
                    status=Sent.FAILED
                )

        if stop.status == Status.QUEUED:
            ledger.finish(
                claim,
                self,
                status=stop.status,
                error=stop.reason,
                refund_attempt=stop.refund,
                due_in=timedelta(seconds=stop.due_seconds),
                write=close_reservation,
            )
            return
        uncertain = stop.reason == UNCERTAIN

        def write():
            close_reservation()
            self.record(
                claim,
                "signed_copy_uncertain" if uncertain else "signed_copy_not_sent",
                {
                    "instance": str(claim.input_ref),
                    "attempt": claim.attempt,
                    "reason": stop.reason,
                },
            )
            if stop.reread:
                completion.enqueue_read(
                    AgreementInstance.objects.select_related("application").get(
                        public_id=claim.input_ref
                    )
                )
            if uncertain or stop.status == Status.FAILED:
                application = Application.objects.filter(public_ref=claim.subject_id)
                self._needs_staff(claim, application.first())

        ledger.finish(claim, self, status=stop.status, error=stop.reason, write=write)
