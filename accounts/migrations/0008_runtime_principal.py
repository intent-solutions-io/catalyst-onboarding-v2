from django.db import migrations, models


def identify_preexisting_agent(apps, schema_editor):
    # Preserve only the old non-login identity with its owner-recorded bootstrap roles.
    db = schema_editor.connection.alias
    users = apps.get_model("accounts", "User").objects.using(db)
    candidate = users.filter(
        username="catalyst-bob",
        first_name="Bob",
        last_name="(Catalyst onboarding agent)",
        password__startswith="!",
        is_staff=True,
        is_superuser=False,
    ).first()
    if candidate is None:
        return
    grants = (
        apps.get_model("accounts", "StaffRoleGrant")
        .objects.using(db)
        .filter(
            user_id=candidate.pk,
            action="grant",
            actor_ref__startswith="owner_command",
        )
        .exclude(approval_ref="")
    )
    required = {
        "read-only-staff",
        "correspondence-decision-maker",
        "assessment-operator",
        "provisioning-decision-maker",
        "qualification-decision-maker",
    }
    if required.issubset(grants.values_list("role", flat=True)):
        users.filter(pk=candidate.pk).update(is_runtime_agent=True)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_staff_role_grants")]
    operations = [
        migrations.AddField(
            model_name="user",
            name="is_runtime_agent",
            field=models.BooleanField(default=False, db_default=False),
        ),
        migrations.RunPython(identify_preexisting_agent, migrations.RunPython.noop),
    ]
