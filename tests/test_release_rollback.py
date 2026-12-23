"""9kg.111: the rollback plan for the next release is proved, not assumed.

A release that adds migrations can go back two ways: the image alone (the schema stays forward, which expand-then-
contract in config/release.py makes safe), or the image plus `manage.py migrate <app> <leaf>` for every app, which is
what this module rehearses. It reverses a fully migrated database to the migrations of the release SERVING production
(`config.release.SERVING_LEAVES`) and requires the result to equal, object for object, a database that was migrated from
scratch to those same leaves: tables, columns, constraints, indexes, triggers, function bodies, views and every
privilege on a table, a column, a sequence or a function. It then migrates forward again and requires the head schema
back exactly, and it checks that rows the previous release could have written survive both directions untouched.

Two refusals are proved to fire as well, because a reverse that would destroy evidence or cannot hold the older rule
must stop and leave the data alone: a mail erasure scope or decision (correspondence 0031, erasure 0010) and a
`one_time_link` credential series (provisioning 0011). Synthetic data only; every address is `.test`.
"""

import contextlib
import re
import sys
import uuid

import psycopg
import pytest
from django.conf import settings
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from config import release
from tests.conftest import SLICE_TABLES, protection_state
from tests.support import ROOT, run
from tests.test_erasure import decided, subject  # noqa: F401  (fixture and helper)
from tests.test_link_reveal_schema import request_row

# --- the schema, as one comparable mapping --------------------------------------------------------------------------

PUBLIC_RELATIONS = (
    "c.relkind IN ('r','p','v','S') AND c.relnamespace = 'public'::regnamespace"
)
CATALOG = {
    "relation": f"""
        SELECT c.relkind::text || ':' || c.relname,
               'owner=' || c.relowner::regrole::text || ' options=' || coalesce(c.reloptions::text, '')
               || ' rls=' || c.relrowsecurity::text
        FROM pg_class c WHERE {PUBLIC_RELATIONS}""",
    "relation_privilege": f"""
        SELECT c.relkind::text || ':' || c.relname || ':' || a.grantee::regrole::text || ':' || a.privilege_type,
               a.is_grantable::text
        FROM pg_class c,
             LATERAL aclexplode(coalesce(c.relacl,
                 acldefault((CASE WHEN c.relkind = 'S' THEN 'S' ELSE 'r' END)::"char", c.relowner))) a
        WHERE {PUBLIC_RELATIONS}""",
    "column": f"""
        SELECT c.relname || '.' || a.attname,
               format_type(a.atttypid, a.atttypmod) || ' notnull=' || a.attnotnull::text
               || ' default=' || coalesce(pg_get_expr(d.adbin, d.adrelid), '') || ' identity=' || a.attidentity::text
               || ' generated=' || a.attgenerated::text
               || ' position=' || row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum)::text
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
             LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE {PUBLIC_RELATIONS} AND c.relkind <> 'S' AND a.attnum > 0 AND NOT a.attisdropped""",
    "column_privilege": f"""
        SELECT c.relname || '.' || a.attname || ':' || x.grantee::regrole::text || ':' || x.privilege_type,
               x.is_grantable::text
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid, LATERAL aclexplode(a.attacl) x
        WHERE {PUBLIC_RELATIONS} AND a.attacl IS NOT NULL AND a.attnum > 0 AND NOT a.attisdropped""",
    "constraint": """
        SELECT conrelid::regclass::text || ':' || conname,
               contype::text || ' validated=' || convalidated::text || ' ' || pg_get_constraintdef(oid)
        FROM pg_constraint WHERE connamespace = 'public'::regnamespace""",
    "index": "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'",
    "trigger": """
        SELECT c.relname || ':' || t.tgname, t.tgenabled::text || ' ' || pg_get_triggerdef(t.oid)
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        WHERE c.relnamespace = 'public'::regnamespace AND NOT t.tgisinternal""",
    "function": """
        SELECT p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')',
               'owner=' || p.proowner::regrole::text || ' security_definer=' || p.prosecdef::text
               || ' config=' || coalesce(p.proconfig::text, '') || E'\\n' || pg_get_functiondef(p.oid)
        FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace""",
    "function_privilege": """
        SELECT p.proname || '(' || pg_get_function_identity_arguments(p.oid) || '):' || a.grantee::regrole::text
               || ':' || a.privilege_type, a.is_grantable::text
        FROM pg_proc p, LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
        WHERE p.pronamespace = 'public'::regnamespace""",
    "view": """
        SELECT c.relname, pg_get_viewdef(c.oid)
        FROM pg_class c WHERE c.relkind = 'v' AND c.relnamespace = 'public'::regnamespace""",
}


def catalog(conn) -> dict[str, str]:
    """Everything the migrations of the Catalyst apps can change in the public schema, keyed by object."""
    found = {}
    for section, query in CATALOG.items():
        for key, value in conn.execute(query).fetchall():
            assert f"{section}:{key}" not in found, (section, key)
            found[f"{section}:{key}"] = value
    return found


def differences(left: dict[str, str], right: dict[str, str]) -> list[str]:
    """The keys that are missing on one side or differ, sorted, each marked +/-/~ from `right`'s point of view."""
    return sorted(
        [f"+ {k}" for k in right.keys() - left.keys()]
        + [f"- {k}" for k in left.keys() - right.keys()]
        + [f"~ {k}" for k in left.keys() & right.keys() if left[k] != right[k]]
    )


# --- driving the migrations as the owner ---------------------------------------------------------------------------


def owner_login():
    from tests.conftest import _session

    return _session["owner"]


def migrate(database, *args, expect_ok=True):
    """`manage.py migrate` as the migration owner against `database`; a refusal is returned, not raised, when the
    caller says it expects one."""
    result = run(
        [sys.executable, "manage.py", "migrate", *args, "--verbosity", "0"],
        timeout=900,
        CATALYST_DB_NAME=database,
        CATALYST_DB_USER=settings.CATALYST_DB_ROLES["owner"],
        CATALYST_DB_PASSWORD=owner_login()["PASSWORD"],
    )
    if expect_ok:
        assert result.returncode == 0, result.stderr[-2000:]
    return result


def restore_head(database, *args):
    """Forward to head after a rehearsal, loudly: the shared test database must never be left reverted for the tests
    that follow. A failed forward is retried once (so a transient fault still leaves the database at head) and then
    fails the test with both errors, whatever the body of the test did."""
    first = migrate(database, *args, expect_ok=False)
    if first.returncode == 0:
        return
    second = migrate(database, expect_ok=False)
    pytest.fail(
        "migrating forward to head failed (retry "
        + ("succeeded" if second.returncode == 0 else "also failed")
        + f"): {first.stderr[-1200:]} || {second.stderr[-600:]}"
    )


def back_to_serving(database):
    for app, leaf in release.SERVING_LEAVES.items():
        migrate(database, app, leaf)


def applied(conn) -> set[tuple[str, str]]:
    return {
        (app, name)
        for app, name in conn.execute(
            "SELECT app, name FROM django_migrations"
        ).fetchall()
    }


@contextlib.contextmanager
def serving_reference(owner):
    """The schema of the serving release, built from nothing: a scratch database migrated only to SERVING_LEAVES (and
    every app that is not Catalyst's, in full), read as the owner and dropped afterwards."""
    name = f"{connection.settings_dict['NAME']}_serving"[:60]
    owner.execute(
        f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'
    )  # a leftover of a killed run
    owner.execute(f'CREATE DATABASE "{name}"')
    try:
        back_to_serving(name)
        third_party = sorted(
            MigrationLoader(None, ignore_no_migrations=True).migrated_apps
            - set(release.APPS)
        )
        for label in third_party:
            migrate(name, label)
        login = owner_login()
        with psycopg.connect(
            host=connection.settings_dict["HOST"],
            port=connection.settings_dict["PORT"],
            dbname=name,
            user=login["USER"],
            password=login["PASSWORD"],
            autocommit=True,
        ) as scratch:
            yield catalog(scratch), applied(scratch)
    finally:
        owner.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


# --- rows the previous release could have written ------------------------------------------------------------------


def old_release_rows(owner, new_columns):
    """Every row of every slice table (the template table aside, whose seeded key is the migration's own), without the
    columns only the newer schema has, keyed by table. Order is by the row's text so the id is part of the match."""
    tables = sorted(
        t
        for (t,) in owner.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
        if SLICE_TABLES.match(t) and "messagetemplate" not in t
    )
    rows = {}
    for table in tables:
        drop = sorted(c for t, c in new_columns if t == table)
        # Ordered by the row's own text (without the columns the newer schema adds), never by a constant.
        found = owner.execute(
            f'SELECT j FROM (SELECT to_jsonb(t) - %s::text[] AS j FROM public."{table}" t) s ORDER BY j::text',
            [drop],
        ).fetchall()
        if found:
            rows[table] = [r[0] for r in found]
    return rows


def setup_without_link(*, state="invited"):
    """A one_time_password series, the only kind the serving release writes."""
    from datetime import timedelta

    from django.utils import timezone

    from provisioning.models import CredentialSetup

    return CredentialSetup.objects.create(
        request=request_row(),
        series=0,
        recipient="applicant@example.test",
        mode="one_time_password",
        state=state,
        token_sha256="a" * 64,
        expires_at=timezone.now() + timedelta(hours=1),
    )


# --- the pinned leaves ------------------------------------------------------------------------------------------------


def test_9kg111_the_pinned_serving_leaves_name_every_app_and_a_migration_that_exists():
    known = set(release.known())
    assert set(release.SERVING_LEAVES) == set(release.APPS)
    for app, leaf in release.SERVING_LEAVES.items():
        assert re.fullmatch(r"\d{4}_[a-z0-9_]+", leaf), (app, leaf)
        assert f"{app}.{leaf}" in known, f"{app}.{leaf} is not a migration of this tree"
        # The leaf is the app's newest at some past release: nothing in it is renamed, so a stale name fails here.
        assert (ROOT / app / "migrations" / f"{leaf}.py").is_file()


def test_9kg111_a_pending_release_has_migrations_beyond_the_serving_leaves_or_none_at_all():
    """The migrations a rollback must reverse are exactly those after the leaves. This lists them, so the rehearsal
    below is known to cover every one (a rollback test that reversed nothing would pass without proving anything)."""
    after = sorted(
        name
        for name in release.known()
        if name.split(".", 1)[1] > release.SERVING_LEAVES[name.split(".", 1)[0]]
    )
    # Not asserted to be non-empty: the day the serving release is main, the list is empty and the round trip below
    # compares a database with itself, which is still true.
    assert all(a in release.SERVING_LEAVES for a in {n.split(".", 1)[0] for n in after})


# --- the rehearsal ------------------------------------------------------------------------------------------------


def test_9kg111_reversing_to_the_serving_release_restores_its_schema_exactly_and_forward_again_restores_the_head(
    privileged_reset, decided
):
    owner = privileged_reset.connect("owner", autocommit=True)
    database = connection.settings_dict["NAME"]
    other = subject(email="rollback-rows@example.test", name="Other Example")
    plain = setup_without_link()
    head = catalog(owner)
    head_applied = applied(owner)
    baseline_protection = protection_state(owner)
    with serving_reference(owner) as (serving, serving_applied):
        new = sorted(head_applied - serving_applied)
        assert all(app in release.APPS for app, _ in new), (
            new
        )  # only Catalyst migrations are pending
        new_columns = {
            tuple(k.split(":", 1)[1].split(".", 1))
            for k in head.keys() - serving.keys()
            if k.startswith("column:")
        }
        before = old_release_rows(owner, new_columns)
        assert other.public_ref and before["provisioning_credentialsetup"]
        try:
            back_to_serving(database)
            assert applied(owner) == serving_applied
            reverted = catalog(owner)
            wrong = differences(serving, reverted)
            assert not wrong, (
                f"a rollback leaves a different schema from the serving release: {wrong[:40]}"
            )
            if new:
                assert differences(head, reverted), "the reverse changed nothing"
            assert old_release_rows(owner, new_columns) == before
            assert (
                owner.execute(
                    "SELECT count(*) FROM provisioning_credentialsetup WHERE id = %s",
                    [plain.pk],
                ).fetchone()[0]
                == 1
            )
        finally:
            restore_head(database)
        assert applied(owner) == head_applied
        wrong = differences(head, catalog(owner))
        assert not wrong, (
            f"migrating forward again does not restore the head schema: {wrong[:40]}"
        )
        assert protection_state(owner) == baseline_protection
        assert old_release_rows(owner, new_columns) == before


# --- refusals: what a reverse will not destroy ------------------------------------------------------------------


def refused(result, *needles):
    assert result.returncode != 0
    assert all(n in result.stderr for n in needles), result.stderr[-1500:]


def insert_scope(retention):
    retention.execute(
        "INSERT INTO correspondence_mailerasurescope (subject_ref, request_ref, address_tag) VALUES (%s, %s, %s)",
        [str(uuid.uuid4()), "synthetic-request", "synthetic-tag"],
    )


def scope_rows(owner):
    return owner.execute(
        "SELECT count(*) FROM correspondence_mailerasurescope"
    ).fetchone()[0]


def test_9kg111_a_mail_erasure_scope_refuses_the_erasure_reverse_and_the_evidence_survives(
    privileged_reset, decided
):
    """Erasure 0010 depends on correspondence 0031, so it is the first guard a reverse meets; its own refusal is what
    this proves (correspondence 0031's guard is proved separately, below, with 0010 faked off)."""
    owner = privileged_reset.connect("owner", autocommit=True)
    retention = privileged_reset.connect("retention", autocommit=True)
    database = connection.settings_dict["NAME"]
    head = catalog(owner)
    insert_scope(retention)
    try:
        result = migrate(database, "erasure", "0009", expect_ok=False)
        refused(result, "rollback refused")
        # Each migration is its own transaction: 0011 (a view) came off before 0010 refused, and 0010 stayed applied.
        done = applied(owner)
        assert ("erasure", "0010_subject_bound_erasure") in done
        assert ("erasure", "0011_retention_review_facts") not in done
        assert ("correspondence", "0031_mail_erasure_scope") in done
        assert scope_rows(owner) == 1
        assert (
            "trigger:correspondence_mailerasurescope:catalyst_append_only"
            in catalog(owner)
        )
    finally:
        restore_head(database)
    assert not differences(head, catalog(owner))
    assert scope_rows(owner) == 1


def test_9kg111_a_mail_erasure_scope_refuses_correspondence_0031s_own_reverse_and_the_evidence_survives(
    privileged_reset, decided
):
    """Correspondence 0031's guard (mail_erasure_scope_evidence_present) only runs once erasure 0010, which refuses
    first, is out of the way. Marking erasure 0010 and 0011 unapplied WITHOUT running them (`--fake`; their schema
    stays) lets the reverse of 0031 itself be exercised; the same flag puts them back afterwards."""
    owner = privileged_reset.connect("owner", autocommit=True)
    retention = privileged_reset.connect("retention", autocommit=True)
    database = connection.settings_dict["NAME"]
    head = catalog(owner)
    insert_scope(retention)
    try:
        migrate(database, "--fake", "erasure", "0009")
        done = applied(owner)
        assert ("erasure", "0010_subject_bound_erasure") not in done
        assert ("correspondence", "0031_mail_erasure_scope") in done
        result = migrate(database, "correspondence", "0030", expect_ok=False)
        refused(result, "mail_erasure_scope_evidence_present")
        assert ("correspondence", "0031_mail_erasure_scope") in applied(owner)
        assert scope_rows(owner) == 1
        now = catalog(owner)
        assert "trigger:correspondence_mailerasurescope:catalyst_append_only" in now
        assert "function:catalyst_mail_scope_retire()" in now
    finally:
        # Put erasure 0010 and 0011 back as applied (their schema was never touched), then everything else.
        # Not past 0011: erasure 0012 depends on correspondence 0033, whose table this rehearsal really removed.
        migrate(database, "--fake", "erasure", "0011")
        restore_head(database)
    assert not differences(head, catalog(owner))
    assert scope_rows(owner) == 1


def test_9kg111_a_one_time_link_series_refuses_the_credential_reveal_reverse_and_keeps_its_row(
    privileged_reset,
):
    from provisioning.models import CredentialSetup

    owner = privileged_reset.connect("owner", autocommit=True)
    database = connection.settings_dict["NAME"]
    head = catalog(owner)
    link = CredentialSetup.objects.create(
        request=request_row(),
        series=0,
        recipient="applicant@example.test",
        mode="one_time_link",
        state="invitation_pending",
    )
    try:
        result = migrate(database, "provisioning", "0010", expect_ok=False)
        refused(result, "setup_mode_valid")
        assert ("provisioning", "0011_credential_reveal") in applied(owner)
        assert (
            owner.execute(
                "SELECT mode FROM provisioning_credentialsetup WHERE id = %s", [link.pk]
            ).fetchone()[0]
            == "one_time_link"
        )
        # The refused reverse was one transaction: the columns, their grants and the trigger body are all still there
        # (a later migration of the app, such as an index, may have come off before the refusal, and returns below).
        now = catalog(owner)
        for key in (
            "column:provisioning_credentialsetup.reveal_ciphertext",
            "column:provisioning_credentialsetup.revealed_at",
            f"column_privilege:provisioning_credentialsetup.revealed_at:{settings.CATALYST_DB_ROLES['source']}:SELECT",
            f"column_privilege:provisioning_credentialsetup.reveal_ciphertext:{settings.CATALYST_DB_ROLES['app']}:UPDATE",
            "constraint:provisioning_credentialsetup:setup_reveal_ciphertext_live",
        ):
            assert key in now, key
        assert "reveal_ciphertext" in now["function:catalyst_credential_setup_fixed()"]
    finally:
        CredentialSetup.objects.filter(pk=link.pk).update(state="cancelled")
        restore_head(database)
    assert not differences(head, catalog(owner))


def test_9kg111_the_schema_comparison_sees_a_stray_grant_and_a_stray_index(
    privileged_reset,
):
    """The equality the rehearsal relies on can fail: one extra column privilege, or one extra index, shows up as a
    named difference, and removing them restores equality."""
    owner = privileged_reset.connect("owner", autocommit=True)
    before = catalog(owner)
    assert not differences(before, catalog(owner))
    retention = settings.CATALYST_DB_ROLES["retention"]
    try:
        owner.execute(
            f'GRANT SELECT (kind) ON TABLE workflow_pendingaction TO "{retention}"'
        )
        owner.execute(
            "CREATE INDEX stray_rollback_probe ON workflow_pendingaction (kind)"
        )
        found = differences(before, catalog(owner))
        assert sorted(found) == sorted(
            [
                "+ index:stray_rollback_probe",
                f"+ column_privilege:workflow_pendingaction.kind:{retention}:SELECT",
            ]
        ), found
    finally:
        owner.execute("DROP INDEX IF EXISTS stray_rollback_probe")
        owner.execute(
            f'REVOKE SELECT (kind) ON TABLE workflow_pendingaction FROM "{retention}"'
        )
    assert not differences(before, catalog(owner))


# One change each, on a scratch table so no release-specific object is named: what it does, what undoes it, and the
# single difference the comparison must report.
PROBE_CHANGES = (
    (
        "a changed column default",
        "ALTER TABLE rollback_probe ALTER COLUMN note SET DEFAULT 'changed'",
        "ALTER TABLE rollback_probe ALTER COLUMN note SET DEFAULT 'a'",
        "~ column:rollback_probe.note",
    ),
    (
        "a dropped NOT NULL",
        "ALTER TABLE rollback_probe ALTER COLUMN quantity DROP NOT NULL",
        "ALTER TABLE rollback_probe ALTER COLUMN quantity SET NOT NULL",
        "~ column:rollback_probe.quantity",
    ),
    (
        "a changed CHECK constraint",
        "ALTER TABLE rollback_probe DROP CONSTRAINT probe_check,"
        " ADD CONSTRAINT probe_check CHECK (quantity > 1)",
        "ALTER TABLE rollback_probe DROP CONSTRAINT probe_check,"
        " ADD CONSTRAINT probe_check CHECK (quantity > 0)",
        "~ constraint:rollback_probe:probe_check",
    ),
    (
        "a disabled trigger",
        "ALTER TABLE rollback_probe DISABLE TRIGGER probe_trigger",
        "ALTER TABLE rollback_probe ENABLE TRIGGER probe_trigger",
        "~ trigger:rollback_probe:probe_trigger",
    ),
    (
        "a changed function search_path",
        "ALTER FUNCTION rollback_probe_fn() SET search_path = pg_catalog",
        "ALTER FUNCTION rollback_probe_fn() RESET search_path",
        "~ function:rollback_probe_fn()",
    ),
    (
        "a changed function body",
        "CREATE OR REPLACE FUNCTION rollback_probe_fn() RETURNS trigger LANGUAGE plpgsql"
        " AS $$ BEGIN RETURN NULL; END $$",
        "CREATE OR REPLACE FUNCTION rollback_probe_fn() RETURNS trigger LANGUAGE plpgsql"
        " AS $$ BEGIN RETURN NEW; END $$",
        "~ function:rollback_probe_fn()",
    ),
)


def test_9kg111_the_schema_comparison_sees_each_kind_of_drift_a_rollback_could_leave(
    privileged_reset,
):
    """A changed default, a dropped NOT NULL, a changed CHECK, a disabled trigger and a changed function search_path or
    body are each reported by name and nothing else, and undoing each restores equality."""
    owner = privileged_reset.connect("owner", autocommit=True)
    try:
        owner.execute(
            "CREATE TABLE rollback_probe (id integer PRIMARY KEY, note text NOT NULL DEFAULT 'a',"
            " quantity integer NOT NULL, CONSTRAINT probe_check CHECK (quantity > 0))"
        )
        owner.execute(
            "CREATE FUNCTION rollback_probe_fn() RETURNS trigger LANGUAGE plpgsql"
            " AS $$ BEGIN RETURN NEW; END $$"
        )
        owner.execute(
            "CREATE TRIGGER probe_trigger BEFORE INSERT ON rollback_probe"
            " FOR EACH ROW EXECUTE FUNCTION rollback_probe_fn()"
        )
        before = catalog(owner)
        assert "trigger:rollback_probe:probe_trigger" in before
        for label, change, undo, expected in PROBE_CHANGES:
            owner.execute(change)
            assert differences(before, catalog(owner)) == [expected], label
            owner.execute(undo)
            assert not differences(before, catalog(owner)), label
    finally:
        owner.execute("DROP TABLE IF EXISTS rollback_probe")
        owner.execute("DROP FUNCTION IF EXISTS rollback_probe_fn()")
