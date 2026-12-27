"""Read-only evidence for the mailbox custodian."""

from django.conf import settings
from django.db import migrations

from config.db_roles import grant

COLUMNS = {
    "applications_application": ("id", "public_ref", "email_key"),
    "catalyst_mailbox_events": ("application_id", "kind", "data", "actor_ref"),
    "catalyst_mailbox_history": (
        "application_id",
        "digest",
        "local_part",
        "domain",
        "valid",
    ),
    "provisioning_addressreservation": (
        "id",
        "application_id",
        "local_part",
        "domain",
        "released_at",
    ),
    "provisioning_provisioningrequest": (
        "id",
        "public_id",
        "application_id",
        "reservation_id",
        "status",
        "method",
        "quota_mb",
        "send_limit",
        "stop_requested_at",
        "superseded_by_id",
    ),
    "provisioning_provisioningattempt": (
        "request_id",
        "step",
        "outcome",
        "absent_before",
        "finished_at",
    ),
    "provisioning_provisioningevidence": ("request_id", "kind", "facts", "actor_ref"),
    "provisioning_credentialsetup": (
        "request_id",
        "public_id",
        "series",
        "state",
        "recipient",
        "completed_at",
        "set_attempts",
        "revealed_at",
        "mode",
    ),
}


def forward(apps, schema_editor):
    # Imported records and case events contain unrelated personal data. Only the
    # mailbox projection is visible to the custodian, even via direct SQL.
    schema_editor.execute("""
        CREATE VIEW public.catalyst_mailbox_events WITH (security_barrier=true) AS
        SELECT application_id, kind, data, actor_ref
        FROM public.applications_applicationevent
        WHERE kind IN ('provisioning_verified', 'provisioning_setup_invited',
            'provisioning_setup_completed', 'provisioning_welcome_password_sent',
            'provisioning_setup_superseded', 'provisioning_setup_expired',
            'provisioning_password_reveal_failed', 'provisioning_link_reissued',
            'provisioning_password_revealed')
    """)
    schema_editor.execute("""
        CREATE VIEW public.catalyst_mailbox_history WITH (security_barrier=true) AS
        SELECT r.application_id, item->>'address_sha256' AS digest,
               NULL::text AS local_part, NULL::text AS domain,
               jsonb_typeof(r.data->'accounts') = 'array'
               AND (item IS NULL OR jsonb_typeof(item->'address_sha256') = 'string'
                   AND item->>'address_sha256' ~ '^[0-9a-f]{64}$') AS valid
        FROM public.firstgen_importedrecord r
        LEFT JOIN LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(r.data->'accounts') = 'array'
                 THEN r.data->'accounts' ELSE '[]'::jsonb END
        ) AS item ON true
        WHERE r.v1_table = 'mailbox_history'
        UNION ALL
        SELECT r.application_id, NULL::text,
               coalesce(r.data->>'username', a.local_part),
               coalesce(r.data->>'domain', a.domain),
               CASE WHEN r.data ? 'username' THEN
                   jsonb_typeof(r.data->'username') = 'string'
                   AND jsonb_typeof(r.data->'domain') = 'string'
               ELSE a.id IS NOT NULL END
        FROM public.firstgen_importedrecord r
        LEFT JOIN public.provisioning_addressreservation a
          ON a.application_id = r.application_id
          AND r.target = 'provisioning.AddressReservation:' || a.public_id::text
        WHERE r.v1_table = 'mailbox_account'
    """)
    for table, columns in COLUMNS.items():
        grant(
            schema_editor,
            table,
            "capture_mailbox",
            ["SELECT (" + ", ".join(columns) + ")"],
        )


def reverse(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["capture_mailbox"])
    for table, columns in COLUMNS.items():
        schema_editor.execute(
            f"REVOKE SELECT ({', '.join(columns)}) ON TABLE {table} FROM {role}"
        )
    schema_editor.execute("DROP VIEW public.catalyst_mailbox_history")
    schema_editor.execute("DROP VIEW public.catalyst_mailbox_events")


class Migration(migrations.Migration):
    dependencies = [("workflow", "0019_history_membership_grants")]
    operations = [migrations.RunPython(forward, reverse)]
