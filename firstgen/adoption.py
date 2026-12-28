"""Reconcile a verified current member with one V2 case, without starting onboarding (035 §17).

An unattached imported User Agreement proves the historical instrument exists. An independent,
purpose-specific review of all seven sources establishes the connection to a person and the
authority to attach it. The command never contacts a provider. The owner supplies a private entry,
may discover one exact obligation and must have a fresh receipt at both checks around a new write.

An address already known to V2 cannot create another case. An explicit application reference can
only extend matching, active and verified history. Preserve contact status, claims and earlier
coverage. A disjoint member gets a paused case with unverified contact. A historical mailbox is
recorded by reservation and checklist only. No credential, signature, notification or CRM job.
An unchanged replay returns the recorded result without a new authorization or write.

Refusals are codes, never values. Every row written here is in the erasure map (erasure.catalog): the application and
its event, pause and reservation by the application, the member-on-file record by the email key.
"""

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Max, Q
from django.utils import timezone

from agreements import provider
from agreements.completion import stopped
from agreements.models import (
    AgreementInstance,
    CountersignClaim,
    EnvelopeAttempt,
    StoredDocument,
)
from applications import members
from applications.forms import EMAIL_MAX
from applications.identity import (
    email_key,
    lock_recipient,
    collision_key,
)
from applications.models import (
    Application,
    ApplicationEvent,
    MemberAgreementOnFile,
    Stage,
)
from correspondence.messages import verified_address
from correspondence.ownership import contact_claims
from correspondence.models import AddressChange, AddressRetention
from correspondence.staff_items import holding_items, identity_held, hard_bounce_open
from erasure.models import ErasureAudit
from provisioning.models import AddressReservation, ProvisioningRequest
from workflow import onboarding_adoption, onboarding_receipts as receipts
from workflow.models import AutomationPause, PendingAction

from .importer import LOCAL_PART, restore_hold_active
from .models import ImportedRecord

ACTOR = "system:adopt:existing-member"  # a system pause: resuming it needs the decision-maker review and a reason
EVENT = "adopted_existing_member"
# An envelope the holder reconciliation credited to a case (`provisioning.holders.RECONCILED`).
RECONCILED = "holder_reconciled"
PAUSE_REASON = (
    "Existing membership recorded by the owner. Automation stays off. Catalyst sends nothing and"
    " changes no mailbox or agreement for them until staff have reviewed the case"
)
REQUIRED = (
    "email",
    "display_name",
    "user_agreement_envelope_id",
    "user_agreement_version",
)
OPTIONAL = ("nda_envelope_id", "nda_version", "mailbox_local_part", "application_ref")
NAME_MAX = Application._meta.get_field("display_name").max_length
# Where a first-generation record names an envelope: an unattached `ua_details_capture` row is the proof; any of
# these in a record of a case means the envelope is that case's.
ENVELOPE_KEYS = ("envelope_id", "provider_ref", "ua_envelope_id", "legacy_envelope_id")


class Refused(Exception):
    """One entry is refused; the message is a code (never a value)."""


@dataclass(frozen=True)
class Entry:
    email: str
    key: str
    display_name: str
    ua_envelope: str
    ua_version: str
    nda_envelope: str
    nda_version: str
    local_part: str
    application_ref: str = ""

    def covers(self) -> dict:
        return {"nda": self.nda_version or None, "user_agreement": self.ua_version}

    def digest(self, domain: str) -> str:
        """What a re-run compares: everything the entry says except the address as typed (the key stands for it)."""
        values = {k: v for k, v in asdict(self).items() if k != "email"} | {
            "domain": domain if self.local_part else ""
        }
        if not self.application_ref:
            del values["application_ref"]  # preserve every pre-existing entry digest
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _text(raw: dict, name: str) -> str:
    value = raw.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Refused(f"{name}_not_text")
    return " ".join(value.split())


def _label(value: str, prefix: str) -> str:
    try:
        return members.check_label(value)
    except members.Refused as why:
        raise Refused(f"{prefix}_{why}") from None


def parse(raw) -> Entry:
    """One entry of the input file, checked without the database. Raises Refused."""
    if not isinstance(raw, dict):
        raise Refused("entry_not_an_object")
    if set(raw) - set(REQUIRED) - set(OPTIONAL):
        raise Refused("unknown_field")
    for name in REQUIRED:
        if not _text(raw, name):
            raise Refused(f"missing_{name}")
    email = _text(raw, "email")
    if len(email) > EMAIL_MAX:
        raise Refused(
            "address_too_long"
        )  # the typed address is stored as Application.email (320 characters)
    try:
        key = email_key(email)
    except ValueError:
        raise Refused("not_an_email_address") from None
    if len(key) > EMAIL_MAX:
        raise Refused("address_too_long")
    name = _text(raw, "display_name")
    if len(name) > NAME_MAX:
        raise Refused("display_name_too_long")
    ua_envelope = _text(raw, "user_agreement_envelope_id")
    if not provider.ENVELOPE_ID.fullmatch(ua_envelope):
        raise Refused("user_agreement_envelope_id_malformed")
    nda_envelope, nda_version = _text(raw, "nda_envelope_id"), _text(raw, "nda_version")
    if nda_envelope and not provider.ENVELOPE_ID.fullmatch(nda_envelope):
        raise Refused("nda_envelope_id_malformed")
    if nda_envelope and not nda_version:
        raise Refused("missing_nda_version")
    ref = _text(raw, "application_ref")
    if "application_ref" in raw:
        try:
            if str(UUID(ref)) != ref:
                raise ValueError
        except ValueError:
            raise Refused("application_ref_malformed") from None
    if nda_envelope and nda_envelope == ua_envelope:
        raise Refused("nda_envelope_is_the_user_agreement")
    local_part = _text(raw, "mailbox_local_part").lower()
    if local_part and (not re.match(LOCAL_PART, local_part) or ".." in local_part):
        raise Refused("mailbox_name_not_reservable")
    return Entry(
        email=email,
        key=key,
        display_name=name,
        ua_envelope=ua_envelope,
        ua_version=_label(
            _text(raw, "user_agreement_version"), "user_agreement_version"
        ),
        nda_envelope=nda_envelope,
        nda_version=_label(nda_version, "nda_version") if nda_version else "",
        local_part=local_part,
        application_ref=ref,
    )


def _records(envelope: str):
    query = Q(v1_table="ua_details_capture", v1_id=envelope)
    for name in ENVELOPE_KEYS:
        query |= Q(**{f"data__{name}": envelope})
    return ImportedRecord.objects.filter(query)


def _lock_envelopes(*envelopes):
    """Serialize the two services even for a historical NDA with no row to lock."""
    with connection.cursor() as cursor:
        for envelope in sorted(filter(None, envelopes)):
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                ["catalyst.envelope:" + envelope],
            )


def _native_claim(envelope):
    return any(
        model.objects.filter(envelope_id=envelope).exists()
        for model in (
            AgreementInstance,
            EnvelopeAttempt,
            CountersignClaim,
            StoredDocument,
        )
    )


def reserved_in_history(envelope):
    """Called inside the native create/recovery fence, after locking the case."""
    _lock_envelopes(envelope)
    return (
        _records(envelope).exists()
        or ApplicationEvent.objects.filter(kind__in=(EVENT, RECONCILED))
        .filter(Q(data__ua_envelope_id=envelope) | Q(data__nda_envelope_id=envelope))
        .exists()
    )


def proof(envelope: str, *, lock=True) -> ImportedRecord:
    """The import record that proves a completed User Agreement envelope outside any case. Raises Refused."""
    records = list(_records(envelope).order_by("pk"))
    if any(r.application_id is not None for r in records):
        raise Refused("envelope_attached_to_a_case")
    found = next(
        (
            r
            for r in records
            if r.v1_table == "ua_details_capture"
            and r.data.get("envelope_id") == envelope
        ),
        None,
    )
    if found is None:
        raise Refused("envelope_not_in_first_generation_snapshot")
    if sum(r.v1_table == "ua_details_capture" for r in records) != 1:
        raise Refused("conflicting_user_agreement_records")
    # Serialise concurrent adoptions of this envelope: the lock lasts until the caller's transaction ends, so a
    # second run waits and then sees the first run's committed event.
    if lock:
        ImportedRecord.objects.select_for_update().get(pk=found.pk)
    if _native_claim(envelope):
        raise Refused("envelope_owned_by_a_v2_case")
    if (
        ApplicationEvent.objects.filter(kind__in=(EVENT, RECONCILED))
        .filter(
            Q(data__ua_record=found.pk)
            | Q(data__ua_envelope_id=envelope)
            | Q(data__nda_envelope_id=envelope)
        )
        .exists()
    ):
        raise Refused("envelope_already_adopted")
    return found


def nda_record(envelope: str):
    """The import record of the NDA envelope, if the snapshot has one outside any case (None when it has none)."""
    if not envelope:
        return None
    records = list(_records(envelope).order_by("pk"))
    if any(r.application_id is not None for r in records):
        raise Refused("nda_envelope_attached_to_a_case")
    if _native_claim(envelope):
        raise Refused("nda_envelope_owned_by_a_v2_case")
    if (
        ApplicationEvent.objects.filter(kind__in=(EVENT, RECONCILED))
        .filter(Q(data__nda_envelope_id=envelope) | Q(data__ua_envelope_id=envelope))
        .exists()
    ):
        raise Refused("nda_envelope_already_adopted")
    return records[0] if records else None


def _mailbox_digests(ua_record):
    facts = {"source": "existing_member", "ua_record": ua_record}
    return {
        "prerequisite_digest": _digest(facts),
        "approval_digest": _digest({**facts, "approval": True}),
    }


def _link_digest(request, scope):
    return receipts.digest(
        [
            scope,
            str(request.application.public_ref),
            request.application.email_key,
            str(request.reservation.public_id),
            request.reservation.address,
            str(request.public_id),
        ]
    )


def reviewed_mailbox_link(request, scope):
    """Match a current independent audience review to the exact owner attachment.

    A checklist or a generic event is insufficient. This is a historical link,
    never evidence of provider creation, delivery or authority to close a mailbox.
    """
    reservation = request.reservation
    if (
        request.method != "checklist"
        or reservation.reviewed_by != ACTOR
        or reservation.application_id != request.application_id
        or reservation.released_at
        or not isinstance(scope, str)
        or not re.fullmatch("[0-9a-f]{64}", scope)
    ):
        return False
    events = list(
        request.application.events.filter(
            kind=EVENT, actor_type="system", actor_ref=ACTOR
        ).values_list("data", flat=True)[:2]
    )
    if len(events) != 1 or not isinstance(events[0], dict):
        return False
    facts = events[0]
    ua = facts.get("ua_record")
    if (
        type(ua) is not int
        or ua <= 0
        or facts.get("scope_sha256") != scope
        or facts.get("mailbox_link_sha256") != _link_digest(request, scope)
        or facts.get("reservation") != str(reservation.public_id)
        or request.approved_by != f"owner:{facts.get('recorded_by')}"
        or any(
            getattr(request, key) != value
            for key, value in _mailbox_digests(ua).items()
        )
    ):
        return False
    live = MemberAgreementOnFile.objects.filter(
        email_key=request.application.email_key,
        completion_verified=True,
        superseded_at__isnull=True,
    ).first()
    return bool(
        live
        and str(live.public_id) == facts.get("member_on_file")
        and live.covers.get("user_agreement") == facts.get("ua_version")
        and facts.get("ua_version")
    )


def _missing_envelope_claims():
    return ApplicationEvent.objects.filter(kind=EVENT).exclude(
        data__has_keys=["ua_record", "ua_envelope_id", "nda_envelope_id"]
    )


def historical_envelope_conflict(envelope_id, application_ref):
    """A native orphan referral cannot clear a historical claim or a tombstoned instrument of unknown identity."""
    return (
        _records(envelope_id).exists()
        or ApplicationEvent.objects.filter(kind=EVENT)
        .filter(
            Q(data__ua_envelope_id=envelope_id) | Q(data__nda_envelope_id=envelope_id)
        )
        .exists()
        or _missing_envelope_claims()
        .filter(application__public_ref=application_ref)
        .exists()
        or ImportedRecord.objects.filter(
            application__public_ref=application_ref,
            v1_table__in=("agreement", "legacy_agreement_import"),
            data={},
        ).exists()
    )


def _retained_claims(entry, ua):
    missing = _missing_envelope_claims()
    # An adoption with a mailbox also bound its UA proving row in immutable
    # provisioning digests. This surviving claim applies in either envelope role.
    requests = ProvisioningRequest.objects.filter(
        application_id__in=missing.values("application_id"), method="checklist"
    )
    candidates = {ua.pk}
    if entry.nda_envelope:
        candidates.update(
            ImportedRecord.objects.filter(
                v1_table="ua_details_capture", data__envelope_id=entry.nda_envelope
            ).values_list("pk", flat=True)
        )
    if any(requests.filter(**_mailbox_digests(pk)).exists() for pk in candidates):
        raise Refused("historical_envelope_already_adopted")


def _missing_claim_digest():
    return receipts.digest(
        list(
            _missing_envelope_claims()
            .order_by("pk")
            .values_list("pk", "application_id")
        )
    )


def _contacts(entry, domain, app, *, lock=False):
    """Check the proposed contact and mailbox against *all* other case addresses."""
    owners, by_case = contact_claims()
    subject = app.pk if app else None
    keys = {entry.key, *by_case[subject]}
    if entry.local_part:
        keys.add(f"{entry.local_part}@{domain}")
    if lock:
        # Confirmation and retention use these same transaction locks. Read
        # again after waiting, including a new claim committed by the waiter.
        for key in sorted(keys | {collision_key(k) for k in keys}):
            lock_recipient(key)
        owners, by_case = contact_claims()
        if not by_case[subject].issubset(keys):
            raise Refused("protected_state_changed")
    if any(owners[collision_key(key)] - {subject} for key in keys):
        raise Refused("address_known_to_v2")
    return receipts.digest(sorted(keys))


def _scope(entry, domain, ua, app, reservation, live, contacts=None):
    """Bind every approval to the exact owner input, local state and surviving claim coverage."""
    coverage = {"missing": _missing_claim_digest()}
    native = {
        "contacts": contacts or _contacts(entry, domain, app),
        "case": [
            app.pk,
            app.stage,
            app.updated_at,
            app.contact_verified_at,
            app.events.aggregate(last=Max("pk")),
        ]
        if app
        else None,
        "reservation": [reservation.pk, reservation.requests.get(status="active").pk]
        if reservation
        else None,
        "coverage": [live.pk, live.covers] if live else None,
    }
    return {
        "version": 2,
        "effect": "historical_member_adoption",
        "input": entry.digest(domain),
        "identity": receipts.digest(entry.key),
        "name": receipts.digest(entry.display_name.casefold()),
        "case": receipts.digest(entry.application_ref) if app else None,
        "native": _digest(native),
        **coverage,
        "ua_record": ua.pk,
        "import": _digest([ua.run_ref, ua.v1_id, ua.data]),
        "ua": receipts.digest(entry.ua_envelope),
        "ua_version": receipts.digest(entry.ua_version),
        "nda": receipts.digest(entry.nda_envelope) if entry.nda_envelope else None,
        "nda_version": receipts.digest(entry.nda_version)
        if entry.nda_envelope
        else None,
        "mailbox": receipts.digest(f"{entry.local_part}@{domain}")
        if entry.local_part
        else None,
        "reservation": "owned" if reservation else "absent",
    }


def _check_independent_history(entry, scope):
    """No worker mode, staff address, owner input or database match can waive this check."""
    from workflow import onboarding_guard

    if (
        not entry.application_ref
        and onboarding_guard._isolated_recipient([entry.key])
        and not _missing_envelope_claims().exists()
    ):
        return
    problem = onboarding_guard.independent_disposition(scope)
    if problem:
        raise Refused(problem)


def _target(entry, lock):
    qs = Application.objects.all()
    if lock:
        qs = qs.select_for_update()
    if entry.application_ref:
        # Same lock order as address confirmation. No fallback to a new identity.
        app = qs.filter(public_ref=entry.application_ref).first()
        if (
            app is None
            or app.email_key != entry.key
            or app.display_name.casefold() != entry.display_name.casefold()
        ):
            raise Refused("case_identity_mismatch")
    else:
        app = None
    known = list(
        Application.objects.filter(
            Q(email_key=entry.key) | Q(address_changes__new_address__iexact=entry.key)
        )
        .values_list("pk", flat=True)
        .distinct()[:2]
    )
    if not known:
        if app:
            raise Refused("case_identity_mismatch")
        return None, None
    if len(known) != 1 or (app and known[0] != app.pk):
        raise Refused("address_known_to_v2")
    event = (
        ApplicationEvent.objects.filter(application_id=known[0], kind=EVENT)
        .select_related("application")
        .first()
    )
    if event and event.application.email_key == entry.key:
        return event.application, event
    if not app:
        raise Refused("address_known_to_v2")
    _protect(app, entry)
    return app, None


def _protect(app, entry):
    if (
        app.stage != Stage.ACTIVE
        or not app.contact_verified_at
        or not (contact := verified_address(app))
        or email_key(contact) != entry.key
        or stopped(app)
        or identity_held(app)
        or hard_bounce_open(app)
        or holding_items(app).exists()
        or AddressRetention.objects.filter(
            application=app, state__in=("pending", "conflict")
        ).exists()
        or app.address_changes.exclude(state=AddressChange.State.SUPERSEDED).exists()
        or app.withdrawals.exclude(state__in=("expired", "superseded")).exists()
        or AutomationPause.objects.filter(
            subject_type="application", subject_id=app.public_ref
        ).exists()
        or PendingAction.objects.filter(
            subject_type="application", subject_id=app.public_ref
        )
        .exclude(status__in=("done", "cancelled"))
        .exists()
        or ErasureAudit.objects.filter(subject_ref=app.public_ref).exists()
    ):
        raise Refused("case_protected")
    if app.agreements.filter(
        agreement_type__key__in=members.check_covers(entry.covers())
    ).exists():
        raise Refused("case_agreement_conflict")


def _reservation(entry, domain, app, lock):
    from .mailboxes import confirmed_current_owner, current_request

    matches = AddressReservation.objects.all()
    if lock:
        matches = matches.select_for_update()
    selection = Q(local_part__iexact=entry.local_part, domain__iexact=domain)
    if app:
        selection |= Q(application=app)
    rows = (
        list(matches.filter(selection).order_by("pk")[:2])
        if entry.local_part or app
        else []
    )
    if not rows:
        if app and app.provisioning_requests.exists():
            raise Refused("mailbox_ownership_uncertain")
        return None
    row = rows[0]
    if not (
        app
        and len(rows) == 1
        and row.application_id == app.pk
        and row.released_at is None
        and row.domain.lower() == domain
        and row.local_part.lower() == entry.local_part
    ):
        raise Refused("mailbox_already_reserved")
    claim = current_request(row, lock=lock)
    if (
        not claim
        or not confirmed_current_owner(claim)
        or app.provisioning_requests.exclude(reservation=row).exists()
    ):
        raise Refused("mailbox_ownership_uncertain")
    return row


def prepare(entry, domain, *, lock):
    """Read the same facts for discovery and for the locked write. No creation or transition."""
    app, event = _target(entry, lock)
    if event:
        if event.data.get("input_sha256") != entry.digest(domain):
            raise Refused("adopted_with_different_input")
        return app, None
    # The original command allowed a label alone. Preserve exact readback of those
    # entries, but require the underlying instrument for every new claim.
    if entry.nda_version and not entry.nda_envelope:
        raise Refused("missing_nda_envelope_id")
    if restore_hold_active():
        raise Refused("restore_hold")
    if entry.local_part and not domain:
        raise Refused("mailbox_domain_not_configured")
    if lock:
        _lock_envelopes(entry.ua_envelope, entry.nda_envelope)
    ua = proof(entry.ua_envelope, lock=lock)
    nda = nda_record(entry.nda_envelope)
    _retained_claims(entry, ua)
    if (
        nda
        and _records(entry.nda_envelope).filter(v1_table="ua_details_capture").exists()
    ):
        raise Refused("nda_is_a_user_agreement")
    reservation = _reservation(entry, domain, app, lock)
    contacts = _contacts(entry, domain, app, lock=lock)
    names = Application.objects.filter(display_name__iexact=entry.display_name)
    if (names.exclude(pk=app.pk) if app else names).exists():
        raise Refused("name_matches_existing_case_needs_review")
    rows = MemberAgreementOnFile.objects.filter(
        email_key=entry.key, superseded_at__isnull=True
    )
    live = (rows.select_for_update() if lock else rows).first()
    covers = members.check_covers(entry.covers())
    if live:
        if not live.completion_verified or any(
            k in covers and covers[k] != v for k, v in live.covers.items()
        ):
            raise Refused("member_on_file_different_record_needs_correct")
        if app:
            covers = {**live.covers, **covers}
        elif live.covers != covers:
            raise Refused("member_on_file_different_record_needs_correct")
    scope = _scope(entry, domain, ua, app, reservation, live, contacts)
    return app, (ua, nda, reservation, covers, bool(app and live), contacts, scope)


def discover(raw, domain):
    _, facts = prepare(parse(raw), domain, lock=False)
    if facts is None:
        raise Refused("already_adopted")
    return onboarding_adoption.discovery(facts[-1])


def adopt(
    entry: Entry, recorder: str, domain: str, created: Counter
) -> tuple[str, Application]:
    """One advisory lock covers both envelope roles, even when no NDA row survives."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('firstgen.member_adoption', 0))"
        )
    app, facts = prepare(entry, domain, lock=True)
    if facts is None:
        return "unchanged", app
    ua, nda, reservation, covers, extend, contacts, scope = facts
    _check_independent_history(entry, scope)
    existing = app is not None
    if not app:
        app = Application.objects.create(
            email=entry.email,
            email_key=entry.key,
            display_name=entry.display_name,
            stage=Stage.ACTIVE,
        )
        created["applications.Application"] += 1
        AutomationPause.objects.create(
            subject_type="application",
            subject_id=app.public_ref,
            reason=PAUSE_REASON,
            actor_ref=ACTOR,
        )
        created["workflow.AutomationPause"] += 1
    try:
        row, outcome = members.record(entry.email, covers, recorder, correct=extend)
    except members.Refused as why:
        raise Refused(f"member_on_file_{why}") from None
    if outcome != "unchanged":
        created["applications.MemberAgreementOnFile"] += 1
    link = {}
    if entry.local_part and reservation is None:
        reservation = AddressReservation.objects.create(
            application=app,
            local_part=entry.local_part,
            domain=domain,
            basis="reviewed_exception",
            reviewed_by=ACTOR,
        )
        request = ProvisioningRequest.objects.create(
            application=app,
            reservation=reservation,
            method="checklist",
            quota_mb=settings.CATALYST_PROVISIONING_QUOTA_MB,
            send_limit=settings.CATALYST_PROVISIONING_SEND_LIMIT,
            **_mailbox_digests(ua.pk),
            status="active",
            approved_by=f"owner:{recorder}",
            approved_at=timezone.now(),
        )
        link["mailbox_link_sha256"] = _link_digest(request, receipts.digest(scope))
        created["provisioning.AddressReservation"] += 1
        created["provisioning.ProvisioningRequest"] += 1
    # bulk_create sends no post_save: crm.projection queues a Twenty projection on every saved event, and an
    # adoption queues nothing at all.
    ApplicationEvent.objects.bulk_create(
        [
            ApplicationEvent(
                application=app,
                kind=EVENT,
                actor_type="system",
                actor_ref=ACTOR,
                data={
                    "recorded_by": recorder,
                    "ua_record": ua.pk,
                    "ua_envelope_id": entry.ua_envelope,
                    "ua_version": entry.ua_version,
                    "nda_envelope_id": entry.nda_envelope,
                    "nda_record": nda.pk if nda is not None else None,
                    "nda_version": entry.nda_version,
                    "member_on_file": str(row.public_id),
                    "reservation": str(reservation.public_id)
                    if reservation is not None
                    else "",
                    "existing_case": existing,
                    "contact_verified": app.contact_verified_at is not None,
                    "scope_sha256": receipts.digest(scope),
                    "input_sha256": scope["input"],
                    **link,
                },
            )
        ]
    )
    created["applications.ApplicationEvent"] += 1
    with connection.cursor() as cursor:
        cursor.execute(
            "SET CONSTRAINTS ALL IMMEDIATE"
        )  # every deferred guard, before the entry commits
    if existing:
        _protect(app, entry)
    if (
        restore_hold_active()
        or _missing_claim_digest() != scope["missing"]
        or _contacts(entry, domain, app) != contacts
    ):
        raise Refused("protected_state_changed")
    _check_independent_history(entry, scope)
    return ("linked" if existing else "adopted"), app


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()


def _error_code(exc) -> str:
    diag = getattr(getattr(exc, "__cause__", None), "diag", None)
    name = getattr(diag, "constraint_name", None) if diag else None
    return f"write_refused:{name}" if name else "write_refused"


def run(entries: list, recorder: str, domain: str) -> dict:
    """Every entry in its own transaction (a savepoint when the caller holds one, as the dry run does). The report
    names entries by their index in the file and applications by public reference only."""
    created, results = Counter(), []
    for index, raw in enumerate(entries):
        mine = Counter()
        try:
            entry = parse(raw)
            with transaction.atomic():
                outcome, app = adopt(entry, recorder, domain, mine)
        except Refused as why:
            results.append({"index": index, "outcome": "refused", "code": str(why)})
            continue
        except IntegrityError as exc:  # a concurrent run or a constraint this did not foresee: the entry wrote nothing
            results.append(
                {"index": index, "outcome": "refused", "code": _error_code(exc)}
            )
            continue
        created.update(mine)
        results.append(
            {
                "index": index,
                "outcome": outcome,
                "public_ref": str(app.public_ref),
                "reference": app.reference,
            }
        )
    counts = Counter(r["outcome"] for r in results)
    return {
        "entries": results,
        "counts": {
            name: counts[name]
            for name in ("adopted", "unchanged", "refused", "linked")
            if name != "linked" or counts[name]
        },
        "refusals": dict(
            sorted(
                Counter(r["code"] for r in results if r["outcome"] == "refused").items()
            )
        ),
        "created": dict(sorted(created.items())),
        "queued": 0,
        "sent": 0,
    }
