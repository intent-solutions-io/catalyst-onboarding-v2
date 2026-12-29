"""Read only the lifecycle, hold and delivery metadata needed for later signing links.

Grants cover all rows of the named columns. No message text, staff notes, ledger inputs,
document content or new identity columns. Reverse removes only this increment.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

ROLE_KEY = "capture_correspondence"
COLUMNS = {
    "agreements_agreementinstance": (
        "cancel_requested_at",
        "custody_status",
        "issue_status",
        "replaced_at",
        "signing_status",
    ),
    "agreements_agreementtype": ("gate", "order"),
    "correspondence_outboundmessage": ("attempt_number", "template_key"),
    "correspondence_staffitem": ("application_id", "reason_code", "status"),
}
TABLES = tuple(COLUMNS)


def _columns(columns):
    return "(" + ", ".join(f'"{c}"' for c in columns) + ")"


def forward(apps, schema_editor):
    name = settings.CATALYST_DB_ROLES[ROLE_KEY]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the correspondence capture role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )
    for table, columns in COLUMNS.items():
        grant(schema_editor, table, ROLE_KEY, ["SELECT " + _columns(columns)])


def reverse(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES[ROLE_KEY])
    for table, columns in COLUMNS.items():
        schema_editor.execute(
            f"REVOKE SELECT {_columns(columns)} ON TABLE {schema_editor.quote_name(table)} FROM {role}"
        )


class Migration(migrations.Migration):
    dependencies = [("workflow", "0020_mailbox_grants")]
    operations = [migrations.RunPython(forward, reverse)]
