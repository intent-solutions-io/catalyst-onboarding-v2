"""dy7.9.20: the agreements capture producer's role also reads where each stored agreement document is sealed, and nothing of it.

The agreements capture producer (`workflow.onboarding_agreements_capture`, role `capture_agreements`, granted by 0016) proves
that a completed agreement's stored document exists independently of the application's own custody column. To do that it
compares, for an instance, the documents the application recorded (which item each is, of which case and envelope) with the
items the agreement service lists on the completed envelope, and the sealed file each document's custody record names with the
custody supplier's measurement of that file (`workflow.onboarding_custody_supplier`). So it needs, and this grants,
column-level SELECT on exactly:

- `agreements_storeddocument`: `id`, `instance_id`, `application_id`, `envelope_id`, `item_id`. Not the plaintext `sha256` or
  `size`, the `storage_key` (the custody record's is the one that names the sealed file), the provenance, the observation or
  any timestamp.
- `agreements_custodyenvelope`: `document_id`, `storage_key`, `cipher_sha256`, `cipher_size`. Not the key reference, the
  wrapping key's id, the scheme, `migrated` or `sealed_at`: no key material and nothing that would help open a file. The
  storage key and the two digests are references and measurements of ciphertext, never the document or a key.

Nothing else is granted: no INSERT, UPDATE or DELETE (the tables stay insert-only for every role), no sequence and no
trigger. `COLUMNS` is the one list both directions read, and a test holds it equal to the producer's `READS` together with 0016's. The
migration refuses to run when the role does not exist (run scripts/provision_db_roles.py first), like 0009 to 0016, and the
reverse revokes exactly these column grants.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

ROLE_KEY = "capture_agreements"
COLUMNS = {
    "agreements_storeddocument": (
        "application_id",
        "envelope_id",
        "id",
        "instance_id",
        "item_id",
    ),
    "agreements_custodyenvelope": (
        "cipher_sha256",
        "cipher_size",
        "document_id",
        "storage_key",
    ),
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
                f"the agreements capture role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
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
        ("workflow", "0017_address_retention_source_grant"),
        ("agreements", "0015_adopted_countersign_claim"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
