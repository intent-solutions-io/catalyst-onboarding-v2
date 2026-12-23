"""bbl.24.2: the source role reads which cases have a pending or confirmed address retention, because the holds its
observer recomputes (`onboarding_continuation._held`, `onboarding_nda.protected` and the journey's own checks) read it.
Two columns, no address, no write. The reverse revokes exactly these."""

from django.conf import settings
from django.db import migrations

from config.db_roles import apply_grants

COLUMNS = {"correspondence_addressretention": ("application_id", "state")}


def _select(columns) -> str:
    return f"SELECT ({', '.join(columns)})"


grant_forward, grant_reverse = apply_grants(
    {table: {"source": [_select(columns)]} for table, columns in COLUMNS.items()}
)


def require_role(apps, schema_editor):
    name = settings.CATALYST_DB_ROLES["source"]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the source role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )


class Migration(migrations.Migration):
    dependencies = [
        ("workflow", "0016_capture_agreements_role_grants"),
        ("correspondence", "0033_address_retention"),
    ]
    operations = [
        migrations.RunPython(require_role, migrations.RunPython.noop),
        migrations.RunPython(grant_forward, grant_reverse),
    ]
