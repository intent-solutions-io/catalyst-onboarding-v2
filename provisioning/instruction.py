"""Record an applicant's pause or withdrawal that reached the owner outside the onboarding mailbox (bead
catalyst-v2-bbl.18.6; incident bbl.18).

An applicant who writes to the owner's own mailbox, or tells the owner by another channel, has said something Catalyst
never saw: nothing was recorded, so the automatic reminders, lapse and signing mail went on. The only native ways to
record a pause or a closure were the staff services, which write the acting user's name. This service is the owner's
own way, attributed to the owner command `owner_command:record_applicant_instruction` (actor type system), never to a
staff account and never to Bob.

- `pause`: the staff pause service's own step (`correspondence.staff_actions.pause_locked`): the pause row, the event,
  the journal entry. A case that is already paused keeps its row and gets no second pause event.
- `withdraw`: `provisioning.closure._commit_closure` as the withdrawn outcome, under the case lock, exactly as
  `close_application` runs it: unsigned agreements are stopped (the provider cancel is a queued ledger action), the
  signing reminder and lapse are cancelled, community access is revoked and provisioning stops. A signed agreement is
  never touched, and nothing is said about what a withdrawal means for it: that is a legal question this service does
  not decide (`legal_effect: not_determined`).
- In the same transaction one `applicant_instruction_recorded` event carries the instruction, the evidence locator, the
  time the instruction was received, the owner's approval reference and `legal_effect: not_determined`. The locator is
  an opaque label (a mailbox folder reference, a ticket number), never message content, an address or a name.
- Idempotent on (case, instruction, evidence locator): the same triple again changes nothing and reports
  `already_recorded`. A terminal case is refused (`already_closed`) after that check, and a withdrawal is refused while an
  identity hold is open on the case (`refused_identity_hold`: closing it would settle a case whose identity is in question;
  a pause stays allowed). The apply transaction runs under a `lock_timeout` (`refused_lock_timeout`), and its report is
  assessed under the case lock.
- The pause it records carries the owner-command actor, so staff resume it only as they resume a system pause (a
  decision-maker's review and a note: `staff_actions.is_system_pause`), and a restore replays it with that actor.

It sends nothing to the applicant and queues no message. It is not a Bob action: it is not in the standing backfill
allow-list (`config.authority.STANDING_BACKFILL_COMMANDS`), and the management command is the only caller.
"""

import re
from datetime import UTC, datetime

from django.db import OperationalError, connection, transaction
from django.utils import timezone

from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from correspondence import scheduling
from correspondence.staff_items import NoteRefused, identity_held
from workflow.models import PendingAction

from . import closure, services

# This service's own actor. It is deliberately not in `config.authority.OWNER_COMMAND_ACTORS`, the set
# `registered_actor` accepts for the backfill services (retrust, settle, address change, password welcome): none of
# them can ever write in this name, and this service writes in no other.
ACTOR = "owner_command:record_applicant_instruction"
ACTOR_TYPE = ApplicationEvent.ActorType.SYSTEM
LOCK_TIMEOUT = "5s"
REFUSED_IDENTITY_HOLD = "refused_identity_hold"
REFUSED_LOCK_TIMEOUT = "refused_lock_timeout"
EVENT = "applicant_instruction_recorded"
INSTRUCTIONS = ("pause", "withdraw")
# An opaque locator, the same label shape the other owner commands accept for an approval reference. No space, no
# at-sign and no newline can pass, so a pasted message, an address or a name is refused.
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}")
FOLLOW_UPS = (scheduling.LAPSE, scheduling.REMIND_SIGNING)
OPEN = (PendingAction.Status.QUEUED, PendingAction.Status.HELD)


class Refused(Exception):
    """A refusal code (never text from the applicant)."""


def label(value: str, code: str) -> str:
    value = (value or "").strip()
    if not LABEL.fullmatch(value):
        raise Refused(code)
    return value


def parse_received_at(text: str, now=None) -> datetime:
    """An ISO date or date and time, read as UTC when it carries no zone, and never in the future."""
    try:
        moment = datetime.fromisoformat((text or "").strip())
    except ValueError:
        raise Refused("received_at_not_iso") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment = moment.astimezone(UTC)
    if moment > (now or timezone.now()):
        raise Refused("received_at_in_the_future")
    return moment


def clean_reason(text: str) -> str:
    try:
        return services._reason(text)
    except (NoteRefused, services.Refused) as exc:  # the code only, never the text
        raise Refused(str(exc) or "reason_refused") from None


def find(reference: str) -> Application:
    application = Application.objects.filter(
        reference=(reference or "").strip()
    ).first()
    if application is None:
        raise Refused("unknown_case")
    return application


def _unsigned_live(application):
    from agreements import services as agreement_services

    return application.agreements.filter(
        issue_status__in=agreement_services.LIVE
    ).exclude(signing_status="signing_complete_verified")


def _recorded(application, instruction: str, evidence_ref: str) -> bool:
    return ApplicationEvent.objects.filter(
        application=application,
        kind=EVENT,
        data__instruction=instruction,
        data__evidence_ref=evidence_ref,
    ).exists()


def _paused(application) -> bool:
    from workflow.models import AutomationPause

    return AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists()


def assess(application, instruction: str, evidence_ref: str) -> dict:
    """What the instruction would do now, as counts and codes. Reads only."""
    if _recorded(application, instruction, evidence_ref):
        outcome = "already_recorded"
    elif application.stage in TERMINAL_STAGES:
        outcome = "refused_already_closed"
    elif instruction == "withdraw" and identity_held(application):
        outcome = REFUSED_IDENTITY_HOLD
    else:
        outcome = "would_apply"
    return {
        "case": application.reference,
        "instruction": instruction,
        "stage": application.stage,
        "paused": _paused(application),
        "identity_held": identity_held(application),
        "live_unsigned_agreements": _unsigned_live(application).count(),
        "queued_followups": PendingAction.objects.filter(
            kind__in=FOLLOW_UPS,
            subject_type="application",
            subject_id=application.public_ref,
            status__in=OPEN,
        ).count(),
        "outcome": outcome,
    }


def record(
    reference: str,
    instruction: str,
    evidence_ref: str,
    received_at: datetime,
    reason: str,
    approval_ref: str,
) -> dict:
    """Write the instruction in one transaction under the case lock and return the report, assessed under that lock
    (so what is printed is what was true when it was written), with outcome `recorded` or `already_recorded`. Raises
    `Refused` with a code, and then nothing was written: a terminal case, a withdrawal under an identity hold, the
    closure's own refusal, or the lock not granted within `LOCK_TIMEOUT` (`refused_lock_timeout`)."""
    from correspondence import staff_actions

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('lock_timeout', %s, true)", [LOCK_TIMEOUT]
                )
            application = Application.objects.select_for_update(of=("self",)).get(
                pk=find(reference).pk
            )
            report = assess(application, instruction, evidence_ref)
            if report["outcome"] == "already_recorded":
                return report
            if report["outcome"] == "refused_already_closed":
                raise Refused("already_closed")
            if report["outcome"] == REFUSED_IDENTITY_HOLD:
                raise Refused(REFUSED_IDENTITY_HOLD)
            if instruction == "pause":
                staff_actions.pause_locked(
                    application,
                    reason,
                    ACTOR,
                    ACTOR_TYPE,
                    by="owner_command",
                    note_repeat=False,
                )
            else:
                try:
                    closure._commit_closure(
                        application, "withdrawn", reason, ACTOR, ACTOR_TYPE
                    )
                except services.Refused as exc:
                    raise Refused(str(exc)) from None
            ApplicationEvent.objects.create(
                application=application,
                kind=EVENT,
                actor_type=ACTOR_TYPE,
                actor_ref=ACTOR,
                data={
                    "instruction": instruction,
                    "evidence_ref": evidence_ref,
                    "received_at": received_at.isoformat(),
                    "approval_ref": approval_ref,
                    "legal_effect": "not_determined",
                },
            )
    except OperationalError as exc:
        if getattr(exc.__cause__, "sqlstate", None) == "55P03":  # lock_not_available
            raise Refused(REFUSED_LOCK_TIMEOUT) from None
        raise
    return {**report, "outcome": "recorded"}
