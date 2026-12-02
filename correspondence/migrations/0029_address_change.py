# 039 slice G (t1x.8): the two-sided address-change confirmation. Every column is non-personal (the new address is the
# held message's own `from_address`), so the erasure functions need no rebuild; the table is classified in
# erasure.catalog. The application role inserts a change and updates only its progress columns.
import uuid

import django.db.models.deletion
import django.db.models.functions.datetime
from django.conf import settings
from django.db import migrations, models

from config.db_roles import apply_grants

TABLE = "correspondence_addresschange"
grant_forward, grant_reverse = apply_grants(
    {
        TABLE: {
            "app": [
                "SELECT",
                "INSERT",
                "UPDATE (state, conflict_reason, verified_confirmed_at, new_confirmed_at, resolved_at)",
            ],
            "retention": ["SELECT"],
            "backup": ["SELECT"],
        }
    }
)


def protect(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["backup"])
    schema_editor.execute(f"GRANT SELECT ON SEQUENCE public.{TABLE}_id_seq TO {role}")
    schema_editor.execute(
        f"CREATE TRIGGER catalyst_no_truncate BEFORE TRUNCATE ON public.{TABLE} "
        "FOR EACH STATEMENT EXECUTE FUNCTION public.catalyst_append_only_strict()"
    )


def unprotect(apps, schema_editor):
    schema_editor.execute(f"DROP TRIGGER catalyst_no_truncate ON public.{TABLE}")


class Migration(migrations.Migration):
    dependencies = [
        ("applications", "0012_event_agent_actor"),
        ("correspondence", "0028_retry_transient_outages"),
    ]

    operations = [
        migrations.CreateModel(
            name="AddressChange",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("confirmed", "Confirmed"),
                            ("conflict", "Conflict"),
                        ],
                        default="pending",
                        max_length=16,
                    ),
                ),
                (
                    "conflict_reason",
                    models.CharField(blank=True, default="", max_length=32),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        db_default=django.db.models.functions.datetime.Now()
                    ),
                ),
                ("expires_at", models.DateTimeField()),
                ("verified_confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("new_confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                (
                    "application",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="address_changes",
                        to="applications.application",
                    ),
                ),
                (
                    "held_message",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="address_change",
                        to="correspondence.inboundmessage",
                    ),
                ),
                (
                    "new_address_challenge",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="correspondence.approvedmessage",
                    ),
                ),
                (
                    "verified_request",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="correspondence.approvedmessage",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("state", "pending")),
                        fields=("application",),
                        name="address_change_one_pending_per_application",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("state__in", ["pending", "confirmed", "conflict"])
                        ),
                        name="address_change_state_valid",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("state", "confirmed"), _negated=True),
                            models.Q(
                                ("new_confirmed_at__isnull", False),
                                ("verified_confirmed_at__isnull", False),
                            ),
                            _connector="OR",
                        ),
                        name="address_change_confirmed_needs_both_sides",
                    ),
                ],
            },
        ),
        migrations.RunPython(grant_forward, grant_reverse),
        migrations.RunPython(protect, unprotect),
    ]
