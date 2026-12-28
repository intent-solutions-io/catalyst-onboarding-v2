"""P5 5B.2: the set-your-own-password flow and activation (023 sections 5 steps 6 and 7, 11.2, 11.5, 11.7, 11.8 and
11.11; P5-D-6). Synthetic only: the credential operation is the fake behind `provisioning.adapter`.

- `open_setup` (inside the caller's transaction): a verified mailbox opens a setup series and queues its invitation.
- `SendSetupInvitation` (`provision_invite`, automated): the worker mints the token at send time, sends the link to
  the previously verified external address and stores only the token's SHA-256, once. An uncertain send is never
  reconciled: the series is superseded and a new one mints a new token, up to `CATALYST_SETUP_INVITE_MAX_SERIES`, then
  staff decide.
- `set_password` (the applicant's POST): a compare-and-set to `set_pending` and commit; the credential operation
  outside any lock, with the password only in memory; a second transaction records the result. A definite rejection
  returns to `presented` for another choice (bounded); an unknown outcome is `set_uncertain`, which is never read back
  and is recovered by a new invitation.
- `SweepSetup` (`provision_setup_sweep`, protective): a `set_pending` older than the operation timeout becomes
  `set_uncertain`.
- `Activate` (`provision_activate`, automated): B6's fresh Documenso read, then in one transaction the prerequisites,
  verified provisioning and a completed setup; the stage `provisioning -> active`, and the approved welcome is frozen
  and queued for the P2 sender, which sends later, outside the transaction.
- `reveal_password` (the applicant's POST on a `one_time_link` series, bbl.14.4): the link's page shows the worker-set
  mailbox password once. The series completes in the same transaction that opens the sealed password, and activation
  is queued; a GET only presents the page and consumes nothing.
- A link series nobody opened ends at its expiry as `expired` (the database destroys the sealed password) and opens one
  staff item (bbl.14.5; owner decision 2026-12-11): the next round, run by staff or by the owner command
  `provisioning_link_reissue` (`provisioning.link_reissue`), sets a new password and mints a new link. A link series is
  never reopened automatically: no member is left with a link that works and a password nobody holds, and none is sent
  a second credential unseen. `delivery_history_problem` exempts exactly the supervised recoveries named below.

"Invitation accepted by the mail server", "link presented", "credential set" and "access ready" are four facts;
only the last allows activation.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta
from email.utils import make_msgid
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models.functions import Now
from django.views.decorators.debug import sensitive_variables

from applications.links import SETUP_PATH
from applications.models import Application, Stage
from applications.stages import transition
from config.mail import from_header, reply_to
from correspondence.messages import verified_address
from workflow import ledger, onboarding_guard
from workflow.models import AutomationPause, PendingAction

from . import adapter, core, reveal
from . import credential_history as history
from .handlers import _Action
from .models import LIVE_SETUP, CredentialSetup, ProvisioningRequest

logger = logging.getLogger(__name__)
Status = PendingAction.Status

INVITE = "provision_invite"
SWEEP = "provision_setup_sweep"  # also the expiry check of an unused link (key setup_expire:...)
ACTIVATE = "provision_activate"
# The first-generation alternative to the link (034 row 39; `provisioning.password_welcome`): one round sets a
# generated password, checks it by an IMAP login and sends the welcome that carries it. P5-D-6 stays the default.
OTP_WELCOME = "provision_welcome_password"
SET_YOUR_OWN = "set_your_own"
ONE_TIME_PASSWORD = "one_time_password"
ONE_TIME_LINK = "one_time_link"
WELCOME_TEMPLATE = "provisioning_welcome"
ITEM_SETUP = "provisioning_setup_needs_staff"
# bbl.14.5: the history of a link series that a supervised reissue may follow (see `reissuable_link_series`).
# The names live in `credential_history` (dy7.9.7), which holds the rule the correspondence capture shares.
REISSUED = history.REISSUED
REVEAL_FAILED = history.REVEAL_FAILED
EXPIRED_UNOPENED = "expired_unopened"
LOST_REVEAL = history.LOST_REVEAL
DECRYPT_FAILED = history.DECRYPT_FAILED
# 9kg.118: a link round cancelled before any provider call because no link welcome template was approved.
REFUSED_EVENT = "provisioning_welcome_password_refused"
NO_LINK_TEMPLATE = "no_approved_link_welcome_template"
# The only actor that may record a lost-reveal reissue: the owner command's own pair (`provisioning.link_reissue`).
LINK_REISSUE_ACTOR = history.LINK_REISSUE_ACTOR
# The reveal failures a new round recovers. `reveal_key_unavailable` is not one: a new round could not seal either, so
# the custody key must be restored first.
DECRYPT_FAILURES = (
    history.DECRYPT_FAILURES
)  # a test holds these equal to reveal.FAILED, INVALID and TOKEN
ITEM_ACTIVATION = "provisioning_activation_blocked"
REVEAL_EFFECT = "provision_reveal_password"  # the onboarding guard's name for the reveal (an EXEMPT effect, not a ledger kind)
SUBJECT = "Set the password for your new mailbox"
BODY = (
    "Hello {name},\n\nYour mailbox has been created. Choose its password here (the link works once and expires):\n\n"
    "{link}\n\nIf you did not expect this message, ignore it.\n"
)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def setup_link(token: str) -> str:
    return f"{settings.CATALYST_PUBLIC_BASE_URL}{SETUP_PATH}{token}/"


def mode_for(recipient: str) -> str:
    """The credential mode a new series for this verified recipient opens in. The global setting, except for a recipient on
    the link-mode canary list (`CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS`, at most three, parity profile only; bbl.14.6),
    whose series open in `one_time_link` so one synthetic case runs the real path before the global flip. Addresses are
    compared in lower case, and only an ASCII recipient can match (a look-alike character never does); a malformed
    setting names nobody (the start-up guard refuses it first)."""
    listed = getattr(settings, "CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS", ())
    if (
        recipient
        and recipient.isascii()  # U+212A (Kelvin sign) lower-cases to ASCII "k": a look-alike never matches
        and isinstance(listed, (list, tuple))
        and recipient.strip().lower()
        in {item.strip().lower() for item in listed if isinstance(item, str)}
    ):
        return ONE_TIME_LINK
    return settings.CATALYST_PROVISIONING_CREDENTIAL_MODE


def _outside_company(address: str) -> bool:
    domain = settings.CATALYST_PROVISIONING_DOMAIN.lower()
    return bool(address) and not (
        domain and address.lower().rsplit("@", 1)[-1] == domain
    )


def recipient_problem(application, setup) -> str:
    """023 11.8: at send time and at redemption the recipient is still the current verified contact, outside the
    company domain."""
    from correspondence.staff_items import identity_held

    if identity_held(application):
        return core.STAFF_ITEM_OPEN
    current = verified_address(application)
    if not current or current != setup.recipient or not _outside_company(current):
        return "recipient_changed"
    return ""


def _setup_rows(application):
    """The case's credential series as the plain rows `credential_history` reads."""
    return [
        {
            "pk": pk,
            "request": str(request),
            "series": series,
            "state": state,
            "token": token != "",
            "attempts": attempts,
            "mode": mode,
            "revealed": revealed is not None,
        }
        for pk, request, series, state, token, attempts, mode, revealed in CredentialSetup.objects.filter(
            request__application=application
        ).values_list(
            "pk",
            "request__public_id",
            "series",
            "state",
            "token_sha256",
            "set_attempts",
            "mode",
            "revealed_at",
        )
    ]


def _history_events(application):
    return list(
        application.events.filter(kind__in=history.KINDS).values_list(
            "kind", "data", "actor_type", "actor_ref"
        )
    )


def reissuable_link_series(application) -> dict[tuple[str, int], int]:
    """The link series of this case whose earlier delivery a supervised reissue may follow, as {(request, series): pk}.
    The password of each is known to nobody and its link opens nothing:

    - (a) it expired unopened: `expired`, `revealed_at` NULL and its `provisioning_setup_expired` event;
    - (b) its reveal committed but the response was lost: `completed` with `revealed_at` set, and only after the owner
      command recorded a reissue for it with an approval reference, on the member's request;
    - (c) it was closed because its sealed password could not be opened: `superseded` with `revealed_at` NULL, a
      `provisioning_password_reveal_failed` event and the `reveal_decrypt_failed` supersede the owner command writes.

    Nothing else is relaxed: every other series, and every other event, still counts as delivered or unresolved
    (December 6 owner decision: a missing receipt never establishes absence). The rule is
    `credential_history.recoverable_link_series`, over this case's rows."""
    return history.recoverable_link_series(
        _setup_rows(application), _history_events(application)
    )


def cancelled_for_missing_template(request, setup) -> bool:
    """True when this link series was cancelled before any provider call only because no link welcome template was
    approved: no counted round (`set_attempts` 0, no `set_started_at`), no reveal, no token, and its own refusal event
    with that one reason. `link_reissue.stale_kind` and `counted_series` both read it, so they never disagree."""
    return (
        setup.mode == ONE_TIME_LINK
        and setup.state == "cancelled"
        and setup.set_attempts == 0
        and setup.set_started_at is None
        and setup.revealed_at is None
        and setup.token_sha256 == ""
        and request.application.events.filter(
            kind=REFUSED_EVENT,
            data__reason=NO_LINK_TEMPLATE,
            data__request=str(request.public_id),
            data__series=setup.series,
        ).exists()
    )


def _ended_only_by_login_outage(request, setup) -> bool:
    """True when this series was superseded only because the login host did not answer, and nothing was sent: state
    `superseded`, no reveal, no completion, no token (no link was minted), every `provisioning_setup_superseded` event
    of its own carries the outage code (and there is one), and it has none of the events `delivery_history_problem`
    reads as a delivery (`provisioning_welcome_password_sent`, `provisioning_setup_invited`,
    `provisioning_setup_completed`). The database already forbids a reveal or completion time on a superseded row
    (`setup_revealed_consistent`, `setup_completed_consistent`); the two checks here only restate that."""
    from .password_welcome import OUTAGE

    if (
        setup.state != "superseded"
        or setup.revealed_at is not None
        or setup.completed_at is not None
        or setup.token_sha256 != ""
    ):
        return False
    own = request.application.events.filter(
        data__request=str(request.public_id), data__series=setup.series
    )
    codes = set(
        own.filter(kind="provisioning_setup_superseded").values_list(
            "data__code", flat=True
        )
    )
    return (
        codes == {OUTAGE}
        and not own.filter(
            kind__in=(
                "provisioning_welcome_password_sent",
                "provisioning_setup_invited",
                "provisioning_setup_completed",
            )
        ).exists()
    )


def counted_series(request) -> int:
    """How many of the request's series count toward the link reissue bound: every series that may have reached the
    member. A series is left out only when the record proves nothing was delivered, by one of two clauses and no other:
    it was cancelled before any provider call for the missing link welcome template (`cancelled_for_missing_template`),
    or it ended only by the login-host outage with no welcome sent (`_ended_only_by_login_outage`). A series whose facts
    are missing or ambiguous counts (December 6 owner decision: a missing receipt never establishes absence). Not used by
    `_supersede_and_reopen`, whose bound counts every series to stop the automatic loop during an outage; nor by
    `_reopen_after`, because an expired series is itself delivery history that `open_setup` refuses, so counting less
    there would change nothing; nor by the staff `reissue`, which is unbounded."""
    return sum(
        1
        for setup in request.setups.all()
        if not (
            cancelled_for_missing_template(request, setup)
            or _ended_only_by_login_outage(request, setup)
        )
    )


def proven_link_replacement(request, setup) -> bool:
    """Activation evidence only. Never authorizes delivery or another reveal.

    Accept only a contiguous history on this same request, ending in one revealed
    replacement after an unopened expiry or after a round closed only by the login-host
    outage (bbl.25.35). Match every receipt exactly once.
    """
    app = request.application
    ref = str(request.public_id)
    rows = sorted(_setup_rows(app), key=lambda row: row["series"])
    if (
        len(rows) < 2
        or rows[-1]["pk"] != setup.pk
        or setup.state != "completed"
        or setup.mode != history.ONE_TIME_LINK
        or not setup.revealed_at
        or not setup.completed_at
        or recipient_problem(app, setup)
        or any(
            row["request"] != ref or row["series"] != i for i, row in enumerate(rows)
        )
    ):
        return False
    reveal = "provisioning_password_revealed"
    events = list(
        app.events.filter(kind__in=(*history.KINDS, reveal)).values_list(
            "kind", "data", "actor_type", "actor_ref"
        )
    )
    return _replacement_receipts(request, setup, rows, events)


def _staff_reopened_link(request, series):
    """The staff reissue path records opening and resolution in one transaction, and no REISSUED event."""
    from correspondence.models import StaffItem

    events = request.application.events
    openings = list(
        events.filter(
            kind="provisioning_setup_opened",
            data__request=str(request.public_id),
            data__series=series + 1,
        )[:2]
    )
    if len(openings) != 1:
        return False
    opened = openings[0]
    import re

    if (
        opened.actor_type != "system"
        or not re.fullmatch(r"user:[1-9][0-9]*", opened.actor_ref)
        or opened.data.get("mode") != history.ONE_TIME_LINK
    ):
        return False
    items = StaffItem.objects.filter(
        application=request.application,
        status="resolved",
        reason_code=ITEM_SETUP,
        dedupe_key=f"provisioning:{request.public_id}",
    ).values_list("public_id", flat=True)
    resolutions = [
        event.data.get("item")
        for event in events.filter(
            kind="staff_item_resolved",
            data__reason=ITEM_SETUP,
            data__resolution="reissued",
            actor_type="staff",
            actor_ref=opened.actor_ref,
        )
        if opened.recorded_atomically_with(event)
    ]
    return len(resolutions) == 1 and resolutions[0] in [str(item) for item in items]


def _replacement_receipts(request, setup, rows, events):
    """Verify the single replacement against all case events, including orphan events."""
    from collections import Counter
    from workflow import standing_backfill
    from .link_reissue import APPROVAL_REF

    ref = str(request.public_id)
    reveal = "provisioning_password_revealed"
    recovered = history.recoverable_link_series(rows, events)
    unresolved, orphan = history.unresolved_series(
        rows, events, recovered, current=(setup.pk, ref, setup.series)
    )
    if unresolved or orphan:
        return False
    before = request.setups.filter(pk=rows[-2]["pk"]).first()
    if not (
        (recovered and rows[-2]["state"] == "expired")
        or (before is not None and _ended_only_by_login_outage(request, before))
    ):
        # bbl.25.35: the round before the completed one either expired unopened, or was closed only because the login
        # host did not answer (nothing was sent for it, and the welcome step opened this round by itself).
        return False
    expected = Counter([(history.SENT, setup.series), (reveal, setup.series)])
    previous = request.setups.in_bulk([row["pk"] for row in rows[:-1]])
    for row in rows[:-1]:
        series = row["series"]
        prior = previous.get(row["pk"])
        if prior is None or prior.recipient != setup.recipient:
            return False
        if row["revealed"]:
            return False
        if row["state"] == "expired" and (ref, series) in recovered:
            expected.update([(history.SENT, series), (history.EXPIRED, series)])
            if not _staff_reopened_link(request, series):
                expected[history.REISSUED, series] += 1
        elif cancelled_for_missing_template(request, prior):
            if not _staff_reopened_link(request, series):
                expected[history.REISSUED, series] += 1
        elif _ended_only_by_login_outage(request, prior):
            expected[history.SUPERSEDED, series] += 1
        else:
            return False
    for kind, data, actor_type, actor in events:
        if (
            not isinstance(data, dict)
            or data.get("request") != ref
            or type(data.get("series")) is not int
        ):
            return False
        series = data["series"]
        if not expected[kind, series]:
            return False
        expected[kind, series] -= 1
        if kind == reveal and (actor_type, actor) != ("system", "applicant"):
            return False
        if kind == history.SENT and (
            data.get("armed") is not True or data.get("delivery") != "link"
        ):
            return False
        if kind == history.REISSUED:
            code = (
                "expired_unopened"
                if rows[series]["state"] == "expired"
                else "template_missing"
            )
            approval = data.get("approval_ref")
            if data.get("code") != code or not (
                (
                    (actor_type, actor) == ("system", history.LINK_REISSUE_ACTOR)
                    and isinstance(approval, str)
                    and APPROVAL_REF.fullmatch(approval)
                    and approval != "dry-run"
                )
                or (
                    (actor_type, actor, approval)
                    == (
                        standing_backfill.ACTOR_TYPE,
                        standing_backfill.ACTOR,
                        standing_backfill.STANDING_APPROVAL,
                    )
                )
            ):
                return False
    return not any(expected.values())


def delivery_history_problem(application, setup=None, *, for_redemption=False):
    """A later series/request cannot erase an earlier credential exchange's receipt.

    Redeeming this exact invitation is its intended purpose. Other accepted or
    unresolved sends for the case still block. OTP failures known to precede SMTP
    may still follow the existing, bounded retry and owner recovery contracts.

    bbl.14.5: the one exception is a link series that `reissuable_link_series` names (an unopened expiry, a reveal whose
    response was lost and a series closed because its password could not be opened): its sent event and its row no
    longer count, so a supervised reissue can open the next series. Without that, an unopened link would strand the
    member behind this guard.
    """
    rows, events = _setup_rows(application), _history_events(application)
    recoverable = history.recoverable_link_series(rows, events)
    # The rule is `credential_history.history_problem`, shared with the correspondence capture (dy7.9.7).
    return history.history_problem(
        rows,
        events,
        recoverable,
        current=(
            None
            if setup is None
            else (setup.pk, str(setup.request.public_id), setup.series)
        ),
        for_redemption=for_redemption,
    )


def open_setup(
    request, actor_ref: str, actor_type: str = "system"
) -> CredentialSetup | None:
    """Inside the caller's transaction, with the application and request locked. The recipient is the verified
    external address now, never the new mailbox or any company-domain address. `actor_type` is what the opening event
    records for `actor_ref`: system for the worker and the owner's commands, agent when Bob opens (a28.9)."""
    if request.method != ProvisioningRequest.Method.API:
        # The set-your-own-password flow needs the API (P5-D-6 option a). On the checklist path the credential is
        # the owner's separately approved contingency (option b): staff are told, nothing is sent.
        core.item(ITEM_SETUP, request)
        return None
    if delivery_history_problem(request.application):
        core.item(ITEM_SETUP, request)
        return None
    recipient = verified_address(request.application)
    if not recipient or not _outside_company(recipient):
        core.item(ITEM_SETUP, request)
        return None
    series = request.setups.count()
    mode = mode_for(
        recipient
    )  # fixed on the row: a later switch never changes a live series
    if mode not in (SET_YOUR_OWN, ONE_TIME_PASSWORD, ONE_TIME_LINK):
        # A setting that reached here despite the start-up guard opens no series: fail closed, staff are told.
        core.item(ITEM_SETUP, request)
        return None
    setup = CredentialSetup.objects.create(
        request=request, series=series, recipient=recipient, mode=mode
    )
    core.set_status(request, "setup_pending")
    if mode in (ONE_TIME_PASSWORD, ONE_TIME_LINK):
        # bbl.14.4: a link series takes the worker round too (set, prove by IMAP login, then the link welcome), never
        # the invitation handler, which refuses it.
        core.enqueue(OTP_WELCOME, request, f"otp_welcome:{setup.public_id}:{series}")
    else:
        core.enqueue(INVITE, request, f"setup_invite:{setup.public_id}:{series}")
    core.record(
        request.application,
        "provisioning_setup_opened",
        {"request": str(request.public_id), "series": series, "mode": mode},
        actor_ref,
        actor_type=actor_type,
    )
    return setup


def _supersede_and_reopen(setup, request, actor_ref: str, code: str) -> None:
    """A series that cannot be trusted any more is superseded; a new one opens, bounded, then staff decide."""
    CredentialSetup.objects.filter(
        pk=setup.pk, state__in=(*LIVE_SETUP, "invitation_uncertain", "set_uncertain")
    ).update(state="superseded", updated_at=Now())
    core.record(
        request.application,
        "provisioning_setup_superseded",
        {"request": str(request.public_id), "series": setup.series, "code": code},
        actor_ref,
    )
    if request.status != "setup_pending":
        return  # superseded, stopped or otherwise moved on: a late sweep never reopens it
    if (
        request.setups.count() >= settings.CATALYST_SETUP_INVITE_MAX_SERIES
        or request.stop_requested_at is not None
    ):
        core.item(ITEM_SETUP, request)
        return
    open_setup(request, actor_ref)


# --- the invitation ---------------------------------------------------------------------------------------------


class SendSetupInvitation(_Action):
    kind = INVITE
    automated = True
    redeliverable = False  # a lost result is never repeated with the same token: the series is superseded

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
                    setup.state == "invitation_sending"
                ):  # a crash after the send: the outcome is unknown
                    CredentialSetup.objects.filter(pk=setup.pk).update(
                        state="invitation_uncertain", updated_at=Now()
                    )
                    _supersede_and_reopen(
                        setup,
                        request,
                        f"pending_action:{claim.id}",
                        "earlier_send_unknown",
                    )
                    ledger.finish(
                        claim, self, status=Status.DONE, error="earlier_send_unknown"
                    )
                    return
                if setup.mode == ONE_TIME_LINK:
                    # bbl.14.4: a link series is sent by the worker round (`provision_welcome_password`) only. This
                    # handler would mint a set-your-own token for it; it sends nothing, and staff are told because the
                    # series was routed here by mistake and would otherwise wait unseen.
                    core.item(ITEM_SETUP, request, claim_id=claim.id)
                    ledger.finish(
                        claim,
                        self,
                        status=Status.DONE,
                        error="link_series_not_invitable",
                    )
                    return
                if (
                    setup.state != "invitation_pending"
                    or request.status != "setup_pending"
                ):
                    ledger.finish(
                        claim, self, status=Status.DONE, error="nothing_to_send"
                    )
                    return
                if self._onboarding_wait(claim, application, setup.public_id):
                    return
                problem = core.database_problem(
                    application, request
                ) or recipient_problem(application, setup)
                if problem in core.MAIL_WAITS:
                    self._wait_for_mail(claim, problem)
                    return
                if problem:
                    CredentialSetup.objects.filter(pk=setup.pk).update(
                        state="cancelled", updated_at=Now()
                    )
                    core.item(ITEM_SETUP, request, claim_id=claim.id)
                    ledger.finish(claim, self, status=Status.DONE, error=problem)
                    return
                CredentialSetup.objects.filter(pk=setup.pk).update(
                    state="invitation_sending", updated_at=Now()
                )
        except ledger.LeaseLost:
            return
        if transaction.get_connection().in_atomic_block:
            raise RuntimeError("refusing to send inside a transaction")
        token = secrets.token_urlsafe(32)  # minted now; only its hash is ever stored
        digest = token_hash(token)
        message = EmailMessage(
            subject=SUBJECT,
            to=[setup.recipient],
            from_email=from_header(),
            reply_to=reply_to(),
            body=BODY.format(
                name=setup.request.application.display_name, link=setup_link(token)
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
                "action %s: setup invitation send failed (%s)",
                claim.id,
                type(exc).__name__,
            )
            sent = False
        del token, message
        try:
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error="" if sent else "send_uncertain",
                write=lambda: self._result(claim, setup, digest, sent),
            )
        except Exception as exc:
            raise ledger.LeftForRecovery from exc

    def _result(self, claim, setup, digest, sent) -> None:
        setup = CredentialSetup.objects.select_related("request__application").get(
            pk=setup.pk
        )
        request = setup.request
        actor = f"pending_action:{claim.id}"
        if not sent:
            # Never reconciled by evidence: the old token (never stored) is dead; a new series mints a new one.
            CredentialSetup.objects.filter(pk=setup.pk).update(
                state="invitation_uncertain", updated_at=Now()
            )
            _supersede_and_reopen(setup, request, actor, "send_uncertain")
            return
        if not CredentialSetup.objects.filter(
            pk=setup.pk, state="invitation_sending"
        ).update(
            state="invited",
            token_sha256=digest,
            updated_at=Now(),
            expires_at=Now() + timedelta(seconds=settings.CATALYST_SETUP_LINK_SECONDS),
        ):
            return
        # An unused link ends visibly: at expiry it is `expired` and a new series opens (bounded), never a stall.
        core.enqueue(
            SWEEP,
            request,
            f"setup_expire:{setup.public_id}:0",
            due_in=timedelta(seconds=settings.CATALYST_SETUP_LINK_SECONDS),
        )
        core.record(
            request.application,
            "provisioning_setup_invited",
            {"request": str(request.public_id), "series": setup.series},
            actor,
        )


# --- the applicant's page ---------------------------------------------------------------------------------------


class SetupRefused(Exception):
    """One uniform refusal for an unknown, used, expired, cancelled or superseded link (no enumeration)."""


def live_setup(token: str, *, link: bool = False):
    """The setup a token opens, or None. Never consumes the token (a GET or a link preview is harmless).

    `link=False` is the set-your-own page: a `one_time_link` series is never returned, so its token can neither be
    used to choose a password nor tell a caller that the token is real. `link=True` is the reveal page and returns
    only a `one_time_link` series (bbl.14.4)."""
    if not token or len(token) > 100:
        return None
    rows = CredentialSetup.objects.select_related(
        "request__application", "request__reservation"
    ).filter(token_sha256=token_hash(token), state__in=("invited", "presented"))
    setup = (
        rows.filter(mode=ONE_TIME_LINK) if link else rows.exclude(mode=ONE_TIME_LINK)
    ).first()
    if (
        setup is None
        or setup.request.stop_requested_at is not None
        or setup.request.status != "setup_pending"
    ):
        return None
    if recipient_problem(setup.request.application, setup):
        return None
    if CredentialSetup.objects.filter(pk=setup.pk, expires_at__lte=Now()).exists():
        return None
    return setup


def mark_presented(setup) -> None:
    CredentialSetup.objects.filter(pk=setup.pk, state="invited").update(
        state="presented", updated_at=Now()
    )


@sensitive_variables("password")
def set_password(token: str, password: str) -> str:
    """The protocol of 023 11.5. Returns "completed" or "retry" (a definite rejection: choose again), or raises
    SetupRefused. The password is never stored, logged or kept beyond this call."""
    setup = live_setup(token)
    if setup is None:
        raise SetupRefused
    if not (8 <= len(password) <= 72):
        return "retry"
    with transaction.atomic():
        application, request = core.lock(setup.request.application_id, setup.request_id)
        setup = CredentialSetup.objects.select_for_update(of=("self",)).get(pk=setup.pk)
        if (
            setup.state not in ("invited", "presented")
            or setup.mode
            == ONE_TIME_LINK  # bbl.14.4: a link series has no password to choose
            or setup.token_sha256 != token_hash(token)
            or onboarding_guard.problem(
                application, "provision_set_password", input_ref=str(setup.public_id)
            )
            or request.status != "setup_pending"
            or core.database_problem(application, request)
            or recipient_problem(
                application, setup
            )  # re-checked at redemption (023 11.8)
            or CredentialSetup.objects.filter(
                pk=setup.pk, expires_at__lte=Now()
            ).exists()
        ):
            raise SetupRefused
        CredentialSetup.objects.filter(pk=setup.pk).update(
            state="set_pending",
            set_started_at=Now(),
            set_attempts=setup.set_attempts + 1,
            updated_at=Now(),
        )
        core.enqueue(
            SWEEP,
            request,
            f"setup_sweep:{setup.public_id}:{setup.set_attempts + 1}",
            due_in=timedelta(seconds=settings.CATALYST_SETUP_SET_TIMEOUT_SECONDS),
        )
    try:
        adapter.host().set_password(
            request.reservation.domain, request.reservation.local_part, password
        )
        result = None
    except adapter.AdapterError as exc:
        result = adapter.AdapterError(
            exc.code, sent=exc.sent, status=exc.status
        )  # no traceback holds the password
        del exc
    except Exception as exc:
        logger.error(
            "setup %s: the credential operation raised %s",
            setup.public_id,
            type(exc).__name__,
        )
        result = adapter.AdapterError("handler_error", sent=True)
    del password
    outcome = "refused"
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        current = CredentialSetup.objects.select_for_update(of=("self",)).get(
            pk=setup.pk
        )
        if (
            current.state != "set_pending"
        ):  # the sweep already called it uncertain: keep that
            outcome = "refused"
        elif result is None:
            CredentialSetup.objects.filter(pk=setup.pk).update(
                state="completed", completed_at=Now(), updated_at=Now()
            )
            if request.stop_requested_at is None:
                core.set_status(request, "setup_complete")
                core.enqueue(ACTIVATE, request, f"activate:{request.public_id}")
            core.record(
                application,
                "provisioning_setup_completed",
                {"request": str(request.public_id)},
                "applicant",
            )
            outcome = "completed"
        elif (
            not result.unknown and result.status == 400
        ):  # the server refused this choice: choose again, bounded
            if current.set_attempts >= settings.CATALYST_SETUP_SET_ATTEMPTS:
                _supersede_and_reopen(
                    current, request, "applicant", "set_attempts_exhausted"
                )
                outcome = "refused"
            else:
                CredentialSetup.objects.filter(pk=setup.pk).update(
                    state="presented", updated_at=Now()
                )
                outcome = "retry"
        else:  # unknown: never read back; a new invitation lets the applicant choose again
            CredentialSetup.objects.filter(pk=setup.pk).update(
                state="set_uncertain", updated_at=Now()
            )
            _supersede_and_reopen(current, request, "applicant", "set_uncertain")
            outcome = "refused"
    if outcome == "refused":  # raised after the commit, so the recorded outcome stands
        raise SetupRefused
    return outcome


class _RevealUnreadable(Exception):
    """The sealed password of a live link series could not be opened; `code` is a `provisioning.reveal` reason code
    (never a value). Raised inside the reveal transaction so nothing it began is kept."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _restore_hold() -> bool:
    """A restored database holds the whole pipeline until the post-restore review has superseded every outstanding link
    (`config.post_restore`). A link that is live in a restored row may have been opened before the backup was taken."""
    from config.backup import RESTORE_HOLD

    return AutomationPause.objects.filter(
        subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
    ).exists()


@sensitive_variables("token", "password", "ciphertext")
def reveal_password(token: str) -> str:
    """The reveal page's POST (bbl.14.4; owner decision 2026-12-11): the mailbox password of a `one_time_link` series,
    shown once, and the member becomes active.

    One transaction, in the project's lock order (application, request, setup): every check is made again under the
    lock (state live, token hash equal in constant time, expiry on the database clock, request still awaiting the
    credential, case still in provisioning, no restore hold, the effect boundary, the current verified recipient and the
    onboarding guard), the sealed password is opened in memory with the unhashed token, and only then is the series
    completed (the database destroys the ciphertext in the same statement, migration 0011), the request marked
    `setup_complete`, `provision_activate` queued (the existing activation, with its own fresh Documenso read and
    checks) and `provisioning_password_revealed` recorded. A second POST, or a concurrent one, finds the series
    completed and is refused: exactly one reveal. No grace and no second view.

    A password that cannot be opened (a custody key that changed, a blob that does not authenticate, a missing one) does
    not consume the link: the transaction is rolled back, a second small transaction opens one staff item and records
    the reason code once per series, and the caller gets the same refusal as any other. Every refusal is
    `SetupRefused`; the password is only ever the return value and is never stored, logged or journaled here.

    Acting-CTO decisions, 2026-12-13: the reveal is EXEMPT from the seven-source receipt (workflow/onboarding_sources)
    because the receipt gate ran on the worker round that set and sent the credential; the reveal only exposes what that
    verified round produced, and the guard still rechecks identity, ambiguity, holds and the series' own welcome event.
    A lost reveal response (the page shown, the password not seen) is not repeated: the member gets a fresh link with a
    fresh password through `provisioning_link_reissue` (bbl.14.5)."""
    found = live_setup(token, link=True)
    if found is None:
        raise SetupRefused
    digest = token_hash(token)
    unreadable = ""
    try:
        with transaction.atomic():
            application, request = core.lock(
                found.request.application_id, found.request_id
            )
            setup = CredentialSetup.objects.select_for_update(of=("self",)).get(
                pk=found.pk
            )
            if (
                setup.mode != ONE_TIME_LINK
                or setup.state not in ("invited", "presented")
                or not hmac.compare_digest(setup.token_sha256.encode(), digest.encode())
                or CredentialSetup.objects.filter(
                    pk=setup.pk, expires_at__lte=Now()
                ).exists()
                or request.status != "setup_pending"
                or request.stop_requested_at is not None
                or application.stage != Stage.PROVISIONING
                or _restore_hold()
                or core.database_problem(application, request)
                or recipient_problem(application, setup)
                or onboarding_guard.problem(
                    application, REVEAL_EFFECT, input_ref=str(setup.public_id)
                )
            ):
                raise SetupRefused
            ciphertext = (
                CredentialSetup.objects.filter(pk=setup.pk)
                .values_list("reveal_ciphertext", flat=True)
                .get()
            )
            try:
                if ciphertext is None:
                    raise reveal.RevealError(reveal.INVALID)
                password = reveal.open_sealed(
                    ciphertext,
                    token=token,
                    public_id=setup.public_id,
                    token_sha256=setup.token_sha256,
                )
            except reveal.RevealError as exc:
                raise _RevealUnreadable(exc.code) from None
            if not CredentialSetup.objects.filter(
                pk=setup.pk, state__in=("invited", "presented")
            ).update(
                state="completed",
                completed_at=Now(),
                revealed_at=Now(),
                updated_at=Now(),
            ):
                raise SetupRefused
            core.set_status(request, "setup_complete")
            core.enqueue(ACTIVATE, request, _activation_key(request))
            core.record(
                application,
                "provisioning_password_revealed",
                {"request": str(request.public_id), "series": setup.series},
                "applicant",
            )
    except _RevealUnreadable as failed:
        unreadable = failed.code
    if unreadable:
        _reveal_unreadable(found, unreadable)
        raise SetupRefused
    return password


def _activation_key(request) -> str:
    """The ledger key of the activation this reveal queues: the usual one, or a numbered one when the request already
    queued an activation (a reissued link whose earlier series was revealed, bbl.14.5), as `retry_activation` numbers
    its own. A key that is taken would otherwise fail the reveal after the password was opened."""
    key = f"activate:{request.public_id}"
    if not PendingAction.objects.filter(idempotency_key=key).exists():
        return key
    n = PendingAction.objects.filter(
        kind=ACTIVATE, input_ref=str(request.public_id)
    ).count()
    return f"{key}:{n}"


def _reveal_unreadable(found, code: str) -> None:
    """After the rolled-back reveal: one open staff item for the case, and the reason code recorded once per series."""
    with transaction.atomic():
        application, request = core.lock(found.request.application_id, found.request_id)
        core.item(ITEM_SETUP, request)
        if not application.events.filter(
            kind="provisioning_password_reveal_failed",
            data__request=str(request.public_id),
            data__series=found.series,
            data__code=code,
        ).exists():
            core.record(
                application,
                "provisioning_password_reveal_failed",
                {
                    "request": str(request.public_id),
                    "series": found.series,
                    "code": code,
                },
                "applicant",
            )


class SweepSetup(_Action):
    """Protective. `setup_sweep:<setup>:<attempt>`: a `set_pending` of that same attempt, older than the operation
    timeout, is `set_uncertain` (never read back) and a new series opens. `setup_expire:<setup>:0`: an unused link
    past its expiry is `expired` and a new series opens. Both bounded by the series limit, then staff. A one_time_link
    series that expires opens one staff item instead and no series (bbl.14.5): see `reissuable_link_series`."""

    kind = SWEEP

    def run(self, claim) -> None:
        key = self._key(claim)
        mode, setup_id, n = (key.split(":") + ["", "", ""])[:3]

        def write():
            setup = (
                CredentialSetup.objects.select_related("request__application")
                .filter(public_id=setup_id)
                .first()
            )
            if setup is None:
                return
            actor = f"pending_action:{claim.id}"
            if mode == "setup_expire":
                if (
                    setup.state in ("invited", "presented")
                    and CredentialSetup.objects.filter(
                        pk=setup.pk, expires_at__lte=Now()
                    ).exists()
                ):
                    CredentialSetup.objects.filter(pk=setup.pk).update(
                        state="expired", updated_at=Now()
                    )
                    core.record(
                        setup.request.application,
                        "provisioning_setup_expired",
                        {
                            "request": str(setup.request.public_id),
                            "series": setup.series,
                        },
                        actor,
                    )
                    if setup.mode == ONE_TIME_LINK:
                        # bbl.14.5 (owner decision 2026-12-11): an unopened link is never reopened here. The database
                        # destroyed its sealed password with the state change, so nobody holds that password; staff
                        # are told once, and the next round (staff, or the owner command `provisioning_link_reissue`)
                        # sets a new password and mints a new link. A request that moved on opens nothing.
                        if setup.request.status == "setup_pending":
                            core.item(ITEM_SETUP, setup.request, claim_id=claim.id)
                    else:
                        _reopen_after(setup, setup.request, actor)
                return
            timeout = timedelta(seconds=settings.CATALYST_SETUP_SET_TIMEOUT_SECONDS)
            if (
                setup.state != "set_pending"
                or str(setup.set_attempts) != n
                or not CredentialSetup.objects.filter(
                    pk=setup.pk, set_started_at__lte=Now() - timeout
                ).exists()
            ):
                return  # a later attempt, or still within its time: not this sweep's business (security review)
            CredentialSetup.objects.filter(pk=setup.pk).update(
                state="set_uncertain", updated_at=Now()
            )
            _supersede_and_reopen(setup, setup.request, actor, "set_timed_out")

        ledger.finish(claim, self, status=Status.DONE, write=write)


def _reopen_after(setup, request, actor_ref: str) -> None:
    """After an expired (terminal) series: open a new one within the bound, else staff."""
    if request.status != "setup_pending":
        return  # superseded, stopped or otherwise moved on: a late expiry never reopens it
    if (
        request.setups.count() >= settings.CATALYST_SETUP_INVITE_MAX_SERIES
        or request.stop_requested_at is not None
    ):
        core.item(ITEM_SETUP, request)
        return
    open_setup(request, actor_ref)


def reissue(request_id: int, user, reason: str) -> CredentialSetup:
    """Staff, with a reason, send a fresh link after the bound was reached, a link expired or a recipient changed:
    any live series is superseded first. Never replays an old link."""
    from correspondence.models import StaffItem
    from correspondence.staff_items import resolve_item

    from . import services

    services.require(user, "operate_provisioning")
    note = services._reason(reason)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if request.status not in (
            "setup_pending",
            "verified",
        ):  # verified: no usable recipient when it was opened
            raise services.Refused("not_awaiting_setup")
        if request.method != ProvisioningRequest.Method.API:
            raise services.Refused(
                "checklist_credential_is_a_separate_contingency"
            )  # P5-D-6 option (b)
        problem = core.database_problem(
            application, request, handling_reason=ITEM_SETUP
        )
        if problem:
            raise services.Refused(problem)
        if request.setups.filter(state="set_pending").exists():
            raise services.Refused("set_in_progress")
        if request.setups.filter(state="invitation_sending").exists():
            raise services.Refused("invitation_in_flight")
        if reason := delivery_history_problem(application):
            raise services.Refused(reason)
        for pending in request.setups.filter(state="invitation_pending"):
            CredentialSetup.objects.filter(pk=pending.pk).update(
                state="superseded", updated_at=Now()
            )
            core.record(
                application,
                "provisioning_setup_superseded",
                {
                    "request": str(request.public_id),
                    "series": pending.series,
                    "code": "operator_reissue_before_dispatch",
                },
                services.actor(user),
            )
        setup = open_setup(request, services.actor(user))
        if setup is None:
            raise services.Refused("recipient_not_usable")
        for open_one in StaffItem.objects.filter(
            reason_code=ITEM_SETUP,
            dedupe_key=f"provisioning:{request.public_id}",
            status=StaffItem.Status.OPEN,
        ):
            resolve_item(
                open_one, code="reissued", actor_ref=services.actor(user), note=note
            )
    return setup


# --- activation -------------------------------------------------------------------------------------------------


class Activate(_Action):
    kind = ACTIVATE
    automated = True
    redeliverable = True  # one transaction, idempotent by the stage compare-and-set

    def run(self, claim) -> None:
        from agreements.completion import fresh_read_problem

        request = self._request(claim)
        if request is None or request.status != "setup_complete":
            ledger.finish(claim, self, status=Status.DONE, error="nothing_to_activate")
            return
        problem = fresh_read_problem(request.application)  # B6, outside any transaction
        if problem == "provider_unavailable":
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED,
                error=problem,
                refund_attempt=True,
                due_in=timedelta(
                    seconds=settings.CATALYST_PROVISIONING_RECONCILE_GRACE_SECONDS
                ),
            )
            return
        with transaction.atomic():
            application, request = core.lock(request.application_id, request.pk)
            if self._onboarding_wait(claim, application, request.public_id):
                return
            if not problem and core.automatically_released(application, request):
                hold = core.database_problem(application, request)
                if hold in core.MAIL_WAITS:
                    self._wait_for_mail(claim, hold)
                    return
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error=problem,
                write=lambda: self._activate(claim, request, problem),
            )

    def _activate(self, claim, request, fresh_problem) -> None:
        from correspondence.models import ApprovedMessage
        from correspondence.outbound import (
            Refused,
            _freeze,
            current_template_version,
            enqueue_send,
        )
        from correspondence.rendering import TemplateRefused

        application = Application.objects.get(pk=request.application_id)
        request = ProvisioningRequest.objects.select_related("reservation").get(
            pk=request.pk
        )
        actor = f"pending_action:{claim.id}"
        if application.stage != Stage.PROVISIONING:
            return  # already active, or no longer provisioning: nothing more (the lock is held, so this stands)
        problem = fresh_problem or core.database_problem(application, request)
        completed = (
            request.setups.filter(state="completed", completed_at__isnull=False)
            .order_by("-series")
            .first()
        )
        verified = application.events.filter(
            kind="provisioning_verified", data__request=str(request.public_id)
        ).exists()
        if not problem and (
            request.status != "setup_complete" or not (completed and verified)
        ):
            problem = "not_ready"
        # A one-time-password series already sent its welcome (the one carrying the credential, 034 row 39): activation
        # sends no second one. The link flow's welcome is frozen and queued here.
        # bbl.14.3: a one-time-link series sent its welcome (the link) in the worker round too.
        with_password = completed is not None and completed.mode in (
            ONE_TIME_PASSWORD,
            ONE_TIME_LINK,
        )
        version = None if with_password else current_template_version(WELCOME_TEMPLATE)
        if not problem and version is None and not with_password:
            problem = "no_approved_welcome_template"
        message = None
        if not problem and not with_password:
            try:  # the welcome is frozen first: no activation without a welcome to send (security review)
                message = _freeze(
                    application,
                    ApprovedMessage.Kind.WELCOME,
                    verified_address(application),
                    version,
                    {
                        "display_name": application.display_name,
                        "mailbox_address": request.reservation.address,
                    },
                    actor,
                    ApprovedMessage.Authority.SYSTEM_POLICY,
                )
            except (Refused, TemplateRefused) as exc:
                problem = f"welcome_refused_{type(exc).__name__.lower()}"
        if problem:
            core.item(ITEM_ACTIVATION, request, claim_id=claim.id)
            core.record(
                application,
                "provisioning_activation_refused",
                {"request": str(request.public_id), "reason": problem},
                actor,
            )
            return
        transition(
            application.pk,
            (Stage.PROVISIONING,),
            Stage.ACTIVE,
            event_kind="provisioning_activated",
            data={
                "request": str(request.public_id),
                "welcome": (
                    "sent_with_link"
                    if completed.mode == ONE_TIME_LINK
                    else "sent_with_password"
                )
                if with_password
                else "queued",
            },
            actor_ref=actor,
        )
        core.set_status(request, "active")
        from .community import activation_locked

        activation_locked(application)
        if message is not None:
            enqueue_send(
                message, 0
            )  # the P2 sender sends it later, outside this transaction, with its own checks


def retry_activation(request_id: int, user, reason: str) -> None:
    """Staff, with a reason, run activation again once its cause is fixed (for example the owner approved the
    welcome template). Every check runs again; nothing is forced."""
    from correspondence.models import StaffItem
    from correspondence.staff_items import resolve_item

    from . import services

    services.require(user, "operate_provisioning")
    note = services._reason(reason)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if request.status != "setup_complete":
            raise services.Refused("not_ready")
        n = PendingAction.objects.filter(
            kind=ACTIVATE, input_ref=str(request.public_id)
        ).count()
        core.enqueue(ACTIVATE, request, f"activate:{request.public_id}:{n}")
        for open_one in StaffItem.objects.filter(
            reason_code=ITEM_ACTIVATION,
            dedupe_key=f"provisioning:{request.public_id}",
            status=StaffItem.Status.OPEN,
        ):
            resolve_item(
                open_one, code="retried", actor_ref=services.actor(user), note=note
            )
