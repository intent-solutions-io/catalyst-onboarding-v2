# bbl.26 (021 P4-D-14): the signer's own copy of a completed agreement, as two message templates, so the owner approves the
# wording on the template screen like every other template (211.7.7, D-29) and nothing in code holds it.
#
# - `signed_copy_nda`: the link to the signed NDA.
# - `signed_copy_user_agreement`: the link to the signed User Agreement.
#
# Both are seeded as unapproved placeholders (status draft, synthetic). The link opens the signed document with the
# signer's own token, so they are secret-bearing (016 3.1): never frozen into an approved message, never filed as a Sent
# copy. A local or synthetic environment sends the draft with a visible marker; a live environment sends nothing until a
# version is approved, and the queued copy waits (agreements.signed_copy). They are used only under
# CATALYST_AGREEMENT_DISTRIBUTION "service"; under "provider" the provider mails its own copy.
import hashlib

from django.db import migrations

NDA_KEY = "signed_copy_nda"
NDA_SUBJECT = "Your signed [first agreement title]"
NDA_BODY = (
    "PLACEHOLDER WORDING, NOT YET APPROVED.\n\n"
    "Hello $first_name,\n\n"
    "Both sides have signed the [first agreement title]. This is your copy:\n\n"
    "$link\n\n"
    "The link is yours alone; please do not forward it. Save the document if you want to keep it.\n\n"
    "[owner to state: that nothing else is needed here, and whom to ask]\n\n"
    "[signature and company footer]\n"
)  # synthetic placeholder wording; never approved for real applicants (D-29)

USER_AGREEMENT_KEY = "signed_copy_user_agreement"
USER_AGREEMENT_SUBJECT = "Your signed [company] User Agreement"
USER_AGREEMENT_BODY = NDA_BODY.replace(
    "the [first agreement title]", "the [company] User Agreement"
)

VARIABLES = ["first_name", "link"]
# key -> (subject, body, purpose)
TEMPLATES = {
    NDA_KEY: (
        NDA_SUBJECT,
        NDA_BODY,
        "The signer's link to the signed NDA (bbl.26; distribution 'service')",
    ),
    USER_AGREEMENT_KEY: (
        USER_AGREEMENT_SUBJECT,
        USER_AGREEMENT_BODY,
        "The signer's link to the signed User Agreement (bbl.26; distribution 'service')",
    ),
}


def digest(subject, body):
    return hashlib.sha256(f"{subject}\n{body}".encode()).hexdigest()


def create_templates(Template, Version):
    """The two templates and their first drafts, unless already present (a re-applied migration keeps any later or
    approved version). Called by this migration and by tests that need the rows after the test reset truncated the
    correspondence tables."""
    for key, (subject, body, purpose) in TEMPLATES.items():
        template, _ = Template.objects.get_or_create(
            key=key, defaults={"secret_bearing": True, "purpose": purpose}
        )
        if not Version.objects.filter(template=template, version=1).exists():
            Version.objects.create(
                template=template,
                version=1,
                subject=subject,
                body_text=body,
                variables=list(VARIABLES),
                secret_bearing=True,
                status="draft",
                content_sha256=digest(subject, body),
                synthetic=True,
            )


def seed(apps, schema_editor):
    create_templates(
        apps.get_model("correspondence", "MessageTemplate"),
        apps.get_model("correspondence", "MessageTemplateVersion"),
    )


def unseed(apps, schema_editor):
    Version = apps.get_model("correspondence", "MessageTemplateVersion")
    for key, (subject, body, _) in TEMPLATES.items():
        # Only the seed this migration made: a later draft or an approved version (frozen, 0015) stays.
        Version.objects.filter(
            template__key=key,
            version=1,
            status="draft",
            content_sha256=digest(subject, body),
        ).delete()
        if not Version.objects.filter(template__key=key).exists():
            apps.get_model("correspondence", "MessageTemplate").objects.filter(
                key=key
            ).delete()


class Migration(migrations.Migration):
    dependencies = [("correspondence", "0033_address_retention")]
    operations = [migrations.RunPython(seed, unseed)]
