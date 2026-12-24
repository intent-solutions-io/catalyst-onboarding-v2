"""How long a follow-up waits, and who has the shorter times (bead bbl.25.10; the owner's decision of December 21, 2026
in 011 section 4.6, "prospective only").

The configured times (`CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS`, `CATALYST_SIGNING_REMINDER_BUSINESS_DAYS`,
`CATALYST_LAPSE_AFTER_BUSINESS_DAYS`) hold for everything that started before `CATALYST_SHORTER_TIMES_FROM`. What starts
at that moment or later has the approved shorter times: a reminder after three business days, the closing note five
business days after the last automated message.

What counts is when the person was asked: the approval of the question, or the creation of the agreement. The moment a
timer is written never counts. So whoever was asked before the switch keeps the longer times to the end, for the
reminder, the escalation and the closing note, also after a pause, a hold of ours or a restore. A closing note closes
the whole application, so a new question keeps the longer times too while one from before the switch is still open. The
setting is empty by default, and then nobody has the shorter times.

An agreement taken over from the first generation keeps the configured times on whatever day it was adopted
(firstgen.signing_cadence carries its cadence). The shorter times never make a wait longer, and they never switch on
what the configuration switched off with 0 days.
"""

from datetime import datetime

from django.conf import settings

REMINDER_DAYS = 3
CLOSING_DAYS = 5
OWN_KEY = (
    "ag_"  # the external key of an agreement this service created (agreements.models)
)


def start_of(value: str) -> datetime | None:
    """The moment a setting names, None for an empty one. ValueError for anything else without a time zone: the start-up
    guard (config.guards.follow_up_problems) refuses to run with it."""
    if not value:
        return None
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("the moment needs a time zone")
    return moment


def covered(asked_at) -> bool:
    start = start_of(settings.CATALYST_SHORTER_TIMES_FROM)
    return start is not None and asked_at is not None and asked_at >= start


def _days(configured: int, approved: int, has_shorter: bool) -> int:
    return min(configured, approved) if has_shorter else configured


def _question(question) -> bool:
    if not covered(question.approved_at):
        return False
    from .models import Question
    from .scheduling import STILL_ASKED  # scheduling imports this module

    # A draft that was never approved has no `approved_at`, so it is nobody's older question.
    return not Question.objects.filter(
        application_id=question.application_id,
        status__in=STILL_ASKED,
        approved_at__lt=start_of(settings.CATALYST_SHORTER_TIMES_FROM),
    ).exists()


def _agreement(instance) -> bool:
    return instance.external_key.startswith(OWN_KEY) and covered(instance.created_at)


def question_reminder_days(question) -> int:
    return _days(
        settings.CATALYST_REMINDER_INTERVAL_BUSINESS_DAYS,
        REMINDER_DAYS,
        _question(question),
    )


def question_closing_days(question) -> int:
    return _days(
        settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS, CLOSING_DAYS, _question(question)
    )


def signing_reminder_days(instance) -> int:
    return _days(
        settings.CATALYST_SIGNING_REMINDER_BUSINESS_DAYS,
        REMINDER_DAYS,
        _agreement(instance),
    )


def signing_closing_days(instance) -> int:
    return _days(
        settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS, CLOSING_DAYS, _agreement(instance)
    )
