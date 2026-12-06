"""Read-only retention facts. Existing base-table and worker permissions stay intact."""

from django.conf import settings
from django.db import migrations


def forwards(apps, editor):
    editor.execute("""
        CREATE VIEW public.catalyst_retention_review_facts WITH (security_barrier=true) AS
        SELECT a.public_ref,
          (SELECT min(h.created_at) FROM public.workflow_automationpause h
            WHERE h.subject_type='application' AND h.subject_id=a.public_ref) AS pause_at,
          (SELECT min(i.opened_at) FROM public.correspondence_staffitem i WHERE i.application_id=a.id
            AND i.status='open' AND i.reason_code IN ('legal_hold','security_incident','agreement_integrity_hold',
                'identity_conflict','sanctions_concern','agent_identity_conflict','reply_unverified','reply_auth_failed',
                'sender_mismatch','hard_bounce','restore_recipient_identity','agent_fraud_or_security',
                'agent_legal_interpretation')) AS protective_item_at,
          EXISTS(SELECT 1 FROM public.correspondence_staffitem i WHERE i.application_id=a.id
              AND i.status='open' AND i.reason_code='legal_hold') AS legal_hold_signal,
          EXISTS(SELECT 1 FROM public.correspondence_inboundmessage m WHERE m.application_id=a.id) AS linked_mail,
          (SELECT max(least(c.expires_at,c.superseded_at)) FROM public.applications_contactchallenge c
              WHERE c.application_id=a.id AND c.used_at IS NULL) AS challenge_end,
          EXISTS(SELECT 1 FROM public.applications_contactchallenge c
              WHERE c.application_id=a.id AND c.used_at IS NOT NULL) AS challenge_used,
          (SELECT max(d.adopted_at) FROM public.applications_versionadoption d
              JOIN public.applications_submissionversion v ON v.id=d.submission_version_id
              WHERE d.application_id=a.id AND (v.submitted_fields - ARRAY['name','email']) <> '{}'::jsonb) AS adopted_at
        FROM public.applications_application a
        UNION ALL
        SELECT NULL::uuid, h.created_at, NULL::timestamptz, false,false,NULL::timestamptz,false,NULL::timestamptz
        FROM public.workflow_automationpause h WHERE h.subject_type='system'
            AND h.subject_id='00000000-0000-0000-0000-00000000aaaa'::uuid
    """)
    role = editor.quote_name(settings.CATALYST_DB_ROLES["retention"])
    editor.execute("REVOKE ALL ON public.catalyst_retention_review_facts FROM PUBLIC")
    editor.execute(f"GRANT SELECT ON public.catalyst_retention_review_facts TO {role}")


def backwards(apps, editor):
    editor.execute("DROP VIEW public.catalyst_retention_review_facts")


class Migration(migrations.Migration):
    dependencies = [("erasure", "0010_subject_bound_erasure")]
    operations = [migrations.RunPython(forwards, backwards)]
