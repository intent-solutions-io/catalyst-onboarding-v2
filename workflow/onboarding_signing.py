"""Match native signing events by instrument and delivery series, independently of retry counts."""

from django.db.models import Q

from applications.models import ApplicationEvent
from workflow.onboarding_sources import REMIND_SIGNING


def prior_links(application_id, kinds, target, effect, series, *, limit=500):
    """Return the dispatch and timer actors to prove against the ledger and mail separately.

    Series zero has no timer. Each later success needs its own queued copy. Only
    the current send and a provably cancelled copy on a completed earlier
    instrument may have a timer without a success. Count observed rows
    before comparing numbers to avoid trusting a stored bound.
    """
    if type(series) is not int or series < (1 if effect == REMIND_SIGNING else 0):
        raise ValueError("invalid signing series")
    events = ApplicationEvent.objects.filter(
        Q(kind__in=("agreement_link_sent", "signing_reminder_queued"))
        | Q(
            kind="agreement_link_send_skipped",
            data__reason__in=(
                "onboarding_signer_already_signed",
                "already_signed_or_closed",
            ),
        ),
        application_id=application_id,
    ).values_list("kind", "actor_type", "actor_ref", "data")[: limit + 1]
    sent = {}
    queued = {}
    cancelled = {}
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
        elif kind == "agreement_link_send_skipped":
            attempt = data.get("attempt")
            if (
                ref == target
                or ref in cancelled
                or type(attempt) is not int
                or attempt < 1
            ):
                raise ValueError("unplaced signing cancellation")
            cancelled[ref] = (actor, attempt, data["reason"])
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
    # A skip names the instance and actor. Only the next contiguous round
    # could have been cancelled. The native reader must prove its exact key.
    skipped = {
        (ref, sum(r == ref for r, _ in sent)): value for ref, value in cancelled.items()
    }
    expected.update((ref, n) for ref, n in skipped if n)
    if series and effect == "send_signing_link":
        expected.add((target, series))
    if (
        set(queued) != expected
        or any((ref, n - 1) not in sent for ref, n in sent if n)
        or sum(ref == target for ref, _ in sent) != series
    ):
        raise ValueError("incomplete signing history")
    return sent, queued, skipped
