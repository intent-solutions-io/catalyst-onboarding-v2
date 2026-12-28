"""Catalyst-wide health signals (026 section 7; 6B.4), read-only, counts and signal names only.

Each part reports counts and an `anomalies` list. The `catalyst_health` command prints them as JSON and exits 1 when
any part has an anomaly, so a host timer can alert through the estate alert floor. The thresholds are placeholders
until POL-16 (P6-D-9). No applicant name, address, token or message text is ever part of a report.
"""

from collections import Counter, defaultdict
from datetime import timedelta, timezone as utc_zone
from itertools import groupby

from django.conf import settings
from django.db.models import Exists, Min, OuterRef
from django.db.models.functions import Now
from django.utils import timezone

from config import guards
from workflow import heartbeat
from workflow.models import AutomationPause, PendingAction


def worker_health() -> dict:
    path = settings.CATALYST_WORKER_HEARTBEAT_FILE
    if not path:
        return {"configured": False, "age_seconds": None, "anomalies": []}
    age = heartbeat.age_seconds(path)
    stale = age is None or age > settings.CATALYST_HEALTH_HEARTBEAT_STALE_SECONDS
    return {
        "configured": True,
        "age_seconds": None if age is None else int(age),
        "anomalies": ["heartbeat_missing" if age is None else "heartbeat_stale"]
        if stale
        else [],
    }


def queue_health() -> dict:
    """The oldest action that is due and still queued (moved here from readiness, 6B.3), and running actions whose
    lease ran out long ago (a worker that died mid-action without recovery).

    A due action of an automated kind whose subject carries a staff pause is the pause's intent, not a backlog: the
    claim deliberately skips it (ledger rule 1) until staff resume. Such rows are counted as `paused_due` and left
    out of the age, so the backlog signal fires only for work the worker could take and has not."""
    from config.backup import RESTORE_HOLD
    from workflow import ledger

    now = timezone.now()
    automated = [
        kind for kind, handler in ledger.handlers().items() if handler.automated
    ]
    paused = AutomationPause.objects.filter(
        subject_type=OuterRef("subject_type"), subject_id=OuterRef("subject_id")
    )
    due = PendingAction.objects.filter(
        status=PendingAction.Status.QUEUED, due_at__lte=Now()
    ).annotate(paused=Exists(paused))
    paused_due = due.filter(paused=True, kind__in=automated).count()
    oldest = due.exclude(paused=True, kind__in=automated).aggregate(m=Min("due_at"))[
        "m"
    ]
    age = int((now - oldest).total_seconds()) if oldest else 0
    expired = PendingAction.objects.filter(
        status=PendingAction.Status.RUNNING,
        lease_expires_at__lt=now
        - timedelta(seconds=settings.CATALYST_WORKER_LEASE_SECONDS),
    ).count()
    anomalies = []
    restore_held = AutomationPause.objects.filter(
        subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
    ).exists()
    if restore_held:
        anomalies.append("restore_hold")
    elif age > settings.CATALYST_HEALTH_PENDING_AGE_SECONDS:
        anomalies.append("backlog")
    if expired:
        anomalies.append("expired_leases")
    waits = _source_wait_rows()
    if waits["held_wait_without_item"]:
        anomalies.append("held_wait_without_item")
    return {
        "oldest_due_seconds": age,
        "paused_due": paused_due,
        "expired_leases": expired,
        **_failed_rows(),
        **waits,
        "anomalies": anomalies,
    }


def _source_wait_rows() -> dict:
    """dy7.10.1: rows held because they waited past the limit for source evidence (`onboarding_history_wait_exceeded`),
    a count and kind names only. Reported, not an anomaly: the ledger never requeues such a row, so it stays here until an
    owner or an agent releases it. The count is reported, not an anomaly; only a held row with no case item is one
    (`held_wait_without_item`, bbl.12)."""
    from workflow import ledger

    exceeded = PendingAction.objects.filter(
        status=PendingAction.Status.HELD, last_error__in=ledger.SOURCE_WAIT_HELD
    )  # past the limit, or held at its first look with no receipt source (owner decision 2026-12-18)
    return {
        "held_source_wait_exceeded": exceeded.count(),
        "held_source_unavailable": exceeded.filter(
            last_error=ledger.SOURCE_UNAVAILABLE
        ).count(),
        "held_source_wait_exceeded_by_kind": dict(
            sorted(Counter(exceeded.values_list("kind", flat=True)).items())
        ),
        **_wait_rows_without_item(exceeded),
    }


def _wait_rows_without_item(exceeded) -> dict:
    """bbl.12: a row held at the history-wait limit has a named owner and a case item (`agent_wait_exceeded`, Bob's, or
    the escalated one) while it is held. The one anomaly is a held row with no open item for its case: a stall nobody
    sees. A row held for less than two coordinator sweeps is not counted, since the sweep is what opens the item."""
    from correspondence.models import StaffItem
    from workflow import release_held

    grace = timedelta(seconds=2 * settings.CATALYST_RECONCILE_SECONDS)
    keys = set(
        StaffItem.objects.filter(
            reason_code=release_held.ITEM_REASON, status=StaffItem.Status.OPEN
        ).values_list("dedupe_key", flat=True)
    )
    uncovered = [
        (kind, subject_id)
        for kind, subject_id, subject_type in exceeded.filter(
            updated_at__lte=Now() - grace
        ).values_list("kind", "subject_id", "subject_type")
        if subject_type != "application"
        or not {
            f"{release_held.ITEM_KEY}{subject_id}",
            f"{release_held.ESCALATED_KEY}{subject_id}",
        }
        & keys
    ]
    return {
        "held_wait_without_item": len(uncovered),
        "held_wait_without_item_by_kind": dict(
            sorted(Counter(kind for kind, _ in uncovered).items())
        ),
    }


def _failed_rows() -> dict:
    """bbl.3: failed ledger rows in three classes, counts and kind names only, so a failed count means outstanding work.

    - superseded: a later row of the same kind, subject and input_ref finished `done`; the failure is history.
    - internal: our own bookkeeping (CRM projection and detail fill, filed Sent copies), which never holds an applicant
      (owner rule 2026-12-04) but still needs a recovery path.
    - outstanding: every other failure, the ones that may still owe an applicant something.
    Reported, not an anomaly: the classes inform the census and the digest without changing paging."""
    from correspondence.messages import FILE_COPY
    from crm.projection import FILL, PROJECT

    internal = (PROJECT, FILL, FILE_COPY)
    later_done = PendingAction.objects.filter(
        kind=OuterRef("kind"),
        subject_type=OuterRef("subject_type"),
        subject_id=OuterRef("subject_id"),
        # The unit of work: a later success for a different message or agreement is different work. A retry
        # filed under a new input_ref stays outstanding, which errs toward visible.
        input_ref=OuterRef("input_ref"),
        status=PendingAction.Status.DONE,
        pk__gt=OuterRef(
            "pk"
        ),  # the ledger key is monotonic; timestamps can tie inside one transaction
    )
    failed = PendingAction.objects.filter(status=PendingAction.Status.FAILED).annotate(
        superseded=Exists(later_done)
    )
    current = failed.filter(superseded=False)
    outstanding = current.exclude(kind__in=internal)
    return {
        "failed_superseded": failed.filter(superseded=True).count(),
        "failed_internal": current.filter(kind__in=internal).count(),
        "failed_outstanding": outstanding.count(),
        "failed_outstanding_by_kind": dict(
            sorted(Counter(outstanding.values_list("kind", flat=True)).items())
        ),
    }


AGREEMENT_UNCERTAIN = ("create_uncertain", "distribute_uncertain", "cancel_uncertain")


def agreement_health() -> dict:
    from agreements.models import AgreementInstance

    live = AgreementInstance.objects.filter(replaced_at__isnull=True)
    uncertain = live.filter(issue_status__in=AGREEMENT_UNCERTAIN).count()
    failed = live.filter(issue_status="failed_needs_staff").count()
    custody_failed = live.filter(custody_status="failed_needs_staff").count()
    anomalies = [
        name
        for name, count in (
            ("agreements_uncertain", uncertain),
            ("agreements_failed", failed),
            ("custody_failed", custody_failed),
        )
        if count
    ]
    return {
        "uncertain": uncertain,
        "failed": failed,
        "custody_failed": custody_failed,
        "anomalies": anomalies,
    }


# In-flight states only: an outcome the system is still settling. Terminal states (a conflict, a failure, a mailbox
# recovered after a stop) are not counted here: staff see them as open provisioning items, which close when staff
# resolve them, so the alert clears too (PR #64 review).
PROVISIONING_IN_FLIGHT = ("create_uncertain", "verify_uncertain", "found_by_evidence")


# Items that mean something went wrong alert at once; items that are ordinary waiting for staff (a checklist to carry
# out, a name to review, a prerequisite to fix) alert only once they are older than the backlog target (PR #64 re-check).
PROVISIONING_PROBLEM_ITEMS = (
    "provisioning_conflict",
    "provisioning_existing_mailbox",
    "provisioning_failed",
    "provisioning_late_mailbox",
    "provisioning_confirm_found",
    "provisioning_revocation_needs_staff",
    "provisioning_setup_needs_staff",
    "provisioning_activation_blocked",
    "provisioning_withdrawal_link_failed",
)
PROVISIONING_ROUTINE_ITEMS = (
    "provisioning_checklist",
    "provisioning_name_needs_review",
    "provisioning_blocked",
    # dy7.11.3: a stranger can open one by typing a member's address, so it alerts only once it has waited.
    "member_reset_needs_staff",
)


def link_health(now=None) -> dict:
    """The one-time-link credential flow (bbl.14.5; owner decision 2026-12-11), counts and ages only: never a token, a
    link, an address or a name.

    - `links_outstanding` and its oldest age: links sent and not yet opened to the end. Waiting for the member is normal, so
      these are shown and never alert by themselves; what goes wrong with a link alerts below.
    - `links_expired_unopened` (`link_expired_unopened`): a link that expired with no reveal and has no later series. The
      sweep opened a staff item for it; the owner command `provisioning_link_reissue` (or Bob, once enabled) sends a new
      one. Counted here as well so the alert clears when the new series opens.
    - `links_reveal_key_unavailable` (`link_reveal_key_unavailable`): a live series whose password could not be opened
      because the custody key is not available. A new round could not seal either, so the key is the fix.
    - `links_expired_still_sealed` (`link_expired_still_sealed`, the alarm): a series past its expiry by more than the
      backlog target that still holds a sealed password. The database destroys the ciphertext only when the expiry job
      moves the series out of `invited`/`presented`, so this means the job did not run; the page already refuses the
      link on the database clock, and the partial index `setup_sealed_expiry_idx` keeps this check cheap."""
    from applications.models import ApplicationEvent
    from provisioning.models import CredentialSetup

    now = now or timezone.now()
    links = CredentialSetup.objects.filter(mode="one_time_link")
    lifetime = timedelta(seconds=settings.CATALYST_SETUP_LINK_SECONDS)
    outstanding = links.filter(state__in=("invited", "presented"))
    soonest = outstanding.aggregate(first=Min("expires_at"))["first"]
    later = CredentialSetup.objects.filter(
        request=OuterRef("request"), series__gt=OuterRef("series")
    )
    unopened = (
        links.filter(state="expired", revealed_at__isnull=True)
        .exclude(Exists(later))
        .count()
    )
    unreadable = set(
        ApplicationEvent.objects.filter(
            kind="provisioning_password_reveal_failed",
            data__code="reveal_key_unavailable",
        ).values_list("data__request", "data__series")
    ) & {
        (str(request), series)
        for request, series in outstanding.values_list("request__public_id", "series")
    }
    grace = timedelta(seconds=settings.CATALYST_HEALTH_PENDING_AGE_SECONDS)
    sealed = CredentialSetup.objects.filter(
        reveal_ciphertext__isnull=False, expires_at__lt=now - grace
    )
    overdue = sealed.aggregate(first=Min("expires_at"))["first"]
    return {
        "links_outstanding": outstanding.count(),
        "oldest_outstanding_link_age_seconds": (
            int((now - (soonest - lifetime)).total_seconds()) if soonest else 0
        ),
        "links_expired_unopened": unopened,
        "links_reveal_key_unavailable": len(unreadable),
        "links_expired_still_sealed": sealed.count(),
        "oldest_sealed_overdue_seconds": int((now - overdue).total_seconds())
        if overdue
        else 0,
    }


def provisioning_health() -> dict:
    from correspondence.models import StaffItem
    from provisioning.models import AccessRevocation, ProvisioningRequest
    from workflow.models import PendingAction

    cutoff = timezone.now() - timedelta(
        seconds=settings.CATALYST_HEALTH_PENDING_AGE_SECONDS
    )
    settling = ProvisioningRequest.objects.filter(
        status__in=PROVISIONING_IN_FLIGHT
    ).count()
    open_items = StaffItem.objects.filter(status=StaffItem.Status.OPEN)
    problems = open_items.filter(reason_code__in=PROVISIONING_PROBLEM_ITEMS).count()
    waiting = open_items.filter(
        reason_code__in=PROVISIONING_ROUTINE_ITEMS, opened_at__lt=cutoff
    ).count()
    # A revocation round that never ran: an obligation still "requested" long after it was created. ("pending" and
    # "unsupported" rows keep a revocation staff item open, counted above; "applied_unverified" is final, 023 11.6.)
    stalled = AccessRevocation.objects.filter(
        state="requested", created_at__lt=cutoff
    ).count()
    # 9kg.110: a mailbox password round that is waiting for the login host to answer opens no staff item while it
    # waits, so one that has waited past the backlog target is reported here. The two words are the action kind and
    # the waiting reason of `provisioning.password_welcome`, written out so this module imports no handler.
    login_host = PendingAction.objects.filter(
        kind="provision_welcome_password",
        status=PendingAction.Status.QUEUED,
        last_error="waiting_for_login_host",
        created_at__lt=cutoff,
    ).count()
    link = link_health()
    anomalies = [
        name
        for name, count in (
            ("provisioning_settling", settling),
            ("provisioning_problem", problems),
            ("provisioning_waiting_too_long", waiting),
            ("setup_waiting_for_login_host", login_host),
            ("revocation_stalled", stalled),
            ("link_expired_unopened", link["links_expired_unopened"]),
            ("link_reveal_key_unavailable", link["links_reveal_key_unavailable"]),
            ("link_expired_still_sealed", link["links_expired_still_sealed"]),
        )
        if count
    ]
    return {
        "requests_settling": settling,
        "problem_items": problems,
        "routine_items_overdue": waiting,
        "setups_waiting_for_login_host": login_host,
        "revocations_stalled": stalled,
        # bbl.14.6: the credential mode in force in this process and the canary's size, never an address (the lesson of
        # bbl.8: a setting change is verified in the running process, not in the file that was meant to carry it).
        **guards.credential_mode_report(settings),
        **link,
        "anomalies": anomalies,
    }


def bounce_health() -> dict:
    """Hard bounces left unresolved past the target: every send to that applicant is blocked meanwhile (9kg.3)."""
    from correspondence.models import StaffItem

    cutoff = timezone.now() - timedelta(
        seconds=settings.CATALYST_HEALTH_HARD_BOUNCE_AGE_SECONDS
    )
    aged = StaffItem.objects.filter(
        reason_code="hard_bounce", status=StaffItem.Status.OPEN, opened_at__lt=cutoff
    ).count()
    return {
        "aged_hard_bounces": aged,
        "anomalies": ["hard_bounce_unresolved"] if aged else [],
    }


def session_health() -> dict:
    """Outside the local environments the hourly removal of expired staff sessions must be scheduled (6B.9)."""
    from accounts.staff_access import CLEAR_SESSIONS

    scheduled = PendingAction.objects.filter(
        kind=CLEAR_SESSIONS,
        status__in=(PendingAction.Status.QUEUED, PendingAction.Status.RUNNING),
    ).exists()
    required = settings.CATALYST_STAFF_TWO_FACTOR
    return {
        "cleanup_scheduled": scheduled,
        "anomalies": ["session_cleanup_unscheduled"]
        if required and not scheduled
        else [],
    }


def staff_role_health() -> dict:
    """9kg.56: memberships and direct permissions that do not match the latest grant record (accounts.grants), counted;
    `grant_staff_role --audit` lists them for the owner. Counts only: no account or group name is in the report."""
    from accounts import grants

    found = grants.differences()
    unrecorded = sum(1 for d in found if d.problem == grants.UNRECORDED)
    not_held = len(found) - unrecorded
    anomalies = [
        name
        for name, count in (
            ("role_access_unrecorded", unrecorded),
            ("role_grant_not_held", not_held),
        )
        if count
    ]
    return {
        "unrecorded": unrecorded,
        "recorded_not_held": not_held,
        "anomalies": anomalies,
    }


def verification_health() -> dict:
    """9kg.66: outside the local environments the recurring verification expiry sweep must be scheduled, or an
    expired only link would again prompt nothing (correspondence.verification)."""
    from correspondence.verification import EXPIRY_SWEEP

    scheduled = PendingAction.objects.filter(
        kind=EXPIRY_SWEEP,
        status__in=(PendingAction.Status.QUEUED, PendingAction.Status.RUNNING),
    ).exists()
    required = settings.CATALYST_ENV not in settings.LOCAL_ENVIRONMENTS
    return {
        "expiry_sweep_scheduled": scheduled,
        "anomalies": ["verification_sweep_unscheduled"]
        if required and not scheduled
        else [],
    }


def journal_health() -> dict:
    """9kg.33 (PR #89 review): the effect journal is readable and chained, its directory private and writable, and
    no append has failed; a torn tail names the owner's repair."""
    from workflow import journal

    if not journal.configured():
        return {"configured": False, "append_failures": 0, "anomalies": []}
    anomalies = []
    problem = journal.directory_problem(write=True)
    if problem:
        anomalies.append(f"effect_journal_{problem}")
    entries = None
    try:
        entries = journal.read()
    except journal.JournalError as exc:
        anomalies.append(f"effect_journal_{exc.code}")
    failed = journal.failures()
    if failed:
        anomalies.append("effect_journal_append_failed")
    report = {
        "configured": True,
        "append_failures": failed,
        "ship_lag_seconds": None,
        "ship_age_seconds": None,
    }
    threshold = getattr(settings, "CATALYST_JOURNAL_SHIP_LAG_SECONDS", 0)
    if (
        threshold and entries is not None
    ):  # 9kg.60: the off-host copy (workflow.shipping); off when 0
        from workflow import shipping

        try:
            shipped = shipping.last_shipped()
        except shipping.ShipError:
            anomalies.append("effect_journal_shipped_unreadable")
        else:
            try:
                if shipped is not None:
                    journal.verify_anchor(
                        entries, shipped["identity"], shipped["seq"], shipped["hash"]
                    )
            except journal.JournalError:
                anomalies.append(
                    "effect_journal_behind_shipped"
                )  # the local journal lost what it had shipped
            else:
                report["ship_lag_seconds"] = shipping.lag(entries)
                report["ship_age_seconds"] = shipping.age()
                if report["ship_lag_seconds"] is None:
                    anomalies.append("effect_journal_never_shipped")
                elif report["ship_lag_seconds"] > threshold:
                    anomalies.append("effect_journal_ship_lag")
                elif (
                    report["ship_age_seconds"] is not None
                    and report["ship_age_seconds"] > threshold
                ):
                    anomalies.append(
                        "effect_journal_ship_stale"
                    )  # the timer stopped: no run within the threshold
    return {**report, "anomalies": anomalies}


def erasure_health() -> dict:
    """9kg.32 (PR #99 reviews): an erasure begun and not finished (`intent_open`), and provider deletions owed after
    an erasure (`handoff_owed`). Counts only. Read without the erasure key (no web or worker process holds it), so
    entries are not mac-verified here; `catalyst_erasure_record --list-open` verifies them."""
    from erasure import record
    from workflow import journal

    if not journal.configured():
        return {"open": 0, "handoffs_owed": 0, "anomalies": []}
    try:
        state = record.fold(journal.read(), None)
    except journal.JournalError:
        return {
            "open": 0,
            "handoffs_owed": 0,
            "anomalies": [],
        }  # the journal part reports the fault
    opened = sum(1 for s in state.values() if s.open)
    owed = sum(len(s.outstanding) for s in state.values())
    return {
        "open": opened,
        "handoffs_owed": owed,
        "anomalies": [
            n for n, c in (("intent_open", opened), ("handoff_owed", owed)) if c
        ],
    }


# 9kg.70 (release-ops review of PR #105): a key file, a sealed file or a destruction younger than this is left out of
# the orphan, recovery and destruction counts, so a write or a destruction in progress never pages.
CUSTODY_SETTLE_SECONDS = 600


def custody_health() -> dict:
    """9kg.70: the custody key store's state, read-only, counts only (agreements.keystore; `catalyst_custody_keys
    --status` gives the operator the same view). Each condition pages under its own code; the operator action is in
    026 section 16:

    - `key_store_unavailable` / `key_store_unsafe`: a key directory (`store` says which) is missing or unmarked, or has
      the wrong owner or mode;
    - `wrapping_key_mismatch`: key files under a wrapping key other than the one this process holds (a replaced
      secret file, or an older key directory put back), so the documents cannot be opened;
    - `key_lost`: a sealed document's key is in neither directory and was never journaled destroyed;
    - `recovery_incomplete`: a live key in one directory only; `copies_differ`: the two copies of a key differ;
    - `destroyed_still_present`: a key journaled destroyed still has a file;
    - `destroyed_without_erasure`: a destruction whose subject has no erasure in the record (a mistaken or forged
      entry would hide a real loss as an erasure);
    - `in_the_clear`, `orphans`, `key_invalid` (unreadable, does not unwrap, or a stray file), `rotation_incomplete`;
    - `journal_unavailable`: destructions cannot be told apart from losses, so `key_lost` and `orphans` are withheld.

    A document whose key an erasure destroyed is the intended outcome: counted (`erased_documents`), never paged. A
    planned rotation or migration pages by design while it runs (`rotation_incomplete`, `key_invalid` for its
    temporary copy, `wrapping_key_mismatch`)."""
    import time

    from agreements import keystore, storage
    from agreements.management.commands.catalyst_custody_keys import orphan_files, state
    from agreements.models import CustodyEnvelope
    from erasure import record
    from workflow import journal

    if not keystore.configured():
        return {"configured": False, "anomalies": []}
    try:
        primary, mirror = keystore.directories()
    except keystore.KeyStoreError as exc:
        return {"configured": True, "store": "configuration", "anomalies": [exc.code]}
    listed = {}
    for name, path in (("primary", primary), ("mirror", mirror)):
        try:
            listed[name] = keystore._listing(path)
        except keystore.KeyStoreError as exc:
            code = (
                "key_store_unsafe"
                if exc.code == "key_store_unsafe"
                else "key_store_unavailable"
            )
            return {"configured": True, "store": name, "anomalies": [code]}
    try:
        found = state()
        blobs = {
            (name, ref): keystore._read(path, ref) or b""
            for name, path in (("primary", primary), ("mirror", mirror))
            for ref in listed[name]
        }
        stray = keystore.strays()
        refs = set(CustodyEnvelope.objects.values_list("key_ref", flat=True))
        sealed_orphans = orphan_files(list(CustodyEnvelope.objects.all()))
    except keystore.KeyStoreError as exc:
        code = (
            "key_store_unsafe"
            if exc.code == "key_store_unsafe"
            else "key_store_unavailable"
        )
        return {"configured": True, "store": "either", "anomalies": [code]}
    except storage.StorageError, OSError:
        return {
            "configured": True,
            "store": "custody",
            "anomalies": ["key_store_unavailable"],
        }
    now = time.time()

    def settled(path) -> bool:
        try:
            return path.stat().st_mtime <= now - CUSTODY_SETTLE_SECONDS
        except OSError:
            return True

    journal_ok, destroyed, recent, begun, done, unmatched = (
        found["journal"] == "ok",
        set(),
        set(),
        set(),
        set(),
        0,
    )
    if journal_ok:
        try:
            entries = journal.read()
        except journal.JournalError:
            journal_ok = False
        else:
            destroyed = keystore.destroyed_refs(entries)
            recent = {
                e.key.partition(":")[2]
                for e in entries
                if e.kind == keystore.DESTROYED
                and e.when.timestamp() > now - CUSTODY_SETTLE_SECONDS
            }
            erased = set(record.fold(entries, None))
            unmatched = sum(
                1
                for e in entries
                if e.kind == keystore.DESTROYED
                and str(e.data.get("subject")) not in erased
            )
            rotations = [
                e
                for e in entries
                if e.kind == "custody_rotation"
                and e.key.startswith("custody_rotation:")
            ]
            begun = {e.key for e in rotations if e.data.get("phase") == "prepare"}
            done = {e.key for e in rotations if e.data.get("phase") == "done"}
    in_primary, in_mirror = listed["primary"], listed["mirror"]
    wrapped = {key: keystore.wrapped_by(blob) for key, blob in blobs.items()}
    held = None
    if getattr(
        settings, "CATALYST_CUSTODY_WRAPPING_KEY", ""
    ):  # the worker and web hold it; the check needs no decryption
        try:
            held = keystore.wrapping_key()
        except keystore.KeyStoreError:
            held = None
    unwrap_failed = 0
    if held is not None:
        held_id = keystore.wrapping_key_id(held)
        for (name, ref), by in wrapped.items():
            if by == held_id:
                try:
                    keystore._unwrap(held, ref, blobs[(name, ref)])
                except keystore.KeyStoreError:
                    unwrap_failed += 1
    counts = {
        "documents": found["documents"],
        "sealed": found["sealed"],
        "erased_documents": found["sealed_after_destruction"],
        "keys_primary": len(in_primary),
        "keys_mirror": len(in_mirror),
        "wrapping_key_mismatch": sum(
            1
            for by in wrapped.values()
            if by and held is not None and by != keystore.wrapping_key_id(held)
        ),
        "key_lost": found["lost"] if journal_ok else 0,
        "recovery_incomplete": sum(
            1
            for ref in (in_primary ^ in_mirror) - destroyed
            if settled((primary if ref in in_primary else mirror) / f"{ref}.key")
        ),
        "copies_differ": sum(
            1
            for ref in in_primary & in_mirror
            if blobs[("primary", ref)] != blobs[("mirror", ref)]
        ),
        "destroyed_still_present": len(((in_primary | in_mirror) & destroyed) - recent),
        "destroyed_without_erasure": unmatched,
        "in_the_clear": found["in_the_clear"] + found["plaintext_lingering"],
        "orphans": (
            sum(
                1
                for ref in (in_primary | in_mirror) - refs - destroyed
                if settled(primary / f"{ref}.key") and settled(mirror / f"{ref}.key")
            )
            + sum(1 for n in sealed_orphans if settled(storage.root() / n))
        )
        if journal_ok
        else 0,
        "key_invalid": sum(1 for by in wrapped.values() if by is None)
        + unwrap_failed
        + stray,
        "rotation_incomplete": len(begun - done)
        + int(len({by for by in wrapped.values() if by}) > 1),
        "journal_unavailable": int(
            not journal_ok and found["journal"] != "not_configured"
        ),
    }
    paging = (
        "wrapping_key_mismatch",
        "key_lost",
        "recovery_incomplete",
        "copies_differ",
        "destroyed_still_present",
        "destroyed_without_erasure",
        "in_the_clear",
        "orphans",
        "key_invalid",
        "rotation_incomplete",
        "journal_unavailable",
    )
    return {
        "configured": True,
        **counts,
        "anomalies": [name for name in paging if counts[name]],
    }


def backup_health() -> dict:
    """9kg.32: in a live environment a backup refuses while the erasure registry is not decided (or replay is not
    built), so the nightly set is not being written: `registry_blocked`."""
    from config.guards import LIVE_ENVIRONMENTS
    from erasure import registry

    blocked = settings.CATALYST_ENV in LIVE_ENVIRONMENTS and bool(registry.problems())
    return {
        "registry_blocked": blocked,
        "anomalies": ["registry_blocked"] if blocked else [],
    }


# 9kg.51 (029 section 5.2): the waits that had no bound once the first-generation owner notices retired. Each class is
# counted past its own threshold and its oldest age is printed; a class in CATALYST_HEALTH_AGED_WAITS_PAGE raises the
# anomaly `aged_waits.<class>` (delivered by the alert floor as high), the others are audit only. Counts and ages
# only: no identifier of any application, item, message or agreement is part of the report.
STAGE_WAITS = {
    "assessing": "assessing",
    "awaiting_decision": "awaiting_decision",
    "on_hold": "on_hold",
    # 039 slice H: the conversation-side waits, counted and printed; they page only when the owner lists them.
    "awaiting_answers": "awaiting_answers",
    "contact_verified": "contact_verified",
    "submitted": "submitted",
    "lapsed": "lapsed",
}
# A sent agreement still awaiting the applicant's signature, or the countersignature once the applicant signed.
AWAITING_SIGNATURE = ("not_started", "partially_signed", "signing_complete_observed")
# 9kg.57: the follow-ons a decision or the agreements hand-off leave held for the owner's release or a policy: the decline
# notice (`send_decline`, oc4.11), the NDA (`issue_nda`, activate_agreements) and the provisioning hand-off (`provision`,
# activate_provisioning), which is also how an application waits in `agreements_complete` (021 step 8, 023 11.11), so
# that stage is counted once, through its hand-off. Counted by kind and status only, whether or not a handler exists.
HELD_FOLLOWONS = ("send_decline", "issue_nda", "provision")


def _stage_wait(stage: str):
    """Applications in `stage`, with when they entered it: the latest transition event into the stage (every stage
    move writes one, applications.stages), else the row's last update."""
    from django.db.models import OuterRef, Subquery
    from django.db.models.functions import Coalesce

    from applications.models import Application, ApplicationEvent

    entered = ApplicationEvent.objects.filter(
        application=OuterRef("pk"), data__to=stage
    ).order_by("-occurred_at", "-id")
    return Application.objects.filter(stage=stage).annotate(
        started_at=Coalesce(Subquery(entered.values("occurred_at")[:1]), "updated_at")
    )


def issued_waits():
    from agreements.models import AgreementInstance

    return AgreementInstance.objects.filter(
        replaced_at__isnull=True,
        issue_status="issued",
        signing_status__in=AWAITING_SIGNATURE,
    )


def _signature_evidence(queryset, now):
    from django.db.models import CharField, F, Prefetch, Q
    from django.db.models.functions import Cast

    from agreements.completion import READ
    from agreements.models import AgreementRecipient, ProviderObservation
    from correspondence.models import StaffItem

    # The latest webhook is still a hint. Independent reads each have their own immutable row.
    observations = ProviderObservation.objects.only(
        "instance_id",
        "application_id",
        "source",
        "envelope_status",
        "recipients",
        "identity_match",
        "recipients_match",
        "all_required_signed",
        "observed_at",
    ).order_by("-observed_at", "-pk")[:1]
    slots = AgreementRecipient.objects.only(
        "instance_id", "role", "signing_order", "who", "required"
    )
    grace = timedelta(seconds=settings.CATALYST_HEALTH_PENDING_AGE_SECONDS)
    cadence = timedelta(
        seconds=max(
            settings.CATALYST_AGREEMENT_READ_INTERVAL_SECONDS,
            settings.CATALYST_AGREEMENT_READ_MIN_INTERVAL_SECONDS,
        )
    )
    reads = PendingAction.objects.filter(
        kind=READ,
        subject_type="application",
        subject_id=OuterRef("application__public_ref"),
        input_ref=Cast(OuterRef("public_id"), CharField()),
    ).filter(
        Q(status="running", lease_expires_at__gt=now)
        | Q(status="queued", due_at__gte=now - grace, due_at__lte=now + cadence + grace)
    )
    pauses = AutomationPause.objects.filter(
        subject_type="application", subject_id=OuterRef("application__public_ref")
    )
    return (
        queryset.only(
            "application_id", "public_id", "signing_status", "cancel_requested_at"
        )
        .annotate(
            case_stage=F("application__stage"),
            read_expected=Exists(reads),
            case_paused=Exists(pauses),
            review_open=Exists(
                StaffItem.objects.filter(
                    application_id=OuterRef("application_id"), status="open"
                )
            ),
        )
        .prefetch_related(
            Prefetch(
                "observations", queryset=observations, to_attr="last_observations"
            ),
            Prefetch("recipients", queryset=slots, to_attr="signer_slots"),
        )
    )


def signature_condition(instance, now):
    """Classify the latest attributable signer evidence. Read-only and aggregate-safe."""
    if instance.cancel_requested_at:
        return "agreement_cancellation_pending"
    obs = next(iter(instance.last_observations), None)
    if obs is None or obs.source != "read":
        if instance.signing_status == "signing_complete_observed":
            return "awaiting_provider_confirmation"
        return "agreement_read_needed"
    if not (
        obs.identity_match
        and obs.recipients_match
        and obs.application_id == instance.application_id
    ):
        return "agreement_read_needs_review"
    if obs.envelope_status == "COMPLETED" and obs.all_required_signed:
        return "awaiting_provider_confirmation"
    if (
        obs.envelope_status != "PENDING"
        or obs.all_required_signed
        or instance.signing_status == "signing_complete_observed"
    ):
        return "agreement_read_needs_review"
    freshness = (
        max(
            settings.CATALYST_AGREEMENT_READ_INTERVAL_SECONDS,
            settings.CATALYST_AGREEMENT_READ_MIN_INTERVAL_SECONDS,
        )
        + settings.CATALYST_HEALTH_PENDING_AGE_SECONDS
    )
    if not now - timedelta(seconds=freshness) <= obs.observed_at <= now:
        return "agreement_read_needed"
    rows = obs.recipients
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return "agreement_read_needs_review"
    slots = instance.signer_slots
    if any(
        not isinstance(row.get("role"), str)
        or type(row.get("order")) is not int
        or row.get("expired") is not False
        for row in rows
    ):
        return "agreement_read_needs_review"
    if Counter((s.role, s.signing_order) for s in slots) != Counter(
        (r["role"], r["order"]) for r in rows
    ):
        return "agreement_read_needs_review"
    states = defaultdict(set)
    for row in rows:
        state = row.get("signing_status")
        if state not in ("SIGNED", "NOT_SIGNED"):
            return "agreement_read_needs_review"
        states[row["role"]].add(state)
    any_signed = any("SIGNED" in values for values in states.values())
    if (instance.signing_status == "partially_signed") != any_signed:
        return "agreement_read_needs_review"
    # Frozen identity_match/recipients_match bind addresses to roles, not to a position
    # within a shared role. Uniform states are attributable; mixed states are ambiguous.
    remaining = set()
    for slot in slots:
        if slot.required:
            seen = states[slot.role]
            if seen == {"NOT_SIGNED"}:
                remaining.add(slot.who)
            elif seen != {"SIGNED"}:
                return "agreement_read_needs_review"
    if "applicant" in remaining:
        return "waiting_on_signature"
    if remaining == {"staff"}:
        return "awaiting_countersignature"
    return "agreement_read_needs_review"


def signature_waits(application):
    now = timezone.now()
    instances = _signature_evidence(issued_waits().filter(application=application), now)
    yield from sorted({signature_condition(row, now) for row in instances})


def _aged_agreements(queryset, now):
    by_condition = Counter()
    monitored_waits = 0
    lapsed = 0
    for row in _signature_evidence(queryset, now).iterator(chunk_size=100):
        code = signature_condition(row, now)
        by_condition[code] += 1
        lapsed += row.case_stage == "lapsed"
        if (
            code == "waiting_on_signature"
            and row.case_stage == "agreements"
            and row.read_expected
            and not row.case_paused
            and not row.review_open
        ):
            monitored_waits += 1
    return {
        "aged_by_condition": dict(by_condition),
        "lapsed_issued": lapsed,
        "actionable_aged": sum(by_condition.values()) - monitored_waits,
    }


def _aged_replies(queryset):
    from correspondence.reply_review import response_evidence_for

    responses, reviews, referrals = Counter(), Counter(), Counter()
    actionable = 0
    messages = queryset.only(
        "id",
        "public_id",
        "application_id",
        "received_at",
        "derived_text_sha256",
        "status",
    ).order_by("application_id", "id")
    for app_id, group in groupby(
        messages.iterator(chunk_size=100), key=lambda m: m.application_id
    ):
        for facts in response_evidence_for(app_id, group).values():
            responses[facts["response"]] += 1
            reviews[facts["review"]] += 1
            referrals[facts["referral"]] += 1
            actionable += not facts["awaiting_flag_superseded"]
    return {
        "aged_by_response": dict(responses),
        "aged_by_review": dict(reviews),
        "aged_by_referral": dict(referrals),
        "actionable_aged": actionable,
    }


def _waits() -> dict:
    """Each wait class as (queryset, the name of its start-time column)."""
    from correspondence.models import InboundMessage, StaffItem
    from workflow.models import AutomationPause

    waits = {
        name: (_stage_wait(stage), "started_at") for name, stage in STAGE_WAITS.items()
    }
    waits.update(
        {
            "open_staff_items": (
                StaffItem.objects.filter(status=StaffItem.Status.OPEN),
                "opened_at",
            ),
            "pauses": (
                AutomationPause.objects.filter(subject_type="application"),
                "created_at",
            ),
            "replies_awaiting_processing": (
                InboundMessage.objects.filter(
                    status=InboundMessage.Status.AWAITING_PROCESSING
                ),
                "received_at",
            ),
            "issued_agreements": (
                issued_waits(),
                "updated_at",
            ),
            "provisioning_activation": (
                PendingAction.objects.filter(
                    kind="provision_activate", status=PendingAction.Status.QUEUED
                ),
                "created_at",
            ),
            # From `updated_at`: when the action was created held or last returned to held (a refused `issue_nda` goes back
            # to held); nothing else updates a held row.
            "held_followons": (
                PendingAction.objects.filter(
                    kind__in=HELD_FOLLOWONS, status=PendingAction.Status.HELD
                ),
                "updated_at",
            ),
        }
    )
    return waits


def aged_waits_health() -> dict:
    now = timezone.now()
    report = {}
    for name, (queryset, column) in _waits().items():
        threshold = settings.CATALYST_HEALTH_AGED_WAIT_SECONDS[name]
        oldest = queryset.aggregate(m=Min(column))["m"]
        age = (now - oldest).total_seconds() if oldest else 0.0
        aged = (
            queryset.filter(
                **{f"{column}__lt": now - timedelta(seconds=threshold)}
            ).count()
            if oldest
            else 0
        )
        report[name] = {
            "waiting": queryset.count(),
            "aged": aged,
            "oldest_seconds": int(age),
            "threshold_seconds": int(threshold),
            "pages": name in settings.CATALYST_HEALTH_AGED_WAITS_PAGE,
        }
        if name in ("issued_agreements", "replies_awaiting_processing") and aged:
            past = queryset.filter(
                **{f"{column}__lt": now - timedelta(seconds=threshold)}
            )
            extra = (
                _aged_agreements(past, now)
                if name == "issued_agreements"
                else _aged_replies(past)
            )
            report[name].update(extra)
        if (
            name == "held_followons"
        ):  # which follow-on is waiting: kind names and counts, never an identifier
            past = queryset.filter(
                **{f"{column}__lt": now - timedelta(seconds=threshold)}
            )
            report[name]["aged_by_kind"] = {
                kind: past.filter(kind=kind).count() for kind in HELD_FOLLOWONS
            }
    report["anomalies"] = sorted(
        name
        for name, values in report.items()
        if values.get("actionable_aged", values["aged"]) and values["pages"]
    )
    return report


def decision_health() -> dict:
    """9kg.30 review: whether the qualification authority is configured (POL-05), visible without a shell. Not an
    anomaly either way: unset is the intended state until 211.7.8 is recorded.

    oc4.11: the decline notice's wording state (as for the data notice: status, version, digest and synthetic flag,
    never the wording). Once decisions can be recorded, wording that may not be sent here is an anomaly
    (`decline_notice_unapproved`): a decline is recorded but its notice waits, with a staff item, until the owner
    approves real wording.

    bgl.24: likewise the still-in-review note's wording, an anomaly (`hold_notice_unapproved`) only while its switch
    (CATALYST_HOLD_NOTICE_ENABLED) is on and a hold can be recorded: a due note would wait, with a staff item."""
    from applications import notices

    configured = settings.CATALYST_QUALIFICATION_AUTHORITY == "explicit_permission"
    notice = notices.status("decline_notice")
    unusable = configured and not notices.servable(notice, settings.CATALYST_ENV)
    hold_enabled = bool(settings.CATALYST_HOLD_NOTICE_ENABLED)
    hold = notices.status("hold_notice")
    hold_unusable = (
        configured
        and hold_enabled
        and not notices.servable(hold, settings.CATALYST_ENV)
    )
    anomalies = (["decline_notice_unapproved"] if unusable else []) + (
        ["hold_notice_unapproved"] if hold_unusable else []
    )
    return {
        "qualification_authority_configured": configured,
        "decline_notice": notice,
        "hold_notice_enabled": hold_enabled,
        "hold_notice": hold,
        "anomalies": anomalies,
    }


def intake_health() -> dict:
    """9kg.43 and 9kg.29: the launch mode and the client-identity source the limits key on, as configured in code, and
    the number of live invitations (a count, never an address). No anomaly: the mode is the owner's recorded act."""
    from applications import notices
    from applications.invitations import LIVE
    from applications.models import Invitation
    from erasure import registry

    # 9kg.52: the data notice's state (approved, draft, retired or missing, with the version, digest and synthetic
    # flag; never the wording). In invitation mode, wording that may not be served here (unapproved, retired, or an
    # approved synthetic placeholder outside the draft environments) is an anomaly: the page is withheld and no
    # invitation can be issued until the owner approves real wording. Where a draft may be shown the page works, marked.
    notice = notices.status(notices.DATA_NOTICE)
    withheld = settings.CATALYST_INTAKE_MODE == "invitation" and not notices.servable(
        notice, settings.CATALYST_ENV
    )
    anomalies = ["data_notice_unapproved"] if withheld else []
    # 9kg.84: the provisional retention values lock real intake here (the page is withheld, no invitation is issued).
    locked = registry.intake_locked()
    anomalies += ["registry_provisional"] if locked else []
    # 9kg.80: the verification mail's state; in a live environment without approved real wording, intake is withheld.
    anomalies += (
        ["verification_template_unapproved"] if notices.verification_withheld() else []
    )
    # bgl.5: with the separate receipt on, its state too (in "verification" mode the line above covers the receipt).
    anomalies += ["receipt_template_unapproved"] if notices.receipt_withheld() else []
    return {
        "mode": settings.CATALYST_INTAKE_MODE,
        "client_identity": settings.CATALYST_CLIENT_IDENTITY,
        "live_invitations": Invitation.objects.filter(LIVE).count(),
        "data_notice": notice,
        "verification": notices.status(notices.verification_template()),
        "registry_provisional": locked,
        "anomalies": anomalies,
    }


def onboarding_mode_health(now=None) -> dict:
    """9kg.111.1: the onboarding guard's history requirement. The temporary V2-records mode (owner decision
    owner-2026-12-18-catalyst-temporary-v2-history-mode) is configured, in force, expiring or lapsed; the reversion to the
    seven-source policy is never silent. Pages seven days before the last day and when a configured mode has lapsed (it
    needs an owner decision to change; nothing extends it). The approval reference is reported only as present or not."""
    now = now or timezone.now()
    mode = settings.CATALYST_ONBOARDING_HISTORY_MODE
    until = guards.history_mode_until(settings)
    in_force = guards.v2_records_in_force(settings, now)
    remaining = (until - now.astimezone(utc_zone.utc).date()).days if in_force else None
    anomalies = []
    if in_force and remaining <= 7:
        anomalies.append("onboarding_history_mode_expiring")
    elif mode == "v2_records" and not in_force:
        anomalies.append("onboarding_history_mode_expired")
    return {
        "mode": mode if mode in guards.HISTORY_MODES else "other",
        "until": until.isoformat() if until else "",
        "in_force": in_force,
        "days_remaining": remaining,
        "ref_set": guards.history_mode_ref_valid(settings),
        # bbl.25.31: how many imported cases are named, only when any are; never which.
        **(
            {"imported_cases": len(listed)}
            if (listed := settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES)
            else {}
        ),
        "anomalies": anomalies,
    }


def model_use_health() -> dict:
    """9kg.124: the owner's recorded approval of each model-use purpose against the terms this image computes now.
    A release that changes a field list, a pack or a budget makes the recorded approval stale, and a call then refuses
    (`model_use_approval_stale`) with nothing else reporting it. Per purpose: `state` (`approved`, `stale`, `revoked` or
    `never`; `assessments.approval.state`, the same comparison the pre-call check makes) and `in_use` (the activation
    in force would call it, `approval.IN_USE_AT`). Only a purpose in use can be an anomaly: `model_use_approval_stale`
    for a stale one, `model_use_not_approved` for a revoked or never-approved one. A purpose not in use is reported and
    is never an anomaly. Purpose names and states only: no terms, digest, model output or secret. With no live model
    named there is nothing to compare (`configured` is false, no anomaly)."""
    from assessments import approval

    if approval.parse_model(settings.CATALYST_ASSESSMENT_MODEL) is None:
        return {"configured": False, "purposes": {}, "anomalies": []}
    purposes = {
        purpose: {"state": approval.state(purpose), "in_use": approval.in_use(purpose)}
        for purpose in approval.PURPOSES
    }
    live = {name: v["state"] for name, v in purposes.items() if v["in_use"]}
    anomalies = []
    if "stale" in live.values():
        anomalies.append("model_use_approval_stale")
    if {"revoked", "never"} & set(live.values()):
        anomalies.append("model_use_not_approved")
    return {"configured": True, "purposes": purposes, "anomalies": anomalies}


def report() -> dict:
    from correspondence.health import (
        collector_health,
        mail_behaviour_health,
        reminder_health,
        reply_health,
        send_health,
    )

    return {
        "worker": worker_health(),
        "queue": queue_health(),
        "agreements": agreement_health(),
        "provisioning": provisioning_health(),
        "bounces": bounce_health(),
        "sends": send_health(),
        "collector": collector_health(),
        "replies": reply_health(),
        "reminders": reminder_health(),
        "mail": mail_behaviour_health(),
        "sessions": session_health(),
        "staff_roles": staff_role_health(),
        "verification": verification_health(),
        "journal": journal_health(),
        "aged_waits": aged_waits_health(),
        "decision": decision_health(),
        "intake": intake_health(),
        "onboarding_mode": onboarding_mode_health(),
        "model_use": model_use_health(),
        "erasure": erasure_health(),
        "backup": backup_health(),
        "custody": custody_health(),
    }
