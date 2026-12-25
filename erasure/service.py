"""The erasure of one person under POL-10 (9kg.32; 029 section 6.2): the owner-run command's logic.

Order of operations, each step refusing before anything changes:

1. the registry (erasure.registry) has no undecided value, the durable record is configured and the erasure key is
   usable (erasure.record);
2. the connection is the retention role's login and nothing else (never the owner, the application role or a
   superuser); the web and worker processes can never hold this login (config.runtime refuses it at connection);
3. a dry run of the database function inside a transaction that is rolled back: a subject that is open, still has
   work in flight, has an unfinished access revocation or is unknown is refused here, before any record is written;
4. the intent is appended to the durable record and fsynced;
5. one database transaction: `public.catalyst_erase(...)` writes the erasure audit row and the tombstones;
6. 9kg.34, when the registry's `signed_documents` row says `destroy_key`: every custody key of the subject's sealed
   documents is destroyed outside the database (agreements.keystore: journaled, then unlinked from the mirror and the
   key directory), so the sealed files in custody and in every backup can no longer be opened. A subject with any
   document still stored in the clear is refused at the dry run, before any record: destruction could not reach it
   (`catalyst_custody_keys --migrate` seals it first);
7. the completion is appended.

Re-running the command after any interruption finishes the erasure: an open intent is resumed with its own hash,
checked against the row's key while the row still holds one, with the classes of the registry in force and this run's
authority and reason, and without the registry gate (an erasure already begun is finished). Re-running it after a
completion changes nothing and writes nothing. A subject whose key is already a tombstone is still run, scoped by its
own references, so a class added later reaches it.

Letters that arrive afterwards (9kg.128): the erasure keeps received mail for a person to look at, and signs which
letters there were. One that comes later is in no signed scope, so a restore refuses until a person has decided about
it. `settle_mail` carries that decision out for the letters it names: `erase` sets their content and sender to
tombstones, `retain` leaves them. The decision is in the record before anything is erased. No timer decides.
"""

import hmac
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.conf import settings
from psycopg import errors

from agreements import keystore
from config import runtime
from erasure import catalog, record, registry
from workflow import journal


class Refused(Exception):
    def __init__(self, code: str, detail=None):
        super().__init__(code)
        self.code = code
        self.detail = detail or []


@dataclass
class Outcome:
    status: str
    subject_ref: str
    changed: int
    handoffs: list
    journal_head: str
    resumed: bool = False
    retained: list = None
    keys_destroyed: int = (
        0  # references verified gone from both key directories (9kg.34)
    )
    key_files_removed: int = 0


def _code(exc) -> str:
    return catalog.REFUSALS.get(getattr(exc, "sqlstate", "") or "", "database_error")


def _role_check(conn) -> None:
    roles = settings.CATALYST_DB_ROLES
    row = conn.execute(
        "SELECT r.rolsuper, pg_has_role(current_user, %s, 'MEMBER'), pg_has_role(current_user, %s, 'MEMBER'),"
        " pg_has_role(current_user, %s, 'MEMBER') FROM pg_catalog.pg_roles r WHERE r.rolname = current_user",
        [roles["retention"], roles["owner"], roles["app"]],
    ).fetchone()
    conn.rollback()
    superuser, retention, owner, app = row
    if superuser or not retention or owner or app:
        raise Refused("not_the_retention_role")


def _restored(conn) -> bool:
    """Whether the restore hold is present: the tables are then a backup's, older than any run since. The hold is
    committed with the load, so it is there even if the journal's `restore` entry could not be written."""
    held = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM public.catalyst_retention_review_facts WHERE public_ref IS NULL)"
    ).fetchone()[0]
    conn.rollback()
    return held


def _email_key(conn, subject_ref):
    row = conn.execute(
        "SELECT email_key FROM applications_application WHERE public_ref = %s",
        [subject_ref],
    ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT email_key FROM applications_invitation WHERE public_id = %s",
            [subject_ref],
        ).fetchone()
    conn.rollback()
    return None if row is None else row[0]


def _call(conn, subject_ref, authority, reason, classes, *, commit: bool) -> dict:
    """One transaction around the function: committed for the erasure, rolled back for the dry run."""
    try:
        result = conn.execute(
            "SELECT public.catalyst_erase(%s, %s, %s, %s)",
            [subject_ref, authority, reason, list(classes)],
        ).fetchone()[0]
    except errors.Error as exc:
        conn.rollback()
        raise Refused(_code(exc)) from None
    if commit:
        try:
            if result["status"] == "erased":
                _capture_mail_scope(conn, subject_ref, result)
        except Exception:
            conn.rollback()
            raise
        conn.commit()
    else:
        conn.rollback()
    return result


def _capture_mail_scope(conn, subject_ref, result):
    # The function still holds the case lock. Scope capture and the local tombstones
    # commit atomically. Historical intents never acquire new destructive scope here.
    from correspondence.erasure_mail import capture

    secret = record.key()
    forged = []
    state = record.fold(journal.read(), secret, forged).get(str(subject_ref))
    if str(subject_ref) in forged:
        raise Refused("record_forged_entry")
    if not state or not state.open:
        raise Refused("record_intent_missing")
    intent = state.intent.data
    if intent.get("scope_version") != 1:
        return
    # A new destination or retained category must be recoverable from the signed
    # intent even if the process dies immediately after the SQL commit.
    if any(
        set(result.get(field) or []) != set(intent.get(field) or [])
        for field in ("handoffs", "retained")
    ):
        raise Refused("record_obligations_changed")
    key = record.subject_key(intent, secret)
    expected = record.scope_commitments(subject_ref, result, key)
    if any(
        expected.get(k) != intent.get(k)
        for k in (
            "address_scope",
            "history_scope",
            "orphan_scope",
            "unlinked_scope",
            "linked_scope",
        )
    ):
        raise Refused("record_mail_scope_changed")
    if not {"mail_sent", "mail_inbox"}.intersection(intent.get("handoffs") or []):
        return
    capture(conn, str(subject_ref), state.intent.hash, result["mail_addresses"] or [])


@contextmanager
def _one_run(conn, subject_ref: str):
    """Serialize one case on its retention connection across its transactions and journal appends."""
    _role_check(conn)
    try:
        subject_ref = str(UUID(str(subject_ref)))
    except ValueError:
        raise Refused("malformed_request") from None
    lock = "catalyst:local-erasure:" + subject_ref
    acquired = conn.execute(
        "SELECT pg_catalog.pg_try_advisory_lock(pg_catalog.hashtextextended(%s, 0))",
        [lock],
    ).fetchone()[0]
    conn.rollback()  # session advisory locks survive transaction rollback
    if not acquired:
        raise Refused("erasure_in_progress")
    try:
        yield subject_ref
    finally:
        if not conn.closed:
            conn.rollback()
            conn.execute(
                "SELECT pg_catalog.pg_advisory_unlock(pg_catalog.hashtextextended(%s, 0))",
                [lock],
            )
            conn.commit()


def erase(conn, subject_ref: str, authority: str, reason: str, rows=None) -> Outcome:
    with _one_run(conn, subject_ref) as subject_ref:
        return _erase(conn, subject_ref, authority, reason, rows)


def _erase(conn, subject_ref, authority, reason, rows):
    rows = registry.current() if rows is None else rows
    if not catalog.CODE.fullmatch(authority or "") or not catalog.CODE.fullmatch(
        reason or ""
    ):
        raise Refused("malformed_request")
    try:
        secret = record.key()
        entries = journal.read()
    except record.RecordError as exc:
        raise Refused(f"record_{exc.code}") from None
    except journal.JournalError as exc:
        raise Refused(f"record_{exc.code}") from None
    forged = []
    state = record.fold(entries, secret, forged).get(str(subject_ref))
    if str(subject_ref) in forged:
        raise Refused("record_forged_entry")
    resumed = state is not None and state.open
    if not resumed:
        problems = registry.problems(rows)
        if problems:
            raise Refused("registry_undecided", problems)
    classes = [
        c
        for c in registry.SUBJECT_CLASSES
        if (rows.get(c) or {}).get("treatment") == registry.ANONYMIZE
    ]
    destroy = (rows.get("signed_documents") or {}).get(
        "treatment"
    ) == registry.DESTROY_KEY
    if not classes:
        raise Refused("registry_undecided", ["no_class_anonymized"])
    kid = record.key_id(secret)
    email_key = _email_key(conn, subject_ref)
    real_key = email_key is not None and not (
        email_key.startswith("erased:") and "@" not in email_key
    )
    if resumed:
        subject = state.intent.data["subject"]
        kid = state.intent.data["key_id"]
        if real_key and not hmac.compare_digest(
            subject,
            record.subject_hash(
                email_key, record.subject_key(state.intent.data, secret)
            ),
        ):
            raise Refused("record_subject_mismatch")
        if destroy:
            _refuse_lingering_plaintext(conn, None, subject_ref=subject_ref)
            if _custody_keys_exist(
                conn
            ):  # 9kg.84 (CodeRabbit on PR #129): with no custody key anywhere, as in
                _refuse_unavailable_key_store()  # wave 1, an unconfigured store must not block finishing the erasure
    elif email_key is None:
        raise Refused("unknown_subject")
    else:
        dry = _call(
            conn, subject_ref, authority, reason, classes, commit=False
        )  # refusals surface before the intent
        unfinished = _unfinished_letters(conn, dry, entries, secret)
        if unfinished:
            raise Refused("later_mail_unfinished", unfinished)
        if destroy and int(dry.get("custody_plaintext") or 0):
            raise Refused(
                "custody_plaintext_unmigrated"
            )  # a plaintext copy is beyond any key: seal it first
        if destroy:
            _refuse_lingering_plaintext(conn, dry.get("custody_keys") or [])
        keys_left = destroy and bool(_pending(dry.get("custody_keys") or []))
        if dry["status"] == "nothing_to_erase" and not keys_left:
            outstanding = set(state.outstanding if state else [])
            retained = state.retained if state else set()
            current_retained = _retained(
                dry, destroy and _all_destroyed(dry.get("custody_keys") or [])
            )
            new_handoffs = set(dry.get("handoffs") or []) - outstanding
            new_retained = set(current_retained) - retained
            if new_handoffs or new_retained:
                # A tombstone can acquire new provider evidence without any mutable
                # local fields. Its existing receipt cannot cover that new scope.
                raise Refused(
                    "new_erasure_obligations_require_review",
                    sorted(f"handoff:{code}" for code in new_handoffs)
                    + sorted(f"retained:{code}" for code in new_retained),
                )
            return Outcome(
                "nothing_to_erase",
                str(subject_ref),
                0,
                sorted(outstanding),
                record.head_string(),
                retained=sorted(retained),
            )
        if real_key:
            subject = record.subject_hash(email_key, secret)
        elif state is not None and state.intent is not None:
            kid = state.intent.data["key_id"]
            subject = state.intent.data[
                "subject"
            ]  # the key is already a tombstone: the earlier record names the person
        else:
            raise Refused("record_subject_unknown")
        try:
            record.append_intent(
                subject_ref,
                subject,
                kid,
                authority,
                reason,
                classes,
                dry.get("handoffs") or [],
                _retained(dry, False),
                secret,
                scope=record.scope_commitments(
                    subject_ref, dry, record.verification_keys(secret)[kid]
                ),
            )
        except record.RecordError as exc:
            raise Refused(f"record_{exc.code}") from None
    try:
        # K4: on a first erasure under destroy_key, the audit row also names the key destruction (a call class with no
        # column; the journal's intent keeps the registry's classes, which the replay uses).
        call_classes = classes + (
            [catalog.CUSTODY_AUDIT_CLASS]
            if destroy and (resumed or dry.get("custody_keys"))
            else []
        )
        result = _call(conn, subject_ref, authority, reason, call_classes, commit=True)
    except Refused as refusal:
        # 9kg.78.9: when the interrupted run had already committed, the erasure stays open until it is finished. A
        # refusal recorded here would end it: a replay would skip the person and the release check would not see it.
        # Restored tables say nothing about that run: the key can be back although the erasure was made.
        if not resumed or (real_key and not _restored(conn)):
            _complete(subject_ref, subject, kid, f"refused_{refusal.code}", 0, secret)
        raise
    if destroy and int(result.get("custody_plaintext") or 0):
        # Data review of PR #102, K2: the dry run's check rolled back with its locks, and a resumed run has no dry
        # run; this is the committed call's own reading. A document still in the clear is beyond every key, so nothing
        # is destroyed and the intent stays open: seal it (`--migrate --confirm`), then run the erasure again.
        raise Refused("custody_plaintext_unmigrated_after_commit")
    refs = sorted(set(result.get("custody_keys") or []))
    performed = destroy and bool(_pending(refs))
    files = 0
    if destroy and refs:
        try:  # after the commit: an interruption leaves the intent open, and the next run destroys what is left
            files = keystore.destroy(
                str(subject_ref), refs
            )  # verifies every reference is gone, or raises
        except keystore.KeyStoreError as exc:
            raise Refused(f"custody_{exc.code}_after_commit") from None
    status = result["status"]
    if resumed and status == "nothing_to_erase":
        status = "already_erased"  # the interrupted run's transaction had committed
    elif status == "nothing_to_erase" and performed:
        status = "erased"  # the tables were already tombstoned; the custody keys were not (9kg.34)
    keys = len(refs) if destroy else 0
    baseline = state.intent.data if resumed else dry
    _complete(
        subject_ref,
        subject,
        kid,
        status,
        result.get("changed", 0),
        secret,
        keys,
        files,
        custody_destroyed=destroy and bool(refs),
        observed_retained=sorted(
            set(result.get("retained") or []) - set(baseline.get("retained") or [])
        ),
        observed_handoffs=sorted(
            set(result.get("handoffs") or []) - set(baseline.get("handoffs") or [])
        ),
    )
    folded = record.fold(journal.read(), secret).get(str(subject_ref))
    return Outcome(
        status,
        str(subject_ref),
        int(result.get("changed", 0)),
        sorted(folded.handoffs_owed),
        record.head_string(),
        resumed,
        sorted(folded.retained),
        keys,
        files,
    )


def _unfinished_letters(conn, dry, entries, secret) -> list:
    """The letters this erasure would sign for although somebody has decided, under this case or an earlier one of the same
    person, to erase them. They are erased first: a scope with a letter that is gone later could never be replayed. One
    that had no text is still listed when it is gone (the empty text stays empty), and it is finished all the same."""
    seen = [*(dry.get("linked_mail") or []), *(dry.get("unattributed_mail") or [])]
    decisions = record.letter_decisions(entries, secret)
    if not seen or not decisions:
        return []
    rows = conn.execute(
        "SELECT m.public_id::text, m.original_sha256 FROM public.correspondence_inboundmessage m"
        " WHERE m.public_id = ANY(%s::uuid[]) AND m.from_normalized <> %s ORDER BY m.received_at, m.public_id",
        [seen, catalog.ERASED],
    ).fetchall()
    conn.rollback()
    return [
        ref
        for ref, sha256 in rows
        if (found := record.letter_decision(decisions, sha256, ref, secret))
        and found.data["action"] == "erase"
    ]


def _retained(result: dict, destroyed: bool) -> list:
    """What the erasure leaves in place. `custody_documents` leaves the list only once every key of the subject is
    verified gone (security review of PR #102, F1): the intent always names it, and the completion clears it."""
    retained = set(result.get("retained") or [])
    if destroyed:
        retained.discard("custody_documents")
    return sorted(retained)


def _pending(refs) -> list:
    """The subject's custody keys not yet destroyed: not journaled as destroyed, or still present in a key directory
    (an earlier erasure under `retain`, an interrupted destruction, a restored file). Unexplained missing or divergent
    copies require recovery before a fresh intent or local scrub. A key store that cannot be read refuses.
    No references, nothing pending: the key store is not consulted (9kg.84)."""
    if not refs:
        return []
    try:
        destroyed = keystore.journaled_destroyed(
            verify=True
        )  # the erase process holds the erasure key
        return keystore.pending_destruction(refs, destroyed)
    except keystore.KeyStoreError as exc:
        raise Refused(f"custody_{exc.code}") from None


def _custody_keys_exist(conn) -> bool:
    """Whether anything is in custody at all: a resumed run has no dry run naming the subject's keys, so it requires the
    key store unless provably nothing is in custody (9kg.84)."""
    found = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM agreements_custodyenvelope)"
    ).fetchone()[0]
    conn.rollback()
    return bool(found)


def _refuse_unavailable_key_store() -> None:
    """A missing or unmarked key directory refuses before the committed call (CodeRabbit on PR #102), as the first run's
    dry run does, so a resumed run never commits and then stops short of the keys."""
    try:
        keystore.listing()
    except keystore.KeyStoreError as exc:
        raise Refused(f"custody_{exc.code}") from None


def _refuse_lingering_plaintext(conn, refs, subject_ref=None) -> None:
    """Review of PR #102, F3: a migrated document whose plaintext file is still on disk (a migration interrupted after
    its commit) is a copy no key destruction reaches. Refused, before any record, until `--migrate --confirm` removes
    it. Scoped by the subject's key references (or, on a resumed run, by its documents)."""
    from agreements import storage

    if refs is None:
        rows = conn.execute(
            "SELECT d.storage_key FROM agreements_storeddocument d JOIN agreements_custodyenvelope e"
            " ON e.document_id = d.id JOIN applications_application a ON a.id = d.application_id"
            " WHERE e.migrated AND a.public_ref = %s",
            [subject_ref],
        ).fetchall()
    elif refs:
        rows = conn.execute(
            "SELECT d.storage_key FROM agreements_storeddocument d JOIN agreements_custodyenvelope e"
            " ON e.document_id = d.id WHERE e.migrated AND e.key_ref = ANY(%s)",
            [list(refs)],
        ).fetchall()
    else:
        rows = []
    conn.rollback()
    try:
        lingering = [key for (key,) in rows if storage.exists(key)]
    except storage.StorageError:
        raise Refused("custody_storage_unavailable") from None
    if lingering:
        raise Refused("custody_plaintext_lingering")


def _all_destroyed(refs) -> bool:
    return bool(refs) and not _pending(refs)


def _complete(
    subject_ref,
    subject,
    kid,
    status,
    changed,
    secret,
    keys_destroyed=0,
    key_files_removed=0,
    custody_destroyed=False,
    observed_retained=(),
    observed_handoffs=(),
):
    try:
        record.append_complete(
            subject_ref,
            subject,
            kid,
            status,
            changed,
            secret,
            keys_destroyed,
            key_files_removed,
            custody_destroyed,
            observed_retained=observed_retained,
            observed_handoffs=observed_handoffs,
        )
    except record.RecordError as exc:
        # The database transaction has committed; the intent stays open and the next run completes it.
        raise Refused(f"record_{exc.code}_after_commit") from None


@dataclass(frozen=True)
class Letter:
    """A letter that arrived after the erasure of its case or its sender: what a decision needs, not who or what."""

    ref: str
    digest: str
    received_at: datetime
    linked: bool  # on the erased case, otherwise on none
    own: bool  # from the address that was erased
    signed_for: bool  # by a later erasure under another case, for certain or possibly
    erased: bool
    decision: str

    @property
    def state(self) -> str:
        if self.decision == "erase":
            return "erased" if self.erased else "erase_unfinished"
        return "retained" if self.decision else "undecided"


# The letters on the erased case, and those on no case whose sender had no application when they came: once a person has
# applied again, their unmatched mail belongs to that application.
LATER_LETTERS = """
SELECT m.public_id::text, m.original_sha256, m.received_at, m.application_id IS NOT NULL, m.from_normalized
  FROM public.correspondence_inboundmessage m
 WHERE m.received_at > %(since)s
   AND (m.application_id IN (SELECT a.id FROM public.applications_application a WHERE a.public_ref = %(ref)s
                             UNION SELECT i.application_id FROM public.applications_invitation i
                                    WHERE i.public_id = %(ref)s)
        OR (m.application_id IS NULL AND NOT EXISTS (
              SELECT 1 FROM public.applications_application o
               WHERE o.email_key = m.from_normalized AND o.created_at <= m.received_at)))
 ORDER BY m.received_at, m.public_id"""


def _may_have_signed(request: dict, sender: str, secret: bytes) -> bool:
    """Whether an erasure that signed for unmatched letters can have signed for one from `sender`: it erased this address,
    or that person had confirmed a second one. The record does not say which second addresses there were."""
    return "history_scope" in request or hmac.compare_digest(
        request["subject"],
        record.subject_hash(sender, record.subject_key(request, secret)),
    )


def _later_letters(conn, subject_ref) -> tuple[list[Letter], bytes]:
    """The later letters of one erased person, with what the record says about each, and the key it was read with."""
    try:
        secret = record.key()
        entries = journal.read()
        forged = []
        everybody = record.fold(entries, secret, forged)
        state = everybody.get(subject_ref)
        if subject_ref in forged:
            raise Refused("record_forged_entry")
        if state is None or not state.erased:
            raise Refused("not_erased")
        if state.open:
            raise Refused("erasure_open")  # an interrupted erasure is finished first
        decisions = record.letter_decisions(entries, secret)
        ours = record.letter_decisions(entries, secret, subject_ref)
        people = {
            (i.data["subject"], record.subject_key(i.data, secret))
            for i in state.completed_intents
        }
        # The erasures of other cases, finished or not, that signed for letters on no case.
        others = [
            request
            for ref, other in everybody.items()
            if ref != subject_ref
            for request in (*other.completed_intents, other.open and other.intent)
            if request and "orphan_scope" in request.data
        ]
    except (record.RecordError, journal.JournalError) as exc:
        raise Refused(f"record_{exc.code}") from None
    rows = conn.execute(
        LATER_LETTERS, {"since": state.first.when, "ref": subject_ref}
    ).fetchall()
    conn.rollback()
    letters = []
    for ref, sha256, received_at, linked, sender in rows:
        own = "@" in sender and any(
            hmac.compare_digest(subject, record.subject_hash(sender, held))
            for subject, held in people
        )
        decided = record.letter_decision(decisions, sha256, ref, secret)
        decision = decided.data["action"] if decided else ""
        signed_for = (
            # An erasure that would sign for a letter waits while a decision to erase it is not carried out, so none has.
            decision != "erase"
            and not linked
            and "@" in sender
            and any(
                request.when >= received_at
                and _may_have_signed(request.data, sender, secret)
                for request in others
            )
        )
        if linked or own or record.letter_decision(ours, sha256, ref, secret):
            letters.append(
                Letter(
                    ref,
                    record.letter_digest(sha256, ref, secret),
                    received_at,
                    linked,
                    own,
                    signed_for,
                    sender == catalog.ERASED,
                    decision,
                )
            )
    return letters, secret


def later_mail(conn, subject_ref: str) -> list[Letter]:
    with _one_run(conn, subject_ref) as subject_ref:
        return _later_letters(conn, subject_ref)[0]


def erase_letters(conn, subject_ref, authority, reason, letters) -> int:
    """The database's part, in the caller's transaction."""
    try:
        return conn.execute(
            "SELECT public.catalyst_erase_later_mail(%s, %s, %s, %s::uuid[])",
            [subject_ref, authority, reason, sorted(letters)],
        ).fetchone()[0]
    except errors.Error as exc:
        conn.rollback()
        raise Refused(_code(exc)) from None


def settle_mail(
    conn, subject_ref: str, letters, action: str, authority: str, reason: str, rows=None
) -> Outcome:
    """Carry out a person's decision about letters that arrived after an erasure. All of them or none."""
    if (
        action not in record.LETTER_ACTIONS
        or not catalog.CODE.fullmatch(authority or "")
        or not catalog.CODE.fullmatch(reason or "")
    ):
        raise Refused("malformed_request")
    with _one_run(conn, subject_ref) as subject_ref:
        later, secret = _later_letters(conn, subject_ref)
        unknown = sorted(set(letters) - {letter.ref for letter in later})
        if unknown or not letters:
            raise Refused("not_a_later_letter", unknown)
        # The same letter in a second mailbox has the same bytes and the same digest: one decision covers both.
        digests = {letter.digest for letter in later if letter.ref in letters}
        named = [letter for letter in later if letter.digest in digests]
        if len(digests) > record.MAX_LETTERS:
            raise Refused("too_many_letters")
        refs = [letter.ref for letter in named]
        if action == "retain":
            if any(letter.decision == "erase" for letter in named):
                raise Refused("erase_already_decided")
        else:
            problems = registry.problems(rows)
            if problems:
                raise Refused("registry_undecided", problems)
            if "mail_derivatives" not in registry.anonymized_classes(rows):
                raise Refused("registry_undecided", ["mail_derivatives"])
            strangers = [
                letter.ref for letter in named if not letter.own and not letter.erased
            ]
            if strangers:
                raise Refused("letter_from_another_sender", strangers)
            signed_for = [letter.ref for letter in named if letter.signed_for]
            if signed_for:
                # The later erasure's signature covers this letter as it is: without it, no restore could be replayed.
                raise Refused("signed_by_another_erasure", signed_for)
            erase_letters(conn, subject_ref, authority, reason, refs)
            conn.rollback()  # a dry run: what the database refuses surfaces before the record
        new = {letter.digest for letter in named if letter.decision != action}
        changed = 0
        try:
            if new:
                record.append_letters(
                    subject_ref, action, authority, reason, new, secret
                )
        except record.RecordError as exc:
            raise Refused(f"record_{exc.code}") from None
        if action == "erase":
            try:
                changed = erase_letters(conn, subject_ref, authority, reason, refs)
            except Refused as refusal:
                # The decision is in the record: the next run, or a replay, carries it out.
                raise Refused(f"{refusal.code}_after_record") from None
            conn.commit()
        status = {"erase": "erased", "retain": "retained"}[action]
        return Outcome(
            status if changed or new else f"already_{status}",
            subject_ref,
            changed,
            sorted(record.LETTER_HANDOFFS) if action == "erase" else [],
            record.head_string(),
        )


def handoff(
    subject_ref: str,
    provider: str,
    completed_on: str,
    *,
    disposition="operator_reported_complete",
    evidence_sha256="",
) -> str:
    """Record a management operator observation under the separately held erasure key."""
    if runtime.process_kind() != "management":
        raise Refused("not_a_management_process")
    try:
        secret = record.key()
        forged = []
        state = record.fold(journal.read(), secret, forged).get(str(subject_ref))
        if forged:
            raise Refused("record_forged_entry")
    except record.RecordError as exc:
        raise Refused(f"record_{exc.code}") from None
    except journal.JournalError as exc:
        raise Refused(f"record_{exc.code}") from None
    if state is None or not state.erased:
        raise Refused("not_erased")
    if provider not in state.handoffs_owed:
        raise Refused("handoff_not_owed")
    try:
        record.append_handoff(
            subject_ref,
            provider,
            completed_on,
            secret,
            disposition=disposition,
            evidence_sha256=evidence_sha256,
        )
    except record.RecordError as exc:
        raise Refused(f"record_{exc.code}") from None
    return record.head_string()
