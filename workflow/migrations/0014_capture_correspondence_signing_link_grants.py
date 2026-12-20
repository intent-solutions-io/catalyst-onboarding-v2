"""dy7.9.12: the correspondence capture role may also read what the NDA signing-link derivation needs, and only that.

`workflow.onboarding_correspondence_capture` derives the first NDA signing link's evidence from V2's own agreement and
notice records instead of refusing it (the 0013 projection could not: the link's frozen record binds the agreement's
envelope and participants and the approved wording). This migration adds exactly the columns those reads need to the
column-level SELECT grants 0013 gave `capture_correspondence`; 0013's own grants are untouched. Nothing else is granted:
no INSERT, UPDATE or DELETE, no whole table, no sequence.

What is read, and what leaves the producer (nothing but digests):
- `agreements_agreementinstance` (`public_id`, `application_id`, `agreement_type_id`, `envelope_id`, `id`) and
  `agreements_agreementtype` (`id`, `key`): the instance a request names, whether it is the case's own NDA, and its
  envelope id, which is digested for comparison and never copied into a capture;
- `agreements_agreementrecipient` (`instance_id`, `who`, `role`, `signing_order`, `required`, `email`, `name`): the
  participants, digested exactly as the request's binding digests them, and the applicant slot's address compared to the
  case's own. **This newly grants the role the signers' display names (`name`) and addresses (`email`) for every
  agreement recipient row of every case, table-wide: a column grant cannot be limited to one case's rows, and 0013 granted
  the role no such column.** They are read for that digest and comparison only and never reach a capture, a log or an
  error; the role is SELECT-only, its process runs under the capture unit's sandbox, and the same columns are already
  readable by the application role;
- `correspondence_messagetemplate` (`id`, `key`) and `correspondence_messagetemplateversion` (`template_id`, `version`,
  `status`, `synthetic`, `content_sha256`): the status, the synthetic flag and the stored digest of the signing-link
  wording. The wording's subject and body are never granted.

`COLUMNS` holds only the grants this migration adds; the producer's whole read list (`READS`) is 0013's `COLUMNS` and this
one's together, and a test holds the two equal. The migration refuses to run when the role does not exist, like 0009 to
0013, and the reverse revokes exactly these column grants.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

ROLE_KEY = "capture_correspondence"
COLUMNS = {
    "agreements_agreementinstance": (
        "agreement_type_id",
        "application_id",
        "envelope_id",
        "id",
        "public_id",
    ),
    "agreements_agreementrecipient": (
        "email",
        "instance_id",
        "name",
        "required",
        "role",
        "signing_order",
        "who",
    ),
    "agreements_agreementtype": ("id", "key"),
    "correspondence_messagetemplate": ("id", "key"),
    "correspondence_messagetemplateversion": (
        "content_sha256",
        "status",
        "synthetic",
        "template_id",
        "version",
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
        ("workflow", "0013_capture_correspondence_role_grants"),
        ("agreements", "0015_adopted_countersign_claim"),
        ("correspondence", "0032_link_welcome_template"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
