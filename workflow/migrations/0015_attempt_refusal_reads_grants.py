"""dy7.9.15: the read-only roles may also read how a send attempt ended, so a definitive refusal can be told from an
earlier send, and only that.

A first clarification question, a staff service reply and the welcome are retried by the send handler
(`correspondence.outbound`) when the provider definitively did not accept the message. The history checks that guard the
first dispatch therefore stop reading "any attempt exists" and ask `correspondence.transport.refused_attempt`, which needs
the attempt's status, the protocol phase it ended in, whether the server accepted it and whether a copy was filed. The
attempt row has always recorded all of them; this migration adds only the column-level SELECT grants the two read-only
roles lack. It adds no column, constraint or index, so an image that does not know it is unaffected. No INSERT, UPDATE or
DELETE, no whole table and no sequence is granted.

- `capture_correspondence` (the correspondence capture producer; `COLUMNS`): `protocol_phase_reached` on
  `correspondence_outboundmessage`. The producer already reads the status, the acceptance time and the filing state
  (workflow 0013). The reply code (`smtp_reply_code`) is deliberately not granted, and a test holds that it stays unreadable.
- `source` (the dispatch guard's read-only observer; `SOURCE_COLUMNS`): `protocol_phase_reached`, `server_accepted_at` and
  `filed_copy_state` on the same table. The observer already reads the status, the three owners of an attempt and `sent_at`
  (workflow 0009 and 0010). Never a recipient, a message id, a digest or a reply code.

The phase is a short protocol word (`rcpt`, `end`, ...), the acceptance time a timestamp and the filing state one of a few
words. The migration refuses to run when either role does not exist, like 0009 to 0014, and the reverse revokes exactly
these column grants and no others.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

TABLE = "correspondence_outboundmessage"
CAPTURE_ROLE_KEY = "capture_correspondence"
SOURCE_ROLE_KEY = "source"
COLUMNS = {TABLE: ("protocol_phase_reached",)}  # the capture role's additions
SOURCE_COLUMNS = {
    TABLE: ("filed_copy_state", "protocol_phase_reached", "server_accepted_at")
}  # the observer's additions
GRANTS = {CAPTURE_ROLE_KEY: COLUMNS, SOURCE_ROLE_KEY: SOURCE_COLUMNS}
TABLES = (TABLE,)


def _columns(columns):
    return "(" + ", ".join(f'"{c}"' for c in columns) + ")"


def forward(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        for key in GRANTS:
            name = settings.CATALYST_DB_ROLES[key]
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
            if cursor.fetchone() is None:
                raise RuntimeError(
                    f"the {key} role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
                )
    for key, columns_by_table in GRANTS.items():
        for table, columns in columns_by_table.items():
            grant(schema_editor, table, key, ["SELECT " + _columns(columns)])


def reverse(apps, schema_editor):
    for key, columns_by_table in GRANTS.items():
        role = schema_editor.quote_name(settings.CATALYST_DB_ROLES[key])
        for table, columns in columns_by_table.items():
            schema_editor.execute(
                f"REVOKE SELECT {_columns(columns)} ON TABLE {schema_editor.quote_name(table)} FROM {role}"
            )


class Migration(migrations.Migration):
    dependencies = [
        ("workflow", "0014_capture_correspondence_signing_link_grants"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
