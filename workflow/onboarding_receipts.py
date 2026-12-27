"""Evaluate independently collected, case- and effect-bound source observations.

The protected estate collector supplies the observations. The worker only reads them.
No field supplied by an applicant, a model or the job itself can attest to a source.
"""

import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import time
from contextlib import ExitStack, contextmanager


def digest(value):
    return hashlib.sha256(
        json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()


RUNTIME_OWNER = 0
SOURCES = {
    "flask_history",
    "django_history",
    "identity",
    "membership",
    "mailbox",
    "agreements",
    "correspondence",
}
FIRST_MAILBOX = {
    "provision_invite",
    "provision_welcome_password",
    "provision_set_password",
    "provision_activate",
    "initial_welcome",
}


def required_findings(effect):
    if effect == "historical_member_adoption":
        return {
            "flask_history": "historical_source_reconciled",
            "django_history": "prior_erased_adoption_excluded",
            "identity": "same_subject_verified",
            "membership": "existing_member_verified",
            "mailbox": "ownership_reconciled",
            "agreements": "historical_instruments_unclaimed",
            "correspondence": "no_outbound_obligation",
        }
    from .onboarding_sources import (
        SERVICE,
    )  # the registry owns the set; it imports this module

    service = effect in SERVICE
    return {
        "flask_history": "history_complete",
        "django_history": "history_complete",
        "identity": "same_subject_verified",
        "membership": "membership_reconciled" if service else "new_journey_verified",
        "mailbox": "ownership_reconciled"
        if service
        else (
            "same_new_mailbox_verified"
            if effect in FIRST_MAILBOX
            else "no_prior_mailbox"
        ),
        "agreements": "agreement_obligation_reconciled",
        "correspondence": "service_reply_outstanding"
        if service
        else "obligation_outstanding",
    }


OK, EXPIRED, INVALID = "ok", "expired", "invalid"
ADOPTION_SECONDS = 300
FRESH_SECONDS = 900  # no observation may claim a longer life than this
RECEIPT_NAME = re.compile("[0-9a-f]{64}[.]json")
TEMPORARY_NAME = re.compile("[.]observation-[0-9a-f]{32}")


def assess(observations, scope, effect, now):
    """OK, EXPIRED or INVALID for one assembled receipt.

    OK: every required source attests the right fact for the exact same obligation, and every attestation is
    inside its own life. EXPIRED: the receipt passes every other check (exactly the seven sources, each with this
    scope, the finding this effect requires, a well-formed life no longer than the ceiling and an observation
    time not in the future) and at least one attestation's life has ended. That is a receipt that existed and
    aged, so the work it covered waits for a fresh one; it never authorizes anything. INVALID: anything else, so a
    malformed, forged, contradicting or not-yet-valid receipt is never mistaken for an ordinary expiry, whatever
    its dates say.
    """
    if not isinstance(observations, dict) or set(observations) != SOURCES:
        return INVALID
    lifetime = (
        ADOPTION_SECONDS if effect == "historical_member_adoption" else FRESH_SECONDS
    )
    expired = False
    for source, finding in required_findings(effect).items():
        fact = observations[source]
        if (
            not isinstance(fact, dict)
            or set(fact)
            != {"scope", "finding", "receipt_sha256", "observed_at", "expires_at"}
            or fact.get("scope") != scope
            or fact.get("finding") != finding
        ):
            return INVALID
        ref = fact.get("receipt_sha256")
        start, end = fact.get("observed_at"), fact.get("expires_at")
        if (
            not isinstance(ref, str)
            or not re.fullmatch("[0-9a-f]{64}", ref)
            or type(start) is not int
            or type(end) is not int
            or not start < end <= start + lifetime
            or now < start
        ):
            return INVALID
        expired = expired or now >= end
    return EXPIRED if expired else OK


def verified(observations, scope, effect, now):
    """Every required source must attest the right fact for the exact same obligation."""
    return assess(observations, scope, effect, now) == OK


@contextmanager
def open_directory(path, *, parent=None, uid=None):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if uid is not None:
            _check_owner(fd, uid)
        yield fd
    finally:
        os.close(fd)


def _check_owner(fd, uid):
    meta = os.fstat(fd)
    if meta.st_uid != uid or meta.st_mode & 0o027:
        raise ValueError("untrusted publication permissions")


def _read_file(directory, name, limit, uid=None):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        meta = os.fstat(fd)
        if uid is not None:
            _check_owner(fd, uid)
            if meta.st_nlink != 1:
                raise ValueError("linked source export")
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > limit:
            raise ValueError("invalid source export")
        data = os.read(fd, limit + 1)
        if len(data) != meta.st_size:
            raise ValueError("incomplete source export")
        return data
    finally:
        os.close(fd)


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate source field")
    return fields


def _read_observations(
    directory, scope, publisher_uids=None, effect=None, locks=None, cycle=None
):
    """Read each bounded export from its designated source directory."""
    with open_directory(
        directory, uid=os.geteuid() if publisher_uids is not None else None
    ) as root:
        observations, absent = {}, None
        custodians = set()
        for source in sorted(SOURCES):
            uid = publisher_uids[source] if publisher_uids is not None else None
            with open_directory(source, parent=root, uid=uid) as source_dir:
                if locks is not None:
                    # Keep all seven shared locks through the final atomic rename.
                    # Each qualified source uses publication()'s exclusive lock.
                    lock = os.dup(source_dir)
                    locks.callback(os.close, lock)
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                try:
                    exported = _read_file(source_dir, scope + ".json", 2048, uid)
                except FileNotFoundError as exc:
                    # dy7.9.23: a source that holds the request has no file for it. The others are read all the same, so
                    # that one nobody can rely on is reported before a source that only held.
                    absent = exc if absent is None else absent
                    continue
                fact = json.loads(exported, object_pairs_hook=_unique_fields)
                if uid is not None:
                    ref = fact.get("receipt_sha256") if isinstance(fact, dict) else None
                    if not isinstance(ref, str) or not re.fullmatch(
                        "[0-9a-f]{64}", ref
                    ):
                        raise ValueError("missing receipt reference")
                    with open_directory(
                        "evidence", parent=source_dir, uid=uid
                    ) as evidence:
                        raw = _read_file(evidence, ref + ".json", 8192, uid)
                    if hashlib.sha256(raw).hexdigest() != ref:
                        raise ValueError("source receipt digest mismatch")
                    manifest = json.loads(raw, object_pairs_hook=_unique_fields)
                    if (
                        not isinstance(manifest, dict)
                        or manifest.get("source") != source
                        or manifest.get("effect") != effect
                        or (cycle is not None and manifest.get("cycle") != cycle)
                        or any(
                            manifest.get(k) != fact.get(k)
                            for k in ("scope", "finding", "observed_at", "expires_at")
                        )
                    ):
                        raise ValueError("source receipt contradicts the observation")
                    if effect == "historical_member_adoption":
                        # A single exporter or the adopting process cannot speak for the seven sources.
                        custodian = manifest.get("capture_uid")
                        if (
                            not cycle
                            or type(custodian) is not int
                            or custodian <= 0
                            or custodian == RUNTIME_OWNER
                            or custodian in publisher_uids.values()
                            or custodian in custodians
                        ):
                            raise ValueError("invalid adoption custodian")
                        custodians.add(custodian)
                observations[source] = fact
        if absent is not None:
            raise absent
        return observations


def replace_json(directory, name, obj):
    temporary = ".observation-" + secrets.token_hex(16)
    fd = os.open(
        temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory
    )
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(obj, stream, separators=(",", ":"), sort_keys=True)
            stream.flush()
            group = os.fstat(directory).st_gid
            if os.fstat(stream.fileno()).st_gid != group:
                os.fchown(stream.fileno(), -1, group)
            os.fchmod(stream.fileno(), 0o640)
            os.fsync(stream.fileno())
        os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


@contextmanager
def publication(directory, scope):
    """Serialize each directory's producers and withdraw a superseded positive on failure."""
    if not re.fullmatch("[0-9a-f]{64}", scope):
        raise ValueError("invalid publication scope")
    name = scope + ".json"
    with open_directory(directory, uid=os.geteuid()) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield fd
        except Exception:
            try:
                os.unlink(name, dir_fd=fd)
                os.fsync(fd)
            except FileNotFoundError:
                pass
            raise


def _expired_receipt(data, now):
    """Whether a parsed receipt is a well-formed observation set whose time has run out.

    Only a receipt that was once structurally a receipt is judged by its clock. Anything else is left in place for
    the reader to refuse as invalid; the sweep never deletes on a guess about content it cannot read.
    """
    if not isinstance(data, dict) or set(data) != SOURCES:
        return False
    ends = []
    for fact in data.values():
        end = fact.get("expires_at") if isinstance(fact, dict) else None
        if type(end) is not int:
            return False
        ends.append(end)
    return any(now >= end for end in ends)


def _trusted_entry(directory, name):
    """Open one entry without following a link and apply the guard's owner and permission test to it."""
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        _check_owner(fd, RUNTIME_OWNER)
    finally:
        os.close(fd)


def sweep(directory, now):
    """Remove stale entries from the protected publication directory and say what it did, by count only.

    Under the directory's exclusive producer lock it deletes each receipt that the clock has run out on (a receipt
    any one of whose attestations has expired) and each orphaned `.observation-*` temporary file (a SIGKILL between
    create and rename). Only a receipt with the set's exact structure and integer expiry times is judged by its
    clock; it need not be a positive for any particular effect, and it is not read for what it attests. No live
    producer can be mid-write while the lock is held, so no temporary file here is in use. An entry the runtime's
    trusted owner does not own, or that carries untrusted permissions, is left in place and counted as `untrusted`,
    exactly as the guard's own read refuses it. An entry that is a link, unreadable, oversized, malformed or
    unremovable is left for the reader to refuse and counted as `unreadable`.

    The result can only make a later lookup find nothing, which the guard treats as an absence of evidence, so the
    sweep may cause a false refusal and never a false release: it never creates, renames or rewrites a receipt.
    Returns {"expired": n, "temporary": n, "untrusted": n, "unreadable": n}.
    """
    if os.geteuid() != RUNTIME_OWNER:
        raise ValueError("assembler cannot supply the runtime's trusted owner")
    counts = {"expired": 0, "temporary": 0, "untrusted": 0, "unreadable": 0}
    with open_directory(directory, uid=os.geteuid()) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for name in sorted(os.listdir(fd)):
            kind = "temporary" if TEMPORARY_NAME.fullmatch(name) else None
            if kind is None and not RECEIPT_NAME.fullmatch(name):
                continue
            try:
                try:
                    _trusted_entry(fd, name)
                except ValueError:
                    counts["untrusted"] += 1
                    continue
                if kind is None:
                    if not _expired_receipt(
                        json.loads(_read_file(fd, name, 8192, RUNTIME_OWNER)), now
                    ):
                        continue
                    kind = "expired"
                os.unlink(name, dir_fd=fd)
                counts[kind] += 1
            except OSError, ValueError, RecursionError:
                counts["unreadable"] += 1
        if counts["expired"] or counts["temporary"]:
            os.fsync(fd)
    return counts


def withdraw_stale(directory, now):
    """The number of entries `sweep` removed (expired receipts and orphaned temporary files)."""
    counts = sweep(directory, now)
    return counts["expired"] + counts["temporary"]


def publish(directory, sources, uids, scope, effect, *, cycle=None):
    """Assemble one obligation while holding all independent source locks."""
    if os.geteuid() != RUNTIME_OWNER:
        raise ValueError("assembler cannot supply the runtime's trusted owner")
    with publication(directory, scope) as fd, ExitStack() as locks:
        if isinstance(uids, str):
            uids = json.loads(uids, object_pairs_hook=_unique_fields)
        if (
            not isinstance(uids, dict)
            or set(uids) != SOURCES
            or any(type(uid) is not int or uid < 0 for uid in uids.values())
            or len(set(uids.values())) != len(SOURCES)
            or os.geteuid() in uids.values()
        ):
            raise ValueError("invalid publisher bindings")
        observations = _read_observations(sources, scope, uids, effect, locks, cycle)
        if not verified(observations, scope, effect, time.time()):
            raise ValueError("invalid source observations")
        replace_json(fd, scope + ".json", observations)


def main(argv=None):
    """Compose existing source exports for the estate's read-only dispatch mount."""
    import argparse
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, help="exact obligation scope digest")
    parser.add_argument("--effect", required=True)
    parser.add_argument(
        "--publish-to", type=Path, help="protected runtime bundle directory"
    )
    parser.add_argument(
        "--publisher-uids",
        help="operator-supplied JSON object binding each approved source to its Unix UID",
    )
    parser.add_argument(
        "--observations",
        required=True,
        type=Path,
        help="restricted directory of independent source exports",
    )
    args = parser.parse_args(argv)
    if not re.fullmatch("[0-9a-f]{64}", args.scope):
        parser.error("invalid scope digest")
    if (args.publish_to is None) != (args.publisher_uids is None):
        parser.error("--publish-to and --publisher-uids must be supplied together")
    try:
        if args.publish_to is not None:
            publish(
                args.publish_to,
                args.observations,
                args.publisher_uids,
                args.scope,
                args.effect,
            )
            return
        observations = _read_observations(args.observations, args.scope)
    except OSError, ValueError, RecursionError:
        parser.exit(1, "missing or unreadable source observation\n")
    if not verified(observations, args.scope, args.effect, time.time()):
        parser.exit(1, "source observations do not authorize this obligation\n")
    json.dump(observations, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
