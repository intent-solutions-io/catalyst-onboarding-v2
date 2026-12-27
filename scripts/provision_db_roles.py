#!/usr/bin/env python
"""Provision the Catalyst database roles (ADR-14, D-17; 6B.6, 026 sections 3 and 6).

Privileged, cluster-level work kept outside the application: it connects with the bootstrap administrator and
creates, idempotently:

  owner      LOGIN, owns tables and functions, runs migrations; CREATEDB in test and development only (test
             databases)
  app        LOGIN, no other attribute; the web, worker and fetcher login
  retention  LOGIN, no other attribute; the separately authorized retention path
  backup     LOGIN, no other attribute; reads every table but the session table, for the backup job (6B.7)
  fetcher    LOGIN, no other attribute; only what the evidence fetch touches (9kg.24)
  source     LOGIN, NOINHERIT, read-only by default, no other attribute; SELECT only, what the django_history source
             observer reads (dy7.9.2)
  capture_identity
             LOGIN, NOINHERIT, read-only by default, no other attribute; SELECT only, what the identity source's
             independent producer reads (dy7.9.3); a different login from `source`
  capture_correspondence
             the same attributes; SELECT only, what the correspondence source's independent producer reads (dy7.9.7); a
             different login from `source` and from `capture_identity`
  capture_agreements
             the same attributes; SELECT only, what the agreements source's independent producer reads (dy7.9.6); a
             different login from every other

None is a superuser, none can create roles, and no role is a member of another. In staging and production the owner role
also becomes the database's owner, which PostgreSQL 15 and later require for creating tables in `public`.

Where the passwords come from:
- test and development: CATALYST_DB_OWNER_PASSWORD, CATALYST_DB_APP_PASSWORD, CATALYST_DB_RETENTION_PASSWORD,
  CATALYST_DB_BACKUP_PASSWORD, CATALYST_DB_FETCHER_PASSWORD, CATALYST_DB_SOURCE_PASSWORD,
  CATALYST_DB_CAPTURE_IDENTITY_PASSWORD, CATALYST_DB_CAPTURE_CORRESPONDENCE_PASSWORD,
  CATALYST_DB_CAPTURE_AGREEMENTS_PASSWORD, CATALYST_DB_CAPTURE_FLASK_HISTORY_PASSWORD, CATALYST_DB_CAPTURE_MEMBERSHIP_PASSWORD, CATALYST_DB_CAPTURE_MAILBOX_PASSWORD and CATALYST_DB_ADMIN_PASSWORD in the environment;
- staging and production: files in CATALYST_SECRETS_DIR named owner_password, app_password, retention_password, backup_password,
  fetcher_password, source_password, capture_identity_password, capture_correspondence_password,
  capture_agreements_password, capture_flask_history_password, capture_membership_password, capture_mailbox_password and admin_password, never the environment (026 section 5).

Production is admitted with staging's rules (9kg.31.11); running it on the production host is an owner-run step of
the host preparation (`9kg.28`). Any other environment is refused.
"""

import os
import sys

import psycopg
from psycopg import sql

ENVIRONMENTS = ("development", "test", "staging", "production")
# The deployments: passwords from per-secret files only, the database taken over by the owner, grants read back.
DEPLOYED = ("staging", "production")
KEYS = (
    "owner",
    "app",
    "retention",
    "backup",
    "fetcher",
    "source",
    "capture_identity",
    "capture_correspondence",
    "capture_agreements",
    "capture_flask_history",
    "capture_membership",
    "capture_mailbox",
)
DEFAULT_NAMES = {
    "owner": "catalyst_owner",
    "app": "catalyst_app",
    "retention": "catalyst_retention",
    "backup": "catalyst_backup",
    "fetcher": "catalyst_fetcher",
    "source": "catalyst_source",
    "capture_identity": "catalyst_capture_identity",
    "capture_correspondence": "catalyst_capture_correspondence",
    "capture_agreements": "catalyst_capture_agreements",
    "capture_flask_history": "catalyst_capture_flask_history",
    "capture_membership": "catalyst_capture_membership",
    "capture_mailbox": "catalyst_capture_mailbox",
}
# dy7.9.2, dy7.9.3: the source observer's and the identity producer's logins inherit nothing, even if a membership were
# ever added by hand.
NOINHERIT = (
    "source",
    "capture_identity",
    "capture_correspondence",
    "capture_agreements",
    "capture_flask_history",
    "capture_membership",
    "capture_mailbox",
)
# dy7.9.2, dy7.9.3, defence in depth: every transaction of these logins starts read-only, whatever its grants say.
READ_ONLY = (
    "source",
    "capture_identity",
    "capture_correspondence",
    "capture_agreements",
    "capture_flask_history",
    "capture_membership",
    "capture_mailbox",
)


def password(key: str, environment: str) -> str:
    if environment not in DEPLOYED:
        return os.environ[f"CATALYST_DB_{key.upper()}_PASSWORD"]
    if f"CATALYST_DB_{key.upper()}_PASSWORD" in os.environ:
        raise SystemExit(
            f"provision_db_roles: CATALYST_DB_{key.upper()}_PASSWORD may not be in the environment in {environment}"
        )
    directory = os.environ.get("CATALYST_SECRETS_DIR", "")
    if not directory.startswith("/"):
        raise SystemExit(
            f"provision_db_roles: {environment} needs CATALYST_SECRETS_DIR (an absolute path)"
        )
    try:
        with open(
            os.path.join(directory, f"{key}_password"), encoding="utf-8"
        ) as handle:
            value = handle.read().rstrip("\r\n")
    except OSError as exc:
        raise SystemExit(
            f"provision_db_roles: {key}_password cannot be read ({type(exc).__name__})"
        ) from None
    if not value:
        raise SystemExit(f"provision_db_roles: {key}_password is empty")
    return value


def check(
    conn,
    names: list[str],
    createdb_role: str | None,
    noinherit: tuple[str, ...] = (),
    read_only: tuple[str, ...] = (),
) -> list[str]:
    """What the docstring promises, read back from the catalogue (PR #66 review): no superuser, no role creation, no
    replication, no RLS bypass, every role can log in, CREATEDB only for the test owner, NOINHERIT for the roles named
    in `noinherit` and a read-only default transaction for those in `read_only` (dy7.9.2), and no memberships."""
    problems = []
    rows = conn.execute(
        "SELECT rolname, rolsuper, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin, rolcreatedb,"
        " rolinherit FROM pg_roles WHERE rolname = ANY(%s)",
        [names],
    ).fetchall()
    if len(rows) != len(set(names)):
        problems.append("a Catalyst role is missing")
    for (
        name,
        superuser,
        createrole,
        replication,
        bypassrls,
        login,
        createdb,
        inherit,
    ) in rows:
        if (
            superuser
            or createrole
            or replication
            or bypassrls
            or not login
            or createdb != (name == createdb_role)
            or inherit == (name in noinherit)
        ):
            problems.append(f"role {name} has unexpected attributes")
    members = conn.execute(
        "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member"
        " WHERE r.rolname = ANY(%s)",
        [names],
    ).fetchone()[0]
    if members:
        problems.append("a Catalyst role is a member of another role")
    for name in read_only:
        settings = conn.execute(
            "SELECT s.setconfig FROM pg_db_role_setting s JOIN pg_roles r ON r.oid = s.setrole"
            " WHERE r.rolname = %s AND s.setdatabase = 0",
            [name],
        ).fetchone()
        if not settings or "default_transaction_read_only=on" not in (
            settings[0] or []
        ):
            problems.append(f"role {name} does not default to read-only transactions")
    return problems


def main() -> int:
    environment = os.environ.get("CATALYST_ENV", "")
    if environment not in ENVIRONMENTS:
        print(
            f"provision_db_roles: only for CATALYST_ENV in {', '.join(ENVIRONMENTS)}",
            file=sys.stderr,
        )
        return 2
    if (
        environment in DEPLOYED
    ):  # refuse every password in the environment before reading any file
        named = [f"CATALYST_DB_{k.upper()}_PASSWORD" for k in (*KEYS, "admin")]
        present = [name for name in named if name in os.environ]
        if present:
            print(
                f"provision_db_roles: {', '.join(present)} may not be in the environment in {environment}",
                file=sys.stderr,
            )
            return 2
    names = {
        key: os.environ.get(f"CATALYST_DB_{key.upper()}_ROLE", DEFAULT_NAMES[key])
        for key in KEYS
    }
    roles = {
        names[key]: (
            password(key, environment),
            ["CREATEDB"] if key == "owner" and environment not in DEPLOYED else [],
            "NOINHERIT" if key in NOINHERIT else "INHERIT",
        )
        for key in KEYS
    }
    with psycopg.connect(
        host=os.environ["CATALYST_DB_HOST"],
        port=os.environ.get("CATALYST_DB_PORT", "5432"),
        dbname=os.environ["CATALYST_DB_NAME"],
        user=os.environ["CATALYST_DB_ADMIN_USER"],
        password=password("admin", environment),
        autocommit=True,
    ) as conn:
        # The statements below carry password hashes; keep them out of the server log either way (PR #66 review).
        conn.execute("SET log_statement = 'none'")
        conn.execute("SET log_min_error_statement = 'panic'")
        for name, (secret, extra, inherit) in roles.items():
            exists = conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", [name]
            ).fetchone()
            attributes = sql.SQL(" ").join(
                [
                    sql.SQL(a)
                    for a in [
                        "LOGIN",
                        "NOSUPERUSER",
                        "NOCREATEROLE",
                        "NOREPLICATION",
                        "NOBYPASSRLS",
                        inherit,
                    ]
                ]
                + [sql.SQL(a) for a in (extra or ["NOCREATEDB"])]
            )
            verb = sql.SQL("ALTER ROLE") if exists else sql.SQL("CREATE ROLE")
            # Hashed here, so the clear password never reaches the server, its log or pg_stat_activity (PR #66 review).
            verifier = conn.pgconn.encrypt_password(
                secret.encode(), name.encode(), b"scram-sha-256"
            ).decode()
            conn.execute(
                sql.SQL("{} {} WITH {} PASSWORD {}").format(
                    verb, sql.Identifier(name), attributes, sql.Literal(verifier)
                )
            )
        for key in READ_ONLY:
            conn.execute(
                sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(
                    sql.Identifier(names[key])
                )
            )
        if environment in DEPLOYED:
            # PostgreSQL 15 and later let only the database's owner create in `public`; the bootstrap administrator
            # created this database, so the migration owner takes it over (6B.5b; tests create their own database).
            database = sql.Identifier(os.environ["CATALYST_DB_NAME"])
            conn.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    database, sql.Identifier(next(iter(roles)))
                )
            )
            # Only the Catalyst roles may connect, and none but the owner may create in `public` (6B.5b review).
            conn.execute(
                sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(
                    database
                )
            )
            conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    database, sql.SQL(", ").join(sql.Identifier(name) for name in roles)
                )
            )
            conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        problems = check(
            conn,
            list(roles),
            next(iter(roles)) if environment not in DEPLOYED else None,
            tuple(names[key] for key in NOINHERIT),
            tuple(names[key] for key in READ_ONLY),
        )
        if environment in DEPLOYED:  # read the database grants back (PR #72 review)
            name, owner = os.environ["CATALYST_DB_NAME"], next(iter(roles))
            if conn.execute(
                "SELECT has_database_privilege('public', %s, 'CONNECT')", [name]
            ).fetchone()[0]:
                problems.append("PUBLIC may still connect")
            if not all(
                conn.execute(
                    "SELECT has_database_privilege(%s, %s, 'CONNECT')", [role, name]
                ).fetchone()[0]
                for role in roles
            ):
                problems.append("a Catalyst role cannot connect")
            if any(
                conn.execute(
                    "SELECT has_schema_privilege(%s, 'public', 'CREATE')", [role]
                ).fetchone()[0]
                for role in roles
                if role != owner
            ):
                problems.append("a role other than the owner may create in public")
        if problems:
            print("provision_db_roles: " + "; ".join(problems), file=sys.stderr)
            return 3
        print(
            f"provision_db_roles: {len(roles)} roles ready: {', '.join(sorted(roles))}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
