"""Reinstall the retention-only erase and replay functions after scoped mailbox records exist.

The signatures, grants and existing rows stay intact. Reverse reinstalls the preceding
function definitions. Deploy the candidate image and schema together.
"""

from importlib import import_module

from django.conf import settings
from django.db import migrations
from django.db.migrations.exceptions import IrreversibleError

from erasure import catalog


def install(schema_editor, *, scoped):
    existing = import_module("erasure.migrations.0006_twenty_projection")._existing(
        schema_editor
    )
    if not scoped:
        existing.pop("correspondence_mailerasurescope", None)
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT quote_literal(%s)", [settings.CATALYST_DB_ROLES["retention"]]
        )
        role = cursor.fetchone()[0]
    for replay in (False, True):
        schema_editor.execute(
            catalog.erase_sql(role, existing, replay=replay), params=None
        )


def forwards(apps, schema_editor):
    install(schema_editor, scoped=True)


def backwards(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "LOCK TABLE public.correspondence_mailerasurescope, public.correspondence_mailerasuredecision IN SHARE MODE"
        )
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM public.correspondence_mailerasurescope) OR EXISTS (SELECT 1 FROM public.correspondence_mailerasuredecision)"
        )
        if cursor.fetchone()[0]:
            raise IrreversibleError(
                "Restore the A11 application with the existing scoped evidence; rollback refused."
            )
    install(schema_editor, scoped=False)


class Migration(migrations.Migration):
    dependencies = [
        ("erasure", "0009_address_change"),
        ("correspondence", "0031_mail_erasure_scope"),
    ]
    operations = [migrations.RunPython(forwards, backwards)]
