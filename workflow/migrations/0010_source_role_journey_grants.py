"""dy7.11.2: the source role reads the journey effects' native history, and nothing more.

The django_history observer now also attests the pre-agreement journey (onboarding_journey): the intake receipt,
evidence collection, the assessment run, the routine decision, the coordinator's two pre-decision actions (its
verdict recomputed by `assessments.coordinator.classify`) and a staff service reply to a pre-NDA applicant. Workflow
0009 already grants almost every column these reads touch; this migration adds only the columns they read that 0009
does not, derived the same way: by rerunning those observations under the source role's own privileges
(tests/test_source_role.py records every privilege denial and fails on any).
- assessments_assessmentinvocation.run_id: "no invocation recorded" for the case's own queued run. The observer reads
  whether an invocation exists, never its snapshot digest, token counts or timing.
- correspondence_outboundmessage.sent_at: "an accepted verification send is recorded"
  (applications.confirmation.accepted_verification_sends), which the coordinator's verdict reads. The observer
  reads whether the time is set, never the recipient, message id or digest.
Nothing else: no INSERT, UPDATE or DELETE, no sequence, no other column. The reverse revokes exactly these column
grants (COLUMNS is the one list both directions read), so reversing this migration leaves workflow 0009's grants as
they were.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

COLUMNS = {
    "assessments_assessmentinvocation": ("run_id",),
    "correspondence_outboundmessage": ("sent_at",),
}
TABLES = tuple(COLUMNS)


def _columns(columns):
    return "(" + ", ".join(f'"{c}"' for c in columns) + ")"


def forward(apps, schema_editor):
    name = settings.CATALYST_DB_ROLES["source"]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the source role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )
    for table, columns in COLUMNS.items():
        grant(schema_editor, table, "source", ["SELECT " + _columns(columns)])


def reverse(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["source"])
    for table, columns in COLUMNS.items():
        schema_editor.execute(
            f"REVOKE SELECT {_columns(columns)} ON TABLE {schema_editor.quote_name(table)} FROM {role}"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("workflow", "0009_source_role_grants"),
        ("assessments", "0015_agent_approval_purposes"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
