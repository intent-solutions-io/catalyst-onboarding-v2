"""dy7.11.3 (023 section 18): an active member who lost the company mailbox password chooses a new one alone. Owner
approval to build, 2026-12-24; its release and every text a member sees are separate owner acts.

The web process holds the custody wrapping key and not the mail host key; only the worker holds the mail host key and
the mail password. So the web process can neither send the link nor set a password:

- `request_reset` (the public page): for an active member it records a reset and queues `member_reset_send`. It answers
  nothing: the page is the same whatever happened.
- `SendReset` (`member_reset_send`, automated, never redelivered): mints the token, commits `send_unknown`, sends the
  link to the member's proven private address (`recovery_address`) and stores only the token's SHA-256. An older link
  keeps working until the newer mail was accepted.
- `choose` (the link's POST): seals the password for the worker (`reveal.seal_handover`), commits `chosen` and queues
  `member_reset_set`.
- `SetPassword` (`member_reset_set`, never redelivered): commits `setting` with the sealed value destroyed in the same
  statement, so no later run can repeat the change, then calls the mail host and proves the login.

Every check is made again at each step (`reset_problem` and the onboarding guard's `member_password_reset`). The
agreements' `prerequisites` are deliberately not asked: a reset gives back access the member already has, it grants
nothing new. A reset is not a credential series: it never touches `CredentialSetup`, a stage, an activation or a welcome.

States: `pending`, `send_unknown`, `sent`, `chosen`, `setting`, then `done`, `set_unknown`, `failed` or `superseded`
(final). Every way a row ends goes through `settle`, which destroys the sealed value in the same statement. Lock order:
the application, the request, the reset rows, then the pending action.
"""

import hmac
import logging
import secrets
from datetime import timedelta
from email.utils import make_msgid
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.password_validation import (
    CommonPasswordValidator,
    NumericPasswordValidator,
)
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import F, Q
from django.db.models.functions import Now
from django.views.decorators.debug import sensitive_variables

from agreements.completion import stopped
from applications.models import Application, ApplicationEvent, Stage
from config import authority
from config.mail import from_header, reply_to
from correspondence.messages import verified_address
from correspondence.models import AddressChange, AddressRetention, StaffItem
from correspondence.rendering import first_name
from correspondence.staff_items import (
    event,
    hard_bounce_open,
    identity_held,
    open_item,
    resolve_item,
)
from firstgen.mailboxes import (
    ownership_unreviewed,
    settled_absent,
    signed_address,
    transferred,
)
from workflow import ledger, onboarding_guard
from workflow.models import PendingAction

from . import adapter, closure, core, credentials, mxroute, reveal
from .handlers import _Action
from .models import MemberReset, ProvisioningRequest, WithdrawalConfirmation

logger = logging.getLogger(__name__)
Status = PendingAction.Status

SEND = "member_reset_send"
SET = "member_reset_set"
EFFECT = "member_password_reset"  # the onboarding guard's name (an EXEMPT effect)
AUTHORITY = "reset_member_password"  # config.authority
ITEM = "member_reset_needs_staff"
ACTOR = "member"  # the public page and the link: nobody is signed in
# The states a case closure or a restore ends; `setting` is separate, because that change may be on the wire.
BEFORE_CHANGE = ("pending", "send_unknown", "sent", "chosen")
ALREADY_CHOSEN = ("chosen", "setting", "done")
# Refusals that need nobody: the case is simply not (or no longer) an active member's.
NO_ITEM = ("not_active", "application_stopped")
REASK_AFTER = timedelta(minutes=15)
DAILY_LIMIT = 3
STALE_REQUEST = timedelta(hours=1)  # a link asked for longer ago is not sent
STALE_CHOICE = timedelta(minutes=15)  # a choice made longer ago is never applied
# An outcome of a choice that was written after the link had expired is still shown to the member for this long.
LATE_OUTCOME_SHOWN = timedelta(hours=1)
MIN_LENGTH, MAX_LENGTH = 12, 72

SUBJECT = "Choose a new password for your company mailbox"
BODY = (
    "Hi {first_name},\n\n"
    "Someone asked for a new password for your company mailbox, {mailbox}.\n\n"
    "If that was you, choose a new password here:\n\n"
    "{link}\n\n"
    "The link works for 24 hours. Your current password keeps working until you choose a new one.\n\n"
    "If it wasn't you, you don't need to do anything. Your password stays the same.\n\n"
    "Intent Solutions Onboarding\n"
)
TOO_GUESSABLE = "That password is too easy to guess. Choose another one."


class KeyUnavailable(Exception):
    """The chosen password could not be sealed; nothing changed."""


def mailbox_of(request) -> str:
    return f"{request.reservation.local_part}@{request.reservation.domain}"


def company_address(text: str) -> str:
    """The address in lower case when it is one in the company domain, else ""."""
    address = (text or "").strip()
    # Checked before `lower()`: the database compares with its own case folding, so a look-alike letter would reach a
    # member's mailbox under a different throttle bucket.
    if not address.isascii():
        return ""
    address = address.lower()
    local, _, domain = address.rpartition("@")
    company = settings.CATALYST_PROVISIONING_DOMAIN.lower()
    if not local or "@" in local or len(address) > 254 or not company:
        return ""
    return address if domain == company else ""


def recovery_address(application) -> str:
    """Where the link goes: the private address the member confirmed, or the one that signed the User Agreement when the
    first generation never asked them to confirm one. "" when neither is proven. Only this module may use the second:
    everything else that writes to a person needs `verified_address`."""
    return verified_address(application) or signed_address(application)


def reset_problem(application, request) -> str:
    """ "" or the first reason this member may not reset the password now. The caller holds the locks."""
    if application.stage != Stage.ACTIVE:
        return "not_active"
    if request.status != "active":
        return "no_active_mailbox"
    if (
        request.stop_requested_at is not None
        or stopped(application)
        or request.revocations.exists()
    ):
        return "application_stopped"
    if core.paused(application) or credentials._restore_hold():
        return "paused"
    if identity_held(application):
        return "identity_held"
    if (
        AddressChange.objects.filter(application=application, state="pending").exists()
        or AddressRetention.objects.filter(
            application=application, state="pending"
        ).exists()
        or WithdrawalConfirmation.objects.filter(application=application)
        .filter(
            Q(state__in=("pending", "uncertain"))
            | Q(state="sent", expires_at__gt=Now())
        )
        .exists()
    ):
        return "address_changing"
    if not credentials._outside_company(recovery_address(application)):
        return "no_private_address"
    if hard_bounce_open(application):
        return "hard_bounce_open"
    if (
        not closure.proven_ours(request)
        or closure.refused_as_foreign(request)
        or transferred(request)
        or settled_absent(request)
        or ownership_unreviewed(request)
    ):
        return "mailbox_not_proven"
    if not authority.system_permitted(AUTHORITY):
        return "outside_authority"
    return ""


def settle(rows, state: str, code: str) -> int:
    """The one way a reset ends (and the way it returns to `sent`): the given rows, already filtered by the states they
    may leave, move to `state` and lose any sealed password in the same statement."""
    return rows.update(state=state, code=code, sealed=None, updated_at=Now())


def _needs_staff(application, request, *, claim_id=None) -> None:
    open_item(
        ITEM,
        f"member_reset:{request.public_id}",
        application=application,
        pending_action_id=claim_id,
    )


def _record(application, kind, row, code, actor_ref) -> None:
    core.record(
        application, kind, {"reset": str(row.public_id), "reason": code}, actor_ref
    )


def _record_once_a_day(application, request, code) -> None:
    if not application.events.filter(
        kind="member_reset_refused",
        data__request=str(request.public_id),
        data__reason=code,
        occurred_at__gt=Now() - timedelta(days=1),
    ).exists():
        core.record(
            application,
            "member_reset_refused",
            {"request": str(request.public_id), "reason": code},
            ACTOR,
        )


def _older_than(row, column, age) -> bool:
    return MemberReset.objects.filter(
        pk=row.pk, **{f"{column}__lte": Now() - age}
    ).exists()


def _expired(row) -> bool:
    return MemberReset.objects.filter(pk=row.pk, expires_at__lte=Now()).exists()


# --- asking for a link ---------------------------------------------------------------------------------------------


def request_reset(address: str) -> None:
    """The public page's request for `address` (a company address in lower case). Returns nothing on purpose: the answer
    never depends on what happened here. An address that is no active member's mailbox leaves no record."""
    local, _, domain = address.rpartition("@")
    found = ProvisioningRequest.objects.filter(
        status="active",
        reservation__released_at__isnull=True,
        reservation__local_part__iexact=local,
        reservation__domain__iexact=domain,
    ).first()
    if found is None:
        return
    with transaction.atomic():
        application, request = core.lock(found.application_id, found.pk)
        rows = MemberReset.objects.filter(request=request)
        list(rows.select_for_update(of=("self",)).values_list("pk", flat=True))
        problem = reset_problem(application, request)
        if problem:
            _record_once_a_day(application, request, problem)
            if problem not in NO_ITEM:
                _needs_staff(application, request)
            return
        # A choice that outlived its link (the worker was down) no longer counts as live.
        settle(
            rows.filter(state="chosen", expires_at__lte=Now()),
            "superseded",
            "expired",
        )
        if (
            rows.filter(state__in=("chosen", "setting", "pending")).exists()
            or rows.filter(
                state="sent",
                expires_at__gt=Now(),
                created_at__gt=Now() - REASK_AFTER,
            ).exists()
        ):
            return
        if _being_sent(rows):
            return
        if rows.filter(created_at__gt=Now() - timedelta(days=1)).count() >= DAILY_LIMIT:
            _record_once_a_day(application, request, "too_many")
            return
        settle(rows.filter(state="send_unknown"), "superseded", "replaced")
        row = MemberReset.objects.create(
            request=request, recipient=recovery_address(application)
        )
        core.record(
            application,
            "member_reset_requested",
            {
                "request": str(request.public_id),
                "reset": str(row.public_id),
                "address": "confirmed"
                if verified_address(application)
                else "signed_agreement",
            },
            ACTOR,
        )
        _queue(SEND, application, row, f"{SEND}:{row.public_id}")


def _being_sent(rows) -> bool:
    """Whether a worker holds a live lease on the send of a `send_unknown` row: that mail is on its way, and replacing
    the row now would kill its link."""
    sending = rows.filter(state="send_unknown").values_list("public_id", flat=True)
    return PendingAction.objects.filter(
        kind=SEND,
        input_ref__in=[str(public_id) for public_id in sending],
        status=Status.RUNNING,
        lease_expires_at__gt=Now(),
    ).exists()


def cancel_actions(actions, statuses, reason: str) -> int:
    """Cancel the reset actions among `actions` whose rows have just been ended: left open (queued under a pause,
    or made uncertain by a restore), they would keep the person's erasure refused."""
    return actions.filter(status__in=statuses).update(
        status=Status.CANCELLED,
        completed_at=Now(),
        updated_at=Now(),
        last_error=reason,
        lease_token=None,
        lease_expires_at=None,
    )


def _queue(kind, application, row, key) -> None:
    PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=application.public_ref,
        input_ref=str(row.public_id),
        idempotency_key=key,
        max_attempts=settings.CATALYST_PROVISIONING_ATTEMPTS,
    )


# --- the link's page -----------------------------------------------------------------------------------------------


def find(token: str):
    """The reset a token names, in any state, or None."""
    if not token or len(token) > 100:
        return None
    return (
        MemberReset.objects.select_related(
            "request__application", "request__reservation"
        )
        .filter(token_sha256=credentials.token_hash(token))
        .first()
    )


def page_state(row) -> str:
    """What the link's page shows: `form`, `waiting`, `done`, `unconfirmed`, `unchanged` or `closed`. Reads only."""
    if row.expires_at is None:
        return "closed"
    expired = _expired(row)
    if expired and not _late_outcome(row):
        return "closed"
    if row.state == "sent":
        if expired:  # the mail host refused or did not answer, after the link ran out
            return "unchanged"
        return (
            "form" if _usable(row.request.application, row.request, row) else "closed"
        )
    if row.state in ("chosen", "setting"):
        return "waiting"
    if row.state == "done":
        return "done"
    if row.state == "set_unknown":
        return "unconfirmed"
    if row.chosen_at is not None and (
        (row.state == "failed" and row.code not in (*NO_ITEM, "no_active_mailbox"))
        or (row.state == "superseded" and row.code == "expired")
    ):
        return "unchanged"
    return "closed"


def _late_outcome(row) -> bool:
    """Whether an expired link still has something to tell the person who chose on it in time: the change is waiting
    or running, or its outcome was written after the link had expired. A link that was used and then ran out is closed
    like any other."""
    if row.chosen_at is None:
        return False
    if row.state in ("chosen", "setting"):
        return True
    return MemberReset.objects.filter(
        pk=row.pk,
        updated_at__gte=F("expires_at"),
        updated_at__gt=Now() - LATE_OUTCOME_SHOWN,
    ).exists()


def refresh_after(row) -> int:
    """Seconds until the waiting page looks again (0: never, show the slow text). The steps keep a normal reset within a
    few page views."""
    for age, seconds in ((4, 3), (12, 6), (30, 12)):
        if MemberReset.objects.filter(
            pk=row.pk, chosen_at__gt=Now() - timedelta(seconds=age)
        ).exists():
            return seconds
    return 0


def _usable(application, request, row) -> bool:
    return (
        not reset_problem(application, request)
        and recovery_address(application) == row.recipient
    )


@sensitive_variables("password", "confirm")
def password_error(password: str, confirm: str, local_part: str) -> str:
    """ "" or what to change about the choice."""
    if password != confirm:
        return "The two passwords don't match."
    if len(password) < MIN_LENGTH:
        return "Use at least 12 characters."
    if len(password) > MAX_LENGTH or not all("\x21" <= c <= "\x7e" for c in password):
        return "Use at most 72 characters: letters, numbers and common symbols, without spaces."
    if local_part.lower() in password.lower():
        return "Don't use your mailbox name in the password."
    for validator in (CommonPasswordValidator(), NumericPasswordValidator()):
        try:
            validator.validate(password)
        except ValidationError:
            return TOO_GUESSABLE
    return ""


@sensitive_variables("token", "password", "sealed")
def choose(token: str, password: str) -> str:
    """The link page's POST, after validation. Returns "chosen", or "already" when a password was already chosen on this
    link (this one is not used). Raises `credentials.SetupRefused` for a link that can do nothing, and `KeyUnavailable`,
    with one staff item, when the password cannot be sealed."""
    found = find(token)
    if found is None:
        raise credentials.SetupRefused
    try:
        with transaction.atomic():
            application, request = core.lock(
                found.request.application_id, found.request_id
            )
            row = MemberReset.objects.select_for_update(of=("self",)).get(pk=found.pk)
            if row.state in ALREADY_CHOSEN and not _expired(row):
                return "already"
            if (
                row.state != "sent"
                or not hmac.compare_digest(
                    row.token_sha256.encode(), credentials.token_hash(token).encode()
                )
                or _expired(row)
                or not _usable(application, request, row)
                or onboarding_guard.problem(
                    application, EFFECT, input_ref=str(row.public_id)
                )
                or row.attempts >= settings.CATALYST_SETUP_SET_ATTEMPTS
            ):
                raise credentials.SetupRefused
            attempt = row.attempts + 1
            sealed = reveal.seal_handover(
                password, public_id=row.public_id, attempt=attempt
            )
            MemberReset.objects.filter(pk=row.pk, state="sent").update(
                state="chosen",
                code="",
                sealed=sealed,
                chosen_at=Now(),
                attempts=attempt,
                updated_at=Now(),
            )
            _queue(SET, application, row, f"{SET}:{row.public_id}:{attempt}")
            _record(application, "member_reset_chosen", row, "", ACTOR)
    except reveal.RevealError as exc:
        logger.error("member reset: the handover could not be sealed (%s)", exc.code)
        with transaction.atomic():
            application, request = core.lock(
                found.request.application_id, found.request_id
            )
            _needs_staff(application, request)
        raise KeyUnavailable from None
    return "chosen"


# --- the worker ----------------------------------------------------------------------------------------------------


class _Reset(_Action):
    """The ledger action of one reset: `input_ref` is the reset's public id, not a request's."""

    redeliverable = False
    # state the row is left in when the action gives up (attempts used up, or a final handler failure)
    give_up: dict = {}
    unsettled = (
        ""  # a state that stays when the action gives up, and still needs a person
    )

    def _row(self, claim):
        return (
            MemberReset.objects.select_related(
                "request__application", "request__reservation"
            )
            .filter(public_id=claim.input_ref)
            .first()
        )

    def _lock(self, claim):
        row = self._row(claim)
        if row is None:
            return None, None, None
        application, request = core.lock(row.request.application_id, row.request_id)
        row = MemberReset.objects.select_for_update(of=("self",)).get(pk=row.pk)
        return application, request, row

    def lock_subject(self, claim) -> None:
        self._lock(claim)

    def may_have_dispatched(self, claim) -> bool:
        """For the ledger, when the action gives up: `uncertain` only when a mail or a change may have left."""
        row = self._row(claim)
        return row is not None and row.state in (
            "send_unknown",
            "setting",
            "set_unknown",
        )

    def record(self, claim, kind, data) -> None:
        """Inside the fenced finish. No live row may outlive its action."""
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        actor = f"pending_action:{claim.id}"
        event(application, kind, data, actor_ref=actor)
        if kind != "action_attempts_exhausted" and not (
            kind == "action_failed" and data.get("final")
        ):
            return
        row = self._row(claim)
        if row is None:
            return
        ended = False
        for held, state in self.give_up.items():
            ended |= bool(
                settle(
                    MemberReset.objects.filter(pk=row.pk, state=held),
                    state,
                    "attempts_used_up",
                )
            )
        if ended or row.state == self.unsettled:
            now = MemberReset.objects.values_list("state", flat=True).get(pk=row.pk)
            _record(
                row.request.application,
                "member_reset_unconfirmed"
                if now == "set_unknown"
                else "member_reset_not_set",
                row,
                "attempts_used_up",
                actor,
            )
            _needs_staff(row.request.application, row.request, claim_id=claim.id)

    def _end(self, claim, application, request, row, state, code, kind) -> None:
        """Inside the check transaction: settle the row, record why, and finish with nothing done at any provider."""
        actor = f"pending_action:{claim.id}"

        def write():
            if settle(
                MemberReset.objects.filter(pk=row.pk, state=row.state), state, code
            ):
                _record(application, kind, row, code, actor)
                if state == "set_unknown" or (
                    state == "failed" and code not in NO_ITEM
                ):
                    _needs_staff(application, request, claim_id=claim.id)

        ledger.finish(claim, self, status=Status.DONE, error=code, write=write)

    def _guarded(self, claim, application, request, row) -> str:
        problem = reset_problem(application, request)
        if not problem and recovery_address(application) != row.recipient:
            problem = "recipient_changed"
        if not problem and onboarding_guard.before_dispatch(
            application, EFFECT, input_ref=str(row.public_id), claim=claim
        ):
            problem = "guard_refused"
        return problem


class SendReset(_Reset):
    """The worker mints the token and stores only its hash, as for the setup invitation. An uncertain send stays
    `send_unknown` with a staff item; a new request replaces it. No copy is filed in a Sent folder: the mail holds a
    live link."""

    kind = SEND
    automated = True
    give_up = {"pending": "failed"}
    unsettled = "send_unknown"

    @sensitive_variables("token", "message")
    def run(self, claim) -> None:
        actor = f"pending_action:{claim.id}"
        try:
            with transaction.atomic():
                application, request, row = self._lock(claim)
                ledger.fence(claim)
                if row is None or row.state != "pending":
                    write = None
                    if row is not None and row.state == "send_unknown":
                        # an earlier run died around the send: never sent twice
                        write = lambda: _needs_staff(  # noqa: E731
                            application, request, claim_id=claim.id
                        )
                    ledger.finish(
                        claim,
                        self,
                        status=Status.DONE,
                        error="nothing_to_send",
                        write=write,
                    )
                    return
                if _older_than(row, "created_at", STALE_REQUEST):
                    state, problem = "superseded", "stale_request"
                elif MemberReset.objects.filter(
                    request=request, state__in=("chosen", "setting"), pk__lt=row.pk
                ).exists():
                    state, problem = "superseded", "already_choosing"
                else:
                    state, problem = (
                        "failed",
                        self._guarded(claim, application, request, row),
                    )
                if problem:
                    self._end(
                        claim,
                        application,
                        request,
                        row,
                        state,
                        problem,
                        "member_reset_refused",
                    )
                    return
                MemberReset.objects.filter(pk=row.pk).update(
                    state="send_unknown", updated_at=Now()
                )
        except ledger.LeaseLost:
            logger.warning("action %s: lease lost; nothing sent", claim.id)
            return
        token = secrets.token_urlsafe(32)
        digest = credentials.token_hash(token)
        message = EmailMessage(
            subject=SUBJECT,
            to=[row.recipient],
            from_email=from_header(),
            reply_to=reply_to(),
            body=BODY.format(
                first_name=first_name(application.display_name),
                mailbox=mailbox_of(request),
                link=credentials.setup_link(token),
            ),
            headers={
                "Message-ID": make_msgid(
                    domain=urlsplit(settings.CATALYST_PUBLIC_BASE_URL).hostname
                )
            },
        )
        try:
            sent = message.send(fail_silently=False) == 1
        except Exception as exc:
            logger.warning(
                "action %s: member reset link send failed (%s)",
                claim.id,
                type(exc).__name__,
            )
            sent = False
        del token, message

        def write():
            if not sent:
                _needs_staff(application, request, claim_id=claim.id)
                return
            mine = MemberReset.objects.filter(pk=row.pk, state="send_unknown")
            if not mine.exists():  # closed or replaced meanwhile: the link is dead
                return
            others = MemberReset.objects.filter(request=request).exclude(pk=row.pk)
            if others.filter(state__in=("chosen", "setting")).exists():
                settle(mine, "superseded", "already_choosing")
                return
            settle(others.filter(state="sent"), "superseded", "replaced")
            mine.update(
                state="sent",
                token_sha256=digest,
                updated_at=Now(),
                expires_at=Now()
                + timedelta(seconds=settings.CATALYST_SETUP_LINK_SECONDS),
            )
            _record(application, "member_reset_link_sent", row, "", actor)

        try:
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error="" if sent else "send_uncertain",
                write=write,
            )
        except Exception as exc:
            raise ledger.LeftForRecovery from exc


class SetPassword(_Reset):
    """One exchange at the mail host per choice. `automated` is False because the member is waiting; a pause is still
    checked and refuses."""

    kind = SET
    automated = False
    give_up = {"chosen": "failed", "setting": "set_unknown"}

    @sensitive_variables("password", "blob")
    def run(self, claim) -> None:
        try:
            with transaction.atomic():
                application, request, row = self._lock(claim)
                ledger.fence(claim)
                if row is None or row.state != "chosen":
                    if row is not None and row.state == "setting":
                        # an earlier run died during the exchange: the outcome is unknown and is never repeated
                        self._end(
                            claim,
                            application,
                            request,
                            row,
                            "set_unknown",
                            "interrupted",
                            "member_reset_unconfirmed",
                        )
                        return
                    ledger.finish(
                        claim, self, status=Status.DONE, error="nothing_to_set"
                    )
                    return
                if _older_than(row, "chosen_at", STALE_CHOICE):
                    problem = "stale_choice"
                elif _expired(row):
                    problem = "expired"
                else:
                    problem = self._guarded(claim, application, request, row)
                if problem:
                    self._end(
                        claim,
                        application,
                        request,
                        row,
                        "failed",
                        problem,
                        "member_reset_not_set",
                    )
                    return
                blob = (
                    MemberReset.objects.filter(pk=row.pk)
                    .values_list("sealed", flat=True)
                    .get()
                )
                MemberReset.objects.filter(pk=row.pk, state="chosen").update(
                    state="setting",
                    sealed=None,
                    set_started_at=Now(),
                    updated_at=Now(),
                )
        except ledger.LeaseLost:
            logger.warning("action %s: lease lost; nothing set", claim.id)
            return
        if transaction.get_connection().in_atomic_block:
            raise RuntimeError("refusing to call the mail host inside a transaction")
        state, code = self._exchange(blob, row, request)
        del blob
        try:
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error="" if state == "done" else code,
                write=lambda: self._result(claim, row.pk, state, code),
            )
        except Exception as exc:
            raise ledger.LeftForRecovery from exc

    @sensitive_variables("password", "blob")
    def _exchange(self, blob, row, request) -> tuple[str, str]:
        """(the state the reset goes to, the reason code). Outside any transaction. Nothing raised here is kept: a
        traceback could hold the password."""
        try:
            password = reveal.open_handover(
                blob, public_id=row.public_id, attempt=row.attempts
            )
        except reveal.RevealError:
            return "failed", "handover_unreadable"
        domain, local = request.reservation.domain, request.reservation.local_part
        try:
            host = adapter.host()
            mailbox = host.read(domain, local)
        except Exception as exc:  # nothing was changed: the same link can be used again
            logger.warning(
                "reset %s: the mailbox read raised %s",
                row.public_id,
                type(exc).__name__,
            )
            return "sent", "host_unavailable"
        if mailbox is None:
            return "failed", "mailbox_absent"
        if mailbox.suspended:  # a suspension is somebody's decision
            return "failed", "mailbox_suspended"
        moved_on = self._moved_on(row)
        if moved_on:
            return moved_on
        try:
            host.set_password(domain, local, password)
        except adapter.AdapterError as exc:
            if exc.unknown:
                return "set_unknown", "unknown_outcome"
            if not exc.sent:
                return "sent", "host_unavailable"
            if exc.status in (400, 422):
                return "sent", "rejected"
            return "failed", "refused"
        except Exception as exc:
            logger.error(
                "reset %s: the password change raised %s",
                row.public_id,
                type(exc).__name__,
            )
            return "set_unknown", "unknown_outcome"
        try:
            accepted = mxroute.login_check(f"{local}@{domain}".lower(), password)
        except Exception as exc:  # the host's acceptance is definite
            logger.warning(
                "reset %s: the login was not checked (%s)",
                row.public_id,
                type(exc).__name__,
            )
            return "done", "login_not_checked"
        return ("done", "") if accepted else ("set_unknown", "login_refused")

    def _moved_on(self, row) -> tuple[str, str] | None:
        """The read can take a while, and an operator may have paused or stopped the case meanwhile to take access
        away: ask again, immediately before the change. None: go on."""
        try:
            with transaction.atomic():
                application, request = core.lock(
                    row.request.application_id, row.request_id
                )
                problem = reset_problem(application, request)
                if not problem and recovery_address(application) != row.recipient:
                    problem = "recipient_changed"
        except Exception as exc:  # nothing was changed
            logger.warning(
                "reset %s: the recheck raised %s", row.public_id, type(exc).__name__
            )
            return "sent", "host_unavailable"
        return ("failed", problem) if problem else None

    def _result(self, claim, pk, state, code) -> None:
        """Inside the fenced finish, under the case locks. Written only while the row is still `setting`."""
        row = (
            MemberReset.objects.select_related(
                "request__application", "request__reservation"
            )
            .filter(pk=pk, state="setting")
            .first()
        )
        if row is None:
            return
        application, request = row.request.application, row.request
        if state == "sent":
            if reset_problem(application, request):
                state = (
                    "superseded"  # no link comes back to life on a case that moved on
                )
            elif row.attempts >= settings.CATALYST_SETUP_SET_ATTEMPTS:
                state, code = "failed", "attempts_used"
        settle(MemberReset.objects.filter(pk=pk, state="setting"), state, code)
        actor = f"pending_action:{claim.id}"
        kind = {
            "done": "member_reset_completed",
            "set_unknown": "member_reset_unconfirmed",
        }.get(state, "member_reset_not_set")
        _record(application, kind, row, code, actor)
        if state == "set_unknown" or (state == "failed" and code not in NO_ITEM):
            _needs_staff(application, request, claim_id=claim.id)
        elif state == "done":
            for item in StaffItem.objects.filter(
                reason_code=ITEM,
                dedupe_key=f"member_reset:{request.public_id}",
                status=StaffItem.Status.OPEN,
            ):
                resolve_item(
                    item,
                    code="password_reset_completed",
                    actor_ref=actor,
                    actor_type=ApplicationEvent.ActorType.SYSTEM,
                )


# --- closure and revocation ----------------------------------------------------------------------------------------


def close_case(application) -> None:
    """Inside a closure's transaction: every reset not yet at the mail host ends. `setting` is left alone, because that
    change may already be on the wire; revocation waits for it."""
    settle(
        MemberReset.objects.filter(
            request__application=application, state__in=BEFORE_CHANGE
        ),
        "superseded",
        "application_closed",
    )
    # A send is held back by a pause; it has nothing left to send.
    cancel_actions(
        PendingAction.objects.filter(
            kind=SEND,
            subject_type="application",
            subject_id=application.public_ref,
        ),
        (Status.QUEUED, Status.HELD),
        "application_closed",
    )


def change_in_flight(claim, request) -> bool:
    """For revocation: whether a reset's change may still be on the wire. A `setting` older than the set timeout plus the
    longest possible exchange (a read, the change and the login check) is `set_unknown` from now on, and the wait ends:
    access removal is never held for ever."""
    longest = timedelta(
        seconds=settings.CATALYST_SETUP_SET_TIMEOUT_SECONDS
        + 2
        * (
            settings.CATALYST_PROVISIONING_API_CONNECT_SECONDS
            + settings.CATALYST_PROVISIONING_API_READ_SECONDS
            + settings.CATALYST_PROVISIONING_IMAP_TIMEOUT_SECONDS
        )
    )
    if not request.member_resets.filter(state="setting").exists():
        return False
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        ledger.fence(claim)
        setting = MemberReset.objects.filter(request=request, state="setting")
        for row in setting.filter(set_started_at__lte=Now() - longest):
            settle(setting.filter(pk=row.pk), "set_unknown", "timed_out")
            _record(
                application,
                "member_reset_unconfirmed",
                row,
                "timed_out",
                f"pending_action:{claim.id}",
            )
            _needs_staff(application, request, claim_id=claim.id)
        return setting.exists()
