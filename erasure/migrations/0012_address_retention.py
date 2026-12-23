"""bbl.24.2: rebuild the erasure checker and erase functions from the catalog so an erasure tombstones the personal
`other_address` of correspondence_addressretention (correspondence 0033) and treats a confirmed one as the person's.
Reversing rebuilds them without it."""

from django.conf import settings
from django.db import migrations

TABLE = "correspondence_addressretention"


def rebuild(schema_editor, remove=False):
    from erasure import catalog

    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public'"
        )
        existing = {}
        for table, column in cursor.fetchall():
            if not remove or table != TABLE:
                existing.setdefault(table, set()).add(column)
        cursor.execute(
            "SELECT quote_literal(%s)", [settings.CATALYST_DB_ROLES["retention"]]
        )
        retention = cursor.fetchone()[0]
    schema_editor.execute(catalog.checker_sql(retention, existing), params=None)
    schema_editor.execute(catalog.erase_sql(retention, existing), params=None)
    schema_editor.execute(
        catalog.erase_sql(retention, existing, replay=True), params=None
    )


def forwards(apps, schema_editor):
    rebuild(schema_editor)


def backwards(apps, schema_editor):
    rebuild(schema_editor, remove=True)


class Migration(migrations.Migration):
    dependencies = [
        ("erasure", "0011_retention_review_facts"),
        ("correspondence", "0033_address_retention"),
    ]
    operations = [migrations.RunPython(forwards, backwards)]
