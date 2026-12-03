"""t1x.7 follow-up: permit owner approvals for the three slice F purposes.

The slice F purposes (`agent_interpretation`, `knowledge_answer_draft`, `knowledge_answer_check`) were added to
`approval.PURPOSES` but not to the record: the purpose column held 20 characters and its check named only four
purposes, so the owner's approval was refused at deploy. Expand-only for image rollback: the column widens and the
check admits a superset, so every row a previous image writes still satisfies both. No grant or trigger changes.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("assessments", "0014_run_marker_version")]

    operations = [
        migrations.AlterField(
            model_name="modeluseapproval",
            name="purpose",
            field=models.CharField(max_length=32),
        ),
        migrations.RemoveConstraint(
            model_name="modeluseapproval", name="model_use_purpose_valid"
        ),
        migrations.AddConstraint(
            model_name="modeluseapproval",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    purpose__in=[
                        "assessment",
                        "interpretation",
                        "clarification_draft",
                        "clarification_check",
                        "agent_interpretation",
                        "knowledge_answer_draft",
                        "knowledge_answer_check",
                    ]
                ),
                name="model_use_purpose_valid",
            ),
        ),
    ]
