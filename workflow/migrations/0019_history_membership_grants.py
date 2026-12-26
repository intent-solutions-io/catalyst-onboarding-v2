"""Separate read-only projections for the retired writer and membership."""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

COLUMNS = {
    "capture_flask_history": {
        "applications_application": ("id", "public_ref", "email_key"),
        "firstgen_importrun": ("public_id", "recorded_at", "source_ref", "report"),
        "firstgen_importedcase": ("application_id", "run_ref", "v1_case_id"),
        "firstgen_importedrecord": ("application_id", "run_ref", "v1_table", "v1_id"),
    },
    "capture_membership": {
        "applications_application": ("id", "public_ref", "email_key", "stage"),
        "applications_applicationevent": ("application_id", "kind"),
        "applications_memberagreementonfile": ("email_key", "covers", "superseded_at"),
        "agreements_agreementinstance": (
            "application_id",
            "envelope_id",
            "signing_status",
        ),
        "firstgen_importedrecord": ("application_id", "v1_id", "v1_table"),
        "correspondence_addresschange": ("application_id", "new_address"),
    },
}


def forward(apps, schema_editor):
    for role, tables in COLUMNS.items():
        for table, columns in tables.items():
            grant(schema_editor, table, role, ["SELECT (" + ", ".join(columns) + ")"])


def reverse(apps, schema_editor):
    for key, tables in COLUMNS.items():
        role = schema_editor.quote_name(settings.CATALYST_DB_ROLES[key])
        for table, columns in tables.items():
            schema_editor.execute(
                f"REVOKE SELECT ({', '.join(columns)}) ON TABLE {table} FROM {role}"
            )


class Migration(migrations.Migration):
    dependencies = [("workflow", "0018_capture_agreements_custody_grants")]
    operations = [migrations.RunPython(forward, reverse)]
