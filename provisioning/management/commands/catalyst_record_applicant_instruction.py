"""Record an applicant's pause or withdrawal that reached the owner outside the onboarding mailbox (bead
catalyst-v2-bbl.18.6). Owner only.

    catalyst_record_applicant_instruction --case CAT-XXXX-XXXX --instruction {pause,withdraw}
        --evidence-ref LOCATOR --received-at 2026-12-04 --reason "short note" [--apply --approval-ref REF]

A dry run by default: it prints the case's stage, whether it is paused, how many live unsigned agreements and queued
signing follow-ups it has, and what `--apply` would do, and writes nothing. `--apply` needs `--approval-ref` (a plain
label for the owner's go). The evidence reference is an opaque locator (a mailbox folder reference, a ticket number),
never message content: a value with a space, a newline or an at-sign is refused. The record is attributed to
`owner_command:record_applicant_instruction`, sends nothing to the applicant and decides no legal question. See
`provisioning.instruction` for what each instruction does. Prints one JSON line of counts and codes and the case
reference, never a name, an address or message text. Exit 0 recorded, unchanged or reported; 1 refused.
"""

import json

from django.core.management.base import BaseCommand, CommandError

from provisioning import instruction as service
from provisioning import services


class Command(BaseCommand):
    help = "Record an applicant's pause or withdrawal received outside the onboarding mailbox (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--case", required=True, help="the case reference (CAT-XXXX-XXXX)"
        )
        parser.add_argument(
            "--instruction", required=True, choices=service.INSTRUCTIONS
        )
        parser.add_argument(
            "--evidence-ref",
            required=True,
            help="an opaque locator, never message content",
        )
        parser.add_argument(
            "--received-at",
            required=True,
            help="when it was received (ISO date or date and time, UTC)",
        )
        parser.add_argument(
            "--reason", required=True, help="a short note for the case history"
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approval-ref", default="")

    def handle(
        self,
        *args,
        case,
        instruction,
        evidence_ref,
        received_at,
        reason,
        apply,
        approval_ref,
        **options,
    ):
        try:
            evidence_ref = service.label(evidence_ref, "evidence_ref_not_a_label")
            when = service.parse_received_at(received_at)
            reason = service.clean_reason(reason)
            approval_ref = (approval_ref or "").strip()
            if apply:
                approval_ref = service.label(approval_ref, "approval_ref_needed")
            application = service.find(case)
            report = service.assess(application, instruction, evidence_ref)
            if apply:
                outcome = service.record(
                    case, instruction, evidence_ref, when, reason, approval_ref
                )
                report = {**report, "outcome": outcome}
        except (service.Refused, services.Refused) as refused:
            raise CommandError(f"refused ({refused}); nothing was recorded") from None
        report["mode"] = "apply" if apply else "dry_run"
        report["approval_ref"] = approval_ref if apply else ""
        self.stdout.write(json.dumps(report, sort_keys=True))
