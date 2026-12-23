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
from django.utils import timezone
from django.db import transaction
from django.db.models import CharField, Count, Exists, Min, OuterRef, Q, Subquery
from django.db.models.functions import Cast

from applications.models import (
    OPEN_STAGES,
    Application,
    ApplicationEvent,
    ContactChallenge,
    Stage,
)
from accounts import principals
from config import authority
from firstgen.models import ImportedCase
from workflow.models import AutomationPause

logger = logging.getLogger(__name__)

ACTOR = authority.actor_ref("lifecycle")
AGENT = ApplicationEvent.ActorType.AGENT
VERIFICATION_INCOMPLETE = "verification_incomplete"
INACTIVE = "inactive"
WITHDRAWAL_INTENT_EVENT = "withdrawal_intent_detected"
BATCH = 200

# First-person, declarative statements of intent only (independent review, 2026-12-02). Each sentence is tested on its
# own; a question, a conditional ("until", "unless", "if") or a negated withdrawal ("I don't want to withdraw") never
# counts.
_I = r"\bi(?:'m|\s+am|'ve|\s+have|'d|\s+would)?\s+"
_INTENT = re.compile(
    r"\bplease\s+withdraw\s+(?:me|my\s+(?:application|request))\b"
    rf"|{_I}(?:hereby\s+)?withdraw(?:ing)?\s+my\s+(?:application|request)\b"
    rf"|{_I}(?:like|want|wish)\s+to\s+withdraw\b"
    rf"|{_I}(?:now\s+)?decided\s+not\s+to\s+(?:proceed|continue|join|sign)\b"
    rf"|{_I}no\s+longer\s+interested\b"
    r"|\bi\s+(?:will|shall)\s+not\s+(?:be\s+)?proceed(?:ing)?\b"
    r"|\bi\s+won't\s+(?:be\s+)?proceed(?:ing)?\b"
    rf"|{_I}not\s+(?:going\s+to\s+)?proceed(?:ing)?\b",
    re.IGNORECASE,
)
_NEGATED_WITHDRAW = re.compile(
    r"\b(?:don't|do\s+not|doesn't|never|not)\s+(?:\w+\s+){0,3}withdraw", re.IGNORECASE
)
_CONDITIONAL = re.compile(r"\b(?:until|unless|if|before|whether)\b", re.IGNORECASE)
_QUESTION_START = re.compile(
    r"^\s*(?:can|could|may|might|should|shall|how|what|when|where|why|is|are|do|does|would|will)\b",
    re.IGNORECASE,
)
# An unmarked top-quote (Outlook and similar): everything from a "From:" header, an "Original Message" rule or a
# long underscore rule onward is the quoted thread, not the applicant's words.
_QUOTE_START = re.compile(
    r"^\s*(?:From:\s|-{2,}\s*Original Message|_{5,})", re.IGNORECASE | re.MULTILINE
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def paused(application) -> bool:
    return AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists()


def native_unstarted(application) -> bool:
    """The only cases the agent re-sends links for or closes as `verification_incomplete`: native (no
    first-generation import) and still `submitted`, never verified, nothing else started. An imported case can be
    contact-unverified while it is midway through signing (its contact check came after the import), so it keeps the
    staff item."""
    return (
        application.stage == Stage.SUBMITTED
        and application.contact_verified_at is None
        and not ImportedCase.objects.filter(application=application).exists()
    )


def withdrawal_intent(text: str) -> bool:
    """Whether the applicant's own words state, as a first-person declaration, that they withdraw or will not proceed.
    `>` quotes are expected to be stripped already; an unmarked top-quote block is cut here."""
    text = text or ""
    cut = _QUOTE_START.search(text)
    if cut:
        text = text[: cut.start()]
    for sentence in _SENTENCE.findall(text):
        sentence = sentence.strip()
        if not sentence or sentence.endswith("?") or _QUESTION_START.match(sentence):
            continue
        if _CONDITIONAL.search(sentence) or _NEGATED_WITHDRAW.search(sentence):
            continue
        if _INTENT.search(sentence):
            return True
    return False


# --- verification re-send ------------------------------------------------------------------------------------------


@transaction.atomic
def try_resend(application) -> int | None:
    """Inside the caller's transaction with the application locked: re-issue the verification link for an expired one,
    as the agent, when permitted. Returns the resend number, or None when the caller should fall back to the staff
    item (not permitted, paused, a hard bounce, the wording withheld or the limit reached)."""
    from applications import notices
    from applications.services import reissue_challenge

    from .staff_actions import VERIFICATION_RESENT, resends_used
    from .staff_items import event, hard_bounce_open

    application = Application.objects.select_for_update().get(pk=application.pk)
    if not principals.delegated("resend_verification") or paused(application):
        return None
    if not native_unstarted(application):
        return None  # an import or a case past intake keeps the staff item (production dry count, 2026-12-02)
    if hard_bounce_open(application) or notices.verification_withheld():
        return None
    latest = application.challenges.order_by("-created_at", "-id").first()
    if (
        latest is None
        or latest.used_at
        or latest.superseded_at
        or latest.expires_at > timezone.now()
    ):
        return None
    number = resends_used(application) + 1
    if number > settings.CATALYST_VERIFICATION_RESEND_LIMIT:
        return None
    from workflow.models import PendingAction

    challenge = reissue_challenge(application)
    send_id = PendingAction.objects.values_list("pk", flat=True).get(
        kind="send_verification",
        subject_id=application.public_ref,
        input_ref=str(challenge.public_id),
    )
    event(
        application,
        VERIFICATION_RESENT,
        {
            "pending_action_id": send_id,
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
    from provisioning.closure import close_administratively

    try:
        close_administratively(application.pk, reason)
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


def _without_open_closure_concerns(cases):
    """A queued or disputed incoming message cannot be counted as applicant silence."""
    from .models import InboundMessage, StaffItem
    from .staff_items import PROTECTIVE_REASONS

    disputed = StaffItem.objects.filter(
        application_id=OuterRef("pk"), status="open"
    ).filter(
        Q(reason_code__in=PROTECTIVE_REASONS)
        | Q(reason_code__startswith="agent_")
        | Q(
            reason_code__in=(
                "reply_needs_review",
                "unmatched_known_applicant",
                "address_change_reply",
                "owner_action_promised",  # bbl.22: the owner's promised step is not applicant silence
            )
        )
    )
    incoming = InboundMessage.objects.filter(
        application_id=OuterRef("pk"),
        status__in=(
            InboundMessage.Status.RECEIVED,
            InboundMessage.Status.AWAITING_PROCESSING,
        ),
    )
    return (
        cases.filter(~Exists(disputed), ~Exists(incoming))
        .exclude(address_changes__state="pending")
        .exclude(address_retentions__state="pending")
        .exclude(withdrawals__state__in=("pending", "sent", "uncertain", "expired"))
    )


def _sent_verification_challenges():
    from applications.confirmation import accepted_verification_sends

    receipt = accepted_verification_sends().filter(
        subject_id=OuterRef("application__public_ref"),
        input_ref=Cast(OuterRef("public_id"), CharField()),
    )
    # The database permits at most one unused, unsuperseded challenge per application.
    return ContactChallenge.objects.filter(
        used_at__isnull=True, superseded_at__isnull=True
    ).filter(Exists(receipt))


def last_link_delivered(application) -> bool:
    """The current link has a case- and challenge-bound backend acceptance receipt."""
    return _sent_verification_challenges().filter(application=application).exists()


def unverified_due():
    """Apply every eligibility condition before taking a bounded batch and again at commit."""
    from .staff_actions import VERIFICATION_RESENT

    current = _sent_verification_challenges().filter(application_id=OuterRef("pk"))
    pause = AutomationPause.objects.filter(
        subject_type="application", subject_id=OuterRef("public_ref")
    )
    through = collection_observed_through()
    cutoff = (through or timezone.now()) - timedelta(
        days=settings.CATALYST_VERIFICATION_CLOSE_QUIET_DAYS
    )
    cases = (
        Application.objects.filter(
            stage=Stage.SUBMITTED,
            contact_verified_at__isnull=True,
            first_generation__isnull=True,
        )
        .alias(
            last_expiry=Subquery(current.values("expires_at")[:1]),
            resend_count=Count("events", filter=Q(events__kind=VERIFICATION_RESENT)),
        )
        .filter(
            ~Exists(pause),
            last_expiry__lte=cutoff,
            resend_count__gte=settings.CATALYST_VERIFICATION_RESEND_LIMIT,
        )
    )
    return (
        _without_open_closure_concerns(cases) if through is not None else cases.none()
    )


def can_close_unverified(application):
    return unverified_due().filter(pk=application.pk).exists()


def close_unverified(limit: int = BATCH) -> int:
    """Close each due unverified case as `verification_incomplete`, re-checked under the application lock."""
    from .staff_actions import resends_used

    if not principals.delegated("close_verification_incomplete"):
        return 0
    closed = 0
    for pk in list(
        unverified_due()
        .order_by("last_expiry", "pk")
        .values_list("pk", flat=True)[:limit]
    ):
        with transaction.atomic():
            application = Application.objects.select_for_update(of=("self",)).get(pk=pk)
            closed += _close(
                application,
                VERIFICATION_INCOMPLETE,
                {"resends": resends_used(application)},
            )
    return closed


def collector_freshness() -> timedelta:
    """How old the completed-collection watermark may be before the collector counts as behind: the poll interval times
    `CATALYST_MAIL_COLLECTOR_STALE_FACTOR`. One definition for the health view, the observation window below and the
    reminders' stale-collector check (bbl.17)."""
    return timedelta(
        seconds=settings.CATALYST_MAIL_POLL_SECONDS
        * settings.CATALYST_MAIL_COLLECTOR_STALE_FACTOR
    )


def collection_observed_through():
    """Latest common healthy watermark across monitored folders, bounded by the observation time."""
    from .models import MailboxCursor

    now = timezone.now()
    cursors = MailboxCursor.objects.all()
    watermark = cursors.aggregate(last=Min("complete_through_at"))["last"]
    freshness = collector_freshness()
    if (
        watermark is None
        or watermark < now - freshness
        or cursors.exclude(state=MailboxCursor.State.OK).exists()
        or cursors.filter(complete_through_at__isnull=True).exists()
    ):
        return None
    return min(now, watermark)


def with_lapse_evidence(cases):
    """Bind the note to this transition's frozen message and its own backend acceptance."""
    from .lapse import LAPSED_EVENT
    from .models import OutboundMessage

    lapse = ApplicationEvent.objects.filter(
        application_id=OuterRef("pk"), kind=LAPSED_EVENT
    ).order_by("-id")
    accepted_note = OutboundMessage.objects.filter(
        application_id=OuterRef("pk"),
        approved_message__application_id=OuterRef("pk"),
        approved_message__kind="lapse_note",
        approved_message__authorized_by=OuterRef("lapse_actor"),
        approved_message__authority="system_policy",
        status=OutboundMessage.Status.ACCEPTED_BY_SERVER,
        sent_at__gte=OuterRef("lapsed_at"),
    ).order_by("sent_at")
    return cases.alias(
        lapsed_at=Subquery(lapse.values("occurred_at")[:1]),
        lapse_actor=Subquery(lapse.values("actor_ref")[:1]),
    ).annotate(
        lapse_from=Subquery(lapse.values("data__from")[:1]),
        lapse_note_accepted_at=Subquery(accepted_note.values("sent_at")[:1]),
    )


def inactive_due():
    """Native cases quiet through a complete observation window after an accepted lapse notice."""
    from .models import Question

    through = collection_observed_through()
    if through is None:
        return Application.objects.none()
    cases = Application.objects.filter(
        stage=Stage.LAPSED, first_generation__isnull=True, agreements__isnull=True
    )
    pending = Question.objects.filter(
        application_id=OuterRef("pk"), status=Question.Status.REPLY_PENDING
    )
    pause = AutomationPause.objects.filter(
        subject_type="application", subject_id=OuterRef("public_ref")
    )
    observed = with_lapse_evidence(cases).filter(
        lapse_from=Stage.AWAITING_ANSWERS,
        lapse_note_accepted_at__lte=through
        - timedelta(days=settings.CATALYST_INACTIVE_CLOSE_QUIET_DAYS),
    )
    return _without_open_closure_concerns(
        observed.filter(~Exists(pending), ~Exists(pause))
    )


def close_inactive(limit: int = BATCH) -> int:
    """Close each lapsed case quiet past the second period as `inactive`, re-checked under the application lock."""
    if not principals.delegated("close_inactive"):
        return 0
    closed = 0
    for pk in list(inactive_due().order_by("pk").values_list("pk", flat=True)[:limit]):
        with transaction.atomic():
            application = Application.objects.select_for_update(of=("self",)).get(pk=pk)
            closed += _close(application, INACTIVE, {})
    return closed


# --- withdrawal intent ---------------------------------------------------------------------------------------------


@transaction.atomic
def act_on_withdrawal_intent(application, message) -> bool:
    """Inside the caller's transaction with the application locked: for a trusted reply stating a withdrawal, queue
    the one-time confirmation link once per reply. True when a link was queued."""
    from provisioning import services as provisioning_services
    from provisioning.closure import _queue_withdrawal_link

    from .processing import strip_quotes

    from .models import InboundMessage

    application = Application.objects.select_for_update().get(pk=application.pk)
    message = InboundMessage.objects.filter(
        pk=message.pk, application=application, classification="human"
    ).first()
    if (
        message is None
        or message.trust_decision != "trusted"
        or paused(application)
        or not principals.delegated("send_withdrawal_confirmation")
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
        _queue_withdrawal_link(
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
