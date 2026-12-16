"""Read-only release facts for the production rollout's host readback (bead dy7.16.1).

`manage.py catalyst_release readback <section>` runs in the TARGET image (`compose run --rm --no-deps`, or `exec` in
the serving worker for the serving section) and prints JSON facts. The host program `deploy/production/check-rollout`
judges them; this module judges nothing. Every section is read-only:

- the database is read inside one `SET TRANSACTION READ ONLY` transaction that is always rolled back, so any write
  raises (`read_only`);
- the SQL is raw and names only tables and columns that every release since the baseline has, so it also runs against a
  schema that is not yet migrated to the target;
- the files it reads (the effect journal, the custody key stores, the publication directory) are only read.

Output is booleans, counts, fixed codes, setting NAMES and digests of chains. Never a setting value that could be a
secret, an address, a path, a message or an applicant identifier (a failing section prints only its exception class).

    fence        the activation fences in force in the target code, the restore hold and the pause count
    effects      pending-action ledger counts, effectful completions, the effect journal's head
    roles        the effective database role matrix, including the read-only `catalyst_source` role
    custody      custody key store and effect journal health codes
    publication  the onboarding reconciliation directory as this process sees it (fail-closed or signed mode)
    serving      run in the serving worker: release receipt facts, heartbeat and every health anomaly code

The ledger classification: `LOCAL_KINDS` are the action kinds that perform no applicant-facing, provider-mutating or
irreversible effect. Every other kind (including one this module has never heard of) counts as effectful, so a new
handler can only make the serving comparison stricter, never blind. tests/test_release_readback.py fails when a name
here is not a registered handler kind.
"""

import os
import stat
from contextlib import contextmanager

from django.conf import settings
from django.db import connection, transaction

SECTIONS = ("fence", "effects", "roles", "custody", "publication", "serving")

# Integer activation levels and boolean switches fixed in code (config/settings.py). Explicit names, never a scan of
# the settings: tests/test_release_readback.py fails when settings gains a `*_ACTIVATION` or `*_ENABLED` name that is
# missing here, and check-rollout refuses a name it has no expectation for.
FENCE_ACTIVATIONS = (
    "CATALYST_REPLY_INTERPRETATION_ACTIVATION",
    "CATALYST_AGENT_CORRESPONDENCE_ACTIVATION",
    "CATALYST_ASSESSMENT_LIVE_ACTIVATION",
    "CATALYST_ROUTINE_ADVANCE_ACTIVATION",
)
FENCE_SWITCHES = (
    "CATALYST_COMMUNITY_GRANTS_ENABLED",
    "CATALYST_HOLD_NOTICE_ENABLED",
    "CATALYST_ITEM_RESOLVER_ENABLED",
)
# (setting, the values it may report). Any other value is reported as "other", never echoed.
FENCE_MODES = (
    ("CATALYST_AGREEMENT_COUNTERSIGN", ("manual", "automatic")),
    ("CATALYST_RELEASE_MODE", ("owner", "automatic")),
    ("CATALYST_INTAKE_MODE", ("invitation", "open")),
    (
        "CATALYST_PROVISIONING_CREDENTIAL_MODE",
        ("set_your_own", "one_time_password", "one_time_link"),
    ),
)
TAKEOVER_VALUE = "first-generation-poll-stopped"  # the one value config.guards accepts

# Action kinds that perform no applicant-facing, provider-mutating or irreversible effect: they read a provider or the
# mailbox, sweep or reconcile local state, or only queue and decide. Everything else is effectful (module docstring).
LOCAL_KINDS = frozenset(
    {
        "verification_expiry_sweep",
        "reconcile_send",
        "collect",
        "process_reply",
        "escalate_unanswered",
        "start_evidence_collection",
        "fetch_evidence",
        "complete_evidence_collection",
        "run_assessment",
        "routine_advance",
        "interpret_message",
        "agent_reply",
        "reconcile_agreement",
        "read_agreement",
        "provision_reconcile",
        "provision_verify",
        "provision_setup_sweep",
        "clear_sessions",
        "countersign_sweep",
        "coordinate_case",
        "reconcile_sweep",
    }
)
ROLE_FLAGS = (
    "rolsuper",
    "rolcreaterole",
    "rolcreatedb",
    "rolbypassrls",
    "rolreplication",
)
STATEMENT_TIMEOUT_MS = 8000


@contextmanager
def read_only():
    """A cursor inside a read-only transaction that is rolled back on exit, whatever happens. A write raises; nothing
    is committed; inside an outer transaction (a test) the rollback of this savepoint also restores read-write."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
            yield cursor
        transaction.set_rollback(True)


def _mode(name, allowed):
    value = str(getattr(settings, name, ""))
    return value if value in allowed else "other"


def fence(cursor) -> dict:
    from config.backup import RESTORE_HOLD

    cursor.execute(
        "SELECT count(*), count(*) FILTER (WHERE subject_type = %s AND subject_id = %s::uuid) "
        "FROM workflow_automationpause",
        [RESTORE_HOLD[0], RESTORE_HOLD[1]],
    )
    pauses, restore_hold = cursor.fetchone()
    return {
        "activations": {
            name: int(getattr(settings, name, 0)) for name in FENCE_ACTIVATIONS
        },
        "switches": {
            **{name: bool(getattr(settings, name, False)) for name in FENCE_SWITCHES},
            "CATALYST_MAIL_TAKEOVER": getattr(settings, "CATALYST_MAIL_TAKEOVER", "")
            == TAKEOVER_VALUE,
        },
        "modes": {name: _mode(name, allowed) for name, allowed in FENCE_MODES},
        "pauses": pauses,
        "restore_hold": bool(restore_hold),
    }


def journal_head() -> dict:
    from workflow import journal

    if not journal.configured():
        return {"configured": False, "readable": False, "seq": 0, "hash": ""}
    try:
        seq, digest, _identity = journal.head()
    except journal.JournalError as exc:
        return {
            "configured": True,
            "readable": False,
            "seq": 0,
            "hash": "",
            "code": exc.code,
        }
    return {"configured": True, "readable": True, "seq": seq, "hash": digest}


def effects(cursor) -> dict:
    cursor.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE status = 'queued'),
               count(*) FILTER (WHERE status = 'running' AND lease_expires_at > now()),
               count(*) FILTER (WHERE status = 'running' AND (lease_expires_at IS NULL OR lease_expires_at <= now())),
               count(*) FILTER (WHERE status = 'uncertain'),
               count(*) FILTER (WHERE status = 'held'),
               count(*) FILTER (WHERE status = 'done'),
               count(*) FILTER (WHERE status = 'done' AND NOT (kind = ANY(%s)))
          FROM workflow_pendingaction
        """,
        [sorted(LOCAL_KINDS)],
    )
    rows, queued, live, expired, uncertain, held, done, effectful_done = (
        cursor.fetchone()
    )
    return {
        "ledger": {
            "rows": rows,
            "queued": queued,
            "running_live_lease": live,
            "running_expired_lease": expired,
            "uncertain": uncertain,
            "held": held,
            "done": done,
            "effectful_done": effectful_done,
        },
        "journal": journal_head(),
    }


def roles(cursor) -> dict:
    configured = dict(settings.CATALYST_DB_ROLES)
    keys = sorted(configured)
    cursor.execute(
        f"""
        SELECT k.key, r.oid IS NOT NULL, {", ".join(f"coalesce(r.{flag}, false)" for flag in ROLE_FLAGS)}
          FROM unnest(%s::text[], %s::text[]) AS k(key, name)
          LEFT JOIN pg_roles r ON r.rolname = k.name
        """,
        [keys, [configured[key] for key in keys]],
    )
    found = {
        key: {"exists": exists, **dict(zip(ROLE_FLAGS, flags))}
        for key, exists, *flags in cursor.fetchall()
    }
    facts = {"roles": found, "contract": {}, "source": {}, "member_of": {}}
    if not all(found[key]["exists"] for key in keys):
        return facts  # the judge refuses a missing role; the grants cannot be asked of a role that does not exist
    app, owner, retention, source = (
        configured[key] for key in ("app", "owner", "retention", "source")
    )
    facts["current_user_is_app"] = _scalar(cursor, "SELECT current_user = %s", [app])
    cursor.execute(
        """
        SELECT NOT pg_has_role(%(app)s, %(owner)s, 'MEMBER'),
               NOT pg_has_role(%(app)s, %(retention)s, 'MEMBER'),
               NOT has_schema_privilege(%(app)s, 'public', 'CREATE'),
               coalesce(has_table_privilege(%(retention)s, to_regclass('public.catalyst_retention_review_facts'), 'SELECT'), false),
               NOT coalesce(has_table_privilege(%(app)s, to_regclass('public.catalyst_retention_review_facts'), 'SELECT'), false),
               NOT coalesce(has_table_privilege(%(retention)s, to_regclass('public.catalyst_retention_review_facts'), 'UPDATE'), false),
               coalesce(has_table_privilege(%(app)s, to_regclass('public.correspondence_mailerasurescope'), 'SELECT'), false),
               NOT coalesce(has_table_privilege(%(app)s, to_regclass('public.correspondence_mailerasurescope'), 'INSERT,UPDATE,DELETE'), false),
               NOT coalesce(has_table_privilege(%(retention)s, to_regclass('public.correspondence_mailerasuredecision'), 'INSERT,UPDATE,DELETE'), false)
        """,
        {"app": app, "owner": owner, "retention": retention},
    )
    names = (
        "app_not_owner_member",
        "app_not_retention_member",
        "app_no_schema_create",
        "retention_reads_review_facts",
        "app_cannot_read_review_facts",
        "retention_cannot_update_review_facts",
        "app_reads_erasure_scope",
        "app_cannot_write_erasure_scope",
        "retention_cannot_write_erasure_decision",
    )
    facts["contract"] = dict(zip(names, cursor.fetchone()))
    # The source role (dy7.9.2) reads (column grants) for the django_history observer and may never write: table counts.
    cursor.execute(
        """
        SELECT count(*) FILTER (WHERE has_any_column_privilege(%(source)s, c.oid, 'SELECT')),
               count(*) FILTER (WHERE has_table_privilege(%(source)s, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                                   OR has_any_column_privilege(%(source)s, c.oid, 'INSERT,UPDATE'))
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
        """,
        {"source": source},
    )
    readable, writable = cursor.fetchone()
    facts["source"] = {
        "readable_tables": readable,
        "writable_tables": writable,
        "schema_create": _scalar(
            cursor, "SELECT has_schema_privilege(%s, 'public', 'CREATE')", [source]
        ),
    }
    # A role that is a member of another Catalyst role inherits its grants: only the owner may stand above the rest.
    cursor.execute(
        """
        SELECT a.key, array_agg(b.key ORDER BY b.key)
          FROM unnest(%(keys)s::text[], %(names)s::text[]) AS a(key, name)
          JOIN unnest(%(keys)s::text[], %(names)s::text[]) AS b(key, name)
            ON a.key <> b.key AND pg_has_role(a.name, b.name, 'MEMBER')
         GROUP BY a.key
        """,
        {"keys": keys, "names": [configured[key] for key in keys]},
    )
    facts["member_of"] = {key: members for key, members in cursor.fetchall()}
    return facts


def _scalar(cursor, sql, params=None):
    cursor.execute(sql, params)
    return bool(cursor.fetchone()[0])


def custody() -> dict:
    from config import system_health

    parts = {}
    for name, health in (
        ("custody", system_health.custody_health),
        ("journal", system_health.journal_health),
    ):
        report = health()
        parts[name] = {
            "configured": bool(report.get("configured")),
            "anomalies": sorted(report.get("anomalies", [])),
        }
    return {
        "parts": parts,
        "anomalies": sorted(
            f"{part}.{code}"
            for part, value in parts.items()
            for code in value["anomalies"]
        ),
    }


def publication() -> dict:
    """The directory the onboarding guard reads receipts from, as this process sees it. Absent is the fail-closed mode:
    the guard then waits and holds every discovered or held effect and never dispatches one on a missing receipt."""
    from workflow import onboarding_guard

    directory = onboarding_guard.DIRECTORY
    try:
        meta = os.lstat(directory)
    except FileNotFoundError:
        return {
            "directory_present": False,
            "trusted": False,
            "hold_marker": False,
            "receipts": 0,
            "guard_hold": False,
        }
    except OSError:
        return {
            "directory_present": True,
            "trusted": False,
            "hold_marker": False,
            "receipts": 0,
            "guard_hold": True,
        }
    present = stat.S_ISDIR(meta.st_mode) and not stat.S_ISLNK(meta.st_mode)
    trusted = (
        present
        and meta.st_uid == onboarding_guard.TRUSTED_UID
        and not meta.st_mode & 0o027
    )
    marker, receipts = False, 0
    if trusted:
        marker = os.path.lexists(directory / "IMMEDIATE_HOLD")
        try:
            receipts = sum(
                1 for entry in os.scandir(directory) if entry.name.endswith(".json")
            )
        except OSError:
            trusted = False
    return {
        "directory_present": True,
        "trusted": bool(trusted),
        "hold_marker": marker,
        "receipts": receipts,
        "guard_hold": onboarding_guard.hold_active(),
    }


def serving() -> dict:
    from config import system_health
    from config.management.commands.catalyst_release import receipt

    report = system_health.report()
    return {
        "receipt": receipt(),
        "heartbeat": {
            "configured": bool(report["worker"]["configured"]),
            "age_seconds": report["worker"]["age_seconds"],
        },
        "anomalies": sorted(
            f"{part}.{code}"
            for part, values in report.items()
            for code in values["anomalies"]
        ),
    }


def facts(section: str) -> dict:
    if section not in SECTIONS:
        raise ValueError("unknown readback section")
    if section in ("custody", "publication"):
        with read_only():
            return custody() if section == "custody" else publication()
    with read_only() as cursor:
        if section == "serving":
            return serving()
        return {"fence": fence, "effects": effects, "roles": roles}[section](cursor)
