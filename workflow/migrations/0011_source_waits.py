"""dy7.10.1: a row that waits for source evidence counts its waits and remembers when the first one began.

`ledger.source_wait` backs a waiting action off from `CATALYST_SOURCE_WAIT_BASE_SECONDS` toward the cap, and after
`CATALYST_SOURCE_WAIT_LIMIT_SECONDS` since the first wait holds it as `onboarding_history_wait_exceeded`. The state lives
on the action's own row (one queue, one owner of the obligation), so no table, kind or handler is added.

Grants, like 0008 and 0009 do for their columns:
- the application role may UPDATE exactly these two columns (SELECT on the table is already whole-table);
- the source role may SELECT them: its ORM reads of the ledger select every model column, so without this grant any
  `PendingAction` read as the source role is denied. Nothing else: no INSERT, UPDATE or DELETE.
The reverse revokes exactly these column privileges before the columns are dropped.
"""

from django.conf import settings
from django.db import migrations, models

COLUMNS = {"workflow_pendingaction": ("source_waits", "source_wait_since")}
TABLE = "workflow_pendingaction"


def _list(schema_editor):
    return ", ".join(schema_editor.quote_name(c) for c in COLUMNS[TABLE])


def forward(apps, schema_editor):
    app = schema_editor.quote_name(settings.CATALYST_DB_ROLES["app"])
    source_name = settings.CATALYST_DB_ROLES["source"]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [source_name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the source role {source_name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )
    source = schema_editor.quote_name(source_name)
    columns = _list(schema_editor)
    schema_editor.execute(f"GRANT UPDATE ({columns}) ON TABLE {TABLE} TO {app}")
    schema_editor.execute(f"GRANT SELECT ({columns}) ON TABLE {TABLE} TO {source}")


def reverse(apps, schema_editor):
    app = schema_editor.quote_name(settings.CATALYST_DB_ROLES["app"])
    source = schema_editor.quote_name(settings.CATALYST_DB_ROLES["source"])
    columns = _list(schema_editor)
    schema_editor.execute(f"REVOKE UPDATE ({columns}) ON TABLE {TABLE} FROM {app}")
    schema_editor.execute(f"REVOKE SELECT ({columns}) ON TABLE {TABLE} FROM {source}")


class Migration(migrations.Migration):
    dependencies = [("workflow", "0010_source_role_journey_grants")]
    operations = [
        migrations.AddField(
            model_name="pendingaction",
            name="source_waits",
            field=models.PositiveIntegerField(db_default=0),
        ),
        migrations.AddField(
            model_name="pendingaction",
            name="source_wait_since",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(forward, reverse),
    ]
