"""Independent observer consumes confirmed producer pings without clearing the live check."""

import pytest

from deploy.production import health_changes as changes


def test_confirmed_changes_retry_in_sequence_and_skip_unchanged_samples(tmp_path):
    path = tmp_path / "cursor.json"
    samples = {
        1: changes.FINDINGS + "journal.stale",
        2: changes.FINDINGS + "journal.stale",
        3: changes.FINDINGS + "journal.stale worker.heartbeat_missing",
        4: changes.FINDINGS + "worker.heartbeat_missing",
        5: changes.HEALTHY,
    }
    notices = []

    def accept(level, message):
        notices.append((level, message))

    changes.poll(path, "test", 1, samples.__getitem__, accept, bootstrap=1)

    def unavailable(*_):
        raise OSError

    with pytest.raises(OSError):
        changes.poll(path, "test", 5, samples.__getitem__, unavailable)
    changes.poll(path, "test", 5, samples.__getitem__, accept)
    changes.poll(path, "test", 5, samples.__getitem__, accept)
    assert len(notices) == 3
    assert (
        notices[0][0] == "urgent" and "New: worker.heartbeat_missing." in notices[0][1]
    )
    assert "Cleared: journal.stale." in notices[1][1]
    assert "Active: none." in notices[2][1]
    before = path.read_bytes()
    with pytest.raises(ValueError):
        changes.poll(path, "other", 5, samples.__getitem__, accept)
    with pytest.raises(ValueError):
        changes.poll(path, "test", 6, lambda _: "arbitrary message text", accept)
    with pytest.raises(KeyError):
        changes.poll(path, "test", 7, samples.__getitem__, accept)
    assert path.read_bytes() == before
