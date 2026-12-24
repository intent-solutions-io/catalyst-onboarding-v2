"""Queue the signer's own copy for agreements that were completed before the service sent copies, or whose copy never left
(bbl.26; 021 P4-D-14). Owner-run.

    manage.py catalyst_send_signed_copies                               # every completed agreement, dry run
    manage.py catalyst_send_signed_copies --case <case reference>       # one case, dry run
    manage.py catalyst_send_signed_copies --completed-since 2026-12-01  # read as complete on or after this day (UTC)
    manage.py catalyst_send_signed_copies ... --limit 20 --apply --approval-ref <decision code>

A dry run by default, and it writes nothing. `--apply` needs `--approval-ref`, a label recorded on the case and not
verified: the control is who can run this command (shell access to the host). It mails nothing itself. Each agreement it
picks gets one `send_signed_copy` row under its next series, `SPACING_SECONDS` apart. The worker then makes all of its own
checks (`agreements.signed_copy`), so it may still hold a picked copy (a pause, a hold, an address change) or refuse it
(a second application under one address, an envelope that is not what was verified).

Never picked: an agreement whose copy was sent, may have been sent or is still waiting, one for which an earlier copy found
that the provider distributes the envelope itself, one of a closed, withdrawn or declined case, one no longer in force, and
a type whose wording may not be sent here. A second run picks only what still has no copy: one the first run queued is
waiting or sent by then.

After a restore, a copy that was waiting at the restore point is picked here again. It may have left after that point,
which nothing in the restored database shows, so `--apply` could bring the person a second one.

Prints one JSON line: the count of each outcome, how many of the picked agreements came from the first generation, how
many active members have no completed agreement here (nothing can be sent to them from here) and the references of the
picked cases. Never a name, an address or a link. Exit 0; 1 when refused.
"""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Min, Q

from accounts import grants
from agreements import signed_copy, signing_mail
from agreements.models import AgreementInstance
from applications import notices
from applications.models import TERMINAL_STAGES, Application, Stage
from correspondence.models import OutboundMessage
from correspondence.staff_items import event
from workflow.models import PendingAction

SPACING_SECONDS = 30
PICKED = "picked"
ACTOR = "catalyst_send_signed_copies"
LIVE = (
    PendingAction.Status.QUEUED,
    PendingAction.Status.RUNNING,
    PendingAction.Status.HELD,
)
UNKNOWN = (OutboundMessage.Status.SENDING, OutboundMessage.Status.UNKNOWN)
COMPLETE_READ = Q(
    observations__source="read",
    observations__envelope_status="COMPLETED",
    observations__identity_match=True,
    observations__recipients_match=True,
    observations__all_required_signed=True,
)


def completed(since=None, application=None):
    """The agreements a read verified as complete, oldest first."""
    found = AgreementInstance.objects.filter(signing_status="signing_complete_verified")
    if application is not None:
        found = found.filter(application=application)
    if since is not None:
        found = found.annotate(
            completed_at=Min("observations__observed_at", filter=COMPLETE_READ)
        ).filter(completed_at__gte=since)
    return found.select_related("application", "agreement_type").order_by("id")


def unavailable_wording(type_key: str) -> str:
    """The reason code when this type's mail may not be sent here, or ""."""
    try:
        signed_copy.wording(type_key, "Name", signed_copy.TRIAL_LINK)
    except notices.Unavailable as refused:
        return str(refused)
    return ""


def outcome(instance) -> str:
    """`PICKED`, or why this agreement gets no copy now."""
    if instance.application.stage in TERMINAL_STAGES:
        return "application_closed"
    if not signed_copy.verified(instance):
        return "no_longer_in_force"
    sent = signed_copy.reservations(pending_action__input_ref=str(instance.public_id))
    if sent.filter(status__in=UNKNOWN).exists():
        return "outcome_unknown"
    if sent.exists():
        return "already_sent"
    if _rows(instance).filter(status__in=LIVE).exists():
        return "waiting"
    if _rows(instance).filter(last_error=signed_copy.PROVIDER_COPIES).exists():
        return signed_copy.PROVIDER_COPIES  # read from the envelope by an earlier copy
    return unavailable_wording(instance.agreement_type.key) or PICKED


def _rows(instance):
    return PendingAction.objects.filter(
        kind=signed_copy.KIND, input_ref=str(instance.public_id)
    )


def queue(instance, due_in: timedelta, approval_ref: str) -> str:
    """The outcome again under the case's lock, and the row when it is still `PICKED`."""
    with transaction.atomic():
        application = Application.objects.select_for_update(of=("self",)).get(
            pk=instance.application_id
        )
        instance = AgreementInstance.objects.select_related(
            "application", "agreement_type"
        ).get(pk=instance.pk)
        found = outcome(instance)
        if found == PICKED:
            series = _rows(instance).count()  # series are given out one by one from 0
            signed_copy.enqueue(instance, series, due_in)
            event(
                application,
                "signed_copy_requested",
                {
                    "instance": str(instance.public_id),
                    "series": series,
                    "approval_ref": approval_ref,
                },
                actor_ref=ACTOR,
            )
        return found


class Command(BaseCommand):
    help = "Queue the signer's own copy of completed agreements that never got one (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--case", default="", help="one case, by its reference")
        parser.add_argument(
            "--completed-since",
            default="",
            help="only agreements first read as complete on or after this day (YYYY-MM-DD, UTC)",
        )
        parser.add_argument("--limit", type=int, help="pick at most this many")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--approval-ref", help="the decision code that authorizes --apply"
        )

    def handle(
        self, *args, case, completed_since, limit, apply, approval_ref, **options
    ):
        ref = grants.require_approval(approval_ref) if apply else ""
        if not signing_mail.available():
            raise CommandError("refused: the signing service mails its own copies here")
        if limit is not None and limit < 1:
            raise CommandError("--limit must be at least 1")
        since = application = None
        if completed_since:
            try:
                since = datetime.strptime(completed_since, "%Y-%m-%d")
            except ValueError:
                raise CommandError("--completed-since must be YYYY-MM-DD") from None
            since = since.replace(tzinfo=UTC)
        if case:
            application = Application.objects.filter(reference=case).first()
            if application is None:
                raise CommandError("no such case")
        outcomes, cases, adopted = Counter(), [], 0
        for instance in completed(since, application):
            full = limit is not None and outcomes[PICKED] >= limit
            due_in = timedelta(seconds=SPACING_SECONDS * outcomes[PICKED])
            found = (
                queue(instance, due_in, ref)
                if apply and not full
                else outcome(instance)
            )
            if full and found == PICKED:
                found = "over_the_limit"
            outcomes[found] += 1
            if found == PICKED:
                cases.append(instance.application.reference)
                adopted += not signed_copy.native(instance)
        report = {
            "applied": apply,
            "outcomes": dict(sorted(outcomes.items())),
            "picked_from_first_generation": adopted,
            "active_without_agreement_here": Application.objects.filter(
                stage=Stage.ACTIVE
            )
            .exclude(agreements__signing_status="signing_complete_verified")
            .count(),
            "cases": sorted(set(cases)),
        }
        self.stdout.write(json.dumps(report, sort_keys=True))
