# bbl.14.1 (owner decision 2026-12-11): the third credential mode, `one_time_link`. The worker keeps its proven round
# (generate, set, prove by an IMAP login) and the welcome carries a one-time link; the password waits, sealed
# (provisioning.reveal), in `reveal_ciphertext` until the link's page shows it once. Runs as the migration owner.
#
# Inert on its own: no setting selects the mode yet, so no row carries either new column. Both columns are nullable, so
# the release before this one, which never names them, keeps inserting and updating valid rows.
#
# The trigger of 0004/0008 is replaced (the audited erasure branch preserved the way 0008 does) so that the database,
# not the application, keeps the secret short-lived and the reveal single:
# - `revealed_at` is write-once, and is set only by the UPDATE that completes a live (invited or presented) series;
# - `reveal_ciphertext` is armed exactly once, by the worker's result write: from NULL to a value only when the row is a
#   one_time_link series, was never revealed, and moves from a state before the link was live (invitation_pending,
#   invitation_sending, set_pending) to `invited`. After that it may only become NULL. A row cleared in place (still
#   invited or presented, ciphertext NULL) cannot be re-armed because its old state is not a pre-link state, and a live
#   link row may not move back to a pre-link state, which would let it be armed again. A settled series is already
#   immutable (0004), so a cleared terminal row cannot be re-armed either;
# - BEFORE the row is written, any state other than invited or presented has its ciphertext set to NULL. The trigger is
#   BEFORE UPDATE (0004), so the assignment to NEW takes effect and is what the CHECK sees: the database destroys the
#   ciphertext on every state exit (reveal, supersede, cancel, closure, restore review, expiry) without any caller
#   remembering to. Expiry is the one exit that is not automatic: a series past `expires_at` keeps its ciphertext until
#   the `setup_expire` job moves it to `expired` (a health alarm for a late one arrives with bbl.14.5).
# The trigger is a guard against bugs and partial write primitives (a mistaken UPDATE, a replayed or truncated write, an
# injected statement that cannot name every column); it is not a defence against a compromised application role, which
# can still read what it may select and write what it may update. A row inserted directly is held by the CHECKs alone
# (ciphertext only on a live link row, revealed_at only on a completed one).
#
# `setup_invited_has_token` also exempts a one_time_link series in `set_pending` (the worker commits set_pending before
# the token exists so a timed-out round can be swept; the token, expiry and ciphertext arrive in the one UPDATE to
# `invited`). Every row the previous release writes is held to the rule as before.
#
# Erasure: a subject whose credential setups still hold a sealed password is refused (CE012), the gate being generated
# into the erase function (erasure.catalog), so this migration rebuilds the erasure functions as 0010 does.
#
# Grants: the application role may UPDATE exactly the two new columns (it already has whole-table SELECT and INSERT).
# The source observer's role reads this table by column and its ORM reads select every model column, so it gets
# `revealed_at` (a time, like the neighbouring completed_at) and never `reveal_ciphertext`; CredentialSetupManager
# defers that column so a whole-row read never names it. The reverse revokes exactly these privileges. Reversing the
# migration drops both columns and so destroys every sealed password; nothing but a reissue recovers a link.
#
# Ordering against workflow 0009 (the source role's grants): this migration used to depend on 0009 because 0009's reverse
# revoked the whole table for that role and so would have dropped the `revealed_at` grant on a reverse and reapply of the
# graph. 0009's reverse now revokes only the columns it granted (bbl.14.4), so neither migration disturbs the other's
# grant and no order between them is needed.
import importlib

from django.conf import settings
from django.db import migrations, models

from erasure import catalog

SETUP = "provisioning_credentialsetup"
COLUMNS = ("reveal_ciphertext", "revealed_at")
SOURCE_COLUMNS = ("revealed_at",)

previous = importlib.import_module("provisioning.migrations.0008_credential_setup_mode")

BODY_WITH_REVEAL = """
    BEGIN
      IF TG_OP = 'DELETE'
         OR (NEW.id, NEW.public_id, NEW.request_id, NEW.series, NEW.recipient, NEW.mode, NEW.created_at)
            IS DISTINCT FROM (OLD.id, OLD.public_id, OLD.request_id, OLD.series, OLD.recipient, OLD.mode, OLD.created_at)
         OR (OLD.token_sha256 <> '' AND NEW.token_sha256 IS DISTINCT FROM OLD.token_sha256)
         OR (OLD.completed_at IS NOT NULL AND NEW.completed_at IS DISTINCT FROM OLD.completed_at)
         OR (OLD.state IN ('completed', 'expired', 'cancelled', 'superseded', 'invitation_failed')
             AND NEW.state IS DISTINCT FROM OLD.state)
         OR (OLD.state IN ('invitation_uncertain', 'set_uncertain') AND NEW.state NOT IN (OLD.state, 'superseded')) THEN
        RAISE EXCEPTION 'credential setup: % refused (identity and token are fixed; a settled series is final)', TG_OP
          USING ERRCODE = 'insufficient_privilege';
      END IF;
      IF (OLD.revealed_at IS NOT NULL AND NEW.revealed_at IS DISTINCT FROM OLD.revealed_at)
         OR (NEW.revealed_at IS NOT NULL AND OLD.revealed_at IS NULL
             AND NOT (OLD.state IN ('invited', 'presented') AND NEW.state = 'completed'))
         OR (NEW.reveal_ciphertext IS NOT NULL
             AND NEW.reveal_ciphertext IS DISTINCT FROM OLD.reveal_ciphertext
             AND NOT (OLD.reveal_ciphertext IS NULL
                      AND OLD.revealed_at IS NULL
                      AND NEW.mode = 'one_time_link'
                      AND NEW.state = 'invited'
                      AND OLD.state IN ('invitation_pending', 'invitation_sending', 'set_pending')))
         OR (NEW.mode = 'one_time_link'
             AND OLD.state IN ('invited', 'presented')
             AND NEW.state IN ('invitation_pending', 'invitation_sending', 'set_pending')) THEN
        RAISE EXCEPTION 'credential setup: % refused (the reveal is written once and the sealed password is never replaced)', TG_OP
          USING ERRCODE = 'insufficient_privilege';
      END IF;
      IF NEW.state NOT IN ('invited', 'presented') THEN
        NEW.reveal_ciphertext := NULL;
      END IF;
      RETURN NEW;
    END"""


def _app_and_source(schema_editor):
    return (
        schema_editor.quote_name(settings.CATALYST_DB_ROLES["app"]),
        schema_editor.quote_name(settings.CATALYST_DB_ROLES["source"]),
    )


def _list(schema_editor, columns):
    return ", ".join(schema_editor.quote_name(c) for c in columns)


def grant_forward(apps, schema_editor):
    source_name = settings.CATALYST_DB_ROLES["source"]
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [source_name])
        if cursor.fetchone() is None:
            raise RuntimeError(
                f"the source role {source_name!r} does not exist: run scripts/provision_db_roles.py, then migrate"
            )
    app, source = _app_and_source(schema_editor)
    schema_editor.execute(
        f"GRANT UPDATE ({_list(schema_editor, COLUMNS)}) ON TABLE {SETUP} TO {app}"
    )
    schema_editor.execute(
        f"GRANT SELECT ({_list(schema_editor, SOURCE_COLUMNS)}) ON TABLE {SETUP} TO {source}"
    )


def grant_reverse(apps, schema_editor):
    app, source = _app_and_source(schema_editor)
    schema_editor.execute(
        f"REVOKE UPDATE ({_list(schema_editor, COLUMNS)}) ON TABLE {SETUP} FROM {app}"
    )
    schema_editor.execute(
        f"REVOKE SELECT ({_list(schema_editor, SOURCE_COLUMNS)}) ON TABLE {SETUP} FROM {source}"
    )


def _rebuild(schema_editor, reveal_present):
    """Regenerate the erase functions and the checker from the catalog for the columns that exist at this point
    (`reveal_present` False on the way back, before the columns are dropped), as 0010 does."""
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public'"
        )
        existing = {}
        for table, column in cursor.fetchall():
            if reveal_present or not (table == SETUP and column in COLUMNS):
                existing.setdefault(table, set()).add(column)
        cursor.execute(
            "SELECT quote_literal(%s)", [settings.CATALYST_DB_ROLES["retention"]]
        )
        retention = cursor.fetchone()[0]
    schema_editor.execute(catalog.checker_sql(retention, existing), params=None)
    schema_editor.execute(catalog.erase_sql(retention, existing), params=None)
    schema_editor.execute(
        catalog.erase_sql(retention, existing, replay=True), params=None
    )


def rebuild_forward(apps, schema_editor):
    _rebuild(schema_editor, reveal_present=True)


def rebuild_reverse(apps, schema_editor):
    _rebuild(schema_editor, reveal_present=False)


class Migration(migrations.Migration):
    dependencies = [
        ("provisioning", "0010_community_protection"),
        ("erasure", "0008_model_handoff_evidence"),
    ]

    operations = [
        migrations.AddField(
            model_name="credentialsetup",
            name="reveal_ciphertext",
            field=models.BinaryField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="credentialsetup",
            name="revealed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="credentialsetup",
            name="mode",
            field=models.CharField(
                choices=[
                    ("set_your_own", "Set Your Own"),
                    ("one_time_password", "One Time Password"),
                    ("one_time_link", "One Time Link"),
                ],
                db_default="set_your_own",
                default="set_your_own",
                max_length=24,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="credentialsetup", name="setup_mode_valid"
        ),
        migrations.AddConstraint(
            model_name="credentialsetup",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("mode__in", ["set_your_own", "one_time_password", "one_time_link"])
                ),
                name="setup_mode_valid",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="credentialsetup", name="setup_invited_has_token"
        ),
        migrations.AddConstraint(
            model_name="credentialsetup",
            constraint=models.CheckConstraint(
                condition=models.Q(("mode", "one_time_password"))
                | (
                    models.Q(("mode", "one_time_link"))
                    & models.Q(("state", "set_pending"))
                )
                | ~models.Q(
                    ("state__in", ["invited", "presented", "set_pending", "completed"])
                )
                | (
                    ~models.Q(("token_sha256", ""))
                    & models.Q(("expires_at__isnull", False))
                ),
                name="setup_invited_has_token",
            ),
        ),
        migrations.AddConstraint(
            model_name="credentialsetup",
            constraint=models.CheckConstraint(
                condition=models.Q(("reveal_ciphertext__isnull", True))
                | (
                    models.Q(("mode", "one_time_link"))
                    & models.Q(("state__in", ["invited", "presented"]))
                ),
                name="setup_reveal_ciphertext_live",
            ),
        ),
        migrations.AddConstraint(
            model_name="credentialsetup",
            constraint=models.CheckConstraint(
                condition=models.Q(("revealed_at__isnull", True))
                | (
                    models.Q(("mode", "one_time_link"))
                    & models.Q(("state", "completed"))
                ),
                name="setup_revealed_consistent",
            ),
        ),
        migrations.RunPython(
            previous._replace(BODY_WITH_REVEAL),
            previous._replace(previous.BODY_WITH_MODE),
        ),
        migrations.RunPython(grant_forward, grant_reverse),
        migrations.RunPython(rebuild_forward, rebuild_reverse),
    ]
