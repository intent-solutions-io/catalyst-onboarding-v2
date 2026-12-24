# dy7.11.3 (023 section 18). Runs as the migration owner.
#
# A reset's identity (its request and the address it may be sent to) is fixed, its token hash is written once, and a
# done, unconfirmed, failed or superseded reset is final, so no late result brings a link back to life. No row is ever
# deleted and the table cannot be truncated. The function carries the audited erasure branch from the start
# (erasure.catalog.LATE_GUARDED_FUNCTIONS): erasure.0002 cannot add it, because on a new database it runs before this
# migration creates the function. The erasure functions are rebuilt so the address is tombstoned and the token hash and
# sealed value are mapped. Reversing rebuilds them without the table.
from django.conf import settings
from django.db import migrations

from config.db_roles import apply_grants
from erasure import catalog

TABLE = "provisioning_memberreset"
FUNCTION = "catalyst_member_reset_fixed"

grant_forward, grant_reverse = apply_grants(
    {
        TABLE: {
            "app": [
                "SELECT",
                "INSERT",
                "UPDATE (state, code, token_sha256, sealed, attempts, expires_at, chosen_at, set_started_at, "
                "updated_at)",
            ],
            "retention": ["SELECT"],
            "backup": ["SELECT"],
        }
    }
)


def _body(retention: str) -> str:
    return (
        "\n        BEGIN"
        + catalog.branch(retention)
        + """
          IF TG_OP = 'DELETE'
             OR (NEW.id, NEW.public_id, NEW.request_id, NEW.recipient, NEW.created_at)
                IS DISTINCT FROM (OLD.id, OLD.public_id, OLD.request_id, OLD.recipient, OLD.created_at)
             OR (OLD.token_sha256 <> '' AND NEW.token_sha256 IS DISTINCT FROM OLD.token_sha256)
             OR (OLD.state IN ('done', 'set_unknown', 'failed', 'superseded') AND NEW.state IS DISTINCT FROM OLD.state) THEN
            RAISE EXCEPTION 'member reset: % refused (identity and token are fixed; a settled one is final)', TG_OP
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          RETURN NEW;
        END"""
    )


def _retention(schema_editor) -> str:
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT quote_literal(%s)", [settings.CATALYST_DB_ROLES["retention"]]
        )
        return cursor.fetchone()[0]


def rebuild(schema_editor, remove=False):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public'"
        )
        existing = {}
        for table, column in cursor.fetchall():
            if not remove or table != TABLE:
                existing.setdefault(table, set()).add(column)
    retention = _retention(schema_editor)
    schema_editor.execute(catalog.checker_sql(retention, existing), params=None)
    schema_editor.execute(catalog.erase_sql(retention, existing), params=None)
    schema_editor.execute(
        catalog.erase_sql(retention, existing, replay=True), params=None
    )


def protect(apps, schema_editor):
    schema_editor.execute(
        f"CREATE FUNCTION public.{FUNCTION}() RETURNS trigger LANGUAGE plpgsql "
        f"SET search_path = public, pg_temp AS $$ {_body(_retention(schema_editor))} $$",
        params=None,
    )
    schema_editor.execute(f"REVOKE ALL ON FUNCTION public.{FUNCTION}() FROM PUBLIC")
    schema_editor.execute(
        f"CREATE TRIGGER {FUNCTION} BEFORE UPDATE OR DELETE ON public.{TABLE} "
        f"FOR EACH ROW EXECUTE FUNCTION public.{FUNCTION}()"
    )
    schema_editor.execute(
        f"CREATE TRIGGER catalyst_no_truncate BEFORE TRUNCATE ON public.{TABLE} "
        "FOR EACH STATEMENT EXECUTE FUNCTION public.catalyst_append_only_strict()"
    )
    backup = schema_editor.quote_name(settings.CATALYST_DB_ROLES["backup"])
    schema_editor.execute(f"GRANT SELECT ON SEQUENCE public.{TABLE}_id_seq TO {backup}")
    rebuild(schema_editor)


def unprotect(apps, schema_editor):
    schema_editor.execute(
        f"DROP TRIGGER IF EXISTS catalyst_no_truncate ON public.{TABLE}"
    )
    schema_editor.execute(f"DROP TRIGGER IF EXISTS {FUNCTION} ON public.{TABLE}")
    schema_editor.execute(f"DROP FUNCTION IF EXISTS public.{FUNCTION}()")
    rebuild(schema_editor, remove=True)


class Migration(migrations.Migration):
    # As 0010 and 0011: an early erasure migration, so reversing a later one leaves this applied, and reversing this
    # one rebuilds the erasure functions without the table.
    dependencies = [
        ("provisioning", "0013_member_reset"),
        ("erasure", "0008_model_handoff_evidence"),
    ]
    operations = [
        migrations.RunPython(grant_forward, grant_reverse),
        migrations.RunPython(protect, unprotect),
    ]
