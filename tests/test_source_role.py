"""dy7.9.2: the django_history source observer runs as its own SELECT-only database role.

The seven-source onboarding cycle's Django-history observer must be independent of the runtime principal: it connects
as the source role (workflow 0009 grants SELECT on exactly the tables `native()` reads), declares the `source` process
kind before any query, and is refused under any other login. The web, worker and post-restore processes may not run
as the source role, and the source process holds none of the secrets it does not need."""

import contextlib
import hashlib
import importlib
import importlib.util
import json
import os
import sys
import time
from io import StringIO
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections
from psycopg import errors

from config import guards, runtime
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction
from tests.support import ROOT, manage_as_owner, run
from tests.test_agreements import a, c, d, ev, g, p2, tls  # noqa: F401  (the otp and clarification chains)
from tests.test_agreement_completion import h  # noqa: F401
from tests.test_agreement_custody import k  # noqa: F401
from tests.test_onboarding_sources import publisher_estate  # noqa: F401
from tests.test_onboarding_outcomes import routine  # noqa: F401
from tests.test_parity_mxroute import mx, otp  # noqa: F401
from tests.test_db_roles import connect  # noqa: F401  (fixture)

ROLES = django_settings.CATALYST_DB_ROLES
GRANTS = importlib.import_module("workflow.migrations.0009_source_role_grants")
# dy7.11.2: the journey effects' extra column reads (workflow 0010), on top of 0009.
JOURNEY_GRANTS = importlib.import_module(
    "workflow.migrations.0010_source_role_journey_grants"
)
# dy7.10.1: the ledger's wait counters (workflow 0011), which every ORM read of a PendingAction selects.
WAIT_GRANTS = importlib.import_module("workflow.migrations.0011_source_waits")
# dy7.9.15: how an attempt ended (workflow 0015), so a definitive refusal is told from an earlier send. The module's
# `SOURCE_COLUMNS` are this role's share; its `COLUMNS` belong to the correspondence capture role.
ATTEMPT_GRANTS = importlib.import_module(
    "workflow.migrations.0015_attempt_refusal_reads_grants"
)
ATTEMPT_COLUMNS = {
    (t, c) for t, columns in ATTEMPT_GRANTS.SOURCE_COLUMNS.items() for c in columns
}
# bbl.14.1: the one column of the link mode's reveal pair the observer's whole-row ORM reads of a series select
# (provisioning 0011; `reveal_ciphertext` is never granted and the series manager never selects it).
# bbl.24.2: a case's pending or confirmed address retention and its proved second address (workflow 0017).
RETENTION_GRANTS = importlib.import_module(
    "workflow.migrations.0017_address_retention_source_grant"
)
CADENCE_GRANTS = {("correspondence_question", "approved_at")}
REVEAL_GRANTS = {("provisioning_credentialsetup", "revealed_at")}
GRANTED = (
    {
        (t, c)
        for module in (GRANTS, JOURNEY_GRANTS, WAIT_GRANTS, RETENTION_GRANTS)
        for t, columns in module.COLUMNS.items()
        for c in columns
    }
    | REVEAL_GRANTS
    | ATTEMPT_COLUMNS
    | CADENCE_GRANTS
)
READ_ONLY_ROLES = (
    ROLES["source"],
    ROLES["capture_identity"],
    ROLES["capture_correspondence"],
    ROLES["capture_agreements"],
    ROLES["capture_flask_history"],
    ROLES["capture_membership"],
    ROLES["capture_mailbox"],
)  # the roles provisioning makes NOINHERIT and read-only
# Secrets the source observer never needs: it reads the database and writes its own manifest, nothing else.
LISTS = {
    "CATALYST_ERASURE_PREVIOUS_KEYS",
    "CATALYST_VERIFICATION_FALLBACK_KEYS",
    "CATALYST_AGREEMENT_WEBHOOK_SECRETS",
}
NOT_HELD = {name: [] if name in LISTS else "" for name in guards.SOURCE_DENIED_SECRETS}


@contextlib.contextmanager
def as_source(settings, role_key="source", process_role="source"):
    """This process run as the source observer would be: CATALYST_PROCESS_ROLE=source, no secret it does not hold,
    connecting as `role_key`. The kind is declared by the command's own declare_source()."""
    default = connections["default"]
    saved = (
        default.settings_dict["USER"],
        default.settings_dict["PASSWORD"],
        settings.CATALYST_PROCESS_ROLE,
        runtime._declared["kind"],
        {name: getattr(settings, name, None) for name in NOT_HELD},
    )
    connections.close_all()
    settings.CATALYST_PROCESS_ROLE = process_role
    for name, value in NOT_HELD.items():
        setattr(settings, name, value)
    default.settings_dict.update(
        USER=ROLES[role_key],
        PASSWORD=os.environ[f"CATALYST_DB_{role_key.upper()}_PASSWORD"],
    )
    try:
        yield
    finally:
        connections.close_all()
        default.settings_dict.update(USER=saved[0], PASSWORD=saved[1])
        settings.CATALYST_PROCESS_ROLE = saved[2]
        runtime._declared["kind"] = saved[3]
        for name, value in saved[4].items():
            setattr(settings, name, value)


def observe_as_source(settings, request):
    with as_source(settings):
        cycle.declare_source()
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user")
            assert cursor.fetchone()[0] == ROLES["source"]
        return cycle.native(request)


def _verification_requests(tmp_path, client, monkeypatch, count=1):
    from tests.test_intake import post

    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    queue = tmp_path / "batch"
    queue.mkdir(mode=0o700)
    discovery = {"batch_directory": queue, "limit": count}
    for n in range(count):
        assert post(client, email=f"source-{n}@example.test").status_code == 302
    cycle.discover(
        discovery
    )  # as the application login, as before: discovery writes the batch file
    return discovery, sources.load_batch(discovery)["requests"]


# --- positive: the real observation under the source login -------------------------------------------------------


def test_dy792_the_source_role_observes_a_first_verification_under_its_own_login(
    tmp_path, client, monkeypatch, privileged_reset, settings
):
    _, (request,) = _verification_requests(tmp_path, client, monkeypatch)
    action = PendingAction.objects.get(pk=request["action"])
    baseline = PendingAction.objects.filter(pk=action.pk).values().get()
    manifest = observe_as_source(settings, request)
    assert manifest["scope"] == request["scope"] and manifest["action"] == action.pk
    assert (
        manifest["source"] == "django_history" and manifest["effect"] == sources.VERIFY
    )
    for key in (
        "case",
        "input",
        "identities",
        "scope",
    ):  # substitution is refused under the source login too
        with pytest.raises(ValueError):
            observe_as_source(
                settings, {**request, key: receipts.digest("substitution")}
            )
    assert PendingAction.objects.filter(pk=action.pk).values().get() == baseline


def test_dy792_the_django_history_command_publishes_under_the_source_login(
    tmp_path, client, monkeypatch, privileged_reset, settings, publisher_estate
):
    """The whole command path: the operator's config, the declared kind, the connection check and the manifest."""
    from tests.test_intake import post

    estate = publisher_estate
    discovery = {"batch_directory": estate.queue, "limit": 1}
    assert post(client, email="source-command@example.test").status_code == 302
    estate.reader[0] = estate.owner
    assert cycle.discover(discovery)["requested"] == 1
    (request,) = sources.load_batch(discovery)["requests"]
    conf_dir = tmp_path / "source-config"
    conf_dir.mkdir(mode=0o700)
    conf = {k: str(v) for k, v in estate.configs["django_history"].items()}
    estate.put(conf_dir, "config.json", estate.encode(conf), estate.owner)
    estate.reader[0] = estate.uids["django_history"]
    out = StringIO()
    with as_source(settings):
        call_command(
            "catalyst_onboarding_cycle",
            "django_history",
            "--config",
            str(conf_dir / "config.json"),
            stdout=out,
        )
        assert runtime.process_kind() == "source"
    result = json.loads(out.getvalue())
    assert (
        result["role"] == "django_history"
        and result["requested"] == 1
        and result["held"] == 0
    )
    export = json.loads(
        (
            estate.configs["django_history"]["source_directory"]
            / (request["scope"] + ".json")
        ).read_bytes()
    )
    assert (
        export["scope"] == request["scope"]
        and export["finding"]
        == receipts.required_findings(sources.VERIFY)["django_history"]
    )


@pytest.mark.parametrize("mode", ["one_time_password"])
def test_dy792_the_source_role_observes_a_first_credential_for_a_new_mailbox(
    otp, monkeypatch, settings, mode
):
    from tests.test_parity_mxroute import password_template
    from tests.test_provisioning import approved
    from workflow import ledger

    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = mode
    password_template(otp)
    app, _ = approved(otp, monkeypatch)
    registry = {
        k: v for k, v in ledger.handlers().items() if k not in sources.CREDENTIALS
    }
    for _ in range(30):
        if not ledger.run_one(registry):
            break
    action = PendingAction.objects.get(
        kind__in=sources.CREDENTIALS, subject_id=app.public_ref
    )
    expected = cycle._request(action)
    assert observe_as_source(settings, expected)["mailbox"] == expected["mailbox"]
    with pytest.raises(ValueError):
        observe_as_source(settings, {**expected, "mailbox": "0" * 64})


def test_dy792_the_source_role_observes_the_initial_nda_and_its_provider_steps(
    otp, monkeypatch, settings
):
    from tests.test_agreements import activate as activate_nda, admitted, approve
    from workflow import ledger
    from workflow.onboarding_nda import writer_tag

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = (
        "https://sign.example.test"  # a complete service configuration
    )
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = "1" * 64
    settings.CATALYST_AGREEMENT_WRITER_SHA256 = writer_tag("1" * 64)
    app = admitted(otp, monkeypatch)
    approve(otp)
    activate_nda()
    handoff = PendingAction.objects.get(kind="issue_nda", subject_id=app.public_ref)
    req = cycle._request(handoff)
    assert observe_as_source(settings, req)["template"] == req["template"]
    assert ledger.run_one({handoff.kind: ledger.handlers()[handoff.kind]})
    action = PendingAction.objects.get(
        kind="create_agreement", subject_id=app.public_ref
    )
    req = cycle._request(action)
    # The provider token stays with the worker: the source reads the enrolled writer digest, never the credential.
    assert observe_as_source(settings, req)["provider"] == req["provider"]


def test_dy792_the_source_role_observes_a_first_clarification_question(
    c, monkeypatch, settings
):
    from django.test import Client
    from django.urls import reverse

    from correspondence.models import Question
    from tests.test_assessment import valid
    from tests.test_clarification import ASK, assessed_with

    app, _ = assessed_with(c, monkeypatch, valid())
    client = Client()
    client.force_login(c.author)
    client.post(
        reverse("assessments_staff:author", args=[app.public_ref]),
        {
            "text": ASK,
            "criterion": "contribution",
            "gap": "No sample shows the applicant's part.",
            "route": "",
        },
    )
    question = Question.objects.get(application=app)
    client.post(reverse("correspondence_staff:approve", args=[question.public_id]))
    action = PendingAction.objects.get(
        kind="send_message", subject_id=app.public_ref, status="queued"
    )
    request = cycle._request(action)
    assert request["effect"] == sources.QUESTION
    assert observe_as_source(settings, request)["questions"] == [
        str(question.public_id)
    ]


# --- negative: the grant is SELECT on exactly the observed tables ---------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref, created_at)"
        " VALUES ('system', gen_random_uuid(), 'x', 'x', now())",
        "UPDATE workflow_pendingaction SET status = status",
        "DELETE FROM workflow_pendingaction",
        "UPDATE applications_application SET stage = stage",
        "DELETE FROM correspondence_outboundmessage",
        "UPDATE agreements_agreementinstance SET issue_status = issue_status",
        "UPDATE provisioning_credentialsetup SET state = state",
        "TRUNCATE correspondence_staffitem",
        "SELECT id FROM workflow_pendingaction FOR UPDATE",
        "SELECT count(*) FROM accounts_user",
        "SELECT count(*) FROM django_session",
        "SELECT count(*) FROM otp_totp_totpdevice",
        "SELECT count(*) FROM assessments_evidencecapture",
        "SELECT count(*) FROM erasure_erasureaudit",
        "SELECT * FROM applications_application",
        "SELECT submitted_fields FROM applications_submissionversion",
        "SELECT data FROM firstgen_importedrecord",
        "SELECT output, snapshot FROM assessments_assessmentrun",
        "SELECT rationale FROM assessments_qualificationdecision",
        "SELECT date_header FROM correspondence_inboundmessage",
        "SELECT nextval(pg_get_serial_sequence('workflow_pendingaction', 'id'))",
    ],
)
def test_dy792_the_source_role_reads_only_and_reaches_nothing_else(
    privileged_reset, statement
):
    source = privileged_reset.connect("source", autocommit=True)
    # The login defaults to read-only transactions (defence in depth); lift that here so the grants alone are shown.
    source.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
    with pytest.raises(errors.InsufficientPrivilege):
        source.execute(statement)


def test_dy792_the_source_login_defaults_to_read_only_transactions(privileged_reset):
    source = privileged_reset.connect("source", autocommit=True)
    assert source.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
    with pytest.raises(errors.ReadOnlySqlTransaction):
        source.execute("DELETE FROM workflow_pendingaction WHERE false")


def test_dy792_provisioning_reads_back_the_source_role_read_only_default(
    privileged_reset,
):
    """scripts/provision_db_roles.py sets it and check() refuses a source role without it."""
    import psycopg

    from tests.support import superuser_login

    spec = importlib.util.spec_from_file_location(
        "provision_db_roles", ROOT / "scripts" / "provision_db_roles.py"
    )
    provision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(provision)
    user, password = superuser_login()
    names = list(ROLES.values())
    with psycopg.connect(
        host=connection.settings_dict["HOST"],
        port=connection.settings_dict["PORT"],
        dbname=connection.settings_dict["NAME"],
        user=user,
        password=password,
        autocommit=True,
    ) as admin:
        assert (
            provision.check(
                admin, names, ROLES["owner"], READ_ONLY_ROLES, READ_ONLY_ROLES
            )
            == []
        )
        admin.execute(
            f'ALTER ROLE "{ROLES["source"]}" RESET default_transaction_read_only'
        )
        try:
            assert provision.check(
                admin, names, ROLES["owner"], READ_ONLY_ROLES, READ_ONLY_ROLES
            ) == [f"role {ROLES['source']} does not default to read-only transactions"]
        finally:
            admin.execute(
                f'ALTER ROLE "{ROLES["source"]}" SET default_transaction_read_only = on'
            )


def test_dy7101_the_source_role_reads_the_wait_columns_and_cannot_write_them(
    privileged_reset, settings
):
    """workflow 0011: the ledger's wait counters are readable as the source role (every ORM read of a PendingAction
    selects them) and writable by nobody but the application role."""
    import uuid

    action = PendingAction.objects.create(
        kind="send_verification",
        subject_type="application",
        subject_id=uuid.uuid4(),
        idempotency_key=f"synthetic:{uuid.uuid4()}",
        source_waits=2,
    )
    with as_source(settings):
        cycle.declare_source()
        row = PendingAction.objects.filter(pk=action.pk).values(
            "source_waits", "source_wait_since"
        )
        assert list(row) == [{"source_waits": 2, "source_wait_since": None}]
        assert (
            PendingAction.objects.get(pk=action.pk).source_waits == 2
        )  # the whole-row ORM read
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT has_column_privilege(%s, 'workflow_pendingaction', c, p) FROM unnest(%s::text[]) c,"
                " unnest(%s::text[]) p ORDER BY 1",
                [
                    ROLES["source"],
                    list(WAIT_GRANTS.COLUMNS["workflow_pendingaction"]),
                    ["INSERT", "UPDATE"],
                ],
            )
            assert [r[0] for r in cursor.fetchall()] == [False] * 4
    owner = privileged_reset.connect("owner", autocommit=True)
    app_can = [
        owner.execute(
            "SELECT has_column_privilege(%s, 'workflow_pendingaction', %s, 'UPDATE')",
            [ROLES["app"], column],
        ).fetchone()[0]
        for column in WAIT_GRANTS.COLUMNS["workflow_pendingaction"]
    ]
    assert app_can == [
        True,
        True,
    ]  # the ledger's own role writes them: nobody else does


@pytest.mark.django_db
def test_dy792_the_source_role_holds_select_on_exactly_the_granted_columns():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.relname, a.attname, has_column_privilege(%s, c.oid, a.attnum, 'SELECT'),"
            " has_column_privilege(%s, c.oid, a.attnum, 'INSERT') OR has_column_privilege(%s, c.oid, a.attnum, 'UPDATE')"
            " OR has_column_privilege(%s, c.oid, a.attnum, 'REFERENCES')"
            " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p')",
            [ROLES["source"]] * 4,
        )
        rows = cursor.fetchall()
        cursor.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p') AND (has_table_privilege(%s, c.oid,"
            " 'SELECT') OR has_table_privilege(%s, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'))",
            [ROLES["source"]] * 2,
        )
        whole_tables = cursor.fetchone()[0]
        cursor.execute(
            "SELECT count(*) FROM pg_sequences WHERE schemaname = 'public' AND"
            " (has_sequence_privilege(%s, schemaname || '.' || sequencename, 'USAGE')"
            "  OR has_sequence_privilege(%s, schemaname || '.' || sequencename, 'SELECT')"
            "  OR has_sequence_privilege(%s, schemaname || '.' || sequencename, 'UPDATE'))",
            [ROLES["source"]] * 3,
        )
        sequences_reachable = cursor.fetchone()[0]
        cursor.execute(
            "SELECT rolsuper, rolinherit, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin"
            " FROM pg_roles WHERE rolname = %s",
            [ROLES["source"]],
        )
        attributes = cursor.fetchone()
    readable = {(table, column) for table, column, select, _ in rows if select}
    assert readable == GRANTED
    assert not {
        (t, c) for t, columns in JOURNEY_GRANTS.COLUMNS.items() for c in columns
    } & {(t, c) for t, columns in GRANTS.COLUMNS.items() for c in columns}
    assert not {
        (t, c) for t, columns in WAIT_GRANTS.COLUMNS.items() for c in columns
    } & {
        (t, c)
        for module in (GRANTS, JOURNEY_GRANTS)
        for t, columns in module.COLUMNS.items()
        for c in columns
    }
    assert not any(write for *_, write in rows)
    assert whole_tables == 0  # column grants only: no table-wide SELECT anywhere
    assert sequences_reachable == 0
    assert attributes == (False, False, False, False, False, False, True)
    # The personal and decision payloads the observer never reads stay out of reach.
    for table, column in (
        ("applications_submissionversion", "submitted_fields"),
        ("applications_application", "display_name"),
        ("firstgen_importedrecord", "data"),
        ("assessments_assessmentrun", "snapshot"),
        ("assessments_assessmentrun", "output"),
        ("assessments_qualificationdecision", "rationale"),
        ("correspondence_inboundmessage", "from_address"),
        ("correspondence_inboundmessage", "references"),
    ):
        assert (table, column) not in readable, (table, column)


# --- the process binding ------------------------------------------------------------------------------------------


def _observer_process(tmp_path, **env):
    """The real command line: manage.py runs its system checks, then the observer declares itself and connects."""
    return run(
        [
            sys.executable,
            "manage.py",
            "catalyst_onboarding_cycle",
            "django_history",
            "--config",
            str(tmp_path / "absent" / "config.json"),
        ],
        CATALYST_DB_NAME=connection.settings_dict["NAME"],
        **env,
    )


@pytest.mark.django_db
def test_dy792_a_real_observer_process_starts_only_as_the_source_login(tmp_path):
    source = {
        "CATALYST_DB_USER": ROLES["source"],
        "CATALYST_DB_PASSWORD": os.environ["CATALYST_DB_SOURCE_PASSWORD"],
    }
    # As the source login and role, with no link-signing key: start-up, the declared kind's guards and the connection
    # check all pass (no django_migrations or django_content_type read), and only the absent configuration stops it.
    started = _observer_process(
        tmp_path,
        CATALYST_PROCESS_ROLE="source",
        CATALYST_VERIFICATION_KEY=None,
        **source,
    )
    assert (
        started.returncode != 0
        and "source configuration or batch unavailable" in started.stderr
    ), started.stderr
    app = {
        "CATALYST_DB_USER": ROLES["app"],
        "CATALYST_DB_PASSWORD": os.environ["CATALYST_DB_APP_PASSWORD"],
    }
    refused = _observer_process(
        tmp_path, CATALYST_PROCESS_ROLE="source", CATALYST_VERIFICATION_KEY=None, **app
    )
    assert refused.returncode != 0 and "not the source role" in refused.stderr, (
        refused.stderr
    )
    unbound = _observer_process(tmp_path, CATALYST_PROCESS_ROLE=None, **source)
    assert (
        unbound.returncode != 0
        and "only as CATALYST_PROCESS_ROLE=source" in unbound.stderr
    ), unbound.stderr
    for output in (started, refused, unbound):
        assert (
            os.environ["CATALYST_DB_SOURCE_PASSWORD"]
            not in output.stdout + output.stderr
        )


def test_dy792_django_history_refuses_any_login_or_process_role_but_the_source(
    tmp_path, privileged_reset, settings
):
    missing = str(tmp_path / "never-read.json")
    # Without the source process role the command refuses before it reads any configuration or opens a connection.
    with (
        as_source(settings, process_role=""),
        pytest.raises(CommandError, match="only as CATALYST_PROCESS_ROLE=source"),
    ):
        call_command("catalyst_onboarding_cycle", "django_history", "--config", missing)
    # As the application login (or any other) the declared source kind's connection check refuses it.
    for other in ("app", "fetcher", "backup", "retention"):
        with (
            as_source(settings, role_key=other),
            pytest.raises(CommandError, match="not the source role"),
        ):
            call_command(
                "catalyst_onboarding_cycle", "django_history", "--config", missing
            )
    # The connection receiver itself refuses the wrong login, whichever query comes first.
    with as_source(settings, role_key="app"):
        runtime.declare_process("source")
        with pytest.raises(ImproperlyConfigured, match="not the source role"):
            connection.ensure_connection()
    # A held secret the observer does not need is refused once the kind is declared.
    with as_source(settings):
        settings.CATALYST_CUSTODY_WRAPPING_KEY = "ab" * 32
        with pytest.raises(
            CommandError,
            match="CATALYST_CUSTODY_WRAPPING_KEY may not be given to the source",
        ):
            call_command(
                "catalyst_onboarding_cycle", "django_history", "--config", missing
            )


def test_dy792_the_web_worker_and_post_restore_processes_cannot_run_as_the_source(
    privileged_reset, settings
):
    # The worker command refuses the source process role outright, and an ordinary worker the source login.
    with (
        as_source(settings),
        pytest.raises(
            CommandError, match="worker may not run as CATALYST_PROCESS_ROLE=source"
        ),
    ):
        call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    with as_source(settings, process_role=""):
        runtime.declare_process("worker")
        with pytest.raises(ImproperlyConfigured, match="not the application role"):
            connection.ensure_connection()
    with as_source(settings, process_role=""):
        runtime.declare_process("web")
        with pytest.raises(ImproperlyConfigured, match="not the application role"):
            connection.ensure_connection()
    for kind in ("web", "worker", "reconcile"):
        assert guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="source"), kind
        ) == [f"the {kind} process may not run as CATALYST_PROCESS_ROLE=source"]
    assert (
        guards.process_role_problems(
            SimpleNamespace(CATALYST_PROCESS_ROLE="source"), "management"
        )
        == []
    )
    assert guards.process_role_problems(
        SimpleNamespace(CATALYST_PROCESS_ROLE="worker"), "source"
    ) == [
        "the django_history source observer runs only as CATALYST_PROCESS_ROLE=source"
    ]
    # And through the whole start-up check: a web process claiming the source role is refused.
    settings.CATALYST_PROCESS_ROLE = "source"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(guards, "_process_kind", lambda: "web")
        assert (
            "the web process may not run as CATALYST_PROCESS_ROLE=source"
            in guards.all_problems(settings, {})
        )


def test_dy792_the_source_role_holds_no_secret_it_does_not_need(settings):
    role = SimpleNamespace(CATALYST_PROCESS_ROLE="source")
    assert (
        "source" in guards.TWENTY_TOKEN_DENIED_ROLES
        and "source" in guards.CUSTODY_KEY_DENIED_ROLES
    )
    settings.CATALYST_PROCESS_ROLE = "source"
    settings.CATALYST_TWENTY_TOKEN = "synthetic-twenty-token"
    assert any(
        "CATALYST_TWENTY_TOKEN may be given only" in p
        for p in guards.twenty_problems(settings, {}, "management")
    )
    settings.CATALYST_TWENTY_TOKEN = ""
    settings.CATALYST_CUSTODY_WRAPPING_KEY = "cd" * 32
    assert any(
        "may not be given to the source process" in p
        for p in guards.custody_key_problems(settings, "management")
    )
    settings.CATALYST_CUSTODY_WRAPPING_KEY = ""
    # Like the fetcher, it builds no links: an empty link-signing key is admitted for it alone.
    assert (
        guards.process_role_problems(
            SimpleNamespace(**vars(role), CATALYST_VERIFICATION_KEY=""), "management"
        )
        == []
    )
    assert guards.process_role_problems(
        SimpleNamespace(CATALYST_PROCESS_ROLE="worker", CATALYST_VERIFICATION_KEY=""),
        "management",
    )
    # Once declared, the source kind is enforced like web and worker, so the erasure key is refused too.
    assert "source" in runtime.ENFORCED_KINDS
    settings.CATALYST_ERASURE_KEY = "synthetic-erasure-key"
    assert guards.erasure_key_problems(settings, "source")


def test_dy792_the_source_observer_is_denied_every_secret_but_its_login_and_the_django_key(
    settings,
):
    assert set(guards.SOURCE_DENIED_SECRETS) >= {
        "CATALYST_MAIL_PASSWORD",
        "CATALYST_AGREEMENT_WEBHOOK_SECRETS",
        "CATALYST_AGREEMENT_PROVIDER_TOKEN",
        "CATALYST_AGREEMENT_LEGACY_TOKEN",
        "CATALYST_ASSESSMENT_API_KEY",
        "CATALYST_TWENTY_TOKEN",
        "CATALYST_VERIFICATION_KEY",
        "CATALYST_CUSTODY_WRAPPING_KEY",
        "CATALYST_ERASURE_KEY",
    }
    assert not {"CATALYST_SECRET_KEY", "CATALYST_DB_PASSWORD"} & set(
        guards.SOURCE_DENIED_SECRETS
    )
    for name, value in NOT_HELD.items():
        setattr(settings, name, value)
    settings.CATALYST_PROCESS_ROLE = "source"
    assert guards.source_secret_problems(settings) == []
    for name in (
        "CATALYST_MAIL_PASSWORD",
        "CATALYST_AGREEMENT_PROVIDER_TOKEN",
        "CATALYST_ASSESSMENT_API_KEY",
    ):
        setattr(settings, name, "synthetic-held")
        # Unconditionally: parity off, any environment, at start-up before the kind is declared.
        assert guards.source_secret_problems(settings) == [
            f"{name} may not be given to the source observer (dy7.9.2)"
        ]
        assert (
            f"{name} may not be given to the source observer (dy7.9.2)"
            in guards.all_problems(settings, {})
        )
        setattr(settings, name, "")
    settings.CATALYST_AGREEMENT_WEBHOOK_SECRETS = ["synthetic-webhook"]
    assert guards.source_secret_problems(settings)
    settings.CATALYST_PROCESS_ROLE = "worker"
    assert (
        guards.source_secret_problems(settings) == []
    )  # only the source is held to it


def test_dy792_the_host_unit_runs_django_history_as_the_source_login():
    unit = (
        ROOT
        / "deploy"
        / "production"
        / "catalyst-onboarding-source@django_history.service.d"
        / "source-role.conf"
    )
    lines = [
        line.strip()
        for line in unit.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert lines[0] == "[Service]"
    assert "Environment=CATALYST_PROCESS_ROLE=source" in lines
    assert f"Environment=CATALYST_DB_USER={ROLES['source']}" in lines
    assert "Environment=CATALYST_SECRETS_DIR=%d" in lines
    credentials = sorted(
        line.split("=", 1)[1].split(":", 1)[0]
        for line in lines
        if line.startswith("LoadCredential=")
    )
    assert credentials == [
        "db_password",
        "secret_key",
    ]  # its own login and the Django key, nothing else
    assert (
        "LoadCredential=db_password:/etc/catalyst/onboarding-source/secrets/source_password"
        in lines
    )
    assert "PrivateTmp=yes" in lines
    readme = (ROOT / "deploy" / "production" / "README.md").read_text()
    assert (
        "catalyst-onboarding-source@django_history.service.d/source-role.conf" in readme
    )


def test_dy792_a_refusal_names_a_denied_read_apart_from_an_unqualified_obligation():
    from django.db import ProgrammingError

    denied = errors.InsufficientPrivilege("permission denied for table synthetic")
    try:
        try:
            raise denied
        except errors.InsufficientPrivilege as exc:
            raise ProgrammingError(str(exc)) from exc
    except ProgrammingError as wrapped:
        assert cycle.refusal_code(wrapped) == "insufficient_privilege"
    assert cycle.refusal_code(ValueError("x")) == "ValueError"
    assert cycle.refusal_code(PendingAction.DoesNotExist()) == "DoesNotExist"


def test_dy792_the_catalyst_e002_diagnostic_names_the_source_role():
    class Cursor:
        memberships = 0

        def __init__(self, user):
            self.user, self.queries = user, 0

        def execute(self, *args):
            self.queries += 1

        def fetchone(self):
            if self.queries > 1:  # the source's own membership count
                return (self.memberships,)
            return (self.user, False, False, False, False)

    assert runtime.role_problems(Cursor(ROLES["source"]), "source", ROLES) == []
    assert runtime.role_problems(Cursor(ROLES["app"]), "source", ROLES) == [
        f"source process connects as {ROLES['app']!r}, not the source role {ROLES['source']!r}"
    ]
    assert runtime.role_problems(Cursor(ROLES["source"]), "web", ROLES) == [
        f"web process connects as {ROLES['source']!r}, not the application role {ROLES['app']!r}"
    ]

    class Member(Cursor):
        def fetchone(self):
            return (
                self.user,
                False,
                False,
                False,
                True,
            )  # a member of the application role

    assert runtime.role_problems(Member(ROLES["source"]), "source", ROLES) == [
        f"the source role {ROLES['source']!r} is a member of a broader role"
    ]

    class Elsewhere(Cursor):
        memberships = 1  # a member of some other role, not one of Catalyst's

    assert runtime.role_problems(Elsewhere(ROLES["source"]), "source", ROLES) == [
        f"the source role {ROLES['source']!r} is a member of another role"
    ]
    assert (
        runtime.role_problems(Elsewhere(ROLES["app"]), "web", ROLES) == []
    )  # only the source is held to it


# --- a manifest for one effect never satisfies another ---------------------------------------------------------------


def test_dy792_a_manifest_published_for_one_effect_cannot_satisfy_another(
    tmp_path, monkeypatch
):
    """The same scope key, the same source exports, valid for `provision_welcome_password`: the assembler refuses to
    compose them for `provision_invite`, whose required findings are the same, because each manifest names its effect."""
    effect, other = "provision_welcome_password", "provision_invite"
    assert receipts.required_findings(effect) == receipts.required_findings(other)
    now = int(time.time())
    key = receipts.digest({"effect": effect, "input": "synthetic-new-mailbox"})
    root, ready = tmp_path / "sources", tmp_path / "ready"
    root.mkdir(mode=0o700)
    ready.mkdir(mode=0o700)
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    owners, uids, real_fstat = {}, {}, os.fstat

    class Owned:
        def __init__(self, st, uid):
            self.st, self.st_uid = st, uid

        def __getattr__(self, name):
            return getattr(self.st, name)

    def fstat(fd):
        st = real_fstat(fd)
        uid = owners.get((st.st_dev, st.st_ino))
        return st if uid is None else Owned(st, uid)

    for index, (source, finding) in enumerate(
        receipts.required_findings(effect).items()
    ):
        directory = root / source
        directory.mkdir(mode=0o700)
        (directory / "evidence").mkdir(mode=0o700)
        uids[source] = os.geteuid() + index + 1
        fact = {
            "scope": key,
            "finding": finding,
            "observed_at": now,
            "expires_at": now + 60,
        }
        raw = json.dumps({"source": source, "effect": effect, **fact}).encode()
        ref = hashlib.sha256(raw).hexdigest()
        (directory / "evidence" / (ref + ".json")).write_bytes(raw)
        (directory / (key + ".json")).write_text(
            json.dumps({**fact, "receipt_sha256": ref})
        )
        for path in (
            directory,
            directory / "evidence",
            directory / "evidence" / (ref + ".json"),
            directory / (key + ".json"),
        ):
            if path.is_file():
                path.chmod(0o640)
            st = path.stat()
            owners[(st.st_dev, st.st_ino)] = uids[source]
    monkeypatch.setattr(receipts.os, "fstat", fstat)

    def compose(name):
        receipts.main(
            [
                "--scope",
                key,
                "--effect",
                name,
                "--observations",
                str(root),
                "--publish-to",
                str(ready),
                "--publisher-uids",
                json.dumps(uids),
            ]
        )

    with pytest.raises(SystemExit) as refused:
        compose(other)
    assert refused.value.code == 1 and not (ready / (key + ".json")).exists()
    compose(effect)  # the manifests' own effect composes
    assert receipts.verified(
        json.loads((ready / (key + ".json")).read_bytes()), key, effect, time.time()
    )
    with pytest.raises(SystemExit):
        compose(
            other
        )  # and a later attempt for the other effect withdraws it rather than reusing it
    assert not (ready / (key + ".json")).exists()


# --- per-effect minimality: the onboarding estates, observed through the source role's grants ---------------------

# The effects each estate observes; together every effect native() attests except the first verification and the
# first clarification question, which the tests above observe under the real source login.
ESTATES = {
    "initial_nda": {"issue_nda", "create_agreement"},
    "first_credential[one_time_password]": {"provision_welcome_password"},
    "first_credential[set_your_own]": {"provision_invite"},
    "original_nda": {
        "issue_nda",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
        "remind_signing",
    },
    "continuation": {"provision_create"},
    "provider_binding": {"create_agreement"},
    "in_progress[one_time_password]": {
        "advance_agreements",
        "countersign_agreement",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
        "provision",
        "provision_create",
        "provision_activate",
    },
    "in_progress[set_your_own]": {
        "advance_agreements",
        "countersign_agreement",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
        "provision",
        "provision_create",
        "provision_activate",
        "initial_welcome",
    },
    # dy7.11.2: the pre-agreement journey.
    "receipt": {"send_receipt"},
    "evidence": {"start_evidence_collection"},
    "assessment": {"run_assessment"},
    "routine": {"routine_advance"},
    "coordinator[proceed_without_claims]": {"proceed_without_claims"},
    "coordinator[requeue_missing_assessment]": {"requeue_missing_assessment"},
    "coordinator[requeue_routine_advance]": {"requeue_routine_advance"},  # 9kg.124
    "service_reply": {"service_correspondence"},
    # dy7.11.2 fix pass: a requeued action is attested again (the observer's own due query and evidence).
    "retried_assessment": {"run_assessment"},
    "requeued_receipt": {"send_receipt"},
}


@pytest.fixture
def source_grants(monkeypatch):
    """Every native() call in the estate runs with the source role's privileges (SET ROLE inside the test's own
    transaction, so the uncommitted estate is visible). The application login is made a member of the source role
    only for the test, by the administrator, and the membership is revoked afterwards. A refusal the database raised
    for a missing grant is recorded even when the estate expects a refusal there, so it cannot hide."""
    import psycopg

    from tests.support import superuser_login

    user, password = superuser_login()
    admin = psycopg.connect(
        host=connection.settings_dict["HOST"],
        port=connection.settings_dict["PORT"],
        dbname=connection.settings_dict["NAME"],
        user=user,
        password=password,
        autocommit=True,
    )
    roles = f'"{ROLES["source"]}" {{}} "{ROLES["app"]}"'
    admin.execute(f"GRANT {roles.format('TO')}")
    observed = SimpleNamespace(effects=set(), denied=[])
    original = cycle.native

    def native(request):
        observed.effects.add(request["effect"])
        with connection.cursor() as cursor:
            cursor.execute(f'SET ROLE "{ROLES["source"]}"')
        try:
            return original(request)
        except ValueError as exc:
            if cycle.refusal_code(exc) == "insufficient_privilege":
                observed.denied.append(request["effect"])
            raise
        finally:
            with connection.cursor() as cursor:
                cursor.execute("RESET ROLE")

    monkeypatch.setattr(cycle, "native", native)
    try:
        yield observed
    finally:
        admin.execute(f"REVOKE {roles.format('FROM')}")
        admin.close()
    assert observed.denied == []


def _estate(name, observed):
    assert observed.denied == []
    assert ESTATES[name] <= observed.effects, ESTATES[name] - observed.effects


def test_dy792_estate_initial_nda_under_source_grants(
    otp, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_cycle_observes_only_initial_native_nda(otp, monkeypatch, settings)
    _estate("initial_nda", source_grants)


@pytest.mark.parametrize("mode", ["one_time_password", "set_your_own"])
def test_dy792_estate_first_credential_under_source_grants(
    otp, monkeypatch, settings, mode, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_cycle_observes_only_first_credential_for_its_verified_new_mailbox(
        otp, monkeypatch, settings, mode
    )
    _estate(f"first_credential[{mode}]", source_grants)


def test_dy792_estate_original_nda_under_source_grants(
    otp, settings, monkeypatch, publisher_estate, source_grants, tmp_path
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_original_nda_published_created_distributed_and_mailed_once(
        otp, settings, monkeypatch, publisher_estate, tmp_path, signed_late=False
    )
    _estate("original_nda", source_grants)


def test_dy792_estate_continuation_under_source_grants(
    otp, monkeypatch, settings, publisher_estate, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_continuation_receipt_clears_only_the_cases_own_history(
        otp, monkeypatch, settings, publisher_estate
    )
    _estate("continuation", source_grants)


def test_dy792_estate_provider_binding_under_source_grants(
    otp, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_first_nda_provider_binding_carries_no_continuation_fields(
        otp, monkeypatch, settings
    )
    _estate("provider_binding", source_grants)


@pytest.mark.parametrize("mode", ["one_time_password", "set_your_own"])
def test_dy792_estate_in_progress_to_activation_under_source_grants(
    otp, settings, monkeypatch, publisher_estate, mode, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_in_progress_applicant_reaches_activation_one_published_receipt_at_a_time(
        otp, settings, monkeypatch, publisher_estate, mode
    )
    _estate(f"in_progress[{mode}]", source_grants)


def test_dy792_every_attested_effect_is_observed_under_the_source_role():
    # test_clarification_reminders exercises the first question and each follow-up under the actual source login.
    covered = set().union(*ESTATES.values()) | {
        sources.VERIFY,
        sources.QUESTION,
        sources.REMINDER,
    }
    assert covered == sources.EFFECTS, sources.EFFECTS ^ covered


# dy7.11.2: the journey estates. A refusal those tests expect is still recorded if the database denied the read.


def test_dy7112_estate_receipt_under_source_grants(
    p2, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_send_receipt_is_discovered_for_a_new_submission_only(
        p2, monkeypatch, settings
    )
    _estate("receipt", source_grants)


def test_dy7112_estate_evidence_under_source_grants(ev, monkeypatch, source_grants):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_evidence_collection_is_discovered_for_the_one_adopted_version(
        ev, monkeypatch
    )
    _estate("evidence", source_grants)


def test_dy7112_estate_assessment_under_source_grants(
    a, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_run_assessment_is_discovered_for_the_cases_own_uninvoked_run(
        a, monkeypatch, settings
    )
    _estate("assessment", source_grants)


def test_dy7112_estate_routine_under_source_grants(
    routine, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_routine_advance_is_discovered_for_the_current_succeeded_run(
        routine, monkeypatch, settings
    )
    _estate("routine", source_grants)


@pytest.mark.parametrize(
    "verdict", ["proceed_without_claims", "requeue_missing_assessment"]
)
def test_dy7112_estate_coordinator_under_source_grants(
    runtime_agent, p2, monkeypatch, verdict, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_coordinator_actions_are_discovered_from_the_recomputed_verdict(
        runtime_agent, p2, monkeypatch, verdict
    )
    _estate(f"coordinator[{verdict}]", source_grants)


def test_dy7112_estate_service_reply_under_source_grants(
    p2, monkeypatch, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_a_service_reply_is_discovered_only_for_a_pre_nda_applicant(
        p2, monkeypatch
    )
    _estate("service_reply", source_grants)


def test_dy7112_estate_retried_assessment_under_source_grants(
    a, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_the_observer_attests_a_retried_assessment_with_its_own_earlier_attempt(
        a, monkeypatch, settings
    )
    _estate("retried_assessment", source_grants)


def test_dy7112_estate_requeued_receipt_under_source_grants(
    p2, monkeypatch, settings, source_grants
):
    from tests import test_onboarding_outcomes as outcomes

    outcomes.test_dy7112_the_observer_attests_a_requeued_receipt_only_until_a_send_is_recorded(
        p2, monkeypatch, settings
    )
    _estate("requeued_receipt", source_grants)


@pytest.mark.django_db
def test_dy7112_the_source_role_reads_when_an_accepted_send_was_recorded(source_grants):
    """`applications.confirmation.accepted_verification_sends` (the coordinator's verdict reads it) filters on the
    send's `sent_at`: the one column workflow 0010 grants on outbound messages."""
    from applications.confirmation import accepted_verification_sends

    with connection.cursor() as cursor:
        cursor.execute(f'SET ROLE "{ROLES["source"]}"')
    try:
        assert not accepted_verification_sends().exists()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")


def _source_readable(conn, role="source"):
    rows = conn.execute(
        "SELECT c.relname, a.attname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p')"
        " AND has_column_privilege(%s, c.oid, a.attnum, 'SELECT')",
        [ROLES[role]],
    ).fetchall()
    return {(table, column) for table, column in rows}


def test_dy7112_migration_0010_grants_exactly_its_columns_and_reverses_to_0009(connect):
    owner = connect("owner", autocommit=True)
    ten = {(t, c) for t, columns in JOURNEY_GRANTS.COLUMNS.items() for c in columns}
    nine = {(t, c) for t, columns in GRANTS.COLUMNS.items() for c in columns}
    eleven = {(t, c) for t, columns in WAIT_GRANTS.COLUMNS.items() for c in columns}
    assert ("correspondence_outboundmessage", "sent_at") in ten
    assert ten.isdisjoint(nine)
    assert ATTEMPT_COLUMNS.isdisjoint(
        nine | ten | eleven
    )  # 0015 adds only what no earlier migration granted
    retention = {
        (t, c) for t, columns in RETENTION_GRANTS.COLUMNS.items() for c in columns
    }  # workflow 0017, reversed with the leaves before it
    assert (
        _source_readable(owner)
        == nine
        | ten
        | eleven
        | retention
        | REVEAL_GRANTS
        | ATTEMPT_COLUMNS
        | CADENCE_GRANTS
    )
    try:
        manage_as_owner("migrate", "workflow", "0009", "--verbosity", "0")
        # Exactly what 0010 (and 0011 and 0015, which build on it) granted is gone, and 0009's grants are untouched
        # (provisioning 0011's own grant is another app's migration and stays).
        assert _source_readable(owner) == nine | REVEAL_GRANTS
        manage_as_owner("migrate", "workflow", "0014", "--verbosity", "0")
        assert (
            _source_readable(owner) == nine | ten | eleven | REVEAL_GRANTS
        )  # 0015 alone is reversed
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert (
        _source_readable(owner)
        == nine
        | ten
        | eleven
        | retention
        | REVEAL_GRANTS
        | ATTEMPT_COLUMNS
        | CADENCE_GRANTS
    )


@pytest.mark.django_db
def test_dy7112_migration_0010_refuses_when_the_source_role_is_missing(settings):
    settings.CATALYST_DB_ROLES = {**ROLES, "source": "catalyst_no_such_role"}

    class Editor:  # the role check reads only the connection, before any grant is issued
        connection = connection

    with pytest.raises(RuntimeError, match="does not exist"):
        JOURNEY_GRANTS.forward(None, Editor)
    cadence = importlib.import_module("workflow.migrations.0022_question_cadence_grant")
    with pytest.raises(RuntimeError, match="does not exist"):
        cadence.forward(None, Editor)
    with pytest.raises(RuntimeError, match="does not exist"):
        ATTEMPT_GRANTS.forward(
            None, Editor
        )  # 0015 grants two roles, and refuses when either is missing


@contextlib.contextmanager
def as_mailbox(settings):
    from workflow.management.commands.catalyst_onboarding_capture import declare_capture

    with as_source(
        settings, role_key="capture_mailbox", process_role="capture_mailbox"
    ):
        declare_capture("mailbox")
        yield


@pytest.fixture
def mailbox_case(otp, settings, monkeypatch):
    from tests.test_parity_mxroute import password_template
    from tests.test_provisioning import approved
    from workflow import ledger

    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_password"
    password_template(otp)
    app, row = approved(otp, monkeypatch)
    from workflow.onboarding_digests import address_digest
    from workflow.onboarding_mailbox_capture import Mailbox
    from workflow.onboarding_continuation import _mailbox

    producer = Mailbox()
    action = PendingAction.objects.get(kind=sources.CREATE, subject_id=app.public_ref)
    create = cycle._request(action)
    assert create["mailbox"] == address_digest(row.reservation.address)
    assert create["mailbox"] == _mailbox(row)["mailbox"]
    state = {
        "domain": receipts.digest(row.reservation.domain.lower()),
        "until": 200,
        "boxes": set(),
        "aliases": set(),
        "blocked": set(),
    }
    with as_mailbox(settings):
        sources.qualify("mailbox", create, producer.derive(state, create, 100))
        with pytest.raises(sources.Held, match="held_by_accounts"):
            sources.qualify(
                "mailbox",
                create,
                producer.derive({**state, "boxes": {create["mailbox"]}}, create, 100),
            )
    registry = {
        key: value
        for key, value in ledger.handlers().items()
        if key not in sources.CREDENTIALS
    }
    for _ in range(30):
        if not ledger.run_one(registry):
            break
    action = PendingAction.objects.get(
        kind__in=sources.CREDENTIALS, subject_id=app.public_ref
    )
    request = cycle._request(action)
    state["boxes"] = {request["mailbox"]}
    return producer, state, request, row


def test_dy795_the_capture_role_proves_the_first_credential(mailbox_case, settings):
    from django.db import DatabaseError, transaction

    producer, state, request, row = mailbox_case
    with as_mailbox(settings):
        result = producer.derive(state, request, 100)
        sources.qualify("mailbox", request, result)
        assert result["lives_until"] == 200
        for sql in (
            "SELECT data FROM firstgen_importedrecord",
            "SELECT data FROM applications_applicationevent",
            "SELECT token_sha256 FROM provisioning_credentialsetup",
            "SELECT reveal_ciphertext FROM provisioning_credentialsetup",
            "UPDATE provisioning_provisioningrequest SET status = 'active'",
        ):
            with (
                pytest.raises(DatabaseError),
                transaction.atomic(),
                connection.cursor() as cursor,
            ):
                cursor.execute(sql)


def test_dy795_disputed_mailbox_is_a_hold(mailbox_case, settings):
    producer, state, request, row = mailbox_case
    address = request["mailbox"]
    with as_mailbox(settings):
        for changes, query, reason in (
            ({"boxes": set()}, {}, "held_by_accounts"),
            ({"aliases": {address}}, {}, "held_by_aliases"),
            ({"blocked": {address}}, {}, "held_by_accounts"),
            ({"domain": receipts.digest("foreign.test")}, {}, "held_by_accounts"),
            ({}, {"mailbox": receipts.digest("different")}, "held_by_accounts"),
            ({}, {"input": receipts.digest("different")}, "held_by_prior_credentials"),
        ):
            candidate = request | query
            with pytest.raises(sources.Held, match=reason):
                sources.qualify(
                    "mailbox",
                    candidate,
                    producer.derive(state | changes, candidate, 100),
                )
    row.application.events.create(
        kind="provisioning_verified",
        actor_type="system",
        actor_ref="pending_action:99999",
        data={"request": request["provisioning"], "by": "api"},
    )
    with as_mailbox(settings):
        with pytest.raises(sources.Held, match="held_by_verification"):
            sources.qualify("mailbox", request, producer.derive(state, request, 100))


def test_dy795_historical_and_foreign_claims_hold_only_the_matching_address(
    mailbox_case, privileged_reset, settings
):
    from firstgen import mailbox_history

    producer, state, request, row = mailbox_case
    reservation = row.reservation
    history = {
        "accounts": [
            {
                "address_sha256": mailbox_history.address_digest(
                    reservation.local_part, reservation.domain
                )
            }
        ]
    }
    with privileged_reset.connect("owner", autocommit=True) as owner:
        owner.execute(
            "INSERT INTO firstgen_importedrecord (v1_table,v1_id,kind,run_ref,data,target,message_id) "
            "VALUES ('mailbox_history','historical','mailbox_history',gen_random_uuid(),%s,'','')",
            (json.dumps(history),),
        )
    with as_mailbox(settings), pytest.raises(sources.Held, match="held_by_accounts"):
        sources.qualify("mailbox", request, producer.derive(state, request, 100))
    from workflow.onboarding_capture import Refusal

    with privileged_reset.connect("owner", autocommit=True) as owner:
        owner.execute(
            "INSERT INTO firstgen_importedrecord (v1_table,v1_id,kind,run_ref,data,target,message_id) "
            "VALUES ('mailbox_history','malformed','mailbox_history',gen_random_uuid(),%s,'','')",
            (json.dumps({"accounts": [{"address_sha256": None}]}),),
        )
    with as_mailbox(settings), pytest.raises(Refusal, match="input_malformed"):
        producer.derive(state, request, 100)


def test_dy795_first_delivery_binds_only_the_actual_activation(mailbox_case, settings):
    from workflow import ledger

    producer, state, request, row = mailbox_case
    registry = {
        key: value
        for key, value in ledger.handlers().items()
        if key != sources.ACTIVATE
    }
    for _ in range(30):
        if not ledger.run_one(registry):
            break
    action = PendingAction.objects.get(
        kind=sources.ACTIVATE, subject_id=row.application.public_ref
    )
    activation = cycle._request(action)
    with as_mailbox(settings):
        result = producer.derive(state, activation, 100)
        sources.qualify("mailbox", activation, result)
        with pytest.raises(sources.Held, match="held_by_prior_credentials"):
            sources.qualify(
                "mailbox",
                activation | {"credential": {"setup": request["input"], "series": 1}},
                result,
            )
        with pytest.raises(sources.Held):
            sources.qualify("mailbox", request, producer.derive(state, request, 100))


def test_dy795_mailbox_grants_reverse_and_reapply_without_touching_other_roles(connect):
    owner = connect("owner", autocommit=True)
    migration = importlib.import_module("workflow.migrations.0020_mailbox_grants")
    columns = {
        (table, column)
        for table, fields in migration.COLUMNS.items()
        for column in fields
    }
    original = _source_readable(owner)
    assert _source_readable(owner, "capture_mailbox") == columns
    try:
        assert CADENCE_GRANTS <= original
        manage_as_owner("migrate", "workflow", "0021", "--verbosity", "0")
        assert _source_readable(owner) == original - CADENCE_GRANTS
        assert _source_readable(owner, "capture_mailbox") == columns
        manage_as_owner("migrate", "workflow", "0019", "--verbosity", "0")
        assert not _source_readable(owner, "capture_mailbox")
        assert _source_readable(owner) == original - CADENCE_GRANTS
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert _source_readable(owner, "capture_mailbox") == columns
