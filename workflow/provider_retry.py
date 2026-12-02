"""Provider-failure recovery for model calls (bead t1x.4, decision 039 slice C).

A failed provider call (a timeout, a connection error, a 5xx, a throttle) says nothing about the applicant or the
reply: it only says the reading did not arrive. Before this, an assessment or a reply reading that failed this way
twice opened a staff item, and the owner was the only staff. Now the action is queued again on a widening schedule
for up to `CATALYST_PROVIDER_RETRY_WINDOW_SECONDS` (24 h) from the first such failure of the same run or reply, and
only then does the existing staff item open. A provider failure is never recorded as an assessment outcome.

The record of each retry is an `ApplicationEvent` (`provider_retry_scheduled`) naming the subject (the run or the
inbound message), the retry number, the error code and the delay. The first event's time anchors the window, so the
schedule needs no new column and every retry stays visible in the case history.

The ledger's attempt bound stays honest: a retry raises the action's `max_attempts` to the next attempt in the same
fenced transaction (`extend_attempts`), so `attempts <= max_attempts` holds and each attempt keeps its own
invocation or interpretation row. Request-rate pacing (`rate_limits`) and any provider `Retry-After` still apply;
a provider throttle never shortens the schedule.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models.functions import Greatest
from django.utils import timezone

EVENT = "provider_retry_scheduled"
# The widening schedule: the n-th retry waits SCHEDULE[n] (the last step repeats until the window closes).
SCHEDULE = (
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(minutes=45),
    timedelta(hours=2),
    timedelta(hours=6),
)


def window() -> timedelta:
    return timedelta(
        seconds=getattr(settings, "CATALYST_PROVIDER_RETRY_WINDOW_SECONDS", 86400)
    )


def is_provider_failure(code: str) -> bool:
    return str(code or "").startswith("provider_")


def history(application, subject: str):
    from applications.models import ApplicationEvent

    return ApplicationEvent.objects.filter(
        application=application, kind=EVENT, data__subject=subject
    )


def next_retry(application, subject: str, retry_after: float = 0, now=None):
    """The delay before the next attempt, or None when the window since the first provider failure has closed (the
    caller then ends the action as before, with its staff item). Read inside the caller's transaction."""
    now = now or timezone.now()
    events = history(application, subject)
    first = (
        events.order_by("occurred_at", "pk")
        .values_list("occurred_at", flat=True)
        .first()
    )
    remaining = window() - (now - first) if first is not None else window()
    if remaining <= timedelta(0):
        return None
    n = events.count()
    delay = SCHEDULE[min(n, len(SCHEDULE) - 1)]
    # A provider Retry-After may lengthen the wait but never past the window: the retry then runs at the window's
    # end, and a failure there goes to a person instead of the action sleeping past the 24 h promise.
    return min(max(delay, timedelta(seconds=float(retry_after or 0))), remaining)


def record(
    application,
    subject: str,
    *,
    code: str,
    delay: timedelta,
    attempt: int,
    actor_ref: str = "",
) -> None:
    from applications.models import ApplicationEvent

    retry = history(application, subject).count() + 1
    ApplicationEvent.objects.create(
        application=application,
        kind=EVENT,
        actor_type=ApplicationEvent.ActorType.SYSTEM,
        actor_ref=actor_ref,
        data={
            "subject": subject,
            "retry": retry,
            "code": code[:64],
            "delay_seconds": int(delay.total_seconds()),
            "attempt": attempt,
        },
    )


def extend_attempts(claim) -> None:
    """Let the ledger claim one more attempt (inside the fenced write of `ledger.finish`)."""
    from workflow.models import PendingAction

    PendingAction.objects.filter(pk=claim.id).update(
        max_attempts=Greatest("max_attempts", claim.attempt + 1)
    )
