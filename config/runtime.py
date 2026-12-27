"""Runtime database-role enforcement (ADR-14, D-17): the one contract behind catalyst.E002 and the
connection-time guard.

Each entry point declares what kind of process it is: config/wsgi.py declares "web" unconditionally,
before Django loads, so no environment value can exempt the web path; the worker (S1-T5) will declare
"worker"; the django_history source observer declares "source" (dy7.9.2) and each capture producer
"capture_<dataset>" (dy7.9.3 identity, dy7.9.7 correspondence); anything undeclared (management commands, tests) is
"management". For "web", "worker", "source" and every capture kind,
CatalystConfig.ready() connects a receiver to connection_created, so every new database connection is
checked before any application query runs on it. ready() itself runs no query (Django advises against
it). A refused connection, or one whose check itself fails, is closed before the error propagates;
ImproperlyConfigured names roles only, never passwords. Every new entry point (an ASGI module, the
worker command) must call declare_process: an undeclared process is "management" and is not enforced.
"""

# `source` (dy7.9.2): the django_history observer of the onboarding cycle, a SELECT-only login independent of the
# runtime principal; enforced like web and worker, so it runs as exactly the source role or not at all.
# `capture_identity` (dy7.9.3), `capture_correspondence` (dy7.9.7) and `capture_agreements` (dy7.9.6): each source's independent producer
# (workflow.onboarding_capture), likewise its own SELECT-only login, distinct from the source role and from each other;
# a kind is bound to the role of the same name.
CAPTURE_KINDS = frozenset(
    {
        "capture_identity",
        "capture_correspondence",
        "capture_agreements",
        "capture_flask_history",
        "capture_membership",
        "capture_mailbox",
    }
)
ENFORCED_KINDS = frozenset({"web", "worker", "source"}) | CAPTURE_KINDS
# `reconcile` (9kg.49, RD-1): the owner-run post-restore step, declared in code by its command; it may read the
# mailbox's Sent folder and nothing else of the mail host, and is never role-enforced (it connects as the owner).
# `supply_correspondence` (dy7.9.13): the supplier of the correspondence source's Sent-folder listing
# (workflow.onboarding_sent_supplier). It holds a mailbox credential and no database login and opens no database
# connection, so there is no role to enforce; like `reconcile` it may read the Sent folder only, and the kind is declared in
# code by its entry point so the mail host's allow-list (config.guards.MAIL_KINDS) judges it by what it is.
# `supply_agreements` (dy7.9.6): the supplier of the agreements source's envelope listing
# (workflow.onboarding_agreements_supplier). It holds a provider token of its own and no database login, opens no database
# connection and only reads the agreement service, by three exchanges: `GET /envelope`, `GET /envelope/{reference}` and
# `POST /envelope/get-many` (a read; its narrow view of agreements.provider has no other method), so there is no role to
# enforce.
# `supply_custody` (dy7.9.20): the supplier of the agreements source's custody listing
# (workflow.onboarding_custody_supplier). It measures the sealed agreement files read-only (the unit grants it read access to the
# custody directory and nothing else), holds no database login and no key, opens no database connection and has no network,
# so there is no role to enforce.
# `supply_identity` (dy7.9.21): the supplier of the identity source's mail-host listing
# (workflow.onboarding_mailhost_supplier). It holds a mail-host API key and no database login, opens no database connection
# and only reads the mail host, by two literal GETs (the mailbox list and the forwarder list of one domain), so there is no
# role to enforce. It is not one of the mail kinds: it never signs in to a mailbox.
SUPPLY_KINDS = frozenset(
    {
        "supply_correspondence",
        "supply_agreements",
        "supply_custody",
        "supply_identity",
    }
)
KINDS = ENFORCED_KINDS | SUPPLY_KINDS | {"management", "reconcile"}

_declared = {"kind": "management"}


def declare_process(kind: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"unknown process kind {kind!r}")
    _declared["kind"] = kind


def process_kind() -> str:
    return _declared["kind"]


def role_problems(cursor, kind: str, roles) -> list[str]:
    """No process may connect as a superuser; a web or worker process must connect as exactly the
    application role, the fetcher (a worker with CATALYST_PROCESS_ROLE=fetcher, 9kg.24) as exactly the fetcher
    role, and the source observer (kind `source`, dy7.9.2) as exactly the source role; none may be a member of the
    owner or retention role, nor the fetcher or the source observer of the application role. `cursor` is any DB-API
    cursor with %s parameters (Django's or psycopg's)."""
    from django.conf import settings

    fetcher = (
        kind == "worker" and getattr(settings, "CATALYST_PROCESS_ROLE", "") == "fetcher"
    )
    expected_key = (
        kind
        if kind == "source" or kind in CAPTURE_KINDS
        else "fetcher"
        if fetcher
        else "app"
    )
    narrow = expected_key != "app"
    cursor.execute(
        "SELECT current_user, rolsuper, pg_has_role(current_user, %s, 'MEMBER'), pg_has_role(current_user, %s, 'MEMBER'),"
        " pg_has_role(current_user, %s, 'MEMBER') FROM pg_catalog.pg_roles WHERE rolname = current_user",
        [roles["owner"], roles["retention"], roles["app"]],
    )
    user, is_superuser, owner_member, retention_member, app_member = cursor.fetchone()
    problems = []
    if is_superuser:
        problems.append(f"connects as superuser {user!r}")
    if kind in ENFORCED_KINDS:
        # A later `capture_<dataset>` kind is named from its own key, so adding one needs no edit here.
        name = {
            "source": "the source role",
            "fetcher": "the fetcher role",
            "app": "the application role",
        }.get(expected_key) or (
            f"the {expected_key.removeprefix('capture_').replace('_', ' ')} capture role"
        )
        if user != roles[expected_key]:
            problems.append(
                f"{kind} process connects as {user!r}, not {name} {roles[expected_key]!r}"
            )
        elif owner_member or retention_member or (narrow and app_member):
            problems.append(f"{name} {user!r} is a member of a broader role")
        elif kind == "source" or kind in CAPTURE_KINDS:
            # dy7.9.2: the source login (and dy7.9.3 the capture login) inherits nothing at all, so no grant can reach it through any membership.
            cursor.execute(
                "SELECT count(*) FROM pg_catalog.pg_auth_members m JOIN pg_catalog.pg_roles r ON r.oid = m.member"
                " WHERE r.rolname = current_user"
            )
            if cursor.fetchone()[0]:
                problems.append(f"{name} {user!r} is a member of another role")
    return problems


def enforce_on_connect(sender, connection, **kwargs):
    """connection_created receiver: refuse the connection before the process uses it."""
    kind = process_kind()
    if kind not in ENFORCED_KINDS:
        return
    from django.conf import settings
    from django.core.exceptions import ImproperlyConfigured

    try:
        with connection.cursor() as cursor:
            problems = role_problems(cursor, kind, settings.CATALYST_DB_ROLES)
    except BaseException:
        connection.close()  # fail closed: an unchecked connection is never left open for a retry to reuse
        raise
    if problems:
        connection.close()
        raise ImproperlyConfigured(
            f"Catalyst refuses the database connection {connection.alias!r}: "
            + "; ".join(problems)
        )
