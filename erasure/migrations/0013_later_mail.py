"""9kg.128: a letter that arrives after an erasure can be erased by a person's decision, and a restore knows it.

One new function, public.catalyst_erase_later_mail (erasure.catalog.later_mail_sql): SECURITY DEFINER, EXECUTE for the
retention role only. The retention role also reads four more columns of received mail: the letter's reference, its case,
its arrival and the digest of its bytes. It still reads no content, attachment or header, and writes nothing itself.

Expand-only: nothing the previous image calls or reads changes. The reverse drops the function and the four grants; the
decisions stay in the journal, where the previous image passes over them and its replay refuses such a letter again."""

from importlib import import_module

from django.conf import settings
from django.db import migrations

from erasure import catalog

SIGNATURE = "public.catalyst_erase_later_mail(uuid, text, text, uuid[])"
COLUMNS = "public_id, application_id, received_at, original_sha256"


def install(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT quote_literal(%s)", [settings.CATALYST_DB_ROLES["retention"]]
        )
        retention = cursor.fetchone()[0]
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["retention"])
    existing = import_module("erasure.migrations.0006_twenty_projection")._existing(
        schema_editor
    )
    schema_editor.execute(catalog.later_mail_sql(retention, existing), params=None)
    schema_editor.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    schema_editor.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO {role}")
    schema_editor.execute(
        f"GRANT SELECT ({COLUMNS}) ON public.correspondence_inboundmessage TO {role}"
    )


def uninstall(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["retention"])
    schema_editor.execute(
        f"REVOKE SELECT ({COLUMNS}) ON public.correspondence_inboundmessage FROM {role}"
    )
    schema_editor.execute(f"DROP FUNCTION {SIGNATURE}")


class Migration(migrations.Migration):
    dependencies = [("erasure", "0012_address_retention")]
    operations = [migrations.RunPython(install, uninstall)]
