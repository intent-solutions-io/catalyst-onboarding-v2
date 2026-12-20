"""dy7.9.3: the identity capture producer's role reads, and only reads, the columns its projection reads.

The identity source of the seven-source onboarding cycle is produced independently of the Django-history observer:
its own process (`catalyst_onboarding_capture identity`), its own capture and pin files and, here, its own database
login (`capture_identity`, provisioned by scripts/provision_db_roles.py), which is a different principal from the
source role and holds nothing the source role holds by membership or by default (NOINHERIT, read-only by default).

The grant is column-level SELECT on exactly the columns `workflow.onboarding_identity_capture` reads, measured the
way 0009 and 0010 were: by running the producer under this role (tests/test_identity_capture.py fails on any
privilege denial and on any column granted that the projection does not read):
- applications_application: the case's identity (`id`, `public_ref`, `email_key`, `contact_verified_at`), and every
  other application on the same key. Never the applicant's name, the address as typed, the stage or any submitted
  value.
- applications_contactchallenge: whether a challenge was answered, and for which address (`application_id`,
  `email_at_issue`, `used_at`).
- correspondence_addresschange: a case's own address changes and any other case's claim to the same address
  (`application_id`, `new_address`, `state`).
Nothing else: no INSERT, UPDATE or DELETE (so no row lock either), no sequence, no trigger and no Django bookkeeping
table. The migration refuses to run when the role does not exist (run scripts/provision_db_roles.py first), like 0009
to 0011. `COLUMNS` is the one list both directions read; the reverse revokes exactly these column grants.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

ROLE_KEY = "capture_identity"
COLUMNS = {
    "applications_application": (
        "contact_verified_at",
        "email_key",
        "id",
        "public_ref",
    ),
    "applications_contactchallenge": ("application_id", "email_at_issue", "used_at"),
    "correspondence_addresschange": ("application_id", "new_address", "state"),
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
                f"the identity capture role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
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
    dependencies = [
        ("workflow", "0011_source_waits"),
        ("applications", "0012_event_agent_actor"),
        ("correspondence", "0031_mail_erasure_scope"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
