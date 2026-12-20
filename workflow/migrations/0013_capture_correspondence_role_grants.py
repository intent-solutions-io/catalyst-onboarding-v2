"""dy7.9.7: the correspondence capture producer's role reads, and only reads, the columns its projection reads.

The correspondence source of the seven-source onboarding cycle is produced independently of the Django-history
observer and of the identity producer: its own process (`catalyst_onboarding_capture correspondence`), its own capture
and pin files and, here, its own database login (`capture_correspondence`, provisioned by scripts/provision_db_roles.py),
a different principal from the source role and from `capture_identity` that holds nothing either holds by membership or
by default (NOINHERIT, read-only by default).

The grant is column-level SELECT on exactly the columns `workflow.onboarding_correspondence_capture` reads, measured
the way 0012 was: by running the producer under this role (tests/test_correspondence_capture.py fails on any privilege
denial and on any column granted that the projection does not read; Postgres also needs SELECT on the columns of a
join or a filter, so those are listed too). The projection reads no message body, subject, name, address as typed on an
application, credential secret or token; only identifiers, states, kinds, stored digests and the recipient and message
id that identify an earlier send. Nothing else is granted: no INSERT, UPDATE or DELETE (so no row lock either), no
sequence, no trigger and no Django bookkeeping table. The migration refuses to run when the role does not exist (run
scripts/provision_db_roles.py first), like 0009 to 0012. `COLUMNS` is the one list both directions read; the reverse
revokes exactly these column grants.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

ROLE_KEY = "capture_correspondence"
COLUMNS = {
    "applications_application": ("email_key", "id", "public_ref", "stage"),
    "applications_applicationevent": ("application_id", "data", "kind"),
    "correspondence_addresschange": ("application_id", "new_address"),
    "correspondence_approvedmessage": (
        "application_id",
        "authority",
        "content_sha256",
        "disposition",
        "id",
        "kind",
        "recipient",
        "send_ref",
        "staff_draft_id",
    ),
    "correspondence_approvedmessagequestion": (
        "approved_message_id",
        "purpose",
        "question_id",
    ),
    "correspondence_inboundmessage": (
        "application_id",
        "classification",
        "status",
        "trust_decision",
    ),
    "correspondence_outboundmessage": (
        "application_id",
        "approved_message_id",
        "filed_copy_state",
        "message_id",
        "pending_action_id",
        "recipient",
        "rendered_sha256",
        "server_accepted_at",
        "status",
    ),
    "correspondence_question": (
        "application_id",
        "approval_state",
        "id",
        "round",
        "status",
    ),
    "provisioning_credentialsetup": ("public_id", "request_id", "series", "state"),
    "provisioning_provisioningrequest": ("application_id", "id", "public_id"),
    "provisioning_withdrawalconfirmation": ("application_id", "state"),
    "workflow_pendingaction": ("id", "kind"),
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
    dependencies = [
        ("workflow", "0012_capture_identity_role_grants"),
        ("applications", "0012_event_agent_actor"),
        ("correspondence", "0032_link_welcome_template"),
        ("provisioning", "0012_sealed_expiry_index"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
