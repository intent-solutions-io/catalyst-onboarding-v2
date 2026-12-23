"""9kg.60: the effect journal is shipped off the host with its head, its shipping lag pages, and a restore refuses a
journal that lost what was already shipped unless the owner records the loss (workflow.shipping). Every entry here is
synthetic, in each test's own journal (tests/conftest.py `effect_journal`).
"""

import json
import os
import sys
from datetime import UTC, datetime, timedelta

import pytest
from django.conf import settings as django_settings
from django.core.management import call_command

from config import backup, guards, system_health
from tests import support
from tests.test_backup_commands import ADMIN, admin, drop, new_database, run_backup
from workflow import journal, shipping


def entries(n=3):
    for i in range(n):
        assert (
            journal.append("model_usage", f"usage:2026-10-2{i}", {"requests": i})
            is not None
        )


@pytest.fixture
def offhost(tmp_path, effect_journal):
    path = tmp_path / "offhost"
    path.mkdir()
    shipping.provision(str(path))  # the host's one-time step on the mounted destination
    return path


def test_9kg_60_the_journal_and_its_head_are_shipped_whole_and_recorded_beside_the_journal(
    effect_journal, offhost
):
    entries(3)
    report = shipping.ship(str(offhost))
    seq, digest, identity = journal.head()
    assert report == {"shipped_seq": seq, "head": f"{identity}:{seq}:{digest}"}
    assert (offhost / journal.FILE).read_bytes() == (
        effect_journal / journal.FILE
    ).read_bytes()
    head = json.loads((offhost / shipping.HEAD).read_text())
    assert (head["identity"], head["seq"], head["hash"]) == (identity, seq, digest)
    assert shipping.last_shipped()["seq"] == seq
    assert {p.name for p in offhost.iterdir() if p.name.startswith(".")} == {
        shipping.MARKER
    }  # no temporary file left
    for bad, code in (
        (str(effect_journal), "destination_unsafe"),
        (str(effect_journal / "sub"), "destination_unavailable"),
        ("relative/dir", "destination_unavailable"),
        (str(offhost / "missing"), "destination_unavailable"),
    ):
        with pytest.raises(shipping.ShipError, match=code):
            shipping.ship(bad)


def test_9kg_60_a_local_journal_that_lost_shipped_entries_never_overwrites_the_copy(
    effect_journal, offhost
):
    entries(3)
    shipping.ship(str(offhost))
    shipped = (offhost / journal.FILE).read_bytes()
    lines = (effect_journal / journal.FILE).read_bytes().splitlines(keepends=True)
    (effect_journal / journal.FILE).write_bytes(
        b"".join(lines[:2])
    )  # rolled back to an older copy of itself
    with pytest.raises(shipping.ShipError, match="destination_ahead_of_journal"):
        shipping.ship(str(offhost))
    assert (
        offhost / journal.FILE
    ).read_bytes() == shipped  # the only record of the lost entries is kept


def test_9kg_60_the_lag_pages_past_the_threshold_and_never_shipped_pages_too(
    effect_journal, offhost, settings, monkeypatch
):
    entries(2)
    assert (
        system_health.journal_health()["ship_lag_seconds"] is None
    )  # the signal is off at 0
    settings.CATALYST_JOURNAL_SHIP_LAG_SECONDS = 300
    assert "effect_journal_never_shipped" in system_health.journal_health()["anomalies"]
    shipping.ship(str(offhost))
    part = system_health.journal_health()
    assert part["anomalies"] == [] and part["ship_lag_seconds"] == 0
    entries(1)  # written now, not yet shipped
    assert system_health.journal_health()["anomalies"] == []  # within the threshold

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(UTC) + timedelta(seconds=600)

    monkeypatch.setattr(shipping, "datetime", Later)
    part = system_health.journal_health()
    assert (
        part["anomalies"] == ["effect_journal_ship_lag"]
        and part["ship_lag_seconds"] >= 600
    )
    monkeypatch.undo()
    settings.CATALYST_JOURNAL_SHIP_LAG_SECONDS = 300
    shipping.ship(str(offhost))
    assert system_health.journal_health()["anomalies"] == []
    lines = (effect_journal / journal.FILE).read_bytes().splitlines(keepends=True)
    (effect_journal / journal.FILE).write_bytes(
        b"".join(lines[:-1])
    )  # the host lost its last entry
    assert system_health.journal_health()["anomalies"] == [
        "effect_journal_behind_shipped"
    ]


def test_9kg_60_a_live_environment_must_set_the_lag_threshold(effect_journal, settings):
    settings.CATALYST_ENV = "production"
    settings.CATALYST_JOURNAL_SHIP_LAG_SECONDS = 0
    assert any(
        "CATALYST_JOURNAL_SHIP_LAG_SECONDS" in p
        for p in guards.journal_problems(settings)
    )
    settings.CATALYST_JOURNAL_SHIP_LAG_SECONDS = 300
    assert not any(
        "CATALYST_JOURNAL_SHIP_LAG_SECONDS" in p
        for p in guards.journal_problems(settings)
    )


def test_9kg_60_the_restore_check_reads_the_copy_and_refuses_a_journal_behind_it_unless_the_owner_accepts(
    effect_journal, offhost, settings
):
    entries(3)
    shipping.ship(str(offhost))
    seq = journal.head()[0]
    assert backup.check_shipped(str(offhost), False) == (
        False,
        seq,
    )  # the journal holds the copy's head
    assert backup.check_shipped("none", False) == (
        False,
        None,
    ) and backup.check_shipped("", False) == (False, None)
    lines = (effect_journal / journal.FILE).read_bytes().splitlines(keepends=True)
    (effect_journal / journal.FILE).write_bytes(
        b"".join(lines[:2])
    )  # the host's journal is behind its copy
    with pytest.raises(backup.BackupError, match="journal_behind_shipped"):
        backup.check_shipped(str(offhost), False)
    assert backup.check_shipped(str(offhost), True) == (
        True,
        seq,
    )  # the owner accepts; the restore records both
    unmarked = offhost.parent / "unmarked"
    unmarked.mkdir()
    with pytest.raises(backup.BackupError, match="destination_unprovisioned"):
        backup.check_shipped(
            str(unmarked), False
        )  # never a typed head, never an unmarked directory
    empty = offhost.parent / "empty"
    empty.mkdir(mode=0o700)
    shipping.provision(str(empty))
    assert backup.check_shipped(str(empty), False) == (False, 0)
    settings.CATALYST_ENV = "production"
    # 9kg.78.9: an empty copy is not a copy. It needs the same recorded acceptance as saying nothing was ever shipped.
    with pytest.raises(
        backup.BackupError,
        match="empty off-host copy needs --accept-journal-behind-shipped, and its hold can then not be lifted",
    ):
        backup.check_shipped(str(empty), False)
    assert backup.check_shipped(str(empty), True) == (True, 0)
    with pytest.raises(backup.BackupError, match="names the journal's off-host copy"):
        backup.check_shipped("", False)
    with pytest.raises(
        backup.BackupError,
        match="no off-host copy needs --accept-journal-behind-shipped, and its hold can then not be lifted",
    ):
        backup.check_shipped("none", False)
    assert backup.check_shipped("none", True) == (True, None)


@pytest.mark.django_db
def test_9kg_60_a_restore_refuses_a_journal_behind_the_shipped_head_before_the_load(
    effect_journal, offhost, tmp_path
):
    out, storage = tmp_path / "sets", tmp_path / "custody"
    out.mkdir()
    storage.mkdir(mode=0o700)
    entries(1)
    result = run_backup(out, storage)
    assert result.returncode == 0, result.stderr
    entries(2)
    shipping.ship(str(offhost))
    seq = journal.head()[0]
    lines = (effect_journal / journal.FILE).read_bytes().splitlines(keepends=True)
    (effect_journal / journal.FILE).write_bytes(
        b"".join(lines[:-1])
    )  # the new host's journal lacks the last entry
    database = new_database()
    try:

        def restore(*extra):
            return support.run(
                [
                    sys.executable,
                    "manage.py",
                    "catalyst_restore",
                    "--from",
                    str(out / "set"),
                    "--storage-dir",
                    str(tmp_path / "restored"),
                    "--confirm-database",
                    database,
                    *extra,
                ],
                timeout=300,
                CATALYST_DB_NAME=database,
                CATALYST_DB_USER=django_settings.CATALYST_DB_ROLES["owner"],
                CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
                **ADMIN,
            )

        refused = restore("--shipped-from", str(offhost))
        assert refused.returncode == 1 and "journal_behind_shipped" in refused.stderr, (
            refused.stderr
        )
        with admin(
            database
        ) as conn:  # refused before the load: the target is still empty
            assert (
                conn.execute(
                    "SELECT count(*) FROM workflow_automationpause"
                ).fetchone()[0]
                == 0
            )
        accepted = restore(
            "--shipped-from", str(offhost), "--accept-journal-behind-shipped"
        )
        assert accepted.returncode == 0, accepted.stderr
        marker = [e for e in journal.read() if e.kind == "restore"][-1]
        assert (
            marker.data.get("behind_shipped") is True
            and marker.data.get("shipped_seq") == seq
        )  # on the record
    finally:
        drop(database)


def test_9kg_60_the_command_ships_and_refuses_with_a_code(
    effect_journal, offhost, capsys
):
    entries(1)
    call_command("catalyst_journal_ship", "--to", str(offhost))
    assert (
        json.loads(capsys.readouterr().out.strip())["shipped_seq"] == journal.head()[0]
    )
    with pytest.raises(SystemExit):
        call_command("catalyst_journal_ship", "--to", "relative")


# --- the release-operations review of PR #106 --------------------------------------------------------------------


def test_9kg_60_an_unmounted_destination_is_refused_and_a_second_run_waits(
    effect_journal, offhost, tmp_path
):
    entries(1)
    bare = (
        tmp_path / "mount-point"
    )  # what an unmounted mount point looks like: an empty local directory
    bare.mkdir()
    with pytest.raises(shipping.ShipError, match="destination_unprovisioned"):
        shipping.ship(str(bare))
    assert shipping.last_shipped() is None  # nothing recorded as shipped
    import fcntl

    with open(offhost / shipping.MARKER, "rb") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(shipping.ShipError, match="ship_in_progress"):
            shipping.ship(str(offhost))


def test_9kg_60_an_interrupted_first_run_is_anchored_on_the_copy_itself(
    effect_journal, offhost
):
    entries(3)
    shipping.ship(str(offhost))
    (
        offhost / shipping.HEAD
    ).unlink()  # the journal was renamed into place, its head never was
    lines = (effect_journal / journal.FILE).read_bytes().splitlines(keepends=True)
    (effect_journal / journal.FILE).write_bytes(b"".join(lines[:2]))
    with pytest.raises(shipping.ShipError, match="destination_ahead_of_journal"):
        shipping.ship(
            str(offhost)
        )  # still refused: the copy's own last entry is the anchor


def test_9kg_60_a_rebaseline_keeps_the_old_copy_and_starts_a_new_one(
    effect_journal, offhost
):
    entries(3)
    shipping.ship(str(offhost))
    old = (offhost / journal.FILE).read_bytes()
    (effect_journal / journal.FILE).write_bytes(
        b""
    )  # an owner-accepted loss: a new journal
    journal.ensure_genesis()
    with pytest.raises(shipping.ShipError, match="destination_ahead_of_journal"):
        shipping.ship(str(offhost))
    report = shipping.rebaseline(str(offhost))
    assert report["rebaselined"] == 2
    assert [p.read_bytes() for p in offhost.glob(f"{journal.FILE}.superseded-*")] == [
        old
    ]  # kept, never deleted
    assert shipping.ship(str(offhost))["shipped_seq"] == journal.head()[0]


def test_9kg_60_a_dead_timer_and_an_unreadable_record_page_under_their_own_codes(
    effect_journal, offhost, settings, monkeypatch
):
    entries(1)
    settings.CATALYST_JOURNAL_SHIP_LAG_SECONDS = 300
    shipping.ship(str(offhost))

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(UTC) + timedelta(seconds=900)

    monkeypatch.setattr(shipping, "datetime", Later)
    assert system_health.journal_health()["anomalies"] == [
        "effect_journal_ship_stale"
    ]  # no effect, no run
    monkeypatch.undo()
    settings.CATALYST_JOURNAL_SHIP_LAG_SECONDS = 300
    (effect_journal / shipping.SHIPPED).write_text("not json")
    assert system_health.journal_health()["anomalies"] == [
        "effect_journal_shipped_unreadable"
    ]


# --- 9kg.78.6: in production the destination must be an off-host mount, never a local directory ------------------

LOCAL = "36 35 8:1 / / rw,relatime shared:1 - ext4 /dev/sda1 rw\n"
NFS = "77 36 0:51 /journal /var/lib/catalyst/ship rw,relatime - nfs4 receiver.example.test:/journal rw,vers=4.2\n"


def table(*lines):
    return "".join(lines)


def test_9kg_78_6_the_mount_table_names_the_filesystem_that_holds_a_path(tmp_path):
    from pathlib import Path

    ship = Path("/var/lib/catalyst/ship")
    assert shipping.mount_filesystem(ship, table(LOCAL, NFS)) == "nfs4"
    assert shipping.mount_filesystem(ship / "sub", table(LOCAL, NFS)) == "nfs4"
    assert (
        shipping.mount_filesystem(ship, LOCAL) == "ext4"
    )  # no mount of its own: the host's local disk
    # A sibling whose name merely starts the same is not inside the mount; a stacked mount's later line wins.
    assert (
        shipping.mount_filesystem(Path("/var/lib/catalyst/shipping"), table(LOCAL, NFS))
        == "ext4"
    )
    stacked = table(NFS, "78 77 8:2 / /var/lib/catalyst/ship rw - xfs /dev/sdb1 rw\n")
    assert shipping.mount_filesystem(ship, table(LOCAL, stacked)) == "xfs"
    # An escaped space in a mount point is decoded; garbage lines are skipped, never trusted.
    spaced = "90 36 0:60 / /srv/off\\040host rw - cifs //receiver.example.test/j rw\n"
    assert (
        shipping.mount_filesystem(Path("/srv/off host"), table(LOCAL, spaced)) == "cifs"
    )
    assert (
        shipping.mount_filesystem(ship, table("garbage\n", "- - -\n", "1 2 3 - nfs4\n"))
        is None
    )


@pytest.mark.parametrize(
    "kind", ["ext4", "xfs", "btrfs", "zfs", "tmpfs", "overlay", "fuse.unknown"]
)
def test_9kg_78_6_a_local_directory_is_refused_in_production(offhost, settings, kind):
    settings.CATALYST_ENV = "production"
    local = table(LOCAL, f"77 36 8:3 / {offhost.resolve()} rw - {kind} /dev/x rw\n")
    with pytest.raises(shipping.ShipError, match="destination_not_off_host"):
        shipping.require_off_host(str(offhost), local)
    with pytest.raises(shipping.ShipError, match="destination_not_off_host"):
        shipping.require_off_host(
            str(offhost), LOCAL
        )  # no mount of its own at all: the host's disk


@pytest.mark.parametrize("kind", sorted(shipping.OFF_HOST_FILESYSTEMS))
def test_9kg_78_6_a_network_filesystem_mount_is_accepted_in_production(
    offhost, settings, kind
):
    settings.CATALYST_ENV = "production"
    mounted = table(
        LOCAL,
        f"77 36 0:51 / {offhost.resolve()} rw - {kind} receiver.example.test:/j rw\n",
    )
    shipping.require_off_host(str(offhost), mounted)  # does not raise


def test_9kg_78_6_an_unreadable_or_empty_mount_table_is_refused_not_assumed_off_host(
    offhost, settings, monkeypatch
):
    settings.CATALYST_ENV = "production"
    with pytest.raises(shipping.ShipError, match="destination_unverifiable"):
        shipping.require_off_host(str(offhost), "")
    monkeypatch.setattr(shipping, "MOUNTINFO", str(offhost / "no-such-table"))
    with pytest.raises(shipping.ShipError, match="destination_unverifiable"):
        shipping.require_off_host(str(offhost))


def test_9kg_78_6_a_non_live_environment_keeps_accepting_a_local_directory(
    offhost, settings
):
    settings.CATALYST_ENV = "test"
    shipping.require_off_host(
        str(offhost), LOCAL
    )  # drills and tests ship to a temporary directory


def test_9kg_78_6_the_command_refuses_a_local_directory_in_production_and_never_records_a_ship(
    effect_journal, offhost, settings, capsys
):
    entries(2)
    settings.CATALYST_ENV = "production"
    for extra in ((), ("--provision",), ("--rebaseline",)):
        with pytest.raises(SystemExit):
            call_command("catalyst_journal_ship", "--to", str(offhost), *extra)
        assert (
            "journal shipping refused: destination_not_off_host"
            in capsys.readouterr().err
        )
    assert (
        shipping.last_shipped() is None
    )  # nothing recorded: the never-shipped alert is not cleared
    assert (
        not (offhost / journal.FILE).exists() and not (offhost / shipping.HEAD).exists()
    )


def test_9kg_78_6_the_command_ships_to_an_off_host_mount_in_production(
    effect_journal, offhost, settings, capsys, monkeypatch
):
    entries(2)
    settings.CATALYST_ENV = "production"
    mounted = table(
        LOCAL,
        f"77 36 0:51 / {offhost.resolve()} rw - nfs4 receiver.example.test:/j rw\n",
    )
    table_file = offhost.parent / "mountinfo"
    table_file.write_text(mounted)
    monkeypatch.setattr(shipping, "MOUNTINFO", str(table_file))
    call_command("catalyst_journal_ship", "--to", str(offhost))
    assert (
        json.loads(capsys.readouterr().out.strip())["shipped_seq"] == journal.head()[0]
    )
    assert shipping.last_shipped()["seq"] == journal.head()[0]


def test_9kg_78_6_reading_a_recovered_copy_works_from_a_local_directory_in_production(
    effect_journal, offhost, settings
):
    entries(2)
    shipping.ship(str(offhost))
    settings.CATALYST_ENV = "production"
    head = shipping.copy_head(
        str(offhost)
    )  # a restore's --shipped-from: the copy was carried to the recovery host
    assert head["seq"] == journal.head()[0]
