# catalyst-v2-bbl.23.2: admits the origin of a case made by the one-time reconciliation of existing mailbox holders.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("applications", "0012_event_agent_actor")]
    operations = [
        migrations.RemoveConstraint(
            model_name="submissionversion", name="version_origin_valid"
        ),
        migrations.AlterField(
            model_name="submissionversion",
            name="origin",
            field=models.CharField(
                choices=[
                    ("form", "Form"),
                    ("repeat_after_verification", "Repeat After Verification"),
                    ("holder_record", "Holder Record"),
                ],
                max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="submissionversion",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "origin__in",
                        ["form", "repeat_after_verification", "holder_record"],
                    )
                ),
                name="version_origin_valid",
            ),
        ),
    ]
