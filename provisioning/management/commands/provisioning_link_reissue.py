"""Send a fresh one-time link with a fresh password to a member whose link was never opened or whose password was lost
(bead catalyst-v2-bbl.14.5; owner decision 2026-12-11).

Without `--case` it looks at every request waiting at an open `provisioning_setup_needs_staff` item whose newest link
series expired unopened, cannot be opened, or was cancelled before any provider call because no link welcome template was
approved yet (9kg.118), and opens one new link series for each. For that last kind nothing opens, and the outcome is
`link_template_not_approved`, until the approved link welcome passes the same check the welcome round makes. With
`--case <reference>` it acts on that one case: the same three recoveries, and the one the sweep cannot find, a reveal that committed while the response was
lost (`lost_reveal`), which needs the member's own request and so is only ever done here, never by Bob. The worker then
sets a new password, proves it by an IMAP login and mails a new link: this command mails nothing itself.

A dry run by default: it prints what it would do and writes nothing, after making every check `--apply` makes. `--apply`
needs `--approval-ref`, a plain label that is recorded and not verified: the control is who can run this command (shell
access to the host), and Bob never reaches the lost-reveal branch. Owner-run; Bob runs the same function for the stale-link item only, under his standing reference, once
the acting CTO names this command in `CATALYST_STANDING_BACKFILL_COMMANDS` (off by default; `workflow.standing_backfill`).
Prints counts and outcome codes, and the case reference the owner named: never a name, an address or text. Exit 0.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from applications.models import Application
from provisioning import link_reissue
from provisioning.models import ProvisioningRequest
from workflow import standing_backfill


class Command(BaseCommand):
    help = "Open one new one-time-link series for a member whose link expired unopened, whose password was lost or whose round was cancelled for want of an approved link welcome (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--approval-ref",
            default="",
            help="a plain label recorded with the reissue (not a verified approval)",
        )
        parser.add_argument(
            "--case", default="", help="one case, by its reference (e.g. a lost reveal)"
        )

    def handle(self, *args, apply, approval_ref, case, **options):
        if apply and not link_reissue.APPROVAL_REF.fullmatch(approval_ref):
            raise CommandError(
                "--apply needs --approval-ref: a plain label of at most 64 characters"
            )
        if case:
            application = Application.objects.filter(reference=case).first()
            request = (
                ProvisioningRequest.objects.filter(application=application)
                .exclude(status__in=("superseded", "stopped", "conflict"))
                .order_by("-pk")
                .first()
                if application
                else None
            )
            if request is None:
                raise CommandError("no such case with a provisioning request")
            keys, named = [request.pk], True
            waiting = 1
        else:
            public_ids = standing_backfill.resume_public_ids()
            keys = link_reissue.candidate_ids(public_ids)
            named, waiting = False, len(public_ids)
        outcomes: dict[str, int] = {}
        for pk in keys:
            outcome = link_reissue.reissue_link(
                pk, apply=apply, approval_ref=approval_ref, require_item=not named
            )
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
        report = {
            "applied": apply,
            "waiting_at_the_item": waiting,
            "stale_links": len(keys),
            "outcomes": outcomes,
        }
        if named:
            report["case"] = case
        self.stdout.write(json.dumps(report, sort_keys=True))
