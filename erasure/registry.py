"""Class treatments for bounded erasure and the owner-adopted corporate retention policy.

Published policy v1.0.1 controls review clocks. Its adoption is distinct from independent
counsel review and deployment. The registry authorizes no scheduled disposal. A11's
subject, hold, custody and provider-evidence protections still apply to individual requests.
D-53 separately controls the provisional intake switch.
"""

UNDECIDED = "undecided"
ANONYMIZE = "anonymize"
RETAIN = "retain"
DESTROY_KEY = "destroy_key"  # 9kg.34: signed_documents only
MANUAL_HANDOFF = "manual_handoff"

# The subject data classes the erasure function can anonymize (erasure.catalog names each class's columns).
SUBJECT_CLASSES = (
    "application_identity",  # the application's address, key and name; the contact challenge's address
    "submissions",  # submitted answers (the versions; the adoption record itself is kept)
    "history_events",  # the data of history events
    "mail_derivatives",  # inbound and outbound mail records, approved and draft messages, questions, interpretations
    "staff_notes",  # free text staff wrote about the person: resolutions, revocations, evidence, document access
    "agreement_records",  # applicant recipients and agreement details (POL-18, the most sensitive)
    "decisions",  # qualification decision texts and rationale notes (POL-10 says erase or anonymize, 029 6.1)
    "evidence",  # evidence URLs, captured text, assessment snapshots and outputs
    "provisioning_records",  # the reserved mailbox name, setup and withdrawal recipients, evidence facts
    "invitations",  # the invitation's address key and note
    "member_on_file",  # the first-generation agreement-on-file record's address key
    "pauses",  # the free-text reason of an automation pause
    "jobs",  # the error text of the subject's pending actions
    "audit_residue",  # earlier retention audits: their free-text reason and unkeyed row digest
    "throttle_keys",  # the intake throttle bucket keyed on the address (an unkeyed digest of the email key)
    "admin_log",  # the admin log's text for the subject's application
)
OTHER_CLASSES = (
    "signed_documents",
    "provider_copies",
    "erasure_record",
    "effect_journal",
)

# What each row may say once decided, besides UNDECIDED.
ALLOWED = {
    **{name: (ANONYMIZE, RETAIN) for name in SUBJECT_CLASSES},
    "signed_documents": (RETAIN, DESTROY_KEY),  # 9kg.34: per-document key destruction
    "provider_copies": (MANUAL_HANDOFF,),
    "erasure_record": (RETAIN,),
    "effect_journal": (RETAIN,),
}

POLICY = {
    "source": "https://intentsolutions.io/data-retention/",
    "version": "1.0.1",
    "effective": "2026-11-02",
    "updated": "2026-11-07",
    "authority": "owner_adopted",
    "independent_counsel_review": "pending",
}
CLOCKS = {
    "R1": {"closed_selection_months": 12, "open_inactivity_review_days": 90},
    "R2": {"unused_or_incomplete_days": 90},
    "R3": {
        "relationship_end_months": 12,
        "executed_instrument_end_years": 7,
        "necessity_review_months": 12,
        "ordinary_assessment_review_months": 12,
        "unsigned_draft_end_days": 90,
    },
    "R4": {
        "internal_acknowledgment_business_days": 3,
        "public_acknowledgment_business_days": 5,
        "substantive_response_calendar_days": 28,
        "shorter_applicable_deadline_controls": True,
    },
    "preservation": {"hold_review_days": 90, "incident_resolution_months": 24},
    "historical_lookup": {
        "retire_after_purpose_satisfied_days": 30,
        "check_holds_provider_work_and_backup_coverage": True,
    },
    "correspondence": {
        "routine_closure_or_support_resolution_months": 12,
        "abandoned_unsent_draft_days": 30,
    },
    "accountability": {
        "request_final_disposition_months": 24,
        "suppression_through_affected_recoverable_copies_and_outstanding_provider_work": True,
    },
    "recovery": {
        "routine_backup_target_days": 90,
        "actual_coverage_requires_verification": True,
    },
}
PERSON_CLOCK = (
    "R1: 12 calendar months after the later of disposition and substantive selection activity without "
    "an executed relationship. R2: 90 days after the final unused invitation or incomplete challenge "
    "ends without a substantive application. R3: ordinary relationship records through relationship "
    "end plus 12 calendar months; executed instruments have separate scope. R4: response to requests "
    "within the corporate acknowledgment and response deadlines; neither receipt nor due date authorizes disposal."
)
RECORD_LIFE = (
    "Request evidence normally 24 calendar months following closure. Keep minimal suppression evidence "
    "while any affected recoverable copy exists. Actual backup coverage, linkage, holds and lawful "
    "obligations govern release; no automatic purge."
)
# D-53 (2026-10-29): the owner launches wave 1 before counsel answers, accepting the risk; the lock is cleared with the
# release that adds the real wording. Intake stays withheld until the owner approves that wording (applications.notices).
PROVISIONAL = False

CATEGORY_RETENTION = {
    "mail_derivatives": "Routine correspondence: 12 calendar months from case or relationship closure or "
    "support resolution. Unsent superseded drafts: 30 days after abandonment. Preserve shared records "
    "for review; decision, contractual and incident material follows its own category.",
    "agreement_records": "Unsigned drafts: 90 days after effective cancellation, expiry or supersession. "
    "Review partial signatures. Executed instruments follow their own seven-year rule.",
    "evidence": "Evidence relied on follows its decision. Superseded raw captures: within 90 days of "
    "ceasing to be needed. Onboarding collection supplies no training or public reuse permission.",
}
REGISTRY = {
    **{
        name: {
            "treatment": ANONYMIZE,
            "retention": CATEGORY_RETENTION.get(name, PERSON_CLOCK),
        }
        for name in SUBJECT_CLASSES
    },
    "throttle_keys": {
        "treatment": ANONYMIZE,
        "retention": "one throttle window, swept hourly; or with the person's clock",
    },
    # An instrument-specific end and any surviving obligations require separate evidence.
    "signed_documents": {
        "treatment": RETAIN,
        "retention": "Executed instrument: term plus seven calendar years from documented final end or expiry; "
        "annual review of any scoped extension. Partly signed: review obligations.",
    },
    "provider_copies": {
        "treatment": MANUAL_HANDOFF,
        "retention": "Follow the underlying category and request-response deadlines. Record and reconcile "
        "remaining provider copies separately; a response deadline does not prove deletion.",
    },
    "erasure_record": {"treatment": RETAIN, "retention": RECORD_LIFE},
    "effect_journal": {
        "treatment": RETAIN,
        "retention": "Maintain recovery and replay coverage throughout "
        "the affected backup horizon. Keep only necessary suppression information and resolve "
        "outstanding effects before any separately authorized disposition.",
    },
}

# The classes whose rows are found only through the subject's real email key. Once `application_identity` replaces the
# key with a tombstone, these rows can never be found again, so anonymizing the identity while retaining any of them
# would strand them (PR #99 data review).
KEY_SELECTED_CLASSES = (
    "invitations",
    "member_on_file",
    "mail_derivatives",
    "throttle_keys",
)


def current() -> dict:
    """The registry in force: this module's REGISTRY (tests replace it with a decided synthetic copy)."""
    return REGISTRY


def intake_locked() -> bool:
    """9kg.84: whether real intake is refused here: the values are provisional and the environment is live."""
    from django.conf import settings

    from config.guards import LIVE_ENVIRONMENTS

    return PROVISIONAL and settings.CATALYST_ENV in LIVE_ENVIRONMENTS


def problems(registry: dict | None = None) -> list[str]:
    """Every row and value that blocks an erasure or a real backup: an undecided value, a missing or unknown row, or
    a treatment the mechanism does not support. Codes only."""
    registry = current() if registry is None else registry
    found = []
    for name in (*SUBJECT_CLASSES, *OTHER_CLASSES):
        row = registry.get(name)
        if not isinstance(row, dict):
            found.append(f"{name}:missing")
            continue
        treatment, retention = (
            row.get("treatment", UNDECIDED),
            row.get("retention", UNDECIDED),
        )
        if treatment == UNDECIDED:
            found.append(f"{name}.treatment:undecided")
        elif treatment not in ALLOWED[name]:
            found.append(f"{name}.treatment:unsupported")
        if (
            retention == UNDECIDED
            or not isinstance(retention, str)
            or not retention.strip()
        ):
            found.append(f"{name}.retention:undecided")
    found += [f"{name}:unknown" for name in sorted(set(registry) - set(ALLOWED))]
    identity = (registry.get("application_identity") or {}).get("treatment")
    if identity == ANONYMIZE and any(
        (registry.get(n) or {}).get("treatment") == RETAIN for n in KEY_SELECTED_CLASSES
    ):
        found.append("application_identity:retains_key_selected_classes")
    return found


def anonymized_classes(registry: dict | None = None) -> list[str]:
    """The subject classes a decided registry anonymizes, in the catalog's order."""
    registry = current() if registry is None else registry
    return [
        name for name in SUBJECT_CLASSES if registry[name]["treatment"] == ANONYMIZE
    ]
