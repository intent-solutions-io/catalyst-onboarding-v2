"""The custody keys, for the operator (9kg.34; agreements.keystore): their state, the migration of documents stored in
the clear before 9kg.34, and key recovery by the named holder.

    manage.py catalyst_custody_keys --provision
    manage.py catalyst_custody_keys --status
    manage.py catalyst_custody_keys --compare-listing < custody_listing.json
    manage.py catalyst_custody_keys --migrate --confirm
    manage.py catalyst_custody_keys --recover --expect-head <identity:seq:hash | none>
    manage.py catalyst_custody_keys --reap-orphans [--confirm] [--min-age-seconds N]
    manage.py catalyst_custody_keys --rotate --expect-head <identity:seq:hash | none> [--supersede-link-series]
    manage.py catalyst_custody_keys --retire-old-key <old key id> --expect-head <identity:seq:hash | none>

- `--provision`: the one step that creates the key directory and its mirror (0700) and writes each one's
  provisioning marker. Nothing else ever creates them: every other operation refuses with `key_store_unavailable` when a
  directory or its marker is missing, so an unmounted volume is never read as an empty key store.
- `--status` (read-only): documents sealed and still in the clear, keys in the key directory and in its mirror, keys
  the journal records as destroyed and whether any of them is still present, sealed documents whose key is missing
  (recoverable from the mirror, or lost), migrated documents whose plaintext file is still on disk, and keys no
  document names. `ok` is true only when nothing is in the clear, no destroyed key is present, no key is missing and
  the mirror holds every key. `storage` is the directory the sealed files are in (CATALYST_AGREEMENT_STORAGE_DIR).
- `--compare-listing` (read-only, dy7.9.20): reads the custody supplier's listing (workflow.onboarding_custody_supplier)
  on stdin and counts the custody records it measures, by name, content and size. `ok` is true only when there are
  records and every one is measured; an input that is no such listing is refused (`listing_unreadable`).
- `--migrate --confirm`: for each document stored in the clear, read it (verified against its recorded plaintext
  hash), seal it under a new name and a new key, verify that the sealed copy opens to the same bytes, record its
  envelope (committed), then remove the plaintext file; then remove any plaintext a migration interrupted after its
  commit left behind. Run it with the worker stopped; it is safe to re-run.
- `--recover`: the named holder's recovery (agreements.custody_policy `recovery_holder`, within `recovery_time_bound`)
  after a key directory or its mirror was lost or damaged: makes both hold the same keys again from the copy that
  survives, never restoring a key the journal records as destroyed, and finishes any destruction left half done. The
  wrapping key comes from the escrow, as a secret file, for this run. `--expect-head` (the journal head kept out of
  band, as for `catalyst_erasure_record`) is required: a journal that does not hold it is refused, because an emptied
  or rolled-back journal would forget destructions.

- `--reap-orphans` (review of PR #102, F2): a key no envelope names (and the journal does not record as destroyed) and
  a sealed file no envelope names are what a crash between a write and its record leaves. A dry run lists the counts;
  `--confirm` journals each one (`custody_orphan_reaped`) and removes it. Only orphans older than `--min-age-seconds`
  (default 3600) are touched, so a write in progress is never reaped; run it with the worker stopped. A plaintext
  file no row names is reported, never removed here (removing it is a retention act).

- `--rotate` (9kg.69): with the web and worker stopped and the next wrapping key mounted for this run
  (`custody_next_wrapping_key`), rewrap every live data key under it in both directories (agreements.keystore.rotate),
  then open every live document under the next key and check its hash. A destroyed key is never rewrapped. An
  interrupted run is finished by running it again: every copy is under the current key or the next one, and both are
  still held. Only when every key is rewrapped and every live document opens does it journal `custody_rotation`
  `done`. Then the owner makes the next key the current one (the secret file and the escrow), restarts the services
  and removes the next-key file. One-time-link credential series (bbl.14) are sealed under a key derived from the
  wrapping key, so a rotation would strand every outstanding one: it refuses (`link_series_outstanding`) while any
  series holds a sealed password. `--supersede-link-series` supersedes those series in the same transaction as the
  rotation (the database then destroys their ciphertext), records `provisioning_setup_superseded` for each and opens a
  staff item per affected request, so staff reissue the links, and prints only their count (`link_series_superseded`);
  a rotation that fails part way supersedes none.
- `--retire-old-key <id>` (9kg.69): after the owner destroyed the old wrapping key everywhere, the escrow copy included,
  check that no key file is still under it and every live key opens under the current one, and journal the
  retirement. The old key's id is the `from_key` that `--rotate` printed.

Every output is one JSON line of counts and codes (and that directory), never a key, a document's bytes or a person's
data, and states the claim's scope: v2's custody copy only; the provider's copy is under P4-D-15 until POL-10. Exit 0
when the action succeeded (for `--status` and `--compare-listing`: when `ok`), 1 otherwise. Not for a web or worker
process.
"""

import json
import os
import sys
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import IntegrityError, connection, transaction
from django.db.models.functions import Now

from agreements import custody_policy, keystore, storage
from agreements.models import CustodyEnvelope, StoredDocument
from config import runtime


class Command(BaseCommand):
    help = "Report on, migrate or recover the custody keys (9kg.34)."

    def add_arguments(self, parser):
        action = parser.add_mutually_exclusive_group(required=True)
        action.add_argument(
            "--provision",
            action="store_true",
            help="create the key directories and their markers",
        )
        action.add_argument(
            "--status", action="store_true", help="report the keys' state (read-only)"
        )
        action.add_argument(
            "--compare-listing",
            action="store_true",
            help="count the custody records a measured listing on stdin covers (read-only)",
        )
        action.add_argument(
            "--migrate",
            action="store_true",
            help="seal every document stored in the clear",
        )
        action.add_argument(
            "--recover",
            action="store_true",
            help="re-align the key directory and its mirror",
        )
        action.add_argument(
            "--reap-orphans",
            action="store_true",
            help="list (or with --confirm remove) orphans",
        )
        action.add_argument(
            "--rotate",
            action="store_true",
            help="rewrap every live key under the next wrapping key",
        )
        action.add_argument(
            "--retire-old-key",
            default="",
            help="record that the old wrapping key (by id) is destroyed",
        )
        parser.add_argument(
            "--supersede-link-series",
            action="store_true",
            help="--rotate: supersede every outstanding one-time-link series instead of refusing",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="required with --migrate; acts with --reap-orphans",
        )
        parser.add_argument(
            "--expect-head",
            default="",
            help="--recover, --rotate, --retire-old-key: the journal head kept out of band (PR #99)",
        )
        parser.add_argument(
            "--min-age-seconds",
            type=int,
            default=3600,
            help="--reap-orphans: leave younger orphans",
        )

    def emit(self, report: dict, ok: bool):
        self.stdout.write(
            json.dumps(
                {"ok": ok, **report, "scope": custody_policy.SCOPE}, sort_keys=True
            )
        )
        if not ok:
            raise SystemExit(1)

    def refuse(self, code: str):
        self.emit({"refused": code}, False)

    def handle(
        self,
        *args,
        provision,
        status,
        compare_listing,
        migrate,
        recover,
        reap_orphans,
        rotate,
        retire_old_key,
        confirm,
        min_age_seconds,
        expect_head,
        supersede_link_series=False,
        **options,
    ):
        if runtime.process_kind() in runtime.ENFORCED_KINDS:
            self.refuse("not_a_management_process")
        if supersede_link_series and not rotate:
            self.refuse("supersede_link_series_needs_rotate")
        try:
            if provision:
                self.emit(keystore.provision(), True)
            elif status:
                report = state()
                self.emit({**report, "storage": stored_in()}, report["healthy"])
            elif compare_listing:
                report = compare(sys.stdin)
                self.emit(
                    {**report, "storage": stored_in()},
                    report["measured"] == report["records"] > 0,
                )
            elif migrate:
                if not confirm:
                    self.refuse("confirm_required")
                report = migrate_plaintext()
                self.emit(
                    report,
                    not (report["plaintext_cleanup_failed"] or report["seal_failed"]),
                )
            elif reap_orphans:
                self.emit(reap(confirm, max(0, min_age_seconds)), True)
            elif rotate or retire_old_key:
                if not expect_head:
                    self.refuse("expect_head_required")
                if rotate:
                    report = rotate_keys(expect_head, supersede_link_series)
                    self.emit(report, report["documents_failed"] == 0)
                else:
                    self.emit(keystore.retire(retire_old_key, expect_head), True)
            else:
                if not expect_head:
                    self.refuse("expect_head_required")
                self.emit(keystore.recover(expect_head), True)
        except keystore.KeyStoreError as exc:
            self.refuse(exc.code)
        except storage.StorageError as exc:
            self.refuse(str(exc))


def stored_in() -> str:
    return str(settings.CATALYST_AGREEMENT_STORAGE_DIR)


def compare(listing) -> dict:
    """How many custody records the measured listing covers, by name (its digest), content and size: counts only."""
    from workflow.onboarding_digests import custody_key_digest

    try:
        measured = {
            (f["key"], f["cipher_sha256"], f["size"])
            for f in json.load(listing)["files"]
        }
    except KeyError, TypeError, ValueError:
        raise storage.StorageError("listing_unreadable") from None
    records = [
        (custody_key_digest(key), digest, size)
        for key, digest, size in CustodyEnvelope.objects.values_list(
            "storage_key", "cipher_sha256", "cipher_size"
        )
    ]
    return {
        "records": len(records),
        "measured": sum(record in measured for record in records),
    }


def state() -> dict:
    from workflow import journal

    primary, mirror = keystore.listing()
    try:
        destroyed = (
            keystore.destroyed_refs(journal.read()) if journal.configured() else set()
        )
        journal_state = "ok" if journal.configured() else "not_configured"
    except journal.JournalError as exc:
        destroyed, journal_state = set(), exc.code
    envelopes = list(CustodyEnvelope.objects.select_related("document").order_by("id"))
    refs = {e.key_ref for e in envelopes}
    report = {
        "documents": StoredDocument.objects.count(),
        "sealed": len(envelopes),
        "in_the_clear": StoredDocument.objects.filter(envelope__isnull=True).count(),
        "keys_primary": len(primary),
        "keys_mirror": len(mirror),
        "mirror_missing": len(primary - mirror),
        "primary_missing_recoverable": sum(
            1 for r in refs - primary if r in mirror and r not in destroyed
        ),
        "lost": sum(1 for r in refs - primary - mirror if r not in destroyed),
        "destroyed_journaled": len(destroyed),
        "destroyed_still_present": len((primary | mirror) & destroyed),
        "sealed_after_destruction": len(
            refs & destroyed
        ),  # documents an erasure made unreadable (expected)
        "orphan_keys": len(
            (primary | mirror) - refs - destroyed
        ),  # an interrupted write's key: never used
        "orphan_sealed_files": len(orphan_files(envelopes)),
        "plaintext_lingering": sum(
            1
            for e in envelopes
            if e.migrated and storage.exists(e.document.storage_key)
        ),
        "journal": journal_state,
    }
    report["healthy"] = journal_state == "ok" and not any(
        report[k]
        for k in (
            "in_the_clear",
            "mirror_missing",
            "primary_missing_recoverable",
            "lost",
            "destroyed_still_present",
            "plaintext_lingering",
            "orphan_keys",
            "orphan_sealed_files",
        )
    )
    return report


SUPERSEDE_ACTOR = "owner_command:catalyst_custody_keys"  # bbl.14.4: who a rotation-superseded link series is recorded as
MIGRATE_LOCK = (
    0x6B67_3334  # "9kg.34": one --migrate at a time (a session advisory lock)
)


def migrate_plaintext() -> dict:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [MIGRATE_LOCK])
        if not cursor.fetchone()[0]:
            raise storage.StorageError("migrate_in_progress")
    try:
        return _migrate()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [MIGRATE_LOCK])


def _migrate() -> dict:
    report = {
        "sealed": 0,
        "plaintext_removed": 0,
        "plaintext_already_gone": 0,
        "already_sealed": 0,
        "seal_failed": 0,
    }
    for document in StoredDocument.objects.filter(envelope__isnull=True).order_by("id"):
        try:  # a missing, unsafe or changed plaintext is counted and the run fails at the end; later documents still seal
            sealed = storage.seal_existing(
                document.storage_key, document.sha256, document.size
            )
        except storage.StorageError:
            report["seal_failed"] += 1
            continue
        try:
            with transaction.atomic():
                CustodyEnvelope.objects.create(
                    document=document, migrated=True, **sealed.fields()
                )
        except IntegrityError:
            storage.discard(
                sealed
            )  # sealed meanwhile by another run: ours is never recorded, so it goes
            report["already_sealed"] += 1
            continue
        except BaseException:
            storage.discard(
                sealed
            )  # an interrupted migration leaves no orphan it can still reach
            raise
        report["sealed"] += 1
        report[
            "plaintext_removed"
            if storage.dispose_plaintext(document.storage_key)
            else "plaintext_already_gone"
        ] += 1
    report["plaintext_cleanup_failed"] = 0
    destroyed = keystore.journaled_destroyed(verify=True)
    for envelope in CustodyEnvelope.objects.filter(migrated=True).select_related(
        "document"
    ):
        # A migration interrupted after its commit: the sealed copy is recorded; the plaintext goes now. Once the key is
        # journaled as destroyed the sealed copy can no longer be opened, and the plaintext goes without that check (a
        # lingering plaintext of an erased subject must never wait on a key it can no longer have; review of PR #102,
        # F3). One failure never blocks the rest: it is counted, and the run fails at the end.
        document = envelope.document
        try:
            if not storage.exists(document.storage_key):
                continue
            if envelope.key_ref not in destroyed:
                storage.read(
                    document.storage_key, document.sha256, document.size, envelope
                )
            report["plaintext_removed"] += int(
                storage.dispose_plaintext(document.storage_key)
            )
        except storage.StorageError:
            report["plaintext_cleanup_failed"] += 1
    return report


def orphan_files(envelopes) -> list:
    """Sealed files in custody that no envelope names (a crash between the write and the record)."""
    named = {e.storage_key for e in envelopes}
    root = storage.root()
    out = []
    for name in sorted(os.listdir(root)) if root.is_dir() else []:
        if name in named or not storage.KEY.fullmatch(name):
            continue
        with open(root / name, "rb") as handle:
            if handle.read(len(keystore.MAGIC)) == keystore.MAGIC:
                out.append(name)
    return out


def reap(confirm: bool, min_age: int) -> dict:
    from workflow import journal

    envelopes = list(CustodyEnvelope.objects.all())
    refs = {e.key_ref for e in envelopes}
    destroyed = keystore.journaled_destroyed()
    primary_dir, mirror_dir = keystore.directories()
    primary, mirror = keystore.listing()
    cutoff = time.time() - min_age

    def old_enough(*paths) -> bool:
        return all(not p.exists() or p.stat().st_mtime <= cutoff for p in paths)

    keys = [
        r
        for r in sorted((primary | mirror) - refs - destroyed)
        if old_enough(primary_dir / f"{r}.key", mirror_dir / f"{r}.key")
    ]
    files = [n for n in orphan_files(envelopes) if old_enough(storage.root() / n)]
    names = (
        {n for n in os.listdir(storage.root()) if storage.KEY.fullmatch(n)}
        if storage.root().is_dir()
        else set()
    )
    recorded = {e.storage_key for e in envelopes} | set(
        StoredDocument.objects.values_list("storage_key", flat=True)
    )
    plaintext = sorted(names - recorded - set(orphan_files(envelopes)))
    report = {
        "orphan_keys": len(keys),
        "orphan_sealed_files": len(files),
        "unreferenced_other_files": len(plaintext),
        "confirmed": confirm,
        "removed_keys": 0,
        "removed_files": 0,
    }
    if not confirm:
        return report
    if keys or files:
        # Absence from the current database cannot release a recovered or disputed document.
        keystore.require_destruction_disposition()
    if not journal.configured():
        raise keystore.KeyStoreError("journal_unavailable")
    for ref in keys:
        if (
            journal.append(
                "custody_orphan_reaped",
                f"custody_orphan:{ref}",
                {"kind": "key", "phase": "prepare"},
            )
            is None
        ):
            raise keystore.KeyStoreError("journal_unavailable")
        keystore.discard(ref)
        report["removed_keys"] += 1
    for name in files:
        if (
            journal.append(
                "custody_orphan_reaped",
                f"custody_orphan:{name[:-4]}",
                {"kind": "sealed_file", "phase": "prepare"},
            )
            is None
        ):
            raise keystore.KeyStoreError("journal_unavailable")
        storage.discard_file(name)
        report["removed_files"] += 1
    return report


def rotate_keys(expected_head: str, supersede_link_series: bool = False) -> dict:
    """9kg.69: rewrap (agreements.keystore.rotate), then open every live document under the next key and check its
    hash; `custody_rotation` `done` is journaled only when all of them open. One rotation or migration at a time.

    bbl.14: a one-time-link series holds its password sealed under a key derived from the wrapping key
    (provisioning.reveal), which a rotation changes. While any series holds a sealed password the rotation refuses
    (`link_series_outstanding`), unless `supersede_link_series` is given: those series are then superseded inside the
    transaction that wraps the rotation (the database destroys each ciphertext on that state change), so a rotation
    that raises leaves them as they were, and the report carries only their count."""
    from django.conf import settings

    from provisioning import core
    from provisioning.credentials import ITEM_SETUP
    from provisioning.models import CredentialSetup
    from workflow import journal

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [MIGRATE_LOCK])
        if not cursor.fetchone()[0]:
            raise keystore.KeyStoreError("custody_operation_in_progress")
    try:
        with transaction.atomic():
            armed = list(
                CredentialSetup.objects.filter(reveal_ciphertext__isnull=False)
                .select_related("request")
                .order_by("request__application_id", "request_id", "pk")
            )
            superseded = 0
            if armed:
                if not supersede_link_series:
                    raise keystore.KeyStoreError("link_series_outstanding")
                # Each series ends visibly: the history says why and staff are told (one item per request), exactly as
                # the other supersede paths do (credentials._supersede_and_reopen, config.post_restore), so a member
                # whose link was withdrawn by a rotation is never left waiting unseen. Same transaction as the rotation.
                # Lock order is the reveal's (application, request, then the series), taken before any series row is
                # written, so a rotation and a concurrent reveal cannot deadlock. The candidates above were read
                # unlocked, so each is judged again under its locks: a series revealed or ended in the meantime is left
                # alone (the update is guarded by state and only what it changed is counted or recorded).
                for row in armed:
                    application, request = core.lock(
                        row.request.application_id, row.request_id
                    )
                    if not CredentialSetup.objects.filter(
                        pk=row.pk, state__in=("invited", "presented")
                    ).update(state="superseded", updated_at=Now()):
                        continue
                    superseded += 1
                    core.record(
                        application,
                        "provisioning_setup_superseded",
                        {
                            "request": str(request.public_id),
                            "series": row.series,
                            "code": "custody_key_rotated",
                        },
                        SUPERSEDE_ACTOR,
                    )
                    core.item(ITEM_SETUP, request)
            report = _rotate_and_verify(expected_head, settings, journal)
            report["link_series_superseded"] = superseded
            return report
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [MIGRATE_LOCK])


def _rotate_and_verify(expected_head: str, settings, journal) -> dict:
    report = keystore.rotate(expected_head)
    destroyed = keystore.journaled_destroyed(verify=True)
    current = settings.CATALYST_CUSTODY_WRAPPING_KEY
    settings.CATALYST_CUSTODY_WRAPPING_KEY = (
        settings.CATALYST_CUSTODY_NEXT_WRAPPING_KEY
    )  # verify under the next key
    report.update(documents_opened=0, documents_failed=0)
    try:
        for envelope in CustodyEnvelope.objects.select_related("document").order_by(
            "id"
        ):
            if envelope.key_ref in destroyed:
                continue
            document = envelope.document
            try:
                storage.read(
                    document.storage_key, document.sha256, document.size, envelope
                )
                report["documents_opened"] += 1
            except storage.StorageError:
                report["documents_failed"] += 1
    finally:
        settings.CATALYST_CUSTODY_WRAPPING_KEY = current
    if not report["documents_failed"]:
        key = f"custody_rotation:{report['from_key']}:{report['to_key']}"
        if (
            journal.append(
                "custody_rotation",
                key,
                {
                    "from_key": report["from_key"],
                    "to_key": report["to_key"],
                    "keys": report["keys"],
                    "documents": report["documents_opened"],
                    "phase": "done",
                },
            )
            is None
        ):
            raise keystore.KeyStoreError("journal_unavailable")
    return report
