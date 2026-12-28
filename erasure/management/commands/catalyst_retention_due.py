"""Retention-login-only review of current evidence under the adopted retention policy.

--as-of evaluates the available evidence at that UTC instant. This is a restricted
operational report, not a historical database reconstruction or authority to erase.
"""

import calendar
import json
from datetime import date, datetime, time, timedelta, timezone

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config import runtime
from erasure import registry, service


# Only committed case-specific business events can start or extend these clocks.
# A generic update, repeat application, replay or provider retry is insufficient.
CASES = """
SELECT a.public_ref, a.stage, a.contact_verified_at,
       (SELECT max(e.occurred_at) FROM applications_applicationevent e
        WHERE e.application_id=a.id AND e.actor_ref <> 'catalyst_post_restore'
          AND e.data->>'to'=a.stage AND e.kind=
        CASE a.stage WHEN 'closed' THEN 'application_closed' WHEN 'withdrawn' THEN 'application_withdrawn'
                     WHEN 'declined' THEN 'qualification_decline' END) AS terminal_at,
       greatest(f.adopted_at, (SELECT max(e.occurred_at) FROM applications_applicationevent e
           WHERE e.application_id=a.id AND e.actor_ref <> 'catalyst_post_restore'
           AND e.kind IN ('question_authored','question_approved','question_outcomes_confirmed',
                          'assessment_ready_for_decision','qualification_hold','qualification_decline','qualification_admit')),
          (SELECT v.received_at FROM applications_submissionversion v WHERE v.application_id=a.id
           AND v.version_number=1 AND (v.submitted_fields - ARRAY['name','email']) <> '{}'::jsonb)) AS selection_at,
       EXISTS (SELECT 1 FROM applications_submissionversion v WHERE v.application_id=a.id
               AND (v.submitted_fields - ARRAY['name','email']) <> '{}'::jsonb) AS has_submission,
       greatest(f.challenge_end, (SELECT max(least(i.expires_at,i.superseded_at)) FROM applications_invitation i
          WHERE i.email_key=a.email_key AND i.used_at IS NULL
            AND NOT EXISTS (SELECT 1 FROM applications_application b WHERE b.email_key=a.email_key AND b.id<>a.id))),
       f.challenge_used,
       (SELECT max(e.occurred_at) FROM applications_applicationevent e WHERE e.application_id=a.id
         AND e.data->>'to'='active' AND (e.kind='provisioning_activated'
           OR e.kind='provisioning_existing_mailbox_attached' AND NOT EXISTS (
             SELECT 1 FROM applications_applicationevent d WHERE d.application_id=a.id AND d.id > e.id
               AND d.kind='provisioning_existing_mailbox_detached'))) AS activated_at,
       EXISTS (SELECT 1 FROM applications_memberagreementonfile m WHERE m.email_key=a.email_key
               AND m.completion_verified AND m.superseded_at IS NULL) AS historical_agreement,
       EXISTS (SELECT 1 FROM firstgen_importedcase c WHERE c.application_id=a.id) AS imported,
       f.linked_mail, f.pause_at, f.protective_item_at, f.legal_hold_signal,
       EXISTS (SELECT 1 FROM applications_application other WHERE other.email_key=a.email_key AND other.id<>a.id)
FROM applications_application a JOIN catalyst_retention_review_facts f ON f.public_ref=a.public_ref
WHERE a.email_key NOT LIKE 'erased:%' ORDER BY a.public_ref
"""
# An invitation issuer may supersede a token early. Retain the final end of the
# whole invitation series, without extending it to scheduled expiry after revocation.
INVITATIONS = """
SELECT (array_agg(i.public_id ORDER BY i.issued_at DESC,i.id DESC))[1],
       max(least(i.expires_at,i.superseded_at)),
       EXISTS (SELECT 1 FROM applications_memberagreementonfile m WHERE m.email_key=i.email_key
               AND m.completion_verified AND m.superseded_at IS NULL)
FROM applications_invitation i WHERE i.email_key NOT LIKE 'erased:%%'
AND NOT EXISTS (SELECT 1 FROM applications_application a WHERE a.email_key=i.email_key OR a.id=i.application_id)
GROUP BY i.email_key HAVING bool_and(i.used_at IS NULL) ORDER BY 1
"""
INSTRUMENTS = """
SELECT a.public_ref, i.public_id, i.signing_status, i.issue_status, i.envelope_id <> '',
       EXISTS (SELECT 1 FROM agreements_providerobservation o
               WHERE o.instance_id=i.id AND o.source='read' AND o.identity_match AND o.recipients_match
               AND o.recipients @> '[{"signing_status":"SIGNED"}]'::jsonb),
       EXISTS (SELECT 1 FROM agreements_providerobservation o WHERE o.instance_id=i.id AND o.source='read'
               AND o.identity_match AND o.recipients_match AND o.recipients <> '[]'::jsonb
               AND (o.envelope_status='CANCELLED' OR o.recipients @> '[{"expired":true}]'::jsonb)
               AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(o.recipients) r
                   WHERE coalesce(r->>'signing_status','') <> 'NOT_SIGNED')),
       least(i.replaced_at,(SELECT min(e.occurred_at) FROM applications_applicationevent e
          WHERE e.application_id=a.id AND e.data->>'instance'=i.public_id::text
            AND e.actor_ref <> 'catalyst_post_restore'
            AND ((e.kind='agreement_cancel_requested' AND e.data->>'result'='cancelled')
              OR (e.kind='agreement_cancel' AND e.data->>'result'='cancelled')
              OR (e.kind='agreement_closed_on_request' AND e.data->>'draft_left'='false')))) AS end_at,
       EXISTS (SELECT 1 FROM agreements_envelopeattempt t WHERE t.instance_id=i.id
          AND t.step='create' AND t.outcome NOT IN ('not_sent','rejected')) AS possibly_sent
FROM agreements_agreementinstance i JOIN applications_application a ON a.id=i.application_id
ORDER BY i.public_id
"""


def calendar_months(instant, months):
    """Preserve UTC time of day and clip a missing day to the target month's end."""
    year, month = divmod(instant.year * 12 + instant.month - 1 + months, 12)
    month += 1
    return instant.replace(
        year=year,
        month=month,
        day=min(instant.day, calendar.monthrange(year, month)[1]),
    )


def due(conn, now: datetime) -> dict:
    intervals = registry.CLOCKS
    records = []
    counts = {"R1": 0, "R2": 0, "R3_not_computable": 0, "open": 0}
    candidates = {"R1": [], "R2": []}
    restore_hold = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM catalyst_retention_review_facts WHERE public_ref IS NULL)"
    ).fetchone()[0]

    def add(ref, rule, reason, at=None, *, days=None, months=None, held=False):
        deadline = None
        status = "trigger_unresolved"
        if at is not None:
            at = at.astimezone(timezone.utc)
            deadline = (
                calendar_months(at, months)
                if months is not None
                else at + timedelta(days=days)
            )
            status = "due_for_review" if deadline <= now else "not_due"
        if held or restore_hold:
            status = "held_for_review"
        records.append(
            {
                "reference": str(ref),
                "rule": rule,
                "basis": reason,
                "status": status,
                "trigger_at": at.isoformat() if at is not None else None,
                "review_at": deadline.isoformat() if deadline is not None else None,
            }
        )
        if rule in candidates and status == "due_for_review":
            candidates[rule].append(str(ref))
            counts[rule] += 1

    instruments = {}
    for case, *instrument in conn.execute(INSTRUMENTS):
        instruments.setdefault(case, []).append(instrument)
    for (
        case,
        stage,
        verified,
        terminal,
        activity,
        submission,
        challenge_end,
        challenge_used,
        activated,
        on_file,
        imported,
        linked_mail,
        pause_at,
        protective_at,
        legal_hold,
        shared_identity,
    ) in conn.execute(CASES):
        held = pause_at is not None or protective_at is not None
        if linked_mail:
            add(
                case,
                "correspondence",
                "shared_or_third_party_scope_requires_review",
                held=True,
            )
        if pause_at:
            add(case, "automation_pause", "authorized_resumption_required", held=True)
        if protective_at:
            add(
                case,
                "preservation" if legal_hold else "protective_item",
                "hold_authority_scope_and_last_review_unrecorded"
                if legal_hold
                else "protective_item_requires_review",
                held=True,
            )
        relationship = activated is not None or (on_file and not shared_identity)
        instrument_only = False
        ambiguous_execution = False
        for (
            ref,
            signing,
            issue,
            envelope,
            signed,
            unsigned_read,
            end_at,
            possibly_sent,
        ) in instruments.pop(case, []):
            if signing == "signing_complete_verified":
                instrument_only = True
                add(
                    ref,
                    "R3_executed",
                    "documented_instrument_end_or_expiry_missing",
                    held=held,
                )
            elif signed or signing in {"partially_signed", "signing_complete_observed"}:
                ambiguous_execution = True
                add(
                    ref, "R3_partial", "signature_obligations_require_review", held=True
                )
            elif end_at is not None and (
                unsigned_read or not envelope and not possibly_sent
            ):
                add(
                    ref,
                    "R3_unsigned",
                    "unsigned_instrument_end",
                    end_at,
                    days=intervals["R3"]["unsigned_draft_end_days"],
                    held=held,
                )
            else:
                ambiguous_execution |= (
                    bool(envelope)
                    or possibly_sent
                    or issue
                    in {
                        "create_uncertain",
                        "distribute_uncertain",
                        "cancel_uncertain",
                    }
                )
                add(ref, "R3_unsigned", "end_or_unsigned_status_unproved", held=held)
        if on_file:
            add(
                case,
                "R3_historical_agreement",
                "historical_agreement_identity_requires_review"
                if shared_identity
                else "documented_instrument_end_or_expiry_missing",
                held=held or shared_identity,
            )
        if relationship:
            counts["R3_not_computable"] += 1
            add(
                case,
                "R3_relationship",
                "documented_relationship_end_missing",
                held=held,
            )
            if activated is not None:
                add(
                    case,
                    "R3_assessment_review",
                    "onboarding_completed_ordinary_assessment_material",
                    activated,
                    months=intervals["R3"]["ordinary_assessment_review_months"],
                    held=held,
                )
            if stage == "active":
                add(
                    case,
                    "R3_annual",
                    "first_annual_review_from_activation_latest_review_unrecorded",
                    activated,
                    months=intervals["R3"]["necessity_review_months"],
                    held=held,
                )
        elif (
            instrument_only
            or ambiguous_execution
            or imported
            or shared_identity
            and on_file
            or stage == "active"
        ):
            add(
                case,
                "selection",
                "relationship_or_historical_scope_requires_review",
                held=True,
            )
        elif (
            stage in {"submitted", "closed"}
            and verified is None
            and not submission
            and not challenge_used
            and activity is None
        ):
            add(
                case,
                "R2",
                "incomplete_verification_final_challenge_end",
                challenge_end,
                days=intervals["R2"]["unused_or_incomplete_days"],
                held=held,
            )
        elif stage in {"withdrawn", "declined", "closed"}:
            later = (
                max(terminal, activity or terminal) if terminal is not None else None
            )
            add(
                case,
                "R1",
                "later_of_final_disposition_and_substantive_selection",
                later,
                months=intervals["R1"]["closed_selection_months"],
                held=held,
            )
        else:
            counts["open"] += 1
            add(
                case,
                "open_application",
                "substantive_selection_activity",
                activity,
                days=intervals["R1"]["open_inactivity_review_days"],
                held=held,
            )
    # Instruments survive local anonymization. Preserve their own opaque scope
    # without reintroducing the erased applicant's identity or a person-wide clock.
    for retained in instruments.values():
        for ref, signing, *_ in retained:
            add(
                ref,
                "R3_executed"
                if signing == "signing_complete_verified"
                else "R3_retained_instrument",
                "instrument_survives_local_erasure_review_end_obligations_and_holds",
                held=True,
            )
    for ref, end_at, historical in conn.execute(INVITATIONS):
        add(
            ref,
            "R2",
            "unused_invitation_final_end"
            if not historical
            else "historical_relationship_requires_review",
            end_at,
            days=intervals["R2"]["unused_or_incomplete_days"],
            held=historical,
        )
    return {
        "as_of": now.isoformat(),
        "policy": registry.POLICY,
        "provisional": False,
        "activation": "read_only_review",
        "intake_locked": registry.intake_locked(),
        "clocks": intervals,
        "enforcement": "no_automatic_disposal",
        "destructive_authority": "case_specific_approval_and_separate_activation_required",
        "production_activation": "not_verified_by_this_report",
        "coverage": "available_current_local_records_and_verified_triggers",
        "due": candidates,
        "counts": counts,
        "records": records,
        "restore_hold": restore_hold,
        "outside_case_report": [
            "post_erasure_orphan_and_shared_correspondence",
            "post_erasure_provider_handoffs",
            "suppression_journal_and_backup_inventory",
            "off_system_request_receipts",
            "off_system_holds_and_releases",
        ],
        "not_computable": {
            "R3": "documented_relationship_and_instrument_end_or_expiry_missing",
            "R4": "authoritative_request_receipt_business_calendar_and_shorter_legal_deadline_not_recorded",
        },
    }


class Command(BaseCommand):
    help = "Report record-level retention review dates and missing evidence (retention login, read-only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--as-of",
            type=date.fromisoformat,
            default=None,
            help="evaluate the clocks at the start of this UTC day (default: now)",
        )

    def handle(self, *args, as_of, **options):
        if runtime.process_kind() in runtime.ENFORCED_KINDS:
            raise CommandError("refused (not_a_management_process)")
        if registry.problems():
            raise CommandError(
                "refused (registry_undecided): there is no clock to apply"
            )
        now = (
            datetime.combine(as_of, time(), timezone.utc)
            if as_of
            else datetime.now(timezone.utc)
        )
        db = settings.DATABASES["default"]
        try:
            with psycopg.connect(
                host=db["HOST"],
                port=db.get("PORT") or "5432",
                dbname=db["NAME"],
                user=db["USER"],
                password=db["PASSWORD"],
            ) as conn:
                conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
                conn.read_only = True  # before the first statement opens a transaction
                service._role_check(conn)
                found = due(conn, now)
        except service.Refused as exc:
            raise CommandError(f"refused ({exc.code})") from None
        except (
            psycopg.Error
        ) as exc:  # the class and code only: a detail can quote a row
            raise CommandError(
                f"refused (database_error {type(exc).__name__})"
            ) from None
        self.stdout.write(json.dumps(found, sort_keys=True))
