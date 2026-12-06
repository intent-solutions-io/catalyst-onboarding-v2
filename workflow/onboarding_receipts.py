"""Evaluate independently collected, case- and effect-bound source observations.

The protected estate collector supplies the observations. The worker only reads them.
No field supplied by an applicant, a model or the job itself can attest to a source.
"""

import hashlib
import json
import re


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
    observations = {}
    try:
        for source in sorted(SOURCES):
            path = args.observations / source / (args.scope + ".json")
            with path.open("rb") as stream:
                contents = stream.read(2049)
            if len(contents) > 2048:
                raise ValueError
            observations[source] = json.loads(contents)
    except OSError, ValueError, RecursionError:
        parser.exit(1, "missing or unreadable source observation\n")
    if not verified(observations, args.scope, args.effect, time.time()):
        parser.exit(1, "source observations do not authorize this obligation\n")
    json.dump(observations, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
