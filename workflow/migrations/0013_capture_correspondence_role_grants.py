"""dy7.9.7: the correspondence capture producer's role reads, and only reads, the columns its projection reads.

The correspondence source of the seven-source onboarding cycle is produced independently of the Django-history
observer and of the identity producer: its own process (`catalyst_onboarding_capture correspondence`), its own capture
and pin files and, here, its own database login (`capture_correspondence`, provisioned by scripts/provision_db_roles.py),
a different principal from the source role and from `capture_identity` that holds nothing either holds by membership or
by default (NOINHERIT, read-only by default).

The grant is column-level SELECT on exactly the columns `workflow.onboarding_correspondence_capture` reads, measured
the way 0012 was: by running the producer under this role (tests/test_correspondence_capture.py fails on any privilege
denial and on any column granted that the projection does not read; Postgres also needs SELECT on the columns of a
join or a filter, so those are listed too). The projection reads no message body, subject, display name or sealed
password. It does read, for matching and digesting only and never into a capture, a log or an error: the recipient of an
earlier send (raw), the message id of an earlier send, an address a case asked to change to (`new_address`, raw) and a
reply's normalized sender (`from_normalized`); a capture carries their digests and counts, never the values.

Two reads are accepted, bounded exceptions, recorded here so a reviewer need not rediscover them:
- `applications_applicationevent.data` (and `actor_type`, `actor_ref`): the projection reads the events of seven kinds
  (`credential_history.KINDS`: the sent and invited deliveries, completion, expiry, supersede, reveal-failure and reissue
  events of the case) to classify its
  credential history exactly as `provisioning.credential_history` does for the delivery guard. The column is a free JSON
  document and the role cannot be restricted to those kinds by a column grant; nothing from `data` reaches a capture (only
  its request reference, series and code are compared) and the logs carry exception class names only. The source role
  already holds the column. A filtered view for a narrower grant is a follow-up.
- `provisioning_credentialsetup.token_sha256`: the SHA-256 of a link token, read only as "is it empty" (a SQL CASE; the
  value never reaches Python), because a series that ever held a token may have reached the member. The sealed password
  (`reveal_ciphertext`) is never granted. Nothing else is granted: no INSERT, UPDATE or DELETE (so no row lock either), no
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
    "applications_applicationevent": (
        "actor_ref",
        "actor_type",
        "application_id",
        "data",
        "kind",
    ),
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
        "approved_message_id",
        "classification",
        "from_normalized",
        "status",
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
    "provisioning_credentialsetup": (
        "mode",
        "public_id",
        "request_id",
        "revealed_at",
        "series",
        "set_attempts",
        "state",
        "token_sha256",
    ),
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
