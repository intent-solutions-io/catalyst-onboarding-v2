"""Read an operator-prepared single-reply proposal from the protected read-only release mount."""

import json
from uuid import UUID

from workflow.onboarding_receipts import _read_file, _unique_fields, open_directory

from .services import Refused


CUSTODIAN_UID = 0
DIRECTORY = "/run/catalyst-owner-proposals"


def load(message_public_id):
    try:
        message = str(UUID(str(message_public_id)))
        with open_directory(DIRECTORY, uid=CUSTODIAN_UID) as directory:
            raw = _read_file(directory, f"{message}.json", 65536, uid=CUSTODIAN_UID)
        proposal = json.loads(raw, object_pairs_hook=_unique_fields)
        if not isinstance(proposal, dict) or proposal.get("message") != message:
            raise ValueError("message mismatch")
    except (OSError, ValueError, RecursionError) as exc:
        raise Refused("prepared_admission_unavailable") from exc
    return proposal
