"""Let the native observer recompute the prospective clarification cadence.

The approval instant, not the timer creation time, selects the policy. Add one
read-only timestamp on the question table already in scope. Retain every older
column grant on rollback. No question text, answer or new identity is exposed.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

COLUMNS = {"correspondence_question": ("approved_at",)}


def forward(apps, schema_editor):
    name = settings.CATALYST_DB_ROLES["source"]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the source role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )
    grant(schema_editor, "correspondence_question", "source", ["SELECT (approved_at)"])


def reverse(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["source"])
    schema_editor.execute(
        f"REVOKE SELECT (approved_at) ON TABLE correspondence_question FROM {role}"
    )


class Migration(migrations.Migration):
    dependencies = [("workflow", "0021_later_link_grants")]
    operations = [migrations.RunPython(forward, reverse)]
