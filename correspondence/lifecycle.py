"""Lifecycle without the owner (039 slice E; P5-D-11 and P5-D-8 amended).

Bob, the onboarding agent, keeps three routine lifecycle steps off the owner's list. Each is gated on the authority
matrix (`config.authority.permitted`), refuses while the application is paused, and records actor type `agent` with
actor reference `agent:bob:lifecycle`:

- **Verification re-send** (`resend_verification`): when the active link expires, a new one is issued exactly as a
  staff resend does (`applications.services.reissue_challenge`), counted against the same
  CATALYST_VERIFICATION_RESEND_LIMIT. Only when the limit is used up (or a send is blocked) does the expiry sweep
  open the `verification_expired` item as before.
- **Administrative closure** (`close_verification_incomplete`, `close_inactive`): an unverified case whose last
  permitted link expired CATALYST_VERIFICATION_CLOSE_QUIET_DAYS ago, and a lapsed case quiet for
  CATALYST_INACTIVE_CLOSE_QUIET_DAYS, are closed through `provisioning.closure.close_locked` with outcome `closed`
  and reason `verification_incomplete` or `inactive`. Never a decline: a closed application frees the person's
  address, so they may apply again.
- **Withdrawal intent** (`send_withdrawal_confirmation`): a trusted reply whose own text (quotes stripped) states a
  withdrawal gets the one-time confirmation link, whose mail itself acknowledges the request. The click confirms;
  nothing is closed here. The matcher is deterministic and deliberately narrow; slice F replaces it with intent
  classification.
"""

import logging
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Max, Q
from django.db.models.functions import Now

from applications.models import (
    OPEN_STAGES,
    Application,
    ApplicationEvent,
    ContactChallenge,
    Stage,
)
from config import authority
from workflow.models import AutomationPause

logger = logging.getLogger(__name__)

ACTOR = authority.actor_ref("lifecycle")
AGENT = ApplicationEvent.ActorType.AGENT
VERIFICATION_INCOMPLETE = "verification_incomplete"
INACTIVE = "inactive"
WITHDRAWAL_INTENT_EVENT = "withdrawal_intent_detected"
BATCH = 200

_WITHDRAWAL = re.compile(
    r"\b(?:withdraw(?:ing|n)?\s+(?:my|the)\s+(?:application|request)"
    r"|(?:please\s+)?withdraw\s+me"
    r"|i\s+(?:would\s+like|want|wish)\s+to\s+withdraw"
    r"|(?:not|no\s+longer)\s+(?:going\s+to\s+)?proceed(?:ing)?"
    r"|decided\s+not\s+to\s+(?:proceed|continue|join|sign)"
    r"|no\s+longer\s+interested)\b",
    re.IGNORECASE,
)


def paused(application) -> bool:
    return AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists()


def withdrawal_intent(text: str) -> bool:
    """Whether the applicant's own words (quotes already stripped) state that they withdraw or will not proceed."""
    return bool(_WITHDRAWAL.search(text or ""))


# --- verification re-send ------------------------------------------------------------------------------------------


def try_resend(application) -> int | None:
    """Inside the caller's transaction with the application locked: re-issue the verification link for an expired one,
    as the agent, when permitted. Returns the resend number, or None when the caller should fall back to the staff
    item (not permitted, paused, a hard bounce, the wording withheld or the limit reached)."""
    from applications import notices
    from applications.services import reissue_challenge

    from .staff_actions import VERIFICATION_RESENT, resends_used
    from .staff_items import event, hard_bounce_open

    if not authority.permitted("resend_verification") or paused(application):
        return None
    if (
        application.contact_verified_at is not None
        or application.stage not in OPEN_STAGES
    ):
        return None
    if hard_bounce_open(application) or notices.verification_withheld():
        return None
    number = resends_used(application) + 1
    if number > settings.CATALYST_VERIFICATION_RESEND_LIMIT:
        return None
    reissue_challenge(application)
    event(
        application,
        VERIFICATION_RESENT,
        {
            "resend_number": number,
            "note": "agent: the previous link expired",
            "authority": authority.VERSION,
        },
        actor_type=AGENT,
        actor_ref=ACTOR,
    )
    return number


# --- administrative closure ----------------------------------------------------------------------------------------


def _close(application, reason: str, data: dict) -> bool:
    from provisioning import services as provisioning_services
    from provisioning.closure import close_locked

    try:
        close_locked(application, "closed", reason, ACTOR, AGENT)
    except provisioning_services.Refused as exc:
        logger.info("lifecycle closure refused (%s) for an application", exc)
        return False
    from .staff_items import event

    event(
        application,
        "administrative_closure",
        {"reason": reason, "authority": authority.VERSION, **data},
        actor_type=AGENT,
        actor_ref=ACTOR,
    )
    return True


def unverified_due():
    """Open, unverified applications with no live link whose newest link expired at least the quiet period ago and
    whose resends are used up."""
    cutoff = Now() - timedelta(days=settings.CATALYST_VERIFICATION_CLOSE_QUIET_DAYS)
    live = ContactChallenge.objects.filter(
        used_at__isnull=True, superseded_at__isnull=True, expires_at__gt=Now()
    )
    return (
        Application.objects.filter(
            stage__in=OPEN_STAGES, contact_verified_at__isnull=True
        )
        .exclude(pk__in=live.values("application_id"))
        .annotate(last_expiry=Max("challenges__expires_at"))
        .filter(last_expiry__lte=cutoff)
    )


def close_unverified(limit: int = BATCH) -> int:
    """Close each due unverified case as `verification_incomplete`, re-checked under the application lock."""
    from .staff_actions import resends_used

    if not authority.permitted("close_verification_incomplete"):
        return 0
    closed = 0
    for pk in list(
        unverified_due()
        .order_by("last_expiry", "pk")
        .values_list("pk", flat=True)[:limit]
    ):
        with transaction.atomic():
            application = Application.objects.select_for_update(of=("self",)).get(pk=pk)
            if (
                paused(application)
                or not unverified_due().filter(pk=pk).exists()
                or resends_used(application)
                < settings.CATALYST_VERIFICATION_RESEND_LIMIT
            ):
                continue
            closed += _close(
                application,
                VERIFICATION_INCOMPLETE,
                {"resends": resends_used(application)},
            )
    return closed


def inactive_due():
    from .lapse import LAPSED_EVENT

    cutoff = Now() - timedelta(days=settings.CATALYST_INACTIVE_CLOSE_QUIET_DAYS)
    return (
        Application.objects.filter(stage=Stage.LAPSED)
        .annotate(
            lapsed_at=Max("events__occurred_at", filter=Q(events__kind=LAPSED_EVENT))
        )
        .filter(
            Q(lapsed_at__lte=cutoff) | Q(lapsed_at__isnull=True, updated_at__lte=cutoff)
        )
    )


def close_inactive(limit: int = BATCH) -> int:
    """Close each lapsed case quiet past the second period as `inactive`, re-checked under the application lock."""
    if not authority.permitted("close_inactive"):
        return 0
    closed = 0
    for pk in list(inactive_due().order_by("pk").values_list("pk", flat=True)[:limit]):
        with transaction.atomic():
            application = Application.objects.select_for_update(of=("self",)).get(pk=pk)
            if paused(application) or not inactive_due().filter(pk=pk).exists():
                continue
            closed += _close(application, INACTIVE, {})
    return closed


# --- withdrawal intent ---------------------------------------------------------------------------------------------


def act_on_withdrawal_intent(application, message) -> bool:
    """Inside the caller's transaction with the application locked: for a trusted reply stating a withdrawal, queue
    the one-time confirmation link once per reply. True when a link was queued."""
    from provisioning import services as provisioning_services
    from provisioning.closure import withdrawal_link_locked

    from .processing import strip_quotes

    if message.trust_decision != "trusted" or not authority.permitted(
        "send_withdrawal_confirmation"
    ):
        return False
    if application.stage not in OPEN_STAGES or not withdrawal_intent(
        strip_quotes(message.derived_text)
    ):
        return False
    if ApplicationEvent.objects.filter(
        application=application,
        kind=WITHDRAWAL_INTENT_EVENT,
        data__message=str(message.public_id),
    ).exists():
        return False  # idempotent: one link per reply
    try:
        withdrawal_link_locked(
            application,
            ACTOR,
            "agent: withdrawal stated in a trusted reply",
            AGENT,
            data={"message": str(message.public_id)},
        )
    except provisioning_services.Refused:
        return False
    from .staff_items import event

    event(
        application,
        WITHDRAWAL_INTENT_EVENT,
        {"message": str(message.public_id), "authority": authority.VERSION},
        actor_type=AGENT,
        actor_ref=ACTOR,
    )
    return True
