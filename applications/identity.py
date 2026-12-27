"""The applicant identity key (005 S1.3; POL-01 PROPOSED default, owner may change it).

The key is the whole address, trimmed, Unicode-normalized (NFKC) and case-folded, with an
internationalized domain converted to its ASCII (IDNA) form. Plus-addressing is not folded, so
`ada+x@example.test` and `ada@example.test` are different identities. The address as typed is kept
separately for sending.
"""

import unicodedata


def email_key(address: str) -> str:
    normalized = unicodedata.normalize("NFKC", address.strip()).casefold()
    local, sep, domain = normalized.rpartition("@")
    if not sep or not local or not domain:
        raise ValueError("not an email address")
    try:
        ascii_domain = domain.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("the domain cannot be converted to its ASCII form") from exc
    return f"{local}@{ascii_domain}"


def lock_recipient(address):
    """Both confirmation services lock the normalized destination after the case, until commit."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            [email_key(address)],
        )


def current_address_cases(address):
    """Read current recipient claims through the case relation. A case keeps its original intake key."""
    from django.db.models import OuterRef, Q, Subquery
    from .models import Application, OPEN_STAGES

    key = email_key(address)
    if not hasattr(Application, "address_changes"):
        return Application.objects.filter(stage__in=OPEN_STAGES, email_key=key)
    changes = Application._meta.get_field("address_changes").related_model
    latest = changes.objects.filter(
        application_id=OuterRef("pk"), state="confirmed"
    ).order_by("-resolved_at", "-id")
    return (
        Application.objects.filter(stage__in=OPEN_STAGES)
        .annotate(moved_to=Subquery(latest.values("new_address")[:1]))
        .filter(Q(moved_to__iexact=key) | Q(moved_to__isnull=True, email_key=key))
    )


# These equivalences are solely for detecting collisions. Never merge cases or
# choose a recipient on the strength of this key.
GOOGLE_MAIL_DOMAINS = ("gmail.com", "googlemail.com")


def collision_key(address):
    local, domain = email_key(address).rsplit("@", 1)
    if domain in GOOGLE_MAIL_DOMAINS:
        local = local.partition("+")[0].replace(".", "")
        domain = GOOGLE_MAIL_DOMAINS[0]
    return f"{local}@{domain}"


def contact_claims():
    """One in-memory index for a bounded owner reconciliation or audience review.

    Include former and disputed claims in both directions. This is deliberately
    broader than a current delivery address. Tombstones have no usable address.
    """
    from collections import defaultdict
    from .models import Application
    from correspondence.models import AddressChange, AddressRetention
    from provisioning.models import AddressReservation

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
