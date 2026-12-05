"""Scope capture by the retention login; only the migration owner may authorize a UID."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Now
from config.db_roles import apply_grants

SCOPE = "correspondence_mailerasurescope"
DECISION = "correspondence_mailerasuredecision"
forward, reverse = apply_grants(
    {
        SCOPE: {
            "app": ["SELECT"],
            "retention": ["SELECT", "INSERT"],
            "backup": ["SELECT"],
        },
        DECISION: {"app": ["SELECT"], "retention": ["SELECT"], "backup": ["SELECT"]},
    }
)


def protect(apps, editor):
    backup = editor.quote_name(settings.CATALYST_DB_ROLES["backup"])
    editor.execute("""CREATE FUNCTION public.catalyst_mail_scope_retire() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog,public,pg_temp AS $$
        BEGIN
          IF TG_OP = 'UPDATE' AND OLD.address_tag IS NOT NULL AND NEW.address_tag IS NULL
             AND (to_jsonb(OLD)-'address_tag') = (to_jsonb(NEW)-'address_tag')
             AND EXISTS(SELECT 1 FROM public.correspondence_mailerasuredecision d
                 WHERE d.scope_id=OLD.id AND d.decision='retire') THEN RETURN NEW; END IF;
          RAISE EXCEPTION 'append-only mail scope' USING ERRCODE='42501'; END $$""")
    editor.execute(
        "REVOKE ALL ON FUNCTION public.catalyst_mail_scope_retire() FROM PUBLIC"
    )
    for table in (SCOPE, DECISION):
        editor.execute(f"GRANT SELECT ON SEQUENCE public.{table}_id_seq TO {backup}")
        fn = (
            "catalyst_mail_scope_retire"
            if table == SCOPE
            else "catalyst_append_only_strict"
        )
        editor.execute(
            f"CREATE TRIGGER catalyst_append_only BEFORE UPDATE OR DELETE ON public.{table} FOR EACH ROW EXECUTE FUNCTION public.{fn}()"
        )
        editor.execute(
            f"CREATE TRIGGER catalyst_no_truncate BEFORE TRUNCATE ON public.{table} FOR EACH STATEMENT EXECUTE FUNCTION public.catalyst_append_only_strict()"
        )


def unprotect(apps, editor):
    # Refuse before dropping either table or its guards. Atomic reversal keeps the
    # complete newer schema in place if it holds even a retired scope or decision.
    with editor.connection.cursor() as cursor:
        cursor.execute(
            f"LOCK TABLE public.{SCOPE}, public.{DECISION} IN ACCESS EXCLUSIVE MODE"
        )
        cursor.execute(
            f"SELECT EXISTS(SELECT 1 FROM public.{SCOPE}) OR EXISTS(SELECT 1 FROM public.{DECISION})"
        )
        if cursor.fetchone()[0]:
            from django.db.migrations.exceptions import IrreversibleError

            raise IrreversibleError("mail_erasure_scope_evidence_present")
    editor.execute(f"DROP TRIGGER catalyst_append_only ON public.{SCOPE}")
    editor.execute("DROP FUNCTION public.catalyst_mail_scope_retire()")


class Migration(migrations.Migration):
    dependencies = [("correspondence", "0030_address_change")]
    operations = [
        migrations.CreateModel(
            name="MailErasureScope",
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
                ("subject_ref", models.UUIDField()),
                ("request_ref", models.CharField(max_length=64)),
                ("address_tag", models.CharField(max_length=64, null=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("subject_ref", "request_ref", "address_tag"),
                        name="mail_erasure_request_scope",
                    )
                ]
            },
        ),
        migrations.CreateModel(
            name="MailErasureDecision",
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
                    "scope",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="correspondence.mailerasurescope",
                    ),
                ),
                (
                    "inventory",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        to="applications.applicationevent",
                    ),
                ),
                ("uid", models.PositiveBigIntegerField()),
                (
                    "decision",
                    models.CharField(
                        choices=[
                            ("approve", "Approve"),
                            ("hold", "Hold"),
                            ("retire", "Retire"),
                        ],
                        max_length=8,
                    ),
                ),
                ("binding", models.CharField(max_length=64)),
                ("evidence_sha256", models.CharField(max_length=64)),
                ("approval_ref", models.CharField(max_length=64)),
                ("actor", models.CharField(max_length=128)),
                ("created_at", models.DateTimeField(db_default=Now())),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("scope", "binding", "decision"),
                        name="mail_erasure_one_decision",
                    )
                ]
            },
        ),
        migrations.RunPython(forward, reverse),
        migrations.RunPython(protect, unprotect),
    ]
