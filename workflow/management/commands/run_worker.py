"""The worker (ADR-03, D-16; 005 S1.4): one management command running the claim loop.

It declares itself a worker process before touching the database, whatever CATALYST_PROCESS says, so the
connection-time role check (config/runtime.py, ADR-14) refuses any login but the application role. A
refused connection stops the worker with an error; it is not retried. After a database error the loop
closes its connections and polls again (rule 7); between idle polls it holds no connection. SIGTERM or
SIGINT stops it after the current action.
"""

import logging
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import InterfaceError, OperationalError, connections

from config import guards, runtime
from workflow import heartbeat, ledger

logger = logging.getLogger("workflow.worker")


def select(registry: dict, only: str, exclude: str) -> dict:
    """The handlers this process may run. An unknown kind is an error, so a typo cannot silently run nothing."""
    wanted = {k.strip() for k in only.split(",") if k.strip()}
    unwanted = {k.strip() for k in exclude.split(",") if k.strip()}
    unknown = (wanted | unwanted) - set(registry)
    if unknown:
        raise CommandError(f"unknown action kinds: {', '.join(sorted(unknown))}")
    selected = {
        kind: h
        for kind, h in registry.items()
        if (not wanted or kind in wanted) and kind not in unwanted
    }
    if not selected:  # a process with nothing to run is a misconfiguration, never a quiet idle loop (PR #65 review)
        raise CommandError("no action kinds left to run")
    if settings.CATALYST_PROCESS_ROLE == "fetcher" and set(selected) != {
        "fetch_evidence"
    }:
        raise CommandError(
            "the fetcher runs only fetch_evidence (--only fetch_evidence)"
        )  # its role grants nothing else
    return selected


class Command(BaseCommand):
    help = "Run the pending-action worker: claim and run queued actions until stopped (or idle, with --exit-when-idle)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--exit-when-idle",
            action="store_true",
            help="stop when no action is claimable",
        )
        # 6B.5 (026 section 5, P6-D-14): the fetcher runs only the evidence fetch; the worker runs everything else.
        parser.add_argument(
            "--only",
            default="",
            help="comma-separated action kinds this process may run",
        )
        parser.add_argument(
            "--exclude",
            default="",
            help="comma-separated action kinds this process never runs",
        )

    def handle(self, *args, exit_when_idle=False, only="", exclude="", **options):
        if settings.CATALYST_PROCESS_ROLE == "source":
            # dy7.9.2: the source role is the django_history observer's alone; the start-up guards ran as `management`.
            raise CommandError("the worker may not run as CATALYST_PROCESS_ROLE=source")
        if settings.CATALYST_PROCESS_ROLE in guards.CAPTURE_ROLES:
            # dy7.9.3, dy7.9.7: likewise each capture producer's alone.
            raise CommandError(
                f"the worker may not run as CATALYST_PROCESS_ROLE={settings.CATALYST_PROCESS_ROLE}"
            )
        runtime.declare_process("worker")
        # 9kg.69 (review of PR #104, F3): the start-up guards ran before this process declared itself a worker.
        if getattr(settings, "CATALYST_CUSTODY_NEXT_WRAPPING_KEY", ""):
            raise CommandError(
                "CATALYST_CUSTODY_NEXT_WRAPPING_KEY is held only by the owner-run rotation"
            )
        # bbl.14.1: likewise the one_time_link mode's custody wrapping key, which the guards could not judge for a worker
        # while the process still counted as `management`.
        problems = guards.link_mode_problems(settings, "worker")
        if problems:
            raise CommandError("; ".join(problems))
        if settings.CATALYST_PROCESS_ROLE != "fetcher":
            guards.log_credential_mode(
                settings, "worker"
            )  # bbl.14.6: the mode in force, verified in the running process
        if (
            settings.CATALYST_PROCESS_ROLE != "fetcher"
            and settings.CATALYST_ENV not in ("test", "development")
        ):
            from workflow import journal

            problem = journal.directory_problem(
                write=True
            )  # 9kg.33: a worker that cannot journal does not start
            if problem:
                raise CommandError(
                    f"effect journal directory is {problem}: CATALYST_EFFECT_JOURNAL_DIR"
                )
            journal.ensure_genesis()  # every later backup anchors to this journal's identity
        if settings.CATALYST_PROCESS_ROLE != "fetcher":
            from config.apps import sweep_custody_keys

            sweep_custody_keys()  # 9kg.34: journaled custody-key destructions are finished before any work
        connections.close_all()  # nothing opened before the declaration is reused unchecked
        stop = threading.Event()
        restore = {}
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, signal.SIGINT):
                restore[sig] = signal.signal(sig, lambda *_: stop.set())
        processed = 0
        poll = settings.CATALYST_WORKER_POLL_SECONDS
        try:
            registry = select(ledger.handlers(), only, exclude)
            if settings.CATALYST_PROCESS_ROLE != "fetcher":
                from assessments import live

                # Handler imports install the model client's default refusal. Activate only after
                # those imports, before the first claim; every actual request still checks approval.
                live.allow_requests()
            self.stdout.write("worker started")
            self.stdout.flush()
            while not stop.is_set():
                heartbeat.beat(
                    settings.CATALYST_WORKER_HEARTBEAT_FILE
                )  # 6B.4: alive, even while the database is down
                try:
                    worked = ledger.run_one(registry)
                except (OperationalError, InterfaceError) as exc:
                    logger.warning(
                        "worker: database unavailable (%s); reconnecting",
                        type(exc).__name__,
                    )
                    connections.close_all()
                    stop.wait(poll)
                    continue
                if worked:
                    processed += 1
                    continue
                if exit_when_idle:
                    break
                connections.close_all()
                stop.wait(poll)
        finally:
            connections.close_all()
            for sig, handler in restore.items():
                signal.signal(sig, handler)
        self.stdout.write(f"worker stopped after {processed} actions")
