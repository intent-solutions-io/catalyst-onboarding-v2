# bbl.24.2: keeping the verified address after a reply from a second one. Adds the retention record and widens the
# address-change states with `superseded`. `other_address` is personal (mail derivatives); erasure 0012 rebuilds the
# erasure functions to tombstone it. The application role inserts a retention and updates only its progress columns.
import uuid

import django.db.models.deletion
import django.db.models.functions.datetime
from django.conf import settings
from django.db import migrations, models

from config.db_roles import apply_grants

TABLE = "correspondence_addressretention"
grant_forward, grant_reverse = apply_grants(
    {
        TABLE: {
            "app": [
                "SELECT",
                "INSERT",
                "UPDATE (state, conflict_reason, verified_confirmed_at, other_confirmed_at, resolved_at)",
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
        ("correspondence", "0032_link_welcome_template"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="addresschange", name="address_change_state_valid"
        ),
        migrations.AlterField(
            model_name="addresschange",
            name="state",
            field=models.CharField(
                choices=[
                    ("pending", "Pending"),
                    ("confirmed", "Confirmed"),
                    ("conflict", "Conflict"),
                    ("superseded", "Superseded"),
                ],
                default="pending",
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="addresschange",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("state__in", ["pending", "confirmed", "conflict", "superseded"])
                ),
                name="address_change_state_valid",
            ),
        ),
        migrations.CreateModel(
            name="AddressRetention",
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
                ("approval_ref", models.CharField(max_length=64)),
                ("held_messages", models.JSONField()),
                ("held_sha256", models.CharField(max_length=64)),
                ("evidence", models.JSONField()),
                ("other_address", models.CharField(max_length=254)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("confirmed", "Confirmed"),
                            ("conflict", "Conflict"),
                            ("expired", "Expired"),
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
                ("other_confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                (
                    "application",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="address_retentions",
                        to="applications.application",
                    ),
                ),
                (
                    "held_message",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="address_retentions",
                        to="correspondence.inboundmessage",
                    ),
                ),
                (
                    "other_challenge",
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
                        name="address_retention_one_pending_per_application",
                    ),
                    models.UniqueConstraint(
                        fields=("application", "approval_ref"),
                        name="address_retention_one_per_approval",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "state__in",
                                ["pending", "confirmed", "conflict", "expired"],
                            )
                        ),
                        name="address_retention_state_valid",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("state", "confirmed"), _negated=True),
                            models.Q(
                                ("other_confirmed_at__isnull", False),
                                ("verified_confirmed_at__isnull", False),
                            ),
                            _connector="OR",
                        ),
                        name="address_retention_confirmed_needs_both_sides",
                    ),
                ],
            },
        ),
        migrations.RunPython(grant_forward, grant_reverse),
        migrations.RunPython(protect, unprotect),
    ]
