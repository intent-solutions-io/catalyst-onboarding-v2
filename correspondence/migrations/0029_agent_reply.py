# 039 slice F: the onboarding agent's answers. Runs as the migration owner.
#
# - `ApprovedMessage` gains the kind `agent_answer` (no template, no staff draft) and the authority `agent`, so an
#   agent's message is never recorded as a person's. The append-only protections of the table (9kg.1) are unchanged.
# - `AgentReply` records each reading of an applicant's email before its first model call (it counts against the
#   shared daily budget). The application role may update only the result columns, once: the
#   `catalyst_agent_reply_result_once` trigger refuses any UPDATE of a row whose status is no longer `started`, for
#   every role (the pattern of `catalyst_interpretation_result_once`).
import uuid

import django.db.models.deletion
import django.db.models.functions.datetime
from django.conf import settings
from django.db import migrations, models

from config.db_roles import apply_grants

KINDS = [
    "question",
    "reminder",
    "staff_message",
    "welcome",
    "decline",
    "lapse_note",
    "hold_notice",
    "agent_answer",
]
TABLE = "correspondence_agentreply"

forward_grants, reverse_grants = apply_grants(
    {
        TABLE: {
            "app": [
                "SELECT",
                "INSERT",
                "UPDATE (status, intent, code, entries, approved_message_id, staff_item_id, provenance, finished_at)",
            ],
            "retention": ["SELECT"],
            "backup": ["SELECT"],
        },
    }
)


def backup_sequence(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["backup"])
    schema_editor.execute(f"GRANT SELECT ON SEQUENCE public.{TABLE}_id_seq TO {role}")


def no_backup_sequence(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["backup"])
    schema_editor.execute(f"REVOKE ALL ON SEQUENCE public.{TABLE}_id_seq FROM {role}")


def protect(apps, schema_editor):
    schema_editor.execute(
        """
        CREATE FUNCTION public.catalyst_agent_reply_result_once() RETURNS trigger
        LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        BEGIN
          IF OLD.status <> 'started' THEN
            RAISE EXCEPTION 'agent reply result is written once: % on a % row refused', TG_OP, OLD.status
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          RETURN NEW;
        END $$
    """,
        params=None,
    )
    schema_editor.execute(
        "REVOKE ALL ON FUNCTION public.catalyst_agent_reply_result_once() FROM PUBLIC"
    )
    schema_editor.execute(
        f"CREATE TRIGGER catalyst_agent_reply_result_once BEFORE UPDATE ON public.{TABLE} "
        "FOR EACH ROW EXECUTE FUNCTION public.catalyst_agent_reply_result_once()"
    )


def unprotect(apps, schema_editor):
    schema_editor.execute(
        f"DROP TRIGGER IF EXISTS catalyst_agent_reply_result_once ON public.{TABLE}"
    )
    schema_editor.execute(
        "DROP FUNCTION IF EXISTS public.catalyst_agent_reply_result_once()"
    )


class Migration(migrations.Migration):
    dependencies = [("correspondence", "0028_retry_transient_outages")]
    operations = [
        migrations.RemoveConstraint(
            model_name="approvedmessage", name="approved_message_kind_valid"
        ),
        migrations.RemoveConstraint(
            model_name="approvedmessage", name="approved_message_authority_valid"
        ),
        migrations.RemoveConstraint(
            model_name="approvedmessage", name="approved_message_template_required"
        ),
        migrations.AlterField(
            model_name="approvedmessage",
            name="kind",
            field=models.CharField(
                choices=[
                    ("question", "Question"),
                    ("reminder", "Reminder"),
                    ("staff_message", "Staff Message"),
                    ("welcome", "Welcome"),
                    ("decline", "Decline"),
                    ("lapse_note", "Lapse Note"),
                    ("hold_notice", "Hold Notice"),
                    ("agent_answer", "Agent Answer"),
                ],
                max_length=24,
            ),
        ),
        migrations.AlterField(
            model_name="approvedmessage",
            name="authority",
            field=models.CharField(
                choices=[
                    ("system_policy", "System Policy"),
                    ("staff", "Staff"),
                    ("agent", "Agent"),
                ],
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="approvedmessage",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind__in", KINDS)),
                name="approved_message_kind_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="approvedmessage",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("authority__in", ["system_policy", "staff", "agent"])
                ),
                name="approved_message_authority_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="approvedmessage",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("kind__in", ["staff_message", "agent_answer"]),
                    ("template_version__isnull", False),
                    _connector="OR",
                ),
                name="approved_message_template_required",
            ),
        ),
        migrations.CreateModel(
            name="AgentReply",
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
                ("attempt", models.PositiveIntegerField()),
                ("text_sha256", models.CharField(max_length=64)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("started", "Started"),
                            ("answered", "Answered"),
                            ("escalated", "Escalated"),
                            ("recorded", "Recorded"),
                            ("unavailable", "Unavailable"),
                            ("shadow", "Shadow"),
                        ],
                        default="started",
                        max_length=16,
                    ),
                ),
                ("intent", models.CharField(blank=True, default="", max_length=16)),
                ("code", models.CharField(blank=True, default="", max_length=64)),
                ("reserved_requests", models.PositiveIntegerField(default=0)),
                ("entries", models.JSONField(default=list)),
                ("staff_item_id", models.BigIntegerField(blank=True, null=True)),
                ("provenance", models.JSONField(default=dict)),
                (
                    "started_at",
                    models.DateTimeField(
                        db_default=django.db.models.functions.datetime.Now()
                    ),
                ),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                (
                    "application",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="agent_replies",
                        to="applications.application",
                    ),
                ),
                (
                    "approved_message",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        to="correspondence.approvedmessage",
                    ),
                ),
                (
                    "message",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="agent_replies",
                        to="correspondence.inboundmessage",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("message", "attempt"),
                        name="agent_reply_one_per_attempt",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "status__in",
                                [
                                    "started",
                                    "answered",
                                    "escalated",
                                    "recorded",
                                    "unavailable",
                                    "shadow",
                                ],
                            )
                        ),
                        name="agent_reply_status_valid",
                    ),
                ],
            },
        ),
        migrations.RunPython(forward_grants, reverse_grants),
        migrations.RunPython(backup_sequence, no_backup_sequence),
        migrations.RunPython(protect, unprotect),
    ]
