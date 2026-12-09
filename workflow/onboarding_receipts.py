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


def verified(observations, scope, effect, now):
    """Every required source must attest the right fact for the exact same obligation."""
    if not isinstance(observations, dict) or set(observations) != SOURCES:
        return False
    for source, finding in required_findings(effect).items():
        fact = observations[source]
        if (
            not isinstance(fact, dict)
            or set(fact)
            != {"scope", "finding", "receipt_sha256", "observed_at", "expires_at"}
            or fact.get("scope") != scope
            or fact.get("finding") != finding
        ):
            return False
        ref = fact.get("receipt_sha256")
        start, end = fact.get("observed_at"), fact.get("expires_at")
        if (
            not isinstance(ref, str)
            or not re.fullmatch("[0-9a-f]{64}", ref)
            or type(start) is not int
            or type(end) is not int
            or not start <= now < end <= start + 900
        ):
            return False
    return True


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
        observations = {}
        for source in sorted(SOURCES):
            uid = publisher_uids[source] if publisher_uids is not None else None
            with open_directory(source, parent=root, uid=uid) as source_dir:
                if locks is not None:
                    # Keep all seven shared locks through the final atomic rename.
                    # Each qualified source uses publication()'s exclusive lock.
                    lock = os.dup(source_dir)
                    locks.callback(os.close, lock)
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                fact = json.loads(
                    _read_file(source_dir, scope + ".json", 2048, uid),
                    object_pairs_hook=_unique_fields,
                )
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
                observations[source] = fact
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
