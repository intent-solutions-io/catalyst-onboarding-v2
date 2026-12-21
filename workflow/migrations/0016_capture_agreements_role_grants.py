"""dy7.9.6: the agreements capture producer's role reads, and only reads, the columns its projection reads.

The agreements source of the seven-source onboarding cycle is produced independently of the Django-history observer, of
the identity producer and of the correspondence producer: its own process (`catalyst_onboarding_capture agreements`), its
own capture and pin files and, here, its own database login (`capture_agreements`, provisioned by
scripts/provision_db_roles.py), a different principal from the source role and from the other capture roles that holds
nothing any of them holds by membership or by default (NOINHERIT, read-only by default).

The grant is column-level SELECT on exactly the columns `workflow.onboarding_agreements_capture` reads, measured the way
0012 to 0015 were: by running the producer under this role (tests/test_agreements_capture.py fails on any privilege
denial and on any column granted that the projection does not read; Postgres also needs SELECT on the columns of a join
or a filter, so those are listed too). The projection reads no document, no custody record, no signing token and no
provider response. It reads the issue and signing status an instance claims only to compare them with the provider's
own listing and to hold on a disagreement; it never takes a status from them. Of the first-generation import it reads
which cases have an imported agreement-history record (`application_id`, `v1_table`) and, for a record of no case, its
`v1_id` (the envelope id of an unattached `ua_details_capture` row, the only way to place it), and never the record's `data`.
It reads the agreement type's `gate` to hold a completed agreement whose type owes a stored document (`custody_unproven`). It does read,
for matching and digesting only and never into a capture, a log or an error: the recipient addresses and names of an
instance (digested as the request's own binding digests them), the case's intake key and an address a case asked to
change to; a capture carries their digests and counts, never the values.

Nothing else is granted: no INSERT, UPDATE or DELETE (so no row lock either), no sequence, no trigger and no Django
bookkeeping table. The migration refuses to run when the role does not exist (run scripts/provision_db_roles.py first),
like 0009 to 0015. `COLUMNS` is the one list both directions read; the reverse revokes exactly these column grants.
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

ROLE_KEY = "capture_agreements"
COLUMNS = {
    "agreements_agreementinstance": (
        "agreement_type_id",
        "application_id",
        "cancel_requested_at",
        "envelope_id",
        "external_key",
        "id",
        "issue_status",
        "public_id",
        "replaced_at",
        "signing_status",
        "template_version_id",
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
    "agreements_agreementtemplateversion": (
        "agreement_type_id",
        "id",
        "pdf_sha256",
        "provider_template_number",
        "provider_template_ref",
        "recipient_slots",
        "version",
    ),
    "agreements_agreementtype": ("gate", "id", "key"),
    "agreements_envelopeattempt": ("instance_id", "outcome"),
    "applications_application": ("email_key", "id", "public_ref", "stage"),
    "applications_memberagreementonfile": ("email_key",),
    "correspondence_addresschange": ("application_id", "new_address"),
    "firstgen_importedrecord": ("application_id", "v1_id", "v1_table"),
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
        ("workflow", "0015_attempt_refusal_reads_grants"),
        ("agreements", "0015_adopted_countersign_claim"),
        ("applications", "0012_event_agent_actor"),
        ("correspondence", "0032_link_welcome_template"),
        ("firstgen", "0002_protection"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
