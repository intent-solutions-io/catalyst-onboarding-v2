"""Replay of the durable erasure record after a restore (9kg.25; 026 section 6 option d; 029 section 6.2.1).

A restore takes the tables back to the backup's time T; every erasure made after T is undone in them, while the
durable record in the effect journal (erasure.record), outside the backup's rollback domain, still names it. The
order on a restored host is: restore, migrate, **replay**, review, lift (`catalyst_post_restore`).

The retention command verifies the signed erasure records against the out-of-band journal
head. Under the global restore hold, it reapplies completed and still-open requests scoped
to their original reference. A restored identity mismatch, unaccounted mailbox material,
missing historical identity scope, restored matching tags or a readable copy of previously
destroyed custody material keeps the hold in place. Reconciliation must protect separately
attributable third-party interests. A later refused request never supersedes a completed one.

The marker records the restore and last relevant sequence. The post-restore review and lift
check marker freshness, settle the restored subject's open work, and verify custody separately.
"""

import hmac

from psycopg import errors

from applications.identity import email_key as normalize_email
from config.throttle import key as throttle_key
from erasure import record, registry
from erasure.service import Refused, _code, _email_key, _role_check
from workflow import journal

MARKER = "erasures_replayed"


def restore_seq(entries) -> int:
    """The seq of the journal's last `restore` entry (written by catalyst_restore), 0 when there is none."""
    return max((e.seq for e in entries if e.kind == "restore"), default=0)


def marker_key(seq: int) -> str:
    return f"erasure_replay:{seq}"


def last_erasure_seq(entries) -> int:
    return max(
        (
            e.seq
            for e in entries
            if e.kind.startswith("erasure_") or e.kind == "custody_key_destroyed"
        ),
        default=0,
    )


def state(entries, secret: bytes | None, since=None) -> str:
    """`replayed` when a marker for the current restore, written at or after `since` (the restore hold's creation:
    security review of PR #103, finding 2), covers every erasure entry; otherwise `unreplayed` (no such marker),
    `forged_marker` (none verifies) or `stale` (an erasure after the marker). With `secret` the marker's mac is
    verified (the lift); without it (the review, which holds no key: finding 4) only its presence and coverage are."""
    seq = restore_seq(entries)
    markers = [
        e
        for e in entries
        if e.kind == MARKER
        and e.key == marker_key(seq)
        and e.seq > seq
        and (since is None or e.when >= since)
    ]
    verified = [e for e in markers if secret is None or record.verifies(e, secret)]
    if not verified:
        return "forged_marker" if markers else "unreplayed"
    through = verified[-1].data.get("through")
    if (
        not isinstance(through, int)
        or isinstance(through, bool)
        or through < last_erasure_seq(entries)
    ):
        return "stale"
    return "replayed"


def mark(entries, secret: bytes, subjects=0, erased=0, already=0, absent=0) -> int:
    """Append the `erasures_replayed` marker for the journal `entries` were read from; returns the restore's seq."""
    seq = restore_seq(entries)
    data = {
        "restore": seq,
        "through": last_erasure_seq(entries),
        "subjects": subjects,
        "erased": erased,
        "already": already,
        "absent": absent,
        "key_id": record.key_id(secret),
        "phase": "done",
    }
    data["mac"] = record.entry_mac(MARKER, marker_key(seq), data, secret)
    if journal.append(MARKER, marker_key(seq), data) is None:
        raise Refused(
            "record_unwritable"
        )  # the failure is logged and counted by the journal; run the replay again
    return seq


def current_state(since=None, verify: bool = True) -> str:
    """`state` of the journal as it is (with the erasure key when `verify`); a code when either cannot be read."""
    try:
        return state(journal.read(), record.key() if verify else None, since)
    except record.RecordError as exc:
        return exc.code
    except journal.JournalError as exc:
        return exc.code


def _real(key) -> bool:
    return bool(key) and "@" in key


def _keys_by_subject(conn, secret: bytes) -> dict:
    """{subject hash: {real email key: an application's or invitation's public reference, or None}} over the restored
    rows the retention role reads: applications, invitations and first-generation member records (data review of
    PR #103, finding 1). Also read only the normalized sender column of unmatched mail (9kg.71),
    never its body, attachments or other message columns."""
    found = {}
    held_keys = tuple(record.verification_keys(secret).values())
    for query in (
        "SELECT email_key, public_ref FROM applications_application",
        "SELECT email_key, public_id FROM applications_invitation",
        "SELECT email_key, NULL::uuid FROM applications_memberagreementonfile",
        "SELECT DISTINCT from_normalized, NULL::uuid FROM correspondence_inboundmessage",
    ):
        for key, ref in conn.execute(query).fetchall():
            if _real(key):
                for held in held_keys:
                    entry = found.setdefault(record.subject_hash(key, held), {})
                    if entry.get(key) is None:
                        entry[key] = str(ref) if ref is not None else None
    conn.rollback()
    return found


def _recovery_addresses(subjects, secret, supplied, found):
    """Owner-supplied recovery hints are transient and must match the signed subject hash."""
    from applications.forms import EMAIL_MAX

    if supplied is None:
        return
    if not isinstance(supplied, dict):
        raise Refused("replay_addresses_malformed")
    for ref, address in supplied.items():
        if (
            ref not in subjects
            or not isinstance(address, str)
            or len(address) > EMAIL_MAX
        ):
            raise Refused("replay_addresses_malformed")
        if any(c.isspace() or c in "<>" for c in address):
            raise Refused("replay_addresses_malformed")
        try:
            key = normalize_email(address)
        except ValueError:
            raise Refused("replay_addresses_malformed") from None
        if len(key) > EMAIL_MAX:
            raise Refused("replay_addresses_malformed")
        digest = record.subject_hash(
            key, record.subject_key(subjects[ref].intent.data, secret)
        )
        if not hmac.compare_digest(subjects[ref].intent.data["subject"], digest):
            raise Refused("replay_address_mismatch", [ref])
        found.setdefault(digest, {}).setdefault(key, None)


def _refuse_unresolved_counters(conn, subjects, found, own):
    """A digest-only counter cannot reveal its address. Never report an unmatched subject absent
    while an unexplained counter could belong to it; require a verified recovery hint instead."""
    unresolved = sorted(
        ref
        for ref, subject in subjects.items()
        if not _real(own[ref]) and not found.get(subject.intent.data["subject"])
    )
    if not unresolved:
        return
    known = {
        throttle_key("intake-address", key)
        for matches in found.values()
        for key in matches
    }
    counters = {
        key for (key,) in conn.execute("SELECT key FROM accounts_requestthrottle")
    }
    conn.rollback()
    if counters - known:
        raise Refused("replay_address_required", unresolved)


def _plaintext_restored(conn, subject_refs=None) -> list:
    """Storage keys of erased subjects' documents restored with no envelope (stored in the clear before 9kg.34) whose
    file is back on disk: a copy no key destruction reaches (data review of PR #103, finding 2)."""
    from agreements import storage

    rows = conn.execute(
        "SELECT d.storage_key FROM agreements_storeddocument d JOIN applications_application a"
        " ON a.id = d.application_id LEFT JOIN agreements_custodyenvelope e ON e.document_id = d.id"
        " WHERE (e.id IS NULL OR e.migrated) AND a.email_key LIKE 'erased:%%' AND strpos(a.email_key, '@') = 0"
        " AND (%s::uuid[] IS NULL OR a.public_ref = ANY(%s::uuid[]))",
        [subject_refs, subject_refs],
    ).fetchall()
    conn.rollback()
    if not rows:
        return []
    try:
        return [key for (key,) in rows if storage.exists(key)]
    except storage.StorageError:
        raise Refused("custody_storage_unavailable") from None


def replay(conn, expected_head: str, rows=None, *, recovery_addresses=None) -> dict:
    """Re-apply every recorded erasure to the restored database. `conn` is a psycopg connection as the retention role,
    not in a transaction; `expected_head` is the head printed by the last erasure or handoff (`none` before the first
    erasure); `rows` replaces the registry (tests). Raises Refused; returns counts and public references only."""
    try:
        secret = record.key()
        entries = record._read()
        record.verify_entries(expected_head, entries, secret)
    except record.RecordError as exc:
        raise Refused(f"record_{exc.code}") from None
    except journal.JournalError as exc:
        raise Refused(f"record_{exc.code}") from None
    _role_check(conn)
    subjects = {
        ref: s for ref, s in record.fold(entries, secret).items() if s.erased or s.open
    }
    for subject in subjects.values():
        if not subject.open:
            # A later refused attempt cannot suppress a completed request's authority.
            subject.intent = subject.completed_intents[-1]
    restored_at = restore_seq(entries)
    if restored_at:
        current_requests = [
            e.hash
            for e in entries
            if e.kind == "erasure_intent"
            and e.seq > restored_at
            and record.verifies(e, secret)
        ]
        stale_tag = conn.execute(
            "SELECT EXISTS(SELECT 1 FROM public.correspondence_mailerasurescope WHERE address_tag IS NOT NULL"
            " AND NOT (request_ref = ANY(%s::text[])))",
            [current_requests],
        ).fetchone()[0]
        conn.rollback()
        if stale_tag:
            raise Refused("replay_mail_tags_require_retirement")
    current, destroy = [], False
    if subjects:
        rows = registry.current() if rows is None else rows
        problems = registry.problems(rows)
        if problems:
            raise Refused("registry_undecided", problems)
        current = registry.anonymized_classes(rows)
        destroy = (rows.get("signed_documents") or {}).get(
            "treatment"
        ) == registry.DESTROY_KEY
    own = {ref: _email_key(conn, ref) for ref in subjects}
    # Data review of PR #103, finding 3: nothing changes an application's key, so a restored key that does not hash to
    # the recorded subject is not a moved address but an altered row or record. Refuse before anything is erased.
    mismatched = sorted(
        ref
        for ref, key in own.items()
        if _real(key)
        and not hmac.compare_digest(
            subjects[ref].intent.data["subject"],
            record.subject_hash(
                key, record.subject_key(subjects[ref].intent.data, secret)
            ),
        )
    )
    if mismatched:
        raise Refused("replay_subject_mismatch", mismatched)
    by_subject = _keys_by_subject(conn, secret) if subjects else {}
    _recovery_addresses(subjects, secret, recovery_addresses, by_subject)
    if "throttle_keys" in current or any(
        "throttle_keys" in (s.intent.data.get("classes") or [])
        for s in subjects.values()
    ):
        _refuse_unresolved_counters(conn, subjects, by_subject, own)
    counts = {"erased": 0, "already": 0, "absent": 0}
    matched = 0
    changed_recipients = {
        e.key.removeprefix("case:")
        for e in entries
        if e.kind in ("recipient_change", "recipient_retention")
    }
    for ref, subject in sorted(subjects.items(), key=lambda item: item[1].intent.seq):
        intent = subject.intent.data
        authorized = subject.completed_intents + (
            [subject.intent] if subject.open else []
        )
        # Finding 6: the classes the erasure anonymized when it ran, with those the registry anonymizes now.
        classes = [
            c
            for c in registry.SUBJECT_CLASSES
            if c in current
            or any(c in (request.data.get("classes") or []) for request in authorized)
        ]
        targets, covered = [], set()
        if own[ref] is not None:
            targets.append((ref, None))
            covered.add(own[ref])
        for key in by_subject.get(intent["subject"], {}):
            if key not in covered:
                # A matching address helps find the original subject's key-selected
                # records. A candidate's own application/invitation is a different scope.
                targets.append((ref, key))
                covered.add(key)
        matched += max(0, len(targets) - (own[ref] is not None))
        statuses = []
        observed_history = set()
        observed_orphans = set()
        observed_unlinked = set()
        observed_linked = set()
        for target, key in targets:
            try:
                result = conn.execute(
                    "SELECT public.catalyst_erase_replay(%s, %s, %s, %s, %s)",
                    [target, intent["authority"], intent["reason"], classes, key],
                ).fetchone()[0]
            except errors.Error as exc:
                conn.rollback()
                code = _code(exc)
                if code == "unknown_subject" and not statuses:
                    continue
                raise Refused(f"replay_{code}", [ref]) from None
            observed_history.update(result["address_history"] or [])
            observed_orphans.update(result["unattributed_mail"] or [])
            observed_unlinked.update(result["unlinked_records"] or [])
            observed_linked.update(result["linked_mail"] or [])
            statuses.append(result["status"])
        # Before committing this subject or issuing a restore receipt, compare the
        # retained material against the signed source inventory.
        actual = record.scope_commitments(
            ref,
            {
                "mail_addresses": [],
                "address_history": observed_history,
                "unattributed_mail": observed_orphans,
                "unlinked_records": observed_unlinked,
                "linked_mail": observed_linked,
            },
            record.subject_key(intent, secret),
        )
        # The retained sets may be absent in an older backup. Any that actually
        # exist must match a previously signed scope. A lost confirmed address is
        # itself consequential, so its absence requires reconciliation too.
        saved = {
            field: {r.data[field] for r in authorized if field in r.data}
            for field in (
                "linked_scope",
                "unlinked_scope",
                "orphan_scope",
                "history_scope",
            )
        }
        unknown_scope = any(
            field in actual and actual[field] not in values
            for field, values in saved.items()
        )
        history_missing = (
            ref in changed_recipients or saved["history_scope"]
        ) and "history_scope" not in actual
        if unknown_scope or history_missing:
            conn.rollback()
            raise Refused("replay_mail_scope_unreconciled", [ref])
        conn.commit()
        if not statuses:
            counts["absent"] += 1  # nothing of the person is in the restored tables
        else:
            counts["erased" if "erased" in statuses else "already"] += 1
    prior_destructions = sorted(
        {
            entry.data["subject"]
            for entry in entries
            if entry.kind == "custody_key_destroyed" and record.verifies(entry, secret)
        }
    )
    if (destroy or prior_destructions) and _plaintext_restored(
        conn, None if destroy else prior_destructions
    ):
        # The older set predates sealing: its plaintext copy of an erased subject's document is back. No marker until
        # the owner removes those files (catalyst_custody_keys --status lists lingering plaintext) and replays again.
        raise Refused("replay_custody_plaintext_restored")
    seq = mark(entries, secret, subjects=len(subjects), **counts)
    return {
        "status": "replayed",
        "restore": seq,
        "subjects": len(subjects),
        **counts,
        "matched_by_key": matched,
        "open": sorted(ref for ref, s in subjects.items() if s.open),
        "journal_head": record.head_string(),
    }
