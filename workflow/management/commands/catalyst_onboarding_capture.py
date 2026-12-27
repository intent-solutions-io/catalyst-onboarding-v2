"""dy7.9.3, dy7.9.7, dy7.9.6: capture one external source's evidence for the discovery batch, as that source's own producer.

`catalyst_onboarding_capture identity --config <file>` derives the identity source's capture and pin for each request
of the current batch (`workflow.onboarding_capture`, `workflow.onboarding_identity_capture`) and writes them to the
identity custodian's protected `captures` and `pins` directories, where the identity publisher
(`python -m workflow.onboarding_sources identity`) reads them. `catalyst_onboarding_capture correspondence` does the same
for the correspondence source (`workflow.onboarding_correspondence_capture`) and `catalyst_onboarding_capture agreements`
for the agreements source (`workflow.onboarding_agreements_capture`, dy7.9.6). It never queries, writes or resolves
anything else, never sends and never resends.

It is independent of the Django-history observer and of the runtime: it runs only with
CATALYST_PROCESS_ROLE=capture_<dataset>, declares the `capture_<dataset>` kind before any query, re-runs the start-up
guards for that kind (they ran at start-up as `management`, so a held secret is refused here) and opens its first
connection at once: config.runtime refuses it unless it is exactly the SELECT-only capture login of that dataset, and
never the source login or another producer's. Its derivation runs in one REPEATABLE READ, READ ONLY snapshot. Its only writes are its own files.

Output is one JSON line of counts and fixed codes. The command exits non-zero when any request was refused, so a cycle
that produced nothing is never read as a success. It also exits non-zero, after withdrawing every pin it can, when the
pass cannot run at all (an expired or unreadable batch, a database that cannot be reached). It withdraws nothing when
another producer holds the directory, and it cannot withdraw anything when the configuration itself is unreadable or a
role or start-up guard refuses it before the configuration is read: those pins end by their own life, at most 180
seconds. The whole pass is bounded in process (`workflow.onboarding_capture.PASS_DEADLINE`, 14 seconds): a request not
reached by then is refused as `pass_deadline`.

Its timeouts fit inside the unit's own 20 seconds (deploy/production/catalyst-onboarding-capture@.service): five seconds
to connect, and three to run any one statement or wait for any one lock.
"""

import json
import logging
import os
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import Error as DatabaseFault
from django.db import connection, connections, transaction

from config import guards, runtime
from workflow import onboarding_agreements_capture as agreements
from workflow import onboarding_capture as capture
from workflow import onboarding_correspondence_capture as correspondence
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_history_capture as history
from workflow import onboarding_mailbox_capture as mailbox
from workflow import onboarding_sources as sources

logger = logging.getLogger(__name__)
CONNECT_TIMEOUT_SECONDS = 5
STATEMENT_TIMEOUT_MS = 3000
LOCK_TIMEOUT_MS = 2000
# One deriver per dataset. A later producer registers its own deriver, its own role key and its own kind here.
DERIVERS = {
    "identity": identity.DERIVER,
    "flask_history": history.CaseRegister(),
    "membership": history.Membership(),
    "mailbox": mailbox.Mailbox(),
    "correspondence": correspondence.DERIVER,
    "agreements": agreements.DERIVER,
}


def declare_capture(dataset):
    kind = f"capture_{dataset}"
    if settings.CATALYST_PROCESS_ROLE != kind:
        raise CommandError(
            f"the {dataset} capture producer runs only as CATALYST_PROCESS_ROLE={kind}"
        )
    runtime.declare_process(kind)
    connections.close_all()  # nothing opened before the declaration is reused unchecked
    problems = guards.all_problems(settings, os.environ)
    if problems:
        raise CommandError(
            "the capture producer refuses to start: " + "; ".join(problems)
        )
    connection.settings_dict.setdefault("OPTIONS", {})["connect_timeout"] = (
        CONNECT_TIMEOUT_SECONDS
    )
    try:
        connection.ensure_connection()
    except ImproperlyConfigured as exc:
        raise CommandError(str(exc)) from None


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("dataset", choices=sorted(DERIVERS))
        parser.add_argument("--config", type=Path, required=True)

    def handle(self, dataset, config, **options):
        conf = None
        try:
            declare_capture(dataset)
        except DatabaseFault as exc:
            # The database could not be reached: nothing new can be attested, so no old attestation stays.
            self._withdraw(config)
            logger.warning("capture %s refused: %s", dataset, type(exc).__name__)
            raise CommandError("capture database unavailable") from None
        try:
            conf = sources.read_config(config)
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                    )
                    cursor.execute(
                        "SELECT set_config('statement_timeout', %s, true),"
                        " set_config('lock_timeout', %s, true)",
                        [str(STATEMENT_TIMEOUT_MS), str(LOCK_TIMEOUT_MS)],
                    )
                    cursor.execute("SELECT transaction_timestamp()")
                result = capture.run(DERIVERS[dataset], conf)
        except capture.Busy:
            logger.warning("capture %s refused: Busy", dataset)
            raise CommandError("another producer holds the capture directory") from None
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            DatabaseFault,
        ) as exc:
            # Fail closed: `run` has withdrawn every pin it could; this covers a failure before or after it. The cause
            # is a fixed class name, never a value, a path or a person.
            if conf is not None:
                capture.withdraw_everything(conf)
            logger.warning("capture %s refused: %s", dataset, type(exc).__name__)
            raise CommandError("capture configuration or batch unavailable") from None
        self.stdout.write(json.dumps(result, sort_keys=True))
        if result["refused"]:
            raise CommandError("one or more scopes were refused")

    @staticmethod
    def _withdraw(config):
        try:
            capture.withdraw_everything(sources.read_config(config))
        except Exception:
            pass
