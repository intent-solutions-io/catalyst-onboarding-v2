"""Run case-specific local erasure or record evidence about a provider handoff.

The retention-only management process resolves a public subject reference against the catalog,
checks protective prerequisites and records the local result in the independent erasure journal.
Keep the printed journal head in restricted custody for later verification. An interrupted
operation reuses its original intent. Signed documents remain retained pending a separate
decision. A provider observation cannot settle unverified external or historical scope.

A letter that arrives after the erasure needs a decision of its own (9kg.128), or a restore refuses:

    manage.py catalyst_erase --subject REF --later-mail-list
    manage.py catalyst_erase --subject REF --later-mail LETTER [--later-mail LETTER ...] --authority A --reason R
    manage.py catalyst_erase --subject REF --later-mail LETTER --retain --authority A --reason R

The list shows each letter's reference, day, whether it lies on the erased case, whether it came from the erased
address, whether a later erasure under another case has signed for it or may have, and its state; never a sender or a word
of it. Only a letter from the erased address that no such erasure can have signed for can be erased, any other one only
kept.
`undecided` needs a person, `erase_unfinished` the same command once more. The letter's copy in the mailbox and our
answer in Sent are steps of their own: record them as handoffs.
"""

import json
import uuid

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand

from agreements import custody_policy
from config import runtime
from erasure import record, service


class Command(BaseCommand):
    help = "Erase one person (retention role only), or record an operator-reported provider handoff."

    def add_arguments(self, parser):
        parser.add_argument(
            "--subject",
            required=True,
            help="the application's (or invitation's) public reference",
        )
        parser.add_argument(
            "--authority", default="", help="the authority for the erasure, as a code"
        )
        parser.add_argument("--reason", default="", help="the reason, as a code")
        parser.add_argument(
            "--handoff",
            default="",
            choices=("", *record.HANDOFFS),
            help="the provider obligation for this observation",
        )
        parser.add_argument(
            "--completed-on",
            default="",
            help="date of a reported completion (legacy form)",
        )

        parser.add_argument("--disposition", choices=record.HANDOFF_DISPOSITIONS)
        parser.add_argument(
            "--observed-on", default="", help="date the evidence was observed"
        )
        parser.add_argument(
            "--evidence-sha256",
            default="",
            help="digest of a retrievable restricted evidence record",
        )
        later = parser.add_mutually_exclusive_group()
        later.add_argument(
            "--later-mail-list",
            action="store_true",
            help="list the letters that arrived after this erasure, and what was decided about each",
        )
        later.add_argument(
            "--later-mail",
            action="append",
            default=[],
            metavar="LETTER",
            help="erase this later letter (its reference from the list); repeat it for more",
        )
        parser.add_argument(
            "--retain",
            action="store_true",
            help="with --later-mail: record that the letter stays, and erase nothing",
        )

    def refuse(self, code, detail=()):
        self.stderr.write(
            f"erasure refused: {code}" + (f" ({', '.join(detail)})" if detail else "")
        )
        raise SystemExit(1)

    def handle(
        self,
        *args,
        subject,
        authority,
        reason,
        handoff,
        completed_on,
        disposition,
        observed_on,
        evidence_sha256,
        later_mail_list,
        later_mail,
        retain,
        **options,
    ):
        if runtime.process_kind() in runtime.ENFORCED_KINDS:
            self.refuse("not_a_management_process")
        if getattr(settings, "CATALYST_CUSTODY_WRAPPING_KEY", ""):
            self.refuse(
                "custody_wrapping_key_present"
            )  # 9kg.34: destruction needs no key; this process holds none
        try:
            subject = str(uuid.UUID(subject))
            later_mail = [str(uuid.UUID(letter)) for letter in later_mail]
        except ValueError:
            self.refuse("malformed_request")
        if (retain and not later_mail) or (handoff and (later_mail or later_mail_list)):
            self.refuse("conflicting_request")
        if (
            completed_on or observed_on or evidence_sha256 or disposition
        ) and not handoff:
            self.refuse("handoff_required")
        if handoff:
            if completed_on and (
                observed_on or disposition not in (None, "operator_reported_complete")
            ):
                self.refuse("conflicting_observation")
            disposition = disposition or "operator_reported_complete"
            try:
                head = service.handoff(
                    subject,
                    handoff,
                    observed_on or completed_on,
                    disposition=disposition,
                    evidence_sha256=evidence_sha256,
                )
            except service.Refused as exc:
                self.refuse(exc.code)
            self.stdout.write(
                json.dumps(
                    {
                        "status": disposition,
                        "independently_verified": False,
                        "subject": subject,
                        "provider": handoff,
                        "journal_head": head,
                    },
                    sort_keys=True,
                )
            )
            return
        db = settings.DATABASES["default"]
        try:
            with psycopg.connect(
                host=db["HOST"],
                port=db.get("PORT") or "5432",
                dbname=db["NAME"],
                user=db["USER"],
                password=db["PASSWORD"],
            ) as conn:
                if later_mail_list:
                    letters = service.later_mail(conn, subject)
                elif later_mail:
                    outcome = service.settle_mail(
                        conn,
                        subject,
                        later_mail,
                        "retain" if retain else "erase",
                        authority,
                        reason,
                    )
                else:
                    outcome = service.erase(conn, subject, authority, reason)
        except service.Refused as exc:
            self.refuse(exc.code, exc.detail)
        except (
            psycopg.Error
        ) as exc:  # its detail can quote a row: only the class and the code
            self.refuse(
                f"database_error {type(exc).__name__} {exc.sqlstate or ''}".rstrip()
            )
        if later_mail_list:
            report = {
                "subject": subject,
                "letters": [
                    {
                        "letter": letter.ref,
                        "received_on": letter.received_at.date().isoformat(),
                        "on_the_erased_case": letter.linked,
                        "from_the_erased_address": letter.own or letter.erased,
                        "signed_by_a_later_erasure": letter.signed_for,
                        "state": letter.state,
                    }
                    for letter in letters
                ],
                "journal_head": record.head_string(),
            }
            self.stdout.write(json.dumps(report, sort_keys=True))
            return
        if later_mail:
            report = {
                "status": outcome.status,
                "subject": outcome.subject_ref,
                "letters_changed": outcome.changed,
                "handoffs": outcome.handoffs,
                "journal_head": outcome.journal_head,
            }
            self.stdout.write(json.dumps(report, sort_keys=True))
            return
        self.stdout.write(
            json.dumps(
                {
                    "status": outcome.status,
                    "subject": outcome.subject_ref,
                    "changed": outcome.changed,
                    "handoffs": outcome.handoffs,
                    "resumed": outcome.resumed,
                    "retained": outcome.retained or [],
                    "keys_destroyed": outcome.keys_destroyed,
                    "key_files_removed": outcome.key_files_removed,
                    "custody_scope": custody_policy.SCOPE,
                    "journal_head": outcome.journal_head,
                },
                sort_keys=True,
            )
        )
