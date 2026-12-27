"""Record keys and count-only categories in the sealed V2 case register."""

TABLES = {
    "onboarding_case": "id",
    "case_event": "id",
    "intake_request": "id",
    "intake_revision": "id",
    "applicant_credential": "id",
    "agreement": "id",
    "legacy_agreement_import": "agreement_id",
    "agreement_details": "id",
    "ua_details_capture": "envelope_id",
    "outbound_message": "id",
    "inbound_message": "id",
    "applicant_message": "id",
    "mailbox_cursor": "folder",
    "review_run": "id",
    "review_evidence": "id",
    "review_question": "id",
    "review_draft": "id",
    "crm_projection": "case_id",
    "crm_review_item": "id",
    "case_release": "id",
    "mailbox_account": "id",
}
# Count-only records (035 section 2.9).
COUNTED = ("job", "intake_rate_event")
