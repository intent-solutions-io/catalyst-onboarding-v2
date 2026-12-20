"""The one-time-password welcome: the first-generation alternative to the set-your-own-password link (034 row 39;
023 sections 11.5 and 11.8; bead catalyst-v2-bgl.10). Selected by `CATALYST_PROVISIONING_CREDENTIAL_MODE =
"one_time_password"`; P5-D-6's link flow stays the default and is untouched.

`SendPasswordWelcome` (`provision_welcome_password`, automated, never redelivered blindly) runs one credential series
(`CredentialSetup`, mode `one_time_password`) opened by `credentials.open_setup` after verification:

1. The check transaction, under the application and request locks: the series is still pending, the request is still
   `setup_pending`, the database prerequisites hold, the recipient is still the verified external address (never the
   new mailbox or a company address), an approved `provisioning_welcome_password` version exists and declares
   `$password`, and an IMAP host is configured. Any failure cancels the series before any provider call and tells
   staff. The series is committed `set_pending`, with the same sweep as the link flow.
2. Outside any transaction: a password generated here (letters and digits, all three classes, never stored), the
   documented password set at the host, an IMAP login as the new mailbox (implicit TLS, certificate verified), and
   only then the welcome, rendered in memory from the approved template and sent to the recipient. The password exists
   in this process's memory for the exchange only: no record, event, log, queue payload or Sent copy holds it (the
   template is secret-bearing, so `correspondence.outbound` can never freeze it into an ApprovedMessage either).
3. The fenced result transaction: `completed` (then `setup_complete` and activation, which sends no second welcome),
   or the series is superseded with its reason and a new one opens, bounded by `CATALYST_SETUP_INVITE_MAX_SERIES`,
   then staff decide. An unknown set, a failed or unreachable login check and an uncertain send are never replayed:
   the next round sets a new password, so a credential whose delivery is in doubt stops working.

`one_time_link` mode (bead catalyst-v2-bbl.14.3; owner decision 2026-12-11): the round is the same through the
password set at the host and the IMAP login proof, and the welcome (the `provisioning_welcome_link` template) carries a
one-time link instead of the password. Before anything is set, in memory: the link is minted and checked, the welcome
is rendered from `LINK_WELCOME_VARIABLES` only, and the password is sealed (`provisioning.reveal`) and opened again, so
an unfit template, a bad link or an unavailable custody key burns no password and strands no mailbox whose password
nobody can see. The check transaction runs the same preparation with a throwaway password and cancels the series, with
a staff item, before any provider call. The fenced result transaction arms the series (`invited`, the token's SHA-256,
the sealed password, the expiry, the `setup_expire` job) only while the request is still `setup_pending` with no stop
requested; otherwise it writes `cancelled` and no ciphertext, and the sent welcome is still recorded. The token, the
link and the password are never stored, logged or journaled; the database holds only the token's hash and the
ciphertext. The member becomes active when the link is opened (bead catalyst-v2-bbl.14.4), not on send.

Staff `reissue` opens a new round the same way: a resent welcome resets the password (the first-generation
`--confirm-password-reset`), which the required reason records.

A mail-host outage (bead catalyst-v2-9kg.110; owner decision 2026-12-02): before step 1 the action asks whether the
IMAP host answers at all, sending no credential. When it does not, nothing is set and no round is used: the action
returns to the queue for `CATALYST_SETUP_OUTAGE_RETRY_SECONDS` with its attempt refunded, and the series waits. A
series that has waited `CATALYST_SETUP_OUTAGE_WAIT_SECONDS` is cancelled and staff are told. A host that answers
with a certificate that does not verify is not an outage and runs the round as before. `resume_after_outage` (the
owner-run `provisioning_setup_resume`) opens one new round for a request an outage already stopped.
"""

import hmac
import logging
import re
import secrets
import string
from datetime import timedelta
from email.utils import make_msgid
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models.functions import Now
from django.views.decorators.debug import sensitive_variables

from applications.models import ApplicationEvent, Stage
from applications.reference import with_reference
from config import authority
from config.mail import from_header, reply_to
from correspondence.outbound import current_template_version
from correspondence.rendering import (
    TemplateRefused,
    first_name,
    placeholders,
    render,
    render_html,
)
from workflow import ledger, onboarding_guard
from workflow.models import PendingAction

from . import adapter, core, mxroute, reveal
from .credentials import (  # noqa: I001
    ACTIVATE,
    ITEM_SETUP,
    OTP_WELCOME,
    SWEEP,
    _supersede_and_reopen,
    open_setup,
    recipient_problem,
    setup_link,
    token_hash,
)
from .handlers import _Action
from .models import LIVE_SETUP, CredentialSetup, ProvisioningRequest

logger = logging.getLogger(__name__)
Status = PendingAction.Status

ACTION = "deliver_one_time_password"  # the config.authority action (a28.5)
TEMPLATE = "provisioning_welcome_password"
LINK_TEMPLATE = "provisioning_welcome_link"  # bbl.14.2: its own key, so approving a link version never changes the above
TEMPLATE_FOR_MODE = {
    CredentialSetup.Mode.ONE_TIME_PASSWORD: TEMPLATE,
    CredentialSetup.Mode.ONE_TIME_LINK: LINK_TEMPLATE,
}
LINK_MODE = CredentialSetup.Mode.ONE_TIME_LINK
VARIABLES = frozenset(
    {"display_name", "first_name", "mailbox_address", "mailbox_username", "password"}
)  # what a version may declare
LINK_WELCOME_VARIABLES = frozenset(
    {"display_name", "first_name", "mailbox_address", "mailbox_username", "link"}
)  # what a link welcome may declare; it never carries the password itself (not models.LINK_VARIABLES)
PASSWORD_LENGTH = 20
ALPHABET = string.ascii_letters + string.digits
UNCERTAIN = ("password_set_uncertain", "welcome_send_uncertain")
# 9kg.110: how a round ends when the login host does not answer, and what the waiting action and its limit are called.
OUTAGE = "login_check_imap_unreachable"
WAITING = "waiting_for_login_host"
WAITED_TOO_LONG = "login_host_unreachable"
RESUME_ACTOR = "owner_command:provisioning_setup_resume"
RESUMED = "resumed_after_outage"
APPROVAL_REF = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}"
)  # a plain label for the owner's go


def generate_password() -> str:
    """A strong initial password from `secrets`: letters and digits, at least one lower-case letter, one upper-case
    letter and one digit (the classes a mail host commonly requires), within the documented 8 to 72 characters."""
    while True:
        candidate = "".join(secrets.choice(ALPHABET) for _ in range(PASSWORD_LENGTH))
        if (
            any(c.islower() for c in candidate)
            and any(c.isupper() for c in candidate)
            and any(c.isdigit() for c in candidate)
        ):
            return candidate


def welcome_template_key(mode) -> str:
    """The template key of the welcome a credential series in `mode` sends (KeyError for any other mode)."""
    return TEMPLATE_FOR_MODE[mode]


def template_problem(version, mode=CredentialSetup.Mode.ONE_TIME_PASSWORD) -> str:
    """Why the approved version cannot carry the credential of `mode`, or "". Checked before any provider call: a
    password welcome without `$password` would set a credential nobody receives, and a link welcome that lacks `$link`
    (or still carries `$password`) would either send nothing usable or put the password in the mail."""
    if mode == CredentialSetup.Mode.ONE_TIME_LINK:
        return _link_template_problem(version)
    if version is None:
        return "no_approved_password_welcome_template"
    declared = set(version.variables)
    if "password" not in declared:
        return "welcome_template_lacks_password"
    if not declared <= VARIABLES:
        return "welcome_template_variable_unknown"
    if not version.secret_bearing:
        return "welcome_template_not_secret_bearing"
    return ""


def _link_template_problem(version) -> str:
    if version is None:
        return "no_approved_link_welcome_template"
    declared = set(version.variables)
    if "link" not in declared:
        return "welcome_template_lacks_link"
    if "password" in declared:
        return "welcome_template_declares_password"
    if not declared <= LINK_WELCOME_VARIABLES:
        return "welcome_template_variable_unknown"
    if not version.secret_bearing:
        return "welcome_template_not_secret_bearing"
    # Declaring `link` is not enough: a version that never places it would send a welcome with nothing to open.
    if "link" not in placeholders(getattr(version, "body_text", "") or ""):
        return "welcome_template_link_unused"
    return ""


class _LinkRefused(Exception):
    """The link welcome cannot be prepared; `code` says why (never a value)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _checked_link(token: str) -> str:
    """The setup link for `token`: https, or http only in test and development (as the start-up guards allow)."""
    link = setup_link(token)
    parts = urlsplit(link)
    if not parts.hostname or not (
        parts.scheme == "https"
        or (parts.scheme == "http" and settings.CATALYST_ENV in ("test", "development"))
    ):
        raise _LinkRefused("link_scheme_refused")
    return link


@sensitive_variables(
    "password",
    "token",
    "link",
    "available",
    "values",
    "subject",
    "body",
    "page",
    "sealed",
    "opened",
)
def _prepare_link(setup, request, application, version, password: str):
    """Everything the link round needs before the host is touched: (subject, body, page, token_sha256, sealed). The
    link is minted and checked, the welcome is rendered from `LINK_WELCOME_VARIABLES` values only (never the password)
    and the password is sealed and opened again, so a refusal here burns nothing. The token exists in this frame only:
    the rendered body and page carry it, nothing returned or stored does."""
    token = secrets.token_urlsafe(32)
    digest = token_hash(token)
    link = _checked_link(token)
    reservation = request.reservation
    name = application.display_name
    available = {
        "display_name": name,
        "first_name": first_name(name),
        "mailbox_address": reservation.address,
        "mailbox_username": reservation.local_part,
        "link": link,
    }
    values = {key: available[key] for key in version.variables}
    try:
        subject, body = render(version, values)
        if version.subject_reference:
            subject = with_reference(subject, application.reference)
        page = render_html(version, values)
    except TemplateRefused as refused:
        raise _LinkRefused(f"welcome_{refused}") from None
    try:
        sealed = reveal.seal(
            password, token=token, public_id=setup.public_id, token_sha256=digest
        )
        opened = reveal.open_sealed(
            sealed, token=token, public_id=setup.public_id, token_sha256=digest
        )
    except reveal.RevealError as exc:
        raise _LinkRefused(f"link_{exc.code}") from None
    if not hmac.compare_digest(opened.encode(), password.encode()):
        raise _LinkRefused("link_seal_check_failed")
    return subject, body, page, digest, sealed


class SendPasswordWelcome(_Action):
    kind = OTP_WELCOME
    automated = True
    redeliverable = False  # a lost result is never repeated with the same password: the series is superseded

    def _setup(self, claim):
        key = self._key(claim)
        setup_id = key.split(":")[1] if key.count(":") >= 2 else ""
        return (
            CredentialSetup.objects.select_related(
                "request__application", "request__reservation"
            )
            .filter(public_id=setup_id)
            .first()
            if setup_id
            else None
        )

    def run(self, claim) -> None:
        setup = self._setup(claim)
        if setup is None:
            ledger.finish(claim, self, status=Status.DONE, error="no_setup")
            return
        if not authority.system_permitted(ACTION):
            # a28.5: the one matrix governs. Nothing is set or sent; the series is untouched and the row waits.
            ledger.finish(
                claim,
                self,
                status=Status.HELD,
                error="outside_authority",
                refund_attempt=True,
            )
            return
        if self._waits_for_login_host(claim, setup):
            return
        version = current_template_version(
            TEMPLATE_FOR_MODE.get(setup.mode, TEMPLATE)
        )  # an approved version is final (9kg.1), so it is safe to read here
        actor = f"pending_action:{claim.id}"
        try:
            with transaction.atomic():
                application, request = core.lock(
                    setup.request.application_id, setup.request_id
                )
                setup = CredentialSetup.objects.select_for_update(of=("self",)).get(
                    pk=setup.pk
                )
                ledger.fence(claim)
                if (
                    setup.state == "set_pending"
                ):  # a crash during the exchange: the password may be set, the welcome gone
                    CredentialSetup.objects.filter(pk=setup.pk).update(
                        state="set_uncertain", updated_at=Now()
                    )
                    _supersede_and_reopen(
                        setup, request, actor, "earlier_exchange_unknown"
                    )
                    ledger.finish(
                        claim,
                        self,
                        status=Status.DONE,
                        error="earlier_exchange_unknown",
                    )
                    return
                if (
                    setup.mode not in TEMPLATE_FOR_MODE
                    or setup.state != "invitation_pending"
                    or request.status != "setup_pending"
                ):
                    ledger.finish(
                        claim, self, status=Status.DONE, error="nothing_to_send"
                    )
                    return
                if self._onboarding_wait(claim, application, setup.public_id):
                    return
                problem = (
                    core.database_problem(application, request)
                    or recipient_problem(application, setup)
                    or template_problem(version, setup.mode)
                    or (
                        "imap_not_configured"
                        if not settings.CATALYST_PROVISIONING_IMAP_HOST
                        else ""
                    )
                    or self._link_preflight(setup, request, application, version)
                )
                if problem in core.MAIL_WAITS:
                    self._wait_for_mail(claim, problem)
                    return
                if problem:
                    CredentialSetup.objects.filter(pk=setup.pk).update(
                        state="cancelled", updated_at=Now()
                    )
                    core.item(ITEM_SETUP, request, claim_id=claim.id)
                    core.record(
                        application,
                        "provisioning_welcome_password_refused",
                        {
                            "request": str(request.public_id),
                            "series": setup.series,
                            "reason": problem,
                        },
                        actor,
                    )
                    ledger.finish(claim, self, status=Status.DONE, error=problem)
                    return
                attempt = setup.set_attempts + 1
                CredentialSetup.objects.filter(pk=setup.pk).update(
                    state="set_pending",
                    set_started_at=Now(),
                    set_attempts=attempt,
                    updated_at=Now(),
                )
                core.enqueue(
                    SWEEP,
                    request,
                    f"setup_sweep:{setup.public_id}:{attempt}",
                    due_in=timedelta(
                        seconds=settings.CATALYST_SETUP_SET_TIMEOUT_SECONDS
                    ),
                )
        except ledger.LeaseLost:
            return
        if transaction.get_connection().in_atomic_block:
            raise RuntimeError("refusing to call the mail host inside a transaction")
        try:  # a defect from here on leaves the action running until its lease ends: the next run treats the round as unknown
            code = self._exchange(setup, version, claim)
            if code in core.MAIL_WAITS or code.startswith("onboarding_"):
                # The final pre-password check observed a hold. No request went to the host.
                # Retain the same series and its action; the already queued sweep sees no pending set.
                def reopen():
                    CredentialSetup.objects.filter(
                        pk=setup.pk, state="set_pending"
                    ).update(
                        state="invitation_pending",
                        set_started_at=None,
                        updated_at=Now(),
                    )

                if code == onboarding_guard.HISTORY:
                    ledger.source_wait(
                        claim,
                        self,
                        reason=code,
                        write=lambda _code: reopen(),
                        cause=onboarding_guard.claim_wait_cause(claim, self.kind),
                    )
                else:
                    retry = code in core.MAIL_WAITS
                    ledger.finish(
                        claim,
                        self,
                        status=Status.QUEUED if retry else Status.HELD,
                        error=code,
                        refund_attempt=retry,
                        due_in=timedelta(
                            seconds=settings.CATALYST_RELEASE_RECHECK_SECONDS
                        )
                        if retry
                        else None,
                        write=reopen,
                    )
                return
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error=code,
                write=lambda: self._result(claim, setup, code),
            )
        except Exception as exc:
            raise ledger.LeftForRecovery from exc

    @staticmethod
    def _link_preflight(setup, request, application, version) -> str:
        """For a link series, in the check transaction: the reason the link round could not be prepared, or "". The same
        preparation the exchange runs, with a throwaway password and token, so an unfit template, a refused link or an
        unavailable custody key cancels the series (with staff told) before any provider call and before a round is
        counted."""
        if setup.mode != LINK_MODE:
            return ""
        try:
            _prepare_link(setup, request, application, version, generate_password())
        except _LinkRefused as refused:
            return refused.code
        return ""

    def _waits_for_login_host(self, claim, setup) -> bool:
        """9kg.110: True when the action was finished here because the host the login check needs does not answer.
        Asked before anything is set, so an outage costs no password, no round and no attempt. Every other finding is
        left to the round itself: the check transaction for a series that is no longer pending, and the round's own
        ending for a host whose certificate does not verify."""
        if (
            setup.mode not in TEMPLATE_FOR_MODE
            or setup.state != "invitation_pending"
            or not settings.CATALYST_PROVISIONING_IMAP_HOST
        ):
            return False
        try:
            mxroute.login_host_answers()
            return False
        except adapter.AdapterError as exc:
            if exc.code != "imap_unreachable":
                return False
        except Exception as exc:
            logger.error(
                "setup %s: the login host probe raised %s",
                setup.public_id,
                type(exc).__name__,
            )
            return False
        actor = f"pending_action:{claim.id}"
        details = {"request": str(setup.request.public_id), "series": setup.series}
        waiting = CredentialSetup.objects.filter(
            pk=setup.pk,
            created_at__gte=Now()
            - timedelta(seconds=settings.CATALYST_SETUP_OUTAGE_WAIT_SECONDS),
        ).exists()

        def note():  # once per series: the history says the series is waiting, not how many times it asked
            application = setup.request.application
            if not application.events.filter(
                kind="provisioning_welcome_password_waiting",
                data__request=details["request"],
                data__series=setup.series,
            ).exists():
                core.record(
                    application,
                    "provisioning_welcome_password_waiting",
                    {**details, "reason": OUTAGE},
                    actor,
                )

        def give_up():
            application, request = core.lock(
                setup.request.application_id, setup.request_id
            )
            if CredentialSetup.objects.filter(
                pk=setup.pk, state="invitation_pending"
            ).update(state="cancelled", updated_at=Now()):
                core.item(ITEM_SETUP, request, claim_id=claim.id)
                core.record(
                    application,
                    "provisioning_welcome_password_refused",
                    {**details, "reason": WAITED_TOO_LONG},
                    actor,
                )

        if waiting:
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED,
                error=WAITING,
                refund_attempt=True,
                write=note,
                due_in=timedelta(seconds=settings.CATALYST_SETUP_OUTAGE_RETRY_SECONDS),
            )
        else:
            ledger.finish(
                claim, self, status=Status.DONE, error=WAITED_TOO_LONG, write=give_up
            )
        return True

    def _delivery_problem(self, setup, claim):
        with transaction.atomic():
            application, request = core.lock(
                setup.request.application_id, setup.request_id
            )
            ledger.fence(claim)
            setup.refresh_from_db()
            if setup.state != "set_pending" or request.status != "setup_pending":
                return "setup_changed"
            return (
                core.database_problem(application, request)
                or recipient_problem(application, setup)
                or onboarding_guard.problem(
                    application, self.kind, input_ref=str(setup.public_id), claim=claim
                )
            )

    @sensitive_variables(
        "password", "values", "body", "page", "message", "prepared"
    )  # page: the HTML carries the password (or, for a link series, the link)
    def _exchange(self, setup, version, claim) -> str:
        """Set the password, check the login, send the welcome. Returns "" or a reason code. The password is a local of
        this frame only; every exception is reduced to a code or a class name before it leaves. For a link series the
        welcome and the sealed password are prepared before the host is touched, and a sent welcome leaves the token's
        hash and the sealed password on `setup.link_carry` for the result write (never the token)."""
        reservation = setup.request.reservation
        domain, local = reservation.domain, reservation.local_part
        problem = self._delivery_problem(setup, claim)
        if problem:
            return (
                problem
                if problem in core.MAIL_WAITS or problem.startswith("onboarding_")
                else "delivery_hold_before_password"
            )
        password = generate_password()
        prepared = None
        if setup.mode == LINK_MODE:
            try:  # nothing irreversible yet: a refusal here sets no password
                prepared = _prepare_link(
                    setup,
                    setup.request,
                    setup.request.application,
                    version,
                    password,
                )
            except _LinkRefused as refused:
                return refused.code
        try:
            adapter.host().set_password(domain, local, password)
        except adapter.AdapterError as exc:
            return (
                "password_set_uncertain"
                if exc.unknown
                else f"password_set_rejected_{exc.code}"
            )
        except (
            Exception
        ) as exc:  # a defect during the exchange: the request may have left
            logger.error(
                "setup %s: the credential operation raised %s",
                setup.public_id,
                type(exc).__name__,
            )
            return "password_set_uncertain"
        try:
            accepted = mxroute.login_check(f"{local}@{domain}", password)
        except adapter.AdapterError as exc:
            return f"login_check_{exc.code}"  # could not check: the password is set, so this round ends and a new one sets another
        except Exception as exc:
            logger.error(
                "setup %s: the login check raised %s",
                setup.public_id,
                type(exc).__name__,
            )
            return "login_check_error"
        if not accepted:
            return "login_check_failed"
        if prepared is not None:
            subject, body, page, digest, sealed = prepared
            del prepared, password
        else:
            name = setup.request.application.display_name
            available = {
                "display_name": name,
                "first_name": first_name(name),
                "mailbox_address": reservation.address,
                "mailbox_username": local,
                "password": password,
            }
            values = {name: available[name] for name in version.variables}
            try:
                subject, body = render(version, values)
                if version.subject_reference:
                    subject = with_reference(
                        subject, setup.request.application.reference
                    )
                page = render_html(
                    version, values
                )  # bgl.11 (parity integration): the HTML part, or "" for text only
            except TemplateRefused as refused:
                return f"welcome_{refused}"
            finally:
                del values, password
        message = EmailMultiAlternatives(
            subject=subject,
            to=[setup.recipient],
            body=body,
            from_email=from_header(),
            reply_to=reply_to(),  # bgl.6: the configured sender (config.mail)
            headers={
                "Message-ID": make_msgid(
                    domain=urlsplit(settings.CATALYST_PUBLIC_BASE_URL).hostname
                )
            },
        )
        if page:
            message.attach_alternative(page, "text/html")
        del body, page
        if self._delivery_problem(setup, claim):
            return "delivery_hold_after_password"
        try:
            sent = message.send(fail_silently=False) == 1
        except Exception as exc:
            logger.warning(
                "setup %s: the welcome send failed (%s)",
                setup.public_id,
                type(exc).__name__,
            )
            sent = False
        del message
        if sent and setup.mode == LINK_MODE:
            setup.link_carry = {"digest": digest, "sealed": sealed}
        return "" if sent else "welcome_send_uncertain"

    def _result(self, claim, setup, code: str) -> None:
        carry = getattr(
            setup, "link_carry", None
        )  # set by this round's exchange on this same object
        if hasattr(setup, "link_carry"):
            del setup.link_carry  # read once: the sealed password is not kept on the object after the write
        setup = CredentialSetup.objects.select_related("request__application").get(
            pk=setup.pk
        )
        request = setup.request
        actor = f"pending_action:{claim.id}"
        if setup.state != "set_pending":
            return  # the sweep already called this round uncertain and superseded it: keep that
        if not code and setup.mode == LINK_MODE:
            if not (carry or {}).get("sealed"):
                code = "welcome_send_uncertain"  # a sent link with nothing to arm: never replayed, a new round follows
            else:
                self._arm_link(claim, setup, carry, actor)
                return
        if not code:
            CredentialSetup.objects.filter(pk=setup.pk).update(
                state="completed", completed_at=Now(), updated_at=Now()
            )
            if request.stop_requested_at is None:
                core.set_status(request, "setup_complete")
                core.enqueue(ACTIVATE, request, f"activate:{request.public_id}")
            core.record(
                request.application,
                "provisioning_welcome_password_sent",
                {"request": str(request.public_id), "series": setup.series},
                actor,
            )
            return
        if (
            code == "delivery_hold_after_password"
            or code in UNCERTAIN
            or code.startswith("login_check_")
        ):
            # The password may be set and the welcome may have gone: never replayed; the next round sets a new one.
            CredentialSetup.objects.filter(pk=setup.pk).update(
                state="set_uncertain", updated_at=Now()
            )
        _supersede_and_reopen(setup, request, actor, code)

    @staticmethod
    def _arm_link(claim, setup, carry, actor: str) -> None:
        """The fenced write after a sent link welcome: `invited` with the token's hash, the sealed password and the
        expiry, and the `setup_expire` job queued, only while the request is still `setup_pending`, not stopped and the
        case still in provisioning. Otherwise `cancelled`, with no ciphertext (the closure race): the link that went out
        opens nothing, and the sent welcome is still recorded so it is never blindly replayed."""
        application, request = core.lock(setup.request.application_id, setup.request_id)
        data = {
            "request": str(request.public_id),
            "series": setup.series,
            "delivery": "link",
        }
        armable = (
            request.status == "setup_pending"
            and request.stop_requested_at is None
            and application.stage == Stage.PROVISIONING
        )
        if not armable:
            CredentialSetup.objects.filter(pk=setup.pk, state="set_pending").update(
                state="cancelled", updated_at=Now()
            )
            core.record(
                application,
                "provisioning_welcome_password_sent",
                {**data, "armed": False, "reason": "stopped_before_result"},
                actor,
            )
            if request.stop_requested_at is None:
                # Nobody asked to stop: the case moved on by itself, and a mailbox whose password nobody holds must
                # not be silent. (A deliberate stop already has its own handling.)
                core.item(ITEM_SETUP, request, claim_id=claim.id)
            return
        lifetime = timedelta(seconds=settings.CATALYST_SETUP_LINK_SECONDS)
        if not CredentialSetup.objects.filter(pk=setup.pk, state="set_pending").update(
            state="invited",
            token_sha256=carry["digest"],
            reveal_ciphertext=carry["sealed"],
            expires_at=Now() + lifetime,
            updated_at=Now(),
        ):
            return
        # An unopened link ends visibly: the expiry job moves it to `expired` (the same job the link flow queues).
        core.enqueue(
            SWEEP, request, f"setup_expire:{setup.public_id}:0", due_in=lifetime
        )
        core.record(
            application,
            "provisioning_welcome_password_sent",
            {**data, "armed": True},
            actor,
        )


# --- after an outage (9kg.110) ----------------------------------------------------------------------------------


def stopped_by_outage(request) -> bool:
    """The request's newest series ended only because the login host did not answer: superseded with the outage code,
    or cancelled after waiting the limit. Read from the application's own history."""
    last = request.setups.order_by("-series").first()
    if last is None or last.state not in ("superseded", "cancelled"):
        return False
    kind, field, value = (
        ("provisioning_setup_superseded", "code", OUTAGE)
        if last.state == "superseded"
        else ("provisioning_welcome_password_refused", "reason", WAITED_TOO_LONG)
    )
    ended = (
        request.application.events.filter(
            kind=kind, data__request=str(request.public_id), data__series=last.series
        )
        .order_by("-occurred_at", "-pk")
        .first()
    )
    return ended is not None and ended.data.get(field) == value


def resume_after_outage(
    request_pk: int,
    *,
    apply: bool,
    approval_ref: str = "",
    actor_ref: str = RESUME_ACTOR,
    actor_type: str = ApplicationEvent.ActorType.SYSTEM,
) -> str:
    """One request the mail-host outage stopped at `provisioning_setup_needs_staff`: open one new round and resolve
    the item, or say why not. The new round is an ordinary one (a new password, the login check, the welcome to the
    verified address); it waits by itself while the host is still down. Nothing is opened for a request that staff
    stopped, that has a round in progress, whose item is closed, or that stopped for any other reason. Returns the
    outcome as a code; with `apply` false it changes nothing. Applying needs the approval reference (a plain label):
    it is stored as the resolution's note and on the event. The round opened here is one beyond
    `CATALYST_SETUP_INVITE_MAX_SERIES`, once per owner run: that bound counts rounds the system opens by itself.
    This resume checks no series count of its own (bead 9kg.125 left it as it was).
    Two callers: the owner command (the defaults) and Bob's standing backfill (a28.9, `workflow.standing_backfill`), which
    passes its own actor and its standing reference and adds its own limit of one resume per request."""
    from correspondence.models import StaffItem
    from correspondence.staff_items import resolve_item

    actor_ref, actor_type = authority.registered_actor(actor_ref, actor_type)
    if apply and not APPROVAL_REF.fullmatch(approval_ref or ""):
        return "approval_ref_required"
    with transaction.atomic():
        found = ProvisioningRequest.objects.filter(pk=request_pk).first()
        if found is None:
            return "not_found"
        application, request = core.lock(found.application_id, found.pk)
        if (
            request.status != "setup_pending"
            or request.method != ProvisioningRequest.Method.API
            or request.stop_requested_at is not None
        ):
            return "not_awaiting_setup"
        if request.setups.filter(state__in=LIVE_SETUP).exists():
            return "round_in_progress"
        items = list(
            StaffItem.objects.filter(
                reason_code=ITEM_SETUP,
                dedupe_key=f"provisioning:{request.public_id}",
                status=StaffItem.Status.OPEN,
            )
        )
        if not items:
            return "no_open_item"
        if not stopped_by_outage(request):
            return "not_stopped_by_outage"
        problem = core.database_problem(
            application, request, handling_reason=ITEM_SETUP
        )
        if problem:
            return f"held_{problem}"
        if not apply:
            return "would_resume"
        setup = open_setup(request, actor_ref, actor_type)
        if setup is None:
            return "recipient_not_usable"
        for item in items:
            resolve_item(
                item,
                code=RESUMED,
                actor_ref=actor_ref,
                note=approval_ref,
                actor_type=actor_type,
            )
        core.record(
            application,
            "provisioning_setup_resumed",
            {
                "request": str(request.public_id),
                "series": setup.series,
                "approval_ref": approval_ref,
            },
            actor_ref,
            actor_type=actor_type,
        )
        return "resumed"
