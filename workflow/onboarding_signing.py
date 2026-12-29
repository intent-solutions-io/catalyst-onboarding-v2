"""Match native signing events by instrument and delivery series, independently of retry counts."""

from applications.models import ApplicationEvent
from workflow.onboarding_sources import REMIND_SIGNING


def prior_links(application_id, kinds, target, effect, series, *, limit=500):
    """Return the dispatch and timer actors to prove against the ledger and mail separately.

    Series zero has no timer. Each later success needs its own queued copy. Only
    the numbered send currently being considered may have a timer without a success.
    Count the observed rows before comparing numbers to avoid trusting a stored bound.
    """
    if type(series) is not int or series < (1 if effect == REMIND_SIGNING else 0):
        raise ValueError("invalid signing series")
    events = ApplicationEvent.objects.filter(
        application_id=application_id,
        kind__in=("agreement_link_sent", "signing_reminder_queued"),
    ).values_list("kind", "actor_type", "actor_ref", "data")[: limit + 1]
    sent = {}
    queued = {}
    actors = set()
    for kind, actor_type, actor, data in events:
        if (
            len(actors) >= limit
            or actor_type != "system"
            or not actor.startswith("pending_action:")
            or actor in actors
            or not isinstance(data, dict)
            or not isinstance(ref := data.get("instance"), str)
            or ref not in kinds
        ):
            raise ValueError("unplaced signing event")
        actors.add(actor)
        if kind == "agreement_link_sent":
            n = data.get("series")
            attempt = data.get("attempt")
            if (
                type(n) is not int
                or n < 0
                or (ref, n) in sent
                or type(attempt) is not int
                or attempt < 1
                or data.get("type") != kinds[ref]
            ):
                raise ValueError("unplaced signing success")
            sent[ref, n] = (actor, attempt)
        else:
            n = data.get("n")
            if (
                type(n) is not int
                or n < 1
                or (ref, n) in queued
                or data.get("send_ref") != f"send_signing_link:{ref}:{n}"
            ):
                raise ValueError("unplaced signing reminder")
            queued[ref, n] = actor

    expected = {(ref, n) for ref, n in sent if n}
    if series and effect == "send_signing_link":
        expected.add((target, series))
    if (
        set(queued) != expected
        or any((ref, n - 1) not in sent for ref, n in sent if n)
        or sum(ref == target for ref, _ in sent) != series
    ):
        raise ValueError("incomplete signing history")
    return sent, queued
