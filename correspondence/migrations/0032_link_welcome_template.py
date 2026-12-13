# bbl.14.2: the template key of the welcome that carries a one-time link to the mailbox's initial password instead of
# the password itself, used only by credential series in mode `one_time_link` (bbl.14). It is a key of its own because
# `current_template_version` picks the newest approved version of a key: a link version approved under
# `provisioning_welcome_password` would make the one_time_password flow (which requires `$password`) refuse to run.
# The template is secret-bearing (the link is a credential), so it can never be frozen into an ApprovedMessage or filed
# to Sent. No version is seeded here and no wording lives in this repository: the wording is the owner's, published as
# a draft and approved separately, and the link flow refuses to run until a version declaring `$link` is approved.
from django.db import migrations

KEY = "provisioning_welcome_link"
PURPOSE = "Welcome an activated applicant with their mailbox and a one-time link that shows the initial password once (bbl.14)"


def seed_template(apps, schema_editor):
    Template = apps.get_model("correspondence", "MessageTemplate")
    Template.objects.get_or_create(
        key=KEY, defaults={"purpose": PURPOSE, "secret_bearing": True}
    )


def unseed_template(apps, schema_editor):
    apps.get_model("correspondence", "MessageTemplate").objects.filter(
        key=KEY, versions__isnull=True
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("correspondence", "0031_mail_erasure_scope")]
    operations = [migrations.RunPython(seed_template, unseed_template)]
