# catalyst-v2-bbl.25.30: a reservation may record the mailbox a person already holds (`existing_holder`), at most one
# live per application. No column is added. The previous image never writes the basis, and for a case marked that way
# its inserts are refused by 0016. Reversing needs no `existing_holder` row (the narrower CHECK would refuse one); the
# way back in production is the image revert, not this reverse.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("provisioning", "0014_member_reset_protection")]
    operations = [
        migrations.AlterField(
            model_name="addressreservation",
            name="basis",
            field=models.CharField(
                choices=[
                    ("naming_rule", "Naming Rule"),
                    ("reviewed_exception", "Reviewed Exception"),
                    ("existing_holder", "Existing Holder"),
                ],
                max_length=24,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="addressreservation", name="reservation_basis_valid"
        ),
        migrations.AddConstraint(
            model_name="addressreservation",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "basis__in",
                        ["naming_rule", "reviewed_exception", "existing_holder"],
                    )
                ),
                name="reservation_basis_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="addressreservation",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("basis", "existing_holder"), ("released_at__isnull", True)
                ),
                fields=("application",),
                name="reservation_one_live_holder",
            ),
        ),
    ]
