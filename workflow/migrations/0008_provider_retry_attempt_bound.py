# t1x.4 (decision 039 slice C): a failed provider call is retried on a widening schedule for up to 24 h, which can
# take an assessment or a reply reading past its original attempt bound. Each retry raises the action's
# `max_attempts` to the next attempt inside the fenced ledger write (workflow.provider_retry.extend_attempts), so the
# application role may now update that one column. A database ceiling of 64 keeps the bound finite whatever the code
# does; the 24 h window (bounded to 7 days by config.guards) keeps it far lower in practice (about ten attempts).
from django.conf import settings
from django.db import migrations, models


def forward(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["app"])
    schema_editor.execute(
        f"GRANT UPDATE (max_attempts) ON TABLE workflow_pendingaction TO {role}"
    )


def reverse(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["app"])
    schema_editor.execute(
        f"REVOKE UPDATE (max_attempts) ON TABLE workflow_pendingaction FROM {role}"
    )


class Migration(migrations.Migration):
    dependencies = [("workflow", "0007_restore_transaction_time")]
    operations = [
        migrations.AddConstraint(
            model_name="pendingaction",
            constraint=models.CheckConstraint(
                condition=models.Q(max_attempts__lte=64),
                name="pending_action_max_attempts_ceiling",
            ),
        ),
        migrations.RunPython(forward, reverse),
    ]
