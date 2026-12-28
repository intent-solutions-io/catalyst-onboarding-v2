"""TEMPORARY (catalyst-v2-bbl.23.2): the one-time reconciliation of people who already hold a company mailbox.

`catalyst_holder_reconcile` turns a verified private work list into ordinary V2 records, so that ordinary automation
finishes each case. It is a finite migration, never an onboarding route, and is removed after the initiative with
this module and its tests. No assessment, questionnaire or screening is performed for these people.

Steps: `record` (a named recorder: the case, its pause and the held mailbox record), `confirm` (a different named
verifier: the record, the agreements on file and the admission) and `start` (the pause is lifted). Every entry is
checked before the first journaled write; a dry run runs inside a rolled-back transaction that journals nothing.
Nothing here writes at the mail host or the signing service: both are only read. No output carries a name, an
address, a mailbox name, an envelope id or a case reference.

The mail host is read before an entry's transaction and, inside it, again by the record and confirm functions of
`holders`. A host failure there rolls the entry back and can leave a restrictive "prepare" entry in the journal.
No personal name belongs in the evidence reference or a version label.
"""

import hashlib
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.db.models import Q
from django.db.models.functions import Now

from agreements import provider
from applications import members
from applications.identity import collision_key, email_key, lock_recipient
from applications.models import (
    TERMINAL_STAGES,
    Application,
    ApplicationEvent,
    ContactChallenge,
    Invitation,
    MemberAgreementOnFile,
    Stage,
    SubmissionVersion,
    VersionAdoption,
)
from assessments import decisions
from assessments.models import QualificationDecision
from correspondence import staff_actions
from correspondence.messages import verified_address
from correspondence.models import InboundMessage
from correspondence.ownership import contact_claims
from correspondence.staff_items import holding_items
from firstgen import adoption
from workflow import journal, onboarding_guard
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_receipts import _unique_fields

from . import auto_release, core, holders, naming, services

RECORD, CONFIRM, START = "record", "confirm", "start"
STEPS = (RECORD, CONFIRM, START)
EVENT = holders.RECONCILED
ORIGIN = "holder_record"
ADMISSION = "existing_holder"
# The reason on the record and its confirmation (`holders` compares it). Short, so that no mailbox name is a word of it.
REASON = "Historical reconciliation"
PAUSE_REASON = "Historical holder reconciliation: start only through it."
ADMISSION_REASON = (
    "Existing holder verified from recorded evidence; no assessment was performed."
)
START_NOTE = "Historical holder reconciliation: started."
ENVELOPES = ("nda", "user_agreement")
# Where the event keeps each envelope id: the names `firstgen.adoption` uses, so one search covers both.
EVENT_KEYS = {"nda": "nda_envelope_id", "user_agreement": "ua_envelope_id"}

NEW_KEYS = frozenset(
    {
        "display_name",
        "email",
        "contact_evidence",
        "mailbox_local_part",
        "mailbox_evidence_kind",
        "mailbox_evidence_ref",
        "nda_version",
        "nda_envelope_id",
        "user_agreement_version",
        "user_agreement_envelope_id",
        "verified_by",
        "erasure_checked",
        "checked_cases",
    }
)
EXISTING_KEYS = frozenset(
    {
        "application_ref",
        "email",
        "mailbox_local_part",
        "mailbox_evidence_kind",
        "mailbox_evidence_ref",
        "verified_by",
        "erasure_checked",
    }
)


class Refused(Exception):
    """The message is a code, never a value from the input."""


class _DryRun(Exception):
    pass


@dataclass
class Entry:
    new: bool
    email: str
    local: str
    kind: str
    ref: str
    verified_by: str
    name: str = ""
    contact_evidence: str = ""
    envelopes: dict = field(default_factory=dict)  # agreement key: envelope id
    covers: dict = field(default_factory=dict)  # agreement key: version label
    application_ref: str = ""
    checked: tuple = ()

    @property
    def group(self) -> str:
        if not self.new:
            return "existing_case"
        if set(self.covers) == set(ENVELOPES):
            return "both"
        return "ua_only" if self.covers else "none"


# --- the file -----------------------------------------------------------------------------------------------------


def read_document(raw: str) -> list:
    try:
        document = json.loads(raw, object_pairs_hook=_unique_fields)
    except ValueError:
        raise Refused("input_invalid") from None
    if (
        not isinstance(document, dict)
        or set(document) != {"people"}
        or not isinstance(document["people"], list)
        or not document["people"]
        or not all(
            isinstance(e, dict) and set(e) in (NEW_KEYS, EXISTING_KEYS)
            for e in document["people"]
        )
    ):
        raise Refused("input_invalid")
    return document["people"]


def _folded(value) -> str:
    return " ".join(value.split()).casefold() if isinstance(value, str) else ""


def _key(value) -> str:
    try:
        return collision_key(value)
    except ValueError, TypeError, AttributeError:
        return ""  # refused per entry as `field_invalid`


def refuse_duplicates(people: list) -> None:
    seen = set()
    for e in people:
        values = [
            ("email", _key(e.get("email"))),
            ("local", _folded(e.get("mailbox_local_part"))),
            ("name", _folded(e.get("display_name"))),
            ("case", _folded(e.get("application_ref"))),
        ]
        values += [("envelope", _folded(e.get(f"{k}_envelope_id"))) for k in ENVELOPES]
        for value in values:
            if value[1] and value in seen:
                raise Refused("duplicate_in_file")
            seen.add(value)


def parse(raw: dict) -> Entry:
    """The field rules. Anything else is `field_invalid`; an NDA without a User Agreement needs its own decision."""
    new = set(raw) == NEW_KEYS
    text = [k for k in raw if k not in ("erasure_checked", "checked_cases")]
    optional = {f"{k}_{what}" for k in ENVELOPES for what in ("version", "envelope_id")}
    for k in text:
        if raw[k] is None and k in optional:
            continue
        if not isinstance(raw[k], str) or not raw[k].strip():
            raise Refused("field_invalid")
    local = raw["mailbox_local_part"].strip().lower()
    if (
        raw["erasure_checked"] is not True
        or not naming.SAFE.fullmatch(local)
        or ".." in local
        or raw["mailbox_evidence_kind"] not in holders.ATTESTED
    ):
        raise Refused("field_invalid")
    try:
        email_key(raw["email"])
        ref = members.check_label(raw["mailbox_evidence_ref"])
    except ValueError, members.Refused:
        raise Refused("field_invalid") from None
    if holders._names_address(ref, local):
        raise Refused("field_invalid")
    entry = Entry(
        new=new,
        email=raw["email"].strip(),
        local=local,
        kind=raw["mailbox_evidence_kind"],
        ref=ref,
        verified_by=raw["verified_by"].strip(),
    )
    if not new:
        try:
            entry.application_ref = str(uuid.UUID(raw["application_ref"].strip()))
        except ValueError:
            raise Refused("field_invalid") from None
        return entry
    entry.name = " ".join(raw["display_name"].split())
    entry.contact_evidence = raw["contact_evidence"]
    checked = raw["checked_cases"]
    if (
        len(entry.name) > 200
        or entry.contact_evidence not in ("signed_envelope", "company_mailbox")
        or not isinstance(checked, list)
    ):
        raise Refused("field_invalid")
    try:
        entry.checked = tuple(str(uuid.UUID(c)) for c in checked)
        for key in ENVELOPES:
            version, envelope = raw[f"{key}_version"], raw[f"{key}_envelope_id"]
            if (version is None) != (envelope is None):
                raise Refused("field_invalid")
            if version is not None:
                entry.covers[key] = members.check_label(version)
                entry.envelopes[key] = envelope.strip()
    except ValueError, TypeError, AttributeError, members.Refused:
        raise Refused("field_invalid") from None
    if "nda" in entry.covers and "user_agreement" not in entry.covers:
        raise Refused("nda_only_needs_decision")
    return entry


# --- evidence the code checks -------------------------------------------------------------------------------------


def _mailbox(entry) -> str:
    return f"{entry.local}@{settings.CATALYST_PROVISIONING_DOMAIN}"


def _contact_rules(entry) -> None:
    contact, mailbox = email_key(entry.email), _mailbox(entry)
    if entry.contact_evidence == "company_mailbox":
        if contact != mailbox:
            raise Refused("contact_evidence_failed")
    elif (
        contact.rpartition("@")[2]
        == settings.CATALYST_PROVISIONING_DOMAIN.strip().lower()
        and contact != mailbox
    ):
        raise Refused("contact_evidence_failed")
    if holders._system_address(contact):
        raise Refused("contact_evidence_failed")


def check_envelopes(entry) -> None:
    """Outside any transaction. Each envelope is complete and signed by the contact or the mailbox address; which
    agreement it is remains the verifier's attestation."""
    contact, mailbox = email_key(entry.email), _mailbox(entry)
    signers = set()
    for envelope_id in entry.envelopes.values():
        try:
            found = provider.read(envelope_id)
        except provider.ProviderError:
            raise Refused("envelope_not_proven") from None
        signed = {
            r.email.strip().lower()
            for r in found.recipients
            if r.signing_status == "SIGNED"
        }
        if found.status != "COMPLETED" or not signed & {contact, mailbox}:
            raise Refused("envelope_not_proven")
        signers |= signed
    if entry.contact_evidence == "signed_envelope" and contact not in signers:
        raise Refused("contact_evidence_failed")


def preflight(entry) -> str:
    """Provider and host reads, outside any transaction. Returns `holders.read_host`'s answer."""
    if entry.new:
        _contact_rules(entry)
        check_envelopes(entry)
    return holders.read_host(settings.CATALYST_PROVISIONING_DOMAIN, entry.local)


def _unsettled_mail(address_key: str, application=None) -> bool:
    mine = Q(from_normalized=address_key)
    if application is not None:
        mine |= Q(application=application) | Q(
            approved_message__application=application
        )
    return (
        InboundMessage.objects.filter(
            mine, status__in=("received", "awaiting_processing", "exception")
        )
        .exclude(classification__in=("own_copy", "automatic"))
        .exists()
    )


def _envelope_claims(entry, application) -> None:
    adoption._lock_envelopes(*entry.envelopes.values())
    for envelope_id in entry.envelopes.values():
        events = ApplicationEvent.objects.filter(
            kind__in=(adoption.EVENT, EVENT)
        ).filter(
            Q(data__ua_envelope_id=envelope_id) | Q(data__nda_envelope_id=envelope_id)
        )
        if application is not None:
            events = events.exclude(application=application)
        imported = adoption._records(envelope_id).filter(application__isnull=False)
        if adoption._native_claim(envelope_id) or events.exists() or imported.exists():
            raise Refused("envelope_already_claimed")


def _on_file_conflicts(entry) -> None:
    contact, mailbox = email_key(entry.email), _mailbox(entry)
    for row in MemberAgreementOnFile.objects.filter(email_key=contact):
        if row.superseded_at is not None or row.covers != entry.covers:
            raise Refused("on_file_record_conflicts")
    if (
        mailbox != contact
        and MemberAgreementOnFile.objects.filter(email_key=mailbox).exists()
    ):
        raise Refused("on_file_record_conflicts")


def _name_matches(entry, application=None) -> None:
    same = Application.objects.filter(display_name__iexact=entry.name).exclude(
        public_ref__in=entry.checked
    )
    if application is not None:
        same = same.exclude(pk=application.pk)
    if same.exists():
        raise Refused("name_matches_case")


def _claims_new(entry) -> None:
    contact, mailbox = email_key(entry.email), _mailbox(entry)
    for address in sorted({contact, mailbox}):
        lock_recipient(address)
    owners, _ = contact_claims()
    if (
        owners.get(collision_key(contact))
        or Invitation.objects.filter(email_key=contact).exists()
        or Application.objects.filter(email_key=mailbox).exists()
    ):
        raise Refused("address_already_known")
    _envelope_claims(entry, None)
    _on_file_conflicts(entry)
    _name_matches(entry)
    if _unsettled_mail(contact):
        raise Refused("unsettled_mail")


# --- the record as it stands --------------------------------------------------------------------------------------


def find(entry):
    """The case this command made or was given for the entry, or None."""
    if not entry.new:
        application = Application.objects.filter(
            public_ref=entry.application_ref
        ).first()
        if application is None:
            raise Refused("case_not_found")
        return application
    event = (
        ApplicationEvent.objects.filter(
            kind=EVENT, application__email_key=email_key(entry.email)
        )
        .select_related("application")
        .order_by("-id")
        .first()
    )
    return event.application if event else None


def compare(entry, application) -> holders.State:
    """The record's state, or `changed_since_recorded` when the file no longer says what the record says."""
    current = holders.state(application)
    reservation = current.reservation
    data = current.event.data if current.event else {}
    if current.name == "held" and "evidence_kind" not in data:
        raise Refused(current.code)  # a hold that carries no evidence: its own code
    same = (
        reservation is not None
        and reservation.local_part == entry.local
        and reservation.domain == settings.CATALYST_PROVISIONING_DOMAIN
        and data.get("evidence_kind") == entry.kind
        and data.get("evidence_ref") == entry.ref
    )
    if same and entry.new:
        made = application.events.filter(kind=EVENT).order_by("-id").first().data
        same = application.display_name == entry.name and all(
            made.get(EVENT_KEYS[key], "") == entry.envelopes.get(key, "")
            for key in ENVELOPES
        )
        if same and application.stage != Stage.CONTACT_VERIFIED:
            same = members.covers(application) == entry.covers
    if not same:
        raise Refused("changed_since_recorded")
    return current


def _alive(application) -> None:
    if application.stage in TERMINAL_STAGES:
        raise Refused("case_ended")


def _identity(entry, application) -> None:
    address = verified_address(application)
    if address is None or email_key(address) != email_key(entry.email):
        raise Refused("case_identity_mismatch")


def _paused(application):
    return AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).first()


# --- the steps ----------------------------------------------------------------------------------------------------


def _hold_free(application, entry, seen) -> None:
    code, _ = holders._conflict(
        application, entry.local, settings.CATALYST_PROVISIONING_DOMAIN, seen
    )
    if code:
        raise Refused(code)


def _record_mailbox(application, entry, user) -> None:
    outcome = holders.record_existing_mailbox(
        application.pk, user, entry.local, entry.kind, entry.ref, REASON
    )
    if outcome != holders.PREFIX + "needs_confirmation":
        raise Refused(outcome)


def _new_case(entry, user, verifier, approval_ref, seen):
    _claims_new(entry)
    contact = email_key(entry.email)
    application = Application.objects.create(
        email=entry.email,
        email_key=contact,
        display_name=entry.name,
        stage=Stage.CONTACT_VERIFIED,
        contact_verified_at=Now(),
        next_version_number=2,
    )
    application.refresh_from_db()
    version = SubmissionVersion.objects.create(
        application=application,
        version_number=1,
        origin=ORIGIN,
        submitted_fields={"name": entry.name, "email": entry.email},
    )
    challenge = ContactChallenge.objects.create(
        application=application,
        email_at_issue=entry.email,
        used_at=Now(),
        expires_at=Now() + timedelta(minutes=1),
    )
    VersionAdoption.objects.create(
        application=application, submission_version=version, via_challenge=challenge
    )
    core.record(
        application,
        EVENT,
        {
            "approval_ref": approval_ref,
            "contact_evidence": entry.contact_evidence,
            "mailbox_evidence_kind": entry.kind,
            "verifier": services.actor(verifier),
            "covers": entry.covers,
            **{EVENT_KEYS[key]: entry.envelopes.get(key, "") for key in ENVELOPES},
        },
        services.actor(user),
        actor_type="staff",
    )
    _hold_free(application, entry, seen)  # before anything journals
    staff_actions.pause(application.pk, user, PAUSE_REASON)
    _record_mailbox(application, entry, user)
    return application


def record(entry, user, verifier, approval_ref, seen) -> tuple[str, list, object]:
    """Inside the entry's transaction. Returns (outcome, flags, the case)."""
    application = find(entry)
    if entry.new:
        if application is not None:
            _alive(application)
            compare(entry, application)
            return "unchanged", [], application
        application = _new_case(entry, user, verifier, approval_ref, seen)
        return "recorded", ["paused_now"], application
    application, _ = core.lock(application.pk)
    _alive(application)
    if holders.state(application).name != "unmarked":
        _identity(entry, application)
        compare(entry, application)
        return "unchanged", [], application
    if application.events.filter(kind=holders.CLEARED).exists():
        # A person decided this is not their mailbox: a rerun of the file never undoes that.
        raise Refused("changed_since_recorded")
    holders._eligible(application)
    _identity(entry, application)
    if _unsettled_mail(application.email_key, application):
        raise Refused("unsettled_mail")
    _hold_free(application, entry, seen)
    flags = []
    if _paused(application) is None:
        staff_actions.pause(application.pk, user, PAUSE_REASON)
        flags.append("paused_now")
    _record_mailbox(application, entry, user)
    return "recorded", flags, application


def _admit(entry, application, user, approval_ref) -> None:
    """The agreements on file and the admission of an existing holder: a recorded decision, never an assessment."""
    _envelope_claims(entry, application)
    _on_file_conflicts(entry)
    _name_matches(entry, application)
    if _unsettled_mail(application.email_key, application):
        raise Refused("unsettled_mail")
    if entry.covers:
        members.record(
            application.email, entry.covers, f"holder reconciliation user {user.pk}"
        )
    version = application.versions.get(origin=ORIGIN)
    digest = hashlib.sha256(
        json.dumps(version.submitted_fields, sort_keys=True).encode()
    ).hexdigest()
    actor = services.actor(user)
    decision = QualificationDecision.objects.create(
        application=application,
        adopted_version=version,
        outcome=QualificationDecision.Outcome.ADMIT,
        basis=QualificationDecision.Basis.HUMAN_ONLY,
        human_only_code=ADMISSION,
        human_only_reason=ADMISSION_REASON,
        reason_code=ADMISSION,
        policy_ref=f"existing-holder:{approval_ref}",
        snapshot_sha256=digest,
        decision_digest=digest,
        actor_ref=actor,
    )
    decisions._follow_on(
        application, decision, (Stage.CONTACT_VERIFIED,), ADMISSION, actor, "staff"
    )


def _as_recorded(entry, application, current, user) -> None:
    """The second person is never the recorder, and confirms what was recorded."""
    made = application.events.filter(kind=EVENT).order_by("-id").first()
    recorder = made.actor_ref if made else current.event.data.get("recorded_by")
    actor = services.actor(user)
    if recorder == actor:
        raise Refused("actor_not_permitted")
    if made and (
        made.data.get("covers"),
        made.data.get("contact_evidence"),
        made.data.get("verifier"),
    ) != (entry.covers, entry.contact_evidence, actor):
        raise Refused("changed_since_recorded")


def confirm(entry, user, approval_ref, seen) -> tuple[str, list, object]:
    application = find(entry)
    if application is None:
        raise Refused("not_recorded")
    application, _ = core.lock(application.pk)
    _alive(application)
    if holders.state(application).name == "unmarked":
        raise Refused("not_recorded")
    if not entry.new:
        _identity(entry, application)
    current = compare(entry, application)
    _as_recorded(entry, application, current, user)
    changed = False
    if current.code == holders.PREFIX + "needs_confirmation":
        _hold_free(application, entry, seen)
        outcome = holders.confirm_existing_mailbox(application.pk, user, REASON)
        if outcome != "recorded":
            raise Refused(outcome)
        changed = True
    elif current.name == "held":
        raise Refused(current.code)
    application.refresh_from_db()
    if entry.new and application.stage == Stage.CONTACT_VERIFIED:
        _admit(entry, application, user, approval_ref)
        changed = True
    return "confirmed" if changed else "unchanged", [], application


def start(entry, user) -> tuple[str, list, object]:
    application = find(entry)
    if application is None:
        raise Refused("not_recorded")
    application, _ = core.lock(application.pk)
    _alive(application)
    if holders.state(application).name == "unmarked":
        raise Refused("not_recorded")
    current = compare(entry, application)
    if current.name == "attached":
        return "unchanged", [], application
    if current.code == holders.PREFIX + "needs_confirmation" or (
        entry.new and application.stage == Stage.CONTACT_VERIFIED
    ):
        raise Refused("not_confirmed")
    if current.name != "verified":
        raise Refused(current.code)
    pause = _paused(application)
    if pause is None:
        return "unchanged", [], application
    if pause.reason != PAUSE_REASON:
        raise Refused("paused_by_someone_else")
    if _unsettled_mail(application.email_key, application):
        raise Refused("unsettled_mail")
    if holding_items(application).exclude(reason_code=auto_release.ITEM).exists():
        raise Refused("case_has_open_item")
    staff_actions.resume(application.pk, user, START_NOTE)
    held = PendingAction.objects.filter(
        kind="issue_nda",
        subject_id=application.public_ref,
        status=PendingAction.Status.HELD,
    )
    return "started", ["admission_held"] if held.exists() else [], application


# --- the run ------------------------------------------------------------------------------------------------------


def _grants(step, user) -> bool:
    if step == START:
        return staff_actions.can(user, "resume_automation")
    if not services.can(user, "approve_provisioning"):
        return False
    if step == RECORD:
        return staff_actions.can(user, "pause_automation")
    return decisions.can_decide(user)


def _verifier(entry, user):
    found = get_user_model().objects.filter(username=entry.verified_by).first()
    if found is None or found.pk == user.pk:
        raise Refused("field_invalid")
    if not _grants(CONFIRM, found):
        raise Refused("actor_not_permitted")
    return found


def _code(exc: Exception) -> str:
    """A code for anything that stopped an entry. Never a message of an unexpected error: it may quote a row."""
    if isinstance(exc, Refused):
        return str(exc)
    if isinstance(exc, PermissionDenied):
        return "actor_not_permitted"
    if isinstance(exc, (services.Refused, staff_actions.Refused, members.Refused)):
        return f"core_refused_{exc}"
    return f"unexpected_{type(exc).__name__}"


def _one(step, entry, user, approval_ref, apply):
    """One entry: the reads outside, then one transaction, rolled back after its deferred constraints in a dry run."""
    verifier = None
    if step == RECORD:
        verifier = _verifier(entry, user)
    elif step == CONFIRM and entry.verified_by != user.username:
        raise Refused("actor_not_permitted")
    application = find(entry)
    recorded = application is not None and holders.state(application).name != "unmarked"
    if step == RECORD and recorded:
        _alive(application)
        if not entry.new:
            _identity(entry, application)
        compare(entry, application)
        if apply:
            return "unchanged", []
    seen = ""
    if step != START and not (step == RECORD and recorded):
        if application is not None:
            _alive(application)
        seen = preflight(entry)
    result = None
    try:
        with transaction.atomic():
            if step == RECORD:
                result = record(entry, user, verifier, approval_ref, seen)
                if not apply:  # prove the whole path: the verifier's step, rolled back
                    confirm(entry, verifier, approval_ref, seen)
            elif step == CONFIRM:
                result = confirm(entry, user, approval_ref, seen)
            else:
                result = start(entry, user)
            if not apply:
                connection.check_constraints()
                raise _DryRun
    except _DryRun:
        pass
    return result[0], result[1]


def run(step: str, username: str, raw: str, *, apply: bool, approval_ref: str, digest):
    """(report, ok). Raises `Refused` when the whole run is refused, with nothing written."""
    user = get_user_model().objects.filter(username=username).first()
    if user is None or not _grants(step, user):
        raise Refused("actor_not_permitted")
    people = read_document(raw)
    found = hashlib.sha256(raw.encode()).hexdigest()
    if (step == CONFIRM or digest) and digest != found:
        raise Refused("input_changed")
    refuse_duplicates(people)
    if not onboarding_guard.v2_records_in_force():
        raise Refused("records_mode_ended")
    if not settings.CATALYST_PROVISIONING_DOMAIN:
        raise Refused("no_domain_configured")
    if apply and not journal.configured():
        raise Refused("journal_unavailable")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(hashtextextended('catalyst.holder_reconcile', 0))"
        )
        if not cursor.fetchone()[0]:
            raise Refused("another_run")
    try:
        entries = _entries(step, people, user, approval_ref, apply)
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_unlock(hashtextextended('catalyst.holder_reconcile', 0))"
            )
    report = {
        "step": step,
        "dry_run": not apply,
        "input_sha256": found,
        "outcomes": dict(Counter(e["outcome"] for e in entries)),
        "codes": dict(Counter(e["code"] for e in entries if "code" in e)),
        "groups": dict(Counter(e["group"] for e in entries if "group" in e)),
        "entries": entries,
    }
    return report, not report["codes"]


def _entries(step, people, user, approval_ref, apply) -> list:
    done = []
    for index, raw in enumerate(people):
        row = {"index": index, "outcome": "refused", "flags": []}
        failures = journal.failures()
        try:
            entry = parse(raw)
            row["group"] = entry.group
            if apply:
                row["outcome"], row["flags"] = _one(
                    step, entry, user, approval_ref, apply
                )
            else:
                with journal.replaying():  # a dry run journals nothing
                    row["outcome"], row["flags"] = _one(
                        step, entry, user, approval_ref, apply
                    )
        except Exception as exc:  # every entry: a code, never a message or a traceback
            row["code"] = _code(exc)
        done.append(row)
        if apply and journal.failures() > failures:
            row["code"] = "journal_append_failed"
            done += [
                {"index": i, "outcome": "not_run", "flags": []}
                for i in range(index + 1, len(people))
            ]
            break
    return done
