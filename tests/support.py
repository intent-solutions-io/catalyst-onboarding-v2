"""Shared test helpers: child-process environments and owner-run management commands (D-21)."""

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent

# bgl.3 (034 row 3): the first-generation answers the request form requires, as a browser posts them, for every test
# that submits the form beside its own name, email and reason. The phone is a reserved fictional number (the UK's
# drama range), the country a real code, the "none" ticks stand in for education and certification rows; a test about
# rows posts them and clears the matching tick. STORED_ANSWERS is what the service records for INTAKE_ANSWERS.
INTAKE_ANSWERS = {
    "residence_country": "GB",
    "phone_country": "GB",
    "phone": "+44 20 7946 0958",
    "interest_track": "cert_only",
    "age_attested": "on",
    "no_degree": "on",
    "no_certifications": "on",
    "verification_consent": "on",
}
STORED_ANSWERS = {
    "residence_country": "GB",
    "phone_e164": "+442079460958",
    "phone_country": "GB",
    "interest_track": "cert_only",
    "marketing_opt_in": False,
    "marketing_wording_version": "marketing-updates.v1",
    "age_attested": True,
    "education": [],
    "no_degree": True,
    "no_certifications": True,
    "verification_consent": True,
    "verification_wording_version": "credential-verification.v1",
}
ADMIN_PREFIX = "CATALYST_DB_ADMIN_"
# 6hl.10: the test process never holds CATALYST_DB_ADMIN_* (compose.yaml and ci.yml give it to the provisioning
# step alone). The superuser-refusal probes, and the tests that must act as the administrator, take the login from
# this probe-only pair, read here and nowhere else; no application, provisioning or deployment code knows the name.
PROBE_PREFIX = "CATALYST_TEST_SUPERUSER_PROBE_"
STRIPPED_PREFIXES = (ADMIN_PREFIX, PROBE_PREFIX)


def superuser_login():
    """The probe-only superuser login as (user, password), for a test that states it acts as the administrator."""
    return os.environ[PROBE_PREFIX + "USER"], os.environ[PROBE_PREFIX + "PASSWORD"]


def superuser_probe():
    """The administrator variables a child needs when a test passes the login back in, explicitly."""
    user, password = superuser_login()
    return {"CATALYST_DB_ADMIN_USER": user, "CATALYST_DB_ADMIN_PASSWORD": password}


def child_env(**overrides):
    """The environment for a child process: this process's synthetic environment without the administrator's
    login (CATALYST_DB_ADMIN_*, never present anyway) and without the probe pair, plus `overrides` (a value of
    None removes a name). Only a test that states it acts as the administrator passes the login in, explicitly."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(STRIPPED_PREFIXES)}
    env["DJANGO_SETTINGS_MODULE"] = "config.settings"
    env.update(overrides)
    return {k: v for k, v in env.items() if v is not None}


def run(cmd, timeout=60, **overrides):
    return subprocess.run(
        cmd,
        cwd=ROOT,
        env=child_env(**overrides),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def manage_as_owner(*args):
    """Run a management command as the migration owner against this run's test database: the separate,
    authorized administration path. The test process itself runs as the application role."""
    from django.conf import settings
    from django.db import connection

    result = run(
        [sys.executable, "manage.py", *args],
        CATALYST_DB_NAME=connection.settings_dict["NAME"],
        CATALYST_DB_USER=settings.CATALYST_DB_ROLES["owner"],
        CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
    )
    assert result.returncode == 0, result.stderr
    return result


# Settings a spawned worker receives, and nothing else: no owner, retention or administrator login.
WORKER_SETTINGS = (
    "CATALYST_SECRET_KEY",
    "CATALYST_DB_HOST",
    "CATALYST_DB_PORT",
    "CATALYST_CHALLENGE_LIFETIME_SECONDS",
    "CATALYST_PUBLIC_BASE_URL",
    "CATALYST_VERIFICATION_KEY",
    "CATALYST_EFFECT_JOURNAL_DIR",
)


def worker_env(sink_dir, **overrides):
    """An explicit, minimal environment for a worker subprocess: the application role's login, synthetic
    settings, a run-owned file sink and short synthetic timings. Built from scratch, not inherited."""
    from django.conf import settings
    from django.db import connection

    env = {name: os.environ[name] for name in ("PATH", "LANG") if name in os.environ}
    env.update({name: os.environ[name] for name in WORKER_SETTINGS})
    env.update(
        HOME="/tmp",
        PYTHONDONTWRITEBYTECODE="1",
        DJANGO_SETTINGS_MODULE="config.settings",
        CATALYST_ENV="test",
        CATALYST_DB_NAME=connection.settings_dict["NAME"],
        CATALYST_DB_USER=settings.CATALYST_DB_ROLES["app"],
        CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_APP_PASSWORD"],
        CATALYST_EMAIL_BACKEND="django.core.mail.backends.filebased.EmailBackend",
        CATALYST_EMAIL_FILE_PATH=str(sink_dir),
        CATALYST_WORKER_LEASE_SECONDS="2",
        CATALYST_WORKER_POLL_SECONDS="0.1",
        CATALYST_WORKER_RETRY_SECONDS="0",
        CATALYST_EMAIL_TIMEOUT_SECONDS="1",
    )
    env.update(overrides)
    return {k: v for k, v in env.items() if v is not None}


def worker_process(sink_dir, *args, module=None, **overrides):
    """Start a worker subprocess: the real `manage.py run_worker`, or `module` (a test child that installs
    a fault seam and then runs the same command)."""
    cmd = (
        [sys.executable, "-m", module]
        if module
        else [sys.executable, "manage.py", "run_worker"]
    )
    return subprocess.Popen(
        [*cmd, *args],
        cwd=ROOT,
        env=worker_env(sink_dir, **overrides),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def resume_pauses(*applications, note="synthetic resume (test setup)") -> int:
    """Clear automation pauses in the shape the pause guard requires (workflow 0005; 9kg.6): the `automation_resumed`
    history event, recorded by staff with an actor reference and a note, in the transaction that deletes the row.
    For tests that step past a pause as setup, without the staff service's policy (permissions, open causes): the
    service itself and its policy are tested in tests/test_processing.py and test_reminders.py. With no application
    given, every application's pause is cleared; the restore hold is never touched. Returns the rows cleared."""
    from django.db import transaction

    from applications.models import Application, ApplicationEvent
    from workflow.models import AutomationPause

    with transaction.atomic():
        rows = AutomationPause.objects.filter(subject_type="application")
        if applications:
            rows = rows.filter(subject_id__in=[a.public_ref for a in applications])
        for row in rows:
            application = Application.objects.get(public_ref=row.subject_id)
            ApplicationEvent.objects.create(
                application=application,
                kind="automation_resumed",
                actor_type=ApplicationEvent.ActorType.STAFF,
                actor_ref="user:test-setup",
                data={
                    "note": note,
                    "paused_by": row.actor_ref,
                    "pause_reason": row.reason,
                    "system_pause": row.actor_ref == "system"
                    or row.actor_ref.startswith("system:"),
                },
            )
        return rows.delete()[0]


# 9kg.25: the erasure key tests use (synthetic; never a real key), and the replay marker the post-restore review and lift
# require, for tests about something else: the replay with nothing to replay, written straight to the journal.
ERASURE_KEY = "synthetic-erasure-key-for-tests-only-0123456789abcdef"  # gitleaks:allow (synthetic; never a real key)


def mark_erasures_replayed() -> None:
    from erasure import replay
    from workflow import journal

    if journal.configured():
        try:
            replay.mark(journal.read(), ERASURE_KEY.encode())
        except journal.JournalError:
            pass  # a broken journal: the review refuses on it, as it must


def place_restore_hold(reason="restore hold (test)", actor_ref="test") -> int:
    """The restore hold, placed as the owner (9kg.25: the application role may not insert a `system` pause row).
    Returns the row's id."""
    import psycopg
    from django.conf import settings
    from django.db import connection

    from config.backup import RESTORE_HOLD

    with psycopg.connect(
        host=connection.settings_dict["HOST"],
        port=connection.settings_dict["PORT"],
        dbname=connection.settings_dict["NAME"],
        user=settings.CATALYST_DB_ROLES["owner"],
        password=os.environ["CATALYST_DB_OWNER_PASSWORD"],
        autocommit=True,
    ) as conn:
        return conn.execute(
            "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref, created_at)"
            " VALUES (%s, %s, %s, %s, now()) RETURNING id",
            [*RESTORE_HOLD, reason, actor_ref],
        ).fetchone()[0]


def bootstrap_runtime_agent(*args, expect=0):
    import os
    import sys
    from django.conf import settings
    from django.db import connection

    result = run(
        [sys.executable, "manage.py", "catalyst_agent_account", *args],
        CATALYST_DB_NAME=connection.settings_dict["NAME"],
        CATALYST_DB_USER=settings.CATALYST_DB_ROLES["owner"],
        CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
        CATALYST_QUALIFICATION_AUTHORITY="explicit_permission",
    )
    assert result.returncode == expect, (result.stdout, result.stderr)
    return result.stdout + result.stderr


def on_file(email, *args):
    return json.loads(
        manage_as_owner(
            "catalyst_member_on_file",
            email,
            *args,
            "--completion-verified",
            "--recorded-by",
            "owner probe",
        ).stdout
    )


def repeat_submission(app):
    """The event a repeated form leaves on a case."""
    from applications.models import ApplicationEvent

    return ApplicationEvent.objects.create(
        application=app,
        kind="repeat_submission",
        actor_type="applicant",
        data={"version_number": 2},
    )


def confirm_repeats(app, *repeats):
    """A person's record that these repeated forms are this same case."""
    from applications.models import ApplicationEvent
    from workflow.onboarding_guard import REPEAT_CONFIRMED

    return ApplicationEvent.objects.create(
        application=app,
        kind=REPEAT_CONFIRMED,
        actor_type="staff",
        actor_ref="user:1",
        data={"events": [repeat.pk for repeat in repeats]},
    )


@contextmanager
def line_work(module):
    """Count the Python steps `module` takes inside the block (`.lines` on the yielded object): each line it runs and
    each function or generator it starts or resumes, so a one-line generator loop counts too. It uses
    `sys.monitoring`, so it coexists with a coverage tool. A count is the same on a busy host as on an idle one, which
    elapsed time is not (bbl.20)."""
    monitoring = sys.monitoring
    tool = monitoring.PROFILER_ID
    path = module.__file__
    work = SimpleNamespace(lines=0)
    events = (
        monitoring.events.LINE,
        monitoring.events.PY_START,
        monitoring.events.PY_RESUME,
    )

    def on_step(code, where):
        if code.co_filename == path:
            work.lines += 1

    monitoring.use_tool_id(tool, "catalyst-line-work")
    try:
        for event in events:
            monitoring.register_callback(tool, event, on_step)
        monitoring.set_events(tool, sum(events))
        yield work
    finally:
        monitoring.set_events(tool, 0)
        for event in events:
            monitoring.register_callback(tool, event, None)
        monitoring.free_tool_id(tool)


def _cpu_per_scan(scan, text, clear, reps):
    """Process CPU seconds one `scan(text)` took, averaged over `reps` scans with the caches cleared before each. CPU
    time is not the wall clock: waiting for a busy host adds nothing to it."""
    started = time.process_time()
    for _ in range(reps):
        for forget in clear:
            forget()
        scan(text)
    return (time.process_time() - started) / reps


def scan_growth(scan, text, *, clear=(), shrink=4, min_cpu=0.04, repeats=7):
    """The median, over `repeats` back-to-back pairs, of the CPU time of `scan(text)` divided by the CPU time of
    `scan` over the first `1/shrink` of `text`. Each timing runs the scan as many times as it takes to use `min_cpu`
    seconds. A scan linear in its input reads about `shrink`; a quadratic one about `shrink` squared."""
    small = text[: len(text) // shrink]
    for forget in clear:
        forget()
    started = time.process_time()
    scan(small)
    probe = max(time.process_time() - started, 1e-6)
    reps = min(max(1, round(min_cpu / probe)), 1000)
    ratios = sorted(
        _cpu_per_scan(scan, text, clear, reps)
        / max(_cpu_per_scan(scan, small, clear, reps), 1e-9)
        for _ in range(repeats)
    )  # each pair is measured back to back, so a busy host slows both runs of a pair alike
    return ratios[
        len(ratios) // 2
    ]  # the median: one disturbed pair, either way, decides nothing


def assert_scan_is_linear(
    module,
    scan,
    text,
    *,
    clear=(),
    lines_per_char=4,
    shrink=4,
    max_ratio=8.0,
    min_cpu=0.04,
    repeats=7,
):
    """Prove `scan(text)` does no more than linear work, without reading the wall clock (bbl.20). `clear` lists the
    callables that empty the scan's caches; they run before every scan, so each one does its whole work.

    Two checks. First, work done in Python: the steps `module` takes (`line_work`) may not exceed `lines_per_char`
    per character of `text`. The linear scans stay under one step per character (the measured worst case is 0.82), and
    a Python loop that rescans the text for each match (a quadratic scan) runs orders of magnitude more, so the count
    separates the two exactly, on an idle host and a loaded one alike. Second, work done in C, which a step count
    cannot see (a regex, a one-line comprehension, a copy): `scan_growth`, the CPU-time growth from a quarter of the
    text to all of it. A linear scan costs four times as much on four times the text and a quadratic one sixteen
    times, so `max_ratio` (8) sits between them with a factor of two to spare on each side.

    Measured (bbl.20), median of seven pairs, on this host (load average 6 to 23 from other work): the 48 real scans
    (twelve inputs, four classifiers) read 3.5 to 5.5 over four runs, and 2.8 to 6.4 beside 24 busy processes (the
    top of the range is memory effects on the large inputs: a quarter fits in the processor cache, the whole does
    not). The quadratic C stub of the self-tests reads 15 to 16.4 and 15 to 21 under the same two conditions. Two
    earlier forms were rejected. Half against whole (limit 3.4): linear read 2 to 3 and quadratic 3.7 to 4.4, too
    little room. The least of several blocks per size: it read 3.7 on a linear scan under load, because the two sizes
    were not measured under the same load."""
    for forget in clear:
        forget()
    with line_work(module) as work:
        result = scan(text)
    assert work.lines > 0, "the scan never reached the module: nothing was measured"
    assert work.lines <= lines_per_char * len(text), (
        f"{work.lines} steps for {len(text)} characters: more than {lines_per_char} per character"
    )
    growth = scan_growth(
        scan, text, clear=clear, shrink=shrink, min_cpu=min_cpu, repeats=repeats
    )
    assert growth < max_ratio, (
        f"CPU time grew {growth:.1f} times for {shrink} times the text (limit {max_ratio})"
    )
    return result
