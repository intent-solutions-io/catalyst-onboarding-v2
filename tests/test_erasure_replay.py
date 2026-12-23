"""9kg.25: the durable erasure record is replayed after a restore (026 section 6 option d; 029 section 6.2.1;
TEST-P6-29), so restoring an older backup never brings an erased person back.

Proved with a real backup, erasures after it, a real restore into a fresh database and the replay command as the
retention login; the post-restore review and lift run as the owner. Tests commit through their own connections and
rely on the privileged reset (tests/conftest.py); a restored database is dropped by the test that made it.
"""

import json
import os
import sys
import uuid

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from psycopg import errors

from applications.models import Application
from config import backup
from erasure import catalog, record, replay, service
from tests import support
from tests.test_backup_commands import (
    admin,
    drop,
    new_database,
    run_backup,
    run_restore,
)
from tests.test_custody_encryption import custody  # noqa: F401  (fixture)
from tests.test_erasure import (  # noqa: F401  (the `decided` fixture)
    AUTHORITY,
    DECIDED,
    KEY,
    REASON,
    Crash,
    decided,
    erase,
    owner_scan,
    raises_sqlstate,
    subject,
)
from tests.test_inbound import mailbox, tls  # noqa: F401 (isolated provider fixtures)
from tests.test_outbound import ready, p2  # noqa: F401 (native verified case)
from tests.test_post_restore import LIFT, SENT
from tests.test_post_restore import post_restore as run_post_restore
from workflow import journal
from workflow.models import PendingAction

ROLES = settings.CATALYST_DB_ROLES
REPLAY_PROBE = """
import json, sys
import django
django.setup()
from erasure import registry
registry.REGISTRY = json.loads(sys.argv[1])
from django.core.management import call_command
call_command("catalyst_erasure_replay", "--expect-head", sys.argv[2])
"""
SIGNATURE = "public.catalyst_erase_replay(uuid, text, text, text[], text)"


def replay_command(database, head, role="retention"):
    """The replay command in its own process, as `role`, with a decided synthetic registry (the shipped one is not)."""
    return support.run(
        [sys.executable, "-c", REPLAY_PROBE, json.dumps(DECIDED), head],
        timeout=120,
        CATALYST_DB_NAME=database,
        CATALYST_DB_USER=ROLES[role],
        CATALYST_DB_PASSWORD=os.environ[f"CATALYST_DB_{role.upper()}_PASSWORD"],
        CATALYST_ERASURE_KEY=KEY,
    )


def printed(result) -> dict:
    return json.loads(result.stdout.strip().splitlines()[-1])


def place_hold(committed):
    committed.connect("owner", autocommit=True).execute(
        "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref, created_at)"
        " VALUES (%s, %s, 'restore hold (test)', 'catalyst_restore', now())",
        list(backup.RESTORE_HOLD),
    )


def queued_work(app):
    return PendingAction.objects.create(
        kind="send_verification",
        subject_type="application",
        subject_id=app.public_ref,
        idempotency_key=f"sv:{uuid.uuid4()}",
        status="queued",
    )


def test_9kg_25_a_restore_of_an_older_backup_replays_every_later_erasure_and_nothing_brings_the_person_back(
    privileged_reset, decided, tmp_path
):
    # At the backup: one person still open with work queued (as a person usually is when the backup runs), one only
    # invited (under invitation-only intake she applies after the backup), and a control nobody erases.
    grace = subject("grace@example.test", "Grace Example", stage="submitted")
    work = queued_work(grace)
    owner = privileged_reset.connect("owner", autocommit=True)
    invitation_ref = owner.execute(
        "INSERT INTO applications_invitation (public_id, email_key, issued_by, note, expires_at)"
        " VALUES (gen_random_uuid(), 'opal@example.test', 'owner', 'Invited: Opal Example', now() + interval '7 days') RETURNING public_id"
    ).fetchone()[0]
    subject("ruth@example.test", "Ruth Control")
    sets, custody = tmp_path / "sets", tmp_path / "custody"
    sets.mkdir()
    custody.mkdir(mode=0o700)
    # A running deployment initializes the effect journal before taking a recoverable backup.
    journal.ensure_genesis()
    assert journal.head()[0] > 0
    result = run_backup(sets, custody)
    assert result.returncode == 0, result.stderr
    # After this backup, each request names its own scope: the closed case, the exact invitation
    # and an applicant absent from the backup.
    journal.append(
        "application_closed",
        f"application:{grace.public_ref}",
        {"outcome": "withdrawn", "phase": "done"},
    )
    Application.objects.filter(pk=grace.pk).update(stage="withdrawn")
    PendingAction.objects.filter(pk=work.pk).update(status="done")
    iris = subject("iris@example.test", "Iris Later")
    for ref in (grace.public_ref, invitation_ref, iris.public_ref):
        assert erase(privileged_reset, ref).status == "erased"
    head = record.head_string()
    database = new_database()
    sent = tmp_path / "sent"
    sent.mkdir()
    env = {**SENT, "CATALYST_TEST_SENT_DIR": str(sent)}
    try:
        result = run_restore(database, sets / "set", tmp_path / "restored")
        assert result.returncode == 0, result.stderr
        with admin(
            database
        ) as conn:  # the negative control: restored as it was, the erased are back
            assert owner_scan(conn, "grace@example.test", "Opal Example")
        refused, _ = run_post_restore(db=database, replayed=False, **env)
        assert (
            refused.returncode == 1
            and "erasure replay missing (unreplayed)" in refused.stderr
        ), refused.stderr
        # Missing or stale evidence refuses and writes no marker: `none` while erasures exist, a head the journal lacks.
        identity, seq, _ = head.split(":")
        for bad in ("none", f"{identity}:{int(seq) + 50}:{'0' * 64}"):
            result = replay_command(database, bad)
            assert (
                result.returncode == 1
                and "erasure replay refused: record_journal_mismatch" in result.stderr
            ), bad
        for role in ("owner", "app"):
            result = replay_command(database, head, role=role)
            assert (
                result.returncode == 1 and "not_the_retention_role" in result.stderr
            ), result.stderr
        assert replay.current_state() == "unreplayed"

        result = replay_command(database, head)
        assert result.returncode == 0, result.stderr
        report = printed(result)
        assert (
            report["subjects"],
            report["erased"],
            report["already"],
            report["absent"],
        ) == (3, 2, 0, 1)
        assert (
            report["matched_by_key"] == 0 and report["open"] == []
        )  # Opal is found through the authorized invitation reference
        assert (
            "example.test" not in result.stdout and "Example" not in result.stdout
        )  # references and counts only
        assert replay.current_state() == "replayed"
        with admin(database) as conn:
            assert {
                k.split(":")[0]
                for k in owner_scan(
                    conn, "grace", "opal", "Grace Example", "Opal Example"
                )
            } == {"correspondence_inboundmessage"}
            assert owner_scan(
                conn, "ruth@example.test", "Ruth Control"
            )  # the control is untouched
            stage = conn.execute(
                "SELECT stage, email_key FROM applications_application WHERE public_ref = %s",
                [grace.public_ref],
            ).fetchone()
            assert stage == (
                "submitted",
                f"erased:{grace.public_ref}",
            )  # open, as at the backup, until the review
            assert conn.execute(
                "SELECT status FROM workflow_pendingaction WHERE id = %s", [work.pk]
            ).fetchone() == ("queued",)
        second = replay_command(
            database, head
        )  # a second replay changes nothing and is harmless
        assert second.returncode == 0, second.stderr
        # Both named records are tombstones now. Iris is absent.
        assert (
            printed(second)["erased"],
            printed(second)["already"],
            printed(second)["absent"],
        ) == (0, 2, 1)

        # The review replays Grace's closure, cancels her work, opens nothing for the erased and reaches reconciled. It
        # runs without the erasure key (it reads the providers); the lift verifies the marker with it.
        reviewed, review = run_post_restore(
            db=database, replayed=False, **env, CATALYST_ERASURE_KEY=""
        )
        assert reviewed.returncode == 0, reviewed.stderr
        assert (
            review["erased_subjects"],
            review["erased_subjects_open"],
            review["erased_actions_cancelled"],
        ) == (1, 0, 1)
        assert review["effects"]["blocked"] == [] and review["effect_items_open"] == []
        with admin(database) as conn:
            assert conn.execute(
                "SELECT stage FROM applications_application WHERE public_ref = %s",
                [grace.public_ref],
            ).fetchone() == ("withdrawn",)
            assert conn.execute(
                "SELECT status, last_error FROM workflow_pendingaction WHERE id = %s",
                [work.pk],
            ).fetchone() == ("cancelled", "subject_erased")
            live = conn.execute(
                "SELECT count(*) FROM workflow_pendingaction WHERE subject_id = ANY(%s)"
                " AND status IN ('queued', 'running', 'held', 'uncertain')",
                [[grace.public_ref]],
            ).fetchone()[0]
            items = conn.execute(
                "SELECT count(*) FROM correspondence_staffitem i JOIN applications_application a"
                " ON a.id = i.application_id WHERE a.public_ref = ANY(%s)",
                [[grace.public_ref]],
            ).fetchone()[0]
            assert (live, items) == (
                0,
                0,
            )  # no job and no staff item reaches an erased person
            assert {
                k.split(":")[0]
                for k in owner_scan(
                    conn, "grace", "opal", "Grace Example", "Opal Example"
                )
            } == {"correspondence_inboundmessage"}
        keyless, _ = run_post_restore(
            *LIFT, db=database, replayed=False, **env, CATALYST_ERASURE_KEY=""
        )
        assert (
            keyless.returncode == 1
            and "erasure replay missing (key_missing)" in keyless.stderr
        ), keyless.stderr
        lifted, outcome = run_post_restore(*LIFT, db=database, replayed=False, **env)
        assert lifted.returncode == 0 and outcome == {"hold": "lifted"}, lifted.stderr
    finally:
        drop(database)


def test_9kg_25_only_the_retention_role_runs_the_replay_function_and_only_under_the_restore_hold(
    privileged_reset, decided
):
    assert catalog.RESTORE_HOLD_ROW == backup.RESTORE_HOLD
    owner = privileged_reset.connect("owner", autocommit=True)
    rights = dict(
        owner.execute(
            f"SELECT r.role, has_function_privilege(r.role, '{SIGNATURE}', 'EXECUTE')"
            " FROM unnest(%s::text[]) AS r(role)",
            [[ROLES["app"], ROLES["fetcher"], ROLES["backup"], ROLES["retention"]]],
        ).fetchall()
    )
    assert rights == {
        ROLES["app"]: False,
        ROLES["fetcher"]: False,
        ROLES["backup"]: False,
        ROLES["retention"]: True,
    }
    assert (
        owner.execute(
            f"SELECT has_function_privilege('public', '{SIGNATURE}', 'EXECUTE')"
        ).fetchone()[0]
        is False
    )
    grace = subject(stage="submitted")
    queued_work(grace)
    call = "SELECT public.catalyst_erase_replay(%s, %s, %s, %s)"
    args = [grace.public_ref, AUTHORITY, REASON, list(registry_classes())]
    retention = privileged_reset.connect("retention")
    # The erase function refuses an open subject with work queued; the replay variant refuses without the hold.
    raises_sqlstate(
        "CE003", retention, "SELECT public.catalyst_erase(%s, %s, %s, %s)", args
    )
    raises_sqlstate("CE008", retention, call, args)
    raises_sqlstate(
        "CE007", privileged_reset.connect("owner"), call, args
    )  # its owner may call it, and is refused
    app_conn = privileged_reset.connect("app")
    with pytest.raises(errors.InsufficientPrivilege):
        app_conn.execute(call, args)
    app_conn.rollback()
    with pytest.raises(
        errors.InsufficientPrivilege
    ):  # the application role can never plant the hold (workflow 0006)
        app_conn.execute(
            "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref)"
            " VALUES (%s, %s, 'planted', 'catalyst_restore|x:1:y')",
            list(backup.RESTORE_HOLD),
        )
    app_conn.rollback()
    place_hold(privileged_reset)
    result = retention.execute(call, args).fetchone()[0]
    retention.commit()
    assert result["status"] == "erased" and result["changed"] > 0
    assert {
        k.split(":")[0]
        for k in owner_scan(owner, "grace@example.test", "Grace Example")
    } == {"correspondence_inboundmessage"}
    assert "linked_mail_review" in result["retained"]
    audit = (
        privileged_reset.connect("retention", autocommit=True)
        .execute(
            "SELECT authority, reason_code, actor FROM erasure_erasureaudit WHERE subject_ref = %s",
            [grace.public_ref],
        )
        .fetchall()
    )
    assert audit == [
        (AUTHORITY, REASON, ROLES["retention"])
    ]  # the same audited path, the same login


def registry_classes():
    from erasure import registry

    return registry.anonymized_classes(DECIDED)


def test_9kg_25_missing_corrupt_or_stale_erasure_evidence_keeps_the_restore_held(
    privileged_reset, decided, settings
):
    grace = subject()
    erase(privileged_reset, grace.public_ref)
    head = record.head_string()
    replay.mark(
        journal.read(), KEY.encode()
    )  # a marker from before this hold (an earlier restore or drill)
    place_hold(privileged_reset)
    placed = (
        privileged_reset.connect("owner", autocommit=True)
        .execute(
            "SELECT created_at FROM workflow_automationpause WHERE subject_type = 'system'"
        )
        .fetchone()[0]
    )
    assert (
        replay.current_state(since=placed) == "unreplayed"
    )  # security review of PR #103, finding 2
    conn = privileged_reset.connect("retention")
    settings.CATALYST_ERASURE_KEY = (
        ""  # the key is not mounted: nothing can be verified
    )
    with pytest.raises(service.Refused, match="record_key_missing"):
        replay.replay(conn, head, rows=DECIDED)
    settings.CATALYST_ERASURE_KEY = KEY
    with pytest.raises(
        service.Refused, match="registry_undecided"
    ):  # an undecided registry
        replay.replay(
            conn,
            head,
            rows={
                n: {"treatment": "undecided", "retention": "undecided"} for n in DECIDED
            },
        )
    assert replay.current_state(since=placed) == "unreplayed"
    assert replay.replay(conn, head, rows=DECIDED)["already"] == 1
    assert replay.current_state(since=placed) == "replayed"
    assert replay.current_state(since=placed, verify=False) == "replayed"
    # Fresh erasure refuses on the restored database. A later recorded handoff
    # still invalidates the replay receipt, even though the local scope is unchanged.
    opal = subject("opal@example.test", "Opal Example")
    with pytest.raises(service.Refused, match="protective_hold"):
        erase(privileged_reset, opal.public_ref)
    record.append_handoff(
        str(grace.public_ref),
        "mail_sent",
        "2026-10-24",
        KEY.encode(),
        disposition="operator_reported_complete",
    )
    assert replay.current_state(since=placed) == "stale"
    from config import post_restore

    assert post_restore.erasure_replay_problem() == "stale"
    assert replay.replay(conn, record.head_string(), rows=DECIDED)["already"] == 1
    assert replay.current_state(since=placed) == "replayed"
    # A marker for a later restore that does not verify (written without the key) is never taken as a replay.
    journal.append(
        "restore",
        "restore:test",
        {"backup_seq": 0, "backup_head": "", "backup_journal_id": ""},
    )
    assert replay.current_state(since=placed) == "unreplayed"
    seq = replay.restore_seq(journal.read())
    journal.append(
        replay.MARKER,
        replay.marker_key(seq),
        {
            "restore": seq,
            "through": 10**6,
            "subjects": 0,
            "erased": 0,
            "already": 0,
            "absent": 0,
            "phase": "done",
            "mac": "a" * 64,
        },
    )
    assert replay.current_state(since=placed) == "forged_marker"
    # A forged erasure entry refuses the whole replay.
    journal.append(
        "erasure_handoff",
        f"erasure:{uuid.uuid4()}",
        {
            "provider": "mail_sent",
            "completed_on": "2026-10-24",
            "phase": "done",
            "mac": "b" * 64,
        },
    )
    with pytest.raises(service.Refused, match="record_forged_entry"):
        replay.replay(conn, record.head_string(), rows=DECIDED)
    assert replay.current_state(since=placed) == "forged_marker"


def test_9kg_25_an_interrupted_replay_writes_no_marker_and_the_next_run_finishes(
    privileged_reset, decided, monkeypatch
):
    for email, name in (
        ("grace@example.test", "Grace Example"),
        ("opal@example.test", "Opal Example"),
    ):
        erase(privileged_reset, subject(email, name).public_ref)
    head = record.head_string()
    place_hold(privileged_reset)

    def crash(*args, **kwargs):
        raise Crash("killed before the marker")

    real = replay.mark
    monkeypatch.setattr(replay, "mark", crash)
    with pytest.raises(Crash):
        replay.replay(privileged_reset.connect("retention"), head, rows=DECIDED)
    assert (
        replay.current_state() == "unreplayed"
    )  # no marker: the review and the lift still refuse
    monkeypatch.setattr(replay, "mark", real)
    finished = replay.replay(privileged_reset.connect("retention"), head, rows=DECIDED)
    assert (finished["subjects"], finished["already"], finished["erased"]) == (2, 2, 0)
    assert replay.current_state() == "replayed"


@pytest.mark.parametrize("marked", [True, False])
def test_9kg_78_9_a_resume_refused_by_the_restore_hold_leaves_the_erasure_for_the_replay(
    privileged_reset, decided, monkeypatch, marked
):
    """The run was interrupted after its commit and an older backup restored: the row has its real key again, so it no
    longer shows that anything was committed. A resume is refused under the hold and must not end the erasure, also when
    the restore could not write its journal entry and has to be run again."""
    app = subject("hedy@example.test", "Hedy Example")
    real_call = service._call

    def stop_before_the_commit(conn, *args, commit):
        if commit:
            raise Crash("the operator's terminal closed")
        return real_call(conn, *args, commit=commit)

    # An open intent beside the untouched row: what a restore to a time before the commit leaves.
    monkeypatch.setattr(service, "_call", stop_before_the_commit)
    with pytest.raises(Crash):
        erase(privileged_reset, app.public_ref)
    monkeypatch.setattr(service, "_call", real_call)
    if marked:
        assert journal.append("restore", "restore:synthetic-set", {})
    place_hold(privileged_reset)
    head = record.head_string()

    with pytest.raises(service.Refused, match="protective_hold"):
        erase(privileged_reset, app.public_ref)
    assert record.fold(journal.read(), KEY.encode())[str(app.public_ref)].open
    assert record.head_string() == head  # the refusal recorded nothing
    if not marked:
        assert journal.append("restore", "restore:synthetic-set", {})
    report = replay.replay(privileged_reset.connect("retention"), head, rows=DECIDED)
    assert (report["subjects"], report["erased"]) == (1, 1)
    assert Application.objects.get(pk=app.pk).email == "[erased]"


def test_9kg_25_an_erased_subject_left_open_after_the_journal_replay_holds_the_lift_until_the_owner_resolves_it(
    privileged_reset, decided, tmp_path
):
    """A closure the journal did not carry: the replay erased the person, the review cancels the work and opens one
    item for the owner instead of a link, a setup or a revocation round, and the lift waits for it."""
    grace = subject(stage="submitted")
    work = queued_work(grace)
    Application.objects.filter(pk=grace.pk).update(stage="withdrawn")
    PendingAction.objects.filter(pk=work.pk).update(status="done")
    erase(privileged_reset, grace.public_ref)
    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_application SET stage = 'submitted' WHERE id = %s",
        [grace.pk],
    )  # as restored
    owner.execute(
        "UPDATE workflow_pendingaction SET status = 'queued' WHERE id = %s", [work.pk]
    )
    place_hold(privileged_reset)
    replay.replay(
        privileged_reset.connect("retention"), record.head_string(), rows=DECIDED
    )
    sent = tmp_path / "sent"
    sent.mkdir()
    env = {**SENT, "CATALYST_TEST_SENT_DIR": str(sent)}
    reviewed, review = run_post_restore(replayed=False, **env)
    assert reviewed.returncode == 0, reviewed.stderr
    assert (review["erased_subjects_open"], review["erased_actions_cancelled"]) == (
        1,
        1,
    )
    assert [i.split(":")[0] for i in review["effect_items_open"]] == [
        "restore_effect_erased_subject_open"
    ]
    assert (
        review["confirmation_links_closed"] == 1
    )  # the link closes, and no item asks anyone to write to her
    assert (
        owner.execute(
            "SELECT count(*) FROM correspondence_staffitem WHERE reason_code = 'restore_confirmation_link_closed'"
        ).fetchone()[0]
        == 0
    )
    refused, _ = run_post_restore(*LIFT, replayed=False, **env)
    assert refused.returncode == 1 and "effects are unresolved" in refused.stderr, (
        refused.stderr
    )


def test_9kg_25_the_replay_command_never_runs_in_a_web_or_worker_process_or_beside_the_custody_key(
    settings,
):
    from config import runtime

    runtime.declare_process("web")
    try:
        with pytest.raises(SystemExit):
            call_command("catalyst_erasure_replay", "--expect-head", "none")
    finally:
        runtime.declare_process("management")
    settings.CATALYST_CUSTODY_WRAPPING_KEY = "0" * 64
    with pytest.raises(SystemExit):
        call_command("catalyst_erasure_replay", "--expect-head", "none")


def test_9kg_25_the_drill_command_is_synthetic_only_and_traces_rows_by_a_marker(
    privileged_reset, settings
):
    subject("trace-marker-0123@example.test", "Trace Example")
    traced = support.manage_as_owner(
        "catalyst_erasure_drill", "trace", "--needle", "trace-marker-0123"
    )  # as in the drill
    assert json.loads(traced.stdout.strip().splitlines()[-1])["rows"] >= 2
    settings.CATALYST_ENV = "production"
    with pytest.raises(CommandError, match="synthetic"):
        call_command("catalyst_erasure_drill", "trace", "--needle", "trace-marker-0123")


def test_9kg_25_the_restore_drill_pins_its_erasure_replay_legs():
    """The drill runs the replay through the real staging stacks on the dev box; this gate pins its shape only: the
    review refused before the replay, the replay as the retention login with the erasure key (head `none` on the main
    leg; on the custody leg a real erasure after the backup, a refused head, the replay, its control and a second
    harmless run), the review and lift holding the key, a backup afterwards, and the web hold stated as procedural."""
    from pathlib import Path

    script = (
        Path(__file__).resolve().parent.parent / "scripts" / "restore_drill.sh"
    ).read_text()
    for line in (
        "CATALYST_DB_USER=catalyst_retention",
        "erasure-secrets",
        "catalyst_erasure_replay --expect-head none",
        "erasure replay missing (unreplayed)",
        "catalyst_erasure_drill erase --subject",
        'catalyst_erasure_drill replay --expect-head "$erasure_head"',
        "record_journal_mismatch",
        "a second replay is harmless",
        "positive control: the applicant nobody erased",
        "the lift keeps the hold for the missing envelope evidence, not for the erasure",
        "a backup after the erasure and its replay runs",
        "BY DESIGN the restore hold is procedural for the web process",
        '/run/secrets/erasure_key:ro" restore',
    ):
        assert line in script, line


def test_9kg_25_a_key_found_only_on_a_member_record_is_erased_and_a_mismatched_key_refuses_before_anything(
    privileged_reset, decided
):
    """The historical node ID is used by acceptance. A11 keeps an unlinked first-generation
    record under review when only an address matches. A mismatched restored key also refuses."""
    from erasure import registry

    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute(
        "INSERT INTO applications_memberagreementonfile (public_id, email_key, covers, completion_verified,"
        " recorded_by) VALUES (gen_random_uuid(), 'june@example.test', '{\"nda\": \"v1\"}', true, 'owner_command')"
    )
    secret, classes = KEY.encode(), registry.anonymized_classes(DECIDED)
    kid, june = record.key_id(secret), record.subject_hash("june@example.test", secret)
    later = uuid.uuid4()  # her application, made and erased after the backup: the restored tables do not hold it
    record.append_intent(later, june, kid, AUTHORITY, REASON, classes, [], [], secret)
    record.append_complete(later, june, kid, "erased", 5, secret)
    place_hold(privileged_reset)
    with pytest.raises(service.Refused, match="replay_mail_scope_unreconciled"):
        replay.replay(
            privileged_reset.connect("retention"), record.head_string(), rows=DECIDED
        )
    assert (
        owner.execute(
            "SELECT count(*) FROM applications_memberagreementonfile WHERE email_key LIKE %s",
            ["%june%"],
        ).fetchone()[0]
        == 1
    )
    ruth = subject(
        "ruth@example.test", "Ruth Example"
    )  # a row whose key is not the recorded subject's
    other = record.subject_hash("someone-else@example.test", secret)
    record.append_intent(
        ruth.public_ref, other, kid, AUTHORITY, REASON, classes, [], [], secret
    )
    record.append_complete(ruth.public_ref, other, kid, "erased", 5, secret)
    with pytest.raises(service.Refused, match="replay_subject_mismatch") as refused:
        replay.replay(
            privileged_reset.connect("retention"), record.head_string(), rows=DECIDED
        )
    assert refused.value.detail == [str(ruth.public_ref)]
    assert (
        Application.objects.get(pk=ruth.pk).email == "ruth@example.test"
    )  # nothing was erased
    assert replay.current_state() == "unreplayed"  # the hold stays


@pytest.mark.parametrize("historical_destruction", [False, True])
def test_9kg_25_a_restored_plaintext_copy_of_an_erased_subjects_document_withholds_the_marker(
    privileged_reset, decided, custody, historical_destruction
):
    """Data review of PR #103, finding 2: a set taken before the document was sealed brings its plaintext back; under
    `destroy_key` no marker is written while that file is on disk."""
    from agreements.management.commands import catalyst_custody_drill as drill
    from tests.test_custody_encryption import DESTROYING

    app = subject()
    document = drill.synthetic_document(
        app, b"%PDF-1.7 synthetic legacy", sealed=False
    )  # in the clear, before 9kg.34
    if historical_destruction:
        from agreements import keystore
        from tests.test_custody_encryption import _interrupted_migration

        envelope = _interrupted_migration(document)
        keystore.destroy(str(app.public_ref), [envelope.key_ref])
    rows = DECIDED if historical_destruction else DESTROYING
    erase(
        privileged_reset, app.public_ref
    )  # under `retain` (DECIDED): the document stays, as in the older set
    place_hold(privileged_reset)
    conn = privileged_reset.connect("retention")
    with pytest.raises(service.Refused, match="replay_custody_plaintext_restored"):
        replay.replay(conn, record.head_string(), rows=rows)
    assert replay.current_state() == "unreplayed"
    (
        custody / document.storage_key
    ).unlink()  # the owner removes the restored plaintext file
    assert replay.replay(conn, record.head_string(), rows=rows)["already"] == 1
    assert replay.current_state() == "replayed"


def test_a11_later_refusal_preserves_earlier_erasure_and_external_obligations(
    privileged_reset, decided
):
    app = subject()
    erase(privileged_reset, app.public_ref)
    secret = KEY.encode()
    before = record.fold(journal.read(), secret)[str(app.public_ref)]
    signed = before.intent.data
    record.append_intent(
        app.public_ref,
        signed["subject"],
        signed["key_id"],
        AUTHORITY,
        REASON,
        signed["classes"],
        [],
        [],
        secret,
    )
    record.append_complete(
        app.public_ref,
        signed["subject"],
        signed["key_id"],
        "refused_protective_hold",
        0,
        secret,
    )
    state = record.fold(journal.read(), secret)[str(app.public_ref)]
    assert state.erased and not state.open and state.outstanding == before.outstanding
    assert state.retained == before.retained
    place_hold(privileged_reset)
    assert (
        replay.replay(
            privileged_reset.connect("retention"), record.head_string(), rows=DECIDED
        )["already"]
        == 1
    )


@pytest.mark.usefixtures("runtime_agent")
def test_a11_both_proven_addresses_survive_as_independent_scopes_and_old_backup_cannot_restore_retired_tags(
    mailbox, decided, tmp_path
):
    from django.db.models.functions import Now
    from correspondence import erasure_mail, processing, staff_actions
    from correspondence.models import MailErasureScope
    from provisioning import closure
    from tests.mail_proof_helpers import confirm_delivered
    from tests.test_address_change import NEW, hold
    from correspondence.models import AddressChange
    from tests.test_agreements import grant
    from tests.test_outbound import run_worker, staff

    original = mailbox.app.email_key
    _, held = hold(mailbox, headers=("Cc: another-party@example.test",))
    original_body, original_attachments = held.derived_text, held.attachments
    change = AddressChange.objects.get(held_message=held)
    run_worker()
    confirm_delivered(mailbox, change.verified_request)
    confirm_delivered(mailbox, change.new_address_challenge)
    change.refresh_from_db()
    assert change.state == "confirmed"
    for question in mailbox.app.questions.all():
        staff_actions.withdraw_question(
            question.pk, mailbox.operator, "no_longer_needed"
        )
    held.refresh_from_db()
    if held.status == "awaiting_processing":
        processing.close_reply_without_outcome(
            held.pk, mailbox.operator, reason="questions_withdrawn"
        )
    closer = grant(
        mailbox, staff(mailbox, "scope-retention-closer"), "close_application"
    )
    closure.close_application(
        mailbox.app.pk, closer, "closed", "Synthetic case completed."
    )
    PendingAction.objects.filter(
        subject_id=mailbox.app.public_ref, status="queued"
    ).update(due_at=Now())
    run_worker()
    outcome = erase(mailbox.committed, mailbox.app.public_ref)
    assert "linked_mail_review" in outcome.retained
    held.refresh_from_db()
    assert (held.derived_text, held.attachments) == (
        original_body,
        original_attachments,
    )
    scopes = list(MailErasureScope.objects.filter(subject_ref=mailbox.app.public_ref))
    assert len(scopes) == 2 and len({s.request_ref for s in scopes}) == 1
    req = scopes[0].request_ref
    assert {s.address_tag for s in scopes} == {
        erasure_mail.address_tag(mailbox.app.public_ref, req, addr)
        for addr in (original, NEW)
    }
    head = record.head_string()
    sets, custody = tmp_path / "sets", tmp_path / "custody"
    sets.mkdir()
    custody.mkdir(mode=0o700)
    saved = run_backup(sets, custody)
    assert saved.returncode == 0, saved.stderr

    def retire(scope, db=None):
        return support.run(
            [
                sys.executable,
                "manage.py",
                "catalyst_erase_mail_copies",
                "--subject",
                str(mailbox.app.public_ref),
                "--request",
                req,
                "--scope-id",
                str(scope.pk),
                "--retire",
                "--approval-ref",
                "synthetic-retirement",
            ],
            **({"CATALYST_DB_NAME": db} if db else {}),
            CATALYST_DB_USER=ROLES["owner"],
            CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
        )

    from django.db import connection

    for scope in scopes:
        result = retire(scope, connection.settings_dict["NAME"])
        assert result.returncode == 0, result.stderr
    assert not MailErasureScope.objects.exclude(address_tag=None).exists()

    database = new_database()
    try:
        restored = run_restore(database, sets / "set", tmp_path / "restored")
        assert restored.returncode == 0, restored.stderr
        blocked = replay_command(database, head)
        assert (
            blocked.returncode == 1
            and "replay_mail_tags_require_retirement" in blocked.stderr
        )
        for scope in scopes:
            result = retire(scope, database)
            assert result.returncode == 0, result.stderr
        with admin(database) as conn:
            assert (
                conn.execute(
                    "SELECT count(*) FROM correspondence_mailerasurescope WHERE address_tag IS NOT NULL"
                ).fetchone()[0]
                == 0
            )
        # The owner supplies the original-address recovery hint via the retention service.
        # Even that matching hint cannot attest to the missing newer recipient evidence.
        import psycopg

        with psycopg.connect(
            host=connection.settings_dict["HOST"],
            port=connection.settings_dict["PORT"],
            dbname=database,
            user=ROLES["retention"],
            password=os.environ["CATALYST_DB_RETENTION_PASSWORD"],
        ) as retained:
            with pytest.raises(service.Refused, match="replay_mail_scope_unreconciled"):
                replay.replay(
                    retained,
                    head,
                    rows=DECIDED,
                    recovery_addresses={str(mailbox.app.public_ref): original},
                )
    finally:
        drop(database)


def test_restored_file_copy_work_cannot_recreate_erased_correspondence(
    mailbox, settings
):
    from correspondence import inbound, outbound, staff_actions
    from correspondence.models import OutboundMessage
    from provisioning.closure import close_application
    from tests.test_outbound import run_worker
    from workflow import ledger

    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    draft = staff_actions.preview_staff_message(
        mailbox.app.pk, mailbox.operator, "Synthetic inquiry", "A synthetic response."
    )
    accepted = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, mailbox.operator
    )
    assert ledger.run_one({outbound.SEND_STAFF: ledger.handlers()[outbound.SEND_STAFF]})
    attempt = OutboundMessage.objects.get(approved_message=accepted)
    assert (attempt.status, attempt.filed_copy_state) == (
        "accepted_by_server",
        "pending",
    )
    # Cancel only this unexecuted synthetic filing before erasure: fresh erasure
    # refuses open jobs. Its independently accepted SMTP receipt still awaits filing.
    filing = inbound.FileCopy()
    claim = ledger.claim_next({inbound.FILE_COPY: filing})
    assert claim.input_ref == str(accepted.send_ref)
    assert ledger.finish(claim, filing, status="cancelled", error="synthetic_cancel")
    with mailbox.committed.connect("owner", autocommit=True) as owner:
        owner.execute(
            "INSERT INTO accounts_user_user_permissions (user_id, permission_id) "
            "SELECT %s, id FROM auth_permission WHERE codename='close_application' "
            "ON CONFLICT DO NOTHING",
            [mailbox.decider.pk],
        )
    close_application(
        mailbox.app.pk,
        type(mailbox.decider).objects.get(pk=mailbox.decider.pk),
        "withdrawn",
        "Synthetic confirmed withdrawal",
    )
    run_worker()
    settings.CATALYST_ERASURE_KEY = support.ERASURE_KEY
    result = service.erase(
        mailbox.committed.connect("retention"),
        str(mailbox.app.public_ref),
        "pol-10:synthetic-decision",
        "subject-request",
    )
    assert result.status == "erased"
    mailbox.app.refresh_from_db()
    attempt.refresh_from_db()
    accepted.refresh_from_db()
    assert mailbox.app.email_key == f"erased:{mailbox.app.public_ref}"
    assert (
        attempt.filed_copy_state == "pending"
        and attempt.server_accepted_at
        and attempt.recipient == accepted.recipient == "[erased]"
    )

    work = PendingAction.objects.create(
        kind=inbound.FILE_COPY,
        subject_type="application",
        subject_id=mailbox.app.public_ref,
        input_ref=str(accepted.send_ref),
        idempotency_key=f"stale-file:{accepted.send_ref}",
    )
    assert ledger.run_one({inbound.FILE_COPY: inbound.FileCopy()})
    work.refresh_from_db()
    assert (work.status, work.last_error) == ("held", "file_copy_evidence_unverified")
    assert (
        not mailbox.imap.folders["Sent"].messages and len(mailbox.server.messages) == 1
    )
