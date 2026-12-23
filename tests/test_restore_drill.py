"""9kg.78.6: the restore drill's production mode refuses unsafe daemons before any write and pins the recovery shape.
9kg.78.9: the restore of a real set refuses unsafe inputs and machines before any write and writes its receipt last.

The drill itself is run on the dev box (it builds an image and starts containers); these tests exercise what a unit
test can: the daemon and ownership refusals with a stand-in `docker`, the unknown-stack refusal, and the shape of the
production leg (the journal copy, the digest, the expected head, a review without a lift, no accepted loss). The drill's
production leg also runs the restore of a real set end to end, on its own synthetic set.
"""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.support import ROOT

SCRIPT = ROOT / "scripts" / "restore_drill.sh"
RESTORE = ROOT / "scripts" / "production_restore.sh"
STACK = (ROOT / "scripts" / "production_stack.sh").read_text()
TEXT = SCRIPT.read_text()
START = TEXT.index("# --- the production definition (9kg.78.6)")
BLOCK = TEXT[START : TEXT.index('  exit "$fail"\nfi\n', START)]
STAGING = TEXT[TEXT.index('  exit "$fail"\nfi\n', START) :]


DOCKER = """#!/bin/sh
printf '%s\\n' "$*" >> "$DRILL_LOG"
session() { cut -d' ' -f6 "/proc/$$/stat" > "$DRILL_LOG-$1"; }
case "$*" in *' down -v --remove-orphans') session down; ls -d /dev/shm/catalyst-restorecheck.* >> "$DRILL_LOG-late" 2>/dev/null ;; esac
case "$*" in *"${DRILL_FAIL:-no command fails}"*) printf '%s\\n' "$DRILL_SAYS" >&2; exit 1 ;; esac
signal() { [ -z "${DRILL_SIGNAL:-}" ] || kill -TERM "$PPID"; }
case "$*" in
  'context show') echo "${DRILL_CONTEXT:-default}" ;;
  'context inspect '*) echo "${DRILL_ENDPOINT:-unix:///var/run/docker.sock}" ;;
  'info --format {{.DockerRootDir}}') echo / ;;
  'info --format '*) echo "$DRILL_DAEMON" ;;
  'ps -q '*) printf '%s' "${DRILL_SERVING:-}" ;;
  'ps -aq --filter name='*) printf '%s' "${DRILL_LEFT:-}"; exit "${DRILL_LEFT_ERROR:-0}" ;;
  'ps -aq '*=catalyst-restorecheck-*) printf '%s' "${DRILL_KEPT:-}"; exit "${DRILL_KEPT_ERROR:-0}" ;;
  'ps -aq '*) printf '%s' "${DRILL_PROJECT:-}"; exit "${DRILL_LIST_ERROR:-0}" ;;
  'volume ls '*=catalyst-restorecheck-*|'network ls '*) : ;;
  'volume ls '*) printf '%s' "${DRILL_VOLUMES:-}"; exit "${DRILL_VOLUME_ERROR:-0}" ;;
  'volume inspect catalyst-production-effects') test "${DRILL_JOURNAL:-}" = present ;;
  'volume create '*) printf '%s' "${4#*=}" > "$DRILL_LOG.$5" ;;
  'volume inspect --format '*) cat "$DRILL_LOG.$5" ;;
  'volume inspect '*) test -e "$DRILL_LOG.$3" ;;
  'volume rm '*) rm "$DRILL_LOG.$3" ;;
  'image inspect '*) printf '%s' "${DRILL_REVISION:-}" ;;
  'run --rm --name '*) : ;;
  'compose '*' config --format json')
    echo '{"services": {"db": {}, "restore": {}}, "volumes": {"catalyst-effects": {"name": "any"}}}' ;;
  'compose '*' up -d --wait db') cp "$5" "$DRILL_LOG-target"; session up; signal ;;
  'compose '*' down -v --remove-orphans') signal ;;
  'compose '*' catalyst_restore '*) printf '%s\\n' "$DRILL_RESTORED" ;;
  'compose '*' catalyst_post_restore '*) printf '%s\\n' "$DRILL_REVIEW" ;;
  'compose '*' catalyst_erasure_replay '*)
    for word in "$@"; do case "$word" in *:/run/erasure-secrets:ro) ls "${word%%:*}" > "$DRILL_LOG-keys" ;; esac; done ;;
  'compose '*' shell -c '*) printf '%s\\n' "$DRILL_HOLD" ;;
  'compose '*) : ;;
  *) exit 91 ;;
esac
"""


ROW = """django.db.utils.IntegrityError: a row was refused
DETAIL:  Key (email_key)=(someone@example.test) already exists."""
REASON = "post-restore refused: a fixed reason"


def run(tmp_path, arguments, overrides):
    """The script's result and every call it made to the stand-in `docker`, whose daemon the DRILL_ variables describe."""
    for name, text in {
        "docker": DOCKER,
        "df": "#!/bin/sh\nprintf 'Avail\\n%s\\n' \"$DRILL_FREE\"\n",
    }.items():
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)
    log = tmp_path / "docker.log"
    (tmp_path / "scratch").mkdir(exist_ok=True)
    result = subprocess.run(
        ["bash", *arguments],
        capture_output=True,
        text=True,
        timeout=30,
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "TMPDIR": str(tmp_path / "scratch"),
            "CATALYST_STACK_ENV": "production",
            "DRILL_DAEMON": os.uname().nodename,
            "DRILL_LOG": str(log),
            "DRILL_FREE": "1000000000",
            "DRILL_RESTORED": '{"effect_journal": "marked"}',
            "DRILL_REVIEW": '{"effects": {"journal": "ok"}}',
            "DRILL_HOLD": "1",
            "DRILL_SAYS": ROW,
            **overrides,
        },
    )
    return result, log.read_text().splitlines() if log.exists() else []


def refused(tmp_path, arguments, overrides, reason):
    """The script exits 2 for `reason` and the stand-in `docker` saw no call that starts, builds or removes anything."""
    result, calls = run(tmp_path, arguments, overrides)
    assert result.returncode == 2, result.stderr
    assert reason in result.stderr
    assert not any(
        c.startswith(
            ("compose", "build", "run", "volume create", "volume rm", "image rm")
        )
        for c in calls
    )


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"DOCKER_CONTEXT": "production"}, "DOCKER_CONTEXT names another daemon"),
        ({"DRILL_CONTEXT": "production"}, "current Docker context is not the default"),
        ({"DOCKER_HOST": "ssh://host.test"}, "DOCKER_HOST is not the local socket"),
        (
            {"DOCKER_HOST": "unix:///tmp/forwarded.sock"},
            "DOCKER_HOST is not the local socket",
        ),
        (
            {"DRILL_ENDPOINT": "unix:///tmp/forwarded.sock"},
            "default context does not use the local socket",
        ),
        ({"DRILL_DAEMON": "other-host"}, "Docker daemon is not this host"),
        ({"DRILL_PROJECT": "live-container"}, "catalyst-production project exists"),
        ({"DRILL_VOLUMES": "live-volume"}, "catalyst-production project exists"),
        ({"DRILL_JOURNAL": "present"}, "volume catalyst-production-effects exists"),
        ({"DRILL_LIST_ERROR": "1"}, "cannot inspect containers"),
        ({"DRILL_VOLUME_ERROR": "1"}, "cannot inspect volumes"),
        (
            {"CATALYST_DRILL_RECEIPTS": "/var/lib/receipts"},
            "CATALYST_DRILL_RECEIPTS is set",
        ),
    ],
)
def test_9kg_78_6_the_production_restore_drill_refuses_an_unsafe_daemon_before_mutation(
    tmp_path, overrides, reason
):
    refused(tmp_path, [str(SCRIPT)], overrides, reason)


def test_9kg_78_6_the_restore_drill_rejects_an_unknown_stack():
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=15,
        env={"PATH": "/usr/bin:/bin", "CATALYST_STACK_ENV": "live"},
    )
    assert result.returncode == 2
    assert "CATALYST_STACK_ENV must be staging or production" in result.stderr


def test_9kg_78_6_the_production_leg_restores_only_with_the_copy_the_digest_and_the_expected_head():
    # The restore always names the copy and the manifest digest, and the one real restore is not given an acceptance.
    restores = re.findall(r"restore \"\$set_name\"[^\n]*", BLOCK)
    assert restores
    for line in restores:
        assert "--expect-manifest-sha256" in line, line
    assert (
        BLOCK.count('--shipped-from /shipped)" = 0') == 1
    )  # the one restore that succeeds names the copy
    assert (
        "--shipped-from none" in BLOCK
    )  # and the refusal of "nothing was ever shipped" is exercised
    assert "catalyst_erasure_replay --expect-head none" in BLOCK
    assert "catalyst_post_restore --confirm-database catalyst" in BLOCK
    # No line runs the lift, and the review's refusals and the hold's presence are the checks.
    assert "--lift" not in BLOCK and "--resolve" not in BLOCK
    assert "the restore hold is still in force" in BLOCK
    # The acceptance flag is never passed; it appears only in the text of a refusal being looked for and in the check
    # that this very script never takes it.
    for line in BLOCK.splitlines():
        if "--accept-journal-behind-shipped" in line:
            assert (
                "refused_with" in line
                or "grep" in line
                or line.lstrip().startswith("#")
            ), line


def test_9kg_78_6_the_production_leg_exercises_every_refusal_before_the_real_restore():
    needed = (
        "a production restore that names no off-host copy is refused",
        "a live restore names the journal's off-host copy",
        "a production restore that says nothing was ever shipped is refused",
        "a live restore with no off-host copy needs --accept-journal-behind-shipped",
        "a restore with the wrong manifest digest is refused",
        "a restore into a host with no journal is refused",
        "journal_mismatch",
        "a restore into a host whose journal is behind the copy is refused",
        "journal_behind_shipped",
        "the post-restore review refuses before the erasure replay",
        "the production journal shipping command refuses a local directory",
        "destination_not_off_host",
    )
    for text in needed:
        assert text in BLOCK, text
    # Order: each restore refusal and the shipping command's refusal come before the restore that succeeds; the review's
    # refusal follows it and precedes the replay, which precedes the review that must pass.
    success = BLOCK.index('--shipped-from /shipped)" = 0')
    for text in needed[:9] + needed[10:]:
        assert BLOCK.index(text) < success, text
    unreplayed = BLOCK.index(needed[9])
    replay = BLOCK.index("catalyst_erasure_replay")
    assert success < unreplayed < replay < BLOCK.index("the post-restore review runs")


def test_9kg_78_6_the_production_leg_measures_recovery_and_prints_what_it_did_not_prove():
    for line in (
        "MEASURED backup:",
        "MEASURED recovery from an empty host",
        "MEASURED database RPO",
        "MEASURED journal RPO",
        "NOT RUN the receiver, the transport and the off-host copy",
        "NOT RUN the lift of the restore hold",
    ):
        assert line in BLOCK, line
    # It never writes the host's drill receipt (the health check's evidence of a real drill) and never leaves resources.
    assert "CATALYST_DRILL_RECEIPTS/" not in BLOCK
    assert (
        "down -v --remove-orphans" in BLOCK
        and "docker volume rm" in BLOCK
        and "docker image rm" in BLOCK
    )
    assert (
        'ours "$volume" && docker volume rm' in BLOCK
    )  # only a volume this run labelled is removed
    assert "catalyst.restore-drill=$drill" in STACK


def test_9kg_78_6_the_staging_drill_follows_the_production_leg_and_holds_none_of_it():
    assert STAGING.startswith('  exit "$fail"\nfi\n')
    assert 'source_project="catalyst-restore-source-$$"' in STAGING
    assert (
        "deploy/staging/compose.yaml" in STAGING and "deploy/production" not in STAGING
    )
    assert "--shipped-from" not in STAGING and "9kg.78.6" not in STAGING
    # The production leg runs only when production is selected, and ends the script when it does.
    assert 'if [ "$stack" = production ]; then' in BLOCK


# --- 9kg.78.9: the restore of a real set -----------------------------------------------------------------------------


JOURNAL = "0123456789abcdef" * 2
COMMIT = "c" * 40
DAY = 86400


def recovered(tmp_path):
    """A set, a received copy of its journal and a key, in the shape the script takes, all synthetic."""
    parts = {name: tmp_path / name for name in ("set", "journal", "receipts")}
    for path in parts.values():
        path.mkdir(mode=0o700)
    (parts["set"] / "manifest.json").write_text("{}")
    (parts["set"] / "receipt.json").write_text(
        json.dumps(
            {
                "name": "catalyst-synthetic-set",
                "commit": COMMIT,
                "finished_at": time.time() - DAY,
                "effect_journal_id": JOURNAL,
                "effect_journal_seq": 2,
                "effect_journal_error": "",
            }
        )
    )
    entries = b"synthetic journal\n"
    head = {"identity": JOURNAL, "seq": 3, "hash": "e" * 64}
    (parts["journal"] / "effects.jsonl").write_bytes(entries)
    (parts["journal"] / "head.json").write_text(json.dumps(head))
    (parts["journal"] / "receipt.json").write_text(
        json.dumps(
            {**head, "state": "received", "sha256": hashlib.sha256(entries).hexdigest()}
        )
    )
    key = tmp_path / "erasure_key"
    key.write_text("synthetic-" + "k" * 40)
    key.chmod(0o600)
    return {
        "--image": "catalyst:synthetic",
        "--set": str(parts["set"]),
        "--manifest-sha256": "f" * 64,
        "--journal": str(parts["journal"]),
        "--erasure-key": str(key),
        "--erasure-head": "none",
        "--approval-ref": "owner:synthetic-restore-0001",
        "--receipts": str(parts["receipts"]),
    }


def arguments(options):
    return [
        str(RESTORE),
        *(
            word
            for option, value in options.items()
            if value is not None
            for word in (option, value)
        ),
    ]


@pytest.mark.parametrize(
    ("option", "value", "reason"),
    [
        ("--image", None, "--image is missing"),
        ("--approval-ref", None, "does not name the owner's recorded go"),
        ("--approval-ref", "yes, go", "does not name the owner's recorded go"),
        ("--manifest-sha256", "abc", "--manifest-sha256 is not a SHA-256 digest"),
        ("--erasure-head", "12", "neither a recorded head nor none"),
        ("--set", "relative", "must be absolute, existing directories"),
        ("--receipts", "/nonexistent/receipts", "must be absolute, existing"),
        ("--erasure-key", "/nonexistent/key", "must be absolute paths to files"),
        ("--erasure-previous-keys", "/nonexistent/keys", "must be absolute paths to"),
        ("--accept-journal-behind-shipped", "yes", "unknown option"),
        ("--lift", "yes", "unknown option"),
    ],
)
def test_9kg_78_9_the_restore_of_a_real_set_refuses_a_bad_option(
    tmp_path, option, value, reason
):
    refused(tmp_path, arguments({**recovered(tmp_path), option: value}), {}, reason)


def test_9kg_78_9_the_restore_of_a_real_set_refuses_an_option_without_its_value(
    tmp_path,
):
    refused(tmp_path, [str(RESTORE), "--image"], {}, "--image needs a value")


def rewrite(path, **changes):
    path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))


def linked(path):
    """The same file or directory, reached through a link."""
    path.rename(path.with_name(path.name + "-real"))
    path.symlink_to(path.with_name(path.name + "-real"))


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        (lambda at: (at / "set").chmod(0o750), "the set is not private"),
        (lambda at: (at / "erasure_key").chmod(0o644), "key file is not private"),
        (
            lambda at: (at / "erasure_key").write_text("short"),
            "an erasure key file is too short",
        ),
        (lambda at: linked(at / "set"), "must be absolute, existing directories"),
        (lambda at: linked(at / "erasure_key"), "must be absolute paths to files"),
        (
            lambda at: (at / "set" / "manifest.json").unlink(),
            "incomplete (manifest.json)",
        ),
        (
            lambda at: linked(at / "set" / "manifest.json"),
            "incomplete (manifest.json)",
        ),
        *(
            (
                lambda at, changes=changes: rewrite(
                    at / "set" / "receipt.json", **changes
                ),
                "names no set, no commit or no effect journal",
            )
            for changes in (
                {"effect_journal_id": ""},
                {"effect_journal_error": "unreadable"},
                {"name": "../elsewhere"},
                {"commit": ""},
                {"finished_at": None},
            )
        ),
        # An old set shows that an old backup restores; one from the future shows a wrong clock.
        *(
            (
                lambda at, age=age: rewrite(
                    at / "set" / "receipt.json", finished_at=time.time() - age
                ),
                "not taken in the last 7 days",
            )
            for age in (7 * DAY + 60, -60)
        ),
        # A plain copy of the journal has no receipt, or only the staged one.
        (
            lambda at: (at / "journal" / "receipt.json").unlink(),
            "incomplete (receipt.json)",
        ),
        *(
            (damage, "not a received copy of this set's journal")
            for damage in (
                lambda at: rewrite(at / "journal" / "receipt.json", state="staged"),
                lambda at: rewrite(at / "journal" / "head.json", hash="d" * 64),
                lambda at: (at / "journal" / "effects.jsonl").write_text("other bytes"),
                lambda at: rewrite(at / "set" / "receipt.json", effect_journal_seq=4),
                lambda at: rewrite(
                    at / "set" / "receipt.json", effect_journal_id="f" * 32
                ),
            )
        ),
    ],
)
def test_9kg_78_9_the_restore_of_a_real_set_refuses_unsafe_or_unrecorded_material(
    tmp_path, damage, reason
):
    options = recovered(tmp_path)
    damage(tmp_path)
    refused(tmp_path, arguments(options), {}, reason)


@pytest.mark.parametrize(
    ("recovery_host", "overrides", "reason"),
    [
        (None, {"DOCKER_HOST": "ssh://host.test"}, "DOCKER_HOST is not the local"),
        (None, {"DRILL_DAEMON": "other-host"}, "Docker daemon is not this host"),
        # 026 section 6: the production host, or a machine the owner's recorded go names.
        (None, {}, "this is not the production host, and no owner go names this"),
        ("another-machine", {}, "--recovery-host names another machine"),
        (
            None,
            {"DRILL_SERVING": "web", "DRILL_LEFT": "left"},
            "an interrupted run left containers, volumes, networks or directories",
        ),
        (
            None,
            {"DRILL_SERVING": "web", "DRILL_LEFT_ERROR": "1"},
            "cannot tell whether an earlier run left something behind",
        ),
        # A fixed id: the machine's name differs per CI shard, and every shard must collect the same tests.
        pytest.param(
            os.uname().nodename,
            {},
            "not of the commit that took the set",
            id="this-machine-named",
        ),
        (
            None,
            {"DRILL_SERVING": "web", "DRILL_REVISION": "b" * 40},
            "not of the commit that took the set",
        ),
        (
            None,
            {"DRILL_SERVING": "web", "DRILL_FAIL": "image inspect"},
            "the image is not on this host",
        ),
        # A new database and its log need room whatever the set's size: 5 GB, in the 1 kB blocks `df` counts.
        (
            None,
            {
                "DRILL_SERVING": "web",
                "DRILL_REVISION": COMMIT,
                "DRILL_FREE": str(5 * 1024 * 1024 - 1),
            },
            "less than 5 GB, or less than four times the set's size, is free",
        ),
    ],
)
def test_9kg_78_9_the_restore_of_a_real_set_refuses_an_unapproved_machine(
    tmp_path, recovery_host, overrides, reason
):
    options = {**recovered(tmp_path), "--recovery-host": recovery_host}
    refused(tmp_path, arguments(options), overrides, reason)


def test_9kg_78_9_a_directory_an_interrupted_run_left_stops_the_next_one(tmp_path):
    (tmp_path / "scratch" / "catalyst-restorecheck.left").mkdir(parents=True)
    refused(
        tmp_path,
        arguments(recovered(tmp_path)),
        {"DRILL_SERVING": "web", "DRILL_REVISION": COMMIT},
        "an interrupted run left containers, volumes, networks or directories",
    )


def restored(tmp_path, options=None, **overrides):
    """A run past every refusal, on a stand-in daemon where each command succeeds unless `overrides` says otherwise.
    Whatever happened, nothing of the run is left: no copy of the set, of the journal or of the key, and no volume. The
    operator is told to remove their own inputs, and no container runs without a limit beside the serving ones."""
    result, calls = run(
        tmp_path,
        arguments({**recovered(tmp_path), **(options or {})}),
        {"DRILL_SERVING": "web", "DRILL_REVISION": COMMIT, **overrides},
    )
    last = result.stdout.splitlines()[-1]
    assert last.startswith("REMOVE the private copies you made for this run")
    assert last.endswith("Never remove the backup set itself")
    for call in calls:
        if call.startswith(
            "run "
        ):  # named and labelled, so that one that outlives its client is found and removed
            assert " --memory 2g --oom-score-adj 1000 " in call
            assert " --label catalyst.restore-drill=catalyst-restorecheck-" in call
        # The serving project names a one-off container catalyst-production-restore-run-*: never look for leftovers there.
        assert "name=catalyst-production" not in call
    late = (
        tmp_path / "docker.log-late"
    )  # the real erasure keys are gone before the slow part of the removal starts
    assert late.read_text() == ""
    assert not list((tmp_path / "scratch").iterdir())
    assert not list(Path("/dev/shm").glob("catalyst-restorecheck.*"))
    assert not list(tmp_path.glob("docker.log.*"))
    return result, list((tmp_path / "receipts").iterdir())


def test_9kg_78_9_a_run_that_passes_writes_one_receipt_the_release_gate_accepts(
    tmp_path,
):
    result, receipts = restored(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert removed_in_a_session_of_its_own(tmp_path)
    (receipt,) = receipts
    assert stat.S_IMODE(receipt.stat().st_mode) == 0o600
    written = json.loads(receipt.read_text())
    assert set(written) == {
        "schema",
        "result",
        "at",
        "commit",
        "source_set",
        "manifest_sha256",
        "journal_id",
        "approval_ref",
        "host",
        "recovery_seconds",
        "restore_seconds",
    }
    assert (written["source_set"], written["commit"]) == (
        "catalyst-synthetic-set",
        COMMIT,
    )
    assert (written["approval_ref"], written["host"]) == (
        "owner:synthetic-restore-0001",
        "production",
    )
    for journal, accepted in ((JOURNAL, True), ("f" * 32, False)):
        reader = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "deploy" / "staging" / "adapters" / "health_receipts.py"),
                "production-restore",
                str(tmp_path / "receipts"),
                journal,
            ],
            timeout=30,
        )
        assert (reader.returncode == 0) is accepted
    assert (tmp_path / "set" / "receipt.json").exists()  # the inputs are the operator's
    assert "LEFT BEHIND" not in result.stderr
    # It runs beside the serving database: every container is capped and is the first to be stopped when memory runs out.
    services = json.loads((tmp_path / "docker.log-target").read_text())["services"]
    assert set(services) == {"db", "restore"}
    for service in services.values():
        assert (service["mem_limit"], service["oom_score_adj"]) == ("2g", 1000)
        assert service["restart"] == "no"  # real data does not come back by itself


@pytest.mark.parametrize(
    ("overrides", "step"),
    [
        ({"DRILL_FAIL": "up -d --wait db"}, "an empty database starts"),
        ({"DRILL_FAIL": "provision-roles"}, "its roles are made"),
        ({"DRILL_FAIL": "migrate --noinput"}, "the image's migrations run"),
        ({"DRILL_FAIL": "/effects/effects.jsonl"}, "the effect journal is put back"),
        ({"DRILL_FAIL": " catalyst_restore "}, "the set restores"),
        (
            {"DRILL_RESTORED": '{"effect_journal": "unanchored"}'},
            "the restore is anchored in the journal",
        ),
        ({"DRILL_FAIL": "catalyst_erasure_replay"}, "every recorded erasure is"),
        ({"DRILL_FAIL": "catalyst_post_restore"}, "the post-restore review runs"),
        (
            {"DRILL_REVIEW": '{"effects": {"journal": "absent"}}'},
            "the review read the journal",
        ),
        ({"DRILL_HOLD": "0"}, "the restore hold is in force"),
        ({"DRILL_HOLD": "0", "DRILL_KEPT": "a-container"}, "the restore hold is in"),
        ({"DRILL_KEPT": "a-container"}, "the target and everything restored into it"),
        # A daemon that cannot answer has not said that nothing is left.
        ({"DRILL_KEPT_ERROR": "1"}, "the target and everything restored into it"),
    ],
)
def test_9kg_78_9_a_run_that_fails_at_any_step_writes_no_receipt(
    tmp_path, overrides, step
):
    result, receipts = restored(tmp_path, **overrides)
    assert result.returncode == 1 and not receipts
    lines = result.stdout.splitlines()
    assert lines[-2] == "No receipt was written." and lines[-3].startswith(
        f"FAIL {step}"
    )
    # Real data that could not be shown to be gone is named, whichever step had failed.
    kept = "DRILL_KEPT" in overrides or "DRILL_KEPT_ERROR" in overrides
    assert ("LEFT BEHIND" in result.stderr) is kept


@pytest.mark.parametrize("rotated", [False, True])
def test_9kg_78_9_the_replay_alone_gets_the_erasure_keys_with_the_earlier_ones_after_a_rotation(
    tmp_path, rotated
):
    earlier = tmp_path / "earlier_keys"
    earlier.write_text("synthetic-" + "p" * 40 + "\n")
    earlier.chmod(0o600)
    options = {"--erasure-previous-keys": str(earlier) if rotated else None}
    result, receipts = restored(tmp_path, options)
    assert result.returncode == 0 and len(receipts) == 1
    given = (tmp_path / "docker.log-keys").read_text().split()
    assert "erasure_key" in given and ("erasure_previous_keys" in given) is rotated


@pytest.mark.parametrize(
    ("command", "says", "shown"),
    [
        (" catalyst_restore ", ROW, "django.db.utils.IntegrityError"),
        ("catalyst_erasure_replay", ROW, "django.db.utils.IntegrityError"),
        ("catalyst_post_restore", f"noise\n{REASON}", REASON),
    ],
)
def test_9kg_78_9_an_error_on_restored_rows_shows_its_reason_or_its_name_and_never_a_row(
    tmp_path, command, says, shown
):
    result, _ = restored(tmp_path, DRILL_FAIL=command, DRILL_SAYS=says)
    said = [line for line in result.stdout.splitlines() if "it said" in line]
    assert said == [f"  it said: {shown}"]
    assert "example.test" not in result.stdout + result.stderr


def removed_in_a_session_of_its_own(tmp_path):
    """A terminal signals every command in its session. The one that removes real data has its own, with a time limit."""
    up, down = (
        (tmp_path / f"docker.log-{step}").read_text() for step in ("up", "down")
    )
    return up != down


def test_9kg_78_9_an_interrupted_run_still_removes_everything_and_writes_no_receipt(
    tmp_path,
):
    """The stand-in signals the script while the database starts, and again while the script removes its target."""
    result, receipts = restored(tmp_path, DRILL_SIGNAL="1")
    assert result.returncode == 1 and not receipts
    assert "PASS an empty database starts" not in result.stdout
    assert "LEFT BEHIND" not in result.stderr
    assert removed_in_a_session_of_its_own(tmp_path)


def test_9kg_78_9_the_receipt_is_written_only_after_every_check_and_the_removal():
    text = RESTORE.read_text()
    code = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    assert "--lift" not in code and "--accept-journal-behind-shipped" not in code
    assert re.findall(r"tgt up [^\n]*", code) == ["tgt up -d --wait db"]  # nothing else
    steps = [
        code.index(part)
        for part in (
            "catalyst_restore --from",
            '--expect-manifest-sha256 "$manifest" --shipped-from /shipped',
            "catalyst_erasure_replay --expect-head",
            "catalyst_post_restore --confirm-database",
            "the restore hold is in force",
            "\ncleanup\n",
            "nothing_left\n\n",
            "catalyst-production-restore.v1",
        )
    ]
    assert steps == sorted(steps)
    # The drill runs it on a set of its own and shows whose receipt the gate would take.
    for line in (
        "stops at a wrong manifest digest",
        "the receipt says that a recovery host wrote it",
        "... so the gate refuses it",
        "from the production host is accepted for the journal the set came from",
        "... and refused for any other journal",
        "left no container, volume, network or directory of its own",
    ):
        assert line in BLOCK, line
