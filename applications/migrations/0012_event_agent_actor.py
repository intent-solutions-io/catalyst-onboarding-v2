# 039 (slice A): Bob's acts are recorded with their own actor type, so an agent act is never indistinguishable
# from a person's. The pause-resume guard (workflow 0005) still counts only `staff` events, so the agent can
# never resume a paused case.
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("applications", "0011_application_reference")]

    operations = [
        migrations.RemoveConstraint(
            model_name="applicationevent", name="event_actor_type_valid"
        ),
        migrations.AddConstraint(
            model_name="applicationevent",
            constraint=models.CheckConstraint(
                condition=Q(actor_type__in=["system", "applicant", "staff", "agent"]),
                name="event_actor_type_valid",
            ),
        ),
        migrations.AlterField(
            model_name="applicationevent",
            name="actor_type",
            field=models.CharField(
                choices=[
                    ("system", "System"),
                    ("applicant", "Applicant"),
                    ("staff", "Staff"),
                    ("agent", "Agent"),
                ],
                max_length=16,
            ),
        ),
    ]
