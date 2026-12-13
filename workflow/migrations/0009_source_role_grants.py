"""dy7.9.2: the source role reads, and only reads, what the django_history source observer reads.

The seven-source onboarding cycle's Django-history observer (`catalyst_onboarding_cycle django_history`) attests
the native history of one obligation inside a REPEATABLE READ, READ ONLY snapshot. It must be independent of the
runtime principal, so it connects as its own role (provisioned by scripts/provision_db_roles.py), declares the
`source` process kind, and config.runtime refuses it under any other login.

The grant is column-level SELECT on exactly the columns `native()` reads, across every effect it observes (first
verification, the first clarification question, the initial NDA and its three provider steps, both first-credential
effects, and the six continuation effects). The column sets were derived by tracing every query `native()` issued
across the onboarding source and outcome suites (tests/test_source_role.py reruns them under this role), and the
observer's loads were narrowed with .only()/.values() so it never reads submitted answers, assessment snapshots or
outputs, decision rationale and inputs, imported first-generation payloads, message headers or the applicant's name.
Columns kept although free text, because the observer genuinely reads them:
- correspondence_inboundmessage.derived_text: provisioning.mail_holds checks a pending reply's text against its
  digest and the routine-reply list before it lets provisioning proceed;
- correspondence_approvedmessage.frozen_subject and frozen_body: hashed into the attested content digest;
- correspondence_messagetemplateversion subject and bodies: hashed into the attested template digest;
- agreements_agreementrecipient email and name: digested into the attested participant list;
- agreements_agreementdetailsversion.values: compared for the confirmed agreement details;
- applications_applicationevent.data and the address and email columns: filtered on as history and identity.
Nothing else: no INSERT, UPDATE or DELETE (so no row lock either), no sequence, no trigger, and no Django bookkeeping
table (a management command reads neither `django_migrations` nor `django_content_type`). A column the observer
starts reading needs its own grant here, and tests/test_source_role.py fails until then.

The reverse revokes exactly the columns this migration granted (`COLUMNS` is the one list both directions read), the way
0010 does, and never the whole table: a later migration's own column grant to the source role (provisioning 0011 grants
`revealed_at`, bbl.14.4) is then untouched by reversing this one, so the two migrations need no order between them.
(This migration is not deployed to production at the time of this change; the narrowing is a reverse-only edit that no
applied database depends on.)
"""

from django.conf import settings
from django.db import migrations

from config.db_roles import apply_grants

COLUMNS = {
    "agreements_agreementdetailsversion": (
        "agreement_type_id",
        "application_id",
        "confirmed_at",
        "confirmed_by",
        "created_at",
        "id",
        "instance_id",
        "public_id",
        "recorded_by",
        "source",
        "status",
        "values",
        "values_sha256",
        "version",
    ),
    "agreements_agreementinstance": (
        "agreement_type_id",
        "application_id",
        "cancel_requested_at",
        "created_at",
        "custody_status",
        "envelope_id",
        "external_key",
        "id",
        "issue_status",
        "public_id",
        "replaced_at",
        "replacement_reason",
        "signing_status",
        "template_version_id",
        "updated_at",
    ),
    "agreements_agreementrecipient": (
        "email",
        "id",
        "instance_id",
        "name",
        "required",
        "role",
        "signing_order",
        "who",
    ),
    "agreements_agreementtemplateversion": (
        "agreement_type_id",
        "approved_at",
        "approved_by",
        "created_at",
        "id",
        "pdf_sha256",
        "provider_template_number",
        "provider_template_ref",
        "recipient_slots",
        "status",
        "version",
    ),
    "agreements_agreementtype": ("gate", "id", "key", "order", "required"),
    "agreements_countersignclaim": ("instance_id", "state"),
    "agreements_envelopeattempt": (
        "created_at",
        "envelope_id",
        "external_key",
        "finished_at",
        "id",
        "instance_id",
        "outcome",
        "outcome_code",
        "pending_action_id",
        "public_id",
        "step",
    ),
    "agreements_providerobservation": (
        "all_required_signed",
        "envelope_status",
        "id",
        "instance_id",
        "recipients",
    ),
    "agreements_storeddocument": ("instance_id", "public_id"),
    "applications_application": (
        "contact_verified_at",
        "email",
        "email_key",
        "id",
        "public_ref",
        "stage",
    ),
    "applications_applicationevent": (
        "actor_ref",
        "actor_type",
        "application_id",
        "created_txid",
        "data",
        "id",
        "kind",
        "occurred_at",
    ),
    "applications_contactchallenge": (
        "application_id",
        "created_at",
        "email_at_issue",
        "expires_at",
        "id",
        "public_id",
        "superseded_at",
        "used_at",
    ),
    "applications_memberagreementonfile": (
        "completion_verified",
        "covers",
        "email_key",
        "id",
        "public_id",
        "recorded_at",
        "recorded_by",
        "superseded_at",
    ),
    "applications_submissionversion": (
        "application_id",
        "id",
        "origin",
        "public_id",
        "version_number",
    ),
    "applications_versionadoption": (
        "adopted_at",
        "application_id",
        "id",
        "submission_version_id",
        "via_challenge_id",
    ),
    "assessments_assessmentrun": (
        "adopted_version_id",
        "application_id",
        "id",
        "public_id",
        "round",
        "status",
    ),
    "assessments_qualificationdecision": (
        "actor_ref",
        "adopted_version_id",
        "application_id",
        "created_at",
        "decision_digest",
        "id",
        "outcome",
        "policy_ref",
        "public_id",
    ),
    "correspondence_addresschange": (
        "application_id",
        "conflict_reason",
        "created_at",
        "expires_at",
        "held_message_id",
        "id",
        "new_address",
        "new_address_challenge_id",
        "new_confirmed_at",
        "public_id",
        "resolved_at",
        "state",
        "verified_confirmed_at",
        "verified_request_id",
    ),
    "correspondence_approvedmessage": (
        "application_id",
        "authority",
        "authorized_at",
        "authorized_by",
        "content_sha256",
        "disposition",
        "disposition_at",
        "disposition_by",
        "frozen_body",
        "frozen_subject",
        "id",
        "inputs_sha256",
        "kind",
        "recipient",
        "reproducible_inputs",
        "send_ref",
        "staff_draft_id",
        "supersedes_id",
        "template_version_id",
    ),
    "correspondence_approvedmessagequestion": (
        "approved_message_id",
        "purpose",
        "question_id",
    ),
    "correspondence_inboundmessage": (
        "application_id",
        "approved_message_id",
        "attachments",
        "auto_markers",
        "classification",
        "derivation_version",
        "derived_text",
        "derived_text_sha256",
        "from_matches_verified_address",
        "from_normalized",
        "id",
        "identity_state",
        "omitted_parts",
        "public_id",
        "redaction_version",
        "redactions",
        "status",
        "truncated",
        "trust_decision",
    ),
    "correspondence_messagetemplate": (
        "created_at",
        "id",
        "key",
        "purpose",
        "secret_bearing",
    ),
    "correspondence_messagetemplateversion": (
        "approved_at",
        "approved_by",
        "body_html",
        "body_text",
        "content_sha256",
        "created_at",
        "id",
        "secret_bearing",
        "status",
        "subject",
        "subject_reference",
        "synthetic",
        "template_id",
        "variables",
        "version",
    ),
    "correspondence_outboundmessage": (
        "application_id",
        "approved_message_id",
        "pending_action_id",
        "status",
        "template_key",
    ),
    "correspondence_question": (
        "application_id",
        "approval_state",
        "id",
        "public_id",
        "round",
        "status",
    ),
    "correspondence_questionreplylink": (
        "id",
        "inbound_message_id",
        "question_id",
        "state",
    ),
    "correspondence_staffitem": (
        "application_id",
        "approved_message_id",
        "dedupe_key",
        "id",
        "opened_at",
        "pending_action_id",
        "public_id",
        "question_id",
        "reason_code",
        "status",
    ),
    "firstgen_importedcase": ("application_id", "id"),
    "firstgen_importedrecord": ("application_id", "id", "v1_table"),
    "provisioning_addressreservation": (
        "application_id",
        "basis",
        "created_at",
        "domain",
        "id",
        "local_part",
        "public_id",
        "released_at",
        "released_by",
        "reviewed_by",
    ),
    "provisioning_credentialsetup": (
        "completed_at",
        "created_at",
        "expires_at",
        "id",
        "mode",
        "public_id",
        "recipient",
        "request_id",
        "series",
        "set_attempts",
        "set_started_at",
        "state",
        "token_sha256",
        "updated_at",
    ),
    "provisioning_provisioningattempt": (
        "absent_before",
        "outcome",
        "request_id",
        "step",
    ),
    "provisioning_provisioningevidence": ("kind", "request_id"),
    "provisioning_provisioningrequest": (
        "application_id",
        "approval_digest",
        "approved_at",
        "approved_by",
        "created_at",
        "id",
        "method",
        "prerequisite_digest",
        "public_id",
        "quota_mb",
        "reservation_id",
        "send_limit",
        "status",
        "stop_requested_at",
        "superseded_by_id",
        "updated_at",
    ),
    "provisioning_withdrawalconfirmation": ("application_id", "state"),
    "workflow_automationpause": ("subject_id", "subject_type"),
    "workflow_pendingaction": (
        "attempts",
        "completed_at",
        "created_at",
        "due_at",
        "id",
        "idempotency_key",
        "input_ref",
        "kind",
        "last_error",
        "lease_expires_at",
        "lease_token",
        "max_attempts",
        "status",
        "subject_id",
        "subject_type",
        "updated_at",
    ),
}
TABLES = tuple(COLUMNS)


def _select(columns):
    return "SELECT (" + ", ".join(f'"{c}"' for c in columns) + ")"


_forward, _ = apply_grants(
    {table: {"source": [_select(columns)]} for table, columns in COLUMNS.items()}
)


def reverse(apps, schema_editor):
    role = schema_editor.quote_name(settings.CATALYST_DB_ROLES["source"])
    for table, columns in COLUMNS.items():
        listed = ", ".join(schema_editor.quote_name(c) for c in columns)
        schema_editor.execute(
            f"REVOKE SELECT ({listed}) ON TABLE {schema_editor.quote_name(table)} FROM {role}"
        )


def forward(apps, schema_editor):
    name = settings.CATALYST_DB_ROLES["source"]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the source role {name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )
    _forward(apps, schema_editor)


class Migration(migrations.Migration):
    # The latest migration of every app whose tables are granted, so each granted table exists.
    dependencies = [
        ("workflow", "0008_provider_retry_attempt_bound"),
        ("applications", "0012_event_agent_actor"),
        ("assessments", "0015_agent_approval_purposes"),
        ("firstgen", "0002_protection"),
        ("agreements", "0015_adopted_countersign_claim"),
        ("correspondence", "0031_mail_erasure_scope"),
        ("provisioning", "0010_community_protection"),
    ]
    operations = [migrations.RunPython(forward, reverse)]
