"""Read-only address conflicts across cases, known contacts and mailbox reservations."""

from collections import defaultdict

from applications.identity import collision_key, email_key
from applications.models import Application
from provisioning.models import AddressReservation

from .models import AddressChange, AddressRetention


def contact_claims():
    """One in-memory index for a bounded owner reconciliation or audience review.

    Include former and disputed claims in both directions. This is deliberately
    broader than a current delivery address. Tombstones have no usable address.
    """
    owners, addresses = defaultdict(set), defaultdict(set)
    for rows in (
        Application.objects.values_list("pk", "email_key"),
        AddressChange.objects.values_list("application_id", "new_address"),
        AddressRetention.objects.values_list("application_id", "other_address"),
        (
            (pk, f"{part}@{domain}")
            for pk, part, domain in AddressReservation.objects.values_list(
                "application_id", "local_part", "domain"
            )
            if part and domain
        ),
    ):
        for pk, address in rows:
            if "@" in address:
                owners[collision_key(address)].add(pk)
                addresses[pk].add(email_key(address))
    return owners, addresses
