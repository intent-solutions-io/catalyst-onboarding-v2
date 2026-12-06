"""Evaluate independently collected, case- and effect-bound source observations.

The protected estate collector supplies the observations. The worker only reads them.
No field supplied by an applicant, a model or the job itself can attest to a source.
"""

import hashlib
import json
import os
import re
import stat


def digest(value):
    return hashlib.sha256(
        json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()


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
SERVICE = {"service_correspondence", "identity_confirmation", "withdrawal_confirmation"}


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


def _read_observations(directory, scope):
    """Read bounded regular exports from the designated source directories.

    The commissioning operator establishes publisher ownership and mount provenance.
    A link, device or incomplete transfer cannot stand in for an exported receipt.
    """
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    root = os.open(directory, directory_flags)
    try:
        observations = {}
        for source in sorted(SOURCES):
            source_dir = os.open(source, directory_flags, dir_fd=root)
            try:
                fd = os.open(
                    scope + ".json",
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=source_dir,
                )
                try:
                    meta = os.fstat(fd)
                    if not stat.S_ISREG(meta.st_mode) or meta.st_size > 2048:
                        raise ValueError("invalid source export")
                    contents = os.read(fd, 2049)
                    if len(contents) != meta.st_size:
                        raise ValueError("incomplete source export")
                    observations[source] = json.loads(contents)
                finally:
                    os.close(fd)
            finally:
                os.close(source_dir)
        return observations
    finally:
        os.close(root)


def main(argv=None):
    """Compose existing source exports for the estate's read-only dispatch mount."""
    import argparse
    import sys
    import time
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, help="exact obligation scope digest")
    parser.add_argument("--effect", required=True)
    parser.add_argument(
        "--observations",
        required=True,
        type=Path,
        help="restricted directory of independent source exports",
    )
    args = parser.parse_args(argv)
    if not re.fullmatch("[0-9a-f]{64}", args.scope):
        parser.error("invalid scope digest")
    try:
        observations = _read_observations(args.observations, args.scope)
    except OSError, ValueError, RecursionError:
        parser.exit(1, "missing or unreadable source observation\n")
    if not verified(observations, args.scope, args.effect, time.time()):
        parser.exit(1, "source observations do not authorize this obligation\n")
    json.dump(observations, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
